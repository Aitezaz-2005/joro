"""Constraint and trigger tests for the events tables (spec 06, task 2.4).

Requirements: 1.3-1.10, 4.2-4.4, 4.7-4.9, 8.3, 9.4, 9.5, 10.8, 11.3, 11.8, 12.3, 14.6, 14.7,
25.1, 25.8.

Direct SQL as the migration owner against the shared Test_Database. Every test runs inside one
outer transaction that is rolled back at the end, so nothing persists and parallel runs cannot
collide. Each statement that is expected to fail runs in a savepoint. Requires
``JORO_TEST_DATABASE_URL`` (see ``docs/TEST_DATABASE.md``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest

from tests.db_support import (
    DB_URL,
    connect,
    create_organization,
    create_user,
    requires_db,
)

pytestmark = requires_db

BASE = datetime(2031, 6, 1, 10, 0, tzinfo=UTC)
OPENS = BASE - timedelta(days=10)
CLOSES = BASE + timedelta(hours=1)
ENDS = BASE + timedelta(hours=2)
HASH_A = "a" * 64
HASH_B = "b" * 64

CHECK = "23514"
UNIQUE = "23505"
FK = "23503"
INSUFFICIENT_PRIVILEGE = "42501"

EVENT_STATUSES = ("draft", "published", "cancelled", "completed", "archived")
ALLOWED_EVENT_PAIRS = {
    ("draft", "published"),
    ("draft", "cancelled"),
    ("published", "cancelled"),
    ("published", "completed"),
    ("completed", "archived"),
    ("cancelled", "archived"),
}
REGISTRATION_STATUSES = ("pending_payment", "confirmed", "cancelled", "rejected")
ALLOWED_REGISTRATION_PAIRS = {
    ("pending_payment", "confirmed"),
    ("pending_payment", "rejected"),
    ("pending_payment", "cancelled"),
    ("confirmed", "cancelled"),
}


@dataclass
class World:
    conn: asyncpg.Connection
    org: UUID
    other_org: UUID
    owner: UUID
    user: UUID
    user2: UUID


@pytest.fixture
async def world() -> AsyncIterator[World]:
    assert DB_URL is not None
    conn = await connect()
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute("SET LOCAL lock_timeout = '30s'")
        owner = await create_user(conn)
        other_owner = await create_user(conn)
        user = await create_user(conn)
        user2 = await create_user(conn)
        org = await create_organization(conn, owner, name="Constraint Org")
        other_org = await create_organization(conn, other_owner, name="Other Constraint Org")
        yield World(conn, org, other_org, owner, user, user2)
    finally:
        await tr.rollback()
        await conn.close()


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------
async def expect_error(
    conn: asyncpg.Connection,
    sql: str,
    *args: Any,
    state: str,
    text: str | None = None,
    constraint: str | None = None,
) -> None:
    """Run a statement in a savepoint and require a specific database error."""
    with pytest.raises(asyncpg.PostgresError) as info:
        async with conn.transaction():
            await conn.execute(sql, *args)
    assert info.value.sqlstate == state, str(info.value)
    if text is not None:
        assert text in info.value.message
    if constraint is not None:
        assert info.value.constraint_name == constraint


async def make_event(w: World, *, org: UUID | None = None, **over: Any) -> UUID:
    values: dict[str, Any] = {
        "organization_id": org or w.org,
        "title": f"Event {uuid4().hex[:8]}",
        "format": "physical",
        "cost_designation": "free",
        "starts_at": BASE,
        "ends_at": ENDS,
        "registration_opens_at": OPENS,
        "registration_closes_at": CLOSES,
        "location": "Main hall",
        "created_by": w.owner,
    }
    values.update(over)
    cols = list(values)
    placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
    # Column names come from this test module only.
    sql = f"INSERT INTO public.events ({', '.join(cols)}) VALUES ({placeholders}) RETURNING id"  # noqa: S608
    event_id: UUID = await w.conn.fetchval(sql, *values.values())
    return event_id


async def make_ticket(
    w: World,
    event: UUID,
    *,
    org: UUID | None = None,
    name: str | None = None,
    price: int = 0,
    capacity: int = 5,
    sales_open: datetime = OPENS,
    sales_close: datetime = CLOSES,
) -> UUID:
    ticket_id: UUID = await w.conn.fetchval(
        "INSERT INTO public.event_ticket_types (organization_id, event_id, name, price_minor,"
        " currency, capacity, sales_open_at, sales_close_at)"
        " VALUES ($1, $2, $3, $4, 'USD', $5, $6, $7) RETURNING id",
        org or w.org,
        event,
        name or f"Ticket {uuid4().hex[:8]}",
        price,
        capacity,
        sales_open,
        sales_close,
    )
    return ticket_id


async def make_registration(
    w: World,
    event: UUID,
    ticket: UUID,
    user: UUID,
    *,
    status: str = "confirmed",
    price: int = 0,
    org: UUID | None = None,
) -> UUID:
    cancelled = status == "cancelled"
    reg_id: UUID = await w.conn.fetchval(
        "INSERT INTO public.event_registrations (organization_id, event_id, ticket_type_id,"
        " user_id, status, price_minor_snapshot, currency, cancelled_at, cancelled_by)"
        " VALUES ($1, $2, $3, $4, $5, $6, 'PKR', $7, $8) RETURNING id",
        org or w.org,
        event,
        ticket,
        user,
        status,
        price,
        datetime.now(UTC) if cancelled else None,
        user if cancelled else None,
    )
    return reg_id


async def make_checkin(
    w: World, event: UUID, registration: UUID, *, org: UUID | None = None
) -> UUID:
    checkin_id: UUID = await w.conn.fetchval(
        "INSERT INTO public.event_checkins (organization_id, event_id, registration_id, method,"
        " checked_in_by) VALUES ($1, $2, $3, 'qr', $4) RETURNING id",
        org or w.org,
        event,
        registration,
        w.owner,
    )
    return checkin_id


async def write_ticket(
    conn: asyncpg.Connection, registration: UUID, token_hash: str | None, version: int = 1
) -> None:
    """Change the ticket columns with ``app.ticket_write`` on, as the SECURITY DEFINER functions do."""
    async with conn.transaction():
        await conn.execute("SELECT set_config('app.ticket_write', 'on', true)")
        await conn.execute(
            "UPDATE public.event_registrations SET ticket_token_hash = $2, ticket_version = $3,"
            " ticket_issued_at = now() WHERE id = $1",
            registration,
            token_hash,
            version,
        )
        await conn.execute("SELECT set_config('app.ticket_write', 'off', true)")


async def standard(w: World, **event_over: Any) -> tuple[UUID, UUID]:
    """A draft free event with one free ticket type."""
    event = await make_event(w, **event_over)
    ticket = await make_ticket(w, event)
    return event, ticket


# --------------------------------------------------------------------------------------
# events: checks and status pairs
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("old", EVENT_STATUSES)
@pytest.mark.parametrize("new", EVENT_STATUSES)
async def test_event_status_pairs(world: World, old: str, new: str) -> None:
    if old == new:
        return  # not a transition
    w = world
    stamps: dict[str, Any] = {}
    if old in ("published", "completed"):
        stamps["published_at"] = BASE
    if old == "completed":
        stamps["completed_at"] = BASE
    if old == "cancelled":
        stamps["cancelled_at"] = BASE
        stamps["cancel_reason"] = "Weather"
    if old == "archived":
        stamps["archived_at"] = BASE
    event, _ = await standard(w, status=old, **stamps)
    sql = (
        "UPDATE public.events SET status = $2, published_at = coalesce(published_at, now()),"
        " completed_at = coalesce(completed_at, now()),"
        " cancelled_at = coalesce(cancelled_at, now()),"
        " cancel_reason = coalesce(cancel_reason, 'Reason'),"
        " archived_at = coalesce(archived_at, now()) WHERE id = $1"
    )
    if (old, new) in ALLOWED_EVENT_PAIRS:
        await w.conn.execute(sql, event, new)
        assert await w.conn.fetchval("SELECT status FROM public.events WHERE id = $1", event) == new
    else:
        await expect_error(w.conn, sql, event, new, state=CHECK, text="invalid_event_transition")
        assert await w.conn.fetchval("SELECT status FROM public.events WHERE id = $1", event) == old


async def test_event_status_value_is_checked(world: World) -> None:
    await expect_error(
        world.conn,
        "INSERT INTO public.events (organization_id, title, format, cost_designation, starts_at,"
        " ends_at, registration_opens_at, registration_closes_at, created_by, status, location)"
        " VALUES ($1, 'Bad status', 'physical', 'free', $2, $3, $4, $5, $6, 'live', 'Hall')",
        world.org,
        BASE,
        ENDS,
        OPENS,
        CLOSES,
        world.owner,
        state=CHECK,
        constraint="events_status_chk",
    )


async def test_ends_at_must_follow_starts_at(world: World) -> None:
    w = world
    for ends in (BASE, BASE - timedelta(minutes=1)):
        with pytest.raises(asyncpg.CheckViolationError) as info:
            async with w.conn.transaction():
                await make_event(w, ends_at=ends, registration_closes_at=BASE - timedelta(hours=1))
        assert info.value.constraint_name == "events_time_order_chk"


@pytest.mark.parametrize(
    ("opens", "closes"),
    [
        (OPENS, OPENS),  # closes == opens
        (OPENS, OPENS - timedelta(hours=1)),  # closes < opens
        (OPENS, ENDS + timedelta(seconds=1)),  # closes after the event ends
    ],
)
async def test_registration_window_checks(world: World, opens: datetime, closes: datetime) -> None:
    w = world
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_event(w, registration_opens_at=opens, registration_closes_at=closes)
    assert info.value.constraint_name == "events_registration_window_chk"


async def test_registration_may_close_exactly_when_the_event_ends(world: World) -> None:
    await make_event(world, registration_closes_at=ENDS)


async def test_text_and_url_limits(world: World) -> None:
    w = world
    cases: list[tuple[dict[str, Any], str]] = [
        ({"title": "ab"}, "events_title_len"),
        ({"title": "   a   "}, "events_title_len"),
        ({"title": "x" * 121}, "events_title_len"),
        ({"description": "x" * 5001}, "events_description_len"),
        ({"location": "x" * 201}, "events_location_len"),
        (
            {"format": "online", "location": None, "online_url": "http://example.test"},
            "events_online_url_chk",
        ),
        ({"format": "weird"}, "events_format_chk"),
        ({"visibility": "secret"}, "events_visibility_chk"),
        ({"cost_designation": "donation"}, "events_cost_designation_chk"),
    ]
    for over, name in cases:
        with pytest.raises(asyncpg.CheckViolationError) as info:
            async with w.conn.transaction():
                await make_event(w, **over)
        assert info.value.constraint_name == name, over
    await make_event(w, title="x" * 120, description="x" * 5000, location="x" * 200)


@pytest.mark.parametrize(
    ("fmt", "location", "url", "ok"),
    [
        ("physical", "Hall", None, True),
        ("physical", None, None, False),
        ("physical", "   ", None, False),
        ("online", None, "https://meet.example.test/x", True),
        ("online", None, None, False),
        ("online", "Hall", None, False),
        ("hybrid", "Hall", "https://meet.example.test/x", True),
        ("hybrid", "Hall", None, False),
        ("hybrid", None, "https://meet.example.test/x", False),
        ("hybrid", " ", None, False),
    ],
)
async def test_publish_location_and_link_rules(
    world: World, fmt: str, location: str | None, url: str | None, ok: bool
) -> None:
    w = world
    # A draft may be incomplete.
    event, _ = await standard(w, format=fmt, location=location, online_url=url)
    sql = "UPDATE public.events SET status = 'published', published_at = now() WHERE id = $1"
    if ok:
        await w.conn.execute(sql, event)
    else:
        await expect_error(w.conn, sql, event, state=CHECK, constraint="events_publish_fields_chk")


async def test_status_timestamp_checks(world: World) -> None:
    w = world
    event, _ = await standard(w)
    for sql, name in [
        (
            "UPDATE public.events SET status = 'cancelled', cancelled_at = now() WHERE id = $1",
            "events_status_ts_chk",
        ),
        (
            "UPDATE public.events SET status = 'cancelled', cancel_reason = 'Rain' WHERE id = $1",
            "events_status_ts_chk",
        ),
        (
            "UPDATE public.events SET status = 'cancelled', cancelled_at = now(),"
            " cancel_reason = 'x' WHERE id = $1",
            "events_cancel_reason_len",
        ),
        ("UPDATE public.events SET status = 'published' WHERE id = $1", "events_status_ts_chk"),
    ]:
        await expect_error(w.conn, sql, event, state=CHECK, constraint=name)


async def test_publish_needs_an_active_ticket_type(world: World) -> None:
    w = world
    event = await make_event(w)
    sql = "UPDATE public.events SET status = 'published', published_at = now() WHERE id = $1"
    await expect_error(w.conn, sql, event, state=CHECK, text="no_ticket_type")
    ticket = await make_ticket(w, event)
    await w.conn.execute(
        "UPDATE public.event_ticket_types SET is_active = false WHERE id = $1", ticket
    )
    await expect_error(w.conn, sql, event, state=CHECK, text="no_ticket_type")
    await w.conn.execute(
        "UPDATE public.event_ticket_types SET is_active = true WHERE id = $1", ticket
    )
    await w.conn.execute(sql, event)


@pytest.mark.parametrize("locked", ["completed", "cancelled", "archived"])
async def test_locked_states_freeze_event_content(world: World, locked: str) -> None:
    w = world
    stamps: dict[str, Any] = {}
    if locked == "completed":
        stamps = {"published_at": BASE, "completed_at": BASE}
    elif locked == "cancelled":
        stamps = {"cancelled_at": BASE, "cancel_reason": "Weather"}
    else:
        stamps = {"archived_at": BASE}
    event, _ = await standard(w, status=locked, **stamps)
    for column, value in [
        ("title", "New title"),
        ("description", "New description"),
        ("location", "Elsewhere"),
        ("starts_at", BASE + timedelta(minutes=1)),
        ("format", "hybrid"),
    ]:
        await expect_error(
            w.conn,
            f"UPDATE public.events SET {column} = $2 WHERE id = $1",  # noqa: S608
            event,
            value,
            state=CHECK,
            text="event_locked",
        )


async def test_published_event_locks_format_visibility_and_cost(world: World) -> None:
    w = world
    event, _ = await standard(w, status="published", published_at=BASE, online_url=None)
    for column, value in [
        ("format", "hybrid"),
        ("visibility", "members_only"),
        ("cost_designation", "paid"),
    ]:
        await expect_error(
            w.conn,
            f"UPDATE public.events SET {column} = $2 WHERE id = $1",  # noqa: S608
            event,
            value,
            state=CHECK,
            text="event_field_locked",
        )
    # Other fields stay editable while published.
    await w.conn.execute(
        "UPDATE public.events SET title = 'Renamed event', location = 'New hall' WHERE id = $1",
        event,
    )


async def test_event_owner_and_creator_never_change(world: World) -> None:
    w = world
    event, _ = await standard(w)
    await expect_error(
        w.conn,
        "UPDATE public.events SET organization_id = $2 WHERE id = $1",
        event,
        w.other_org,
        state=CHECK,
        text="event_field_locked",
    )
    await expect_error(
        w.conn,
        "UPDATE public.events SET created_by = $2 WHERE id = $1",
        event,
        w.user,
        state=CHECK,
        text="event_field_locked",
    )


# --------------------------------------------------------------------------------------
# ticket types
# --------------------------------------------------------------------------------------
async def test_ticket_type_currency_comes_from_the_organization(world: World) -> None:
    event = await make_event(world)
    ticket = await make_ticket(world, event)
    assert (
        await world.conn.fetchval(
            "SELECT currency FROM public.event_ticket_types WHERE id = $1", ticket
        )
        == "PKR"
    )


async def test_ticket_price_must_match_cost_designation(world: World) -> None:
    w = world
    free = await make_event(w, cost_designation="free")
    paid = await make_event(w, cost_designation="paid")
    for event, price in [(free, 100), (paid, 0)]:
        with pytest.raises(asyncpg.CheckViolationError) as info:
            async with w.conn.transaction():
                await make_ticket(w, event, price=price)
        assert "ticket_price_invalid" in info.value.message
    await make_ticket(w, free, price=0)
    ticket = await make_ticket(w, paid, price=1)
    await expect_error(
        w.conn,
        "UPDATE public.event_ticket_types SET price_minor = 0 WHERE id = $1",
        ticket,
        state=CHECK,
        text="ticket_price_invalid",
    )


async def test_ticket_field_checks(world: World) -> None:
    w = world
    event = await make_event(w)
    cases: list[tuple[dict[str, Any], str]] = [
        ({"capacity": 0}, "event_ticket_types_capacity_chk"),
        ({"capacity": -3}, "event_ticket_types_capacity_chk"),
        ({"name": "a"}, "event_ticket_types_name_len"),
        ({"name": "x" * 61}, "event_ticket_types_name_len"),
        ({"sales_close": OPENS}, "event_ticket_types_sales_window_chk"),
        ({"sales_close": OPENS - timedelta(hours=1)}, "event_ticket_types_sales_window_chk"),
    ]
    for over, name in cases:
        with pytest.raises(asyncpg.CheckViolationError) as info:
            async with w.conn.transaction():
                await make_ticket(w, event, **over)
        assert info.value.constraint_name == name, over
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_ticket(w, event, price=-1)
    # The price trigger runs before the CHECK, so a negative price is refused by the trigger.
    assert "ticket_price_invalid" in info.value.message
    await make_ticket(w, event, capacity=1, name="ab")


async def test_ticket_sales_window_cannot_outlast_the_event(world: World) -> None:
    w = world
    event = await make_event(w)
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_ticket(w, event, sales_close=ENDS + timedelta(seconds=1))
    assert "ticket_sales_window_invalid" in info.value.message
    await make_ticket(w, event, sales_close=ENDS)


async def test_ticket_name_is_unique_per_event_ignoring_case_and_padding(world: World) -> None:
    w = world
    event = await make_event(w)
    other_event = await make_event(w)
    await make_ticket(w, event, name="General")
    for dup in ("general", "GENERAL", "  General  "):
        with pytest.raises(asyncpg.UniqueViolationError) as info:
            async with w.conn.transaction():
                await make_ticket(w, event, name=dup)
        assert info.value.constraint_name == "event_ticket_types_name_key"
    await make_ticket(w, other_event, name="General")


async def test_ticket_type_edits_after_registration(world: World) -> None:
    w = world
    event = await make_event(w, cost_designation="paid")
    ticket = await make_ticket(w, event, price=5)
    await w.conn.execute("UPDATE public.event_ticket_types SET capacity = 1 WHERE id = $1", ticket)
    await w.conn.execute("UPDATE public.event_ticket_types SET capacity = 3 WHERE id = $1", ticket)
    await w.conn.execute(
        "UPDATE public.event_ticket_types SET price_minor = 7 WHERE id = $1", ticket
    )
    await make_registration(w, event, ticket, w.user, status="pending_payment", price=7)
    await make_registration(w, event, ticket, w.user2, status="pending_payment", price=7)

    await expect_error(
        w.conn,
        "UPDATE public.event_ticket_types SET price_minor = 8 WHERE id = $1",
        ticket,
        state=CHECK,
        text="ticket_type_locked",
    )
    await expect_error(
        w.conn,
        "UPDATE public.event_ticket_types SET currency = 'USD' WHERE id = $1",
        ticket,
        state=CHECK,
        text="ticket_type_locked",
    )
    await expect_error(
        w.conn,
        "UPDATE public.event_ticket_types SET capacity = 1 WHERE id = $1",
        ticket,
        state=CHECK,
        text="ticket_type_locked",
    )
    other_event = await make_event(w, cost_designation="paid")
    await expect_error(
        w.conn,
        "UPDATE public.event_ticket_types SET event_id = $2 WHERE id = $1",
        ticket,
        other_event,
        state=CHECK,
        text="ticket_type_locked",
    )
    # Capacity equal to the active count, larger capacity, and name or window edits are allowed.
    await w.conn.execute("UPDATE public.event_ticket_types SET capacity = 2 WHERE id = $1", ticket)
    await w.conn.execute("UPDATE public.event_ticket_types SET capacity = 9 WHERE id = $1", ticket)
    await w.conn.execute(
        "UPDATE public.event_ticket_types SET name = 'Renamed', is_active = false WHERE id = $1",
        ticket,
    )


async def test_cancelled_registrations_do_not_hold_back_a_capacity_reduction(
    world: World,
) -> None:
    w = world
    event, ticket = await standard(w)
    await make_registration(w, event, ticket, w.user)
    await make_registration(w, event, ticket, w.user2, status="cancelled")
    await w.conn.execute("UPDATE public.event_ticket_types SET capacity = 1 WHERE id = $1", ticket)


# --------------------------------------------------------------------------------------
# registrations
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("old", REGISTRATION_STATUSES)
@pytest.mark.parametrize("new", REGISTRATION_STATUSES)
async def test_registration_status_pairs(world: World, old: str, new: str) -> None:
    if old == new:
        return
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user, status=old)
    sql = (
        "UPDATE public.event_registrations SET status = $2,"
        " cancelled_at = CASE WHEN $2 = 'cancelled' THEN now() END,"
        " cancelled_by = CASE WHEN $2 = 'cancelled' THEN user_id END WHERE id = $1"
    )
    if (old, new) in ALLOWED_REGISTRATION_PAIRS:
        await w.conn.execute(sql, reg, new)
        assert (
            await w.conn.fetchval(
                "SELECT status FROM public.event_registrations WHERE id = $1", reg
            )
            == new
        )
    else:
        await expect_error(
            w.conn, sql, reg, new, state=CHECK, text="invalid_registration_transition"
        )


async def test_registration_status_value_and_snapshot_checks(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, ticket, w.user, status="attended")
    assert info.value.constraint_name == "event_registrations_status_chk"
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, ticket, w.user, status="pending_payment", price=-1)
    assert info.value.constraint_name == "event_registrations_price_chk"


async def test_registration_identity_columns_are_locked(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    other_event = await make_event(w)
    reg = await make_registration(w, event, ticket, w.user)
    for sql, arg in [
        ("UPDATE public.event_registrations SET user_id = $2 WHERE id = $1", w.user2),
        ("UPDATE public.event_registrations SET event_id = $2 WHERE id = $1", other_event),
    ]:
        await expect_error(w.conn, sql, reg, arg, state=CHECK, text="registration_field_locked")


async def test_paid_registration_is_never_confirmed(world: World) -> None:
    w = world
    event = await make_event(w, cost_designation="paid")
    ticket = await make_ticket(w, event, price=500)
    # Direct INSERT of a paid confirmed row.
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, ticket, w.user, status="confirmed", price=500)
    assert "paid_registration_not_confirmable" in info.value.message
    # Direct UPDATE of a paid pending row.
    reg = await make_registration(w, event, ticket, w.user, status="pending_payment", price=500)
    await expect_error(
        w.conn,
        "UPDATE public.event_registrations SET status = 'confirmed' WHERE id = $1",
        reg,
        state=CHECK,
        text="paid_registration_not_confirmable",
    )
    assert (
        await w.conn.fetchval("SELECT status FROM public.event_registrations WHERE id = $1", reg)
        == "pending_payment"
    )
    # Even with the ticket flag on, the status guard still refuses.
    async with w.conn.transaction():
        await w.conn.execute("SELECT set_config('app.ticket_write', 'on', true)")
        await expect_error(
            w.conn,
            "UPDATE public.event_registrations SET status = 'confirmed' WHERE id = $1",
            reg,
            state=CHECK,
            text="paid_registration_not_confirmable",
        )
    # A free (zero-price) row may be confirmed.
    free_event, free_ticket = await standard(w)
    await make_registration(w, free_event, free_ticket, w.user, status="confirmed", price=0)


async def test_ticket_columns_change_only_with_the_flag(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    for sql in [
        "UPDATE public.event_registrations SET ticket_token_hash = repeat('c', 64) WHERE id = $1",
        "UPDATE public.event_registrations SET ticket_version = 1 WHERE id = $1",
        "UPDATE public.event_registrations SET ticket_issued_at = now() WHERE id = $1",
    ]:
        await expect_error(
            w.conn, sql, reg, state=INSUFFICIENT_PRIVILEGE, text="ticket_write_not_permitted"
        )
    # The flag is transaction-local: it must be off again after write_ticket.
    await write_ticket(w.conn, reg, HASH_A, 1)
    row = await w.conn.fetchrow(
        "SELECT ticket_token_hash, ticket_version FROM public.event_registrations WHERE id = $1",
        reg,
    )
    assert row is not None
    assert row["ticket_token_hash"] == HASH_A
    assert row["ticket_version"] == 1
    await expect_error(
        w.conn,
        "UPDATE public.event_registrations SET ticket_version = 2 WHERE id = $1",
        reg,
        state=INSUFFICIENT_PRIVILEGE,
        text="ticket_write_not_permitted",
    )
    # Other columns need no flag. A cancelled row holds no hash, so clear it first (with the flag).
    await write_ticket(w.conn, reg, None, 1)
    await w.conn.execute(
        "UPDATE public.event_registrations SET status = 'cancelled', cancelled_at = now(),"
        " cancelled_by = user_id WHERE id = $1",
        reg,
    )


async def test_ticket_hash_rules(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    reg2 = await make_registration(w, event, ticket, w.user2)
    pending = await make_registration(
        w, event, ticket, await create_user(w.conn), status="pending_payment"
    )

    with pytest.raises(asyncpg.CheckViolationError) as info:
        await write_ticket(w.conn, reg, "ABC")
    assert info.value.constraint_name == "event_registrations_hash_fmt"
    with pytest.raises(asyncpg.CheckViolationError) as info:
        await write_ticket(w.conn, reg, "A" * 64)  # uppercase hex is not the stored format
    assert info.value.constraint_name == "event_registrations_hash_fmt"
    with pytest.raises(asyncpg.CheckViolationError) as info:
        await write_ticket(w.conn, pending, HASH_A)
    assert info.value.constraint_name == "registrations_ticket_chk"

    await write_ticket(w.conn, reg, HASH_A)
    with pytest.raises(asyncpg.UniqueViolationError) as info:
        await write_ticket(w.conn, reg2, HASH_A)
    assert info.value.constraint_name == "event_registrations_token_hash_key"
    await write_ticket(w.conn, reg2, HASH_B)
    # A cancelled registration cannot keep a hash.
    await expect_error(
        w.conn,
        "UPDATE public.event_registrations SET status = 'cancelled', cancelled_at = now(),"
        " cancelled_by = user_id WHERE id = $1",
        reg,
        state=CHECK,
        constraint="registrations_ticket_chk",
    )


async def test_duplicate_active_registration(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    second_ticket = await make_ticket(w, event)
    await make_registration(w, event, ticket, w.user, status="pending_payment")
    for status in ("pending_payment", "confirmed"):
        with pytest.raises(asyncpg.UniqueViolationError) as info:
            async with w.conn.transaction():
                await make_registration(w, event, second_ticket, w.user, status=status)
        assert info.value.constraint_name == "event_registrations_active_user_key"
    # Rejected and cancelled rows do not block, and several may exist.
    await make_registration(w, event, ticket, w.user, status="cancelled")
    await make_registration(w, event, ticket, w.user, status="cancelled")
    await make_registration(w, event, ticket, w.user, status="rejected")
    # After the active row is cancelled, a new active row is allowed.
    await w.conn.execute(
        "UPDATE public.event_registrations SET status = 'cancelled', cancelled_at = now(),"
        " cancelled_by = user_id WHERE event_id = $1 AND user_id = $2 AND status = 'pending_payment'",
        event,
        w.user,
    )
    await make_registration(w, event, ticket, w.user, status="confirmed")


async def test_capacity_overflow_by_direct_insert_fails_at_the_deferred_check(
    world: World,
) -> None:
    w = world
    event = await make_event(w)
    ticket = await make_ticket(w, event, capacity=2)
    u3 = await create_user(w.conn)
    await make_registration(w, event, ticket, w.user)
    await make_registration(w, event, ticket, w.user2, status="pending_payment")
    # Statement level: the insert goes through. The capacity check is deferred.
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, ticket, u3)
            await w.conn.execute("SET CONSTRAINTS public.registrations_capacity_check IMMEDIATE")
    assert "event_full" in info.value.message


async def test_capacity_check_passes_up_to_capacity_and_ignores_inactive_rows(
    world: World,
) -> None:
    w = world
    event = await make_event(w)
    ticket = await make_ticket(w, event, capacity=2)
    u3 = await create_user(w.conn)
    await make_registration(w, event, ticket, w.user)
    await make_registration(w, event, ticket, w.user2, status="pending_payment")
    await make_registration(w, event, ticket, u3, status="cancelled")
    await make_registration(w, event, ticket, u3, status="rejected")
    await w.conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await w.conn.execute("SET CONSTRAINTS ALL DEFERRED")


async def test_capacity_overflow_by_status_update_is_caught(world: World) -> None:
    w = world
    event = await make_event(w)
    ticket = await make_ticket(w, event, capacity=1)
    await make_registration(w, event, ticket, w.user)
    # Active rows beyond capacity cannot be reached through status updates either: a registration
    # that is no longer active cannot become active again.
    cancelled = await make_registration(w, event, ticket, w.user2, status="cancelled")
    await expect_error(
        w.conn,
        "UPDATE public.event_registrations SET status = 'confirmed', cancelled_at = NULL,"
        " cancelled_by = NULL WHERE id = $1",
        cancelled,
        state=CHECK,
        text="invalid_registration_transition",
    )


async def test_composite_foreign_keys_block_cross_organization_references(
    world: World,
) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)

    # Ticket type of organization B pointing at an event of organization A.
    with pytest.raises(asyncpg.ForeignKeyViolationError) as info:
        async with w.conn.transaction():
            await make_ticket(w, event, org=w.other_org)
    assert info.value.constraint_name == "event_ticket_types_event_fk"

    # Registration of organization B pointing at an event or ticket type of organization A.
    with pytest.raises(asyncpg.ForeignKeyViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, ticket, w.user2, org=w.other_org)
    assert info.value.constraint_name in {
        "event_registrations_event_fk",
        "event_registrations_ticket_type_fk",
    }

    # Registration of A for a ticket type of another event stays in A: allowed by the FK,
    # but a ticket type in B for an event of B cannot be used by an A registration.
    other_event = await make_event(w, org=w.other_org, created_by=w.owner)
    other_ticket = await make_ticket(w, other_event, org=w.other_org)
    with pytest.raises(asyncpg.ForeignKeyViolationError) as info:
        async with w.conn.transaction():
            await make_registration(w, event, other_ticket, w.user2)
    assert info.value.constraint_name == "event_registrations_ticket_type_fk"

    # Check-in of organization B for an event and registration of A.
    # The BEFORE INSERT trigger looks the registration up inside organization B, finds none, and
    # refuses first; the composite foreign keys would refuse it otherwise.
    with pytest.raises(asyncpg.PostgresError) as info:
        async with w.conn.transaction():
            await make_checkin(w, event, reg, org=w.other_org)
    assert info.value.sqlstate in {CHECK, FK}


# --------------------------------------------------------------------------------------
# check-ins
# --------------------------------------------------------------------------------------
async def test_checkin_event_must_match_the_registration(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    other_event = await make_event(w)
    reg = await make_registration(w, event, ticket, w.user)
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_checkin(w, other_event, reg)
    assert "checkin_event_mismatch" in info.value.message
    await make_checkin(w, event, reg)


@pytest.mark.parametrize("status", ["pending_payment", "cancelled", "rejected"])
async def test_checkin_needs_a_confirmed_registration(world: World, status: str) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user, status=status)
    with pytest.raises(asyncpg.CheckViolationError) as info:
        async with w.conn.transaction():
            await make_checkin(w, event, reg)
    assert "registration_not_confirmed" in info.value.message


async def test_only_one_active_checkin_per_registration(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    first = await make_checkin(w, event, reg)
    with pytest.raises(asyncpg.UniqueViolationError) as info:
        async with w.conn.transaction():
            await make_checkin(w, event, reg)
    assert info.value.constraint_name == "event_checkins_active_registration_key"

    await w.conn.execute(
        "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2,"
        " reversal_reason = 'Scanned by mistake' WHERE id = $1",
        first,
        w.owner,
    )
    second = await make_checkin(w, event, reg)
    assert second != first
    assert (
        await w.conn.fetchval(
            "SELECT count(*) FROM public.event_checkins WHERE registration_id = $1", reg
        )
        == 2
    )


async def test_checkin_method_check(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    await expect_error(
        w.conn,
        "INSERT INTO public.event_checkins (organization_id, event_id, registration_id, method,"
        " checked_in_by) VALUES ($1, $2, $3, 'nfc', $4)",
        w.org,
        event,
        reg,
        w.owner,
        state=CHECK,
        constraint="event_checkins_method_chk",
    )


async def test_checkin_reversal_columns_are_set_together_and_once(world: World) -> None:
    w = world
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    checkin = await make_checkin(w, event, reg)

    for sql, name in [
        (
            "UPDATE public.event_checkins SET reversed_at = now() WHERE id = $1 AND $2::uuid IS NOT NULL",
            "event_checkins_reversal_chk",
        ),
        (
            "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2 WHERE id = $1",
            "event_checkins_reversal_chk",
        ),
        (
            "UPDATE public.event_checkins SET reversal_reason = 'Duplicate scan'"
            " WHERE id = $1 AND $2::uuid IS NOT NULL",
            "event_checkins_reversal_chk",
        ),
        (
            "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2,"
            " reversal_reason = 'no' WHERE id = $1",
            "event_checkins_reason_len",
        ),
    ]:
        await expect_error(w.conn, sql, checkin, w.owner, state=CHECK, constraint=name)

    # Other columns cannot change, even before the reversal.
    await expect_error(
        w.conn,
        "UPDATE public.event_checkins SET method = 'manual' WHERE id = $1",
        checkin,
        state=CHECK,
        text="checkin_field_locked",
    )
    await expect_error(
        w.conn,
        "UPDATE public.event_checkins SET checked_in_at = now() + interval '1 day' WHERE id = $1",
        checkin,
        state=CHECK,
        text="checkin_field_locked",
    )

    await w.conn.execute(
        "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2,"
        " reversal_reason = 'Scanned by mistake' WHERE id = $1",
        checkin,
        w.owner,
    )
    # Reversal columns are write-once.
    for sql in [
        "UPDATE public.event_checkins SET reversal_reason = 'Another reason' WHERE id = $1",
        "UPDATE public.event_checkins SET reversed_at = NULL, reversed_by = NULL,"
        " reversal_reason = NULL WHERE id = $1",
        "UPDATE public.event_checkins SET reversed_at = now() WHERE id = $1",
    ]:
        await expect_error(w.conn, sql, checkin, state=CHECK, text="checkin_already_reversed")


# --------------------------------------------------------------------------------------
# delete and truncate
# --------------------------------------------------------------------------------------
async def _seed_all(w: World) -> dict[str, UUID]:
    event, ticket = await standard(w)
    reg = await make_registration(w, event, ticket, w.user)
    checkin = await make_checkin(w, event, reg)
    return {
        "events": event,
        "event_ticket_types": ticket,
        "event_registrations": reg,
        "event_checkins": checkin,
    }


async def test_delete_is_refused_on_all_four_tables(world: World) -> None:
    w = world
    ids = await _seed_all(w)
    for table, row_id in ids.items():
        await expect_error(
            w.conn,
            f"DELETE FROM public.{table} WHERE id = $1",  # noqa: S608
            row_id,
            state=CHECK,
            text="delete_not_permitted",
        )
        assert (
            await w.conn.fetchval(
                f"SELECT count(*) FROM public.{table} WHERE id = $1",  # noqa: S608
                row_id,
            )
            == 1
        )


async def test_truncate_is_refused_on_all_four_tables(world: World) -> None:
    w = world
    ids = await _seed_all(w)
    # TRUNCATE refuses to run while deferred trigger events are pending; flush them first.
    await w.conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await expect_error(
        w.conn,
        "TRUNCATE public.events, public.event_ticket_types, public.event_registrations,"
        " public.event_checkins",
        state=CHECK,
        text="delete_not_permitted",
    )
    for table in ids:
        # Truncating one table alone is also refused: by the trigger, or by the foreign keys
        # that point at it. Either way no row is lost.
        with pytest.raises(asyncpg.PostgresError):
            async with w.conn.transaction():
                await w.conn.execute(f"TRUNCATE public.{table}")
        assert (
            await w.conn.fetchval(
                f"SELECT count(*) FROM public.{table} WHERE id = $1",  # noqa: S608
                ids[table],
            )
            == 1
        )
