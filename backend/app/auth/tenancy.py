"""Tenant_Resolver and access dependencies.

The organization ID comes from the URL path only. Header, query, and body values
named ``organization_id`` are never read. Invalid UUIDs, unknown organizations, and
callers without an active membership share one 404 call site (``_not_found``).
Access decisions come from ``organizations.access.evaluate_access``.
"""

from typing import Annotated, cast
from uuid import UUID

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import authenticated, get_rls_session, mark_access_kind
from app.auth.models import AuthContext
from app.core.errors import AppError
from app.organizations.access import Kind, Relation, Status, evaluate_access
from app.organizations.repository import OrganizationRepository
from app.organizations.schemas import OrganizationContext

__all__ = [
    "OrganizationContext",
    "member",
    "operational_member",
    "owner",
    "platform_admin",
]

_IS_PLATFORM_ADMIN = text("SELECT app.is_platform_admin()")


def _not_found() -> AppError:
    return AppError(404, "not_found", "Resource not found.")


def _raise_if_denied(ctx: OrganizationContext, kind: Kind) -> None:
    relation: Relation = "owner" if ctx.is_owner else "member"
    result = evaluate_access(ctx.status, relation, kind)
    # Relation is always member or owner here, so 404 cannot occur.
    if result.status == 403:
        if result.code == "organization_not_operational":
            raise AppError(403, "organization_not_operational", "Organization is not operational.")
        raise AppError(403, "forbidden", "Access denied.")
    if result.status != 200:
        raise AppError(403, "forbidden", "Access denied.")


@mark_access_kind("member")
async def member(
    organization_id: str,
    _auth: Annotated[AuthContext, Depends(authenticated)],
    session: Annotated[AsyncSession, Depends(get_rls_session)],
) -> OrganizationContext:
    """Resolve the caller's active membership in the path organization."""
    row = None
    try:
        parsed = UUID(organization_id)
    except ValueError:
        parsed = None
    if parsed is not None:
        row = await OrganizationRepository().find_membership_context(session, parsed)
    if row is None:
        raise _not_found()
    return OrganizationContext(
        organization_id=row.organization_id,
        status=cast("Status", row.status),
        status_reason=row.status_reason,
        is_owner=row.is_owner,
    )


@mark_access_kind("operational_member")
async def operational_member(
    ctx: Annotated[OrganizationContext, Depends(member)],
) -> OrganizationContext:
    """Active member of an approved organization."""
    _raise_if_denied(ctx, "active_only")
    return ctx


@mark_access_kind("owner")
async def owner(
    ctx: Annotated[OrganizationContext, Depends(member)],
) -> OrganizationContext:
    """Owner of an approved organization. The operational guard runs first (D-8)."""
    _raise_if_denied(ctx, "owner_active_only")
    return ctx


@mark_access_kind("platform_admin")
async def platform_admin(
    auth: Annotated[AuthContext, Depends(authenticated)],
    session: Annotated[AsyncSession, Depends(get_rls_session)],
) -> AuthContext:
    """Require the database Platform_Administrator flag, read on every request."""
    result = await session.execute(_IS_PLATFORM_ADMIN)
    if result.scalar() is not True:
        raise AppError(403, "forbidden", "Access denied.")
    return auth
