"""BFF OAuth endpoints — the only way a browser signs in.

The SPA never handles a token: Google redirects back to `callback`, which
resolves the identity to an `authorized_users` row and stores a signed session
cookie. From then on the SPA reads `GET /api/me` to know who it is talking as.
Failures bounce back to the SPA with `?error=<code>`, which `LoginScreen`
turns into a readable message.
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode, urlparse

from authlib.integrations.django_client import OAuth
from authlib.integrations.base_client import OAuthError
from django.conf import settings
from django.http import HttpResponseRedirect
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..throttling import AuthRateThrottle
from ..services.users import link_google_sub, lookup_user, provision_owner

logger = logging.getLogger("cim")

PROVIDER = "google"
_GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"

_oauth: OAuth | None = None


def _client(provider: str):
    """The Authlib client for `provider`, or None if it isn't configured."""
    global _oauth
    if provider != PROVIDER:
        return None
    if _oauth is None:
        cfg = settings.CIM_SETTINGS
        _oauth = OAuth()
        if cfg["google_oauth_client_id"] and cfg["google_oauth_client_secret"]:
            _oauth.register(
                name=PROVIDER,
                client_id=cfg["google_oauth_client_id"],
                client_secret=cfg["google_oauth_client_secret"],
                server_metadata_url=_GOOGLE_METADATA_URL,
                client_kwargs={"scope": "openid email profile"},
            )
        else:
            logger.warning("Google OAuth not configured: missing client id/secret")
    return _oauth.create_client(PROVIDER)


def _safe_next(path: str | None) -> str:
    """Same-origin path only — closes the open redirect via `?next=`."""
    if not path or not path.startswith("/") or path.startswith("//"):
        return "/"
    parsed = urlparse(path)
    return "/" if parsed.scheme or parsed.netloc else path


def _to_frontend(path: str = "/", **params: str) -> HttpResponseRedirect:
    url = settings.CIM_SETTINGS["frontend_base_url"].rstrip("/") + path
    if params:
        url += ("&" if "?" in url else "?") + urlencode(params)
    return HttpResponseRedirect(url)


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([AuthRateThrottle])
def login(request, provider: str):
    """Start the OAuth flow and remember where to land afterwards."""
    # Errors bounce back to the page the user came from, not to "/", so a
    # failed attempt does not cost them their place in the dashboard.
    next_path = _safe_next(request.query_params.get("next"))
    client = _client(provider)
    if client is None:
        return _to_frontend(next_path, error="provider_not_configured")

    request.session["post_login_redirect"] = next_path
    callback_url = (
        settings.CIM_SETTINGS["api_base_url"].rstrip("/") + f"/auth/callback/{provider}"
    )
    try:
        # Always show the account chooser: signing out here does not end the
        # Google session, so without this a second sign-in is silent — and on
        # a shared machine it would hand the next person this account.
        return client.authorize_redirect(request, callback_url, prompt="select_account")
    except Exception:
        logger.exception("Could not start sign-in with %s", provider)
        return _to_frontend(next_path, error="server_error")


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([AuthRateThrottle])
def callback(request, provider: str):
    """Exchange the OAuth code, then open a session for an authorised user."""
    next_path = _safe_next(request.session.get("post_login_redirect", "/"))
    client = _client(provider)
    if client is None:
        return _to_frontend(next_path, error="provider_not_configured")

    try:
        token = client.authorize_access_token(request)
    except OAuthError as exc:
        logger.warning("OAuth error on callback: %s", exc.error)
        return _to_frontend(next_path, error="oauth_error")

    userinfo = token.get("userinfo")
    if not userinfo:
        try:
            userinfo = client.userinfo(token=token)
        except Exception:
            logger.exception("Could not read userinfo from %s", provider)
            return _to_frontend(next_path, error="oauth_error")

    sub = userinfo.get("sub")
    email = (userinfo.get("email") or "").lower() or None
    if not sub or not email:
        return _to_frontend(next_path, error="missing_claims")

    name = userinfo.get("name")
    record = lookup_user(sub=sub, email=email) or provision_owner(email=email, name=name)
    if record is None:
        logger.info("Rejected sign-in for unauthorised %s", email)
        return _to_frontend(next_path, error="unauthorized")
    if not link_google_sub(record, sub):
        return _to_frontend(next_path, error="account_conflict")

    # New key for the newly-authenticated session: a cookie an attacker
    # planted in the browser before sign-in does not carry over.
    request.session.cycle_key()
    request.session["user"] = {
        "provider": provider,
        "sub": sub,
        "email": record.email,
        "name": record.name or name or record.email,
        "role": record.role,
    }
    request.session.pop("post_login_redirect", None)
    return _to_frontend(next_path)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthRateThrottle])
def logout(request):
    request.session.flush()
    return Response({"ok": True})
