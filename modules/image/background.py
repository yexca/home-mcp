from __future__ import annotations

from typing import Any

from core.background import BackgroundTool, Deadline
from modules.image.providers import create_image_provider
from modules.image.service import (
    ImageGenerationService,
    PreparedImageEdit,
    PreparedImageGenerate,
    prepare_image_edit,
    prepare_image_generate,
)
from transport.request_context import RequestContext


def _generate(prepared: PreparedImageGenerate, ctx: RequestContext, deadline: Deadline) -> dict[str, Any]:
    return ImageGenerationService(create_image_provider(ctx.config)).generate_prepared(prepared, ctx, deadline)


def _edit(prepared: PreparedImageEdit, ctx: RequestContext, deadline: Deadline) -> dict[str, Any]:
    return ImageGenerationService(create_image_provider(ctx.config)).edit_prepared(prepared, ctx, deadline)


IMAGE_GENERATE = BackgroundTool(
    tool_name="image_generate",
    module="image",
    default_timeout_seconds=600,
    prepare=prepare_image_generate,
    execute=_generate,
)
IMAGE_EDIT = BackgroundTool(
    tool_name="image_edit",
    module="image",
    default_timeout_seconds=600,
    prepare=prepare_image_edit,
    execute=_edit,
)
