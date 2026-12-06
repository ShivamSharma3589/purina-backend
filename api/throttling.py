"""Rate limits for the sign-in endpoints."""
from __future__ import annotations

from rest_framework.throttling import SimpleRateThrottle


class AuthRateThrottle(SimpleRateThrottle):
    """Per-IP cap on /auth/*, so a stolen cookie cannot be brute-forced.

    Keys on the IP even for a signed-in caller: these routes are reachable
    before there is a user to key on.
    """

    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }
