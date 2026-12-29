"""Cross-organization isolation for every events endpoint (spec 06, task 8.2).

Organization A's owner (who holds every permission) addresses the events, ticket types,
registrations, check-ins, and tokens of organization B. Every response must equal, apart from
the request ID, the response for an identifier that does not exist. Organization B's rows must
not change.

**Validates: Requirements 15.6, 18.1, 18.2, 18.3, 25.3**
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from tests.api.events_support import (
    EventFx,
    Timeline,
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
    new_ticket_token,
)
from tests.support_org import Actor, Api, Org, normalize

Call = tuple[str, str, Any]  # method, path (without /api/v1), body


@dataclass(frozen=True)
class Ids:
    """The identifiers one request set is built from."""

    event: UUID
    ticket_type: UUID
    registration: UUID
    check_in: UUID
    token: str


@dataclass(frozen=True)
class World:
    org_a: Org
    org_b: Org
    fx_a: EventFx
    fx_b: EventFx
    foreign: Ids
    missing: Ids


def calls(org: Org, ids: Ids, *, own_event: UUID | None = None) -> dict[str, Call]:
    """Every events endpoint addressed at ``org`` with ``ids``. Bodies are valid."""
    base = f"/organizations/{org.id}"
    ev = ids.event
    scan_event = own_event or ev
    return {
        "get_event": ("GET", events_path(org, ev), None),
        "patch_event": ("PATCH", events_path(org, ev), {"title": "Renamed"}),
        "publish": ("POST", events_path(org, ev, "publish"), None),
        "cancel_event": ("POST", events_path(org, ev, "cancel"), {"reason": "Not happening"}),
        "complete": ("POST", events_path(org, ev, "complete"), None),
        "archive": ("POST", events_path(org, ev, "archive"), None),
        "create_ticket_type": (
            "POST",
            events_path(org, ev, "ticket-types"),
            {
                "name": "Foreign tier",
                "price_minor": 0,
                "capacity": 5,
                "sales_open_at": "2031-01-01T00:00:00+00:00",
                "sales_close_at": "2031-01-02T00:00:00+00:00",
            },
        ),
        "patch_ticket_type": (
            "PATCH",
            events_path(org, ev, f"ticket-types/{ids.ticket_type}"),
            {"name": "Renamed tier"},
        ),
        "register": (
            "POST",
            events_path(org, ev, "registrations"),
            {"ticket_type_id": str(ids.ticket_type)},
        ),
        "list_registrations": ("GET", events_path(org, ev, "registrations"), None),
        "cancel_registration": ("POST", f"{base}/registrations/{ids.registration}/cancel", None),
        "issue_ticket": ("POST", f"{base}/registrations/{ids.registration}/ticket", None),
        "scan": ("POST", events_path(org, scan_event, "check-ins"), {"token": ids.token}),
        "manual_check_in": (
            "POST",
            events_path(org, ev, "check-ins/manual"),
            {"registration_id": str(ids.registration)},
        ),
        "attendance": ("GET", events_path(org, ev, "attendance"), None),
        "reverse": (
            "POST",
            f"{base}/check-ins/{ids.check_in}/reversal",
            {"reason": "Scanned by mistake"},
        ),
    }


async def build_world(api: Api) -> World:
    org_a = await api.org()
    org_b = await api.org()
    fx_a = await make_event(api, org_a)
    fx_b = await make_event(api, org_b, timeline=Timeline.running())
    reg_b, _, token_b = await insert_registration(api, fx_b)
    reg_b2, _, _ = await insert_registration(api, fx_b)
    check_in_b = await insert_check_in(api, fx_b, reg_b2)
    assert token_b is not None
    foreign = Ids(fx_b.event_id, fx_b.ticket_type_id, reg_b, check_in_b, token_b)
    missing = Ids(uuid4(), uuid4(), uuid4(), uuid4(), new_ticket_token())
    return World(org_a, org_b, fx_a, fx_b, foreign, missing)


async def send(api: Api, actor: Actor | None, call: Call) -> httpx.Response:
    method, path, body = call
    return await api.call(method, path, actor, body)


async def state_of_b(api: Api, fx: EventFx) -> tuple[Any, ...]:
    """A comparable snapshot of organization B's event, tickets, registrations, and check-ins."""
    conn = api.conn
    rows: list[Any] = []
    for sql in (
        "SELECT e::text FROM public.events e WHERE e.id = $1",
        "SELECT t::text FROM public.event_ticket_types t WHERE t.event_id = $1 ORDER BY t.id",
        "SELECT r::text FROM public.event_registrations r WHERE r.event_id = $1 ORDER BY r.id",
        "SELECT c::text FROM public.event_checkins c WHERE c.event_id = $1 ORDER BY c.id",
    ):
        rows.extend(r[0] for r in await conn.fetch(sql, fx.event_id))
    rows.append(await api.audit_count(fx.org.id))
    return tuple(rows)


@pytest.fixture
async def world(api: Api) -> World:
    return await build_world(api)


NAMES = list(
    calls(Org(uuid4(), "x", "x", Actor(uuid4())), Ids(uuid4(), uuid4(), uuid4(), uuid4(), "t"))
)


@pytest.mark.parametrize("name", NAMES)
async def test_foreign_ids_in_own_organization_equal_nonexistent_ids(
    api: Api, world: World, name: str
) -> None:
    """Organization A's owner uses B's identifiers under A's path."""
    before = await state_of_b(api, world.fx_b)
    # The scan hits A's own event so the foreign token is the only foreign element.
    own = world.fx_a.event_id
    foreign = calls(world.org_a, world.foreign, own_event=own if name == "scan" else None)[name]
    missing = calls(world.org_a, world.missing, own_event=own if name == "scan" else None)[name]
    got = await send(api, world.org_a.owner, foreign)
    expected = await send(api, world.org_a.owner, missing)
    assert expected.status_code == 404, expected.text
    assert normalize(got) == normalize(expected)
    assert await state_of_b(api, world.fx_b) == before


@pytest.mark.parametrize("name", NAMES)
async def test_foreign_organization_path_equals_nonexistent_organization(
    api: Api, world: World, name: str
) -> None:
    """A user outside B addresses B's own path: same response as an unknown organization."""
    outsider = world.org_a.owner
    before = await state_of_b(api, world.fx_b)
    real = calls(world.org_b, world.foreign)[name]
    ghost_org = Org(uuid4(), "ghost", "Ghost", outsider)
    ghost = calls(ghost_org, world.missing)[name]
    got = await send(api, outsider, real)
    expected = await send(api, outsider, ghost)
    assert expected.status_code == 404, expected.text
    assert normalize(got) == normalize(expected)
    assert await state_of_b(api, world.fx_b) == before


@pytest.mark.parametrize("name", ["get_event", "attendance", "list_registrations", "register"])
async def test_foreign_event_under_own_path_leaves_own_data_untouched(
    api: Api, world: World, name: str
) -> None:
    """A's own event is not affected by calls that carry B's event ID."""
    before = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_registrations WHERE organization_id = $1",
        world.org_a.id,
    )
    await send(api, world.org_a.owner, calls(world.org_a, world.foreign)[name])
    after = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_registrations WHERE organization_id = $1",
        world.org_a.id,
    )
    assert before == after == 0


def mixed_calls(w: World, ticket_type: UUID, registration: UUID) -> dict[str, Call]:
    """Own event of A combined with a child identifier that is foreign or nonexistent."""
    own = w.fx_a.event_id
    return {
        "patch_ticket_type": (
            "PATCH",
            events_path(w.org_a, own, f"ticket-types/{ticket_type}"),
            {"name": "Renamed tier"},
        ),
        "register": (
            "POST",
            events_path(w.org_a, own, "registrations"),
            {"ticket_type_id": str(ticket_type)},
        ),
        "manual_check_in": (
            "POST",
            events_path(w.org_a, own, "check-ins/manual"),
            {"registration_id": str(registration)},
        ),
    }


@pytest.mark.parametrize("name", ["patch_ticket_type", "register", "manual_check_in"])
async def test_own_event_with_foreign_child_equals_nonexistent_child(
    api: Api, world: World, name: str
) -> None:
    before = await state_of_b(api, world.fx_b)
    foreign = mixed_calls(world, world.fx_b.ticket_type_id, world.foreign.registration)[name]
    missing = mixed_calls(world, world.missing.ticket_type, world.missing.registration)[name]
    got = await send(api, world.org_a.owner, foreign)
    expected = await send(api, world.org_a.owner, missing)
    assert expected.status_code == 404, expected.text
    assert normalize(got) == normalize(expected)
    assert await state_of_b(api, world.fx_b) == before


async def test_foreign_token_scan_equals_unknown_token(api: Api, world: World) -> None:
    """B's valid token scanned at A's event, and A's event path at B, never reveals a ticket."""
    got = await api.post(
        events_path(world.org_a, world.fx_a.event_id, "check-ins"),
        world.org_a.owner,
        {"token": world.foreign.token},
    )
    expected = await api.post(
        events_path(world.org_a, world.fx_a.event_id, "check-ins"),
        world.org_a.owner,
        {"token": new_ticket_token()},
    )
    assert got.status_code == expected.status_code
    assert normalize(got) == normalize(expected)
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_checkins WHERE organization_id = $1", world.org_b.id
    )
    assert count == 1  # only the fixture check-in


async def test_public_event_under_other_slug_equals_nonexistent(api: Api, world: World) -> None:
    """A published event of B is not served under A's public slug."""
    got = await api.get(f"/public/organizations/{world.org_a.slug}/events/{world.foreign.event}")
    expected = await api.get(
        f"/public/organizations/{world.org_a.slug}/events/{world.missing.event}"
    )
    assert expected.status_code == 404
    assert normalize(got) == normalize(expected)


async def test_no_cross_leak_in_lists(api: Api, world: World) -> None:
    """A's event list and my-registrations never contain B's rows."""
    listing = await api.get(events_path(world.org_a), world.org_a.owner)
    assert listing.status_code == 200
    assert str(world.foreign.event) not in listing.text
    mine = await api.get("/me/registrations", world.org_a.owner)
    assert mine.status_code == 200
    assert str(world.foreign.event) not in mine.text
