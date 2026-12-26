"""Property 1: settings accept valid input and reject invalid input by name.

**Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.8, 7.9**
"""

from __future__ import annotations

import re

from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.settings import SettingsError, load_settings

_ENVIRONMENTS = ("local", "test", "production")
_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_NAMES = ("ENVIRONMENT", "DATABASE_URL", "ALLOWED_ORIGINS", "LOG_LEVEL")

_host = st.from_regex(r"[a-z][a-z0-9]{0,8}(\.[a-z]{2,5}){0,2}", fullmatch=True)
_port = st.one_of(st.just(""), st.integers(1, 65535).map(lambda p: f":{p}"))
_https_origin = st.builds(lambda h, p: f"https://{h}{p}", _host, _port)
_http_localhost = _port.map(lambda p: f"http://localhost{p}")
_http_other = st.builds(
    lambda h, p: f"http://{h}{p}", _host.filter(lambda h: h != "localhost"), _port
)

_bad_origin = st.sampled_from(
    [
        "",
        " , ",
        "*",
        "https://example.com/path",
        "https://example.com/",
        "example.com",
        "ftp://example.com",
        "https://",
        "https://exa mple.com",
        "https://user@example.com",
        "https://example.com?x=1",
        "localhost:3000",
    ]
)


def _join(items: list[str]) -> str:
    return ",".join(items)


_valid_origins = st.lists(
    st.one_of(_https_origin, _http_localhost, _http_other), min_size=1, max_size=4
).map(_join)

_valid_env = st.sampled_from(_ENVIRONMENTS)
_invalid_env = st.one_of(
    st.sampled_from(["", "prod", "LOCAL", "Production", "staging", "dev"]),
    st.text(max_size=12).filter(lambda s: s not in _ENVIRONMENTS),
)
_valid_db = st.from_regex(r"postgresql\+asyncpg://[a-z0-9:@/._-]{0,30}", fullmatch=True)
_invalid_db = st.one_of(
    st.sampled_from(["", "postgresql://u@h/db", "postgres://u@h/db", "sqlite:///x.db"]),
    st.text(max_size=20).filter(lambda s: not s.startswith("postgresql+asyncpg://")),
)
_valid_level = st.sampled_from(_LEVELS)
_invalid_level = st.one_of(
    st.sampled_from(["", "info", "TRACE", "CRITICAL", "WARN"]),
    st.text(max_size=10).filter(lambda s: s not in _LEVELS),
)
_invalid_origins = st.one_of(
    _bad_origin,
    st.tuples(_valid_origins, _bad_origin).map(lambda t: f"{t[0]},{t[1]}"),
)

_AUTH_ENV = {"SUPABASE_URL": "http://127.0.0.1:54321", "JWT_ALGORITHMS": "ES256"}

# Each variable is "absent", "valid", or "invalid". ALLOWED_ORIGINS also gets
# "http" values that are only invalid when ENVIRONMENT is production.
_choice = st.sampled_from(["absent", "valid", "invalid"])


@st.composite
def _scenarios(draw: st.DrawFn) -> dict[str, str]:
    env: dict[str, str] = {}
    kinds = {name: draw(_choice) for name in _NAMES}
    for name, strategies in {
        "ENVIRONMENT": (_valid_env, _invalid_env),
        "DATABASE_URL": (_valid_db, _invalid_db),
        "ALLOWED_ORIGINS": (_valid_origins, _invalid_origins),
        "LOG_LEVEL": (_valid_level, _invalid_level),
    }.items():
        if kinds[name] != "absent":
            env[name] = draw(strategies[0] if kinds[name] == "valid" else strategies[1])
    env.update(_AUTH_ENV)
    return env


def _expected_invalid(env: dict[str, str]) -> set[str]:
    invalid: set[str] = set()
    if env.get("ENVIRONMENT") not in _ENVIRONMENTS:
        invalid.add("ENVIRONMENT")
    if not env.get("DATABASE_URL", "").startswith("postgresql+asyncpg://"):
        invalid.add("DATABASE_URL")
    if "LOG_LEVEL" in env and env["LOG_LEVEL"] not in _LEVELS:
        invalid.add("LOG_LEVEL")
    origins_raw = env.get("ALLOWED_ORIGINS")
    if origins_raw is None:
        invalid.add("ALLOWED_ORIGINS")
        return invalid
    items = [o.strip() for o in origins_raw.split(",")]
    pattern = re.compile(r"https?://[a-z0-9.\-]+(:\d+)?")
    bad = (
        not [i for i in items if i]
        or any(i and not pattern.fullmatch(i) for i in items)
        or any(i == "*" for i in items)
    )
    if not bad and env.get("ENVIRONMENT") == "production":
        bad = any(
            i.startswith("http://") and not i.startswith("http://localhost") for i in items if i
        )
        bad = bad or any(
            i.startswith("http://localhost") and not re.fullmatch(r"http://localhost(:\d+)?", i)
            for i in items
        )
    if bad:
        invalid.add("ALLOWED_ORIGINS")
    return invalid


@settings(max_examples=300, deadline=None)
@given(env=_scenarios())
def test_settings_accept_valid_and_reject_invalid_by_name(env: dict[str, str]) -> None:
    expected = _expected_invalid(env)
    if not expected:
        loaded = load_settings(env)
        assert loaded.ENVIRONMENT.value == env["ENVIRONMENT"]
        assert loaded.DATABASE_URL.get_secret_value() == env["DATABASE_URL"]
        return
    try:
        load_settings(env)
    except SettingsError as exc:
        assert set(exc.fields) == expected
        for name in _NAMES:
            assert (name in str(exc)) == (name in expected)
    else:
        raise AssertionError(f"expected rejection of {sorted(expected)} for {env!r}")


@settings(max_examples=100, deadline=None)
@given(origin=_http_other, host_origin=_https_origin, db=_valid_db)
def test_production_rejects_non_localhost_http_origin(
    origin: str, host_origin: str, db: str
) -> None:
    base = {**_AUTH_ENV, "DATABASE_URL": db, "ALLOWED_ORIGINS": f"{host_origin},{origin}"}
    assert load_settings({**base, "ENVIRONMENT": "local"}).ALLOWED_ORIGINS
    try:
        load_settings({**base, "ENVIRONMENT": "production"})
    except SettingsError as exc:
        assert exc.fields == ("ALLOWED_ORIGINS",)
    else:
        raise AssertionError("production accepted a non-localhost http origin")
