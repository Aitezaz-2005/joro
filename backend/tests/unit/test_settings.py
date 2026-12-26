"""Unit tests for configuration cases (Requirements 7.6, 7.7, 7.10, 12.4, 13.7)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.settings import Settings, SettingsError, load_settings

DB_URL = "postgresql+asyncpg://user:s3cr3t-pw@localhost:5432/joro"
ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


@pytest.fixture(autouse=True)
def _clean_process_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings also read the process environment, so remove any ambient values."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name, raising=False)


def _env(**overrides: str | None) -> dict[str, str]:
    base: dict[str, str] = {
        "ENVIRONMENT": "local",
        "DATABASE_URL": DB_URL,
        "ALLOWED_ORIGINS": "http://localhost:5173",
        "LOG_LEVEL": "INFO",
        "SUPABASE_URL": "http://127.0.0.1:54321",
        "JWT_ALGORITHMS": "ES256,RS256",
    }
    for key, value in overrides.items():
        if value is None:
            base.pop(key, None)
        else:
            base[key] = value
    return base


def test_valid_configuration_loads() -> None:
    settings = load_settings(_env())
    assert settings.ENVIRONMENT.value == "local"
    assert settings.ALLOWED_ORIGINS == ("http://localhost:5173",)


def test_missing_database_url_raises() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(DATABASE_URL=None))
    assert info.value.fields == ("DATABASE_URL",)


def test_invalid_environment_raises() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(ENVIRONMENT="staging"))
    assert info.value.fields == ("ENVIRONMENT",)


def test_invalid_log_level_raises() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(LOG_LEVEL="TRACE"))
    assert info.value.fields == ("LOG_LEVEL",)


def test_wildcard_origin_in_production_raises() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(ENVIRONMENT="production", ALLOWED_ORIGINS="*"))
    assert info.value.fields == ("ALLOWED_ORIGINS",)


@pytest.mark.parametrize("environment", ["local", "test", "production"])
@pytest.mark.parametrize("origins", ["", " , ", ",,"])
def test_empty_origins_rejected_in_every_environment(environment: str, origins: str) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(ENVIRONMENT=environment, ALLOWED_ORIGINS=origins))
    assert info.value.fields == ("ALLOWED_ORIGINS",)
    assert "ALLOWED_ORIGINS" in str(info.value)


def test_non_asyncpg_database_url_raises() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(DATABASE_URL="postgresql://user:s3cr3t-pw@localhost/joro"))
    assert info.value.fields == ("DATABASE_URL",)


def test_failure_message_names_variable_and_omits_database_url() -> None:
    bad_url = "mysql://admin:topsecret-value@db.internal/joro"
    with pytest.raises(SettingsError) as info:
        load_settings(_env(DATABASE_URL=bad_url))
    message = str(info.value)
    assert "DATABASE_URL" in message
    assert bad_url not in message
    assert "topsecret-value" not in message
    assert "db.internal" not in message


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None, UNKNOWN_SETTING="x", **_env())  # type: ignore[call-arg, arg-type]
    assert info.value.errors()[0]["type"] == "extra_forbidden"


def test_unknown_variable_in_mapping_is_rejected() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings({**_env(), "UNKNOWN_SETTING": "x"})
    assert info.value.fields == ("UNKNOWN_SETTING",)


def test_env_example_matches_settings_fields() -> None:
    names = set()
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match:
            names.add(match.group(1))
    assert names == set(Settings.model_fields)


def test_auth_settings_defaults() -> None:
    settings = load_settings(_env())
    assert settings.SUPABASE_URL == "http://127.0.0.1:54321"
    assert settings.JWT_ALGORITHMS == ("ES256", "RS256")
    assert settings.SUPABASE_JWT_SECRET is None
    assert settings.RATE_LIMIT_WRITE_PER_MINUTE == 10
    assert settings.RATE_LIMIT_READ_PER_MINUTE == 120


@pytest.mark.parametrize("name", ["SUPABASE_URL", "JWT_ALGORITHMS"])
def test_missing_supabase_setting_names_variable(name: str) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(**{name: None}))
    assert info.value.fields == (name,)


@pytest.mark.parametrize(
    "value", ["", "HS256,ES256", "ES256,HS256", "none", "RS512", "HS256,HS256,RS256", " , "]
)
def test_invalid_jwt_algorithms_rejected(value: str) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(JWT_ALGORITHMS=value, SUPABASE_JWT_SECRET="x" * 32))
    assert info.value.fields == ("JWT_ALGORITHMS",)


@pytest.mark.parametrize("value", ["ES256", "RS256", "RS256,ES256"])
def test_asymmetric_algorithms_need_no_secret(value: str) -> None:
    assert load_settings(_env(JWT_ALGORITHMS=value)).SUPABASE_JWT_SECRET is None


@pytest.mark.parametrize("secret", [None, "", "   "])
def test_hs256_requires_secret_named_only(secret: str | None) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(JWT_ALGORITHMS="HS256", SUPABASE_JWT_SECRET=secret))
    assert info.value.fields == ("SUPABASE_JWT_SECRET",)


def test_hs256_with_secret_loads_and_secret_is_not_leaked() -> None:
    secret = "hs-secret-value-123456"  # noqa: S105 - fake value for the test
    settings = load_settings(_env(JWT_ALGORITHMS="HS256", SUPABASE_JWT_SECRET=secret))
    assert settings.SUPABASE_JWT_SECRET is not None
    assert secret not in repr(settings)


@pytest.mark.parametrize(
    "value", ["", "127.0.0.1:54321", "ftp://x.test", "https://x.test/auth/v1", "https://"]
)
def test_invalid_supabase_url_rejected(value: str) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(SUPABASE_URL=value))
    assert info.value.fields == ("SUPABASE_URL",)


def test_supabase_url_trailing_slash_is_removed() -> None:
    settings = load_settings(_env(SUPABASE_URL="https://abc.supabase.co/"))
    assert settings.SUPABASE_URL == "https://abc.supabase.co"


@pytest.mark.parametrize("name", ["RATE_LIMIT_WRITE_PER_MINUTE", "RATE_LIMIT_READ_PER_MINUTE"])
@pytest.mark.parametrize("value", ["0", "-1", "abc"])
def test_invalid_rate_limit_rejected(name: str, value: str) -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(_env(**{name: value}))
    assert info.value.fields == (name,)


def test_rate_limit_override() -> None:
    settings = load_settings(_env(RATE_LIMIT_WRITE_PER_MINUTE="3", RATE_LIMIT_READ_PER_MINUTE="7"))
    assert (settings.RATE_LIMIT_WRITE_PER_MINUTE, settings.RATE_LIMIT_READ_PER_MINUTE) == (3, 7)


def test_env_example_has_no_service_role_key() -> None:
    assert "SERVICE_ROLE" not in ENV_EXAMPLE.read_text(encoding="utf-8")
