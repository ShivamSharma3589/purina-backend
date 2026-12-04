"""DRF authentication — resolve the BFF session cookie to an authorised user.

There is exactly one way into this API: the OAuth flow in
`api.views.auth_views` stores the identity in a server-side session, and every
later request is mapped back to a row in `authorized_users`.
"""
from __future__ import annotations

from dataclasses import dataclass

from rest_framework import authentication, exceptions
from rest_framework.authentication import CSRFCheck

from .models import AuthorizedUser
from .services.users import dev_user, lookup_user


@dataclass(frozen=True)
class CurrentUser:
    """The request's user. Always backed by an `authorized_users` row."""

    record: AuthorizedUser

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def email(self) -> str:
        return self.record.email

    @property
    def role(self) -> str | None:
        return self.record.role

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"

    @property
    def is_admin(self) -> bool:
        return self.role in {"owner", "admin"}


class SessionAuthentication(authentication.BaseAuthentication):
    """Authenticate from the session cookie, else fall back to the dev user.

    Returns None when there is no session, or when the session's identity is
    no longer in `authorized_users` (access revoked) — the permission classes
    then reject the request.
    """

    def authenticate(self, request):
        session_user = request.session.get("user") or {}
        if session_user:
            record = lookup_user(
                sub=session_user.get("sub"), email=session_user.get("email")
            )
        else:
            record = dev_user()
        if record is None:
            return None
        # Only a request the browser authenticates by cookie can be forged.
        self.enforce_csrf(request)
        return (CurrentUser(record), None)

    def enforce_csrf(self, request) -> None:
        """Require the CSRF token on unsafe methods.

        `APIView` is csrf_exempt, so Django's `CsrfViewMiddleware` never sees
        these views and a cookie-authenticated write would otherwise be
        forgeable from another site. Safe methods pass straight through. This
        is the same check DRF's own `SessionAuthentication` runs.
        """

        def dummy_get_response(_request):
            return None

        check = CSRFCheck(dummy_get_response)
        check.process_request(request)  # populates request.META["CSRF_COOKIE"]
        reason = check.process_view(request, None, (), {})
        if reason:
            raise exceptions.PermissionDenied(f"CSRF failed: {reason}")

    def authenticate_header(self, request):
        # Any non-None value makes DRF answer 401 rather than 403 for an
        # anonymous request, which is what the SPA's axios interceptor
        # listens for to clear its session.
        return "Cookie"
