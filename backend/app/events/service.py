"""Event services.

This module holds every events service. ``EventService`` is first. ``RegistrationService``,
``TicketService``, ``AttendanceService``, and ``PublicEventService`` are appended below it by
later tasks and share the helpers in the "shared helpers" section.

Every method runs inside the caller's single RLS transaction and never commits, so an
exception rolls back every step. Authorization, state, window, capacity, and audit rules
live in the ``app.*`` database functions. The repository translates their errors to
``AppError``. ``now`` is used only for the informational derived states in responses (D-5).
The database clock decides every write rule.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final
from uuid import UUID

import structlog

from app.audit.service import _current_request_id
from app.core.errors import AppError
from app.events import schemas
from app.events.cursor import decode_cursor, encode_cursor
from app.events.repository import EventsRepository
from app.events.tokens import generate_token, hash_token, is_well_formed
from app.rbac.repository import RbacRepository

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.auth.tenancy import PermissionContext
    from app.events.repository import Row
    from app.organizations.schemas import OrganizationContext

# ---------------------------------------------------------------- shared helpers

STORED_STATES: Final = frozenset({"draft", "published", "cancelled", "completed", "archived"})
DEFAULT_PAGE_LIMIT: Final = 20
MANAGE: Final = "events.manage"
VIEW_REGISTRATIONS: Final = "registrations.view"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _not_found() -> AppError:
    return AppError(404, "not_found", "Resource not found.")


def _clamp_limit(limit: int) -> int:
    return max(1, min(limit, schemas.MAX_PAGE_LIMIT))


def _decode(cursor: str | None) -> tuple[datetime, UUID] | None:
    return decode_cursor(cursor) if cursor else None


async def _permission_codes(
    session: AsyncSession, ctx: OrganizationContext, rbac: RbacRepository
) -> frozenset[str]:
    """Permission codes of the caller. Read from the database, never cached."""
    permissions = getattr(ctx, "permissions", None)
    if permissions is not None:
        return frozenset(permissions)
    return frozenset(await rbac.my_permission_codes(session, ctx.organization_id))


# ---------------------------------------------------------------- EventService


class EventService:
    """Events and ticket types: write, transition, list, and detail."""

    def __init__(
        self,
        repository: EventsRepository | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        rbac: RbacRepository | None = None,
    ) -> None:
        self._repo = repository or EventsRepository()
        self._clock: Callable[[], datetime] = clock or _utc_now
        self._rbac = rbac or RbacRepository()

    # ---- writes -----------------------------------------------------------

    async def create(
        self, session: AsyncSession, ctx: PermissionContext, body: schemas.EventCreate
    ) -> schemas.EventModel:
        event_id = await self._repo.create_event(
            session,
            ctx.organization_id,
            body.model_dump(exclude_unset=True),
            request_id=_current_request_id(),
        )
        return await self._load_one(session, ctx, event_id)

    async def update(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        event_id: UUID,
        body: schemas.EventUpdate,
    ) -> schemas.EventModel:
        await self._repo.update_event(
            session,
            ctx.organization_id,
            event_id,
            body.model_dump(exclude_unset=True),
            request_id=_current_request_id(),
        )
        return await self._load_one(session, ctx, event_id)

    async def publish(
        self, session: AsyncSession, ctx: PermissionContext, event_id: UUID
    ) -> schemas.EventModel:
        return await self._transition(session, ctx, event_id, "publish", None)

    async def cancel(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        event_id: UUID,
        body: schemas.CancelReason,
    ) -> schemas.EventModel:
        return await self._transition(session, ctx, event_id, "cancel", body.reason)

    async def complete(
        self, session: AsyncSession, ctx: PermissionContext, event_id: UUID
    ) -> schemas.EventModel:
        return await self._transition(session, ctx, event_id, "complete", None)

    async def archive(
        self, session: AsyncSession, ctx: PermissionContext, event_id: UUID
    ) -> schemas.EventModel:
        return await self._transition(session, ctx, event_id, "archive", None)

    async def create_ticket_type(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        event_id: UUID,
        body: schemas.TicketTypeCreate,
    ) -> schemas.TicketTypeModel:
        ticket_type_id = await self._repo.create_ticket_type(
            session,
            ctx.organization_id,
            event_id,
            body.model_dump(exclude_unset=True),
            request_id=_current_request_id(),
        )
        return await self._load_ticket_type(session, ctx, event_id, ticket_type_id)

    async def update_ticket_type(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        event_id: UUID,
        ticket_type_id: UUID,
        body: schemas.TicketTypeUpdate,
    ) -> schemas.TicketTypeModel:
        await self._repo.update_ticket_type(
            session,
            ctx.organization_id,
            event_id,
            ticket_type_id,
            body.model_dump(exclude_unset=True),
            request_id=_current_request_id(),
        )
        return await self._load_ticket_type(session, ctx, event_id, ticket_type_id)

    # ---- reads ------------------------------------------------------------

    async def get(
        self, session: AsyncSession, ctx: OrganizationContext, event_id: UUID
    ) -> schemas.EventModel:
        """Event detail. A draft is a 404 for callers without ``events.manage`` (D-7)."""
        return await self._load_one(session, ctx, event_id)

    async def list_events(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        *,
        status: str | None,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> schemas.Page[schemas.EventModel]:
        if status is not None and status not in STORED_STATES:
            raise AppError(422, "invalid_input", "The request is not valid.")
        decoded = _decode(cursor)
        limit = _clamp_limit(limit)
        codes = await _permission_codes(session, ctx, self._rbac)
        can_manage = MANAGE in codes
        # Drafts are hidden from callers without events.manage. RLS enforces the same rule.
        if status == "draft" and not can_manage:
            return schemas.page([])

        rows = await self._repo.list_events(
            session,
            ctx.organization_id,
            status=status,
            limit=limit + 1,
            cursor=decoded,
        )
        if not can_manage:
            rows = [r for r in rows if r["status"] != "draft"]
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1]["starts_at"], rows[-1]["id"]) if has_more and rows else None
        )
        items = await self._build_events(session, ctx, rows, codes)
        return schemas.page(items, next_cursor=next_cursor)

    # ---- internals --------------------------------------------------------

    async def _transition(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        event_id: UUID,
        action: str,
        reason: str | None,
    ) -> schemas.EventModel:
        await self._repo.transition_event(
            session,
            ctx.organization_id,
            event_id,
            action=action,
            reason=reason,
            request_id=_current_request_id(),
        )
        return await self._load_one(session, ctx, event_id)

    async def _load_one(
        self, session: AsyncSession, ctx: OrganizationContext, event_id: UUID
    ) -> schemas.EventModel:
        codes = await _permission_codes(session, ctx, self._rbac)
        row = await self._repo.get_event(session, ctx.organization_id, event_id)
        if row is None or (row["status"] == "draft" and MANAGE not in codes):
            raise _not_found()
        return (await self._build_events(session, ctx, [row], codes))[0]

    async def _load_ticket_type(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        ticket_type_id: UUID,
    ) -> schemas.TicketTypeModel:
        row = await self._repo.get_ticket_type(
            session, ctx.organization_id, event_id, ticket_type_id
        )
        if row is None:
            raise _not_found()
        full = await self._full_ticket_types(session, ctx, [event_id])
        return schemas.ticket_type_model(
            row,
            now=self._clock(),
            include_capacity=True,
            is_full=row["id"] in full,
        )

    async def _full_ticket_types(
        self, session: AsyncSession, ctx: OrganizationContext, event_ids: Sequence[UUID]
    ) -> set[UUID]:
        rows = await self._repo.ticket_availability(session, ctx.organization_id, event_ids)
        return {r["ticket_type_id"] for r in rows if r["is_full"]}

    async def _build_events(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        rows: Sequence[Row],
        codes: frozenset[str],
    ) -> list[schemas.EventModel]:
        """Map event rows with their ticket types, flags, counts, and visibility rules."""
        if not rows:
            return []
        now = self._clock()
        org = ctx.organization_id
        event_ids = [r["id"] for r in rows]
        can_manage = MANAGE in codes
        can_view_counts = can_manage or VIEW_REGISTRATIONS in codes

        by_event: dict[UUID, list[Row]] = defaultdict(list)
        for tt in await self._repo.list_ticket_types(session, org, event_ids):
            by_event[tt["event_id"]].append(tt)
        full = await self._full_ticket_types(session, ctx, event_ids)

        mine: Mapping[UUID, UUID] = {}
        if ctx.user_id is not None:
            mine = await self._repo.my_active_registration_ids(session, org, ctx.user_id, event_ids)

        counts: dict[UUID, schemas.RegistrationCounts] = {}
        if can_view_counts:
            counts = _sum_counts(await self._repo.registration_counts(session, org, event_ids))

        items: list[schemas.EventModel] = []
        for row in rows:
            event_id = row["id"]
            ticket_types = [
                schemas.ticket_type_model(
                    tt, now=now, include_capacity=can_manage, is_full=tt["id"] in full
                )
                for tt in by_event.get(event_id, [])
            ]
            items.append(
                schemas.event_model(
                    row,
                    now=now,
                    ticket_types=ticket_types,
                    can_manage=can_manage,
                    show_online_url=event_id in mine,
                    my_registration_id=mine.get(event_id),
                    registration_counts=(
                        counts.get(
                            event_id,
                            schemas.RegistrationCounts(pending_payment=0, confirmed=0),
                        )
                        if can_view_counts
                        else None
                    ),
                )
            )
        return items


def _sum_counts(rows: Iterable[Mapping[str, Any]]) -> dict[UUID, schemas.RegistrationCounts]:
    """Add per-ticket-type counts into one total per event.

    The database function reports confirmed and pending-payment counts only, which are the
    counts that use capacity.
    """
    confirmed: dict[UUID, int] = defaultdict(int)
    pending: dict[UUID, int] = defaultdict(int)
    for r in rows:
        confirmed[r["event_id"]] += int(r["confirmed_count"])
        pending[r["event_id"]] += int(r["pending_payment_count"])
    return {
        event_id: schemas.RegistrationCounts(
            pending_payment=pending[event_id], confirmed=confirmed[event_id]
        )
        for event_id in confirmed.keys() | pending.keys()
    }


# ---------------------------------------------------------------- RegistrationService

REGISTRATION_STATUSES: Final = frozenset({"pending_payment", "confirmed", "cancelled", "rejected"})


class RegistrationService:
    """Register, cancel, list participants, and list the caller's own registrations."""

    def __init__(
        self,
        repository: EventsRepository | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repository or EventsRepository()
        self._clock: Callable[[], datetime] = clock or _utc_now

    async def register(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        body: schemas.RegistrationCreate,
    ) -> schemas.RegistrationCreated:
        """Create a registration. The token is generated before the call and hashed.

        The plain token is returned once, for a confirmed (free) registration only. For a
        paid registration the database ignores the hash and the token is discarded (D-8).
        """
        token = generate_token()
        created = await self._repo.register(
            session,
            ctx.organization_id,
            event_id,
            body.ticket_type_id,
            token_hash=hash_token(token),
            request_id=_current_request_id(),
        )
        registration_id: UUID = created["registration_id"]
        row = await self._repo.get_registration(session, ctx.organization_id, registration_id)
        if row is None:
            # The registrant can always read their own row. Roll back if it cannot be read.
            raise _not_found()
        confirmed = created["status"] == "confirmed"
        return schemas.registration_created(
            row,
            ticket_token=token if confirmed else None,
            ticket_version=int(created["ticket_version"]) if confirmed else None,
        )

    async def cancel(
        self, session: AsyncSession, ctx: OrganizationContext, registration_id: UUID
    ) -> schemas.RegistrationModel | None:
        """Cancel a registration (registrant or ``events.manage``).

        Returns the updated registration. Returns ``None`` when the caller cancelled another
        user's registration and cannot read it afterwards (RLS needs ``registrations.view``).
        """
        await self._repo.cancel_registration(
            session,
            ctx.organization_id,
            registration_id,
            request_id=_current_request_id(),
        )
        row = await self._repo.get_registration(session, ctx.organization_id, registration_id)
        return schemas.registration_model(row) if row is not None else None

    async def list_participants(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        *,
        status: str | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
        q: str | None = None,
    ) -> schemas.Page[schemas.ParticipantModel]:
        """Participants with display names only. Needs ``registrations.view`` (database check).

        ``q`` is a case-insensitive name search (spec 09). The cursor stays valid within one
        search because the order is unchanged.
        """
        if status is not None and status not in REGISTRATION_STATUSES:
            raise AppError(422, "invalid_input", "The request is not valid.")
        decoded = _decode(cursor)
        limit = _clamp_limit(limit)
        rows = await self._repo.list_registrations(
            session,
            ctx.organization_id,
            event_id,
            status=status,
            limit=limit + 1,
            cursor=decoded,
            q=(q or "").strip() or None,
        )
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1]["registered_at"], rows[-1]["registration_id"])
            if has_more and rows
            else None
        )
        return schemas.page([schemas.participant_model(r) for r in rows], next_cursor=next_cursor)

    async def my_registrations(
        self,
        session: AsyncSession,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> schemas.Page[schemas.MyRegistrationModel]:
        """The caller's own registrations in approved organizations, newest first."""
        decoded = _decode(cursor)
        limit = _clamp_limit(limit)
        rows = await self._repo.my_registrations(session, limit=limit + 1, cursor=decoded)
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1]["registered_at"], rows[-1]["registration_id"])
            if has_more and rows
            else None
        )
        now = self._clock()
        return schemas.page(
            [schemas.my_registration_model(r, now=now) for r in rows], next_cursor=next_cursor
        )


# ---------------------------------------------------------------- TicketService


class TicketService:
    """Issue and rotate QR ticket tokens."""

    def __init__(self, repository: EventsRepository | None = None) -> None:
        self._repo = repository or EventsRepository()

    async def issue(
        self, session: AsyncSession, ctx: OrganizationContext, registration_id: UUID
    ) -> schemas.TicketIssued:
        """Replace the stored hash, bump the version, and return the new token once.

        The database allows the registrant only, on a confirmed registration of a published
        event. The previous token stops working in the same transaction.
        """
        token = generate_token()
        version = await self._repo.issue_ticket(
            session,
            ctx.organization_id,
            registration_id,
            token_hash=hash_token(token),
            request_id=_current_request_id(),
        )
        return schemas.TicketIssued(ticket_token=token, ticket_version=version)


# ---------------------------------------------------------------- AttendanceService

_log = structlog.get_logger("app.events.attendance")


class AttendanceService:
    """QR and manual check-in, reversal, and the attendance summary."""

    def __init__(self, repository: EventsRepository | None = None) -> None:
        self._repo = repository or EventsRepository()

    async def check_in(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        body: schemas.CheckInScan,
    ) -> schemas.CheckInResult:
        """Check in by scanned token.

        A token that is not 43 URL-safe characters returns ``ticket_not_found`` without a
        database call (D-13). The token is hashed here. The plain token and the hash are
        never logged. A rejection writes one WARN log with the code and request ID only.
        """
        token = body.token.strip()
        if not is_well_formed(token):
            self._warn_rejection("ticket_not_found")
            raise _ticket_not_found()
        try:
            row = await self._repo.record_check_in(
                session,
                ctx.organization_id,
                event_id,
                token_hash=hash_token(token),
                request_id=_current_request_id(),
            )
        except AppError as exc:
            self._warn_rejection(exc.code)
            raise
        return schemas.check_in_result(row)

    async def manual_check_in(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        body: schemas.ManualCheckIn,
    ) -> schemas.CheckInResult:
        """Mark a confirmed registration present by registration ID."""
        row = await self._repo.record_manual_check_in(
            session,
            ctx.organization_id,
            event_id,
            body.registration_id,
            request_id=_current_request_id(),
        )
        return schemas.check_in_result(row)

    async def reverse(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        check_in_id: UUID,
        body: schemas.CheckInReversal,
    ) -> None:
        """Reverse a check-in. The row stays, marked reversed (needs ``attendance.reverse``)."""
        await self._repo.reverse_check_in(
            session,
            ctx.organization_id,
            check_in_id,
            reason=body.reason,
            request_id=_current_request_id(),
        )

    async def summary(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        event_id: UUID,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> schemas.AttendanceSummary:
        """Counts and one page of confirmed registrations. Needs ``attendance.view``."""
        decoded = _decode(cursor)
        limit = _clamp_limit(limit)
        rows = await self._repo.event_attendance(
            session, ctx.organization_id, event_id, limit=limit + 1, cursor=decoded
        )
        if not rows:
            raise _not_found()
        confirmed = int(rows[0]["confirmed_count"])
        checked_in = int(rows[0]["checked_in_count"])
        # An empty page returns one row with NULL item columns that carries the counts.
        items = [r for r in rows if r["registration_id"] is not None]
        has_more = len(items) > limit
        items = items[:limit]
        next_cursor = (
            encode_cursor(items[-1]["registered_at"], items[-1]["registration_id"])
            if has_more and items
            else None
        )
        return schemas.attendance_summary(
            confirmed_count=confirmed,
            checked_in_count=checked_in,
            items=[schemas.attendance_participant(r) for r in items],
            next_cursor=next_cursor,
        )

    @staticmethod
    def _warn_rejection(code: str) -> None:
        _log.warning("check_in_rejected", code=code, request_id=str(_current_request_id()))


def _ticket_not_found() -> AppError:
    return AppError(404, "ticket_not_found", "Ticket not found.")


# ---------------------------------------------------------------- PublicEventService


def _public_ticket_types(raw: Any) -> list[schemas.PublicTicketTypeModel]:
    """Read the ``jsonb`` ticket type list. The driver may return text or a decoded list."""
    if raw is None:
        return []
    data = json.loads(raw) if isinstance(raw, str | bytes) else raw
    return [
        schemas.PublicTicketTypeModel(
            name=t["name"],
            price_minor=int(t["price_minor"]),
            currency=t["currency"],
            is_available=bool(t["is_available"]),
        )
        for t in data
    ]


class PublicEventService:
    """Public list and detail through the ``app.public_*`` functions. No claims needed."""

    def __init__(
        self,
        repository: EventsRepository | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repository or EventsRepository()
        self._clock: Callable[[], datetime] = clock or _utc_now

    async def list_events(
        self,
        session: AsyncSession,
        slug: str,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> schemas.Page[schemas.PublicEventModel]:
        decoded = _decode(cursor)
        limit = _clamp_limit(limit)
        rows = await self._repo.public_list_events(session, slug, limit=limit + 1, cursor=decoded)
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1]["starts_at"], rows[-1]["event_id"])
            if has_more and rows
            else None
        )
        now = self._clock()
        return schemas.page([self._model(r, now) for r in rows], next_cursor=next_cursor)

    async def get_event(
        self, session: AsyncSession, slug: str, event_id: UUID
    ) -> schemas.PublicEventModel:
        row = await self._repo.public_get_event(session, slug, event_id)
        if row is None:
            raise _not_found()
        return self._model(row, self._clock())

    @staticmethod
    def _model(row: Mapping[str, Any], now: datetime) -> schemas.PublicEventModel:
        return schemas.public_event_model(
            row, now=now, ticket_types=_public_ticket_types(row.get("ticket_types"))
        )
