"""Backtest: which forecast works when soil moisture is read by hand, a few times a day?

No values are invented. The real Zenodo 15-minute series (port 1 = 30 cm, port 2 = 60 cm)
is sub-sampled at farmer-like schedules, so each "manual reading" is a real sensor value.

Schedules
  regular_4h  : one reading every 4 hours (the dashboard's monitoring interval)
  irregular   : gaps drawn from 4-12 h, and 15 % of readings skipped (forgotten)

Forecasts, from the latest reading only (what the app knows):
  persistence       : the latest reading stays the same
  trend_damped(phi) : latest + phi * slope * horizon, slope from a least-squares fit over the
                      readings of the last 24 h (needs >= 3 readings spanning >= 6 h)
Horizons: 4, 8, 12, 24 h after the latest reading.

Split is chronological. Damping phi is chosen on the training period; the test period
(after 2022-08-12 05:00, the same cutoff as model v1) is reported once.

Run:  python -m src.backtest_manual
Writes results/manual_backtest.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/port1_port2_water_content.csv"
OUT = ROOT / "results/manual_backtest.json"
CUTOFF = pd.Timestamp("2022-08-12 05:00:00")
HORIZONS_H = [4, 8, 12, 24]
PHIS = [0.0, 0.25, 0.5, 0.75, 1.0]
SEED = 42


def load(port: str) -> pd.Series:
    df = pd.read_csv(RAW, sep=";")
    df["datetime"] = pd.to_datetime(df["datetime"], format="%d/%m/%Y %H:%M")
    s = df.set_index("datetime")[port].astype(float) * 100.0  # fraction -> % VWC
    return s[~s.index.duplicated()].sort_index()


def schedule(s: pd.Series, kind: str, rng: np.random.Generator) -> pd.Series:
    t, end, times = s.index[0], s.index[-1], []
    while t <= end:
        if kind == "regular_4h":
            times.append(t)
            t += pd.Timedelta(hours=4)
        else:
            if rng.random() > 0.15:
                times.append(t)
            t += pd.Timedelta(minutes=int(rng.integers(16, 49)) * 15)  # 4-12 h
    # keep only times the sensor actually recorded (no gap filling)
    idx = s.index.intersection(pd.DatetimeIndex(times))
    return s.loc[idx]


def slope_per_h(times: np.ndarray, vals: np.ndarray) -> float | None:
    if len(vals) < 3 or (times[-1] - times[0]) < 6:
        return None
    return float(np.polyfit(times, vals, 1)[0])


def evaluate(s: pd.Series, obs: pd.Series, phi: float, horizon: int, period: str) -> dict:
    t_h = (obs.index - obs.index[0]).total_seconds().to_numpy() / 3600.0
    v = obs.to_numpy()
    truth_lookup = s
    y_true, y_pers, y_trend = [], [], []
    for i in range(len(obs)):
        ti = obs.index[i]
        if (period == "train") != (ti < CUTOFF):
            continue
        target_t = ti + pd.Timedelta(hours=horizon)
        if target_t not in truth_lookup.index:
            continue  # sensor gap at target time: skip, never interpolate
        win = (t_h >= t_h[i] - 24) & (t_h <= t_h[i])
        sl = slope_per_h(t_h[win], v[win])
        y_true.append(float(truth_lookup.loc[target_t]))
        y_pers.append(v[i])
        y_trend.append(v[i] + (phi * sl * horizon if sl is not None else 0.0))
    y_true, y_pers, y_trend = map(np.asarray, (y_true, y_pers, y_trend))
    y_trend = np.clip(y_trend, 0.0, 100.0)

    def m(p):
        e = p - y_true
        ss_tot = float(((y_true - y_true.mean()) ** 2).sum())
        return {"mae": round(float(np.abs(e).mean()), 4), "rmse": round(float(np.sqrt((e ** 2).mean())), 4),
                "r2": round(1 - float((e ** 2).sum()) / ss_tot, 4) if ss_tot else None,
                "p90_abs_error": round(float(np.quantile(np.abs(e), 0.9)), 4)}
    return {"n": int(len(y_true)), "persistence": m(y_pers), "trend": m(y_trend)}


def main() -> None:
    rng = np.random.default_rng(SEED)
    report = {"unit": "% volumetric water content", "cutoff": str(CUTOFF), "seed": SEED,
              "note": "Sub-sampled real sensor values; no synthetic readings. Targets with a sensor gap are skipped.",
              "results": {}}
    for port in ["port1_water_content", "port2_water_content"]:
        s = load(port)
        # largest real change between consecutive 15-min readings, for the outlier rule
        step = s.diff()[s.index.to_series().diff() == pd.Timedelta(minutes=15)].abs()
        report.setdefault("observed_15min_change_pct", {})[port] = {
            "p99": round(float(step.quantile(0.99)), 3), "p999": round(float(step.quantile(0.999)), 3),
            "max": round(float(step.max()), 3)}
        for kind in ["regular_4h", "irregular"]:
            obs = schedule(s, kind, rng)
            res = {"n_readings": int(len(obs))}
            for h in HORIZONS_H:
                # choose phi on training period only
                train = {phi: evaluate(s, obs, phi, h, "train")["trend"]["mae"] for phi in PHIS}
                best_phi = min(train, key=train.get)
                test = evaluate(s, obs, best_phi, h, "test")
                res[f"{h}h"] = {"phi_chosen_on_train": best_phi, "train_mae_by_phi": train, "test": test,
                                "trend_beats_persistence_on_test": test["trend"]["mae"] < test["persistence"]["mae"]}
            report["results"][f"{port}/{kind}"] = res
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2))
    for k, r in report["results"].items():
        for h in HORIZONS_H:
            x = r[f"{h}h"]
            t = x["test"]
            print(f"{k:34s} {h:>2}h n={t['n']:4d} phi={x['phi_chosen_on_train']:.2f}  "
                  f"pers MAE {t['persistence']['mae']:.3f} RMSE {t['persistence']['rmse']:.3f} R2 {t['persistence']['r2']}  | "
                  f"trend MAE {t['trend']['mae']:.3f} RMSE {t['trend']['rmse']:.3f}")
    print(json.dumps(report["observed_15min_change_pct"], indent=1))


if __name__ == "__main__":
    main()
