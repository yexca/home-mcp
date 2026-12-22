from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from app.config import load_settings
from app.main import build_services
from tests.helpers import fresh_gateway
from transport.admin_routes import _management_status, _save_management_config


def make_agent(name="robot", token=None, tools=(), enabled=True, matrix=True, account=None, homeserver="", access_token=None):
    return {
        "name": name,
        "enabled": enabled,
        "caller": {"gateway_token": token or f"{name}-gateway-token"},
        "matrix": {
            "enabled": matrix,
            "account": account or name,
            "homeserver": homeserver,
            "access_token": access_token or f"{name}-matrix-token",
        },
        "high_risk_tools": list(tools),
    }


class AgentPermissionTests(unittest.TestCase):
    def setUp(self):
        self.services, _, _ = fresh_gateway()
        self.addCleanup(self.services.close)
        self.save(MATRIX_HOMESERVER="https://matrix.example", MATRIX_ACCESS_TOKEN="default-matrix-token")

    def save(self, agents=None, **fields):
        payload = {"owned_fields": fields}
        if agents is not None:
            payload["agents"] = agents
        with self.services.management.lock:
            return _save_management_config(self.services, payload)

    def edit_saved(self, change):
        """Change the database and runtime directly, like data written by an older version."""
        saved = self.services.management.load()
        change(saved)
        self.services.management.save(saved)
        change(self.services.config.raw)

    def restarted_config(self):
        root = Path(self.services.config.database["path"]).resolve().parent
        config_path = root / "bootstrap.yaml"
        config_path.write_text(yaml.safe_dump({"database": {"path": self.services.config.database["path"]}}), encoding="utf-8")
        services, _, _ = build_services(load_settings(str(config_path)))
        self.addCleanup(services.close)
        return services

    def can_send(self, services=None, caller="robot", tool="matrix_send_text"):
        policy = (services or self.services).policy
        identity = policy.resolve_caller(None, {"caller": caller})
        self.assertEqual(identity.caller_id, caller)
        return policy.evaluate(caller=identity, tool_name=tool, risk_level="high", arguments={"room_id": "!room:example"}).allowed

    def matrix(self, services=None):
        return (services or self.services).config.modules["matrix"]

    def test_revoking_all_high_risk_tools_applies_on_save(self):
        self.save([make_agent(tools=["matrix_send_text", "matrix_send_image"])])
        self.assertTrue(self.can_send())
        self.save([make_agent(tools=["matrix_send_image"])])
        self.assertFalse(self.can_send())
        self.assertTrue(self.can_send(tool="matrix_send_image"))
        self.save([make_agent(tools=[])])
        self.assertFalse(self.can_send(tool="matrix_send_image"))
        self.assertNotIn("robot", self.services.management.load()["policy"].get("high_risk_allowed_callers", {}))
        self.assertFalse(self.can_send(self.restarted_config()))

    def test_revoked_tools_left_by_an_older_version_do_not_return(self):
        self.save([make_agent(tools=[])])
        saved = self.services.management.load()
        saved["policy"].setdefault("high_risk_allowed_callers", {})["robot"] = ["matrix_send_text"]
        self.services.management.save(saved)
        self.save(IMAGE_JOBS_PER_CALLER_PER_DAY="60")
        self.assertFalse(self.can_send())
        self.assertNotIn("robot", self.services.management.load()["policy"]["high_risk_allowed_callers"])

    def test_disabling_matrix_removes_mapping_and_token(self):
        self.save([make_agent()])
        self.assertEqual(self.matrix()["caller_accounts"]["robot"], "robot")
        self.save([make_agent(matrix=False)])
        for matrix in (self.matrix(), self.services.management.load()["modules"]["matrix"]):
            self.assertNotIn("robot", matrix["caller_accounts"])
            self.assertNotIn("robot", matrix["accounts"])

    def test_renaming_the_account_removes_the_old_one(self):
        for old_account in ("robot", "old"):
            with self.subTest(old_account=old_account):
                self.save([make_agent(account=old_account, homeserver="https://old.example")])
                self.save([make_agent(account="new")])
                self.assertEqual(self.matrix()["caller_accounts"], {"robot": "new"})
                self.assertEqual(self.matrix()["accounts"], {"new": {"access_token": "robot-matrix-token"}})

    def test_clearing_the_account_homeserver_applies_on_save(self):
        self.save([make_agent(homeserver="https://old.example")])
        self.save([make_agent()])
        self.assertNotIn("homeserver", self.matrix()["accounts"]["robot"])

    def test_account_used_by_a_builtin_caller_is_kept(self):
        for name, agent in (("matrix off", make_agent(matrix=False)), ("renamed", make_agent(account="new"))):
            with self.subTest(name):
                self.save([make_agent()])
                self.edit_saved(lambda config: config["modules"]["matrix"]["caller_accounts"].update(role_default="robot"))
                self.save([agent])
                for matrix in (self.matrix(), self.matrix(self.restarted_config())):
                    self.assertEqual(matrix["caller_accounts"]["role_default"], "robot")
                    self.assertEqual(matrix["accounts"]["robot"]["access_token"], "robot-matrix-token")
                    self.assertNotEqual(matrix["caller_accounts"].get("robot"), "robot")

    def test_account_shared_with_another_agent_is_kept(self):
        first = make_agent("first", account="shared", access_token="shared-token")
        second = make_agent("second", account="shared", access_token="shared-token", homeserver="https://shared.example")
        self.save([second, first])
        self.assertEqual(self.matrix()["accounts"]["shared"], {"access_token": "shared-token", "homeserver": "https://shared.example"})
        self.save([second, make_agent("first", matrix=False)])
        self.assertEqual(self.matrix()["caller_accounts"], {"second": "shared"})
        self.assertEqual(self.matrix()["accounts"]["shared"]["access_token"], "shared-token")

    def test_disabling_or_removing_an_agent_revokes_its_configuration(self):
        for agents in ([make_agent(enabled=False)], []):
            with self.subTest(agents=len(agents)):
                self.save([make_agent(tools=["matrix_send_text"])])
                self.edit_saved(lambda config: config["modules"]["matrix"]["caller_accounts"].update(role_default="robot"))
                self.save(agents)
                self.assertNotIn("robot", self.services.config.callers)
                self.assertNotIn("robot", self.services.config.policy["high_risk_allowed_callers"])
                self.assertEqual(self.matrix()["caller_accounts"], {})
                self.assertNotIn("robot", self.matrix()["accounts"])
                self.assertEqual(self.services.config.callers["host_assistant"]["role"], "admin")

    def test_unrelated_save_keeps_agents_and_the_matrix_switch(self):
        self.save([make_agent(tools=["matrix_send_text"])], MATRIX_MODULE_ENABLED="false")
        before = self.services.management.load()
        self.save(IMAGE_JOBS_PER_CALLER_PER_DAY="60")
        after = self.services.management.load()
        self.assertFalse(after["modules"]["matrix"]["enabled"])
        for section in ("callers", "policy", "agents", "_agent_fragments", "modules"):
            self.assertEqual(after[section], before[section])

    def test_reserved_agent_names_are_rejected(self):
        before = self.services.management.load()
        for name in ("host_assistant", "role_default", "anonymous"):
            for enabled in (True, False):
                with self.subTest(name=name, enabled=enabled), self.assertRaisesRegex(ValueError, name):
                    self.save([make_agent(name, enabled=enabled)])
        self.assertEqual(self.services.management.load(), before)
        self.assertEqual(self.services.policy.resolve_caller("Bearer test-host-token").role, "admin")

    def assert_shared_token_rejected(self, names, token, agents=None, **fields):
        before = self.services.management.load()
        with self.assertRaises(ValueError) as raised:
            self.save(agents, **fields)
        for name in names:
            self.assertIn(name, str(raised.exception))
        self.assertNotIn(token, str(raised.exception))
        self.assertEqual(self.services.management.load(), before)

    def test_shared_tokens_are_rejected(self):
        self.assert_shared_token_rejected(("first", "second"), "same-token", [make_agent("first", "same-token"), make_agent("second", "same-token")])
        self.assert_shared_token_rejected(("host_assistant", "robot"), "test-host-token", [make_agent(token="test-host-token")])
        self.assert_shared_token_rejected(("host_assistant", "role_default"), "test-role-token", CALLER_HOST_ASSISTANT_TOKEN="test-role-token")
        self.save([make_agent(token="robot-token")])
        self.assert_shared_token_rejected(("role_default", "robot"), "robot-token", CALLER_ROLE_DEFAULT_TOKEN="robot-token")

    def test_shared_token_from_environment_is_rejected(self):
        self.edit_saved(lambda config: config["callers"].update(host_assistant={"role": "admin", "token_env": "TEST_HOST_TOKEN"}))
        with patch.dict(os.environ, {"TEST_HOST_TOKEN": "environment-token"}):
            self.assert_shared_token_rejected(("host_assistant", "robot"), "environment-token", [make_agent(token="environment-token")])

    def test_disabled_agent_may_hold_a_token_used_elsewhere(self):
        self.save([make_agent(token="test-host-token", enabled=False)])
        self.assert_shared_token_rejected(("host_assistant", "robot"), "test-host-token", [make_agent(token="test-host-token")])

    def test_existing_shared_tokens_do_not_block_startup_or_unrelated_settings(self):
        self.save([make_agent()])

        def share_token(config):
            config["callers"]["robot"]["token"] = "test-host-token"
            config["_agent_fragments"]["robot"]["caller"]["token"] = "test-host-token"

        self.edit_saved(share_token)
        self.assertEqual(self.restarted_config().policy.resolve_caller("Bearer test-host-token").caller_id, "host_assistant")
        self.save(IMAGE_JOBS_PER_CALLER_PER_DAY="60")
        self.assertEqual(self.services.config.limits["image_jobs_per_caller_per_day"], 60)
        # Editing agents reports it, and changing either token resolves it.
        self.assert_shared_token_rejected(("host_assistant", "robot"), "test-host-token", [make_agent(token="test-host-token")])
        self.save(CALLER_HOST_ASSISTANT_TOKEN="new-host-token")
        self.assertEqual(self.services.policy.resolve_caller("Bearer test-host-token").caller_id, "robot")
        self.assertNotIn("test-host-token", json.dumps(_management_status(self.services)["callers"]["host_assistant"]))


if __name__ == "__main__":
    unittest.main()
