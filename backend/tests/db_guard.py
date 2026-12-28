"""Guard that keeps database tests away from real environments. No side effects on import.

The database tests create users and organizations and leave append-only audit rows behind, so
they must only ever run against a separate local or test database. The guard refuses any
Supabase-hosted URL and any host that matches the application's own ``DATABASE_URL``.
See ``docs/TEST_DATABASE.md``.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
SUPABASE_SUFFIXES = (".supabase.co", ".supabase.com", ".supabase.net")
ALLOW_REMOTE_VAR = "JORO_TEST_DATABASE_ALLOW_REMOTE"
BACKEND_DIR = Path(__file__).resolve().parents[1]


class UnsafeTestDatabaseError(RuntimeError):
    """Raised when ``JORO_TEST_DATABASE_URL`` could point at a real environment."""


def _host(url: str) -> str:
    # urlsplit handles postgresql:// and postgresql+asyncpg:// alike.
    return (urlsplit(url).hostname or "").lower()


def _app_database_hosts(env: Mapping[str, str]) -> set[str]:
    """Hosts of the application's own DATABASE_URL (process env and backend/.env)."""
    hosts: set[str] = set()
    value = env.get("DATABASE_URL")
    if value:
        hosts.add(_host(value))
    dotenv = BACKEND_DIR / ".env"
    if dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*DATABASE_URL\s*=\s*(.+?)\s*$", line)
            if match:
                hosts.add(_host(match.group(1).strip("'\"")))
    hosts.discard("")
    return hosts


def assert_safe_test_url(url: str, env: Mapping[str, str] | None = None) -> str:
    """Return ``url`` when it is safe for destructive test data, else raise."""
    env = os.environ if env is None else env
    host = _host(url)
    if not host:
        raise UnsafeTestDatabaseError("JORO_TEST_DATABASE_URL has no host")
    if host.endswith(SUPABASE_SUFFIXES):
        raise UnsafeTestDatabaseError(
            "JORO_TEST_DATABASE_URL points at a Supabase-hosted database. "
            "Use a separate local or test database."
        )
    # A local test server may legitimately share a host name with a local application URL.
    if host not in LOCAL_HOSTS and host in _app_database_hosts(env):
        raise UnsafeTestDatabaseError(
            "JORO_TEST_DATABASE_URL has the same host as the application DATABASE_URL."
        )
    if host not in LOCAL_HOSTS and env.get(ALLOW_REMOTE_VAR) != "1":
        raise UnsafeTestDatabaseError(
            f"JORO_TEST_DATABASE_URL host {host!r} is not local. "
            f"Set {ALLOW_REMOTE_VAR}=1 only for a dedicated test server."
        )
    return url
