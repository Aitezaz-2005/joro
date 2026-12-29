"""Tenant_Resolver and access dependencies.

The organization ID comes from the URL path only. Header, query, and body values
named ``organization_id`` are never read. Invalid UUIDs, unknown organizations, and
callers without an active membership share one 404 call site (``_not_found``).
Access decisions come from ``organizations.access.evaluate_access``.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, fields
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
from app.rbac.catalog import PermissionCode
from app.rbac.repository import RbacRepository

__all__ = [
    "ATTENDANCE_REVERSE",
    "ATTENDANCE_SCAN",
    "ATTENDANCE_VIEW",
    "EVENTS_MANAGE",
    "EVENTS_PUBLISH",
    "MEMBERS_MANAGE",
    "MEMBERS_VIEW",
    "PERMISSION_ATTR",
    "REGISTRATIONS_VIEW",
    "ROLES_MANAGE",
    "TEAM_INVITE",
    "OrganizationContext",
    "PermissionContext",
    "member",
    "operational_member",
    "owner",
    "platform_admin",
    "require_permission",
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
        membership_id=row.membership_id,
        user_id=row.user_id,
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


PERMISSION_ATTR = "__permission__"


@dataclass(frozen=True)
class PermissionContext(OrganizationContext):
    """Organization context plus the caller's permission codes for this request."""

    permissions: frozenset[str] = frozenset()


def require_permission(code: PermissionCode) -> Callable[..., Awaitable[PermissionContext]]:
    """Build a dependency requiring ``code``. Runs after ``operational_member``.

    Permissions are read from the database on every request and never cached.
    A read failure returns 503 and never grants access.
    """

    @mark_access_kind("permission")
    async def _dependency(
        ctx: Annotated[OrganizationContext, Depends(operational_member)],
        session: Annotated[AsyncSession, Depends(get_rls_session)],
    ) -> PermissionContext:
        try:
            codes = await RbacRepository().my_permission_codes(session, ctx.organization_id)
        except AppError:
            raise
        except Exception:
            raise AppError(503, "service_unavailable", "Service is not ready.") from None
        if code not in codes:
            raise AppError(403, "forbidden", "Access denied.")
        base = {f.name: getattr(ctx, f.name) for f in fields(OrganizationContext)}
        return PermissionContext(**base, permissions=frozenset(codes))

    setattr(_dependency, PERMISSION_ATTR, code)
    return _dependency


# One object per code, so FastAPI caches it and parsed_body(after=...) reuses it.
MEMBERS_VIEW = require_permission("members.view")
MEMBERS_MANAGE = require_permission("members.manage")
TEAM_INVITE = require_permission("team.invite")
ROLES_MANAGE = require_permission("roles.manage")
EVENTS_MANAGE = require_permission("events.manage")
EVENTS_PUBLISH = require_permission("events.publish")
REGISTRATIONS_VIEW = require_permission("registrations.view")
ATTENDANCE_SCAN = require_permission("attendance.scan")
ATTENDANCE_VIEW = require_permission("attendance.view")
ATTENDANCE_REVERSE = require_permission("attendance.reverse")
