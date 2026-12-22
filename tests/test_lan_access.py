from __future__ import annotations

import json
import os
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import yaml

from app.config import load_settings
from app.main import build_services
from core.policy import PolicyEngine
from tests.helpers import fresh_gateway
from transport.admin_routes import _management_status, _restart_required, _save_management_config
from transport.mcp_server import GatewayHTTPServer, GatewayRequestHandler

LAN_ADDRESSES = (
    "127.0.0.1", "127.8.8.8", "::1",
    "10.0.0.5", "172.16.0.1", "172.31.255.254", "192.168.1.20", "fd00::1", "fd7a:115c:a1e0::1",
    "169.254.10.10", "fe80::1", "fe80::1%eth0",
    "100.64.0.1", "100.127.255.254",
    "::ffff:192.168.1.20", "::ffff:127.0.0.1", "::ffff:100.100.1.1",
)
OTHER_ADDRESSES = (
    "8.8.8.8", "172.15.255.255", "172.32.0.1", "192.169.0.1", "11.0.0.1", "100.63.255.255", "100.128.0.1",
    "0.0.0.0", "192.0.2.1", "203.0.113.9", "2001:db8::1", "2606:4700::1111", "::ffff:8.8.8.8",
    "", "not-an-address", "192.168.1.20, 8.8.8.8", None,
)


class LanAccessTests(unittest.TestCase):
    def setUp(self):
        self.services, self.registry, self.dispatcher = fresh_gateway()
        self.addCleanup(self.services.close)

    def save(self, **fields):
        with self.services.management.lock:
            return _save_management_config(self.services, {"owned_fields": fields})

    def caller(self, address="192.168.1.20", authorization=None):
        return self.services.policy.resolve_caller(authorization, remote_addr=address).caller_id

    def legacy_config(self, unauthenticated_caller):
        """Runtime and database as left by a version without the switch."""
        saved = self.services.management.load()
        saved["policy"].pop("lan_open_access", None)
        saved["policy"]["unauthenticated_caller"] = unauthenticated_caller
        self.services.management.save(saved)
        self.services.config.raw["policy"].pop("lan_open_access", None)
        self.services.config.raw["policy"]["unauthenticated_caller"] = unauthenticated_caller

    def shown_value(self):
        from transport.admin_routes import _config_field_values
        return _config_field_values(_management_status(self.services))["POLICY_LAN_OPEN_ACCESS"]

    def test_open_access_applies_to_lan_sources_only(self):
        self.save(POLICY_LAN_OPEN_ACCESS="true", POLICY_UNAUTHENTICATED_CALLER="role_default")
        for address in LAN_ADDRESSES:
            with self.subTest(address=address):
                self.assertEqual(self.caller(address), "role_default")
        for address in OTHER_ADDRESSES:
            with self.subTest(address=address):
                self.assertEqual(self.caller(address), "anonymous")

    def test_blank_caller_uses_host_assistant_while_open(self):
        self.save(POLICY_LAN_OPEN_ACCESS="true", POLICY_UNAUTHENTICATED_CALLER="")
        caller = self.services.policy.resolve_caller(None, remote_addr="192.168.1.20")
        self.assertEqual((caller.caller_id, caller.role), ("host_assistant", "admin"))

    def test_switched_off_ignores_unauthenticated_caller(self):
        self.save(POLICY_LAN_OPEN_ACCESS="false", POLICY_UNAUTHENTICATED_CALLER="host_assistant")
        for address in LAN_ADDRESSES + OTHER_ADDRESSES:
            with self.subTest(address=address):
                self.assertEqual(self.caller(address), "anonymous")
        self.assertEqual(self.caller(authorization="Bearer test-host-token"), "host_assistant")

    def test_wrong_credentials_never_fall_back_to_open_access(self):
        self.save(POLICY_LAN_OPEN_ACCESS="true", POLICY_UNAUTHENTICATED_CALLER="host_assistant")
        for authorization in ("Bearer wrong", "Bearer ", "Basic dXNlcjpwYXNz"):
            with self.subTest(authorization=authorization):
                self.assertEqual(self.caller(authorization=authorization), "anonymous")
        self.assertEqual(self.caller(authorization="Bearer test-role-token"), "role_default")

    def test_switch_applies_on_save_without_restart(self):
        for value, expected in (("true", "host_assistant"), ("false", "anonymous"), ("true", "host_assistant")):
            self.save(POLICY_LAN_OPEN_ACCESS=value)
            self.assertEqual(self.caller(), expected)
            self.assertEqual(self.shown_value(), value)
            self.assertFalse(_restart_required(self.services, _management_status(self.services)))

    def test_config_without_switch_derives_it_from_unauthenticated_caller(self):
        for unauthenticated_caller, shown, expected in (("host_assistant", "true", "host_assistant"), ("", "false", "anonymous"), (None, "false", "anonymous")):
            with self.subTest(unauthenticated_caller=unauthenticated_caller):
                self.legacy_config(unauthenticated_caller)
                self.assertEqual(self.caller(), expected)
                self.assertEqual(self.shown_value(), shown)
                self.assertFalse(_restart_required(self.services, _management_status(self.services)))

    def test_saving_other_settings_keeps_the_derived_state(self):
        for unauthenticated_caller, shown, expected in (("host_assistant", "true", "host_assistant"), ("", "false", "anonymous")):
            with self.subTest(unauthenticated_caller=unauthenticated_caller):
                self.legacy_config(unauthenticated_caller)
                for quota in ("60", "61"):
                    result, _ = self.save(IMAGE_JOBS_PER_CALLER_PER_DAY=quota)
                    self.assertEqual(result["owned_fields"]["POLICY_LAN_OPEN_ACCESS"], shown)
                    self.assertEqual(self.shown_value(), shown)
                    self.assertEqual(self.caller(), expected)
                restarted = PolicyEngine(type(self.services.config)(self.services.management.load()))
                self.assertEqual(restarted.resolve_caller(None, remote_addr="192.168.1.20").caller_id, expected)

    def test_restart_keeps_derived_and_saved_state(self):
        root = Path(self.services.config.database["path"]).resolve().parent
        config_path = root / "bootstrap.yaml"
        config_path.write_text(yaml.safe_dump({"database": {"path": self.services.config.database["path"]}}), encoding="utf-8")

        def restart():
            services, _, _ = build_services(load_settings(str(config_path)))
            try:
                return services.policy.resolve_caller(None, remote_addr="192.168.1.20").caller_id
            finally:
                services.close()

        self.legacy_config("host_assistant")
        self.assertEqual(restart(), "host_assistant")
        self.save(IMAGE_JOBS_PER_CALLER_PER_DAY="60")
        self.assertEqual(restart(), "host_assistant")
        self.save(POLICY_LAN_OPEN_ACCESS="false")
        self.assertEqual(restart(), "anonymous")

    def test_baseline_yaml_does_not_define_the_switch(self):
        # Its values fill gaps in saved configurations, so a default there would override
        # the state derived for configurations saved before the switch existed.
        baseline = yaml.safe_load(Path("config/config.main.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("lan_open_access", baseline["policy"])

    def test_text_values_from_yaml_open_access_only_when_true(self):
        for value, expected in (("true", "host_assistant"), ("false", "anonymous"), ("off", "anonymous"), ("maybe", "anonymous")):
            with self.subTest(value=value):
                self.services.config.raw["policy"].update(lan_open_access=value, unauthenticated_caller="host_assistant")
                self.assertEqual(self.caller(), expected)

    def test_open_access_requires_an_existing_caller(self):
        with self.assertRaises(ValueError):
            self.save(POLICY_LAN_OPEN_ACCESS="true", POLICY_UNAUTHENTICATED_CALLER="missing")
        self.assertEqual(self.caller(), "anonymous")


class LanAccessTransportTests(unittest.TestCase):
    """The peer address reaches the policy, and forwarding headers do not replace it."""

    def setUp(self):
        env = patch.dict(os.environ, {"HOME_MCP_LOGIN_KEY": "", "HOME_MCP_DEV_MODE": "true"})
        env.start()
        self.addCleanup(env.stop)
        self.services, registry, dispatcher = fresh_gateway()
        self.addCleanup(self.services.close)
        test = self

        class Handler(GatewayRequestHandler):
            def setup(self):
                super().setup()
                self.client_address = (test.peer, 12345)

        self.peer = "192.168.1.20"
        self.server = GatewayHTTPServer(("127.0.0.1", 0), Handler, services=self.services, registry=registry, dispatcher=dispatcher)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request("POST" if body is not None else "GET", path, body=json.dumps(body) if body is not None else None,
                         headers={"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def tool_allowed(self, **headers):
        _, legacy = self.request("/mcp", {"tool": "job_status", "arguments": {"job_id": "job_missing"}}, **headers)
        _, rpc = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "job_status", "arguments": {"job_id": "job_missing"}}}, **headers)
        denied = {legacy["error"]["code"] == "POLICY_DENIED", "POLICY_DENIED" in json.dumps(rpc)}
        self.assertEqual(len(denied), 1)
        return not denied.pop()

    def test_admin_switch_controls_requests_without_token(self):
        self.assertEqual(self.request("/admin/api/status")[1]["local_env"]["POLICY_LAN_OPEN_ACCESS"], "false")
        self.assertFalse(self.tool_allowed())
        code, payload = self.request("/admin/api/config", {"owned_fields": {"POLICY_LAN_OPEN_ACCESS": "true"}})
        self.assertEqual(code, 200, payload)
        status = self.request("/admin/api/status")[1]
        self.assertEqual(status["local_env"]["POLICY_LAN_OPEN_ACCESS"], "true")
        self.assertEqual(status["settings_schema"]["POLICY_LAN_OPEN_ACCESS"]["group"], "policy")
        self.assertEqual(status["settings_schema"]["POLICY_LAN_OPEN_ACCESS"]["type"], "boolean")
        self.assertTrue(self.tool_allowed())
        self.assertFalse(self.tool_allowed(Authorization="Bearer wrong"))

    def test_forwarding_headers_are_ignored(self):
        self.request("/admin/api/config", {"owned_fields": {"POLICY_LAN_OPEN_ACCESS": "true"}})
        self.peer = "203.0.113.9"
        forwarded = {"X-Forwarded-For": "192.168.1.20", "X-Real-IP": "127.0.0.1", "Forwarded": "for=10.0.0.1"}
        self.assertFalse(self.tool_allowed(**forwarded))
        self.peer = "192.168.1.20"
        self.assertTrue(self.tool_allowed(**{"X-Forwarded-For": "203.0.113.9"}))


if __name__ == "__main__":
    unittest.main()
