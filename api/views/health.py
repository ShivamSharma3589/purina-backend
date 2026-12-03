"""Health endpoints — port of `app/routers/health.py`."""
from __future__ import annotations

from django.conf import settings
from django.db import connection
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from ..cache import cache_stats
from ..permissions import AllowAny

_COUNTED = [
    "keyword_signals",
    "fact_search_volume_annual",
    "fact_brand_share",
    "fact_market_share",
    "fact_country_signals",
    "authorized_users",
]


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    cfg = settings.CIM_SETTINGS
    return Response({"status": "ok", "env": cfg["APP_ENV"], "database_url_set": True})


@api_view(["GET"])
@permission_classes([AllowAny])
def api_health_detail(request):
    tables: dict[str, object] = {}
    with connection.cursor() as cur:
        for name in _COUNTED:
            try:
                cur.execute(f"SELECT COUNT(*) FROM {name}")
                tables[name] = cur.fetchone()[0]
            except Exception as exc:  # noqa: BLE001
                tables[name] = f"error: {exc.__class__.__name__}"
    return Response({
        "status": "ok",
        "database": True,
        "cache": cache_stats(),
        "tables": tables,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def features(request):
    cfg = settings.CIM_SETTINGS
    return Response({"chat": bool(cfg["ANTHROPIC_API_KEY"])})
