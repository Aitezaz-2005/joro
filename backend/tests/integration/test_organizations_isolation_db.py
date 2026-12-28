"""Cross-organization isolation, uniform 404, and the status access matrix over HTTP.

Spec 04-organization-tenancy, tasks 7.7, 7.8, 7.9, 7.10, 7.13 (isolation side of the stage tests).
Requirements: 4.2, 6.1 to 6.5, 6.8, 7.3, 7.7, 8.4, 9.1 to 9.3, 9.7, 9.8, 10.9, 10.10, 11.1 to 11.3, 15.1.

Needs a separate local or test PostgreSQL (``docs/TEST_DATABASE.md``). Skips without
``JORO_TEST_DATABASE_URL``. Database-level isolation (SQL as ``app_authenticated``) is in
``test_organizations_migration_db.py``.
"""

from __future__ import annotations

from itertools import product
from typing import Annotated, Any, get_args
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from fastapi import Depends
from hypothesis import given, settings
from hypothesis import strategies as st

from app.auth.tenancy import operational_member
from app.organizations.access import Kind, Relation, Status, evaluate_access
from app.organizations.schemas import OrganizationContext
from tests.db_support import add_membership, requires_db
from tests.support_org import Actor, Api, LoopRunner, Org, normalize, open_api

pytestmark = requires_db

PUBLIC_KEYS = {"slug", "name", "description", "category_code", "category_label", "logo_path"}
FORGED_CLAIMS: dict[str, Any] = {
    "is_platform_admin": True,
    "is_owner": True,
    "app_metadata": {"is_platform_admin": True, "role": "owner"},
    "user_metadata": {"is_platform_admin": True},
    "organization_id": str(uuid4()),
}


def _add_operational_route(api: Api) -> str:
    """A throw-away route that uses the ``operational_member`` dependency (kind ``active_only``)."""

    async def ops(
        ctx: Annotated[OrganizationContext, Depends(operational_member)],
    ) -> dict[str, bool]:
        return {"ok": ctx.status == "approved"}

    path = "/api/v1/_test/organizations/{organization_id}/ops"
    api.app.add_api_route(path, ops, methods=["GET"])  # type: ignore[attr-defined]
    return "/_test/organizations/{organization_id}/ops"


# --------------------------------------------------------------------------- cross-organization


async def test_user_in_a_cannot_read_or_change_anything_of_b(api: Api) -> None:
    """API level: every route that names B returns 404 (or 403 for platform) and changes nothing."""
    owner_a, owner_b = await api.user(), await api.user()
    a = await api.org(owner_a, name="Alpha Organization")
    b = await api.org(owner_b, name="Bravo Organization")
    b_member = await api.member(b)
    a_member = await api.member(a)
    before = await api.snapshot([a.id, b.id])

    attempts: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", f"/organizations/{b.id}", None),
        ("PATCH", f"/organizations/{b.id}", {"name": "Hijacked Name"}),
        ("PATCH", f"/organizations/{b.id}", {"description": "Hijacked"}),
        (
            "POST",
            f"/organizations/{b.id}/ownership-transfer",
            {"new_owner_user_id": str(b_member.user_id)},
        ),
        (
            "POST",
            f"/organizations/{b.id}/ownership-transfer",
            {"new_owner_user_id": str(owner_a.user_id)},
        ),
    ]
    for caller in (owner_a, a_member):
        for method, path, body in attempts:
            response = await api.call(method, path, caller, body)
            assert response.status_code == 404, (method, path, response.text)
            assert response.json()["error"]["code"] == "not_found"
            for secret in (b.name, b.slug, str(owner_b.user_id), str(b_member.user_id)):
                assert secret not in response.text

    # Platform routes are for administrators only: a member of A gets 403, B is untouched.
    for decision in ({"decision": "suspend", "reason": "x"}, {"decision": "approve"}):
        denied = await api.post(f"/platform/organizations/{b.id}/decision", owner_a, decision)
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"
    assert (await api.get("/platform/organizations", owner_a)).status_code == 403

    # Listing shows only A, never B.
    mine = (await api.get("/me/organizations", owner_a)).json()
    assert {item["id"] for item in mine["items"]} == {str(a.id)}
    assert str(b.id) not in (await api.get("/me/organizations", a_member)).text

    assert await api.snapshot([a.id, b.id]) == before


async def test_organization_id_outside_the_path_never_selects_the_organization(api: Api) -> None:
    owner_a, owner_b = await api.user(), await api.user()
    a, b = await api.org(owner_a), await api.org(owner_b)
    before = await api.snapshot([a.id, b.id])

    # Header and query naming B while the path names A: A is returned.
    response = await api.get(
        f"/organizations/{a.id}",
        owner_a,
        headers={"X-Organization-Id": str(b.id), "X-Tenant-Id": str(b.id)},
        params={"organization_id": str(b.id)},
    )
    assert response.status_code == 200
    assert response.json()["id"] == str(a.id)

    # Header and query naming A while the path names B: still 404.
    response = await api.get(
        f"/organizations/{b.id}",
        owner_a,
        headers={"X-Organization-Id": str(a.id)},
        params={"organization_id": str(a.id)},
    )
    assert response.status_code == 404

    # Body field naming B: rejected as an unknown field, nothing changes.
    for path, body in (
        (f"/organizations/{a.id}", {"name": "Renamed By Mistake", "organization_id": str(b.id)}),
        (f"/organizations/{a.id}", {"organization_id": str(b.id)}),
    ):
        rejected = await api.patch(path, owner_a, body)
        assert rejected.status_code == 422, rejected.text
    create = await api.apply(owner_a, organization_id=str(b.id))
    assert create.status_code == 422
    assert await api.snapshot([a.id, b.id]) == before


async def test_a_member_of_both_organizations_sees_each_only_through_its_own_path(api: Api) -> None:
    shared = await api.user()
    a = await api.org(shared, name="Shared Alpha")
    b = await api.org(None, name="Other Bravo")
    other_owner = b.owner
    assert (await api.get(f"/organizations/{b.id}", shared)).status_code == 404
    await add_membership(api.conn, b.id, shared.user_id, "active")
    assert (await api.get(f"/organizations/{b.id}", shared)).json()["name"] == "Other Bravo"
    assert (await api.get(f"/organizations/{a.id}", shared)).json()["name"] == "Shared Alpha"
    # Roles are per organization: the shared user owns A and is a plain member of B.
    assert (await api.get(f"/organizations/{a.id}", shared)).json()["is_owner"] is True
    assert (await api.get(f"/organizations/{b.id}", shared)).json()["is_owner"] is False
    denied = await api.patch(f"/organizations/{b.id}", shared, {"description": "Not mine"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    assert (await api.get(f"/organizations/{b.id}", other_owner)).status_code == 200


# --------------------------------------------------------------------------- uniform 404


async def _states_of_caller(api: Api) -> tuple[Actor, list[UUID]]:
    """A caller plus ids that must all look like "not found" to that caller."""
    caller = await api.user()
    mine = await api.org(caller)
    other = await api.org()
    ids: list[UUID] = [uuid4(), other.id]
    for status in ("pending", "suspended", "removed"):
        org = await api.org(None, "approved", name=f"Membership {status}")
        await add_membership(api.conn, org.id, caller.user_id, status)
        ids.append(org.id)
    assert mine.id not in ids
    return caller, ids


_VALID_PATCH = {"description": "Updated description"}
_INVALID_PATCH = {"unknown_field": 1}
ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "", None),
    ("PATCH", "", _VALID_PATCH),
    ("PATCH", "", _INVALID_PATCH),  # a 404 must come before body validation
    ("PATCH", "", None),
    ("POST", "/ownership-transfer", {"new_owner_user_id": str(uuid4())}),
    ("POST", "/ownership-transfer", {"nope": True}),
]


async def test_missing_and_inaccessible_organizations_look_identical(api: Api) -> None:
    caller, ids = await _states_of_caller(api)
    malformed = ["not-a-uuid", "123", "0" * 36, "%00", "a" * 300, "..", "null"]
    for method, suffix, body in ROUTES:
        baseline = normalize(
            await api.call(method, f"/organizations/{uuid4()}{suffix}", caller, body)
        )
        assert baseline[0] == 404
        for value in [*ids, *malformed]:
            segment = quote(str(value), safe="")
            got = normalize(
                await api.call(method, f"/organizations/{segment}{suffix}", caller, body)
            )
            assert got == baseline, (method, suffix, value)


def _not_a_route_artifact(segment: str) -> bool:
    # "." and ".." are dot segments. A value ending in "/" decodes to a trailing slash, which
    # FastAPI answers with a 307 redirect before any dependency runs. That response does not
    # depend on data or caller, see test_trailing_slash_redirect_is_independent_of_data.
    return segment not in {".", ".."} and not segment.endswith("/")


async def test_trailing_slash_redirect_is_independent_of_data(api: Api) -> None:
    """Review finding F-1: ``/organizations/%2F`` gets FastAPI's 307, the same for everyone."""
    member = await api.user()
    org = await api.org(member)
    seen = set()
    for actor in (member, await api.user(), None):
        for segment in ("%2F", f"{org.id}%2F", f"{uuid4()}%2F"):
            response = await api.get(f"/organizations/{segment}", actor)
            location = response.headers.get("location", "")
            assert response.status_code == 307
            assert response.text == ""
            assert org.name not in location and org.slug not in location
            seen.add(
                (
                    response.status_code,
                    location.replace(str(org.id), "X").split("/organizations")[0],
                )
            )
    assert len(seen) == 1


@settings(max_examples=60, deadline=None)
@given(segment=st.text(min_size=1, max_size=80).filter(_not_a_route_artifact))
def test_property_6_arbitrary_path_values_look_identical(segment: str) -> None:
    """Feature: 04-organization-tenancy, Property 6: Missing and inaccessible resources look identical.

    **Validates: Requirements 6.3, 6.4, 9.7, 11.3**
    """
    runner, api, caller, _ids, baselines = _PROPERTY6
    for method, suffix, body in ROUTES:
        got = normalize(
            runner.run(
                api.call(method, f"/organizations/{quote(segment, safe='')}{suffix}", caller, body)
            )
        )
        assert got == baselines[(method, suffix, repr(body))], (method, suffix, segment)


@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_property_6_inaccessible_ids_look_identical(data: st.DataObject) -> None:
    runner, api, caller, ids, baselines = _PROPERTY6
    target = data.draw(st.sampled_from(ids))
    method, suffix, body = data.draw(st.sampled_from(ROUTES))
    got = normalize(runner.run(api.call(method, f"/organizations/{target}{suffix}", caller, body)))
    assert got == baselines[(method, suffix, repr(body))]


async def test_unknown_and_not_approved_public_slugs_look_identical(api: Api) -> None:
    owner = await api.user()
    approved = await api.org(owner, "approved")
    hidden = [await api.org(None, status) for status in ("pending", "rejected", "suspended")]
    baseline = normalize(await api.get(f"/public/organizations/no-such-{uuid4().hex[:10]}"))
    assert baseline[0] == 404
    for org in hidden:
        assert normalize(await api.get(f"/public/organizations/{org.slug}")) == baseline
        assert normalize(await api.get(f"/public/organizations/{org.slug.upper()}")) == baseline
    shown = await api.get(f"/public/organizations/{approved.slug.upper()}")  # ASCII case variant
    assert shown.status_code == 200
    assert set(shown.json()) == PUBLIC_KEYS


# --------------------------------------------------------------------------- Property 7 (HTTP)


@settings(max_examples=60, deadline=None)
@given(
    route=st.sampled_from(ROUTES),
    inject=st.sampled_from(["none", "header", "query", "body"]),
    extra=st.dictionaries(
        st.sampled_from(["name", "description", "status", "is_owner", "created_by", "slug"]),
        st.text(max_size=20),
        max_size=3,
    ),
)
def test_property_7_requests_naming_b_return_404_and_change_nothing(
    route: tuple[str, str, Any], inject: str, extra: dict[str, str]
) -> None:
    """Feature: 04-organization-tenancy, Property 7: Cross-organization isolation.

    **Validates: Requirements 6.1, 6.8, 10.9, 10.10, 15.1**
    """
    runner, api, owner_a, a, b = _PROPERTY7
    method, suffix, body = route
    if isinstance(body, dict):
        body = {**body, **extra}
    headers: dict[str, str] = {}
    params: dict[str, str] = {}
    if inject == "header":
        headers["X-Organization-Id"] = str(a.id)
    elif inject == "query":
        params["organization_id"] = str(a.id)
    elif inject == "body":
        body = {**(body or {}), "organization_id": str(a.id)}
    before = runner.run(api.snapshot([a.id, b.id]))
    response = runner.run(
        api.call(
            method, f"/organizations/{b.id}{suffix}", owner_a, body, headers=headers, params=params
        )
    )
    assert response.status_code == 404, response.text
    for private in (b.name, b.slug, str(b.owner.user_id)):
        assert private not in response.text
    assert runner.run(api.snapshot([a.id, b.id])) == before


# --------------------------------------------------------------------------- access matrix


STATUSES: tuple[Status, ...] = get_args(Status)
RELATIONS: tuple[Relation, ...] = (
    "owner",
    "member",
    "pending_member",
    "non_member",
    "platform_admin_non_member",
    "anonymous",
)
KINDS: tuple[Kind, ...] = ("status_readable", "active_only", "owner_active_only")


async def _matrix_world(api: Api, status: str) -> tuple[Org, dict[str, Actor | None]]:
    org = await api.org(None, status)
    actors: dict[str, Actor | None] = {
        "owner": org.owner,
        "member": await api.member(org, "active"),
        "pending_member": await api.member(org, "pending"),
        "non_member": await api.user(),
        "platform_admin_non_member": await api.user(admin=True),
        "anonymous": None,
    }
    return org, actors


def _request_for(kind: Kind, org: Org) -> tuple[str, str, Any]:
    if kind == "status_readable":
        return "GET", f"/organizations/{org.id}", None
    if kind == "owner_active_only":
        return "PATCH", f"/organizations/{org.id}", {"description": "Matrix update"}
    return "GET", f"/_test/organizations/{org.id}/ops", None


@pytest.mark.parametrize("status", STATUSES)
async def test_property_5_http_access_matrix(api: Api, status: Status) -> None:
    """Feature: 04-organization-tenancy, Property 5: Status access matrix over HTTP.

    The result equals ``evaluate_access`` for every relation and kind, with and without forged
    token claims (``is_platform_admin``, owner flags, metadata), and the denied calls change no row.
    **Validates: Requirements 6.5, 7.3, 7.7, 8.4, 9.1, 9.2, 9.3, 9.7, 9.8, 4.2**
    """
    _add_operational_route(api)
    org, actors = await _matrix_world(api, status)
    for relation, kind in product(RELATIONS, KINDS):
        actor = actors[relation]
        for claims in (None, FORGED_CLAIMS):
            if actor is None and claims is not None:
                continue
            before = await api.snapshot([org.id])
            method, path, body = _request_for(kind, org)
            response = await api.call(method, path, actor, body, claims=claims)
            expected = evaluate_access(status, relation, kind)
            label = (status, relation, kind, bool(claims))
            assert response.status_code == expected.status, (label, response.text)
            if expected.code is not None:
                assert response.json()["error"]["code"] == expected.code, label
                assert await api.snapshot([org.id]) == before, label
            elif method == "GET":
                assert await api.snapshot([org.id]) == before, label


@pytest.mark.parametrize("status", STATUSES)
async def test_property_5_http_platform_kind_ignores_organization_status(
    api: Api, status: Status
) -> None:
    _org, actors = await _matrix_world(api, status)
    for relation in RELATIONS:
        actor = actors[relation]
        expected = evaluate_access(status, relation, "platform")
        response = await api.get(
            "/platform/organizations", actor, claims=FORGED_CLAIMS if actor else None
        )
        assert response.status_code == expected.status, relation
        if expected.code:
            assert response.json()["error"]["code"] == expected.code


async def test_ownership_transfer_follows_the_owner_active_only_matrix(api: Api) -> None:
    for status in STATUSES:
        org, actors = await _matrix_world(api, status)
        target = await api.member(org)
        for relation in (
            "owner",
            "member",
            "pending_member",
            "non_member",
            "platform_admin_non_member",
            "anonymous",
        ):
            actor = actors[relation]
            before = await api.snapshot([org.id])
            response = await api.post(
                f"/organizations/{org.id}/ownership-transfer",
                actor,
                {"new_owner_user_id": str(target.user_id)},
            )
            expected = evaluate_access(status, relation, "owner_active_only")
            if relation == "owner" and expected.status == 200:
                # The one allowed combination really transfers ownership.
                assert response.status_code == 200
                assert response.json()["is_owner"] is False  # the caller is no longer the owner
            else:
                assert response.status_code == expected.status, (status, relation, response.text)
                assert await api.snapshot([org.id]) == before


async def test_status_screen_data_for_owner_and_member_of_a_rejected_organization(api: Api) -> None:
    org = await api.org(None, "rejected", reason="Missing documents")
    member = await api.member(org)
    owner_view = (await api.get(f"/organizations/{org.id}", org.owner)).json()
    member_view = (await api.get(f"/organizations/{org.id}", member)).json()
    assert owner_view["status"] == "rejected"
    assert owner_view["status_reason"] == "Missing documents"
    assert "status_reason" not in member_view
    assert not (
        {"decided_by", "created_by"} & set(owner_view)
        | {"decided_by", "created_by"} & set(member_view)
    )


# --------------------------------------------------------------------------- Property 14


async def test_property_14_public_routes_expose_only_approved_public_fields(api: Api) -> None:
    """Feature: 04-organization-tenancy, Property 14: Public view exposes only approved fields.

    **Validates: Requirements 9.4, 11.1, 11.2, 11.5, 11.7**
    """
    prefix = f"pub{uuid4().hex[:8]}"
    approved = [await api.org(None, "approved", name=f"{prefix} approved {i}") for i in range(3)]
    hidden = [
        await api.org(None, s, name=f"{prefix} hidden {s}")
        for s in ("pending", "rejected", "suspended")
    ]
    listing = (await api.get("/public/organizations", params={"limit": "50"})).json()
    assert isinstance(listing, list)
    assert len(listing) <= 50
    # The API orders by the database collation. Let the same database sort the returned pairs
    # so the check does not depend on the locale of the machine that runs the tests.
    expected = await api.conn.fetch(
        "SELECT name, slug FROM unnest($1::text[], $2::text[]) AS t(name, slug)"
        " ORDER BY name, slug",
        [o["name"] for o in listing],
        [o["slug"] for o in listing],
    )
    assert [(o["name"], o["slug"]) for o in listing] == [(r["name"], r["slug"]) for r in expected]
    for item in listing:
        assert set(item) == PUBLIC_KEYS
    names = {item["name"] for item in listing}
    # The first page may not reach every row of a busy test database, so page until found.
    offset = 0
    found: set[str] = set()
    while len(found) < 3 and offset <= 5000:
        page = (
            await api.get("/public/organizations", params={"limit": "50", "offset": str(offset)})
        ).json()
        if not page:
            break
        found |= {i["name"] for i in page if i["name"].startswith(prefix)}
        assert not any(i["name"].startswith(f"{prefix} hidden") for i in page)
        offset += 50
    assert found == {o.name for o in approved}
    assert names.isdisjoint({h.name for h in hidden})
    for org in approved:
        one = await api.get(f"/public/organizations/{org.slug}")
        assert one.status_code == 200
        assert set(one.json()) == PUBLIC_KEYS
        assert one.json()["slug"] == org.slug
    too_many = await api.get("/public/organizations", params={"limit": "51"})
    assert too_many.status_code == 422


# --------------------------------------------------------------------------- Property 18


async def test_property_18_non_administrators_cannot_use_platform_routes(api: Api) -> None:
    """Feature: 04-organization-tenancy, Property 18: Non-administrators cannot use platform routes.

    **Validates: Requirements 4.2, 4.3, 4.4, 4.6**
    """
    org = await api.org(None, "pending")
    owner = org.owner
    plain_member = await api.member(org)
    outsider = await api.user()
    before = await api.snapshot([org.id])
    callers: list[tuple[Actor | None, dict[str, Any] | None]] = [
        (owner, None),
        (owner, FORGED_CLAIMS),
        (outsider, FORGED_CLAIMS),
        (plain_member, {"role": "authenticated", "is_platform_admin": True}),
    ]
    for actor, claims in callers:
        for method, path, body in (
            ("GET", "/platform/organizations", None),
            ("POST", f"/platform/organizations/{org.id}/decision", {"decision": "approve"}),
            (
                "POST",
                f"/platform/organizations/{org.id}/decision",
                {"decision": "reject", "reason": "no"},
            ),
        ):
            response = await api.call(method, path, actor, body, claims=claims)
            assert response.status_code == 403, (path, response.text)
            assert response.json()["error"]["code"] == "forbidden"
    # No token and a bad token: 401 before anything is written.
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        response = await api.call(
            "POST",
            f"/platform/organizations/{org.id}/decision",
            None,
            {"decision": "approve"},
            headers=headers,
        )
        assert response.status_code == 401
    assert await api.snapshot([org.id]) == before
    assert (await api.org_row(org.id))["status"] == "pending"


async def test_administrator_flag_is_read_from_the_database_on_every_request(api: Api) -> None:
    admin = await api.user(admin=True)
    assert (await api.get("/platform/organizations", admin)).status_code == 200
    await api.conn.execute(
        "UPDATE public.profiles SET is_platform_admin = false WHERE id = $1", admin.user_id
    )
    assert (await api.get("/platform/organizations", admin)).status_code == 403
    await api.conn.execute(
        "UPDATE public.profiles SET is_platform_admin = true WHERE id = $1", admin.user_id
    )
    assert (await api.get("/platform/organizations", admin)).status_code == 200


# --------------------------------------------------------------------------- shared worlds

_PROPERTY6: Any = None
_PROPERTY7: Any = None


@pytest.fixture(scope="module", autouse=True)
def _property_worlds() -> Any:
    """One engine and one world per module for the Hypothesis tests that cannot take fixtures."""
    global _PROPERTY6, _PROPERTY7
    from tests.db_support import DB_URL

    if not DB_URL:
        yield
        return
    runner = LoopRunner()
    ctx = open_api()
    api: Api = runner.run(ctx.__aenter__())

    async def build() -> tuple[Any, Any]:
        caller, ids = await _states_of_caller(api)
        baselines: dict[tuple[str, str, str], Any] = {}
        for method, suffix, body in ROUTES:
            baseline = normalize(
                await api.call(method, f"/organizations/{uuid4()}{suffix}", caller, body)
            )
            assert baseline[0] == 404
            baselines[(method, suffix, repr(body))] = baseline
        owner_a = await api.user()
        a = await api.org(owner_a)
        b = await api.org()
        return (runner, api, caller, ids, baselines), (runner, api, owner_a, a, b)

    _PROPERTY6, _PROPERTY7 = runner.run(build())
    try:
        yield
    finally:
        runner.run(ctx.__aexit__(None, None, None))
        runner.close()
