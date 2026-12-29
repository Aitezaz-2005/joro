"""Audit rows for events, ticket types, registrations, tickets, and check-ins (spec 06, 8.11).

Validates: Requirements 3.9, 4.10, 5.8, 5.9, 7.5, 10.6, 11.7, 12.8, 12.9, 13.5, 14.4, 20.1,
20.5, 25.9. Every test builds its own organization, so audit rows are counted per organization.
"""

from __future__ import annotations

import json
import re
from typing import Any
from uuid import UUID, uuid4

from tests.api.events_support import (
    EventFx,
    Timeline,
    api_create_event,
    api_register,
    api_scan,
    event_body,
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
    new_ticket_token,
    set_event_status,
    ticket_type_body,
    token_hash,
)
from tests.support_org import Actor, Api, Org

DESCRIPTION_TEXT = "Secret description marker 7f3a"
CANCEL_REASON = "Venue flooded marker 91bc"
REVERSAL_REASON = "Mistaken scan marker 4d2e"

ALL_ACTIONS = {
    "event.created",
    "event.updated",
    "event.published",
    "event.cancelled",
    "event.completed",
    "event.archived",
    "ticket_type.created",
    "ticket_type.updated",
    "registration.created",
    "registration.cancelled",
    "ticket.issued",
    "checkin.recorded",
    "checkin.reversed",
}

_FORBIDDEN_KEY = re.compile(r"token|hash|email|description|reason(?!_length)", re.IGNORECASE)


def _cancel_path(org: Org, registration_id: UUID | str) -> str:
    return f"/organizations/{org.id}/registrations/{registration_id}/cancel"


def _ticket_path(org: Org, registration_id: UUID | str) -> str:
    return f"/organizations/{org.id}/registrations/{registration_id}/ticket"


def _reversal_path(org: Org, check_in_id: UUID | str) -> str:
    return f"/organizations/{org.id}/check-ins/{check_in_id}/reversal"


async def _rows(api: Api, org: Org, since: int = 0) -> list[dict[str, Any]]:
    records = await api.conn.fetch(
        "SELECT seq, action, actor_user_id, target_type, target_id, metadata"
        " FROM public.audit_logs WHERE organization_id = $1 AND seq > $2 ORDER BY seq",
        org.id,
        since,
    )
    rows: list[dict[str, Any]] = []
    for r in records:
        row = dict(r)
        if isinstance(row["metadata"], str):
            row["metadata"] = json.loads(row["metadata"])
        rows.append(row)
    return rows


async def _last_seq(api: Api, org: Org) -> int:
    rows = await _rows(api, org)
    return int(rows[-1]["seq"]) if rows else 0


async def _new(api: Api, org: Org, since: int) -> list[dict[str, Any]]:
    """Audit rows written for ``org`` after ``since``, excluding unrelated stage 4 rows."""
    return [r for r in await _rows(api, org, since) if r["action"] in ALL_ACTIONS]


async def _expect(
    api: Api, org: Org, since: int, *actions: str, actor: Actor | None = None
) -> list[dict[str, Any]]:
    rows = await _new(api, org, since)
    assert [r["action"] for r in rows] == list(actions)
    if actor is not None:
        assert {r["actor_user_id"] for r in rows} == {actor.user_id}
    return rows


def _walk(value: Any) -> list[tuple[str | None, Any]]:
    """Every (key, scalar) pair in a JSON value. Keys are None for list items."""
    pairs: list[tuple[str | None, Any]] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            pairs.append((key, None))
            pairs.extend(_walk(inner) if isinstance(inner, dict | list) else [(key, inner)])
    elif isinstance(value, list):
        for inner in value:
            pairs.extend(_walk(inner) if isinstance(inner, dict | list) else [(None, inner)])
    return pairs


def _assert_clean(rows: list[dict[str, Any]], secrets: list[str]) -> None:
    for row in rows:
        text = json.dumps(row["metadata"])
        for key, scalar in _walk(row["metadata"]):
            assert not _FORBIDDEN_KEY.search(key or ""), (row["action"], key)
            assert not (isinstance(scalar, str) and "@" in scalar), (row["action"], key)
        for secret in secrets:
            assert secret not in text, (row["action"], "secret value in metadata")
        assert len(json.dumps(row["metadata"])) < 2000


async def _published_event(api: Api, org: Org) -> EventFx:
    return await make_event(api, org, timeline=Timeline.upcoming())


# ---- one row per action ------------------------------------------------------------------


async def test_event_and_ticket_type_actions_write_one_row_each(api: Api) -> None:
    org = await api.org()
    owner = org.owner
    secrets = [DESCRIPTION_TEXT, CANCEL_REASON]
    start = await _last_seq(api, org)

    created = await api_create_event(api, org, owner, description=DESCRIPTION_TEXT)
    assert created.status_code == 201, created.text
    event_id = UUID(created.json()["id"])
    rows = await _expect(api, org, start, "event.created", actor=owner)
    assert rows[0]["target_type"] == "event" and rows[0]["target_id"] == event_id
    assert rows[0]["metadata"]["event_id"] == str(event_id)
    seq = await _last_seq(api, org)

    updated = await api.patch(
        events_path(org, event_id),
        owner,
        {"title": f"Renamed {uuid4().hex[:6]}", "description": DESCRIPTION_TEXT + " v2"},
    )
    assert updated.status_code == 200, updated.text
    rows = await _expect(api, org, seq, "event.updated", actor=owner)
    assert rows[0]["metadata"]["changed_fields"] == ["description", "title"]
    seq = await _last_seq(api, org)

    tt = await api.post(events_path(org, event_id, "ticket-types"), owner, ticket_type_body())
    assert tt.status_code == 201, tt.text
    tt_id = UUID(tt.json()["id"])
    rows = await _expect(api, org, seq, "ticket_type.created", actor=owner)
    assert rows[0]["target_type"] == "ticket_type" and rows[0]["target_id"] == tt_id
    assert rows[0]["metadata"] == {"event_id": str(event_id), "ticket_type_id": str(tt_id)}
    seq = await _last_seq(api, org)

    patched = await api.patch(
        events_path(org, event_id, "ticket-types", str(tt_id)), owner, {"capacity": 25}
    )
    assert patched.status_code == 200, patched.text
    rows = await _expect(api, org, seq, "ticket_type.updated", actor=owner)
    assert rows[0]["metadata"]["changed_fields"] == ["capacity"]
    seq = await _last_seq(api, org)

    published = await api.post(events_path(org, event_id, "publish"), owner)
    assert published.status_code == 200, published.text
    rows = await _expect(api, org, seq, "event.published", actor=owner)
    assert rows[0]["metadata"]["from"] == "draft" and rows[0]["metadata"]["to"] == "published"
    seq = await _last_seq(api, org)

    cancelled = await api.post(
        events_path(org, event_id, "cancel"), owner, {"reason": CANCEL_REASON}
    )
    assert cancelled.status_code == 200, cancelled.text
    rows = await _expect(api, org, seq, "event.cancelled", actor=owner)
    meta = rows[0]["metadata"]
    assert (meta["from"], meta["to"]) == ("published", "cancelled")
    assert meta["reason_length"] == len(CANCEL_REASON)
    seq = await _last_seq(api, org)

    archived = await api.post(events_path(org, event_id, "archive"), owner)
    assert archived.status_code == 200, archived.text
    rows = await _expect(api, org, seq, "event.archived", actor=owner)
    assert (rows[0]["metadata"]["from"], rows[0]["metadata"]["to"]) == ("cancelled", "archived")

    _assert_clean(await _new(api, org, start), secrets)


async def test_complete_writes_one_row(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.ended())
    start = await _last_seq(api, org)

    response = await api.post(events_path(org, fx.event_id, "complete"), org.owner)

    assert response.status_code == 200, response.text
    rows = await _expect(api, org, start, "event.completed", actor=org.owner)
    assert (rows[0]["metadata"]["from"], rows[0]["metadata"]["to"]) == ("published", "completed")
    assert rows[0]["target_id"] == fx.event_id


async def test_registration_and_ticket_actions(api: Api) -> None:
    org = await api.org()
    fx = await _published_event(api, org)
    member = await api.member(org)
    start = await _last_seq(api, org)

    created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)
    assert created.status_code == 201, created.text
    reg_id = UUID(created.json()["id"])
    first_token = created.json()["ticket_token"]
    rows = await _expect(api, org, start, "registration.created", "ticket.issued", actor=member)
    assert rows[0]["metadata"] == {
        "registration_id": str(reg_id),
        "event_id": str(fx.event_id),
        "ticket_type_id": str(fx.ticket_type_id),
        "status": "confirmed",
    }
    assert rows[1]["metadata"]["ticket_version"] == 1
    seq = await _last_seq(api, org)

    rotated = await api.post(_ticket_path(org, reg_id), member)
    assert rotated.status_code == 200, rotated.text
    rotated_token = rotated.json()["ticket_token"]
    rows = await _expect(api, org, seq, "ticket.issued", actor=member)
    assert rows[0]["metadata"]["ticket_version"] == 2
    seq = await _last_seq(api, org)

    cancelled = await api.post(_cancel_path(org, reg_id), member)
    assert cancelled.status_code == 200, cancelled.text
    rows = await _expect(api, org, seq, "registration.cancelled", actor=member)
    assert rows[0]["metadata"]["from"] == "confirmed"
    assert rows[0]["metadata"]["registration_id"] == str(reg_id)
    assert rows[0]["metadata"]["by_manager"] is False

    hashes = [token_hash(first_token), token_hash(rotated_token)]
    _assert_clean(await _new(api, org, start), [first_token, rotated_token, *hashes])


async def test_paid_registration_cancel_records_previous_status(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=5000)
    member = await api.member(org)
    created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)
    assert created.status_code == 201, created.text
    reg_id = created.json()["id"]
    rows = await _expect(api, org, 0, "registration.created")
    assert rows[0]["metadata"]["status"] == "pending_payment"
    seq = await _last_seq(api, org)

    manager = await api.persona("event_manager", org)
    assert manager is not None
    response = await api.post(_cancel_path(org, reg_id), manager)

    assert response.status_code == 200, response.text
    rows = await _expect(api, org, seq, "registration.cancelled", actor=manager)
    assert rows[0]["metadata"]["from"] == "pending_payment"
    assert rows[0]["metadata"]["by_manager"] is True


async def test_check_in_and_reversal_actions(api: Api) -> None:
    org = await api.org()
    owner = org.owner
    fx = await make_event(api, org, timeline=Timeline.running())
    qr_reg, _, qr_token = await insert_registration(api, fx)
    manual_reg, _, manual_token = await insert_registration(api, fx)
    assert qr_token and manual_token
    start = await _last_seq(api, org)

    scan = await api_scan(api, org, fx.event_id, qr_token, owner)
    assert scan.status_code == 201, scan.text
    rows = await _expect(api, org, start, "checkin.recorded", actor=owner)
    meta = rows[0]["metadata"]
    assert meta["method"] == "qr" and meta["registration_id"] == str(qr_reg)
    assert meta["event_id"] == str(fx.event_id)
    check_in_id = rows[0]["target_id"]
    seq = await _last_seq(api, org)

    manual = await api.post(
        events_path(org, fx.event_id, "check-ins", "manual"),
        owner,
        {"registration_id": str(manual_reg)},
    )
    assert manual.status_code == 201, manual.text
    rows = await _expect(api, org, seq, "checkin.recorded", actor=owner)
    assert rows[0]["metadata"]["method"] == "manual"
    assert rows[0]["metadata"]["registration_id"] == str(manual_reg)
    seq = await _last_seq(api, org)

    reversed_ = await api.post(_reversal_path(org, check_in_id), owner, {"reason": REVERSAL_REASON})
    assert reversed_.status_code == 204, reversed_.text
    rows = await _expect(api, org, seq, "checkin.reversed", actor=owner)
    meta = rows[0]["metadata"]
    assert meta["reason_length"] == len(REVERSAL_REASON)
    assert meta["checkin_id"] == str(check_in_id) and meta["registration_id"] == str(qr_reg)

    secrets = [qr_token, manual_token, token_hash(qr_token), token_hash(manual_token)]
    _assert_clean(await _new(api, org, start), [*secrets, REVERSAL_REASON])


# ---- no row for rejected or repeated requests -------------------------------------------


async def test_rejected_and_repeated_requests_write_no_audit_row(api: Api) -> None:
    org = await api.org()
    owner = org.owner
    fx = await make_event(api, org, timeline=Timeline.running())
    reg_id, member, token = await insert_registration(api, fx, await api.member(org))
    assert token
    other = await api.member(org)
    assert (await api_scan(api, org, fx.event_id, token, owner)).status_code == 201
    check_in_id = await api.conn.fetchval(
        "SELECT id FROM public.event_checkins WHERE registration_id = $1", reg_id
    )
    assert (
        await api.post(_reversal_path(org, check_in_id), owner, {"reason": REVERSAL_REASON})
    ).status_code == 204
    seq = await _last_seq(api, org)

    attempts = [
        # rejected scans: unknown token, malformed token
        await api_scan(api, org, fx.event_id, new_ticket_token(), owner),
        await api_scan(api, org, fx.event_id, "not-a-token", owner),
        # repeated reversal
        await api.post(_reversal_path(org, check_in_id), owner, {"reason": REVERSAL_REASON}),
        # validation failure and forbidden
        await api_create_event(api, org, owner, title="x"),
        await api.post(events_path(org, fx.event_id, "cancel"), other, {"reason": "Not allowed"}),
        # repeat transitions
        await api.post(events_path(org, fx.event_id, "publish"), owner),
        await api.post(events_path(org, fx.event_id, "archive"), owner),
        # patch on a missing event
        await api.patch(events_path(org, uuid4()), owner, {"title": "Another title"}),
    ]

    assert all(a.status_code >= 400 for a in attempts), [a.status_code for a in attempts]
    assert await _new(api, org, seq) == []

    # A real cancel, then the same cancel again.
    cancel = await api.post(events_path(org, fx.event_id, "cancel"), owner, {"reason": "Rain"})
    assert cancel.status_code == 200, cancel.text
    again = await api.post(events_path(org, fx.event_id, "cancel"), owner, {"reason": "Rain"})
    assert again.status_code == 409
    assert [r["action"] for r in await _new(api, org, seq)] == ["event.cancelled"]

    # Repeat registration cancel and a duplicate registration add nothing.
    seq = await _last_seq(api, org)
    reg2_fx = await _published_event(api, org)
    created = await api_register(api, org, reg2_fx.event_id, reg2_fx.ticket_type_id, other)
    assert created.status_code == 201
    rid = created.json()["id"]
    assert (await api.post(_cancel_path(org, rid), other)).status_code == 200
    seq = await _last_seq(api, org)
    assert (await api.post(_cancel_path(org, rid), other)).status_code == 409
    assert (await api.post(_ticket_path(org, rid), other)).status_code == 409
    assert await _new(api, org, seq) == []
    assert member.user_id != other.user_id


# ---- a failed audit write rolls the change back and returns 503 --------------------------


async def _with_failing_audit(api: Api, org: Org, action: str) -> str:
    name = f"zz_fail_audit_{uuid4().hex[:10]}"
    await api.conn.execute(
        f"CREATE FUNCTION public.{name}() RETURNS trigger LANGUAGE plpgsql AS $$"
        " BEGIN RAISE EXCEPTION 'audit store unavailable'; END $$"
    )
    await api.conn.execute(
        f"CREATE TRIGGER {name} BEFORE INSERT ON public.audit_logs FOR EACH ROW"
        f" WHEN (NEW.organization_id = '{org.id}' AND NEW.action = '{action}')"
        f" EXECUTE FUNCTION public.{name}()"
    )
    return name


async def _drop_failing_audit(api: Api, name: str) -> None:
    await api.conn.execute(f"DROP TRIGGER IF EXISTS {name} ON public.audit_logs")
    await api.conn.execute(f"DROP FUNCTION IF EXISTS public.{name}()")


async def test_failed_audit_write_on_create_returns_503_and_creates_nothing(api: Api) -> None:
    org = await api.org()
    name = await _with_failing_audit(api, org, "event.created")
    try:
        response = await api_create_event(api, org, org.owner)
    finally:
        await _drop_failing_audit(api, name)

    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "service_unavailable"
    assert "audit store" not in response.text
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.events WHERE organization_id = $1", org.id
    )
    assert count == 0
    assert await _new(api, org, 0) == []


async def test_failed_audit_write_on_cancel_registration_rolls_back(api: Api) -> None:
    org = await api.org()
    fx = await _published_event(api, org)
    reg_id, member, token = await insert_registration(api, fx, await api.member(org))
    assert token
    name = await _with_failing_audit(api, org, "registration.cancelled")
    try:
        response = await api.post(_cancel_path(org, reg_id), member)
    finally:
        await _drop_failing_audit(api, name)

    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "service_unavailable"
    row = await api.conn.fetchrow(
        "SELECT status, ticket_token_hash, cancelled_at FROM public.event_registrations"
        " WHERE id = $1",
        reg_id,
    )
    assert row["status"] == "confirmed" and row["cancelled_at"] is None
    assert row["ticket_token_hash"] == token_hash(token)
    assert await _new(api, org, 0) == []


async def test_failed_audit_write_on_check_in_leaves_no_check_in(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    reg_id, _, token = await insert_registration(api, fx)
    assert token
    await insert_check_in(api, fx, (await insert_registration(api, fx))[0])
    name = await _with_failing_audit(api, org, "checkin.recorded")
    try:
        response = await api_scan(api, org, fx.event_id, token, org.owner)
    finally:
        await _drop_failing_audit(api, name)

    assert response.status_code == 503, response.text
    count = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_checkins WHERE registration_id = $1", reg_id
    )
    assert count == 0
    assert token not in response.text


async def test_event_body_helpers_do_not_leak_into_audit(api: Api) -> None:
    """A created event with a description keeps the text out of every audit row."""
    org = await api.org()
    body = event_body(description=DESCRIPTION_TEXT)
    response = await api.post(events_path(org), org.owner, body)
    assert response.status_code == 201, response.text
    event_id = UUID(response.json()["id"])
    await set_event_status(api, org, event_id, "cancelled")
    rows = await _new(api, org, 0)
    assert [r["action"] for r in rows] == ["event.created"]
    _assert_clean(rows, [DESCRIPTION_TEXT, body["title"]])
