"""Route-table and source tests for organization tenancy (no database).

Spec 04-organization-tenancy, task 7.5.
Requirements: 4.5, 6.6, 6.7, 10.11, 11.6, 15.11.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute

from app.auth.dependencies import ACCESS_KIND_ATTR, PUBLIC_ROUTE_PREFIXES, PUBLIC_ROUTES
from app.organizations.repository import OrganizationRepository
from app.organizations.schemas import (
    DecisionRequest,
    OrganizationCreate,
    OrganizationUpdate,
    OwnershipTransfer,
)
from tests.support_me import build_app, make_settings

APP_DIR = Path(__file__).resolve().parents[2] / "app"
KINDS = {
    "authenticated",
    "member",
    "operational_member",
    "owner",
    "permission",
    "platform_admin",
    "public",
}


def _routes() -> list[Any]:
    """Every API route with its final path and dependant.

    Newer FastAPI versions keep included routers lazy (``_IncludedRouter``) and expose the
    flattened routes through ``effective_route_contexts()``. Both shapes expose ``.path``,
    ``.methods``, and ``.dependant``.
    """
    app = build_app(make_settings(), object())
    found: list[Any] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            found.append(route)
        elif hasattr(route, "effective_route_contexts"):
            found.extend(c for c in route.effective_route_contexts() if hasattr(c, "dependant"))
    return found


def _direct_kinds(route: Any) -> list[str]:
    kinds: list[str] = []
    for dep in route.dependant.dependencies:
        kind = getattr(dep.call, ACCESS_KIND_ATTR, None)
        if kind is not None:
            kinds.append(kind)
    return kinds


def test_every_api_route_has_exactly_one_direct_access_kind() -> None:
    api_routes = [r for r in _routes() if r.path.startswith("/api/v1")]
    assert len(api_routes) >= 12
    for route in api_routes:
        kinds = _direct_kinds(route)
        assert len(kinds) == 1, f"{sorted(route.methods)} {route.path}: {kinds}"
        assert kinds[0] in KINDS


_ORG = "/api/v1/organizations/{organization_id}"
_EV = _ORG + "/events/{event_id}"
# Spec 06-events-registration-attendance, task 7.5: (method, path) -> access kind.
# Registration and attendance-summary routes use operational_member and check the
# permission inside the database function. The reversal route returns 204 (the design
# said 200; the implemented status is 204).
_EVENT_ROUTES: dict[tuple[str, str], str] = {
    ("GET", _ORG + "/events"): "operational_member",
    ("POST", _ORG + "/events"): "permission",
    ("GET", _EV): "operational_member",
    ("PATCH", _EV): "permission",
    ("POST", _EV + "/publish"): "permission",
    ("POST", _EV + "/cancel"): "permission",
    ("POST", _EV + "/complete"): "permission",
    ("POST", _EV + "/archive"): "permission",
    ("POST", _EV + "/ticket-types"): "permission",
    ("PATCH", _EV + "/ticket-types/{ticket_type_id}"): "permission",
    ("POST", _EV + "/registrations"): "operational_member",
    ("GET", _EV + "/registrations"): "operational_member",
    ("POST", _ORG + "/registrations/{registration_id}/cancel"): "operational_member",
    ("POST", _ORG + "/registrations/{registration_id}/ticket"): "operational_member",
    ("POST", _EV + "/check-ins"): "permission",
    ("POST", _EV + "/check-ins/manual"): "permission",
    ("GET", _EV + "/attendance"): "operational_member",
    ("POST", _ORG + "/check-ins/{check_in_id}/reversal"): "permission",
    ("GET", "/api/v1/me/registrations"): "authenticated",
    ("GET", "/api/v1/public/organizations/{slug}/events"): "public",
    ("GET", "/api/v1/public/organizations/{slug}/events/{event_id}"): "public",
    # Spec 09-core-flow-live.
    ("GET", _ORG + "/dashboard"): "operational_member",
    ("GET", _EV + "/registrations/export"): "operational_member",
    ("GET", "/api/v1/public/events"): "public",
    ("POST", "/api/v1/public/organizations/{slug}/events/{event_id}/registrations"): "public",
    ("POST", "/api/v1/public/registrations/{registration_id}/cancel"): "public",
    ("POST", "/api/v1/public/tickets/lookup"): "public",
}


def test_event_routes_are_wired_with_exactly_one_listed_access_kind() -> None:
    actual: dict[tuple[str, str], list[str]] = {}
    for route in _routes():
        for method in route.methods:
            if (method, route.path) in _EVENT_ROUTES:
                actual[(method, route.path)] = _direct_kinds(route)
    assert set(actual) == set(_EVENT_ROUTES), set(_EVENT_ROUTES) ^ set(actual)
    for key, kinds in actual.items():
        assert kinds == [_EVENT_ROUTES[key]], (key, kinds)


def test_public_write_routes_take_no_token_in_the_url() -> None:
    """Spec 09: ticket tokens travel in the body only, never in a path or query."""
    for route in _routes():
        if not route.path.startswith("/api/v1/public"):
            continue
        names = [p.name for p in route.dependant.path_params + route.dependant.query_params]
        assert not any("token" in n.lower() for n in names), (route.path, names)


def test_reversal_route_returns_204() -> None:
    route = next(r for r in _routes() if r.path.endswith("/check-ins/{check_in_id}/reversal"))
    assert route.status_code == 204


def test_routes_outside_the_api_prefix_are_the_listed_public_ones() -> None:
    for route in _routes():
        if not route.path.startswith("/api/v1"):
            assert route.path in PUBLIC_ROUTES, route.path


def test_public_prefix_is_listed_and_public_routes_are_marked_public() -> None:
    assert "/api/v1/public" in PUBLIC_ROUTE_PREFIXES
    public = [r for r in _routes() if r.path.startswith("/api/v1/public")]
    assert {r.path for r in public} == {
        "/api/v1/public/organizations",
        "/api/v1/public/organizations/{slug}",
        "/api/v1/public/organizations/{slug}/events",
        "/api/v1/public/organizations/{slug}/events/{event_id}",
        # Spec 09-core-flow-live.
        "/api/v1/public/events",
        "/api/v1/public/organizations/{slug}/events/{event_id}/registrations",
        "/api/v1/public/registrations/{registration_id}/cancel",
        "/api/v1/public/tickets/lookup",
    }
    assert all(_direct_kinds(r) == ["public"] for r in public)
    # No other route is public.
    for route in _routes():
        if not route.path.startswith("/api/v1/public") and route.path.startswith("/api/v1"):
            assert "public" not in _direct_kinds(route), route.path


def test_platform_routes_use_the_platform_admin_kind_only() -> None:
    platform = [r for r in _routes() if r.path.startswith("/api/v1/platform")]
    assert len(platform) == 2
    assert all(_direct_kinds(r) == ["platform_admin"] for r in platform)


def test_organization_scoped_routes_take_the_id_from_the_path_only() -> None:
    for route in _routes():
        if "{organization_id}" not in route.path:
            continue
        names = [p.name for p in route.dependant.path_params]
        assert "organization_id" in names
        # No header, query, or cookie parameter named like a tenant identifier.
        for param in route.dependant.query_params + route.dependant.header_params:
            assert "organization" not in param.name.lower(), (route.path, param.name)
        for param in route.dependant.cookie_params:
            assert "organization" not in param.name.lower()


def test_no_request_schema_accepts_slug_or_admin_flag_on_edits() -> None:
    assert set(OrganizationUpdate.model_fields) == {"name", "description"}
    assert set(DecisionRequest.model_fields) == {"decision", "reason"}
    assert set(OwnershipTransfer.model_fields) == {"new_owner_user_id"}
    assert set(OrganizationCreate.model_fields) == {
        "name",
        "slug",
        "category_id",
        "description",
        "currency",
    }
    for model in (OrganizationCreate, OrganizationUpdate, DecisionRequest, OwnershipTransfer):
        assert model.model_config.get("extra") == "forbid"
        assert "is_platform_admin" not in model.model_fields


_UPDATE_SET = re.compile(
    r"UPDATE\s+(?:public\.)?(\w+)\s+SET\b(.*?)(?:\bWHERE\b|\"\"\"|\")", re.S | re.I
)


def test_no_sql_writes_slug_or_is_platform_admin() -> None:
    found = 0
    for path in APP_DIR.rglob("*.py"):
        for table, assignments in _UPDATE_SET.findall(path.read_text(encoding="utf-8")):
            found += 1
            assert not re.search(r"\bslug\s*=", assignments), (path.name, table)
            assert not re.search(r"\bis_platform_admin\s*=", assignments), (path.name, table)
            assert not re.search(r"\bis_owner\s*=", assignments), (path.name, table)
    assert found >= 3  # settings, decision, and the profile updates were actually scanned


_TENANT_EXEMPT = {
    # Global reference data, no tenant rows.
    "list_active_categories": "categories are global",
    "get_active_category": "categories are global",
    # Scoped to the verified caller through app.current_user_id() under RLS.
    "list_my_organizations": "caller scoped",
    "is_platform_admin": "caller scoped",
    "lock_creator": "caller scoped",
    "count_pending_for_creator": "caller scoped",
    "set_constraints_immediate": "no row access",
    # Platform administrator list and the public view are cross-organization by definition.
    "list_platform": "platform administrator only",
    "list_public": "public view of approved organizations",
    "get_public": "public view of approved organizations",
}


def test_every_tenant_repository_method_takes_organization_id() -> None:
    methods = {
        name: fn
        for name, fn in inspect.getmembers(OrganizationRepository, inspect.isfunction)
        if not name.startswith("_")
    }
    assert set(_TENANT_EXEMPT) <= set(methods), "stale exemption"
    for name, fn in methods.items():
        if name in _TENANT_EXEMPT:
            continue
        assert "organization_id" in inspect.signature(fn).parameters, name


def test_no_service_role_or_bypassrls_in_application_source() -> None:
    pattern = re.compile(r"service_role|BYPASSRLS|SERVICE_ROLE", re.I)
    for path in APP_DIR.rglob("*.py"):
        assert not pattern.search(path.read_text(encoding="utf-8")), path.name


def test_session_role_is_the_limited_role() -> None:
    source = (APP_DIR / "db" / "rls.py").read_text(encoding="utf-8")
    assert source.count("SET LOCAL ROLE app_authenticated") == 2  # authenticated and public
