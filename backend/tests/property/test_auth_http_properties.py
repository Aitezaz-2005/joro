"""HTTP-level properties for the /me routes, driven through the ASGI app with fakes.

Property 2: Every authentication failure produces one identical 401.
**Validates: Requirements 3.4, 3.5, 3.8, 16.4, 17.2, 17.3**

Property 3: Logs never contain credentials or personal profile data.
**Validates: Requirements 3.6, 8.7, 16.2, 16.3**

Property 11: Acting identity comes only from the token.
**Validates: Requirements 4.3, 5.6, 6.3, 7.5**
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from hypothesis import given, settings
from hypothesis import strategies as st

from app.auth.models import TokenClaims
from app.auth.verifier import TokenCategory, TokenRejected
from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, FakeSession

_CATEGORIES: tuple[TokenCategory, ...] = (
    "malformed",
    "algorithm",
    "signature",
    "expired",
    "claims",
    "key_unavailable",
)
_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
_ALNUM_UP = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

_alnum = st.text(alphabet=_ALNUM_UP, min_size=6, max_size=24)

_display_names = st.text(
    alphabet=st.characters(blacklist_categories=("Cc", "Cs")), min_size=1, max_size=80
).filter(lambda s: bool(s.strip()))


# ---------------------------------------------------------------- fakes


class FakeVerifier:
    """Accepts tokens present in `valid`; otherwise raises `failure` (or rejects)."""

    def __init__(self, valid: dict[str, TokenClaims], failure: BaseException | None = None) -> None:
        self.valid = valid
        self.failure = failure

    async def verify(self, token: str) -> TokenClaims:
        if token in self.valid:
            return self.valid[token]
        if self.failure is not None:
            raise self.failure
        raise TokenRejected("signature")


class FakeCounterStore:
    def __init__(self) -> None:
        self.hits: list[tuple[UUID, str]] = []

    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        self.hits.append((user_id, route))
        return 1, now, now


class ProfileStore:
    """In-memory profiles table keyed by user ID, plus a record of how it was reached."""

    def __init__(self) -> None:
        self.rows: dict[UUID, dict[str, Any]] = {}
        self.claim_subs: list[UUID] = []
        self.ensure_ids: list[UUID] = []
        self.sessions: list[ProfileSession] = []

    def add(self, user_id: UUID, name: str) -> None:
        self.rows[user_id] = {
            "id": user_id,
            "display_name": name,
            "status": "active",
            "deactivation_requested_at": None,
            "created_at": datetime(2024, 1, 1, tzinfo=UTC),
            "email_verified": True,
        }

    def __call__(self) -> ProfileSession:
        session = ProfileSession(self)
        self.sessions.append(session)
        return session


class _Result:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    def mappings(self) -> _Result:
        return self

    def first(self) -> dict[str, Any] | None:
        return self._row


class ProfileSession(FakeSession):
    """Answers the profile repository statements for the user set by the claims."""

    def __init__(self, store: ProfileStore) -> None:
        super().__init__()
        self.store = store
        self.sub: UUID | None = None

    async def execute(self, statement: object, *args: object, **kwargs: object) -> Any:
        sql = " ".join(str(statement).split())
        params: dict[str, Any] = dict(args[0]) if args and isinstance(args[0], dict) else {}
        if "SET LOCAL ROLE" in sql:
            return None
        if "set_config" in sql:
            self.sub = UUID(json.loads(params["claims"])["sub"])
            self.store.claim_subs.append(self.sub)
            return None
        assert self.sub is not None  # every statement runs after the claims are set
        rows = self.store.rows
        if sql.startswith("INSERT INTO profiles"):
            self.store.ensure_ids.append(params["sub"])
            if params["sub"] not in rows:
                self.store.add(params["sub"], params["default_name"])
            return None
        row = rows.get(self.sub)
        if row is not None and "SET display_name" in sql:
            row["display_name"] = params["name"]
        elif row is not None and "COALESCE" in sql and row["deactivation_requested_at"] is None:
            row["deactivation_requested_at"] = datetime(2024, 1, 2, tzinfo=UTC)
        return _Result(dict(row) if row is not None else None)


# ---------------------------------------------------------------- helpers


def _build(
    verifier: FakeVerifier, store: ProfileStore, counters: FakeCounterStore | None = None
) -> FastAPI:
    return create_app(
        load_settings(dict(VALID_ENV)),
        session_factory=store,  # type: ignore[arg-type]
        token_verifier=verifier,  # type: ignore[arg-type]
        counter_store=counters or FakeCounterStore(),
    )


async def _send(app: FastAPI, requests: list[dict[str, Any]]) -> list[httpx.Response]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return [await client.request(**req) for req in requests]


def _claims(email: str) -> TokenClaims:
    return TokenClaims(user_id=uuid4(), email=email)


# ---------------------------------------------------------------- Property 2

_ROUTES = (
    ("GET", "/api/v1/me", None),
    ("PATCH", "/api/v1/me", b'{"display_name": 12345'),
    ("POST", "/api/v1/me/deactivation-request", b"not json at all"),
)

_token_text = st.text(alphabet=_ALNUM + "-._~+/=", min_size=1, max_size=40)


@st.composite
def _bad_auth(draw: st.DrawFn) -> tuple[dict[str, str], BaseException | None]:
    """An Authorization header (or none) that must be rejected, plus the verifier failure."""
    kind = draw(st.sampled_from(["none", "scheme", "spaces", "empty", "rejected", "crash"]))
    token = draw(_token_text)
    if kind == "none":
        return {}, None
    if kind == "scheme":
        scheme = draw(st.sampled_from(["Basic", "bearer", "BEARER", "Token", "Bearer:"]))
        return {"Authorization": f"{scheme} {token}"}, None
    if kind == "spaces":
        gap = draw(st.sampled_from(["  ", "   ", " \t"]))
        return {"Authorization": f"Bearer{gap}{token}"}, None
    if kind == "empty":
        return {"Authorization": draw(st.sampled_from(["Bearer ", "Bearer", ""]))}, None
    if kind == "rejected":
        return {"Authorization": f"Bearer {token}"}, TokenRejected(
            draw(st.sampled_from(_CATEGORIES))
        )
    return {"Authorization": f"Bearer {token}"}, RuntimeError(f"boom {token}")


@settings(max_examples=60, deadline=None)
@given(bad=_bad_auth(), route=st.sampled_from(_ROUTES))
def test_every_auth_failure_is_one_identical_401(
    bad: tuple[dict[str, str], BaseException | None],
    route: tuple[str, str, bytes | None],
) -> None:
    headers, failure = bad
    method, path, content = route
    store = ProfileStore()
    counters = FakeCounterStore()
    app = _build(FakeVerifier({}, failure), store, counters)
    request: dict[str, Any] = {"method": method, "url": path, "headers": headers}
    if content is not None:
        request["content"] = content
    with contextlib.redirect_stdout(io.StringIO()):
        (response,) = asyncio.run(_send(app, [request]))

    assert response.status_code == 401
    body = response.json()
    assert body == {
        "error": {
            "code": "unauthenticated",
            "message": "Authentication required.",
            "request_id": response.headers["x-request-id"],
            "details": None,
        }
    }
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["content-type"] == "application/json"
    assert "retry-after" not in response.headers
    # Nothing downstream ran: no counter was touched and no database session opened.
    assert counters.hits == []
    assert store.sessions == []


# ---------------------------------------------------------------- Property 3


@settings(max_examples=30, deadline=None)
@given(
    token_part=_alnum,
    bad_part=_alnum,
    email_part=_alnum,
    name_part=_alnum,
    default_part=_alnum,
)
def test_logs_never_contain_credentials_or_profile_data(
    token_part: str, bad_part: str, email_part: str, name_part: str, default_part: str
) -> None:
    token = f"TOKENMARK{token_part}"
    bad_token = f"BADTOKEN{bad_part}"
    local = f"EMAILMARK{email_part}"
    email = f"{local}@example.com"
    name = f"NAMEMARK{name_part}"
    claims = _claims(email)

    store = ProfileStore()
    verifier = FakeVerifier({token: claims}, RuntimeError(f"crash on {bad_token}"))
    secrets = [token, bad_token, local, email, name]

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        app = _build(verifier, store)
        auth = {"Authorization": f"Bearer {token}"}
        responses = asyncio.run(
            _send(
                app,
                [
                    {"method": "GET", "url": "/api/v1/me", "headers": auth},
                    {
                        "method": "PATCH",
                        "url": "/api/v1/me",
                        "headers": auth,
                        "json": {"display_name": name},
                    },
                    {
                        "method": "PATCH",
                        "url": "/api/v1/me",
                        "headers": auth,
                        "json": {"display_name": name, "extra": name},
                    },
                    {
                        "method": "POST",
                        "url": "/api/v1/me/deactivation-request",
                        "headers": auth,
                        "json": {},
                    },
                    {
                        "method": "GET",
                        "url": f"/api/v1/me?token={token}",
                        "headers": {"Authorization": f"Bearer {bad_token}"},
                    },
                    {"method": "GET", "url": "/api/v1/me", "headers": {"Authorization": bad_token}},
                ],
            )
        )

    assert [r.status_code for r in responses] == [200, 200, 422, 200, 401, 401]
    logs = out.getvalue()
    assert "request_completed" in logs
    for secret in secrets:
        assert secret not in logs
    # Error responses to the client do not echo the submitted credentials either.
    for response in (responses[2], responses[4], responses[5]):
        for secret in (token, bad_token, local):
            assert secret not in response.text
    assert default_part not in logs


# ---------------------------------------------------------------- Property 11


@settings(max_examples=40, deadline=None)
@given(
    name=_display_names,
    attack_name=_display_names,
    spoof=st.sampled_from(["query", "header", "body", "all"]),
)
def test_acting_identity_comes_only_from_the_token(name: str, attack_name: str, spoof: str) -> None:
    user_a = _claims("a@example.com")
    user_b = _claims("b@example.com")
    store = ProfileStore()
    store.add(user_b.user_id, "Bob")
    counters = FakeCounterStore()
    app = _build(FakeVerifier({"tok-a": user_a, "tok-b": user_b}), store, counters)

    b_id = str(user_b.user_id)
    headers = {"Authorization": "Bearer tok-a"}
    query = ""
    if spoof in ("header", "all"):
        headers |= {"X-User-Id": b_id, "X-Forwarded-User": b_id, "X-Acting-As": b_id}
    if spoof in ("query", "all"):
        query = f"?user_id={b_id}&id={b_id}&sub={b_id}"

    spoofed_body = {"display_name": attack_name, "id": b_id, "user_id": b_id}
    requests: list[dict[str, Any]] = [
        {"method": "GET", "url": f"/api/v1/me{query}", "headers": headers},
        # Extra identity fields are rejected and change nothing.
        {"method": "PATCH", "url": f"/api/v1/me{query}", "headers": headers, "json": spoofed_body}
        if spoof in ("body", "all")
        else {"method": "GET", "url": f"/api/v1/me{query}", "headers": headers},
        {
            "method": "PATCH",
            "url": f"/api/v1/me{query}",
            "headers": headers,
            "json": {"display_name": name},
        },
        {
            "method": "POST",
            "url": f"/api/v1/me/deactivation-request{query}",
            "headers": headers,
            "json": {},
        },
    ]
    with contextlib.redirect_stdout(io.StringIO()):
        responses = asyncio.run(_send(app, requests))

    get_resp, spoof_resp, patch_resp, deact_resp = responses
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == str(user_a.user_id)
    assert get_resp.json()["email"] == "a@example.com"
    if spoof in ("body", "all"):
        assert spoof_resp.status_code == 422
    assert patch_resp.status_code == 200
    assert patch_resp.json()["id"] == str(user_a.user_id)
    assert patch_resp.json()["display_name"] == name.strip()
    assert deact_resp.json()["id"] == str(user_a.user_id)
    assert deact_resp.json()["deactivation_requested"] is True

    # The database only ever saw user A: claims, profile creation, and rate counters.
    assert set(store.claim_subs) == {user_a.user_id}
    assert set(store.ensure_ids) == {user_a.user_id}
    assert {uid for uid, _ in counters.hits} == {user_a.user_id}
    # User B's profile is untouched; A's profile carries the edits.
    assert store.rows[user_b.user_id]["display_name"] == "Bob"
    assert store.rows[user_b.user_id]["deactivation_requested_at"] is None
    assert store.rows[user_a.user_id]["display_name"] == name.strip()
