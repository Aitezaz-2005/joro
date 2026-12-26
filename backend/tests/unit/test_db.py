"""Unit tests for the database layer. No connection is made."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.settings import Settings
from app.db.engine import build_engine, build_session_factory
from app.db.session import get_session
from tests.conftest import FakeSession, make_session_factory


def _request(factory: Any) -> Any:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(session_factory=factory)))


def test_engine_url_disables_prepared_statement_cache(test_settings: Settings) -> None:
    engine = build_engine(test_settings)
    assert engine.url.query["prepared_statement_cache_size"] == "0"
    assert engine.dialect.name == "postgresql"


def test_engine_passes_statement_cache_size_zero(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    import sqlalchemy.ext.asyncio as sqlalchemy_asyncio

    import app.db.engine as engine_module

    real = sqlalchemy_asyncio.create_async_engine

    def spy(url: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return real(url, **kwargs)

    monkeypatch.setattr(engine_module, "create_async_engine", spy)
    build_engine(test_settings)
    assert captured["connect_args"]["statement_cache_size"] == 0
    assert captured["pool_pre_ping"] is True


def test_session_factory_builds(test_settings: Settings) -> None:
    factory = build_session_factory(build_engine(test_settings))
    assert factory.kw["expire_on_commit"] is False


async def test_get_session_commits_on_success() -> None:
    factory = make_session_factory()
    gen: Any = get_session(_request(factory))
    session: Any = await gen.__anext__()
    assert isinstance(session, FakeSession)
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()
    assert session.committed is True
    assert session.rolled_back is False
    assert session.closed is True


async def test_get_session_rolls_back_on_exception() -> None:
    factory = make_session_factory()
    gen: Any = get_session(_request(factory))
    session: Any = await gen.__anext__()
    with pytest.raises(RuntimeError):
        await gen.athrow(RuntimeError("boom"))
    assert session.rolled_back is True
    assert session.committed is False
