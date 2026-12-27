"""Request and response schemas for the profile routes.

``ProfileModel`` is built only through :func:`profile_from_row`, which copies an
explicit allow-list of fields. ``is_platform_admin``, ``status`` and the raw
``deactivation_requested_at`` timestamp are never exposed.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

DISPLAY_NAME_MIN = 1
DISPLAY_NAME_MAX = 80


def _reject_control_characters(value: str) -> str:
    """Reject any character in Unicode category Cc (newline, tab, NUL, DEL, ...)."""
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError("must not contain control characters")
    return value


DisplayName = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=DISPLAY_NAME_MIN,
        max_length=DISPLAY_NAME_MAX,
    ),
    AfterValidator(_reject_control_characters),
]


class ProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    email: str
    email_verified: bool
    display_name: str
    deactivation_requested: bool
    created_at: datetime


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName


class EmptyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


def profile_from_row(row: Mapping[str, Any], email: str) -> ProfileModel:
    """Map a profile row plus the token email to the public response model.

    Reads only the allow-listed keys; any other column in ``row`` (such as
    ``status`` or ``is_platform_admin``) is ignored.
    """
    return ProfileModel(
        id=row["id"],
        email=email,
        email_verified=bool(row["email_verified"]),
        display_name=row["display_name"],
        deactivation_requested=row["deactivation_requested_at"] is not None,
        created_at=row["created_at"],
    )
