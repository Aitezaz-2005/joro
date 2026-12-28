"""Map database error codes raised by the ``app.*`` functions to ``AppError``."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import MappingProxyType
from typing import Final

import structlog
from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError

_log = structlog.get_logger("app.rbac.errors")

_INSUFFICIENT_PRIVILEGE: Final = "42501"
_CHECK_VIOLATION: Final = "23514"

_Entry = tuple[int, str, str]

_DB_CODES: Final = MappingProxyType(
    {
        "not_found": (404, "not_found", "Resource not found."),
        "organization_not_operational": (
            403,
            "organization_not_operational",
            "Organization is not operational.",
        ),
        "forbidden": (403, "forbidden", "Access denied."),
        "escalation_not_allowed": (
            403,
            "escalation_not_allowed",
            "You cannot grant permissions you do not hold.",
        ),
        "self_change_not_allowed": (
            403,
            "self_change_not_allowed",
            "You cannot change your own membership or roles.",
        ),
        "role_locked": (403, "role_locked", "This role cannot be changed."),
        "email_not_verified": (403, "email_not_verified", "Verify your email address first."),
        "owner_protected": (
            409,
            "owner_protected",
            "The organization owner cannot be changed this way.",
        ),
        "owner_cannot_hold_roles": (
            409,
            "owner_cannot_hold_roles",
            "The organization owner cannot hold roles.",
        ),
        "invalid_transition": (
            409,
            "invalid_transition",
            "That action is not allowed in the current status.",
        ),
        "membership_not_active": (
            409,
            "membership_not_active",
            "The membership is not active.",
        ),
        "role_in_use": (409, "role_in_use", "Members still hold this role."),
        "role_name_taken": (409, "role_name_taken", "A role with that name exists."),
        "role_limit_reached": (
            409,
            "role_limit_reached",
            "The organization has reached the role limit.",
        ),
        "invitation_exists": (
            409,
            "invitation_exists",
            "A pending invitation already exists for that email.",
        ),
        "invitation_limit_reached": (
            409,
            "invitation_limit_reached",
            "The organization has reached the pending invitation limit.",
        ),
        "already_member": (409, "already_member", "You are already a member."),
        "application_pending": (
            409,
            "application_pending",
            "Your application is already pending.",
        ),
        "membership_suspended": (409, "membership_suspended", "Your membership is suspended."),
        "membership_removed": (409, "membership_removed", "Your membership was removed."),
    }
)


def _sqlstate_and_message(exc: DBAPIError) -> tuple[str | None, str]:
    orig = exc.orig
    cause = getattr(orig, "__cause__", None)
    sqlstate = (
        getattr(orig, "sqlstate", None)
        or getattr(cause, "sqlstate", None)
        or getattr(orig, "pgcode", None)
        or getattr(cause, "pgcode", None)
    )
    message = getattr(cause, "message", None) or getattr(orig, "message", None) or str(orig)
    return (str(sqlstate) if sqlstate else None), str(message).strip()


def _lookup(message: str) -> _Entry | None:
    entry = _DB_CODES.get(message)
    if entry is not None:
        return entry
    # A wrapped driver message can read "<class '...'>: not_found".
    return _DB_CODES.get(message.rsplit(":", 1)[-1].strip())


def _to_app_error(entry: _Entry) -> AppError:
    status, code, message = entry
    return AppError(status, code, message)


def map_db_error(exc: DBAPIError) -> AppError | None:
    """Return the ``AppError`` for a known database error, or ``None`` for an unknown one."""
    sqlstate, message = _sqlstate_and_message(exc)
    entry = _lookup(message)

    if sqlstate == _CHECK_VIOLATION:
        # A trigger backstop fired, so a service check was bypassed or is missing.
        fallback = "owner_protected" if "owner" in message.lower() else "invalid_transition"
        _log.error("rbac_trigger_backstop_hit", sqlstate=sqlstate, db_code=message[:64])
        return _to_app_error(
            entry if entry is not None and entry[0] == 409 else _DB_CODES[fallback]
        )

    if entry is not None:
        return _to_app_error(entry)
    if sqlstate == _INSUFFICIENT_PRIVILEGE:
        return _to_app_error(_DB_CODES["forbidden"])
    return None


@contextmanager
def translate_db_errors() -> Iterator[None]:
    """Raise ``AppError`` for known database errors. Re-raise unknown ones unchanged."""
    try:
        yield
    except DBAPIError as exc:
        mapped = map_db_error(exc)
        if mapped is None:
            raise
        raise mapped from exc
