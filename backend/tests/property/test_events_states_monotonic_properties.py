"""Property tests for determinism and monotonicity of derived event states.

# Feature: 06-events-registration-attendance, Property 2
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from app.events.states import derive_states

_BASE = datetime(2030, 1, 1, tzinfo=UTC)
_REG_ORDER = {None: 0, "registration_upcoming": 1, "registration_open": 2, "registration_closed": 3}
_TIMING_ORDER = {None: 0, "ongoing": 1, "ended": 2}


def _t(seconds: int) -> datetime:
    return _BASE + timedelta(seconds=seconds)


@st.composite
def _scenario(draw: st.DrawFn):
    opens = draw(st.integers(min_value=0, max_value=10_000))
    closes = opens + draw(st.integers(min_value=1, max_value=10_000))
    ends = closes + draw(st.integers(min_value=0, max_value=10_000))
    starts = draw(st.integers(min_value=0, max_value=ends - 1))
    stored = draw(st.sampled_from(["draft", "published", "cancelled", "completed", "archived"]))
    bounds = [opens, closes, starts, ends]
    point = st.one_of(
        st.integers(min_value=-1_000, max_value=ends + 10_000),
        st.sampled_from([b + d for b in bounds for d in (-1, 0, 1)]),
    )
    t1, t2 = sorted((draw(point), draw(point)))
    return stored, t1, t2, _t(opens), _t(closes), _t(starts), _t(ends)


@settings(max_examples=200, deadline=None)
@given(_scenario())
def test_derived_states_deterministic_and_monotonic(s) -> None:
    """**Validates: Requirements 2.8**"""
    stored, t1, t2, opens, closes, starts, ends = s

    first = derive_states(stored, _t(t1), opens, closes, starts, ends)
    again = derive_states(stored, _t(t1), opens, closes, starts, ends)
    assert first == again

    later = derive_states(stored, _t(t2), opens, closes, starts, ends)
    assert _REG_ORDER[later.registration] >= _REG_ORDER[first.registration]
    assert _TIMING_ORDER[later.timing] >= _TIMING_ORDER[first.timing]
    if first.timing == "ended":
        assert later.timing == "ended"
