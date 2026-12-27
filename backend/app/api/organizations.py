"""Organization routes: application, categories, my organizations, detail, settings, transfer.

Dependency order on each route: ``rate_limit`` (verifies the token first), then exactly
one access kind (``authenticated``, ``member`` or ``owner``), then ``parsed_body``
with ``after`` set to the same access kind so a foreign organization returns 404
before any body is read. The organization ID comes from the URL path only.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    authenticated,
    get_identity,
    get_rls_session,
    parsed_body,
    rate_limit,
)
from app.auth.models import AuthContext
from app.auth.tenancy import member, owner
from app.organizations import schemas
from app.organizations.schemas import (
    CategoryModel,
    MyOrganizationsModel,
    OrganizationContext,
    OrganizationCreate,
    OrganizationModel,
    OrganizationOwnerModel,
    OrganizationUpdate,
    OwnershipTransfer,
)
from app.organizations.service import OrganizationService, OwnershipService

router = APIRouter(tags=["organizations"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Auth = Annotated[AuthContext, Depends(authenticated)]
_Member = Annotated[OrganizationContext, Depends(member)]
_Owner = Annotated[OrganizationContext, Depends(owner)]


def _body_schema(model: type[Any]) -> dict[str, Any]:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema(mode="validation")}},
        }
    }


@router.post("/organizations", status_code=201, openapi_extra=_body_schema(OrganizationCreate))
async def create_organization(
    _limit: Annotated[None, Depends(rate_limit("orgs.create", "write"))],
    ctx: _Auth,
    body: Annotated[OrganizationCreate, Depends(parsed_body(OrganizationCreate))],
    session: _Session,
) -> OrganizationModel:
    row = await OrganizationService().create(session, ctx.identity.user_id, body)
    return schemas.organization_model(row)


@router.get("/organization-categories")
async def list_categories(
    _limit: Annotated[None, Depends(rate_limit("orgs.categories", "read"))],
    _ctx: _Auth,
    session: _Session,
) -> list[CategoryModel]:
    return await OrganizationService().categories(session)


@router.get("/me/organizations")
async def list_my_organizations(
    _limit: Annotated[None, Depends(rate_limit("orgs.mine", "read"))],
    _ctx: _Auth,
    session: _Session,
) -> MyOrganizationsModel:
    return await OrganizationService().list_mine(session)


@router.get("/organizations/{organization_id}")
async def get_organization(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.get", "read"))],
    ctx: _Member,
    session: _Session,
) -> OrganizationOwnerModel | OrganizationModel:
    row = await OrganizationService().detail(session, ctx)
    return OrganizationService.to_model(row)


@router.patch("/organizations/{organization_id}", openapi_extra=_body_schema(OrganizationUpdate))
async def update_organization(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.update", "write"))],
    ctx: _Owner,
    body: Annotated[OrganizationUpdate, Depends(parsed_body(OrganizationUpdate, after=owner))],
    session: _Session,
) -> OrganizationOwnerModel:
    row = await OrganizationService().update(session, ctx, body)
    return schemas.owner_model(row)


@router.post(
    "/organizations/{organization_id}/ownership-transfer",
    openapi_extra=_body_schema(OwnershipTransfer),
)
async def transfer_ownership(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.transfer", "write"))],
    ctx: _Owner,
    body: Annotated[OwnershipTransfer, Depends(parsed_body(OwnershipTransfer, after=owner))],
    session: _Session,
    claims: Annotated[Any, Depends(get_identity)],
) -> OrganizationOwnerModel:
    row = await OwnershipService().transfer(session, ctx, claims.user_id, body)
    return schemas.owner_model(row)
