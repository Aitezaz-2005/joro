"""Property 10: Token hash round trip.

**Validates: Requirements 11.10**
"""

from __future__ import annotations

import re

from hypothesis import given, settings
from hypothesis import strategies as st

from app.events.tokens import generate_token, hash_token, verify_token

_HEX64 = re.compile(r"[0-9a-f]{64}")


@settings(max_examples=100)
@given(st.integers(min_value=0, max_value=1000), st.text(max_size=100))
def test_hash_round_trip_and_mismatch(_seed: int, other: str) -> None:
    token = generate_token()
    digest = hash_token(token)

    assert _HEX64.fullmatch(digest) is not None
    assert verify_token(token, digest) is True
    if other != token:
        assert verify_token(other, digest) is False


@settings(max_examples=100)
@given(st.text(max_size=100), st.text(max_size=100))
def test_different_strings_never_verify(a: str, b: str) -> None:
    digest = hash_token(a)

    assert _HEX64.fullmatch(digest) is not None
    assert verify_token(a, digest) is True
    if a != b:
        assert verify_token(b, digest) is False
