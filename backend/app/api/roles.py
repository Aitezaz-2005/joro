"""Permission catalog and organization role routes.

Same dependency order as ``organizations.py``. Writes require ``roles.manage``. The role
list needs only an operational membership. Role IDs come from the path and are checked
against the path organization in the database.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import authenticated, get_rls_session, parsed_body, rate_limit
from app.auth.models import AuthContext
from app.auth.tenancy import ROLES_MANAGE, PermissionContext, operational_member
from app.organizations.schemas import OrganizationContext
from app.rbac import schemas
from app.rbac.service import RoleService

router = APIRouter(tags=["roles"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Auth = Annotated[AuthContext, Depends(authenticated)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]
_CanManage = Annotated[PermissionContext, Depends(ROLES_MANAGE)]


@router.get("/permissions")
async def list_permissions(
    _limit: Annotated[None, Depends(rate_limit("orgs.permissions", "read"))],
    _ctx: _Auth,
    session: _Session,
) -> list[schemas.PermissionModel]:
    return await RoleService().permissions(session)


@router.get("/organizations/{organization_id}/roles")
async def list_roles(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.roles", "read"))],
    ctx: _Operational,
    session: _Session,
) -> list[schemas.RoleModel]:
    return await RoleService().list(session, ctx)


@router.post(
    "/organizations/{organization_id}/roles",
    status_code=201,
    openapi_extra=body_schema(schemas.RoleCreate),
)
async def create_role(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.role_create", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.RoleCreate, Depends(parsed_body(schemas.RoleCreate, after=ROLES_MANAGE))
    ],
    session: _Session,
) -> schemas.RoleModel:
    return await RoleService().create(session, ctx, body)


@router.patch(
    "/organizations/{organization_id}/roles/{role_id}",
    openapi_extra=body_schema(schemas.RoleUpdate),
)
async def update_role(
    organization_id: str,
    role_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.role_update", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.RoleUpdate, Depends(parsed_body(schemas.RoleUpdate, after=ROLES_MANAGE))
    ],
    session: _Session,
) -> schemas.RoleModel:
    return await RoleService().update(session, ctx, parse_path_uuid(role_id), body)


@router.delete("/organizations/{organization_id}/roles/{role_id}", status_code=204)
async def delete_role(
    organization_id: str,
    role_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.role_delete", "write"))],
    ctx: _CanManage,
    session: _Session,
) -> None:
    await RoleService().delete(session, ctx, parse_path_uuid(role_id))
