"""In-process ASGI tests for the health routes, error envelopes, CORS, and routing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel
from starlette.routing import Route

from app.core.errors import AppError
from app.core.settings import load_settings
from app.factory import create_app
from tests.conftest import FakeSession, make_session_factory

HEALTH_PATHS = {"/health/live", "/health/ready"}
ME_PATHS = {"/api/v1/me", "/api/v1/me/deactivation-request"}
ORG_PATHS = {
    "/api/v1/organizations",
    "/api/v1/organization-categories",
    "/api/v1/me/organizations",
    "/api/v1/organizations/{organization_id}",
    "/api/v1/organizations/{organization_id}/ownership-transfer",
    "/api/v1/platform/organizations",
    "/api/v1/platform/organizations/{organization_id}/decision",
    "/api/v1/public/organizations",
    "/api/v1/public/organizations/{slug}",
}
RBAC_PATHS = {
    "/api/v1/permissions",
    "/api/v1/membership-applications",
    "/api/v1/me/membership-applications",
    "/api/v1/invitations/accept",
    "/api/v1/organizations/{organization_id}/me/permissions",
    "/api/v1/organizations/{organization_id}/directory",
    "/api/v1/organizations/{organization_id}/memberships",
    "/api/v1/organizations/{organization_id}/memberships/{membership_id}/decision",
    "/api/v1/organizations/{organization_id}/memberships/me/leave",
    "/api/v1/organizations/{organization_id}/memberships/{membership_id}/roles",
    "/api/v1/organizations/{organization_id}/roles",
    "/api/v1/organizations/{organization_id}/roles/{role_id}",
    "/api/v1/organizations/{organization_id}/invitations",
    "/api/v1/organizations/{organization_id}/invitations/{invitation_id}/revoke",
}
_ORG_ROOT = "/api/v1/organizations/{organization_id}"
EVENT_PATHS = {
    "/api/v1/me/registrations",
    "/api/v1/public/organizations/{slug}/events",
    "/api/v1/public/organizations/{slug}/events/{event_id}",
    _ORG_ROOT + "/events",
    _ORG_ROOT + "/events/{event_id}",
    _ORG_ROOT + "/events/{event_id}/publish",
    _ORG_ROOT + "/events/{event_id}/cancel",
    _ORG_ROOT + "/events/{event_id}/complete",
    _ORG_ROOT + "/events/{event_id}/archive",
    _ORG_ROOT + "/events/{event_id}/ticket-types",
    _ORG_ROOT + "/events/{event_id}/ticket-types/{ticket_type_id}",
    _ORG_ROOT + "/events/{event_id}/registrations",
    _ORG_ROOT + "/registrations/{registration_id}/cancel",
    _ORG_ROOT + "/registrations/{registration_id}/ticket",
    _ORG_ROOT + "/events/{event_id}/check-ins",
    _ORG_ROOT + "/events/{event_id}/check-ins/manual",
    _ORG_ROOT + "/events/{event_id}/attendance",
    _ORG_ROOT + "/check-ins/{check_in_id}/reversal",
}
# Spec 09-core-flow-live.
CORE_FLOW_PATHS = {
    "/api/v1/public/events",
    "/api/v1/public/organizations/{slug}/events/{event_id}/registrations",
    "/api/v1/public/registrations/{registration_id}/cancel",
    "/api/v1/public/tickets/lookup",
    _ORG_ROOT + "/dashboard",
    _ORG_ROOT + "/events/{event_id}/registrations/export",
}
API_PATHS = ME_PATHS | ORG_PATHS | RBAC_PATHS | EVENT_PATHS | CORE_FLOW_PATHS
DOC_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
ORIGIN = "http://localhost:5173"


def build(
    valid_env: dict[str, str],
    factory: Callable[[], FakeSession] | None = None,
    **env: str,
) -> FastAPI:
    settings = load_settings({**valid_env, **env})
    return create_app(settings, session_factory=factory or make_session_factory())  # type: ignore[arg-type]


def client_for(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def assert_envelope(response: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status
    body: dict[str, Any] = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["request_id"] == response.headers["x-request-id"]
    return body


def effective_paths(app: FastAPI) -> set[str]:
    """Paths served by the app, independent of how FastAPI stores included routers.

    Newer FastAPI versions keep an included router as one lazy entry in `app.routes`,
    so the health routes are not listed individually there. The OpenAPI schema lists
    API routes publicly; plain routes (docs) are read from `app.routes`.
    """
    paths = {r.path for r in app.routes if isinstance(r, Route)}
    paths |= set(app.openapi()["paths"])
    return paths


async def test_liveness_makes_no_database_call(valid_env: dict[str, str]) -> None:
    factory = make_session_factory()
    async with client_for(build(valid_env, factory)) as client:
        response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert factory.sessions == []  # type: ignore[attr-defined]


async def test_readiness_ok_with_fake_session(valid_env: dict[str, str]) -> None:
    factory = make_session_factory()
    async with client_for(build(valid_env, factory)) as client:
        response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert len(factory.sessions[0].executed) == 1  # type: ignore[attr-defined]


async def test_readiness_503_when_session_raises(valid_env: dict[str, str]) -> None:
    factory = make_session_factory(error=RuntimeError("secret-db-detail"))
    async with client_for(build(valid_env, factory)) as client:
        response = await client.get("/health/ready")
    assert_envelope(response, 503, "service_unavailable")
    assert "secret-db-detail" not in response.text


async def test_readiness_503_on_timeout(
    valid_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.health.READINESS_TIMEOUT_SECONDS", 0.05)
    factory = make_session_factory(delay=1.0)
    async with client_for(build(valid_env, factory)) as client:
        response = await client.get("/health/ready")
    assert_envelope(response, 503, "service_unavailable")


async def test_routes_work_and_unknown_paths_404(valid_env: dict[str, str]) -> None:
    """Real routing check: both health paths resolve, others do not."""
    async with client_for(build(valid_env)) as client:
        assert (await client.get("/health/live")).status_code == 200
        assert (await client.get("/health/ready")).status_code == 200
        assert (await client.get("/api/v1/anything")).status_code == 404


async def test_route_table_has_only_expected_paths(valid_env: dict[str, str]) -> None:
    paths = effective_paths(build(valid_env))
    assert paths == HEALTH_PATHS | API_PATHS | DOC_PATHS
    assert set(build(valid_env).openapi()["paths"]) == HEALTH_PATHS | API_PATHS


async def test_route_table_in_production_has_only_health(valid_env: dict[str, str]) -> None:
    app = build(valid_env, ENVIRONMENT="production", ALLOWED_ORIGINS="https://example.com")
    plain = {r.path for r in app.routes if isinstance(r, Route)}
    assert plain == set()
    assert app.openapi_url is None


async def test_404_envelope(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.get("/nope")
    assert_envelope(response, 404, "not_found")


async def test_405_envelope_keeps_allow_header(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.post("/health/live")
    assert_envelope(response, 405, "method_not_allowed")
    assert "GET" in response.headers["allow"]


async def test_422_envelope_omits_input(valid_env: dict[str, str]) -> None:
    class Payload(BaseModel):
        count: int

    app = build(valid_env)

    @app.post("/_test/echo")
    async def echo(payload: Payload) -> dict[str, int]:
        return {"count": payload.count}

    async with client_for(app) as client:
        response = await client.post("/_test/echo", json={"count": "marker-not-an-int"})
    body = assert_envelope(response, 422, "validation_error")
    assert body["error"]["details"]
    for detail in body["error"]["details"]:
        assert set(detail) == {"loc", "msg"}
    assert "marker-not-an-int" not in response.text


async def test_500_envelope_hides_exception(valid_env: dict[str, str]) -> None:
    app = build(valid_env)

    @app.get("/_test/boom")
    async def boom() -> None:
        raise ValueError("internal-secret-marker")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/_test/boom")
    assert_envelope(response, 500, "internal_error")
    assert "internal-secret-marker" not in response.text


async def test_app_error_envelope(valid_env: dict[str, str]) -> None:
    app = build(valid_env)

    @app.get("/_test/conflict")
    async def conflict() -> None:
        raise AppError(409, "conflict", "Request conflicts with current state.")

    async with client_for(app) as client:
        response = await client.get("/_test/conflict")
    assert_envelope(response, 409, "conflict")


@pytest.mark.parametrize("path", sorted(DOC_PATHS))
async def test_docs_routes_404_in_production(valid_env: dict[str, str], path: str) -> None:
    app = build(valid_env, ENVIRONMENT="production", ALLOWED_ORIGINS="https://example.com")
    async with client_for(app) as client:
        response = await client.get(path)
    assert_envelope(response, 404, "not_found")


async def test_docs_available_outside_production(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        assert (await client.get("/openapi.json")).status_code == 200


async def test_lifespan_startup_and_shutdown(valid_env: dict[str, str]) -> None:
    """Drive the ASGI lifespan protocol by hand with the real engine (no connection made)."""
    settings = load_settings(valid_env)
    app = create_app(settings)
    to_app: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    from_app: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    asgi_app: Any = app
    task = asyncio.create_task(
        asgi_app({"type": "lifespan", "asgi": {"version": "3.0"}}, to_app.get, from_app.put)
    )
    await to_app.put({"type": "lifespan.startup"})
    assert (await asyncio.wait_for(from_app.get(), 5))["type"] == "lifespan.startup.complete"
    assert app.state.session_factory is not None
    await to_app.put({"type": "lifespan.shutdown"})
    assert (await asyncio.wait_for(from_app.get(), 5))["type"] == "lifespan.shutdown.complete"
    await asyncio.wait_for(task, 5)


async def test_cors_simple_request_echoes_allowed_origin(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.get("/health/live", headers={"Origin": ORIGIN})
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in response.headers
    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()


async def test_cors_disallowed_origin_gets_no_header(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.get("/health/live", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers


async def test_cors_preflight(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.options(
            "/health/live",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "Authorization, Content-Type, X-Request-ID",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    methods = {m.strip() for m in response.headers["access-control-allow-methods"].split(",")}
    assert methods == {"GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"}
    allowed = response.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "content-type", "x-request-id"):
        assert header in allowed


async def test_cors_preflight_allows_authorization_without_credentials(
    valid_env: dict[str, str],
) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.options(
            "/health/live",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in response.headers


async def test_cors_exposes_retry_after(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.get("/health/live", headers={"Origin": ORIGIN})
    assert "retry-after" in response.headers["access-control-expose-headers"].lower()


async def test_app_error_headers_pass_through(valid_env: dict[str, str]) -> None:
    app = build(valid_env)

    @app.get("/_test/limited")
    async def limited() -> None:
        raise AppError(429, "rate_limited", "Too many requests.", headers={"Retry-After": "7"})

    async with client_for(app) as client:
        response = await client.get("/_test/limited")
    assert_envelope(response, 429, "rate_limited")
    assert response.headers["retry-after"] == "7"


async def test_cors_preflight_rejects_unlisted_method(valid_env: dict[str, str]) -> None:
    async with client_for(build(valid_env)) as client:
        response = await client.options(
            "/health/live",
            headers={"Origin": ORIGIN, "Access-Control-Request-Method": "TRACE"},
        )
    assert response.status_code == 400


async def test_access_log_fields(
    valid_env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    app = build(valid_env)  # configures logging against the captured stdout
    capsys.readouterr()
    async with client_for(app) as client:
        response = await client.get("/health/live?token=query-secret")
    out = capsys.readouterr().out
    entries = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    entry = next(e for e in entries if e["event"] == "request_completed")
    assert entry["level"] == "info"
    assert entry["timestamp"].endswith("Z") or entry["timestamp"].endswith("+00:00")
    assert entry["request_id"] == response.headers["x-request-id"]
    assert entry["method"] == "GET"
    assert entry["status"] == 200
    assert "query-secret" not in out
