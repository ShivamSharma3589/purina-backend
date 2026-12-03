from __future__ import annotations

from django.db import connection
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached

_FILTER_COLUMNS = {
    "platform": "platform",
    "country": "country",
    "intent": "intent_stage",
    "momentum": "momentum",
    "brand": "brand",
    "category": "category",
}


def _int(value: str | None, default: int, lo: int, hi: int) -> int:
    try:
        v = int(value) if value is not None else default
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


@api_view(["GET"])
@cached("api_signals")
def api_signals(request):
    months = _int(request.query_params.get("months"), 1, 1, 24)
    limit = _int(request.query_params.get("limit"), 500, 1, 2000)
    offset = _int(request.query_params.get("offset"), 0, 0, 10_000_000)
    trends = (request.query_params.get("trends") or "0") == "1"

    where_parts: list[str] = []
    extra_params: list[object] = []
    for query_key, column in _FILTER_COLUMNS.items():
        val = request.query_params.get(query_key)
        if val:
            where_parts.append(f"s.{column} = %s")
            extra_params.append(val)
    where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    trend_select = (
        "ARRAY_AGG(w.volume ORDER BY w.month_start) AS trend"
        if trends else "ARRAY[]::BIGINT[] AS trend"
    )
    trend_join = ""
    trend_join_params: list[object] = []
    if trends:
        trend_join = """
            LEFT JOIN keyword_monthly w
              ON w.signal_id = s.signal_id
             AND w.month_start >= date_trunc(
                 'month', current_date - make_interval(months => GREATEST(%s, 12))
             )
        """
        trend_join_params = [months]

    tags_cte = """
        tags_cte AS (
            SELECT signal_id,
                   jsonb_object_agg(dimension, value) AS tags
            FROM keyword_tags
            GROUP BY signal_id
        ),
    """

    sql = f"""
        WITH
        {tags_cte}
        period AS (
            SELECT signal_id,
                   SUM(volume)::BIGINT AS total_volume,
                   AVG(volume)         AS avg_volume
            FROM keyword_monthly
            WHERE month_start >= date_trunc('month', current_date - make_interval(months => %s))
            GROUP BY signal_id
        ),
        prior AS (
            SELECT signal_id,
                   AVG(volume) AS avg_volume
            FROM keyword_monthly
            WHERE month_start <  date_trunc('month', current_date - make_interval(months => %s))
              AND month_start >= date_trunc('month', current_date - make_interval(months => (%s * 2)))
            GROUP BY signal_id
        )
        SELECT
            s.signal_id    AS id,
            s.keyword,
            s.platform,
            s.category,
            s.brand,
            s.country,
            s.intent_stage AS "intentStage",
            s.momentum,
            COALESCE(p.total_volume, s.volume_current) AS volume,
            ROUND(
                CASE
                    WHEN COALESCE(pr.avg_volume, 0) > 0
                    THEN ((COALESCE(p.avg_volume, 0) - pr.avg_volume) / pr.avg_volume * 100)::numeric
                    ELSE s.delta_pct::numeric
                END, 1
            )::float AS delta,
            COALESCE(s.related_terms, ARRAY[]::TEXT[]) AS "relatedTerms",
            {trend_select},
            COALESCE(t_agg.tags, '{{}}'::jsonb) AS tags
        FROM keyword_signals s
        LEFT JOIN period  p   ON p.signal_id  = s.signal_id
        LEFT JOIN prior   pr  ON pr.signal_id = s.signal_id
        LEFT JOIN tags_cte t_agg ON t_agg.signal_id = s.signal_id
        {trend_join}
        {where_sql}
        GROUP BY
            s.signal_id, s.keyword, s.platform, s.category, s.brand,
            s.country, s.intent_stage, s.momentum, s.volume_current,
            s.delta_pct, s.related_terms, p.total_volume, p.avg_volume,
            pr.avg_volume, t_agg.tags
        ORDER BY volume DESC NULLS LAST
        LIMIT %s OFFSET %s
    """

    # Parameter order must match the placeholders top-to-bottom.
    params: list[object] = [months, months, months, *trend_join_params, *extra_params, limit, offset]

    with connection.cursor() as cur:
        cur.execute(sql, params)
        cols = [c.name for c in cur.description]
        signals = [dict(zip(cols, row)) for row in cur.fetchall()]

    for s in signals:
        s.setdefault("trend", [])
        s.setdefault("relatedTerms", [])
        s.setdefault("tags", {})

    return Response({
        "source": "postgres",
        "signals": signals,
        "page": {"limit": limit, "offset": offset, "returned": len(signals)},
    })
