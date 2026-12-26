"""Platform administrator routes for organization review.

Dependency order on each route: ``rate_limit`` (verifies the token first), then
``platform_admin`` (database flag read on every request), then ``parsed_body``.
``platform_admin`` is the only access kind on these routes besides
``authenticated``, which it depends on.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_rls_session, parsed_body, rate_limit
from app.auth.tenancy import platform_admin
from app.core.errors import AppError
from app.organizations.schemas import (
    DecisionRequest,
    OrganizationAdminModel,
    admin_model,
)
from app.organizations.service import DecisionService
from app.organizations.transitions import Status

router = APIRouter(prefix="/platform", tags=["platform"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]

_DECISION_BODY_OPENAPI: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": DecisionRequest.model_json_schema(mode="validation")}
        },
    }
}


@router.get("/organizations")
async def list_organizations(
    _limit: Annotated[None, Depends(rate_limit("platform.orgs.list", "read"))],
    _admin: Annotated[object, Depends(platform_admin)],
    session: _Session,
    status: Annotated[Status | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> list[OrganizationAdminModel]:
    rows = await DecisionService().list_platform(session, status=status, limit=limit, offset=offset)
    return [admin_model(r) for r in rows]


@router.post(
    "/organizations/{organization_id}/decision",
    openapi_extra=_DECISION_BODY_OPENAPI,
)
async def decide_organization(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("platform.orgs.decide", "write"))],
    _admin: Annotated[object, Depends(platform_admin)],
    body: Annotated[DecisionRequest, Depends(parsed_body(DecisionRequest, after=platform_admin))],
    session: _Session,
) -> OrganizationAdminModel:
    try:
        parsed = UUID(organization_id)
    except ValueError:
        raise AppError(404, "not_found", "Resource not found.") from None
    row = await DecisionService().decide(session, parsed, body)
    return admin_model(row)
