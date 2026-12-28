"""Request and response schemas and mappers for membership, roles, and invitations.

Request models use ``extra="forbid"`` and strict strings, so a client cannot send
``organization_id``, ``user_id``, ``status``, ``is_owner``, or any other field.
UUID fields stay lax because the body arrives as parsed JSON, where UUIDs are strings.

Response models are built only through the mapper functions below, which copy an
explicit allow-list of fields from a row (mapping or attribute access). A new
database column never reaches a response by accident.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.organizations.slug import validate_slug
from app.rbac.catalog import PermissionCode

__all__ = [
    "AccessModel",
    "ApplicationCreate",
    "ApplicationModel",
    "DirectoryEntry",
    "InvitationAccept",
    "InvitationCreate",
    "InvitationCreatedModel",
    "InvitationModel",
    "MembershipDecision",
    "MembershipModel",
    "MembershipRoleRef",
    "MembershipRolesReplace",
    "Page",
    "PermissionModel",
    "RoleCreate",
    "RoleModel",
    "RoleUpdate",
    "access_model",
    "application_model",
    "directory_entry",
    "invitation_created_model",
    "invitation_model",
    "membership_model",
    "page",
    "permission_model",
    "role_model",
]

MAX_PAGE_LIMIT = 50
MAX_ROLES_PER_MEMBER = 5

# ---------------------------------------------------------------- request types


def _reject_nul(value: str) -> str:
    """PostgreSQL text cannot hold U+0000. Reject it as a 422 instead of failing with a 500."""
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


def _unique(values: list[Any]) -> list[Any]:
    if len(set(values)) != len(values):
        raise ValueError("duplicate values are not allowed")
    return values


RoleName = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=2, max_length=50),
    AfterValidator(_reject_nul),
]
RoleDescription = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, max_length=200),
    AfterValidator(_reject_nul),
]
Slug = Annotated[str, StringConstraints(strict=True), AfterValidator(validate_slug)]

# Strips, lowercases, caps at 254 characters, and matches a simple local@domain.tld shape.
# No email-validator dependency. Rust regex: ``$`` matches end of text only.
InviteEmail = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=254,
        pattern=r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$",
    ),
]
InviteToken = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{43}$")]


# ---------------------------------------------------------------- request models


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Slug


class MembershipDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "suspend", "reinstate", "remove"]


class MembershipRolesReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_ids: Annotated[list[UUID], Field(max_length=MAX_ROLES_PER_MEMBER), AfterValidator(_unique)]


class RoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: RoleName
    description: RoleDescription = ""
    permission_codes: Annotated[list[PermissionCode], Field(max_length=21), AfterValidator(_unique)]


class RoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: RoleName | None = None
    description: RoleDescription | None = None
    permission_codes: (
        Annotated[list[PermissionCode], Field(max_length=21), AfterValidator(_unique)] | None
    ) = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if self.name is None and self.description is None and self.permission_codes is None:
            raise ValueError("at least one field must be set")
        return self


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: InviteEmail
    role_ids: Annotated[
        list[UUID],
        Field(default_factory=list, max_length=MAX_ROLES_PER_MEMBER),
        AfterValidator(_unique),
    ]


class InvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: InviteToken


# ---------------------------------------------------------------- response models


class PermissionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    description: str
    area: str
    is_enforced: bool


class AccessModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    membership_id: UUID
    is_owner: bool
    permissions: list[str]


class RoleModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    description: str
    template_key: str | None
    is_locked: bool
    permission_codes: list[str]
    member_count: int
    created_at: datetime
    updated_at: datetime


class MembershipRoleRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str


class MembershipModel(BaseModel):
    """Shape for a caller holding ``members.view``. Carries the email."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    user_id: UUID
    display_name: str
    email: str | None
    status: str
    is_owner: bool
    roles: list[MembershipRoleRef]
    requested_at: datetime | None
    joined_at: datetime | None
    status_changed_at: datetime | None


class DirectoryEntry(BaseModel):
    """Display name only. Never an email, an ID, or a status."""

    model_config = ConfigDict(extra="forbid")

    display_name: str


class InvitationModel(BaseModel):
    """Never carries ``token`` or ``token_hash``."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    email: str
    status: Literal["pending", "accepted", "revoked", "expired"]
    role_ids: list[UUID]
    expires_at: datetime
    created_at: datetime
    invited_by_display_name: str | None


class InvitationCreatedModel(InvitationModel):
    """Creation response only. The token is shown once and never stored in plain text."""

    token: str
    accept_path: str
    delivery: Literal["development_simulation"] = "development_simulation"


class ApplicationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    organization_slug: str
    organization_name: str
    status: str
    requested_at: datetime | None
    decided_at: datetime | None


class Page[T](BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=MAX_PAGE_LIMIT)
    offset: int = Field(ge=0)


# ---------------------------------------------------------------- mappers


def _get(row: Any, key: str) -> Any:
    return row[key] if hasattr(row, "keys") else getattr(row, key)


def _get_opt(row: Any, key: str, default: Any = None) -> Any:
    if hasattr(row, "keys"):
        return row[key] if key in row.keys() else default  # noqa: SIM118 - Row.keys() is a method
    return getattr(row, key, default)


def permission_model(row: Any) -> PermissionModel:
    return PermissionModel(
        code=_get(row, "code"),
        description=_get(row, "description"),
        area=_get(row, "area"),
        is_enforced=bool(_get(row, "is_enforced")),
    )


def access_model(*, membership_id: UUID, is_owner: bool, permissions: Iterable[str]) -> AccessModel:
    return AccessModel(
        membership_id=membership_id,
        is_owner=is_owner,
        permissions=sorted(set(permissions)),
    )


def role_model(row: Any) -> RoleModel:
    return RoleModel(
        id=_get(row, "id"),
        name=_get(row, "name"),
        description=_get(row, "description"),
        template_key=_get(row, "template_key"),
        is_locked=bool(_get(row, "is_locked")),
        permission_codes=sorted(_get(row, "permission_codes") or []),
        member_count=int(_get_opt(row, "member_count", 0) or 0),
        created_at=_get(row, "created_at"),
        updated_at=_get(row, "updated_at"),
    )


def _role_refs(raw: Any) -> list[MembershipRoleRef]:
    refs: list[MembershipRoleRef] = []
    for item in raw or []:
        refs.append(MembershipRoleRef(id=_get(item, "id"), name=_get(item, "name")))
    return refs


def membership_model(row: Any, *, include_email: bool = True) -> MembershipModel:
    """Map a membership row. ``include_email`` is true only for ``members.view`` callers."""
    return MembershipModel(
        id=_get(row, "id"),
        user_id=_get(row, "user_id"),
        display_name=_get(row, "display_name"),
        email=_get(row, "email") if include_email else None,
        status=_get(row, "status"),
        is_owner=bool(_get(row, "is_owner")),
        roles=_role_refs(_get_opt(row, "roles", [])),
        requested_at=_get_opt(row, "requested_at"),
        joined_at=_get_opt(row, "joined_at"),
        status_changed_at=_get_opt(row, "status_changed_at"),
    )


def directory_entry(row: Any) -> DirectoryEntry:
    return DirectoryEntry(display_name=_get(row, "display_name"))


def _invitation_status(status: str, expires_at: datetime, now: datetime | None) -> str:
    moment = now or datetime.now(UTC)
    if status == "pending" and expires_at <= moment:
        return "expired"
    return status


def invitation_model(row: Any, *, now: datetime | None = None) -> InvitationModel:
    expires_at = _get(row, "expires_at")
    return InvitationModel(
        id=_get(row, "id"),
        email=_get(row, "email"),
        status=_invitation_status(_get(row, "status"), expires_at, now),
        role_ids=list(_get_opt(row, "role_ids", []) or []),
        expires_at=expires_at,
        created_at=_get(row, "created_at"),
        invited_by_display_name=_get_opt(row, "invited_by_display_name"),
    )


def invitation_created_model(
    row: Any, *, token: str, accept_path: str, now: datetime | None = None
) -> InvitationCreatedModel:
    base = invitation_model(row, now=now)
    return InvitationCreatedModel(**base.model_dump(), token=token, accept_path=accept_path)


def application_model(row: Any) -> ApplicationModel:
    return ApplicationModel(
        id=_get(row, "id"),
        organization_slug=_get(row, "organization_slug"),
        organization_name=_get(row, "organization_name"),
        status=_get(row, "status"),
        requested_at=_get_opt(row, "requested_at"),
        decided_at=_get_opt(row, "decided_at"),
    )


def page[T](items: Sequence[T], *, total: int, limit: int, offset: int) -> Page[T]:
    return Page[T](items=list(items), total=total, limit=limit, offset=offset)
