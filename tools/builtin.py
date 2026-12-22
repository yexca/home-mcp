from __future__ import annotations

import base64
import binascii
from typing import Any

from core.artifacts import artifact_download_url
from core.errors import GatewayError, INVALID_ARGUMENT, UNSUPPORTED_MEDIA_TYPE
from core.jobs import TERMINAL_STATUSES
from tools.registry import ToolDefinition, ToolRegistry
from tools.result import success
from transport.request_context import RequestContext

IMAGE_UPLOAD_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}

MCP_IMAGE_MIME_TYPES = set(IMAGE_UPLOAD_EXTENSIONS)

ARTIFACT_UPLOAD_IMAGE_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "filename": {"type": "string", "minLength": 1, "maxLength": 255},
        "mime_type": {"type": "string", "enum": ["image/png", "image/jpeg", "image/webp"]},
        "b64_data": {"type": "string", "minLength": 1},
    },
    "required": ["filename", "mime_type", "b64_data"],
    "additionalProperties": False,
}

ARTIFACT_ID_INPUT_SCHEMA = {
    "type": "object",
    "properties": {"artifact_id": {"type": "string", "minLength": 5}},
    "required": ["artifact_id"],
    "additionalProperties": False,
}


async def health_check(arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
    return success(
        request_id=ctx.request_id,
        server=ctx.config.server["name"],
        version=str(ctx.config.server.get("version", "0.2.2")),
        modules=ctx.config.enabled_modules(),
    )


async def artifact_get(arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
    artifact = ctx.artifacts.get(arguments["artifact_id"], ctx.caller)
    return success(
        request_id=ctx.request_id,
        artifact=artifact.to_metadata(download_url=artifact_download_url(ctx.config, artifact, ctx.metadata)),
    )


async def artifact_get_image(arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
    artifact = ctx.artifacts.get(arguments["artifact_id"], ctx.caller)
    return success(
        request_id=ctx.request_id,
        artifact=artifact.to_metadata(download_url=artifact_download_url(ctx.config, artifact, ctx.metadata)),
        _mcp_content=_mcp_image_content(artifact, ctx, strict=True),
    )


def _mcp_image_content(artifact: Any, ctx: RequestContext, *, strict: bool) -> list[dict[str, str]]:
    if artifact.mime_type not in MCP_IMAGE_MIME_TYPES:
        if not strict:
            return []
        raise GatewayError(UNSUPPORTED_MEDIA_TYPE, "artifact is not an MCP image type", retryable=False)
    max_inline_bytes = int(ctx.config.artifacts.get("max_inline_artifact_bytes", 5 * 1024 * 1024))
    if artifact.size_bytes > max_inline_bytes:
        if not strict:
            return []
        raise GatewayError(INVALID_ARGUMENT, "artifact exceeds max inline size", retryable=False)
    data = ctx.artifacts.safe_path(artifact).read_bytes()
    return [
        {
            "type": "image",
            "mimeType": artifact.mime_type,
            "data": base64.b64encode(data).decode("ascii"),
        }
    ]


async def artifact_upload_image(arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
    mime_type = _normalize_mime(arguments["mime_type"])
    allowed_mimes = set(
        ctx.config.modules.get("image", {}).get("allowed_edit_input_mime_types")
        or IMAGE_UPLOAD_EXTENSIONS.keys()
    )
    if mime_type not in allowed_mimes or mime_type not in IMAGE_UPLOAD_EXTENSIONS:
        raise GatewayError(UNSUPPORTED_MEDIA_TYPE, "image MIME type is not supported", retryable=False)

    b64_data = arguments["b64_data"]
    max_bytes = int(ctx.config.artifacts.get("max_artifact_bytes", 50 * 1024 * 1024))
    estimated_bytes = (len(b64_data) * 3) // 4
    if estimated_bytes > max_bytes:
        raise GatewayError(INVALID_ARGUMENT, "image exceeds max artifact size")
    try:
        data = base64.b64decode(b64_data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise GatewayError(INVALID_ARGUMENT, "b64_data is not valid base64") from exc
    if not data:
        raise GatewayError(INVALID_ARGUMENT, "b64_data must not be empty")
    if len(data) > max_bytes:
        raise GatewayError(INVALID_ARGUMENT, "image exceeds max artifact size")

    artifact = ctx.artifacts.create_from_bytes(
        kind="image",
        mime_type=mime_type,
        extension=IMAGE_UPLOAD_EXTENSIONS[mime_type],
        data=data,
        owner=ctx.caller,
        source_tool="artifact_upload_image",
        source_job_id=ctx.job_id,
        metadata={"original_filename": arguments["filename"]},
    )
    return success(
        request_id=ctx.request_id,
        artifact=artifact.to_metadata(download_url=artifact_download_url(ctx.config, artifact, ctx.metadata)),
    )


async def job_status(arguments: dict[str, Any], ctx: RequestContext) -> dict[str, Any]:
    job = ctx.jobs.get(arguments["job_id"], ctx.caller)
    payload = job.to_dict()
    payload["result_summary"] = _with_current_download_urls(job.result_summary, ctx)
    return success(request_id=ctx.request_id, job=payload, polling=_job_polling_guidance(job.status))


def _with_current_download_urls(summary: dict[str, Any] | None, ctx: RequestContext) -> dict[str, Any] | None:
    """Sign the artifact links in a stored result again; the stored ones expire within minutes."""
    if not isinstance(summary, dict):
        return summary
    urls: dict[str, str | None] = {}

    def refresh(item: Any) -> Any:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            return item
        artifact_id = item["id"]
        if artifact_id not in urls:
            urls[artifact_id] = _current_download_url(artifact_id, ctx)
        refreshed = {key: value for key, value in item.items() if key != "download_url"}
        if urls[artifact_id]:
            refreshed["download_url"] = urls[artifact_id]
        return refreshed

    refreshed_summary = dict(summary)
    if "artifact" in summary:
        refreshed_summary["artifact"] = refresh(summary["artifact"])
    if isinstance(summary.get("artifacts"), list):
        refreshed_summary["artifacts"] = [refresh(item) for item in summary["artifacts"]]
    return refreshed_summary


def _current_download_url(artifact_id: str, ctx: RequestContext) -> str | None:
    """Return a fresh link, or None when the caller cannot download the artifact any more."""
    try:
        artifact = ctx.artifacts.get(artifact_id, ctx.caller)
        ctx.artifacts.safe_path(artifact)
        return artifact_download_url(ctx.config, artifact, ctx.metadata)
    except GatewayError:
        return None


def _job_polling_guidance(status: str) -> dict[str, Any]:
    if status in TERMINAL_STATUSES:
        return {"terminal": True}
    return {
        "terminal": False,
        "next_poll_after_seconds": 2,
        "backoff_after_seconds": 5,
        "max_poll_interval_seconds": 10,
        "avoid_concurrent_polls": True,
    }


def _normalize_mime(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def register_builtin_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="health_check",
            title="Health Check",
            description="Return process health and enabled module summary.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema=None,
            risk_level="low",
            handler=health_check,
            creates_job=False,
        )
    )
    registry.register(
        ToolDefinition(
            name="artifact_get",
            title="Artifact Get",
            description="Return readable artifact metadata and a signed download URL.",
            input_schema=ARTIFACT_ID_INPUT_SCHEMA,
            output_schema=None,
            risk_level="low",
            handler=artifact_get,
            creates_job=False,
        )
    )
    registry.register(
        ToolDefinition(
            name="artifact_get_image",
            title="Artifact Get Image",
            description="Compatibility alias that requires readable image artifact metadata and inline MCP image content.",
            input_schema=ARTIFACT_ID_INPUT_SCHEMA,
            output_schema=None,
            risk_level="low",
            handler=artifact_get_image,
            creates_job=False,
        )
    )
    registry.register(
        ToolDefinition(
            name="artifact_upload_image",
            title="Artifact Upload Image",
            description="Import base64-encoded image bytes into the gateway artifact store.",
            input_schema=ARTIFACT_UPLOAD_IMAGE_INPUT_SCHEMA,
            output_schema=None,
            risk_level="low",
            handler=artifact_upload_image,
            creates_job=False,
        )
    )
    registry.register(
        ToolDefinition(
            name="job_status",
            title="Job Status",
            description=(
                "Return the status of a job started by another tool. Poll it while polling.terminal is false. "
                "Download links in the result are signed again on every call."
            ),
            input_schema={
                "type": "object",
                "properties": {"job_id": {"type": "string", "minLength": 5}},
                "required": ["job_id"],
                "additionalProperties": False,
            },
            output_schema=None,
            risk_level="low",
            handler=job_status,
            creates_job=False,
        )
    )
