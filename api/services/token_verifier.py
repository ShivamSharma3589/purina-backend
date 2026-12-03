"""Google token verifier — port of `app/auth/verifier.py`."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from django.conf import settings
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError

GOOGLE_AUTH_URI= "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"

GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v1/certs"

_JWKS_TTL = 3600
_jwks_cache: dict[str, tuple[float, PyJWKClient]] = {}


def _jwks(url: str) -> PyJWKClient:
    now = time.monotonic()
    hit = _jwks_cache.get(url)
    if hit and (now - hit[0]) < _JWKS_TTL:
        return hit[1]
    client = PyJWKClient(url, cache_keys=True)
    _jwks_cache[url] = (now, client)
    return client


@dataclass
class TokenClaims:
    provider: str
    subject: str
    email: str | None
    name: str | None
    raw: dict[str, Any]


def _decode_google(token: str) -> TokenClaims:
    cfg = settings.CIM_SETTINGS
    audiences = cfg.get("google_client_ids") or []
    if not audiences:
        raise InvalidTokenError("Google client IDs not configured")
    signing_key = _jwks(GOOGLE_JWKS_URL).get_signing_key_from_jwt(token).key
    claims = jwt.decode(
        token,
        signing_key,
        algorithms=["RS256"],
        audience=audiences,
        issuer=list(GOOGLE_ISSUERS),
        options={"require": ["exp", "iat", "sub", "aud", "iss"]},
    )
    return TokenClaims(
        provider="google",
        subject=claims["sub"],
        email=claims.get("email"),
        name=claims.get("name"),
        raw=claims,
    )


def verify_token(token: str) -> TokenClaims:
    cfg = settings.CIM_SETTINGS
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except Exception as exc:
        raise InvalidTokenError(f"Malformed token: {exc}") from exc

    issuer = unverified.get("iss", "")
    if issuer in GOOGLE_ISSUERS:
        return _decode_google(token)
    raise InvalidTokenError(f"Unknown token issuer: {issuer!r}")
