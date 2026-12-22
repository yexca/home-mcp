from __future__ import annotations

import logging
from contextlib import suppress
from typing import Any

from core.errors import GatewayError, internal_error
from core.ids import new_request_id
from core.limits import RequestQuota
from tools.registry import ToolDefinition, ToolRegistry, call_handler
from tools.result import extract_artifact_ids, failure
from tools.validation import clip_client_text, summarize_rejected_arguments, validate_arguments
from transport.request_context import CoreServices, RequestContext, RuntimeSnapshot

logger = logging.getLogger(__name__)


class ToolDispatcher:
    def __init__(self, registry: ToolRegistry, services: CoreServices):
        self.registry = registry
        self.services = services

    async def dispatch(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        authorization: str | None = None,
        metadata: dict[str, Any] | None = None,
        trusted_connection_metadata: dict[str, Any] | None = None,
        remote_addr: str | None = None,
    ) -> dict[str, Any]:
        request_id = new_request_id()
        caller_id = "anonymous"
        definition: ToolDefinition | None = None
        validated: dict[str, Any] | None = None
        job_id: str | None = None
        audit_id: str | None = None
        policy_decision = "not_evaluated"
        arguments = arguments or {}
        quota = RequestQuota(self.services.limits)
        runtime = self.services.snapshot(self.registry)
        try:
            caller = runtime.policy.resolve_caller(authorization, trusted_connection_metadata, remote_addr)
            caller_id = caller.caller_id
            definition = runtime.registry.get(tool_name)
            validated = validate_arguments(definition.input_schema, arguments)
            decision = runtime.policy.evaluate(
                caller=caller,
                tool_name=tool_name,
                risk_level=definition.risk_level,
                arguments=validated,
            )
            policy_decision = decision.action
            runtime.policy.require_allowed(decision)
            # Only allowed calls reach this point, so a denied one never takes a concurrency slot.
            if definition.creates_job:
                job = self.services.jobs.create(
                    request_id=request_id,
                    caller_id=caller.caller_id,
                    tool_name=tool_name,
                    input_summary=runtime.audit.summarize_input(validated),
                    limits=runtime.config.limits,
                )
                job_id = job.id
                self.services.jobs.mark_running(job_id)
            audit_id = runtime.audit.start(
                request_id=request_id,
                job_id=job_id,
                caller_id=caller.caller_id,
                tool_name=tool_name,
                risk_level=definition.risk_level,
                arguments=validated,
            )
            ctx = RequestContext(
                request_id=request_id,
                caller=caller,
                config=runtime.config,
                artifacts=runtime.artifacts,
                jobs=self.services.jobs,
                policy=runtime.policy,
                audit=runtime.audit,
                limits=quota,
                job_id=job_id,
                audit_id=audit_id,
                policy_decision=policy_decision,
                metadata=metadata or {},
            )
            if definition.background_handler:
                result = await call_handler(definition.background_handler, validated, ctx)
                if job_id:
                    result.setdefault("job_id", job_id)
                return result
            result = await call_handler(definition.handler, validated, ctx)
            artifact_ids = extract_artifact_ids(result)
            if job_id:
                self.services.jobs.mark_succeeded(job_id, result, artifact_ids)
                result.setdefault("job_id", job_id)
            runtime.audit.finish(
                audit_id=audit_id,
                policy_decision=policy_decision,
                status="succeeded",
                artifact_ids=artifact_ids,
            )
            return result
        except GatewayError as exc:
            error = exc
        except Exception:
            # Keep tracebacks out of tool responses; application logs can capture this.
            logger.debug(
                "unhandled tool error",
                extra={"tool_name": tool_name, "request_id": request_id},
                exc_info=True,
            )
            error = internal_error()

        quota.refund()
        try:
            if job_id:
                # A job that already reached a terminal state keeps it.
                with suppress(GatewayError):
                    self.services.jobs.mark_failed(job_id, error.code, error.message)
            if audit_id is None:
                audit_id = self._start_rejected_audit(
                    runtime,
                    request_id=request_id,
                    job_id=job_id,
                    caller_id=caller_id,
                    tool_name=tool_name,
                    definition=definition,
                    arguments=arguments,
                    validated=validated,
                )
            runtime.audit.finish(
                audit_id=audit_id,
                policy_decision=policy_decision,
                status="failed",
                error_code=error.code,
                error_message=error.message,
            )
        except Exception:
            # The caller still needs the original error when it cannot be recorded.
            logger.warning("could not record tool failure", extra={"request_id": request_id}, exc_info=True)
        return failure(request_id=request_id, error=error, job_id=job_id)

    @staticmethod
    def _start_rejected_audit(
        runtime: RuntimeSnapshot,
        *,
        request_id: str,
        job_id: str | None,
        caller_id: str,
        tool_name: Any,
        definition: ToolDefinition | None,
        arguments: Any,
        validated: dict[str, Any] | None,
    ) -> str:
        """Record a call that failed before its handler was reached.

        Until validation passes, the tool name and arguments are raw client input of any size, so
        only a bounded description of them is stored.
        """
        if validated is None:
            schema = definition.input_schema if definition else {}
            validated = summarize_rejected_arguments(schema, arguments)
        return runtime.audit.start(
            request_id=request_id,
            job_id=job_id,
            caller_id=caller_id,
            tool_name=definition.name if definition else clip_client_text(tool_name),
            risk_level=definition.risk_level if definition else "unknown",
            arguments=validated,
        )
