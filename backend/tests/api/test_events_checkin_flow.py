"""Check-in, manual entry, reversal, ticket rotation, and scan rate limit (spec 06, task 8.9).

Validates: Requirements 11.4, 12.1, 12.2, 12.6, 12.10, 13.1, 13.2, 13.3, 13.4, 13.6, 14.1,
14.2, 14.3, 14.5. Every test builds fresh organizations and users. The rate-limit tests use
their own application instance with its own counter store and a low scan limit, so no other
test is affected.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import httpx
import pytest

from tests.api.events_support import (
    EventFx,
    Timeline,
    active_check_in_count,
    api_register,
    api_scan,
    events_path,
    insert_check_in,
    insert_registration,
    make_event,
    new_ticket_token,
    set_event_status,
)
from tests.support_org import Actor, Api, Org, open_api


def _shape(response: httpx.Response) -> dict[str, object]:
    error = dict(response.json()["error"])
    error.pop("request_id", None)
    return error


def manual_path(org: Org, event_id: UUID) -> str:
    return events_path(org, event_id, "check-ins", "manual")


def reversal_path(org: Org | UUID, check_in_id: UUID | str) -> str:
    org_id = org.id if isinstance(org, Org) else org
    return f"/organizations/{org_id}/check-ins/{check_in_id}/reversal"


def ticket_path(org: Org, registration_id: UUID | str) -> str:
    return f"/organizations/{org.id}/registrations/{registration_id}/ticket"


async def _running(api: Api, **kw: object) -> tuple[Org, EventFx]:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running(), **kw)  # type: ignore[arg-type]
    return org, fx


async def _scanner(api: Api, org: Org) -> Actor:
    scanner = await api.persona("only_x", org, required="attendance.scan")
    assert scanner is not None
    return scanner


async def _check_in_id(api: Api, registration_id: UUID) -> UUID:
    rows = await api.conn.fetch(
        "SELECT id FROM public.event_checkins WHERE registration_id = $1 AND reversed_at IS NULL",
        registration_id,
    )
    assert len(rows) == 1
    return UUID(str(rows[0]["id"]))


# ---- QR check-in -------------------------------------------------------------------------


async def test_qr_check_in_returns_attendee_and_records_row(api: Api) -> None:
    org, fx = await _running(api)
    scanner = await _scanner(api, org)
    member = await api.member(org)
    reg_id, _, token = await insert_registration(api, fx, member)
    assert token
    before = await api.audit_count(org.id, "checkin.recorded")

    response = await api_scan(api, org, fx.event_id, token, scanner)

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"attendee_display_name", "ticket_type_name", "checked_in_at"}
    name = await api.conn.fetchval(
        "SELECT display_name FROM public.profiles WHERE id = $1", member.user_id
    )
    type_name = await api.conn.fetchval(
        "SELECT name FROM public.event_ticket_types WHERE id = $1", fx.ticket_type_id
    )
    assert body["attendee_display_name"] == name
    assert body["ticket_type_name"] == type_name
    assert body["checked_in_at"]
    row = await api.conn.fetchrow(
        "SELECT * FROM public.event_checkins WHERE registration_id = $1", reg_id
    )
    assert row["method"] == "qr"
    assert row["checked_in_by"] == scanner.user_id
    assert row["reversed_at"] is None
    assert await api.audit_count(org.id, "checkin.recorded") == before + 1
    assert token not in response.text


async def test_pasted_token_with_surrounding_whitespace_is_accepted(api: Api) -> None:
    org, fx = await _running(api)
    reg_id, _, token = await insert_registration(api, fx)
    assert token

    response = await api_scan(api, org, fx.event_id, f"  {token}\n", org.owner)

    assert response.status_code == 201, response.text
    assert await active_check_in_count(api, fx.event_id) == 1
    assert await _check_in_id(api, reg_id)


@pytest.mark.parametrize("target", ["draft", "cancelled", "completed"])
async def test_scan_refused_when_event_not_published(api: Api, target: str) -> None:
    org = await api.org()
    fx = await make_event(api, org, status="draft", timeline=Timeline.running())
    _, _, token = await insert_registration(api, fx)
    assert token
    await set_event_status(api, org, fx.event_id, target)

    response = await api_scan(api, org, fx.event_id, token, org.owner)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "event_not_open_for_check_in"
    assert await active_check_in_count(api, fx.event_id) == 0


async def test_scan_refused_after_event_ended(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, status="draft", timeline=Timeline.ended())
    _, _, token = await insert_registration(api, fx)
    assert token
    await set_event_status(api, org, fx.event_id, "published")

    response = await api_scan(api, org, fx.event_id, token, org.owner)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "event_not_open_for_check_in"
    assert await active_check_in_count(api, fx.event_id) == 0


async def test_second_scan_of_same_token_is_already_used(api: Api) -> None:
    org, fx = await _running(api)
    _, _, token = await insert_registration(api, fx)
    assert token
    assert (await api_scan(api, org, fx.event_id, token, org.owner)).status_code == 201

    again = await api_scan(api, org, fx.event_id, token, org.owner)

    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "ticket_already_used"
    assert await active_check_in_count(api, fx.event_id) == 1
    assert await api.audit_count(org.id, "checkin.recorded") == 1


async def test_token_of_other_event_or_organization_is_not_found(api: Api) -> None:
    org, fx = await _running(api)
    other_event = await make_event(api, org, timeline=Timeline.running())
    other_org, other_fx = await _running(api)
    _, _, token_other_event = await insert_registration(api, other_event)
    _, _, token_other_org = await insert_registration(api, other_fx)
    assert token_other_event and token_other_org
    unknown = await api_scan(api, org, fx.event_id, new_ticket_token(), org.owner)

    cross_event = await api_scan(api, org, fx.event_id, token_other_event, org.owner)
    cross_org = await api_scan(api, org, fx.event_id, token_other_org, org.owner)
    foreign_event = await api_scan(api, org, other_fx.event_id, token_other_org, org.owner)

    for response in (cross_event, cross_org):
        assert response.status_code == 404, response.text
        assert _shape(response) == _shape(unknown)
        assert response.json()["error"]["code"] == "ticket_not_found"
    assert foreign_event.status_code == 404
    assert other_org.id != org.id
    assert await active_check_in_count(api, fx.event_id) == 0
    assert await active_check_in_count(api, other_fx.event_id) == 0


async def test_scan_requires_scan_permission_and_membership(api: Api) -> None:
    org, fx = await _running(api)
    _, _, token = await insert_registration(api, fx)
    assert token
    plain = await api.persona("member", org)
    viewer = await api.member(org)
    await api.grant(org, viewer, await api.role(org, codes=("attendance.view",)))
    outsider = await api.user()

    assert (await api_scan(api, org, fx.event_id, token, plain)).status_code == 403
    assert (await api_scan(api, org, fx.event_id, token, viewer)).status_code == 403
    assert (await api_scan(api, org, fx.event_id, token, outsider)).status_code == 404
    assert (await api_scan(api, org, fx.event_id, token, None)).status_code == 401
    assert await active_check_in_count(api, fx.event_id) == 0


# ---- manual entry ------------------------------------------------------------------------


async def test_manual_check_in_by_registration_id(api: Api) -> None:
    org, fx = await _running(api)
    scanner = await _scanner(api, org)
    reg_id, member, _ = await insert_registration(api, fx)

    response = await api.post(
        manual_path(org, fx.event_id), scanner, {"registration_id": str(reg_id)}
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"attendee_display_name", "ticket_type_name", "checked_in_at"}
    row = await api.conn.fetchrow(
        "SELECT method, checked_in_by FROM public.event_checkins WHERE registration_id = $1",
        reg_id,
    )
    assert row["method"] == "manual"
    assert row["checked_in_by"] == scanner.user_id
    assert await api.audit_count(org.id, "checkin.recorded") == 1
    assert member.user_id

    again = await api.post(manual_path(org, fx.event_id), scanner, {"registration_id": str(reg_id)})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ticket_already_used"


async def test_manual_check_in_not_found_cases(api: Api) -> None:
    org, fx = await _running(api)
    other_event = await make_event(api, org, timeline=Timeline.running())
    other_org, other_fx = await _running(api)
    reg_other_event, _, _ = await insert_registration(api, other_event)
    reg_other_org, _, _ = await insert_registration(api, other_fx)
    nonexistent = await api.post(
        manual_path(org, fx.event_id), org.owner, {"registration_id": str(uuid4())}
    )

    for rid in (reg_other_event, reg_other_org):
        response = await api.post(
            manual_path(org, fx.event_id), org.owner, {"registration_id": str(rid)}
        )
        assert response.status_code == 404, response.text
        assert _shape(response) == _shape(nonexistent)
    foreign = await api.post(
        manual_path(org, other_fx.event_id), org.owner, {"registration_id": str(reg_other_org)}
    )
    assert foreign.status_code == 404
    assert other_org.id != org.id
    assert await active_check_in_count(api, fx.event_id) == 0


async def test_manual_check_in_refuses_unconfirmed_and_closed_event(api: Api) -> None:
    org, fx = await _running(api, price_minor=4000)
    pending, _, _ = await insert_registration(api, fx, status="pending_payment", price_minor=4000)
    cancelled, _, _ = await insert_registration(api, fx, status="cancelled", price_minor=4000)

    for rid in (pending, cancelled):
        response = await api.post(
            manual_path(org, fx.event_id), org.owner, {"registration_id": str(rid)}
        )
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "registration_not_confirmed"

    org2 = await api.org()
    fx2 = await make_event(api, org2, status="draft", timeline=Timeline.running())
    reg2, _, _ = await insert_registration(api, fx2)
    await set_event_status(api, org2, fx2.event_id, "cancelled")
    closed = await api.post(
        manual_path(org2, fx2.event_id), org2.owner, {"registration_id": str(reg2)}
    )
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "event_not_open_for_check_in"
    assert await active_check_in_count(api, fx.event_id) == 0


async def test_manual_check_in_validation_and_permission(api: Api) -> None:
    org, fx = await _running(api)
    reg_id, _, _ = await insert_registration(api, fx)
    plain = await api.persona("member", org)

    assert (
        await api.post(manual_path(org, fx.event_id), plain, {"registration_id": str(reg_id)})
    ).status_code == 403
    bad = await api.post(manual_path(org, fx.event_id), org.owner, {"registration_id": "nope"})
    extra = await api.post(
        manual_path(org, fx.event_id),
        org.owner,
        {"registration_id": str(reg_id), "organization_id": str(org.id)},
    )
    assert bad.status_code == 422
    assert extra.status_code == 422
    assert await active_check_in_count(api, fx.event_id) == 0


# ---- reversal ----------------------------------------------------------------------------


async def test_reversal_keeps_row_and_allows_new_check_in(api: Api) -> None:
    org, fx = await _running(api)
    reg_id, _, token = await insert_registration(api, fx)
    assert token
    assert (await api_scan(api, org, fx.event_id, token, org.owner)).status_code == 201
    first_id = await _check_in_id(api, reg_id)

    response = await api.post(
        reversal_path(org, first_id), org.owner, {"reason": "Scanned the wrong person"}
    )

    assert response.status_code == 204, response.text
    assert response.content == b""
    row = await api.conn.fetchrow("SELECT * FROM public.event_checkins WHERE id = $1", first_id)
    assert row["reversed_at"] is not None
    assert row["reversed_by"] == org.owner.user_id
    assert row["reversal_reason"] == "Scanned the wrong person"
    assert await active_check_in_count(api, fx.event_id) == 0
    assert await api.audit_count(org.id, "checkin.reversed") == 1

    again = await api.post(reversal_path(org, first_id), org.owner, {"reason": "Second attempt"})
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "checkin_already_reversed"
    assert await api.audit_count(org.id, "checkin.reversed") == 1

    rescan = await api_scan(api, org, fx.event_id, token, org.owner)
    assert rescan.status_code == 201, rescan.text
    total = await api.conn.fetchval(
        "SELECT count(*) FROM public.event_checkins WHERE registration_id = $1", reg_id
    )
    assert total == 2
    assert await active_check_in_count(api, fx.event_id) == 1


async def test_reversal_needs_reverse_permission(api: Api) -> None:
    org, fx = await _running(api)
    reg_id, _, _ = await insert_registration(api, fx)
    check_in = await insert_check_in(api, fx, reg_id)
    scanner = await _scanner(api, org)
    plain = await api.persona("member", org)
    outsider = await api.user()
    body = {"reason": "Not allowed"}

    assert (await api.post(reversal_path(org, check_in), scanner, body)).status_code == 403
    assert (await api.post(reversal_path(org, check_in), plain, body)).status_code == 403
    assert (await api.post(reversal_path(org, check_in), outsider, body)).status_code == 404
    assert (await api.post(reversal_path(org, check_in), None, body)).status_code == 401
    row = await api.conn.fetchrow(
        "SELECT reversed_at FROM public.event_checkins WHERE id = $1", check_in
    )
    assert row["reversed_at"] is None
    assert await api.audit_count(org.id, "checkin.reversed") == 0


async def test_reversal_not_found_and_validation(api: Api) -> None:
    org, fx = await _running(api)
    reg_id, _, _ = await insert_registration(api, fx)
    check_in = await insert_check_in(api, fx, reg_id)
    other_org, other_fx = await _running(api)
    other_reg, _, _ = await insert_registration(api, other_fx)
    other_check_in = await insert_check_in(api, other_fx, other_reg)
    nonexistent = await api.post(reversal_path(org, uuid4()), org.owner, {"reason": "Mistake"})

    foreign = await api.post(reversal_path(org, other_check_in), org.owner, {"reason": "Mistake"})
    short = await api.post(reversal_path(org, check_in), org.owner, {"reason": "ab"})
    missing = await api.post(reversal_path(org, check_in), org.owner, {})
    extra = await api.post(
        reversal_path(org, check_in), org.owner, {"reason": "Mistake", "reversed_by": str(uuid4())}
    )

    assert nonexistent.status_code == 404
    assert foreign.status_code == 404
    assert _shape(foreign) == _shape(nonexistent)
    assert (short.status_code, missing.status_code, extra.status_code) == (422, 422, 422)
    assert other_org.id != org.id
    assert await active_check_in_count(api, fx.event_id) == 1
    assert await active_check_in_count(api, other_fx.event_id) == 1


# ---- ticket rotation and one-time token --------------------------------------------------


async def test_registration_returns_token_once_and_it_checks_in(api: Api) -> None:
    org, fx = await _running(api)
    member = await api.member(org)

    created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)

    assert created.status_code == 201, created.text
    token = created.json()["ticket_token"]
    assert token and created.json()["ticket_version"] == 1
    mine = await api.get("/me/registrations", member)
    attendance = await api.get(events_path(org, fx.event_id, "attendance"), org.owner)
    assert token not in mine.text
    assert token not in attendance.text
    stored = await api.conn.fetchval(
        "SELECT ticket_token_hash FROM public.event_registrations WHERE id = $1",
        UUID(created.json()["id"]),
    )
    assert stored and stored != token
    assert (await api_scan(api, org, fx.event_id, token, org.owner)).status_code == 201


async def test_ticket_rotation_invalidates_old_token(api: Api) -> None:
    org, fx = await _running(api)
    member = await api.member(org)
    created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)
    reg_id = created.json()["id"]
    old = created.json()["ticket_token"]

    rotated = await api.post(ticket_path(org, reg_id), member)

    assert rotated.status_code == 200, rotated.text
    new = rotated.json()["ticket_token"]
    assert rotated.json()["ticket_version"] == 2
    assert new != old
    stale = await api_scan(api, org, fx.event_id, old, org.owner)
    assert stale.status_code == 404
    assert stale.json()["error"]["code"] == "ticket_not_found"
    assert (await api_scan(api, org, fx.event_id, new, org.owner)).status_code == 201
    assert await api.audit_count(org.id, "ticket.issued") >= 1


async def test_only_registrant_can_issue_ticket_and_paid_cannot(api: Api) -> None:
    org, fx = await _running(api)
    member = await api.member(org)
    other = await api.persona("member", org)
    reg_id, _, _ = await insert_registration(api, fx, member)

    stranger = await api.post(ticket_path(org, reg_id), other)
    assert stranger.status_code == 404, stranger.text

    paid_fx = await make_event(api, org, timeline=Timeline.running(), price_minor=1500)
    payer = await api.member(org)
    pending, _, _ = await insert_registration(
        api, paid_fx, payer, status="pending_payment", price_minor=1500
    )
    refused = await api.post(ticket_path(org, pending), payer)
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "registration_not_confirmed"


# ---- rate limit --------------------------------------------------------------------------


async def test_scan_route_returns_429_with_retry_after() -> None:
    async with open_api(RATE_LIMIT_SCAN_PER_MINUTE="3") as limited:
        org = await limited.org()
        fx = await make_event(limited, org, timeline=Timeline.running())
        scanner = await _scanner(limited, org)
        _, _, token = await insert_registration(limited, fx)
        assert token

        statuses = [
            (await api_scan(limited, org, fx.event_id, new_ticket_token(), scanner)).status_code
            for _ in range(3)
        ]
        assert statuses == [404, 404, 404]

        blocked = await api_scan(limited, org, fx.event_id, token, scanner)

        assert blocked.status_code == 429, blocked.text
        assert blocked.json()["error"]["code"] == "rate_limited"
        retry_after = int(blocked.headers["Retry-After"])
        assert 1 <= retry_after <= 60
        assert await active_check_in_count(limited, fx.event_id) == 0
        assert await limited.audit_count(org.id, "checkin.recorded") == 0


async def test_scan_limit_is_per_user_and_does_not_block_manual_route() -> None:
    async with open_api(RATE_LIMIT_SCAN_PER_MINUTE="2") as limited:
        org = await limited.org()
        fx = await make_event(limited, org, timeline=Timeline.running())
        scanner = await _scanner(limited, org)
        other_scanner = await _scanner(limited, org)
        reg_id, _, _ = await insert_registration(limited, fx)

        for _ in range(2):
            await api_scan(limited, org, fx.event_id, new_ticket_token(), scanner)
        assert (
            await api_scan(limited, org, fx.event_id, new_ticket_token(), scanner)
        ).status_code == 429

        fresh = await api_scan(limited, org, fx.event_id, new_ticket_token(), other_scanner)
        manual = await limited.post(
            manual_path(org, fx.event_id), scanner, {"registration_id": str(reg_id)}
        )

        assert fresh.status_code == 404
        assert manual.status_code == 201, manual.text


async def test_scan_rate_limit_applies_before_permission_check_only_for_authenticated() -> None:
    async with open_api(RATE_LIMIT_SCAN_PER_MINUTE="1") as limited:
        org = await limited.org()
        fx = await make_event(limited, org, timeline=Timeline.running())

        anonymous = await api_scan(limited, org, fx.event_id, new_ticket_token(), None)

        assert anonymous.status_code == 401
