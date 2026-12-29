"""Exposure tests (spec 06, task 8.7).

Public event routes, member event detail, participant and attendance responses. Every test uses
a fresh organization and fresh users.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.api.events_support import (
    build_personas,
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
)
from tests.support_org import Api

PUBLIC_EVENT_KEYS = {
    "id",
    "title",
    "description",
    "format",
    "location",
    "starts_at",
    "ends_at",
    "cost_designation",
    "registration_state",
    "timing_state",
    "ticket_types",
}
PUBLIC_TICKET_KEYS = {"name", "price_minor", "currency", "is_available"}
FORBIDDEN_FRAGMENTS = (
    "online_url",
    "cancel_reason",
    "registration_counts",
    "organization_id",
    "user_id",
    "email",
    "ticket_token",
    "ticket_version",
)
SECRET_URL = "https://meet.example.com/secret-room"  # noqa: S105 - test value, not a secret


def _public(slug: str, event_id: object = None) -> str:
    base = f"/public/organizations/{slug}/events"
    return base if event_id is None else f"{base}/{event_id}"


def _without_request_id(response: httpx.Response) -> dict[str, Any]:
    body: dict[str, Any] = response.json()
    body["error"] = {k: v for k, v in body["error"].items() if k != "request_id"}
    return body


def _ids(response: httpx.Response) -> set[str]:
    return {item["id"] for item in response.json()["items"]}


# ---- public list and detail --------------------------------------------------------------


async def test_public_list_and_detail_hide_draft_members_only_and_cancelled(api: Api) -> None:
    org = await api.org()
    visible = await make_event(api, org)
    draft = await make_event(api, org, status="draft")
    members_only = await make_event(api, org, visibility="members_only")
    cancelled = await make_event(api, org, status="cancelled")

    listing = await api.get(_public(org.slug))
    assert listing.status_code == 200
    assert _ids(listing) == {str(visible.event_id)}

    assert (await api.get(_public(org.slug, visible.event_id))).status_code == 200
    missing = await api.get(_public(org.slug, "00000000-0000-4000-8000-000000000001"))
    assert missing.status_code == 404
    for fx in (draft, members_only, cancelled):
        hidden = await api.get(_public(org.slug, fx.event_id))
        assert hidden.status_code == 404
        assert _without_request_id(hidden) == _without_request_id(missing)


async def test_public_response_has_fixed_field_set(api: Api) -> None:
    org = await api.org()
    fx = await make_event(
        api, org, format="hybrid", online_url=SECRET_URL, location="Main hall", capacity=5
    )
    other = await api.member(org)
    await insert_registration(api, fx, other)

    detail = await api.get(_public(org.slug, fx.event_id))
    listing = await api.get(_public(org.slug))

    assert detail.status_code == 200
    body = detail.json()
    assert set(body) == PUBLIC_EVENT_KEYS
    assert body["location"] == "Main hall"
    assert all(set(t) == PUBLIC_TICKET_KEYS for t in body["ticket_types"])
    assert set(listing.json()["items"][0]) == PUBLIC_EVENT_KEYS
    for response in (detail, listing):
        assert SECRET_URL not in response.text
        assert str(org.id) not in response.text
        assert str(other.user_id) not in response.text
        for fragment in FORBIDDEN_FRAGMENTS:
            assert fragment not in response.text


async def test_public_online_event_has_no_location_and_no_url(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, format="online", online_url=SECRET_URL, location=None)

    body = (await api.get(_public(org.slug, fx.event_id))).json()

    assert body["location"] is None
    assert SECRET_URL not in str(body)


async def test_public_sold_out_flag_without_counts(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=1)
    await insert_registration(api, fx)

    body = (await api.get(_public(org.slug, fx.event_id))).json()

    ticket = body["ticket_types"][0]
    assert ticket["is_available"] is False
    assert set(ticket) == PUBLIC_TICKET_KEYS
    assert "capacity" not in str(body) and "count" not in str(body)


@pytest.mark.parametrize("status", ["pending", "rejected", "suspended"])
async def test_public_routes_404_for_non_approved_organization(api: Api, status: str) -> None:
    # ``approved -> pending`` and ``approved -> rejected`` are not allowed transitions, so those
    # organizations are created in that status. Suspension is applied to an approved one.
    if status == "suspended":
        org = await api.org()
        fx = await make_event(api, org)
        assert (await api.get(_public(org.slug, fx.event_id))).status_code == 200
        await api.conn.execute(
            "UPDATE public.organizations SET status = 'suspended', status_reason = 'test'"
            " WHERE id = $1",
            org.id,
        )
    else:
        org = await api.org(status=status, reason="test" if status == "rejected" else None)
        fx = await make_event(api, org)

    listing = await api.get(_public(org.slug))
    detail = await api.get(_public(org.slug, fx.event_id))

    assert listing.status_code == 404
    assert detail.status_code == 404


# ---- non-member views --------------------------------------------------------------------


async def test_non_member_cannot_see_events_or_drafts(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    draft = await make_event(api, p.org, status="draft")

    for actor in (p.non_member, p.pending, p.suspended):
        assert (await api.get(events_path(p.org), actor)).status_code == 404
        assert (await api.get(events_path(p.org, fx.event_id), actor)).status_code == 404
        assert (await api.get(events_path(p.org, draft.event_id), actor)).status_code == 404


async def test_member_does_not_see_draft_events(api: Api) -> None:
    p = await build_personas(api)
    draft = await make_event(api, p.org, status="draft")
    fx = await make_event(api, p.org)

    listing = await api.get(events_path(p.org), p.member)
    assert listing.status_code == 200
    assert _ids(listing) == {str(fx.event_id)}
    assert (await api.get(events_path(p.org, draft.event_id), p.member)).status_code == 404
    assert (await api.get(events_path(p.org, draft.event_id), p.event_manager)).status_code == 200


# ---- online_url and counts in the member detail ------------------------------------------


async def test_online_url_only_for_managers_and_registration_holders(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org, format="online", online_url=SECRET_URL, location=None)
    holder = await api.member(p.org)
    await insert_registration(api, fx, holder)
    path = events_path(p.org, fx.event_id)

    for actor in (p.member, p.view_only, p.scan_only):
        response = await api.get(path, actor)
        assert response.status_code == 200
        assert response.json()["online_url"] is None
        assert SECRET_URL not in response.text
    for actor in (holder, p.event_manager, p.owner):
        assert (await api.get(path, actor)).json()["online_url"] == SECRET_URL


async def test_registration_counts_only_for_viewers_and_managers(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    await insert_registration(api, fx)
    path = events_path(p.org, fx.event_id)

    assert (await api.get(path, p.member)).json()["registration_counts"] is None
    assert (await api.get(path, p.scan_only)).json()["registration_counts"] is None
    assert (await api.get(path, p.view_only)).json()["registration_counts"] is not None
    assert (await api.get(path, p.event_manager)).json()["registration_counts"] is not None


# ---- participant and attendance responses ------------------------------------------------


async def test_participant_and_attendance_responses_omit_secrets(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    reg_id, user, token = await insert_registration(api, fx)
    await insert_check_in(api, fx, reg_id)
    await insert_registration(api, fx, status="pending_payment")
    assert token is not None
    stored = await api.conn.fetchval(
        "SELECT ticket_token_hash FROM public.event_registrations WHERE id = $1", reg_id
    )
    email = await api.conn.fetchval("SELECT email FROM auth.users WHERE id = $1", user.user_id)

    participants = await api.get(events_path(p.org, fx.event_id, "registrations"), p.view_only)
    attendance = await api.get(events_path(p.org, fx.event_id, "attendance"), p.view_only)

    assert participants.status_code == 200
    assert attendance.status_code == 200
    assert attendance.json()["checked_in_count"] == 1
    for response in (participants, attendance):
        text = response.text
        for fragment in ("email", "ticket_token_hash", "ticket_version", "ticket_token"):
            assert fragment not in text
        assert token not in text
        assert str(stored) not in text
        if email:
            assert str(email) not in text
        assert str(user.user_id) not in text
