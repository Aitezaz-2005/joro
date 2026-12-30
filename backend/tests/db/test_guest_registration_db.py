"""Database tests for migration 20250101000500 (spec 09-core-flow-live, tasks 1 and 2).

Constraints, indexes, forced RLS, grants, the Check-in Staff template, the public rate-limit
store, and the guest functions called directly. Requires ``JORO_TEST_DATABASE_URL``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.events.tokens import generate_token, hash_token
from app.ratelimit.public import PostgresPublicCounterStore, rate_key
from tests.api.events_support import insert_registration, make_event
from tests.db_support import DB_URL, requires_db, sqlalchemy_url
from tests.support_org import Api, open_api

pytestmark = requires_db

MIGRATION = "20250101000500_guest_registration_dashboard.sql"


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    assert DB_URL is not None
    async with open_api() as instance:
        yield instance


async def _as_public(conn: asyncpg.Connection, sql: str, *args: object) -> list[asyncpg.Record]:
    """Run ``sql`` as app_authenticated with empty claims (the public session)."""
    async with conn.transaction():
        await conn.execute("SET LOCAL ROLE app_authenticated")
        await conn.execute("SELECT set_config('request.jwt.claims', '{}', true)")
        return list(await conn.fetch(sql, *args))


# ---- schema -----------------------------------------------------------------------------


async def test_new_columns_and_indexes_exist(api: Api) -> None:
    cols = {
        r["column_name"]: r["is_nullable"]
        for r in await api.conn.fetch(
            "SELECT column_name, is_nullable FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = 'event_registrations'"
        )
    }
    assert cols["attendee_name"] == "YES"
    assert cols["attendee_email_lower"] == "YES"
    assert cols["user_id"] == "YES"
    indexes = {
        r["indexname"]
        for r in await api.conn.fetch(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
            " AND tablename = 'event_registrations'"
        )
    }
    assert "event_registrations_active_guest_email_key" in indexes
    assert "event_registrations_active_user_key" in indexes


async def test_rate_limit_table_has_forced_rls_and_no_api_grant(api: Api) -> None:
    row = await api.conn.fetchrow(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
        " WHERE oid = 'public.public_registration_rate_limits'::regclass"
    )
    assert row["relrowsecurity"] and row["relforcerowsecurity"]
    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        allowed = await api.conn.fetchval(
            "SELECT has_table_privilege('app_authenticated',"
            " 'public.public_registration_rate_limits', $1)",
            privilege,
        )
        assert allowed is False, privilege


async def test_event_registrations_rls_still_forced(api: Api) -> None:
    forced = await api.conn.fetchval(
        "SELECT relforcerowsecurity FROM pg_class"
        " WHERE oid = 'public.event_registrations'::regclass"
    )
    assert forced is True


async def test_system_audit_writer_is_not_granted_to_api_roles(api: Api) -> None:
    for role in ("app_authenticated", "anon", "authenticated"):
        allowed = await api.conn.fetchval(
            "SELECT has_function_privilege($1,"
            " 'audit.append_system(text, uuid, text, uuid, uuid, jsonb)', 'EXECUTE')",
            role,
        )
        assert allowed is False, role


# ---- identity constraint ----------------------------------------------------------------


async def test_identity_constraint_rejects_neither_and_both(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    base = (
        "INSERT INTO public.event_registrations (organization_id, event_id, ticket_type_id,"
        " user_id, status, price_minor_snapshot, currency, attendee_name, attendee_email_lower)"
        " VALUES ($1, $2, $3, $4, 'pending_payment', 0, 'PKR', $5, $6)"
    )
    with pytest.raises(asyncpg.CheckViolationError):
        await api.conn.execute(base, org.id, fx.event_id, fx.ticket_type_id, None, None, None)
    with pytest.raises(asyncpg.CheckViolationError):
        await api.conn.execute(
            base, org.id, fx.event_id, fx.ticket_type_id, org.owner.user_id, "Both", "b@x.test"
        )
    with pytest.raises(asyncpg.CheckViolationError):
        await api.conn.execute(
            base, org.id, fx.event_id, fx.ticket_type_id, None, "Upper", "Upper@X.test"
        )


async def test_guest_email_unique_per_event_case_insensitive(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    sql = (
        "INSERT INTO public.event_registrations (organization_id, event_id, ticket_type_id,"
        " user_id, status, price_minor_snapshot, currency, attendee_name, attendee_email_lower)"
        " VALUES ($1, $2, $3, NULL, 'pending_payment', 0, 'PKR', 'Guest', $4)"
    )
    await api.conn.execute(sql, org.id, fx.event_id, fx.ticket_type_id, "same@x.test")
    with pytest.raises(asyncpg.UniqueViolationError):
        await api.conn.execute(sql, org.id, fx.event_id, fx.ticket_type_id, "same@x.test")


# ---- Check-in Staff template ------------------------------------------------------------


async def _template_codes(api: Api, org_id: object, key: str) -> set[str]:
    rows = await api.conn.fetch(
        "SELECT p.code FROM public.organization_roles r"
        " JOIN public.role_permissions rp ON rp.role_id = r.id"
        " JOIN public.permissions p ON p.id = rp.permission_id"
        " WHERE r.organization_id = $1 AND r.template_key = $2",
        org_id,
        key,
    )
    return {r["code"] for r in rows}


async def test_check_in_staff_template_seeded_for_new_organization(api: Api) -> None:
    org = await api.org()
    assert await _template_codes(api, org.id, "check_in_staff") == {
        "attendance.scan",
        "attendance.view",
    }
    name = await api.conn.fetchval(
        "SELECT name FROM public.organization_roles"
        " WHERE organization_id = $1 AND template_key = 'check_in_staff'",
        org.id,
    )
    assert name == "Check-in Staff"


async def test_check_in_staff_template_backfill_is_idempotent(api: Api) -> None:
    org = await api.org()
    await api.conn.execute("SELECT app.seed_role_templates($1)", org.id)
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.organization_roles"
        " WHERE organization_id = $1 AND template_key = 'check_in_staff'",
        org.id,
    )
    assert count == 1


# ---- functions under the public session -------------------------------------------------


async def test_register_guest_function_stores_name_email_and_hash(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    token = generate_token()
    rows = await _as_public(
        api.conn,
        "SELECT * FROM app.register_guest($1, $2, ' Guest  One ', ' MiXed@Example.Test ', $3,"
        " NULL)",
        org.slug,
        fx.event_id,
        hash_token(token),
    )
    reg = await api.conn.fetchrow(
        "SELECT * FROM public.event_registrations WHERE id = $1", rows[0]["registration_id"]
    )
    assert reg["user_id"] is None
    assert reg["attendee_name"] == "Guest  One"
    assert reg["attendee_email_lower"] == "mixed@example.test"
    assert reg["ticket_token_hash"] == hash_token(token)
    assert token not in str(dict(reg))
    audit = await api.conn.fetch(
        "SELECT actor_type, actor_user_id, metadata::text AS m FROM public.audit_logs"
        " WHERE target_id = $1",
        reg["id"],
    )
    assert {a["actor_type"] for a in audit} == {"system"}
    assert all(a["actor_user_id"] is None for a in audit)
    assert all("mixed@example.test" not in a["m"] and token not in a["m"] for a in audit)


async def test_public_session_cannot_read_guest_rows_directly(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    await _as_public(
        api.conn,
        "SELECT * FROM app.register_guest($1, $2, 'Guest', $3, $4, NULL)",
        org.slug,
        fx.event_id,
        f"g{uuid4().hex[:8]}@x.test",
        hash_token(generate_token()),
    )
    rows = await _as_public(
        api.conn, "SELECT id FROM public.event_registrations WHERE event_id = $1", fx.event_id
    )
    assert rows == []


async def test_public_get_ticket_hides_email_and_requires_exact_hash(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    reg_id, _user, token = await insert_registration(api, fx)
    assert token is not None
    rows = await _as_public(api.conn, "SELECT * FROM app.public_get_ticket($1)", hash_token(token))
    assert len(rows) == 1 and rows[0]["registration_id"] == reg_id
    assert "email" not in " ".join(rows[0].keys())
    assert await _as_public(api.conn, "SELECT * FROM app.public_get_ticket($1)", "0" * 64) == []
    assert await _as_public(api.conn, "SELECT * FROM app.public_get_ticket($1)", "bad") == []


# ---- PostgreSQL public counter store ----------------------------------------------------


async def test_postgres_public_counter_store_counts_hashed_keys_only(api: Api) -> None:
    engine = create_async_engine(sqlalchemy_url(), connect_args={"statement_cache_size": 0})
    try:
        store = PostgresPublicCounterStore(async_sessionmaker(engine, expire_on_commit=False))
        raw = f"203.0.113.{uuid4().int % 250}-{uuid4().hex[:6]}"
        key = rate_key("ip", raw)
        first, _, _ = await store.hit(key, "public.register")
        second, _, _ = await store.hit(key, "public.register")
        other, _, _ = await store.hit(rate_key("ip", raw + "x"), "public.register")
        assert (first, second, other) == (1, 2, 1)
        stored = await api.conn.fetch(
            "SELECT rate_key FROM public.public_registration_rate_limits WHERE rate_key = $1",
            key,
        )
        assert stored and all(raw not in r["rate_key"] for r in stored)
        assert len(key) == len("ip:") + 64
    finally:
        await engine.dispose()


async def test_rate_limit_function_rejects_a_raw_key(api: Api) -> None:
    with pytest.raises(asyncpg.RaiseError):
        await _as_public(
            api.conn, "SELECT * FROM app.hit_public_rate_limit($1, 'x', 60)", "ip:203.0.113.1"
        )


NEW_API_FUNCTIONS = {
    "hit_public_rate_limit",
    "register_guest",
    "cancel_guest_registration",
    "public_get_ticket",
    "public_search_events",
    "organization_dashboard",
    "export_event_registrations",
}


async def test_new_functions_execute_only_for_app_authenticated(api: Api) -> None:
    rows = await api.conn.fetch(
        "SELECT p.oid, p.oid::regprocedure::text AS sig, p.proname, p.proacl IS NULL AS no_acl"
        " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'app' AND p.proname = ANY($1::text[])",
        sorted(NEW_API_FUNCTIONS),
    )
    assert {r["proname"] for r in rows} == NEW_API_FUNCTIONS
    for r in rows:
        assert not r["no_acl"], r["sig"]
        for role in ("anon", "authenticated"):
            assert not await api.conn.fetchval(
                "SELECT has_function_privilege($1, $2::oid, 'EXECUTE')", role, r["oid"]
            ), (role, r["sig"])
        assert await api.conn.fetchval(
            "SELECT has_function_privilege('app_authenticated', $1::oid, 'EXECUTE')", r["oid"]
        ), r["sig"]
        public = await api.conn.fetchval(
            "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a"
            " WHERE p.oid = $1 AND a.grantee = 0",
            r["oid"],
        )
        assert public == 0, r["sig"]


def test_migration_has_a_rollback_note() -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "supabase" / "migrations" / MIGRATION
    head = path.read_text(encoding="utf-8")[:4000]
    assert "ROLLBACK NOTE" in head
    assert "public_registration_rate_limits" in head
