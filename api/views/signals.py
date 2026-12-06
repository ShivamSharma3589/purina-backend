"""GET /api/signals — keyword signals with period volume, delta and tags."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services import bigquery as bq
from ..services.periods import clamp_int, window
from ..services.scope import scope_clauses

_FILTER_COLUMNS = {
    "platform": "platform",
    "country": "country",
    "intent": "intent_stage",
    "momentum": "momentum",
    "brand": "brand",
    "category": "category",
}


@api_view(["GET"])
@cached("api_signals")
def api_signals(request):
    months = clamp_int(request.query_params.get("months"), 1, 1, 24)
    limit = clamp_int(request.query_params.get("limit"), 500, 1, 2000)
    offset = clamp_int(request.query_params.get("offset"), 0, 0, 10_000_000)
    trends = (request.query_params.get("trends") or "0") == "1"

    current_from, prior_from = window(months)
    params: dict[str, object] = {
        "current_from": current_from,
        "prior_from": prior_from,
        "limit": limit,
        "offset": offset,
    }

    where_parts: list[str] = []
    for query_key, column in _FILTER_COLUMNS.items():
        value = request.query_params.get(query_key)
        if value:
            where_parts.append(f"s.{column} = @{query_key}")
            params[query_key] = value
    scope_sql, scope_params = scope_clauses(
        request.user, brand_column="s.brand", country_column="s.country"
    )
    where_parts += scope_sql
    params.update(scope_params)
    where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""


    # The sparkline always covers at least 12 months, whatever the window.
    trend_cte = ""
    trend_join = ""
    trend_select = "CAST(NULL AS ARRAY<INT64>) AS trend"
    if trends:
        params["trend_from"] = window(max(months, 12))[0]
        trend_cte = f"""
        trend AS (
            SELECT signal_id,
                   ARRAY_AGG(volume IGNORE NULLS ORDER BY month_start) AS trend
            FROM {bq.table('keyword_monthly')}
            WHERE month_start >= @trend_from
            GROUP BY signal_id
        ),"""
        trend_join = "LEFT JOIN trend t ON t.signal_id = s.signal_id"
        trend_select = "t.trend AS trend"

    sql = f"""
        WITH{trend_cte}
        tags_agg AS (
            SELECT signal_id, ARRAY_AGG(STRUCT(dimension, value)) AS tags
            FROM {bq.table('keyword_tags')}
            GROUP BY signal_id
        ),
        period AS (
            SELECT signal_id,
                   SUM(volume) AS total_volume,
                   AVG(volume) AS avg_volume
            FROM {bq.table('keyword_monthly')}
            WHERE month_start >= @current_from
            GROUP BY signal_id
        ),
        prior AS (
            SELECT signal_id, AVG(volume) AS avg_volume
            FROM {bq.table('keyword_monthly')}
            WHERE month_start <  @current_from
              AND month_start >= @prior_from
            GROUP BY signal_id
        )
        SELECT
            s.signal_id    AS id,
            s.keyword,
            s.platform,
            s.category,
            s.brand,
            s.country,
            s.intent_stage AS intentStage,
            s.momentum,
            COALESCE(p.total_volume, s.volume_current) AS volume,
            ROUND(
                CASE
                    WHEN COALESCE(pr.avg_volume, 0) > 0
                    THEN (COALESCE(p.avg_volume, 0) - pr.avg_volume) / pr.avg_volume * 100
                    ELSE s.delta_pct
                END, 1
            ) AS delta,
            s.related_terms AS relatedTerms,
            {trend_select},
            g.tags AS tags
        FROM {bq.table('keyword_signals')} s
        LEFT JOIN period   p  ON p.signal_id  = s.signal_id
        LEFT JOIN prior    pr ON pr.signal_id = s.signal_id
        LEFT JOIN tags_agg g  ON g.signal_id  = s.signal_id
        {trend_join}
        {where_sql}
        ORDER BY volume DESC NULLS LAST
        LIMIT @limit OFFSET @offset
    """

    signals = [_shape(row) for row in bq.query(sql, params)]
    return Response({
        "source": "bigquery",
        "signals": signals,
        "page": {"limit": limit, "offset": offset, "returned": len(signals)},
    })


def _shape(row: dict) -> dict:
    """Arrays and the tag structs become what the SPA expects."""
    row["relatedTerms"] = list(row.get("relatedTerms") or [])
    row["trend"] = [int(v) for v in (row.get("trend") or [])]
    row["tags"] = {
        t["dimension"]: t["value"]
        for t in (row.get("tags") or [])
        if t.get("dimension") is not None
    }
    return row
