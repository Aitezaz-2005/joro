"""Insert the users the Playwright integration flow signs in as, into the TEST database only.

The frontend authenticates against a mocked Supabase Auth boundary, so the identities only need a
row in ``auth.users`` (profiles reference it). One of them is made a Platform Administrator.

Usage (from ``backend/``)::

    python scripts/seed_e2e_users.py --user <uuid> --admin <uuid> --user <uuid>

Refuses Supabase-hosted URLs and any URL whose host equals the application's ``DATABASE_URL``
(``tests/db_guard.py``). Reads ``JORO_TEST_DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from uuid import UUID

import asyncpg  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.db_guard import UnsafeTestDatabaseError, assert_safe_test_url


async def seed(url: str, users: list[UUID], admins: list[UUID]) -> None:
    conn = await asyncpg.connect(url, statement_cache_size=0)
    try:
        async with conn.transaction():
            for admin, group in ((False, users), (True, admins)):
                for uid in group:
                    await conn.execute(
                        "INSERT INTO auth.users (id, email, email_confirmed_at)"
                        " VALUES ($1, $2, now()) ON CONFLICT (id) DO NOTHING",
                        uid,
                        f"{uid}@example.test",
                    )
                    await conn.execute(
                        "INSERT INTO public.profiles (id, display_name, is_platform_admin)"
                        " VALUES ($1, $2, $3) ON CONFLICT (id) DO NOTHING",
                        uid,
                        "E2E Administrator" if admin else "E2E User",
                        admin,
                    )
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", action="append", default=[], type=UUID)
    parser.add_argument("--admin", action="append", default=[], type=UUID)
    args = parser.parse_args()
    url = os.environ.get("JORO_TEST_DATABASE_URL")
    if not url:
        print("Set JORO_TEST_DATABASE_URL.", file=sys.stderr)
        return 2
    try:
        assert_safe_test_url(url)
    except UnsafeTestDatabaseError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    asyncio.run(seed(url, args.user, args.admin))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
