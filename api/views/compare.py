"""Comparison endpoints, served from the BigQuery views."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services import bigquery as bq
from ..services.periods import window
from ..services.scope import scope_clauses


def _view(name: str) -> list[dict]:
    return bq.query(f"SELECT * FROM {bq.table(name)}")


def _platform_monthly_trends(user, months: int = 12) -> dict[str, list[int]]:
    """`platform` → chronological monthly volumes, for the card sparklines."""
    current_from, _ = window(months)
    scope_sql, scope_params = scope_clauses(
        user, brand_column="s.brand", country_column="s.country"
    )
    scope_where = (" AND " + " AND ".join(scope_sql)) if scope_sql else ""
    rows = bq.query(
        f"""
        SELECT s.platform,
               DATE_TRUNC(m.month_start, MONTH) AS month_start,
               SUM(m.volume) AS volume
        FROM {bq.table('keyword_monthly')} m
        JOIN {bq.table('keyword_signals')} s ON s.signal_id = m.signal_id
        WHERE m.month_start >= @current_from{scope_where}
        GROUP BY s.platform, DATE_TRUNC(m.month_start, MONTH)
        ORDER BY s.platform, DATE_TRUNC(m.month_start, MONTH)
        """,
        {"current_from": current_from, **scope_params},
    )
    by_platform: dict[str, list[int]] = {}
    for row in rows:
        by_platform.setdefault(row["platform"], []).append(int(row["volume"] or 0))
    return by_platform


@api_view(["GET"])
@cached("api_platform_pulse")
def api_platform_pulse(request):
    rows = _view("v_platform_pulse")
    trends = _platform_monthly_trends(request.user)
    for row in rows:
        row["weekly_trend"] = trends.get(row.get("platform"), [])
    return Response({"source": "bigquery", "rows": rows})


@api_view(["GET"])
@cached("api_brand_market_matrix")
def api_brand_market_matrix(request):
    return Response({"source": "bigquery", "rows": _view("v_brand_market_matrix")})


@api_view(["GET"])
@cached("api_brand_platform_matrix")
def api_brand_platform_matrix(request):
    return Response({"source": "bigquery", "rows": _view("v_brand_platform_matrix")})


@api_view(["GET"])
@cached("api_intent_funnel")
def api_intent_funnel(request):
    return Response({"source": "bigquery", "rows": _view("v_intent_funnel")})


@api_view(["GET"])
@cached("api_signal_momentum")
def api_signal_momentum(request):
    return Response({"source": "bigquery", "rows": _view("v_signal_momentum")})


@api_view(["GET"])
@cached("api_category_intent")
def api_category_intent(request):
    return Response({"source": "bigquery", "rows": _view("v_category_intent")})
