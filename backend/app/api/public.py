"""Unauthenticated public organization routes.

No authentication and no per-user rate limit counter (D-2). The only access
kind is the ``public_route`` marker. The session runs as ``app_authenticated``
with empty claims (D-10) and reads the ``public_organizations`` view only.
The ``/api/v1/public`` prefix is listed in ``PUBLIC_ROUTE_PREFIXES`` (``app/auth/dependencies.py``).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import public_route
from app.db.rls import get_public_session
from app.events import schemas as event_schemas
from app.events.cursor import MAX_CURSOR_LENGTH
from app.events.service import DEFAULT_PAGE_LIMIT, PublicEventService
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


@router.get("/organizations/{slug}/events")
async def list_public_events(
    slug: str,
    session: _Session,
    limit: Annotated[int, Query(ge=1, le=event_schemas.MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)] = None,
) -> event_schemas.Page[event_schemas.PublicEventModel]:
    # Requirement 17.5: an organization that is not approved is not found (the view only lists
    # approved organizations), instead of an empty page.
    await PublicService().get(session, slug)
    return await PublicEventService().list_events(session, slug, limit=limit, cursor=cursor)


@router.get("/organizations/{slug}/events/{event_id}")
async def get_public_event(
    slug: str, event_id: UUID, session: _Session
) -> event_schemas.PublicEventModel:
    return await PublicEventService().get_event(session, slug, event_id)
