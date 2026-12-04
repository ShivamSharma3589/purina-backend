"""Health endpoints: liveness, a detailed check, and the feature flags."""
from __future__ import annotations

from django.conf import settings
from django.db import connection
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..cache import cache_stats
from ..models import AuthorizedUser
from ..services import bigquery as bq

# Analytics tables, all in BigQuery.
_COUNTED = [
    "keyword_signals",
    "keyword_monthly",
    "fact_search_volume_annual",
    "fact_brand_share",
    "fact_market_share",
    "fact_country_signals",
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


def _bigquery_counts() -> dict[str, object]:
    """One job for every analytics table, so the check costs a single query."""
    if not bq.is_configured():
        return {"error": "not configured"}
    union = " UNION ALL ".join(
        # `rows` is a reserved word in BigQuery, hence row_count.
        f"SELECT '{name}' AS table_name, COUNT(*) AS row_count FROM {bq.table(name)}"
        for name in _COUNTED
    )
    try:
        rows = bq.query(f"SELECT * FROM ({union}) ORDER BY table_name")
        return {r["table_name"]: r.get("row_count") for r in rows}
    except Exception as exc:  # noqa: BLE001 — health must stay answerable
        return {"error": exc.__class__.__name__}


@api_view(["GET"])
@permission_classes([AllowAny])
def api_health_detail(request):
    with connection.cursor() as cur:
        cur.execute("SELECT 1")
        database = cur.fetchone() == (1,)

    return Response({
        "status": "ok",
        "database": database,
        "postgres_tables": {"authorized_users": AuthorizedUser.objects.count()},
        "bigquery": bq.ping(),
        "bigquery_tables": _bigquery_counts(),
        "cache": cache_stats(),
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def features(request):
    return Response({"chat": bool(settings.CIM_SETTINGS["anthropic_api_key"])})
