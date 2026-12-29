"""Property 6: Registration gating matches the decision oracle (spec 06, task 8.15).

Database-backed. Each example builds a fresh organization, event, ticket type, and users, runs
the registration route, and compares the outcome with ``decide_registration``. Windows are placed
a day or more from the real database time, so the oracle can use ``datetime.now``.

**Validates: Requirements 9.2, 9.6, 9.8, 9.9, 9.10, 9.11**
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.events.rules import decide_registration
from tests.api.events_support import (
    Timeline,
    api_register,
    insert_registration,
    insert_ticket_type,
    make_event,
)
from tests.db_support import requires_db
from tests.support_org import shared_api

pytestmark = requires_db

_DAY = timedelta(days=1)
# (opens, closes) offsets from now for each window state.
_WINDOWS = {
    "before": (_DAY, 2 * _DAY),
    "open": (-_DAY, _DAY),
    "after": (-2 * _DAY, -_DAY),
}

_scenario = st.fixed_dictionaries(
    {
        "caller": st.sampled_from(["non_member", "pending", "member", "manager"]),
        "status": st.sampled_from(["draft", "published", "cancelled", "completed", "archived"]),
        "reg_window": st.sampled_from(sorted(_WINDOWS)),
        "sales_window": st.sampled_from(sorted(_WINDOWS)),
        "ticket_active": st.booleans(),
        "existing": st.sampled_from(["none", "cancelled", "same", "other"]),
        "others": st.integers(min_value=0, max_value=3),
        "capacity": st.integers(min_value=1, max_value=4),
        "paid": st.booleans(),
    }
)


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(s=_scenario)
def test_registration_gating_matches_oracle(s: dict[str, Any]) -> None:
    runner, api = shared_api()

    async def run() -> None:
        now = datetime.now(UTC)
        ro, rc = _WINDOWS[s["reg_window"]]
        so, sc = _WINDOWS[s["sales_window"]]
        opens, closes = now + ro, now + rc
        sales_open, sales_close = now + so, now + sc
        starts = max(closes, sales_close) + timedelta(hours=1)
        timeline = Timeline(
            starts_at=starts,
            ends_at=starts + timedelta(hours=3),
            registration_opens_at=opens,
            registration_closes_at=closes,
            sales_open_at=sales_open,
            sales_close_at=sales_close,
        )
        price = 500 if s["paid"] else 0
        org = await api.org()
        fx = await make_event(
            api,
            org,
            status=s["status"],
            timeline=timeline,
            price_minor=price,
            capacity=s["capacity"],
        )
        if not s["ticket_active"]:
            await api.conn.execute(
                "UPDATE public.event_ticket_types SET is_active = false WHERE id = $1",
                fx.ticket_type_id,
            )

        if s["caller"] == "non_member":
            caller = await api.persona("non_member", org)
        elif s["caller"] == "pending":
            caller = await api.persona("pending", org)
        elif s["caller"] == "manager":
            caller = await api.persona("event_manager", org)
        else:
            caller = await api.persona("member", org)
        assert caller is not None

        status = "pending_payment" if s["paid"] else "confirmed"
        active_count = 0
        has_active = False
        if s["existing"] in ("same", "other"):
            tt = fx.ticket_type_id
            if s["existing"] == "other":
                tt = await insert_ticket_type(
                    api, org, fx.event_id, timeline=timeline, price_minor=price, capacity=10
                )
            await insert_registration(
                api, fx, caller, status=status, ticket_type_id=tt, price_minor=price
            )
            has_active = True
            if s["existing"] == "same":
                active_count += 1
        elif s["existing"] == "cancelled":
            await insert_registration(api, fx, caller, status="cancelled", price_minor=price)
        # The database refuses rows beyond capacity, so fill only up to it.
        for _ in range(max(0, min(s["others"], s["capacity"] - active_count))):
            await insert_registration(api, fx, None, status=status, price_minor=price)
            active_count += 1

        is_member = s["caller"] != "non_member" and s["caller"] != "pending"
        expected = decide_registration(
            is_member=is_member,
            can_manage=s["caller"] == "manager",
            event_status=s["status"],
            now=datetime.now(UTC),
            opens=opens,
            closes=closes,
            ticket_active=s["ticket_active"],
            sales_open=sales_open,
            sales_close=sales_close,
            has_active_registration=has_active,
            active_count=active_count,
            capacity=s["capacity"],
        )

        before = int(
            await api.conn.fetchval(
                "SELECT count(*) FROM public.event_registrations WHERE event_id = $1",
                fx.event_id,
            )
        )
        response = await api_register(api, org, fx.event_id, fx.ticket_type_id, caller)
        after = int(
            await api.conn.fetchval(
                "SELECT count(*) FROM public.event_registrations WHERE event_id = $1",
                fx.event_id,
            )
        )

        if expected == "ok":
            assert response.status_code == 201, response.text
            assert response.json()["status"] == status
            assert after == before + 1
        else:
            body: Any = response.json()
            assert response.status_code in (404, 409), response.text
            assert body["error"]["code"] == expected, (expected, body)
            assert after == before

    runner.run(run())
