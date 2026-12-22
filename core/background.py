from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from typing import Any

from app.config import Settings
from core.artifacts import ArtifactStore
from core.audit import AuditLogger
from core.db import connect_database
from core.errors import GatewayError, PROVIDER_TIMEOUT, internal_error
from core.jobs import JobManager
from tools.result import extract_artifact_ids, success
from transport.request_context import RequestContext

logger = logging.getLogger(__name__)


class Deadline:
    """Total time budget of one job, shared by the worker and the thread that talks to the provider."""

    def __init__(self, seconds: float, message: str = "job exceeded its total timeout") -> None:
        self._expires_at = time.monotonic() + seconds
        self._message = message
        self._closed = False
        self._lock = threading.Lock()

    @classmethod
    def unlimited(cls) -> Deadline:
        return cls(math.inf)

    def remaining_seconds(self) -> float:
        return self._expires_at - time.monotonic()

    def error(self) -> GatewayError:
        return GatewayError(PROVIDER_TIMEOUT, self._message, retryable=True)

    def check(self) -> None:
        if self._closed or self.remaining_seconds() <= 0:
            raise self.error()

    @contextmanager
    def saving(self) -> Iterator[None]:
        """Hold the job open while its output is stored, or raise when time is already up."""
        with self._lock:
            self.check()
            yield

    def close(self) -> None:
        """Refuse any further output. Waits for a save that has already started."""
        with self._lock:
            self._closed = True


@dataclass(frozen=True, slots=True)
class BackgroundTool:
    """Runs a tool on a worker thread after answering the caller with a job id.

    `prepare(arguments, ctx)` runs inside the request, so whatever it raises is reported to the
    caller directly. `execute(prepared, ctx, deadline)` runs on the worker with its own database
    connection. `summarize(result, prepared)` optionally replaces the result stored with the job.
    """

    tool_name: str
    module: str
    default_timeout_seconds: float
    prepare: Callable[[dict[str, Any], RequestContext], Any]
    execute: Callable[[Any, RequestContext, Deadline], dict[str, Any]]
    summarize: Callable[[dict[str, Any], Any], dict[str, Any]] | None = None

    async def start(self, arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
        """The tool's `background_handler`."""
        if not ctx.job_id or not ctx.audit_id or not ctx.policy_decision:
            raise internal_error()
        prepared = self.prepare(arguments, ctx)
        threading.Thread(
            target=self._run,
            args=(prepared, ctx),
            name=f"{self.tool_name}-{ctx.job_id}",
            daemon=True,
        ).start()
        return success(
            request_id=ctx.request_id,
            status="accepted",
            job_id=ctx.job_id,
            job={"id": ctx.job_id, "status": "running", "progress": 0},
        )

    def total_timeout_seconds(self, settings: Settings) -> float:
        fallback = settings.limits.get("sync_tool_timeout_seconds", self.default_timeout_seconds)
        return float(settings.modules.get(self.module, {}).get("total_timeout_seconds", fallback))

    def _run(self, prepared: Any, ctx: RequestContext) -> None:
        log_fields = {"tool_name": self.tool_name, "request_id": ctx.request_id, "job_id": ctx.job_id}
        timeout_seconds = self.total_timeout_seconds(ctx.config)
        deadline = Deadline(timeout_seconds, f"{self.tool_name} exceeded the total timeout of {timeout_seconds:g} seconds")
        conn = None
        # Until the worker has its own connection, failures are recorded through the request's.
        worker = ctx
        try:
            conn = _connect(ctx.config)
            worker = replace(
                ctx,
                artifacts=ArtifactStore(conn, ctx.config),
                jobs=JobManager(conn),
                audit=AuditLogger(conn, ctx.config),
            )
            logger.info("background job started", extra=log_fields)
            result = self._execute_within(deadline, prepared, worker)
            artifact_ids = extract_artifact_ids(result)
            stored = self.summarize(result, prepared) if self.summarize else result
            worker.jobs.mark_succeeded(ctx.job_id, stored, artifact_ids)
        except GatewayError as exc:
            logger.info("background job failed", extra={**log_fields, "error_code": exc.code})
            self._record_failure(worker, exc)
        except Exception:
            logger.warning("unhandled background job error", extra=log_fields, exc_info=True)
            self._record_failure(worker, internal_error())
        else:
            logger.info("background job finished", extra=log_fields)
            worker.audit.finish(
                audit_id=ctx.audit_id,
                policy_decision=ctx.policy_decision,
                status="succeeded",
                artifact_ids=artifact_ids,
            )
        finally:
            if conn is not None:
                conn.close()

    def _execute_within(self, deadline: Deadline, prepared: Any, worker: RequestContext) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        errors: list[Exception] = []

        def target() -> None:
            try:
                results.append(self.execute(prepared, worker, deadline))
            except Exception as exc:
                errors.append(exc)

        # A provider call cannot be interrupted, so it gets a thread that can be left behind.
        thread = threading.Thread(target=target, name=f"{self.tool_name}-provider-{worker.job_id}", daemon=True)
        thread.start()
        thread.join(timeout=min(max(0.001, deadline.remaining_seconds()), threading.TIMEOUT_MAX))
        timed_out = thread.is_alive()
        if timed_out:
            deadline.close()
        if results:
            return results[0]
        if errors:
            raise errors[0]
        raise deadline.error() if timed_out else internal_error()

    @staticmethod
    def _record_failure(ctx: RequestContext, error: GatewayError) -> None:
        # Refund first: a caller that sees the job as failed may retry at once.
        ctx.limits.refund()
        with suppress(GatewayError):
            ctx.jobs.mark_failed(ctx.job_id, error.code, error.message)
        ctx.audit.finish(
            audit_id=ctx.audit_id,
            policy_decision=ctx.policy_decision,
            status="failed",
            error_code=error.code,
            error_message=error.message,
        )


def _connect(settings: Settings) -> Any:
    return connect_database(
        settings.database["path"],
        wal=bool(settings.database.get("wal", True)),
        busy_timeout_ms=int(settings.database.get("busy_timeout_ms", 5000)),
    )
