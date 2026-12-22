from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import patch

from core.errors import INTERNAL_ERROR, INVALID_ARGUMENT, POLICY_DENIED, RATE_LIMITED
from tools.registry import ToolDefinition
from tests.helpers import fresh_gateway, fresh_image_gateway


async def broken_handler(arguments, ctx):
    raise RuntimeError("secret traceback should not escape")


class DispatcherContractTests(unittest.TestCase):
    def test_health_check_success_has_request_id_and_no_secret_schema(self) -> None:
        services, registry, dispatcher = fresh_gateway()
        result = asyncio.run(dispatcher.dispatch("health_check"))
        self.assertTrue(result["ok"])
        self.assertTrue(result["request_id"].startswith("req_"))
        serialized_tools = str(registry.list_tools()).lower()
        self.assertNotIn("api_key", serialized_tools)
        self.assertNotIn("base_url", serialized_tools)

    def test_handler_exception_maps_to_internal_error_without_traceback(self) -> None:
        services, registry, dispatcher = fresh_gateway()
        registry.register(
            ToolDefinition(
                name="broken_tool",
                title="Broken",
                description="Raises",
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema=None,
                risk_level="low",
                handler=broken_handler,
            )
        )
        result = asyncio.run(
            dispatcher.dispatch(
                "broken_tool",
                authorization="Bearer test-host-token",
            )
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], INTERNAL_ERROR)
        self.assertNotIn("traceback", str(result).lower())
        self.assertNotIn("secret traceback", str(result).lower())

    def test_artifact_get_contract_requires_owner_or_grant(self) -> None:
        services, _, dispatcher = fresh_gateway()
        artifact = services.artifacts.create_from_bytes(
            kind="image",
            mime_type="image/png",
            extension="png",
            data=b"image",
            owner="role_default",
            source_tool="test",
        )
        denied = asyncio.run(dispatcher.dispatch("artifact_get", {"artifact_id": artifact.id}))
        self.assertFalse(denied["ok"])
        allowed = asyncio.run(
            dispatcher.dispatch(
                "artifact_get",
                {"artifact_id": artifact.id},
                authorization="Bearer test-role-token",
            )
        )
        self.assertTrue(allowed["ok"])
        self.assertEqual(allowed["artifact"]["id"], artifact.id)


class RejectedCallTests(unittest.TestCase):
    """Calls refused before their handler runs: no job, no concurrency slot, one audit event."""

    def setUp(self) -> None:
        self.services, _, self.dispatcher = fresh_image_gateway()
        self.addCleanup(self.services.close)
        self.services.config.raw["limits"].update({"max_image_jobs_global": 1, "max_image_jobs_per_caller": 1})

    def call(self, tool_name, arguments, authorization="Bearer test-host-token"):
        return asyncio.run(self.dispatcher.dispatch(tool_name, arguments, authorization=authorization))

    def occupy_slot(self) -> None:
        self.services.jobs.create(request_id="req_busy", caller_id="host_assistant", tool_name="image_edit", input_summary={})

    def job_count(self) -> int:
        return self.services.jobs.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    def only_audit(self, result):
        rows = self.services.audit.conn.execute(
            "SELECT * FROM audit_events WHERE request_id = ?", (result["request_id"],)
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "failed")
        self.assertIsNone(rows[0]["job_id"])
        self.assertIsNotNone(rows[0]["finished_at"])
        self.assertEqual(rows[0]["error_code"], result["error"]["code"])
        self.assertNotIn("job_id", result)
        return rows[0]

    def test_denied_caller_is_told_so_even_when_all_slots_are_taken(self) -> None:
        self.occupy_slot()
        result = self.call("image_edit", {"prompt": "edit", "image_artifact_id": "art_x"}, authorization=None)
        self.assertEqual(result["error"]["code"], POLICY_DENIED)
        self.assertEqual(self.job_count(), 1)
        audit = self.only_audit(result)
        self.assertEqual((audit["caller_id"], audit["policy_decision"]), ("anonymous", "deny"))

    def test_denied_call_does_not_take_a_slot(self) -> None:
        self.assertEqual(self.call("image_generate", {"prompt": "draw"}, authorization=None)["error"]["code"], POLICY_DENIED)
        self.assertEqual(self.job_count(), 0)

    def test_concurrency_refusal_is_audited(self) -> None:
        self.occupy_slot()
        result = self.call("image_generate", {"prompt": "draw"})
        self.assertEqual(result["error"]["code"], RATE_LIMITED)
        audit = self.only_audit(result)
        self.assertEqual((audit["tool_name"], audit["policy_decision"]), ("image_generate", "allow"))
        self.assertEqual(json.loads(audit["input_summary_json"])["prompt"]["prefix"], "draw")

    def test_invalid_arguments_are_audited_without_storing_raw_input(self) -> None:
        blob = "iVBORw0KGgo" * 5000
        result = self.call(
            "image_edit",
            {"prompt": "p" * 101, "size": "1x1", "quality": blob, "image_url": blob, "api_key": "sk-secret", "k" * 5000: 1},
        )
        self.assertEqual(result["error"]["code"], INVALID_ARGUMENT)
        audit = self.only_audit(result)
        self.assertEqual((audit["tool_name"], audit["policy_decision"]), ("image_edit", "not_evaluated"))
        self.assertLess(len(audit["input_summary_json"]), 1000)
        self.assertLess(len(audit["error_message"]), 200)
        self.assertNotIn("sk-secret", audit["input_summary_json"])
        summary = json.loads(audit["input_summary_json"])
        self.assertEqual(summary["size"], "1x1")
        self.assertEqual(summary["prompt"]["length"], 101)
        self.assertEqual(summary["image_url"], {"type": "str", "length": len(blob)})

    def test_non_object_arguments_are_audited(self) -> None:
        result = self.call("image_edit", ["not", "an", "object"])
        self.assertEqual(result["error"]["code"], INVALID_ARGUMENT)
        self.assertEqual(json.loads(self.only_audit(result)["input_summary_json"]), {"arguments": {"type": "list", "length": 3}})

    def test_unknown_tools_are_audited_with_a_bounded_name(self) -> None:
        for name in ("no_such_tool", "x" * 100_000, "bad\ud800name", ["list"]):
            with self.subTest(name=str(name)[:20].encode("ascii", "replace")):
                result = self.call(name, {"note": "private text"})
                self.assertEqual(result["error"]["code"], INVALID_ARGUMENT)
                audit = self.only_audit(result)
                self.assertLessEqual(len(audit["tool_name"]), 64)
                self.assertLess(len(audit["error_message"]), 100)
                self.assertNotIn("private text", audit["input_summary_json"])
                self.assertEqual(audit["caller_id"], "host_assistant")

    def test_caller_still_gets_the_error_when_it_cannot_be_audited(self) -> None:
        with patch("core.audit.AuditLogger.start", side_effect=OSError("disk full")):
            result = self.call("no_such_tool", {})
        self.assertEqual(result["error"]["code"], INVALID_ARGUMENT)


if __name__ == "__main__":
    unittest.main()
