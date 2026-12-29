"""Opaque keyset pagination cursor codec (D-10).

A cursor is the URL-safe base64 (no padding) of the JSON array
``[sort_key_iso_utc, id]``. It carries no tenant or user data. Any malformed
input raises ``InvalidCursorError``, which maps to 422 ``invalid_cursor``.
"""

from __future__ import annotations

import base64
import binascii
import json
from datetime import UTC, datetime
from uuid import UUID

from app.core.errors import AppError

MAX_CURSOR_LENGTH = 256


class InvalidCursorError(AppError):
    """The supplied cursor is malformed. Maps to 422 ``invalid_cursor``."""

    def __init__(self) -> None:
        super().__init__(422, "invalid_cursor", "The cursor is not valid.")


def encode_cursor(sort_key: datetime, row_id: UUID) -> str:
    """Encode a timezone-aware ``sort_key`` and a row id as an opaque cursor."""
    if sort_key.tzinfo is None or sort_key.utcoffset() is None:
        raise ValueError("sort_key must be timezone-aware")
    payload = json.dumps(
        [sort_key.astimezone(UTC).isoformat(), str(row_id)],
        separators=(",", ":"),
    )
    return base64.urlsafe_b64encode(payload.encode("ascii")).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """Decode a cursor into ``(sort_key, id)`` or raise ``InvalidCursorError``."""
    try:
        if not cursor or len(cursor) > MAX_CURSOR_LENGTH or not cursor.isascii():
            raise InvalidCursorError
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data = json.loads(raw.decode("ascii"))
        if (
            not isinstance(data, list)
            or len(data) != 2
            or not isinstance(data[0], str)
            or not isinstance(data[1], str)
        ):
            raise InvalidCursorError
        sort_key = datetime.fromisoformat(data[0])
        if sort_key.tzinfo is None or sort_key.utcoffset() is None:
            raise InvalidCursorError
        row_id = UUID(data[1])
    except InvalidCursorError:
        raise
    except (ValueError, binascii.Error, UnicodeError, TypeError):
        raise InvalidCursorError from None
    return sort_key.astimezone(UTC), row_id
