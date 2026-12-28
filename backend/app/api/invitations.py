"""Invitation routes. The invitation link is a development simulation (no email is sent).

Creating, listing, and revoking require ``team.invite``. Accepting needs only an
authenticated account whose verified email matches the invitation. The token never
appears in a URL path or query string, only in the request body.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import authenticated, get_rls_session, parsed_body, rate_limit
from app.auth.models import AuthContext
from app.auth.tenancy import TEAM_INVITE, PermissionContext
from app.rbac import schemas
from app.rbac.service import InvitationService

router = APIRouter(tags=["invitations"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Auth = Annotated[AuthContext, Depends(authenticated)]
_CanInvite = Annotated[PermissionContext, Depends(TEAM_INVITE)]

_Limit = Annotated[int, Query(ge=1, le=schemas.MAX_PAGE_LIMIT)]
_Offset = Annotated[int, Query(ge=0, le=100_000)]
InvitationStatusFilter = Literal["pending", "accepted", "revoked", "expired"]


class AcceptResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: UUID


@router.post("/invitations/accept", openapi_extra=body_schema(schemas.InvitationAccept))
async def accept_invitation(
    _limit: Annotated[None, Depends(rate_limit("orgs.invite_accept", "write"))],
    _ctx: _Auth,
    body: Annotated[schemas.InvitationAccept, Depends(parsed_body(schemas.InvitationAccept))],
    session: _Session,
) -> AcceptResult:
    organization_id = await InvitationService().accept(session, body)
    return AcceptResult(organization_id=organization_id)


@router.post(
    "/organizations/{organization_id}/invitations",
    status_code=201,
    openapi_extra=body_schema(schemas.InvitationCreate),
)
async def create_invitation(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.invite_create", "write"))],
    ctx: _CanInvite,
    body: Annotated[
        schemas.InvitationCreate, Depends(parsed_body(schemas.InvitationCreate, after=TEAM_INVITE))
    ],
    session: _Session,
) -> schemas.InvitationCreatedModel:
    return await InvitationService().create(session, ctx, body)


@router.get("/organizations/{organization_id}/invitations")
async def list_invitations(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.invite_list", "read"))],
    ctx: _CanInvite,
    session: _Session,
    status: InvitationStatusFilter | None = None,
    limit: _Limit = schemas.MAX_PAGE_LIMIT,
    offset: _Offset = 0,
) -> schemas.Page[schemas.InvitationModel]:
    return await InvitationService().list(session, ctx, status=status, limit=limit, offset=offset)


@router.post("/organizations/{organization_id}/invitations/{invitation_id}/revoke")
async def revoke_invitation(
    organization_id: str,
    invitation_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.invite_revoke", "write"))],
    ctx: _CanInvite,
    session: _Session,
) -> schemas.InvitationModel:
    return await InvitationService().revoke(session, ctx, parse_path_uuid(invitation_id))
