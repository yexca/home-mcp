from __future__ import annotations

from typing import Any

from core.background import BackgroundTool, Deadline
from modules.tts.service import PreparedTTSSynthesis, TTSSynthesisService, create_tts_provider, prepare_tts_synthesize
from transport.request_context import RequestContext


def _synthesize(prepared: PreparedTTSSynthesis, ctx: RequestContext, deadline: Deadline) -> dict[str, Any]:
    return TTSSynthesisService(create_tts_provider(ctx.config)).synthesize_prepared(prepared, ctx, deadline)


def _result_summary(result: dict[str, Any], prepared: PreparedTTSSynthesis) -> dict[str, Any]:
    artifact = result.get("artifact") if isinstance(result.get("artifact"), dict) else {}
    metadata = artifact.get("metadata") if isinstance(artifact.get("metadata"), dict) else {}
    summary: dict[str, Any] = {
        "status": "succeeded",
        "provider": metadata.get("provider"),
        "mime_type": artifact.get("mime_type"),
        "voice": metadata.get("voice", prepared.voice),
        "language": metadata.get("language", prepared.language),
        "format": metadata.get("format", prepared.output_format),
        "speed": metadata.get("speed", prepared.speed),
        "size_bytes": artifact.get("size_bytes"),
    }
    return {key: value for key, value in summary.items() if value is not None}


TTS_SYNTHESIZE = BackgroundTool(
    tool_name="tts_synthesize",
    module="tts",
    default_timeout_seconds=120,
    prepare=prepare_tts_synthesize,
    execute=_synthesize,
    summarize=_result_summary,
)
