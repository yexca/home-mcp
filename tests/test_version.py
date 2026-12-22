from __future__ import annotations

import json
import os
import tempfile
import threading
import tomllib
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import yaml

from app.config import load_settings
from app.main import build_services
from transport.mcp_server import GatewayHTTPServer, GatewayRequestHandler


class ReportedVersionTests(unittest.TestCase):
    def setUp(self) -> None:
        auth = patch.dict(os.environ, {"HOME_MCP_LOGIN_KEY": "test-login-key", "HOME_MCP_DEV_MODE": "false"})
        auth.start()
        self.addCleanup(auth.stop)
        root = tempfile.TemporaryDirectory(prefix="gateway-version-test-")
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def start(self, config_version: str):
        """Build a gateway on the shared database, with `server.version` set in its YAML."""
        config = yaml.safe_load(Path("tests/config/test.config.yaml").read_text(encoding="utf-8"))
        config.setdefault("server", {})["version"] = config_version
        config["artifacts"]["root"] = str(self.root)
        config["database"]["path"] = str(self.root / "metadata.sqlite3")
        path = self.root / "config.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        return build_services(load_settings(str(path)))

    def test_upgrade_on_an_existing_database_reports_the_running_version(self) -> None:
        running = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

        services, _, _ = self.start("0.0.1")
        saved = services.management.load()
        services.close()
        # Databases of gateways up to 0.2.2 hold the version of their first start.
        self.assertEqual(saved["server"]["version"], "0.0.1")

        services, registry, dispatcher = self.start("0.0.2")
        self.addCleanup(services.close)
        server = GatewayHTTPServer(("127.0.0.1", 0), GatewayRequestHandler, services=services, registry=registry, dispatcher=dispatcher)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop_server() -> None:
            server.shutdown()
            server.server_close()
            thread.join(5)

        self.addCleanup(stop_server)

        def request(method: str, path: str, token: str, body: dict | None = None) -> dict:
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request(method, path, body=json.dumps(body) if body else None, headers={
                    "Authorization": f"Bearer {token}", "Content-Type": "application/json",
                })
                response = conn.getresponse()
                payload = json.loads(response.read())
                self.assertEqual(response.status, 200, payload)
                return payload
            finally:
                conn.close()

        def rpc(method: str, params: dict) -> dict:
            return request("POST", "/mcp", "test-host-token", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})["result"]

        health = rpc("tools/call", {"name": "health_check", "arguments": {}})
        with self.subTest("health_check"):
            self.assertEqual(json.loads(health["content"][0]["text"])["version"], running)
        with self.subTest("initialize"):
            self.assertEqual(rpc("initialize", {})["serverInfo"]["version"], running)
        with self.subTest("admin status"):
            self.assertEqual(request("GET", "/admin/api/status", "test-login-key")["server"]["version"], running)


if __name__ == "__main__":
    unittest.main()
