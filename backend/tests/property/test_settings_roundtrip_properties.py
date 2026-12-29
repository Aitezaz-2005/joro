"""Property 3: Masked settings round trip."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from app.core.settings import (
    Environment,
    LogLevel,
    load_settings,
    masked_dump,
    parse_masked,
)

_label = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
_host = st.builds(lambda a, b: f"{a}.{b}", _label, st.sampled_from(["com", "org", "io", "pk"]))
_origin = st.builds(
    lambda scheme, host, port: f"{scheme}://{host}" + (f":{port}" if port else ""),
    st.just("https"),
    _host,
    st.one_of(st.none(), st.integers(min_value=1, max_value=65535)),
)
_password = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    min_size=8,
    max_size=24,
)
_database_url = st.builds(
    lambda user, pw, host, db: f"postgresql+asyncpg://{user}:{pw}@{host}:5432/{db}",
    _label,
    _password,
    _host,
    _label,
)


@given(
    environment=st.sampled_from(list(Environment)),
    log_level=st.sampled_from(list(LogLevel)),
    origins=st.lists(_origin, min_size=1, max_size=4),
    database_url=_database_url,
)
def test_masked_dump_round_trips_non_secret_fields(
    environment: Environment,
    log_level: LogLevel,
    origins: list[str],
    database_url: str,
) -> None:
    """**Validates: Requirements 7.11**"""
    settings = load_settings(
        {
            "ENVIRONMENT": environment.value,
            "DATABASE_URL": database_url,
            "ALLOWED_ORIGINS": ",".join(origins),
            "LOG_LEVEL": log_level.value,
            "SUPABASE_URL": "https://abc.supabase.co",
            "JWT_ALGORITHMS": "ES256,RS256",
        }
    )

    dump = masked_dump(settings)
    parsed = parse_masked(dump)

    assert parsed == {
        "ENVIRONMENT": settings.ENVIRONMENT,
        "ALLOWED_ORIGINS": settings.ALLOWED_ORIGINS,
        "LOG_LEVEL": settings.LOG_LEVEL,
        "SUPABASE_URL": "https://abc.supabase.co",
        "JWT_ALGORITHMS": ("ES256", "RS256"),
        "RATE_LIMIT_WRITE_PER_MINUTE": 10,
        "RATE_LIMIT_READ_PER_MINUTE": 120,
        "RATE_LIMIT_SCAN_PER_MINUTE": 120,
    }
    assert database_url not in "".join(dump.values())
    assert settings.DATABASE_URL.get_secret_value() not in "".join(dump.values())
    assert "DATABASE_URL" not in parsed
