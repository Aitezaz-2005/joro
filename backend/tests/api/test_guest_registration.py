"""Guest registration, ticket by link, guest cancel, and check-in of guest tickets (spec 09).

Requirements 2.1-2.10, 3.1-3.3, 7.2, 7.3, 7.5.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import pytest

from tests.api.events_support import (
    Timeline,
    active_registration_count,
    api_scan,
    insert_registration,
    make_event,
    malformed_tokens,
    registration_row,
)
from tests.api.guest_support import (
    cancel_guest,
    code_of,
    guest_body,
    lookup_ticket,
    register_guest,
    register_path,
)
from tests.support_org import Api, normalize

# ---- registration -----------------------------------------------------------------------


async def test_free_event_registration_returns_token_once_and_stores_hash(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    response = await register_guest(api, fx, name="Ayesha Noor", email="Ayesha@Example.TEST")
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"registration_id", "status", "ticket_token"}
    assert body["status"] == "confirmed"
    token = body["ticket_token"]
    assert len(token) == 43
    row = await registration_row(api, body["registration_id"])
    assert row["user_id"] is None
    assert row["attendee_email_lower"] == "ayesha@example.test"
    assert row["ticket_token_hash"] != token and len(row["ticket_token_hash"]) == 64


async def test_duplicate_email_case_insensitive_is_rejected(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    first = await register_guest(api, fx, email="dup@example.test")
    assert first.status_code == 201
    second = await register_guest(api, fx, email="  DUP@Example.Test ")
    assert second.status_code == 409
    assert code_of(second) == "already_registered"
    assert "dup@example.test" not in second.text.lower()
    assert await active_registration_count(api, fx.event_id) == 1


async def test_same_email_on_another_event_is_allowed(api: Api) -> None:
    org = await api.org()
    a = await make_event(api, org)
    b = await make_event(api, org)
    assert (await register_guest(api, a, email="both@example.test")).status_code == 201
    assert (await register_guest(api, b, email="both@example.test")).status_code == 201


async def test_duplicate_response_does_not_depend_on_account_existence(api: Api) -> None:
    """A duplicate for an email that also has an account looks the same as any duplicate."""
    org = await api.org()
    fx = await make_event(api, org)
    known = "known-user@example.test"
    await api.conn.execute(
        "INSERT INTO auth.users (id, email) VALUES (gen_random_uuid(), $1) ON CONFLICT DO NOTHING",
        known,
    )
    unknown = "nobody-here@example.test"
    for email in (known, unknown):
        assert (await register_guest(api, fx, email=email)).status_code == 201
    dup_known = await register_guest(api, fx, email=known)
    dup_unknown = await register_guest(api, fx, email=unknown)
    assert normalize(dup_known) == normalize(dup_unknown)


async def test_capacity_full_is_rejected(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=1)
    assert (await register_guest(api, fx)).status_code == 201
    full = await register_guest(api, fx)
    assert full.status_code == 409 and code_of(full) == "event_full"


async def test_paid_event_is_rejected_with_organizer_message_and_no_row(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, price_minor=50000)
    response = await register_guest(api, fx)
    assert response.status_code == 422
    assert code_of(response) == "payment_arranged_with_organizer"
    assert "organizer" in response.json()["error"]["message"].lower()
    assert await active_registration_count(api, fx.event_id) == 0


@pytest.mark.parametrize("status", ["draft", "cancelled", "completed", "archived"])
async def test_non_published_events_are_not_found(api: Api, status: str) -> None:
    org = await api.org()
    fx = await make_event(
        api, org, status=status, timeline=Timeline.ended() if status != "draft" else None
    )
    response = await register_guest(api, fx)
    assert response.status_code == 404 and code_of(response) == "not_found"


async def test_members_only_event_is_not_found(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, visibility="members_only")
    response = await register_guest(api, fx)
    assert response.status_code == 404


async def test_past_event_registration_is_closed(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.ended())
    response = await register_guest(api, fx)
    assert response.status_code == 409 and code_of(response) == "registration_closed"


async def test_unapproved_organization_and_wrong_slug_are_not_found(api: Api) -> None:
    pending = await api.org(status="pending")
    fx = await make_event(api, pending)
    assert (await register_guest(api, fx)).status_code == 404
    other = await api.org()
    approved_fx = await make_event(api, await api.org())
    # The event exists, but under another organization's slug.
    cross = await register_guest(api, slug=other.slug, event_id=approved_fx.event_id)
    missing = await register_guest(api, slug=other.slug, event_id="not-a-uuid")
    assert normalize(cross) == normalize(missing)
    assert cross.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"name": "A", "email": "a@x.test", "price_minor": 0},
        {"name": "A", "email": "a@x.test", "status": "confirmed"},
        {"name": "A", "email": "a@x.test", "capacity": 100},
        {
            "name": "A",
            "email": "a@x.test",
            "organization_id": "00000000-0000-0000-0000-000000000000",
        },
        {"name": "A", "email": "a@x.test", "user_id": "00000000-0000-0000-0000-000000000000"},
        {"name": "A", "email": "not-an-email"},
        {"name": "", "email": "a@x.test"},
        {"name": "A" * 121, "email": "a@x.test"},
        {"email": "a@x.test"},
    ],
)
async def test_invalid_or_extra_fields_are_rejected(api: Api, body: dict[str, object]) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    response = await api.post(register_path(org.slug, fx.event_id), None, body)
    assert response.status_code == 422
    assert await active_registration_count(api, fx.event_id) == 0


# ---- rate limits ------------------------------------------------------------------------


async def test_rate_limit_by_email(api: Api) -> None:
    org = await api.org()
    events = [await make_event(api, org) for _ in range(6)]
    email = "limited@example.test"
    statuses = [(await register_guest(api, fx, email=email)).status_code for fx in events]
    assert statuses[:5] == [201] * 5
    assert statuses[5] == 429


async def test_rate_limit_by_ip(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=100)
    statuses = [(await register_guest(api, fx)).status_code for _ in range(21)]
    assert statuses[:20] == [201] * 20
    assert statuses[20] == 429


# ---- ticket by link ---------------------------------------------------------------------


async def test_ticket_lookup_returns_public_fields_only(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    created = (await register_guest(api, fx, name="Bilal", email="bilal@example.test")).json()
    response = await lookup_ticket(api, created["ticket_token"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["holder_name"] == "Bilal"
    assert body["ticket_token"] == created["ticket_token"]
    assert body["organization_name"] == org.name
    assert "bilal@example.test" not in response.text
    assert "email" not in body and "organization_id" not in body


async def test_member_ticket_is_also_found_by_link(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    _reg, _user, token = await insert_registration(api, fx)
    assert token is not None
    assert (await lookup_ticket(api, token)).status_code == 200


async def test_wrong_tampered_and_malformed_tokens_share_one_404(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    token = (await register_guest(api, fx)).json()["ticket_token"]
    tampered = ("A" if token[0] != "A" else "B") + token[1:]
    responses = [await lookup_ticket(api, t) for t in [tampered, *malformed_tokens()]]
    assert {r.status_code for r in responses} == {404}
    assert len({str(normalize(r)) for r in responses}) == 1


async def test_ticket_token_never_appears_in_logs(
    api: Api, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    org = await api.org()
    fx = await make_event(api, org)
    email = "logcheck@example.test"
    token = (await register_guest(api, fx, email=email)).json()["ticket_token"]
    await lookup_ticket(api, token)
    await lookup_ticket(api, token[:-1] + "x")
    captured = capsys.readouterr()
    logged = caplog.text + captured.out + captured.err
    assert token not in logged
    assert email not in logged


# ---- guest cancel -----------------------------------------------------------------------


async def test_guest_cancel_frees_capacity_and_kills_the_ticket(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=1)
    created = (await register_guest(api, fx)).json()
    assert (await register_guest(api, fx)).status_code == 409  # full
    response = await cancel_guest(api, created["registration_id"], created["ticket_token"])
    assert response.status_code == 204
    assert (await lookup_ticket(api, created["ticket_token"])).status_code == 404
    assert (await register_guest(api, fx)).status_code == 201  # place freed
    row = await registration_row(api, created["registration_id"])
    assert row["status"] == "cancelled" and row["ticket_token_hash"] is None
    assert await api.audit_count(org.id, "registration.cancelled") == 1


async def test_guest_cancel_with_wrong_token_or_member_row_is_404(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    created = (await register_guest(api, fx)).json()
    other_token = (await register_guest(api, fx)).json()["ticket_token"]
    wrong = await cancel_guest(api, created["registration_id"], other_token)
    member_reg, _user, member_token = await insert_registration(api, fx)
    assert member_token is not None
    member = await cancel_guest(api, member_reg, member_token)
    unknown = await cancel_guest(api, "00000000-0000-0000-0000-000000000000", other_token)
    assert normalize(wrong) == normalize(member) == normalize(unknown)
    assert wrong.status_code == 404
    assert (await registration_row(api, created["registration_id"]))["status"] == "confirmed"


async def test_guest_cancel_twice_is_404_the_second_time(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    created = (await register_guest(api, fx)).json()
    first = await cancel_guest(api, created["registration_id"], created["ticket_token"])
    second = await cancel_guest(api, created["registration_id"], created["ticket_token"])
    assert (first.status_code, second.status_code) == (204, 404)


# ---- organizer side: guest shows up, check-in works -------------------------------------


async def test_guest_appears_on_registration_list_and_checks_in_once(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, timeline=Timeline.running())
    created = (await register_guest(api, fx, name="Door Guest")).json()
    listing = await api.get(
        f"/organizations/{org.id}/events/{fx.event_id}/registrations", org.owner
    )
    assert listing.status_code == 200
    names = [item["display_name"] for item in listing.json()["items"]]
    assert "Door Guest" in names
    assert "@" not in listing.text  # no email on the organizer list either

    staff = await api.member(org)
    await api.grant(org, staff, await api.template_role(org, "check_in_staff"))
    first = await api_scan(api, org, fx.event_id, created["ticket_token"], staff)
    assert first.status_code == 201, first.text
    assert first.json()["attendee_display_name"] == "Door Guest"
    duplicate = await api_scan(api, org, fx.event_id, created["ticket_token"], staff)
    assert duplicate.status_code == 409 and code_of(duplicate) == "ticket_already_used"
    # A checked-in guest can no longer cancel through the link.
    late = await cancel_guest(api, created["registration_id"], created["ticket_token"])
    assert late.status_code == 409 and code_of(late) == "registration_checked_in"


async def test_registration_list_search_by_name_and_paging(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org, capacity=50)
    for name in ("Zara Ahmed", "zara khan", "Omar Zarar", "Ali", "100% Real", "under_score"):
        assert (await register_guest(api, fx, name=name)).status_code == 201
    path = f"/organizations/{org.id}/events/{fx.event_id}/registrations"

    async def names(**params: str) -> list[str]:
        response = await api.get(path, org.owner, params=params)
        assert response.status_code == 200, response.text
        return [item["display_name"] for item in response.json()["items"]]

    assert sorted(await names(q="zara")) == ["Omar Zarar", "Zara Ahmed", "zara khan"]
    assert await names(q="%") == ["100% Real"]  # wildcards are literal
    assert await names(q="_") == ["under_score"]
    assert await names(q="zara", status="cancelled") == []
    first = await api.get(path, org.owner, params={"q": "zara", "limit": "2"})
    body = first.json()
    assert len(body["items"]) == 2 and body["next_cursor"]
    rest = await api.get(
        path, org.owner, params={"q": "zara", "limit": "2", "cursor": body["next_cursor"]}
    )
    assert len(rest.json()["items"]) == 1
    too_long = await api.get(path, org.owner, params={"q": "x" * 101})
    assert too_long.status_code == 422


async def test_registration_search_on_a_foreign_event_is_404(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    fx_b = await make_event(api, org_b)
    await register_guest(api, fx_b, name="Hidden Person")
    response = await api.get(
        f"/organizations/{org_a.id}/events/{fx_b.event_id}/registrations",
        org_a.owner,
        params={"q": "Hidden"},
    )
    assert response.status_code == 404


async def test_guest_ticket_of_another_organization_is_ticket_not_found(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    fx_a = await make_event(api, org_a, timeline=Timeline.running())
    fx_b = await make_event(api, org_b, timeline=Timeline.running())
    token_a = (await register_guest(api, fx_a)).json()["ticket_token"]
    scan = await api_scan(api, org_b, fx_b.event_id, token_a, org_b.owner)
    assert scan.status_code == 404 and code_of(scan) == "ticket_not_found"
    listing = await api.get(
        f"/organizations/{org_b.id}/events/{fx_a.event_id}/registrations", org_b.owner
    )
    assert listing.status_code == 404


async def test_ticket_sales_window_is_respected(api: Api) -> None:
    org = await api.org()
    now = datetime.now(UTC)
    timeline = Timeline.build(
        starts_at=now + timedelta(days=3),
        ends_at=now + timedelta(days=3, hours=2),
        opens=now - timedelta(days=1),
        closes=now + timedelta(days=3),
    )
    fx = await make_event(api, org, timeline=timeline)
    await api.conn.execute(
        "UPDATE public.event_ticket_types SET sales_open_at = $2 WHERE id = $1",
        fx.ticket_type_id,
        now + timedelta(days=1),
    )
    response = await register_guest(api, fx, **guest_body())
    assert response.status_code == 409 and code_of(response) == "ticket_type_unavailable"
