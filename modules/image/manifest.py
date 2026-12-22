from __future__ import annotations

from app.config import Settings
from modules.image.schemas import (
    IMAGE_EDIT_OUTPUT_SCHEMA,
    IMAGE_GENERATE_OUTPUT_SCHEMA,
    build_image_edit_input_schema,
    build_image_generate_input_schema,
)
from modules.image.background import IMAGE_EDIT, IMAGE_GENERATE
from modules.image.service import image_edit, image_generate
from tools.registry import ToolDefinition, ToolRegistry


def register_image_tools(registry: ToolRegistry, settings: Settings) -> None:
    image_config = settings.modules.get("image", {})
    if not bool(image_config.get("enabled", False)):
        return
    registry.register(
        ToolDefinition(
            name="image_generate",
            title="Image Generate",
            description="Generate one image from a text prompt and persist it as an artifact.",
            input_schema=build_image_generate_input_schema(image_config),
            output_schema=IMAGE_GENERATE_OUTPUT_SCHEMA,
            risk_level="medium",
            handler=image_generate,
            creates_job=True,
            background_handler=IMAGE_GENERATE.start,
        )
    )
    registry.register(
        ToolDefinition(
            name="image_edit",
            title="Image Edit",
            description=(
                "Edit one or more image artifacts with a text prompt and persist the result as an artifact. "
                "Runs in the background: the call returns status \"accepted\" and a job_id, not the edited image. "
                "Poll job_status with that job_id until job.status is \"succeeded\" or \"failed\"; edits usually "
                "take about a minute and can take several. On success the edited image is in job.artifact_ids and "
                "job.result_summary.artifact. Do not call image_edit again while the job is still running."
            ),
            input_schema=build_image_edit_input_schema(image_config),
            output_schema=IMAGE_EDIT_OUTPUT_SCHEMA,
            risk_level="medium",
            handler=image_edit,
            creates_job=True,
            background_handler=IMAGE_EDIT.start,
        )
    )


register_tools = register_image_tools
