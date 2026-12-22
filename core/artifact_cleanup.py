from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from app.config import Settings
from core.artifacts import ArtifactStore
from core.time import parse_iso, utc_now

CLEANUP_INTERVAL_SECONDS = 600
CLEANUP_BATCH_SIZE = 100
# A job may have opened an artifact just before it expired; leave it time to finish reading.
CLEANUP_GRACE = timedelta(hours=1)


@dataclass(slots=True)
class CleanupResult:
    deleted: int = 0
    missing: int = 0
    freed_bytes: int = 0
    failed: dict[str, str] = field(default_factory=dict)


def cleanup_enabled(settings: Settings) -> bool:
    """Deleting is irreversible, so only a real boolean `true` turns it on."""
    return settings.artifacts.get("cleanup_enabled", False) is True


class ArtifactCleaner:
    """Periodically deletes the files of expired artifacts while `artifacts.cleanup_enabled` is true."""

    def __init__(self, get_store: Callable[[], ArtifactStore]) -> None:
        # Saving settings replaces the store, so ask for the current one instead of keeping a reference.
        self._get_store = get_store
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._reported_failures: set[str] = set()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="artifact-cleanup", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def run_once(self) -> CleanupResult:
        result = CleanupResult()
        cutoff = utc_now() - CLEANUP_GRACE
        last_id = ""
        while not self._stop.is_set():
            store = self._get_store()
            if not cleanup_enabled(store.settings):
                break
            batch = store.list_expired(cutoff, after_id=last_id, limit=CLEANUP_BATCH_SIZE)
            if not batch:
                break
            last_id = batch[-1].id
            gone: list[str] = []
            for artifact in batch:
                try:
                    expires_at = parse_iso(artifact.expires_at)
                    if expires_at is None or expires_at > cutoff:
                        continue
                    if store.delete_file(artifact):
                        result.deleted += 1
                        result.freed_bytes += artifact.size_bytes
                    else:
                        result.missing += 1
                    gone.append(artifact.id)
                except Exception as exc:  # One bad file must not stop the others.
                    result.failed[artifact.id] = f"{type(exc).__name__}: {exc}"
            # Files go first: after a crash in between, the next round finds them missing and marks them.
            store.mark_deleted(gone)
        return result

    def log_backlog_if_disabled(self) -> None:
        store = self._get_store()
        if cleanup_enabled(store.settings):
            return
        count, size_bytes = store.expired_totals()
        _log(f"off (artifacts.cleanup_enabled); {count} expired files, {_megabytes(size_bytes)}, nothing deleted")

    def _run(self) -> None:
        self._guarded(self.log_backlog_if_disabled)
        while not self._stop.is_set():
            self._guarded(self._clean_and_log)
            self._stop.wait(CLEANUP_INTERVAL_SECONDS)

    def _guarded(self, action: Callable[[], None]) -> None:
        try:
            action()
        except Exception as exc:
            if not self._stop.is_set():
                _log(f"round failed, will retry: {type(exc).__name__}: {exc}")

    def _clean_and_log(self) -> None:
        result = self.run_once()
        if result.deleted or result.missing:
            _log(f"deleted {result.deleted} expired files, {_megabytes(result.freed_bytes)}; {result.missing} were already missing")
        # A file that keeps failing is retried every round but reported once.
        new_failures = [artifact_id for artifact_id in result.failed if artifact_id not in self._reported_failures]
        if new_failures:
            self._reported_failures.update(new_failures)
            _log(f"could not delete {len(new_failures)} files, first {new_failures[0]}: {result.failed[new_failures[0]]}")


def _megabytes(size_bytes: int) -> str:
    return f"{size_bytes / 1_000_000:.1f} MB"


def _log(message: str) -> None:
    print(f"artifact cleanup: {message}", flush=True)
