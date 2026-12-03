"""Comparison views from materialized."""
from __future__ import annotations

from django.db import connection
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached


def _matview(name: str) -> list[dict]:
    with connection.cursor() as cur:
        cur.execute(f"SELECT * FROM {name}")
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def _platform_weekly_trends(months: int = 12) -> dict[str, list[int]]:
    """Total monthly volume per platform for the last `months` full months.

    Returned dict maps `platform` → chronological list of volumes. Used by
    `api_platform_pulse` to draw the card sparklines client-side.
    """
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT s.platform,
                   date_trunc('month', m.month_start)::date AS month_start,
                   COALESCE(SUM(m.volume), 0)::bigint       AS volume
              FROM keyword_signals s
              JOIN keyword_monthly m ON m.signal_id = s.signal_id
             WHERE m.month_start >= date_trunc(
                       'month',
                       current_date - make_interval(months => %s)
                   )
             GROUP BY s.platform, month_start
             ORDER BY s.platform, month_start
            """,
            [months],
        )
        by_platform: dict[str, list[int]] = {}
        for platform, _month, volume in cur.fetchall():
            by_platform.setdefault(platform, []).append(int(volume or 0))
    return by_platform


@api_view(["GET"])
@cached("api_platform_pulse")
def api_platform_pulse(request):
    """Return the platform pulse data.
    TODO: check if the brand is provided in request, if yes, then extract that brand related data
    otherwise check for all the brands
    find the signals total volume per platform for the period mentioned in the request
    if no period is provided, then default to 12 months
    and percentage change in volume for the period mentioned in the request    
    """
    # brand_id = request.query_params.get("brand_id")
    # months = int(request.query_params.get("months", 12))
    
    # # Get active signals filtered by brand if provided
    # signals = Signal.objects.filter(active=True, deleted=False)
    # if brand_id:
    #     signals = signals.filter(brand_id=brand_id)
    
    # signal_ids = signals.values_list("signal_id", flat=True)
    
    # # Get keyword volumes for the signals
    # volumes = KeywordVolume.objects.filter(signal_id__in=signal_ids)
    
    # # Aggregate volume per platform
    # platform_data = {}
    # for volume in volumes:
    #     signal = Signal.objects.get(signal_id=volume.signal_id)
    #     platform = signal.platform
    #     if platform not in platform_data:
    #         platform_data[platform] = {
    #             "platform": platform,
    #             "total_volume": 0,
    #             "brand_count": set(),
    #             "weekly_trend": trends.get(platform, []) if 'trends' in locals() else []
    #         }
    #     platform_data[platform]["total_volume"] += volume.volume or 0
    #     platform_data[platform]["brand_count"].add(signal.brand_id)
    
    # # Convert brand_count set to count
    # for platform in platform_data:
    #     platform_data[platform]["brand_count"] = len(platform_data[platform]["brand_count"])
    
    # trends = _platform_weekly_trends(months)
    # rows = list(platform_data.values())
    
    # return Response({"source": "django_orm", "rows": rows})
    # all_signals = Signal.objects.filter(active=True, deleted=False)
    

    rows = _matview("v_platform_pulse")
    trends = _platform_weekly_trends()
    for row in rows:
        row["weekly_trend"] = trends.get(row.get("platform"), [])
    return Response({"source": "postgres", "rows": rows})


@api_view(["GET"])
@cached("api_brand_market_matrix")
def api_brand_market_matrix(request):
    return Response({"source": "postgres", "rows": _matview("v_brand_market_matrix")})


@api_view(["GET"])
@cached("api_brand_platform_matrix")
def api_brand_platform_matrix(request):
    return Response({"source": "postgres", "rows": _matview("v_brand_platform_matrix")})


@api_view(["GET"])
@cached("api_intent_funnel")
def api_intent_funnel(request):
    return Response({"source": "postgres", "rows": _matview("v_intent_funnel")})


@api_view(["GET"])
@cached("api_signal_momentum")
def api_signal_momentum(request):
    return Response({"source": "postgres", "rows": _matview("v_signal_momentum")})


@api_view(["GET"])
@cached("api_category_intent")
def api_category_intent(request):
    return Response({"source": "postgres", "rows": _matview("v_category_intent")})
