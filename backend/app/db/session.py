"""Request-scoped database session dependency."""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a session in one transaction: commit on success, roll back on exception."""
    factory = request.app.state.session_factory
    async with factory() as session, session.begin():
        yield session
