"""Month-aligned time windows for the analytics endpoints.

The cutoffs are computed here rather than in SQL, so the same dates work
whatever dialect runs the query.
"""
from __future__ import annotations

from datetime import date

from .forecast import add_months


def month_start(day: date | None = None) -> date:
    return (day or date.today()).replace(day=1)


def window(months: int) -> tuple[date, date]:
    """`(current_from, prior_from)` — the starts of the current and prior spans."""
    start = month_start()
    return add_months(start, -months), add_months(start, -months * 2)


def clamp_int(value: str | None, default: int, lo: int, hi: int) -> int:
    try:
        parsed = int(value) if value is not None else default
    except (TypeError, ValueError):
        parsed = default
    return max(lo, min(hi, parsed))
