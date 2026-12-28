"""Database tests for the profiles migration (RLS, privileges, constraints).

Spec 03-authentication-profiles, task 3.3.
Requirements: 5.1, 5.2, 5.3, 8.2, 8.3, 8.4, 8.5, 17.9.

These tests need a real PostgreSQL with the Supabase `auth` schema and the migration
`supabase/migrations/20250101000100_profiles_auth.sql` applied (for example the local
Supabase stack after `supabase start` or `supabase db reset`). They skip when
`JORO_TEST_DATABASE_URL` is not set.

Run:
    $env:JORO_TEST_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
    cd backend; uv run pytest tests/integration/test_profiles_rls_db.py

The URL is a plain libpq/asyncpg URL (no `+asyncpg`) for a role that can insert into
`auth.users` and `SET ROLE app_authenticated` (the local `postgres` role). Every test runs in
one transaction that is rolled back, so no data persists.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator

import asyncpg  # type: ignore[import-untyped]
import pytest

from tests.db_support import DB_URL  # refuses Supabase-hosted and non-local URLs

pytestmark = pytest.mark.skipif(
    not DB_URL, reason="JORO_TEST_DATABASE_URL is not set; database tests skipped"
)

TABLES = ("profiles", "rate_limit_counters")
ALL_TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


class World:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn
        self.a = uuid.uuid4()
        self.b = uuid.uuid4()
        self.c = uuid.uuid4()  # user without a profile row

    async def act_as(self, user_id: uuid.UUID) -> None:
        await self.conn.execute("SET LOCAL ROLE app_authenticated")
        await self.conn.execute(
            "SELECT set_config('request.jwt.claims', $1, true)",
            json.dumps({"sub": str(user_id), "role": "authenticated"}),
        )

    async def reset(self) -> None:
        await self.conn.execute("RESET ROLE")


@pytest.fixture
async def world() -> AsyncIterator[World]:
    assert DB_URL is not None
    conn = await asyncpg.connect(DB_URL, statement_cache_size=0)
    tx = conn.transaction()
    await tx.start()
    try:
        w = World(conn)
        for uid in (w.a, w.b, w.c):
            await conn.execute(
                "INSERT INTO auth.users (id, email) VALUES ($1, $2)", uid, f"{uid}@example.test"
            )
        await conn.execute(
            "INSERT INTO public.profiles (id, display_name) VALUES ($1, 'Alice'), ($2, 'Bob')",
            w.a,
            w.b,
        )
        yield w
    finally:
        await tx.rollback()
        await conn.close()


async def _denied(world: World, sql: str, *args: object) -> None:
    """Assert the statement fails with insufficient_privilege (column grant or RLS check)."""
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with world.conn.transaction():  # savepoint keeps the outer transaction usable
            await world.conn.execute(sql, *args)


async def test_select_returns_only_own_row(world: World) -> None:
    await world.act_as(world.a)
    rows = await world.conn.fetch("SELECT id FROM public.profiles")
    assert [r["id"] for r in rows] == [world.a]
    other = await world.conn.fetch("SELECT id FROM public.profiles WHERE id = $1", world.b)
    assert other == []


async def test_update_of_other_user_affects_zero_rows(world: World) -> None:
    await world.act_as(world.a)
    result = await world.conn.execute(
        "UPDATE public.profiles SET display_name = 'Hacked' WHERE id = $1", world.b
    )
    assert result == "UPDATE 0"
    await world.reset()
    name = await world.conn.fetchval(
        "SELECT display_name FROM public.profiles WHERE id = $1", world.b
    )
    assert name == "Bob"


async def test_update_own_display_name_succeeds(world: World) -> None:
    await world.act_as(world.a)
    result = await world.conn.execute(
        "UPDATE public.profiles SET display_name = 'Alice 2' WHERE id = $1", world.a
    )
    assert result == "UPDATE 1"


async def test_cannot_update_status(world: World) -> None:
    await world.act_as(world.a)
    await _denied(world, "UPDATE public.profiles SET status = 'disabled' WHERE id = $1", world.a)


async def test_cannot_update_is_platform_admin(world: World) -> None:
    await world.act_as(world.a)
    await _denied(
        world, "UPDATE public.profiles SET is_platform_admin = true WHERE id = $1", world.a
    )


async def test_cannot_insert_with_another_id(world: World) -> None:
    # C exists in auth.users but A's claims must not create C's profile.
    await world.act_as(world.a)
    await _denied(
        world, "INSERT INTO public.profiles (id, display_name) VALUES ($1, 'Mallory')", world.c
    )


async def test_cannot_insert_disabled_status(world: World) -> None:
    await world.act_as(world.c)
    await _denied(
        world,
        "INSERT INTO public.profiles (id, display_name, status) VALUES ($1, 'Carol', 'disabled')",
        world.c,
    )


async def test_cannot_insert_admin_flag(world: World) -> None:
    await world.act_as(world.c)
    await _denied(
        world,
        "INSERT INTO public.profiles (id, display_name, is_platform_admin)"
        " VALUES ($1, 'Carol', true)",
        world.c,
    )


async def test_can_insert_own_profile_with_defaults(world: World) -> None:
    await world.act_as(world.c)
    await world.conn.execute(
        "INSERT INTO public.profiles (id, display_name) VALUES ($1, 'Carol')", world.c
    )
    row = await world.conn.fetchrow("SELECT status, is_platform_admin FROM public.profiles")
    assert row is not None
    assert (row["status"], row["is_platform_admin"]) == ("active", False)


@pytest.mark.parametrize("table", TABLES)
async def test_rls_enabled_and_forced(world: World, table: str) -> None:
    row = await world.conn.fetchrow(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = to_regclass($1)",
        f"public.{table}",
    )
    assert row is not None
    assert row["relrowsecurity"] is True
    assert row["relforcerowsecurity"] is True


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("role", ["anon", "authenticated"])
async def test_api_roles_hold_no_privileges(world: World, table: str, role: str) -> None:
    for privilege in ALL_TABLE_PRIVILEGES:
        has = await world.conn.fetchval(
            "SELECT has_table_privilege($1, $2, $3)", role, f"public.{table}", privilege
        )
        assert has is False, f"{role} holds {privilege} on {table}"
    cols = await world.conn.fetch(
        "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass($1)"
        " AND attnum > 0 AND NOT attisdropped",
        f"public.{table}",
    )
    for col in cols:
        for privilege in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
            has = await world.conn.fetchval(
                "SELECT has_column_privilege($1, $2, $3, $4)",
                role,
                f"public.{table}",
                col["attname"],
                privilege,
            )
            assert has is False, f"{role} holds {privilege} on {table}.{col['attname']}"


@pytest.mark.parametrize(
    ("name", "ok"), [("", False), ("x", True), ("x" * 80, True), ("x" * 81, False)]
)
async def test_display_name_length_constraint(world: World, name: str, ok: bool) -> None:
    await world.act_as(world.c)
    sql = "INSERT INTO public.profiles (id, display_name) VALUES ($1, $2)"
    if ok:
        await world.conn.execute(sql, world.c, name)
        return
    with pytest.raises(asyncpg.CheckViolationError):
        async with world.conn.transaction():
            await world.conn.execute(sql, world.c, name)
