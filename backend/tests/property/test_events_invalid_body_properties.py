"""Property 4: invalid event bodies are rejected without side effects (spec 06, task 8.13).

Database-backed. One fresh organization and owner per test, then many generated bodies posted
to the real create endpoint. Rejected bodies must return 422 and leave the event and audit row
counts unchanged. Bodies that meet every limit must be accepted.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import events_path, iso
from tests.db_support import DB_URL, requires_db
from tests.support_org import Org, shared_api

pytestmark = requires_db

KNOWN_FIELDS = frozenset(
    {
        "title",
        "description",
        "format",
        "visibility",
        "cost_designation",
        "starts_at",
        "ends_at",
        "registration_opens_at",
        "registration_closes_at",
        "location",
        "online_url",
    }
)

LETTERS = st.characters(whitelist_categories=("Ll", "Lu"), max_codepoint=0x24F)
VALID_TITLE = st.text(LETTERS, min_size=3, max_size=120)
VALID_DESCRIPTION = st.text(
    st.characters(blacklist_characters="\x00", blacklist_categories=("Cs",)), max_size=200
)
SETTINGS = settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)


@st.composite
def ordered_times(draw: st.DrawFn) -> dict[str, str]:
    """starts < ends, opens < closes <= ends."""
    base = datetime.now(UTC) + timedelta(days=30)
    start = base + timedelta(minutes=draw(st.integers(0, 10_000)))
    end = start + timedelta(minutes=draw(st.integers(1, 10_000)))
    opens = end - timedelta(minutes=draw(st.integers(2, 30_000)))
    closes = opens + timedelta(
        minutes=draw(st.integers(1, int((end - opens).total_seconds() // 60) - 1))
    )
    return {
        "starts_at": iso(start),
        "ends_at": iso(end),
        "registration_opens_at": iso(opens),
        "registration_closes_at": iso(closes),
    }


def _body(times: dict[str, str], **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Valid title",
        "description": "",
        "format": "physical",
        "visibility": "public",
        "cost_designation": "free",
        "location": "Main hall",
        **times,
    }
    body.update(over)
    return body


@st.composite
def invalid_bodies(draw: st.DrawFn) -> dict[str, Any]:
    times = draw(ordered_times())
    kind = draw(st.sampled_from(["short_title", "long_title", "long_desc", "order", "extra"]))
    if kind == "short_title":
        return _body(times, title=draw(st.text(LETTERS, max_size=2)))
    if kind == "long_title":
        return _body(times, title=draw(st.text(LETTERS, min_size=121, max_size=160)))
    if kind == "long_desc":
        return _body(times, description="d" * draw(st.integers(5001, 5100)))
    if kind == "extra":
        name = draw(
            st.text("abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=20).filter(
                lambda n: n not in KNOWN_FIELDS
            )
        )
        return _body(
            times, **{name: draw(st.one_of(st.integers(), st.text(max_size=10), st.none()))}
        )
    # Out-of-order timestamps.
    start = datetime.fromisoformat(times["starts_at"])
    end = datetime.fromisoformat(times["ends_at"])
    opens = datetime.fromisoformat(times["registration_opens_at"])
    closes = datetime.fromisoformat(times["registration_closes_at"])
    delta = timedelta(minutes=draw(st.integers(0, 5000)))
    which = draw(st.sampled_from(["end_le_start", "close_le_open", "close_after_end"]))
    if which == "end_le_start":
        times = {**times, "ends_at": iso(start - delta)}
    elif which == "close_le_open":
        times = {**times, "registration_closes_at": iso(opens - delta)}
    else:
        times = {**times, "registration_closes_at": iso(end + delta + timedelta(minutes=1))}
    del closes
    return _body(times)


@st.composite
def valid_bodies(draw: st.DrawFn) -> dict[str, Any]:
    times = draw(ordered_times())
    return _body(
        times,
        title=draw(VALID_TITLE),
        description=draw(st.one_of(VALID_DESCRIPTION, st.just("d" * 5000))),
    )


def _setup() -> tuple[Any, Any, Org]:
    runner, api = shared_api()
    org = runner.run(api.org())
    return runner, api, org


async def _counts(api: Any, org: Org) -> tuple[int, int]:
    events = await api.conn.fetchval(
        "SELECT count(*) FROM public.events WHERE organization_id = $1", org.id
    )
    return int(events), await api.audit_count(org.id)


@SETTINGS
@given(body=invalid_bodies())
def test_invalid_bodies_rejected_without_side_effects(body: dict[str, Any]) -> None:
    # Feature: 06-events-registration-attendance, Property 4
    # **Validates: Requirements 3.6, 3.8**
    runner, api, org = _SETUP_ORG
    before = runner.run(_counts(api, org))
    response = runner.run(api.post(events_path(org), org.owner, body))
    assert response.status_code == 422, response.text
    assert runner.run(_counts(api, org)) == before


@SETTINGS
@given(body=valid_bodies())
def test_bodies_within_every_limit_are_accepted(body: dict[str, Any]) -> None:
    # Feature: 06-events-registration-attendance, Property 4
    # **Validates: Requirements 3.6, 3.8**
    runner, api, org = _SETUP_ORG
    response = runner.run(api.post(events_path(org), org.owner, body))
    assert response.status_code == 201, response.text


_SETUP_ORG: Any = _setup() if DB_URL else (None, None, None)
