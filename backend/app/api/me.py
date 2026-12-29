"""Current-user profile routes. The acting user always comes from the verified token.

Dependency order on each route: ``rate_limit`` (which verifies the token first),
then ``authenticated``, then ``parsed_body``. No user ID in the path or query and
no cookies.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    authenticated,
    get_rls_session,
    parsed_body,
    rate_limit,
)
from app.auth.models import AuthContext, ProfileRow
from app.events import schemas as event_schemas
from app.events.cursor import MAX_CURSOR_LENGTH
from app.events.service import DEFAULT_PAGE_LIMIT, RegistrationService
from app.profiles.schemas import (
    EmptyBody,
    ProfileModel,
    ProfileUpdate,
    profile_from_row,
)
from app.profiles.service import ProfileService

router = APIRouter(prefix="/me", tags=["me"])

_Ctx = Annotated[AuthContext, Depends(authenticated)]
_Session = Annotated[AsyncSession, Depends(get_rls_session)]


def _body_schema(model: type[ProfileUpdate] | type[EmptyBody]) -> dict[str, Any]:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema(mode="validation")}},
        }
    }


def _to_model(row: ProfileRow, email: str) -> ProfileModel:
    return profile_from_row(asdict(row), email)


@router.get("")
async def get_me(
    _limit: Annotated[None, Depends(rate_limit("me.get", "read"))],
    ctx: _Ctx,
) -> ProfileModel:
    return _to_model(ctx.profile, ctx.identity.email)


@router.get("/registrations")
async def list_my_registrations(
    _limit: Annotated[None, Depends(rate_limit("me.registrations", "read"))],
    _ctx: _Ctx,
    session: _Session,
    limit: Annotated[int, Query(ge=1, le=event_schemas.MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)] = None,
) -> event_schemas.Page[event_schemas.MyRegistrationModel]:
    return await RegistrationService().my_registrations(session, limit=limit, cursor=cursor)


@router.patch("", openapi_extra=_body_schema(ProfileUpdate))
async def update_me(
    _limit: Annotated[None, Depends(rate_limit("me.update", "write"))],
    ctx: _Ctx,
    body: Annotated[ProfileUpdate, Depends(parsed_body(ProfileUpdate))],
    session: _Session,
) -> ProfileModel:
    row = await ProfileService().update_display_name(
        session, ctx.identity.user_id, body.display_name
    )
    return _to_model(row, ctx.identity.email)


@router.post("/deactivation-request", openapi_extra=_body_schema(EmptyBody))
async def request_deactivation(
    _limit: Annotated[None, Depends(rate_limit("me.deactivate", "write"))],
    ctx: _Ctx,
    _body: Annotated[EmptyBody, Depends(parsed_body(EmptyBody))],
    session: _Session,
) -> ProfileModel:
    row = await ProfileService().request_deactivation(session, ctx.identity.user_id)
    return _to_model(row, ctx.identity.email)
