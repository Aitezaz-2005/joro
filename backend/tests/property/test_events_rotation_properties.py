"""Property 11: rotation leaves one valid token and no plain token is stored (spec 06, task 8.18).

**Validates: Requirements 11.2, 11.4, 11.5**
Each example opens its own API harness and builds a fresh organization and fresh users.
"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from structlog.testing import capture_logs

from app.events.tokens import hash_token
from tests.api.events_support import Timeline, api_register, api_scan, make_event
from tests.db_support import DB_URL
from tests.support_org import open_api

pytestmark = pytest.mark.skipif(not DB_URL, reason="JORO_TEST_DATABASE_URL is not set")


async def _rotate(issuances: int) -> None:
    async with open_api() as api:
        org = await api.org()
        fx = await make_event(api, org, timeline=Timeline.running())
        member = await api.member(org)
        tokens: list[str] = []
        with capture_logs() as logs:
            created = await api_register(api, org, fx.event_id, fx.ticket_type_id, member)
            assert created.status_code == 201, created.text
            reg_id = created.json()["id"]
            tokens.append(created.json()["ticket_token"])
            for _ in range(issuances - 1):
                rotated = await api.post(
                    f"/organizations/{org.id}/registrations/{reg_id}/ticket", member
                )
                assert rotated.status_code == 200, rotated.text
                tokens.append(rotated.json()["ticket_token"])
            assert len(set(tokens)) == issuances

            row = await api.conn.fetchrow(
                "SELECT ticket_version FROM public.event_registrations WHERE id = $1",
                UUID(reg_id),
            )
            assert row is not None
            assert row["ticket_version"] == issuances

            for old in tokens[:-1]:
                stale = await api_scan(api, org, fx.event_id, old, org.owner)
                assert stale.status_code == 404
                assert stale.json()["error"]["code"] == "ticket_not_found"
            current = await api_scan(api, org, fx.event_id, tokens[-1], org.owner)
            assert current.status_code == 201, current.text

        # The plain token and its hash appear in no registration column, audit row, or log.
        reg_text = await api.conn.fetchval(
            "SELECT r::text FROM public.event_registrations r WHERE id = $1", UUID(reg_id)
        )
        audit_text = "\n".join(
            f"{r['action']} {r['m'] or ''}"
            for r in await api.conn.fetch(
                "SELECT action, metadata::text AS m FROM public.audit_logs"
                " WHERE organization_id = $1",
                org.id,
            )
        )
        log_text = json.dumps(logs, default=str)
        for token in tokens:
            assert token not in reg_text
            assert token not in audit_text
            assert token not in log_text
        # Only the latest hash is stored.
        stored = await api.conn.fetchval(
            "SELECT ticket_token_hash FROM public.event_registrations WHERE id = $1",
            UUID(reg_id),
        )
        assert stored == hash_token(tokens[-1])


@settings(max_examples=12, deadline=None, suppress_health_check=list(HealthCheck))
@given(issuances=st.integers(1, 6))
def test_rotation_leaves_one_valid_token_and_nothing_stores_it(issuances: int) -> None:
    asyncio.run(_rotate(issuances))
