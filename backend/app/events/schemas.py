"""Request and response schemas and mappers for events, registrations, and attendance.

Request models use ``extra="forbid"`` and strict strings, so a client cannot send
``organization_id``, ``created_by``, ``status``, ``price_minor_snapshot``,
``payment_status``, ``user_id``, or any other field. Timestamps must carry an
offset (``AwareDatetime``) and are normalized to UTC. UUID fields stay lax because
the body arrives as parsed JSON, where UUIDs are strings.

Response models are built only through the mapper functions below, which copy an
explicit allow-list of fields from a row (mapping or attribute access). A new
database column never reaches a response by accident. ``PublicEventModel`` is a
separate class from ``EventModel`` so a field added to one cannot leak through the
other.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.events.states import StoredState, derive_states, ticket_available

__all__ = [
    "AttendanceParticipant",
    "AttendanceSummary",
    "CancelReason",
    "CheckInResult",
    "CheckInReversal",
    "CheckInScan",
    "CostDesignation",
    "EventCreate",
    "EventFormat",
    "EventModel",
    "EventUpdate",
    "EventVisibility",
    "ManualCheckIn",
    "MyRegistrationModel",
    "Page",
    "ParticipantModel",
    "PublicEventModel",
    "PublicTicketTypeModel",
    "RegistrationCounts",
    "RegistrationCreate",
    "RegistrationCreated",
    "RegistrationModel",
    "TicketIssued",
    "TicketTypeCreate",
    "TicketTypeModel",
    "TicketTypeUpdate",
    "attendance_participant",
    "attendance_summary",
    "check_in_result",
    "event_model",
    "my_registration_model",
    "page",
    "participant_model",
    "public_event_model",
    "registration_created",
    "registration_model",
    "ticket_type_model",
]

MAX_PAGE_LIMIT = 50
MAX_ONLINE_URL_LENGTH = 2048
MAX_LOCATION_LENGTH = 200
MAX_PRICE_MINOR = 10_000_000_00
MAX_CAPACITY = 100_000

EventFormat = Literal["physical", "online", "hybrid"]
EventVisibility = Literal["public", "members_only"]
CostDesignation = Literal["free", "paid"]
RegistrationStatus = Literal["pending_payment", "confirmed", "cancelled", "rejected"]
CheckInMethod = Literal["qr", "manual"]

# ---------------------------------------------------------------- request types


def _reject_nul(value: str) -> str:
    """PostgreSQL text cannot hold U+0000. Reject it as a 422 instead of failing with a 500."""
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _https_url(value: str) -> str:
    if not value.startswith("https://") or len(value) <= len("https://"):
        raise ValueError("must be an https URL")
    if any(ch.isspace() or ord(ch) < 0x20 for ch in value):
        raise ValueError("must not contain whitespace or control characters")
    return value


Title = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=120),
    AfterValidator(_reject_nul),
]
Description = Annotated[
    str,
    StringConstraints(strict=True, max_length=5000),
    AfterValidator(_reject_nul),
]
Reason = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=500),
    AfterValidator(_reject_nul),
]
Location = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=MAX_LOCATION_LENGTH
    ),
    AfterValidator(_reject_nul),
]
HttpsUrl = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, max_length=MAX_ONLINE_URL_LENGTH),
    AfterValidator(_https_url),
]
UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
TicketName = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=2, max_length=60),
    AfterValidator(_reject_nul),
]
PriceMinor = Annotated[int, Field(strict=True, ge=0, le=MAX_PRICE_MINOR)]
Capacity = Annotated[int, Field(strict=True, ge=1, le=MAX_CAPACITY)]


def _check_window(
    starts_at: datetime | None,
    ends_at: datetime | None,
    opens: datetime | None,
    closes: datetime | None,
) -> None:
    """Order checks that can be made from the values present in the body."""
    if starts_at is not None and ends_at is not None and ends_at <= starts_at:
        raise ValueError("ends_at must be after starts_at")
    if opens is not None and closes is not None and closes <= opens:
        raise ValueError("registration_closes_at must be after registration_opens_at")
    if closes is not None and ends_at is not None and closes > ends_at:
        raise ValueError("registration_closes_at must not be after ends_at")


# ---------------------------------------------------------------- request models


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description = ""
    format: EventFormat
    visibility: EventVisibility = "public"
    cost_designation: CostDesignation
    starts_at: UtcDatetime
    ends_at: UtcDatetime
    registration_opens_at: UtcDatetime | None = None
    registration_closes_at: UtcDatetime | None = None
    location: Location | None = None
    online_url: HttpsUrl | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        _check_window(
            self.starts_at,
            self.ends_at,
            self.registration_opens_at,
            self.registration_closes_at,
        )
        return self


class EventUpdate(BaseModel):
    """Every field is optional. At least one must be present."""

    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Description | None = None
    format: EventFormat | None = None
    visibility: EventVisibility | None = None
    cost_designation: CostDesignation | None = None
    starts_at: UtcDatetime | None = None
    ends_at: UtcDatetime | None = None
    registration_opens_at: UtcDatetime | None = None
    registration_closes_at: UtcDatetime | None = None
    location: Location | None = None
    online_url: HttpsUrl | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        # Fields that cannot be null in the database must not be explicitly null.
        for name in (
            "title",
            "description",
            "format",
            "visibility",
            "cost_designation",
            "starts_at",
            "ends_at",
            "registration_opens_at",
            "registration_closes_at",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        _check_window(
            self.starts_at,
            self.ends_at,
            self.registration_opens_at,
            self.registration_closes_at,
        )
        return self


class TicketTypeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TicketName
    price_minor: PriceMinor
    capacity: Capacity
    sales_open_at: UtcDatetime | None = None
    sales_close_at: UtcDatetime | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if (
            self.sales_open_at is not None
            and self.sales_close_at is not None
            and self.sales_close_at <= self.sales_open_at
        ):
            raise ValueError("sales_close_at must be after sales_open_at")
        return self


class TicketTypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TicketName | None = None
    price_minor: PriceMinor | None = None
    capacity: Capacity | None = None
    sales_open_at: UtcDatetime | None = None
    sales_close_at: UtcDatetime | None = None
    is_active: Annotated[bool, Field(strict=True)] | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for name in (
            "name",
            "price_minor",
            "capacity",
            "sales_open_at",
            "sales_close_at",
            "is_active",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        if (
            self.sales_open_at is not None
            and self.sales_close_at is not None
            and self.sales_close_at <= self.sales_open_at
        ):
            raise ValueError("sales_close_at must be after sales_open_at")
        return self


class RegistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_type_id: UUID


class CancelReason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


class CheckInScan(BaseModel):
    """Any string up to 512 characters. Format is checked by the service (D-13)."""

    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=512)]


class ManualCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_id: UUID


class CheckInReversal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


# ---------------------------------------------------------------- response models


class TicketTypeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    price_minor: int
    currency: str
    capacity: int | None
    sales_open_at: datetime
    sales_close_at: datetime
    is_active: bool
    is_available: bool


class RegistrationCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending_payment: int = Field(ge=0)
    confirmed: int = Field(ge=0)


class EventModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    description: str
    format: EventFormat
    visibility: EventVisibility
    cost_designation: CostDesignation
    starts_at: datetime
    ends_at: datetime
    registration_opens_at: datetime
    registration_closes_at: datetime
    location: str | None
    online_url: str | None
    status: StoredState
    registration_state: str | None
    timing_state: str | None
    published_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    ticket_types: list[TicketTypeModel]
    my_registration_id: UUID | None
    registration_counts: RegistrationCounts | None


class RegistrationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    event_id: UUID
    ticket_type_id: UUID
    ticket_type_name: str | None
    status: RegistrationStatus
    price_minor_snapshot: int
    currency: str
    created_at: datetime
    cancelled_at: datetime | None


class RegistrationCreated(RegistrationModel):
    """Creation response. ``ticket_token`` is present once, for a confirmed registration only."""

    ticket_token: str | None = None
    ticket_version: int | None = None


class TicketIssued(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_token: str
    ticket_version: int


class ParticipantModel(BaseModel):
    """Never carries an email, hash, version, or token."""

    model_config = ConfigDict(extra="forbid")

    registration_id: UUID
    display_name: str
    ticket_type_name: str
    status: RegistrationStatus
    registered_at: datetime


class AttendanceParticipant(ParticipantModel):
    checked_in_at: datetime | None
    check_in_id: UUID | None
    check_in_method: CheckInMethod | None


class CheckInResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attendee_display_name: str
    ticket_type_name: str
    checked_in_at: datetime


class MyRegistrationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    event_id: UUID
    event_title: str
    starts_at: datetime
    organization_id: UUID
    organization_name: str
    status: RegistrationStatus
    registration_state: str | None
    timing_state: str | None


class PublicTicketTypeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    price_minor: int
    currency: str
    is_available: bool


class PublicEventModel(BaseModel):
    """Fixed public field set. No online_url, cancel reason, counts, or organization IDs."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    description: str
    format: EventFormat
    location: str | None
    starts_at: datetime
    ends_at: datetime
    cost_designation: CostDesignation
    registration_state: str | None
    timing_state: str | None
    ticket_types: list[PublicTicketTypeModel]


class Page[T](BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[T]
    next_cursor: str | None = None


class AttendanceSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed_count: int = Field(ge=0)
    checked_in_count: int = Field(ge=0)
    not_checked_in_count: int = Field(ge=0)
    items: list[AttendanceParticipant]
    next_cursor: str | None = None


# ---------------------------------------------------------------- mappers


def _get(row: Any, key: str) -> Any:
    return row[key] if hasattr(row, "keys") else getattr(row, key)


def _get_opt(row: Any, key: str, default: Any = None) -> Any:
    if hasattr(row, "keys"):
        return row[key] if key in row.keys() else default  # noqa: SIM118 - Row.keys() is a method
    return getattr(row, key, default)


def ticket_type_model(
    row: Any,
    *,
    now: datetime,
    include_capacity: bool = False,
    is_full: bool = False,
) -> TicketTypeModel:
    """Map a ticket type row. ``capacity`` is shown only to ``events.manage`` callers."""
    sales_open_at = _get(row, "sales_open_at")
    sales_close_at = _get(row, "sales_close_at")
    is_active = bool(_get(row, "is_active"))
    return TicketTypeModel(
        id=_get(row, "id"),
        name=_get(row, "name"),
        price_minor=int(_get(row, "price_minor")),
        currency=_get(row, "currency"),
        capacity=int(_get(row, "capacity")) if include_capacity else None,
        sales_open_at=sales_open_at,
        sales_close_at=sales_close_at,
        is_active=is_active,
        is_available=ticket_available(is_active, now, sales_open_at, sales_close_at)
        and not is_full,
    )


def event_model(
    row: Any,
    *,
    now: datetime,
    ticket_types: Sequence[TicketTypeModel] = (),
    can_manage: bool = False,
    show_online_url: bool = False,
    my_registration_id: UUID | None = None,
    registration_counts: RegistrationCounts | None = None,
) -> EventModel:
    """Map an event row.

    ``online_url`` is returned only when ``show_online_url`` is true (managers and
    registration holders). ``cancel_reason`` only when ``can_manage`` is true.
    ``registration_counts`` is passed only for ``registrations.view`` or ``events.manage``.
    """
    status = _get(row, "status")
    starts_at = _get(row, "starts_at")
    ends_at = _get(row, "ends_at")
    opens = _get(row, "registration_opens_at")
    closes = _get(row, "registration_closes_at")
    derived = derive_states(status, now, opens, closes, starts_at, ends_at)
    return EventModel(
        id=_get(row, "id"),
        title=_get(row, "title"),
        description=_get(row, "description"),
        format=_get(row, "format"),
        visibility=_get(row, "visibility"),
        cost_designation=_get(row, "cost_designation"),
        starts_at=starts_at,
        ends_at=ends_at,
        registration_opens_at=opens,
        registration_closes_at=closes,
        location=_get(row, "location"),
        online_url=_get(row, "online_url") if (show_online_url or can_manage) else None,
        status=status,
        registration_state=derived.registration,
        timing_state=derived.timing,
        published_at=_get_opt(row, "published_at"),
        cancelled_at=_get_opt(row, "cancelled_at"),
        cancel_reason=_get_opt(row, "cancel_reason") if can_manage else None,
        ticket_types=list(ticket_types),
        my_registration_id=my_registration_id,
        registration_counts=registration_counts,
    )


def registration_model(row: Any) -> RegistrationModel:
    return RegistrationModel(
        id=_get(row, "id"),
        event_id=_get(row, "event_id"),
        ticket_type_id=_get(row, "ticket_type_id"),
        ticket_type_name=_get_opt(row, "ticket_type_name"),
        status=_get(row, "status"),
        price_minor_snapshot=int(_get(row, "price_minor_snapshot")),
        currency=_get(row, "currency"),
        created_at=_get(row, "created_at"),
        cancelled_at=_get_opt(row, "cancelled_at"),
    )


def registration_created(
    row: Any, *, ticket_token: str | None = None, ticket_version: int | None = None
) -> RegistrationCreated:
    """Creation response. The token is passed only for a confirmed registration (D-8)."""
    base = registration_model(row)
    if base.status != "confirmed":
        ticket_token = None
        ticket_version = None
    return RegistrationCreated(
        **base.model_dump(), ticket_token=ticket_token, ticket_version=ticket_version
    )


def participant_model(row: Any) -> ParticipantModel:
    return ParticipantModel(
        registration_id=_get(row, "registration_id"),
        display_name=_get(row, "display_name"),
        ticket_type_name=_get(row, "ticket_type_name"),
        status=_get(row, "status"),
        registered_at=_get(row, "registered_at"),
    )


def attendance_participant(row: Any) -> AttendanceParticipant:
    base = participant_model(row)
    return AttendanceParticipant(
        **base.model_dump(),
        checked_in_at=_get_opt(row, "checked_in_at"),
        check_in_id=_get_opt(row, "check_in_id"),
        check_in_method=_get_opt(row, "check_in_method"),
    )


def attendance_summary(
    *,
    confirmed_count: int,
    checked_in_count: int,
    items: Sequence[AttendanceParticipant],
    next_cursor: str | None,
) -> AttendanceSummary:
    return AttendanceSummary(
        confirmed_count=confirmed_count,
        checked_in_count=checked_in_count,
        not_checked_in_count=max(confirmed_count - checked_in_count, 0),
        items=list(items),
        next_cursor=next_cursor,
    )


def check_in_result(row: Any) -> CheckInResult:
    return CheckInResult(
        attendee_display_name=_get(row, "attendee_display_name"),
        ticket_type_name=_get(row, "ticket_type_name"),
        checked_in_at=_get(row, "checked_in_at"),
    )


def my_registration_model(row: Any, *, now: datetime) -> MyRegistrationModel:
    derived = derive_states(
        _get(row, "event_status"),
        now,
        _get(row, "registration_opens_at"),
        _get(row, "registration_closes_at"),
        _get(row, "starts_at"),
        _get(row, "ends_at"),
    )
    return MyRegistrationModel(
        id=_get(row, "id"),
        event_id=_get(row, "event_id"),
        event_title=_get(row, "event_title"),
        starts_at=_get(row, "starts_at"),
        organization_id=_get(row, "organization_id"),
        organization_name=_get(row, "organization_name"),
        status=_get(row, "status"),
        registration_state=derived.registration,
        timing_state=derived.timing,
    )


def public_event_model(
    row: Any,
    *,
    now: datetime,
    ticket_types: Sequence[PublicTicketTypeModel] = (),
) -> PublicEventModel:
    """Map a public event. Location is shown for physical and hybrid events only."""
    fmt = _get(row, "format")
    derived = derive_states(
        _get(row, "status"),
        now,
        _get(row, "registration_opens_at"),
        _get(row, "registration_closes_at"),
        _get(row, "starts_at"),
        _get(row, "ends_at"),
    )
    return PublicEventModel(
        id=_get(row, "id"),
        title=_get(row, "title"),
        description=_get(row, "description"),
        format=fmt,
        location=_get(row, "location") if fmt in ("physical", "hybrid") else None,
        starts_at=_get(row, "starts_at"),
        ends_at=_get(row, "ends_at"),
        cost_designation=_get(row, "cost_designation"),
        registration_state=derived.registration,
        timing_state=derived.timing,
        ticket_types=list(ticket_types),
    )


def page[T](items: Sequence[T], *, next_cursor: str | None = None) -> Page[T]:
    return Page[T](items=list(items), next_cursor=next_cursor)
