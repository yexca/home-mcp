from __future__ import annotations

import base64
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from app.config import Settings
from tests.fake_upstream import HANGING_IMAGE, OK_IMAGE, PNG_BYTES, ScriptedUpstream
from tests.helpers import fresh_image_gateway
from transport.mcp_server import GatewayHTTPServer, GatewayRequestHandler

INPUT_BYTES = b"\x89PNG\r\n\x1a\ninput-image"
SKILL_PATH = Path("mcp_python_skills/mcp-image-send/mcp_image_send.py")


class ImageEditFlowTests(unittest.TestCase):
    """Drives a real gateway over HTTP, with local stand-ins for the image API and Matrix."""

    def start_gateway(self, upstream: ScriptedUpstream, **modules) -> str:
        services, registry, dispatcher = fresh_image_gateway()
        self.addCleanup(services.close)
        raw = deepcopy(services.config.raw)
        raw["server"]["port"] = 0
        raw["modules"].update(modules)
        raw["modules"]["image"]["openai_compatible"]["base_url"] = upstream.url
        services.apply_runtime(services.prepare_runtime(Settings(raw)))
        self.services = services
        return self.serve(
            GatewayHTTPServer(("127.0.0.1", 0), GatewayRequestHandler, services=services, registry=registry, dispatcher=dispatcher)
        )

    def serve(self, server: ThreadingHTTPServer) -> str:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def call(self, gateway: str, name: str, arguments: dict):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        req = request.Request(
            f"{gateway}/mcp",
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer test-host-token"},
        )
        with request.urlopen(req, timeout=5) as response:
            return json.loads(json.loads(response.read())["result"]["content"][0]["text"])

    def test_upload_edit_poll_download(self) -> None:
        upstream = ScriptedUpstream(self, [HANGING_IMAGE])
        gateway = self.start_gateway(upstream)
        upload = self.call(
            gateway,
            "artifact_upload_image",
            {"filename": "in.png", "mime_type": "image/png", "b64_data": base64.b64encode(INPUT_BYTES).decode("ascii")},
        )
        accepted = self.call(gateway, "image_edit", {"prompt": "brighter", "image_artifact_id": upload["artifact"]["id"]})
        self.assertEqual(accepted["status"], "accepted")
        running = self.call(gateway, "job_status", {"job_id": accepted["job_id"]})
        self.assertEqual((running["job"]["status"], running["polling"]["terminal"]), ("running", False))

        upstream.release.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = self.call(gateway, "job_status", {"job_id": accepted["job_id"]})
            if status["polling"]["terminal"]:
                break
            time.sleep(0.02)
        self.assertEqual(status["job"]["status"], "succeeded")
        self.assertIn(INPUT_BYTES, upstream.requests[0][1])

        # The signed link needs no token, and points back at the address the caller used.
        url = status["job"]["result_summary"]["artifact"]["download_url"]
        self.assertTrue(url.startswith(f"{gateway}/artifacts/{status['job']['artifact_ids'][0]}?"))
        with request.urlopen(url, timeout=5) as response:
            self.assertEqual(response.headers["Content-Type"], "image/png")
            self.assertEqual(response.read(), PNG_BYTES)
        with self.assertRaises(error.HTTPError) as unsigned:
            request.urlopen(url.split("?")[0], timeout=5)
        self.assertEqual(unsigned.exception.code, 403)
        unsigned.exception.close()

    def test_image_send_skill_edits_and_sends(self) -> None:
        sent: list[tuple[str, bytes]] = []

        class Matrix(BaseHTTPRequestHandler):
            def answer(self) -> None:
                sent.append((self.path, self.rfile.read(int(self.headers.get("Content-Length", "0")))))
                body = json.dumps({"content_uri": "mxc://test/media", "event_id": "$event"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_POST = do_PUT = answer

            def log_message(self, format, *args):
                return

        matrix = {"enabled": True, "homeserver": self.serve(ThreadingHTTPServer(("127.0.0.1", 0), Matrix)), "access_token": "test"}
        gateway = self.start_gateway(ScriptedUpstream(self, [OK_IMAGE]), matrix=matrix)

        spec = importlib.util.spec_from_file_location("mcp_image_send_flow", SKILL_PATH)
        skill = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(skill)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "in.png"
            source.write_bytes(INPUT_BYTES)
            payload = {"prompt": "brighter", "image_path": str(source), "room_id": "!room:test", "poll_interval_seconds": 1}
            output = StringIO()
            with patch.dict("os.environ", {"MCP_URL": f"{gateway}/mcp", "MCP_GATEWAY_TOKEN": "test-host-token"}):
                with redirect_stdout(output):
                    exit_code = skill.main(["mcp_image_send.py", "remote_image_to_image", json.dumps(payload)])
        result = json.loads(output.getvalue())
        self.assertEqual(exit_code, 0, result)
        self.assertEqual(result["matrix_events"][0]["event_id"], "$event")
        self.assertEqual(sent[0][1], PNG_BYTES)


if __name__ == "__main__":
    unittest.main()
