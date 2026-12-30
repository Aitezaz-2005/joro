"""Event, ticket type, registration, and check-in persistence.

Every write calls an ``app.*`` function (``SECURITY DEFINER``) with bound parameters
through the caller's RLS-aware session. Database errors are translated to ``AppError``
by ``translate_event_db_errors``. Reads run under RLS (or call the ``app.*`` read
functions) and never select ``ticket_token_hash`` or ``ticket_version``.

``page_limit`` values are passed through unchanged. The database caps them at 101, so the
service asks for ``limit + 1`` to detect a next page. Rows are plain dicts whose keys match
what ``app.events.schemas`` mappers read.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.events.errors import translate_event_db_errors
from app.rbac.errors import _sqlstate_and_message

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import TextClause
    from sqlalchemy.ext.asyncio import AsyncSession

Row = dict[str, Any]

_UNIQUE_VIOLATION = "23505"
_ACTIVE_USER_INDEX = "event_registrations_active_user_key"

_UUID_ARRAY = ARRAY(PG_UUID(as_uuid=True))

# ---------------------------------------------------------------- statements: writes

_CREATE_EVENT = text("SELECT app.create_event(:org, CAST(:patch AS jsonb), :request_id) AS id")

_UPDATE_EVENT = text("SELECT app.update_event(:org, :event, CAST(:patch AS jsonb), :request_id)")

_TRANSITION_EVENT = text(
    "SELECT app.transition_event(:org, :event, :action, :reason, :request_id) AS status"
)

_CREATE_TICKET_TYPE = text(
    "SELECT app.create_ticket_type(:org, :event, CAST(:patch AS jsonb), :request_id) AS id"
)

_UPDATE_TICKET_TYPE = text(
    "SELECT app.update_ticket_type(:org, :event, :ticket_type, CAST(:patch AS jsonb), :request_id)"
)

_REGISTER = text(
    "SELECT registration_id, status, ticket_version "
    "FROM app.register_for_event(:org, :event, :ticket_type, :token_hash, :request_id)"
)

_CANCEL_REGISTRATION = text("SELECT app.cancel_registration(:org, :registration, :request_id)")

_ISSUE_TICKET = text(
    "SELECT app.issue_ticket(:org, :registration, :token_hash, :request_id) AS ticket_version"
)

_RECORD_CHECK_IN = text(
    "SELECT checkin_id, attendee_display_name, ticket_type_name, checked_in_at "
    "FROM app.record_check_in(:org, :event, :token_hash, :request_id)"
)

_RECORD_MANUAL_CHECK_IN = text(
    "SELECT checkin_id, attendee_display_name, ticket_type_name, checked_in_at "
    "FROM app.record_manual_check_in(:org, :event, :registration, :request_id)"
)

_REVERSE_CHECK_IN = text("SELECT app.reverse_check_in(:org, :checkin, :reason, :request_id)")

# ---------------------------------------------------------------- statements: reads

_EVENT_COLUMNS = (
    "e.id, e.title, e.description, e.format, e.visibility, e.cost_designation, e.starts_at, "
    "e.ends_at, e.registration_opens_at, e.registration_closes_at, e.location, e.online_url, "
    "e.status, e.published_at, e.cancelled_at, e.cancel_reason, e.created_at, e.updated_at"
)

_GET_EVENT = text(
    f"SELECT {_EVENT_COLUMNS} FROM public.events e "  # noqa: S608 - constants only
    "WHERE e.organization_id = :org AND e.id = :event"
)

# Newest start first. The cursor is the (starts_at, id) of the last row of the previous page.
_LIST_EVENTS = text(
    f"SELECT {_EVENT_COLUMNS} FROM public.events e "  # noqa: S608 - constants only
    "WHERE e.organization_id = :org "
    "AND (CAST(:status AS text) IS NULL OR e.status = CAST(:status AS text)) "
    "AND (CAST(:cursor_ts AS timestamptz) IS NULL "
    "OR (e.starts_at, e.id) < (CAST(:cursor_ts AS timestamptz), CAST(:cursor_id AS uuid))) "
    "ORDER BY e.starts_at DESC, e.id DESC LIMIT :limit"
)

_TICKET_TYPE_COLUMNS = (
    "x.id, x.event_id, x.name, x.price_minor, x.currency, x.capacity, x.sales_open_at, "
    "x.sales_close_at, x.is_active"
)

_LIST_TICKET_TYPES = text(
    f"SELECT {_TICKET_TYPE_COLUMNS} FROM public.event_ticket_types x "  # noqa: S608
    "WHERE x.organization_id = :org AND x.event_id = ANY(:event_ids) "
    "ORDER BY x.event_id, lower(x.name), x.id"
).bindparams(bindparam("event_ids", type_=_UUID_ARRAY))

_GET_TICKET_TYPE = text(
    f"SELECT {_TICKET_TYPE_COLUMNS} FROM public.event_ticket_types x "  # noqa: S608
    "WHERE x.organization_id = :org AND x.event_id = :event AND x.id = :ticket_type"
)

_REGISTRATION_COLUMNS = (
    "r.id, r.event_id, r.ticket_type_id, r.user_id, r.status, r.price_minor_snapshot, "
    "r.currency, r.created_at, r.cancelled_at, x.name AS ticket_type_name"
)

_REGISTRATION_JOIN = (
    "FROM public.event_registrations r "
    "LEFT JOIN public.event_ticket_types x "
    "ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id "
)

_GET_REGISTRATION = text(
    f"SELECT {_REGISTRATION_COLUMNS} {_REGISTRATION_JOIN}"
    "WHERE r.organization_id = :org AND r.id = :registration"
)

# The caller's own active registration per event, for ``my_registration_id``.
_MY_ACTIVE_REGISTRATIONS = text(
    "SELECT r.event_id, r.id FROM public.event_registrations r "
    "WHERE r.organization_id = :org AND r.user_id = :user_id "
    "AND r.event_id = ANY(:event_ids) AND r.status IN ('pending_payment', 'confirmed')"
).bindparams(bindparam("event_ids", type_=_UUID_ARRAY))

_TICKET_AVAILABILITY = text(
    "SELECT event_id, ticket_type_id, is_full FROM app.event_ticket_availability(:org, :event_ids)"
).bindparams(bindparam("event_ids", type_=_UUID_ARRAY))

_REGISTRATION_COUNTS = text(
    "SELECT event_id, ticket_type_id, confirmed_count, pending_payment_count "
    "FROM app.event_registration_counts(:org, :event_ids)"
).bindparams(bindparam("event_ids", type_=_UUID_ARRAY))

_LIST_REGISTRATIONS = text(
    "SELECT registration_id, display_name, ticket_type_name, status, registered_at "
    "FROM app.list_event_registrations(:org, :event, CAST(:status_filter AS text), "
    "CAST(:name_query AS text), :limit, "
    "CAST(:cursor_ts AS timestamptz), CAST(:cursor_id AS uuid))"
)

_EVENT_ATTENDANCE = text(
    "SELECT confirmed_count, checked_in_count, not_checked_in_count, registration_id, "
    "display_name, ticket_type_name, status, registered_at, checked_in_at, check_in_id, "
    "check_in_method "
    "FROM app.event_attendance(:org, :event, :limit, "
    "CAST(:cursor_ts AS timestamptz), CAST(:cursor_id AS uuid))"
)

_MY_REGISTRATIONS = text(
    "SELECT registration_id, event_id, event_title, starts_at, ends_at, registration_opens_at, "
    "registration_closes_at, event_status, organization_id, organization_name, "
    "organization_slug, status, registered_at "
    "FROM app.my_registrations(:limit, CAST(:cursor_ts AS timestamptz), "
    "CAST(:cursor_id AS uuid))"
)

_PUBLIC_COLUMNS = (
    "event_id, title, description, format, location, starts_at, ends_at, cost_designation, "
    "registration_opens_at, registration_closes_at, ticket_types"
)

_PUBLIC_LIST = text(
    f"SELECT {_PUBLIC_COLUMNS} "  # noqa: S608 - constants only
    "FROM app.public_list_events(:slug, :limit, CAST(:cursor_ts AS timestamptz), "
    "CAST(:cursor_id AS uuid))"
)

_PUBLIC_GET = text(
    f"SELECT {_PUBLIC_COLUMNS} "  # noqa: S608 - constants only
    "FROM app.public_get_event(:slug, :event_ref)"
)


# ---------------------------------------------------------------- helpers


def _rows(result: Any) -> list[Row]:
    return [dict(m) for m in result.mappings()]


def _json_default(value: object) -> str:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"Unsupported patch value type: {type(value).__name__}")


def _patch_json(patch: Mapping[str, Any]) -> str:
    """Serialize a patch for a bound ``jsonb`` parameter. Timestamps become ISO 8601 strings."""
    return json.dumps(dict(patch), default=_json_default, separators=(",", ":"))


def _cursor_params(cursor: tuple[datetime, UUID] | None) -> dict[str, Any]:
    if cursor is None:
        return {"cursor_ts": None, "cursor_id": None}
    return {"cursor_ts": cursor[0], "cursor_id": cursor[1]}


async def _run(session: AsyncSession, stmt: TextClause, params: dict[str, Any]) -> Any:
    with translate_event_db_errors():
        return await session.execute(stmt, params)


def _is_active_user_violation(exc: IntegrityError) -> bool:
    sqlstate, message = _sqlstate_and_message(exc)
    return sqlstate == _UNIQUE_VIOLATION and _ACTIVE_USER_INDEX in message


class EventsRepository:
    # ---- events -----------------------------------------------------------

    async def create_event(
        self,
        session: AsyncSession,
        organization_id: UUID,
        patch: Mapping[str, Any],
        *,
        request_id: UUID | None,
    ) -> UUID:
        result = await _run(
            session,
            _CREATE_EVENT,
            {"org": organization_id, "patch": _patch_json(patch), "request_id": request_id},
        )
        return result.scalar_one()  # type: ignore[no-any-return]

    async def update_event(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        patch: Mapping[str, Any],
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _UPDATE_EVENT,
            {
                "org": organization_id,
                "event": event_id,
                "patch": _patch_json(patch),
                "request_id": request_id,
            },
        )

    async def transition_event(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        *,
        action: str,
        reason: str | None,
        request_id: UUID | None,
    ) -> str:
        """Run ``publish``, ``cancel``, ``complete``, or ``archive``. Returns the new status."""
        result = await _run(
            session,
            _TRANSITION_EVENT,
            {
                "org": organization_id,
                "event": event_id,
                "action": action,
                "reason": reason,
                "request_id": request_id,
            },
        )
        return str(result.scalar_one())

    async def get_event(
        self, session: AsyncSession, organization_id: UUID, event_id: UUID
    ) -> Row | None:
        result = await _run(session, _GET_EVENT, {"org": organization_id, "event": event_id})
        m = result.mappings().first()
        return dict(m) if m is not None else None

    async def list_events(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        status: str | None,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
    ) -> list[Row]:
        result = await _run(
            session,
            _LIST_EVENTS,
            {
                "org": organization_id,
                "status": status,
                "limit": limit,
                **_cursor_params(cursor),
            },
        )
        return _rows(result)

    # ---- ticket types -----------------------------------------------------

    async def create_ticket_type(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        patch: Mapping[str, Any],
        *,
        request_id: UUID | None,
    ) -> UUID:
        result = await _run(
            session,
            _CREATE_TICKET_TYPE,
            {
                "org": organization_id,
                "event": event_id,
                "patch": _patch_json(patch),
                "request_id": request_id,
            },
        )
        return result.scalar_one()  # type: ignore[no-any-return]

    async def update_ticket_type(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        ticket_type_id: UUID,
        patch: Mapping[str, Any],
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _UPDATE_TICKET_TYPE,
            {
                "org": organization_id,
                "event": event_id,
                "ticket_type": ticket_type_id,
                "patch": _patch_json(patch),
                "request_id": request_id,
            },
        )

    async def list_ticket_types(
        self, session: AsyncSession, organization_id: UUID, event_ids: Sequence[UUID]
    ) -> list[Row]:
        if not event_ids:
            return []
        result = await _run(
            session, _LIST_TICKET_TYPES, {"org": organization_id, "event_ids": list(event_ids)}
        )
        return _rows(result)

    async def get_ticket_type(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        ticket_type_id: UUID,
    ) -> Row | None:
        result = await _run(
            session,
            _GET_TICKET_TYPE,
            {"org": organization_id, "event": event_id, "ticket_type": ticket_type_id},
        )
        m = result.mappings().first()
        return dict(m) if m is not None else None

    async def ticket_availability(
        self, session: AsyncSession, organization_id: UUID, event_ids: Sequence[UUID]
    ) -> list[Row]:
        """Per ticket type ``is_full`` flag. No counts."""
        result = await _run(
            session,
            _TICKET_AVAILABILITY,
            {"org": organization_id, "event_ids": list(event_ids)},
        )
        return _rows(result)

    async def registration_counts(
        self, session: AsyncSession, organization_id: UUID, event_ids: Sequence[UUID]
    ) -> list[Row]:
        """Needs ``registrations.view`` or ``events.manage``. Otherwise raises ``forbidden``."""
        result = await _run(
            session,
            _REGISTRATION_COUNTS,
            {"org": organization_id, "event_ids": list(event_ids)},
        )
        return _rows(result)

    # ---- registrations ----------------------------------------------------

    async def register(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        ticket_type_id: UUID,
        *,
        token_hash: str | None,
        request_id: UUID | None,
    ) -> Row:
        """Create a registration. Returns ``registration_id``, ``status``, ``ticket_version``.

        A unique violation on ``(event_id, user_id)`` from a concurrent request on another
        ticket type maps to ``already_registered``.
        """
        params = {
            "org": organization_id,
            "event": event_id,
            "ticket_type": ticket_type_id,
            "token_hash": token_hash,
            "request_id": request_id,
        }
        try:
            result = await _run(session, _REGISTER, params)
        except IntegrityError as exc:
            if _is_active_user_violation(exc):
                raise AppError(409, "already_registered", "You are already registered.") from exc
            raise
        return dict(result.mappings().one())

    async def cancel_registration(
        self,
        session: AsyncSession,
        organization_id: UUID,
        registration_id: UUID,
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _CANCEL_REGISTRATION,
            {"org": organization_id, "registration": registration_id, "request_id": request_id},
        )

    async def issue_ticket(
        self,
        session: AsyncSession,
        organization_id: UUID,
        registration_id: UUID,
        *,
        token_hash: str,
        request_id: UUID | None,
    ) -> int:
        """Store a new token hash and return the new ``ticket_version``."""
        result = await _run(
            session,
            _ISSUE_TICKET,
            {
                "org": organization_id,
                "registration": registration_id,
                "token_hash": token_hash,
                "request_id": request_id,
            },
        )
        return int(result.scalar_one())

    async def get_registration(
        self, session: AsyncSession, organization_id: UUID, registration_id: UUID
    ) -> Row | None:
        result = await _run(
            session,
            _GET_REGISTRATION,
            {"org": organization_id, "registration": registration_id},
        )
        m = result.mappings().first()
        return dict(m) if m is not None else None

    async def my_active_registration_ids(
        self,
        session: AsyncSession,
        organization_id: UUID,
        user_id: UUID,
        event_ids: Sequence[UUID],
    ) -> dict[UUID, UUID]:
        """Map event id to the caller's pending or confirmed registration id."""
        if not event_ids:
            return {}
        result = await _run(
            session,
            _MY_ACTIVE_REGISTRATIONS,
            {"org": organization_id, "user_id": user_id, "event_ids": list(event_ids)},
        )
        return {r["event_id"]: r["id"] for r in _rows(result)}

    async def list_registrations(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        *,
        status: str | None,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
        q: str | None = None,
    ) -> list[Row]:
        result = await _run(
            session,
            _LIST_REGISTRATIONS,
            {
                "org": organization_id,
                "event": event_id,
                "status_filter": status,
                "name_query": q,
                "limit": limit,
                **_cursor_params(cursor),
            },
        )
        return _rows(result)

    async def my_registrations(
        self,
        session: AsyncSession,
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
    ) -> list[Row]:
        result = await _run(session, _MY_REGISTRATIONS, {"limit": limit, **_cursor_params(cursor)})
        rows = _rows(result)
        for row in rows:
            row["id"] = row["registration_id"]
        return rows

    # ---- attendance -------------------------------------------------------

    async def record_check_in(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        *,
        token_hash: str,
        request_id: UUID | None,
    ) -> Row:
        result = await _run(
            session,
            _RECORD_CHECK_IN,
            {
                "org": organization_id,
                "event": event_id,
                "token_hash": token_hash,
                "request_id": request_id,
            },
        )
        return dict(result.mappings().one())

    async def record_manual_check_in(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        registration_id: UUID,
        *,
        request_id: UUID | None,
    ) -> Row:
        result = await _run(
            session,
            _RECORD_MANUAL_CHECK_IN,
            {
                "org": organization_id,
                "event": event_id,
                "registration": registration_id,
                "request_id": request_id,
            },
        )
        return dict(result.mappings().one())

    async def reverse_check_in(
        self,
        session: AsyncSession,
        organization_id: UUID,
        check_in_id: UUID,
        *,
        reason: str,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _REVERSE_CHECK_IN,
            {
                "org": organization_id,
                "checkin": check_in_id,
                "reason": reason,
                "request_id": request_id,
            },
        )

    async def event_attendance(
        self,
        session: AsyncSession,
        organization_id: UUID,
        event_id: UUID,
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
    ) -> list[Row]:
        """Counts and one page. Every row repeats the counts. With an empty page, one row has
        ``registration_id`` NULL and carries only the counts."""
        result = await _run(
            session,
            _EVENT_ATTENDANCE,
            {"org": organization_id, "event": event_id, "limit": limit, **_cursor_params(cursor)},
        )
        return _rows(result)

    # ---- public reads -----------------------------------------------------

    async def public_list_events(
        self,
        session: AsyncSession,
        slug: str,
        *,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
    ) -> list[Row]:
        result = await _run(
            session, _PUBLIC_LIST, {"slug": slug, "limit": limit, **_cursor_params(cursor)}
        )
        return [_public_row(r) for r in _rows(result)]

    async def public_get_event(
        self, session: AsyncSession, slug: str, event_id: UUID
    ) -> Row | None:
        result = await _run(session, _PUBLIC_GET, {"slug": slug, "event_ref": event_id})
        m = result.mappings().first()
        return _public_row(dict(m)) if m is not None else None


def _public_row(row: Row) -> Row:
    """Add the keys ``public_event_model`` reads. The functions return published events only."""
    row["id"] = row["event_id"]
    row["status"] = "published"
    return row
