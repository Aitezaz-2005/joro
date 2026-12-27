"""Organization services.

Sections (one service class each, added by tasks 6.1 to 6.4):

* ``OrganizationService``: create, update, list mine, detail, categories.
* ``DecisionService``, ``OwnershipService``, ``PublicService``: later tasks.

Every method runs inside the caller's single RLS transaction. Nothing here
commits, so an exception rolls back every step (Requirement 5.2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, cast
from uuid import UUID, uuid4

from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.audit.service import AuditService
from app.core.errors import AppError
from app.organizations import schemas
from app.organizations.repository import OrganizationRepository
from app.organizations.schemas import (
    CategoryModel,
    MyOrganizationsModel,
    OrganizationContext,
    OrganizationCreate,
    OrganizationModel,
    OrganizationUpdate,
)
from app.organizations.slug import normalize_slug
from app.organizations.transitions import apply_decision

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.organizations.repository import OrganizationAdminRow as RepoOrganizationAdminRow
    from app.organizations.repository import OrganizationRow as RepoOrganizationRow

PENDING_LIMIT: Final = 3
SLUG_CONSTRAINT: Final = "organizations_slug_key"
_UNIQUE_VIOLATION_SQLSTATE: Final = "23505"

CREATE_STEPS: Final = (
    "lock",
    "pending_cap",
    "category",
    "organization",
    "membership",
    "audit_registered",
    "audit_owner_assigned",
    "constraints",
)


class InjectedFailure(RuntimeError):
    """Raised by the ``fail_after`` test hook."""


def _not_found() -> AppError:
    return AppError(404, "not_found", "Resource not found.")


def _is_slug_violation(exc: IntegrityError) -> bool:
    orig = exc.orig
    cause = getattr(orig, "__cause__", None)
    sqlstate = (
        getattr(orig, "sqlstate", None)
        or getattr(cause, "sqlstate", None)
        or getattr(orig, "pgcode", None)
    )
    constraint = getattr(cause, "constraint_name", None) or getattr(orig, "constraint_name", None)
    if constraint is not None:
        return bool(constraint == SLUG_CONSTRAINT)
    return bool(sqlstate in (None, _UNIQUE_VIOLATION_SQLSTATE) and SLUG_CONSTRAINT in str(orig))


def _to_row(row: RepoOrganizationRow) -> schemas.OrganizationRow:
    return schemas.OrganizationRow(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        category_code=row.category_code,
        category_label=row.category_label,
        logo_path=row.logo_path,
        currency=row.currency,
        status=cast("schemas.Status", row.status),
        status_reason=row.status_reason,
        is_owner=row.is_owner,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_admin_row(row: RepoOrganizationAdminRow) -> schemas.OrganizationAdminRow:
    return schemas.OrganizationAdminRow(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        category_code=row.category_code,
        category_label=row.category_label,
        logo_path=row.logo_path,
        currency=row.currency,
        status=cast("schemas.Status", row.status),
        status_reason=row.status_reason,
        created_by=row.created_by,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class OrganizationService:
    def __init__(
        self,
        repository: OrganizationRepository | None = None,
        audit: AuditService | None = None,
        *,
        fail_after: str | None = None,
    ) -> None:
        if fail_after is not None and fail_after not in CREATE_STEPS:
            raise ValueError(f"unknown step {fail_after!r}")
        self._repo = repository or OrganizationRepository()
        self._audit = audit or AuditService()
        self._fail_after = fail_after

    def _checkpoint(self, step: str) -> None:
        if self._fail_after == step:
            raise InjectedFailure(f"injected failure after {step}")

    # ---- create -----------------------------------------------------------

    async def create(
        self, session: AsyncSession, user_id: UUID, body: OrganizationCreate
    ) -> schemas.OrganizationRow:
        repo = self._repo

        await repo.lock_creator(session, user_id)
        self._checkpoint("lock")

        if await repo.count_pending_for_creator(session) >= PENDING_LIMIT:
            raise AppError(
                409,
                "pending_limit_reached",
                "You already have the maximum number of pending applications.",
            )
        self._checkpoint("pending_cap")

        category_id = body.category_id
        if await repo.get_active_category(session, category_id) is None:
            raise RequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "category_id"),
                        "msg": "Category does not exist.",
                    }
                ]
            )
        self._checkpoint("category")

        organization_id = uuid4()
        try:
            await repo.insert_organization(
                session,
                organization_id=organization_id,
                slug=body.slug,
                name=body.name,
                description=body.description,
                category_id=category_id,
                currency=body.currency,
            )
        except IntegrityError as exc:
            if _is_slug_violation(exc):
                raise AppError(409, "slug_taken", "That slug is already in use.") from exc
            raise
        self._checkpoint("organization")

        await repo.insert_owner_membership(session, organization_id)
        self._checkpoint("membership")

        await self._audit.append(
            session,
            "organization.registered",
            organization_id=organization_id,
            target_type="organization",
            target_id=organization_id,
            actor_type="user",
            metadata={"slug": body.slug},
        )
        self._checkpoint("audit_registered")

        await self._audit.append(
            session,
            "organization.owner_assigned",
            organization_id=organization_id,
            target_type="organization",
            target_id=organization_id,
            actor_type="user",
            metadata={"owner_user_id": str(user_id)},
        )
        self._checkpoint("audit_owner_assigned")

        await repo.set_constraints_immediate(session)
        self._checkpoint("constraints")

        row = await repo.get_for_member(session, organization_id)
        if row is None:  # pragma: no cover - the owner row was just inserted
            raise RuntimeError("created organization is not visible to its creator")
        return _to_row(row)

    # ---- update -----------------------------------------------------------

    async def update(
        self, session: AsyncSession, ctx: OrganizationContext, body: OrganizationUpdate
    ) -> schemas.OrganizationRow:
        """Update name and description. No audit row (see design, handoff gap)."""
        changed = await self._repo.update_settings(
            session,
            ctx.organization_id,
            name=body.name,
            description=body.description,
        )
        if changed == 0:
            raise _not_found()
        return await self._load(session, ctx.organization_id)

    # ---- reads ------------------------------------------------------------

    async def list_mine(self, session: AsyncSession) -> MyOrganizationsModel:
        rows = await self._repo.list_my_organizations(session)
        is_admin = await self._repo.is_platform_admin(session)
        return schemas.my_organizations_model(list(rows), is_platform_admin=is_admin)

    async def detail(
        self, session: AsyncSession, ctx: OrganizationContext
    ) -> schemas.OrganizationRow:
        return await self._load(session, ctx.organization_id)

    async def categories(self, session: AsyncSession) -> list[CategoryModel]:
        rows = await self._repo.list_active_categories(session)
        return [schemas.category_model(r) for r in rows]

    # ---- response selection -------------------------------------------------

    @staticmethod
    def to_model(row: schemas.OrganizationRow) -> OrganizationModel:
        """Owners also see ``status_reason``; other members do not."""
        return schemas.organization_for_caller(row)

    async def _load(self, session: AsyncSession, organization_id: UUID) -> schemas.OrganizationRow:
        row = await self._repo.get_for_member(session, organization_id)
        if row is None:
            raise _not_found()
        return _to_row(row)


_DECISION_ACTIONS: Final[dict[str, str]] = {
    "approve": "organization.approved",
    "reject": "organization.rejected",
    "suspend": "organization.suspended",
    "reinstate": "organization.reinstated",
}
_STORED_REASON_DECISIONS: Final = frozenset({"reject", "suspend"})


class DecisionService:
    """Platform administrator decisions on organization status."""

    def __init__(
        self,
        repository: OrganizationRepository | None = None,
        audit: AuditService | None = None,
    ) -> None:
        self._repo = repository or OrganizationRepository()
        self._audit = audit or AuditService()

    async def decide(
        self,
        session: AsyncSession,
        organization_id: UUID,
        body: schemas.DecisionRequest,
    ) -> schemas.OrganizationAdminRow:
        repo = self._repo

        current = await repo.lock_status(session, organization_id)
        if current is None:
            raise _not_found()

        new_status = apply_decision(cast("schemas.Status", current), body.decision)
        if new_status is None:
            raise _invalid_transition()

        stored_reason = body.reason if body.decision in _STORED_REASON_DECISIONS else None
        applied = await repo.apply_decision(
            session,
            organization_id,
            expected_status=current,
            new_status=new_status,
            reason=stored_reason,
        )
        if not applied:
            raise _invalid_transition()

        await self._audit.append(
            session,
            _DECISION_ACTIONS[body.decision],
            organization_id=organization_id,
            target_type="organization",
            target_id=organization_id,
            actor_type="platform_admin",
            metadata={
                "previous_status": current,
                "new_status": new_status,
                "reason_length": len(body.reason) if body.reason else 0,
            },
        )
        await repo.set_constraints_immediate(session)

        row = await repo.get_admin(session, organization_id)
        if row is None:  # pragma: no cover - the row was just updated
            raise _not_found()
        return _to_admin_row(row)

    async def list_platform(
        self,
        session: AsyncSession,
        *,
        status: str | None,
        limit: int,
        offset: int,
    ) -> list[schemas.OrganizationAdminRow]:
        rows = await self._repo.list_platform(session, status=status, limit=limit, offset=offset)
        return [_to_admin_row(r) for r in rows]


def _invalid_transition() -> AppError:
    return AppError(
        409, "invalid_transition", "That decision is not allowed in the current status."
    )


_INSUFFICIENT_PRIVILEGE_SQLSTATE: Final = "42501"
_RAISE_EXCEPTION_SQLSTATE: Final = "P0001"


def _db_error_details(exc: DBAPIError) -> tuple[str | None, str]:
    """Return ``(sqlstate, message)`` from a SQLAlchemy-wrapped asyncpg error."""
    orig = exc.orig
    cause = getattr(orig, "__cause__", None)
    sqlstate = (
        getattr(orig, "sqlstate", None)
        or getattr(cause, "sqlstate", None)
        or getattr(orig, "pgcode", None)
    )
    message = getattr(cause, "message", None) or getattr(orig, "message", None) or str(orig)
    return sqlstate, str(message)


class OwnershipService:
    """Owner-initiated ownership transfer through ``app.transfer_ownership``."""

    def __init__(self, repository: OrganizationRepository | None = None) -> None:
        self._repo = repository or OrganizationRepository()

    async def transfer(
        self,
        session: AsyncSession,
        ctx: OrganizationContext,
        caller_user_id: UUID,
        body: schemas.OwnershipTransfer,
    ) -> schemas.OrganizationRow:
        repo = self._repo
        target = body.new_owner_user_id

        if target == caller_user_id:
            raise _invalid_transfer_target()
        if not await repo.has_active_membership(session, ctx.organization_id, target):
            raise _not_found()

        try:
            await repo.transfer_ownership(session, ctx.organization_id, target)
        except DBAPIError as exc:
            mapped = _map_transfer_error(exc)
            if mapped is None:
                raise
            raise mapped from exc

        await repo.set_constraints_immediate(session)

        row = await repo.get_for_member(session, ctx.organization_id)
        if row is None:  # pragma: no cover - the caller remains an active member
            raise _not_found()
        return _to_row(row)


def _invalid_transfer_target() -> AppError:
    return AppError(409, "invalid_transfer_target", "That member cannot receive ownership.")


def _map_transfer_error(exc: DBAPIError) -> AppError | None:
    sqlstate, message = _db_error_details(exc)
    if sqlstate == _INSUFFICIENT_PRIVILEGE_SQLSTATE:
        return AppError(403, "forbidden", "Access denied.")
    if sqlstate == _RAISE_EXCEPTION_SQLSTATE:
        if "organization_not_operational" in message:
            return AppError(403, "organization_not_operational", "Organization is not operational.")
        if "invalid_transfer_target" in message:
            return _invalid_transfer_target()
    return None


PUBLIC_LIST_MAX: Final = 50


class PublicService:
    """Unauthenticated reads through the ``public_organizations`` view."""

    def __init__(self, repository: OrganizationRepository | None = None) -> None:
        self._repo = repository or OrganizationRepository()

    async def list(
        self, session: AsyncSession, *, limit: int = PUBLIC_LIST_MAX, offset: int = 0
    ) -> list[schemas.PublicOrganization]:
        bounded = max(1, min(limit, PUBLIC_LIST_MAX))
        rows = await self._repo.list_public(session, limit=bounded, offset=max(0, offset))
        return [schemas.public_organization(r) for r in rows]

    async def get(self, session: AsyncSession, slug: str) -> schemas.PublicOrganization:
        row = await self._repo.get_public(session, normalize_slug(slug))
        if row is None:
            raise _not_found()
        return schemas.public_organization(row)
