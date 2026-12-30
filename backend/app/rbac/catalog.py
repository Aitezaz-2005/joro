"""Fixed permission catalog and role templates.

This module mirrors the ``permissions`` table and ``app.seed_role_templates``
in the 05-membership-rbac migration and ``docs/RBAC_MATRIX.md``. Tests compare
all three. The catalog never gains or loses a code at runtime.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

PermissionCode = Literal[
    "org.settings.manage",
    "members.view",
    "members.manage",
    "team.invite",
    "roles.manage",
    "events.manage",
    "events.publish",
    "registrations.view",
    "payments.verify",
    "attendance.scan",
    "attendance.view",
    "attendance.reverse",
    "finance.view",
    "finance.record",
    "finance.approve_expense",
    "finance.adjust",
    "documents.upload",
    "documents.manage",
    "documents.view_restricted",
    "announcements.manage",
    "audit.view",
]

# code -> area. Insertion order is the stable UI order (permissions.sort_order).
PERMISSION_CODES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "org.settings.manage": "organization",
        "members.view": "membership",
        "members.manage": "membership",
        "team.invite": "team",
        "roles.manage": "roles",
        "events.manage": "events",
        "events.publish": "events",
        "registrations.view": "registrations",
        "payments.verify": "payments",
        "attendance.scan": "attendance",
        "attendance.view": "attendance",
        "attendance.reverse": "attendance",
        "finance.view": "finance",
        "finance.record": "finance",
        "finance.approve_expense": "finance",
        "finance.adjust": "finance",
        "documents.upload": "documents",
        "documents.manage": "documents",
        "documents.view_restricted": "documents",
        "announcements.manage": "announcements",
        "audit.view": "audit",
    }
)

# Codes enforced by backend routes in this stage. The rest are stored and shown only.
ENFORCED_CODES: Final[frozenset[str]] = frozenset(
    {
        "members.view",
        "members.manage",
        "team.invite",
        "roles.manage",
        "events.manage",
        "events.publish",
        "registrations.view",
        "attendance.scan",
        "attendance.view",
        "attendance.reverse",
    }
)

_ALL: Final[frozenset[str]] = frozenset(PERMISSION_CODES)

# template_key -> (display name, permission codes).
TEMPLATES: Final[Mapping[str, tuple[str, frozenset[str]]]] = MappingProxyType(
    {
        "owner": ("Owner", _ALL),
        "administrator": ("Administrator", _ALL),
        "treasurer": (
            "Treasurer",
            frozenset(
                {
                    "payments.verify",
                    "finance.view",
                    "finance.record",
                    "finance.adjust",
                    "documents.upload",
                    "documents.view_restricted",
                }
            ),
        ),
        "event_manager": (
            "Event Manager",
            frozenset(
                {
                    "members.view",
                    "events.manage",
                    "events.publish",
                    "registrations.view",
                    "attendance.scan",
                    "attendance.view",
                    "documents.upload",
                    "announcements.manage",
                }
            ),
        ),
        # Spec 09: the "Check-in Staff" UI role. Scans and views attendance only.
        "check_in_staff": (
            "Check-in Staff",
            frozenset({"attendance.scan", "attendance.view"}),
        ),
        "member": ("Member", frozenset()),
    }
)
