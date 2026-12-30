"""Application factory."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.attendance import router as attendance_router
from app.api.dashboard import router as dashboard_router
from app.api.events import router as events_router
from app.api.health import router as health_router
from app.api.invitations import router as invitations_router
from app.api.me import router as me_router
from app.api.memberships import router as memberships_router
from app.api.organizations import router as organizations_router
from app.api.platform import router as platform_router
from app.api.public import router as public_router
from app.api.registrations import router as registrations_router
from app.api.roles import router as roles_router
from app.auth.verifier import JwksCache, TokenVerifier, fetch_jwks, jwks_url
from app.core.cors import add_cors
from app.core.errors import _unhandled_handler, register_error_handlers
from app.core.logging import AccessLogMiddleware, configure_logging
from app.core.request_id import RequestIdMiddleware
from app.core.settings import Environment, Settings
from app.db.engine import build_engine, build_session_factory
from app.profiles.service import ProfileNotFoundError
from app.ratelimit.limiter import CounterStore, PostgresCounterStore
from app.ratelimit.public import PostgresPublicCounterStore, PublicCounterStore


def create_app(
    settings: Settings,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    token_verifier: TokenVerifier | None = None,
    counter_store: CounterStore | None = None,
    public_counter_store: PublicCounterStore | None = None,
) -> FastAPI:
    """Build the FastAPI app. An injected session factory skips engine creation.

    An injected token verifier or counter store replaces the default one (for tests).
    """
    configure_logging(settings)
    store_override = counter_store
    public_store_override = public_counter_store

    def _wire_counter_store(app: FastAPI, factory: async_sessionmaker[AsyncSession]) -> None:
        app.state.counter_store = store_override or PostgresCounterStore(factory)
        app.state.public_counter_store = public_store_override or PostgresPublicCounterStore(
            factory
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if session_factory is not None:
            app.state.session_factory = session_factory
            _wire_counter_store(app, session_factory)
            yield
            return
        engine = build_engine(settings)
        app.state.session_factory = build_session_factory(engine)
        _wire_counter_store(app, app.state.session_factory)
        try:
            yield
        finally:
            await engine.dispose()

    docs_enabled = settings.ENVIRONMENT is not Environment.PRODUCTION
    app = FastAPI(
        title="Joro API",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = settings
    app.state.token_verifier = token_verifier or TokenVerifier(
        settings,
        JwksCache(jwks_url(settings.SUPABASE_URL), fetch_jwks, time.time),
    )
    if session_factory is not None:
        # Set eagerly so requests work even when the lifespan is not run.
        app.state.session_factory = session_factory
        _wire_counter_store(app, session_factory)

    register_error_handlers(app)
    app.add_exception_handler(ProfileNotFoundError, _unhandled_handler)
    app.include_router(health_router)
    app.include_router(me_router, prefix="/api/v1")
    app.include_router(organizations_router, prefix="/api/v1")
    app.include_router(memberships_router, prefix="/api/v1")
    app.include_router(roles_router, prefix="/api/v1")
    app.include_router(invitations_router, prefix="/api/v1")
    app.include_router(platform_router, prefix="/api/v1")
    app.include_router(events_router, prefix="/api/v1")
    app.include_router(registrations_router, prefix="/api/v1")
    app.include_router(attendance_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")
    app.include_router(public_router, prefix="/api/v1")

    # Last added is outermost: AccessLog (inner), RequestId, CORS (outer).
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestIdMiddleware)
    add_cors(app, settings)
    return app
