"""Property 7: no overselling under concurrent registration (spec 06, task 8.16).

**Validates: Requirements 9.1, 9.3, 9.7**
Each example opens its own API harness and builds a fresh organization and fresh users.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import (
    active_registration_count,
    api_register,
    make_event,
)
from tests.db_support import DB_URL
from tests.support_org import open_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")


def _outcomes(responses: list[httpx.Response]) -> Counter[str]:
    result: Counter[str] = Counter()
    for r in responses:
        body: Any = None if r.is_success else r.json()
        result["ok" if r.is_success else str(body["error"]["code"])] += 1
    return result


async def _distinct_users(capacity: int, users: int) -> None:
    async with open_api() as api:
        org = await api.org()
        fx = await make_event(api, org, capacity=capacity)
        actors = [await api.member(org) for _ in range(users)]
        responses = await asyncio.gather(
            *(api_register(api, org, fx.event_id, fx.ticket_type_id, a) for a in actors)
        )
        winners = min(users, capacity)
        expected = Counter({"ok": winners})
        if users > winners:
            expected["event_full"] = users - winners
        assert _outcomes(list(responses)) == expected
        count = await active_registration_count(api, fx.event_id)
        assert count == winners
        assert count <= capacity


async def _one_user(requests: int) -> None:
    async with open_api() as api:
        org = await api.org()
        fx = await make_event(api, org, capacity=10)
        actor = await api.member(org)
        responses = await asyncio.gather(
            *(
                api_register(api, org, fx.event_id, fx.ticket_type_id, actor)
                for _ in range(requests)
            )
        )
        expected = Counter({"ok": 1})
        if requests > 1:
            expected["already_registered"] = requests - 1
        assert _outcomes(list(responses)) == expected
        assert await active_registration_count(api, fx.event_id) == 1


_SETTINGS = settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)


@_SETTINGS
@given(capacity=st.integers(1, 8), users=st.integers(1, 12))
def test_distinct_users_never_oversell(capacity: int, users: int) -> None:
    asyncio.run(_distinct_users(capacity, users))


@_SETTINGS
@given(requests=st.integers(1, 8))
def test_one_user_simultaneous_requests_create_one(requests: int) -> None:
    asyncio.run(_one_user(requests))
