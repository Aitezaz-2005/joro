"""Property 13: Log redaction removes sensitive values at any depth."""

from __future__ import annotations

import string
from typing import Any

import structlog
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.logging import REDACTED, redact_processor

AUTH_KEYS = ("access_token", "refresh_token", "jwt")

# Digits only, so a secret can never collide with letter-only keys or markers.
secrets_ = st.text(alphabet=string.digits, min_size=16, max_size=32)
auth_keys = st.sampled_from(AUTH_KEYS).flatmap(
    lambda key: st.lists(st.booleans(), min_size=len(key), max_size=len(key)).map(
        lambda flips: "".join(c.upper() if f else c for c, f in zip(key, flips, strict=True))
    )
)


@settings(max_examples=100)
@given(
    secret=secrets_,
    key=auth_keys,
    wrappers=st.lists(st.sampled_from(["dict", "list", "tuple"]), max_size=5),
)
def test_auth_secrets_are_redacted_at_any_depth(secret: str, key: str, wrappers: list[str]) -> None:
    """**Validates: Requirements 16.1**"""
    value: Any = {key: secret}
    for index, kind in enumerate(wrappers):
        if kind == "dict":
            value = {f"level{index}": value}
        elif kind == "list":
            value = [value]
        else:
            value = (value,)

    redacted = redact_processor(None, "info", {"event": "e", "payload": value})
    rendered = str(structlog.processors.JSONRenderer()(None, "info", redacted))

    assert secret not in rendered
    assert rendered.count(REDACTED) == 1
