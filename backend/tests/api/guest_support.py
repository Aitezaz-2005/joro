"""Shared helpers for the spec 09 tests (guest registration, ticket link, search, dashboard)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import event

from tests.api.events_support import EventFx
from tests.support_org import Api, Org


def guest_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Guest Attendee",
        "email": f"guest-{uuid4().hex[:12]}@example.test",
    }
    body.update(overrides)
    return body


def register_path(slug: str, event_id: UUID | str) -> str:
    return f"/public/organizations/{slug}/events/{event_id}/registrations"


async def register_guest(
    api: Api,
    fx: EventFx | None = None,
    *,
    slug: str | None = None,
    event_id: UUID | str | None = None,
    **body: Any,
) -> httpx.Response:
    assert fx is not None or (slug is not None and event_id is not None)
    path = register_path(slug or fx.org.slug, event_id or fx.event_id)  # type: ignore[union-attr]
    return await api.post(path, None, guest_body(**body))


async def lookup_ticket(api: Api, token: str) -> httpx.Response:
    return await api.post("/public/tickets/lookup", None, {"token": token})


async def cancel_guest(api: Api, registration_id: UUID | str, token: str) -> httpx.Response:
    return await api.post(f"/public/registrations/{registration_id}/cancel", None, {"token": token})


def code_of(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


@contextmanager
def count_queries(api: Api) -> Iterator[list[str]]:
    """Record every SQL statement the app runs while the block is open.

    Session setup statements (``SET LOCAL ROLE`` and ``set_config``) are left out, so the
    count is the number of data queries.
    """
    engine = api.app.state.session_factory.kw["bind"].sync_engine  # type: ignore[attr-defined]
    seen: list[str] = []

    def _before(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        text = " ".join(statement.split())
        if text.startswith("SET LOCAL ROLE") or "set_config('request.jwt.claims'" in text:
            return
        seen.append(text)

    event.listen(engine, "before_cursor_execute", _before)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", _before)


async def org_with_category(api: Api, code: str, *, status: str = "approved") -> Org:
    org = await api.org(status=status)
    await api.conn.execute(
        "UPDATE public.organizations SET category_id ="
        " (SELECT id FROM public.organization_categories WHERE code = $2) WHERE id = $1",
        org.id,
        code,
    )
    return org
