"""Organization persistence. All statements use bound parameters and run under RLS.

Every method that touches a tenant row takes ``organization_id`` (Requirement 6.6).
Organization INSERTs omit ``RETURNING`` and use a caller-supplied UUID (D-5), because
the creator is not yet a member and cannot pass the SELECT policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text

if TYPE_CHECKING:
    from sqlalchemy import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class CategoryRow:
    id: UUID
    code: str
    label: str


@dataclass(frozen=True)
class MyOrganizationRow:
    id: UUID
    slug: str
    name: str
    status: str
    is_owner: bool


@dataclass(frozen=True)
class MembershipLookupRow:
    """Result of the Tenant_Resolver query."""

    organization_id: UUID
    status: str
    status_reason: str | None
    is_owner: bool
    membership_id: UUID | None = None
    user_id: UUID | None = None


@dataclass(frozen=True)
class OrganizationRow:
    id: UUID
    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None
    currency: str
    status: str
    status_reason: str | None
    is_owner: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class OrganizationAdminRow:
    id: UUID
    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None
    currency: str
    status: str
    status_reason: str | None
    created_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class PublicOrganizationRow:
    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None


_CATEGORIES = text(
    "SELECT id, code, label FROM organization_categories WHERE is_active ORDER BY label, code"
)

_CATEGORY_BY_ID = text(
    "SELECT id, code, label FROM organization_categories WHERE id = :category_id AND is_active"
)

_MY_ORGANIZATIONS = text(
    """
SELECT o.id, o.slug::text AS slug, o.name, o.status, m.is_owner
  FROM organization_memberships m
  JOIN organizations o ON o.id = m.organization_id
 WHERE m.user_id = app.current_user_id() AND m.status = 'active'
 ORDER BY o.name, o.id
"""
)

_IS_PLATFORM_ADMIN = text("SELECT app.is_platform_admin()")

_CREATOR_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:uid, 0))")

_COUNT_PENDING = text(
    "SELECT count(*) FROM organizations "
    "WHERE created_by = app.current_user_id() AND status = 'pending'"
)

_TENANT_LOOKUP = text(
    """
SELECT o.id, o.status, o.status_reason, m.is_owner,
       m.id AS membership_id, m.user_id AS user_id
  FROM organizations o
  JOIN organization_memberships m
    ON m.organization_id = o.id
   AND m.user_id = app.current_user_id()
   AND m.status = 'active'
 WHERE o.id = :organization_id
"""
)

_INSERT_ORGANIZATION = text(
    """
INSERT INTO organizations
       (id, slug, name, description, category_id, currency, status, created_by)
VALUES (:id, :slug, :name, :description, :category_id, :currency, 'pending',
        app.current_user_id())
"""
)

_INSERT_OWNER_MEMBERSHIP = text(
    """
INSERT INTO organization_memberships (organization_id, user_id, status, is_owner)
VALUES (:organization_id, app.current_user_id(), 'active', true)
"""
)

_SELECT_FOR_MEMBER = text(
    """
SELECT o.id, o.slug::text AS slug, o.name, o.description, c.code AS category_code,
       c.label AS category_label, o.logo_path, o.currency::text AS currency,
       o.status, o.status_reason, m.is_owner, o.created_at, o.updated_at
  FROM organizations o
  JOIN organization_categories c ON c.id = o.category_id
  JOIN organization_memberships m
    ON m.organization_id = o.id
   AND m.user_id = app.current_user_id()
   AND m.status = 'active'
 WHERE o.id = :organization_id
"""
)

_UPDATE_SETTINGS = text(
    """
UPDATE organizations
   SET name = COALESCE(:name, name),
       description = COALESCE(:description, description),
       updated_at = now()
 WHERE id = :organization_id
"""
)

_LOCK_STATUS = text("SELECT status FROM organizations WHERE id = :organization_id FOR UPDATE")

_DECIDE = text(
    """
UPDATE organizations
   SET status = :new_status,
       status_reason = :reason,
       decided_by = app.current_user_id(),
       decided_at = now(),
       updated_at = now()
 WHERE id = :organization_id AND status = :expected_status
"""
)

_ADMIN_COLUMNS = """
SELECT o.id, o.slug::text AS slug, o.name, o.description, c.code AS category_code,
       c.label AS category_label, o.logo_path, o.currency::text AS currency,
       o.status, o.status_reason, o.created_by, o.decided_by, o.decided_at,
       o.created_at, o.updated_at
  FROM organizations o
  JOIN organization_categories c ON c.id = o.category_id
"""

_SELECT_ADMIN_ONE = text(_ADMIN_COLUMNS + " WHERE o.id = :organization_id")

_LIST_PLATFORM = text(
    _ADMIN_COLUMNS
    + """
 WHERE (CAST(:status AS text) IS NULL OR o.status = CAST(:status AS text))
 ORDER BY o.created_at, o.id
 LIMIT :limit OFFSET :offset
"""
)

_ACTIVE_MEMBERSHIP_EXISTS = text(
    "SELECT 1 FROM organization_memberships "
    "WHERE organization_id = :organization_id AND user_id = :user_id AND status = 'active'"
)

_TRANSFER_OWNERSHIP = text("SELECT app.transfer_ownership(:organization_id, :new_owner_user_id)")

_SET_IMMEDIATE = text("SET CONSTRAINTS ALL IMMEDIATE")

_PUBLIC_COLUMNS = """
SELECT slug, name, description, category_code, category_label, logo_path
  FROM public.public_organizations
"""

_PUBLIC_LIST = text(_PUBLIC_COLUMNS + " ORDER BY name, slug LIMIT :limit OFFSET :offset")

_PUBLIC_ONE = text(_PUBLIC_COLUMNS + " WHERE slug = :slug")


def _category(m: RowMapping) -> CategoryRow:
    return CategoryRow(id=m["id"], code=m["code"], label=m["label"])


def _organization(m: RowMapping) -> OrganizationRow:
    return OrganizationRow(
        id=m["id"],
        slug=m["slug"],
        name=m["name"],
        description=m["description"],
        category_code=m["category_code"],
        category_label=m["category_label"],
        logo_path=m["logo_path"],
        currency=m["currency"],
        status=m["status"],
        status_reason=m["status_reason"],
        is_owner=bool(m["is_owner"]),
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _admin(m: RowMapping) -> OrganizationAdminRow:
    return OrganizationAdminRow(
        id=m["id"],
        slug=m["slug"],
        name=m["name"],
        description=m["description"],
        category_code=m["category_code"],
        category_label=m["category_label"],
        logo_path=m["logo_path"],
        currency=m["currency"],
        status=m["status"],
        status_reason=m["status_reason"],
        created_by=m["created_by"],
        decided_by=m["decided_by"],
        decided_at=m["decided_at"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


def _public(m: RowMapping) -> PublicOrganizationRow:
    return PublicOrganizationRow(
        slug=m["slug"],
        name=m["name"],
        description=m["description"],
        category_code=m["category_code"],
        category_label=m["category_label"],
        logo_path=m["logo_path"],
    )


class OrganizationRepository:
    # ---- categories -------------------------------------------------------

    async def list_active_categories(self, session: AsyncSession) -> list[CategoryRow]:
        result = await session.execute(_CATEGORIES)
        return [_category(m) for m in result.mappings()]

    async def get_active_category(
        self, session: AsyncSession, category_id: UUID
    ) -> CategoryRow | None:
        result = await session.execute(_CATEGORY_BY_ID, {"category_id": category_id})
        m = result.mappings().first()
        return _category(m) if m is not None else None

    # ---- caller-scoped reads ---------------------------------------------

    async def list_my_organizations(self, session: AsyncSession) -> list[MyOrganizationRow]:
        result = await session.execute(_MY_ORGANIZATIONS)
        return [
            MyOrganizationRow(
                id=m["id"],
                slug=m["slug"],
                name=m["name"],
                status=m["status"],
                is_owner=bool(m["is_owner"]),
            )
            for m in result.mappings()
        ]

    async def is_platform_admin(self, session: AsyncSession) -> bool:
        result = await session.execute(_IS_PLATFORM_ADMIN)
        return bool(result.scalar())

    # ---- tenant lookup ----------------------------------------------------

    async def find_membership_context(
        self, session: AsyncSession, organization_id: UUID
    ) -> MembershipLookupRow | None:
        """Organization plus the caller's active membership, under RLS."""
        result = await session.execute(_TENANT_LOOKUP, {"organization_id": organization_id})
        m = result.mappings().first()
        if m is None:
            return None
        return MembershipLookupRow(
            organization_id=m["id"],
            status=m["status"],
            status_reason=m["status_reason"],
            is_owner=bool(m["is_owner"]),
            membership_id=m["membership_id"],
            user_id=m["user_id"],
        )

    async def get_for_member(
        self, session: AsyncSession, organization_id: UUID
    ) -> OrganizationRow | None:
        result = await session.execute(_SELECT_FOR_MEMBER, {"organization_id": organization_id})
        m = result.mappings().first()
        return _organization(m) if m is not None else None

    # ---- create -----------------------------------------------------------

    async def lock_creator(self, session: AsyncSession, user_id: UUID) -> None:
        """Serialize concurrent applications by the same creator (pending cap)."""
        await session.execute(_CREATOR_LOCK, {"uid": str(user_id)})

    async def count_pending_for_creator(self, session: AsyncSession) -> int:
        result = await session.execute(_COUNT_PENDING)
        return int(result.scalar_one())

    async def insert_organization(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        slug: str,
        name: str,
        description: str,
        category_id: UUID,
        currency: str,
    ) -> None:
        """Insert without RETURNING (D-5). A duplicate slug raises IntegrityError."""
        await session.execute(
            _INSERT_ORGANIZATION,
            {
                "id": organization_id,
                "slug": slug,
                "name": name,
                "description": description,
                "category_id": category_id,
                "currency": currency,
            },
        )

    async def insert_owner_membership(self, session: AsyncSession, organization_id: UUID) -> None:
        await session.execute(_INSERT_OWNER_MEMBERSHIP, {"organization_id": organization_id})

    async def set_constraints_immediate(self, session: AsyncSession) -> None:
        """Fire deferred constraint triggers inside the handler (D-6)."""
        await session.execute(_SET_IMMEDIATE)

    # ---- update -----------------------------------------------------------

    async def update_settings(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        name: str | None,
        description: str | None,
    ) -> int:
        result = await session.execute(
            _UPDATE_SETTINGS,
            {"organization_id": organization_id, "name": name, "description": description},
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # ---- decision ---------------------------------------------------------

    async def lock_status(self, session: AsyncSession, organization_id: UUID) -> str | None:
        """SELECT ... FOR UPDATE. Returns None when the organization is not visible."""
        result = await session.execute(_LOCK_STATUS, {"organization_id": organization_id})
        return result.scalar_one_or_none()

    async def apply_decision(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        expected_status: str,
        new_status: str,
        reason: str | None,
    ) -> bool:
        """Guarded UPDATE. False means the status moved before the write."""
        result = await session.execute(
            _DECIDE,
            {
                "organization_id": organization_id,
                "expected_status": expected_status,
                "new_status": new_status,
                "reason": reason,
            },
        )
        return int(result.rowcount or 0) == 1  # type: ignore[attr-defined]

    async def get_admin(
        self, session: AsyncSession, organization_id: UUID
    ) -> OrganizationAdminRow | None:
        result = await session.execute(_SELECT_ADMIN_ONE, {"organization_id": organization_id})
        m = result.mappings().first()
        return _admin(m) if m is not None else None

    async def list_platform(
        self, session: AsyncSession, *, status: str | None, limit: int, offset: int
    ) -> list[OrganizationAdminRow]:
        result = await session.execute(
            _LIST_PLATFORM, {"status": status, "limit": limit, "offset": offset}
        )
        return [_admin(m) for m in result.mappings()]

    # ---- ownership transfer ----------------------------------------------

    async def has_active_membership(
        self, session: AsyncSession, organization_id: UUID, user_id: UUID
    ) -> bool:
        result = await session.execute(
            _ACTIVE_MEMBERSHIP_EXISTS, {"organization_id": organization_id, "user_id": user_id}
        )
        return result.first() is not None

    async def transfer_ownership(
        self, session: AsyncSession, organization_id: UUID, new_owner_user_id: UUID
    ) -> None:
        await session.execute(
            _TRANSFER_OWNERSHIP,
            {"organization_id": organization_id, "new_owner_user_id": new_owner_user_id},
        )

    # ---- public view ------------------------------------------------------

    async def list_public(
        self, session: AsyncSession, *, limit: int, offset: int
    ) -> list[PublicOrganizationRow]:
        result = await session.execute(_PUBLIC_LIST, {"limit": limit, "offset": offset})
        return [_public(m) for m in result.mappings()]

    async def get_public(self, session: AsyncSession, slug: str) -> PublicOrganizationRow | None:
        result = await session.execute(_PUBLIC_ONE, {"slug": slug})
        m = result.mappings().first()
        return _public(m) if m is not None else None
