"""Ticket token helpers.

Tokens are opaque random strings with no personal data. Only the SHA-256
hex digest is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")


def generate_token() -> str:
    """Return a new 43-character URL-safe token (256 bits of entropy)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest (64 characters) of the token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token(token: str, stored_hash: str) -> bool:
    """Compare the token's hash with a stored hash in constant time."""
    return hmac.compare_digest(hash_token(token), stored_hash)


def is_well_formed(token: str) -> bool:
    """True when the token is exactly 43 URL-safe base64 characters."""
    return _TOKEN_RE.fullmatch(token) is not None
