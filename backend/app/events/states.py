"""Derived event states and ticket availability (pure functions, no I/O).

Derived states are computed from timestamps at read time and never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

StoredState = Literal["draft", "published", "cancelled", "completed", "archived"]
RegistrationState = Literal["registration_upcoming", "registration_open", "registration_closed"]
TimingState = Literal["ongoing", "ended"]


@dataclass(frozen=True)
class DerivedStates:
    registration: RegistrationState | None
    timing: TimingState | None


def derive_states(
    stored: StoredState,
    now: datetime,
    opens: datetime,
    closes: datetime,
    starts: datetime,
    ends: datetime,
) -> DerivedStates:
    """Return the registration and timing states for an event at ``now``.

    Registration state exists only for a published event. Timing state is None
    for draft and cancelled events and while ``now < starts``.
    """
    registration: RegistrationState | None = None
    if stored == "published":
        if now < opens:
            registration = "registration_upcoming"
        elif now < closes:
            registration = "registration_open"
        else:
            registration = "registration_closed"

    timing: TimingState | None = None
    if stored not in ("draft", "cancelled"):
        if now >= ends:
            timing = "ended"
        elif now >= starts:
            timing = "ongoing"

    return DerivedStates(registration=registration, timing=timing)


def ticket_available(
    is_active: bool,
    now: datetime,
    sales_open: datetime | None,
    sales_close: datetime | None,
) -> bool:
    """A ticket type is available when active and ``now`` is in its sales window.

    The window is ``sales_open <= now < sales_close``. A missing bound is open.
    """
    if not is_active:
        return False
    if sales_open is not None and now < sales_open:
        return False
    return not (sales_close is not None and now >= sales_close)
