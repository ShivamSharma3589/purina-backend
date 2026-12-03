"""Workbook parsing + Postgres load — port of `app/services/concept_upload.py`.

Uses the Django ORM for the destination tables; keywordtools.io enrichment is
intentionally a stub (same as the FastAPI port).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import openpyxl
from django.db import connection, transaction

from ..models import KeywordSignal, KeywordTag, Taxonomy


class WorkbookError(ValueError):
    """Raised when the uploaded workbook is malformed."""


REQUIRED_CONCEPT_COLUMNS = {
    "keyword", "platform", "category", "brand",
    "country", "intent_stage", "momentum",
}


@dataclass
class _ParsedTaxonomyRow:
    path: list[str]
    category_key: str | None


@dataclass
class _ParsedConcept:
    keyword: str
    platform: str
    category: str
    brand: str | None
    country: str
    intent_stage: str
    momentum: str
    related_terms: list[str] = field(default_factory=list)
    extras: dict[str, str] = field(default_factory=dict)

    @property
    def signal_id(self) -> str:
        h = hashlib.md5(f"{self.keyword}|{self.platform}|{self.country}".encode()).hexdigest()
        return h[:16]


# ── Public API ───────────────────────────────────────────────────


def template_path() -> Path | None:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[4] / "backend" / "Sample Concept Mapping" / "Concept Mapping Upload Template.xlsx",
        here.parents[4] / "Sample Concept Mapping" / "Concept Mapping Upload Template.xlsx",
        here.parents[3] / "Sample Concept Mapping" / "Concept Mapping Upload Template.xlsx",
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


@transaction.atomic
def process_upload(*, workbook: IO[bytes], keywordtools_api_key: str | None) -> dict:
    wb = openpyxl.load_workbook(workbook, data_only=True)
    if "Taxonomy" not in wb.sheetnames or "Concepts" not in wb.sheetnames:
        raise WorkbookError("Workbook must contain 'Taxonomy' and 'Concepts' tabs")

    tax_rows = _parse_taxonomy(wb["Taxonomy"])
    concepts = _parse_concepts(wb["Concepts"])

    _load_taxonomy(tax_rows)
    _load_concepts(concepts)

    enriched = 0
    # TODO: keywordtools enrichment, identical stub to the FastAPI port.

    return {
        "ok": True,
        "taxonomy_nodes": len(tax_rows),
        "concepts_loaded": len(concepts),
        "enriched": enriched,
        "errors": [],
    }


# ── Parsing ──────────────────────────────────────────────────────


def _parse_taxonomy(sheet) -> list[_ParsedTaxonomyRow]:
    headers = [
        str(c.value).strip() if c.value is not None else ""
        for c in next(sheet.iter_rows(min_row=1, max_row=1))
    ]
    if not headers:
        raise WorkbookError("Taxonomy tab has no header row")

    category_idx: int | None = None
    for i, h in enumerate(headers):
        if h.lower() == "category":
            category_idx = i
            break

    rows: list[_ParsedTaxonomyRow] = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        path = [str(v).strip() for v in row if v not in (None, "")]
        if not path:
            continue
        category_key = None
        if category_idx is not None and len(row) > category_idx and row[category_idx]:
            category_key = str(row[category_idx]).strip()
        rows.append(_ParsedTaxonomyRow(path=path, category_key=category_key))
    return rows


def _parse_concepts(sheet) -> list[_ParsedConcept]:
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        headers = [str(h or "").strip() for h in next(rows_iter)]
    except StopIteration as exc:
        raise WorkbookError("Concepts tab is empty") from exc

    normalised = [h.lower().replace(" ", "_") for h in headers]
    missing = REQUIRED_CONCEPT_COLUMNS - set(normalised)
    if missing:
        raise WorkbookError(f"Concepts tab missing required columns: {sorted(missing)}")

    idx = {h: i for i, h in enumerate(normalised)}
    extras_cols = [
        (h, i) for h, i in idx.items()
        if h not in REQUIRED_CONCEPT_COLUMNS and h != "related_terms"
    ]

    concepts: list[_ParsedConcept] = []
    for row in rows_iter:
        if not row or all(v in (None, "") for v in row):
            continue
        kw = (row[idx["keyword"]] or "").strip() if idx["keyword"] < len(row) else ""
        if not kw:
            continue
        c = _ParsedConcept(
            keyword=kw,
            platform=str(row[idx["platform"]] or "").strip(),
            category=str(row[idx["category"]] or "").strip(),
            brand=(str(row[idx["brand"]]).strip() if row[idx["brand"]] else None),
            country=str(row[idx["country"]] or "").strip(),
            intent_stage=str(row[idx["intent_stage"]] or "").strip().lower(),
            momentum=str(row[idx["momentum"]] or "stable").strip().lower(),
        )
        if "related_terms" in idx and idx["related_terms"] < len(row):
            raw = row[idx["related_terms"]]
            if raw:
                c.related_terms = [t.strip() for t in re.split(r"[|,;]", str(raw)) if t.strip()]
        for name, i in extras_cols:
            if i < len(row) and row[i] not in (None, ""):
                c.extras[name] = str(row[i]).strip()
        concepts.append(c)
    return concepts


# ── Persistence ──────────────────────────────────────────────────


def _load_taxonomy(rows: list[_ParsedTaxonomyRow]) -> None:
    Taxonomy.objects.all().delete()

    seen: dict[tuple[str, ...], str] = {}
    bulk: list[Taxonomy] = []
    for r in rows:
        for depth in range(1, len(r.path) + 1):
            sub_path = tuple(r.path[:depth])
            if sub_path in seen:
                continue
            node_id = hashlib.md5("|".join(sub_path).encode()).hexdigest()[:16]
            parent_id = seen.get(sub_path[:-1]) if depth > 1 else None
            seen[sub_path] = node_id

            is_leaf = depth == len(r.path)
            bulk.append(
                Taxonomy(
                    node_id=node_id,
                    parent_id=parent_id,
                    level=depth - 1,
                    label=sub_path[-1],
                    category_key=r.category_key if is_leaf else None,
                    sort_order=depth,
                )
            )
    if bulk:
        Taxonomy.objects.bulk_create(bulk)


def _load_concepts(concepts: list[_ParsedConcept]) -> None:
    if not concepts:
        return

    # Upsert signals via a single INSERT ... ON CONFLICT DO UPDATE so we match
    # the FastAPI behaviour (refresh keyword/category etc. without dropping
    # historical volume rows).
    sql = """
        INSERT INTO keyword_signals (
            signal_id, keyword, platform, category, brand, country,
            intent_stage, momentum, volume_current, delta_pct, related_terms
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (signal_id) DO UPDATE SET
            keyword       = EXCLUDED.keyword,
            platform      = EXCLUDED.platform,
            category      = EXCLUDED.category,
            brand         = EXCLUDED.brand,
            country       = EXCLUDED.country,
            intent_stage  = EXCLUDED.intent_stage,
            momentum      = EXCLUDED.momentum,
            related_terms = EXCLUDED.related_terms
    """
    payload = [
        (
            c.signal_id, c.keyword, c.platform, c.category, c.brand, c.country,
            c.intent_stage, c.momentum, 0, 0.0, c.related_terms or None,
        )
        for c in concepts
    ]
    with connection.cursor() as cur:
        cur.executemany(sql, payload)

    signal_ids = [c.signal_id for c in concepts]
    KeywordTag.objects.filter(signal_id__in=signal_ids).delete()
    tag_rows = [
        KeywordTag(signal_id=c.signal_id, dimension=k, value=v)
        for c in concepts
        for k, v in c.extras.items()
    ]
    if tag_rows:
        KeywordTag.objects.bulk_create(tag_rows, ignore_conflicts=True)


def _bulk_insert_monthly(rows: list[dict]) -> None:
    """Helper for the (to-be-ported) keywordtools enrichment path."""
    if not rows:
        return
    sql = """
        INSERT INTO keyword_monthly (signal_id, month_start, volume)
        VALUES (%s, %s, %s)
        ON CONFLICT (signal_id, month_start) DO UPDATE SET volume = EXCLUDED.volume
    """
    payload = [(r["signal_id"], r["month_start"], r["volume"]) for r in rows]
    with connection.cursor() as cur:
        cur.executemany(sql, payload)
