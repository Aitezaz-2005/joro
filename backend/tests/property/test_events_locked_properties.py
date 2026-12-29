"""Property 5: locked events reject edits and keep their data (spec 06, task 8.14).

Database-backed. Each example builds a fresh organization and event. The shared engine and
event loop come from ``tests.support_org.shared_api``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.events_support import (
    Timeline,
    create_org,
    event_audit_count,
    events_path,
    iso,
    make_event,
)
from tests.db_support import DB_URL
from tests.support_org import shared_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")

_text = st.text(
    alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"), max_codepoint=0x24F),
    min_size=1,
    max_size=40,
).map(lambda s: "Tit" + s)

_FORMATS = ["physical", "online", "hybrid"]
_VISIBILITIES = ["public", "members_only"]
_COSTS = ["free", "paid"]


@st.composite
def _free_fields(draw: st.DrawFn, *, with_times: bool) -> dict[str, Any]:
    """A subset of fields that are not locked on a published event."""
    patch: dict[str, Any] = {}
    if draw(st.booleans()):
        patch["title"] = draw(_text)
    if draw(st.booleans()):
        patch["description"] = draw(_text)
    if draw(st.booleans()):
        patch["location"] = draw(_text)
    if with_times and draw(st.booleans()):
        base = Timeline.upcoming().starts_at + timedelta(days=draw(st.integers(1, 30)))
        patch["starts_at"] = iso(base)
        patch["ends_at"] = iso(base + timedelta(hours=draw(st.integers(1, 6))))
    return patch


@st.composite
def _locked_state_patches(draw: st.DrawFn) -> tuple[str, dict[str, Any]]:
    status = draw(st.sampled_from(["completed", "cancelled", "archived"]))
    patch = draw(_free_fields(with_times=True))
    if draw(st.booleans()):
        patch["format"] = draw(st.sampled_from(_FORMATS))
    if draw(st.booleans()):
        patch["visibility"] = draw(st.sampled_from(_VISIBILITIES))
    if draw(st.booleans()):
        patch["cost_designation"] = draw(st.sampled_from(_COSTS))
    if not patch:
        patch["title"] = draw(_text)
    return status, patch


@st.composite
def _published_patches(draw: st.DrawFn) -> dict[str, Any]:
    """A patch that changes at least one of format, visibility, or cost_designation.

    The published fixture is physical, public, and free.
    """
    patch = draw(_free_fields(with_times=False))
    changed = draw(st.lists(st.sampled_from(["format", "visibility", "cost"]), min_size=1))
    if "format" in changed:
        patch["format"] = draw(st.sampled_from(["online", "hybrid"]))
    if "visibility" in changed:
        patch["visibility"] = "members_only"
    if "cost" in changed:
        patch["cost_designation"] = "paid"
    return patch


def _code(response: Any) -> str:
    return str(response.json()["error"]["code"])


_SETTINGS = settings(
    max_examples=20,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)


@_SETTINGS
@given(case=_locked_state_patches())
def test_locked_states_reject_any_edit_and_keep_row(case: tuple[str, dict[str, Any]]) -> None:
    """**Validates: Requirements 3.3**"""
    status, patch = case
    runner, api = shared_api()

    async def run() -> None:
        org = await create_org(api)
        fx = await make_event(api, org, status=status, timeline=Timeline.ended())
        before = dict(
            await api.conn.fetchrow("SELECT * FROM public.events WHERE id = $1", fx.event_id)
        )
        audits = await event_audit_count(api, org)
        response = await api.patch(events_path(org, fx.event_id), org.owner, patch)
        assert response.status_code == 409, (status, patch, response.text)
        assert _code(response) == "event_locked"
        after = dict(
            await api.conn.fetchrow("SELECT * FROM public.events WHERE id = $1", fx.event_id)
        )
        assert after == before
        assert await event_audit_count(api, org) == audits

    runner.run(run())


@_SETTINGS
@given(patch=_published_patches())
def test_published_event_rejects_locked_field_changes(patch: dict[str, Any]) -> None:
    """**Validates: Requirements 3.4**"""
    runner, api = shared_api()

    async def run() -> None:
        org = await create_org(api)
        fx = await make_event(api, org, status="published")
        before = dict(
            await api.conn.fetchrow("SELECT * FROM public.events WHERE id = $1", fx.event_id)
        )
        audits = await event_audit_count(api, org)
        response = await api.patch(events_path(org, fx.event_id), org.owner, patch)
        assert response.status_code == 409, (patch, response.text)
        assert _code(response) == "event_field_locked"
        after = dict(
            await api.conn.fetchrow("SELECT * FROM public.events WHERE id = $1", fx.event_id)
        )
        assert after == before
        assert await event_audit_count(api, org) == audits

    runner.run(run())
