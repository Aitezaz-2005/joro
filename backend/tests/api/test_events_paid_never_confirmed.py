"""Paid-never-confirmed tests (spec 06, task 8.6).

A paid registration stays ``pending_payment`` with no ticket token. Nothing in this stage can
confirm it, and the database refuses a direct update. Pending registrations hold capacity.
Every test uses a fresh organization and fresh users.
"""

from __future__ import annotations

from typing import Any

import asyncpg  # type: ignore[import-untyped]
import httpx
import pytest

from tests.api.events_support import (
    api_register,
    events_path,
    make_event,
    registration_row,
)
from tests.support_org import Api


def _code(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])


async def _paid_registration(api: Api) -> tuple[Any, Any, Any, Any]:
    org = await api.org()
    fx = await make_event(api, org, price_minor=5000)
    user = await api.member(org)
    response = await api_register(api, org, fx.event_id, fx.ticket_type_id, user)
    assert response.status_code == 201
    return org, fx, user, response.json()


async def test_paid_registration_is_pending_without_token_or_hash(api: Api) -> None:
    _org, _fx, _user, body = await _paid_registration(api)

    assert body["status"] == "pending_payment"
    assert body["price_minor_snapshot"] == 5000
    assert body.get("ticket_token") is None
    assert body["ticket_version"] in (None, 0)
    row = await registration_row(api, body["id"])
    assert row["status"] == "pending_payment"
    assert row["ticket_token_hash"] is None
    assert row["ticket_version"] == 0
    assert row["ticket_issued_at"] is None


async def test_ticket_issue_for_pending_payment_is_not_confirmed(api: Api) -> None:
    org, _fx, user, body = await _paid_registration(api)

    response = await api.post(f"/organizations/{org.id}/registrations/{body['id']}/ticket", user)

    assert response.status_code == 409
    assert _code(response) == "registration_not_confirmed"
    row = await registration_row(api, body["id"])
    assert row["ticket_token_hash"] is None
    assert row["ticket_version"] == 0


async def test_manual_check_in_for_pending_payment_is_not_confirmed(api: Api) -> None:
    org, fx, _user, body = await _paid_registration(api)

    response = await api.post(
        events_path(org, fx.event_id, "check-ins", "manual"),
        org.owner,
        {"registration_id": body["id"]},
    )

    assert response.status_code == 409
    assert _code(response) == "registration_not_confirmed"
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_checkins WHERE event_id = $1", fx.event_id
    )
    assert count == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "confirmed"},
        {"confirmed": True},
        {"payment_status": "paid"},
        {"payment_verified": True},
    ],
)
async def test_no_body_field_or_header_confirms_a_paid_registration(
    api: Api, extra: dict[str, Any]
) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=5000)
    user = await api.member(org)
    headers = {
        "X-Payment-Status": "paid",
        "X-Registration-Status": "confirmed",
        "X-Confirmed": "true",
    }

    forged_body = await api.post(
        events_path(org, fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(fx.ticket_type_id), **extra},
    )
    forged_header = await api.post(
        events_path(org, fx.event_id, "registrations"),
        user,
        {"ticket_type_id": str(fx.ticket_type_id)},
        headers=headers,
    )

    assert forged_body.status_code == 422
    assert forged_header.status_code == 201
    assert forged_header.json()["status"] == "pending_payment"
    assert forged_header.json().get("ticket_token") is None
    row = await registration_row(api, forged_header.json()["id"])
    assert row["ticket_token_hash"] is None


async def test_no_route_can_set_confirmed(api: Api) -> None:
    org, _fx, user, body = await _paid_registration(api)
    reg_path = f"/organizations/{org.id}/registrations/{body['id']}"

    attempts = [
        await api.patch(reg_path, org.owner, {"status": "confirmed"}),
        await api.post(f"{reg_path}/confirm", org.owner, {}),
        await api.post(f"{reg_path}/payment", user, {"status": "paid"}),
        await api.post(f"{reg_path}/verify", org.owner, {}),
    ]

    for attempt in attempts:
        assert attempt.status_code in (404, 405)
    row = await registration_row(api, body["id"])
    assert row["status"] == "pending_payment"
    assert row["ticket_token_hash"] is None


async def test_direct_update_to_confirmed_is_refused_by_the_database(api: Api) -> None:
    _org, _fx, _user, body = await _paid_registration(api)

    with pytest.raises(asyncpg.PostgresError) as info:
        await api.conn.execute(
            "UPDATE public.event_registrations SET status = 'confirmed' WHERE id = $1",
            body["id"],
        )

    assert info.value.sqlstate == "23514"
    assert "paid_registration_not_confirmable" in info.value.message
    row = await registration_row(api, body["id"])
    assert row["status"] == "pending_payment"


async def test_pending_registrations_count_against_capacity(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=5000, capacity=1)
    first = await api.member(org)
    second = await api.member(org)

    one = await api_register(api, org, fx.event_id, fx.ticket_type_id, first)
    two = await api_register(api, org, fx.event_id, fx.ticket_type_id, second)

    assert one.status_code == 201
    assert one.json()["status"] == "pending_payment"
    assert two.status_code == 409
    assert _code(two) == "event_full"
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_registrations WHERE event_id = $1", fx.event_id
    )
    assert count == 1
