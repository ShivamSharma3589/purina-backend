"""Intent Overview routes — port of `app/routers/intent_overview.py`."""
from __future__ import annotations

from collections import defaultdict

from django.db import connection
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services.brands import canonical_brand, nestle_brands
from ..services.forecast import add_months, linear_forecast


def _fetch(sql: str, params: list[object]) -> list[dict]:
    with connection.cursor() as cur:
        cur.execute(sql, params)
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def _country_brand_where(country: str, brand: str) -> tuple[str, list[object]]:
    conds: list[str] = []
    params: list[object] = []
    if country and country.lower() != "all":
        conds.append("s.country = %s")
        params.append(country)
    if brand and brand.lower() not in ("all", "nestle", ""):
        conds.append("s.brand = %s")
        params.append(canonical_brand(brand))
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    return where, params


@api_view(["GET"])
@cached("api_search_volume_annual")
def api_search_volume_annual(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")
    where, params = _country_brand_where(country, brand)
    sql = f"""
        SELECT s.platform,
               EXTRACT(YEAR FROM m.month_start)::int   AS year,
               ROUND((SUM(m.volume) / 1000.0)::numeric, 1)::float AS volume_000s,
               FALSE AS is_forecast
        FROM keyword_monthly m
        JOIN keyword_signals s ON s.signal_id = m.signal_id
        {where}
        GROUP BY s.platform, year
        ORDER BY s.platform, year
    """
    return Response({"source": "postgres", "rows": _fetch(sql, params)})


@api_view(["GET"])
@cached("api_search_volume_monthly")
def api_search_volume_monthly(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")
    where, params = _country_brand_where(country, brand)
    sql = f"""
        SELECT s.platform,
               m.month_start,
               ROUND((SUM(m.volume) / 1000.0)::numeric, 2)::float AS volume_000s
        FROM keyword_monthly m
        JOIN keyword_signals s ON s.signal_id = m.signal_id
        {where}
        GROUP BY s.platform, m.month_start
        ORDER BY s.platform, m.month_start
    """
    raw = _fetch(sql, params)

    by_platform: dict[str, list[dict]] = defaultdict(list)
    for row in raw:
        by_platform[row["platform"]].append(row)

    N_FORECAST = 6
    result: list[dict] = []
    for platform, prows in by_platform.items():
        prows.sort(key=lambda r: r["month_start"])
        for r in prows:
            ms = r["month_start"]
            result.append({
                "platform": platform,
                "month": ms.strftime("%Y-%m"),
                "label": ms.strftime("%b '%y"),
                "volume_000s": float(r["volume_000s"]),
                "is_forecast": False,
            })
        volumes = [float(r["volume_000s"]) for r in prows]
        if not prows:
            continue
        last_ms = prows[-1]["month_start"]
        for i, vol in enumerate(linear_forecast(volumes, N_FORECAST)):
            fm = add_months(last_ms, i + 1)
            result.append({
                "platform": platform,
                "month": fm.strftime("%Y-%m"),
                "label": fm.strftime("%b '%y"),
                "volume_000s": round(vol, 2),
                "is_forecast": True,
            })
    result.sort(key=lambda r: (r["month"], r["platform"]))
    return Response({"source": "postgres", "rows": result})


@api_view(["GET"])
@cached("api_brand_share")
def api_brand_share(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")

    if brand and brand.lower() not in ("all", "nestle", ""):
        nestle_list = [canonical_brand(brand)]
    else:
        nestle_list = nestle_brands()

    params: list[object] = [nestle_list]
    extra = ""
    if country and country.lower() != "all":
        extra = "AND s.country = %s"
        params.append(country)

    sql = f"""
        WITH vols AS (
            SELECT s.platform,
                   CASE WHEN s.brand = ANY(%s)
                        THEN 'nestle' ELSE 'competitor' END AS brand_group,
                   SUM(s.volume_current)::BIGINT AS volume
            FROM keyword_signals s
            WHERE s.brand IS NOT NULL {extra}
            GROUP BY 1, 2
        ),
        totals AS (
            SELECT platform, SUM(volume) AS total FROM vols GROUP BY 1
        )
        SELECT t.platform,
               ROUND((COALESCE(n.volume, 0)::numeric
                      / NULLIF(t.total, 0) * 100), 1)::float AS nestle_share_pct,
               ROUND((COALESCE(c.volume, 0)::numeric
                      / NULLIF(t.total, 0) * 100), 1)::float AS competitor_share_pct
        FROM totals t
        LEFT JOIN (SELECT platform, volume FROM vols WHERE brand_group = 'nestle')     n USING (platform)
        LEFT JOIN (SELECT platform, volume FROM vols WHERE brand_group = 'competitor') c USING (platform)
        ORDER BY t.platform
    """
    return Response({"source": "postgres", "rows": _fetch(sql, params)})


@api_view(["GET"])
@cached("api_market_share")
def api_market_share(request):
    country = request.query_params.get("country", "all")
    nestle_list = nestle_brands()
    # Placeholder order matches the SQL: ANY(%s) first, then optional country.
    params: list[object] = [nestle_list]
    extra = ""
    if country and country.lower() != "all":
        extra = "AND country = %s"
        params.append(country)

    sql = f"""
        SELECT brand,
               ROUND(
                  (SUM(volume_current)::numeric
                   / NULLIF(SUM(SUM(volume_current)) OVER (), 0) * 100),
                  1
               )::float AS share_pct,
               (brand = ANY(%s)) AS is_nestle
        FROM keyword_signals
        WHERE brand IS NOT NULL {extra}
        GROUP BY brand
        ORDER BY share_pct DESC NULLS LAST
    """
    return Response({"source": "postgres", "rows": _fetch(sql, params)})
