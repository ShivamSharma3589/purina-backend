"""GET /api/country-signals — port of `app/routers/geography.py`."""
from __future__ import annotations

from django.db import connection
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached


def _int(value: str | None, default: int, lo: int, hi: int) -> int:
    try:
        v = int(value) if value is not None else default
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


@api_view(["GET"])
@cached("api_country_signals")
def api_country_signals(request):
    months = _int(request.query_params.get("months"), 1, 1, 24)
    sql = """
        WITH
        period AS (
            SELECT signal_id,
                   SUM(volume) AS total_volume,
                   AVG(volume) AS avg_volume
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
            s.country AS country_code,
            SUM(COALESCE(p.total_volume, s.volume_current))::BIGINT AS volume_current,
            ROUND(AVG(CASE
                WHEN COALESCE(pr.avg_volume, 0) > 0
                THEN ((COALESCE(p.avg_volume, 0) - pr.avg_volume) / pr.avg_volume * 100)::numeric
                ELSE s.delta_pct::numeric
            END), 1)::float AS delta_pct
        FROM keyword_signals s
        LEFT JOIN period p  ON p.signal_id  = s.signal_id
        LEFT JOIN prior  pr ON pr.signal_id = s.signal_id
        GROUP BY s.country
        ORDER BY volume_current DESC NULLS LAST
    """
    with connection.cursor() as cur:
        cur.execute(sql, [months, months, months])
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return Response({"source": "postgres", "rows": rows})
