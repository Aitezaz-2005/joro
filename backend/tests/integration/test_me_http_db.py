"""HTTP tests for `/api/v1/me` against a real PostgreSQL.

Spec 03-authentication-profiles, task 5.11.
Requirements: 5.5, 5.8, 10.2, 17.5, 17.8.

**Validates: Requirements 7.11 (Property 6), 9.1, 9.2, 9.4 (Property 9)**

Skips when `JORO_TEST_DATABASE_URL` is not set. Same setup as `test_profiles_rls_db.py`
(local Supabase stack with the migration applied). Unlike that file these tests commit,
because the app opens its own connections. Created users are deleted at module teardown.

Run:
    $env:JORO_TEST_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
    cd backend; uv run pytest tests/integration/test_me_http_db.py
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import asyncpg  # type: ignore[import-untyped]
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ratelimit.limiter import PostgresCounterStore
from tests.db_support import DB_URL  # refuses Supabase-hosted and non-local URLs
from tests.support_me import auth_header, build_app, client_for, make_settings, new_user

pytestmark = pytest.mark.skipif(
    not DB_URL, reason="JORO_TEST_DATABASE_URL is not set; database tests skipped"
)

ME = "/api/v1/me"
DEACTIVATE = "/api/v1/me/deactivation-request"
CREATED: list[UUID] = []


def _sqlalchemy_url() -> str:
    assert DB_URL is not None
    return DB_URL.replace("postgresql://", "postgresql+asyncpg://", 1).replace(
        "postgres://", "postgresql+asyncpg://", 1
    )


async def _admin() -> asyncpg.Connection:
    assert DB_URL is not None
    return await asyncpg.connect(DB_URL, statement_cache_size=0)


async def _create_user(user_id: UUID | None = None) -> UUID:
    uid = user_id or new_user()
    conn = await _admin()
    try:
        await conn.execute(
            "INSERT INTO auth.users (id, email) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
            uid,
            f"{uid}@example.test",
        )
    finally:
        await conn.close()
    if uid not in CREATED:
        CREATED.append(uid)
    return uid


@asynccontextmanager
async def _client(**env: str) -> AsyncIterator[Any]:
    engine = create_async_engine(_sqlalchemy_url(), connect_args={"statement_cache_size": 0})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    app = build_app(
        make_settings(RATE_LIMIT_WRITE_PER_MINUTE="1000", **env),
        factory,
        PostgresCounterStore(factory),
    )
    try:
        async with client_for(app) as client:
            yield client
    finally:
        await engine.dispose()


async def _fetch(sql: str, *args: object) -> list[Any]:
    conn = await _admin()
    try:
        rows: list[Any] = await conn.fetch(sql, *args)
        return rows
    finally:
        await conn.close()


@pytest.fixture(scope="module", autouse=True)
def _cleanup() -> Iterator[None]:
    yield
    if not DB_URL or not CREATED:
        return

    async def run() -> None:
        conn = await _admin()
        try:
            for table in ("public.rate_limit_counters",):
                await conn.execute(f"DELETE FROM {table} WHERE user_id = ANY($1)", CREATED)  # noqa: S608
            await conn.execute("DELETE FROM public.profiles WHERE id = ANY($1)", CREATED)
            await conn.execute("DELETE FROM auth.users WHERE id = ANY($1)", CREATED)
        finally:
            await conn.close()

    asyncio.run(run())


async def test_valid_token_returns_a_profile_and_creates_row() -> None:
    a = await _create_user()
    async with _client() as client:
        resp = await client.get(ME, headers=auth_header(a))
    assert resp.status_code == 200
    assert resp.json()["id"] == str(a)
    rows = await _fetch("SELECT id FROM public.profiles WHERE id = $1", a)
    assert len(rows) == 1


async def test_cross_user_read_and_edit_isolated() -> None:
    a, b = await _create_user(), await _create_user()
    async with _client() as client:
        await client.get(ME, headers=auth_header(b))
        renamed = await client.patch(ME, json={"display_name": "Bob"}, headers=auth_header(b))
        assert renamed.status_code == 200
        read = await client.get(ME, headers=auth_header(a))
        assert read.json()["id"] == str(a)
        assert read.json()["display_name"] != "Bob"
        bad = await client.patch(
            ME, json={"display_name": "Hacked", "id": str(b)}, headers=auth_header(a)
        )
        assert bad.status_code == 422
        await client.patch(ME, json={"display_name": "Alice"}, headers=auth_header(a))
    rows = await _fetch("SELECT display_name FROM public.profiles WHERE id = $1", b)
    assert rows[0]["display_name"] == "Bob"


async def test_concurrent_first_calls_create_one_profile() -> None:
    a = await _create_user()
    async with _client() as client:
        responses = await asyncio.gather(
            *(client.get(ME, headers=auth_header(a)) for _ in range(8))
        )
    assert {r.status_code for r in responses} == {200}
    rows = await _fetch("SELECT id FROM public.profiles WHERE id = $1", a)
    assert len(rows) == 1


async def test_disabled_profile_gets_403_account_disabled() -> None:
    a = await _create_user()
    async with _client() as client:
        assert (await client.get(ME, headers=auth_header(a))).status_code == 200
        conn = await _admin()
        try:
            await conn.execute("UPDATE public.profiles SET status = 'disabled' WHERE id = $1", a)
        finally:
            await conn.close()
        resp = await client.get(ME, headers=auth_header(a))
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "account_disabled"


async def test_postgres_counter_store_returns_429_with_retry_after() -> None:
    a = await _create_user()
    engine = create_async_engine(_sqlalchemy_url(), connect_args={"statement_cache_size": 0})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    app = build_app(
        make_settings(RATE_LIMIT_WRITE_PER_MINUTE="2"), factory, PostgresCounterStore(factory)
    )
    try:
        async with client_for(app) as client:
            codes = [
                (
                    await client.patch(ME, json={"display_name": "N"}, headers=auth_header(a))
                ).status_code
                for _ in range(3)
            ]
            last = await client.patch(ME, json={"display_name": "N"}, headers=auth_header(a))
    finally:
        await engine.dispose()
    assert codes[:2] == [200, 200]
    assert codes[2] == 429 or last.status_code == 429
    assert 1 <= int(last.headers["retry-after"]) <= 60


def _valid_names() -> st.SearchStrategy[str]:
    return st.text(
        alphabet=st.characters(blacklist_categories=("Cc", "Cs")), min_size=1, max_size=100
    ).filter(lambda s: 1 <= len(s.strip()) <= 80)


@settings(max_examples=15, deadline=None)
@given(name=_valid_names())
def test_property_6_display_name_round_trip_db(name: str) -> None:
    """Property 6: Display_Name round trip. **Validates: Requirements 7.11**"""

    async def run() -> None:
        a = await _create_user(_FIXED_USER)
        async with _client() as client:
            patched = await client.patch(ME, json={"display_name": name}, headers=auth_header(a))
            assert patched.status_code == 200
            fetched = await client.get(ME, headers=auth_header(a))
        assert fetched.json()["display_name"] == name.strip()
        rows = await _fetch("SELECT display_name FROM public.profiles WHERE id = $1", a)
        assert rows[0]["display_name"] == name.strip()

    asyncio.run(run())


@settings(max_examples=8, deadline=None)
@given(repeats=st.integers(min_value=1, max_value=4))
def test_property_9_deactivation_idempotent_db(repeats: int) -> None:
    """Property 9: Deactivation is idempotent. **Validates: Requirements 9.1, 9.2, 9.4**"""

    async def run() -> None:
        a = await _create_user()  # a fresh user per example
        stamps: list[Any] = []
        async with _client() as client:
            for _ in range(repeats):
                resp = await client.post(DEACTIVATE, json={}, headers=auth_header(a))
                assert resp.status_code == 200
                assert resp.json()["deactivation_requested"] is True
                rows = await _fetch(
                    "SELECT deactivation_requested_at, status FROM public.profiles WHERE id = $1",
                    a,
                )
                assert rows[0]["status"] == "active"
                stamps.append(rows[0]["deactivation_requested_at"])
        assert stamps[0] is not None
        assert all(stamp == stamps[0] for stamp in stamps)

    asyncio.run(run())


_FIXED_USER = new_user()
