"""Read a home-mcp gateway's database and back it up. Changes nothing in it.

Commands:
  jobs           unfinished jobs, which a restart would fail; exit code 1 when there are any
  failures [N]   the last N failed tool calls (default 20): time, tool, caller, error, job
  backup         a consistent copy in backups/ beside the database, taken while the gateway runs

Run it where the gateway runs, because SQLite's locks do not reach from a Docker host into a container:
  sh            docker exec -i home-mcp-gateway python - jobs < gateway_db.py
  PowerShell    Get-Content -Raw gateway_db.py | docker exec -i home-mcp-gateway python - jobs
  no Docker     python gateway_db.py jobs          (in the gateway's checkout)

--db=<path> names another database than artifacts/metadata.sqlite3.
Prompts, tokens and settings are never printed, but a backup contains all of them.
"""
# ASCII only: Windows PowerShell pipes a script to docker as ASCII.
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

UNFINISHED = "status NOT IN ('succeeded', 'failed', 'canceled')"


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)


def show_jobs(conn):
    rows = conn.execute(
        f"SELECT id, tool_name, caller_id, status, created_at FROM jobs WHERE {UNFINISHED} ORDER BY created_at"
    ).fetchall()
    for row in rows:
        print("  ".join(row))
    print(f"{len(rows)} unfinished")
    return 1 if rows else 0


def show_failures(conn, limit):
    rows = conn.execute(
        "SELECT started_at, tool_name, caller_id, error_code, error_message, job_id FROM audit_events "
        "WHERE status = 'failed' ORDER BY started_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    for started_at, tool, caller, code, message, job_id in rows:
        print(f"{started_at}  {tool}  {caller}  {code}: {message}  {job_id or ''}".rstrip())
    print(f"{len(rows)} shown")
    return 0


def back_up(conn, path):
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{path.stem}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}{path.suffix}"
    # Creating the file first keeps an existing backup and lets the owner alone read it.
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(target)) as copy:
        conn.backup(copy)
        # One self-contained file, without -wal and -shm beside it.
        copy.execute("PRAGMA journal_mode = DELETE")
        check = copy.execute("PRAGMA integrity_check").fetchone()[0]
        artifacts = copy.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]
        settings = copy.execute("SELECT COUNT(*) FROM management_config").fetchone()[0]
    print(f"{target}  {target.stat().st_size} bytes, integrity {check}, {artifacts} artifacts, saved settings: {'yes' if settings else 'no'}")
    return 0 if check == "ok" else 1


def main(argv):
    path = Path("artifacts/metadata.sqlite3")
    words = []
    for argument in argv:
        if argument.startswith("--db="):
            path = Path(argument[5:])
        else:
            words.append(argument)
    command, rest = (words[0], words[1:]) if words else ("", [])
    limit = rest[0] if command == "failures" and rest else "20"
    if command not in ("jobs", "failures", "backup") or len(rest) > (command == "failures") or not limit.isdigit():
        print(__doc__.strip())
        return 2
    if not path.is_file():
        print(f"no database at {path.resolve()}")
        return 2
    with closing(connect(path)) as conn:
        if command == "jobs":
            return show_jobs(conn)
        if command == "failures":
            return show_failures(conn, int(limit))
        return back_up(conn, path)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
