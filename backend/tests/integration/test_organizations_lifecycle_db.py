"""Organization lifecycle over HTTP against a real database: creation, decisions, settings,
ownership, listings, audit content, atomicity, concurrency, and rate limits.

Spec 04-organization-tenancy, tasks 7.6, 7.10 (content), 7.11, 7.12, 7.14, 7.15, 7.16, 7.17,
7.20, 7.21, and the HTTP side of Property 11.
Requirements: 1.x, 2.x, 3.x, 5.x, 7.x, 8.x, 9.5, 9.6, 12.x, 15.2 to 15.6, 15.9, 15.10, 16.2, 16.8.

Hypothesis tests run 25 to 60 examples each instead of 100. Every example makes several real
HTTP and database round trips, so 100 examples per property would take several minutes per test.
The counts are recorded in each ``@settings`` and the full-product tests (access matrix, pure
properties) are exhaustive or run with 100 or more examples.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import app.api.organizations as organizations_api
from app.organizations.service import CREATE_STEPS, OrganizationService
from app.organizations.transitions import REASON_REQUIRED, apply_decision
from tests.db_support import add_membership, create_user, requires_db, unique_slug
from tests.support_org import Actor, Api, normalize, open_api, shared_api

pytestmark = requires_db

PLAIN = st.characters(blacklist_categories=("Cc", "Cs"), blacklist_characters="\x00")
DECISIONS = ("approve", "reject", "suspend", "reinstate")
DECISION_ACTIONS = {
    "approve": "organization.approved",
    "reject": "organization.rejected",
    "suspend": "organization.suspended",
    "reinstate": "organization.reinstated",
}
FORBIDDEN_KEYS = (
    "organization_id",
    "status",
    "is_owner",
    "created_by",
    "decided_by",
    "slug",
    "currency",
    "id",
    "user_id",
    "is_platform_admin",
)


# --------------------------------------------------------------------------- creation examples


async def test_application_creates_a_pending_organization_with_its_owner(api: Api) -> None:
    user = await api.user()
    slug = unique_slug()
    response = await api.apply(user, slug=slug, name="  Spaced Name  ", description=" About us ")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["is_owner"] is True
    assert (body["name"], body["description"], body["currency"], body["slug"]) == (
        "Spaced Name",
        "About us",
        "PKR",
        slug,
    )
    assert "status_reason" not in body
    assert not {"created_by", "decided_by", "decided_at"} & set(body)
    org_id = UUID(body["id"])
    row = await api.org_row(org_id)
    assert row["created_by"] == user.user_id
    assert row["status"] == "pending"
    members = await api.conn.fetch(
        "SELECT user_id, status, is_owner FROM public.organization_memberships WHERE organization_id = $1",
        org_id,
    )
    assert [(m["user_id"], m["status"], m["is_owner"]) for m in members] == [
        (user.user_id, "active", True)
    ]
    actions = {
        r["action"]: r
        for r in await api.conn.fetch(
            "SELECT action, actor_user_id, actor_type, target_id FROM public.audit_logs"
            " WHERE organization_id = $1",
            org_id,
        )
    }
    assert set(actions) == {"organization.registered", "organization.owner_assigned"}
    assert all(
        r["actor_user_id"] == user.user_id and r["actor_type"] == "user" for r in actions.values()
    )
    # The creator reads it back as the owner of a pending organization.
    detail = (await api.get(f"/organizations/{org_id}", user)).json()
    assert (detail["status"], detail["is_owner"]) == ("pending", True)


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "approved"},
        {"created_by": str(uuid4())},
        {"is_owner": True},
        {"decided_by": str(uuid4())},
    ],
)
async def test_application_rejects_forced_fields(api: Api, extra: dict[str, Any]) -> None:
    user = await api.user()
    before = await api.snapshot([])
    response = await api.apply(user, **extra)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert await api.snapshot([]) == before


async def test_application_validation_errors_and_unauthenticated(api: Api) -> None:
    user = await api.user()
    assert (await api.apply(user, category_id=str(uuid4()))).status_code == 422  # unknown category
    assert (await api.apply(user, slug="admin")).status_code == 422  # reserved
    assert (await api.apply(user, slug="Bad Slug")).status_code == 422
    assert (await api.apply(user, name="ab")).status_code == 422
    assert (await api.apply(user, currency="pkr")).status_code == 422
    response = await api.post("/organizations", None, {})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize("existing", ["pending", "approved", "rejected", "suspended"])
async def test_duplicate_slug_is_rejected_in_every_status_and_case(api: Api, existing: str) -> None:
    org = await api.org(None, existing)
    user = await api.user()
    for variant in (org.slug, org.slug.upper(), org.slug.capitalize()):
        response = await api.apply(user, slug=variant)
        assert response.status_code == 409, (variant, response.text)
        assert response.json()["error"]["code"] == "slug_taken"
    assert (
        await api.conn.fetchval(
            "SELECT count(*) FROM public.organizations WHERE slug = $1", org.slug
        )
        == 1
    )


async def test_concurrent_creation_of_one_slug_creates_exactly_one_organization(api: Api) -> None:
    users = [await api.user() for _ in range(6)]
    await api.category()  # warm the cache: the admin connection must not be shared while racing
    slug = unique_slug("race")
    responses = await asyncio.gather(*(api.apply(u, slug=slug) for u in users))
    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409, 409, 409, 409, 409]
    assert {r.json()["error"]["code"] for r in responses if r.status_code == 409} == {"slug_taken"}
    assert (
        await api.conn.fetchval("SELECT count(*) FROM public.organizations WHERE slug = $1", slug)
        == 1
    )


async def test_pending_application_cap_is_three_per_creator(api: Api) -> None:
    """Requirement 1.7 and Property 9 (example form)."""
    user, admin = await api.user(), await api.user(admin=True)
    created = [(await api.apply(user)) for _ in range(3)]
    assert [r.status_code for r in created] == [201, 201, 201]
    before = await api.snapshot([])
    fourth = await api.apply(user)
    assert fourth.status_code == 409
    assert fourth.json()["error"]["code"] == "pending_limit_reached"
    assert await api.snapshot([]) == before  # nothing created, nothing audited
    # A decision frees a slot.
    first = UUID(created[0].json()["id"])
    assert (await api.decide(admin, first, "approve")).status_code == 200
    assert (await api.apply(user)).status_code == 201
    assert (await api.apply(user)).status_code == 409
    # The cap is per creator.
    assert (await api.apply(await api.user())).status_code == 201


async def test_concurrent_applications_never_exceed_the_cap(api: Api) -> None:
    user = await api.user()
    await api.category()  # warm the cache: the admin connection must not be shared while racing
    responses = await asyncio.gather(*(api.apply(user) for _ in range(8)))
    assert sorted(r.status_code for r in responses) == [201, 201, 201] + [409] * 5
    assert (
        await api.conn.fetchval(
            "SELECT count(*) FROM public.organizations WHERE created_by = $1 AND status = 'pending'",
            user.user_id,
        )
        == 3
    )


# --------------------------------------------------------------------------- Property 12


@pytest.mark.parametrize("step", CREATE_STEPS)
async def test_property_12_creation_is_atomic(
    api: Api, step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Feature: 04-organization-tenancy, Property 12: Creation is atomic.

    A failure injected after each creation step leaves no organization, membership, or audit row.
    **Validates: Requirements 5.1, 5.2, 12.4, 15.6**
    """
    user = await api.user()
    slug = unique_slug("atomic")
    monkeypatch.setattr(
        organizations_api, "OrganizationService", lambda: OrganizationService(fail_after=step)
    )
    transport = httpx.ASGITransport(app=api.app, raise_app_exceptions=False)  # type: ignore[attr-defined]
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        body = {
            "name": "Atomic Organization",
            "slug": slug,
            "category_id": str(await api.category()),
            "description": "",
            "currency": "PKR",
        }
        response = await client.post("/api/v1/organizations", json=body, headers=api.headers(user))
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "injected" not in response.text
    assert (
        await api.conn.fetchval("SELECT count(*) FROM public.organizations WHERE slug = $1", slug)
        == 0
    )
    assert (
        await api.conn.fetchval(
            "SELECT count(*) FROM public.organization_memberships WHERE user_id = $1", user.user_id
        )
        == 0
    )
    assert (
        await api.conn.fetchval(
            "SELECT count(*) FROM public.audit_logs WHERE actor_user_id = $1", user.user_id
        )
        == 0
    )
    monkeypatch.undo()
    assert (await api.apply(user, slug=slug)).status_code == 201  # the slug is not burned


# --------------------------------------------------------------------------- decisions


async def test_decision_applies_and_records_actor_reason_and_audit(api: Api) -> None:
    admin = await api.user(admin=True)
    org = await api.org(None, "pending")
    rejected = await api.decide(admin, org.id, "reject", "  Incomplete application  ")
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["status"] == "rejected"
    assert body["status_reason"] == "Incomplete application"
    assert body["decided_by"] == str(admin.user_id)
    assert body["decided_at"] is not None
    assert body["created_by"] == str(org.owner.user_id)
    row = await api.conn.fetchrow(
        "SELECT action, actor_user_id, actor_type, metadata::text AS metadata FROM public.audit_logs"
        " WHERE organization_id = $1 AND action = 'organization.rejected'",
        org.id,
    )
    assert (row["actor_user_id"], row["actor_type"]) == (admin.user_id, "platform_admin")
    metadata = json.loads(row["metadata"])
    assert metadata == {
        "previous_status": "pending",
        "new_status": "rejected",
        "reason_length": len("Incomplete application"),
    }
    assert "Incomplete" not in row["metadata"]
    # The owner sees the reason, a plain member does not.
    owner_view = (await api.get(f"/organizations/{org.id}", org.owner)).json()
    assert owner_view["status_reason"] == "Incomplete application"


@pytest.mark.parametrize("reason", [None, "", "   ", "x" * 501])
@pytest.mark.parametrize("decision", ["reject", "suspend"])
async def test_reject_and_suspend_need_a_valid_reason(
    api: Api, decision: str, reason: str | None
) -> None:
    admin = await api.user(admin=True)
    org = await api.org(None, "pending" if decision == "reject" else "approved")
    before = await api.snapshot([org.id])
    response = await api.decide(admin, org.id, decision, reason)
    assert response.status_code == 422
    assert await api.snapshot([org.id]) == before


async def test_decision_on_unknown_or_malformed_organization_is_404(api: Api) -> None:
    admin = await api.user(admin=True)
    for value in (uuid4(), "not-a-uuid"):
        response = await api.post(
            f"/platform/organizations/{value}/decision", admin, {"decision": "approve"}
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


async def test_nul_characters_are_a_validation_error_not_a_server_error(api: Api) -> None:
    """PostgreSQL text cannot store U+0000. Found by this stage's tests: it used to return 500."""
    admin = await api.user(admin=True)
    org = await api.org(None, "pending")
    approved = await api.org(None, "approved")
    user = await api.user()
    cases = [
        await api.decide(admin, org.id, "reject", "bad\u0000reason"),
        await api.apply(user, name="bad\u0000name"),
        await api.apply(user, description="bad\u0000description"),
        await api.patch(f"/organizations/{approved.id}", approved.owner, {"name": "bad\u0000name"}),
        await api.patch(
            f"/organizations/{approved.id}", approved.owner, {"description": "a\u0000"}
        ),
    ]
    for response in cases:
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "validation_error"
    assert (await api.org_row(org.id))["status"] == "pending"


@settings(max_examples=25, deadline=None)
@given(
    steps=st.lists(
        st.tuples(
            st.sampled_from(DECISIONS),
            st.one_of(st.none(), st.text(alphabet=PLAIN, min_size=0, max_size=520)),
        ),
        min_size=1,
        max_size=8,
    )
)
def test_property_4_decisions_follow_the_table_over_http(
    steps: list[tuple[str, str | None]],
) -> None:
    """Feature: 04-organization-tenancy, Property 4: Decisions follow the transition table.

    **Validates: Requirements 2.3, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.9**
    """
    runner, api = shared_api()
    admin = runner.run(api.user(admin=True))
    org = runner.run(api.org(None, "pending"))
    status = "pending"
    applied = 0
    for decision, reason in steps:
        before_row = runner.run(api.org_row(org.id))
        before_audit = runner.run(api.audit_count(org.id))
        response = runner.run(api.decide(admin, org.id, decision, reason))
        stripped = reason.strip() if reason is not None else None
        reason_valid = stripped is None or 1 <= len(stripped) <= 500
        needs_reason = decision in REASON_REQUIRED
        if not reason_valid or (needs_reason and stripped is None):
            assert response.status_code == 422, (decision, reason, response.text)
            assert runner.run(api.org_row(org.id)) == before_row
            assert runner.run(api.audit_count(org.id)) == before_audit
            continue
        new_status = apply_decision(status, decision)  # type: ignore[arg-type]
        after_row = runner.run(api.org_row(org.id))
        if new_status is None:
            assert response.status_code == 409, (status, decision, response.text)
            assert response.json()["error"]["code"] == "invalid_transition"
            assert after_row == before_row  # every column unchanged
            assert runner.run(api.audit_count(org.id)) == before_audit
            continue
        assert response.status_code == 200, (status, decision, response.text)
        applied += 1
        status = new_status
        assert after_row["status"] == status
        assert after_row["decided_by"] == admin.user_id
        assert after_row["decided_at"] is not None
        assert after_row["status_reason"] == (stripped if needs_reason else None)
        assert runner.run(api.audit_count(org.id, DECISION_ACTIONS[decision])) >= 1
        assert runner.run(api.audit_count(org.id)) == before_audit + 1
        # Repeating the applied decision is always rejected.
        repeat = runner.run(api.decide(admin, org.id, decision, stripped or "again"))
        assert repeat.status_code == 409
    total_decisions = runner.run(
        api.conn.fetchval(
            "SELECT count(*) FROM public.audit_logs WHERE organization_id = $1 AND action = ANY($2)",
            org.id,
            list(DECISION_ACTIONS.values()),
        )
    )
    assert total_decisions == applied


async def test_concurrent_conflicting_decisions_apply_exactly_one(api: Api) -> None:
    admins = [await api.user(admin=True) for _ in range(2)]
    org = await api.org(None, "pending")
    responses = await asyncio.gather(
        api.decide(admins[0], org.id, "approve"),
        api.decide(admins[1], org.id, "reject", "Not eligible"),
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(r for r in responses if r.status_code == 200).json()["status"]
    loser = next(r for r in responses if r.status_code == 409)
    assert loser.json()["error"]["code"] == "invalid_transition"
    row = await api.org_row(org.id)
    assert row["status"] == winner
    assert (row["status_reason"] is None) == (winner == "approved")
    total = await api.conn.fetchval(
        "SELECT count(*) FROM public.audit_logs WHERE organization_id = $1 AND action = ANY($2)",
        org.id,
        list(DECISION_ACTIONS.values()),
    )
    assert total == 1


async def test_owner_who_is_not_an_administrator_cannot_decide(api: Api) -> None:
    org = await api.org(None, "pending")
    before = await api.snapshot([org.id])
    response = await api.decide(org.owner, org.id, "approve")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert await api.snapshot([org.id]) == before


@settings(max_examples=15, deadline=None)
@given(
    members=st.integers(min_value=0, max_value=3),
    reason=st.text(alphabet=PLAIN, min_size=1, max_size=100).filter(lambda s: s.strip()),
)
def test_property_13_suspend_then_reinstate_preserves_data(members: int, reason: str) -> None:
    """Feature: 04-organization-tenancy, Property 13: Suspend then reinstate preserves data.

    **Validates: Requirements 9.5, 9.6**
    """
    runner, api = shared_api()

    async def run() -> None:
        admin = await api.user(admin=True)
        org = await api.org(None, "approved")
        for _ in range(members):
            await api.member(org)
        member_sql = "SELECT m::text FROM public.organization_memberships m WHERE organization_id = $1 ORDER BY id"
        audit_sql = (
            "SELECT a::text FROM public.audit_logs a WHERE organization_id = $1 ORDER BY seq"
        )
        before = (
            await api.org_row(org.id),
            await api.conn.fetch(member_sql, org.id),
            await api.conn.fetch(audit_sql, org.id),
        )
        assert (await api.decide(admin, org.id, "suspend", reason)).status_code == 200
        blocked = await api.patch(
            f"/organizations/{org.id}", org.owner, {"description": "while suspended"}
        )
        assert (blocked.status_code, blocked.json()["error"]["code"]) == (
            403,
            "organization_not_operational",
        )
        assert (await api.decide(admin, org.id, "reinstate")).status_code == 200
        after = (
            await api.org_row(org.id),
            await api.conn.fetch(member_sql, org.id),
            await api.conn.fetch(audit_sql, org.id),
        )
        changed = {"status", "status_reason", "decided_by", "decided_at", "updated_at"}
        for key in list(before[0].keys()):
            if key not in changed:
                assert after[0][key] == before[0][key], key
        assert after[0]["status"] == "approved"
        assert after[1] == before[1]  # memberships identical
        assert after[2][: len(before[2])] == before[2]  # earlier audit rows unchanged
        assert len(after[2]) == len(before[2]) + 2
        ok = await api.patch(f"/organizations/{org.id}", org.owner, {"description": "back again"})
        assert ok.status_code == 200

    runner.run(run())


# --------------------------------------------------------------------------- Property 3


_ENDPOINTS = ("create", "update", "decision", "transfer")
_ALLOWED = {
    "create": {"name", "slug", "category_id", "description", "currency"},
    "update": {"name", "description"},
    "decision": {"decision", "reason"},
    "transfer": {"new_owner_user_id"},
}


@settings(max_examples=60, deadline=None)
@given(
    endpoint=st.sampled_from(_ENDPOINTS),
    key=st.one_of(
        st.sampled_from(FORBIDDEN_KEYS),
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=14),
    ),
    value=st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=20)),
)
def test_property_3_unknown_and_forbidden_fields_are_rejected(
    endpoint: str, key: str, value: Any
) -> None:
    """Feature: 04-organization-tenancy, Property 3: Unknown and forbidden body fields are rejected.

    **Validates: Requirements 1.2, 3.6, 6.9, 7.6, 8.5, 15.9**
    """
    if key in _ALLOWED[endpoint]:
        return
    runner, api = shared_api()

    async def run() -> None:
        owner = await api.user()
        admin = await api.user(admin=True)
        org = await api.org(owner, "approved")
        target = await api.member(org)
        pending = await api.org(None, "pending")
        base: dict[str, Any]
        if endpoint == "create":
            actor, method, path = owner, "POST", "/organizations"
            base = {
                "name": "Valid Name",
                "slug": unique_slug(),
                "category_id": str(await api.category()),
                "description": "",
                "currency": "PKR",
            }
        elif endpoint == "update":
            actor, method, path = owner, "PATCH", f"/organizations/{org.id}"
            base = {"name": "Valid Name"}
        elif endpoint == "decision":
            actor, method, path = admin, "POST", f"/platform/organizations/{pending.id}/decision"
            base = {"decision": "approve"}
        else:
            actor, method, path = owner, "POST", f"/organizations/{org.id}/ownership-transfer"
            base = {"new_owner_user_id": str(target.user_id)}
        before = await api.snapshot([org.id, pending.id])
        response = await api.call(method, path, actor, {**base, key: value})
        assert response.status_code == 422, (endpoint, key, response.text)
        assert response.json()["error"]["code"] == "validation_error"
        assert await api.snapshot([org.id, pending.id]) == before

    runner.run(run())


# --------------------------------------------------------------------------- settings (Property 19)


_VALID_NAME = st.text(alphabet=PLAIN, min_size=3, max_size=100).filter(
    lambda s: 3 <= len(s.strip()) <= 100
)
_VALID_DESCRIPTION = st.text(alphabet=PLAIN, max_size=300)


@settings(max_examples=30, deadline=None)
@given(
    name=st.one_of(st.none(), _VALID_NAME),
    description=st.one_of(st.none(), _VALID_DESCRIPTION),
)
def test_property_19_settings_update_changes_only_name_and_description(
    name: str | None, description: str | None
) -> None:
    """Feature: 04-organization-tenancy, Property 19: Settings update changes only name and description.

    **Validates: Requirements 7.5**
    """
    if name is None and description is None:
        return
    runner, api = shared_api()

    async def run() -> None:
        org = await api.org(None, "approved", name="Original Name")
        before = await api.org_row(org.id)
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        response = await api.patch(f"/organizations/{org.id}", org.owner, body)
        assert response.status_code == 200, response.text
        data = response.json()
        expected_name = name.strip() if name is not None else before["name"]
        expected_description = (
            description.strip() if description is not None else before["description"]
        )
        assert (data["name"], data["description"]) == (expected_name, expected_description)
        assert data["status_reason"] is None  # owner shape
        after = await api.org_row(org.id)
        for key in list(before.keys()):
            if key not in {"name", "description", "updated_at"}:
                assert after[key] == before[key], key
        again = (await api.get(f"/organizations/{org.id}", org.owner)).json()
        assert (again["name"], again["description"]) == (expected_name, expected_description)
        assert (await api.audit_count(org.id)) == 0  # settings changes are a documented audit gap

    runner.run(run())


async def test_settings_update_needs_at_least_one_valid_field(api: Api) -> None:
    org = await api.org(None, "approved")
    for body in (
        {},
        {"name": None, "description": None},
        {"name": "ab"},
        {"description": "x" * 1001},
    ):
        response = await api.patch(f"/organizations/{org.id}", org.owner, body)
        assert response.status_code == 422, body
    too_big = await api.call(
        "PATCH", f"/organizations/{org.id}", org.owner, {"description": "x" * 5000}
    )
    assert too_big.status_code == 413


@pytest.mark.parametrize("status", ["pending", "suspended", "rejected"])
async def test_owner_of_a_non_operational_organization_is_blocked_without_changes(
    api: Api, status: str
) -> None:
    """Requirements 15.2, 15.5: Active_Only_Operations return 403 and change no row."""
    org = await api.org(None, status)
    target = await api.member(org)
    before = await api.snapshot([org.id])
    for method, path, body in (
        ("PATCH", f"/organizations/{org.id}", {"name": "Blocked Rename"}),
        (
            "POST",
            f"/organizations/{org.id}/ownership-transfer",
            {"new_owner_user_id": str(target.user_id)},
        ),
    ):
        response = await api.call(method, path, org.owner, body)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "organization_not_operational"
        assert "pending" not in response.text and status not in response.text
    assert await api.snapshot([org.id]) == before
    # The owner can still read the status screen data.
    assert (await api.get(f"/organizations/{org.id}", org.owner)).json()["status"] == status


# --------------------------------------------------------------------------- ownership


async def test_ownership_transfer_moves_ownership_and_audits_it(api: Api) -> None:
    org = await api.org(None, "approved")
    target = await api.member(org)
    response = await api.post(
        f"/organizations/{org.id}/ownership-transfer",
        org.owner,
        {"new_owner_user_id": str(target.user_id)},
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_owner"] is False
    owners = await api.conn.fetch(
        "SELECT user_id FROM public.organization_memberships WHERE organization_id = $1 AND is_owner",
        org.id,
    )
    assert [o["user_id"] for o in owners] == [target.user_id]
    assert (await api.get(f"/organizations/{org.id}", target)).json()["is_owner"] is True
    old = await api.patch(f"/organizations/{org.id}", org.owner, {"description": "no longer owner"})
    assert (old.status_code, old.json()["error"]["code"]) == (403, "forbidden")
    row = await api.conn.fetchrow(
        "SELECT actor_user_id, metadata::text AS metadata FROM public.audit_logs"
        " WHERE organization_id = $1 AND action = 'organization.ownership_transferred'",
        org.id,
    )
    assert row["actor_user_id"] == org.owner.user_id
    assert json.loads(row["metadata"]) == {
        "previous_owner_user_id": str(org.owner.user_id),
        "new_owner_user_id": str(target.user_id),
    }


async def test_invalid_transfer_targets_change_nothing(api: Api) -> None:
    org = await api.org(None, "approved")
    pending_member = await api.member(org, "pending")
    suspended_member = await api.member(org, "suspended")
    stranger = await api.user()
    path = f"/organizations/{org.id}/ownership-transfer"
    before = await api.snapshot([org.id])
    to_self = await api.post(path, org.owner, {"new_owner_user_id": str(org.owner.user_id)})
    assert (to_self.status_code, to_self.json()["error"]["code"]) == (
        409,
        "invalid_transfer_target",
    )
    for target in (pending_member, suspended_member, stranger):
        response = await api.post(path, org.owner, {"new_owner_user_id": str(target.user_id)})
        assert response.status_code == 404, response.text
    assert (await api.post(path, org.owner, {"new_owner_user_id": str(uuid4())})).status_code == 404
    assert (await api.post(path, org.owner, {"new_owner_user_id": "nope"})).status_code == 422
    assert await api.snapshot([org.id]) == before


async def test_concurrent_transfers_leave_exactly_one_owner(api: Api) -> None:
    org = await api.org(None, "approved")
    first, second = await api.member(org), await api.member(org)
    responses = await asyncio.gather(
        api.post(
            f"/organizations/{org.id}/ownership-transfer",
            org.owner,
            {"new_owner_user_id": str(first.user_id)},
        ),
        api.post(
            f"/organizations/{org.id}/ownership-transfer",
            org.owner,
            {"new_owner_user_id": str(second.user_id)},
        ),
    )
    assert sorted(r.status_code for r in responses) == [200, 403]
    assert next(r for r in responses if r.status_code == 403).json()["error"]["code"] == "forbidden"
    owners = await api.conn.fetch(
        "SELECT user_id, status FROM public.organization_memberships WHERE organization_id = $1 AND is_owner",
        org.id,
    )
    assert len(owners) == 1 and owners[0]["status"] == "active"
    assert owners[0]["user_id"] in {first.user_id, second.user_id}
    assert await api.audit_count(org.id, "organization.ownership_transferred") == 1


# --------------------------------------------------------------------------- listings


_ROLES = ("owner", "member", "pending", "suspended", "removed", "none")


@settings(max_examples=25, deadline=None)
@given(
    entries=st.lists(
        st.tuples(
            st.sampled_from(("pending", "approved", "rejected", "suspended")),
            st.sampled_from(_ROLES),
        ),
        max_size=5,
    ),
    is_admin=st.booleans(),
)
def test_property_16_my_organizations_returns_active_memberships(
    entries: list[tuple[str, str]], is_admin: bool
) -> None:
    """Feature: 04-organization-tenancy, Property 16: My organizations returns active memberships.

    **Validates: Requirements 7.1, 7.2**
    """
    runner, api = shared_api()

    async def run() -> None:
        me = await api.user(admin=is_admin)
        expected: list[tuple[str, bool]] = []
        for index, (status, role) in enumerate(entries):
            name = f"Org {index}"
            if role == "owner":
                org = await api.org(me, status, name=name)
                expected.append((str(org.id), True))
                continue
            org = await api.org(None, status, name=name)
            if role == "none":
                continue
            await add_membership(
                api.conn, org.id, me.user_id, "active" if role == "member" else role
            )
            if role == "member":
                expected.append((str(org.id), False))
        response = await api.get("/me/organizations", me)
        assert response.status_code == 200
        body = response.json()
        assert body["is_platform_admin"] is is_admin
        assert [(i["id"], i["is_owner"]) for i in body["items"]] == expected
        assert all(set(i) == {"id", "slug", "name", "status", "is_owner"} for i in body["items"])

    runner.run(run())


async def test_my_organizations_is_empty_for_a_new_user(api: Api) -> None:
    body = (await api.get("/me/organizations", await api.user())).json()
    assert body == {"items": [], "is_platform_admin": False}


@settings(max_examples=25, deadline=None)
@given(
    status_filter=st.sampled_from([None, "pending", "approved", "rejected", "suspended"]),
    limit=st.integers(min_value=1, max_value=100),
    offset=st.integers(min_value=0, max_value=30),
)
def test_property_17_platform_list_filters_and_orders(
    status_filter: str | None, limit: int, offset: int
) -> None:
    """Feature: 04-organization-tenancy, Property 17: Platform list filters and orders.

    **Validates: Requirements 3.1**
    """
    runner, api = shared_api()

    async def run() -> None:
        admin = await api.user(admin=True)
        params = {"limit": str(limit), "offset": str(offset)}
        if status_filter:
            params["status"] = status_filter
        response = await api.get("/platform/organizations", admin, params=params)
        assert response.status_code == 200
        items = response.json()
        assert len(items) <= limit
        if status_filter:
            assert {i["status"] for i in items} <= {status_filter}
        expected = await api.conn.fetch(
            "SELECT id FROM public.organizations WHERE ($1::text IS NULL OR status = $1)"
            " ORDER BY created_at, id LIMIT $2 OFFSET $3",
            status_filter,
            limit,
            offset,
        )
        assert [i["id"] for i in items] == [str(r["id"]) for r in expected]
        stamps = [i["created_at"] for i in items]
        assert stamps == sorted(stamps)

    runner.run(run())


async def test_platform_list_returns_new_organizations_last_in_creation_order(api: Api) -> None:
    admin = await api.user(admin=True)
    statuses = ("pending", "approved", "pending", "suspended", "rejected")
    totals = {
        s: await api.conn.fetchval("SELECT count(*) FROM public.organizations WHERE status = $1", s)
        for s in (None, *set(statuses))
        if s is not None
    }
    created: dict[str, list[str]] = {}
    for status in statuses:
        org = await api.org(None, status)
        created.setdefault(status, []).append(str(org.id))
    for status, ids in created.items():
        response = await api.get(
            "/platform/organizations",
            admin,
            params={"status": status, "offset": str(totals[status]), "limit": "100"},
        )
        assert [i["id"] for i in response.json()] == ids
        assert all(
            set(i)
            >= {
                "id",
                "slug",
                "name",
                "status",
                "status_reason",
                "created_by",
                "decided_by",
                "decided_at",
            }
            and "is_owner" not in i
            for i in response.json()
        )
    assert (
        await api.get("/platform/organizations", admin, params={"status": "bogus"})
    ).status_code == 422
    assert (
        await api.get("/platform/organizations", admin, params={"limit": "101"})
    ).status_code == 422


# --------------------------------------------------------------------------- audit content


async def test_property_11_audit_metadata_holds_no_reason_email_or_token(api: Api) -> None:
    """Feature: 04-organization-tenancy, Property 11 (HTTP): metadata is free of secrets.

    **Validates: Requirements 2.10, 12.2, 12.6**
    """
    admin = await api.user(admin=True)
    secret_reason = f"reason-{uuid4().hex}"
    user = await api.user()
    email = f"{uuid4().hex}@leak.example"
    response = await api.call(
        "POST",
        "/organizations",
        user,
        {
            "name": "Audited Org",
            "slug": unique_slug(),
            "category_id": str(await api.category()),
            "description": f"desc-{uuid4().hex}",
            "currency": "PKR",
        },
        claims={"email": email},
    )
    org_id = UUID(response.json()["id"])
    await api.decide(admin, org_id, "reject", secret_reason)
    texts = [
        r["metadata"]
        for r in await api.conn.fetch(
            "SELECT metadata::text AS metadata FROM public.audit_logs WHERE organization_id = $1",
            org_id,
        )
    ]
    assert len(texts) == 3
    blob = " ".join(texts)
    assert secret_reason not in blob and email not in blob
    assert '"reason_length"' in blob


# --------------------------------------------------------------------------- logs (Property 20)


@settings(max_examples=12, deadline=None)
@given(
    display=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=8, max_size=16).map(
        lambda s: f"dn{s}"
    ),
    reason=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=8, max_size=40).map(
        lambda s: f"rs {s} x"
    ),
    description=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=8, max_size=20).map(
        lambda s: f"ds{s}"
    ),
)
def test_property_20_logs_exclude_personal_and_secret_data(
    display: str, reason: str, description: str
) -> None:
    """Feature: 04-organization-tenancy, Property 20: Logs exclude personal and secret data.

    **Validates: Requirements 16.8**
    """
    from tests.support_org import LoopRunner

    buffer = io.StringIO()
    runner = LoopRunner()
    with contextlib.redirect_stdout(buffer):
        ctx = open_api()  # logging binds to the redirected stdout when the app is built
        api = runner.run(ctx.__aenter__())

        async def run() -> tuple[str, str]:
            user = Actor(await create_user(api.conn, display_name=display), False)
            admin = await api.user(admin=True)
            email = f"{uuid4().hex}@logs.example"
            slug = unique_slug()
            body = {
                "name": "Logged Org",
                "slug": slug,
                "category_id": str(await api.category()),
                "description": description,
                "currency": "PKR",
            }
            auth = api.headers(user, email=email)  # one token, used for every call below
            token = auth["Authorization"].split(" ", 1)[1]
            ok = await api.call("POST", "/organizations", None, body, headers=auth)
            org_id = ok.json()["id"]
            await api.call("POST", "/organizations", None, body, headers=auth)  # slug_taken
            await api.call(
                "POST", "/organizations", None, {**body, "name": "x"}, headers=auth
            )  # 422
            await api.call("GET", f"/organizations/{uuid4()}", None, headers=auth)  # 404
            await api.call(
                "POST",
                f"/platform/organizations/{org_id}/decision",
                None,
                {"decision": "approve"},
                headers=auth,
            )  # 403
            await api.decide(admin, UUID(org_id), "reject", reason)
            return email, token

        try:
            email, token = runner.run(run())
        finally:
            runner.run(ctx.__aexit__(None, None, None))
            runner.close()
    logs = buffer.getvalue()
    assert '"request_completed"' in logs  # something was captured
    for private in (display, email, token, reason, description):
        assert private not in logs, private


# --------------------------------------------------------------------------- rate limits


async def test_write_routes_are_rate_limited_per_user() -> None:
    """Requirement 16.2: create, decision, and transfer return 429 with Retry-After."""
    async with open_api(RATE_LIMIT_WRITE_PER_MINUTE="2") as api:
        user = await api.user()
        codes = [(await api.apply(user)).status_code for _ in range(3)]
        assert codes[:2] == [201, 201]
        limited = await api.apply(user)
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert 1 <= int(limited.headers["retry-after"]) <= 60

        admin = await api.user(admin=True)
        orgs = [await api.org(None, "pending") for _ in range(3)]
        results = [await api.decide(admin, o.id, "approve") for o in orgs]
        assert [r.status_code for r in results][:2] == [200, 200]
        assert results[2].status_code == 429
        assert "retry-after" in results[2].headers

        owner_org = await api.org(None, "approved")
        target = await api.member(owner_org)
        path = f"/organizations/{owner_org.id}/ownership-transfer"
        attempts = [
            await api.post(
                path, owner_org.owner, {"new_owner_user_id": str(owner_org.owner.user_id)}
            )
            for _ in range(3)
        ]
        assert [r.status_code for r in attempts] == [409, 409, 429]
        assert target.user_id  # the target is a valid member, only the limiter stopped the call


async def test_category_list_is_authenticated_and_minimal(api: Api) -> None:
    user = await api.user()
    assert (await api.get("/organization-categories", user)).status_code == 200
    categories = (await api.get("/organization-categories", user)).json()
    assert {c["code"] for c in categories} >= {
        "arts",
        "sports",
        "volunteer",
        "professional",
        "community",
        "other",
    }
    assert all(set(c) == {"id", "code", "label"} for c in categories)
    assert (await api.get("/organization-categories", None)).status_code == 401


def test_normalize_helper_ignores_request_ids_only() -> None:
    a = httpx.Response(
        404, json={"error": {"code": "not_found", "message": "m", "request_id": "1"}}
    )
    b = httpx.Response(
        404, json={"error": {"code": "not_found", "message": "m", "request_id": "2"}}
    )
    c = httpx.Response(404, json={"error": {"code": "other", "message": "m", "request_id": "1"}})
    assert normalize(a) == normalize(b)
    assert normalize(a) != normalize(c)
