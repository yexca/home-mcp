from __future__ import annotations

from app.config import Settings
from modules.localimage.background import LOCAL_IMAGE_GENERATE
from modules.localimage.schemas import LOCAL_IMAGE_GENERATE_OUTPUT_SCHEMA, build_local_image_generate_input_schema
from modules.localimage.service import local_image_generate
from tools.registry import ToolDefinition, ToolRegistry


def register_localimage_tools(registry: ToolRegistry, settings: Settings) -> None:
    localimage_config = settings.modules.get("localimage", {})
    if not bool(localimage_config.get("enabled", False)):
        return
    registry.register(
        ToolDefinition(
            name="local_image_generate",
            title="Local Image Generate",
            description="Generate one image through the configured ComfyUI workflow and persist it as an artifact.",
            input_schema=build_local_image_generate_input_schema(localimage_config),
            output_schema=LOCAL_IMAGE_GENERATE_OUTPUT_SCHEMA,
            risk_level="medium",
            handler=local_image_generate,
            creates_job=True,
            background_handler=LOCAL_IMAGE_GENERATE.start,
        )
    )


register_tools = register_localimage_tools
