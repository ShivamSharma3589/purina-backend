"""POST /api/chat — port of `app/routers/chat.py`."""
from __future__ import annotations

import json
from typing import Any

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException, ParseError
from rest_framework.response import Response

from ..serializers import ChatRequestSerializer
from ..services import bigquery as bq
from ..services.periods import window
from ..services.scope import scope_clauses


SYSTEM_PROMPT = (
    "You are a data analyst assistant embedded in Nestlé's Consumer Intent Modelling (CIM) dashboard. "
    "The dashboard tracks keyword search signals across Google, TikTok, Amazon, Pinterest, Instagram, YouTube, and ChatGPT. "
    "Each signal has: keyword, platform, category, brand, country market (UK/DE/FR/IT/US), "
    "intentStage (awareness | consideration | purchase), "
    "momentum (rising | stable | declining), "
    "volume (search volume in the selected period), and delta (% change vs prior equivalent period).\n\n"
    "Answer concisely using only the data provided. Use specific numbers. "
    "Format key figures in **bold**. Keep lists to 3–5 items. "
    "Be direct — skip preambles. If asked something the data doesn't cover, say so briefly."
)


class _ServiceUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "AI chat not configured"


class _BadGateway(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "AI error"


@api_view(["POST"])
def api_chat(request):
    cfg = settings.CIM_SETTINGS
    if not cfg["anthropic_api_key"]:
        raise _ServiceUnavailable("AI chat not configured — set ANTHROPIC_API_KEY")

    body = ChatRequestSerializer(data=request.data)
    body.is_valid(raise_exception=True)
    data = body.validated_data

    if not data["question"].strip():
        raise ParseError("No question provided")

    try:
        import anthropic
    except ImportError as exc:
        raise _ServiceUnavailable("anthropic package missing") from exc

    context_str = _build_context(data["period"], data["filters"], request.user)
    client = anthropic.Anthropic(api_key=cfg["anthropic_api_key"])

    try:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{
                "role": "user",
                "content": f"Data snapshot:\n{context_str}\n\nQuestion: {data['question']}",
            }],
        )
        return Response({"answer": msg.content[0].text})
    except Exception as exc:  # noqa: BLE001
        raise _BadGateway(f"AI error: {exc}") from exc


def _build_context(period: int, filters: dict[str, list[str]], user) -> str:
    signals = _chat_signals(period, filters, user)
    if not signals:
        return "No signals available for the current filters."

    total_vol = sum(s.get("volume") or 0 for s in signals)
    rising = [s for s in signals if s.get("momentum") == "rising"]
    declining = [s for s in signals if s.get("momentum") == "declining"]

    cat_vol: dict[str, int] = {}
    plat_vol: dict[str, int] = {}
    brand_vol: dict[str, int] = {}
    country_vol: dict[str, int] = {}
    intent_counts = {"awareness": 0, "consideration": 0, "purchase": 0}

    for s in signals:
        v = s.get("volume") or 0
        for d, k in [
            (cat_vol, "category"), (plat_vol, "platform"),
            (brand_vol, "brand"), (country_vol, "country"),
        ]:
            key = s.get(k) or ""
            d[key] = d.get(key, 0) + v
        stage = s.get("intentStage") or ""
        if stage in intent_counts:
            intent_counts[stage] += 1

    def top(d: dict[str, int], n: int = 5) -> list[dict[str, Any]]:
        return [
            {"name": k, "volume": v}
            for k, v in sorted(d.items(), key=lambda x: x[1], reverse=True)[:n]
        ]

    active_filters = {k: v for k, v in filters.items() if v}

    return json.dumps({
        "period_months": period,
        "active_filters": active_filters or "none",
        "summary": {
            "total_signals": len(signals),
            "total_volume": total_vol,
            "rising_signals": len(rising),
            "declining_signals": len(declining),
            "intent_distribution": intent_counts,
        },
        "top_categories": top(cat_vol),
        "top_platforms": top(plat_vol, 6),
        "top_brands": top(brand_vol),
        "markets": top(country_vol, 10),
        "top_rising_keywords": [
            {"keyword": s.get("keyword"), "platform": s.get("platform"),
             "delta": s.get("delta"), "volume": s.get("volume"),
             "category": s.get("category"), "brand": s.get("brand")}
            for s in sorted(rising, key=lambda x: x.get("delta") or 0, reverse=True)[:10]
        ],
        "top_keywords_by_volume": [
            {"keyword": s.get("keyword"), "platform": s.get("platform"),
             "volume": s.get("volume"), "delta": s.get("delta"),
             "intentStage": s.get("intentStage"), "momentum": s.get("momentum"),
             "brand": s.get("brand"), "country": s.get("country")}
            for s in sorted(signals, key=lambda x: x.get("volume") or 0, reverse=True)[:15]
        ],
    }, indent=2, default=str)


def _chat_signals(period: int, filters: dict[str, list[str]], user) -> list[dict]:
    current_from, prior_from = window(period)
    params: dict[str, object] = {
        "current_from": current_from,
        "prior_from": prior_from,
    }

    where: list[str] = []
    for column, key in [
        ("platform", "platform"), ("country", "market"), ("intent_stage", "intent"),
        ("momentum", "momentum"), ("brand", "brand"), ("category", "category"),
    ]:
        values = [v for v in (filters.get(key) or []) if v]
        if values:
            where.append(f"s.{column} IN UNNEST(@{key})")
            params[key] = values
    scope_sql, scope_params = scope_clauses(
        user, brand_column="s.brand", country_column="s.country"
    )
    where += scope_sql
    params.update(scope_params)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    sql = f"""
        WITH
        period AS (
            SELECT signal_id, SUM(volume) AS total_volume, AVG(volume) AS avg_volume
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
        SELECT s.keyword, s.platform, s.category, s.brand, s.country,
               s.intent_stage AS intentStage, s.momentum,
               COALESCE(p.total_volume, s.volume_current) AS volume,
               ROUND(
                   CASE
                       WHEN COALESCE(pr.avg_volume, 0) > 0
                       THEN (COALESCE(p.avg_volume, 0) - pr.avg_volume) / pr.avg_volume * 100
                       ELSE s.delta_pct
                   END, 1
               ) AS delta
        FROM {bq.table('keyword_signals')} s
        LEFT JOIN period p  ON p.signal_id  = s.signal_id
        LEFT JOIN prior  pr ON pr.signal_id = s.signal_id
        {where_sql}
        ORDER BY volume DESC NULLS LAST
        LIMIT 100
    """
    return bq.query(sql, params)
