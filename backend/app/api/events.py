"""Event and ticket type routes.

Dependency order on each route: ``rate_limit`` (verifies the token first), then exactly one
access kind (``operational_member`` or ``permission``), then ``parsed_body`` with ``after``
set to the same access dependency so a foreign organization returns 404 and a missing
permission returns 403 before any body is read. The organization ID comes from the URL path
only. Authorization, state, and audit rules live in the ``app.*`` database functions.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import get_rls_session, parsed_body, rate_limit
from app.auth.tenancy import (
    EVENTS_MANAGE,
    EVENTS_PUBLISH,
    PermissionContext,
    operational_member,
)
from app.events import schemas
from app.events.service import DEFAULT_PAGE_LIMIT, EventService
from app.organizations.schemas import OrganizationContext

router = APIRouter(tags=["events"])

# A 5000-character description can take up to 30 KB once JSON-escaped, so the default 4 KiB
# body limit would answer 413 for bodies the schema accepts.
EVENT_BODY_MAX_BYTES = 64 * 1024

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]
_CanManage = Annotated[PermissionContext, Depends(EVENTS_MANAGE)]
_CanPublish = Annotated[PermissionContext, Depends(EVENTS_PUBLISH)]

_Limit = Annotated[int, Query(ge=1, le=schemas.MAX_PAGE_LIMIT)]
_Cursor = Annotated[str | None, Query(max_length=512)]
EventStatusFilter = Literal["draft", "published", "cancelled", "completed", "archived"]

_BASE = "/organizations/{organization_id}/events"


@router.get(_BASE)
async def list_events(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.list", "read"))],
    ctx: _Operational,
    session: _Session,
    status: EventStatusFilter | None = None,
    limit: _Limit = DEFAULT_PAGE_LIMIT,
    cursor: _Cursor = None,
) -> schemas.Page[schemas.EventModel]:
    return await EventService().list_events(session, ctx, status=status, limit=limit, cursor=cursor)


@router.post(_BASE, status_code=201, openapi_extra=body_schema(schemas.EventCreate))
async def create_event(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.EventCreate,
        Depends(
            parsed_body(schemas.EventCreate, after=EVENTS_MANAGE, max_bytes=EVENT_BODY_MAX_BYTES)
        ),
    ],
    session: _Session,
) -> schemas.EventModel:
    return await EventService().create(session, ctx, body)


@router.get(_BASE + "/{event_id}")
async def get_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.read", "read"))],
    ctx: _Operational,
    session: _Session,
) -> schemas.EventModel:
    return await EventService().get(session, ctx, parse_path_uuid(event_id))


@router.patch(_BASE + "/{event_id}", openapi_extra=body_schema(schemas.EventUpdate))
async def update_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.EventUpdate,
        Depends(
            parsed_body(schemas.EventUpdate, after=EVENTS_MANAGE, max_bytes=EVENT_BODY_MAX_BYTES)
        ),
    ],
    session: _Session,
) -> schemas.EventModel:
    return await EventService().update(session, ctx, parse_path_uuid(event_id), body)


@router.post(_BASE + "/{event_id}/publish")
async def publish_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanPublish,
    session: _Session,
) -> schemas.EventModel:
    return await EventService().publish(session, ctx, parse_path_uuid(event_id))


@router.post(_BASE + "/{event_id}/cancel", openapi_extra=body_schema(schemas.CancelReason))
async def cancel_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.CancelReason, Depends(parsed_body(schemas.CancelReason, after=EVENTS_MANAGE))
    ],
    session: _Session,
) -> schemas.EventModel:
    return await EventService().cancel(session, ctx, parse_path_uuid(event_id), body)


@router.post(_BASE + "/{event_id}/complete")
async def complete_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    session: _Session,
) -> schemas.EventModel:
    return await EventService().complete(session, ctx, parse_path_uuid(event_id))


@router.post(_BASE + "/{event_id}/archive")
async def archive_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    session: _Session,
) -> schemas.EventModel:
    return await EventService().archive(session, ctx, parse_path_uuid(event_id))


@router.post(
    _BASE + "/{event_id}/ticket-types",
    status_code=201,
    openapi_extra=body_schema(schemas.TicketTypeCreate),
)
async def create_ticket_type(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.TicketTypeCreate,
        Depends(parsed_body(schemas.TicketTypeCreate, after=EVENTS_MANAGE)),
    ],
    session: _Session,
) -> schemas.TicketTypeModel:
    return await EventService().create_ticket_type(session, ctx, parse_path_uuid(event_id), body)


@router.patch(
    _BASE + "/{event_id}/ticket-types/{ticket_type_id}",
    openapi_extra=body_schema(schemas.TicketTypeUpdate),
)
async def update_ticket_type(
    organization_id: str,
    event_id: str,
    ticket_type_id: str,
    _limit: Annotated[None, Depends(rate_limit("events.write", "write"))],
    ctx: _CanManage,
    body: Annotated[
        schemas.TicketTypeUpdate,
        Depends(parsed_body(schemas.TicketTypeUpdate, after=EVENTS_MANAGE)),
    ],
    session: _Session,
) -> schemas.TicketTypeModel:
    target: UUID = parse_path_uuid(ticket_type_id)
    return await EventService().update_ticket_type(
        session, ctx, parse_path_uuid(event_id), target, body
    )
