"""Property 3: event create then read round trip, including partial updates (spec 06, task 8.12).

Database-backed. Every example creates a fresh organization and event, so nothing is shared
between examples or with other test files. Uses the shared Hypothesis loop and engine.
"""

from __future__ import annotations

import string
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import events_path
from tests.db_support import requires_db
from tests.support_org import shared_api

pytestmark = requires_db

TEXT_CHARS = st.characters(blacklist_categories=["Cs"], blacklist_characters="\x00")
TITLES = st.text(TEXT_CHARS, min_size=1, max_size=130).filter(lambda s: 3 <= len(s.strip()) <= 120)
DESCRIPTIONS = st.text(TEXT_CHARS, max_size=300)
LOCATIONS = st.text(TEXT_CHARS, min_size=1, max_size=210).filter(
    lambda s: 1 <= len(s.strip()) <= 200
)
URLS = st.text(string.ascii_letters + string.digits + "./-_?=&", min_size=1, max_size=40).map(
    lambda s: "https://" + s
)
FORMATS = st.sampled_from(["physical", "online", "hybrid"])
VISIBILITIES = st.sampled_from(["public", "members_only"])
COSTS = st.sampled_from(["free", "paid"])


@st.composite
def time_fields(draw: st.DrawFn) -> dict[str, str]:
    """A valid window in assorted UTC offsets: opens < closes <= ends, starts < ends."""

    def zone() -> Any:
        return timezone(timedelta(minutes=draw(st.integers(-14 * 60, 14 * 60))))

    starts = datetime(2030, 1, 1, tzinfo=UTC) + timedelta(
        seconds=draw(st.integers(0, 5 * 365 * 86400)),
        microseconds=draw(st.integers(0, 999_999)),
    )
    ends = starts + timedelta(seconds=draw(st.integers(1, 7 * 86400)))
    closes = ends - timedelta(seconds=draw(st.integers(0, 3 * 86400)))
    opens = closes - timedelta(seconds=draw(st.integers(1, 30 * 86400)))
    return {
        "starts_at": starts.astimezone(zone()).isoformat(),
        "ends_at": ends.astimezone(zone()).isoformat(),
        "registration_opens_at": opens.astimezone(zone()).isoformat(),
        "registration_closes_at": closes.astimezone(zone()).isoformat(),
    }


@st.composite
def create_bodies(draw: st.DrawFn) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": draw(TITLES),
        "description": draw(DESCRIPTIONS),
        "format": draw(FORMATS),
        "visibility": draw(VISIBILITIES),
        "cost_designation": draw(COSTS),
        "location": draw(st.none() | LOCATIONS),
        "online_url": draw(st.none() | URLS),
        **draw(time_fields()),
    }
    return body


@st.composite
def patches(draw: st.DrawFn) -> dict[str, Any]:
    """A non-empty subset of fields. The four times are patched together to stay ordered."""
    groups = draw(
        st.sets(
            st.sampled_from(
                [
                    "title",
                    "description",
                    "format",
                    "visibility",
                    "cost_designation",
                    "location",
                    "online_url",
                    "times",
                ]
            ),
            min_size=1,
        )
    )
    values: dict[str, Any] = {
        "title": draw(TITLES),
        "description": draw(DESCRIPTIONS),
        "format": draw(FORMATS),
        "visibility": draw(VISIBILITIES),
        "cost_designation": draw(COSTS),
        "location": draw(st.none() | LOCATIONS),
        "online_url": draw(st.none() | URLS),
    }
    patch: dict[str, Any] = {k: values[k] for k in groups if k != "times"}
    if "times" in groups:
        patch.update(draw(time_fields()))
    return patch


TIME_KEYS = ("starts_at", "ends_at", "registration_opens_at", "registration_closes_at")
FIELDS = (
    "title",
    "description",
    "format",
    "visibility",
    "cost_designation",
    "location",
    "online_url",
    *TIME_KEYS,
)


def normalized(value: Any, key: str) -> Any:
    """The value the API must return for a submitted value (UTC instants, stripped text)."""
    if key in TIME_KEYS:
        return datetime.fromisoformat(value).astimezone(UTC)
    if key in ("title", "location") and isinstance(value, str):
        return value.strip()
    return value


def view(body: dict[str, Any]) -> dict[str, Any]:
    return {k: normalized(body[k], k) for k in FIELDS}


# Feature: 06-events-registration-attendance, Property 3: Event create then read round trip, including partial updates
@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(body=create_bodies(), patch=patches())
def test_event_create_read_and_partial_update_round_trip(
    body: dict[str, Any], patch: dict[str, Any]
) -> None:
    """**Validates: Requirements 3.2, 3.10**"""
    runner, api = shared_api()

    async def run() -> None:
        org = await api.org()
        path = events_path(org)

        created = await api.post(path, org.owner, body)
        assert created.status_code == 201, created.text
        expected = {k: normalized(body[k], k) for k in FIELDS}
        assert view(created.json()) == expected
        event_id = created.json()["id"]

        read = await api.get(events_path(org, event_id), org.owner)
        assert read.status_code == 200, read.text
        assert view(read.json()) == expected

        patched = await api.patch(events_path(org, event_id), org.owner, patch)
        assert patched.status_code == 200, patched.text
        after = {**expected, **{k: normalized(v, k) for k, v in patch.items()}}
        assert view(patched.json()) == after

        reread = await api.get(events_path(org, event_id), org.owner)
        assert reread.status_code == 200, reread.text
        assert view(reread.json()) == after

    runner.run(run())
