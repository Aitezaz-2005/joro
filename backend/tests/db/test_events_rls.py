"""FORCE RLS, table grant, SELECT policy, and function EXECUTE tests (spec 06, task 2.5).

Requirements: 17.6, 18.1, 18.2, 18.3, 24.3, 25.1.

Runs against the shared ``joro_test`` database. Every test works inside one transaction that is
rolled back at the end, and all rows use fresh UUIDs and slugs, so parallel runs never collide and
nothing persists. Requires ``JORO_TEST_DATABASE_URL`` (see ``docs/TEST_DATABASE.md``).
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest

from tests.db_support import (
    add_membership,
    connect,
    create_organization,
    create_user,
    requires_db,
)

pytestmark = requires_db

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20250101000400_events_registration_attendance.sql"
)
EVENT_TABLES = ("events", "event_ticket_types", "event_registrations", "event_checkins")
WRITE_PRIVILEGES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE")
ROLES = ("anon", "authenticated", "app_authenticated")


# ---------------------------------------------------------------------------
# Catalog tests (read only)
# ---------------------------------------------------------------------------
@pytest.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    connection = await connect()
    try:
        yield connection
    finally:
        await connection.close()


@pytest.mark.parametrize("table", EVENT_TABLES)
async def test_rls_enabled_and_forced(conn: asyncpg.Connection, table: str) -> None:
    row = await conn.fetchrow(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = to_regclass($1)",
        f"public.{table}",
    )
    assert row is not None
    assert row["relrowsecurity"] is True
    assert row["relforcerowsecurity"] is True


@pytest.mark.parametrize("table", EVENT_TABLES)
async def test_no_write_privilege_for_any_api_role(conn: asyncpg.Connection, table: str) -> None:
    qualified = f"public.{table}"
    for role in ROLES:
        for privilege in WRITE_PRIVILEGES:
            assert not await conn.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", role, qualified, privilege
            ), f"{role} has {privilege} on {table}"
        for privilege in ("INSERT", "UPDATE"):
            assert not await conn.fetchval(
                "SELECT has_any_column_privilege($1, $2, $3)", role, qualified, privilege
            ), f"{role} has column-level {privilege} on {table}"

    # PUBLIC (grantee 0) holds nothing at table or column level.
    public_table = await conn.fetch(
        "SELECT a.privilege_type FROM pg_class c, aclexplode(c.relacl) a"
        " WHERE c.oid = to_regclass($1) AND a.grantee = 0",
        qualified,
    )
    assert public_table == []
    public_columns = await conn.fetch(
        "SELECT att.attname FROM pg_attribute att, aclexplode(att.attacl) a"
        " WHERE att.attrelid = to_regclass($1) AND att.attacl IS NOT NULL AND a.grantee = 0",
        qualified,
    )
    assert public_columns == []


@pytest.mark.parametrize("table", EVENT_TABLES)
async def test_only_app_authenticated_may_select(conn: asyncpg.Connection, table: str) -> None:
    qualified = f"public.{table}"
    assert await conn.fetchval(
        "SELECT has_table_privilege('app_authenticated', $1, 'SELECT')", qualified
    )
    for role in ("anon", "authenticated"):
        assert not await conn.fetchval(
            "SELECT has_table_privilege($1, $2, 'SELECT')", role, qualified
        )
    # app_authenticated holds SELECT and nothing else.
    held = {
        r["privilege_type"]
        for r in await conn.fetch(
            "SELECT a.privilege_type FROM pg_class c, aclexplode(c.relacl) a"
            " JOIN pg_roles r ON r.oid = a.grantee"
            " WHERE c.oid = to_regclass($1) AND r.rolname = 'app_authenticated'",
            qualified,
        )
    }
    assert held == {"SELECT"}


@pytest.mark.parametrize("table", EVENT_TABLES)
async def test_only_select_policies_exist(conn: asyncpg.Connection, table: str) -> None:
    rows = await conn.fetch(
        "SELECT cmd, roles::text[] AS roles FROM pg_policies"
        " WHERE schemaname = 'public' AND tablename = $1",
        table,
    )
    assert len(rows) == 1
    assert rows[0]["cmd"] == "SELECT"
    assert rows[0]["roles"] == ["app_authenticated"]


def _migration_function_names() -> set[str]:
    text = MIGRATION.read_text(encoding="utf-8")
    return set(re.findall(r"^CREATE FUNCTION app\.(\w+)\(", text, flags=re.MULTILINE))


async def test_function_execute_is_limited_to_app_authenticated(conn: asyncpg.Connection) -> None:
    names = _migration_function_names()
    assert len(names) == 30  # 12 guard trigger functions + 18 API functions
    rows = await conn.fetch(
        "SELECT p.oid, p.oid::regprocedure::text AS signature, p.proname,"
        " p.prorettype = 'trigger'::regtype AS is_trigger, p.proacl IS NULL AS acl_is_null"
        " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'app' AND p.proname = ANY($1::text[])",
        sorted(names),
    )
    assert {r["proname"] for r in rows} == names, "a migration function is missing from the catalog"

    api = [r for r in rows if not r["is_trigger"]]
    triggers = [r for r in rows if r["is_trigger"]]
    # Spec 09 adds a seven-argument overload of list_event_registrations, so names are
    # counted, and every overload still goes through the checks below.
    assert len({r["proname"] for r in api}) == 18
    assert len(triggers) == 12

    for r in rows:
        sig = r["signature"]
        # A NULL ACL would mean the default grant to PUBLIC.
        assert not r["acl_is_null"], f"{sig} has the default PUBLIC EXECUTE"
        public = await conn.fetchval(
            "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a"
            " WHERE p.oid = $1 AND a.grantee = 0",
            r["oid"],
        )
        assert public == 0, f"{sig} is executable by PUBLIC"
        for role in ("anon", "authenticated"):
            assert not await conn.fetchval(
                "SELECT has_function_privilege($1, $2::oid, 'EXECUTE')", role, r["oid"]
            ), f"{role} can execute {sig}"
        # Only app_authenticated may hold EXECUTE, among the roles that are not the owner.
        grantees = {
            g["rolname"]
            for g in await conn.fetch(
                "SELECT ro.rolname FROM pg_proc p, aclexplode(p.proacl) a"
                " JOIN pg_roles ro ON ro.oid = a.grantee"
                " WHERE p.oid = $1 AND a.privilege_type = 'EXECUTE' AND a.grantee <> p.proowner",
                r["oid"],
            )
        }
        if r["is_trigger"]:
            assert not await conn.fetchval(
                "SELECT has_function_privilege('app_authenticated', $1::oid, 'EXECUTE')", r["oid"]
            ), f"app_authenticated can execute trigger function {sig}"
            assert grantees == set(), f"{sig} grants EXECUTE to {grantees}"
        else:
            assert await conn.fetchval(
                "SELECT has_function_privilege('app_authenticated', $1::oid, 'EXECUTE')", r["oid"]
            ), f"app_authenticated cannot execute {sig}"
            assert grantees == {"app_authenticated"}, f"{sig} grants EXECUTE to {grantees}"


# ---------------------------------------------------------------------------
# SELECT policy results per persona (rolled-back fixture)
# ---------------------------------------------------------------------------
@dataclass
class Fixture:
    conn: asyncpg.Connection
    org_a: UUID
    org_b: UUID
    users: dict[str, UUID]
    ids: dict[str, dict[str, UUID]]  # table key -> label -> id

    async def read(
        self, persona: str | None, claims: dict[str, object] | None = None
    ) -> dict[str, set[UUID]]:
        """Rows of the four tables (restricted to the fixture organizations) as a persona."""
        payload: dict[str, object] = (
            claims if claims is not None else {"sub": str(self.users[persona])}  # type: ignore[index]
        )
        await self.conn.execute("SET LOCAL ROLE app_authenticated")
        try:
            await self.conn.execute(
                "SELECT set_config('request.jwt.claims', $1, true)", json.dumps(payload)
            )
            result: dict[str, set[UUID]] = {}
            for table in EVENT_TABLES:
                rows = await self.conn.fetch(
                    f"SELECT id FROM public.{table} WHERE organization_id = ANY($1::uuid[])",  # noqa: S608
                    [self.org_a, self.org_b],
                )
                result[table] = {r["id"] for r in rows}
            return result
        finally:
            await self.conn.execute("RESET ROLE")

    def expect(self, **tables: list[UUID]) -> dict[str, set[UUID]]:
        return {table: set(tables.get(table, [])) for table in EVENT_TABLES}


async def _role_with(
    conn: asyncpg.Connection, org: UUID, owner: UUID, member: UUID, code: str
) -> None:
    """Give an active member a custom role holding exactly one permission code."""
    role_id = await conn.fetchval(
        "INSERT INTO public.organization_roles (organization_id, name, created_by)"
        " VALUES ($1, $2, $3) RETURNING id",
        org,
        f"r{uuid4().hex[:12]}",
        owner,
    )
    await conn.execute(
        "INSERT INTO public.role_permissions (organization_id, role_id, permission_id)"
        " SELECT $1, $2, id FROM public.permissions WHERE code = $3",
        org,
        role_id,
        code,
    )
    await conn.execute(
        "INSERT INTO public.membership_roles (organization_id, membership_id, role_id, assigned_by)"
        " SELECT $1, m.id, $2, $4 FROM public.organization_memberships m"
        " WHERE m.organization_id = $1 AND m.user_id = $3",
        org,
        role_id,
        member,
        owner,
    )


async def _event(
    conn: asyncpg.Connection, org: UUID, creator: UUID, status: str
) -> tuple[UUID, UUID]:
    """An online event with one ticket type. Returns (event id, ticket type id)."""
    event_id: UUID = await conn.fetchval(
        "INSERT INTO public.events (organization_id, title, format, cost_designation, starts_at,"
        " ends_at, registration_opens_at, registration_closes_at, online_url, status,"
        " published_at, created_by) VALUES ($1, 'RLS Fixture Event', 'online', 'free',"
        " now() + interval '2 days', now() + interval '3 days', now(),"
        " now() + interval '2 days', 'https://example.test/e', $2::text,"
        " CASE WHEN $2::text = 'published' THEN now() END, $3)"
        " RETURNING id",
        org,
        status,
        creator,
    )
    ticket_id: UUID = await conn.fetchval(
        "INSERT INTO public.event_ticket_types (organization_id, event_id, name, price_minor,"
        " currency, capacity, sales_open_at, sales_close_at)"
        " VALUES ($1, $2, 'General', 0, 'PKR', 10, now(), now() + interval '2 days')"
        " RETURNING id",
        org,
        event_id,
    )
    return event_id, ticket_id


async def _registration(
    conn: asyncpg.Connection, org: UUID, event_id: UUID, ticket_id: UUID, user: UUID
) -> UUID:
    reg_id: UUID = await conn.fetchval(
        "INSERT INTO public.event_registrations (organization_id, event_id, ticket_type_id,"
        " user_id, status, price_minor_snapshot, currency, ticket_token_hash)"
        " VALUES ($1, $2, $3, $4, 'confirmed', 0, 'PKR', $5) RETURNING id",
        org,
        event_id,
        ticket_id,
        user,
        uuid4().hex + uuid4().hex,
    )
    return reg_id


@pytest.fixture
async def fx() -> AsyncIterator[Fixture]:
    conn = await connect()
    tx = conn.transaction()
    await tx.start()
    try:
        names = (
            "owner_a",
            "member",
            "manager",
            "registrant",
            "member2",
            "reg_viewer",
            "scanner",
            "att_viewer",
            "non_member",
            "owner_b",
            "member_b",
        )
        users = {n: await create_user(conn, display_name=n) for n in names}
        org_a = await create_organization(conn, users["owner_a"])
        org_b = await create_organization(conn, users["owner_b"])
        for n in (
            "member",
            "manager",
            "registrant",
            "member2",
            "reg_viewer",
            "scanner",
            "att_viewer",
        ):
            await add_membership(conn, org_a, users[n])
        await add_membership(conn, org_b, users["member_b"])
        owner_a = users["owner_a"]
        for persona, code in (
            ("manager", "events.manage"),
            ("reg_viewer", "registrations.view"),
            ("scanner", "attendance.scan"),
            ("att_viewer", "attendance.view"),
        ):
            await _role_with(conn, org_a, owner_a, users[persona], code)

        pub_a, tt_pub_a = await _event(conn, org_a, owner_a, "published")
        draft_a, tt_draft_a = await _event(conn, org_a, owner_a, "draft")
        pub_b, tt_pub_b = await _event(conn, org_b, users["owner_b"], "published")
        reg_1 = await _registration(conn, org_a, pub_a, tt_pub_a, users["registrant"])
        reg_2 = await _registration(conn, org_a, pub_a, tt_pub_a, users["member2"])
        reg_b = await _registration(conn, org_b, pub_b, tt_pub_b, users["member_b"])
        chk_1 = await conn.fetchval(
            "INSERT INTO public.event_checkins (organization_id, event_id, registration_id,"
            " method, checked_in_by) VALUES ($1, $2, $3, 'manual', $4) RETURNING id",
            org_a,
            pub_a,
            reg_1,
            owner_a,
        )
        chk_b = await conn.fetchval(
            "INSERT INTO public.event_checkins (organization_id, event_id, registration_id,"
            " method, checked_in_by) VALUES ($1, $2, $3, 'manual', $4) RETURNING id",
            org_b,
            pub_b,
            reg_b,
            users["owner_b"],
        )
        ids = {
            "events": {"pub_a": pub_a, "draft_a": draft_a, "pub_b": pub_b},
            "event_ticket_types": {"pub_a": tt_pub_a, "draft_a": tt_draft_a, "pub_b": tt_pub_b},
            "event_registrations": {"reg_1": reg_1, "reg_2": reg_2, "reg_b": reg_b},
            "event_checkins": {"chk_1": chk_1, "chk_b": chk_b},
        }
        yield Fixture(conn, org_a, org_b, users, ids)
    finally:
        await tx.rollback()
        await conn.close()


async def test_fixture_rows_exist_for_the_owner_connection(fx: Fixture) -> None:
    """Sanity check: the rolled-back data is visible to the migration owner."""
    for table, labels in fx.ids.items():
        count = await fx.conn.fetchval(
            f"SELECT count(*) FROM public.{table} WHERE id = ANY($1::uuid[])",  # noqa: S608
            list(labels.values()),
        )
        assert count == len(labels)


async def test_owner_sees_everything_in_own_organization_only(fx: Fixture) -> None:
    i = fx.ids
    got = await fx.read("owner_a")
    assert got == fx.expect(
        events=[i["events"]["pub_a"], i["events"]["draft_a"]],
        event_ticket_types=[
            i["event_ticket_types"]["pub_a"],
            i["event_ticket_types"]["draft_a"],
        ],
        event_registrations=[i["event_registrations"]["reg_1"], i["event_registrations"]["reg_2"]],
        event_checkins=[i["event_checkins"]["chk_1"]],
    )


async def test_plain_member_sees_published_events_only(fx: Fixture) -> None:
    i = fx.ids
    got = await fx.read("member")
    assert got == fx.expect(
        events=[i["events"]["pub_a"]],
        event_ticket_types=[i["event_ticket_types"]["pub_a"]],
    )
    assert i["events"]["draft_a"] not in got["events"]
    assert i["event_ticket_types"]["draft_a"] not in got["event_ticket_types"]


async def test_events_manage_sees_drafts_but_not_other_registrations(fx: Fixture) -> None:
    i = fx.ids
    got = await fx.read("manager")
    assert got == fx.expect(
        events=[i["events"]["pub_a"], i["events"]["draft_a"]],
        event_ticket_types=[
            i["event_ticket_types"]["pub_a"],
            i["event_ticket_types"]["draft_a"],
        ],
    )


async def test_registrant_sees_own_registration_and_check_in(fx: Fixture) -> None:
    i = fx.ids
    got = await fx.read("registrant")
    assert got == fx.expect(
        events=[i["events"]["pub_a"]],
        event_ticket_types=[i["event_ticket_types"]["pub_a"]],
        event_registrations=[i["event_registrations"]["reg_1"]],
        event_checkins=[i["event_checkins"]["chk_1"]],
    )
    # A registrant without a check-in sees only the own registration.
    got2 = await fx.read("member2")
    assert got2 == fx.expect(
        events=[i["events"]["pub_a"]],
        event_ticket_types=[i["event_ticket_types"]["pub_a"]],
        event_registrations=[i["event_registrations"]["reg_2"]],
    )


async def test_registrations_view_sees_all_registrations_in_organization(fx: Fixture) -> None:
    i = fx.ids
    got = await fx.read("reg_viewer")
    assert got == fx.expect(
        events=[i["events"]["pub_a"]],
        event_ticket_types=[i["event_ticket_types"]["pub_a"]],
        event_registrations=[i["event_registrations"]["reg_1"], i["event_registrations"]["reg_2"]],
    )


@pytest.mark.parametrize("persona", ["scanner", "att_viewer"])
async def test_attendance_permissions_see_check_ins_only(fx: Fixture, persona: str) -> None:
    i = fx.ids
    got = await fx.read(persona)
    assert got == fx.expect(
        events=[i["events"]["pub_a"]],
        event_ticket_types=[i["event_ticket_types"]["pub_a"]],
        event_checkins=[i["event_checkins"]["chk_1"]],
    )
    assert got["event_registrations"] == set()


async def test_non_member_sees_nothing(fx: Fixture) -> None:
    assert await fx.read("non_member") == fx.expect()


async def test_other_organization_sees_only_its_own_rows(fx: Fixture) -> None:
    i = fx.ids
    expected_b = fx.expect(
        events=[i["events"]["pub_b"]],
        event_ticket_types=[i["event_ticket_types"]["pub_b"]],
        event_registrations=[i["event_registrations"]["reg_b"]],
        event_checkins=[i["event_checkins"]["chk_b"]],
    )
    assert await fx.read("owner_b") == expected_b
    # An ordinary member of the other organization sees its own registration and check-in.
    assert await fx.read("member_b") == expected_b


async def test_request_without_claims_reads_zero_rows(fx: Fixture) -> None:
    """Empty claims (as app/db/rls.py sets for an unauthenticated request) match nothing."""
    await fx.conn.execute("SET LOCAL ROLE app_authenticated")
    try:
        await fx.conn.execute("SELECT set_config('request.jwt.claims', '{}', true)")
        for table in EVENT_TABLES:
            count = await fx.conn.fetchval(f"SELECT count(*) FROM public.{table}")  # noqa: S608
            assert count == 0, f"{table} returned rows without claims"
    finally:
        await fx.conn.execute("RESET ROLE")
    # The same claims through the helper path, for the fixture organizations.
    assert await fx.read(None, claims={}) == fx.expect()


async def test_app_authenticated_cannot_write_directly(fx: Fixture) -> None:
    """The grants, not only the policies, block writes (SAVEPOINT keeps the transaction usable)."""
    ev = fx.ids["events"]["pub_a"]
    await fx.conn.execute("SET LOCAL ROLE app_authenticated")
    try:
        await fx.conn.execute(
            "SELECT set_config('request.jwt.claims', $1, true)",
            json.dumps({"sub": str(fx.users["owner_a"])}),
        )
        for sql in (
            "UPDATE public.events SET title = 'x y z' WHERE id = $1",
            "DELETE FROM public.events WHERE id = $1",
            "INSERT INTO public.event_checkins (organization_id, event_id, registration_id,"
            " method, checked_in_by) SELECT organization_id, event_id, id, 'manual',"
            " user_id FROM public.event_registrations WHERE id = $2::uuid AND $1::uuid IS NOT NULL",
        ):
            reg = fx.ids["event_registrations"]["reg_2"]
            tx = fx.conn.transaction()
            await tx.start()
            try:
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    if "$2" in sql:
                        await fx.conn.execute(sql, ev, reg)
                    else:
                        await fx.conn.execute(sql, ev)
            finally:
                await tx.rollback()
        tx = fx.conn.transaction()
        await tx.start()
        try:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await fx.conn.execute("TRUNCATE public.event_checkins")
        finally:
            await tx.rollback()
    finally:
        await fx.conn.execute("RESET ROLE")
