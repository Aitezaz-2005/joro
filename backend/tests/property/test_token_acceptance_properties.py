"""Property 1: Token acceptance matches the verification rules.

**Validates: Requirements 3.1, 3.2, 3.3, 3.9**

Runs `TokenVerifier` with an injected clock and a fake key source, in HS256 mode and in
asymmetric mode (ES256 with a generated key published as a JWKS entry).
"""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from hypothesis import given, settings
from hypothesis import strategies as st
from jwt.algorithms import ECAlgorithm

from app.auth.models import TokenClaims
from app.auth.verifier import TokenRejected, TokenVerifier
from app.core.settings import load_settings

NOW = 1_700_000_000.0
SUPABASE_URL = "https://project.example.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
KID = "test-kid-1"
HS_SECRET = "unit-test-hs256-secret-with-enough-length-0123456789"  # noqa: S105
OTHER_SECRET = "another-unit-test-secret-with-enough-length-9876543210"  # noqa: S105

EC_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_EC_KEY = ec.generate_private_key(ec.SECP256R1())
RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK: dict[str, Any] = {
    **ECAlgorithm.to_jwk(EC_KEY.public_key(), as_dict=True),
    "kid": KID,
    "alg": "ES256",
    "use": "sig",
}

RESERVED = {"iss", "aud", "sub", "exp", "iat", "nbf", "role", "email", "is_anonymous"}
_ENV = {
    "ENVIRONMENT": "test",
    "DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
    "ALLOWED_ORIGINS": "http://localhost:5173",
    "SUPABASE_URL": SUPABASE_URL,
}
HS_SETTINGS = load_settings({**_ENV, "JWT_ALGORITHMS": "HS256", "SUPABASE_JWT_SECRET": HS_SECRET})
ES_SETTINGS = load_settings({**_ENV, "JWT_ALGORITHMS": "ES256"})


class FakeKeys:
    def __init__(self) -> None:
        self.jwks = {KID: JWK}

    async def get(self, kid: str) -> dict[str, Any] | None:
        return self.jwks.get(kid)


def _verifier(mode: str) -> TokenVerifier:
    cfg = HS_SETTINGS if mode == "hs256" else ES_SETTINGS
    return TokenVerifier(cfg, FakeKeys(), clock=lambda: NOW)


def _run(mode: str, token: str) -> TokenClaims | None:
    try:
        return asyncio.run(_verifier(mode).verify(token))
    except TokenRejected:
        return None


def _b64(data: dict[str, Any]) -> str:
    raw = json.dumps(data).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _sign(mode: str, sig: str, claims: dict[str, Any]) -> str:
    """Build a token for the signing scenario `sig`."""
    if sig == "none":
        return f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}."
    if mode == "hs256":
        if sig == "good":
            return jwt.encode(claims, HS_SECRET, algorithm="HS256")
        if sig == "wrong_key":
            return jwt.encode(claims, OTHER_SECRET, algorithm="HS256")
        if sig == "disallowed_alg":  # configured list is exactly HS256
            return jwt.encode(claims, HS_SECRET, algorithm="HS384")
        return jwt.encode(claims, EC_KEY, algorithm="ES256", headers={"kid": KID})
    headers = {"kid": KID}
    if sig == "good":
        return jwt.encode(claims, EC_KEY, algorithm="ES256", headers=headers)
    if sig == "wrong_key":
        return jwt.encode(claims, OTHER_EC_KEY, algorithm="ES256", headers=headers)
    if sig == "unknown_kid":
        return jwt.encode(claims, EC_KEY, algorithm="ES256", headers={"kid": "other"})
    if sig == "disallowed_alg":
        # RS256 is not in the configured list, and HS256 would be key confusion.
        if len(json.dumps(claims, default=str)) % 2:
            return jwt.encode(claims, RSA_KEY, algorithm="RS256", headers=headers)
        return jwt.encode(claims, HS_SECRET, algorithm="HS256", headers=headers)
    return jwt.encode(claims, EC_KEY, algorithm="ES256", headers=headers)


def _signing_choices(mode: str) -> list[str]:
    base = ["good", "good", "good", "wrong_key", "disallowed_alg", "none"]
    return base + (["unknown_kid"] if mode == "es256" else ["asymmetric_in_hs_mode"])


_json_values = st.one_of(st.none(), st.booleans(), st.integers(-1000, 1000), st.text(max_size=20))
_json_objects = st.dictionaries(st.text(min_size=1, max_size=8), _json_values, max_size=4)
_custom_claims = st.dictionaries(
    st.text(min_size=1, max_size=8).filter(lambda k: k not in RESERVED), _json_values, max_size=4
)

_MISSING = object()


@st.composite
def scenarios(draw: st.DrawFn) -> dict[str, Any]:
    exp_offset = draw(st.integers(-120, 120).filter(lambda n: n != -30))
    nbf_offset = draw(st.one_of(st.none(), st.integers(-120, 120)))
    sub = draw(
        st.one_of(
            st.uuids().map(str),
            st.text(max_size=40).filter(_not_uuid),
            st.just("not-a-uuid"),
        )
    )
    return {
        "mode": draw(st.sampled_from(["hs256", "es256"])),
        "sig_index": draw(st.integers(0, 100)),
        "iss": draw(
            st.sampled_from(
                [ISSUER, ISSUER, ISSUER, f"{ISSUER}/", "https://evil.example/auth/v1", ""]
            )
        ),
        "aud": draw(
            st.sampled_from(
                ["authenticated", "authenticated", "authenticated", "anon", "service_role", ""]
            )
        ),
        "role": draw(
            st.sampled_from(
                [
                    "authenticated",
                    "authenticated",
                    "authenticated",
                    "service_role",
                    "anon",
                    "",
                    _MISSING,
                ]
            )
        ),
        "exp_offset": exp_offset,
        "nbf_offset": nbf_offset,
        "sub": sub,
        "email": draw(
            st.one_of(
                st.emails(),
                st.emails(),
                st.just(_MISSING),
                st.sampled_from(["", "   ", None, 5]),
            )
        ),
        "is_anonymous": draw(st.sampled_from([_MISSING, False, True])),
        "user_metadata": draw(_json_objects),
        "app_metadata": draw(_json_objects),
        "custom": draw(_custom_claims),
    }


def _not_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return True
    return False


def _claims(s: dict[str, Any], *, with_extras: bool = True) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "iss": s["iss"],
        "aud": s["aud"],
        "sub": s["sub"],
        "iat": int(NOW) - 10,
        "exp": int(NOW) + s["exp_offset"],
    }
    if s["nbf_offset"] is not None:
        claims["nbf"] = int(NOW) + s["nbf_offset"]
    for name in ("role", "email", "is_anonymous"):
        if s[name] is not _MISSING:
            claims[name] = s[name]
    if with_extras:
        claims["user_metadata"] = s["user_metadata"]
        claims["app_metadata"] = s["app_metadata"]
        claims.update(s["custom"])
    return claims


def _claims_valid(s: dict[str, Any]) -> bool:
    """Independent statement of the rules in Property 1 (signature handled separately)."""
    email = s["email"]
    return (
        s["iss"] == ISSUER
        and s["aud"] == "authenticated"
        and s["role"] == "authenticated"
        and s["exp_offset"] > -30
        and (s["nbf_offset"] is None or s["nbf_offset"] <= 30)
        and not _not_uuid(s["sub"])
        and isinstance(email, str)
        and bool(email.strip())
        and s["is_anonymous"] is not True
    )


@settings(max_examples=300, deadline=None)
@given(s=scenarios())
def test_token_acceptance_matches_rules(s: dict[str, Any]) -> None:
    mode = s["mode"]
    choices = _signing_choices(mode)
    sig = choices[s["sig_index"] % len(choices)]
    if sig == "asymmetric_in_hs_mode":
        sig = "asymmetric"
    claims = _claims(s)
    result = _run(mode, _sign(mode, sig, claims))

    if sig == "good" and _claims_valid(s):
        assert result is not None
        assert result.user_id == UUID(s["sub"])
        assert result.email == s["email"]
        # Metadata and custom claims never change the result.
        bare = _run(mode, _sign(mode, sig, _claims(s, with_extras=False)))
        assert bare == result
    else:
        assert result is None


@settings(max_examples=100, deadline=None)
@given(s=scenarios())
def test_extras_do_not_change_outcome(s: dict[str, Any]) -> None:
    """For any claims, adding or removing metadata and custom claims keeps the outcome."""
    mode = s["mode"]
    with_extras = _run(mode, _sign(mode, "good", _claims(s)))
    without = _run(mode, _sign(mode, "good", _claims(s, with_extras=False)))
    assert with_extras == without
    assert (with_extras is not None) == _claims_valid(s)


def _valid_scenario(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "iss": ISSUER,
        "aud": "authenticated",
        "role": "authenticated",
        "exp_offset": 3600,
        "nbf_offset": None,
        "sub": "123e4567-e89b-42d3-a456-426614174000",
        "email": "member@example.com",
        "is_anonymous": _MISSING,
        "user_metadata": {},
        "app_metadata": {},
        "custom": {},
    }
    return {**base, **overrides}


def test_named_rejection_cases_and_baseline() -> None:
    cases: dict[str, dict[str, Any]] = {
        "service_role": {"role": "service_role"},
        "wrong_issuer": {"iss": "https://evil.example/auth/v1"},
        "wrong_audience": {"aud": "anon"},
        "expired": {"exp_offset": -31},
        "future_nbf": {"nbf_offset": 31},
        "non_uuid_sub": {"sub": "not-a-uuid"},
        "missing_email": {"email": _MISSING},
        "anonymous": {"is_anonymous": True},
    }
    for mode in ("hs256", "es256"):
        ok = _valid_scenario()
        accepted = _run(mode, _sign(mode, "good", _claims(ok)))
        assert accepted == TokenClaims(user_id=UUID(ok["sub"]), email=ok["email"])
        assert _run(mode, _sign(mode, "good", _claims(_valid_scenario(exp_offset=-29)))) is not None
        assert _run(mode, _sign(mode, "good", _claims(_valid_scenario(nbf_offset=30)))) is not None
        for name, override in cases.items():
            token = _sign(mode, "good", _claims(_valid_scenario(**override)))
            assert _run(mode, token) is None, (mode, name)
        for sig in ("none", "disallowed_alg", "wrong_key"):
            assert _run(mode, _sign(mode, sig, _claims(ok))) is None, (mode, sig)
