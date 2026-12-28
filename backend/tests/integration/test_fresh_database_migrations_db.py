"""Apply the full migration set to a brand-new database and check the RBAC objects.

Regression guard: a migration that fails on an empty database (for example a bad CHECK on
seeded permission codes) must fail this test, not only the first deployment.
Requires ``JORO_TEST_DATABASE_URL`` (see ``docs/TEST_DATABASE.md``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest

from app.rbac.catalog import PERMISSION_CODES, TEMPLATES
from tests.db_support import DB_URL, requires_db

pytestmark = requires_db

BACKEND_DIR = Path(__file__).resolve().parents[2]
BOOTSTRAP = BACKEND_DIR / "tests" / "sql" / "plain_postgres_bootstrap.sql"
MIGRATIONS = BACKEND_DIR.parent / "supabase" / "migrations"

RBAC_TABLES = {
    "permissions",
    "organization_roles",
    "role_permissions",
    "membership_roles",
    "organization_invitations",
    "organization_invitation_roles",
}


@pytest.fixture
async def fresh() -> AsyncIterator[asyncpg.Connection]:
    assert DB_URL is not None
    parts = urlsplit(DB_URL)
    name = f"joro_fresh_{uuid4().hex[:12]}"
    admin = await asyncpg.connect(urlunsplit(parts._replace(path="/postgres")))
    conn: asyncpg.Connection | None = None
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        conn = await asyncpg.connect(urlunsplit(parts._replace(path=f"/{name}")))
        await conn.execute(BOOTSTRAP.read_text(encoding="utf-8"))
        for path in sorted(MIGRATIONS.glob("*.sql")):
            await conn.execute(path.read_text(encoding="utf-8"))
        yield conn
    finally:
        if conn is not None:
            await conn.close()
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()


async def test_full_migration_set_creates_rbac_objects(fresh: asyncpg.Connection) -> None:
    tables = {
        r["tablename"]
        for r in await fresh.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    }
    assert tables >= RBAC_TABLES

    rows = await fresh.fetch("SELECT code, area FROM public.permissions ORDER BY sort_order")
    assert [(r["code"], r["area"]) for r in rows] == list(PERMISSION_CODES.items())
    assert len(rows) == len(PERMISSION_CODES)

    # System roles are seeded per organization when it is created.
    owner = uuid4()
    await fresh.execute("INSERT INTO auth.users (id, email) VALUES ($1, $2)", owner, "o@x.test")
    await fresh.execute(
        "INSERT INTO public.profiles (id, display_name) VALUES ($1, 'Owner')", owner
    )
    org = uuid4()
    async with fresh.transaction():
        await fresh.execute(
            "INSERT INTO public.organizations (id, slug, name, description, category_id,"
            " currency, status, created_by) VALUES ($1, $2, 'Fresh Org', 'A fresh organization.',"
            " (SELECT id FROM public.organization_categories WHERE code = 'community'),"
            " 'PKR', 'approved', $3)",
            org,
            f"fresh{uuid4().hex[:16]}",
            owner,
        )
        await fresh.execute(
            "INSERT INTO public.organization_memberships"
            " (organization_id, user_id, status, is_owner) VALUES ($1, $2, 'active', true)",
            org,
            owner,
        )
    roles = await fresh.fetch(
        "SELECT r.template_key, array_agg(p.code) FILTER (WHERE p.code IS NOT NULL) AS codes"
        " FROM public.organization_roles r"
        " LEFT JOIN public.role_permissions rp ON rp.role_id = r.id"
        " LEFT JOIN public.permissions p ON p.id = rp.permission_id"
        " WHERE r.organization_id = $1 AND r.template_key IS NOT NULL GROUP BY r.template_key",
        org,
    )
    assert {r["template_key"]: frozenset(r["codes"] or []) for r in roles} == {
        key: codes for key, (_, codes) in TEMPLATES.items()
    }
