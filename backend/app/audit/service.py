"""Audit writes through the ``audit.append()`` SQL function only.

The function derives the actor from the verified RLS claims, so this service
takes no actor argument. Metadata must not carry reason text or email
addresses; use lengths and identifiers instead (for example ``reason_length``).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from sqlalchemy import text

from app.core.request_id import request_id_var

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

ActorType = Literal["user", "platform_admin"]

_FORBIDDEN_METADATA_KEYS = frozenset({"reason", "status_reason", "email"})

_APPEND = text(
    "SELECT audit.append("
    "CAST(:action AS text), CAST(:org AS uuid), CAST(:target_type AS text), "
    "CAST(:target_id AS uuid), CAST(:actor_type AS text), "
    "CAST(:request_id AS uuid), CAST(:metadata AS jsonb))"
)


def _check_metadata(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in _FORBIDDEN_METADATA_KEYS:
                raise ValueError(f"audit metadata key {key!r} is not allowed")
            _check_metadata(child)
    elif isinstance(value, list):
        for child in value:
            _check_metadata(child)


def _current_request_id() -> UUID | None:
    raw = request_id_var.get()
    if raw is None:
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


class AuditService:
    async def append(
        self,
        session: AsyncSession,
        action: str,
        *,
        organization_id: UUID | None,
        target_type: str,
        target_id: UUID | None,
        actor_type: ActorType,
        metadata: Mapping[str, Any] | None = None,
    ) -> UUID:
        """Insert one audit row in the caller's transaction and return its ID."""
        payload: dict[str, Any] = dict(metadata) if metadata else {}
        _check_metadata(payload)
        result = await session.execute(
            _APPEND,
            {
                "action": action,
                "org": organization_id,
                "target_type": target_type,
                "target_id": target_id,
                "actor_type": actor_type,
                "request_id": _current_request_id(),
                "metadata": json.dumps(payload, default=str),
            },
        )
        new_id = result.scalar_one()
        return new_id if isinstance(new_id, UUID) else UUID(str(new_id))
