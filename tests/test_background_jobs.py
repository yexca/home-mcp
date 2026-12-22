from __future__ import annotations

import asyncio
import json
import threading
import time
import unittest
from unittest.mock import patch

from core.background import Deadline
from core.errors import (
    ARTIFACT_FORBIDDEN,
    ARTIFACT_NOT_FOUND,
    GatewayError,
    INTERNAL_ERROR,
    INVALID_ARGUMENT,
    PROVIDER_TIMEOUT,
    PROVIDER_UNAVAILABLE,
    RATE_LIMITED,
)
from core.policy import CallerIdentity
from tests.fake_upstream import HANGING_IMAGE, OK_IMAGE, PNG_BYTES, ScriptedUpstream, json_reply
from tests.helpers import fresh_image_gateway, fresh_phase4_gateway

ADMIN = CallerIdentity("host_assistant", "admin", True)


def join_job_threads(job_id: str) -> None:
    for thread in threading.enumerate():
        if job_id in thread.name:
            thread.join(timeout=5)


class ImageEditBackgroundTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services, self.registry, self.dispatcher = fresh_image_gateway()
        self.addCleanup(self.services.close)
        self.source = self.image_artifact()

    def image_artifact(self, *, owner: str = "host_assistant", data: bytes = PNG_BYTES):
        return self.services.artifacts.create_from_bytes(
            kind="image", mime_type="image/png", extension="png", data=data, owner=owner, source_tool="test"
        )

    def upstream(self, *replies) -> ScriptedUpstream:
        upstream = ScriptedUpstream(self, list(replies))
        self.services.config.raw["modules"]["image"]["openai_compatible"]["base_url"] = upstream.url
        return upstream

    def edit(self, token: str = "test-host-token", **arguments):
        arguments = {"prompt": "edit", "image_artifact_id": self.source.id, **arguments}
        return asyncio.run(self.dispatcher.dispatch("image_edit", arguments, authorization=f"Bearer {token}"))

    def finished_job(self, job_id: str):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = self.services.jobs.get(job_id, ADMIN)
            audit = self.audit(job_id)
            if job.status in {"succeeded", "failed"} and audit["status"] != "started":
                return job, audit
            time.sleep(0.01)
        self.fail("job did not finish")

    def audit(self, job_id: str):
        return self.services.audit.conn.execute("SELECT * FROM audit_events WHERE job_id = ?", (job_id,)).fetchone()

    def test_returns_job_id_before_the_upstream_answers(self) -> None:
        upstream = self.upstream(HANGING_IMAGE)
        started = time.monotonic()
        accepted = self.edit()
        self.assertLess(time.monotonic() - started, 1)
        self.assertTrue(accepted["ok"])
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(accepted["job"], {"id": accepted["job_id"], "status": "running", "progress": 0})
        self.assertNotIn("artifact", accepted)
        self.assertEqual(self.services.jobs.get(accepted["job_id"], ADMIN).status, "running")

        upstream.release.set()
        job, audit = self.finished_job(accepted["job_id"])
        self.assertEqual(job.status, "succeeded")
        self.assertEqual(audit["status"], "succeeded")
        self.assertEqual(json.loads(audit["artifact_ids_json"]), job.artifact_ids)
        self.assertEqual(job.result_summary["artifact"]["metadata"]["input_artifact_ids"], [self.source.id])
        edited = self.services.artifacts.get(job.artifact_ids[0], ADMIN)
        self.assertEqual(edited.source_job_id, accepted["job_id"])
        path, body = upstream.requests[0]
        self.assertEqual(path, "/v1/images/edits")
        self.assertIn(PNG_BYTES, body)

    def test_total_timeout_fails_the_job_and_discards_the_late_image(self) -> None:
        upstream = self.upstream(HANGING_IMAGE)
        self.services.config.raw["modules"]["image"]["total_timeout_seconds"] = 0.2
        accepted = self.edit()
        job, audit = self.finished_job(accepted["job_id"])
        self.assertEqual((job.status, job.error_code), ("failed", PROVIDER_TIMEOUT))
        self.assertEqual((audit["status"], audit["error_code"]), ("failed", PROVIDER_TIMEOUT))

        upstream.release.set()
        join_job_threads(accepted["job_id"])
        count = self.services.artifacts.conn.execute("SELECT COUNT(*) FROM artifacts WHERE source_tool = 'image_edit'").fetchone()[0]
        self.assertEqual(count, 0)
        self.assertEqual(self.services.jobs.get(accepted["job_id"], ADMIN).status, "failed")

    def test_upstream_failure_is_recorded_and_frees_the_slot(self) -> None:
        self.upstream(json_reply(500, {}), OK_IMAGE)
        self.services.config.raw["limits"]["max_image_jobs_per_caller"] = 1
        job, audit = self.finished_job(self.edit()["job_id"])
        self.assertEqual((job.status, job.error_code), ("failed", PROVIDER_UNAVAILABLE))
        self.assertEqual((audit["status"], audit["error_code"]), ("failed", PROVIDER_UNAVAILABLE))
        self.assertEqual(self.finished_job(self.edit()["job_id"])[0].status, "succeeded")

    def test_input_problems_are_reported_before_accepting(self) -> None:
        upstream = self.upstream()
        foreign = self.image_artifact()
        missing_file = self.image_artifact()
        self.services.artifacts.safe_path(missing_file).unlink()
        cases = [
            ("bad size", "test-host-token", {"size": "1x1"}, INVALID_ARGUMENT),
            ("bad n", "test-host-token", {"n": 2}, INVALID_ARGUMENT),
            ("blank prompt", "test-host-token", {"prompt": "  "}, INVALID_ARGUMENT),
            ("missing image", "test-host-token", {"image_artifact_id": "art_missing"}, ARTIFACT_NOT_FOUND),
            ("missing file", "test-host-token", {"image_artifact_id": missing_file.id}, ARTIFACT_NOT_FOUND),
            ("other caller's image", "test-role-token", {"image_artifact_id": foreign.id}, ARTIFACT_FORBIDDEN),
            ("too large", "test-host-token", {"image_artifact_id": self.image_artifact(data=b"x" * 33).id}, INVALID_ARGUMENT),
        ]
        self.services.config.raw["policy"]["default_allow"] = True
        for name, token, arguments, code in cases:
            with self.subTest(name=name):
                result = self.edit(token, **arguments)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], code)
        self.assertEqual(upstream.requests, [])

    def test_worker_that_cannot_open_the_database_still_fails_the_job(self) -> None:
        self.upstream(OK_IMAGE)
        with patch("core.background.connect_database", side_effect=OSError("disk")):
            job, audit = self.finished_job(self.edit()["job_id"])
        self.assertEqual((job.status, job.error_code), ("failed", INTERNAL_ERROR))
        self.assertEqual(audit["status"], "failed")

    def test_thread_start_failure_fails_the_call_and_the_job(self) -> None:
        self.services.config.raw["limits"]["image_jobs_per_caller_per_day"] = 1
        with patch("core.background.threading.Thread.start", side_effect=RuntimeError("can't start new thread")):
            result = self.edit()
        self.assertEqual(result["error"]["code"], INTERNAL_ERROR)
        self.assertEqual(self.services.jobs.get(result["job_id"], ADMIN).status, "failed")
        self.upstream(OK_IMAGE)
        self.assertEqual(self.edit()["status"], "accepted")

    def test_second_edit_is_refused_while_one_is_running(self) -> None:
        upstream = self.upstream(HANGING_IMAGE)
        self.services.config.raw["limits"]["max_image_jobs_per_caller"] = 1
        accepted = self.edit()
        self.assertEqual(self.edit()["error"]["code"], RATE_LIMITED)
        upstream.release.set()
        self.assertEqual(self.finished_job(accepted["job_id"])[0].status, "succeeded")

    def test_description_tells_clients_to_poll(self) -> None:
        description = self.registry.get("image_edit").description
        self.assertIn("job_id", description)
        self.assertIn("job_status", description)


class DeadlineTests(unittest.TestCase):
    def test_close_waits_for_a_save_in_progress_and_blocks_later_ones(self) -> None:
        deadline = Deadline(60)
        saving, finish, order = threading.Event(), threading.Event(), []

        def save() -> None:
            with deadline.saving():
                saving.set()
                finish.wait(timeout=5)
                order.append("saved")

        def close() -> None:
            deadline.close()
            order.append("closed")

        saver, closer = threading.Thread(target=save), threading.Thread(target=close)
        saver.start()
        self.assertTrue(saving.wait(timeout=5))
        closer.start()
        finish.set()
        saver.join(timeout=5)
        closer.join(timeout=5)
        self.assertEqual(order, ["saved", "closed"])
        with self.assertRaises(GatewayError) as late, deadline.saving():
            pass
        self.assertEqual(late.exception.code, PROVIDER_TIMEOUT)


class TTSBackgroundTests(unittest.TestCase):
    def test_audio_that_arrives_after_the_timeout_leaves_no_file(self) -> None:
        services, _, dispatcher = fresh_phase4_gateway()
        self.addCleanup(services.close)
        upstream = ScriptedUpstream(self, [("hang", (200, "audio/wav", b"late"))])
        tts = services.config.raw["modules"]["tts"]
        tts.update({"provider": "local_http", "total_timeout_seconds": 0.2})
        tts["local_http"]["url"] = upstream.url
        accepted = asyncio.run(dispatcher.dispatch("tts_synthesize", {"text": "hi"}, authorization="Bearer test-host-token"))
        deadline = time.monotonic() + 5
        while services.jobs.get(accepted["job_id"], ADMIN).status == "running" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(services.jobs.get(accepted["job_id"], ADMIN).error_code, PROVIDER_TIMEOUT)

        upstream.release.set()
        join_job_threads(accepted["job_id"])
        self.assertEqual([path for path in services.artifacts.root.rglob("*.wav")], [])


if __name__ == "__main__":
    unittest.main()
