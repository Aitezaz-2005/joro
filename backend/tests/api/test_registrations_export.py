"""Registrations CSV export: access, formula-injection neutralization, audit (spec 09, 6.2)."""

from __future__ import annotations

import csv
import io
from uuid import uuid4

import pytest

from app.events.export import build_csv, neutralize_cell
from tests.api.events_support import events_path, insert_registration, make_event
from tests.api.guest_support import register_guest
from tests.support_org import Api, normalize

# ---- pure -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+SUM(A1)", "'+SUM(A1)"),
        ("-2", "'-2"),
        ("@cmd", "'@cmd"),
        ("\tTAB", "'\tTAB"),
        ("\rCR", "'\rCR"),
        ('  =HYPERLINK("http://x")', '\'  =HYPERLINK("http://x")'),
        ("Plain Name", "Plain Name"),
        ("a=b", "a=b"),
        (None, ""),
    ],
)
def test_neutralize_cell(value: object, expected: str) -> None:
    assert neutralize_cell(value) == expected


def test_build_csv_quotes_every_cell() -> None:
    out = build_csv(
        [
            {
                "display_name": '=cmd|"/c calc"!A1',
                "email": "a@b.example",
                "ticket_type_name": "General",
                "status": "confirmed",
                "registered_at": None,
                "checked_in_at": None,
            }
        ]
    )
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0][0] == "Name"
    assert rows[1][0].startswith("'=")


# ---- http -------------------------------------------------------------------------------


def _path(org_id: object, event_id: object) -> str:
    return events_path(org_id, event_id, "registrations", "export")  # type: ignore[arg-type]


async def test_owner_and_manager_export_with_formulas_neutralized(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    await register_guest(api, fx, name='=HYPERLINK("http://evil")', email="formula@example.test")
    await register_guest(api, fx, name="Normal Person")
    manager = await api.member(org)
    await api.grant(org, manager, await api.template_role(org, "administrator"))
    for actor in (org.owner, manager):
        response = await api.get(_path(org.id, fx.event_id), actor)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        assert "attachment" in response.headers["content-disposition"]
        assert response.headers["cache-control"] == "no-store"
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        names = [r[0] for r in rows[1:]]
        assert '\'=HYPERLINK("http://evil")' in names
        assert "Normal Person" in names
        assert not any(n.startswith(("=", "+", "-", "@")) for n in names)
        assert "formula@example.test" in {r[1] for r in rows[1:]}
    assert await api.audit_count(org.id, "registrations.exported") == 2
    logged = await api.conn.fetch(
        "SELECT metadata::text AS m FROM public.audit_logs"
        " WHERE organization_id = $1 AND action = 'registrations.exported'",
        org.id,
    )
    assert all("formula@example.test" not in r["m"] for r in logged)


async def test_member_email_comes_from_the_account(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    _reg, user, _token = await insert_registration(api, fx)
    email = await api.conn.fetchval("SELECT email FROM auth.users WHERE id = $1", user.user_id)
    response = await api.get(_path(org.id, fx.event_id), org.owner)
    assert str(email) in response.text


async def test_check_in_staff_and_plain_member_cannot_export(api: Api) -> None:
    org = await api.org()
    fx = await make_event(api, org)
    staff = await api.member(org)
    await api.grant(org, staff, await api.template_role(org, "check_in_staff"))
    member = await api.member(org)
    for actor in (staff, member):
        assert (await api.get(_path(org.id, fx.event_id), actor)).status_code == 403
    assert await api.audit_count(org.id, "registrations.exported") == 0


async def test_export_cross_organization_and_unknown_event_are_404(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    fx_b = await make_event(api, org_b)
    foreign_event = await api.get(_path(org_a.id, fx_b.event_id), org_a.owner)
    unknown_event = await api.get(_path(org_a.id, uuid4()), org_a.owner)
    foreign_org = await api.get(_path(org_b.id, fx_b.event_id), org_a.owner)
    assert foreign_event.status_code == unknown_event.status_code == foreign_org.status_code == 404
    assert normalize(foreign_event) == normalize(unknown_event)
    assert (await api.get(_path(org_a.id, fx_b.event_id), None)).status_code == 401
