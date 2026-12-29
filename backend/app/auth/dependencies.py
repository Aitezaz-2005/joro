"""Authentication, rate-limit, and body-parsing dependencies.

Order on a protected route: ``rate_limit`` (depends on ``get_identity``), then
``authenticated`` (profile under RLS), then ``parsed_body``. A missing or invalid
token returns the uniform 401 before any counter is touched or body is read.

Wiring expected on ``app.state`` (set in the app factory): ``token_verifier``,
``counter_store``, ``settings``, and ``session_factory``.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import structlog
from fastapi import Depends, Header, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import AuthContext, Identity, TokenClaims
from app.auth.verifier import TokenRejected
from app.core.errors import AppError
from app.core.request_id import request_id_var
from app.db.rls import get_rls_session as _open_rls_session
from app.profiles.service import ProfileService
from app.ratelimit.limiter import evaluate_window

_log = structlog.get_logger("app.auth")

PUBLIC_ROUTES: frozenset[str] = frozenset(
    {"/health/live", "/health/ready", "/docs", "/redoc", "/openapi.json"}
)

PUBLIC_ROUTE_PREFIXES: tuple[str, ...] = ("/api/v1/public",)

MAX_BODY_BYTES = 4 * 1024
_BEARER_PREFIX = "Bearer "


def _request_id(request: Request) -> str:
    state: Any = request.scope.get("state")
    if isinstance(state, dict):
        value = state.get("request_id")
        if isinstance(value, str):
            return value
    return request_id_var.get() or ""


def _unauthenticated(request: Request, category: str) -> AppError:
    # Log the category and request ID only. Never the header or token.
    _log.warning("auth_rejected", category=category, request_id=_request_id(request))
    return AppError(
        401,
        "unauthenticated",
        "Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_identity(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> TokenClaims:
    """Verify the bearer token. Every failure yields the same 401."""
    if authorization is None:
        raise _unauthenticated(request, "missing_header")
    if not authorization.startswith(_BEARER_PREFIX):
        raise _unauthenticated(request, "bad_scheme")
    token = authorization[len(_BEARER_PREFIX) :]
    if not token or any(ch.isspace() for ch in token):
        raise _unauthenticated(request, "malformed_header")
    try:
        claims: TokenClaims = await request.app.state.token_verifier.verify(token)
    except TokenRejected as exc:
        raise _unauthenticated(request, exc.category) from None
    except Exception:
        raise _unauthenticated(request, "verifier_error") from None
    return claims


def rate_limit(
    name: str,
    kind: Literal["read", "write", "scan"] = "write",
) -> Callable[..., Awaitable[None]]:
    """Build a dependency that counts one hit for ``name`` and rejects over the limit.

    ``kind`` selects ``RATE_LIMIT_READ_PER_MINUTE``, ``RATE_LIMIT_WRITE_PER_MINUTE`` or
    ``RATE_LIMIT_SCAN_PER_MINUTE``.
    """

    async def _dependency(
        request: Request,
        claims: Annotated[TokenClaims, Depends(get_identity)],
    ) -> None:
        settings = request.app.state.settings
        limit: int = {
            "read": settings.RATE_LIMIT_READ_PER_MINUTE,
            "write": settings.RATE_LIMIT_WRITE_PER_MINUTE,
            "scan": settings.RATE_LIMIT_SCAN_PER_MINUTE,
        }[kind]
        try:
            count, window_start, store_now = await request.app.state.counter_store.hit(
                claims.user_id, name, datetime.now(UTC)
            )
        except Exception:
            _log.error("rate_limit_store_failed", route=name, request_id=_request_id(request))
            raise AppError(503, "service_unavailable", "Service is not ready.") from None
        decision = evaluate_window(count, limit, window_start, store_now)
        if not decision.allowed:
            raise AppError(
                429,
                "rate_limited",
                "Too many requests.",
                headers={"Retry-After": str(decision.retry_after_s)},
            )

    return _dependency


async def get_rls_session(
    request: Request,
    claims: Annotated[TokenClaims, Depends(get_identity)],
) -> AsyncIterator[AsyncSession]:
    """Request-scoped RLS session for the verified user."""
    async for session in _open_rls_session(request, claims):
        yield session


async def authenticated(
    request: Request,
    claims: Annotated[TokenClaims, Depends(get_identity)],
    session: Annotated[AsyncSession, Depends(get_rls_session)],
) -> AuthContext:
    """Ensure the profile exists, reject disabled accounts, and build the context."""
    profile = await ProfileService().ensure_and_load(session, claims)
    if profile.status == "disabled":
        _log.warning("account_disabled", request_id=_request_id(request))
        raise AppError(403, "account_disabled", "Account is disabled.")
    identity = Identity(
        user_id=claims.user_id,
        email=claims.email,
        email_verified=profile.email_verified,
    )
    return AuthContext(identity=identity, profile=profile)


ACCESS_KIND_ATTR = "__access_kind__"


def mark_access_kind[FuncT: Callable[..., Any]](kind: str) -> Callable[[FuncT], FuncT]:
    """Tag a dependency with its access kind (D-7) for route-table tests."""

    def _mark(func: FuncT) -> FuncT:
        setattr(func, ACCESS_KIND_ATTR, kind)
        return func

    return _mark


setattr(authenticated, ACCESS_KIND_ATTR, "authenticated")


@mark_access_kind("public")
async def public_route() -> None:
    """No-op marker dependency declaring a route as public."""


def parsed_body[ModelT: BaseModel](
    model: type[ModelT],
    after: Callable[..., Any] = authenticated,
    max_bytes: int = MAX_BODY_BYTES,
) -> Callable[..., Awaitable[ModelT]]:
    """Build a dependency that reads and validates the JSON body.

    ``after`` is the access dependency that must succeed before the body is read.
    It defaults to ``authenticated``. FastAPI caches it per request, so a route that
    already declares the same dependency does not run it twice.
    """

    async def _dependency(
        request: Request,
        _ctx: Annotated[Any, Depends(after)],
    ) -> ModelT:
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_bytes:
            raise AppError(413, "payload_too_large", "Payload too large.")
        raw = await request.body()
        if len(raw) > max_bytes:
            raise AppError(413, "payload_too_large", "Payload too large.")
        try:
            data = json.loads(raw)
        except ValueError:
            raise RequestValidationError(
                [{"type": "json_invalid", "loc": ("body",), "msg": "Invalid JSON."}]
            ) from None
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            errors = [
                {**err, "loc": ("body", *err["loc"])}
                for err in exc.errors(include_url=False, include_context=False, include_input=False)
            ]
            raise RequestValidationError(errors) from None

    return _dependency
