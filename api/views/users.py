"""User endpoints: the caller's own profile, and owner/admin user management."""
from __future__ import annotations

from django.db import transaction
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ParseError
from rest_framework.response import Response

from ..models import AuthorizedUser
from ..permissions import IsAdmin
from ..serializers import UserCreateSerializer, UserOutSerializer


def _serialize(rec: AuthorizedUser) -> dict:
    return {
        "email": rec.email,
        "name": rec.name,
        "role": rec.role,
        "markets": rec.markets,
        "brands": rec.brands,
        "identity_provider": rec.identity_provider,
        "created_at": rec.created_at,
    }


@ensure_csrf_cookie
@api_view(["GET"])
def current_user(request):
    """The signed-in user's own profile — drives the SPA's access scoping."""
    return Response(UserOutSerializer(_serialize(request.user.record)).data)


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAdmin])
def users_collection(request):
    if request.method == "GET":
        users = AuthorizedUser.objects.order_by("role", "email")
        return Response([UserOutSerializer(_serialize(u)).data for u in users])

    if request.method == "POST":
        payload = UserCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        email = data["email"].lower()
        if AuthorizedUser.objects.filter(email=email).exists():
            return Response(
                {"detail": "User already exists"}, status=status.HTTP_409_CONFLICT
            )
        rec = AuthorizedUser.objects.create(
            email=email,
            name=data.get("name") or "",
            role=data["role"],
            markets=data["markets"],
            brands=data["brands"],
        )
        return Response(
            UserOutSerializer(_serialize(rec)).data, status=status.HTTP_201_CREATED
        )

    # DELETE — the target email comes from the query string.
    email = (request.query_params.get("email") or "").strip().lower()
    if not email:
        raise ParseError("email is required")
    with transaction.atomic():
        target = AuthorizedUser.objects.filter(email=email).first()
        if target is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        # Locking every owner row serialises concurrent deletes, so two
        # admins cannot each remove "not the last" owner at the same time.
        owner_pks = list(
            AuthorizedUser.objects.select_for_update()
            .filter(role="owner")
            .values_list("pk", flat=True)
        )
        if target.pk in owner_pks and len(owner_pks) == 1:
            return Response(
                {"detail": "Cannot delete the last owner"},
                status=status.HTTP_409_CONFLICT,
            )
        target.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
