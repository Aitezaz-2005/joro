"""Property 10: Access logs exclude request content.

**Validates: Requirements 10.4, 10.6**
"""

from __future__ import annotations

import contextlib
import io
import json
from typing import Any

import httpx
from fastapi import FastAPI, Request
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, make_session_factory

# Distinctive tokens so a substring check cannot match fixed log text by chance.
_token = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=12, max_size=40).map(
    lambda s: f"zq9{s}"
)


def _build_app() -> FastAPI:
    app = create_app(
        load_settings(dict(VALID_ENV)),
        session_factory=make_session_factory(),  # type: ignore[arg-type]
    )

    @app.post("/_test/items/{item_id}")
    async def echo(item_id: str, request: Request) -> dict[str, int]:
        body = await request.body()
        return {"size": len(body)}

    return app


def _request(app: FastAPI, **kwargs: Any) -> httpx.Response:
    import asyncio

    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(**kwargs)

    return asyncio.run(run())


@settings(max_examples=50, deadline=None)
@given(query=_token, body=_token, auth=_token, item=_token)
def test_access_log_excludes_request_content(query: str, body: str, auth: str, item: str) -> None:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        app = _build_app()  # logging binds to the redirected stdout
        response = _request(
            app,
            url=f"/_test/items/{item}?q={query}",
            content=json.dumps({"field": body}),
            headers={"Authorization": f"Bearer {auth}", "Content-Type": "application/json"},
        )
    assert response.status_code == 200

    out = buffer.getvalue()
    for secret in (query, body, auth, item):
        assert secret not in out

    entries = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    completed = [e for e in entries if e.get("event") == "request_completed"]
    assert len(completed) == 1
    entry = completed[0]
    assert entry["method"] == "POST"
    assert entry["route"] == "/_test/items/{item_id}"
    assert entry["status"] == 200
    assert isinstance(entry["duration_ms"], int | float)
    assert entry["duration_ms"] >= 0
