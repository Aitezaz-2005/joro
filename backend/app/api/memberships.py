"""Membership routes: applications, own access, directory, member list, decisions, leave, roles.

Dependency order on each route: ``rate_limit`` (verifies the token first), then exactly one
access kind (``authenticated``, ``member``, ``operational_member`` or ``permission``), then
``parsed_body`` with ``after`` set to the same access dependency so a foreign organization
returns 404 before any body is read. The organization ID comes from the URL path only.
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
from app.auth.tenancy import (
    MEMBERS_MANAGE,
    MEMBERS_VIEW,
    ROLES_MANAGE,
    PermissionContext,
    member,
    operational_member,
)
from app.organizations.schemas import OrganizationContext
from app.rbac import schemas
from app.rbac.service import MembershipService

router = APIRouter(tags=["memberships"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Auth = Annotated[AuthContext, Depends(authenticated)]
_Member = Annotated[OrganizationContext, Depends(member)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]
_CanView = Annotated[PermissionContext, Depends(MEMBERS_VIEW)]
_CanManage = Annotated[PermissionContext, Depends(MEMBERS_MANAGE)]
_CanAssign = Annotated[PermissionContext, Depends(ROLES_MANAGE)]

_Limit = Annotated[int, Query(ge=1, le=schemas.MAX_PAGE_LIMIT)]
_Offset = Annotated[int, Query(ge=0, le=100_000)]
MembershipStatusFilter = Literal["pending", "active", "rejected", "left", "removed", "suspended"]


class LeaveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    membership_id: UUID | None
    status: Literal["left"] = "left"


@router.post(
    "/membership-applications",
    status_code=201,
    openapi_extra=body_schema(schemas.ApplicationCreate),
)
async def apply_for_membership(
    _limit: Annotated[None, Depends(rate_limit("orgs.apply", "write"))],
    _ctx: _Auth,
    body: Annotated[schemas.ApplicationCreate, Depends(parsed_body(schemas.ApplicationCreate))],
    session: _Session,
) -> schemas.ApplicationModel:
    return await MembershipService().apply(session, body.slug)


@router.get("/me/membership-applications")
async def list_my_applications(
    _limit: Annotated[None, Depends(rate_limit("orgs.applications", "read"))],
    _ctx: _Auth,
    session: _Session,
) -> list[schemas.ApplicationModel]:
    return await MembershipService().my_applications(session)


@router.get("/organizations/{organization_id}/me/permissions")
async def get_my_permissions(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.access", "read"))],
    ctx: _Member,
    session: _Session,
) -> schemas.AccessModel:
    return await MembershipService().access(session, ctx)


@router.get("/organizations/{organization_id}/directory")
async def get_directory(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.directory", "read"))],
    ctx: _Operational,
    session: _Session,
    limit: _Limit = schemas.MAX_PAGE_LIMIT,
    offset: _Offset = 0,
) -> schemas.Page[schemas.DirectoryEntry]:
    return await MembershipService().directory(session, ctx, limit=limit, offset=offset)


@router.get("/organizations/{organization_id}/memberships")
async def list_memberships(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.members", "read"))],
    ctx: _CanView,
    session: _Session,
    status: MembershipStatusFilter | None = None,
    core_team: bool | None = None,
    limit: _Limit = schemas.MAX_PAGE_LIMIT,
    offset: _Offset = 0,
) -> schemas.Page[schemas.MembershipModel]:
    return await MembershipService().list_members(
        session, ctx, status=status, core_team=core_team, limit=limit, offset=offset
    )


@router.post(
    "/organizations/{organization_id}/memberships/{membership_id}/decision",
    openapi_extra=body_schema(schemas.MembershipDecision),
)
async def decide_membership(
    organization_id: str,
    membership_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.decide_member", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.MembershipDecision,
        Depends(parsed_body(schemas.MembershipDecision, after=MEMBERS_MANAGE)),
    ],
    session: _Session,
) -> schemas.MembershipModel:
    target = parse_path_uuid(membership_id)
    return await MembershipService().decide(session, ctx, target, body.decision)


@router.post("/organizations/{organization_id}/memberships/me/leave")
async def leave_organization(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.leave", "write"))],
    ctx: _Operational,
    session: _Session,
) -> LeaveResult:
    await MembershipService().leave(session, ctx)
    return LeaveResult(membership_id=ctx.membership_id)


@router.put(
    "/organizations/{organization_id}/memberships/{membership_id}/roles",
    openapi_extra=body_schema(schemas.MembershipRolesReplace),
)
async def replace_membership_roles(
    organization_id: str,
    membership_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.member_roles", "write"))],
    ctx: _CanAssign,
    body: Annotated[
        schemas.MembershipRolesReplace,
        Depends(parsed_body(schemas.MembershipRolesReplace, after=ROLES_MANAGE)),
    ],
    session: _Session,
) -> schemas.MembershipModel:
    target = parse_path_uuid(membership_id)
    return await MembershipService().set_roles(session, ctx, target, list(body.role_ids))
