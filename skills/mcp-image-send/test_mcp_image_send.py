from __future__ import annotations

import importlib.util
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch


MODULE_PATH = Path(__file__).with_name("mcp_image_send.py")
SPEC = importlib.util.spec_from_file_location("mcp_image_send", MODULE_PATH)
assert SPEC is not None
mcp_image_send = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(mcp_image_send)


class McpImageSendTests(unittest.TestCase):
    def test_local_text_to_image_sends_artifact_without_marker_or_download(self) -> None:
        calls: list[tuple[str, dict[str, Any]]] = []

        def fake_mcp_call(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            calls.append((tool_name, dict(arguments)))
            if tool_name == "local_image_generate":
                return {"ok": True, "status": "accepted", "job_id": "job_123"}
            if tool_name == "job_status":
                return {
                    "ok": True,
                    "job": {
                        "id": "job_123",
                        "status": "succeeded",
                        "artifact_ids": ["art_one", "art_two"],
                    },
                }
            if tool_name == "matrix_send_image":
                self.assertNotIn("access_token", arguments)
                self.assertNotIn("matrix_account", arguments)
                self.assertEqual(arguments["room_id"], "!room:example.test")
                self.assertEqual(arguments["image_artifact_id"], "art_one")
                self.assertEqual(arguments["body"], "preview.png")
                return {
                    "ok": True,
                    "status": "succeeded",
                    "event_id": "$event",
                    "room_id": arguments["room_id"],
                    "media": {"artifact_id": arguments["image_artifact_id"]},
                }
            self.fail(f"unexpected MCP tool: {tool_name}")

        original_mcp_call = mcp_image_send.mcp_call
        original_fetch = mcp_image_send.fetch_artifact_to_workspace
        mcp_image_send.mcp_call = fake_mcp_call
        mcp_image_send.fetch_artifact_to_workspace = lambda *args, **kwargs: self.fail("download should not run")
        try:
            result = mcp_image_send.local_text_to_image(
                {"prompt": "a small lamp", "room_id": "!room:example.test", "body": "preview.png"}
            )
        finally:
            mcp_image_send.mcp_call = original_mcp_call
            mcp_image_send.fetch_artifact_to_workspace = original_fetch

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["selected_artifact_ids"], ["art_one"])
        self.assertEqual(result["files"], [])
        self.assertNotIn("image_markers", result)
        self.assertNotIn("send_text", result)
        self.assertEqual(calls[-1][0], "matrix_send_image")

    def test_room_id_can_fallback_to_environment(self) -> None:
        original_env = mcp_image_send.os.environ.get("MATRIX_DEFAULT_ROOM_ID")
        mcp_image_send.os.environ["MATRIX_DEFAULT_ROOM_ID"] = "!fallback:example.test"
        try:
            self.assertEqual(mcp_image_send.room_id_from_payload({}), "!fallback:example.test")
        finally:
            if original_env is None:
                mcp_image_send.os.environ.pop("MATRIX_DEFAULT_ROOM_ID", None)
            else:
                mcp_image_send.os.environ["MATRIX_DEFAULT_ROOM_ID"] = original_env

    def test_missing_room_id_returns_structured_error(self) -> None:
        original_env = mcp_image_send.os.environ.get("MATRIX_DEFAULT_ROOM_ID")
        mcp_image_send.os.environ.pop("MATRIX_DEFAULT_ROOM_ID", None)
        try:
            with self.assertRaises(mcp_image_send.SkillError) as raised:
                mcp_image_send.room_id_from_payload({})
        finally:
            if original_env is not None:
                mcp_image_send.os.environ["MATRIX_DEFAULT_ROOM_ID"] = original_env

        self.assertEqual(raised.exception.stage, "parse_args")
        self.assertEqual(raised.exception.error_type, "missing_room_id")


class ImageEditFlowTests(unittest.TestCase):
    """remote_image_to_image against a scripted gateway."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.image = Path(folder.name) / "input.png"
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nskill-test")
        self.calls: list[str] = []

    def run_edit(self, edit_result: dict[str, Any], statuses: list[Any], **payload: Any) -> dict[str, Any]:
        def gateway(tool_name: str, arguments: dict[str, Any], *, timeout_seconds: float = 60) -> dict[str, Any]:
            self.calls.append(tool_name)
            if tool_name == "artifact_upload_image":
                return {"ok": True, "artifact": {"id": "art_input", "kind": "image"}}
            if tool_name == "image_edit":
                self.assertEqual(arguments["image_artifact_id"], "art_input")
                self.edit_timeout = timeout_seconds
                return edit_result
            if tool_name == "job_status":
                self.assertEqual(arguments, {"job_id": "job_edit"})
                status = statuses.pop(0)
                if isinstance(status, Exception):
                    raise status
                return {"ok": True, "job": {"id": "job_edit", **status}}
            if tool_name == "matrix_send_image":
                return {"ok": True, "event_id": "$event", "room_id": arguments["room_id"]}
            self.fail(f"unexpected MCP tool: {tool_name}")

        arguments = {"prompt": "watercolor", "image_path": str(self.image), "room_id": "!room:example.test", **payload}
        with patch.object(mcp_image_send, "mcp_call", gateway), patch.object(mcp_image_send.time, "sleep") as sleep:
            try:
                return mcp_image_send.remote_image_to_image(arguments)
            finally:
                self.sleeps = [call.args[0] for call in sleep.call_args_list]

    ACCEPTED = {"ok": True, "status": "accepted", "job_id": "job_edit", "job": {"id": "job_edit", "status": "running"}}
    SUCCEEDED = {"status": "succeeded", "artifact_ids": ["art_edited"]}

    def test_accepted_edit_is_polled_until_it_finishes(self) -> None:
        result = self.run_edit(self.ACCEPTED, [{"status": "running"}, {"status": "running"}, self.SUCCEEDED])
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["job_id"], "job_edit")
        self.assertEqual(result["selected_artifact_ids"], ["art_edited"])
        self.assertEqual(result["input_artifact_ids"], ["art_input"])
        self.assertEqual(self.calls, ["artifact_upload_image", "image_edit", *["job_status"] * 3, "matrix_send_image"])
        self.assertEqual(self.sleeps, [5, 5])

    def test_direct_result_from_an_older_gateway_needs_no_polling(self) -> None:
        direct = {
            "ok": True,
            "status": "succeeded",
            "job_id": "job_edit",
            "artifact": {"id": "art_edited", "kind": "image", "metadata": {"input_artifact_ids": ["art_input"]}},
            "artifacts": [{"id": "art_edited", "kind": "image"}],
        }
        result = self.run_edit(direct, [], max_wait_seconds=600)
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["job_id"], "job_edit")
        self.assertEqual(result["artifact_ids"], ["art_edited"])
        self.assertEqual(self.calls, ["artifact_upload_image", "image_edit", "matrix_send_image"])
        # The older gateway holds the request open for the whole edit.
        self.assertEqual(self.edit_timeout, 600)

    def test_brief_gateway_outage_while_polling_does_not_lose_the_edit(self) -> None:
        outage = mcp_image_send.SkillError("mcp_call", "connection refused", retryable=True)
        result = self.run_edit(self.ACCEPTED, [outage, self.SUCCEEDED])
        self.assertEqual(result["selected_artifact_ids"], ["art_edited"])

    def test_failed_edit_reports_the_reason_and_sends_nothing(self) -> None:
        failed = {"status": "failed", "error_code": "PROVIDER_TIMEOUT", "error_message": "image provider timed out"}
        with self.assertRaises(mcp_image_send.SkillError) as raised:
            self.run_edit(self.ACCEPTED, [failed])
        self.assertEqual(raised.exception.stage, "poll_job")
        self.assertIn("image provider timed out", raised.exception.message)
        self.assertNotIn("matrix_send_image", self.calls)

    def test_permanent_polling_error_stops_at_once(self) -> None:
        denied = mcp_image_send.SkillError("mcp_call", "job access denied", retryable=False)
        with self.assertRaises(mcp_image_send.SkillError):
            self.run_edit(self.ACCEPTED, [denied])
        self.assertEqual(self.calls.count("job_status"), 1)


class McpCallTimeoutTests(unittest.TestCase):
    def test_slow_response_is_a_retryable_connection_error(self) -> None:
        release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                release.wait(timeout=5)

            def log_message(self, format, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        environment = {"MCP_URL": "http://127.0.0.1:%s/mcp" % server.server_port, "MCP_GATEWAY_TOKEN": "test"}
        with patch.dict(mcp_image_send.os.environ, environment):
            with self.assertRaises(mcp_image_send.SkillError) as raised:
                mcp_image_send.mcp_call("job_status", {"job_id": "job_x"}, timeout_seconds=0.2)
        self.assertEqual(raised.exception.error_type, "mcp_connection_error")
        self.assertTrue(raised.exception.retryable)


if __name__ == "__main__":
    unittest.main()
