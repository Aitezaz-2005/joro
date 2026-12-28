"""HTTP and database helpers for organization tenancy tests (needs ``JORO_TEST_DATABASE_URL``).

``open_api`` builds the real FastAPI app on the real database through a real ``TokenVerifier``
(HS256, test secret). Data is committed because the app opens its own connections. Audit rows are
append-only, so the tests use unique slugs and UUIDs and never clean up.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Coroutine, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.rbac.catalog import PERMISSION_CODES
from tests.db_support import (
    add_membership,
    connect,
    create_organization,
    create_user,
    sqlalchemy_url,
    unique_slug,
)
from tests.support_me import MemoryCounterStore, auth_header, build_app, client_for, make_settings

API = "/api/v1"

# The 14 personas of the RBAC matrix (design, "Full RBAC matrix").
PERSONAS: tuple[str, ...] = (
    "anonymous",
    "non_member",
    "pending",
    "rejected",
    "left",
    "removed",
    "suspended",
    "owner",
    "administrator",
    "treasurer",
    "event_manager",
    "member",
    "only_x",
    "all_but_x",
)
_STATUS_PERSONAS = {
    "pending": "pending",
    "rejected": "rejected",
    "left": "left",
    "removed": "removed",
    "suspended": "suspended",
}
_TEMPLATE_PERSONAS = {
    "administrator": "administrator",
    "treasurer": "treasurer",
    "event_manager": "event_manager",
}
VOLATILE_KEYS = frozenset({"request_id"})


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    is_admin: bool = False


@dataclass(frozen=True)
class Org:
    id: UUID
    slug: str
    name: str
    owner: Actor


def normalize(response: httpx.Response) -> tuple[int, Any, tuple[str, ...]]:
    """Status, body without request ids, and sorted header names: the uniform-404 comparison key."""
    try:
        body: Any = response.json()
    except ValueError:
        body = response.text
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body = {"error": {k: v for k, v in body["error"].items() if k not in VOLATILE_KEYS}}
    return response.status_code, body, tuple(sorted(response.headers.keys()))


class Api:
    def __init__(self, client: httpx.AsyncClient, conn: asyncpg.Connection) -> None:
        self.client = client
        self.conn = conn
        self._categories: dict[str, UUID] = {}

    # ---- data ------------------------------------------------------------------------------

    async def user(self, *, admin: bool = False) -> Actor:
        return Actor(await create_user(self.conn, admin=admin), admin)

    async def org(
        self,
        owner: Actor | None = None,
        status: str = "approved",
        *,
        name: str | None = None,
        reason: str | None = None,
    ) -> Org:
        owner = owner or await self.user()
        slug = unique_slug()
        org_name = name or f"Org {slug[:8]}"
        org_id = await create_organization(
            self.conn, owner.user_id, status=status, name=org_name, slug=slug, reason=reason
        )
        return Org(org_id, slug, org_name, owner)

    async def member(self, org: Org, status: str = "active") -> Actor:
        user = await self.user()
        await add_membership(self.conn, org.id, user.user_id, status)
        return user

    # ---- roles, grants, invitations, personas (spec 05) --------------------------------------

    async def membership_id(self, org: Org | UUID, user: Actor | UUID) -> UUID:
        org_id = org.id if isinstance(org, Org) else org
        user_id = user.user_id if isinstance(user, Actor) else user
        value = await self.conn.fetchval(
            "SELECT id FROM public.organization_memberships"
            " WHERE organization_id = $1 AND user_id = $2",
            org_id,
            user_id,
        )
        assert value is not None, "no membership row for that user in that organization"
        return UUID(str(value))

    async def template_role(self, org: Org, template_key: str) -> UUID:
        value = await self.conn.fetchval(
            "SELECT id FROM public.organization_roles"
            " WHERE organization_id = $1 AND template_key = $2",
            org.id,
            template_key,
        )
        assert value is not None, f"template role {template_key!r} is not seeded"
        return UUID(str(value))

    async def role(self, org: Org, name: str | None = None, codes: Iterable[str] = ()) -> UUID:
        """Insert a custom role holding exactly ``codes`` (as the migration owner)."""
        role_name = name or f"Role {uuid4().hex[:8]}"
        async with self.conn.transaction():
            role_id = await self.conn.fetchval(
                "INSERT INTO public.organization_roles (organization_id, name, created_by)"
                " VALUES ($1, $2, $3) RETURNING id",
                org.id,
                role_name,
                org.owner.user_id,
            )
            await self.conn.execute(
                "INSERT INTO public.role_permissions (organization_id, role_id, permission_id)"
                " SELECT $1, $2, p.id FROM public.permissions p WHERE p.code = ANY($3::text[])",
                org.id,
                role_id,
                sorted(set(codes)),
            )
        return UUID(str(role_id))

    async def grant(self, org: Org, member: Actor, *role_ids: UUID) -> None:
        """Assign roles to the member's membership (as the migration owner)."""
        membership = await self.membership_id(org, member)
        for role_id in role_ids:
            await self.conn.execute(
                "INSERT INTO public.membership_roles"
                " (organization_id, membership_id, role_id, assigned_by) VALUES ($1, $2, $3, $4)"
                " ON CONFLICT DO NOTHING",
                org.id,
                membership,
                role_id,
                org.owner.user_id,
            )

    async def invite(
        self,
        org: Org,
        actor: Actor | None,
        email: str | None = None,
        role_ids: Iterable[UUID] = (),
    ) -> httpx.Response:
        """``POST /organizations/{id}/invitations``. The email defaults to a unique address."""
        body = {
            "email": email or f"invitee-{uuid4().hex[:12]}@example.test",
            "role_ids": [str(r) for r in role_ids],
        }
        return await self.post(f"/organizations/{org.id}/invitations", actor, body)

    async def persona(self, name: str, org: Org, *, required: str | None = None) -> Actor | None:
        """Build one of the 14 test personas in ``org``. ``anonymous`` returns ``None`` (no token).

        ``only_x`` holds exactly ``required``; ``all_but_x`` holds every other catalog code.
        """
        if name not in PERSONAS:
            raise ValueError(f"unknown persona {name!r}")
        if name == "anonymous":
            return None
        if name == "owner":
            return org.owner
        if name == "non_member":
            return await self.user()
        if name in _STATUS_PERSONAS:
            return await self.member(org, _STATUS_PERSONAS[name])
        user = await self.member(org)
        if name in _TEMPLATE_PERSONAS:
            await self.grant(org, user, await self.template_role(org, _TEMPLATE_PERSONAS[name]))
        elif name == "member":
            await self.grant(org, user, await self.template_role(org, "member"))
        else:
            if required is None or required not in PERMISSION_CODES:
                raise ValueError(f"persona {name!r} needs a catalog code in `required`")
            codes = (
                {required} if name == "only_x" else {c for c in PERMISSION_CODES if c != required}
            )
            await self.grant(org, user, await self.role(org, codes=codes))
        return user

    async def category(self, code: str = "community") -> UUID:
        """Cached, so concurrent requests never share the single admin connection."""
        if code not in self._categories:
            self._categories[code] = await self.conn.fetchval(
                "SELECT id FROM public.organization_categories WHERE code = $1", code
            )
        return self._categories[code]

    async def snapshot(self, org_ids: list[UUID]) -> tuple[Any, ...]:
        """Global row counts plus a content hash of the rows of the given organizations."""
        counts = await self.conn.fetchrow(
            "SELECT (SELECT count(*) FROM public.organizations),"
            " (SELECT count(*) FROM public.organization_memberships),"
            " (SELECT count(*) FROM public.audit_logs)"
        )
        digest = hashlib.sha256()
        for sql in (
            "SELECT o::text FROM public.organizations o WHERE o.id = ANY($1) ORDER BY o.id",
            "SELECT m::text FROM public.organization_memberships m"
            " WHERE m.organization_id = ANY($1) ORDER BY m.id",
            "SELECT a::text FROM public.audit_logs a WHERE a.organization_id = ANY($1) ORDER BY a.id",
        ):
            for row in await self.conn.fetch(sql, org_ids):
                digest.update(row[0].encode())
        return (*counts, digest.hexdigest())

    async def org_row(self, org_id: UUID) -> asyncpg.Record:
        row = await self.conn.fetchrow("SELECT * FROM public.organizations WHERE id = $1", org_id)
        assert row is not None
        return row

    async def audit_count(self, org_id: UUID, action: str | None = None) -> int:
        if action is None:
            value = await self.conn.fetchval(
                "SELECT count(*) FROM public.audit_logs WHERE organization_id = $1", org_id
            )
        else:
            value = await self.conn.fetchval(
                "SELECT count(*) FROM public.audit_logs WHERE organization_id = $1 AND action = $2",
                org_id,
                action,
            )
        return int(value)

    # ---- http ------------------------------------------------------------------------------

    @staticmethod
    def headers(actor: Actor | None, **claims: Any) -> dict[str, str]:
        return auth_header(actor.user_id, **claims) if actor is not None else {}

    async def call(
        self,
        method: str,
        path: str,
        actor: Actor | None = None,
        body: Any = None,
        *,
        claims: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        merged = {**self.headers(actor, **(claims or {})), **(headers or {})}
        content: bytes | None = None
        if body is not None:
            import json

            content = json.dumps(body).encode()
            merged["Content-Type"] = "application/json"
        return await self.client.request(
            method, f"{API}{path}", headers=merged, content=content, params=params
        )

    def get(
        self, path: str, actor: Actor | None = None, **kw: Any
    ) -> Coroutine[Any, Any, httpx.Response]:
        return self.call("GET", path, actor, **kw)

    def post(
        self, path: str, actor: Actor | None, body: Any = None, **kw: Any
    ) -> Coroutine[Any, Any, httpx.Response]:
        return self.call("POST", path, actor, body, **kw)

    def patch(
        self, path: str, actor: Actor | None, body: Any = None, **kw: Any
    ) -> Coroutine[Any, Any, httpx.Response]:
        return self.call("PATCH", path, actor, body, **kw)

    async def apply(
        self, actor: Actor, *, slug: str | None = None, **overrides: Any
    ) -> httpx.Response:
        body = {
            "name": "Applicant Organization",
            "slug": slug or unique_slug(),
            "category_id": str(await self.category()),
            "description": "We apply.",
            "currency": "PKR",
            **overrides,
        }
        return await self.post("/organizations", actor, body)

    async def decide(
        self, admin: Actor, org_id: UUID, decision: str, reason: str | None = None
    ) -> httpx.Response:
        body: dict[str, Any] = {"decision": decision}
        if reason is not None:
            body["reason"] = reason
        return await self.post(f"/platform/organizations/{org_id}/decision", admin, body)


@asynccontextmanager
async def open_api(**settings_overrides: str) -> AsyncIterator[Api]:
    engine = create_async_engine(sqlalchemy_url(), connect_args={"statement_cache_size": 0})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    overrides = {
        "RATE_LIMIT_WRITE_PER_MINUTE": "100000",
        "RATE_LIMIT_READ_PER_MINUTE": "100000",
        **settings_overrides,
    }
    app = build_app(make_settings(**overrides), factory, MemoryCounterStore())
    conn = await connect()
    try:
        async with client_for(app) as client:
            api = Api(client, conn)
            api.app = app  # type: ignore[attr-defined]
            yield api
    finally:
        await conn.close()
        await engine.dispose()


class LoopRunner:
    """A private event loop so Hypothesis tests can reuse one engine across many examples."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()

    def run[T](self, coro: Coroutine[Any, Any, T]) -> T:
        return self.loop.run_until_complete(coro)

    def close(self) -> None:
        self.loop.run_until_complete(self.loop.shutdown_asyncgens())
        self.loop.close()


_SHARED: list[Any] = []


def shared_api() -> tuple[LoopRunner, Api]:
    """One engine and one event loop per test process, for Hypothesis tests.

    Hypothesis calls the test body many times, so it cannot use per-test async fixtures. The
    loop and engine live until the process exits.
    """
    if not _SHARED:
        import atexit

        runner = LoopRunner()
        ctx = open_api()
        api = runner.run(ctx.__aenter__())

        def close() -> None:
            runner.run(ctx.__aexit__(None, None, None))
            runner.close()

        atexit.register(close)
        _SHARED.extend([runner, api])
    runner, api = _SHARED
    return runner, api


def new_id() -> UUID:
    return uuid4()
