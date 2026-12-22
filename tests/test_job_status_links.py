from __future__ import annotations

import asyncio
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from core.artifacts import artifact_download_signature_valid
from core.errors import ARTIFACT_FORBIDDEN
from tests.helpers import fresh_gateway

STALE = "http://old-host/artifacts/x?expires=1&signature=stale"


class JobStatusLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services, _, self.dispatcher = fresh_gateway()
        self.addCleanup(self.services.close)

    def artifact(self, owner: str = "role_default"):
        return self.services.artifacts.create_from_bytes(
            kind="image", mime_type="image/png", extension="png", data=b"image", owner=owner, source_tool="test"
        )

    def finished_job(self, *artifacts):
        job = self.services.jobs.create(request_id="req", caller_id="role_default", tool_name="image_edit", input_summary={})
        items = [artifact.to_metadata(download_url=STALE) for artifact in artifacts]
        self.services.jobs.mark_succeeded(
            job.id, {"status": "succeeded", "artifact": items[0], "artifacts": items}, [item["id"] for item in items]
        )
        return job.id

    def status(self, job_id: str, token: str = "test-role-token"):
        return asyncio.run(
            self.dispatcher.dispatch(
                "job_status",
                {"job_id": job_id},
                authorization=f"Bearer {token}",
                metadata={"request_base_url": "http://gateway.test"},
            )
        )

    def assert_link_valid_at(self, item, now: float) -> None:
        parsed = urlparse(item["download_url"])
        self.assertEqual((parsed.netloc, parsed.path), ("gateway.test", f"/artifacts/{item['id']}"))
        query = parse_qs(parsed.query)
        with patch("core.artifacts.time.time", return_value=now):
            self.assertTrue(
                artifact_download_signature_valid(self.services.config, item["id"], query["expires"][0], query["signature"][0])
            )

    def test_links_are_signed_for_the_time_of_the_query(self) -> None:
        first, second = self.artifact(), self.artifact()
        job_id = self.finished_job(first, second)
        later = time.time() + 3600
        with patch("core.artifacts.time.time", return_value=later):
            summary = self.status(job_id)["job"]["result_summary"]
        self.assertEqual(summary["artifact"]["id"], first.id)
        self.assertEqual([item["id"] for item in summary["artifacts"]], [first.id, second.id])
        for item in (summary["artifact"], *summary["artifacts"]):
            self.assert_link_valid_at(item, later + 60)

    def test_expired_deleted_and_missing_files_lose_their_link_only(self) -> None:
        kept, expired, deleted, missing = (self.artifact() for _ in range(4))
        job_id = self.finished_job(expired, kept, deleted, missing)
        with self.services.artifacts.conn as conn:
            conn.execute("UPDATE artifacts SET expires_at = '2000-01-01T00:00:00.000Z' WHERE id = ?", (expired.id,))
            conn.execute("UPDATE artifacts SET deleted_at = '2000-01-01T00:00:00.000Z' WHERE id = ?", (deleted.id,))
        self.services.artifacts.safe_path(missing).unlink()

        result = self.status(job_id)
        self.assertTrue(result["ok"])
        summary = result["job"]["result_summary"]
        self.assertNotIn("download_url", summary["artifact"])
        self.assertEqual(summary["artifact"]["sha256"], expired.sha256)
        self.assertEqual([item["id"] for item in summary["artifacts"] if "download_url" in item], [kept.id])

    def test_link_requires_read_access_to_the_artifact(self) -> None:
        job_id = self.finished_job(self.artifact(owner="host_assistant"))
        summary = self.status(job_id)["job"]["result_summary"]
        self.assertNotIn("download_url", summary["artifact"])
        self.assertNotIn(STALE, str(summary))
        # An admin with shared read access may open both the job and the artifact.
        self.assertIn("download_url", self.status(job_id, "test-host-token")["job"]["result_summary"]["artifact"])

    def test_jobs_without_artifacts_are_unchanged(self) -> None:
        job = self.services.jobs.create(request_id="req", caller_id="role_default", tool_name="tts_synthesize", input_summary={})
        self.assertIsNone(self.status(job.id)["job"]["result_summary"])
        self.services.jobs.mark_succeeded(job.id, {"provider": "mock", "artifact": None}, [])
        self.assertEqual(self.status(job.id)["job"]["result_summary"], {"provider": "mock", "artifact": None})
        other = self.services.jobs.create(request_id="req", caller_id="host_assistant", tool_name="image_edit", input_summary={})
        self.assertEqual(self.status(other.id)["error"]["code"], ARTIFACT_FORBIDDEN)


if __name__ == "__main__":
    unittest.main()
