"""Guest (no-account) registration, public ticket by link, public event search, and the
organization dashboard numbers (spec 09-core-flow-live).

Every database call goes through an ``app.*`` SECURITY DEFINER function with bound
parameters. Ticket tokens are generated and hashed here (``app.events.tokens``); only the
SHA-256 hex digest reaches the database. The plain token is returned once, in the
registration response, and is never logged. Email addresses are never logged and never
returned by any response in this module.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any, Final, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text

from app.audit.service import _current_request_id
from app.core.errors import AppError
from app.events import schemas
from app.events.cursor import decode_cursor, encode_cursor
from app.events.errors import translate_event_db_errors
from app.events.states import derive_states
from app.events.tokens import generate_token, hash_token, is_well_formed

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession

PUBLIC_SEARCH_DEFAULT_LIMIT: Final = 20
PUBLIC_SEARCH_MAX_LIMIT: Final = 50
MAX_QUERY_LENGTH: Final = 100

DUPLICATE_MESSAGE: Final = (
    "This email cannot be registered for this event again. "
    "Open the ticket link you saved, or check My tickets on the device you used."
)
PAYMENT_ARRANGED_MESSAGE: Final = (
    "This is a paid event. Payment is arranged with the organizer, so no ticket was created."
)

# ---------------------------------------------------------------- request models


def _reject_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    local, sep, domain = value.partition("@")
    if (
        not sep
        or not local
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or "@" in domain
        or any(ch.isspace() for ch in value)
    ):
        raise ValueError("must be a valid email address")
    return value


AttendeeName = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(_reject_nul),
]
AttendeeEmail = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=254),
    AfterValidator(_reject_nul),
    AfterValidator(_normalize_email),
]
TicketToken = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=64)]


class GuestRegistrationCreate(BaseModel):
    """Name and email only. Price, status, capacity, and ticket type are never accepted."""

    model_config = ConfigDict(extra="forbid")

    name: AttendeeName
    email: AttendeeEmail


class GuestCancel(BaseModel):
    """The ticket token proves ownership of the registration."""

    model_config = ConfigDict(extra="forbid")

    token: TicketToken


class TicketLookup(BaseModel):
    """Ticket by link. The token is sent in the body, never in the URL."""

    model_config = ConfigDict(extra="forbid")

    token: TicketToken


# ---------------------------------------------------------------- response models


class GuestRegistrationCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_id: UUID
    status: Literal["confirmed"]
    ticket_token: str


class PublicTicketModel(BaseModel):
    """Ticket by link. No email, no organization ID, no hash."""

    model_config = ConfigDict(extra="forbid")

    registration_id: UUID
    ticket_token: str
    status: Literal["confirmed"]
    event_title: str
    starts_at: datetime
    ends_at: datetime
    format: schemas.EventFormat
    location: str | None
    organization_name: str
    holder_name: str


class PublicSearchEventModel(BaseModel):
    """One Explore events result. Fixed public field set (no online_url, no IDs of the
    organization)."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    description: str
    format: schemas.EventFormat
    location: str | None
    starts_at: datetime
    ends_at: datetime
    cost_designation: schemas.CostDesignation
    registration_state: str | None
    timing_state: str | None
    organization_slug: str
    organization_name: str
    category_code: str
    category_label: str
    ticket_types: list[schemas.PublicTicketTypeModel]


class DashboardModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upcoming_events: int = Field(ge=0)
    registrations_this_week: int = Field(ge=0)
    check_in_rate: float = Field(ge=0, le=1)
    checked_in_count: int = Field(ge=0)
    confirmed_count: int = Field(ge=0)


# ---------------------------------------------------------------- statements

_REGISTER_GUEST = text(
    "SELECT registration_id, status, ticket_version "
    "FROM app.register_guest(:slug, :event, :name, :email, :token_hash, :request_id)"
)
_CANCEL_GUEST = text(
    "SELECT app.cancel_guest_registration(:registration, :token_hash, :request_id)"
)
_GET_TICKET = text(
    "SELECT registration_id, event_title, starts_at, ends_at, format, location, "
    "organization_name, holder_name, status FROM app.public_get_ticket(:token_hash)"
)
_SEARCH = text(
    "SELECT event_id, title, description, format, location, starts_at, ends_at, "
    "cost_designation, registration_opens_at, registration_closes_at, organization_slug, "
    "organization_name, category_code, category_label, ticket_types "
    "FROM app.public_search_events(:q, :category, :limit, CAST(:cursor_ts AS timestamptz), "
    "CAST(:cursor_id AS uuid))"
)
_DASHBOARD = text(
    "SELECT upcoming_events, registrations_this_week, confirmed_count, checked_in_count "
    "FROM app.organization_dashboard(:org)"
)


def _not_found() -> AppError:
    return AppError(404, "not_found", "Resource not found.")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _ticket_types(raw: Any) -> list[schemas.PublicTicketTypeModel]:
    items = raw if isinstance(raw, list) else []
    return [
        schemas.PublicTicketTypeModel(
            name=str(t["name"]),
            price_minor=int(t["price_minor"]),
            currency=str(t["currency"]),
            is_available=bool(t["is_available"]),
        )
        for t in items
    ]


# ---------------------------------------------------------------- services


class GuestRegistrationService:
    async def register(
        self,
        session: AsyncSession,
        slug: str,
        event_id: UUID,
        body: GuestRegistrationCreate,
    ) -> GuestRegistrationCreated:
        token = generate_token()
        params = {
            "slug": slug,
            "event": event_id,
            "name": body.name,
            "email": body.email,
            "token_hash": hash_token(token),
            "request_id": _current_request_id(),
        }
        try:
            with translate_event_db_errors():
                row = (await session.execute(_REGISTER_GUEST, params)).mappings().one()
        except AppError as exc:
            if exc.code == "payment_arranged_with_organizer":
                raise AppError(422, exc.code, PAYMENT_ARRANGED_MESSAGE) from None
            if exc.code == "already_registered":
                # Same body for a pre-existing and a concurrent duplicate. It never says
                # whether the email belongs to an account or to other events.
                raise AppError(409, exc.code, DUPLICATE_MESSAGE) from None
            raise
        return GuestRegistrationCreated(
            registration_id=row["registration_id"], status="confirmed", ticket_token=token
        )

    async def cancel(self, session: AsyncSession, registration_id: UUID, body: GuestCancel) -> None:
        token = body.token.strip()
        if not is_well_formed(token):
            raise _not_found()
        with translate_event_db_errors():
            await session.execute(
                _CANCEL_GUEST,
                {
                    "registration": registration_id,
                    "token_hash": hash_token(token),
                    "request_id": _current_request_id(),
                },
            )


class PublicTicketService:
    async def get(self, session: AsyncSession, token: str) -> PublicTicketModel:
        # A malformed token is rejected without a database call, with the same 404.
        if not is_well_formed(token):
            raise _not_found()
        with translate_event_db_errors():
            row = (
                (await session.execute(_GET_TICKET, {"token_hash": hash_token(token)}))
                .mappings()
                .first()
            )
        if row is None:
            raise _not_found()
        fmt = row["format"]
        return PublicTicketModel(
            registration_id=row["registration_id"],
            ticket_token=token,
            status="confirmed",
            event_title=row["event_title"],
            starts_at=row["starts_at"],
            ends_at=row["ends_at"],
            format=fmt,
            location=row["location"] if fmt in ("physical", "hybrid") else None,
            organization_name=row["organization_name"],
            holder_name=row["holder_name"],
        )


class PublicSearchService:
    def __init__(self, *, clock: Callable[[], datetime] | None = None) -> None:
        self._clock: Callable[[], datetime] = clock or _utc_now

    async def search(
        self,
        session: AsyncSession,
        *,
        q: str | None,
        category: str | None,
        limit: int,
        cursor: str | None,
    ) -> schemas.Page[PublicSearchEventModel]:
        decoded = decode_cursor(cursor) if cursor else None
        limit = max(1, min(limit, PUBLIC_SEARCH_MAX_LIMIT))
        with translate_event_db_errors():
            result = await session.execute(
                _SEARCH,
                {
                    "q": q,
                    "category": category,
                    "limit": limit + 1,
                    "cursor_ts": decoded[0] if decoded else None,
                    "cursor_id": decoded[1] if decoded else None,
                },
            )
        rows = [dict(m) for m in result.mappings()]
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1]["starts_at"], rows[-1]["event_id"])
            if has_more and rows
            else None
        )
        now = self._clock()
        return schemas.page([self._model(r, now) for r in rows], next_cursor=next_cursor)

    @staticmethod
    def _model(row: dict[str, Any], now: datetime) -> PublicSearchEventModel:
        fmt = row["format"]
        derived = derive_states(
            "published",
            now,
            row["registration_opens_at"],
            row["registration_closes_at"],
            row["starts_at"],
            row["ends_at"],
        )
        return PublicSearchEventModel(
            id=row["event_id"],
            title=row["title"],
            description=row["description"],
            format=fmt,
            location=row["location"] if fmt in ("physical", "hybrid") else None,
            starts_at=row["starts_at"],
            ends_at=row["ends_at"],
            cost_designation=row["cost_designation"],
            registration_state=derived.registration,
            timing_state=derived.timing,
            organization_slug=row["organization_slug"],
            organization_name=row["organization_name"],
            category_code=row["category_code"],
            category_label=row["category_label"],
            ticket_types=_ticket_types(row["ticket_types"]),
        )


class DashboardService:
    async def get(self, session: AsyncSession, organization_id: UUID) -> DashboardModel:
        with translate_event_db_errors():
            row = (await session.execute(_DASHBOARD, {"org": organization_id})).mappings().one()
        confirmed = int(row["confirmed_count"])
        checked_in = int(row["checked_in_count"])
        return DashboardModel(
            upcoming_events=int(row["upcoming_events"]),
            registrations_this_week=int(row["registrations_this_week"]),
            check_in_rate=round(checked_in / confirmed, 4) if confirmed else 0.0,
            checked_in_count=checked_in,
            confirmed_count=confirmed,
        )
