"""Property 7: Error responses leak nothing.

**Validates: Requirements 9.2, 9.4, 9.5, 6.6**
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx
from fastapi import FastAPI
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import BaseModel

from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, make_session_factory

# Marker-prefixed, at least 8 characters, JSON-safe so it appears verbatim if leaked.
_markers = st.builds(
    lambda suffix: f"LEAKMARK{suffix}",
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=0, max_size=24),
)

_FORBIDDEN_PATTERNS = (
    re.compile(r"Traceback"),
    re.compile(r"\.py\b"),
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"\bSELECT\b", re.IGNORECASE),
    re.compile(r"File \""),
)


class _Payload(BaseModel):
    count: int


def _build(session_error: BaseException | None = None) -> FastAPI:
    settings_obj = load_settings(dict(VALID_ENV))
    app = create_app(
        settings_obj,
        session_factory=make_session_factory(error=session_error),  # type: ignore[arg-type]
    )

    @app.post("/_test/echo")
    async def echo(payload: _Payload) -> dict[str, int]:
        return {"count": payload.count}

    @app.get("/_test/boom/{message}")
    async def boom(message: str) -> None:
        raise ValueError(message)

    return app


def _assert_clean(response: httpx.Response, marker: str) -> dict[str, Any]:
    assert marker not in response.text
    for pattern in _FORBIDDEN_PATTERNS:
        assert pattern.search(response.text) is None
    body: dict[str, Any] = response.json()
    return body


async def _send(app: FastAPI, method: str, url: str, **kwargs: Any) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, url, **kwargs)


@settings(max_examples=40, deadline=None)
@given(marker=_markers)
def test_validation_errors_do_not_echo_input(marker: str) -> None:
    app = _build()
    response = asyncio.run(_send(app, "POST", "/_test/echo", json={"count": marker}))
    body = _assert_clean(response, marker)
    assert response.status_code == 422
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"]
    for detail in body["error"]["details"]:
        assert set(detail) == {"loc", "msg"}


@settings(max_examples=40, deadline=None)
@given(marker=_markers)
def test_unhandled_exceptions_return_generic_500(marker: str) -> None:
    app = _build()
    response = asyncio.run(_send(app, "GET", f"/_test/boom/{marker}"))
    body = _assert_clean(response, marker)
    assert response.status_code == 500
    assert body["error"]["code"] == "internal_error"


@settings(max_examples=40, deadline=None)
@given(marker=_markers)
def test_readiness_database_errors_are_not_exposed(marker: str) -> None:
    app = _build(RuntimeError(f"SELECT 1 failed: {marker}"))
    response = asyncio.run(_send(app, "GET", "/health/ready"))
    body = _assert_clean(response, marker)
    assert response.status_code == 503
    assert body["error"]["code"] == "service_unavailable"
