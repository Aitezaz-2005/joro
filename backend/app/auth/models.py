"""Immutable authentication models. Only verified token data enters these."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID


@dataclass(frozen=True)
class TokenClaims:
    """The only claims taken from a verified Access_Token."""

    user_id: UUID
    email: str


@dataclass(frozen=True)
class Identity:
    """Verified user identity. `email_verified` comes from the database."""

    user_id: UUID
    email: str
    email_verified: bool


@dataclass(frozen=True)
class ProfileRow:
    """A profile as read from the database under RLS."""

    id: UUID
    display_name: str
    status: str
    deactivation_requested_at: datetime | None
    created_at: datetime
    email_verified: bool


@dataclass(frozen=True)
class AuthContext:
    """Per-request authenticated context."""

    identity: Identity
    profile: ProfileRow
