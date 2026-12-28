"""Prepare a SEPARATE local or test PostgreSQL database for the database tests.

Usage (from ``backend/``)::

    $env:JORO_TEST_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:5432/joro_test"
    .venv\\Scripts\\python scripts/setup_test_db.py            # create + bootstrap + migrate
    .venv\\Scripts\\python scripts/setup_test_db.py --recreate  # drop and rebuild from scratch

The script refuses Supabase-hosted URLs and any URL whose host equals the application's own
``DATABASE_URL`` (see ``tests/db_guard.py``). By default it also refuses a non-local host.

Against the local Supabase stack (``supabase start``) the ``auth`` schema and roles already exist.
Normally use ``supabase db reset`` there. If you do use this script, pass ``--no-bootstrap``.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg  # type: ignore[import-untyped]

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from tests.db_guard import UnsafeTestDatabaseError, assert_safe_test_url  # noqa: E402

BOOTSTRAP = BACKEND_DIR / "tests" / "sql" / "plain_postgres_bootstrap.sql"
MIGRATIONS = REPO_DIR / "supabase" / "migrations"


def _admin_url(url: str) -> tuple[str, str]:
    """Return (URL of the maintenance database ``postgres``, target database name)."""
    parts = urlsplit(url)
    name = parts.path.lstrip("/") or "postgres"
    return urlunsplit(parts._replace(path="/postgres")), name


async def _run(url: str, *, recreate: bool, bootstrap: bool) -> None:
    admin_url, name = _admin_url(url)
    if not name.replace("_", "").isalnum():
        raise SystemExit(f"Refusing database name {name!r}: use letters, digits, underscores.")
    admin = await asyncpg.connect(admin_url)
    try:
        exists = await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if exists and recreate:
            await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
            exists = None
        if not exists:
            await admin.execute(f'CREATE DATABASE "{name}"')
            print(f"created database {name}")
    finally:
        await admin.close()

    conn = await asyncpg.connect(url)
    try:
        if await conn.fetchval("SELECT to_regclass('public.organizations') IS NOT NULL"):
            print("migrations already applied; use --recreate for a clean rebuild")
            return
        if bootstrap:
            await conn.execute(BOOTSTRAP.read_text(encoding="utf-8"))
            print(f"applied {BOOTSTRAP.name}")
        for path in sorted(MIGRATIONS.glob("*.sql")):
            await conn.execute(path.read_text(encoding="utf-8"))
            print(f"applied {path.name}")
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.environ.get("JORO_TEST_DATABASE_URL"))
    parser.add_argument("--recreate", action="store_true", help="drop and recreate the database")
    parser.add_argument(
        "--no-bootstrap", action="store_true", help="skip the plain-PostgreSQL bootstrap SQL"
    )
    args = parser.parse_args()
    if not args.url:
        print("Set JORO_TEST_DATABASE_URL or pass --url.", file=sys.stderr)
        return 2
    try:
        url = assert_safe_test_url(args.url)
    except UnsafeTestDatabaseError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    asyncio.run(_run(url, recreate=args.recreate, bootstrap=not args.no_bootstrap))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
