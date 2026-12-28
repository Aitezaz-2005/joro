"""Membership, role, and invitation services.

Every method runs inside the caller's single RLS transaction and never commits, so an
exception rolls back every step. Authorization, escalation, last-owner, and audit rules
live in the ``app.*`` database functions. The repository translates their errors to
``AppError`` (``translate_db_errors``), so each repository call here is already mapped.

Invitation tokens: ``secrets.token_urlsafe(32)`` (43 characters). Only the SHA-256 hex
hash reaches the database. The plain token appears once, in the creation response, and
is never logged or written to audit metadata.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import TYPE_CHECKING, Final
from uuid import UUID

from app.audit.service import _current_request_id
from app.core.errors import AppError
from app.rbac import schemas
from app.rbac.repository import RbacRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.auth.tenancy import PermissionContext
    from app.organizations.schemas import OrganizationContext

ACCEPT_PATH_PREFIX: Final = "/invitations/accept#token="
_MEMBER_SCAN_PAGE: Final = schemas.MAX_PAGE_LIMIT
_MEMBER_SCAN_MAX_PAGES: Final = 200


def _not_found() -> AppError:
    return AppError(404, "not_found", "Resource not found.")


def _clamp(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, schemas.MAX_PAGE_LIMIT)), max(0, offset)


def new_invitation_token() -> tuple[str, str]:
    """Return ``(token, sha256_hex)``. The token has 256 bits of randomness."""
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode("ascii")).hexdigest()


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class MembershipService:
    def __init__(self, repository: RbacRepository | None = None) -> None:
        self._repo = repository or RbacRepository()

    async def apply(self, session: AsyncSession, slug: str) -> schemas.ApplicationModel:
        row = await self._repo.apply(session, slug=slug, request_id=_current_request_id())
        for application in await self._repo.my_applications(session):
            if application["membership_id"] == row["membership_id"]:
                return schemas.application_model(application)
        raise _not_found()  # pragma: no cover - the row was just written for this caller

    async def my_applications(self, session: AsyncSession) -> list[schemas.ApplicationModel]:
        return [schemas.application_model(r) for r in await self._repo.my_applications(session)]

    async def decide(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        membership_id: UUID,
        decision: str,
    ) -> schemas.MembershipModel:
        await self._repo.decide(
            session,
            ctx.organization_id,
            membership_id,
            decision=decision,
            request_id=_current_request_id(),
        )
        return await self._load_member(session, ctx, membership_id)

    async def leave(self, session: AsyncSession, ctx: OrganizationContext) -> None:
        await self._repo.leave(session, ctx.organization_id, request_id=_current_request_id())

    async def set_roles(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        membership_id: UUID,
        role_ids: list[UUID],
    ) -> schemas.MembershipModel:
        await self._repo.set_membership_roles(
            session,
            ctx.organization_id,
            membership_id,
            role_ids,
            request_id=_current_request_id(),
        )
        return await self._load_member(session, ctx, membership_id)

    async def list_members(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        *,
        status: str | None,
        core_team: bool | None,
        limit: int,
        offset: int,
    ) -> schemas.Page[schemas.MembershipModel]:
        limit, offset = _clamp(limit, offset)
        rows, total = await self._repo.list_members(
            session,
            ctx.organization_id,
            status=status,
            core_team=core_team,
            limit=limit,
            offset=offset,
        )
        return schemas.page(
            [schemas.membership_model(r) for r in rows], total=total, limit=limit, offset=offset
        )

    async def directory(
        self, session: AsyncSession, ctx: OrganizationContext, *, limit: int, offset: int
    ) -> schemas.Page[schemas.DirectoryEntry]:
        limit, offset = _clamp(limit, offset)
        rows, total = await self._repo.member_directory(
            session, ctx.organization_id, limit=limit, offset=offset
        )
        return schemas.page(
            [schemas.directory_entry(r) for r in rows], total=total, limit=limit, offset=offset
        )

    async def access(self, session: AsyncSession, ctx: OrganizationContext) -> schemas.AccessModel:
        if ctx.membership_id is None:
            raise _not_found()
        codes = await self._repo.my_permission_codes(session, ctx.organization_id)
        return schemas.access_model(
            membership_id=ctx.membership_id, is_owner=ctx.is_owner, permissions=codes
        )

    async def _load_member(
        self, session: AsyncSession, ctx: PermissionContext, membership_id: UUID
    ) -> schemas.MembershipModel:
        """Find one membership through the permission-checked listing (all statuses)."""
        offset = 0
        for _ in range(_MEMBER_SCAN_MAX_PAGES):
            rows, total = await self._repo.list_members(
                session,
                ctx.organization_id,
                status=None,
                core_team=None,
                limit=_MEMBER_SCAN_PAGE,
                offset=offset,
            )
            for row in rows:
                if row["membership_id"] == membership_id:
                    return schemas.membership_model(row)
            offset += _MEMBER_SCAN_PAGE
            if offset >= total:
                break
        raise _not_found()


class RoleService:
    def __init__(self, repository: RbacRepository | None = None) -> None:
        self._repo = repository or RbacRepository()

    async def permissions(self, session: AsyncSession) -> list[schemas.PermissionModel]:
        return [schemas.permission_model(r) for r in await self._repo.list_permissions(session)]

    async def list(
        self, session: AsyncSession, ctx: OrganizationContext
    ) -> list[schemas.RoleModel]:
        return [
            schemas.role_model(r) for r in await self._repo.list_roles(session, ctx.organization_id)
        ]

    async def create(
        self, session: AsyncSession, ctx: PermissionContext, body: schemas.RoleCreate
    ) -> schemas.RoleModel:
        role_id = await self._repo.create_role(
            session,
            ctx.organization_id,
            name=body.name,
            description=body.description,
            permission_codes=list(body.permission_codes),
            request_id=_current_request_id(),
        )
        return await self._load(session, ctx, role_id)

    async def update(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        role_id: UUID,
        body: schemas.RoleUpdate,
    ) -> schemas.RoleModel:
        await self._repo.update_role(
            session,
            ctx.organization_id,
            role_id,
            name=body.name,
            description=body.description,
            permission_codes=(
                None if body.permission_codes is None else list(body.permission_codes)
            ),
            request_id=_current_request_id(),
        )
        return await self._load(session, ctx, role_id)

    async def delete(self, session: AsyncSession, ctx: PermissionContext, role_id: UUID) -> None:
        await self._repo.delete_role(
            session, ctx.organization_id, role_id, request_id=_current_request_id()
        )

    async def _load(
        self, session: AsyncSession, ctx: OrganizationContext, role_id: UUID
    ) -> schemas.RoleModel:
        row = await self._repo.get_role(session, ctx.organization_id, role_id)
        if row is None:
            raise _not_found()
        return schemas.role_model(row)


class InvitationService:
    def __init__(self, repository: RbacRepository | None = None) -> None:
        self._repo = repository or RbacRepository()

    async def create(
        self, session: AsyncSession, ctx: PermissionContext, body: schemas.InvitationCreate
    ) -> schemas.InvitationCreatedModel:
        """Create an invitation. The response never depends on whether the email has an account."""
        token, token_hash = new_invitation_token()
        created = await self._repo.create_invitation(
            session,
            ctx.organization_id,
            email=body.email,
            role_ids=list(body.role_ids),
            token_hash=token_hash,
            request_id=_current_request_id(),
        )
        row = await self._repo.get_invitation(session, ctx.organization_id, created["id"])
        if row is None:
            raise _not_found()  # pragma: no cover - the row was just written in this transaction
        return schemas.invitation_created_model(
            row, token=token, accept_path=f"{ACCEPT_PATH_PREFIX}{token}"
        )

    async def list(
        self,
        session: AsyncSession,
        ctx: PermissionContext,
        *,
        status: str | None,
        limit: int,
        offset: int,
    ) -> schemas.Page[schemas.InvitationModel]:
        limit, offset = _clamp(limit, offset)
        rows, total = await self._repo.list_invitations(
            session, ctx.organization_id, status=status, limit=limit, offset=offset
        )
        return schemas.page(
            [schemas.invitation_model(r) for r in rows], total=total, limit=limit, offset=offset
        )

    async def revoke(
        self, session: AsyncSession, ctx: PermissionContext, invitation_id: UUID
    ) -> schemas.InvitationModel:
        await self._repo.revoke_invitation(
            session, ctx.organization_id, invitation_id, request_id=_current_request_id()
        )
        row = await self._repo.get_invitation(session, ctx.organization_id, invitation_id)
        if row is None:
            raise _not_found()  # pragma: no cover - the row was just updated
        return schemas.invitation_model(row)

    async def accept(self, session: AsyncSession, body: schemas.InvitationAccept) -> UUID:
        """Accept by token. Returns the organization ID. Every failure is the same 404."""
        row = await self._repo.accept_invitation(
            session, token_hash=hash_invitation_token(body.token), request_id=_current_request_id()
        )
        organization_id: UUID = row["organization_id"]
        return organization_id
