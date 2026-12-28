"""Request and response schemas, row dataclasses, and mappers for organizations.

Response models are built only through the mapper functions below, which copy an
explicit allow-list of fields from a row. A new database column never reaches a
response by accident, and each caller kind gets its own model.

Request models use ``extra="forbid"`` and strict strings. UUID fields stay lax
because the request body arrives as parsed JSON, where UUIDs are strings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    StringConstraints,
    model_validator,
)

from app.organizations.slug import validate_slug
from app.organizations.transitions import REASON_REQUIRED, Decision, Status

__all__ = [
    "AuditEntry",
    "CategoryModel",
    "Decision",
    "DecisionRequest",
    "MyOrganizationModel",
    "MyOrganizationsModel",
    "OrganizationAdminModel",
    "OrganizationAdminRow",
    "OrganizationContext",
    "OrganizationCreate",
    "OrganizationModel",
    "OrganizationOwnerModel",
    "OrganizationRow",
    "OrganizationUpdate",
    "OwnershipTransfer",
    "PublicOrganization",
    "Status",
    "admin_model",
    "category_model",
    "my_organization_model",
    "my_organizations_model",
    "organization_model",
    "owner_model",
    "public_organization",
]

# ---------------------------------------------------------------- request models


def _reject_nul(value: str) -> str:
    """PostgreSQL text cannot hold U+0000. Reject it as a 422 instead of failing with a 500."""
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


Name = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=100),
    AfterValidator(_reject_nul),
]
Description = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, max_length=1000),
    AfterValidator(_reject_nul),
]
Slug = Annotated[str, StringConstraints(strict=True), AfterValidator(validate_slug)]
Currency = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")
]  # Rust regex: $ is end of text only
Reason = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(_reject_nul),
]


class OrganizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    slug: Slug
    category_id: UUID
    description: Description
    currency: Currency


class OrganizationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    description: Description | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if self.name is None and self.description is None:
            raise ValueError("at least one field must be set")
        return self


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    reason: Reason | None = None

    @model_validator(mode="after")
    def _reason_required(self) -> Self:
        if self.decision in REASON_REQUIRED and self.reason is None:
            raise ValueError("reason is required for this decision")
        return self


class OwnershipTransfer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_owner_user_id: UUID


# ---------------------------------------------------------------- row dataclasses


@dataclass(frozen=True)
class OrganizationContext:
    """Resolved tenant context for a caller with an active membership."""

    organization_id: UUID
    status: Status
    status_reason: str | None
    is_owner: bool
    membership_status: Literal["active"] = "active"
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
    status: Status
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
    status: Status
    status_reason: str | None
    created_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AuditEntry:
    action: str
    organization_id: UUID | None
    target_type: str
    target_id: UUID | None
    actor_type: Literal["user", "platform_admin", "system"] = "user"
    request_id: UUID | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- response models


class OrganizationModel(BaseModel):
    """Shape for an active member who is not the owner. No ``status_reason``."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None
    currency: str
    status: Status
    is_owner: bool
    created_at: datetime
    updated_at: datetime


class OrganizationOwnerModel(OrganizationModel):
    """Shape for the owner. Adds the decision reason."""

    status_reason: str | None


class OrganizationAdminModel(BaseModel):
    """Platform administrator shape. No ``is_owner``."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None
    currency: str
    status: Status
    status_reason: str | None
    created_by: UUID
    decided_by: UUID | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PublicOrganization(BaseModel):
    """Exactly the public fields."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    description: str
    category_code: str
    category_label: str
    logo_path: str | None


class CategoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    code: str
    label: str


class MyOrganizationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    slug: str
    name: str
    status: Status
    is_owner: bool


class MyOrganizationsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MyOrganizationModel]
    is_platform_admin: bool


# ---------------------------------------------------------------- mappers


def organization_model(row: OrganizationRow) -> OrganizationModel:
    return OrganizationModel(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        category_code=row.category_code,
        category_label=row.category_label,
        logo_path=row.logo_path,
        currency=row.currency,
        status=row.status,
        is_owner=row.is_owner,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def owner_model(row: OrganizationRow) -> OrganizationOwnerModel:
    return OrganizationOwnerModel(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        category_code=row.category_code,
        category_label=row.category_label,
        logo_path=row.logo_path,
        currency=row.currency,
        status=row.status,
        is_owner=row.is_owner,
        created_at=row.created_at,
        updated_at=row.updated_at,
        status_reason=row.status_reason,
    )


def admin_model(row: OrganizationAdminRow) -> OrganizationAdminModel:
    return OrganizationAdminModel(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        category_code=row.category_code,
        category_label=row.category_label,
        logo_path=row.logo_path,
        currency=row.currency,
        status=row.status,
        status_reason=row.status_reason,
        created_by=row.created_by,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def public_organization(row: Any) -> PublicOrganization:
    """Map a ``public_organizations`` view row (mapping or attribute access)."""

    def get(key: str) -> Any:
        return row[key] if hasattr(row, "keys") else getattr(row, key)

    return PublicOrganization(
        slug=get("slug"),
        name=get("name"),
        description=get("description"),
        category_code=get("category_code"),
        category_label=get("category_label"),
        logo_path=get("logo_path"),
    )


def category_model(row: Any) -> CategoryModel:
    def get(key: str) -> Any:
        return row[key] if hasattr(row, "keys") else getattr(row, key)

    return CategoryModel(id=get("id"), code=get("code"), label=get("label"))


def my_organization_model(row: Any) -> MyOrganizationModel:
    def get(key: str) -> Any:
        return row[key] if hasattr(row, "keys") else getattr(row, key)

    return MyOrganizationModel(
        id=get("id"),
        slug=get("slug"),
        name=get("name"),
        status=get("status"),
        is_owner=bool(get("is_owner")),
    )


def my_organizations_model(rows: list[Any], *, is_platform_admin: bool) -> MyOrganizationsModel:
    return MyOrganizationsModel(
        items=[my_organization_model(r) for r in rows],
        is_platform_admin=is_platform_admin,
    )


def organization_for_caller(row: OrganizationRow) -> OrganizationModel:
    """Choose the model by caller kind: owners also see ``status_reason``."""
    return owner_model(row) if row.is_owner else organization_model(row)


__all__.append("organization_for_caller")
