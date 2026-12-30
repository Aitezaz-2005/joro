"""Map database error codes raised by the events functions to ``AppError``.

Uses the same mechanism as ``app/rbac/errors.py``: the function raises a plain
code string, and the table below gives the HTTP status, code, and fixed message.
Not-found bodies never contain an identifier or a reason.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import MappingProxyType
from typing import Final

from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError
from app.rbac.errors import _sqlstate_and_message, map_db_error

_INSUFFICIENT_PRIVILEGE: Final = "42501"

_Entry = tuple[int, str, str]

_DB_CODES: Final = MappingProxyType(
    {
        "not_found": (404, "not_found", "Resource not found."),
        "forbidden": (403, "forbidden", "Access denied."),
        "invalid_input": (422, "invalid_input", "The request is not valid."),
        "organization_not_operational": (
            403,
            "organization_not_operational",
            "Organization is not operational.",
        ),
        "event_locked": (409, "event_locked", "The event can no longer be edited."),
        "event_field_locked": (
            409,
            "event_field_locked",
            "That field cannot be changed for this event.",
        ),
        "cost_designation_conflict": (
            409,
            "cost_designation_conflict",
            "Ticket types contradict the cost designation.",
        ),
        "event_incomplete": (
            409,
            "event_incomplete",
            "The event is missing a required location or online link.",
        ),
        "no_ticket_type": (409, "no_ticket_type", "The event needs an active ticket type."),
        "invalid_event_transition": (
            409,
            "invalid_event_transition",
            "That action is not allowed in the current event status.",
        ),
        "event_not_ended": (409, "event_not_ended", "The event has not ended yet."),
        "ticket_price_invalid": (
            409,
            "ticket_price_invalid",
            "The price does not match the cost designation.",
        ),
        "ticket_type_locked": (
            409,
            "ticket_type_locked",
            "That ticket type change is not allowed after registrations exist.",
        ),
        "ticket_type_name_taken": (
            409,
            "ticket_type_name_taken",
            "A ticket type with that name exists.",
        ),
        "event_cancelled": (409, "event_cancelled", "The event was cancelled."),
        "event_not_open": (409, "event_not_open", "The event is not open."),
        "registration_closed": (
            409,
            "registration_closed",
            "Registration is closed for this event.",
        ),
        "ticket_type_unavailable": (
            409,
            "ticket_type_unavailable",
            "The ticket type is not available.",
        ),
        "already_registered": (409, "already_registered", "You are already registered."),
        "payment_arranged_with_organizer": (
            422,
            "payment_arranged_with_organizer",
            "Payment is arranged with the organizer.",
        ),
        "event_full": (409, "event_full", "The event is full."),
        "invalid_registration_transition": (
            409,
            "invalid_registration_transition",
            "That action is not allowed in the current registration status.",
        ),
        "registration_checked_in": (
            409,
            "registration_checked_in",
            "The registration has already been checked in.",
        ),
        "registration_not_confirmed": (
            409,
            "registration_not_confirmed",
            "The registration is not confirmed.",
        ),
        "ticket_not_found": (404, "ticket_not_found", "Ticket not found."),
        "ticket_already_used": (409, "ticket_already_used", "The ticket was already used."),
        "event_not_open_for_check_in": (
            409,
            "event_not_open_for_check_in",
            "The event is not open for check-in.",
        ),
        "checkin_already_reversed": (
            409,
            "checkin_already_reversed",
            "The check-in was already reversed.",
        ),
    }
)


def _lookup(message: str) -> _Entry | None:
    entry = _DB_CODES.get(message)
    if entry is not None:
        return entry
    # A wrapped driver message can read "<class '...'>: not_found".
    return _DB_CODES.get(message.rsplit(":", 1)[-1].strip())


def _failed_in_audit_append(exc: DBAPIError) -> bool:
    """True when the server error CONTEXT shows the failure came from ``audit.append``."""
    orig = exc.orig
    for candidate in (orig, getattr(orig, "__cause__", None)):
        context = getattr(candidate, "context", None)
        if isinstance(context, str) and "function audit.append(" in context:
            return True
    return False


def map_event_db_error(exc: DBAPIError) -> AppError | None:
    """Return the ``AppError`` for a known database error, or ``None`` for an unknown one.

    A failed audit write maps to 503 ``service_unavailable`` (Requirement 20.2). The raised
    exception has already aborted the transaction, so the change is rolled back.
    """
    sqlstate, message = _sqlstate_and_message(exc)
    if _failed_in_audit_append(exc):
        return AppError(503, "service_unavailable", "Service is not ready.")
    entry = _lookup(message)
    if entry is not None:
        status, code, text = entry
        return AppError(status, code, text)
    if sqlstate == _INSUFFICIENT_PRIVILEGE:
        return AppError(403, "forbidden", "Access denied.")
    # Shared codes (for example membership errors) keep their existing mapping.
    return map_db_error(exc)


@contextmanager
def translate_event_db_errors() -> Iterator[None]:
    """Raise ``AppError`` for known database errors. Re-raise unknown ones unchanged."""
    try:
        yield
    except DBAPIError as exc:
        mapped = map_event_db_error(exc)
        if mapped is None:
            raise
        raise mapped from exc
