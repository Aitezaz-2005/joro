"""Profile persistence. All statements use bound parameters and run under RLS.

Ownership comes from ``app.current_user_id()`` (the verified claims set by the
RLS session), so the query and the RLS policies agree on the acting user.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text

from app.auth.models import ProfileRow

if TYPE_CHECKING:
    from sqlalchemy import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

_ENSURE = text(
    "INSERT INTO profiles (id, display_name) VALUES (:sub, :default_name) "
    "ON CONFLICT (id) DO NOTHING"
)

_SELECT = text(
    """
SELECT id, display_name, status, deactivation_requested_at, created_at,
       app.current_email_confirmed() AS email_verified
  FROM profiles WHERE id = app.current_user_id()
"""
)

_UPDATE_NAME = text(
    """
UPDATE profiles SET display_name = :name, updated_at = now()
 WHERE id = app.current_user_id()
RETURNING id, display_name, status, deactivation_requested_at, created_at,
          app.current_email_confirmed() AS email_verified
"""
)

_REQUEST_DEACTIVATION = text(
    """
UPDATE profiles
   SET deactivation_requested_at = COALESCE(deactivation_requested_at, now()),
       updated_at = CASE WHEN deactivation_requested_at IS NULL THEN now() ELSE updated_at END
 WHERE id = app.current_user_id()
RETURNING id, display_name, status, deactivation_requested_at, created_at,
          app.current_email_confirmed() AS email_verified
"""
)


def _to_row(mapping: RowMapping) -> ProfileRow:
    return ProfileRow(
        id=mapping["id"],
        display_name=mapping["display_name"],
        status=mapping["status"],
        deactivation_requested_at=mapping["deactivation_requested_at"],
        created_at=mapping["created_at"],
        email_verified=bool(mapping["email_verified"]),
    )


class ProfileRepository:
    async def ensure(self, session: AsyncSession, user_id: UUID, default_name: str) -> None:
        """Create the profile if missing. Concurrent callers both succeed."""
        await session.execute(_ENSURE, {"sub": user_id, "default_name": default_name})

    async def get_current(self, session: AsyncSession) -> ProfileRow | None:
        result = await session.execute(_SELECT)
        mapping = result.mappings().first()
        return _to_row(mapping) if mapping is not None else None

    async def update_display_name(self, session: AsyncSession, name: str) -> ProfileRow | None:
        result = await session.execute(_UPDATE_NAME, {"name": name})
        mapping = result.mappings().first()
        return _to_row(mapping) if mapping is not None else None

    async def request_deactivation(self, session: AsyncSession) -> ProfileRow | None:
        result = await session.execute(_REQUEST_DEACTIVATION)
        mapping = result.mappings().first()
        return _to_row(mapping) if mapping is not None else None
