"""Property 8: Readiness maps any database failure to 503.

**Validates: Requirements 6.3, 6.4**
"""

from __future__ import annotations

from typing import Any, cast

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, make_session_factory

_settings = load_settings(dict(VALID_ENV))

_exception_classes = st.one_of(
    st.sampled_from(
        [
            Exception,
            RuntimeError,
            OSError,
            ConnectionError,
            TimeoutError,
            ValueError,
            KeyError,
            LookupError,
            ArithmeticError,
        ]
    ),
    st.from_regex(r"[A-Z][A-Za-z]{0,20}", fullmatch=True).map(
        lambda name: type(name, (Exception,), {})
    ),
)


def _client(factory: Any) -> TestClient:
    app = create_app(_settings, session_factory=cast(async_sessionmaker[AsyncSession], factory))
    return TestClient(app)


def _assert_unavailable(response: Any) -> None:
    assert response.status_code == 503
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "service_unavailable"
    assert body["error"]["message"] == "Service is not ready."
    assert isinstance(body["error"]["request_id"], str)


@settings(max_examples=50, deadline=None)
@given(exc_type=_exception_classes, message=st.text(max_size=40))
def test_any_session_exception_maps_to_503(exc_type: type[Exception], message: str) -> None:
    client = _client(make_session_factory(error=exc_type(message)))
    _assert_unavailable(client.get("/health/ready"))


@settings(max_examples=2, deadline=None)
@given(delay=st.sampled_from([2.5, 30.0]))
def test_session_slower_than_two_seconds_maps_to_503(delay: float) -> None:
    client = _client(make_session_factory(delay=delay))
    _assert_unavailable(client.get("/health/ready"))


@settings(max_examples=10, deadline=None)
@given(st.just(None))
def test_accepting_session_returns_ready(_: None) -> None:
    client = _client(make_session_factory())
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
