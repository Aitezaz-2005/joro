"""RLS-aware request session (ADR-004).

One transaction per request. The transaction switches to the limited
``app_authenticated`` role and stores the verified claims in the
transaction-local setting ``request.jwt.claims``, so PostgreSQL RLS policies
see the same identity that FastAPI verified.
"""

import json
from collections.abc import AsyncIterator
from typing import Protocol
from uuid import UUID

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class ClaimsLike(Protocol):
    """Minimal shape needed here. ``auth.models.TokenClaims`` satisfies it."""

    @property
    def user_id(self) -> UUID: ...


async def get_public_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a session for unauthenticated public reads (D-10).

    Same machinery as ``get_rls_session`` but with empty claims, so no user
    identity is visible to RLS policies. Public data is read through the
    ``public_organizations`` view only.
    """
    factory = request.app.state.session_factory
    async with factory() as session, session.begin():
        await session.execute(text("SET LOCAL ROLE app_authenticated"))
        await session.execute(
            text("SELECT set_config('request.jwt.claims', :claims, true)"),
            {"claims": "{}"},
        )
        yield session


async def get_rls_session(request: Request, claims: ClaimsLike) -> AsyncIterator[AsyncSession]:
    """Yield a session in one RLS transaction: commit on success, roll back on exception.

    ``SET LOCAL ROLE`` takes a fixed identifier, so it is a constant. The claims
    JSON is passed as a bound parameter to ``set_config`` with ``is_local=true``.
    """
    factory = request.app.state.session_factory
    claims_json = json.dumps({"sub": str(claims.user_id)})
    async with factory() as session, session.begin():
        await session.execute(text("SET LOCAL ROLE app_authenticated"))
        await session.execute(
            text("SELECT set_config('request.jwt.claims', :claims, true)"),
            {"claims": claims_json},
        )
        yield session
