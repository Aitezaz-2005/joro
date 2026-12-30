"""Rate limits for public (no sign-in) write routes.

There is no user ID on these routes, so the counter key is ``ip:<sha256>`` or
``email:<sha256>``. Only the SHA-256 hex digest is stored, never the raw IP address or
email. Each hit runs in its own short transaction (``app.hit_public_rate_limit``) that
commits before the request handler runs, so a rejected or failed request keeps its
increment and repeated failures cannot reset the window (same rule as D-5 for
``PostgresCounterStore``).
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Final, Literal, Protocol

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.ratelimit.limiter import WINDOW_SECONDS, evaluate_window

KeyKind = Literal["ip", "email"]

# Per 60-second window. Module constants (not settings) so the public limits stay fixed
# and cannot be raised by configuration by mistake.
PUBLIC_IP_LIMIT_PER_MINUTE: Final = 20
PUBLIC_EMAIL_LIMIT_PER_MINUTE: Final = 5
PUBLIC_TICKET_LOOKUP_PER_MINUTE: Final = 60

_HIT = text(
    "SELECT hit_count, window_start, db_now FROM app.hit_public_rate_limit(:key, :route, :window)"
)


def rate_key(kind: KeyKind, raw: str) -> str:
    """Return ``<kind>:<sha256 hex>``. The raw value is normalized and never stored."""
    normalized = raw.strip().lower()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"{kind}:{digest}"


class PublicCounterStore(Protocol):
    async def hit(self, key: str, route: str) -> tuple[int, datetime, datetime]:
        """Increment and return ``(count, window_start, store_now)``."""
        ...


class PostgresPublicCounterStore:
    """Counter store on PostgreSQL keyed by a hashed IP or email."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def hit(self, key: str, route: str) -> tuple[int, datetime, datetime]:
        async with self._factory() as session, session.begin():
            await session.execute(text("SET LOCAL ROLE app_authenticated"))
            await session.execute(
                text("SELECT set_config('request.jwt.claims', :claims, true)"), {"claims": "{}"}
            )
            row = (
                await session.execute(_HIT, {"key": key, "route": route, "window": WINDOW_SECONDS})
            ).one()
        return int(row[0]), row[1], row[2]


def client_ip(request: Request) -> str:
    """The direct peer address. Proxy headers are not trusted here (no proxy allowlist)."""
    client = request.client
    return client.host if client is not None and client.host else "unknown"


async def enforce_public_limit(
    request: Request, route: str, kind: KeyKind, raw: str, limit: int
) -> None:
    """Count one hit for ``(kind, raw)`` on ``route`` and raise 429 over ``limit``."""
    store: PublicCounterStore = request.app.state.public_counter_store
    try:
        count, window_start, store_now = await store.hit(rate_key(kind, raw), route)
    except Exception:
        raise AppError(503, "service_unavailable", "Service is not ready.") from None
    decision = evaluate_window(count, limit, window_start, store_now)
    if not decision.allowed:
        raise AppError(
            429,
            "rate_limited",
            "Too many requests.",
            headers={"Retry-After": str(decision.retry_after_s)},
        )
