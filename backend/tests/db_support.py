"""Shared helpers for tests that need a real PostgreSQL (``JORO_TEST_DATABASE_URL``).

The URL passes through ``tests.db_guard`` first: a Supabase-hosted or non-local URL stops the
test run with an error instead of writing test data there. See ``docs/TEST_DATABASE.md``.
"""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest

from tests.db_guard import assert_safe_test_url


def _configured_url() -> str | None:
    url = os.environ.get("JORO_TEST_DATABASE_URL")
    if not url:
        return None
    return assert_safe_test_url(url)


DB_URL: str | None = _configured_url()

requires_db = pytest.mark.skipif(
    not DB_URL, reason="JORO_TEST_DATABASE_URL is not set; database tests skipped"
)


def sqlalchemy_url() -> str:
    assert DB_URL is not None
    return DB_URL.replace("postgresql://", "postgresql+asyncpg://", 1).replace(
        "postgres://", "postgresql+asyncpg://", 1
    )


async def connect() -> asyncpg.Connection:
    """A connection as the migration owner (superuser or Supabase ``postgres``)."""
    assert DB_URL is not None
    return await asyncpg.connect(DB_URL, statement_cache_size=0)


def unique_slug(prefix: str = "t") -> str:
    return f"{prefix}{uuid4().hex[:24]}"


async def create_user(
    conn: asyncpg.Connection,
    *,
    admin: bool = False,
    profile: bool = True,
    display_name: str = "Test User",
    user_id: UUID | None = None,
) -> UUID:
    """Insert an auth user and, by default, a profile (as the migration owner)."""
    uid = user_id or uuid4()
    await conn.execute(
        "INSERT INTO auth.users (id, email) VALUES ($1, $2)", uid, f"{uid}@example.test"
    )
    if profile:
        await conn.execute(
            "INSERT INTO public.profiles (id, display_name, is_platform_admin) VALUES ($1, $2, $3)",
            uid,
            display_name,
            admin,
        )
    return uid


async def category_id(conn: asyncpg.Connection, code: str = "community") -> UUID:
    value: UUID = await conn.fetchval(
        "SELECT id FROM public.organization_categories WHERE code = $1", code
    )
    return value


async def create_organization(
    conn: asyncpg.Connection,
    owner: UUID,
    *,
    status: str = "approved",
    name: str = "Test Organization",
    slug: str | None = None,
    reason: str | None = None,
) -> UUID:
    """Insert an organization and its owner membership as the migration owner.

    Both rows go in one transaction, so the deferred owner trigger is satisfied at commit.
    """
    org_id = uuid4()
    cat = await category_id(conn)
    async with conn.transaction():  # a savepoint when the caller already holds a transaction
        await conn.execute(
            "INSERT INTO public.organizations"
            " (id, slug, name, description, category_id, currency, status, status_reason,"
            " created_by) VALUES ($1, $2, $3, 'A test organization.', $4, 'PKR', $5, $6, $7)",
            org_id,
            slug or unique_slug(),
            name,
            cat,
            status,
            reason,
            owner,
        )
        await conn.execute(
            "INSERT INTO public.organization_memberships"
            " (organization_id, user_id, status, is_owner) VALUES ($1, $2, 'active', true)",
            org_id,
            owner,
        )
    return org_id


async def add_membership(
    conn: asyncpg.Connection, org_id: UUID, user_id: UUID, status: str = "active"
) -> None:
    await conn.execute(
        "INSERT INTO public.organization_memberships (organization_id, user_id, status)"
        " VALUES ($1, $2, $3)",
        org_id,
        user_id,
        status,
    )
