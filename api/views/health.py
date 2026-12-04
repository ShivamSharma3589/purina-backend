"""Health endpoints — port of `app/routers/health.py`."""
from __future__ import annotations

from django.conf import settings
from django.db import connection
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..cache import cache_stats
from ..services import bigquery as bq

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
    """Liveness. Touches nothing, so an orchestrator can poll it cheaply."""
    return Response({
        "status": "ok",
        "env": settings.CIM_SETTINGS["app_env"],
        "database_url_set": bool(settings.DATABASES["default"].get("NAME")),
    })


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
        "bigquery": bq.ping(),
        "cache": cache_stats(),
        "tables": tables,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def features(request):
    return Response({"chat": bool(settings.CIM_SETTINGS["anthropic_api_key"])})
