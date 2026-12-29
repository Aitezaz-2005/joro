"""Property 8: register and cancel keep the capacity invariant (spec 06, task 8.17).

**Validates: Requirements 9.5, 10.1, 10.3, 10.4, 10.9**
A stateful model of one ticket type. Each machine run builds a fresh organization, event, and users.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from tests.api.events_support import (
    active_registration_count,
    api_register,
    make_event,
)
from tests.db_support import DB_URL
from tests.support_org import shared_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")

USERS = 4


class CapacityMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.runner, self.api = shared_api()
        self.capacity = 0
        self.actors: list[Any] = []
        # model: user index -> active registration id; ids of cancelled registrations by user
        self.active: dict[int, str] = {}
        self.cancelled: list[tuple[int, str]] = []

    @initialize(capacity=st.integers(1, 3))
    def setup(self, capacity: int) -> None:
        self.capacity = capacity
        self.runner.run(self._setup())

    async def _setup(self) -> None:
        self.org = await self.api.org()
        self.fx = await make_event(self.api, self.org, capacity=self.capacity)
        self.actors = [await self.api.member(self.org) for _ in range(USERS)]

    @rule(user=st.integers(0, USERS - 1))
    def register(self, user: int) -> None:
        resp = self.runner.run(
            api_register(
                self.api, self.org, self.fx.event_id, self.fx.ticket_type_id, self.actors[user]
            )
        )
        if user in self.active:
            assert resp.status_code == 409, resp.text
            assert resp.json()["error"]["code"] == "already_registered"
        elif len(self.active) >= self.capacity:
            assert resp.status_code == 409, resp.text
            assert resp.json()["error"]["code"] == "event_full"
        else:
            assert resp.status_code in (200, 201), resp.text
            self.active[user] = str(resp.json()["id"])

    @rule(user=st.integers(0, USERS - 1))
    def cancel(self, user: int) -> None:
        if user not in self.active:
            return
        rid = self.active.pop(user)
        resp = self.runner.run(self._cancel(user, rid))
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cancelled"
        self.cancelled.append((user, rid))

    @rule(data=st.data())
    def cancel_again(self, data: st.DataObject) -> None:
        if not self.cancelled:
            return
        user, rid = data.draw(st.sampled_from(self.cancelled))
        resp = self.runner.run(self._cancel(user, rid))
        assert resp.status_code == 409, resp.text
        assert resp.json()["error"]["code"] == "invalid_registration_transition"

    async def _cancel(self, user: int, rid: str) -> Any:
        return await self.api.post(
            f"/organizations/{self.org.id}/registrations/{rid}/cancel", self.actors[user], {}
        )

    @invariant()
    def counts_match_model(self) -> None:
        if not self.actors:
            return
        count = self.runner.run(active_registration_count(self.api, self.fx.event_id))
        assert 0 <= count <= self.capacity
        assert count == len(self.active)
        per_user = self.runner.run(
            self.api.conn.fetch(
                "SELECT user_id, count(*) AS n FROM public.event_registrations"
                " WHERE event_id = $1 AND status IN ('pending_payment','confirmed')"
                " GROUP BY user_id",
                self.fx.event_id,
            )
        )
        assert all(r["n"] == 1 for r in per_user)


CapacityMachine.TestCase.settings = settings(
    max_examples=15,
    stateful_step_count=12,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)

TestCapacityInvariant = CapacityMachine.TestCase
