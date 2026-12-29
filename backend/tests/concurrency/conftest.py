"""Fixtures for database-backed concurrency tests (spec 06)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from tests.db_support import DB_URL
from tests.support_org import Api, open_api


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    if not DB_URL:
        pytest.skip("JORO_TEST_DATABASE_URL is not set; database tests skipped")
    async with open_api() as instance:
        yield instance
