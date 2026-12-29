"""QR token misuse tests (spec 06, task 8.8).

Unusable tokens (invalid, malformed, rotated, cancelled registration, wrong event, foreign
organization) all return one identical 404 ``ticket_not_found`` body. A reused token returns
``ticket_already_used``. Tokens and hashes never reach logs, error bodies, or audit rows. A
ticket token is not an access token, and ``attendance.scan`` is checked before the body is read.
Every test uses a fresh organization and fresh users.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from structlog.testing import capture_logs

from app.events.tokens import hash_token
from tests.api.events_support import (
    Timeline,
    active_check_in_count,
    api_scan,
    build_personas,
    events_path,
    insert_registration,
    make_event,
    new_ticket_token,
    set_ticket_token,
)
from tests.support_org import API, Api, normalize


def _code(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])


async def _expected_unknown(api: Api, fx: Any, actor: Any) -> httpx.Response:
    response = await api_scan(api, fx.org, fx.event_id, new_ticket_token(), actor)
    assert response.status_code == 404
    assert _code(response) == "ticket_not_found"
    return response


async def test_unusable_tokens_return_one_identical_404(api: Api) -> None:
    org = await api.org()
    other_org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    other_event = await make_event(api, org, timeline=Timeline.running())
    foreign_fx = await make_event(api, other_org, timeline=Timeline.running())
    owner = org.owner

    rotated_id, _, rotated_old = await insert_registration(api, fx)
    assert rotated_old is not None
    await set_ticket_token(api, rotated_id)
    registrant = await api.member(org)
    cancelled_id, cancelled_user, cancelled_token = await insert_registration(api, fx, registrant)
    assert cancelled_token is not None
    cancel = await api.post(
        f"/organizations/{org.id}/registrations/{cancelled_id}/cancel", cancelled_user, {}
    )
    assert cancel.status_code == 200, cancel.text
    _, _, wrong_event_token = await insert_registration(api, other_event)
    _, _, foreign_token = await insert_registration(api, foreign_fx)
    assert wrong_event_token and foreign_token

    expected = await _expected_unknown(api, fx, owner)
    tokens = [
        new_ticket_token(),
        "x",
        "a" * 42,
        "a" * 44,
        "!" * 43,
        " ",
        rotated_old,
        cancelled_token,
        wrong_event_token,
        foreign_token,
    ]
    before = await active_check_in_count(api, fx.event_id)
    for token in tokens:
        got = await api_scan(api, org, fx.event_id, token, owner)
        assert got.status_code == 404, token
        assert normalize(got) == normalize(expected), token
    assert await active_check_in_count(api, fx.event_id) == before
    assert await active_check_in_count(api, other_event.event_id) == 0
    assert await active_check_in_count(api, foreign_fx.event_id) == 0


async def test_over_512_characters_is_422(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    response = await api_scan(api, org, fx.event_id, "a" * 513, org.owner)
    assert response.status_code == 422
    exact = await api_scan(api, org, fx.event_id, "a" * 512, org.owner)
    assert exact.status_code == 404
    assert _code(exact) == "ticket_not_found"


async def test_reused_token_is_ticket_already_used(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    _, _, token = await insert_registration(api, fx)
    assert token is not None

    first = await api_scan(api, org, fx.event_id, token, org.owner)
    second = await api_scan(api, org, fx.event_id, token, org.owner)

    assert first.status_code == 201, first.text
    assert second.status_code == 409
    assert _code(second) == "ticket_already_used"
    assert await active_check_in_count(api, fx.event_id) == 1


async def test_token_and_hash_never_appear_in_logs_errors_or_audit(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    _, _, token = await insert_registration(api, fx)
    assert token is not None
    digest = hash_token(token)
    unknown = new_ticket_token()
    responses: list[httpx.Response] = []

    with capture_logs() as logs:
        responses.append(await api_scan(api, org, fx.event_id, unknown, org.owner))
        responses.append(await api_scan(api, org, fx.event_id, "bad token", org.owner))
        responses.append(await api_scan(api, org, fx.event_id, token, org.owner))
        responses.append(await api_scan(api, org, fx.event_id, token, org.owner))  # reused

    assert [r.status_code for r in responses] == [404, 404, 201, 409]
    log_text = json.dumps(logs, default=str)
    for secret in (token, digest, unknown):
        assert secret not in log_text
        for response in responses[:2] + responses[3:]:
            assert secret not in response.text
    assert any(entry.get("event") == "check_in_rejected" for entry in logs)
    audit = await api.conn.fetch(
        "SELECT metadata::text AS m, action FROM public.audit_logs WHERE organization_id = $1",
        org.id,
    )
    assert audit
    for row in audit:
        for secret in (token, digest, unknown):
            assert secret not in (row["m"] or "")
            assert secret not in row["action"]


async def test_ticket_token_is_not_an_access_token(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    _, _, token = await insert_registration(api, fx)
    assert token is not None

    response = await api.client.post(
        API + events_path(org, fx.event_id, "check-ins"),
        headers={"Authorization": f"Bearer {token}"},
        json={"token": token},
    )
    assert response.status_code == 401, response.text
    assert await active_check_in_count(api, fx.event_id) == 0


async def test_scan_permission_is_checked_before_the_body_is_read(api: Api) -> None:
    personas = await build_personas(api)
    org = personas.org
    fx = await make_event(api, org, timeline=Timeline.running())
    path = events_path(org, fx.event_id, "check-ins")
    invalid_bodies: list[Any] = [{}, {"token": 5}, {"token": "a" * 513}, {"extra": 1}]

    for actor in (personas.member, personas.view_only):
        for body in [*invalid_bodies, {"token": new_ticket_token()}]:
            response = await api.post(path, actor, body)
            assert response.status_code == 403, (body, response.text)
    outsider = await api.post(path, personas.non_member, invalid_bodies[0])
    assert outsider.status_code == 404
    # With the permission the same invalid bodies are validation errors.
    for body in invalid_bodies:
        response = await api.post(path, personas.scan_only, body)
        assert response.status_code == 422, (body, response.text)
