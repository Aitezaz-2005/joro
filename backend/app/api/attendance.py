"""Attendance routes: QR check-in, manual check-in, attendance summary, and reversal.

Dependency order on each route: ``rate_limit`` (verifies the token first), then exactly one
access kind, then ``parsed_body`` with ``after`` set to the same access dependency, so a
non-member gets 404 and a caller without ``attendance.scan`` gets 403 before any body is
read. QR check-in uses the ``scan`` rate-limit class so a busy door does not hit the write
limit. The organization ID comes from the URL path only. The attendance summary uses
``operational_member`` and the database function checks ``attendance.view`` (D-1, D-2).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._openapi import body_schema, parse_path_uuid
from app.auth.dependencies import get_rls_session, parsed_body, rate_limit
from app.auth.tenancy import (
    ATTENDANCE_REVERSE,
    ATTENDANCE_SCAN,
    PermissionContext,
    operational_member,
)
from app.events import schemas
from app.events.service import DEFAULT_PAGE_LIMIT, AttendanceService
from app.organizations.schemas import OrganizationContext

router = APIRouter(tags=["attendance"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]
_CanScan = Annotated[PermissionContext, Depends(ATTENDANCE_SCAN)]
_CanReverse = Annotated[PermissionContext, Depends(ATTENDANCE_REVERSE)]

_Limit = Annotated[int, Query(ge=1, le=schemas.MAX_PAGE_LIMIT)]
_Cursor = Annotated[str | None, Query(max_length=512)]


@router.post(
    "/organizations/{organization_id}/events/{event_id}/check-ins",
    status_code=201,
    openapi_extra=body_schema(schemas.CheckInScan),
)
async def check_in(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("checkins.scan", "scan"))],
    ctx: _CanScan,
    body: Annotated[
        schemas.CheckInScan, Depends(parsed_body(schemas.CheckInScan, after=ATTENDANCE_SCAN))
    ],
    session: _Session,
) -> schemas.CheckInResult:
    return await AttendanceService().check_in(session, ctx, parse_path_uuid(event_id), body)


@router.post(
    "/organizations/{organization_id}/events/{event_id}/check-ins/manual",
    status_code=201,
    openapi_extra=body_schema(schemas.ManualCheckIn),
)
async def manual_check_in(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("checkins.manual", "write"))],
    ctx: _CanScan,
    body: Annotated[
        schemas.ManualCheckIn, Depends(parsed_body(schemas.ManualCheckIn, after=ATTENDANCE_SCAN))
    ],
    session: _Session,
) -> schemas.CheckInResult:
    return await AttendanceService().manual_check_in(session, ctx, parse_path_uuid(event_id), body)


@router.get("/organizations/{organization_id}/events/{event_id}/attendance")
async def attendance_summary(
    organization_id: str,
    event_id: str,
    _limit: Annotated[None, Depends(rate_limit("attendance.read", "read"))],
    ctx: _Operational,
    session: _Session,
    limit: _Limit = DEFAULT_PAGE_LIMIT,
    cursor: _Cursor = None,
) -> schemas.AttendanceSummary:
    return await AttendanceService().summary(
        session, ctx, parse_path_uuid(event_id), limit=limit, cursor=cursor
    )


@router.post(
    "/organizations/{organization_id}/check-ins/{check_in_id}/reversal",
    status_code=204,
    openapi_extra=body_schema(schemas.CheckInReversal),
)
async def reverse_check_in(
    organization_id: str,
    check_in_id: str,
    _limit: Annotated[None, Depends(rate_limit("checkins.reverse", "write"))],
    ctx: _CanReverse,
    body: Annotated[
        schemas.CheckInReversal,
        Depends(parsed_body(schemas.CheckInReversal, after=ATTENDANCE_REVERSE)),
    ],
    session: _Session,
) -> None:
    await AttendanceService().reverse(session, ctx, parse_path_uuid(check_in_id), body)
