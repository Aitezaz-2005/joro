"""Application settings: loading, validation, and secret-safe error reporting."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

MASK = "**********"
ASYNCPG_URL_PREFIX = "postgresql+asyncpg://"
ASYMMETRIC_ALGORITHMS = ("ES256", "RS256")
SYMMETRIC_ALGORITHM = "HS256"
_SETTING_NAMES = (
    "ENVIRONMENT",
    "DATABASE_URL",
    "ALLOWED_ORIGINS",
    "LOG_LEVEL",
    "SUPABASE_URL",
    "JWT_ALGORITHMS",
    "SUPABASE_JWT_SECRET",
    "RATE_LIMIT_WRITE_PER_MINUTE",
    "RATE_LIMIT_READ_PER_MINUTE",
    "RATE_LIMIT_SCAN_PER_MINUTE",
)

# Fixed reasons keyed by error type. Input values are never used in messages.
_REASONS: dict[str, str] = {
    "missing": "is required",
    "extra_forbidden": "is not a known setting",
    "enum": "has an unsupported value",
    "invalid_database_url": "must be a PostgreSQL URL for the asyncpg driver",
    "invalid_origin": "must be a comma-separated list of origins with scheme and host, no path",
    "wildcard_origin": "must not contain a wildcard origin",
    "empty_origins": "must contain at least one origin",
    "invalid_supabase_url": "must be an http(s) URL with scheme and host, no path",
    "invalid_algorithms": "must be a list of ES256 and RS256, or exactly HS256",
    "missing_jwt_secret": "is required when JWT_ALGORITHMS is HS256",
    "greater_than_equal": "must be a positive integer",
    "production_origin": "must be a non-empty list of https origins (http only for localhost)",
}
_DEFAULT_REASON = "is invalid"


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class SettingsError(Exception):
    """Invalid configuration. The message holds variable names and fixed reasons only."""

    def __init__(self, fields: tuple[str, ...], reasons: tuple[str, ...]) -> None:
        self.fields = fields
        self.reasons = reasons
        message = "; ".join(
            f"{name} {reason}" for name, reason in zip(fields, reasons, strict=True)
        )
        super().__init__(f"Invalid configuration: {message}")


def validate_origin(origin: str) -> str:
    """Return the origin unchanged if it is scheme + host + optional port, else raise."""
    error = PydanticCustomError("invalid_origin", "invalid origin")
    if origin == "*":
        raise PydanticCustomError("wildcard_origin", "wildcard origin")
    if not origin or any(ch.isspace() for ch in origin):
        raise error
    try:
        parts = urlsplit(origin)
        _ = parts.port  # raises ValueError for an invalid port
    except ValueError:
        raise error from None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.path
        or parts.query
        or parts.fragment
        or parts.username is not None
        or parts.password is not None
        or origin.endswith(("/", "?", "#"))
    ):
        raise error
    return origin


def parse_origins(raw: str) -> tuple[str, ...]:
    """Split on commas, strip whitespace, drop empty segments, and validate each origin."""
    return tuple(validate_origin(item) for item in (p.strip() for p in raw.split(",")) if item)


def _is_production_safe(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme == "https" or parts.hostname == "localhost"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="forbid",
        frozen=True,
        case_sensitive=True,
    )

    ENVIRONMENT: Environment
    DATABASE_URL: SecretStr
    ALLOWED_ORIGINS: Annotated[tuple[str, ...], NoDecode]
    LOG_LEVEL: LogLevel = LogLevel.INFO
    SUPABASE_URL: str
    JWT_ALGORITHMS: Annotated[tuple[str, ...], NoDecode]
    SUPABASE_JWT_SECRET: SecretStr | None = Field(default=None, validate_default=True)
    RATE_LIMIT_WRITE_PER_MINUTE: int = Field(default=10, ge=1)
    RATE_LIMIT_READ_PER_MINUTE: int = Field(default=120, ge=1)
    RATE_LIMIT_SCAN_PER_MINUTE: int = Field(default=120, ge=1)

    @field_validator("SUPABASE_URL")
    @classmethod
    def _check_supabase_url(cls, value: str) -> str:
        error = PydanticCustomError("invalid_supabase_url", "invalid supabase url")
        value = value.strip().rstrip("/")
        if not value or any(ch.isspace() for ch in value):
            raise error
        try:
            parts = urlsplit(value)
            _ = parts.port
        except ValueError:
            raise error from None
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.path
            or parts.query
            or parts.fragment
            or parts.username is not None
            or parts.password is not None
        ):
            raise error
        return value

    @field_validator("JWT_ALGORITHMS", mode="before")
    @classmethod
    def _parse_jwt_algorithms(cls, value: Any) -> tuple[str, ...]:
        if isinstance(value, str):
            items = [p.strip() for p in value.split(",")]
        elif isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
            items = [v.strip() for v in value]
        else:
            raise PydanticCustomError("invalid_algorithms", "invalid algorithms")
        algorithms = tuple(dict.fromkeys(items))
        asymmetric = bool(algorithms) and all(a in ASYMMETRIC_ALGORITHMS for a in algorithms)
        if not asymmetric and algorithms != (SYMMETRIC_ALGORITHM,):
            raise PydanticCustomError("invalid_algorithms", "invalid algorithms")
        return algorithms

    @field_validator("SUPABASE_JWT_SECRET")
    @classmethod
    def _require_secret_for_hs256(
        cls, value: SecretStr | None, info: ValidationInfo
    ) -> SecretStr | None:
        algorithms = info.data.get("JWT_ALGORITHMS")
        if algorithms == (SYMMETRIC_ALGORITHM,) and (
            value is None or not value.get_secret_value().strip()
        ):
            raise PydanticCustomError("missing_jwt_secret", "missing jwt secret")
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def _check_database_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(ASYNCPG_URL_PREFIX):
            raise PydanticCustomError("invalid_database_url", "invalid database url")
        return value

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def _parse_allowed_origins(cls, value: Any, info: ValidationInfo) -> tuple[str, ...]:
        if isinstance(value, str):
            origins = parse_origins(value)
        elif isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
            origins = tuple(validate_origin(v) for v in value)
        else:
            raise PydanticCustomError("invalid_origin", "invalid origin")
        if not origins:
            raise PydanticCustomError("empty_origins", "no origins")
        if info.data.get("ENVIRONMENT") == Environment.PRODUCTION and not all(
            _is_production_safe(o) for o in origins
        ):
            raise PydanticCustomError("production_origin", "invalid production origins")
        return origins


def _to_settings_error(exc: ValidationError) -> SettingsError:
    seen: dict[str, str] = {}
    for err in exc.errors(include_input=False, include_url=False, include_context=False):
        loc = err["loc"]
        name = str(loc[0]) if loc else "settings"
        seen.setdefault(name, _REASONS.get(err["type"], _DEFAULT_REASON))
    return SettingsError(tuple(seen), tuple(seen.values()))


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Load settings from the process environment and `.env`, or from an explicit mapping."""
    try:
        if env is None:
            return Settings()
        values: dict[str, Any] = {key: env[key] for key in _SETTING_NAMES if key in env}
        unknown = sorted(set(env) - set(_SETTING_NAMES))
        if unknown:
            raise SettingsError(tuple(unknown), tuple(_REASONS["extra_forbidden"] for _ in unknown))
        return Settings(_env_file=None, **values)
    except ValidationError as exc:
        raise _to_settings_error(exc) from None


def masked_dump(settings: Settings) -> dict[str, str]:
    """All fields as strings, with the database URL masked."""
    return {
        "ENVIRONMENT": settings.ENVIRONMENT.value,
        "DATABASE_URL": MASK,
        "ALLOWED_ORIGINS": ",".join(settings.ALLOWED_ORIGINS),
        "LOG_LEVEL": settings.LOG_LEVEL.value,
        "SUPABASE_URL": settings.SUPABASE_URL,
        "JWT_ALGORITHMS": ",".join(settings.JWT_ALGORITHMS),
        "SUPABASE_JWT_SECRET": MASK,
        "RATE_LIMIT_WRITE_PER_MINUTE": str(settings.RATE_LIMIT_WRITE_PER_MINUTE),
        "RATE_LIMIT_READ_PER_MINUTE": str(settings.RATE_LIMIT_READ_PER_MINUTE),
        "RATE_LIMIT_SCAN_PER_MINUTE": str(settings.RATE_LIMIT_SCAN_PER_MINUTE),
    }


def parse_masked(data: Mapping[str, str]) -> dict[str, object]:
    """Reverse `masked_dump` for non-secret fields. Masked fields are dropped."""
    result: dict[str, object] = {}
    for key, value in data.items():
        if value == MASK:
            continue
        if key == "ENVIRONMENT":
            result[key] = Environment(value)
        elif key == "LOG_LEVEL":
            result[key] = LogLevel(value)
        elif key == "ALLOWED_ORIGINS":
            result[key] = parse_origins(value)
        elif key == "JWT_ALGORITHMS":
            result[key] = tuple(value.split(","))
        elif key in (
            "RATE_LIMIT_WRITE_PER_MINUTE",
            "RATE_LIMIT_READ_PER_MINUTE",
            "RATE_LIMIT_SCAN_PER_MINUTE",
        ):
            result[key] = int(value)
        else:
            result[key] = value
    return result
