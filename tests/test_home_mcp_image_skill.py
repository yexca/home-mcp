from __future__ import annotations

import base64
import importlib.util
import json
import struct
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from app.config import Settings
from tests.fake_upstream import HANGING_IMAGE, ScriptedUpstream, json_reply
from tests.helpers import fresh_image_gateway, fresh_localimage_gateway
from tests.test_localimage_generate import ComfyUIHTTPRequestHandler
from transport.mcp_server import GatewayHTTPServer, GatewayRequestHandler

SCRIPT_PATH = Path("skills/home-mcp-image/scripts/hmcp.py")
WIDE_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 1600, 900)
WIDE_IMAGE = json_reply(200, {"data": [{"b64_json": base64.b64encode(WIDE_PNG).decode("ascii")}]})
FOREIGN_IMAGE = json_reply(200, {"data": [{"url": "https://elsewhere.test/image.png"}]})
SERVER_ERROR = json_reply(500, {"error": "down"})


class HomeMcpImageSkillTests(unittest.TestCase):
    """Runs the skill's script against a real gateway over HTTP, with local stand-ins for the image providers."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("hmcp_under_test", SCRIPT_PATH)
        self.skill = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.skill)
        for name in ("POLL_SECONDS", "BUSY_WAIT_SECONDS", "RETRY_WAIT_SECONDS"):
            setattr(self.skill, name, 0.02)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "out.png"

    def serve(self, server: ThreadingHTTPServer) -> str:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def start_gateway(self, gateway, change) -> None:
        services, registry, dispatcher = gateway
        self.addCleanup(services.close)
        raw = deepcopy(services.config.raw)
        change(raw)
        services.apply_runtime(services.prepare_runtime(Settings(raw)))
        server = GatewayHTTPServer(("127.0.0.1", 0), GatewayRequestHandler, services=services, registry=registry, dispatcher=dispatcher)
        self.url = f"{self.serve(server)}/mcp"

    def start_image_gateway(self, replies: list[tuple], **limits) -> ScriptedUpstream:
        upstream = ScriptedUpstream(self, replies)

        def change(raw) -> None:
            raw["modules"]["image"]["openai_compatible"]["base_url"] = upstream.url
            raw["limits"].update(limits)

        self.start_gateway(fresh_image_gateway(), change)
        return upstream

    def run_script(self, *arguments: str, token: str = "test-host-token") -> tuple[int, str]:
        output = StringIO()
        with patch.dict("os.environ", {"MCP_URL": self.url, "MCP_GATEWAY_TOKEN": token}):
            with redirect_stdout(output), redirect_stderr(output):
                try:
                    self.skill.main(list(arguments))
                    code = 0
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else 1
                    print(exc.code)
        return code, output.getvalue()

    def generate(self, *options: str, **kwargs) -> tuple[int, str]:
        return self.run_script("generate", str(self.out), "--prompt=a room", *options, **kwargs)

    def record(self, suffix: str = ".json") -> dict:
        return json.loads(Path(f"{self.out}{suffix}").read_text(encoding="utf-8"))

    def test_health_lists_what_the_tools_accept(self) -> None:
        self.start_image_gateway([])
        code, output = self.run_script("health")
        self.assertEqual(code, 0, output)
        self.assertIn("image_generate quality: auto, high (default auto)", output)
        self.assertIn("local_image_generate: not offered", output)

    def test_generate_saves_the_image_and_its_record(self) -> None:
        upstream = self.start_image_gateway([WIDE_IMAGE])
        code, output = self.generate("--ratio=16:9", "--quality=high")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.out.read_bytes(), WIDE_PNG)
        self.assertNotIn("NOT 16:9", output)
        record = self.record()
        self.assertEqual((record["tool"], record["size"], record["model"]), ("image_generate", [1600, 900], "test-image-model"))
        self.assertEqual(record["request"], {"prompt": "a room", "quality": "high"})

        code, output = self.generate()
        self.assertEqual((code, len(upstream.requests)), (2, 1), output)

    def test_upload_then_edit_flags_a_wrong_ratio(self) -> None:
        upstream = self.start_image_gateway([WIDE_IMAGE])
        source = self.out.with_name("in.png")
        source.write_bytes(WIDE_PNG)
        code, output = self.run_script("upload", str(source))
        self.assertEqual(code, 0, output)
        code, output = self.generate(f"--ref={output.split()[0]}", "--ratio=1:1")
        self.assertEqual(code, 0, output)
        self.assertIn("NOT 1:1", output)
        self.assertEqual(self.record()["tool"], "image_edit")
        self.assertIn(WIDE_PNG, upstream.requests[0][1])

    def test_waits_while_another_job_runs(self) -> None:
        upstream = self.start_image_gateway([HANGING_IMAGE, WIDE_IMAGE], max_image_jobs_per_caller=1)
        with patch.dict("os.environ", {"MCP_URL": self.url, "MCP_GATEWAY_TOKEN": "test-host-token"}):
            self.skill.call("image_generate", {"prompt": "first"})
        timer = threading.Timer(0.3, upstream.release.set)
        timer.start()
        self.addCleanup(timer.cancel)
        code, output = self.generate()
        self.assertEqual(code, 0, output)
        self.assertIn("another image job is running", output)
        self.assertEqual(self.out.read_bytes(), WIDE_PNG)

    def test_stops_when_the_quota_is_used_up(self) -> None:
        upstream = self.start_image_gateway([WIDE_IMAGE], image_jobs_per_caller_per_day=1)
        self.assertEqual(self.generate()[0], 0)
        self.out.unlink()
        code, output = self.generate("--retries=3")
        self.assertEqual((code, len(upstream.requests)), (3, 1), output)

    def test_provider_failures_are_retried_only_on_request(self) -> None:
        upstream = self.start_image_gateway([SERVER_ERROR, SERVER_ERROR, WIDE_IMAGE])
        code, output = self.generate()
        self.assertEqual((code, len(upstream.requests)), (1, 1), output)
        self.assertIn("PROVIDER_UNAVAILABLE", self.record(".failed.json")["failed_attempts"][0]["error"])

        code, output = self.generate("--retries=1")
        self.assertEqual((code, len(upstream.requests)), (0, 3), output)
        self.assertEqual(len(self.record()["failed_attempts"]), 1)

    def test_a_refusing_setting_is_never_retried(self) -> None:
        upstream = self.start_image_gateway([FOREIGN_IMAGE, FOREIGN_IMAGE])
        code, output = self.generate("--retries=1")
        self.assertEqual((code, len(upstream.requests)), (1, 1), output)
        self.assertIn("not allowlisted", output)

    def test_a_lost_answer_is_not_submitted_again(self) -> None:
        received: list[bytes] = []

        class DropsTheConnection(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                received.append(self.rfile.read(int(self.headers["Content-Length"])))

            def log_message(self, format, *args):
                return

        self.url = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), DropsTheConnection))
        code, output = self.generate("--retries=3")
        self.assertEqual((code, len(received)), (4, 1), output)

    def test_a_failed_status_query_keeps_the_job(self) -> None:
        upstream = self.start_image_gateway([WIDE_IMAGE])
        call, dropped = self.skill.call, []

        def flaky(name, *args, **kwargs):
            if name == "job_status" and not dropped:
                dropped.append(name)
                raise ConnectionResetError("dropped")
            return call(name, *args, **kwargs)

        with patch.object(self.skill, "call", flaky):
            code, output = self.generate()
        self.assertEqual((code, len(upstream.requests), len(dropped)), (0, 1, 1), output)

    def test_problems_found_before_anything_is_drawn(self) -> None:
        upstream = self.start_image_gateway([])
        for options in (["--ratio=16x9"], ["--ratio=16:0"], ["--retries=x"], ["--seed=1"], ["--local", "--ref=art_1"], ["--sise=auto"]):
            code, output = self.generate(*options)
            self.assertEqual(code, 2, (options, output))
        code, output = self.generate(token="")
        self.assertEqual(code, 1, output)
        self.assertIn("anonymous caller", output)
        self.assertEqual(upstream.requests, [])

    def test_local_image(self) -> None:
        ComfyUIHTTPRequestHandler.reset()
        comfyui = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), ComfyUIHTTPRequestHandler))

        def change(raw) -> None:
            raw["modules"]["localimage"]["comfyui"]["base_url"] = comfyui

        self.start_gateway(fresh_localimage_gateway(), change)
        code, output = self.generate("--local", "--negative=text", "--seed=7", "--size=1280x720")
        self.assertEqual(code, 0, output)
        self.assertEqual((self.record()["tool"], self.record()["seed"]), ("local_image_generate", 7))
        nodes = ComfyUIHTTPRequestHandler.prompt_body["prompt"]
        self.assertEqual((nodes["7"]["inputs"]["text"], nodes["5"]["inputs"]["width"]), ("text", 1280))


if __name__ == "__main__":
    unittest.main()
