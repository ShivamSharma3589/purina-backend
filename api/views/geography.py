"""GET /api/country-signals — demand per market."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services import bigquery as bq
from ..services.periods import clamp_int, window
from ..services.scope import scope_clauses


@api_view(["GET"])
@cached("api_country_signals")
def api_country_signals(request):
    months = clamp_int(request.query_params.get("months"), 1, 1, 24)
    current_from, prior_from = window(months)
    scope_sql, scope_params = scope_clauses(
        request.user, brand_column="s.brand", country_column="s.country"
    )
    where_sql = ("WHERE " + " AND ".join(scope_sql)) if scope_sql else ""

    sql = f"""
        WITH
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
            s.country AS country_code,
            SUM(COALESCE(p.total_volume, s.volume_current)) AS volume_current,
            ROUND(AVG(
                CASE
                    WHEN COALESCE(pr.avg_volume, 0) > 0
                    THEN (COALESCE(p.avg_volume, 0) - pr.avg_volume) / pr.avg_volume * 100
                    ELSE s.delta_pct
                END
            ), 1) AS delta_pct
        FROM {bq.table('keyword_signals')} s
        LEFT JOIN period p  ON p.signal_id  = s.signal_id
        LEFT JOIN prior  pr ON pr.signal_id = s.signal_id
        {where_sql}
        GROUP BY s.country
        ORDER BY SUM(COALESCE(p.total_volume, s.volume_current)) DESC NULLS LAST
    """
    rows = bq.query(
        sql, {"current_from": current_from, "prior_from": prior_from, **scope_params}
    )
    return Response({"source": "bigquery", "rows": rows})
