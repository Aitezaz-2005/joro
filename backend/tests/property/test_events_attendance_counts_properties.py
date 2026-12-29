"""Property 12: attendance counts are consistent (spec 06, task 8.19).

**Validates: Requirements 15.2, 15.3, 15.7**
Each example builds a fresh organization and event, inserts registrations with mixed statuses
and check-in histories (including reversed and re-checked ones), then compares the attendance
endpoint with the ``summarize_attendance`` oracle.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.events.rules import AttendanceRow, summarize_attendance
from tests.api.events_support import events_path, insert_check_in, insert_registration, make_event
from tests.db_support import DB_URL
from tests.support_org import Api, open_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")

# (status, reversed check-ins before the end state, active check-in at the end)
_Spec = tuple[str, int, bool]

_specs = st.one_of(
    st.tuples(st.just("confirmed"), st.integers(0, 2), st.booleans()),
    # A check-in that was reversed and then the registration cancelled.
    st.tuples(st.just("cancelled"), st.integers(0, 1), st.just(False)),
    st.tuples(st.sampled_from(["pending_payment", "rejected"]), st.just(0), st.just(False)),
)


async def _reverse(api: Api, check_in_id: Any, by: Any) -> None:
    await api.conn.execute(
        "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2,"
        " reversal_reason = 'Scanned by mistake' WHERE id = $1",
        check_in_id,
        by,
    )


async def _build(api: Api, specs: list[_Spec]) -> tuple[Any, Any, list[AttendanceRow]]:
    org = await api.org()
    fx = await make_event(api, org, capacity=50)
    rows: list[AttendanceRow] = []
    for status, reversed_n, active in specs:
        if status in ("confirmed", "cancelled"):
            reg_id, _, _ = await insert_registration(api, fx, status="confirmed")
            for _ in range(reversed_n):
                cid = await insert_check_in(api, fx, reg_id)
                await _reverse(api, cid, org.owner.user_id)
            if active:
                await insert_check_in(api, fx, reg_id)
            if status == "cancelled":
                async with api.conn.transaction():
                    await api.conn.execute("SELECT set_config('app.ticket_write', 'on', true)")
                    await api.conn.execute(
                        "UPDATE public.event_registrations SET status = 'cancelled',"
                        " ticket_token_hash = NULL, cancelled_at = now(),"
                        " cancelled_by = user_id WHERE id = $1",
                        reg_id,
                    )
        else:
            await insert_registration(api, fx, status=status)
        rows.append(AttendanceRow(registration_status=status, checked_in=active))
    return org, fx, rows


async def _check(specs: list[_Spec]) -> None:
    async with open_api() as api:
        org, fx, rows = await _build(api, specs)
        response = await api.get(events_path(org, fx.event_id, "attendance"), org.owner)
        assert response.status_code == 200, response.text
        body = response.json()
        oracle = summarize_attendance(rows)
        assert body["confirmed_count"] == oracle.confirmed_count
        assert body["checked_in_count"] == oracle.checked_in_count
        assert body["not_checked_in_count"] == oracle.not_checked_in_count
        assert body["checked_in_count"] + body["not_checked_in_count"] == body["confirmed_count"]


@settings(max_examples=12, deadline=None, suppress_health_check=list(HealthCheck))
@given(specs=st.lists(_specs, min_size=0, max_size=8))
def test_attendance_counts_match_oracle(specs: list[_Spec]) -> None:
    asyncio.run(_check(specs))
