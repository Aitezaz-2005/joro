"""Structured logging: redaction, structlog configuration, and the access log middleware."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import MutableMapping
from typing import Any

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.settings import Environment, Settings

REDACTED_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "password",
        "token",
        "access_token",
        "refresh_token",
        "jwt",
        "secret",
        "apikey",
        "api_key",
        "cookie",
        "set-cookie",
        "database_url",
        "signed_url",
    }
)
REDACTED = "[REDACTED]"


def redact(value: object) -> object:
    """Recursively copy dicts, lists, and tuples, replacing values of redacted keys.

    Keys match exactly and case-insensitively. Other values are returned unchanged.
    """
    if isinstance(value, dict):
        return {
            key: REDACTED if isinstance(key, str) and key.lower() in REDACTED_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    return value


def redact_processor(
    logger: Any, method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """structlog processor that redacts the whole event dictionary."""
    return {
        key: REDACTED if key.lower() in REDACTED_KEYS else redact(item)
        for key, item in event_dict.items()
    }


def configure_logging(settings: Settings) -> None:
    """Configure structlog to write one JSON object per line to stdout.

    The console renderer is used only when ENVIRONMENT is `local`.
    """
    level = getattr(logging, settings.LOG_LEVEL.value)
    renderer: structlog.typing.Processor
    if settings.ENVIRONMENT is Environment.LOCAL:
        renderer = structlog.dev.ConsoleRenderer()
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            structlog.processors.add_log_level,
            structlog.processors.format_exc_info,
            redact_processor,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )


class AccessLogMiddleware:
    """Pure ASGI middleware that logs one `request_completed` entry per HTTP request.

    It never reads request bodies, the query string, or the Authorization header.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None)
            structlog.get_logger("access").info(
                "request_completed",
                method=scope["method"],
                route=path if isinstance(path, str) else "unmatched",
                status=status,
                duration_ms=round((time.perf_counter() - start) * 1000, 3),
            )
