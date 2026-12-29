"""Pure rule oracles for events, registrations, and attendance (design D-14).

These functions are test oracles. Runtime enforcement stays in SQL; no runtime
caller uses them for a decision. Property tests compare the database outcome
with these results.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

RegistrationError = Literal[
    "not_found",
    "event_cancelled",
    "event_not_open",
    "registration_closed",
    "ticket_type_unavailable",
    "already_registered",
    "event_full",
]

EventStatus = Literal["draft", "published", "cancelled", "completed", "archived"]
EventAction = Literal["publish", "cancel", "complete", "archive"]
TransitionError = Literal["invalid_event_transition", "event_not_ended"]

# (current status, action) -> next status
_TRANSITIONS: dict[tuple[str, str], EventStatus] = {
    ("draft", "publish"): "published",
    ("draft", "cancel"): "cancelled",
    ("published", "cancel"): "cancelled",
    ("published", "complete"): "completed",
    ("completed", "archive"): "archived",
    ("cancelled", "archive"): "archived",
}


def decide_registration(
    *,
    is_member: bool,
    can_manage: bool,
    event_status: str,
    now: datetime,
    opens: datetime,
    closes: datetime,
    ticket_active: bool,
    sales_open: datetime,
    sales_close: datetime,
    has_active_registration: bool,
    active_count: int,
    capacity: int | None,
) -> Literal["ok"] | RegistrationError:
    """Return the first failing check, in the design order, or ``"ok"``.

    Order: not a member, draft hidden, event_cancelled, event_not_open,
    registration_closed, ticket_type_unavailable, already_registered, event_full.
    ``not_found`` stands for the Not_Found_Response. A null capacity is unlimited.
    """
    if not is_member:
        return "not_found"
    if event_status == "draft" and not can_manage:
        return "not_found"
    if event_status == "cancelled":
        return "event_cancelled"
    if event_status != "published":
        return "event_not_open"
    if not (opens <= now < closes):
        return "registration_closed"
    if not ticket_active or not (sales_open <= now < sales_close):
        return "ticket_type_unavailable"
    if has_active_registration:
        return "already_registered"
    if capacity is not None and active_count >= capacity:
        return "event_full"
    return "ok"


@dataclass(frozen=True)
class EventTimes:
    starts_at: datetime
    ends_at: datetime
    registration_closes_at: datetime


def validate_time_change(old: EventTimes, new: EventTimes, has_active_registration: bool) -> bool:
    """D-12: while an active registration exists, ``starts_at`` may only move
    earlier or stay, ``ends_at`` and ``registration_closes_at`` only later or stay.
    Without one, any change is allowed by this rule. Returns True when allowed.
    """
    if not has_active_registration:
        return True
    return (
        new.starts_at <= old.starts_at
        and new.ends_at >= old.ends_at
        and new.registration_closes_at >= old.registration_closes_at
    )


@dataclass(frozen=True)
class AttendanceRow:
    """One registration. ``checked_in`` means a non-reversed check-in exists."""

    registration_status: str
    checked_in: bool


@dataclass(frozen=True)
class AttendanceCounts:
    confirmed_count: int
    checked_in_count: int
    not_checked_in_count: int


def summarize_attendance(rows: Sequence[AttendanceRow]) -> AttendanceCounts:
    """Count confirmed registrations and how many of them are checked in."""
    confirmed = [r for r in rows if r.registration_status == "confirmed"]
    checked_in = sum(1 for r in confirmed if r.checked_in)
    return AttendanceCounts(
        confirmed_count=len(confirmed),
        checked_in_count=checked_in,
        not_checked_in_count=len(confirmed) - checked_in,
    )


def next_event_status(
    current: str,
    action: str,
    now: datetime | None = None,
    ends_at: datetime | None = None,
) -> EventStatus | TransitionError:
    """Return the new stored status, or the error code the database returns.

    ``complete`` before ``ends_at`` gives ``event_not_ended``. Any transition
    not in the allowed set, including repeats, gives ``invalid_event_transition``.
    """
    target = _TRANSITIONS.get((current, action))
    if target is None:
        return "invalid_event_transition"
    if action == "complete" and now is not None and ends_at is not None and now < ends_at:
        return "event_not_ended"
    return target
