from __future__ import annotations

import sqlite3
from collections import deque
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Any

from core.time import utc_now_iso

SCHEMA_VERSION = 2

# Only reached when a thread leaves a transaction open: waiters then fail instead of hanging forever.
CONNECTION_WAIT_SECONDS = 60

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "phase_1_core",
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
          version INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS artifacts (
          id TEXT PRIMARY KEY,
          kind TEXT NOT NULL,
          mime_type TEXT NOT NULL,
          filename TEXT NOT NULL,
          storage_path TEXT NOT NULL,
          size_bytes INTEGER NOT NULL,
          sha256 TEXT NOT NULL,
          owner_caller_id TEXT NOT NULL,
          source_tool TEXT NOT NULL,
          source_job_id TEXT,
          created_at TEXT NOT NULL,
          expires_at TEXT,
          deleted_at TEXT,
          metadata_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_artifacts_owner_created
          ON artifacts(owner_caller_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_artifacts_source_job
          ON artifacts(source_job_id);

        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY,
          request_id TEXT NOT NULL,
          caller_id TEXT NOT NULL,
          tool_name TEXT NOT NULL,
          status TEXT NOT NULL,
          progress REAL NOT NULL DEFAULT 0,
          input_summary_json TEXT NOT NULL DEFAULT '{}',
          result_summary_json TEXT,
          error_code TEXT,
          error_message TEXT,
          artifact_ids_json TEXT NOT NULL DEFAULT '[]',
          created_at TEXT NOT NULL,
          started_at TEXT,
          updated_at TEXT NOT NULL,
          finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_caller_created
          ON jobs(caller_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_status_updated
          ON jobs(status, updated_at);

        CREATE TABLE IF NOT EXISTS audit_events (
          id TEXT PRIMARY KEY,
          request_id TEXT NOT NULL,
          job_id TEXT,
          caller_id TEXT NOT NULL,
          tool_name TEXT NOT NULL,
          risk_level TEXT NOT NULL,
          input_summary_json TEXT NOT NULL DEFAULT '{}',
          policy_decision TEXT,
          status TEXT NOT NULL,
          artifact_ids_json TEXT NOT NULL DEFAULT '[]',
          error_code TEXT,
          error_message TEXT,
          started_at TEXT NOT NULL,
          finished_at TEXT,
          duration_ms INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_audit_request
          ON audit_events(request_id);
        CREATE INDEX IF NOT EXISTS idx_audit_caller_started
          ON audit_events(caller_id, started_at);

        CREATE TABLE IF NOT EXISTS caller_artifact_grants (
          artifact_id TEXT NOT NULL,
          caller_id TEXT NOT NULL,
          permission TEXT NOT NULL,
          created_at TEXT NOT NULL,
          expires_at TEXT,
          PRIMARY KEY (artifact_id, caller_id, permission),
          FOREIGN KEY (artifact_id) REFERENCES artifacts(id)
        );
        """,
    ),
    (
        2,
        "management_and_llm",
        """
        CREATE TABLE IF NOT EXISTS management_config (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          config_json TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS llm_providers (
          id TEXT PRIMARY KEY,
          name TEXT NOT NULL,
          base_url TEXT NOT NULL,
          api_key TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS llm_models (
          id TEXT PRIMARY KEY,
          provider_id TEXT NOT NULL REFERENCES llm_providers(id) ON DELETE CASCADE,
          model_id TEXT NOT NULL,
          tags_json TEXT NOT NULL DEFAULT '[]',
          UNIQUE(provider_id, model_id)
        );
        """,
    ),
]


class SerializedConnection(sqlite3.Connection):
    """A connection that request threads can share.

    One thread at a time uses the connection. A thread keeps it for a whole `with conn:` block and,
    outside one, from the statement that opens a transaction until `commit()` or `rollback()`.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._lock = RLock()
        self._holds_transaction = False
        self._closed = False
        super().__init__(*args, **kwargs)

    def _acquire(self) -> None:
        if not self._lock.acquire(timeout=CONNECTION_WAIT_SECONDS):
            raise sqlite3.OperationalError("database is locked by another thread")

    def _release(self) -> None:
        """Give back one lock level, keeping an extra level for as long as a transaction is open."""
        try:
            in_transaction = not self._closed and self.in_transaction
            if in_transaction and not self._holds_transaction:
                self._lock.acquire()
                self._holds_transaction = True
            elif self._holds_transaction and not in_transaction:
                self._holds_transaction = False
                self._lock.release()
        finally:
            self._lock.release()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        self._acquire()
        try:
            yield
        finally:
            self._release()

    def __enter__(self) -> SerializedConnection:
        self._acquire()
        try:
            return super().__enter__()
        except BaseException:
            self._release()
            raise

    def __exit__(self, *exc_info: Any) -> bool:
        try:
            return super().__exit__(*exc_info)
        finally:
            self._release()

    def cursor(self, factory: type[sqlite3.Cursor] | None = None) -> sqlite3.Cursor:
        return super().cursor(factory or BufferedCursor)

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql: str, parameters: Iterable[Any], /) -> sqlite3.Cursor:
        return self.cursor().executemany(sql, parameters)

    def executescript(self, script: str, /) -> sqlite3.Cursor:
        return self.cursor().executescript(script)

    def commit(self) -> None:
        with self.exclusive():
            super().commit()

    def rollback(self) -> None:
        with self.exclusive():
            super().rollback()

    def backup(self, target: sqlite3.Connection, **kwargs: Any) -> None:
        with self.exclusive():
            super().backup(target, **kwargs)

    def close(self) -> None:
        with self.exclusive():
            super().close()
            self._closed = True


class BufferedCursor(sqlite3.Cursor):
    """Reads all rows before releasing the connection.

    SQLite steps through a result lazily and caches statements per connection, so rows fetched
    after the lock is gone could be consumed or reset by another thread running the same query.
    """

    def __init__(self, connection: SerializedConnection) -> None:
        super().__init__(connection)
        self._rows: deque[Any] = deque()

    def _run(self, method: Any, *args: Any) -> BufferedCursor:
        with self.connection.exclusive():
            self._rows.clear()
            method(*args)
            if self.description is not None:
                self._rows.extend(super().fetchall())
        return self

    def execute(self, sql: str, parameters: Any = (), /) -> BufferedCursor:
        return self._run(super().execute, sql, parameters)

    def executemany(self, sql: str, parameters: Iterable[Any], /) -> BufferedCursor:
        return self._run(super().executemany, sql, parameters)

    def executescript(self, script: str, /) -> BufferedCursor:
        return self._run(super().executescript, script)

    def fetchone(self) -> Any:
        return self._rows.popleft() if self._rows else None

    def fetchmany(self, size: int | None = None) -> list[Any]:
        count = self.arraysize if size is None else size
        return [self._rows.popleft() for _ in range(min(count, len(self._rows)))]

    def fetchall(self) -> list[Any]:
        rows = list(self._rows)
        self._rows.clear()
        return rows

    def __iter__(self) -> BufferedCursor:
        return self

    def __next__(self) -> Any:
        if not self._rows:
            raise StopIteration
        return self._rows.popleft()


def connect_database(path: str, *, wal: bool = True, busy_timeout_ms: int = 5000) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, factory=SerializedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
    conn.execute("PRAGMA foreign_keys = ON")
    if wal:
        conn.execute("PRAGMA journal_mode = WAL")
    run_migrations(conn)
    return conn


def run_migrations(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    applied = {
        row["version"]
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    for version, name, ddl in MIGRATIONS:
        if version in applied:
            continue
        with conn:
            conn.executescript(ddl)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
                (version, name, utc_now_iso()),
            )
