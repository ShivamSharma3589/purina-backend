"""GET /api/taxonomy — the client's category tree."""
from __future__ import annotations

from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..cache import cached
from ..services import bigquery as bq


@api_view(["GET"])
@cached("api_taxonomy")
def api_taxonomy(request):
    rows = bq.query(
        f"""
        SELECT node_id, parent_id, level, label, category_key, sort_order
        FROM {bq.table('taxonomy')}
        ORDER BY level, sort_order, label
        """
    )
    if not rows:
        return Response({"source": "default", "tree": None})

    by_id: dict[str, dict] = {
        r["node_id"]: {
            "node_id": r["node_id"],
            "parent_id": r["parent_id"],
            "label": r["label"],
            "category_key": r["category_key"],
            "children": [],
        }
        for r in rows
    }
    roots: list[dict] = []
    for r in rows:
        node = by_id[r["node_id"]]
        parent = by_id.get(r["parent_id"]) if r["parent_id"] else None
        (parent["children"] if parent else roots).append(node)

    def to_node(node: dict) -> dict:
        if node["category_key"]:
            return {
                "label": node["label"],
                "category": node["category_key"],
                "subCategories": [c["label"] for c in node["children"]] or None,
            }
        return {"label": node["label"], "children": [to_node(c) for c in node["children"]]}

    return Response({"source": "bigquery", "tree": [to_node(n) for n in roots]})
