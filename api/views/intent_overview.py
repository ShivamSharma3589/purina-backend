"""Intent Overview endpoints."""
from __future__ import annotations

from collections import defaultdict

from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services import bigquery as bq
from ..services.brands import canonical_brand, nestle_brands
from ..services.forecast import add_months, linear_forecast
from ..services.scope import scope_clauses

_ALL = ("all", "nestle", "")


def _country_brand_where(country: str, brand: str, user) -> tuple[str, dict[str, object]]:
    conds: list[str] = []
    params: dict[str, object] = {}
    scope_sql, scope_params = scope_clauses(
        user, brand_column="s.brand", country_column="s.country"
    )
    conds += scope_sql
    params.update(scope_params)
    if country and country.lower() != "all":
        conds.append("s.country = @country")
        params["country"] = country
    if brand and brand.lower() not in _ALL:
        conds.append("s.brand = @brand")
        params["brand"] = canonical_brand(brand)
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    return where, params


@api_view(["GET"])
@cached("api_search_volume_annual")
def api_search_volume_annual(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")
    where, params = _country_brand_where(country, brand, request.user)
    sql = f"""
        SELECT s.platform,
               EXTRACT(YEAR FROM m.month_start) AS year,
               ROUND(SUM(m.volume) / 1000.0, 1) AS volume_000s,
               FALSE AS is_forecast
        FROM {bq.table('keyword_monthly')} m
        JOIN {bq.table('keyword_signals')} s ON s.signal_id = m.signal_id
        {where}
        GROUP BY s.platform, EXTRACT(YEAR FROM m.month_start)
        ORDER BY s.platform, EXTRACT(YEAR FROM m.month_start)
    """
    return Response({"source": "bigquery", "rows": bq.query(sql, params)})


@api_view(["GET"])
@cached("api_search_volume_monthly")
def api_search_volume_monthly(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")
    where, params = _country_brand_where(country, brand, request.user)
    sql = f"""
        SELECT s.platform,
               m.month_start,
               ROUND(SUM(m.volume) / 1000.0, 2) AS volume_000s
        FROM {bq.table('keyword_monthly')} m
        JOIN {bq.table('keyword_signals')} s ON s.signal_id = m.signal_id
        {where}
        GROUP BY s.platform, m.month_start
        ORDER BY s.platform, m.month_start
    """
    raw = bq.query(sql, params)

    by_platform: dict[str, list[dict]] = defaultdict(list)
    for row in raw:
        by_platform[row["platform"]].append(row)

    n_forecast = 6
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
        if not prows:
            continue
        volumes = [float(r["volume_000s"]) for r in prows]
        last_ms = prows[-1]["month_start"]
        for i, vol in enumerate(linear_forecast(volumes, n_forecast)):
            fm = add_months(last_ms, i + 1)
            result.append({
                "platform": platform,
                "month": fm.strftime("%Y-%m"),
                "label": fm.strftime("%b '%y"),
                "volume_000s": round(vol, 2),
                "is_forecast": True,
            })
    result.sort(key=lambda r: (r["month"], r["platform"]))
    return Response({"source": "bigquery", "rows": result})


@api_view(["GET"])
@cached("api_brand_share")
def api_brand_share(request):
    country = request.query_params.get("country", "all")
    brand = request.query_params.get("brand", "all")

    if brand and brand.lower() not in _ALL:
        nestle_list = [canonical_brand(brand)]
    else:
        nestle_list = nestle_brands()

    params: dict[str, object] = {"nestle": nestle_list}
    conds: list[str] = []
    if country and country.lower() != "all":
        conds.append("s.country = @country")
        params["country"] = country
    scope_sql, scope_params = scope_clauses(
        request.user, brand_column="s.brand", country_column="s.country"
    )
    conds += scope_sql
    params.update(scope_params)
    extra = ("AND " + " AND ".join(conds)) if conds else ""

    sql = f"""
        WITH vols AS (
            SELECT s.platform,
                   IF(s.brand IN UNNEST(@nestle), 'nestle', 'competitor') AS brand_group,
                   SUM(s.volume_current) AS volume
            FROM {bq.table('keyword_signals')} s
            WHERE s.brand IS NOT NULL {extra}
            GROUP BY platform, brand_group
        ),
        totals AS (
            SELECT platform, SUM(volume) AS total FROM vols GROUP BY platform
        )
        SELECT t.platform,
               ROUND(SAFE_DIVIDE(COALESCE(n.volume, 0), t.total) * 100, 1) AS nestle_share_pct,
               ROUND(SAFE_DIVIDE(COALESCE(c.volume, 0), t.total) * 100, 1) AS competitor_share_pct
        FROM totals t
        LEFT JOIN (SELECT platform, volume FROM vols WHERE brand_group = 'nestle')     n USING (platform)
        LEFT JOIN (SELECT platform, volume FROM vols WHERE brand_group = 'competitor') c USING (platform)
        ORDER BY t.platform
    """
    return Response({"source": "bigquery", "rows": bq.query(sql, params)})


@api_view(["GET"])
@cached("api_market_share")
def api_market_share(request):
    country = request.query_params.get("country", "all")
    params: dict[str, object] = {"nestle": nestle_brands()}
    conds: list[str] = []
    if country and country.lower() != "all":
        conds.append("country = @country")
        params["country"] = country
    scope_sql, scope_params = scope_clauses(request.user)
    conds += scope_sql
    params.update(scope_params)
    extra = ("AND " + " AND ".join(conds)) if conds else ""

    sql = f"""
        WITH per_brand AS (
            SELECT brand, SUM(volume_current) AS volume
            FROM {bq.table('keyword_signals')}
            WHERE brand IS NOT NULL {extra}
            GROUP BY brand
        ),
        total AS (SELECT SUM(volume) AS total FROM per_brand)
        SELECT b.brand,
               ROUND(SAFE_DIVIDE(b.volume, t.total) * 100, 1) AS share_pct,
               b.brand IN UNNEST(@nestle) AS is_nestle
        FROM per_brand b
        CROSS JOIN total t
        ORDER BY share_pct DESC NULLS LAST
    """
    return Response({"source": "bigquery", "rows": bq.query(sql, params)})
