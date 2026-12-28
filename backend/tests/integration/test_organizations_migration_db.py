"""Database tests for the organization tenancy migration: constraints, triggers, RLS, privileges.

Spec 04-organization-tenancy, tasks 1.2 and 1.3.
Requirements: 2.3 to 2.12, 10.1, 10.9, 10.10, 10.12, 12.5, 13.3, 15.7, 15.8.

Needs a separate local or test PostgreSQL with both migrations applied, see
``docs/TEST_DATABASE.md``. Skips when ``JORO_TEST_DATABASE_URL`` is not set.

Most tests run in one transaction that is rolled back, so they leave nothing behind. They
see rows committed by other tests, so every query filters on the ids created here.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from itertools import product
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.db_support import (
    DB_URL,
    add_membership,
    category_id,
    connect,
    create_organization,
    create_user,
    requires_db,
    unique_slug,
)

pytestmark = requires_db

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20250101000200_organizations_tenancy.sql"
)
STATUSES = ("pending", "approved", "rejected", "suspended")
ALLOWED_PAIRS = {
    ("pending", "approved"),
    ("pending", "rejected"),
    ("approved", "suspended"),
    ("suspended", "approved"),
}
TENANT_TABLES = (
    "organization_categories",
    "organizations",
    "organization_memberships",
    "audit_logs",
)
FORBIDDEN_AUDIT_KEYS = ("token", "password", "secret", "signed_url", "authorization")


class World:
    """One rolled-back transaction with two approved organizations and every persona."""

    conn: asyncpg.Connection
    admin: UUID
    owner_a: UUID
    member_a: UUID
    pending_a: UUID
    suspended_a: UUID
    owner_b: UUID
    outsider: UUID
    org_a: UUID
    org_b: UUID

    async def act_as(self, user_id: UUID | None, **claims: Any) -> None:
        await self.conn.execute("SET LOCAL ROLE app_authenticated")
        payload: dict[str, Any] = {"role": "authenticated", **claims}
        if user_id is not None:
            payload["sub"] = str(user_id)
        await self.conn.execute(
            "SELECT set_config('request.jwt.claims', $1, true)", json.dumps(payload)
        )

    async def reset(self) -> None:
        await self.conn.execute("RESET ROLE")

    async def denied(self, sql: str, *args: object) -> None:
        """The statement must fail with insufficient_privilege (grant, RLS check, or guard)."""
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with self.conn.transaction():
                await self.conn.execute(sql, *args)

    async def rejected(
        self, exc: type[BaseException] | tuple[type[BaseException], ...], sql: str, *args: object
    ) -> None:
        with pytest.raises(exc):
            async with self.conn.transaction():
                await self.conn.execute(sql, *args)

    async def ids(self, sql: str, *args: object) -> set[UUID]:
        return {r[0] for r in await self.conn.fetch(sql, *args)}

    async def new_org(self, owner: UUID, status: str = "approved") -> UUID:
        return await create_organization(self.conn, owner, status=status)


@pytest.fixture
async def world() -> AsyncIterator[World]:
    conn = await connect()
    tx = conn.transaction()
    await tx.start()
    try:
        w = World()
        w.conn = conn
        w.admin = await create_user(conn, admin=True)
        w.owner_a = await create_user(conn)
        w.member_a = await create_user(conn)
        w.pending_a = await create_user(conn)
        w.suspended_a = await create_user(conn)
        w.owner_b = await create_user(conn)
        w.outsider = await create_user(conn)
        w.org_a = await create_organization(conn, w.owner_a, name="Organization A")
        w.org_b = await create_organization(conn, w.owner_b, name="Organization B")
        await add_membership(conn, w.org_a, w.member_a, "active")
        await add_membership(conn, w.org_a, w.pending_a, "pending")
        await add_membership(conn, w.org_a, w.suspended_a, "suspended")
        for org, owner in ((w.org_a, w.owner_a), (w.org_b, w.owner_b)):
            await conn.execute(
                "INSERT INTO public.audit_logs (organization_id, actor_user_id, actor_type,"
                " action, target_type, target_id) VALUES ($1, $2, 'user', 'organization.registered',"
                " 'organization', $1)",
                org,
                owner,
            )
        yield w
    finally:
        await tx.rollback()
        await conn.close()


# ------------------------------------------------------------------ constraints and triggers


@pytest.mark.parametrize(("start", "new"), list(product(STATUSES, STATUSES)))
async def test_status_transition_pairs(world: World, start: str, new: str) -> None:
    """All 16 (from, to) pairs. A pair outside the table is rejected by the trigger."""
    org = await world.new_org(world.outsider, start)
    sql = "UPDATE public.organizations SET status = $2 WHERE id = $1"
    if start == new or (start, new) in ALLOWED_PAIRS:
        assert await world.conn.execute(sql, org, new) == "UPDATE 1"
    else:
        await world.rejected(asyncpg.CheckViolationError, sql, org, new)
        assert (
            await world.conn.fetchval("SELECT status FROM public.organizations WHERE id = $1", org)
            == start
        )


@pytest.mark.parametrize(
    ("column", "value"),
    [("slug", "other-slug-value"), ("currency", "USD"), ("created_by", None)],
)
async def test_immutable_columns(world: World, column: str, value: Any) -> None:
    if column == "created_by":
        value = world.member_a
    await world.rejected(
        asyncpg.CheckViolationError,
        f"UPDATE public.organizations SET {column} = $2 WHERE id = $1",  # noqa: S608
        world.org_a,
        value,
    )


@pytest.mark.parametrize(
    "slug",
    ["ABC", "ab", "-abc", "admin", "ADMIN", "a" * 50, "ab_c", "abc\n", "\u212aite", "café", ""],
)
async def test_slug_check_constraint_rejects_bad_slugs(world: World, slug: str) -> None:
    await world.rejected(
        asyncpg.CheckViolationError,
        "INSERT INTO public.organizations (slug, name, category_id, currency, created_by)"
        " VALUES ($1, 'Valid name', $2, 'PKR', $3)",
        slug,
        await category_id(world.conn),
        world.outsider,
    )


async def test_slug_is_unique_across_case_and_status(world: World) -> None:
    slug = unique_slug("dup")
    await create_organization(world.conn, world.outsider, status="rejected", slug=slug)
    await world.rejected(
        asyncpg.UniqueViolationError,
        "INSERT INTO public.organizations (slug, name, category_id, currency, created_by)"
        " VALUES ($1, 'Another one', $2, 'PKR', $3)",
        slug,
        await category_id(world.conn),
        world.outsider,
    )


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("name", "ab"),
        ("name", "x" * 101),
        ("description", "x" * 1001),
        ("currency", "pkr"),
        ("currency", "PK"),
        ("status", "archived"),
        ("status_reason", ""),
    ],
)
async def test_field_check_constraints(world: World, column: str, value: str) -> None:
    await world.rejected(
        asyncpg.CheckViolationError,
        f"UPDATE public.organizations SET {column} = $2 WHERE id = $1",  # noqa: S608
        world.org_a,
        value,
    )


async def test_owner_guard_blocks_delete_downgrade_and_flag_changes(world: World) -> None:
    conn = world.conn
    await world.rejected(
        asyncpg.CheckViolationError,
        "DELETE FROM public.organization_memberships WHERE organization_id = $1 AND is_owner",
        world.org_a,
    )
    await world.rejected(
        asyncpg.CheckViolationError,
        "UPDATE public.organization_memberships SET status = 'removed'"
        " WHERE organization_id = $1 AND is_owner",
        world.org_a,
    )
    # Changing is_owner outside app.transfer_ownership is refused for everyone.
    await world.denied(
        "UPDATE public.organization_memberships SET is_owner = true"
        " WHERE organization_id = $1 AND user_id = $2",
        world.org_a,
        world.member_a,
    )
    # A plain member row can still be removed.
    assert (
        await conn.execute(
            "DELETE FROM public.organization_memberships WHERE organization_id = $1 AND user_id = $2",
            world.org_a,
            world.pending_a,
        )
        == "DELETE 1"
    )


async def test_one_owner_per_organization_and_owner_must_be_active(world: World) -> None:
    await world.rejected(
        asyncpg.UniqueViolationError,
        "INSERT INTO public.organization_memberships (organization_id, user_id, status, is_owner)"
        " VALUES ($1, $2, 'active', true)",
        world.org_a,
        world.outsider,
    )
    await world.rejected(
        asyncpg.CheckViolationError,
        "INSERT INTO public.organization_memberships (organization_id, user_id, status, is_owner)"
        " VALUES ($1, $2, 'pending', true)",
        world.org_b,
        world.outsider,
    )


async def test_deferred_owner_trigger_fires_at_set_constraints(world: World) -> None:
    conn = world.conn
    orphan = uuid4()
    await conn.execute(
        "INSERT INTO public.organizations (id, slug, name, category_id, currency, created_by)"
        " VALUES ($1, $2, 'No owner yet', $3, 'PKR', $4)",
        orphan,
        unique_slug(),
        await category_id(conn),
        world.outsider,
    )
    # Inside the transaction the missing owner is tolerated until constraints are checked.
    with pytest.raises(asyncpg.CheckViolationError):
        async with conn.transaction():
            await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await conn.execute(
        "INSERT INTO public.organization_memberships (organization_id, user_id, status, is_owner)"
        " VALUES ($1, $2, 'active', true)",
        orphan,
        world.outsider,
    )
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


async def test_deferred_trigger_catches_an_ownerless_organization_after_member_change(
    world: World,
) -> None:
    conn = world.conn
    # Switch the row guard off so only the deferred constraint trigger can catch this.
    await conn.execute(
        "ALTER TABLE public.organization_memberships DISABLE TRIGGER memberships_owner_guard"
    )
    await conn.execute(
        "DELETE FROM public.organization_memberships WHERE organization_id = $1 AND is_owner",
        world.org_b,
    )
    with pytest.raises(asyncpg.CheckViolationError):
        async with conn.transaction():
            await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


async def test_membership_for_a_missing_organization_is_rejected(world: World) -> None:
    await world.rejected(
        asyncpg.ForeignKeyViolationError,
        "INSERT INTO public.organization_memberships (organization_id, user_id, status)"
        " VALUES ($1, $2, 'active')",
        uuid4(),
        world.outsider,
    )
    await world.act_as(world.outsider)
    await world.denied(  # the app role cannot even try: the policy needs a pending organization
        "INSERT INTO public.organization_memberships (organization_id, user_id, status, is_owner)"
        " VALUES ($1, $2, 'active', true)",
        uuid4(),
        world.outsider,
    )


async def test_organization_cannot_be_deleted_while_memberships_exist(world: World) -> None:
    # SQLSTATE 23503 (foreign_key_violation) or 23001 (restrict_violation), by FK action.
    await world.rejected(
        (asyncpg.ForeignKeyViolationError, asyncpg.exceptions.RestrictViolationError),
        "DELETE FROM public.organizations WHERE id = $1",
        world.org_a,
    )


# ------------------------------------------------------------------ audit log immutability


@pytest.mark.parametrize("role", ["app_authenticated", "owner"])
@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE public.audit_logs SET action = 'organization.changed' WHERE organization_id = $1",
        "DELETE FROM public.audit_logs WHERE organization_id = $1",
    ],
)
async def test_audit_rows_cannot_be_updated_or_deleted(world: World, role: str, sql: str) -> None:
    if role == "app_authenticated":
        await world.act_as(world.owner_a)
    await world.denied(sql, world.org_a)
    await world.reset()
    assert (
        await world.conn.fetchval(
            "SELECT count(*) FROM public.audit_logs WHERE organization_id = $1", world.org_a
        )
        == 1
    )


@pytest.mark.parametrize("role", ["app_authenticated", "owner"])
async def test_audit_table_cannot_be_truncated(world: World, role: str) -> None:
    if role == "app_authenticated":
        await world.act_as(world.owner_a)
    await world.denied("TRUNCATE public.audit_logs")


async def test_audit_rows_cannot_be_inserted_directly_by_the_app_role(world: World) -> None:
    await world.act_as(world.owner_a)
    await world.denied(
        "INSERT INTO public.audit_logs (organization_id, actor_type, action, target_type)"
        " VALUES ($1, 'user', 'organization.registered', 'organization')",
        world.org_a,
    )


async def test_audit_append_derives_the_actor_and_checks_membership(world: World) -> None:
    conn = world.conn
    args = ("organization.registered", world.org_a, "organization", world.org_a)
    sql = "SELECT audit.append($1, $2, $3, $4, $5, NULL, $6::jsonb)"

    await world.act_as(world.member_a)
    row_id = await conn.fetchval(sql, *args, "platform_admin", "{}")  # not an admin: stored as user
    await world.reset()
    row = await conn.fetchrow(
        "SELECT actor_user_id, actor_type FROM public.audit_logs WHERE id = $1", row_id
    )
    assert (row["actor_user_id"], row["actor_type"]) == (world.member_a, "user")

    await world.act_as(world.admin)
    admin_row = await conn.fetchval(sql, *args, "platform_admin", "{}")
    await world.reset()
    assert (
        await conn.fetchval("SELECT actor_type FROM public.audit_logs WHERE id = $1", admin_row)
        == "platform_admin"
    )

    await world.act_as(world.outsider)  # not a member of A, not an administrator
    await world.denied(sql, *args, "user", "{}")
    await world.reset()
    await world.act_as(None)  # no verified caller
    await world.denied(sql, *args, "user", "{}")
    await world.reset()
    await world.act_as(world.member_a)
    await world.rejected(asyncpg.InvalidParameterValueError, sql, *args, "system", "{}")
    await world.rejected(
        asyncpg.CheckViolationError,
        sql,
        "Bad Action",
        world.org_a,
        "organization",
        world.org_a,
        "user",
        "{}",
    )


@pytest.mark.parametrize("key", FORBIDDEN_AUDIT_KEYS)
async def test_audit_metadata_rejects_secret_keys_example(world: World, key: str) -> None:
    await world.rejected(
        asyncpg.CheckViolationError,
        "INSERT INTO public.audit_logs (organization_id, actor_type, action, target_type, metadata)"
        " VALUES ($1, 'user', 'organization.registered', 'organization', $2::jsonb)",
        world.org_a,
        json.dumps({"outer": [{key.upper(): "x"}]}),
    )


# ------------------------------------------------------------------ Property 11 (task 1.3)


_EXCLUDED_CATEGORIES: Any = ("Cs",)
_SAFE_TEXT = st.text(
    alphabet=st.characters(blacklist_categories=_EXCLUDED_CATEGORIES, blacklist_characters="\x00"),
    max_size=20,
)  # jsonb cannot store NUL


def _mixed_case(key: str, flags: list[bool]) -> str:
    return "".join(c.upper() if up else c for c, up in zip(key, flags, strict=False))


@st.composite
def _forbidden_metadata(draw: st.DrawFn) -> dict[str, Any]:
    base = draw(st.sampled_from(FORBIDDEN_AUDIT_KEYS))
    key = _mixed_case(base, draw(st.lists(st.booleans(), min_size=len(base), max_size=len(base))))
    node: Any = {key: draw(_SAFE_TEXT)}
    for _ in range(draw(st.integers(min_value=0, max_value=4))):
        node = [node] if draw(st.booleans()) else {draw(st.sampled_from(["a", "meta", "x1"])): node}
    benign: dict[str, Any] = draw(
        st.dictionaries(st.sampled_from(["note", "count", "slug"]), _SAFE_TEXT, max_size=3)
    )
    return {**benign, "wrapped": node}


@st.composite
def _benign_metadata(draw: st.DrawFn) -> dict[str, Any]:
    keys = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=12).filter(
        lambda k: k.lower() not in FORBIDDEN_AUDIT_KEYS
    )
    return draw(
        st.dictionaries(
            keys,
            st.one_of(
                _SAFE_TEXT, st.integers(min_value=-(10**15), max_value=10**15), st.booleans()
            ),
            max_size=5,
        )
    )


@settings(max_examples=60, deadline=None)
@given(metadata=_forbidden_metadata())
def test_property_11_forbidden_keys_are_rejected(metadata: dict[str, Any]) -> None:
    """Feature: 04-organization-tenancy, Property 11: Audit metadata is free of secrets.

    A forbidden key (any case, any depth) is rejected on a direct insert as the migration owner
    and through ``audit.append`` as an organization member.
    **Validates: Requirements 2.10, 12.2, 12.6**
    """

    async def run() -> None:
        conn = await connect()
        tx = conn.transaction()
        await tx.start()
        try:
            owner = await create_user(conn)
            org = await create_organization(conn, owner)
            payload = json.dumps(metadata)
            with pytest.raises(asyncpg.CheckViolationError):
                async with conn.transaction():
                    await conn.execute(
                        "INSERT INTO public.audit_logs (organization_id, actor_type, action,"
                        " target_type, metadata) VALUES ($1, 'user', 'organization.registered',"
                        " 'organization', $2::jsonb)",
                        org,
                        payload,
                    )
            await conn.execute("SET LOCAL ROLE app_authenticated")
            await conn.execute(
                "SELECT set_config('request.jwt.claims', $1, true)", json.dumps({"sub": str(owner)})
            )
            with pytest.raises(asyncpg.CheckViolationError):
                async with conn.transaction():
                    await conn.fetchval(
                        "SELECT audit.append('organization.registered', $1, 'organization', $1,"
                        " 'user', NULL, $2::jsonb)",
                        org,
                        payload,
                    )
        finally:
            await tx.rollback()
            await conn.close()

    asyncio.run(run())


@settings(max_examples=40, deadline=None)
@given(metadata=_benign_metadata())
def test_property_11_other_metadata_is_stored_unchanged(metadata: dict[str, Any]) -> None:
    """Feature: 04-organization-tenancy, Property 11 (converse): benign keys are stored as given.

    **Validates: Requirements 2.10, 12.6**
    """

    async def run() -> None:
        conn = await connect()
        tx = conn.transaction()
        await tx.start()
        try:
            owner = await create_user(conn)
            org = await create_organization(conn, owner)
            await conn.execute("SET LOCAL ROLE app_authenticated")
            await conn.execute(
                "SELECT set_config('request.jwt.claims', $1, true)", json.dumps({"sub": str(owner)})
            )
            new_id = await conn.fetchval(
                "SELECT audit.append('organization.registered', $1, 'organization', $1,"
                " 'user', NULL, $2::jsonb)",
                org,
                json.dumps(metadata),
            )
            await conn.execute("RESET ROLE")
            stored = await conn.fetchval(
                "SELECT metadata FROM public.audit_logs WHERE id = $1", new_id
            )
            assert json.loads(stored) == metadata
        finally:
            await tx.rollback()
            await conn.close()

    asyncio.run(run())


# ------------------------------------------------------------------ RLS persona by operation


async def test_organizations_select_policy(world: World) -> None:
    both = [world.org_a, world.org_b]
    sql = "SELECT id FROM public.organizations WHERE id = ANY($1)"
    expected = {
        world.owner_a: {world.org_a},
        world.member_a: {world.org_a},
        world.pending_a: set(),  # pending membership does not grant read access
        world.suspended_a: set(),
        world.owner_b: {world.org_b},
        world.outsider: set(),
        world.admin: {world.org_a, world.org_b},
    }
    for persona, visible in expected.items():
        await world.act_as(persona)
        assert await world.ids(sql, both) == visible, persona
        await world.reset()


async def test_organizations_update_policy_by_persona(world: World) -> None:
    sql = "UPDATE public.organizations SET name = 'Renamed organization' WHERE id = $1"
    await world.act_as(world.owner_a)
    assert await world.conn.execute(sql, world.org_a) == "UPDATE 1"
    assert await world.conn.execute(sql, world.org_b) == "UPDATE 0"
    await world.reset()
    for persona in (
        world.member_a,
        world.pending_a,
        world.suspended_a,
        world.outsider,
        world.owner_b,
    ):
        await world.act_as(persona)
        assert (
            await world.conn.execute(
                "UPDATE public.organizations SET name = 'Hijacked name' WHERE id = $1", world.org_a
            )
            == "UPDATE 0"
        ), persona
        await world.reset()
    # An administrator can change status fields but not the owner-edited columns.
    await world.act_as(world.admin)
    await world.denied(
        "UPDATE public.organizations SET name = 'Admin edit' WHERE id = $1", world.org_a
    )
    await world.reset()
    name = await world.conn.fetchval(
        "SELECT name FROM public.organizations WHERE id = $1", world.org_b
    )
    assert name == "Organization B"


async def test_owner_cannot_update_organization_while_not_approved(world: World) -> None:
    pending = await world.new_org(world.outsider, "pending")
    await world.act_as(world.outsider)
    await world.denied(
        "UPDATE public.organizations SET name = 'New name here' WHERE id = $1", pending
    )


async def test_only_an_administrator_changes_status_fields(world: World) -> None:
    sql = "UPDATE public.organizations SET status = 'suspended', status_reason = 'x' WHERE id = $1"
    await world.act_as(world.owner_a)
    await world.denied(sql, world.org_a)  # the owner passes RLS, the column guard refuses
    assert await world.conn.execute(sql, world.org_b) == "UPDATE 0"  # the owner of B sees nothing
    await world.reset()
    await world.act_as(world.member_a)
    assert await world.conn.execute(sql, world.org_a) == "UPDATE 0"
    await world.reset()
    await world.act_as(world.admin, is_platform_admin=False)  # the database flag decides
    assert await world.conn.execute(sql, world.org_a) == "UPDATE 1"
    await world.reset()
    assert (
        await world.conn.fetchval(
            "SELECT status FROM public.organizations WHERE id = $1", world.org_a
        )
        == "suspended"
    )


async def test_organizations_insert_policy(world: World) -> None:
    cat = await category_id(world.conn)
    sql = (
        "INSERT INTO public.organizations (id, slug, name, category_id, currency, status, created_by)"
        " VALUES ($1, $2, 'Applicant org', $3, 'PKR', $4, $5)"
    )
    await world.act_as(world.outsider)
    assert (
        await world.conn.execute(sql, uuid4(), unique_slug(), cat, "pending", world.outsider)
        == "INSERT 0 1"
    )
    await world.denied(sql, uuid4(), unique_slug(), cat, "approved", world.outsider)
    await world.denied(
        sql, uuid4(), unique_slug(), cat, "pending", world.owner_a
    )  # created_by must be self
    await world.reset()
    await world.act_as(world.admin)  # even an administrator cannot insert an approved organization
    await world.denied(sql, uuid4(), unique_slug(), cat, "approved", world.admin)


async def test_memberships_select_policy(world: World) -> None:
    sql = "SELECT user_id FROM public.organization_memberships WHERE organization_id = $1"
    every_a = {world.owner_a, world.member_a, world.pending_a, world.suspended_a}
    expected = {
        world.owner_a: every_a,
        world.member_a: every_a,
        world.pending_a: {world.pending_a},  # own row only
        world.suspended_a: {world.suspended_a},
        world.owner_b: set(),
        world.outsider: set(),
    }
    for persona, visible in expected.items():
        await world.act_as(persona)
        assert await world.ids(sql, world.org_a) == visible, persona
        await world.reset()


async def test_memberships_insert_policy(world: World) -> None:
    conn = world.conn
    cat = await category_id(conn)
    mine = uuid4()
    insert_org = (
        "INSERT INTO public.organizations (id, slug, name, category_id, currency, created_by)"
        " VALUES ($1, $2, 'Applicant org', $3, 'PKR', $4)"
    )
    member_sql = (
        "INSERT INTO public.organization_memberships (organization_id, user_id, status, is_owner)"
        " VALUES ($1, $2, $3, $4)"
    )
    await world.act_as(world.outsider)
    await conn.execute(insert_org, mine, unique_slug(), cat, world.outsider)
    await world.denied(member_sql, mine, world.outsider, "active", False)  # not an owner row
    await world.denied(member_sql, mine, world.member_a, "active", True)  # someone else's row
    await world.denied(member_sql, mine, world.outsider, "pending", True)  # owner must be active
    await world.denied(
        member_sql, world.org_b, world.outsider, "active", True
    )  # not their organization
    assert await conn.execute(member_sql, mine, world.outsider, "active", True) == "INSERT 0 1"
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await world.reset()
    await world.act_as(world.owner_a)  # an owner cannot add members through SQL (no policy)
    await world.denied(member_sql, world.org_a, world.outsider, "active", False)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE public.organization_memberships SET status = 'removed' WHERE organization_id = $1",
        "DELETE FROM public.organization_memberships WHERE organization_id = $1",
        "TRUNCATE public.organization_memberships",
        "DELETE FROM public.organizations WHERE id = $1",
        "TRUNCATE public.organizations",
    ],
)
async def test_app_role_has_no_update_delete_or_truncate_on_memberships(
    world: World, sql: str
) -> None:
    await world.act_as(world.owner_a)
    if "$1" in sql:
        await world.denied(sql, world.org_a)
    else:
        await world.denied(sql)


async def test_audit_select_policy(world: World) -> None:
    sql = "SELECT organization_id FROM public.audit_logs WHERE organization_id = ANY($1)"
    both = [world.org_a, world.org_b]
    expected = {
        world.owner_a: {world.org_a},
        world.member_a: set(),  # only owners and administrators read audit rows
        world.owner_b: {world.org_b},
        world.outsider: set(),
        world.admin: {world.org_a, world.org_b},
    }
    for persona, visible in expected.items():
        await world.act_as(persona)
        assert await world.ids(sql, both) == visible, persona
        await world.reset()


async def test_categories_are_readable_but_not_writable(world: World) -> None:
    for persona in (world.owner_a, world.outsider, world.admin):
        await world.act_as(persona)
        codes = {
            r[0] for r in await world.conn.fetch("SELECT code FROM public.organization_categories")
        }
        assert {"arts", "sports", "volunteer", "professional", "community", "other"} <= codes
        await world.denied(
            "INSERT INTO public.organization_categories (code, label) VALUES ('new_one', 'New')"
        )
        await world.denied("UPDATE public.organization_categories SET label = 'x'")
        await world.reset()


async def test_public_view_returns_approved_rows_only_under_empty_claims(world: World) -> None:
    conn = world.conn
    pending = await world.new_org(world.outsider, "pending")
    slugs = {
        r[0]: r[1]
        for r in await conn.fetch(
            "SELECT id, slug::text FROM public.organizations WHERE id = ANY($1)",
            [world.org_a, world.org_b, pending],
        )
    }
    await world.act_as(None)
    visible = {r[0] for r in await conn.fetch("SELECT slug FROM public.public_organizations")}
    assert {slugs[world.org_a], slugs[world.org_b]} <= visible
    assert slugs[pending] not in visible
    sample = await conn.fetchrow("SELECT * FROM public.public_organizations LIMIT 1")
    columns = list(sample.keys())
    assert columns == [
        "slug",
        "name",
        "description",
        "category_code",
        "category_label",
        "logo_path",
    ]
    # With no claims, RLS hides every row of the underlying tables.
    for table in ("organizations", "organization_memberships", "audit_logs"):
        count = await conn.fetchval(f"SELECT count(*) FROM public.{table}")  # noqa: S608
        assert count == 0, table


# ------------------------------------------------------------------ cross-organization (SQL)


async def test_user_of_a_cannot_read_or_change_organization_b_in_sql(world: World) -> None:
    """Requirement 15.1 at database level: zero rows read, zero rows changed, inserts refused."""
    conn = world.conn
    snapshot_sql = (
        "SELECT (SELECT md5(string_agg(o::text, '|' ORDER BY o.id)) FROM public.organizations o WHERE o.id = $1),"
        " (SELECT md5(string_agg(m::text, '|' ORDER BY m.id)) FROM public.organization_memberships m WHERE m.organization_id = $1),"
        " (SELECT count(*) FROM public.audit_logs a WHERE a.organization_id = $1)"
    )
    before = tuple(await conn.fetchrow(snapshot_sql, world.org_b))
    await world.act_as(world.owner_a)
    b = world.org_b
    for table, column in (
        ("organizations", "id"),
        ("organization_memberships", "organization_id"),
        ("audit_logs", "organization_id"),
    ):
        count = await conn.fetchval(f"SELECT count(*) FROM public.{table} WHERE {column} = $1", b)  # noqa: S608
        assert count == 0, table
    assert (
        await conn.execute("UPDATE public.organizations SET name = 'Pwned org' WHERE id = $1", b)
        == "UPDATE 0"
    )
    assert (
        await conn.execute(
            "UPDATE public.organizations SET status = 'suspended', status_reason = 'x' WHERE id = $1",
            b,
        )
        == "UPDATE 0"
    )
    await world.denied(
        "INSERT INTO public.organization_memberships (organization_id, user_id, status)"
        " VALUES ($1, $2, 'active')",
        b,
        world.owner_a,
    )
    await world.denied(
        "SELECT audit.append('organization.registered', $1, 'organization', $1, 'user', NULL, '{}'::jsonb)",
        b,
    )
    await world.denied("SELECT app.transfer_ownership($1, $2)", b, world.owner_a)
    await world.reset()
    assert tuple(await conn.fetchrow(snapshot_sql, b)) == before


async def test_non_administrator_cannot_change_status_or_insert_approved(world: World) -> None:
    await world.act_as(world.owner_a)
    # Own organization: RLS lets the row through, the column guard refuses.
    await world.denied(
        "UPDATE public.organizations SET status = 'suspended' WHERE id = $1", world.org_a
    )
    await world.denied(
        "INSERT INTO public.organizations (slug, name, category_id, currency, status, created_by)"
        " VALUES ($1, 'Sneaky org', $2, 'PKR', 'approved', $3)",
        unique_slug(),
        await category_id(world.conn),
        world.owner_a,
    )


# ------------------------------------------------------------------ profiles / platform admin


async def test_app_role_cannot_set_is_platform_admin(world: World) -> None:
    """The app role can neither insert nor update ``profiles.is_platform_admin`` (Requirement 4.4)."""
    conn = world.conn
    for privilege in ("INSERT", "UPDATE"):
        assert (
            await conn.fetchval(
                "SELECT has_column_privilege('app_authenticated', 'public.profiles',"
                " 'is_platform_admin', $1)",
                privilege,
            )
            is False
        )
    await world.act_as(world.outsider)
    await world.denied(
        "UPDATE public.profiles SET is_platform_admin = true WHERE id = $1", world.outsider
    )
    await world.denied("UPDATE public.profiles SET is_platform_admin = true")
    await world.reset()
    await world.act_as(world.admin)  # not even an administrator can grant it
    await world.denied(
        "UPDATE public.profiles SET is_platform_admin = false WHERE id = $1", world.admin
    )
    await world.denied(
        "UPDATE public.profiles SET is_platform_admin = true WHERE id = $1", world.admin
    )
    await world.reset()
    ghost = await create_user(conn, profile=False)
    await world.act_as(ghost)
    await world.denied(
        "INSERT INTO public.profiles (id, display_name, is_platform_admin) VALUES ($1, 'Ghost', true)",
        ghost,
    )
    await world.reset()
    flags = await world.ids(
        "SELECT id FROM public.profiles WHERE is_platform_admin AND id = ANY($1)",
        [world.outsider, world.admin, ghost],
    )
    assert flags == {world.admin}


async def test_is_platform_admin_reads_the_database_flag_not_claims(world: World) -> None:
    conn = world.conn
    forged = {
        "is_platform_admin": True,
        "role": "service_role",
        "app_metadata": {"is_platform_admin": True},
    }
    await world.act_as(world.outsider, **forged)
    assert await conn.fetchval("SELECT app.is_platform_admin()") is False
    await world.reset()
    await world.act_as(world.admin)
    assert await conn.fetchval("SELECT app.is_platform_admin()") is True
    await world.reset()
    await world.act_as(None)
    assert await conn.fetchval("SELECT app.is_platform_admin()") is False


# ------------------------------------------------------------------ catalog checks


async def test_rls_enabled_and_forced_on_every_tenant_table(world: World) -> None:
    rows = await world.conn.fetch(
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity"
        "  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind = 'r'"
        "   AND (c.relname = ANY($1) OR EXISTS ("
        "     SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid"
        "        AND a.attname = 'organization_id' AND NOT a.attisdropped))",
        [*TENANT_TABLES, "profiles", "rate_limit_counters"],
    )
    names = {r["relname"] for r in rows}
    assert set(TENANT_TABLES) <= names
    for row in rows:
        assert row["relrowsecurity"] is True, row["relname"]
        assert row["relforcerowsecurity"] is True, row["relname"]


@pytest.mark.parametrize("relation", [*TENANT_TABLES, "public_organizations"])
@pytest.mark.parametrize("role", ["anon", "authenticated"])
async def test_api_roles_hold_no_privileges_on_tenancy_objects(
    world: World, relation: str, role: str
) -> None:
    conn = world.conn
    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        assert (
            await conn.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", role, f"public.{relation}", privilege
            )
            is False
        ), f"{role} holds {privilege} on {relation}"
    for privilege in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
        assert (
            await conn.fetchval(
                "SELECT has_any_column_privilege($1, $2, $3)", role, f"public.{relation}", privilege
            )
            is False
        ), f"{role} holds column {privilege} on {relation}"


@pytest.mark.parametrize("relation", [*TENANT_TABLES, "public_organizations"])
async def test_public_pseudo_role_holds_no_privileges(world: World, relation: str) -> None:
    grants = await world.conn.fetchval(
        "SELECT count(*) FROM (SELECT (aclexplode(relacl)).grantee AS g FROM pg_class"
        " WHERE oid = to_regclass($1)) x WHERE g = 0",
        f"public.{relation}",
    )
    assert grants == 0
    column_grants = await world.conn.fetchval(
        "SELECT count(*) FROM (SELECT (aclexplode(attacl)).grantee AS g FROM pg_attribute"
        " WHERE attrelid = to_regclass($1) AND attacl IS NOT NULL) x WHERE g = 0",
        f"public.{relation}",
    )
    assert column_grants == 0


FUNCTIONS = (
    "app.is_reserved_slug(text)",
    "app.is_active_member(uuid)",
    "app.is_active_owner(uuid)",
    "app.is_platform_admin()",
    "app.is_pending_creator(uuid)",
    "app.transfer_ownership(uuid, uuid)",
    "audit.append(text, uuid, text, uuid, text, uuid, jsonb)",
)


@pytest.mark.parametrize("function", FUNCTIONS)
async def test_function_execute_privileges(world: World, function: str) -> None:
    conn = world.conn
    for role in ("anon", "authenticated"):
        assert (
            await conn.fetchval("SELECT has_function_privilege($1, $2, 'EXECUTE')", role, function)
            is False
        )
    assert (
        await conn.fetchval(
            "SELECT has_function_privilege('app_authenticated', $1, 'EXECUTE')", function
        )
        is True
    )
    public = await conn.fetchval(
        "SELECT count(*) FROM (SELECT (aclexplode(proacl)).grantee g FROM pg_proc WHERE oid = to_regprocedure($1)) x WHERE g = 0",
        function,
    )
    assert public == 0


async def test_app_role_is_limited_and_columns_are_restricted(world: World) -> None:
    conn = world.conn
    role = await conn.fetchrow(
        "SELECT rolsuper, rolbypassrls, rolcanlogin, rolcreaterole FROM pg_roles WHERE rolname = 'app_authenticated'"
    )
    assert tuple(role) == (False, False, False, False)
    grants: dict[tuple[str, str, str], bool] = {
        ("organizations", "slug", "UPDATE"): False,
        ("organizations", "created_by", "UPDATE"): False,
        ("organizations", "currency", "UPDATE"): False,
        ("organizations", "id", "UPDATE"): False,
        ("organizations", "category_id", "UPDATE"): False,
        ("organizations", "name", "UPDATE"): True,
        ("organizations", "status", "UPDATE"): True,
        ("organizations", "slug", "INSERT"): True,
        ("organizations", "decided_by", "INSERT"): False,
        ("organization_memberships", "is_owner", "UPDATE"): False,
        ("organization_memberships", "status", "UPDATE"): False,
        ("audit_logs", "action", "INSERT"): False,
        ("audit_logs", "metadata", "UPDATE"): False,
    }
    for (table, column, privilege), expected in grants.items():
        got = await conn.fetchval(
            "SELECT has_column_privilege('app_authenticated', $1, $2, $3)",
            f"public.{table}",
            column,
            privilege,
        )
        assert got is expected, (table, column, privilege)
    for table in TENANT_TABLES:
        for privilege in ("DELETE", "TRUNCATE"):
            assert (
                await conn.fetchval(
                    "SELECT has_table_privilege('app_authenticated', $1, $2)",
                    f"public.{table}",
                    privilege,
                )
                is False
            ), (table, privilege)


EXPECTED_INDEXES = (
    "organizations_status_idx",
    "organizations_category_idx",
    "organizations_creator_status_idx",
    "memberships_one_owner_idx",
    "memberships_user_status_idx",
    "memberships_org_status_idx",
    "audit_logs_org_time_idx",
    "audit_logs_org_action_time_idx",
    "audit_logs_target_idx",
    "audit_logs_actor_time_idx",
)


async def test_expected_indexes_and_composite_keys_exist(world: World) -> None:
    present = {
        r[0]
        for r in await world.conn.fetch(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
        )
    }
    assert set(EXPECTED_INDEXES) <= present
    constraints = {
        r[0]
        for r in await world.conn.fetch(
            "SELECT conname FROM pg_constraint WHERE connamespace = 'public'::regnamespace"
        )
    }
    assert {
        "organizations_slug_key",
        "memberships_org_user_key",
        "memberships_org_id_key",
        "audit_org_id_key",
    } <= constraints


def test_every_index_in_the_migration_is_covered_by_the_test_list() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    created = set(re.findall(r"CREATE (?:UNIQUE )?INDEX (\w+)", sql))
    assert created == set(EXPECTED_INDEXES)


async def test_migrations_apply_in_order_and_setup_is_the_one_under_test(world: World) -> None:
    assert DB_URL is not None
    assert await world.conn.fetchval("SELECT to_regclass('public.organizations') IS NOT NULL")
    assert await world.conn.fetchval("SELECT to_regclass('public.profiles') IS NOT NULL")
