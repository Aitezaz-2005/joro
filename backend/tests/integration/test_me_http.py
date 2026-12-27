"""HTTP tests for `/api/v1/me` using a fake database (no PostgreSQL needed).

Spec 03-authentication-profiles, task 5.11.
Requirements: 1.7, 3.11, 4.5, 5.5, 5.8, 10.2, 10.6, 17.1, 17.2, 17.4, 17.5, 17.8.

**Validates: Requirements 7.11 (Property 6), 9.1, 9.2, 9.4 (Property 9)**
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from pathlib import Path
from typing import Any

import jwt
import pytest
from fastapi.routing import APIRoute
from hypothesis import given, settings
from hypothesis import strategies as st

from app.auth.dependencies import PUBLIC_ROUTE_PREFIXES, PUBLIC_ROUTES, authenticated
from tests.support_me import (
    HS_SECRET,
    OTHER_SECRET,
    FailingCounterStore,
    FakeDb,
    MemoryCounterStore,
    auth_header,
    build_app,
    client_for,
    make_claims,
    make_settings,
    new_user,
)

ME = "/api/v1/me"
DEACTIVATE = "/api/v1/me/deactivation-request"
PROFILE_KEYS = {
    "id",
    "email",
    "email_verified",
    "display_name",
    "deactivation_requested",
    "created_at",
}


def _app(db: FakeDb | None = None, **env: str) -> tuple[Any, FakeDb]:
    db = db or FakeDb()
    return build_app(make_settings(**env), db.session_factory()), db


# ---------------------------------------------------------------- 17.1


async def test_valid_token_returns_a_profile() -> None:
    app, db = _app()
    a = new_user()
    async with client_for(app) as client:
        resp = await client.get(ME, headers=auth_header(a, email="alice@example.test"))
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == PROFILE_KEYS
    assert body["id"] == str(a)
    assert body["email"] == "alice@example.test"
    assert body["deactivation_requested"] is False
    assert list(db.profiles) == [a]


# ---------------------------------------------------------------- 17.2


def _b64(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _rejection_headers(case: str, user: Any) -> dict[str, str]:
    now = int(time.time())
    if case == "missing_header":
        return {}
    if case == "non_bearer_scheme":
        return {"Authorization": "Basic dXNlcjpwYXNz"}
    if case == "malformed_token":
        return {"Authorization": "Bearer not.a.jwt"}
    if case == "bad_signature":
        return auth_header(user, secret=OTHER_SECRET)
    if case == "expired":
        return auth_header(user, exp=now - 3600, iat=now - 7200)
    if case == "nbf_in_future":
        return auth_header(user, nbf=now + 3600)
    if case == "alg_none":
        token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(make_claims(user))}."
        return {"Authorization": f"Bearer {token}"}
    if case == "disallowed_algorithm":
        token = jwt.encode(make_claims(user), HS_SECRET, algorithm="HS384")
        return {"Authorization": f"Bearer {token}"}
    if case == "wrong_issuer":
        return auth_header(user, iss="https://evil.example/auth/v1")
    if case == "wrong_audience":
        return auth_header(user, aud="other")
    if case == "service_role_token":
        return auth_header(user, role="service_role")
    if case == "non_uuid_sub":
        return auth_header(user, sub="not-a-uuid")
    raise AssertionError(case)


REJECTION_CASES = [
    "missing_header",
    "non_bearer_scheme",
    "malformed_token",
    "bad_signature",
    "expired",
    "nbf_in_future",
    "alg_none",
    "disallowed_algorithm",
    "wrong_issuer",
    "wrong_audience",
    "service_role_token",
    "non_uuid_sub",
]


@pytest.mark.parametrize("case", REJECTION_CASES)
async def test_rejection_case_returns_uniform_401(case: str) -> None:
    app, db = _app()
    store = app.state.counter_store
    async with client_for(app) as client:
        resp = await client.get(ME, headers=_rejection_headers(case, new_user()))
        reference = await client.get(ME)  # missing header is the reference response
    assert resp.status_code == 401
    # Same status, code, and message. Only the per-request ID differs.
    assert {**resp.json()["error"], "request_id": ""} == {
        **reference.json()["error"],
        "request_id": "",
    }
    assert resp.json()["error"]["code"] == "unauthenticated"
    assert resp.headers["www-authenticate"] == "Bearer"
    assert db.profiles == {}
    assert store.counts == {}


# ---------------------------------------------------------------- 17.4, 4.5


def _depends_on(dependant: Any, target: Any) -> bool:
    return any(sub.call is target or _depends_on(sub, target) for sub in dependant.dependencies)


def _protected_routes(app: Any) -> list[tuple[str, set[str], Any]]:
    """Route table as (path, methods, dependant) without the public routes.

    FastAPI wraps included routers in objects that expose the flattened routes through
    `effective_route_contexts()`.
    """
    table: list[tuple[str, set[str], Any]] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            table.append((route.path, set(route.methods or ()), route.dependant))
        elif hasattr(route, "effective_route_contexts"):
            table.extend(
                (ctx.path, set(ctx.methods or ()), ctx.dependant)
                for ctx in route.effective_route_contexts()
            )
    return [
        entry
        for entry in table
        if entry[0] not in PUBLIC_ROUTES and not entry[0].startswith(PUBLIC_ROUTE_PREFIXES)
    ]


def test_every_non_public_route_depends_on_authenticated() -> None:
    app, _ = _app()
    protected = _protected_routes(app)
    assert {path for path, _, _ in protected} >= {ME, DEACTIVATE}
    for path, _, dependant in protected:
        assert _depends_on(dependant, authenticated), path


async def test_every_non_public_route_returns_401_without_token() -> None:
    app, _ = _app()
    protected = _protected_routes(app)
    assert protected
    async with client_for(app) as client:
        for path, methods, _ in protected:
            for method in methods:
                resp = await client.request(method, path)
                assert resp.status_code == 401, (method, path)


async def test_malformed_body_with_bad_token_returns_401_not_422() -> None:
    app, _ = _app()
    async with client_for(app) as client:
        for path, method in ((ME, "PATCH"), (DEACTIVATE, "POST")):
            resp = await client.request(
                method,
                path,
                content=b"{not json",
                headers={"Authorization": "Bearer bad", "Content-Type": "application/json"},
            )
            assert resp.status_code == 401
            assert resp.json()["error"]["code"] == "unauthenticated"


# ---------------------------------------------------------------- 1.7, 3.11


def test_openapi_has_no_password_field() -> None:
    app, _ = _app()
    assert "password" not in json.dumps(app.openapi()).lower()


def test_no_source_reads_service_role_key() -> None:
    root = Path(__file__).resolve().parents[2] / "app"
    pattern = re.compile(r"SUPABASE_SERVICE_ROLE_KEY|service_role_key", re.IGNORECASE)
    offenders = [
        str(p) for p in root.rglob("*.py") if pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# ---------------------------------------------------------------- 17.5


async def test_cross_user_read_and_edit_are_isolated() -> None:
    app, db = _app()
    a, b = new_user(), new_user()
    db.add(b, "Bob")
    async with client_for(app) as client:
        read = await client.get(ME, headers=auth_header(a))
        assert read.json()["id"] == str(a)
        assert "Bob" not in read.text
        # A body naming B's ID is rejected and B is untouched.
        for body in ({"display_name": "Hacked", "id": str(b)}, {"user_id": str(b)}):
            resp = await client.patch(ME, json=body, headers=auth_header(a))
            assert resp.status_code == 422
        # A valid edit changes only A.
        ok = await client.patch(ME, json={"display_name": "Alice"}, headers=auth_header(a))
        assert ok.status_code == 200
        assert ok.json()["id"] == str(a)
        # A deactivation body naming B is rejected.
        resp = await client.post(DEACTIVATE, json={"id": str(b)}, headers=auth_header(a))
        assert resp.status_code == 422
    assert db.profiles[b]["display_name"] == "Bob"
    assert db.profiles[b]["deactivation_requested_at"] is None
    assert db.profiles[a]["display_name"] == "Alice"


# ---------------------------------------------------------------- 5.5, 5.8


async def test_concurrent_first_calls_create_one_profile() -> None:
    app, db = _app()
    a = new_user()
    async with client_for(app) as client:
        responses = await asyncio.gather(
            *(client.get(ME, headers=auth_header(a)) for _ in range(8))
        )
    assert {r.status_code for r in responses} == {200}
    assert len({r.json()["created_at"] for r in responses}) == 1
    assert list(db.profiles) == [a]


async def test_disabled_profile_gets_403_account_disabled() -> None:
    app, db = _app()
    a = new_user()
    db.add(a, status="disabled")
    async with client_for(app) as client:
        for method, path, body in (
            ("GET", ME, None),
            ("PATCH", ME, {"display_name": "X"}),
            ("POST", DEACTIVATE, {}),
        ):
            resp = await client.request(method, path, json=body, headers=auth_header(a))
            assert resp.status_code == 403
            assert resp.json()["error"]["code"] == "account_disabled"
    assert db.profiles[a]["display_name"] == "Existing"


# ---------------------------------------------------------------- 10.2, 10.6


async def test_rate_limit_returns_429_with_retry_after() -> None:
    app, db = _app(RATE_LIMIT_WRITE_PER_MINUTE="2")
    a = new_user()
    async with client_for(app) as client:
        codes = [
            (await client.patch(ME, json={"display_name": "N"}, headers=auth_header(a))).status_code
            for _ in range(2)
        ]
        limited = await client.patch(ME, json={"display_name": "M"}, headers=auth_header(a))
        other = await client.patch(ME, json={"display_name": "O"}, headers=auth_header(new_user()))
    assert codes == [200, 200]
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    assert db.profiles[a]["display_name"] == "N"
    assert other.status_code == 200  # the counter is per user


async def test_counter_store_failure_returns_503() -> None:
    db = FakeDb()
    app = build_app(make_settings(), db.session_factory(), FailingCounterStore())
    async with client_for(app) as client:
        resp = await client.get(ME, headers=auth_header(new_user()))
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "service_unavailable"
    assert db.profiles == {}


# ---------------------------------------------------------------- properties


def _valid_names() -> st.SearchStrategy[str]:
    return st.text(
        alphabet=st.characters(blacklist_categories=("Cc", "Cs")), min_size=1, max_size=100
    ).filter(lambda s: 1 <= len(s.strip()) <= 80)


@settings(max_examples=50, deadline=None)
@given(name=_valid_names())
def test_property_6_display_name_round_trip(name: str) -> None:
    """Property 6: Display_Name round trip. **Validates: Requirements 7.11**"""

    async def run() -> None:
        app = build_app(make_settings(), FakeDb().session_factory(), MemoryCounterStore())
        a = new_user()
        async with client_for(app) as client:
            patched = await client.patch(ME, json={"display_name": name}, headers=auth_header(a))
            assert patched.status_code == 200
            fetched = await client.get(ME, headers=auth_header(a))
        assert patched.json()["display_name"] == name.strip()
        assert fetched.json()["display_name"] == name.strip()

    asyncio.run(run())


@settings(max_examples=25, deadline=None)
@given(repeats=st.integers(min_value=1, max_value=6))
def test_property_9_deactivation_is_idempotent(repeats: int) -> None:
    """Property 9: Deactivation is idempotent. **Validates: Requirements 9.1, 9.2, 9.4**"""

    async def run() -> None:
        db = FakeDb()
        app = build_app(make_settings(), db.session_factory(), MemoryCounterStore())
        a = new_user()
        bodies: list[dict[str, Any]] = []
        stamps: list[Any] = []
        async with client_for(app) as client:
            for _ in range(repeats):
                resp = await client.post(DEACTIVATE, json={}, headers=auth_header(a))
                assert resp.status_code == 200
                bodies.append(resp.json())
                stamps.append(db.profiles[a]["deactivation_requested_at"])
        assert all(body == bodies[0] for body in bodies)
        assert bodies[0]["deactivation_requested"] is True
        assert stamps[0] is not None
        assert all(stamp == stamps[0] for stamp in stamps)
        assert db.profiles[a]["status"] == "active"

    asyncio.run(run())
