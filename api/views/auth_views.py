from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse

from authlib.integrations.django_client import OAuth
from authlib.integrations.base_client import OAuthError
from django.conf import settings
from django.db import IntegrityError
from django.http import HttpResponseRedirect
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, NotFound
from rest_framework.response import Response


from ..models import AuthorizedUser
from ..permissions import AllowAny


logger = logging.getLogger("cim")


def _safe_next(path: str | None) -> str:
    """Return a same-origin path safe to use as a redirect target.

    Rejects absolute URLs, protocol-relative URLs (`//host/...`), and anything
    that doesn't start with a single `/`. Prevents open-redirect abuse via the
    `?next=` query parameter.
    """
    if not path:
        return "/"
    # Reject protocol-relative and absolute URLs outright.
    if path.startswith("//") or "://" in path:
        return "/"
    parsed = urlparse(path)
    if parsed.scheme or parsed.netloc:
        return "/"
    if not path.startswith("/"):
        return "/"
    return path


def _login_error_redirect(error: str, description: str | None = None) -> HttpResponseRedirect:
    """Redirect the browser back to the frontend login page with an error code
    in the query string, so LoginScreen can surface it to the user."""
    cfg = settings.CIM_SETTINGS
    params = {"error": error}
    if description:
        params["error_description"] = description
    return HttpResponseRedirect(
        cfg["frontend_base_url"].rstrip("/") + "/?" + urlencode(params)
    )

_oauth: OAuth | None = None


def _get_oauth() -> OAuth:
    """Returns the global OAuth instance, initializing it if necessary."""
    global _oauth
    if _oauth is not None:
        return _oauth

    cfg = settings.CIM_SETTINGS
    logger.info("Configuring OAuth clients")

    oauth = OAuth()
    client_id = cfg.get("google_oauth_client_id")
    client_secret = cfg.get("google_oauth_client_secret")
    if client_id and client_secret:
        oauth.register(
            name="google",
            client_id=client_id,
            client_secret=client_secret,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    else:
        logger.warning(
            "Google OAuth not registered: missing client_id or client_secret"
        )
    _oauth = oauth
    return _oauth


def _client_or_404(provider: str):
    if provider != "google":
        raise NotFound(f"OAuth provider '{provider}' is not configured")
    client = _get_oauth().create_client(provider)
    if client is None:
        raise NotFound(f"OAuth provider '{provider}' is not configured")
    return client


def _callback_url(provider: str) -> str:
    cfg = settings.CIM_SETTINGS
    return cfg["api_base_url"].rstrip("/") + f"/auth/callback/{provider}"


class _OAuthFailure(APIException):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "OAuth authentication failed!"


@api_view(["GET"])
@permission_classes([AllowAny])
def login(request, provider: str):
    """Initiates the OAuth login flow for the specified provider."""
    try:
        client = _client_or_404(provider)
        # Store the next path in session to redirect after login, validated
        # to a same-origin path so ?next= cannot be used for open redirects.
        next_path = _safe_next(request.query_params.get("next"))
        request.session["post_login_redirect"] = next_path
        callback_url = _callback_url(provider)
        return client.authorize_redirect(request, callback_url)
    except NotFound as exc:
        return _login_error_redirect("provider_not_configured", str(exc))
    except Exception:
        logger.exception("OAuth login failed for provider %r", provider)
        return _login_error_redirect("server_error", "Unable to start sign-in")

@api_view(["GET"])
@permission_classes([AllowAny])
def callback(request, provider: str):
    """Handles the OAuth callback for the specified provider."""
    try:
        client = _client_or_404(provider)
    except NotFound as exc:
        return _login_error_redirect("provider_not_configured", str(exc))

    cfg = settings.CIM_SETTINGS
    try:
        token = client.authorize_access_token(request)
    except OAuthError as exc:
        logger.warning("OAuth error on callback: %s", exc.error)
        return _login_error_redirect("oauth_error", f"OAuth error: {exc.error}")

    # Get user info from the token or the provider's userinfo endpoint
    userinfo = token.get("userinfo") or {}
    if not userinfo and "id_token" in token:
        userinfo = client.userinfo(token=token)

    sub = userinfo.get("sub")
    email = (userinfo.get("email") or "").lower() or None
    name = userinfo.get("name")
    if not sub or not email:
        return _login_error_redirect(
            "missing_claims",
            "OAuth provider did not return required claims (sub, email)",
        )

    rec = AuthorizedUser.objects.filter(google_sub=sub).first()
    if rec is None:
        rec = AuthorizedUser.objects.filter(email=email).first()

    if rec is None:
        # Auto-provisioning requires BOTH: not in production AND an explicit
        # opt-in flag. Never derive privileges from APP_ENV alone.
        if not cfg["allow_auto_provision_owner"] or cfg["is_production"]:
            return _login_error_redirect(
                "unauthorized",
                f"{email} is not authorised to access this dashboard",
            )
        rec = AuthorizedUser.objects.create(
            email=email,
            name=name,
            role="owner",
            markets=[],
            brands=[],
            created_at=datetime.now(timezone.utc),
        )

    # Link the Google `sub` to this record on first sign-in. Guard against
    # the `google_sub` unique constraint colliding with another account that
    # happens to share the email — this happens if an admin pre-provisioned
    # the user by email and a different Google identity later signs in.
    update_fields: list[str] = []
    if not rec.google_sub:
        rec.google_sub = sub
        update_fields.append("google_sub")
        if not rec.identity_provider:
            rec.identity_provider = "google"
            update_fields.append("identity_provider")
    if update_fields:
        try:
            rec.save(update_fields=update_fields)
        except IntegrityError:
            logger.warning(
                "google_sub collision linking %s to sub=%s", email, sub
            )
            return _login_error_redirect(
                "account_conflict",
                "This Google account is already linked to a different user.",
            )

    request.session["user"] = {
        "provider": provider,
        "sub": sub,
        "email": rec.email,
        "name": rec.name or name or email,
        "role": rec.role,
    }

    landing = _safe_next(request.session.pop("post_login_redirect", "/"))
    return HttpResponseRedirect(cfg["frontend_base_url"].rstrip("/") + landing)


@api_view(["POST"])
@permission_classes([AllowAny])
def logout(request):
    request.session.flush()
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes([AllowAny])
def session_view(request):
    user = request.session.get("user")
    if not user:
        return Response({"authenticated": False})
    return Response({"authenticated": True, "user": user})
