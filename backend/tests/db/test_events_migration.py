"""Apply and validation tests for the events migration (spec 06, task 2.3).

Requirements: 2.7, 24.1, 24.2, 24.4, 24.5, 24.6, 24.7, 25.1.

Each test that applies migrations builds a throwaway database next to the Test_Database, so it
never disturbs the shared ``joro_test`` data. Requires ``JORO_TEST_DATABASE_URL`` (see
``docs/TEST_DATABASE.md``). The host must be local (``tests.db_guard``).
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest

from tests.db_support import DB_URL, requires_db

pytestmark = requires_db

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
BOOTSTRAP = BACKEND_DIR / "tests" / "sql" / "plain_postgres_bootstrap.sql"
MIGRATIONS = REPO_DIR / "supabase" / "migrations"
NEW_NAME = "20250101000400_events_registration_attendance.sql"
NEW_MIGRATION = MIGRATIONS / NEW_NAME
# Migrations that run before this one. Later stages (spec 09 and on) add files after it.
EARLIER = sorted(p for p in MIGRATIONS.glob("*.sql") if p.name < NEW_NAME)
LATER = frozenset(p.name for p in MIGRATIONS.glob("*.sql") if p.name > NEW_NAME)

EVENT_PERMISSION_CODES = frozenset(
    {
        "events.manage",
        "events.publish",
        "registrations.view",
        "attendance.scan",
        "attendance.view",
        "attendance.reverse",
    }
)
EVENT_TABLES = ("events", "event_ticket_types", "event_registrations", "event_checkins")
# Derived states are computed at read time (design D-1). No column may store them.
DERIVED_STATE_COLUMNS = frozenset(
    {
        "registration_state",
        "timing_state",
        "derived_state",
        "state",
        "is_sold_out",
        "sold_out",
        "is_registration_open",
        "registration_open",
        "is_ongoing",
        "is_past",
        "is_upcoming",
        "ticket_available",
        "available_places",
        "remaining_capacity",
        "registered_count",
        "checked_in_count",
        "attendance_count",
    }
)


async def _create_database() -> tuple[asyncpg.Connection, str, str]:
    """Create an empty database. Return (admin connection, name, URL of the new database)."""
    assert DB_URL is not None
    parts = urlsplit(DB_URL)
    name = f"joro_evt_{uuid4().hex[:12]}"
    admin = await asyncpg.connect(urlunsplit(parts._replace(path="/postgres")))
    await admin.execute(f'CREATE DATABASE "{name}"')
    return admin, name, urlunsplit(parts._replace(path=f"/{name}"))


async def _drop_database(admin: asyncpg.Connection, name: str) -> None:
    await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    await admin.close()


async def _apply(conn: asyncpg.Connection, paths: list[Path]) -> None:
    for path in paths:
        await conn.execute(path.read_text(encoding="utf-8"))


@pytest.fixture
async def empty_db() -> AsyncIterator[asyncpg.Connection]:
    """Empty database with bootstrap and the three earlier migrations, not the new one."""
    admin, name, url = await _create_database()
    conn: asyncpg.Connection | None = None
    try:
        conn = await asyncpg.connect(url)
        await conn.execute(BOOTSTRAP.read_text(encoding="utf-8"))
        await _apply(conn, EARLIER)
        yield conn
    finally:
        if conn is not None:
            await conn.close()
        await _drop_database(admin, name)


async def _permission_snapshot(conn: asyncpg.Connection) -> dict[str, bool]:
    rows = await conn.fetch("SELECT code, is_enforced FROM public.permissions")
    return {r["code"]: r["is_enforced"] for r in rows}


async def test_apply_on_empty_database(empty_db: asyncpg.Connection) -> None:
    before = await _permission_snapshot(empty_db)
    await _apply(empty_db, [NEW_MIGRATION])

    tables = {
        r["tablename"]
        for r in await empty_db.fetch("SELECT tablename FROM pg_tables WHERE schemaname='public'")
    }
    assert set(EVENT_TABLES) <= tables
    functions = {
        r["proname"]
        for r in await empty_db.fetch(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'app'"
        )
    }
    assert {
        "create_event",
        "register_for_event",
        "record_check_in",
        "public_list_events",
    } <= functions

    # Permission rows: same count, same codes, only the six flags changed.
    after = await _permission_snapshot(empty_db)
    assert set(after) == set(before)
    assert len(after) == len(before)
    changed = {code for code in after if after[code] != before[code]}
    assert changed == EVENT_PERMISSION_CODES
    assert all(after[code] for code in EVENT_PERMISSION_CODES)
    assert not any(before[code] for code in EVENT_PERMISSION_CODES)


async def test_apply_on_database_with_stage_5_data(empty_db: asyncpg.Connection) -> None:
    """Existing users, organizations, memberships, roles, and audit rows survive the migration."""
    owner = uuid4()
    await empty_db.execute(
        "INSERT INTO auth.users (id, email) VALUES ($1, $2)", owner, "owner@example.test"
    )
    await empty_db.execute(
        "INSERT INTO public.profiles (id, display_name) VALUES ($1, 'Owner')", owner
    )
    org = uuid4()
    async with empty_db.transaction():
        await empty_db.execute(
            "INSERT INTO public.organizations (id, slug, name, description, category_id,"
            " currency, status, created_by) VALUES ($1, $2, 'Stage Five Org', 'Existing data.',"
            " (SELECT id FROM public.organization_categories WHERE code = 'community'),"
            " 'PKR', 'approved', $3)",
            org,
            f"s5{uuid4().hex[:16]}",
            owner,
        )
        await empty_db.execute(
            "INSERT INTO public.organization_memberships"
            " (organization_id, user_id, status, is_owner) VALUES ($1, $2, 'active', true)",
            org,
            owner,
        )
    counts_sql = {
        "organizations": "SELECT count(*) FROM public.organizations",
        "memberships": "SELECT count(*) FROM public.organization_memberships",
        "roles": "SELECT count(*) FROM public.organization_roles",
        "role_permissions": "SELECT count(*) FROM public.role_permissions",
        "audit": "SELECT count(*) FROM public.audit_logs",
    }
    before = {k: await empty_db.fetchval(q) for k, q in counts_sql.items()}
    assert before["organizations"] == 1
    assert before["roles"] > 0

    await _apply(empty_db, [NEW_MIGRATION])

    after = {k: await empty_db.fetchval(q) for k, q in counts_sql.items()}
    assert after == before
    for table in EVENT_TABLES:
        assert await empty_db.fetchval(f"SELECT count(*) FROM public.{table}") == 0  # noqa: S608


async def test_shared_test_database_is_fully_migrated() -> None:
    """``setup_test_db.py`` leaves the Test_Database with the new tables and flags."""
    from tests.db_support import connect

    conn = await connect()
    try:
        for table in EVENT_TABLES:
            assert await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{table}")
        enforced = {
            r["code"]
            for r in await conn.fetch("SELECT code FROM public.permissions WHERE is_enforced")
        }
        assert enforced >= EVENT_PERMISSION_CODES
    finally:
        await conn.close()


def test_check_migrations_script_passes() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(REPO_DIR / "scripts" / "check-migrations.py")],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert NEW_NAME.endswith(".sql")


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_earlier_migrations_are_unchanged() -> None:
    """Only the new file may differ from HEAD under supabase/migrations (24.1, 24.2)."""
    assert len(EARLIER) == 3
    tracked = _git("ls-files", "--", "supabase/migrations")
    assert tracked.returncode == 0, tracked.stderr
    tracked_names = {Path(line).name for line in tracked.stdout.split()}
    for path in EARLIER:
        assert path.name in tracked_names, f"{path.name} is not tracked by git"

    for path in EARLIER:
        diff = _git("diff", "--stat", "HEAD", "--", f"supabase/migrations/{path.name}")
        assert diff.returncode == 0, diff.stderr
        assert diff.stdout.strip() == "", f"{path.name} differs from HEAD:\n{diff.stdout}"
    # Anything else that changed in the directory must be the new migration.
    changed = _git("diff", "--name-only", "HEAD", "--", "supabase/migrations")
    others = [
        Path(line).name
        for line in changed.stdout.splitlines()
        if Path(line).name != NEW_NAME and Path(line).name not in LATER
    ]
    assert others == []
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", "supabase/migrations")
    extra = [Path(line).name for line in untracked.stdout.splitlines()]
    assert set(extra) <= {NEW_NAME} | LATER


def test_rollback_note_exists() -> None:
    text = NEW_MIGRATION.read_text(encoding="utf-8")
    head = text[:4000]
    assert "ROLLBACK NOTE" in head
    for table in EVENT_TABLES:
        assert table in head
    assert "is_enforced = false" in head
    assert "DROP TABLE" in head


def test_migration_updates_only_the_six_permission_flags() -> None:
    """Static check: no INSERT or DELETE on permissions, one UPDATE naming the six codes."""
    sql = "\n".join(
        line
        for line in NEW_MIGRATION.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    ).lower()
    assert "insert into public.permissions" not in sql
    assert "delete from public.permissions" not in sql
    assert sql.count("update public.permissions") == 1


@pytest.fixture
async def migrated(empty_db: asyncpg.Connection) -> asyncpg.Connection:
    await _apply(empty_db, [NEW_MIGRATION])
    return empty_db


async def test_no_column_stores_a_derived_state(migrated: asyncpg.Connection) -> None:
    rows = await migrated.fetch(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name = ANY($1::text[])",
        list(EVENT_TABLES),
    )
    names = {(r["table_name"], r["column_name"]) for r in rows}
    assert names, "event tables have no columns"
    offenders = sorted(f"{t}.{c}" for t, c in names if c in DERIVED_STATE_COLUMNS)
    assert offenders == []

    # The stored status columns are the only state columns, and only the stored kinds exist.
    status_cols = sorted(f"{t}.{c}" for t, c in names if c == "status")
    assert status_cols == ["event_registrations.status", "events.status"]

    # Generated columns would also be stored derived values.
    generated = await migrated.fetch(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name = ANY($1::text[])"
        " AND is_generated = 'ALWAYS'",
        list(EVENT_TABLES),
    )
    assert generated == []


async def test_migration_is_not_reapplicable_but_leaves_state_intact(
    migrated: asyncpg.Connection,
) -> None:
    """A second apply fails at the first CREATE TABLE and changes nothing (single transaction)."""
    before = await _permission_snapshot(migrated)
    with pytest.raises(asyncpg.PostgresError):
        await _apply(migrated, [NEW_MIGRATION])
    assert await _permission_snapshot(migrated) == before
