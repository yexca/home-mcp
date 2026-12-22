from __future__ import annotations

import contextlib
import io
import os
import threading
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import yaml

from app import main as app_main
from app.config import Settings
from core.artifact_cleanup import ArtifactCleaner
from core.artifacts import Artifact, ArtifactStore
from core.db import connect_database
from core.errors import ARTIFACT_NOT_FOUND, GatewayError
from core.policy import CallerIdentity
from core.time import utc_now
from tests.helpers import fresh_gateway

OWNER = CallerIdentity("role_default", "role_play")


def cleanup_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "artifact-cleanup"]


class ArtifactCleanupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services, _, _ = fresh_gateway()
        self.addCleanup(self.services.close)
        self.cleaner = ArtifactCleaner(lambda: self.services.artifacts)

    def configure(self, value: object) -> None:
        """Apply the switch the way saving settings does: with a new Settings object."""
        raw = deepcopy(self.services.config.raw)
        raw["artifacts"]["cleanup_enabled"] = value
        self.services.apply_runtime(self.services.prepare_runtime(Settings(raw)))

    def create(self, *, expired_for: timedelta | None = None, storage_path: str | None = None) -> Artifact:
        artifact = self.services.artifacts.create_from_bytes(
            kind="image", mime_type="image/png", extension="png", data=b"12345", owner=OWNER, source_tool="test"
        )
        with self.services.artifacts.conn as conn:
            if expired_for is not None:
                expires_at = (utc_now() - expired_for).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                conn.execute("UPDATE artifacts SET expires_at = ? WHERE id = ?", (expires_at, artifact.id))
            if storage_path is not None:
                conn.execute("UPDATE artifacts SET storage_path = ? WHERE id = ?", (storage_path, artifact.id))
        return artifact

    def path(self, artifact: Artifact) -> Path:
        return self.services.artifacts.root / artifact.storage_path

    def deleted_at(self, artifact: Artifact) -> str | None:
        row = self.services.artifacts.conn.execute("SELECT deleted_at FROM artifacts WHERE id = ?", (artifact.id,)).fetchone()
        self.assertIsNotNone(row, "the database record must be kept")
        return row["deleted_at"]

    def test_default_configuration_is_off(self) -> None:
        shipped = yaml.safe_load(Path("config/config.main.yaml").read_text(encoding="utf-8"))
        self.assertIs(shipped["artifacts"]["cleanup_enabled"], False)
        self.assertIs(self.services.config.artifacts["cleanup_enabled"], False)

    def test_nothing_is_deleted_unless_the_switch_is_boolean_true(self) -> None:
        artifact = self.create(expired_for=timedelta(days=100))
        self.services.config.raw["artifacts"].pop("cleanup_enabled")
        self.cleaner.run_once()
        self.assertTrue(self.path(artifact).is_file())
        for value in (False, None, 0, 1, "", "false", "true", "${CLEANUP}"):
            with self.subTest(value=value):
                self.configure(value)
                self.assertEqual(self.cleaner.run_once().deleted, 0)
                self.assertTrue(self.path(artifact).is_file())
                self.assertIsNone(self.deleted_at(artifact))

    def test_enabled_deletes_expired_files_and_keeps_records(self) -> None:
        expired = [self.create(expired_for=timedelta(days=days)) for days in (1, 40)]
        current = self.create()
        self.configure(True)

        result = self.cleaner.run_once()

        self.assertEqual((result.deleted, result.missing, result.freed_bytes, result.failed), (2, 0, 10, {}))
        for artifact in expired:
            self.assertFalse(self.path(artifact).exists())
            self.assertIsNotNone(self.deleted_at(artifact))
            with self.assertRaises(GatewayError) as gone:
                self.services.artifacts.get(artifact.id, OWNER)
            self.assertEqual(gone.exception.code, ARTIFACT_NOT_FOUND)
        self.assertEqual(self.services.artifacts.get(current.id, OWNER).id, current.id)
        self.assertEqual(self.path(current).read_bytes(), b"12345")
        self.assertIsNone(self.deleted_at(current))
        self.assertEqual(self.cleaner.run_once().deleted, 0)

    def test_recently_expired_files_wait_for_the_grace_period(self) -> None:
        recent = self.create(expired_for=timedelta(minutes=55))
        old = self.create(expired_for=timedelta(minutes=65))
        self.configure(True)
        self.assertEqual(self.cleaner.run_once().deleted, 1)
        self.assertTrue(self.path(recent).is_file())
        self.assertIsNone(self.deleted_at(recent))
        self.assertFalse(self.path(old).exists())

    def test_switch_applies_without_a_new_cleaner(self) -> None:
        first = self.create(expired_for=timedelta(days=1))
        self.assertEqual(self.cleaner.run_once().deleted, 0)
        self.configure(True)
        self.assertEqual(self.cleaner.run_once().deleted, 1)
        self.assertFalse(self.path(first).exists())
        second = self.create(expired_for=timedelta(days=1))
        self.configure(False)
        self.assertEqual(self.cleaner.run_once().deleted, 0)
        self.assertTrue(self.path(second).is_file())

    def test_switching_off_stops_a_running_round_at_the_next_batch(self) -> None:
        for _ in range(6):
            self.create(expired_for=timedelta(days=1))
        self.configure(True)
        delete_file = ArtifactStore.delete_file

        def switch_off_then_delete(store: ArtifactStore, artifact: Artifact) -> bool:
            self.configure(False)
            return delete_file(store, artifact)

        with patch("core.artifact_cleanup.CLEANUP_BATCH_SIZE", 2), patch.object(ArtifactStore, "delete_file", switch_off_then_delete):
            self.assertEqual(self.cleaner.run_once().deleted, 2)
        self.assertEqual(self.services.artifacts.expired_totals(), (4, 20))

    def test_only_stored_files_inside_the_root_can_be_deleted(self) -> None:
        root = self.services.artifacts.root
        outside = root.parent / f"{root.name}-outside.txt"
        outside.write_text("keep", encoding="utf-8")
        self.addCleanup(outside.unlink)
        (root / "images" / "folder").mkdir(parents=True)
        (root / "notes.txt").write_text("keep", encoding="utf-8")
        unsafe = {
            "parent": f"../{outside.name}",
            "absolute": str(outside),
            "database": "metadata.sqlite3",
            "root file": "notes.txt",
            "directory": "images/folder",
            "root": "",
        }
        refused = {name: self.create(expired_for=timedelta(days=1), storage_path=path) for name, path in unsafe.items()}
        normal = self.create(expired_for=timedelta(days=1))
        self.configure(True)

        result = self.cleaner.run_once()

        self.assertEqual(set(result.failed), {artifact.id for artifact in refused.values()})
        self.assertEqual((result.deleted, result.missing), (1, 0))
        self.assertFalse(self.path(normal).exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")
        self.assertTrue((root / "metadata.sqlite3").is_file())
        self.assertTrue((root / "notes.txt").is_file())
        self.assertTrue((root / "images" / "folder").is_dir())
        for name, artifact in refused.items():
            with self.subTest(name=name):
                self.assertIsNone(self.deleted_at(artifact))

    def test_links_are_not_followed(self) -> None:
        target = self.create()
        link = self.services.artifacts.root / "images" / "link.png"
        broken = self.services.artifacts.root / "images" / "broken.png"
        try:
            os.symlink(self.path(target), link)
            os.symlink(self.services.artifacts.root / "images" / "nowhere.png", broken)
        except OSError:
            self.skipTest("symbolic links are not available")  # Windows without developer mode
        linked = [self.create(expired_for=timedelta(days=1), storage_path=f"images/{path.name}") for path in (link, broken)]
        self.configure(True)
        self.assertEqual(set(self.cleaner.run_once().failed), {artifact.id for artifact in linked})
        self.assertTrue(self.path(target).is_file())
        self.assertIsNone(self.deleted_at(linked[1]))

    def test_missing_files_are_marked(self) -> None:
        artifact = self.create(expired_for=timedelta(days=1))
        self.path(artifact).unlink()
        self.configure(True)
        result = self.cleaner.run_once()
        self.assertEqual((result.deleted, result.missing, result.failed), (0, 1, {}))
        self.assertIsNotNone(self.deleted_at(artifact))

    def test_one_failing_file_is_retried_and_does_not_block_other_batches(self) -> None:
        artifacts = [self.create(expired_for=timedelta(days=1)) for _ in range(7)]
        blocked = min(artifacts, key=lambda artifact: artifact.id)
        self.configure(True)
        unlink = Path.unlink

        def refuse_blocked(path: Path, *args: object, **kwargs: object) -> None:
            if path.name == blocked.filename:
                raise PermissionError("in use")
            unlink(path, *args, **kwargs)

        with patch("core.artifact_cleanup.CLEANUP_BATCH_SIZE", 2), patch.object(Path, "unlink", refuse_blocked):
            result = self.cleaner.run_once()
        self.assertEqual(result.deleted, 6)
        self.assertEqual(list(result.failed), [blocked.id])
        self.assertTrue(self.path(blocked).is_file())
        self.assertIsNone(self.deleted_at(blocked))
        self.assertEqual(self.cleaner.run_once().deleted, 1)
        self.assertFalse(self.path(blocked).exists())

    def test_other_connections_can_write_while_files_are_deleted(self) -> None:
        for _ in range(3):
            self.create(expired_for=timedelta(days=1))
        self.configure(True)
        other = connect_database(self.services.config.database["path"], busy_timeout_ms=0)
        self.addCleanup(other.close)
        delete_file = ArtifactStore.delete_file

        def write_then_delete(store: ArtifactStore, artifact: Artifact) -> bool:
            with other:
                other.execute("BEGIN IMMEDIATE")
            return delete_file(store, artifact)

        with patch.object(ArtifactStore, "delete_file", write_then_delete):
            result = self.cleaner.run_once()
        self.assertEqual((result.deleted, result.failed), (3, {}))

    def test_disabled_backlog_is_logged_on_one_line_without_deleting(self) -> None:
        artifacts = [self.create(expired_for=timedelta(days=1)) for _ in range(2)]
        self.create()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.cleaner.log_backlog_if_disabled()
        self.assertEqual(len(output.getvalue().splitlines()), 1)
        self.assertIn("2 expired files, 0.0 MB, nothing deleted", output.getvalue())
        self.assertTrue(all(self.path(artifact).is_file() for artifact in artifacts))
        self.configure(True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.cleaner.log_backlog_if_disabled()
        self.assertEqual(output.getvalue(), "")

    def test_repeated_failures_are_logged_once(self) -> None:
        self.create(expired_for=timedelta(days=1), storage_path="metadata.sqlite3")
        self.configure(True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.cleaner._clean_and_log()
            self.cleaner._clean_and_log()
        self.assertEqual(output.getvalue().count("could not delete 1 files"), 1)

    def test_thread_survives_a_failed_round_and_stops_with_main(self) -> None:
        self.assertEqual(cleanup_threads(), [], "build_services must not start the cleaner")
        artifact = self.create(expired_for=timedelta(days=1))
        self.configure(True)
        services, deleted = self.services, threading.Event()
        list_expired, mark_deleted = ArtifactStore.list_expired, ArtifactStore.mark_deleted
        attempts = []

        def fail_first(store: ArtifactStore, *args: object, **kwargs: object) -> list[Artifact]:
            attempts.append(None)
            if len(attempts) == 1:
                raise RuntimeError("database unavailable")
            return list_expired(store, *args, **kwargs)

        def mark(store: ArtifactStore, artifact_ids: list[str]) -> None:
            mark_deleted(store, artifact_ids)
            deleted.set()

        class FakeServer:
            server_address = ("127.0.0.1", 0)

            def serve_forever(self) -> None:
                if not deleted.wait(5):
                    raise AssertionError("cleanup did not run")

            def server_close(self) -> None:
                pass

        output = io.StringIO()
        with (
            patch.object(app_main, "build_services", return_value=(services, None, None)),
            patch.object(app_main, "create_http_server", return_value=FakeServer()),
            patch("core.artifact_cleanup.CLEANUP_INTERVAL_SECONDS", 0.01),
            patch.object(ArtifactStore, "list_expired", fail_first),
            patch.object(ArtifactStore, "mark_deleted", mark),
            contextlib.redirect_stdout(output),
        ):
            app_main.main()

        self.assertIn("round failed, will retry: RuntimeError", output.getvalue())
        self.assertFalse(self.path(artifact).exists())
        self.assertEqual(cleanup_threads(), [])


if __name__ == "__main__":
    unittest.main()
