"""Liveness and readiness endpoints. No authentication, no internal details in responses."""

from __future__ import annotations

import asyncio

import structlog
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from app.core.errors import AppError

READINESS_TIMEOUT_SECONDS = 2

router = APIRouter(prefix="/health", tags=["health"])
_log = structlog.get_logger("app.health")


class LiveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str


class ReadyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str


@router.get("/live")
async def live() -> LiveResponse:
    return LiveResponse(status="ok")


@router.get("/ready")
async def ready(request: Request) -> ReadyResponse:
    try:
        factory = request.app.state.session_factory
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with factory() as session:
                await session.execute(text("SELECT 1"))
    except Exception as exc:
        _log.warning("readiness_failed", error_type=type(exc).__name__)
        raise AppError(503, "service_unavailable", "Service is not ready.") from None
    return ReadyResponse(status="ready")
