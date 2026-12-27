"""Property 6: Every error response is a valid envelope with the request ID.

**Validates: Requirements 9.1, 9.3, 9.6, 9.8**
"""

from __future__ import annotations

import re
import string

from fastapi import FastAPI
from hypothesis import given, settings
from hypothesis import strategies as st
from starlette.testclient import TestClient

from app.core.errors import STATUS_CODE_MAP, AppError, ErrorEnvelope
from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, make_session_factory

STATUSES = sorted(STATUS_CODE_MAP)
SNAKE_CASE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")


def _build() -> FastAPI:
    app = create_app(
        load_settings(dict(VALID_ENV)),
        session_factory=make_session_factory(),  # type: ignore[arg-type]
    )

    @app.get("/_test/error/{status}")
    async def raise_app_error(status: int) -> None:
        raise AppError(status, STATUS_CODE_MAP[status], "Test error.")

    @app.get("/_test/boom")
    async def boom() -> None:
        raise ValueError("internal-secret-marker")

    return app


_app = _build()


def _assert_valid_envelope(response_headers: dict[str, str], body: object) -> ErrorEnvelope:
    envelope = ErrorEnvelope.model_validate(body)
    assert SNAKE_CASE.match(envelope.error.code)
    assert envelope.error.request_id
    assert envelope.error.request_id == response_headers["x-request-id"]
    return envelope


@settings(max_examples=50, deadline=None)
@given(status=st.sampled_from(STATUSES))
def test_app_error_yields_valid_envelope(status: int) -> None:
    with TestClient(_app, raise_server_exceptions=False) as client:
        response = client.get(f"/_test/error/{status}")
    assert response.status_code == status
    envelope = _assert_valid_envelope(dict(response.headers), response.json())
    assert envelope.error.code == STATUS_CODE_MAP[status]


_segment = st.text(alphabet=string.ascii_lowercase + string.digits + "-_", min_size=1, max_size=12)


@settings(max_examples=50, deadline=None)
@given(segments=st.lists(_segment, min_size=1, max_size=4))
def test_unknown_path_is_not_found_envelope(segments: list[str]) -> None:
    path = "/unknown/" + "/".join(segments)
    with TestClient(_app, raise_server_exceptions=False) as client:
        response = client.get(path)
    assert response.status_code == 404
    envelope = _assert_valid_envelope(dict(response.headers), response.json())
    assert envelope.error.code == "not_found"


@settings(max_examples=50, deadline=None)
@given(
    method=st.sampled_from(["POST", "PUT", "PATCH", "DELETE"]),
    path=st.sampled_from(["/health/live", "/health/ready"]),
)
def test_wrong_method_is_method_not_allowed_envelope(method: str, path: str) -> None:
    with TestClient(_app, raise_server_exceptions=False) as client:
        response = client.request(method, path)
    assert response.status_code == 405
    envelope = _assert_valid_envelope(dict(response.headers), response.json())
    assert envelope.error.code == "method_not_allowed"


@settings(max_examples=20, deadline=None)
@given(request_id=st.uuids())
def test_unhandled_exception_envelope_carries_request_id(request_id: object) -> None:
    with TestClient(_app, raise_server_exceptions=False) as client:
        response = client.get("/_test/boom", headers={"X-Request-ID": str(request_id)})
    assert response.status_code == 500
    envelope = _assert_valid_envelope(dict(response.headers), response.json())
    assert envelope.error.code == "internal_error"
    assert envelope.error.request_id == str(request_id)
    assert "internal-secret-marker" not in response.text
