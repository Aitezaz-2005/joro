"""Property 10: Fixed-window rate limiting.

**Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5**
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from hypothesis import given, settings
from hypothesis import strategies as st

from app.ratelimit.limiter import WINDOW_SECONDS, RateDecision, evaluate_window

EPOCH = datetime(2024, 1, 1, tzinfo=UTC)


class MemoryCounterStore:
    """In-memory CounterStore using the same fixed-window rule as the SQL upsert."""

    def __init__(self) -> None:
        self.counts: dict[tuple[UUID, str, datetime], int] = {}

    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime, datetime]:
        seconds = int((now - EPOCH).total_seconds())
        start = EPOCH + timedelta(seconds=seconds - seconds % WINDOW_SECONDS)
        key = (user_id, route, start)
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key], start, now


async def _request(
    store: MemoryCounterStore, user: UUID, route: str, now: datetime, limit: int
) -> RateDecision:
    count, start, store_now = await store.hit(user, route, now)
    return evaluate_window(count, limit, start, store_now)


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


offsets = st.floats(min_value=0, max_value=59.999, allow_nan=False)
limits = st.integers(min_value=1, max_value=30)


@settings(max_examples=100, deadline=None)
@given(limit=limits, extra=st.integers(1, 30), offs=st.lists(offsets, min_size=2, max_size=60))
def test_allowed_up_to_limit_then_rejected_with_retry_after(
    limit: int, extra: int, offs: list[float]
) -> None:
    total = limit + extra
    base = EPOCH + timedelta(days=1)
    times = sorted(base + timedelta(seconds=offs[i % len(offs)]) for i in range(total))
    # keep all requests inside one window: clamp to the window of the first request
    start = EPOCH + timedelta(seconds=int((times[0] - EPOCH).total_seconds()) // 60 * 60)
    times = [min(t, start + timedelta(seconds=59.999)) for t in times]
    user, store = uuid4(), MemoryCounterStore()

    async def go() -> list[RateDecision]:
        return [await _request(store, user, "profile", t, limit) for t in times]

    for k, decision in enumerate(_run(go()), start=1):
        assert decision.allowed == (k <= limit)
        if k <= limit:
            assert decision.retry_after_s == 0
        else:
            assert 1 <= decision.retry_after_s <= WINDOW_SECONDS


@settings(max_examples=100, deadline=None)
@given(limit=limits, window_gap=st.integers(1, 5), offset=offsets)
def test_new_window_resets_counter(limit: int, window_gap: int, offset: float) -> None:
    user, store = uuid4(), MemoryCounterStore()
    t1 = EPOCH + timedelta(days=1, seconds=offset)
    t2 = EPOCH + timedelta(days=1, seconds=60 * window_gap + offset)

    async def go() -> RateDecision:
        for _ in range(limit + 3):
            await _request(store, user, "profile", t1, limit)
        return await _request(store, user, "profile", t2, limit)

    decision = _run(go())
    assert decision.allowed
    assert decision.retry_after_s == 0


@settings(max_examples=100, deadline=None)
@given(limit=limits, offset=offsets)
def test_users_and_routes_are_independent(limit: int, offset: float) -> None:
    store = MemoryCounterStore()
    u1, u2 = uuid4(), uuid4()
    now = EPOCH + timedelta(days=1, seconds=offset)

    async def go() -> tuple[RateDecision, RateDecision, RateDecision]:
        for _ in range(limit + 2):
            await _request(store, u1, "profile", now, limit)
        other_user = await _request(store, u2, "profile", now, limit)
        other_route = await _request(store, u1, "other", now, limit)
        same = await _request(store, u1, "profile", now, limit)
        return other_user, other_route, same

    other_user, other_route, same = _run(go())
    assert other_user.allowed
    assert other_route.allowed
    assert not same.allowed


@settings(max_examples=100, deadline=None)
@given(
    limit=limits,
    window_s=st.just(60),
    offset=st.floats(min_value=0, max_value=59.999, allow_nan=False),
)
def test_retry_after_is_ceiling_of_remaining_seconds(
    limit: int, window_s: int, offset: float
) -> None:
    start = EPOCH + timedelta(days=1)
    now = start + timedelta(seconds=offset)
    decision = evaluate_window(limit + 1, limit, start, now, window_s)
    assert not decision.allowed
    assert 1 <= decision.retry_after_s <= 60
    assert decision.retry_after_s - 1 < window_s - offset <= decision.retry_after_s
