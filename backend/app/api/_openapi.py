"""Shared OpenAPI helper for routes that read the body through ``parsed_body``."""

from __future__ import annotations

from typing import Any


def body_schema(model: type[Any]) -> dict[str, Any]:
    """Document the request body, which ``parsed_body`` hides from FastAPI."""
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema(mode="validation")}},
        }
    }


def parse_path_uuid(value: str) -> Any:
    """Parse a path ID. An invalid UUID shares the 404 of an unknown one."""
    from uuid import UUID

    from app.core.errors import AppError

    try:
        return UUID(value)
    except ValueError:
        raise AppError(404, "not_found", "Resource not found.") from None
