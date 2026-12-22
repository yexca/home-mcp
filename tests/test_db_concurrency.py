from __future__ import annotations

import asyncio
import base64
import sqlite3
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path

from core.db import connect_database
from core.jobs import JobManager
from tests.helpers import fresh_gateway

HOST_TOKEN = "Bearer test-host-token"
PNG_B64 = base64.b64encode(b"\x89PNG\r\n\x1a\nconcurrency-test-image").decode("ascii")


def run_in_threads(count: int, target) -> None:
    """Start `count` threads together and re-raise the first unexpected failure."""
    barrier = threading.Barrier(count)
    failures: list[BaseException] = []

    def body(index: int) -> None:
        barrier.wait()
        try:
            target(index)
        except BaseException as exc:  # noqa: BLE001 - reported on the test thread
            failures.append(exc)

    threads = [threading.Thread(target=body, args=(index,), daemon=True) for index in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=50)
    if any(thread.is_alive() for thread in threads):
        raise AssertionError("worker threads did not finish")
    if failures:
        raise failures[0]


class GatewayConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.services, _, self.dispatcher = fresh_gateway()
        self.addCleanup(self.services.close)

    def dispatch_many(self, threads: int, calls: int, tool: str, arguments: dict) -> Counter:
        outcomes: Counter = Counter()
        lock = threading.Lock()

        def worker(_: int) -> None:
            for _ in range(calls):
                try:
                    result = asyncio.run(self.dispatcher.dispatch(tool, arguments, authorization=HOST_TOKEN))
                    outcome = "ok" if result["ok"] else result["error"]["code"]
                except Exception as exc:  # noqa: BLE001 - counted as an outcome
                    outcome = f"{type(exc).__name__}: {exc}"
                with lock:
                    outcomes[outcome] += 1

        run_in_threads(threads, worker)
        return outcomes

    def count(self, sql: str) -> int:
        return self.services.management.conn.execute(sql).fetchone()[0]

    def test_four_threads_polling_job_status_never_fail(self) -> None:
        job = self.services.jobs.create(
            request_id="req_poll", caller_id="host_assistant", tool_name="health_check", input_summary={}
        )
        outcomes = self.dispatch_many(4, 300, "job_status", {"job_id": job.id})
        self.assertEqual(outcomes, {"ok": 1200})
        self.assertEqual(self.count("SELECT COUNT(*) FROM audit_events WHERE status = 'succeeded'"), 1200)

    def test_twelve_threads_uploading_images_store_every_row(self) -> None:
        outcomes = self.dispatch_many(
            12, 60, "artifact_upload_image", {"filename": "input.png", "mime_type": "image/png", "b64_data": PNG_B64}
        )
        self.assertEqual(outcomes, {"ok": 720})
        self.assertEqual(self.count("SELECT COUNT(*) FROM artifacts"), 720)
        self.assertEqual(self.count("SELECT COUNT(*) FROM audit_events WHERE status = 'succeeded'"), 720)
        self.assertEqual(self.count("SELECT COUNT(*) FROM audit_events WHERE status = 'started'"), 0)

    def test_job_reads_and_writes_share_one_manager(self) -> None:
        jobs = self.services.jobs

        def worker(index: int) -> None:
            for call in range(25):
                job = jobs.create(
                    request_id=f"req-{index}-{call}", caller_id="host_assistant", tool_name="health_check", input_summary={}
                )
                jobs.mark_running(job.id)
                jobs.update_progress(job.id, 0.5)
                jobs.mark_succeeded(job.id, {"index": index})

        run_in_threads(8, worker)
        self.assertEqual(self.count("SELECT COUNT(*) FROM jobs WHERE status = 'succeeded'"), 200)


class SharedConnectionTests(unittest.TestCase):
    def setUp(self) -> None:
        Path("tmp").mkdir(exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="gateway-db-test-", dir="tmp"))
        self.path = str(root / "metadata.sqlite3")
        self.conn = connect_database(self.path)
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")

    def names(self) -> list[str]:
        return [row["name"] for row in self.conn.execute("SELECT name FROM items ORDER BY id")]

    def test_public_connection_interface(self) -> None:
        self.assertIsInstance(self.conn, sqlite3.Connection)
        with self.conn as entered:
            self.assertIs(entered, self.conn)
            cursor = self.conn.execute("INSERT INTO items(name) VALUES (?)", ("a",))
            self.assertEqual((cursor.rowcount, cursor.lastrowid), (1, 1))
            self.assertIsNone(cursor.fetchone())
        self.assertEqual(self.conn.executemany("INSERT INTO items(name) VALUES (?)", [("b",), ("c",)]).rowcount, 2)
        self.conn.commit()
        self.conn.executescript("INSERT INTO items(name) VALUES ('d'); INSERT INTO items(name) VALUES ('e');")

        cursor = self.conn.execute("SELECT id, name FROM items ORDER BY id")
        self.assertEqual([column[0] for column in cursor.description], ["id", "name"])
        first = cursor.fetchone()
        self.assertEqual((first["id"], first["name"], first[1], dict(first)), (1, "a", "a", {"id": 1, "name": "a"}))
        self.assertEqual([row["name"] for row in cursor.fetchmany(2)], ["b", "c"])
        self.assertEqual([row["name"] for row in cursor], ["d", "e"])
        self.assertIsNone(cursor.fetchone())
        self.assertEqual(cursor.fetchall(), [])
        self.assertEqual(self.conn.execute("SELECT name FROM items WHERE id = :id", {"id": 2}).fetchone()["name"], "b")

        cursor = self.conn.cursor()
        cursor.execute("SELECT name FROM items WHERE id = 3")
        self.assertEqual(cursor.fetchone()["name"], "c")

    def test_rows_stay_readable_while_other_threads_reuse_the_statement(self) -> None:
        with self.conn:
            self.conn.executemany("INSERT INTO items(name) VALUES (?)", [(f"n{index}",) for index in range(200)])
        sql = "SELECT name FROM items ORDER BY id"
        expected = [f"n{index}" for index in range(200)]

        def worker(_: int) -> None:
            for _ in range(50):
                cursor = self.conn.execute(sql)
                self.assertEqual([row["name"] for row in iter(cursor.fetchone, None)], expected)

        run_in_threads(6, worker)

    def test_rollback_only_discards_the_failing_threads_transaction(self) -> None:
        def worker(index: int) -> None:
            for call in range(40):
                try:
                    with self.conn:
                        self.conn.execute("INSERT INTO items(name) VALUES (?)", (f"{'bad' if index % 2 else 'good'}-{call}",))
                        if index % 2:
                            raise RuntimeError("abort")
                except RuntimeError:
                    pass

        run_in_threads(6, worker)
        self.assertEqual(Counter(name.split("-")[0] for name in self.names()), {"good": 120})

    def test_manual_begin_immediate_inside_with_block(self) -> None:
        def worker(index: int) -> None:
            for _ in range(25):
                with self.conn:
                    self.conn.execute("BEGIN IMMEDIATE")
                    total = self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
                    self.conn.execute("INSERT INTO items(id, name) VALUES (?, ?)", (total + 1, f"t{index}"))

        run_in_threads(6, worker)
        self.assertEqual(self.conn.execute("SELECT COUNT(*), MAX(id) FROM items").fetchone()[:], (150, 150))

    def test_uncommitted_statement_keeps_other_threads_out_until_commit(self) -> None:
        self.conn.execute("INSERT INTO items(name) VALUES ('mine')")
        entered = threading.Event()

        def other() -> None:
            with self.conn:
                self.conn.execute("INSERT INTO items(name) VALUES ('other')")
            entered.set()

        thread = threading.Thread(target=other, daemon=True)
        thread.start()
        self.assertFalse(entered.wait(0.2))
        self.conn.rollback()
        self.assertTrue(entered.wait(5))
        thread.join(5)
        self.assertEqual(self.names(), ["other"])

    def test_failed_statements_release_the_connection(self) -> None:
        with self.assertRaises(sqlite3.OperationalError):
            self.conn.execute("SELECT * FROM missing_table")
        with self.assertRaises(sqlite3.IntegrityError), self.conn:
            self.conn.execute("INSERT INTO items(name) VALUES (NULL)")
        with self.assertRaises(sqlite3.IntegrityError), self.conn:
            self.conn.executemany("INSERT INTO items(name) VALUES (?)", [("ok",), (None,)])

        def other(_: int) -> None:
            with self.conn:
                self.conn.execute("INSERT INTO items(name) VALUES ('after')")

        run_in_threads(1, other)
        self.assertEqual(self.names(), ["after"])

    def test_close_waits_for_a_running_transaction(self) -> None:
        inserted, finish = threading.Event(), threading.Event()

        def writer() -> None:
            with self.conn:
                self.conn.execute("INSERT INTO items(name) VALUES ('kept')")
                inserted.set()
                finish.wait(5)

        writing = threading.Thread(target=writer, daemon=True)
        writing.start()
        self.assertTrue(inserted.wait(5))
        closing = threading.Thread(target=self.conn.close, daemon=True)
        closing.start()
        closing.join(0.2)
        self.assertTrue(closing.is_alive())
        finish.set()
        writing.join(5)
        closing.join(5)
        self.assertFalse(closing.is_alive())
        with self.assertRaises(sqlite3.ProgrammingError):
            self.conn.execute("SELECT 1")
        reopened = connect_database(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.execute("SELECT name FROM items").fetchone()["name"], "kept")

    def test_separate_connections_to_one_file_do_not_lose_writes(self) -> None:
        def worker(index: int) -> None:
            conn = connect_database(self.path)
            try:
                jobs = JobManager(conn)
                for call in range(15):
                    jobs.create(request_id=f"{index}-{call}", caller_id="c", tool_name="health_check", input_summary={})
            finally:
                conn.close()

        run_in_threads(6, worker)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 90)


if __name__ == "__main__":
    unittest.main()
