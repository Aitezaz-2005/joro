"""Registration cancellation and ``GET /me/registrations`` (spec 06, task 8.5).

Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5, 10.7, 16.1, 16.2, 16.3.
Every test builds fresh organizations and users, so sibling tests can share the database.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from tests.api.events_support import (
    EventFx,
    active_check_in_count,
    active_registration_count,
    api_register,
    insert_check_in,
    insert_registration,
    make_event,
    registration_row,
)
from tests.support_org import Actor, Api, Org


def cancel_path(org: Org | UUID, registration_id: UUID | str) -> str:
    org_id = org.id if isinstance(org, Org) else org
    return f"/organizations/{org_id}/registrations/{registration_id}/cancel"


async def _setup(
    api: Api, *, price_minor: int = 0, capacity: int = 5
) -> tuple[Org, EventFx, Actor, UUID, str | None]:
    org = await api.org()
    fx = await make_event(api, org, price_minor=price_minor, capacity=capacity)
    member = await api.member(org)
    status = "pending_payment" if price_minor > 0 else "confirmed"
    reg_id, _, token = await insert_registration(
        api, fx, member, status=status, price_minor=price_minor
    )
    return org, fx, member, reg_id, token


# ---- cancellation ------------------------------------------------------------------------


async def test_registrant_cancels_own_registration(api: Api) -> None:
    org, fx, member, reg_id, _ = await _setup(api)
    audit_before = await api.audit_count(org.id, "registration.cancelled")

    response = await api.post(cancel_path(org, reg_id), member)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(reg_id)
    assert body["status"] == "cancelled"
    assert body["cancelled_at"] is not None
    assert "ticket_token" not in body and "ticket_token_hash" not in body
    row = await registration_row(api, reg_id)
    assert row["status"] == "cancelled"
    assert row["cancelled_by"] == member.user_id
    assert row["cancelled_at"] is not None
    assert row["ticket_token_hash"] is None
    assert await api.audit_count(org.id, "registration.cancelled") == audit_before + 1
    assert await active_registration_count(api, fx.event_id) == 0


async def test_paid_pending_registration_can_be_cancelled(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api, price_minor=5000)

    response = await api.post(cancel_path(org, reg_id), member)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"


async def test_manager_with_view_cancels_other_users_registration(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api)
    manager = await api.persona("event_manager", org)
    assert manager is not None

    response = await api.post(cancel_path(org, reg_id), manager)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    row = await registration_row(api, reg_id)
    assert row["cancelled_by"] == manager.user_id
    assert row["user_id"] == member.user_id
    assert row["ticket_token_hash"] is None


async def test_manager_without_view_gets_204_and_cancel_is_committed(api: Api) -> None:
    org, fx, member, reg_id, _ = await _setup(api)
    manage_only = await api.member(org)
    await api.grant(org, manage_only, await api.role(org, codes=("events.manage",)))

    response = await api.post(cancel_path(org, reg_id), manage_only)

    assert response.status_code == 204, response.text
    assert response.content == b""
    row = await registration_row(api, reg_id)
    assert row["status"] == "cancelled"
    assert row["cancelled_by"] == manage_only.user_id
    assert row["ticket_token_hash"] is None
    assert await active_registration_count(api, fx.event_id) == 0
    assert await api.audit_count(org.id, "registration.cancelled") == 1
    assert member.user_id == row["user_id"]


async def test_cancel_releases_capacity(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=1)
    first = await api.member(org)
    second = await api.member(org)
    reg_id, _, _ = await insert_registration(api, fx, first)

    full = await api_register(api, org, fx.event_id, fx.ticket_type_id, second)
    assert full.status_code == 409, full.text
    assert full.json()["error"]["code"] == "event_full"

    assert (await api.post(cancel_path(org, reg_id), first)).status_code == 200
    assert await active_registration_count(api, fx.event_id) == 0

    retry = await api_register(api, org, fx.event_id, fx.ticket_type_id, second)
    assert retry.status_code == 201, retry.text
    assert await active_registration_count(api, fx.event_id) == 1


async def test_repeat_cancel_is_invalid_transition(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api)
    assert (await api.post(cancel_path(org, reg_id), member)).status_code == 200
    audits = await api.audit_count(org.id, "registration.cancelled")
    cancelled_at = (await registration_row(api, reg_id))["cancelled_at"]

    response = await api.post(cancel_path(org, reg_id), member)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "invalid_registration_transition"
    assert await api.audit_count(org.id, "registration.cancelled") == audits
    assert (await registration_row(api, reg_id))["cancelled_at"] == cancelled_at


async def test_rejected_registration_cannot_be_cancelled(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=3000)
    member = await api.member(org)
    reg_id, _, _ = await insert_registration(
        api, fx, member, status="pending_payment", price_minor=3000
    )
    await api.conn.execute(
        "UPDATE public.event_registrations SET status = 'rejected' WHERE id = $1", reg_id
    )

    response = await api.post(cancel_path(org, reg_id), member)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "invalid_registration_transition"
    assert (await registration_row(api, reg_id))["status"] == "rejected"


async def test_cancel_after_check_in_is_refused_until_reversed(api: Api) -> None:
    org, fx, member, reg_id, _ = await _setup(api)
    await insert_check_in(api, fx, reg_id)

    response = await api.post(cancel_path(org, reg_id), member)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "registration_checked_in"
    row = await registration_row(api, reg_id)
    assert row["status"] == "confirmed"
    assert row["ticket_token_hash"] is not None
    assert await active_check_in_count(api, fx.event_id) == 1

    await api.conn.execute(
        "UPDATE public.event_checkins SET reversed_at = now(), reversed_by = $2,"
        " reversal_reason = 'Mistaken scan' WHERE registration_id = $1",
        reg_id,
        org.owner.user_id,
    )
    after = await api.post(cancel_path(org, reg_id), member)
    assert after.status_code == 200, after.text


async def test_stranger_member_gets_404_and_nothing_changes(api: Api) -> None:
    org, _, _, reg_id, token = await _setup(api)
    stranger = await api.persona("member", org)
    assert stranger is not None
    nonexistent = await api.post(cancel_path(org, uuid4()), stranger)
    before = await registration_row(api, reg_id)

    response = await api.post(cancel_path(org, reg_id), stranger)

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"
    assert response.json()["error"]["message"] == nonexistent.json()["error"]["message"]
    assert dict(await registration_row(api, reg_id)) == dict(before)
    assert await api.audit_count(org.id, "registration.cancelled") == 0
    assert token is not None and token not in response.text


async def test_non_member_and_foreign_org_get_404(api: Api) -> None:
    org, _, _, reg_id, _ = await _setup(api)
    outsider = await api.user()
    other = await api.org()

    as_outsider = await api.post(cancel_path(org, reg_id), outsider)
    via_other_org = await api.post(cancel_path(other, reg_id), other.owner)

    assert as_outsider.status_code == 404, as_outsider.text
    assert via_other_org.status_code == 404, via_other_org.text
    assert (await registration_row(api, reg_id))["status"] == "confirmed"


async def test_cancel_requires_authentication_and_valid_id(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api)

    anonymous = await api.post(cancel_path(org, reg_id), None)
    malformed = await api.post(cancel_path(org, "not-a-uuid"), member)

    assert anonymous.status_code == 401
    assert malformed.status_code in (404, 422)
    assert (await registration_row(api, reg_id))["status"] == "confirmed"


# ---- GET /me/registrations ---------------------------------------------------------------


async def test_my_registrations_lists_only_own_rows_across_organizations(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    user = await api.user()
    other = await api.user()
    fx_a = await make_event(api, org_a)
    fx_b = await make_event(api, org_b, price_minor=2500)
    fx_other = await make_event(api, org_a)
    own_a, _, _ = await insert_registration(api, fx_a, user)
    own_b, _, _ = await insert_registration(
        api, fx_b, user, status="pending_payment", price_minor=2500
    )
    foreign, _, _ = await insert_registration(api, fx_other, other)

    response = await api.get("/me/registrations", user)

    assert response.status_code == 200, response.text
    body = response.json()
    items = {item["id"]: item for item in body["items"]}
    assert set(items) == {str(own_a), str(own_b)}
    assert str(foreign) not in response.text
    assert items[str(own_a)]["status"] == "confirmed"
    assert items[str(own_b)]["status"] == "pending_payment"
    assert items[str(own_a)]["organization_name"] == org_a.name
    assert items[str(own_a)]["event_id"] == str(fx_a.event_id)
    assert items[str(own_a)]["event_title"]
    assert items[str(own_a)]["starts_at"]
    for item in items.values():
        assert set(item) == {
            "id",
            "event_id",
            "event_title",
            "starts_at",
            "organization_id",
            "organization_name",
            "status",
            "registration_state",
            "timing_state",
        }
    for secret in ("ticket_token", "ticket_version", "email"):
        assert secret not in response.text

    other_view = await api.get("/me/registrations", other)
    assert [i["id"] for i in other_view.json()["items"]] == [str(foreign)]


async def test_my_registrations_includes_cancelled_and_reflects_cancel(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api)
    assert (await api.post(cancel_path(org, reg_id), member)).status_code == 200

    response = await api.get("/me/registrations", member)

    assert response.status_code == 200, response.text
    statuses = {i["id"]: i["status"] for i in response.json()["items"]}
    assert statuses == {str(reg_id): "cancelled"}


async def test_my_registrations_hides_organizations_that_are_not_approved(api: Api) -> None:
    user = await api.user()
    approved = await api.org()
    fx_ok = await make_event(api, approved)
    visible, _, _ = await insert_registration(api, fx_ok, user)

    hidden_ids: list[UUID] = []
    for status, reason in (
        ("pending", None),
        ("rejected", "Not eligible"),
        ("suspended", "Review"),
    ):
        org = await api.org(status=status, reason=reason)
        fx = await make_event(api, org)
        reg_id, _, _ = await insert_registration(api, fx, user)
        hidden_ids.append(reg_id)

    response = await api.get("/me/registrations", user)

    assert response.status_code == 200, response.text
    assert [i["id"] for i in response.json()["items"]] == [str(visible)]
    for hidden in hidden_ids:
        assert str(hidden) not in response.text


async def test_my_registrations_hides_org_after_it_is_suspended(api: Api) -> None:
    org, _, member, reg_id, _ = await _setup(api)
    before = await api.get("/me/registrations", member)
    assert [i["id"] for i in before.json()["items"]] == [str(reg_id)]

    await api.conn.execute(
        "UPDATE public.organizations SET status = 'suspended', status_reason = 'Review'"
        " WHERE id = $1",
        org.id,
    )

    after = await api.get("/me/registrations", member)
    assert after.status_code == 200, after.text
    assert after.json()["items"] == []


async def test_my_registrations_empty_and_unauthenticated(api: Api) -> None:
    user = await api.user()

    empty = await api.get("/me/registrations", user)
    anonymous = await api.get("/me/registrations", None)

    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None}
    assert anonymous.status_code == 401


async def test_my_registrations_paginates_with_cursor(api: Api) -> None:
    org = await api.org()
    user = await api.user()
    ids: set[str] = set()
    for _ in range(3):
        fx = await make_event(api, org)
        reg_id, _, _ = await insert_registration(api, fx, user)
        ids.add(str(reg_id))

    first = await api.get("/me/registrations", user, params={"limit": "2"})
    assert first.status_code == 200, first.text
    page_one = first.json()
    assert len(page_one["items"]) == 2
    assert page_one["next_cursor"]
    second = await api.get(
        "/me/registrations", user, params={"limit": "2", "cursor": page_one["next_cursor"]}
    )
    assert second.status_code == 200, second.text
    page_two = second.json()

    seen = [i["id"] for i in page_one["items"]] + [i["id"] for i in page_two["items"]]
    assert sorted(seen) == sorted(ids)
    assert page_two["next_cursor"] is None

    bad = await api.get("/me/registrations", user, params={"cursor": "!!bad!!"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_cursor"


async def test_registering_then_cancelling_shows_in_my_registrations(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    member = await api.member(org)

    created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)
    assert created.status_code == 201, created.text
    reg_id = created.json()["id"]
    listed = await api.get("/me/registrations", member)
    assert [(i["id"], i["status"]) for i in listed.json()["items"]] == [(reg_id, "confirmed")]
