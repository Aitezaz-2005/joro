"""Property 14: List responses never expose secrets (spec 06, task 8.21).

Database-backed. Each example builds a fresh organization and event with random registrations
(confirmed with a ticket token, pending payment, cancelled) and some check-ins, then reads the
participant list and the attendance summary as the owner. Neither response may contain the keys
``email``, ``ticket_token_hash``, ``ticket_version``, ``ticket_token``, or any generated secret
value (plain token, token hash, email address).

**Validates: Requirements 15.4**
"""

from __future__ import annotations

from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import (
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
    token_hash,
)
from tests.db_support import requires_db
from tests.support_org import shared_api

pytestmark = requires_db

_FORBIDDEN_KEYS = {"email", "ticket_token_hash", "ticket_version", "ticket_token"}

_scenario = st.fixed_dictionaries(
    {
        "rows": st.lists(
            st.tuples(
                st.sampled_from(["confirmed", "pending_payment", "cancelled"]),
                st.booleans(),
            ),
            min_size=1,
            max_size=5,
        ),
        "limit": st.integers(min_value=1, max_value=6),
    }
)


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = set(value)
        for item in value.values():
            found |= _keys(item)
        return found
    if isinstance(value, list):
        found = set()
        for item in value:
            found |= _keys(item)
        return found
    return set()


@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(s=_scenario)
def test_lists_never_expose_secrets(s: dict[str, Any]) -> None:
    runner, api = shared_api()

    async def run() -> None:
        org = await api.org()
        fx = await make_event(api, org, status="published", capacity=10)
        secrets: list[str] = ["@example.test"]
        for status, checked in s["rows"]:
            price = 500 if status == "pending_payment" else 0
            reg_id, user, plain = await insert_registration(
                api, fx, None, status=status, price_minor=price
            )
            secrets.append(f"{user.user_id}@example.test")
            if plain:
                secrets += [plain, token_hash(plain)]
            if checked and status == "confirmed":
                await insert_check_in(api, fx, reg_id)

        for tail in ("registrations", "attendance"):
            response = await api.get(
                events_path(org, fx.event_id, tail) + f"?limit={s['limit']}", org.owner
            )
            assert response.status_code == 200, response.text
            if tail == "registrations":
                assert response.json()["items"], response.text
            assert not (_keys(response.json()) & _FORBIDDEN_KEYS), (tail, response.text)
            for secret in secrets:
                assert secret not in response.text, (tail, secret)

    runner.run(run())
