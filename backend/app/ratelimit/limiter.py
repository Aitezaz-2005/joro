"""Fixed-window rate limiter.

``evaluate_window`` is pure. ``PostgresCounterStore`` increments a per-user,
per-route counter in its own short transaction that commits before the request
handler runs (D-5), so a rejected request keeps its increment. The database
clock defines the window, so several backend instances agree. The counter row
holds only ``user_id``, ``route``, ``window_start`` and ``count`` (Requirement 10.7).
"""

import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

WINDOW_SECONDS = 60


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    retry_after_s: int  # 0 when allowed, otherwise 1..window_s


def evaluate_window(
    count: int,
    limit: int,
    window_start: datetime,
    now: datetime,
    window_s: int = WINDOW_SECONDS,
) -> RateDecision:
    """Decide one request. ``count`` is the post-increment count for the window containing ``now``.

    The request is allowed while ``count <= limit``. When rejected, ``retry_after_s``
    is the whole seconds until the window ends, rounded up and clamped to 1..window_s.
    """
    if count <= limit:
        return RateDecision(allowed=True, retry_after_s=0)
    remaining = (window_start - now).total_seconds() + window_s
    retry_after = min(max(math.ceil(remaining), 1), window_s)
    return RateDecision(allowed=False, retry_after_s=retry_after)


class CounterStore(Protocol):
    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        """Increment and return ``(count, window_start, store_now)``.

        ``store_now`` is the clock the store used to pick the window. The caller passes
        it to ``evaluate_window`` so the window and ``Retry-After`` use one clock.
        The ``now`` argument is a fallback for stores without their own clock.
        """
        ...


_UPSERT = text(
    """
    INSERT INTO public.rate_limit_counters (user_id, route, window_start, count)
    VALUES (
        :uid, :route,
        to_timestamp(floor(extract(epoch FROM now()) / :window) * :window),
        1
    )
    ON CONFLICT (user_id, route, window_start)
    DO UPDATE SET count = rate_limit_counters.count + 1
    RETURNING count, window_start, now() AS db_now
    """
)

_DELETE_OLD = text(
    """
    DELETE FROM public.rate_limit_counters
    WHERE user_id = app.current_user_id() AND window_start < now() - interval '1 hour'
    """
)


class PostgresCounterStore:
    """Counter store on PostgreSQL. The key is the user ID and route name only."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        claims_json = json.dumps({"sub": str(user_id)})
        async with self._factory() as session, session.begin():
            await session.execute(text("SET LOCAL ROLE app_authenticated"))
            await session.execute(
                text("SELECT set_config('request.jwt.claims', :claims, true)"),
                {"claims": claims_json},
            )
            row = (
                await session.execute(
                    _UPSERT, {"uid": user_id, "route": route, "window": WINDOW_SECONDS}
                )
            ).one()
            await session.execute(_DELETE_OLD)
        return int(row[0]), row[1], row[2]
