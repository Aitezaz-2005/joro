"""Access token verification and the JWKS key cache it uses."""

from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeGuard
from uuid import UUID

import httpx
import jwt
from jwt.algorithms import get_default_algorithms

from app.auth.models import TokenClaims

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from app.core.settings import Settings

AUDIENCE = "authenticated"
LEEWAY_SECONDS = 30
REQUIRED_CLAIMS = ["exp", "iat", "sub", "iss", "aud"]

TokenCategory = Literal[
    "malformed", "algorithm", "signature", "expired", "claims", "key_unavailable"
]

REFETCH_INTERVAL_SECONDS = 60.0
FETCH_TIMEOUT_SECONDS = 5.0

JwkDict = dict[str, Any]


def jwks_url(supabase_url: str) -> str:
    """Fixed JWKS URL derived from the configured Supabase URL."""
    return f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"


async def fetch_jwks(url: str) -> dict[str, Any]:
    """Fetch the JWKS document with a 5 second timeout."""
    async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_SECONDS) as client:
        response = await client.get(url)
        response.raise_for_status()
        body = response.json()
    if not isinstance(body, dict):
        raise ValueError("jwks_not_an_object")
    return body


class JwksCache:
    """In-memory JWKS cache keyed by `kid`.

    A known `kid` never touches the network. An unknown `kid` triggers a refetch
    only if at least 60 seconds passed since the last fetch attempt (success or
    failure). Concurrent lookups share one fetch. A failed fetch keeps old keys.
    """

    def __init__(
        self,
        url: str,
        fetch: Callable[[str], Awaitable[dict[str, Any]]],
        clock: Callable[[], float],
    ) -> None:
        self._url = url
        self._fetch = fetch
        self._clock = clock
        self._keys: dict[str, JwkDict] = {}
        self._last_attempt: float | None = None
        self._lock = asyncio.Lock()

    async def get(self, kid: str) -> JwkDict | None:
        key = self._keys.get(kid)
        if key is not None:
            return key
        async with self._lock:
            # Another waiter may have refreshed while this one waited.
            key = self._keys.get(kid)
            if key is not None:
                return key
            now = self._clock()
            if (
                self._last_attempt is not None
                and now - self._last_attempt < REFETCH_INTERVAL_SECONDS
            ):
                return None
            self._last_attempt = now
            try:
                document = await self._fetch(self._url)
                self._keys = self._parse(document)
            except Exception:  # any failure keeps the old keys
                return self._keys.get(kid)
            return self._keys.get(kid)

    @staticmethod
    def _parse(document: dict[str, Any]) -> dict[str, JwkDict]:
        keys = document.get("keys")
        if not isinstance(keys, list):
            raise ValueError("jwks_missing_keys")
        parsed: dict[str, JwkDict] = {}
        for item in keys:
            if isinstance(item, dict):
                kid = item.get("kid")
                if isinstance(kid, str) and kid:
                    parsed[kid] = item
        return parsed


class TokenRejected(Exception):
    """A token failed verification. `category` is for logs only."""

    def __init__(self, category: TokenCategory) -> None:
        super().__init__(category)
        self.category: TokenCategory = category


class KeySource(Protocol):
    async def get(self, kid: str) -> JwkDict | None: ...


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class TokenVerifier:
    """Verifies a Supabase access token and returns the minimal claims."""

    def __init__(
        self,
        settings: Settings,
        keys: KeySource,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._algorithms = list(settings.JWT_ALGORITHMS)
        self._issuer = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1"
        secret = settings.SUPABASE_JWT_SECRET
        self._secret = secret.get_secret_value() if secret is not None else None
        self._keys = keys
        self._clock = clock

    async def verify(self, token: str) -> TokenClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise TokenRejected("malformed") from exc
        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in self._algorithms:
            raise TokenRejected("algorithm")

        key = await self._select_key(alg, header)

        # exp, nbf and iat are checked below against the injected clock.
        try:
            payload = jwt.decode(
                token,
                key,
                algorithms=self._algorithms,
                audience=AUDIENCE,
                issuer=self._issuer,
                leeway=LEEWAY_SECONDS,
                options={
                    "require": REQUIRED_CLAIMS,
                    "verify_exp": False,
                    "verify_nbf": False,
                    "verify_iat": False,
                },
            )
        except jwt.InvalidAlgorithmError as exc:
            raise TokenRejected("algorithm") from exc
        except jwt.InvalidSignatureError as exc:
            raise TokenRejected("signature") from exc
        except jwt.DecodeError as exc:
            raise TokenRejected("malformed") from exc
        except jwt.InvalidKeyError as exc:
            raise TokenRejected("key_unavailable") from exc
        except jwt.InvalidTokenError as exc:
            raise TokenRejected("claims") from exc

        self._check_times(payload)
        return self._claims(payload)

    async def _select_key(self, alg: str, header: dict[str, Any]) -> Any:
        if alg == "HS256":
            if self._secret is None:
                raise TokenRejected("key_unavailable")
            return self._secret
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise TokenRejected("key_unavailable")
        jwk = await self._keys.get(kid)
        if jwk is None:
            raise TokenRejected("key_unavailable")
        try:
            return get_default_algorithms()[alg].from_jwk(json.dumps(jwk))
        except Exception as exc:
            raise TokenRejected("key_unavailable") from exc

    def _check_times(self, payload: dict[str, Any]) -> None:
        now = self._clock()
        exp = payload.get("exp")
        if not _is_number(exp):
            raise TokenRejected("claims")
        if exp <= now - LEEWAY_SECONDS:
            raise TokenRejected("expired")
        iat = payload.get("iat")
        if not _is_number(iat) or iat > now + LEEWAY_SECONDS:
            raise TokenRejected("claims")
        if "nbf" in payload:
            nbf = payload["nbf"]
            if not _is_number(nbf) or nbf > now + LEEWAY_SECONDS:
                raise TokenRejected("claims")

    @staticmethod
    def _claims(payload: dict[str, Any]) -> TokenClaims:
        if payload.get("role") != AUDIENCE:
            raise TokenRejected("claims")
        if payload.get("is_anonymous") is True:
            raise TokenRejected("claims")
        email = payload.get("email")
        if not isinstance(email, str) or not email.strip():
            raise TokenRejected("claims")
        sub = payload.get("sub")
        try:
            user_id = UUID(sub) if isinstance(sub, str) else None
        except ValueError:
            user_id = None
        if user_id is None:
            raise TokenRejected("claims")
        return TokenClaims(user_id=user_id, email=email)
