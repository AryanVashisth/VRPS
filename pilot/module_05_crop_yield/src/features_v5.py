"""Module 5 v5 features, shared by training (src/train.py) and inference (src/infer.py).

A forecast is made from an ORIGIN year T (the latest year whose records may be used) for a TARGET year t = T + h.
Only usable observations (flag "ok") from years T-LOOKBACK+1 .. T are read. Missing years are simply absent:
nothing is filled in, and the gaps themselves are inputs (n_obs, gap, span).

District series also get context from the same state, crop and season (area-weighted state yield built from the
usable district records of that state). A state series uses its own values for both parts (is_state = 1).
"""
from __future__ import annotations

import bisect
import math

LOOKBACK = 15   # years of records read before the origin
H_MAX = 15      # longest horizon trained and tested
K_RECENT = 5    # observations in the recent mean
K_TREND = 8     # observations in the trend fit

NUM = ["h", "n_obs", "gap", "last_y", "mean_k", "sd_k", "last_minus_mean", "trend", "trend_step", "long_mean",
       "span", "st_mean", "st_trend", "st_n", "st_gap", "rel_level", "log_area", "is_state", "rain_ratio", "dry",
       "wet"]


def _slope(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 3 or max(xs) - min(xs) < 2:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    return 0.0 if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


class Series:
    """Usable observations of one series, sorted by year (built once, queried for many origins)."""

    def __init__(self, obs: dict[int, float], area: dict[int, float] | None = None):
        self.years = sorted(int(y) for y in obs)
        self.vals = [float(obs[y]) for y in self.years]
        self.area = {int(k): float(v) for k, v in (area or {}).items()}

    def window(self, T: int, lookback: int = LOOKBACK) -> tuple[list[int], list[float]]:
        lo = bisect.bisect_right(self.years, T - lookback)
        hi = bisect.bisect_right(self.years, T)
        return self.years[lo:hi], self.vals[lo:hi]

    def upto(self, T: int) -> tuple[list[int], list[float]]:
        hi = bisect.bisect_right(self.years, T)
        return self.years[:hi], self.vals[:hi]

    def last_area(self, T: int) -> float | None:
        ys = [y for y in self.area if y <= T]
        return self.area[max(ys)] if ys else None


def _summary(years: list[int], vals: list[float], t: int) -> dict:
    ky, kv = years[-K_RECENT:], vals[-K_RECENT:]
    ty, tv = years[-K_TREND:], vals[-K_TREND:]
    mean_k = sum(kv) / len(kv)
    trend = _slope([float(y) for y in ty], tv)
    return {"n": len(years), "last_year": years[-1], "last_y": vals[-1], "mean_k": mean_k,
            "sd_k": math.sqrt(sum((v - mean_k) ** 2 for v in kv) / len(kv)), "trend": trend,
            "long_mean": sum(vals) / len(vals), "span": years[-1] - years[0], "gap": t - years[-1],
            "recent_years": ky}


def make_features(series: Series, state: Series | None, T: int, t: int, rain_ratio: float | None,
                  is_state: bool, log_area: float | None = None) -> dict | None:
    """Features for forecasting year t from origin T, or None when the series has no usable record in the window."""
    years, vals = series.window(T)
    if not years:
        return None
    s = _summary(years, vals, t)
    if state is not None and not is_state:
        sy, sv = state.window(T)
    else:
        sy, sv = years, vals
    st = _summary(sy, sv, t) if sy else None
    # district level vs the state in the same years as the district's recent observations
    rel = 0.0
    if st is not None and not is_state:
        smap = dict(zip(sy, sv))
        pairs = [(v, smap[y]) for y, v in zip(years[-K_RECENT:], vals[-K_RECENT:]) if y in smap]
        if pairs:
            rel = sum(a for a, _ in pairs) / len(pairs) - sum(b for _, b in pairs) / len(pairs)
    if log_area is None:
        la = series.last_area(T)
        log_area = math.log1p(la) if la else 0.0
    rr = 1.0 if rain_ratio is None or not math.isfinite(rain_ratio) else min(max(rain_ratio, 0.0), 3.0)
    f = {
        "h": float(t - T), "n_obs": float(s["n"]), "gap": float(s["gap"]), "last_y": s["last_y"],
        "mean_k": s["mean_k"], "sd_k": s["sd_k"], "last_minus_mean": s["last_y"] - s["mean_k"],
        "trend": s["trend"], "trend_step": max(min(s["trend"] * s["gap"], 3000.0), -3000.0),
        "long_mean": s["long_mean"], "span": float(s["span"]),
        "st_mean": st["mean_k"] if st else s["mean_k"], "st_trend": st["trend"] if st else 0.0,
        "st_n": float(st["n"]) if st else 0.0, "st_gap": float(st["gap"]) if st else float(s["gap"]),
        "rel_level": rel, "log_area": float(log_area), "is_state": 1.0 if is_state else 0.0,
        "rain_ratio": rr, "dry": max(0.0, 0.8 - rr), "wet": max(0.0, rr - 1.3),
    }
    return {"x": f, "anchor": s["mean_k"], "used_years": years, "recent_years": s["recent_years"],
            "last_year": s["last_year"], "last_y": s["last_y"]}


def baselines(series: Series, T: int, t: int) -> dict | None:
    """Simple forecasts from the same information (all usable records up to T): for honest comparison."""
    years, vals = series.upto(T)
    if not years:
        return None
    mean_all = sum(vals) / len(vals)
    slope = _slope([float(y) for y in years], vals)
    if slope != 0.0:
        mx, my = sum(years) / len(years), mean_all
        trend = max(0.0, my + slope * (t - mx))
    else:
        trend = mean_all
    kv = vals[-K_RECENT:]
    return {"last": vals[-1], "hist_mean": mean_all, "recent_mean": sum(kv) / len(kv), "trend": trend}
