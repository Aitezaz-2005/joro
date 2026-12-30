"""Explore events search and organization dashboard numbers (spec 09).

Requirements 1.1-1.6, 4.1-4.3, 7.2, 7.6.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.api.events_support import (
    Timeline,
    insert_check_in,
    insert_registration,
    make_event,
)
from tests.api.guest_support import count_queries, org_with_category
from tests.support_org import Api, normalize

PUBLIC_FIELDS = {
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
    "organization_slug",
    "organization_name",
    "category_code",
    "category_label",
    "ticket_types",
}


def _ids(response_json: dict[str, object]) -> set[str]:
    return {str(item["id"]) for item in response_json["items"]}  # type: ignore[index, union-attr]


async def _search(api: Api, **params: str) -> dict[str, object]:
    response = await api.get("/public/events", params=params)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


# ---- exposure ---------------------------------------------------------------------------


async def test_only_published_public_events_of_approved_organizations(api: Api) -> None:
    marker = uuid4().hex[:10]
    org = await api.org()
    visible = await make_event(api, org, title=f"Visible {marker}")
    hidden = [
        await make_event(api, org, status="draft", title=f"Draft {marker}"),
        await make_event(api, org, status="cancelled", title=f"Cancelled {marker}"),
        await make_event(
            api, org, status="completed", timeline=Timeline.ended(), title=f"Done {marker}"
        ),
        await make_event(api, org, visibility="members_only", title=f"Members {marker}"),
        await make_event(api, await api.org(status="pending"), title=f"Pending org {marker}"),
        await make_event(api, await api.org(status="suspended"), title=f"Suspended {marker}"),
    ]
    found = _ids(await _search(api, q=marker))
    assert found == {str(visible.event_id)}
    assert not found & {str(h.event_id) for h in hidden}


async def test_response_has_public_fields_only(api: Api) -> None:
    marker = uuid4().hex[:10]
    org = await api.org()
    await make_event(
        api, org, title=f"Hybrid {marker}", format="hybrid", online_url="https://meet.example/x"
    )
    body = await _search(api, q=marker)
    item = body["items"][0]  # type: ignore[index]
    assert set(item) == PUBLIC_FIELDS
    text = str(body)
    assert "meet.example" not in text
    assert str(org.id) not in text


async def test_q_matches_title_description_and_organization_name(api: Api) -> None:
    marker = uuid4().hex[:10]
    org = await api.org(name=f"Org {marker.upper()}")
    by_org = await make_event(api, org, title="Plain title")
    other = await api.org()
    by_title = await make_event(api, other, title=f"Title {marker}")
    by_desc = await make_event(api, other, description=f"About {marker} things")
    found = _ids(await _search(api, q=marker))
    assert found == {str(by_org.event_id), str(by_title.event_id), str(by_desc.event_id)}


async def test_category_filter_uses_the_organization_category(api: Api) -> None:
    marker = uuid4().hex[:10]
    sports = await org_with_category(api, "sports")
    arts = await org_with_category(api, "arts")
    s = await make_event(api, sports, title=f"Run {marker}")
    await make_event(api, arts, title=f"Paint {marker}")
    body = await _search(api, q=marker, category="sports")
    assert _ids(body) == {str(s.event_id)}
    assert body["items"][0]["category_code"] == "sports"  # type: ignore[index]


@pytest.mark.parametrize(
    "params", [{"limit": "0"}, {"limit": "51"}, {"category": "Bad-Code"}, {"cursor": "!!!"}]
)
async def test_invalid_query_parameters_are_422(api: Api, params: dict[str, str]) -> None:
    response = await api.get("/public/events", params=params)
    assert response.status_code == 422


# ---- paging and query count -------------------------------------------------------------


async def test_paging_is_stable_and_complete(api: Api) -> None:
    marker = uuid4().hex[:10]
    org = await api.org()
    created = {
        str((await make_event(api, org, title=f"Page {marker} {i}")).event_id) for i in range(7)
    }
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"q": marker, "limit": "3"}
        if cursor:
            params["cursor"] = cursor
        body = await _search(api, **params)
        seen.extend(str(item["id"]) for item in body["items"])  # type: ignore[union-attr]
        cursor = body["next_cursor"]  # type: ignore[assignment]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 7
    assert set(seen) == created


async def test_search_query_count_does_not_grow_with_results(api: Api) -> None:
    marker = uuid4().hex[:10]
    org = await api.org()
    await make_event(api, org, title=f"QC {marker} one")
    with count_queries(api) as small:
        await _search(api, q=marker)
    for i in range(10):
        await make_event(api, org, title=f"QC {marker} more {i}")
    with count_queries(api) as large:
        body = await _search(api, q=marker)
    assert len(body["items"]) == 11  # type: ignore[arg-type]
    assert len(small) == len(large) == 1, (small, large)


# ---- dashboard --------------------------------------------------------------------------


def _dash(org_id: object) -> str:
    return f"/organizations/{org_id}/dashboard"


async def test_dashboard_numbers(api: Api) -> None:
    org = await api.org()
    await make_event(api, org)  # upcoming, published
    await make_event(api, org)  # upcoming, published
    await make_event(api, org, status="draft")  # not counted
    running = await make_event(api, org, timeline=Timeline.running())
    reg_a, _, _ = await insert_registration(api, running)
    await insert_registration(api, running)
    await insert_registration(api, running, status="cancelled")
    await insert_check_in(api, running, reg_a)
    response = await api.get(_dash(org.id), org.owner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["upcoming_events"] == 2
    assert body["registrations_this_week"] == 2
    assert body["confirmed_count"] == 2
    assert body["checked_in_count"] == 1
    assert body["check_in_rate"] == 0.5


async def test_dashboard_zero_denominator(api: Api) -> None:
    org = await api.org()
    body = (await api.get(_dash(org.id), org.owner)).json()
    assert body == {
        "upcoming_events": 0,
        "registrations_this_week": 0,
        "check_in_rate": 0.0,
        "checked_in_count": 0,
        "confirmed_count": 0,
    }


async def test_dashboard_is_readable_by_check_in_staff(api: Api) -> None:
    org = await api.org()
    staff = await api.member(org)
    await api.grant(org, staff, await api.template_role(org, "check_in_staff"))
    assert (await api.get(_dash(org.id), staff)).status_code == 200


async def test_dashboard_cross_organization_and_unknown_share_one_404(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    foreign = await api.get(_dash(org_b.id), org_a.owner)
    unknown = await api.get(_dash(uuid4()), org_a.owner)
    malformed = await api.get(_dash("not-a-uuid"), org_a.owner)
    assert foreign.status_code == 404
    assert normalize(foreign) == normalize(unknown) == normalize(malformed)
    assert (await api.get(_dash(org_a.id), None)).status_code == 401


async def test_dashboard_numbers_never_include_another_organization(api: Api) -> None:
    org_a = await api.org()
    org_b = await api.org()
    fx_b = await make_event(api, org_b)
    await insert_registration(api, fx_b)
    body = (await api.get(_dash(org_a.id), org_a.owner)).json()
    assert body["upcoming_events"] == 0 and body["registrations_this_week"] == 0


async def test_dashboard_is_one_data_query(api: Api) -> None:
    org = await api.org()
    for _ in range(5):
        fx = await make_event(api, org, timeline=Timeline.running())
        await insert_registration(api, fx)
    with count_queries(api) as queries:
        response = await api.get(_dash(org.id), org.owner)
    assert response.status_code == 200
    dashboard = [q for q in queries if "organization_dashboard" in q]
    assert len(dashboard) == 1
    # Profile load and membership resolution are fixed per request; nothing per event.
    assert len(queries) <= 4, queries
