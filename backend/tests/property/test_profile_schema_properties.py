"""Property tests for profile schemas and the response model."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from app.profiles.schemas import EmptyBody, ProfileUpdate, profile_from_row

FORBIDDEN_NAMES = [
    "id",
    "email",
    "status",
    "is_platform_admin",
    "organization_id",
    "deactivation_requested_at",
]

extra_keys = st.one_of(
    st.sampled_from(FORBIDDEN_NAMES),
    st.text(min_size=1, max_size=20).filter(lambda k: k != "display_name"),
)
extra_values = st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=20))
extras = st.dictionaries(extra_keys, extra_values, min_size=1, max_size=5)


# Feature: 03-authentication-profiles, Property 7: Forbidden fields are rejected
# **Validates: Requirements 7.2, 7.6, 9.3**
@given(extra=extras)
def test_profile_update_rejects_extra_fields(extra: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ProfileUpdate.model_validate({"display_name": "Valid Name", **extra})


# **Validates: Requirements 7.2, 7.6, 9.3**
@given(extra=extras)
def test_empty_body_rejects_extra_fields(extra: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EmptyBody.model_validate(extra)


EXPECTED_KEYS = {
    "id",
    "email",
    "email_verified",
    "display_name",
    "deactivation_requested",
    "created_at",
}

row_extras = st.dictionaries(
    st.sampled_from(["is_platform_admin", "status", "password", "organization_id"])
    | st.text(min_size=1, max_size=12).filter(
        lambda k: (
            k
            not in {
                "id",
                "email_verified",
                "display_name",
                "deactivation_requested_at",
                "created_at",
            }
        )
    ),
    st.one_of(st.none(), st.booleans(), st.text(max_size=10)),
    max_size=5,
)


# Feature: 03-authentication-profiles, Property 8: Profile response exposes only the allowed fields
# **Validates: Requirements 6.1, 6.2**
@given(
    uid=st.uuids(),
    email=st.emails(),
    verified=st.booleans(),
    name=st.text(min_size=1, max_size=80),
    requested_at=st.one_of(
        st.none(), st.datetimes(min_value=datetime(2000, 1, 1), timezones=st.just(UTC))
    ),
    created=st.datetimes(min_value=datetime(2000, 1, 1), timezones=st.just(UTC)),
    extra=row_extras,
)
def test_profile_response_exposes_only_allowed_fields(
    uid: UUID,
    email: str,
    verified: bool,
    name: str,
    requested_at: datetime | None,
    created: datetime,
    extra: dict[str, Any],
) -> None:
    row = {
        **extra,
        "id": uid,
        "email_verified": verified,
        "display_name": name,
        "deactivation_requested_at": requested_at,
        "created_at": created,
    }
    dumped = profile_from_row(row, email).model_dump()
    assert set(dumped) == EXPECTED_KEYS
    assert dumped["deactivation_requested"] is (requested_at is not None)
    assert dumped["email"] == email
    for banned in ("is_platform_admin", "status", "deactivation_requested_at"):
        assert banned not in dumped
