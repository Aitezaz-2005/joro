"""The database test guard refuses real environments (no database needed)."""

from __future__ import annotations

import pytest

from tests.db_guard import ALLOW_REMOTE_VAR, UnsafeTestDatabaseError, assert_safe_test_url

LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


@pytest.mark.parametrize(
    "url",
    [
        LOCAL,
        "postgresql://postgres:x@localhost:5432/joro_test",
        "postgresql+asyncpg://postgres:x@[::1]:5432/joro_test",
    ],
)
def test_local_urls_are_accepted(url: str) -> None:
    assert assert_safe_test_url(url, {}) == url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres:x@db.abcdefghijkl.supabase.co:5432/postgres",
        "postgresql://postgres.abcdefghijkl:x@aws-0-eu.pooler.supabase.com:6543/postgres",
        "postgresql://u:x@project.supabase.net/postgres",
        "postgresql://postgres:x@DB.ABCDEFGH.SUPABASE.CO:5432/postgres",
    ],
)
def test_supabase_hosted_urls_are_refused_even_with_the_remote_flag(url: str) -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="Supabase"):
        assert_safe_test_url(url, {ALLOW_REMOTE_VAR: "1"})


def test_remote_hosts_need_an_explicit_opt_in() -> None:
    url = "postgresql://postgres:x@10.1.2.3:5432/joro_test"
    with pytest.raises(UnsafeTestDatabaseError, match="not local"):
        assert_safe_test_url(url, {})
    assert assert_safe_test_url(url, {ALLOW_REMOTE_VAR: "1"}) == url


def test_the_application_database_host_is_refused() -> None:
    env = {
        "DATABASE_URL": "postgresql+asyncpg://app:x@db.internal.example:5432/prod",
        ALLOW_REMOTE_VAR: "1",
    }
    with pytest.raises(UnsafeTestDatabaseError, match="same host"):
        assert_safe_test_url("postgresql://postgres:x@db.internal.example:5432/test", env)


def test_a_url_without_a_host_is_refused() -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="no host"):
        assert_safe_test_url("postgresql:///joro_test", {})
