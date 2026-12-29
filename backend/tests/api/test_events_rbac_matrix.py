"""RBAC matrix for every spec 06 write and permission-gated endpoint (task 8.1).

Validates: Requirements 12.12, 14.3, 18.3, 18.4, 19.1, 19.7, 25.2.

For each endpoint one allowed persona succeeds and every denied persona gets the documented
status: no token 401, non-member / pending / suspended / Platform Administrator without
membership 404, member without the code 403. The check order is 401, 404, 403, 422. Every test
builds fresh organizations and users, so sibling tests can share the database.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import uuid4

import httpx
import pytest

from tests.api.events_support import (
    Personas,
    Timeline,
    build_personas,
    event_body,
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
    ticket_type_body,
)
from tests.support_org import Api

NO_MEMBERSHIP = ("non_member", "pending", "suspended", "platform_admin")
SUCCESS = {200, 201, 204, 409}


@dataclass(frozen=True)
class Call:
    method: str
    path: str
    body: dict[str, object] | None
    invalid_body: dict[str, object] | None = None


Builder = Callable[[Api, Personas], Awaitable[Call]]


@dataclass(frozen=True)
class Endpoint:
    name: str
    build: Builder
    allowed: str
    # Personas with a membership but without the permission (403).
    forbidden: tuple[str, ...]


async def _create_event(api: Api, p: Personas) -> Call:
    return Call("POST", events_path(p.org), event_body(), {})


async def _patch_event(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, status="draft")
    return Call("PATCH", events_path(p.org, fx.event_id), {"title": "New title"}, {})


async def _publish(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, status="draft")
    return Call("POST", events_path(p.org, fx.event_id, "publish"), None)


async def _cancel_event(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org)
    return Call("POST", events_path(p.org, fx.event_id, "cancel"), {"reason": "Venue closed"}, {})


async def _complete(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, timeline=Timeline.ended())
    return Call("POST", events_path(p.org, fx.event_id, "complete"), None)


async def _archive(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, status="cancelled")
    return Call("POST", events_path(p.org, fx.event_id, "archive"), None)


async def _create_ticket_type(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, status="draft")
    return Call("POST", events_path(p.org, fx.event_id, "ticket-types"), ticket_type_body(), {})


async def _patch_ticket_type(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, status="draft")
    path = events_path(p.org, fx.event_id, "ticket-types", str(fx.ticket_type_id))
    return Call("PATCH", path, {"capacity": 20}, {})


async def _scan(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, timeline=Timeline.running())
    _, _, token = await insert_registration(api, fx, await api.member(p.org))
    assert token is not None
    return Call("POST", events_path(p.org, fx.event_id, "check-ins"), {"token": token}, {})


async def _manual(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, timeline=Timeline.running())
    reg_id, _, _ = await insert_registration(api, fx, await api.member(p.org))
    body: dict[str, object] = {"registration_id": str(reg_id)}
    return Call("POST", events_path(p.org, fx.event_id, "check-ins", "manual"), body, {})


async def _reverse(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org, timeline=Timeline.running())
    reg_id, _, _ = await insert_registration(api, fx, await api.member(p.org))
    check_in_id = await insert_check_in(api, fx, reg_id)
    path = f"/organizations/{p.org.id}/check-ins/{check_in_id}/reversal"
    return Call("POST", path, {"reason": "Scanned by mistake"}, {})


async def _list_registrations(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org)
    return Call("GET", events_path(p.org, fx.event_id, "registrations"), None)


async def _attendance(api: Api, p: Personas) -> Call:
    fx = await make_event(api, p.org)
    return Call("GET", events_path(p.org, fx.event_id, "attendance"), None)


MANAGE_DENIED = ("scan_only", "view_only", "member")

PERMISSION_ENDPOINTS = [
    Endpoint("create_event", _create_event, "event_manager", MANAGE_DENIED),
    Endpoint("patch_event", _patch_event, "event_manager", MANAGE_DENIED),
    Endpoint("publish", _publish, "event_manager", MANAGE_DENIED),
    Endpoint("cancel_event", _cancel_event, "event_manager", MANAGE_DENIED),
    Endpoint("complete", _complete, "event_manager", MANAGE_DENIED),
    Endpoint("archive", _archive, "event_manager", MANAGE_DENIED),
    Endpoint("create_ticket_type", _create_ticket_type, "event_manager", MANAGE_DENIED),
    Endpoint("patch_ticket_type", _patch_ticket_type, "event_manager", MANAGE_DENIED),
    Endpoint("scan", _scan, "scan_only", ("view_only", "member")),
    Endpoint("manual_check_in", _manual, "scan_only", ("view_only", "member")),
    # A scan-only user must not reverse (Requirement 19.7). The owner holds every code.
    Endpoint("reverse", _reverse, "owner", ("scan_only", "view_only", "member")),
    Endpoint("list_registrations", _list_registrations, "view_only", ("scan_only", "member")),
    Endpoint("attendance", _attendance, "view_only", ("scan_only", "member")),
]


async def _send(
    api: Api, p: Personas, call: Call, who: str, body: object = "default"
) -> httpx.Response:
    actor = p.by_name("anonymous" if who == "anonymous" else who)
    payload = call.body if body == "default" else body
    return await api.call(call.method, call.path, actor, payload)


def _ids(endpoints: list[Endpoint]) -> list[str]:
    return [e.name for e in endpoints]


@pytest.mark.parametrize("endpoint", PERMISSION_ENDPOINTS, ids=_ids(PERMISSION_ENDPOINTS))
async def test_permission_matrix(api: Api, endpoint: Endpoint) -> None:
    p = await build_personas(api)
    call = await endpoint.build(api, p)

    assert (await _send(api, p, call, "anonymous")).status_code == 401
    for who in NO_MEMBERSHIP:
        response = await _send(api, p, call, who)
        assert response.status_code == 404, (endpoint.name, who, response.text)
    for who in endpoint.forbidden:
        response = await _send(api, p, call, who)
        assert response.status_code == 403, (endpoint.name, who, response.text)
        assert response.json()["error"]["code"] == "forbidden", (endpoint.name, who)

    allowed = await _send(api, p, call, endpoint.allowed)
    assert allowed.status_code in SUCCESS, (endpoint.name, allowed.status_code, allowed.text)


@pytest.mark.parametrize(
    "endpoint",
    [
        e
        for e in PERMISSION_ENDPOINTS
        if e.name
        in {
            "create_event",
            "patch_event",
            "cancel_event",
            "create_ticket_type",
            "patch_ticket_type",
            "scan",
            "manual_check_in",
            "reverse",
        }
    ],
    ids=lambda e: e.name,
)
async def test_check_order_401_404_403_422(api: Api, endpoint: Endpoint) -> None:
    p = await build_personas(api)
    call = await endpoint.build(api, p)
    assert call.invalid_body is not None
    bad = call.invalid_body

    assert (await _send(api, p, call, "anonymous", bad)).status_code == 401
    for who in NO_MEMBERSHIP:
        assert (await _send(api, p, call, who, bad)).status_code == 404, (endpoint.name, who)
    for who in endpoint.forbidden:
        assert (await _send(api, p, call, who, bad)).status_code == 403, (endpoint.name, who)
    response = await _send(api, p, call, endpoint.allowed, bad)
    assert response.status_code == 422, (endpoint.name, response.text)


# ---- routes open to any active member (no permission code) ------------------------------


async def test_member_routes_deny_without_active_membership(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    reg_id, _, _ = await insert_registration(api, fx, p.member)
    calls = [
        Call("GET", events_path(p.org), None),
        Call("GET", events_path(p.org, fx.event_id), None),
        Call(
            "POST",
            events_path(p.org, fx.event_id, "registrations"),
            {"ticket_type_id": str(fx.ticket_type_id)},
        ),
        Call("POST", f"/organizations/{p.org.id}/registrations/{reg_id}/cancel", None),
        Call("POST", f"/organizations/{p.org.id}/registrations/{reg_id}/ticket", None),
    ]
    for call in calls:
        assert (await _send(api, p, call, "anonymous")).status_code == 401, call.path
        for who in NO_MEMBERSHIP:
            response = await _send(api, p, call, who)
            assert response.status_code == 404, (call.method, call.path, who, response.text)


async def test_registration_routes_need_no_permission_code(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    register = Call(
        "POST",
        events_path(p.org, fx.event_id, "registrations"),
        {"ticket_type_id": str(fx.ticket_type_id)},
    )
    # A member holding no events permission may register and read the event.
    assert (await _send(api, p, register, "member")).status_code == 201
    assert (await api.get(events_path(p.org, fx.event_id), p.member)).status_code == 200
    assert (await api.get(events_path(p.org), p.member)).status_code == 200


async def test_ticket_and_cancel_are_registrant_scoped(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org)
    reg_id, _, _ = await insert_registration(api, fx, p.member)
    ticket = f"/organizations/{p.org.id}/registrations/{reg_id}/ticket"
    # Even the owner cannot issue a ticket for another user's registration (Requirement 11.1).
    assert (await api.post(ticket, p.owner)).status_code in {403, 404}
    assert (await api.post(ticket, p.view_only)).status_code in {403, 404}
    assert (await api.post(ticket, p.member)).status_code == 200
    # A member without events.manage cannot cancel another user's registration.
    other, _, _ = await insert_registration(api, fx, p.view_only)
    cancel_other = f"/organizations/{p.org.id}/registrations/{other}/cancel"
    assert (await api.post(cancel_other, p.member)).status_code in {403, 404}
    assert (await api.post(cancel_other, p.event_manager)).status_code in {200, 204}


async def test_draft_event_hidden_without_manage(api: Api) -> None:
    p = await build_personas(api)
    fx = await make_event(api, p.org, status="draft")
    path = events_path(p.org, fx.event_id)
    assert (await api.get(path, p.member)).status_code == 404
    assert (await api.get(path, p.event_manager)).status_code == 200


async def test_unknown_event_returns_404_before_403_on_listings(api: Api) -> None:
    p = await build_personas(api)
    missing = uuid4()
    for tail in ("registrations", "attendance"):
        path = events_path(p.org, missing, tail)
        assert (await api.get(path, p.member)).status_code == 404, tail
