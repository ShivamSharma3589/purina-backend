from __future__ import annotations

import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError
from jwt.exceptions import InvalidTokenError
from rest_framework import authentication, exceptions

from .models import AuthorizedUser
from .services.token_verifier import TokenClaims, verify_token


logger = logging.getLogger("cim")


@dataclass
class CurrentUser:
    
    claims: TokenClaims | None
    record: AuthorizedUser | None

    @property
    def is_authenticated(self) -> bool:
        return self.record is not None or self.claims is not None

    @property
    def email(self) -> str | None:
        if self.record:
            return self.record.email
        return self.claims.email if self.claims else None

    @property
    def role(self) -> str | None:
        return self.record.role if self.record else None

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"

    @property
    def is_admin(self) -> bool:
        return self.role in {"owner", "admin"}


def _dev_owner() -> CurrentUser:
    rec = AuthorizedUser(
        email="dev@local",
        name="Dev User",
        role="admin",
        markets=["UK", "DE", "FR", "IT", "US"],
        brands=[],
    )
    return CurrentUser(claims=None, record=rec)


def _lookup_session(session_user: dict) -> AuthorizedUser | None:
    provider = session_user.get("provider")
    sub = session_user.get("sub")
    email = (session_user.get("email") or "").lower() or None

    if sub and provider == "google":
        rec = AuthorizedUser.objects.filter(google_sub=sub).first()
        if rec:
            return rec
    if email:
        return AuthorizedUser.objects.filter(email=email).first()
    return None


def _lookup_user(claims: TokenClaims) -> AuthorizedUser | None:
    if claims.provider != "google":
        return None
    if claims.subject:
        rec = AuthorizedUser.objects.filter(google_sub=claims.subject).first()
        if rec:
            return rec
    if claims.email:
        rec = AuthorizedUser.objects.filter(email=claims.email.lower()).first()
        if rec:
            if not rec.google_sub:
                rec.google_sub = claims.subject
                try:
                    rec.save(update_fields=["google_sub"])
                except IntegrityError:
                    # Another user is already linked to this Google `sub`.
                    logger.warning(
                        "google_sub collision linking %s to sub=%s",
                        rec.email, claims.subject,
                    )
                    return None
            return rec
    return None


class SessionOrBearerAuthentication(authentication.BaseAuthentication):
    """Resolve a `CurrentUser` from session cookie or `Authorization: Bearer`."""

    www_authenticate_realm = "api"

    def authenticate(self, request):
        cfg = settings.CIM_SETTINGS
        is_prod = cfg["is_production"]

        # 1) Session cookie path.
        session_user = request.session.get("user") if hasattr(request, "session") else None
        if session_user:
            rec = _lookup_session(session_user)
            if is_prod and rec is None:
                raise exceptions.PermissionDenied("Not authorised")
            user = CurrentUser(claims=None, record=rec)
            return (user, None)

        # 2) Bearer token path.
        auth_header = request.META.get("HTTP_AUTHORIZATION") or ""
        if auth_header:
            scheme, _, token = auth_header.partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise exceptions.AuthenticationFailed("Missing bearer token")
            try:
                claims = verify_token(token)
            except InvalidTokenError as exc:
                raise exceptions.AuthenticationFailed(f"Invalid token: {exc}") from exc
            record = _lookup_user(claims)
            if is_prod and record is None:
                raise exceptions.PermissionDenied("Not authorised")
            return (CurrentUser(claims=claims, record=record), None)

        # 3) Dev fallback — synthetic owner. Requires BOTH `is_prod` false
        # AND an explicit opt-in via `ALLOW_DEV_AUTH=true`, so a mis-set
        # APP_ENV alone cannot silently bypass authentication.
        if not is_prod and cfg.get("allow_dev_auth"):
            return (_dev_owner(), None)

        return None

    def authenticate_header(self, request):
        return "Bearer"
