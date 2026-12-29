"""Property 13: pagination returns every registration once, in order (spec 06, task 8.20).

**Validates: Requirements 15.1**
Each example opens its own API harness and builds a fresh organization and fresh users.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import events_path, insert_registration, make_event
from tests.db_support import DB_URL
from tests.support_org import open_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")

# The API caps a page at schemas.MAX_PAGE_LIMIT (50), so limits above that are rejected with 422.
_MAX_PAGES = 100


async def _follow(count: int, limit: int) -> None:
    async with open_api() as api:
        org = await api.org()
        fx = await make_event(api, org, capacity=max(count, 1))
        for _ in range(count):
            await insert_registration(api, fx)
        expected = [
            str(r["id"])
            for r in await api.conn.fetch(
                "SELECT id FROM public.event_registrations WHERE event_id = $1"
                " ORDER BY created_at, id",
                fx.event_id,
            )
        ]
        assert len(expected) == count

        seen: list[str] = []
        keys: list[tuple[str, str]] = []
        cursor: str | None = None
        for _ in range(_MAX_PAGES):
            params: dict[str, Any] = {"limit": str(limit)}
            if cursor:
                params["cursor"] = cursor
            response = await api.get(
                events_path(org, fx.event_id, "registrations"), org.owner, params=params
            )
            assert response.status_code == 200, response.text
            body = response.json()
            items = body["items"]
            assert len(items) <= limit
            seen.extend(i["registration_id"] for i in items)
            keys.extend((i["registered_at"], i["registration_id"]) for i in items)
            cursor = body["next_cursor"]
            if cursor is None:
                break
            assert items, "a page with a next cursor must not be empty"
        else:
            pytest.fail("pagination did not terminate")

        assert len(seen) == len(set(seen))
        assert seen == expected


@settings(max_examples=10, deadline=None, suppress_health_check=list(HealthCheck))
@given(count=st.integers(0, 14), limit=st.integers(1, 50))
def test_pagination_returns_every_row_once_in_order(count: int, limit: int) -> None:
    asyncio.run(_follow(count, limit))


@settings(max_examples=6, deadline=None, suppress_health_check=list(HealthCheck))
@given(count=st.integers(1, 14), data=st.data())
def test_pagination_small_limits_span_many_pages(count: int, data: st.DataObject) -> None:
    asyncio.run(_follow(count, data.draw(st.integers(1, 3))))
