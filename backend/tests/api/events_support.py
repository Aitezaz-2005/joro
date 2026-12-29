"""Shared helpers for the spec 06 events tests (task 7.6).

Builds on ``tests.support_org`` (``Api``, ``Actor``, ``Org``, ``open_api``) and
``tests.db_support``. Data is inserted directly as the migration owner, so tests control state
the API would not allow (past events, confirmed paid registrations are still refused by the
database). Rows are committed because the app uses its own connections, so every helper uses
fresh UUIDs and unique names. Nothing is cleaned up (audit rows are append-only).

The database clock decides every write rule, so ``FixedClock`` only drives the informational
derived states of services built with ``clock=``. Use ``Timeline`` to place events relative to
the real database time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx

from app.events.tokens import generate_token, hash_token
from tests.support_org import Actor, Api, Org

# Persona names built by ``build_personas``. The first group has an organization membership.
PERSONA_NAMES: tuple[str, ...] = (
    "owner",
    "event_manager",
    "scan_only",
    "view_only",
    "member",
    "pending",
    "suspended",
    "non_member",
    "platform_admin",
)

VIEW_ONLY_CODES = ("registrations.view", "attendance.view")


# ---- clock and time ----------------------------------------------------------------------


class FixedClock:
    """A callable clock that returns a fixed instant until advanced."""

    def __init__(self, now: datetime | None = None) -> None:
        self._now = now or datetime(2031, 6, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self._now

    def set(self, now: datetime) -> None:
        self._now = now

    def advance(self, **kwargs: float) -> datetime:
        self._now += timedelta(**kwargs)
        return self._now


@dataclass(frozen=True)
class Timeline:
    """Event and registration instants around a reference time."""

    starts_at: datetime
    ends_at: datetime
    registration_opens_at: datetime
    registration_closes_at: datetime
    sales_open_at: datetime
    sales_close_at: datetime

    @staticmethod
    def upcoming(now: datetime | None = None) -> Timeline:
        """Registration open now, event starts in 2 days."""
        base = now or datetime.now(UTC)
        return Timeline.build(
            starts_at=base + timedelta(days=2),
            ends_at=base + timedelta(days=2, hours=3),
            opens=base - timedelta(days=1),
            closes=base + timedelta(days=2, hours=1),
        )

    @staticmethod
    def ended(now: datetime | None = None) -> Timeline:
        """The event has already ended."""
        base = now or datetime.now(UTC)
        return Timeline.build(
            starts_at=base - timedelta(days=3, hours=3),
            ends_at=base - timedelta(days=3),
            opens=base - timedelta(days=10),
            closes=base - timedelta(days=3, hours=2),
        )

    @staticmethod
    def running(now: datetime | None = None) -> Timeline:
        """The event started an hour ago and ends in two hours (check-in window)."""
        base = now or datetime.now(UTC)
        return Timeline.build(
            starts_at=base - timedelta(hours=1),
            ends_at=base + timedelta(hours=2),
            opens=base - timedelta(days=5),
            closes=base + timedelta(hours=1),
        )

    @staticmethod
    def build(
        *, starts_at: datetime, ends_at: datetime, opens: datetime, closes: datetime
    ) -> Timeline:
        return Timeline(starts_at, ends_at, opens, closes, opens, closes)


def iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


# ---- request bodies ----------------------------------------------------------------------


def event_body(timeline: Timeline | None = None, **overrides: Any) -> dict[str, Any]:
    """A valid ``EventCreate`` body (physical, free, public). Overrides replace keys."""
    t = timeline or Timeline.upcoming()
    body: dict[str, Any] = {
        "title": f"Event {uuid4().hex[:8]}",
        "description": "A test event.",
        "format": "physical",
        "visibility": "public",
        "cost_designation": "free",
        "starts_at": iso(t.starts_at),
        "ends_at": iso(t.ends_at),
        "registration_opens_at": iso(t.registration_opens_at),
        "registration_closes_at": iso(t.registration_closes_at),
        "location": "Main hall",
    }
    body.update(overrides)
    return body


def ticket_type_body(
    timeline: Timeline | None = None, *, price_minor: int = 0, capacity: int = 10, **overrides: Any
) -> dict[str, Any]:
    """A valid ``TicketTypeCreate`` body."""
    t = timeline or Timeline.upcoming()
    body: dict[str, Any] = {
        "name": f"Ticket {uuid4().hex[:8]}",
        "price_minor": price_minor,
        "capacity": capacity,
        "sales_open_at": iso(t.sales_open_at),
        "sales_close_at": iso(t.sales_close_at),
    }
    body.update(overrides)
    return body


# ---- paths -------------------------------------------------------------------------------


def events_path(org: Org | UUID, event_id: UUID | str | None = None, *tail: str) -> str:
    org_id = org.id if isinstance(org, Org) else org
    parts = [f"/organizations/{org_id}/events"]
    if event_id is not None:
        parts.append(str(event_id))
    parts.extend(tail)
    return "/".join(parts)


# ---- tokens ------------------------------------------------------------------------------


def new_ticket_token() -> str:
    """A well-formed opaque ticket token (43 URL-safe characters)."""
    return generate_token()


def token_hash(token: str) -> str:
    return hash_token(token)


def malformed_tokens() -> list[str]:
    """Strings that are not well-formed tokens (wrong length, characters, or empty-like)."""
    return ["x", "a" * 42, "a" * 44, "!" * 43, "a" * 42 + " ", "é" * 43]


# ---- personas ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Personas:
    """Actors for one organization. ``non_member`` and ``platform_admin`` have no membership."""

    org: Org
    owner: Actor
    event_manager: Actor
    scan_only: Actor
    view_only: Actor
    member: Actor
    pending: Actor
    suspended: Actor
    non_member: Actor
    platform_admin: Actor

    def by_name(self, name: str) -> Actor | None:
        """Return the actor for a name in ``PERSONA_NAMES``, or ``None`` for ``anonymous``."""
        if name == "anonymous":
            return None
        if name not in PERSONA_NAMES:
            raise ValueError(f"unknown persona {name!r}")
        value: Actor = getattr(self, name)
        return value


async def create_org(api: Api, *, status: str = "approved", name: str | None = None) -> Org:
    """An approved organization with a fresh owner (Stage 5 helper)."""
    return await api.org(status=status, name=name)


async def build_personas(api: Api, org: Org | None = None) -> Personas:
    """Create every persona of the events RBAC matrix in ``org`` (a new one by default).

    ``event_manager`` holds the seeded ``event_manager`` template. ``scan_only`` holds exactly
    ``attendance.scan``. ``view_only`` holds ``registrations.view`` and ``attendance.view``.
    ``member`` holds the ``member`` template (no events permission).
    """
    org = org or await create_org(api)
    event_manager = await api.persona("event_manager", org)
    scan_only = await api.persona("only_x", org, required="attendance.scan")
    member = await api.persona("member", org)
    pending = await api.persona("pending", org)
    suspended = await api.persona("suspended", org)
    non_member = await api.persona("non_member", org)
    assert event_manager and scan_only and member and pending and suspended and non_member
    view_only = await api.member(org)
    await api.grant(org, view_only, await api.role(org, codes=VIEW_ONLY_CODES))
    platform_admin = await api.user(admin=True)
    return Personas(
        org=org,
        owner=org.owner,
        event_manager=event_manager,
        scan_only=scan_only,
        view_only=view_only,
        member=member,
        pending=pending,
        suspended=suspended,
        non_member=non_member,
        platform_admin=platform_admin,
    )


# ---- events, ticket types, registrations, check-ins (direct SQL) -------------------------


@dataclass(frozen=True)
class EventFx:
    org: Org
    event_id: UUID
    ticket_type_id: UUID
    timeline: Timeline


async def insert_event(
    api: Api,
    org: Org,
    *,
    timeline: Timeline | None = None,
    status: str = "draft",
    created_by: Actor | None = None,
    **over: Any,
) -> UUID:
    """Insert an event as the migration owner. ``published`` needs a ticket type first, so a
    non-draft status is applied afterwards with ``set_event_status``."""
    t = timeline or Timeline.upcoming()
    values: dict[str, Any] = {
        "organization_id": org.id,
        "title": f"Event {uuid4().hex[:8]}",
        "format": "physical",
        "cost_designation": "free",
        "starts_at": t.starts_at,
        "ends_at": t.ends_at,
        "registration_opens_at": t.registration_opens_at,
        "registration_closes_at": t.registration_closes_at,
        "location": "Main hall",
        "created_by": (created_by or org.owner).user_id,
    }
    values.update(over)
    cols = list(values)
    marks = ", ".join(f"${i + 1}" for i in range(len(cols)))
    # Column names come from this module and test code only.
    sql = f"INSERT INTO public.events ({', '.join(cols)}) VALUES ({marks}) RETURNING id"  # noqa: S608
    event_id = UUID(str(await api.conn.fetchval(sql, *values.values())))
    if status != "draft":
        await set_event_status(api, org, event_id, status)
    return event_id


async def set_event_status(api: Api, org: Org, event_id: UUID, status: str) -> None:
    """Move an event along the allowed path to ``status`` as the migration owner."""
    path = {
        "draft": [],
        "published": ["published"],
        "cancelled": ["cancelled"],
        "completed": ["published", "completed"],
        "archived": ["published", "completed", "archived"],
    }[status]
    for step in path:
        if step == "published":
            sql = "UPDATE public.events SET status = 'published', published_at = now()"
        elif step == "completed":
            sql = "UPDATE public.events SET status = 'completed', completed_at = now()"
        elif step == "archived":
            sql = "UPDATE public.events SET status = 'archived', archived_at = now()"
        else:
            sql = (
                "UPDATE public.events SET status = 'cancelled', cancelled_at = now(),"
                " cancel_reason = 'Cancelled by test'"
            )
        await api.conn.execute(f"{sql} WHERE id = $1 AND organization_id = $2", event_id, org.id)


async def insert_ticket_type(
    api: Api,
    org: Org,
    event_id: UUID,
    *,
    timeline: Timeline | None = None,
    price_minor: int = 0,
    capacity: int = 10,
    name: str | None = None,
    is_active: bool = True,
) -> UUID:
    t = timeline or Timeline.upcoming()
    value = await api.conn.fetchval(
        "INSERT INTO public.event_ticket_types (organization_id, event_id, name, price_minor,"
        " currency, capacity, sales_open_at, sales_close_at, is_active)"
        " VALUES ($1, $2, $3, $4, 'PKR', $5, $6, $7, $8) RETURNING id",
        org.id,
        event_id,
        name or f"Ticket {uuid4().hex[:8]}",
        price_minor,
        capacity,
        t.sales_open_at,
        t.sales_close_at,
        is_active,
    )
    return UUID(str(value))


async def make_event(
    api: Api,
    org: Org,
    *,
    status: str = "published",
    timeline: Timeline | None = None,
    price_minor: int = 0,
    capacity: int = 10,
    **over: Any,
) -> EventFx:
    """An event with one active ticket type, in ``status`` (published by default).

    ``price_minor > 0`` also sets ``cost_designation='paid'`` unless overridden.
    """
    t = timeline or Timeline.upcoming()
    over.setdefault("cost_designation", "paid" if price_minor > 0 else "free")
    event_id = await insert_event(api, org, timeline=t, **over)
    ticket_id = await insert_ticket_type(
        api, org, event_id, timeline=t, price_minor=price_minor, capacity=capacity
    )
    if status != "draft":
        await set_event_status(api, org, event_id, status)
    return EventFx(org, event_id, ticket_id, t)


async def insert_registration(
    api: Api,
    fx: EventFx,
    user: Actor | None = None,
    *,
    status: str = "confirmed",
    ticket_type_id: UUID | None = None,
    token: str | None = None,
    price_minor: int = 0,
) -> tuple[UUID, Actor, str | None]:
    """Insert a registration. Returns ``(registration_id, user, plain_token_or_None)``.

    A ``confirmed`` registration gets a ticket token by default (hash stored, version 1).
    A paid ``confirmed`` row is refused by the database, so use ``pending_payment`` for paid.
    """
    user = user or await api.user()
    plain: str | None = None
    token_hash_value: str | None = None
    if status == "confirmed":
        plain = token or new_ticket_token()
        token_hash_value = hash_token(plain)
    cancelled = status == "cancelled"
    reg_id = await api.conn.fetchval(
        "INSERT INTO public.event_registrations (organization_id, event_id, ticket_type_id,"
        " user_id, status, price_minor_snapshot, currency, ticket_token_hash, ticket_version,"
        " ticket_issued_at, cancelled_at, cancelled_by)"
        " VALUES ($1, $2, $3, $4, $5, $6, 'PKR', $7, $8, $9, $10, $11) RETURNING id",
        fx.org.id,
        fx.event_id,
        ticket_type_id or fx.ticket_type_id,
        user.user_id,
        status,
        price_minor,
        token_hash_value,
        1 if plain else 0,
        datetime.now(UTC) if plain else None,
        datetime.now(UTC) if cancelled else None,
        user.user_id if cancelled else None,
    )
    return UUID(str(reg_id)), user, plain


async def insert_check_in(
    api: Api, fx: EventFx, registration_id: UUID, *, by: Actor | None = None, method: str = "qr"
) -> UUID:
    value = await api.conn.fetchval(
        "INSERT INTO public.event_checkins (organization_id, event_id, registration_id, method,"
        " checked_in_by) VALUES ($1, $2, $3, $4, $5) RETURNING id",
        fx.org.id,
        fx.event_id,
        registration_id,
        method,
        (by or fx.org.owner).user_id,
    )
    return UUID(str(value))


async def set_ticket_token(api: Api, registration_id: UUID) -> str:
    """Issue a fresh token to a confirmed registration directly in the database."""
    plain = new_ticket_token()
    async with api.conn.transaction():
        await api.conn.execute("SELECT set_config('app.ticket_write', 'on', true)")
        await api.conn.execute(
            "UPDATE public.event_registrations SET ticket_token_hash = $2,"
            " ticket_version = ticket_version + 1, ticket_issued_at = now() WHERE id = $1",
            registration_id,
            hash_token(plain),
        )
        await api.conn.execute("SELECT set_config('app.ticket_write', 'off', true)")
    return plain


# ---- reads for assertions ----------------------------------------------------------------


async def registration_row(api: Api, registration_id: UUID) -> Any:
    return await api.conn.fetchrow(
        "SELECT * FROM public.event_registrations WHERE id = $1", registration_id
    )


async def active_check_in_count(api: Api, event_id: UUID) -> int:
    return int(
        await api.conn.fetchval(
            "SELECT count(*) FROM public.event_checkins"
            " WHERE event_id = $1 AND reversed_at IS NULL",
            event_id,
        )
    )


async def active_registration_count(api: Api, event_id: UUID) -> int:
    return int(
        await api.conn.fetchval(
            "SELECT count(*) FROM public.event_registrations"
            " WHERE event_id = $1 AND status IN ('pending_payment', 'confirmed')",
            event_id,
        )
    )


async def event_audit_count(api: Api, org: Org, action: str | None = None) -> int:
    return await api.audit_count(org.id, action)


# ---- http shortcuts ----------------------------------------------------------------------


async def api_create_event(
    api: Api, org: Org, actor: Actor | None, timeline: Timeline | None = None, **overrides: Any
) -> httpx.Response:
    return await api.post(events_path(org), actor, event_body(timeline, **overrides))


async def api_register(
    api: Api, org: Org, event_id: UUID, ticket_type_id: UUID, actor: Actor | None
) -> httpx.Response:
    return await api.post(
        events_path(org, event_id, "registrations"), actor, {"ticket_type_id": str(ticket_type_id)}
    )


async def api_scan(
    api: Api, org: Org, event_id: UUID, token: str, actor: Actor | None
) -> httpx.Response:
    return await api.post(events_path(org, event_id, "check-ins"), actor, {"token": token})


def body_of(response: httpx.Response) -> Any:
    return response.json()
