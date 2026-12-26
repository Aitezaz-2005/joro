"""Organization slug normalization and validation. Pure, no I/O.

Normalization lowercases only ASCII A-Z (design D-3). Unicode lowercasing would
map the Kelvin sign (U+212A) to ASCII "k" and let a non-ASCII input pass.
No trimming happens. ``fullmatch`` is used because ``$`` accepts a trailing newline.
"""

import re
from typing import Final

SLUG_RE: Final = re.compile(r"[a-z0-9][a-z0-9\-]{2,48}")

# Must equal the list in app.is_reserved_slug in the tenancy migration.
RESERVED_SLUGS: Final[frozenset[str]] = frozenset(
    {
        "admin",
        "api",
        "app",
        "assets",
        "auth",
        "dashboard",
        "docs",
        "events",
        "forgot-password",
        "health",
        "help",
        "joro",
        "login",
        "logout",
        "me",
        "new",
        "null",
        "organizations",
        "platform",
        "profile",
        "public",
        "reset-password",
        "root",
        "settings",
        "sign-in",
        "sign-up",
        "signin",
        "signup",
        "static",
        "support",
        "undefined",
        "verify-email",
        "www",
    }
)

_ASCII_LOWER: Final = {c: c + 32 for c in range(ord("A"), ord("Z") + 1)}


def normalize_slug(raw: str) -> str:
    """Lowercase ASCII letters A-Z only. Every other character is left unchanged."""
    return raw.translate(_ASCII_LOWER)


def validate_slug(raw: str) -> str:
    """Return the normalized slug, or raise ValueError("invalid slug")."""
    s = normalize_slug(raw)
    if not SLUG_RE.fullmatch(s) or s in RESERVED_SLUGS:
        raise ValueError("invalid slug")
    return s
