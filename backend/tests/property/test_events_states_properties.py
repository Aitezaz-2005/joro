"""Property tests for derived event states.

# Feature: 06-events-registration-attendance, Property 1
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from app.events.states import derive_states

_BASE = datetime(2030, 1, 1, tzinfo=UTC)
_stored = st.sampled_from(["draft", "published", "cancelled", "completed", "archived"])
_offset = st.integers(min_value=0, max_value=10_000)


@st.composite
def _scenario(draw: st.DrawFn):
    # opens < closes <= ends, starts < ends. Offsets are in seconds.
    opens = draw(_offset)
    closes = opens + draw(st.integers(min_value=1, max_value=10_000))
    ends = closes + draw(st.integers(min_value=0, max_value=10_000))
    starts = draw(st.integers(min_value=0, max_value=ends - 1))
    now = draw(st.integers(min_value=-1_000, max_value=ends + 10_000))
    # Bias toward boundaries.
    now = draw(st.sampled_from([now, opens, closes, starts, ends, opens - 1, ends - 1]))
    stored = draw(_stored)
    t = lambda s: _BASE + timedelta(seconds=s)  # noqa: E731
    return stored, t(now), t(opens), t(closes), t(starts), t(ends)


@settings(max_examples=200, deadline=None)
@given(_scenario())
def test_derived_states_follow_thresholds(s) -> None:
    """**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**"""
    stored, now, opens, closes, starts, ends = s
    result = derive_states(stored, now, opens, closes, starts, ends)

    if stored != "published":
        assert result.registration is None
    elif now < opens:
        assert result.registration == "registration_upcoming"
    elif now < closes:
        assert result.registration == "registration_open"
    else:
        assert result.registration == "registration_closed"

    if stored in ("draft", "cancelled") or now < starts:
        assert result.timing is None
    elif now < ends:
        assert result.timing == "ongoing"
    else:
        assert result.timing == "ended"
