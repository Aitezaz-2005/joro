"""Async engine and session factory construction. Creating an engine never connects."""

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.settings import Settings


def build_engine(settings: Settings) -> AsyncEngine:
    """Build the async engine with prepared statement caches disabled (ADR-004).

    asyncpg's own cache is disabled through connect_args. SQLAlchemy's asyncpg
    dialect reads its cache size from the URL query, so it is set there.
    """
    url = make_url(settings.DATABASE_URL.get_secret_value()).update_query_pairs(
        [("prepared_statement_cache_size", "0")]
    )
    return create_async_engine(
        url,
        pool_pre_ping=True,
        connect_args={"statement_cache_size": 0},
    )


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Build a session factory bound to the engine."""
    return async_sessionmaker(engine, expire_on_commit=False)
