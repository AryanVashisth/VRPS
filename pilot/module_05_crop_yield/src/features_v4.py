"""Module 5 v4 input features, shared by training (src/train.py) and inference (src/infer.py).

One series = crop x season x district, with its recorded yields (kg/ha) and areas (ha) by Crop_Year.
Only years before the target year are used, so nothing from the season being predicted leaks in
(except this year's sown area and, if given, this season's rain).
"""
from __future__ import annotations

import math
from typing import Mapping

NUM = ["avg5", "prev_gap", "trend5", "sd5", "log_area", "area_ratio", "rain_ratio", "dry", "wet"]
WINDOW = 5
MIN_PAST = 3


def _slope(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    return 0.0 if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def series_features(yields: Mapping[int, float], areas: Mapping[int, float], year: int, area_ha: float,
                    rain_ratio: float | None) -> dict | None:
    """Features for `year`, or None when fewer than MIN_PAST of the previous WINDOW years are recorded."""
    past = [(y, float(yields[y])) for y in range(year - WINDOW, year) if y in yields]
    if len(past) < MIN_PAST:
        return None
    xs = [float(y) for y, _ in past]
    ys = [v for _, v in past]
    avg5 = sum(ys) / len(ys)
    sd5 = math.sqrt(sum((v - avg5) ** 2 for v in ys) / len(ys))
    prev = yields.get(year - 1)
    pa = [float(areas[y]) for y in range(year - WINDOW, year) if y in areas]
    rr = 1.0 if rain_ratio is None or not math.isfinite(rain_ratio) else min(max(rain_ratio, 0.0), 3.0)
    return {
        "avg5": avg5,
        "prev": float(prev) if prev is not None else None,
        "prev_gap": (float(prev) - avg5) if prev is not None else 0.0,
        "trend5": _slope(xs, ys),
        "sd5": sd5,
        "log_area": math.log1p(area_ha),
        "area_ratio": min(max(area_ha / (sum(pa) / len(pa)), 0.0), 5.0) if pa else 1.0,
        "rain_ratio": rr,
        "dry": max(0.0, 0.8 - rr),
        "wet": max(0.0, rr - 1.3),
        "past_years": [int(y) for y, _ in past],
    }
