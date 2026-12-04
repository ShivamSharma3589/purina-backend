"""Workbook parsing + BigQuery load for the concept upload.

keywordtools.io enrichment is still a stub, as in the FastAPI original.
BigQuery has no multi-statement transaction, so the loads below are applied
in sequence: a failure part-way can leave taxonomy updated and concepts not.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

import openpyxl

from . import bigquery as bq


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
    """Replace the tree wholesale, as the Postgres version did."""
    seen: dict[tuple[str, ...], str] = {}
    nodes: list[dict] = []
    for r in rows:
        for depth in range(1, len(r.path) + 1):
            sub_path = tuple(r.path[:depth])
            if sub_path in seen:
                continue
            node_id = hashlib.md5("|".join(sub_path).encode()).hexdigest()[:16]
            seen[sub_path] = node_id
            nodes.append({
                "node_id": node_id,
                "parent_id": seen.get(sub_path[:-1]) if depth > 1 else None,
                "level": depth - 1,
                "label": sub_path[-1],
                "category_key": r.category_key if depth == len(r.path) else None,
                "sort_order": depth,
            })

    bq.execute_dml(f"DELETE FROM {bq.table('taxonomy')} WHERE TRUE")
    if not nodes:
        return
    bq.execute_dml(
        f"""
        INSERT INTO {bq.table('taxonomy')}
            (node_id, parent_id, level, label, category_key, sort_order)
        SELECT JSON_VALUE(r, '$.node_id'),
               JSON_VALUE(r, '$.parent_id'),
               CAST(JSON_VALUE(r, '$.level') AS INT64),
               JSON_VALUE(r, '$.label'),
               JSON_VALUE(r, '$.category_key'),
               CAST(JSON_VALUE(r, '$.sort_order') AS INT64)
        FROM UNNEST(JSON_QUERY_ARRAY(@rows)) AS r
        """,
        {"rows": json.dumps(nodes)},
    )


def _load_concepts(concepts: list[_ParsedConcept]) -> None:
    if not concepts:
        return

    # MERGE rejects duplicate source keys, so the last row for a signal wins.
    by_id: dict[str, _ParsedConcept] = {c.signal_id: c for c in concepts}

    signal_rows = [
        {
            "signal_id": sid,
            "keyword": c.keyword,
            "platform": c.platform,
            "category": c.category,
            "brand": c.brand,
            "country": c.country,
            "intent_stage": c.intent_stage,
            "momentum": c.momentum,
            "related_terms": c.related_terms,
        }
        for sid, c in by_id.items()
    ]
    bq.execute_dml(
        f"""
        MERGE {bq.table('keyword_signals')} T
        USING (
            SELECT JSON_VALUE(r, '$.signal_id')            AS signal_id,
                   JSON_VALUE(r, '$.keyword')              AS keyword,
                   JSON_VALUE(r, '$.platform')             AS platform,
                   JSON_VALUE(r, '$.category')             AS category,
                   JSON_VALUE(r, '$.brand')                AS brand,
                   JSON_VALUE(r, '$.country')              AS country,
                   JSON_VALUE(r, '$.intent_stage')         AS intent_stage,
                   JSON_VALUE(r, '$.momentum')             AS momentum,
                   JSON_VALUE_ARRAY(r, '$.related_terms')  AS related_terms
            FROM UNNEST(JSON_QUERY_ARRAY(@rows)) AS r
        ) S
        ON T.signal_id = S.signal_id
        WHEN MATCHED THEN UPDATE SET
            keyword       = S.keyword,
            platform      = S.platform,
            category      = S.category,
            brand         = S.brand,
            country       = S.country,
            intent_stage  = S.intent_stage,
            momentum      = S.momentum,
            related_terms = S.related_terms
        WHEN NOT MATCHED THEN INSERT (
            signal_id, keyword, platform, category, brand, country,
            intent_stage, momentum, volume_current, delta_pct, related_terms
        ) VALUES (
            S.signal_id, S.keyword, S.platform, S.category, S.brand, S.country,
            S.intent_stage, S.momentum, 0, 0.0, S.related_terms
        )
        """,
        {"rows": json.dumps(signal_rows)},
    )

    # Tags come from every parsed row, not just the deduped ones, so two rows
    # for one signal still contribute both their tag values — as before.
    seen_tags = {
        (c.signal_id, k, v)
        for c in concepts
        for k, v in c.extras.items()
    }
    tag_rows = [
        {"signal_id": sid, "dimension": k, "value": v}
        for sid, k, v in sorted(seen_tags)
    ]
    bq.execute_dml(
        f"DELETE FROM {bq.table('keyword_tags')} WHERE signal_id IN UNNEST(@ids)",
        {"ids": list(by_id)},
    )
    if not tag_rows:
        return
    bq.execute_dml(
        f"""
        INSERT INTO {bq.table('keyword_tags')} (signal_id, dimension, value)
        SELECT JSON_VALUE(r, '$.signal_id'),
               JSON_VALUE(r, '$.dimension'),
               JSON_VALUE(r, '$.value')
        FROM UNNEST(JSON_QUERY_ARRAY(@rows)) AS r
        """,
        {"rows": json.dumps(tag_rows)},
    )
