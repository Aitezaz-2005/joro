"""Pure membership state table. Test oracle for ``app.next_membership_status``.

No database or network access. ``current`` is ``None`` when the user has no
membership row yet. Reapplying (``rejected``/``left`` to ``pending``) uses the
same ``apply`` action as the first application.
"""

from __future__ import annotations

from typing import Final, Literal

MembershipStatus = Literal["pending", "active", "rejected", "suspended", "left", "removed"]
MembershipAction = Literal[
    "apply",
    "approve",
    "reject",
    "suspend",
    "reinstate",
    "remove",
    "leave",
    "accept_invitation",
]

STATUSES: Final[tuple[str, ...]] = (
    "pending",
    "active",
    "rejected",
    "suspended",
    "left",
    "removed",
)
ACTIONS: Final[tuple[str, ...]] = (
    "apply",
    "approve",
    "reject",
    "suspend",
    "reinstate",
    "remove",
    "leave",
    "accept_invitation",
)

# (current status or None, action) -> next status.
TRANSITIONS: Final[dict[tuple[str | None, str], str]] = {
    (None, "apply"): "pending",
    ("rejected", "apply"): "pending",
    ("left", "apply"): "pending",
    ("pending", "approve"): "active",
    ("pending", "reject"): "rejected",
    ("active", "suspend"): "suspended",
    ("suspended", "reinstate"): "active",
    ("active", "remove"): "removed",
    ("suspended", "remove"): "removed",
    ("active", "leave"): "left",
    (None, "accept_invitation"): "active",
    ("pending", "accept_invitation"): "active",
    ("rejected", "accept_invitation"): "active",
    ("left", "accept_invitation"): "active",
    ("removed", "accept_invitation"): "active",
}

# Status-only pairs, as enforced by the ``memberships_transition_guard`` trigger.
ALLOWED_STATUS_PAIRS: Final[frozenset[tuple[str, str]]] = frozenset(
    (current, new) for (current, _), new in TRANSITIONS.items() if current is not None
)


def next_status(current: str | None, action: str) -> str | None:
    """Return the next status, or ``None`` when the pair is not allowed."""
    return TRANSITIONS.get((current, action))


def is_allowed(current: str | None, action: str) -> bool:
    return (current, action) in TRANSITIONS


def is_allowed_status_change(current: str, new: str) -> bool:
    """True when some action moves ``current`` to ``new``."""
    return (current, new) in ALLOWED_STATUS_PAIRS
