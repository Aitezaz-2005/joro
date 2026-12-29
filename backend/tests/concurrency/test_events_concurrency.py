"""Concurrency tests for events, registrations, and check-in (spec 06, task 8.10).

Validates: Requirements 5.10, 9.1, 9.3, 9.7, 12.7, 25.4.
Each request runs on its own database session through ``asyncio.gather``. Every test builds a
fresh organization and fresh users, so sibling tests can share the database.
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
    api_register,
    api_scan,
    events_path,
    insert_registration,
    make_event,
)
from tests.support_org import Api

_ROUNDS = 3


def _code(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])


def _outcomes(responses: list[httpx.Response]) -> Counter[str]:
    """Count ``ok`` for 2xx responses and the error code otherwise."""
    return Counter("ok" if r.is_success else _code(r) for r in responses)


async def test_users_compete_for_last_places_without_overselling(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, capacity=3)
        users = [await api.member(org) for _ in range(8)]

        responses = await asyncio.gather(
            *(api_register(api, org, fx.event_id, fx.ticket_type_id, u) for u in users)
        )

        assert _outcomes(list(responses)) == Counter({"ok": 3, "event_full": 5})
        assert await active_registration_count(api, fx.event_id) == 3


async def test_last_place_goes_to_exactly_one_of_many(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=4)
    for _ in range(3):
        await insert_registration(api, fx)
    users = [await api.member(org) for _ in range(6)]

    responses = await asyncio.gather(
        *(api_register(api, org, fx.event_id, fx.ticket_type_id, u) for u in users)
    )

    assert _outcomes(list(responses)) == Counter({"ok": 1, "event_full": 5})
    assert await active_registration_count(api, fx.event_id) == 4


async def test_simultaneous_registrations_by_one_user_create_one(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=10)
    user = await api.member(org)

    responses = await asyncio.gather(
        *(api_register(api, org, fx.event_id, fx.ticket_type_id, user) for _ in range(6))
    )

    assert _outcomes(list(responses)) == Counter({"ok": 1, "already_registered": 5})
    assert await active_registration_count(api, fx.event_id) == 1


async def test_two_simultaneous_scans_of_one_token_check_in_once(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, timeline=Timeline.running())
        _, _, token = await insert_registration(api, fx)
        assert token is not None

        responses = await asyncio.gather(
            *(api_scan(api, org, fx.event_id, token, org.owner) for _ in range(2))
        )

        assert _outcomes(list(responses)) == Counter({"ok": 1, "ticket_already_used": 1})
        assert await active_check_in_count(api, fx.event_id) == 1


async def test_two_simultaneous_publishes_succeed_once(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, status="draft")
        path = events_path(org, fx.event_id, "publish")

        responses = await asyncio.gather(*(api.post(path, org.owner) for _ in range(2)))

        assert _outcomes(list(responses)) == Counter({"ok": 1, "invalid_event_transition": 1})
        status = await api.conn.fetchval(
            "SELECT status FROM public.events WHERE id = $1", fx.event_id
        )
        assert status == "published"
        assert await api.audit_count(org.id, "event.published") == 1


async def test_cancel_racing_register_on_a_full_event_never_oversells(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, capacity=1)
        holder = await api.member(org)
        reg_id, _, _ = await insert_registration(api, fx, holder)
        newcomer = await api.member(org)
        cancel_path = f"/organizations/{org.id}/registrations/{reg_id}/cancel"

        cancel, register = await asyncio.gather(
            api.post(cancel_path, holder),
            api_register(api, org, fx.event_id, fx.ticket_type_id, newcomer),
        )

        assert cancel.status_code == 200, cancel.text
        assert register.status_code in (201, 409), register.text
        if register.status_code == 409:
            assert _code(register) == "event_full"
        # The holder's place is gone. The newcomer holds one place only if they won it.
        assert await active_registration_count(api, fx.event_id) == (
            1 if register.status_code == 201 else 0
        )


async def test_capacity_edit_racing_register_never_oversells(api: Api) -> None:
    for _ in range(_ROUNDS):
        org = await api.org()
        fx = await make_event(api, org, capacity=3)
        await insert_registration(api, fx)
        users = [await api.member(org) for _ in range(3)]
        patch_path = events_path(org, fx.event_id, "ticket-types", str(fx.ticket_type_id))

        results = await asyncio.gather(
            api.patch(patch_path, org.owner, {"capacity": 2}),
            *(api_register(api, org, fx.event_id, fx.ticket_type_id, u) for u in users),
        )

        edit, registers = results[0], list(results[1:])
        assert edit.status_code in (200, 409), edit.text
        if edit.status_code == 409:
            assert _code(edit) == "ticket_type_locked"
        capacity = await api.conn.fetchval(
            "SELECT capacity FROM public.event_ticket_types WHERE id = $1", fx.ticket_type_id
        )
        assert capacity == (2 if edit.status_code == 200 else 3)
        assert await active_registration_count(api, fx.event_id) <= capacity
        for r in registers:
            assert r.status_code == 201 or _code(r) == "event_full", r.text
