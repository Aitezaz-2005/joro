"""Registration rule tests (spec 06, task 8.4).

Free registration, windows, ticket sales window, event states, forged fields, and the
membership requirement. The database clock decides every window, so events are placed relative
to the real time with ``Timeline``. Every test uses a fresh organization and fresh users.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.events.tokens import hash_token
from tests.api.events_support import (
    Timeline,
    api_register,
    build_personas,
    events_path,
    iso,
    make_event,
    registration_row,
)
from tests.support_org import Api


def _code(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])


async def _count(api: Api, event_id: Any) -> int:
    return int(
        await api.conn.fetchval(
            "SELECT count(*) FROM public.event_registrations WHERE event_id = $1", event_id
        )
    )


# ---- free registration -------------------------------------------------------------------


async def test_free_registration_confirms_and_returns_token_once(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "confirmed"
    assert body["price_minor_snapshot"] == 0
    assert body["currency"] == "PKR"
    token = body["ticket_token"]
    assert isinstance(token, str) and len(token) >= 43
    assert body["ticket_version"] == 1
    row = await registration_row(api, body["id"])
    assert row["user_id"] == user.user_id
    assert row["ticket_token_hash"] == hash_token(token)
    assert token not in str(dict(row))
    # The token is not readable again: the list shows no token.
    mine = await api.get("/me/registrations", user)
    assert mine.status_code == 200
    assert token not in mine.text
    audit = await api.conn.fetchval(
        "SELECT metadata::text FROM public.audit_logs WHERE organization_id = $1"
        " AND action = 'registration.created'",
        org.id,
    )
    assert audit is not None and token not in audit


async def test_duplicate_registration_is_already_registered(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    user = await api.member(org)
    first = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)
    assert first.status_code == 201

    second = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert second.status_code == 409
    assert _code(second) == "already_registered"
    assert await _count(api, fx.event_id) == 1


# ---- windows -----------------------------------------------------------------------------


async def test_registration_before_window_opens_is_closed(api: Api) -> None:
    org = await api.org()
    now = datetime.now(UTC)
    t = Timeline.build(
        starts_at=now + timedelta(days=3),
        ends_at=now + timedelta(days=3, hours=2),
        opens=now + timedelta(days=1),
        closes=now + timedelta(days=2),
    )
    fx = await make_event(api, org, timeline=t)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 409
    assert _code(response) == "registration_closed"
    assert await _count(api, fx.event_id) == 0


async def test_registration_after_window_closes_is_closed(api: Api) -> None:
    org = await api.org()
    now = datetime.now(UTC)
    t = Timeline.build(
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        opens=now - timedelta(days=3),
        closes=now - timedelta(days=1),
    )
    fx = await make_event(api, org, timeline=t)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 409
    assert _code(response) == "registration_closed"
    assert await _count(api, fx.event_id) == 0


async def test_client_supplied_time_is_ignored(api: Api) -> None:
    org = await api.org()
    now = datetime.now(UTC)
    closed = Timeline.build(
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        opens=now - timedelta(days=3),
        closes=now - timedelta(days=1),
    )
    closed_fx = await make_event(api, org, timeline=closed)
    open_fx = await make_event(api, org)
    user = await api.member(org)
    # Headers that claim the clock is inside, or outside, the window change nothing.
    inside = {
        "Date": (now - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT"),
        "X-Now": iso(now - timedelta(days=2)),
        "X-Request-Time": iso(now - timedelta(days=2)),
    }
    outside = {
        "Date": (now + timedelta(days=30)).strftime("%a, %d %b %Y %H:%M:%S GMT"),
        "X-Now": iso(now + timedelta(days=30)),
        "X-Request-Time": iso(now + timedelta(days=30)),
    }

    r1 = await api.post(
        events_path(org, closed_fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(closed_fx.ticket_type_id)},
        headers=inside,
    )
    r2 = await api.post(
        events_path(org, open_fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(open_fx.ticket_type_id)},
        headers=outside,
    )
    # A time field in the body is an extra field.
    r3 = await api.post(
        events_path(org, open_fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(open_fx.ticket_type_id), "now": iso(now)},
    )

    assert (r1.status_code, _code(r1)) == (409, "registration_closed")
    assert r2.status_code == 201
    assert r3.status_code == 422


@pytest.mark.parametrize("when", ["before", "after"])
async def test_outside_ticket_sales_window_is_unavailable(api: Api, when: str) -> None:
    org = await api.org()
    now = datetime.now(UTC)
    # Registration is open, but sales open later or have closed already.
    if when == "before":
        sales = (now + timedelta(hours=5), now + timedelta(hours=8))
    else:
        sales = (now - timedelta(days=2), now - timedelta(hours=1))
    t = Timeline(
        starts_at=now + timedelta(days=2),
        ends_at=now + timedelta(days=2, hours=3),
        registration_opens_at=now - timedelta(days=1),
        registration_closes_at=now + timedelta(days=1),
        sales_open_at=sales[0],
        sales_close_at=sales[1],
    )
    fx = await make_event(api, org, timeline=t)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 409
    assert _code(response) == "ticket_type_unavailable"
    assert await _count(api, fx.event_id) == 0


async def test_inactive_ticket_type_is_unavailable(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    await api.conn.execute(
        "UPDATE public.event_ticket_types SET is_active = false WHERE id = $1", fx.ticket_type_id
    )
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 409
    assert _code(response) == "ticket_type_unavailable"
    assert await _count(api, fx.event_id) == 0


# ---- event states ------------------------------------------------------------------------


async def test_cancelled_event_rejects_registration(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, status="cancelled")
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 409
    assert _code(response) == "event_cancelled"
    assert await _count(api, fx.event_id) == 0


async def test_draft_event_is_hidden_without_manage_and_not_open_with_it(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org, status="draft")

    hidden = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.member)
    manager = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.event_manager)

    assert hidden.status_code == 404
    assert _code(hidden) == "not_found"
    assert manager.status_code == 409
    assert _code(manager) == "event_not_open"
    assert await _count(api, fx.event_id) == 0


async def test_ticket_type_of_another_event_is_not_found(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    other = await make_event(api, org)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, other.ticket_type_id, user)
    unknown = await api_register(api, org, fx.event_id, uuid4(), user)

    assert response.status_code == 404
    assert _code(response) == "not_found"
    assert unknown.status_code == 404
    assert response.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert await _count(api, fx.event_id) == 0
    assert await _count(api, other.event_id) == 0


# ---- forged fields -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "confirmed"},
        {"payment_status": "paid"},
        {"confirmed": True},
        {"user_id": str(uuid4())},
        {"price_minor": 0},
        {"price_minor_snapshot": 0},
        {"organization_id": str(uuid4())},
        {"capacity": 1000},
    ],
)
async def test_forged_registration_fields_are_422(api: Api, extra: dict[str, Any]) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=5000)
    user = await api.member(org)

    response = await api.post(
        events_path(org, fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(fx.ticket_type_id), **extra},
    )

    assert response.status_code == 422
    assert await _count(api, fx.event_id) == 0


async def test_registrant_and_price_come_from_the_server(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=2500)
    user = await api.member(org)

    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)

    assert response.status_code == 201
    row = await registration_row(api, response.json()["id"])
    assert row["user_id"] == user.user_id
    assert row["price_minor_snapshot"] == 2500
    assert row["organization_id"] == org.id


# ---- membership --------------------------------------------------------------------------


@pytest.mark.parametrize("visibility", ["public", "members_only"])
async def test_membership_is_required_for_both_visibilities(api: Api, visibility: str) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org, visibility=visibility)

    outsider = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.non_member)
    pending = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.pending)
    suspended = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.suspended)
    stranger = await api.user()
    other_org = await api.org()
    foreign = await api_register(api, other_org, fx.event_id, fx.ticket_type_id, stranger)
    member = await api_register(api, p.org, fx.event_id, fx.ticket_type_id, p.member)

    for denied in (outsider, pending, suspended, foreign):
        assert denied.status_code == 404
        assert _code(denied) == "not_found"
    assert member.status_code == 201
    assert await _count(api, fx.event_id) == 1
