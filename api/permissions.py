"""Role gates layered on top of DRF's `IsAuthenticated`.

`request.user` is an `api.authentication.CurrentUser`, so both checks read the
role straight off the `authorized_users` row. It is None when unauthenticated.
"""
from __future__ import annotations

from rest_framework.permissions import BasePermission


class IsAdmin(BasePermission):
    message = "Admin access required"

    def has_permission(self, request, view):
        return bool(getattr(request.user, "is_admin", False))


class IsOwner(BasePermission):
    message = "Owner access required"

    def has_permission(self, request, view):
        return bool(getattr(request.user, "is_owner", False))
