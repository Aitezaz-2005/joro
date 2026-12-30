"""Registrations CSV export (spec 09, Requirement 6.2).

Needs ``registrations.view`` (Owner and Manager; Check-in Staff does not hold it), checked
inside ``app.export_event_registrations`` after the event is found, so a foreign or unknown
event is 404 before 403. The database writes one ``registrations.exported`` audit row with
the row count only.

Every cell goes through ``neutralize_cell``: a value that a spreadsheet would read as a
formula (it starts with ``=``, ``+``, ``-``, ``@``, a tab, or a carriage return, after any
leading whitespace) gets a leading single quote, so it is shown as text (OWASP CSV injection
guidance).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final
from uuid import UUID

from sqlalchemy import text

from app.audit.service import _current_request_id
from app.core.errors import AppError
from app.events.errors import translate_event_db_errors

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

MAX_EXPORT_ROWS: Final = 10_000
HEADER: Final = ("Name", "Email", "Ticket type", "Status", "Registered at", "Checked in at")
_FORMULA_START: Final = ("=", "+", "-", "@", "\t", "\r")

_EXPORT = text(
    "SELECT display_name, email, ticket_type_name, status, registered_at, checked_in_at "
    "FROM app.export_event_registrations(:org, :event, :request_id)"
)


def neutralize_cell(value: Any) -> str:
    """Return the cell as text that no spreadsheet evaluates as a formula."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    cell = str(value)
    if cell.lstrip(" ").startswith(_FORMULA_START) or cell.startswith(_FORMULA_START):
        return "'" + cell
    return cell


def build_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(HEADER)
    for row in rows:
        writer.writerow(
            [
                neutralize_cell(row["display_name"]),
                neutralize_cell(row["email"]),
                neutralize_cell(row["ticket_type_name"]),
                neutralize_cell(row["status"]),
                neutralize_cell(row["registered_at"]),
                neutralize_cell(row["checked_in_at"]),
            ]
        )
    return buffer.getvalue()


class RegistrationExportService:
    async def export(self, session: AsyncSession, organization_id: UUID, event_id: UUID) -> str:
        with translate_event_db_errors():
            result = await session.execute(
                _EXPORT,
                {"org": organization_id, "event": event_id, "request_id": _current_request_id()},
            )
        rows = [dict(m) for m in result.mappings()]
        if len(rows) > MAX_EXPORT_ROWS:
            raise AppError(422, "export_too_large", "The export has more than 10,000 rows.")
        return build_csv(rows)
