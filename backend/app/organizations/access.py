"""Pure organization access rules.

One table drives the Operational_Guard, the access documentation test, and the
property test. No I/O. See design.md "Access module and Operational_Guard".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal["pending", "approved", "rejected", "suspended"]
Relation = Literal[
    "owner",
    "member",
    "pending_member",
    "non_member",
    "platform_admin_non_member",
    "anonymous",
]
Kind = Literal[
    "status_readable",
    "active_only",
    "owner_active_only",
    "platform",
    "public",
]

NOT_OPERATIONAL = "organization_not_operational"
FORBIDDEN = "forbidden"


@dataclass(frozen=True)
class AccessResult:
    """Outcome: HTTP status (200, 401, 403, 404) and an error code or None."""

    status: int
    code: str | None


_ALLOW = AccessResult(200, None)
_UNAUTHENTICATED = AccessResult(401, "unauthenticated")
_NOT_FOUND = AccessResult(404, "not_found")
_NOT_OPERATIONAL = AccessResult(403, NOT_OPERATIONAL)
_FORBIDDEN = AccessResult(403, FORBIDDEN)


def evaluate_access(org_status: Status, relation: Relation, kind: Kind) -> AccessResult:
    """Return the access result for a caller relation, organization status, and kind."""
    if kind == "public":
        # Public routes ignore the caller and expose approved organizations only.
        return _ALLOW if org_status == "approved" else _NOT_FOUND

    if relation == "anonymous":
        return _UNAUTHENTICATED

    if kind == "platform":
        # Platform routes depend on the Platform_Administrator flag, not on status.
        return _ALLOW if relation == "platform_admin_non_member" else _FORBIDDEN

    # Organization-scoped kinds: only an active member or owner resolves.
    # Any other relation gets the uniform 404 (no existence leak).
    if relation not in ("member", "owner"):
        return _NOT_FOUND

    if kind == "status_readable":
        return _ALLOW

    # active_only and owner_active_only: the Operational_Guard runs first.
    if org_status != "approved":
        return _NOT_OPERATIONAL
    if kind == "owner_active_only" and relation != "owner":
        return _FORBIDDEN
    return _ALLOW
