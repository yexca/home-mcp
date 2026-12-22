from __future__ import annotations

import asyncio
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path

from tests.helpers import fresh_image_gateway

SCRIPT_PATH = Path("skills/home-mcp-ops/scripts/gateway_db.py")


class HomeMcpOpsSkillTests(unittest.TestCase):
    """Runs the skill's script beside a gateway that has the database open, as `docker exec` does."""

    def setUp(self) -> None:
        self.services, _, self.dispatcher = fresh_image_gateway()
        self.addCleanup(self.services.close)
        self.database = Path(self.services.config.database["path"])

    def run_script(self, *arguments: str) -> tuple[int, str]:
        # Through stdin, the way it reaches a container that does not hold the skill.
        completed = subprocess.run(
            [sys.executable, "-", *arguments, f"--db={self.database}"],
            input=SCRIPT_PATH.read_bytes(),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(completed.stderr, b"")
        return completed.returncode, completed.stdout.decode("utf-8")

    def test_jobs_reports_unfinished_jobs_only(self) -> None:
        jobs = [
            self.services.jobs.create(request_id="req_1", caller_id="host_assistant", tool_name="image_generate", input_summary={})
            for _ in range(2)
        ]
        self.services.jobs.mark_failed(jobs[0].id, "INTERNAL_ERROR", "failed")
        code, output = self.run_script("jobs")
        self.assertEqual(code, 1)
        self.assertIn(jobs[1].id, output)
        self.assertNotIn(jobs[0].id, output)

        self.services.jobs.mark_succeeded(jobs[1].id, {})
        self.assertEqual(self.run_script("jobs"), (0, f"0 unfinished{chr(13) if sys.platform == 'win32' else ''}\n"))

    def test_failures_hide_the_prompt(self) -> None:
        for prompt in ("first secret prompt", "second secret prompt"):
            asyncio.run(self.dispatcher.dispatch("image_generate", {"prompt": prompt}))
        code, output = self.run_script("failures", "1")
        self.assertEqual(code, 0)
        self.assertIn("image_generate  anonymous  POLICY_DENIED: anonymous caller is not allowed for this tool", output)
        self.assertIn("1 shown", output)
        self.assertNotIn("secret", output)

    def test_backup_is_complete_and_separate(self) -> None:
        artifact = self.services.artifacts.create_from_bytes(
            kind="image", mime_type="image/png", extension="png", data=b"image",
            owner=self.services.policy.resolve_caller("Bearer test-host-token"), source_tool="test",
        )
        code, output = self.run_script("backup")
        self.assertEqual(code, 0, output)
        self.assertIn("integrity ok, 1 artifacts, saved settings: yes", output)
        folder = self.database.parent / "backups"
        backup, = folder.iterdir()
        with closing(sqlite3.connect(backup)) as copy:
            self.assertEqual(copy.execute("SELECT id FROM artifacts").fetchall(), [(artifact.id,)])

    def test_wrong_usage_reads_nothing(self) -> None:
        for arguments in ((), ("job",), ("jobs", "1"), ("failures", "all"), ("failures", "1", "2")):
            code, output = self.run_script(*arguments)
            self.assertEqual(code, 2, arguments)
            self.assertIn("Commands:", output)


if __name__ == "__main__":
    unittest.main()
