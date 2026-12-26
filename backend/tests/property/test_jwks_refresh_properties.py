"""Property 4: JWKS refresh is throttled."""

from __future__ import annotations

import asyncio
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from app.auth.verifier import REFETCH_INTERVAL_SECONDS, JwksCache

KIDS = [f"kid-{i}" for i in range(6)]


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeFetch:
    """Serves a scripted key set; fails when `fail_next` is set."""

    def __init__(self, clock: FakeClock) -> None:
        self._clock = clock
        self.served: list[str] = ["kid-0"]
        self.fail_next = False
        self.times: list[float] = []

    async def __call__(self, url: str) -> dict[str, Any]:
        self.times.append(self._clock())
        await asyncio.sleep(0)  # let concurrent lookups interleave
        if self.fail_next:
            raise OSError("jwks unreachable")
        return {"keys": [{"kid": kid, "kty": "EC"} for kid in self.served]}


steps = st.lists(
    st.tuples(
        st.floats(min_value=0, max_value=150, allow_nan=False),  # clock advance
        st.sampled_from(KIDS),  # looked-up kid
        st.booleans(),  # fetch fails
        st.sets(st.sampled_from(KIDS), max_size=4),  # server key set
    ),
    min_size=1,
    max_size=30,
)


async def _simulate(sequence: list[tuple[float, str, bool, set[str]]]) -> None:
    clock = FakeClock()
    fetch = FakeFetch(clock)
    cache = JwksCache("https://example.test/jwks.json", fetch, clock)
    known: set[str] = set()  # kids from the last successful fetch

    for advance, kid, fails, server_keys in sequence:
        clock.now += advance
        fetch.served = sorted(server_keys)
        fetch.fail_next = fails
        calls_before = len(fetch.times)

        result = await cache.get(kid)

        fetched = len(fetch.times) > calls_before
        if kid in known:
            assert not fetched, "known kid must not fetch"
            assert result is not None
        if fetched:
            assert len(fetch.times) == calls_before + 1
            if not fails:
                known = set(server_keys)
        if not fetched and kid not in known:
            assert result is None
        if fetched and fails:
            # Old keys are kept: previously known kids are still served.
            assert (result is not None) == (kid in known)
            for old in known:
                assert await cache.get(old) is not None

    gaps = [b - a for a, b in zip(fetch.times, fetch.times[1:], strict=False)]
    assert all(gap >= REFETCH_INTERVAL_SECONDS for gap in gaps)


@settings(max_examples=100, deadline=None)
@given(sequence=steps)
def test_jwks_refresh_is_throttled(sequence: list[tuple[float, str, bool, set[str]]]) -> None:
    """**Validates: Requirements 3.7, 3.8**"""
    asyncio.run(_simulate(sequence))


async def _concurrent(count: int, fails: bool) -> None:
    clock = FakeClock()
    fetch = FakeFetch(clock)
    fetch.fail_next = fails
    cache = JwksCache("https://example.test/jwks.json", fetch, clock)

    results = await asyncio.gather(*(cache.get("kid-0") for _ in range(count)))

    assert len(fetch.times) == 1
    assert all((r is None) == fails for r in results)


@settings(max_examples=50, deadline=None)
@given(count=st.integers(min_value=2, max_value=20), fails=st.booleans())
def test_concurrent_unknown_kid_lookups_share_one_fetch(count: int, fails: bool) -> None:
    """**Validates: Requirements 3.7**"""
    asyncio.run(_concurrent(count, fails))
