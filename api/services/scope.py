"""Row-level access scope — the caller's markets and brands, as SQL.

The SPA filters the same way for its own UI, but this is the copy that
counts: without it the API hands every row to anyone who is signed in.
"""
from __future__ import annotations

from typing import Any


def is_unrestricted(user: Any) -> bool:
    """Owners and admins see every market and brand."""
    return bool(getattr(user, "is_admin", False))


def scope_clauses(
    user: Any,
    *,
    brand_column: str = "brand",
    country_column: str = "country",
) -> tuple[list[str], dict[str, Any]]:
    """SQL conditions limiting rows to the caller's scope, plus their params.

    No scope granted at all means no rows, never every row — the same rule
    the SPA applies.
    """
    if is_unrestricted(user):
        return [], {}

    record = getattr(user, "record", None)
    brands = [b for b in (getattr(record, "brands", None) or []) if b]
    markets = [m for m in (getattr(record, "markets", None) or []) if m]
    if not brands and not markets:
        return ["FALSE"], {}

    clauses: list[str] = []
    params: dict[str, Any] = {}
    if brands:
        clauses.append(f"{brand_column} IN UNNEST(@scope_brands)")
        params["scope_brands"] = brands
    if markets:
        clauses.append(f"{country_column} IN UNNEST(@scope_markets)")
        params["scope_markets"] = markets
    return clauses, params
