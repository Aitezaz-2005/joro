"""Concurrency for guest registration, guest cancel, and check-in of guest tickets (spec 09).

Requirement 2.3, 2.4. Every request runs on its own session through ``asyncio.gather``.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

import httpx

from tests.api.events_support import (
    Timeline,
    active_check_in_count,
    active_registration_count,
    api_scan,
    make_event,
)
from tests.api.guest_support import guest_body, register_guest, register_path
from tests.support_org import Api

# Two rounds of eight stay under the per-IP limit of 20 (every test request has one IP).
_ROUNDS = 2


def _outcomes(responses: list[httpx.Response]) -> Counter[str]:
    def one(r: httpx.Response) -> str:
        if r.is_success:
            return "ok"
        body: Any = r.json()
        return str(body["error"]["code"])

    return Counter(one(r) for r in responses)


async def test_guests_compete_for_last_places_without_overselling(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, capacity=3)
        responses = await asyncio.gather(*(register_guest(api, fx) for _ in range(8)))
        assert _outcomes(list(responses)) == Counter({"ok": 3, "event_full": 5})
        assert await active_registration_count(api, fx.event_id) == 3


async def test_simultaneous_registrations_with_one_email_create_one(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=10)
    body = guest_body()
    variants = [body["email"], body["email"].upper(), f"  {body['email']} "]
    responses = await asyncio.gather(
        *(
            api.post(register_path(org.slug, fx.event_id), None, {"name": "Same", "email": e})
            for e in variants + variants[:2]
        )
    )
    assert _outcomes(list(responses)) == Counter({"ok": 1, "already_registered": 4})
    assert await active_registration_count(api, fx.event_id) == 1


async def test_simultaneous_scans_of_one_guest_ticket_check_in_once(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    token = (await register_guest(api, fx)).json()["ticket_token"]
    responses = await asyncio.gather(
        *(api_scan(api, org, fx.event_id, token, org.owner) for _ in range(6))
    )
    assert _outcomes(list(responses)) == Counter({"ok": 1, "ticket_already_used": 5})
    assert await active_check_in_count(api, fx.event_id) == 1


async def test_cancel_and_register_race_never_oversells(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=1)
    first = (await register_guest(api, fx)).json()
    cancel = api.post(
        f"/public/registrations/{first['registration_id']}/cancel",
        None,
        {"token": first["ticket_token"]},
    )
    responses = await asyncio.gather(cancel, *(register_guest(api, fx) for _ in range(4)))
    assert responses[0].status_code == 204
    assert await active_registration_count(api, fx.event_id) <= 1
