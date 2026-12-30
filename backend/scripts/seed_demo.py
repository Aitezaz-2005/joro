"""Insert synthetic demo data: two organizations, their owners, and a few published events.

Usage (from ``backend/``)::

    $env:SEED_DATABASE_URL = "postgresql://postgres.<ref>:<password>@<pooler-host>:5432/postgres"
    python scripts/seed_demo.py

``SEED_DATABASE_URL`` must be a database-owner connection (the ``postgres`` role). The
``app_backend`` role cannot insert organizations directly, so ``DATABASE_URL`` is not used.

The script refuses to run when ``ENVIRONMENT=production`` unless ``ALLOW_PRODUCTION_SEED=yes`` is
also set. Every name, email address and event is synthetic. The owner accounts have no password and
cannot sign in. Running it twice changes nothing (fixed identifiers, ``ON CONFLICT DO NOTHING``).
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg  # type: ignore[import-untyped]

CURRENCY = "PKR"

# (user id, display name, organization id, slug, name, category code, description)
ORGANIZATIONS = [
    (
        UUID("00000000-0000-4000-8000-0000000d0001"),
        "Demo Owner One",
        UUID("00000000-0000-4000-8000-0000000d1001"),
        "demo-robotics-society",
        "Demo Robotics Society",
        "professional",
        "Synthetic demo organization. Robotics talks and build days.",
    ),
    (
        UUID("00000000-0000-4000-8000-0000000d0002"),
        "Demo Owner Two",
        UUID("00000000-0000-4000-8000-0000000d1002"),
        "demo-drama-society",
        "Demo Drama Society",
        "arts",
        "Synthetic demo organization. Theatre nights and workshops.",
    ),
]

# (organization slug, event id, title, description, location, days from now, capacity)
EVENTS = [
    ("demo-robotics-society", UUID("00000000-0000-4000-8000-0000000d2001"),
     "Intro to Robotics Workshop", "Synthetic event. Hands-on workshop for beginners.",
     "Main Hall, Demo Campus", 7, 60),
    ("demo-robotics-society", UUID("00000000-0000-4000-8000-0000000d2002"),
     "Demo Hackathon Kickoff", "Synthetic event. Team formation and project pitches.",
     "Lab 2, Demo Campus", 14, 40),
    ("demo-drama-society", UUID("00000000-0000-4000-8000-0000000d2003"),
     "Open Mic Night", "Synthetic event. Short performances from any member.",
     "Auditorium, Demo Campus", 10, 100),
]  # fmt: skip


def check_environment(env: dict[str, str] | os._Environ[str]) -> str | None:
    """Return a refusal message, or None when seeding is allowed."""
    if env.get("ENVIRONMENT", "").strip().lower() == "production" and (
        env.get("ALLOW_PRODUCTION_SEED", "").strip().lower() != "yes"
    ):
        return (
            "refused: ENVIRONMENT=production. Synthetic data does not belong in a live "
            "database. To seed a demo deployment on purpose, also set ALLOW_PRODUCTION_SEED=yes."
        )
    if not env.get("SEED_DATABASE_URL"):
        return "refused: set SEED_DATABASE_URL (database-owner connection)."
    return None


async def seed(url: str) -> None:
    now = datetime.now(UTC)
    conn = await asyncpg.connect(url, statement_cache_size=0)
    try:
        async with conn.transaction():
            org_ids: dict[str, UUID] = {}
            for user_id, display, org_id, slug, name, category, description in ORGANIZATIONS:
                await conn.execute(
                    "INSERT INTO auth.users (id, email, email_confirmed_at)"
                    " VALUES ($1, $2, now()) ON CONFLICT (id) DO NOTHING",
                    user_id,
                    f"{slug}-owner@example.invalid",
                )
                await conn.execute(
                    "INSERT INTO public.profiles (id, display_name) VALUES ($1, $2)"
                    " ON CONFLICT (id) DO NOTHING",
                    user_id,
                    display,
                )
                created = await conn.fetchval(
                    "INSERT INTO public.organizations"
                    " (id, slug, name, description, category_id, currency, created_by)"
                    " SELECT $1, $2, $3, $4, c.id, $5, $6"
                    "   FROM public.organization_categories c WHERE c.code = $7"
                    " ON CONFLICT (slug) DO NOTHING RETURNING id",
                    org_id,
                    slug,
                    name,
                    description,
                    CURRENCY,
                    user_id,
                    category,
                )
                if created is not None:
                    await conn.execute(
                        "INSERT INTO public.organization_memberships"
                        " (organization_id, user_id, status, is_owner)"
                        " VALUES ($1, $2, 'active', true)",
                        org_id,
                        user_id,
                    )
                    await conn.execute(
                        "UPDATE public.organizations SET status = 'approved',"
                        " decided_at = now() WHERE id = $1",
                        org_id,
                    )
                org_ids[slug] = await conn.fetchval(
                    "SELECT id FROM public.organizations WHERE slug = $1", slug
                )
            owners = {o[3]: o[0] for o in ORGANIZATIONS}
            for slug, event_id, title, description, location, days, capacity in EVENTS:
                org_id = org_ids[slug]
                starts = (now + timedelta(days=days)).replace(minute=0, second=0, microsecond=0)
                inserted = await conn.fetchval(
                    "INSERT INTO public.events (id, organization_id, title, description,"
                    " format, cost_designation, starts_at, ends_at, registration_opens_at,"
                    " registration_closes_at, location, created_by)"
                    " VALUES ($1, $2, $3, $4, 'physical', 'free', $5, $6, $7, $5, $8, $9)"
                    " ON CONFLICT (id) DO NOTHING RETURNING id",
                    event_id,
                    org_id,
                    title,
                    description,
                    starts,
                    starts + timedelta(hours=3),
                    now - timedelta(hours=1),
                    location,
                    owners[slug],
                )
                if inserted is not None:
                    await conn.execute(
                        "INSERT INTO public.event_ticket_types (organization_id, event_id,"
                        " name, price_minor, currency, capacity, sales_open_at, sales_close_at)"
                        " VALUES ($1, $2, 'General admission', 0, $3, $4, $5, $6)",
                        org_id,
                        event_id,
                        CURRENCY,
                        capacity,
                        now - timedelta(hours=1),
                        starts,
                    )
                    await conn.execute(
                        "UPDATE public.events SET status = 'published', published_at = now()"
                        " WHERE id = $1",
                        event_id,
                    )
    finally:
        await conn.close()


def main() -> int:
    problem = check_environment(os.environ)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    asyncio.run(seed(os.environ["SEED_DATABASE_URL"]))
    print("seeded 2 organizations and 3 published events (synthetic)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
