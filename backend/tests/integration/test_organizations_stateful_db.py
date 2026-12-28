"""Stateful properties over a real database: owner invariant, pending cap, and audit counts.

Spec 04-organization-tenancy, tasks 7.18 and 7.19.
Properties 8, 9, and 10. Requirements: 1.7, 2.5 to 2.7, 3.9, 5.4, 5.6, 8.1 to 8.3, 12.1 to 12.3, 12.7, 12.8.

Each rule performs a real HTTP request and mirrors the expected outcome in a plain Python model.
After every step the invariants compare the database with the model.

Example counts are lower than 100 (15 machines of up to 20 steps, so about 300 requests per run)
because each step makes several real HTTP and database round trips. The recorded values are in
``settings(...)`` below.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from app.organizations.transitions import REASON_REQUIRED, apply_decision
from tests.db_support import add_membership, requires_db, unique_slug
from tests.support_org import Actor, shared_api

pytestmark = requires_db

PENDING_LIMIT = 3
ACTIONS = {
    "approve": "organization.approved",
    "reject": "organization.rejected",
    "suspend": "organization.suspended",
    "reinstate": "organization.reinstated",
}


@dataclass
class ModelOrg:
    id: UUID
    creator: int
    owner: int
    status: str = "pending"
    members: set[int] = field(default_factory=set)  # active members, including the owner
    audit: Counter[str] = field(default_factory=Counter)


class OrganizationMachine(RuleBasedStateMachine):
    """Applications, decisions, settings updates, member additions, and ownership transfers."""

    def __init__(self) -> None:
        super().__init__()
        self.runner, self.api = shared_api()
        self.users: list[Actor] = []
        self.admin: Actor | None = None
        self.orgs: list[ModelOrg] = []

    def run(self, coro: Any) -> Any:
        return self.runner.run(coro)

    @initialize()
    def create_users(self) -> None:
        self.users = [self.run(self.api.user()) for _ in range(3)]
        self.admin = self.run(self.api.user(admin=True))

    # ---- rules -------------------------------------------------------------------------------

    @rule(who=st.integers(min_value=0, max_value=2))
    def apply(self, who: int) -> None:
        pending = sum(1 for o in self.orgs if o.creator == who and o.status == "pending")
        response = self.run(self.api.apply(self.users[who], slug=unique_slug("sm")))
        if pending >= PENDING_LIMIT:
            assert response.status_code == 409, response.text
            assert response.json()["error"]["code"] == "pending_limit_reached"
            return
        assert response.status_code == 201, response.text
        org = ModelOrg(UUID(response.json()["id"]), who, who, members={who})
        org.audit["organization.registered"] += 1
        org.audit["organization.owner_assigned"] += 1
        self.orgs.append(org)

    @precondition(lambda self: bool(self.orgs))
    @rule(
        index=st.integers(min_value=0, max_value=50),
        decision=st.sampled_from(sorted(ACTIONS)),
    )
    def decide(self, index: int, decision: str) -> None:
        org = self.orgs[index % len(self.orgs)]
        assert self.admin is not None
        reason = "Reviewed by the platform" if decision in REASON_REQUIRED else None
        response = self.run(self.api.decide(self.admin, org.id, decision, reason))
        new_status = apply_decision(org.status, decision)  # type: ignore[arg-type]
        if new_status is None:
            assert response.status_code == 409, response.text
            assert response.json()["error"]["code"] == "invalid_transition"
            return
        assert response.status_code == 200, response.text
        org.status = new_status
        org.audit[ACTIONS[decision]] += 1

    @precondition(lambda self: bool(self.orgs))
    @rule(
        index=st.integers(min_value=0, max_value=50),
        who=st.integers(min_value=0, max_value=2),
    )
    def add_member(self, index: int, who: int) -> None:
        """Inserted by the test fixture (OI-8): no invitation route exists in this stage."""
        org = self.orgs[index % len(self.orgs)]
        if who in org.members:
            return
        self.run(add_membership(self.api.conn, org.id, self.users[who].user_id, "active"))
        org.members.add(who)

    @precondition(lambda self: bool(self.orgs))
    @rule(
        index=st.integers(min_value=0, max_value=50),
        who=st.integers(min_value=0, max_value=2),
    )
    def update_settings(self, index: int, who: int) -> None:
        org = self.orgs[index % len(self.orgs)]
        response = self.run(
            self.api.patch(f"/organizations/{org.id}", self.users[who], {"description": "Updated"})
        )
        if who not in org.members:
            assert response.status_code == 404, response.text
        elif org.status != "approved":
            assert (response.status_code, response.json()["error"]["code"]) == (
                403,
                "organization_not_operational",
            )
        elif org.owner != who:
            assert (response.status_code, response.json()["error"]["code"]) == (403, "forbidden")
        else:
            assert response.status_code == 200, response.text

    @precondition(lambda self: bool(self.orgs))
    @rule(
        index=st.integers(min_value=0, max_value=50),
        caller=st.integers(min_value=0, max_value=2),
        new_owner=st.integers(min_value=0, max_value=3),  # 3 is the administrator: never a member
    )
    def transfer(self, index: int, caller: int, new_owner: int) -> None:
        org = self.orgs[index % len(self.orgs)]
        target_actor = self.users[new_owner] if new_owner < 3 else self.admin
        assert target_actor is not None
        response = self.run(
            self.api.post(
                f"/organizations/{org.id}/ownership-transfer",
                self.users[caller],
                {"new_owner_user_id": str(target_actor.user_id)},
            )
        )
        if caller not in org.members:
            assert response.status_code == 404, response.text
        elif org.status != "approved":
            assert (response.status_code, response.json()["error"]["code"]) == (
                403,
                "organization_not_operational",
            )
        elif org.owner != caller:
            assert (response.status_code, response.json()["error"]["code"]) == (403, "forbidden")
        elif new_owner == caller:
            assert (response.status_code, response.json()["error"]["code"]) == (
                409,
                "invalid_transfer_target",
            )
        elif new_owner not in org.members:
            assert response.status_code == 404, response.text
        else:
            assert response.status_code == 200, response.text
            org.owner = new_owner
            org.audit["organization.ownership_transferred"] += 1

    # ---- invariants (checked after every step) -----------------------------------------------

    @invariant()
    def exactly_one_active_owner_per_organization(self) -> None:
        """Property 8."""
        if not self.orgs:
            return
        rows = self.run(
            self.api.conn.fetch(
                "SELECT organization_id, user_id, status FROM public.organization_memberships"
                " WHERE organization_id = ANY($1) AND is_owner",
                [o.id for o in self.orgs],
            )
        )
        owners: dict[UUID, list[Any]] = {}
        for row in rows:
            owners.setdefault(row["organization_id"], []).append(row)
        for org in self.orgs:
            found = owners.get(org.id, [])
            assert len(found) == 1, (org, found)
            assert found[0]["status"] == "active"
            assert found[0]["user_id"] == self.users[org.owner].user_id

    @invariant()
    def pending_applications_per_creator_never_exceed_three(self) -> None:
        """Property 9."""
        if not self.users:
            return
        rows = self.run(
            self.api.conn.fetch(
                "SELECT created_by, count(*) AS n FROM public.organizations"
                " WHERE status = 'pending' AND created_by = ANY($1) GROUP BY created_by",
                [u.user_id for u in self.users],
            )
        )
        for row in rows:
            assert row["n"] <= PENDING_LIMIT
        expected = Counter(o.creator for o in self.orgs if o.status == "pending")
        index_of = {u.user_id: i for i, u in enumerate(self.users)}
        actual = {index_of[r["created_by"]]: r["n"] for r in rows}
        assert actual == dict(expected)

    @invariant()
    def audit_rows_match_committed_changes(self) -> None:
        """Property 10: rejected requests (401, 403, 404, 409, 422) add no row."""
        if not self.orgs:
            return
        rows = self.run(
            self.api.conn.fetch(
                "SELECT organization_id, action, count(*) AS n FROM public.audit_logs"
                " WHERE organization_id = ANY($1) GROUP BY organization_id, action",
                [o.id for o in self.orgs],
            )
        )
        actual: dict[UUID, Counter[str]] = {}
        for row in rows:
            actual.setdefault(row["organization_id"], Counter())[row["action"]] = row["n"]
        for org in self.orgs:
            assert actual.get(org.id, Counter()) == +org.audit, (
                org.id,
                actual.get(org.id),
                org.audit,
            )

    @invariant()
    def audit_rows_carry_the_verified_actor(self) -> None:
        if not self.orgs:
            return
        rows = self.run(
            self.api.conn.fetch(
                "SELECT a.action, a.actor_user_id, a.actor_type FROM public.audit_logs a"
                " WHERE a.organization_id = ANY($1)",
                [o.id for o in self.orgs],
            )
        )
        allowed_users = {u.user_id for u in self.users}
        assert self.admin is not None
        for row in rows:
            if row["action"] in {v for k, v in ACTIONS.items()}:
                assert (row["actor_user_id"], row["actor_type"]) == (
                    self.admin.user_id,
                    "platform_admin",
                )
            else:
                assert row["actor_user_id"] in allowed_users
                assert row["actor_type"] == "user"


# 15 examples x up to 20 steps. See the module docstring for why this is below 100.
OrganizationMachine.TestCase.settings = settings(
    max_examples=15,
    stateful_step_count=20,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

TestOrganizationStateMachine = OrganizationMachine.TestCase
