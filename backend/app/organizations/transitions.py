"""Pure organization status transition rules.

Mirrors the database status transition trigger. No I/O, no framework imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

Status = Literal["pending", "approved", "rejected", "suspended"]
Decision = Literal["approve", "reject", "suspend", "reinstate"]

# Decision -> (required current status, resulting status).
TRANSITIONS: Mapping[Decision, tuple[Status, Status]] = {
    "approve": ("pending", "approved"),
    "reject": ("pending", "rejected"),
    "suspend": ("approved", "suspended"),
    "reinstate": ("suspended", "approved"),
}

# Decisions that must carry a reason (1 to 500 characters).
REASON_REQUIRED: frozenset[Decision] = frozenset({"reject", "suspend"})


def apply_decision(current: Status, decision: Decision) -> Status | None:
    """Return the new status, or None when the decision is not permitted."""

    rule = TRANSITIONS.get(decision)
    if rule is None or rule[0] != current:
        return None
    return rule[1]
