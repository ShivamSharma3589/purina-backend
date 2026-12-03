"""Pure helpers — port of `app/services/forecast.py`."""
from __future__ import annotations

import datetime as _dt
from typing import List


def linear_forecast(values: List[float], n_ahead: int) -> List[float]:
    n = len(values)
    if n == 0:
        return [0.0] * n_ahead
    if n == 1:
        return [max(0.0, values[0])] * n_ahead
    x = list(range(n))
    x_mean = sum(x) / n
    y_mean = sum(values) / n
    denom = sum((xi - x_mean) ** 2 for xi in x)
    if denom == 0:
        return [max(0.0, y_mean)] * n_ahead
    slope = sum((xi - x_mean) * (yi - y_mean) for xi, yi in zip(x, values)) / denom
    intercept = y_mean - slope * x_mean
    return [max(0.0, round(intercept + slope * (n + i), 2)) for i in range(n_ahead)]


def add_months(dt: _dt.date, months: int) -> _dt.date:
    m = dt.month - 1 + months
    return _dt.date(dt.year + m // 12, m % 12 + 1, 1)
