"""Unauthenticated public organization routes.

No authentication and no per-user rate limit counter (D-2). The only access
kind is the ``public_route`` marker. The session runs as ``app_authenticated``
with empty claims (D-10) and reads the ``public_organizations`` view only.
The ``/api/v1/public`` prefix is listed in ``PUBLIC_ROUTE_PREFIXES`` (``app/auth/dependencies.py``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import public_route
from app.db.rls import get_public_session
from app.organizations.schemas import PublicOrganization
from app.organizations.service import PublicService

router = APIRouter(
    prefix="/public",
    tags=["public"],
    dependencies=[Depends(public_route)],
)

_Session = Annotated[AsyncSession, Depends(get_public_session)]


@router.get("/organizations")
async def list_public_organizations(
    session: _Session,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> list[PublicOrganization]:
    return await PublicService().list(session, limit=limit, offset=offset)


@router.get("/organizations/{slug}")
async def get_public_organization(slug: str, session: _Session) -> PublicOrganization:
    return await PublicService().get(session, slug)
