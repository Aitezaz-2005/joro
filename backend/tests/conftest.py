"""Shared test fixtures. No network and no database are used."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

import pytest

VALID_ENV: Mapping[str, str] = {
    "ENVIRONMENT": "test",
    "DATABASE_URL": "postgresql+asyncpg://user:placeholder@localhost:5432/placeholder",
    "ALLOWED_ORIGINS": "http://localhost:5173",
    "LOG_LEVEL": "INFO",
    "SUPABASE_URL": "http://127.0.0.1:54321",
    "JWT_ALGORITHMS": "ES256,RS256",
}


@pytest.fixture
def valid_env() -> dict[str, str]:
    """A fresh, valid environment mapping for `load_settings`."""
    return dict(VALID_ENV)


@pytest.fixture
def test_settings(valid_env: dict[str, str]) -> Any:
    """Validated settings built from `valid_env`."""
    from app.core.settings import load_settings

    return load_settings(valid_env)


class FakeSession:
    """Async session stand-in. Optionally raises or sleeps on `execute`."""

    def __init__(self, *, error: BaseException | None = None, delay: float = 0.0) -> None:
        self.error = error
        self.delay = delay
        self.executed: list[object] = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    async def execute(self, statement: object, *args: object, **kwargs: object) -> object:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        self.executed.append(statement)
        return None

    def begin(self) -> FakeTransaction:
        return FakeTransaction(self)

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.closed = True


class FakeTransaction:
    def __init__(self, session: FakeSession) -> None:
        self.session = session

    async def __aenter__(self) -> FakeTransaction:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        if exc_type is None:
            self.session.committed = True
        else:
            self.session.rolled_back = True


def make_session_factory(
    *, error: BaseException | None = None, delay: float = 0.0
) -> Callable[[], FakeSession]:
    """Return a callable that builds a `FakeSession`, usable as a session factory."""
    sessions: list[FakeSession] = []

    def factory() -> FakeSession:
        session = FakeSession(error=error, delay=delay)
        sessions.append(session)
        return session

    factory.sessions = sessions  # type: ignore[attr-defined]
    return factory


@pytest.fixture
def fake_session_factory() -> Callable[[], FakeSession]:
    return make_session_factory()


@pytest.fixture
def failing_session_factory() -> Callable[[], FakeSession]:
    return make_session_factory(error=RuntimeError("db down"))
