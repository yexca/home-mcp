from __future__ import annotations

from typing import Any

from core.background import BackgroundTool, Deadline
from modules.localimage.providers import create_localimage_provider
from modules.localimage.service import (
    LocalImageGenerationService,
    PreparedLocalImageGenerate,
    prepare_local_image_generate,
)
from transport.request_context import RequestContext


def _generate(prepared: PreparedLocalImageGenerate, ctx: RequestContext, deadline: Deadline) -> dict[str, Any]:
    return LocalImageGenerationService(create_localimage_provider(ctx.config)).generate_prepared(prepared, ctx, deadline)


LOCAL_IMAGE_GENERATE = BackgroundTool(
    tool_name="local_image_generate",
    module="localimage",
    default_timeout_seconds=900,
    prepare=prepare_local_image_generate,
    execute=_generate,
)
