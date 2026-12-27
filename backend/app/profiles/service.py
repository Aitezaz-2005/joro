"""Profile service. Writes no audit row (OI-7). Never logs display name or email."""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING

from app.profiles.repository import ProfileRepository

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from app.auth.models import ProfileRow, TokenClaims

DEFAULT_DISPLAY_NAME = "Member"
_MAX_LENGTH = 80


class ProfileNotFoundError(RuntimeError):
    """The profile vanished right after it was ensured. Maps to a 500."""


class ProfileService:
    def __init__(self, repository: ProfileRepository | None = None) -> None:
        self._repo = repository or ProfileRepository()

    async def ensure_and_load(self, session: AsyncSession, claims: TokenClaims) -> ProfileRow:
        await self._repo.ensure(session, claims.user_id, self.default_display_name(claims.email))
        row = await self._repo.get_current(session)
        if row is None:
            raise ProfileNotFoundError("profile not found after ensure")
        return row

    async def update_display_name(
        self,
        session: AsyncSession,
        user_id: UUID,
        display_name: str,
    ) -> ProfileRow:
        row = await self._repo.update_display_name(session, display_name)
        if row is None:
            raise ProfileNotFoundError("profile not found on update")
        return row

    async def request_deactivation(
        self,
        session: AsyncSession,
        user_id: UUID,
    ) -> ProfileRow:
        row = await self._repo.request_deactivation(session)
        if row is None:
            raise ProfileNotFoundError("profile not found on deactivation")
        return row

    @staticmethod
    def default_display_name(email: str) -> str:
        """Local part of the email, control characters replaced, at most 80 code points."""
        local = email.rpartition("@")[0] if "@" in email else email
        cleaned = "".join(" " if unicodedata.category(ch) in {"Cc", "Cs"} else ch for ch in local)
        name = cleaned.strip()[:_MAX_LENGTH].strip()
        return name or DEFAULT_DISPLAY_NAME
