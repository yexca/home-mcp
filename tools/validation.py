from __future__ import annotations

from typing import Any

from core.audit import SUMMARY_TEXT_KEYS
from core.errors import GatewayError, INVALID_ARGUMENT

MAX_CLIENT_TEXT_CHARS = 64
MAX_REJECTED_FIELDS = 30

_TYPE_MAP = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
}


def validate_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise GatewayError(INVALID_ARGUMENT, "tool arguments must be an object")
    if schema.get("type") and schema.get("type") != "object":
        raise GatewayError(INVALID_ARGUMENT, "tool schema root must be object")
    required = schema.get("required", [])
    for field in required:
        if field not in arguments:
            raise GatewayError(INVALID_ARGUMENT, f"missing required argument: {field}")
    properties = schema.get("properties", {})
    additional = schema.get("additionalProperties", True)
    if not additional:
        for field in arguments:
            if field not in properties:
                raise GatewayError(INVALID_ARGUMENT, f"unknown argument: {clip_client_text(field)}")
    for field, spec in properties.items():
        if field not in arguments:
            continue
        _validate_value(field, arguments[field], spec)
    return arguments


def clip_client_text(value: Any) -> str:
    """Make a client-supplied name safe to store and echo: bounded length, always encodable."""
    text = value if isinstance(value, str) else f"<{type(value).__name__}>"
    if len(text) > MAX_CLIENT_TEXT_CHARS:
        text = text[: MAX_CLIENT_TEXT_CHARS - 3] + "..."
    # JSON can carry lone surrogates, which SQLite cannot store.
    return text.encode("utf-8", "replace").decode("utf-8")


def summarize_rejected_arguments(schema: dict[str, Any], arguments: Any) -> dict[str, Any]:
    """Describe arguments that never passed validation, for the audit log.

    They are raw client input of any size and shape. Short values of declared fields are kept
    because they explain the rejection; anything else is reduced to its type and length.
    """
    if not isinstance(arguments, dict):
        return {"arguments": _describe_shape(arguments)}
    declared = schema.get("properties", {})
    summary: dict[str, Any] = {}
    for field, value in list(arguments.items())[:MAX_REJECTED_FIELDS]:
        keep = field in declared and (
            # The audit log truncates prompt-like text itself, to the configured length.
            field in SUMMARY_TEXT_KEYS or len(value) <= MAX_CLIENT_TEXT_CHARS
            if isinstance(value, str)
            else value is None or isinstance(value, (bool, int, float))
        )
        summary[clip_client_text(field)] = value if keep else _describe_shape(value)
    if len(arguments) > MAX_REJECTED_FIELDS:
        summary["omitted_arguments"] = len(arguments) - MAX_REJECTED_FIELDS
    return summary


def _describe_shape(value: Any) -> dict[str, Any]:
    if isinstance(value, (str, list, dict)):
        return {"type": type(value).__name__, "length": len(value)}
    return {"type": type(value).__name__}


def _validate_value(field: str, value: Any, spec: dict[str, Any]) -> None:
    expected = spec.get("type")
    if expected:
        types = expected if isinstance(expected, list) else [expected]
        if not any(isinstance(value, _TYPE_MAP[item]) for item in types if item in _TYPE_MAP):
            raise GatewayError(INVALID_ARGUMENT, f"invalid type for argument: {field}")
    if "enum" in spec and value not in spec["enum"]:
        raise GatewayError(INVALID_ARGUMENT, f"invalid value for argument: {field}")
    if isinstance(value, str):
        if "minLength" in spec and len(value) < int(spec["minLength"]):
            raise GatewayError(INVALID_ARGUMENT, f"argument too short: {field}")
        if "maxLength" in spec and len(value) > int(spec["maxLength"]):
            raise GatewayError(INVALID_ARGUMENT, f"argument too long: {field}")
    if isinstance(value, list):
        if "minItems" in spec and len(value) < int(spec["minItems"]):
            raise GatewayError(INVALID_ARGUMENT, f"not enough items for argument: {field}")
        if "maxItems" in spec and len(value) > int(spec["maxItems"]):
            raise GatewayError(INVALID_ARGUMENT, f"too many items for argument: {field}")
        item_spec = spec.get("items")
        if isinstance(item_spec, dict):
            for index, item in enumerate(value):
                _validate_value(f"{field}[{index}]", item, item_spec)
