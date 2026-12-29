"""Property 9: Ticket tokens are random, URL-safe, and sufficiently long.

**Validates: Requirements 11.1**
"""

from __future__ import annotations

import base64
import re

from hypothesis import given, settings
from hypothesis import strategies as st

from app.events.tokens import generate_token, is_well_formed

_URL_SAFE = re.compile(r"[A-Za-z0-9_-]+")


@settings(max_examples=100)
@given(count=st.integers(min_value=1, max_value=200))
def test_generated_tokens_are_urlsafe_long_and_distinct(count: int) -> None:
    tokens = [generate_token() for _ in range(count)]

    for token in tokens:
        assert len(token) == 43
        assert _URL_SAFE.fullmatch(token) is not None
        assert is_well_formed(token)
        decoded = base64.urlsafe_b64decode(token + "=")
        assert len(decoded) >= 32

    assert len(set(tokens)) == len(tokens)
