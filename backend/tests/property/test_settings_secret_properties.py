"""Property 2: settings errors never contain secret values."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.core.settings import ASYNCPG_URL_PREFIX, SettingsError, load_settings

_DIGITS = "0123456789"
# Digit-led secrets cannot collide with the fixed words in the error message.
_secret_tail = st.text(alphabet=_DIGITS + "@:/?=%#-_.", min_size=6, max_size=40)
_database_urls = st.one_of(
    _secret_tail.map(lambda tail: f"9{tail}"),
    _secret_tail.map(lambda tail: f"{ASYNCPG_URL_PREFIX}u:9{tail}@db/app"),
)
_environments = st.one_of(
    st.sampled_from(["local", "test", "production"]),
    st.text(alphabet="abcxyz", max_size=8),
)
_origins = st.sampled_from(
    ["https://app.example.com", "http://localhost:5173", "*", "ftp://x", "", "http://x.com/p"]
)
_log_levels = st.one_of(st.none(), st.sampled_from(["INFO", "DEBUG", "bogus"]))


@given(
    database_url=_database_urls,
    environment=_environments,
    origins=_origins,
    log_level=_log_levels,
    drop_origins=st.booleans(),
    extra_key=st.booleans(),
)
def test_settings_errors_never_contain_database_url(
    database_url: str,
    environment: str,
    origins: str,
    log_level: str | None,
    drop_origins: bool,
    extra_key: bool,
) -> None:
    """**Validates: Requirements 7.7**"""
    env = {"ENVIRONMENT": environment, "DATABASE_URL": database_url}
    if not drop_origins:
        env["ALLOWED_ORIGINS"] = origins
    if log_level is not None:
        env["LOG_LEVEL"] = log_level
    if extra_key:
        env["UNKNOWN_SETTING"] = database_url
    try:
        load_settings(env)
    except SettingsError as exc:
        assert database_url not in str(exc)
        assert database_url not in repr(exc)
        assert all(database_url not in reason for reason in exc.reasons)
        return
    # Valid mapping: nothing to check for this property.


def test_invalid_database_url_error_omits_value() -> None:
    secret = "mysql://user:hunter2@host/db"  # noqa: S105 - fake value for the test
    env = {
        "ENVIRONMENT": "local",
        "DATABASE_URL": secret,
        "ALLOWED_ORIGINS": "https://a.example.com",
    }
    with pytest.raises(SettingsError) as info:
        load_settings(env)
    assert "DATABASE_URL" in str(info.value)
    assert secret not in str(info.value)
    assert "hunter2" not in str(info.value)
