"""Unit tests for spec 09 code that needs no database: schemas, rate-limit keys, limiter."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.events.guest import GuestCancel, GuestRegistrationCreate, TicketLookup
from app.ratelimit.public import enforce_public_limit, rate_key
from tests.support_me import MemoryPublicCounterStore

# ---- schemas ----------------------------------------------------------------------------


def test_email_is_trimmed_and_lowercased() -> None:
    body = GuestRegistrationCreate.model_validate({"name": "  Amina ", "email": " A@B.Example "})
    assert body.name == "Amina"
    assert body.email == "a@b.example"


@pytest.mark.parametrize(
    "data",
    [
        {"name": "A", "email": "a@b.example", "price_minor": 0},
        {"name": "A", "email": "a@b.example", "status": "confirmed"},
        {"name": "A", "email": "a@b.example", "capacity": 5},
        {"name": "A", "email": "a@b.example", "ticket_type_id": "x"},
        {"name": "A", "email": "nope"},
        {"name": "A", "email": "a@b"},
        {"name": "A", "email": "a b@c.example"},
        {"name": "", "email": "a@b.example"},
        {"name": "x\x00y", "email": "a@b.example"},
        {"name": 5, "email": "a@b.example"},
    ],
)
def test_invalid_or_extra_fields_fail(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        GuestRegistrationCreate.model_validate(data)


@pytest.mark.parametrize("model", [GuestCancel, TicketLookup])
def test_token_bodies_forbid_extra_fields(model: type[Any]) -> None:
    with pytest.raises(ValidationError):
        model.model_validate({"token": "t", "registration_id": "x"})


# ---- rate-limit keys --------------------------------------------------------------------


def test_rate_key_is_a_hash_and_normalized() -> None:
    key = rate_key("email", " Some@One.Example ")
    assert re.fullmatch(r"email:[0-9a-f]{64}", key)
    assert "some" not in key
    assert key == rate_key("email", "some@one.example")
    assert rate_key("ip", "203.0.113.5") != rate_key("ip", "203.0.113.6")


class _Req:
    """The two attributes ``enforce_public_limit`` reads."""

    def __init__(self, store: Any) -> None:
        self.app = type("A", (), {"state": type("S", (), {"public_counter_store": store})()})()


async def test_limit_allows_then_rejects_with_retry_after() -> None:
    store = MemoryPublicCounterStore()
    req: Any = _Req(store)
    for _ in range(3):
        await enforce_public_limit(req, "r", "ip", "198.51.100.1", 3)
    with pytest.raises(AppError) as exc:
        await enforce_public_limit(req, "r", "ip", "198.51.100.1", 3)
    assert exc.value.status == 429
    assert exc.value.headers is not None
    assert 1 <= int(exc.value.headers["Retry-After"]) <= 60
    # Another key and another route have their own windows.
    await enforce_public_limit(req, "r", "ip", "198.51.100.2", 3)
    await enforce_public_limit(req, "other", "ip", "198.51.100.1", 3)
    assert all(re.fullmatch(r"ip:[0-9a-f]{64}", k[0]) for k in store.counts)


async def test_store_failure_is_503_and_never_allows() -> None:
    class Broken:
        async def hit(self, key: str, route: str) -> tuple[int, datetime, datetime]:
            raise RuntimeError("down")

    with pytest.raises(AppError) as exc:
        await enforce_public_limit(_Req(Broken()), "r", "ip", "x", 3)  # type: ignore[arg-type]
    assert exc.value.status == 503
    assert datetime.now(UTC)  # keeps the import used for the protocol signature
