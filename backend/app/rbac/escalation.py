"""Pure privilege-escalation rules. Test oracle for the SQL checks.

Runtime enforcement lives in the database functions. All sets are subsets of
the permission catalog. The Owner is exempt from the "hold" rule only.
"""

from __future__ import annotations

from collections.abc import Set


def can_grant(actor_is_owner: bool, actor_codes: Set[str], role_codes: Set[str]) -> bool:
    """Assign, revoke, or invite with a role: the actor must hold every code of it."""
    return actor_is_owner or frozenset(role_codes) <= frozenset(actor_codes)


def can_manage_role(
    actor_is_owner: bool,
    actor_codes: Set[str],
    current_codes: Set[str],
    added_codes: Set[str],
) -> bool:
    """Edit, rename, or delete a role: hold what it holds now and what is added."""
    return actor_is_owner or (frozenset(current_codes) | frozenset(added_codes)) <= frozenset(
        actor_codes
    )


def can_act_on(
    actor_is_owner: bool,
    actor_codes: Set[str],
    target_codes: Set[str],
    same_user: bool,
) -> bool:
    """Suspend, reinstate, or remove a member. Never on oneself, even the Owner."""
    return (not same_user) and (actor_is_owner or frozenset(target_codes) <= frozenset(actor_codes))
