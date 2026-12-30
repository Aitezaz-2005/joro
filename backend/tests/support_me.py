"""Helpers for HTTP tests of the `/api/v1/me` routes (spec 03, task 5.11).

Builds the real FastAPI app with a real `TokenVerifier` (HS256, injected clock-free), an
in-memory counter store, and either a fake database session factory or a real one.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self
from uuid import UUID, uuid4

import httpx
import jwt
from fastapi import FastAPI

from app.auth.verifier import TokenVerifier
from app.core.settings import Settings, load_settings
from app.factory import create_app

SUPABASE_URL = "https://project.example.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
HS_SECRET = "me-http-tests-hs256-secret-with-enough-length-0123456789"  # noqa: S105
OTHER_SECRET = "me-http-tests-other-secret-with-enough-length-9876543210"  # noqa: S105

ENV = {
    "ENVIRONMENT": "test",
    "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
    "ALLOWED_ORIGINS": "http://localhost:5173",
    "SUPABASE_URL": SUPABASE_URL,
    "JWT_ALGORITHMS": "HS256",
    "SUPABASE_JWT_SECRET": HS_SECRET,
}


def make_settings(**overrides: str) -> Settings:
    return load_settings({**ENV, **overrides})


def make_claims(user_id: UUID, email: str | None = None, **overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": "authenticated",
        "sub": str(user_id),
        "role": "authenticated",
        "email": email or f"{user_id.hex[:8]}@example.test",
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    return claims


def make_token(
    user_id: UUID, *, email: str | None = None, secret: str = HS_SECRET, **overrides: Any
) -> str:
    return jwt.encode(make_claims(user_id, email, **overrides), secret, algorithm="HS256")


def auth_header(user_id: UUID, **overrides: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user_id, **overrides)}"}


class _NoKeys:
    async def get(self, kid: str) -> dict[str, Any] | None:
        return None


class MemoryCounterStore:
    """Counts hits per (user, route) in the current 60 second window."""

    def __init__(self) -> None:
        self.counts: dict[tuple[UUID, str, int], int] = {}

    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        store_now = datetime.now(UTC)
        start = int(store_now.timestamp()) // 60 * 60
        key = (user_id, route, start)
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key], datetime.fromtimestamp(start, UTC), store_now


class MemoryPublicCounterStore:
    """Counts hits per (hashed key, route) in the current 60 second window (spec 09)."""

    def __init__(self) -> None:
        self.counts: dict[tuple[str, str, int], int] = {}

    async def hit(self, key: str, route: str) -> tuple[int, datetime, datetime]:
        store_now = datetime.now(UTC)
        start = int(store_now.timestamp()) // 60 * 60
        k = (key, route, start)
        self.counts[k] = self.counts.get(k, 0) + 1
        return self.counts[k], datetime.fromtimestamp(start, UTC), store_now


class FailingCounterStore:
    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        raise RuntimeError("counter store down")


class FakeDb:
    """In-memory profiles table that mimics the repository SQL under RLS.

    Each statement only sees the row of the user set through `request.jwt.claims`.
    """

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict[str, Any]] = {}

    def add(self, user_id: UUID, display_name: str = "Existing", status: str = "active") -> None:
        self.profiles[user_id] = {
            "id": user_id,
            "display_name": display_name,
            "status": status,
            "deactivation_requested_at": None,
            "created_at": datetime.now(UTC),
            "email_verified": True,
        }

    def session_factory(self) -> _FakeFactory:
        return _FakeFactory(self)


class _Result:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    def mappings(self) -> Self:
        return self

    def first(self) -> dict[str, Any] | None:
        return dict(self._row) if self._row is not None else None


class _Tx:
    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class _FakeSession:
    def __init__(self, db: FakeDb) -> None:
        self._db = db
        self._sub: UUID | None = None

    def begin(self) -> _Tx:
        return _Tx()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> Any:
        sql = str(statement)
        params = params or {}
        if "SET LOCAL ROLE" in sql:
            return None
        if "set_config" in sql:
            import json

            self._sub = UUID(json.loads(params["claims"])["sub"])
            return None
        await asyncio.sleep(0)  # yield so concurrent requests interleave
        profiles = self._db.profiles
        if sql.startswith("INSERT INTO profiles"):
            sub = params["sub"]
            assert sub == self._sub  # RLS: insert only with own id
            if sub not in profiles:
                self._db.add(sub, params["default_name"])
            return None
        assert self._sub is not None
        row = profiles.get(self._sub)
        if row is not None:
            if "SET display_name" in sql:
                row["display_name"] = params["name"]
            elif (
                "COALESCE(deactivation_requested_at" in sql
                and row["deactivation_requested_at"] is None
            ):
                row["deactivation_requested_at"] = datetime.now(UTC)
        return _Result(row)


class _FakeFactory:
    def __init__(self, db: FakeDb) -> None:
        self._db = db

    def __call__(self) -> _FakeSession:
        return _FakeSession(self._db)


def build_app(
    settings: Settings,
    session_factory: Any,
    counter_store: Any | None = None,
    public_counter_store: Any | None = None,
) -> FastAPI:
    verifier = TokenVerifier(settings, _NoKeys())
    return create_app(
        settings,
        session_factory=session_factory,
        token_verifier=verifier,
        counter_store=counter_store if counter_store is not None else MemoryCounterStore(),
        public_counter_store=(
            public_counter_store if public_counter_store is not None else MemoryPublicCounterStore()
        ),
    )


def client_for(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def new_user() -> UUID:
    return uuid4()
