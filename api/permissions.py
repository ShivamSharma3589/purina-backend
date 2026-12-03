from __future__ import annotations

from rest_framework.permissions import BasePermission


class IsAuthenticatedUser(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(user and getattr(user, "is_authenticated", False))


class IsAdmin(BasePermission):
    message = "Admin access required"

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(user and getattr(user, "is_admin", False))


class IsOwner(BasePermission):
    message = "Owner access required"

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(user and getattr(user, "is_owner", False))


class AllowAny(BasePermission):
    def has_permission(self, request, view):
        return True
