"""Property 4: Request ID resolution.

**Validates: Requirements 6.10**
"""

from __future__ import annotations

import uuid

from hypothesis import given, settings
from hypothesis import strategies as st
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.core.request_id import REQUEST_ID_HEADER, RequestIdMiddleware, resolve_request_id


async def _ping(request: Request) -> PlainTextResponse:
    return PlainTextResponse(request.scope["state"]["request_id"])


_app = Starlette(routes=[Route("/ping", _ping)])
_app.add_middleware(RequestIdMiddleware)

# Visible ASCII only, so the value is a legal HTTP header value.
_header_text = st.text(alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E), max_size=64)


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


@given(value=st.uuids())
def test_valid_uuid_is_returned_in_canonical_form(value: uuid.UUID) -> None:
    for text in (str(value), str(value).upper(), value.hex, f"{{{value}}}", value.urn):
        assert resolve_request_id(text) == str(value)


@given(value=st.text(max_size=64) | st.none())
def test_any_input_resolves_to_valid_uuid(value: str | None) -> None:
    result = resolve_request_id(value)
    assert str(uuid.UUID(result)) == result
    if value is not None and _is_uuid(value):
        assert result == str(uuid.UUID(value))


@given(value=st.text(max_size=64).filter(lambda s: not _is_uuid(s)))
def test_unparseable_input_gets_a_fresh_uuid(value: str) -> None:
    first = resolve_request_id(value)
    second = resolve_request_id(value)
    assert _is_uuid(first)
    assert first != value
    assert first != second


@settings(max_examples=50, deadline=None)
@given(value=_header_text)
def test_response_header_is_always_a_valid_uuid(value: str) -> None:
    with TestClient(_app) as client:
        response = client.get("/ping", headers={REQUEST_ID_HEADER: value})
    header = response.headers[REQUEST_ID_HEADER]
    assert str(uuid.UUID(header)) == header
    assert response.text == header
    if _is_uuid(value):
        assert header == str(uuid.UUID(value))
