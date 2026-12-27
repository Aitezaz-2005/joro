"""Property 5: CORS origin echo.

**Validates: Requirements 8.1, 8.3, 8.4**
"""

from __future__ import annotations

import asyncio

import httpx
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import VALID_ENV, make_session_factory

_hosts = st.from_regex(r"[a-z][a-z0-9]{0,10}(\.[a-z][a-z0-9]{0,10}){0,2}", fullmatch=True)
_origins = st.builds(
    lambda scheme, host, port: f"{scheme}://{host}" + (f":{port}" if port else ""),
    st.sampled_from(["http", "https"]),
    _hosts,
    st.one_of(st.none(), st.integers(min_value=1, max_value=65535)),
)


async def _get_allow_origin(allowed: list[str], origin: str) -> tuple[bool, str | None]:
    env = {**VALID_ENV, "ALLOWED_ORIGINS": ",".join(allowed)}
    app = create_app(load_settings(env), session_factory=make_session_factory())  # type: ignore[arg-type]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health/live", headers={"Origin": origin})
    return response.status_code == 200, response.headers.get("access-control-allow-origin")


@settings(max_examples=50, deadline=None)
@given(
    allowed=st.lists(_origins, min_size=1, max_size=5, unique=True), other=_origins, pick=st.data()
)
def test_allow_origin_echoes_only_listed_origins(
    allowed: list[str], other: str, pick: st.DataObject
) -> None:
    listed = pick.draw(st.sampled_from(allowed))
    ok, header = asyncio.run(_get_allow_origin(allowed, listed))
    assert ok
    assert header == listed

    ok, header = asyncio.run(_get_allow_origin(allowed, other))
    assert ok
    assert header == (other if other in allowed else None)
    assert header != "*"
