"""Registration routes: register, participant list, cancel, ticket issue.

Dependency order on each route: ``rate_limit`` (verifies the token first), then
``operational_member`` (404 for non-members, 403 for a non-operational organization), then
``parsed_body`` with ``after=operational_member`` where a body exists. Every route uses the one
access kind ``operational_member``. Finer checks run in the database function under its lock:
the participant list checks that the event exists before it checks ``registrations.view``, and
cancel and ticket issue check the registrant or ``events.manage``. The organization ID comes
from the URL path only. Ticket tokens appear only in the response of the call that creates them
and are never logged.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import get_rls_session, parsed_body, rate_limit
from app.auth.tenancy import operational_member
from app.events import schemas
from app.events.export import RegistrationExportService
from app.events.service import RegistrationService, TicketService
from app.organizations.schemas import OrganizationContext

router = APIRouter(tags=["registrations"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]

_Limit = Annotated[int, Query(ge=1, le=schemas.MAX_PAGE_LIMIT)]
_Cursor = Annotated[str | None, Query(max_length=512)]
_Status = Annotated[schemas.RegistrationStatus | None, Query()]


@router.post(
    "/organizations/{organization_id}/events/{event_id}/registrations",
    status_code=201,
    openapi_extra=body_schema(schemas.RegistrationCreate),
)
async def register_for_event(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("registrations.create", "write"))],
    ctx: _Operational,
    body: Annotated[
        schemas.RegistrationCreate,
        Depends(parsed_body(schemas.RegistrationCreate, after=operational_member)),
    ],
    session: _Session,
) -> schemas.RegistrationCreated:
    return await RegistrationService().register(session, ctx, parse_path_uuid(event_id), body)


@router.get("/organizations/{organization_id}/events/{event_id}/registrations")
async def list_registrations(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("registrations.list", "read"))],
    ctx: _Operational,
    session: _Session,
    status: _Status = None,
    limit: _Limit = schemas.MAX_PAGE_LIMIT,
    cursor: _Cursor = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> schemas.Page[schemas.ParticipantModel]:
    return await RegistrationService().list_participants(
        session, ctx, parse_path_uuid(event_id), status=status, limit=limit, cursor=cursor, q=q
    )


@router.get(
    "/organizations/{organization_id}/events/{event_id}/registrations/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV of registrations."}},
)
async def export_registrations(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("registrations.export", "write"))],
    ctx: _Operational,
    session: _Session,
) -> Response:
    # registrations.view is checked in the database function after the event is found.
    parsed = parse_path_uuid(event_id)
    body = await RegistrationExportService().export(session, ctx.organization_id, parsed)
    return Response(
        content=body.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="registrations-{parsed}.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/organizations/{organization_id}/registrations/{registration_id}/cancel",
    response_model=schemas.RegistrationModel,
    responses={204: {"description": "Cancelled. The caller cannot read the registration back."}},
)
async def cancel_registration(
    organization_id: str,
    registration_id: str,
    _limit: Annotated[None, Depends(rate_limit("registrations.cancel", "write"))],
    ctx: _Operational,
    session: _Session,
) -> schemas.RegistrationModel | Response:
    result = await RegistrationService().cancel(session, ctx, parse_path_uuid(registration_id))
    if result is None:
        # A manager with events.manage but without registrations.view cancelled another
        # user's registration. The cancel is committed. There is nothing readable to return.
        return Response(status_code=204)
    return result


@router.post("/organizations/{organization_id}/registrations/{registration_id}/ticket")
async def issue_ticket(
    organization_id: str,
    registration_id: str,
    _limit: Annotated[None, Depends(rate_limit("tickets.issue", "write"))],
    ctx: _Operational,
    session: _Session,
) -> schemas.TicketIssued:
    return await TicketService().issue(session, ctx, parse_path_uuid(registration_id))
