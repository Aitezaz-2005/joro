"""Unit tests for the events cursor codec, rule oracles, and database error mapping."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError, register_error_handlers
from app.events.cursor import MAX_CURSOR_LENGTH, InvalidCursorError, decode_cursor, encode_cursor
from app.events.errors import _DB_CODES, map_event_db_error, translate_event_db_errors
from app.events.rules import (
    AttendanceRow,
    EventTimes,
    decide_registration,
    summarize_attendance,
    validate_time_change,
)
from app.rbac.catalog import ENFORCED_CODES

NOW = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


# --------------------------------------------------------------------------- cursor


def _b64(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def test_cursor_round_trip_utc() -> None:
    row_id = uuid4()
    assert decode_cursor(encode_cursor(NOW, row_id)) == (NOW, row_id)


def test_cursor_round_trip_normalizes_offset_to_utc() -> None:
    local = datetime(2030, 1, 1, 17, 0, tzinfo=timezone(timedelta(hours=5)))
    row_id = uuid4()
    key, decoded_id = decode_cursor(encode_cursor(local, row_id))
    assert key == local
    assert key.utcoffset() == timedelta(0)
    assert decoded_id == row_id


def test_cursor_is_url_safe_and_unpadded() -> None:
    cursor = encode_cursor(NOW, uuid4())
    assert "=" not in cursor
    assert all(c.isalnum() or c in "-_" for c in cursor)


def test_encode_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        encode_cursor(datetime(2030, 1, 1), uuid4())


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "!!!not-base64!!!",
        "é",
        "A" * (MAX_CURSOR_LENGTH + 1),
        _b64("not json"),
        _b64('{"a": 1}'),
        _b64("[]"),
        _b64('["2030-01-01T00:00:00+00:00"]'),
        _b64('["2030-01-01T00:00:00+00:00", "x", "y"]'),
        _b64('[1, "00000000-0000-0000-0000-000000000000"]'),
        _b64('["2030-01-01T00:00:00+00:00", 5]'),
        _b64('["yesterday", "00000000-0000-0000-0000-000000000000"]'),
        _b64('["2030-01-01T00:00:00", "00000000-0000-0000-0000-000000000000"]'),
        _b64('["2030-01-01T00:00:00+00:00", "not-a-uuid"]'),
    ],
)
def test_decode_rejects_malformed_cursor(cursor: str) -> None:
    with pytest.raises(InvalidCursorError) as info:
        decode_cursor(cursor)
    assert info.value.status == 422
    assert info.value.code == "invalid_cursor"


# ---------------------------------------------------------------- decide_registration

_OK: dict[str, Any] = {
    "is_member": True,
    "can_manage": False,
    "event_status": "published",
    "now": NOW,
    "opens": NOW - HOUR,
    "closes": NOW + HOUR,
    "ticket_active": True,
    "sales_open": NOW - HOUR,
    "sales_close": NOW + HOUR,
    "has_active_registration": False,
    "active_count": 0,
    "capacity": 10,
}


def _decide(**overrides: Any) -> str:
    return decide_registration(**{**_OK, **overrides})


def test_decide_registration_ok() -> None:
    assert _decide() == "ok"


def test_decide_registration_null_capacity_is_unlimited() -> None:
    assert _decide(capacity=None, active_count=10_000) == "ok"


def test_decide_registration_window_boundaries() -> None:
    assert _decide(opens=NOW) == "ok"  # opens is inclusive
    assert _decide(closes=NOW) == "registration_closed"  # closes is exclusive
    assert _decide(sales_close=NOW) == "ticket_type_unavailable"
    assert _decide(capacity=5, active_count=4) == "ok"
    assert _decide(capacity=5, active_count=5) == "event_full"


def test_decide_registration_non_member_and_draft_hidden() -> None:
    assert _decide(is_member=False, event_status="cancelled") == "not_found"
    assert _decide(event_status="draft") == "not_found"
    # A manager sees the draft but it is not open.
    assert _decide(event_status="draft", can_manage=True) == "event_not_open"


@pytest.mark.parametrize("status", ["completed", "archived"])
def test_decide_registration_not_open_statuses(status: str) -> None:
    assert _decide(event_status=status) == "event_not_open"


def test_decide_registration_order_of_checks() -> None:
    """Each later failure is masked by every earlier one, in the design order."""
    failing: dict[str, Any] = {
        "is_member": False,
        "event_status": "cancelled",
        "closes": NOW,
        "ticket_active": False,
        "has_active_registration": True,
        "active_count": 10,
    }
    # not a member -> event_cancelled -> registration_closed -> ticket_type_unavailable
    # -> already_registered -> event_full
    assert _decide(**failing) == "not_found"
    failing["is_member"] = True
    assert _decide(**failing) == "event_cancelled"
    failing["event_status"] = "published"
    assert _decide(**failing) == "registration_closed"
    failing["closes"] = NOW + HOUR
    assert _decide(**failing) == "ticket_type_unavailable"
    failing["ticket_active"] = True
    assert _decide(**failing) == "already_registered"
    failing["has_active_registration"] = False
    assert _decide(**failing) == "event_full"
    failing["active_count"] = 0
    assert _decide(**failing) == "ok"


# ------------------------------------------------------------------ validate_time_change

_OLD = EventTimes(
    starts_at=NOW + 10 * HOUR,
    ends_at=NOW + 12 * HOUR,
    registration_closes_at=NOW + 5 * HOUR,
)


def _times(**delta: timedelta) -> EventTimes:
    return EventTimes(
        starts_at=_OLD.starts_at + delta.get("starts", timedelta(0)),
        ends_at=_OLD.ends_at + delta.get("ends", timedelta(0)),
        registration_closes_at=_OLD.registration_closes_at + delta.get("closes", timedelta(0)),
    )


def test_time_change_without_registration_allows_anything() -> None:
    assert validate_time_change(_OLD, _times(starts=HOUR, ends=-HOUR, closes=-HOUR), False)


def test_time_change_with_registration_unchanged_is_allowed() -> None:
    assert validate_time_change(_OLD, _OLD, True)


def test_time_change_with_registration_allowed_directions() -> None:
    assert validate_time_change(_OLD, _times(starts=-HOUR, ends=HOUR, closes=HOUR), True)


@pytest.mark.parametrize(
    "delta",
    [
        {"starts": HOUR},
        {"ends": -HOUR},
        {"closes": -HOUR},
    ],
)
def test_time_change_with_registration_forbidden_directions(delta: dict[str, timedelta]) -> None:
    assert not validate_time_change(_OLD, _times(**delta), True)


# ------------------------------------------------------------------ summarize_attendance


def test_summarize_attendance_empty() -> None:
    counts = summarize_attendance([])
    assert (counts.confirmed_count, counts.checked_in_count, counts.not_checked_in_count) == (
        0,
        0,
        0,
    )


def test_summarize_attendance_counts_only_confirmed() -> None:
    rows = [
        AttendanceRow("confirmed", True),
        AttendanceRow("confirmed", False),
        AttendanceRow("confirmed", False),
        AttendanceRow("pending_payment", False),
        AttendanceRow("cancelled", True),  # stale check-in on a non-confirmed row is ignored
        AttendanceRow("rejected", False),
    ]
    counts = summarize_attendance(rows)
    assert counts.confirmed_count == 3
    assert counts.checked_in_count == 1
    assert counts.not_checked_in_count == 2


# ------------------------------------------------------------------------- error mapping

# Design "Error Handling" table: database code -> HTTP status.
_EXPECTED_STATUS: dict[str, int] = {
    "not_found": 404,
    "forbidden": 403,
    "organization_not_operational": 403,
    "event_locked": 409,
    "event_field_locked": 409,
    "cost_designation_conflict": 409,
    "event_incomplete": 409,
    "no_ticket_type": 409,
    "invalid_event_transition": 409,
    "event_not_ended": 409,
    "ticket_price_invalid": 409,
    "ticket_type_locked": 409,
    "ticket_type_name_taken": 409,
    "event_cancelled": 409,
    "event_not_open": 409,
    "registration_closed": 409,
    "ticket_type_unavailable": 409,
    "already_registered": 409,
    "payment_arranged_with_organizer": 422,  # spec 09, guest registration of a paid event
    "event_full": 409,
    "invalid_registration_transition": 409,
    "registration_checked_in": 409,
    "registration_not_confirmed": 409,
    "ticket_not_found": 404,
    "ticket_already_used": 409,
    "event_not_open_for_check_in": 409,
    "checkin_already_reversed": 409,
    "invalid_input": 422,
}


class _FakeDriverError(Exception):
    def __init__(self, message: str, sqlstate: str | None = "P0001") -> None:
        super().__init__(message)
        self.message = message
        self.sqlstate = sqlstate


def _db_error(message: str, sqlstate: str | None = "P0001") -> DBAPIError:
    return DBAPIError("select app.fn()", {}, _FakeDriverError(message, sqlstate))


def test_table_covers_exactly_the_documented_codes() -> None:
    assert set(_DB_CODES) == set(_EXPECTED_STATUS)


@pytest.mark.parametrize(("code", "status"), sorted(_EXPECTED_STATUS.items()))
def test_every_database_code_maps_to_its_status(code: str, status: int) -> None:
    mapped = map_event_db_error(_db_error(code))
    assert isinstance(mapped, AppError)
    assert (mapped.status, mapped.code) == (status, code)
    assert mapped.message  # fixed, non-empty message


def test_invalid_input_maps_to_422() -> None:
    mapped = map_event_db_error(_db_error("invalid_input"))
    assert mapped is not None
    assert (mapped.status, mapped.code) == (422, "invalid_input")


def test_wrapped_driver_message_is_mapped() -> None:
    mapped = map_event_db_error(_db_error("<class 'asyncpg.RaiseError'>: event_full"))
    assert mapped is not None
    assert (mapped.status, mapped.code) == (409, "event_full")


def test_not_found_bodies_carry_no_identifier() -> None:
    for code in ("not_found", "ticket_not_found"):
        mapped = map_event_db_error(_db_error(code))
        assert mapped is not None
        assert mapped.details is None
        assert not any(ch.isdigit() for ch in mapped.message)


def test_insufficient_privilege_maps_to_forbidden() -> None:
    mapped = map_event_db_error(_db_error("permission denied", sqlstate="42501"))
    assert mapped is not None
    assert (mapped.status, mapped.code) == (403, "forbidden")


def test_shared_membership_code_keeps_its_mapping() -> None:
    mapped = map_event_db_error(_db_error("already_member"))
    assert mapped is not None
    assert (mapped.status, mapped.code) == (409, "already_member")


def test_unknown_code_returns_none() -> None:
    assert map_event_db_error(_db_error("something_unexpected")) is None


def test_translate_raises_app_error_for_known_code() -> None:
    with pytest.raises(AppError) as info, translate_event_db_errors():
        raise _db_error("ticket_already_used")
    assert (info.value.status, info.value.code) == (409, "ticket_already_used")


def test_translate_reraises_unknown_error_unchanged() -> None:
    err = _db_error("something_unexpected")
    with pytest.raises(DBAPIError) as info, translate_event_db_errors():
        raise err
    assert info.value is err


def test_unknown_code_produces_generic_500_envelope() -> None:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        with translate_event_db_errors():
            raise _db_error("secret_internal_detail")

    @app.get("/known")
    def known() -> None:
        with translate_event_db_errors():
            raise _db_error("invalid_input")

    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/boom")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "secret_internal_detail" not in response.text

    response = client.get("/known")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"


# ------------------------------------------------------------------------ ENFORCED_CODES

_STAGE_5_CODES = {"members.view", "members.manage", "team.invite", "roles.manage"}
_STAGE_6_CODES = {
    "events.manage",
    "events.publish",
    "registrations.view",
    "attendance.scan",
    "attendance.view",
    "attendance.reverse",
}


def test_enforced_codes_are_the_six_new_codes_plus_stage_5_set() -> None:
    assert len(_STAGE_6_CODES) == 6
    assert set(ENFORCED_CODES) == _STAGE_5_CODES | _STAGE_6_CODES
