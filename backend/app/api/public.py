"""Unauthenticated public routes.

No authentication. The only access kind is the ``public_route`` marker. The session runs
as ``app_authenticated`` with empty claims (D-10) and reads through the
``public_organizations`` view or ``app.public_*`` SECURITY DEFINER functions only.
The ``/api/v1/public`` prefix is listed in ``PUBLIC_ROUTE_PREFIXES`` (``app/auth/dependencies.py``).

Spec 09 adds the cross-organization event search, guest registration, guest cancel, and
the ticket-by-link lookup. The two writes are rate limited by client IP, and registration
also by the normalized email, through ``app.ratelimit.public`` (hashed keys only). Ticket
tokens and emails are never logged.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import parsed_body, public_route
from app.db.rls import get_public_session
from app.events import schemas as event_schemas
from app.events.cursor import MAX_CURSOR_LENGTH
from app.events.guest import (
    MAX_QUERY_LENGTH,
    PUBLIC_SEARCH_DEFAULT_LIMIT,
    PUBLIC_SEARCH_MAX_LIMIT,
    GuestCancel,
    GuestRegistrationCreate,
    GuestRegistrationCreated,
    GuestRegistrationService,
    PublicSearchEventModel,
    PublicSearchService,
    PublicTicketModel,
    PublicTicketService,
    TicketLookup,
)
from app.events.service import DEFAULT_PAGE_LIMIT, PublicEventService
from app.organizations.schemas import PublicOrganization
from app.organizations.service import PublicService
from app.ratelimit.public import (
    PUBLIC_EMAIL_LIMIT_PER_MINUTE,
    PUBLIC_IP_LIMIT_PER_MINUTE,
    PUBLIC_TICKET_LOOKUP_PER_MINUTE,
    client_ip,
    enforce_public_limit,
)

router = APIRouter(
    prefix="/public",
    tags=["public"],
    dependencies=[Depends(public_route)],
)

_Session = Annotated[AsyncSession, Depends(get_public_session)]


async def _ip_limit_register(request: Request) -> None:
    await enforce_public_limit(
        request, "public.register", "ip", client_ip(request), PUBLIC_IP_LIMIT_PER_MINUTE
    )


async def _ip_limit_cancel(request: Request) -> None:
    await enforce_public_limit(
        request, "public.cancel", "ip", client_ip(request), PUBLIC_IP_LIMIT_PER_MINUTE
    )


@router.get("/events")
async def search_public_events(
    session: _Session,
    q: Annotated[str | None, Query(max_length=MAX_QUERY_LENGTH)] = None,
    category: Annotated[str | None, Query(max_length=30, pattern=r"^[a-z_]{2,30}$")] = None,
    limit: Annotated[int, Query(ge=1, le=PUBLIC_SEARCH_MAX_LIMIT)] = PUBLIC_SEARCH_DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)] = None,
) -> event_schemas.Page[PublicSearchEventModel]:
    return await PublicSearchService().search(
        session, q=q, category=category, limit=limit, cursor=cursor
    )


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


@router.post(
    "/organizations/{slug}/events/{event_id}/registrations",
    status_code=201,
    openapi_extra=body_schema(GuestRegistrationCreate),
)
async def register_guest(
    request: Request,
    slug: str,
    event_id: str,
    _ip_limit: Annotated[None, Depends(_ip_limit_register)],
    body: Annotated[
        GuestRegistrationCreate,
        Depends(parsed_body(GuestRegistrationCreate, after=_ip_limit_register)),
    ],
    session: _Session,
) -> GuestRegistrationCreated:
    # The email limit runs after the body is validated, on the normalized email.
    await enforce_public_limit(
        request, "public.register", "email", body.email, PUBLIC_EMAIL_LIMIT_PER_MINUTE
    )
    return await GuestRegistrationService().register(session, slug, parse_path_uuid(event_id), body)


@router.post(
    "/registrations/{registration_id}/cancel",
    status_code=204,
    openapi_extra=body_schema(GuestCancel),
)
async def cancel_guest_registration(
    registration_id: str,
    _ip_limit: Annotated[None, Depends(_ip_limit_cancel)],
    body: Annotated[GuestCancel, Depends(parsed_body(GuestCancel, after=_ip_limit_cancel))],
    session: _Session,
) -> Response:
    await GuestRegistrationService().cancel(session, parse_path_uuid(registration_id), body)
    return Response(status_code=204)


async def _ip_limit_ticket(request: Request) -> None:
    await enforce_public_limit(
        request, "public.ticket", "ip", client_ip(request), PUBLIC_TICKET_LOOKUP_PER_MINUTE
    )


@router.post("/tickets/lookup", openapi_extra=body_schema(TicketLookup))
async def get_ticket_by_link(
    _ip_limit: Annotated[None, Depends(_ip_limit_ticket)],
    body: Annotated[TicketLookup, Depends(parsed_body(TicketLookup, after=_ip_limit_ticket))],
    session: _Session,
) -> PublicTicketModel:
    # The token travels in the body, never in a URL path or query string, so proxy and
    # host access logs never see it (same rule as invitation tokens).
    return await PublicTicketService().get(session, body.token)
