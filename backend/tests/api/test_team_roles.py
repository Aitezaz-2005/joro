"""Three UI roles on the existing RBAC (spec 09, Requirement 5).

Owner = the owner membership. Manager = the Administrator template. Check-in Staff = the
new check_in_staff template (attendance.scan and attendance.view only).
"""

from __future__ import annotations

from tests.api.events_support import (
    Timeline,
    api_create_event,
    api_scan,
    events_path,
    insert_registration,
    make_event,
)
from tests.support_org import Actor, Api, Org


async def _staff(api: Api, org: Org) -> Actor:
    user = await api.member(org)
    await api.grant(org, user, await api.template_role(org, "check_in_staff"))
    return user


async def _manager(api: Api, org: Org) -> Actor:
    user = await api.member(org)
    await api.grant(org, user, await api.template_role(org, "administrator"))
    return user


def _code(response: object) -> str:
    return str(response.json()["error"]["code"])  # type: ignore[attr-defined]


# ---- Check-in Staff ---------------------------------------------------------------------


async def test_check_in_staff_can_scan_and_view_attendance(api: Api) -> None:
    org = await api.org()
    staff = await _staff(api, org)
    fx = await make_event(api, org, timeline=Timeline.running())
    _reg, _user, token = await insert_registration(api, fx)
    assert token is not None
    assert (await api_scan(api, org, fx.event_id, token, staff)).status_code == 201
    attendance = await api.get(events_path(org, fx.event_id, "attendance"), staff)
    assert attendance.status_code == 200


async def test_check_in_staff_cannot_edit_events_or_the_team(api: Api) -> None:
    org = await api.org()
    staff = await _staff(api, org)
    fx = await make_event(api, org)
    target = await api.member(org)
    target_membership = await api.membership_id(org, target)
    staff_role = await api.template_role(org, "check_in_staff")

    denied = {
        "create event": await api_create_event(api, org, staff),
        "edit event": await api.patch(events_path(org, fx.event_id), staff, {"title": "Hacked"}),
        "publish": await api.post(events_path(org, fx.event_id, "publish"), staff),
        "cancel": await api.post(
            events_path(org, fx.event_id, "cancel"), staff, {"reason": "No reason"}
        ),
        "list registrations": await api.get(events_path(org, fx.event_id, "registrations"), staff),
        "invite": await api.invite(org, staff, role_ids=[staff_role]),
        "change role": await api.call(
            "PUT",
            f"/organizations/{org.id}/memberships/{target_membership}/roles",
            staff,
            {"role_ids": [str(staff_role)]},
        ),
        "remove member": await api.post(
            f"/organizations/{org.id}/memberships/{target_membership}/decision",
            staff,
            {"decision": "remove"},
        ),
        "list members": await api.get(f"/organizations/{org.id}/memberships", staff),
    }
    for name, response in denied.items():
        assert response.status_code == 403, (name, response.status_code, response.text)


async def test_check_in_staff_cannot_reverse_a_check_in(api: Api) -> None:
    org = await api.org()
    staff = await _staff(api, org)
    fx = await make_event(api, org, timeline=Timeline.running())
    _reg, _user, token = await insert_registration(api, fx)
    assert token is not None
    scan = await api_scan(api, org, fx.event_id, token, staff)
    assert scan.status_code == 201
    check_in_id = await api.conn.fetchval(
        "SELECT id FROM public.event_checkins WHERE event_id = $1", fx.event_id
    )
    reversal = await api.post(
        f"/organizations/{org.id}/check-ins/{check_in_id}/reversal", staff, {"reason": "Oops"}
    )
    assert reversal.status_code == 403


# ---- Manager ----------------------------------------------------------------------------


async def test_manager_runs_events_and_team(api: Api) -> None:
    org = await api.org()
    manager = await _manager(api, org)
    assert (await api_create_event(api, org, manager)).status_code == 201
    staff_role = await api.template_role(org, "check_in_staff")
    invite = await api.invite(org, manager, role_ids=[staff_role])
    assert invite.status_code == 201, invite.text
    assert invite.json()["delivery"] == "development_simulation"
    member = await api.member(org)
    membership = await api.membership_id(org, member)
    change = await api.call(
        "PUT",
        f"/organizations/{org.id}/memberships/{membership}/roles",
        manager,
        {"role_ids": [str(staff_role)]},
    )
    assert change.status_code == 200, change.text


async def test_manager_cannot_remove_or_demote_the_owner(api: Api) -> None:
    org = await api.org()
    manager = await _manager(api, org)
    owner_membership = await api.membership_id(org, org.owner)
    remove = await api.post(
        f"/organizations/{org.id}/memberships/{owner_membership}/decision",
        manager,
        {"decision": "remove"},
    )
    demote = await api.call(
        "PUT",
        f"/organizations/{org.id}/memberships/{owner_membership}/roles",
        manager,
        {"role_ids": [str(await api.template_role(org, "check_in_staff"))]},
    )
    assert remove.status_code in (403, 409) and _code(remove) in (
        "owner_protected",
        "escalation_not_allowed",
    )
    assert demote.status_code in (403, 409)
    assert await api.conn.fetchval(
        "SELECT is_owner FROM public.organization_memberships WHERE id = $1", owner_membership
    )


# ---- last-owner protection --------------------------------------------------------------


async def test_owner_cannot_remove_demote_or_leave_as_last_owner(api: Api) -> None:
    org = await api.org()
    owner_membership = await api.membership_id(org, org.owner)
    remove = await api.post(
        f"/organizations/{org.id}/memberships/{owner_membership}/decision",
        org.owner,
        {"decision": "remove"},
    )
    demote = await api.call(
        "PUT",
        f"/organizations/{org.id}/memberships/{owner_membership}/roles",
        org.owner,
        {"role_ids": [str(await api.template_role(org, "administrator"))]},
    )
    leave = await api.post(f"/organizations/{org.id}/memberships/me/leave", org.owner)
    for response in (remove, demote, leave):
        assert response.status_code in (403, 409), response.text
    row = await api.conn.fetchrow(
        "SELECT status, is_owner FROM public.organization_memberships WHERE id = $1",
        owner_membership,
    )
    assert row["status"] == "active" and row["is_owner"] is True
    owners = await api.conn.fetchval(
        "SELECT count(*) FROM public.organization_memberships"
        " WHERE organization_id = $1 AND is_owner AND status = 'active'",
        org.id,
    )
    assert owners == 1


async def test_owner_can_change_a_role_and_remove_a_member(api: Api) -> None:
    org = await api.org()
    member = await _manager(api, org)
    membership = await api.membership_id(org, member)
    staff_role = await api.template_role(org, "check_in_staff")
    change = await api.call(
        "PUT",
        f"/organizations/{org.id}/memberships/{membership}/roles",
        org.owner,
        {"role_ids": [str(staff_role)]},
    )
    assert change.status_code == 200
    assert [r["id"] for r in change.json()["roles"]] == [str(staff_role)]
    remove = await api.post(
        f"/organizations/{org.id}/memberships/{membership}/decision",
        org.owner,
        {"decision": "remove"},
    )
    assert remove.status_code == 200, remove.text
    assert remove.json()["status"] == "removed"
    # Team changes are audited.
    assert await api.audit_count(org.id, "membership.removed") >= 1


async def test_team_routes_of_another_organization_are_404(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    member_b = await api.member(org_b)
    membership_b = await api.membership_id(org_b, member_b)
    role_b = await api.template_role(org_b, "check_in_staff")
    # Owner of A targets B's membership through A's path, and B's path directly.
    via_a = await api.call(
        "PUT",
        f"/organizations/{org_a.id}/memberships/{membership_b}/roles",
        org_a.owner,
        {"role_ids": [str(role_b)]},
    )
    via_b = await api.post(
        f"/organizations/{org_b.id}/memberships/{membership_b}/decision",
        org_a.owner,
        {"decision": "remove"},
    )
    assert via_a.status_code == 404
    assert via_b.status_code == 404
