"""User management endpoints."""
from __future__ import annotations

from datetime import datetime, timezone

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from ..models import AuthorizedUser
from ..permissions import IsAdmin, IsAuthenticatedUser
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


@api_view(["GET"])
@permission_classes([IsAuthenticatedUser])
def current_user(request):
    rec = getattr(request.user, "record", None)
    if rec is None:
        raise PermissionDenied("Not authorised")
    return Response(UserOutSerializer(_serialize(rec)).data)


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAdmin])
def users_collection(request):
    if request.method == "GET":
        qs = AuthorizedUser.objects.order_by("role", "email")
        return Response([UserOutSerializer(_serialize(r)).data for r in qs])

    if request.method == "POST":
        payload = UserCreateSerializer(data=request.data)
        
        payload.is_valid(raise_exception=True)
        email = payload.validated_data["email"].lower()
        if AuthorizedUser.objects.filter(email=email).exists():
            return Response({"detail": "User already exists"}, status=status.HTTP_409_CONFLICT)
        rec = AuthorizedUser.objects.create(
            email=email,
            name=payload.validated_data.get("name") or "",
            role=payload.validated_data["role"],
            markets=payload.validated_data["markets"],
            brands=payload.validated_data["brands"],
            created_at=datetime.now(timezone.utc),
        )
        return Response(UserOutSerializer(_serialize(rec)).data, status=status.HTTP_201_CREATED)

    # DELETE — email comes from query string for parity with FastAPI.
    email = (request.query_params.get("email") or "").strip().lower()
    if len(email) < 3:
        raise NotFound("email is required")
    rec = AuthorizedUser.objects.filter(email=email).first()
    if rec:
        rec.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
