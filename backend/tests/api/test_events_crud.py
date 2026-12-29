"""Event and ticket type API tests (spec 06, task 8.3).

Every test builds a fresh organization and fresh users. Data that the API would refuse to
create (past events, locked states) is inserted directly with the shared helpers.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from tests.api.events_support import (
    Timeline,
    api_create_event,
    create_org,
    event_body,
    events_path,
    insert_event,
    insert_registration,
    insert_ticket_type,
    iso,
    make_event,
    ticket_type_body,
)
from tests.support_org import Api


def code_of(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])


async def event_row(api: Api, event_id: Any) -> Any:
    return await api.conn.fetchrow("SELECT * FROM public.events WHERE id = $1", event_id)


# ---- create and patch --------------------------------------------------------------------


async def test_create_event_returns_draft_with_server_owned_fields(api: Api) -> None:
    org = await create_org(api)
    response = await api_create_event(api, org, org.owner, title="  Spring Meetup  ")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "draft"
    assert body["title"] == "Spring Meetup"
    assert body["ticket_types"] == []
    row = await event_row(api, body["id"])
    assert row["organization_id"] == org.id
    assert row["created_by"] == org.owner.user_id


async def test_create_event_defaults_registration_window(api: Api) -> None:
    org = await create_org(api)
    body = event_body()
    del body["registration_opens_at"]
    del body["registration_closes_at"]
    response = await api.post(events_path(org), org.owner, body)
    assert response.status_code == 201
    assert response.json()["registration_closes_at"] == response.json()["starts_at"]


async def test_patch_event_changes_only_sent_fields(api: Api) -> None:
    org = await create_org(api)
    created = (await api_create_event(api, org, org.owner)).json()
    response = await api.patch(
        events_path(org, created["id"]), org.owner, {"title": "Renamed event"}
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Renamed event"
    assert response.json()["location"] == created["location"]
    assert response.json()["starts_at"] == created["starts_at"]


async def test_patch_can_clear_location(api: Api) -> None:
    org = await create_org(api)
    created = (await api_create_event(api, org, org.owner)).json()
    response = await api.patch(events_path(org, created["id"]), org.owner, {"location": None})
    assert response.status_code == 200
    assert response.json()["location"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": "ab"},
        {"title": "x" * 121},
        {"title": "   "},
        {"format": "teleport"},
        {"cost_designation": "donation"},
        {"visibility": "secret"},
        {"online_url": "http://insecure.example.test"},
        {"location": "bad\x00place"},
        {"starts_at": "2031-06-01T10:00:00"},
        {"extra_field": 1},
        {"organization_id": "00000000-0000-0000-0000-000000000001"},
        {"status": "published"},
        {"created_by": "00000000-0000-0000-0000-000000000001"},
        {"published_at": "2031-06-01T10:00:00+00:00"},
    ],
)
async def test_create_event_rejects_invalid_or_forged_bodies(
    api: Api, overrides: dict[str, Any]
) -> None:
    org = await create_org(api)
    before = await api.conn.fetchval(
        "SELECT count(*) FROM public.events WHERE organization_id = $1", org.id
    )
    response = await api_create_event(api, org, org.owner, **overrides)
    assert response.status_code == 422
    after = await api.conn.fetchval(
        "SELECT count(*) FROM public.events WHERE organization_id = $1", org.id
    )
    assert after == before


async def test_description_size_is_bounded_by_request_body_cap(api: Api) -> None:
    org = await create_org(api)
    ok = await api_create_event(api, org, org.owner, description="d" * 3000)
    too_big = await api_create_event(api, org, org.owner, description="d" * 5001)
    assert ok.status_code == 201
    assert len(ok.json()["description"]) == 3000
    assert too_big.status_code in (413, 422)


async def test_create_event_rejects_timestamp_order_violations(api: Api) -> None:
    org = await create_org(api)
    t = Timeline.upcoming()
    bad_bodies = [
        {"ends_at": iso(t.starts_at)},
        {"ends_at": iso(t.starts_at - timedelta(hours=1))},
        {"registration_closes_at": iso(t.registration_opens_at)},
        {"registration_closes_at": iso(t.ends_at + timedelta(hours=1))},
    ]
    for overrides in bad_bodies:
        response = await api_create_event(api, org, org.owner, t, **overrides)
        assert response.status_code == 422, overrides


async def test_create_event_missing_required_field_is_422(api: Api) -> None:
    org = await create_org(api)
    body = event_body()
    del body["title"]
    assert (await api.post(events_path(org), org.owner, body)).status_code == 422


async def test_patch_event_rejects_empty_null_and_extra_fields(api: Api) -> None:
    org = await create_org(api)
    created = (await api_create_event(api, org, org.owner)).json()
    path = events_path(org, created["id"])
    for body in (
        {},
        {"title": None},
        {"starts_at": None},
        {"status": "published"},
        {"organization_id": str(uuid4())},
        {"title": "ab"},
    ):
        assert (await api.patch(path, org.owner, body)).status_code == 422, body


async def test_forged_organization_id_in_body_does_not_move_event(api: Api) -> None:
    org = await create_org(api)
    other = await create_org(api)
    response = await api_create_event(api, org, org.owner, organization_id=str(other.id))
    assert response.status_code == 422
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.events WHERE organization_id = $1", other.id
    )
    assert count == 0


async def test_member_without_permission_cannot_create_or_patch(api: Api) -> None:
    org = await create_org(api)
    member = await api.persona("member", org)
    assert member is not None
    assert (await api_create_event(api, org, member)).status_code == 403
    fx = await make_event(api, org, status="draft")
    response = await api.patch(events_path(org, fx.event_id), member, {"title": "Nope nope"})
    assert response.status_code in (403, 404)
    row = await event_row(api, fx.event_id)
    assert row["title"] != "Nope nope"


# ---- locked events and fields ------------------------------------------------------------


@pytest.mark.parametrize("status", ["completed", "cancelled", "archived"])
async def test_locked_states_reject_edits_and_keep_data(api: Api, status: str) -> None:
    org = await create_org(api)
    timeline = Timeline.ended()
    fx = await make_event(api, org, status=status, timeline=timeline)
    before = await event_row(api, fx.event_id)
    response = await api.patch(events_path(org, fx.event_id), org.owner, {"title": "Changed title"})
    assert response.status_code == 409
    assert code_of(response) == "event_locked"
    assert dict(await event_row(api, fx.event_id)) == dict(before)
    tt = await api.post(
        events_path(org, fx.event_id, "ticket-types"), org.owner, ticket_type_body(timeline)
    )
    assert tt.status_code == 409
    assert code_of(tt) == "event_locked"


@pytest.mark.parametrize(
    "patch",
    [{"format": "hybrid"}, {"visibility": "members_only"}, {"cost_designation": "paid"}],
)
async def test_published_event_locks_format_visibility_and_cost(
    api: Api, patch: dict[str, Any]
) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published", online_url="https://meet.example.test/x")
    response = await api.patch(events_path(org, fx.event_id), org.owner, patch)
    assert response.status_code == 409
    assert code_of(response) == "event_field_locked"


async def test_published_event_allows_title_and_description_edits(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    response = await api.patch(
        events_path(org, fx.event_id), org.owner, {"title": "Better title", "description": "New"}
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Better title"


async def test_cost_designation_conflict_with_existing_ticket_price(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="draft", price_minor=0)
    response = await api.patch(
        events_path(org, fx.event_id), org.owner, {"cost_designation": "paid"}
    )
    assert response.status_code == 409
    assert code_of(response) == "cost_designation_conflict"


async def test_published_edit_cannot_remove_required_location(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    response = await api.patch(events_path(org, fx.event_id), org.owner, {"location": None})
    assert response.status_code == 409
    assert code_of(response) == "event_incomplete"


# ---- D-12 time changes with active registrations -----------------------------------------


async def test_time_changes_may_only_widen_while_registrations_exist(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    await insert_registration(api, fx)
    t = fx.timeline
    path = events_path(org, fx.event_id)
    narrowing = [
        {"starts_at": iso(t.starts_at + timedelta(hours=1))},
        {"ends_at": iso(t.ends_at - timedelta(minutes=30))},
        {"registration_closes_at": iso(t.registration_closes_at - timedelta(minutes=10))},
    ]
    for patch in narrowing:
        response = await api.patch(path, org.owner, patch)
        assert response.status_code == 409, patch
        assert code_of(response) == "event_field_locked"
    widening = [
        {"starts_at": iso(t.starts_at - timedelta(minutes=30))},
        {"ends_at": iso(t.ends_at + timedelta(hours=1))},
        {"registration_closes_at": iso(t.registration_closes_at + timedelta(minutes=10))},
    ]
    for patch in widening:
        response = await api.patch(path, org.owner, patch)
        assert response.status_code == 200, (patch, response.text)


async def test_time_changes_are_free_without_registrations(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    response = await api.patch(
        events_path(org, fx.event_id),
        org.owner,
        {"ends_at": iso(fx.timeline.ends_at - timedelta(minutes=30))},
    )
    assert response.status_code == 200


async def test_cancelled_registration_does_not_lock_times(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    await insert_registration(api, fx, status="cancelled")
    response = await api.patch(
        events_path(org, fx.event_id),
        org.owner,
        {"starts_at": iso(fx.timeline.starts_at + timedelta(minutes=30))},
    )
    assert response.status_code == 200


# ---- ticket types ------------------------------------------------------------------------


async def test_create_ticket_type_returns_manager_view(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    body = ticket_type_body(price_minor=0, capacity=25)
    response = await api.post(events_path(org, event_id, "ticket-types"), org.owner, body)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == body["name"]
    assert data["capacity"] == 25
    assert data["price_minor"] == 0
    assert data["currency"] == "PKR"
    assert data["is_active"] is True


async def test_create_ticket_type_defaults_sales_window_to_registration_window(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    body = ticket_type_body()
    del body["sales_open_at"]
    del body["sales_close_at"]
    response = await api.post(events_path(org, event_id, "ticket-types"), org.owner, body)
    assert response.status_code == 201
    event = (await api.get(events_path(org, event_id), org.owner)).json()
    assert response.json()["sales_open_at"] == event["registration_opens_at"]
    assert response.json()["sales_close_at"] == event["registration_closes_at"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"price_minor": -1},
        {"price_minor": 1.5},
        {"price_minor": "100"},
        {"capacity": 0},
        {"capacity": -5},
        {"capacity": 100_001},
        {"name": "x"},
        {"name": "n" * 61},
        {"currency": "USD"},
        {"event_id": "00000000-0000-0000-0000-000000000001"},
        {"organization_id": "00000000-0000-0000-0000-000000000001"},
        {"is_active": "yes"},
    ],
)
async def test_create_ticket_type_rejects_invalid_or_forged_bodies(
    api: Api, overrides: dict[str, Any]
) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    body = ticket_type_body(**overrides)
    response = await api.post(events_path(org, event_id, "ticket-types"), org.owner, body)
    assert response.status_code == 422


async def test_create_ticket_type_rejects_reversed_sales_window(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    t = Timeline.upcoming()
    body = ticket_type_body(t, sales_close_at=iso(t.sales_open_at))
    response = await api.post(events_path(org, event_id, "ticket-types"), org.owner, body)
    assert response.status_code == 422


async def test_ticket_price_must_match_cost_designation(api: Api) -> None:
    org = await create_org(api)
    free_event = await insert_event(api, org, cost_designation="free")
    paid_event = await insert_event(api, org, cost_designation="paid")
    free_bad = await api.post(
        events_path(org, free_event, "ticket-types"), org.owner, ticket_type_body(price_minor=500)
    )
    paid_bad = await api.post(
        events_path(org, paid_event, "ticket-types"), org.owner, ticket_type_body(price_minor=0)
    )
    paid_ok = await api.post(
        events_path(org, paid_event, "ticket-types"), org.owner, ticket_type_body(price_minor=500)
    )
    for response in (free_bad, paid_bad):
        assert response.status_code == 409
        assert code_of(response) == "ticket_price_invalid"
    assert paid_ok.status_code == 201
    assert paid_ok.json()["price_minor"] == 500


async def test_ticket_type_name_is_unique_per_event_ignoring_case(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    path = events_path(org, event_id, "ticket-types")
    first = await api.post(path, org.owner, ticket_type_body(name="Standard"))
    clash = await api.post(path, org.owner, ticket_type_body(name="STANDARD"))
    other_event = await insert_event(api, org)
    elsewhere = await api.post(
        events_path(org, other_event, "ticket-types"), org.owner, ticket_type_body(name="Standard")
    )
    assert first.status_code == 201
    assert clash.status_code == 409
    assert code_of(clash) == "ticket_type_name_taken"
    assert elsewhere.status_code == 201


async def test_patch_ticket_type_rename_to_existing_name_conflicts(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    path = events_path(org, event_id, "ticket-types")
    await api.post(path, org.owner, ticket_type_body(name="Early bird"))
    second = (await api.post(path, org.owner, ticket_type_body(name="Late bird"))).json()
    response = await api.patch(f"{path}/{second['id']}", org.owner, {"name": "early BIRD"})
    assert response.status_code == 409
    assert code_of(response) == "ticket_type_name_taken"


async def test_patch_ticket_type_updates_fields_and_rejects_bad_bodies(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="draft", capacity=5)
    path = events_path(org, fx.event_id, "ticket-types", str(fx.ticket_type_id))
    ok = await api.patch(path, org.owner, {"capacity": 50, "is_active": False})
    assert ok.status_code == 200
    assert ok.json()["capacity"] == 50
    assert ok.json()["is_active"] is False
    for body in ({}, {"capacity": None}, {"event_id": str(uuid4())}, {"price_minor": -1}):
        assert (await api.patch(path, org.owner, body)).status_code == 422, body


async def test_ticket_type_locked_after_registrations(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published", price_minor=500, capacity=5)
    await insert_registration(api, fx, status="pending_payment", price_minor=500)
    await insert_registration(api, fx, status="pending_payment", price_minor=500)
    path = events_path(org, fx.event_id, "ticket-types", str(fx.ticket_type_id))
    price = await api.patch(path, org.owner, {"price_minor": 900})
    below_active = await api.patch(path, org.owner, {"capacity": 1})
    raised = await api.patch(path, org.owner, {"capacity": 9})
    renamed = await api.patch(path, org.owner, {"name": "Renamed ticket"})
    for response in (price, below_active):
        assert response.status_code == 409
        assert code_of(response) == "ticket_type_locked"
    assert raised.status_code == 200
    assert renamed.status_code == 200


async def test_ticket_type_of_another_event_is_404(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="draft")
    other_event = await insert_event(api, org)
    path = events_path(org, other_event, "ticket-types", str(fx.ticket_type_id))
    assert (await api.patch(path, org.owner, {"capacity": 3})).status_code == 404


async def test_ticket_type_writes_require_events_manage(api: Api) -> None:
    org = await create_org(api)
    member = await api.persona("member", org)
    fx = await make_event(api, org, status="published")
    assert member is not None
    create = await api.post(
        events_path(org, fx.event_id, "ticket-types"), member, ticket_type_body()
    )
    patch = await api.patch(
        events_path(org, fx.event_id, "ticket-types", str(fx.ticket_type_id)),
        member,
        {"capacity": 3},
    )
    assert create.status_code == 403
    assert patch.status_code == 403


# ---- transitions -------------------------------------------------------------------------


async def test_publish_without_ticket_type_is_no_ticket_type(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    response = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert response.status_code == 409
    assert code_of(response) == "no_ticket_type"


async def test_publish_with_only_inactive_ticket_type_is_no_ticket_type(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    await insert_ticket_type(api, org, event_id, is_active=False)
    response = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert response.status_code == 409
    assert code_of(response) == "no_ticket_type"


async def test_publish_with_ticket_type_succeeds_once(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    await insert_ticket_type(api, org, event_id)
    first = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert first.status_code == 200
    assert first.json()["status"] == "published"
    assert first.json()["published_at"] is not None
    repeat = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert repeat.status_code == 409
    assert code_of(repeat) == "invalid_event_transition"


@pytest.mark.parametrize(
    "overrides",
    [
        {"format": "physical", "location": None},
        {"format": "online", "location": None, "online_url": None},
        {"format": "hybrid", "location": "Hall", "online_url": None},
        {"format": "hybrid", "location": None, "online_url": "https://meet.example.test/a"},
    ],
)
async def test_publish_requires_location_or_link_for_format(
    api: Api, overrides: dict[str, Any]
) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org, **overrides)
    await insert_ticket_type(api, org, event_id)
    response = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert response.status_code == 409
    assert code_of(response) == "event_incomplete"


async def test_publish_online_event_with_link_only(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(
        api, org, format="online", location=None, online_url="https://meet.example.test/a"
    )
    await insert_ticket_type(api, org, event_id)
    response = await api.post(events_path(org, event_id, "publish"), org.owner)
    assert response.status_code == 200


async def test_publish_requires_events_publish_permission(api: Api) -> None:
    org = await create_org(api)
    member = await api.persona("member", org)
    fx = await make_event(api, org, status="draft")
    assert member is not None
    response = await api.post(events_path(org, fx.event_id, "publish"), member)
    assert response.status_code in (403, 404)
    assert (await event_row(api, fx.event_id))["status"] == "draft"


async def test_cancel_requires_valid_reason_and_records_it(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    path = events_path(org, fx.event_id, "cancel")
    for body in ({}, {"reason": "no"}, {"reason": "r" * 501}, {"reason": "ok reason", "x": 1}):
        assert (await api.post(path, org.owner, body)).status_code == 422, body
    response = await api.post(path, org.owner, {"reason": "  Venue unavailable  "})
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert response.json()["cancel_reason"] == "Venue unavailable"
    repeat = await api.post(path, org.owner, {"reason": "Venue unavailable"})
    assert repeat.status_code == 409
    assert code_of(repeat) == "invalid_event_transition"


async def test_cancel_draft_is_allowed(api: Api) -> None:
    org = await create_org(api)
    event_id = await insert_event(api, org)
    response = await api.post(
        events_path(org, event_id, "cancel"), org.owner, {"reason": "Not going ahead"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


async def test_complete_before_end_is_event_not_ended(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published")
    response = await api.post(events_path(org, fx.event_id, "complete"), org.owner)
    assert response.status_code == 409
    assert code_of(response) == "event_not_ended"
    assert (await event_row(api, fx.event_id))["status"] == "published"


async def test_complete_after_end_then_archive(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="published", timeline=Timeline.ended())
    done = await api.post(events_path(org, fx.event_id, "complete"), org.owner)
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    repeat = await api.post(events_path(org, fx.event_id, "complete"), org.owner)
    assert code_of(repeat) == "invalid_event_transition"
    archived = await api.post(events_path(org, fx.event_id, "archive"), org.owner)
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    again = await api.post(events_path(org, fx.event_id, "archive"), org.owner)
    assert again.status_code == 409
    assert code_of(again) == "invalid_event_transition"


async def test_archive_cancelled_event_is_allowed(api: Api) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status="cancelled")
    response = await api.post(events_path(org, fx.event_id, "archive"), org.owner)
    assert response.status_code == 200
    assert response.json()["status"] == "archived"


@pytest.mark.parametrize(
    ("status", "action"),
    [
        ("draft", "complete"),
        ("draft", "archive"),
        ("published", "archive"),
        ("published", "publish"),
        ("cancelled", "publish"),
        ("cancelled", "complete"),
        ("completed", "publish"),
        ("archived", "archive"),
    ],
)
async def test_disallowed_transitions_are_409(api: Api, status: str, action: str) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status=status, timeline=Timeline.ended())
    path = events_path(org, fx.event_id, action)
    body = {"reason": "Some reason"} if action == "cancel" else None
    response = await api.post(path, org.owner, body)
    assert response.status_code == 409
    assert code_of(response) == "invalid_event_transition"
    assert (await event_row(api, fx.event_id))["status"] == status


@pytest.mark.parametrize("status", ["completed", "cancelled", "archived"])
async def test_cancel_after_terminal_status_is_409(api: Api, status: str) -> None:
    org = await create_org(api)
    fx = await make_event(api, org, status=status, timeline=Timeline.ended())
    response = await api.post(
        events_path(org, fx.event_id, "cancel"), org.owner, {"reason": "Too late now"}
    )
    assert response.status_code == 409
    assert code_of(response) == "invalid_event_transition"


# ---- visibility of drafts, filters, pagination -------------------------------------------


async def test_draft_is_hidden_from_callers_without_events_manage(api: Api) -> None:
    org = await create_org(api)
    member = await api.persona("member", org)
    manager = await api.persona("event_manager", org)
    assert member is not None
    assert manager is not None
    draft = await make_event(api, org, status="draft")
    published = await make_event(api, org, status="published")

    assert (await api.get(events_path(org, draft.event_id), member)).status_code == 404
    assert (await api.get(events_path(org, draft.event_id), manager)).status_code == 200
    assert (await api.get(events_path(org, published.event_id), member)).status_code == 200

    listed = (await api.get(events_path(org), member)).json()
    ids = {item["id"] for item in listed["items"]}
    assert str(published.event_id) in ids
    assert str(draft.event_id) not in ids
    only_drafts = await api.get(events_path(org), member, params={"status": "draft"})
    assert only_drafts.status_code == 200
    assert only_drafts.json()["items"] == []

    manager_ids = {i["id"] for i in (await api.get(events_path(org), manager)).json()["items"]}
    assert {str(draft.event_id), str(published.event_id)} <= manager_ids


async def test_list_status_filter(api: Api) -> None:
    org = await create_org(api)
    draft = await make_event(api, org, status="draft")
    published = await make_event(api, org, status="published")
    response = await api.get(events_path(org), org.owner, params={"status": "published"})
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["items"]}
    assert ids == {str(published.event_id)}
    assert str(draft.event_id) not in ids


async def test_list_rejects_unknown_status_and_bad_limit(api: Api) -> None:
    org = await create_org(api)
    for params in ({"status": "confirmed"}, {"status": "DRAFT"}, {"limit": "0"}, {"limit": "51"}):
        response = await api.get(events_path(org), org.owner, params=params)
        assert response.status_code == 422, params


@pytest.mark.parametrize("cursor", ["not-a-cursor", "!!!", "e30", "a" * 64])
async def test_list_rejects_malformed_cursor(api: Api, cursor: str) -> None:
    org = await create_org(api)
    response = await api.get(events_path(org), org.owner, params={"cursor": cursor})
    assert response.status_code == 422
    assert code_of(response) == "invalid_cursor"


async def test_list_cursor_pagination_returns_each_event_once_in_order(api: Api) -> None:
    org = await create_org(api)
    base = Timeline.upcoming()
    ids = []
    for day in range(5):
        shifted = Timeline.build(
            starts_at=base.starts_at + timedelta(days=day),
            ends_at=base.ends_at + timedelta(days=day),
            opens=base.registration_opens_at,
            closes=base.registration_closes_at + timedelta(days=day),
        )
        ids.append(str(await insert_event(api, org, timeline=shifted)))
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(6):
        params = {"limit": "2"}
        if cursor:
            params["cursor"] = cursor
        page = (await api.get(events_path(org), org.owner, params=params)).json()
        assert len(page["items"]) <= 2
        seen.extend(item["id"] for item in page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert cursor is None
    assert sorted(seen) == sorted(ids)
    assert len(seen) == len(set(seen))
    starts = [
        item["starts_at"]
        for item in (await api.get(events_path(org), org.owner, params={"limit": "50"})).json()[
            "items"
        ]
    ]
    assert starts == sorted(starts, reverse=True)


async def test_get_event_detail_for_manager_includes_capacity_and_counts(api: Api) -> None:
    org = await create_org(api)
    member = await api.persona("member", org)
    assert member is not None
    fx = await make_event(api, org, status="published", capacity=7)
    await insert_registration(api, fx)
    manager_view = (await api.get(events_path(org, fx.event_id), org.owner)).json()
    member_view = (await api.get(events_path(org, fx.event_id), member)).json()
    assert manager_view["ticket_types"][0]["capacity"] == 7
    assert manager_view["registration_counts"] == {"pending_payment": 0, "confirmed": 1}
    assert member_view["ticket_types"][0]["capacity"] is None
    assert member_view["registration_counts"] is None


async def test_unknown_event_id_is_404_and_malformed_id_is_404_or_422(api: Api) -> None:
    org = await create_org(api)
    assert (await api.get(events_path(org, uuid4()), org.owner)).status_code == 404
    response = await api.get(events_path(org, "not-a-uuid"), org.owner)
    assert response.status_code in (404, 422)
