"""Module 5 v5: millet district yield forecasting that works with gappy government records.

Run: python -m src.data_v5 && python -m src.train
(data: src.fetch_des_millets -> src.build_dataset_millets --imd DIR -> src.data_v5)

Method: a direct multi-horizon panel model. Every usable record (flag ok, see src/data_v5.py) of every
crop x season x district series is a target; for each target year t and horizon h = 1..15 an example is built
from origin T = t - h using only records up to T (src/features_v5.py). Series need not be continuous: gaps are
inputs. State-level series (area-weighted from the same usable district records) are added as examples too, so
the same model can forecast from state evidence when a district has no usable records. One pooled model for
all millets; the target is the change from the series' recent mean (mean of its last <= 5 usable records).

Validation (chronological, nothing from the future):
  model choice : origin 2005, targets 2006-2011, trained on targets <= 2005
  test         : rolling origins 2007, 2011, 2014, 2018; each refit on targets <= origin; scored only on
                 targets 2012-2022 (never seen during model choice). Forecast mode: rain = normal (future rain
                 is unknown), the way the dashboard forecasts.
  baselines    : last usable record, historical mean, recent mean (last 5 records), historical linear trend,
                 all from the same records the model sees.
Outputs: artifacts/yield_v5.onnx, artifacts/history_v5.json, artifacts/schema.json, artifacts/manifest.json,
         results/metrics.json (summary for the dashboard), results/v5/*.json|csv (full evaluation)
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    from .features_v5 import H_MAX, LOOKBACK, NUM, Series, baselines, make_features
except ImportError:
    from features_v5 import H_MAX, LOOKBACK, NUM, Series, baselines, make_features

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/millets_district_v5.csv"
ART, RES = ROOT / "artifacts", ROOT / "results/v5"
VERSION = "5.0.0"
MODEL_FILE = "yield_v5.onnx"
SEED = 0
CAT = ["crop_season"]
VAL_ORIGIN, VAL_TARGETS = 2005, (2006, 2011)
TEST_ORIGINS, TEST_FIRST_TARGET = (2007, 2011, 2014, 2018), 2012
H_GROUPS = [(1, 1, "1 year"), (2, 3, "2-3 years"), (4, 6, "4-6 years"), (7, 10, "7-10 years"), (11, 15, "11-15 years")]
N_GROUPS = [(10, 99, "district, 10+ records"), (3, 9, "district, 3-9 records"), (1, 2, "district, 1-2 records")]


# ------------------------------------------------------------------ series and examples
def build_series(d: pd.DataFrame) -> tuple[dict, dict, dict, dict]:
    ok = d[d.flag == "ok"].copy()
    ok["rr"] = np.where(ok.Normal_Rain_mm > 0, ok.Season_Rain_mm / ok.Normal_Rain_mm, np.nan)
    dist, dist_rr = {}, {}
    for (c, s, st, di), g in ok.groupby(["Crop", "Season", "State", "District"]):
        dist[(c, s, st, di)] = Series(dict(zip(g.Crop_Year, g.Yield_kg_ha)), dict(zip(g.Crop_Year, g.Area_ha)))
        dist_rr[(c, s, st, di)] = dict(zip(g.Crop_Year, g.rr))
    state, state_rr = {}, {}
    for (c, s, st), g in ok.groupby(["Crop", "Season", "State"]):
        agg = g.groupby("Crop_Year").agg(P=("Production_t", "sum"), A=("Area_ha", "sum"))
        state[(c, s, st)] = Series(dict(zip(agg.index, agg.P / agg.A * 1000)), dict(zip(agg.index, agg.A)))
        w = g.dropna(subset=["rr"])
        rr = (w.rr * w.Area_ha).groupby(w.Crop_Year).sum() / w.Area_ha.groupby(w.Crop_Year).sum()
        state_rr[(c, s, st)] = rr.to_dict()
    return dist, dist_rr, state, state_rr


def build_examples(dist, dist_rr, state, state_rr) -> pd.DataFrame:
    rows = []
    for level, table, rrs in (("district", dist, dist_rr), ("state", state, state_rr)):
        for key, ser in table.items():
            st_ser = state[key[:3]] if level == "district" else None
            for t, y in zip(ser.years, ser.vals):
                for h in range(1, H_MAX + 1):
                    T = t - h
                    if T < 1997:
                        break
                    r = rrs[key].get(t)
                    f = make_features(ser, st_ser, T, t, None if r is None or (isinstance(r, float) and math.isnan(r)) else r,
                                      is_state=(level == "state"))
                    if f is None:
                        continue
                    b = baselines(ser, T, t)
                    rows.append({"level": level, "crop": key[0], "season": key[1], "state": key[2],
                                 "district": key[3] if level == "district" else "",
                                 "crop_season": f"{key[0]} | {key[1]}", "origin": T, "target": t, "y": y,
                                 "area_t": ser.area.get(t), "anchor": f["anchor"], **f["x"],
                                 **{f"base_{k}": v for k, v in b.items()}})
    e = pd.DataFrame(rows)
    e[NUM] = e[NUM].astype(np.float32).astype(np.float64)  # ONNX feeds float32: identical tree splits
    e["anchor"] = e["anchor"].astype(np.float32).astype(np.float64)
    return e


def forecast_mode(e: pd.DataFrame) -> pd.DataFrame:
    """Future rain is unknown: score as the dashboard forecasts, with normal rain."""
    e = e.copy()
    e["rain_ratio"], e["dry"], e["wet"] = 1.0, 0.0, 0.0
    return e


# ------------------------------------------------------------------ models
def pre(scale: bool):
    num = StandardScaler() if scale else "passthrough"
    return ColumnTransformer([("num", num, NUM),
                              ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT)])


def candidates() -> dict:
    out = {
        "HistGradientBoosting": lambda: Pipeline([("pre", pre(False)), ("reg", HistGradientBoostingRegressor(
            loss="absolute_error", max_iter=500, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=50,
            l2_regularization=1.0, random_state=SEED))]),
        "Extra Trees": lambda: Pipeline([("pre", pre(False)), ("reg", ExtraTreesRegressor(
            n_estimators=200, min_samples_leaf=20, max_features=0.6, bootstrap=True, max_samples=0.3,
            n_jobs=-1, random_state=SEED))]),
        "Random Forest": lambda: Pipeline([("pre", pre(False)), ("reg", RandomForestRegressor(
            n_estimators=200, min_samples_leaf=20, max_features=0.5, max_samples=0.3, n_jobs=-1,
            random_state=SEED))]),
        "Ridge (linear)": lambda: Pipeline([("pre", pre(True)), ("reg", Ridge(alpha=10.0))]),
    }
    try:
        from xgboost import XGBRegressor
        out["XGBoost"] = lambda: Pipeline([("pre", pre(False)), ("reg", XGBRegressor(
            objective="reg:absoluteerror", n_estimators=600, learning_rate=0.05, max_depth=6, subsample=0.8,
            colsample_bytree=0.8, min_child_weight=20, n_jobs=-1, random_state=SEED))])
    except ImportError:
        pass
    return out


def fit(make, tr: pd.DataFrame):
    m = make()
    m.fit(tr, tr.y - tr.anchor)
    return m


def predict(m, e: pd.DataFrame) -> np.ndarray:
    return np.maximum(0.0, e.anchor.to_numpy() + m.predict(e))  # yield cannot be negative; 0 stays 0


def metrics(y, p) -> dict:
    y, p = np.asarray(y, float), np.asarray(p, float)
    if len(y) == 0:
        return {"n": 0}
    out = {"n": int(len(y)), "mae": round(float(mean_absolute_error(y, p)), 1),
           "rmse": round(float(root_mean_squared_error(y, p)), 1),
           "r2": round(float(r2_score(y, p)), 3) if len(y) > 1 else None,
           "wape_pct": round(float(np.abs(y - p).sum() / max(np.abs(y).sum(), 1e-9) * 100), 1)}
    nz = y > 0
    out["mape_pct_nonzero_actuals"] = round(float(np.mean(np.abs(y[nz] - p[nz]) / y[nz]) * 100), 1) if nz.any() else None
    return out


BASES = {"Last usable record": "base_last", "Historical mean": "base_hist_mean",
         "Recent mean (last 5 records)": "base_recent_mean", "Historical linear trend": "base_trend"}


def compare(df: pd.DataFrame, pred_col: str = "pred") -> dict:
    out = {"Model": metrics(df.y, df[pred_col])}
    for name, col in BASES.items():
        out[name] = metrics(df.y, df[col])
    return out


def n_group(n: float) -> str:
    for lo, hi, name in N_GROUPS:
        if lo <= n <= hi:
            return name
    return "district, 10+ records"


def h_group(h: float) -> str:
    for lo, hi, name in H_GROUPS:
        if lo <= h <= hi:
            return name
    return "beyond tested"


# ------------------------------------------------------------------ main
def main() -> None:
    RES.mkdir(parents=True, exist_ok=True)
    d = pd.read_csv(DATA)
    dist, dist_rr, state, state_rr = build_series(d)
    e = build_examples(dist, dist_rr, state, state_rr)
    print("examples", len(e), "district", int((e.level == "district").sum()), "state", int((e.level == "state").sum()))

    # 1. model choice on origin 2005 -> targets 2006-2011
    tr = e[e.target <= VAL_ORIGIN]
    va = forecast_mode(e[(e.origin == VAL_ORIGIN) & e.target.between(*VAL_TARGETS) & (e.level == "district")])
    val = {}
    for name, make in candidates().items():
        m = fit(make, tr)
        val[name] = metrics(va.y, predict(m, va))
        print("validation", name, val[name]["mae"])
    for name, col in BASES.items():
        val[name] = metrics(va.y, va[col])
    chosen = min(candidates(), key=lambda k: val[k]["mae"])
    print("chosen:", chosen)

    # 2. rolling-origin test, refit per origin, targets >= 2012 only
    parts = []
    for O in TEST_ORIGINS:
        m = fit(candidates()[chosen], e[e.target <= O])
        te = forecast_mode(e[(e.origin == O) & (e.target >= TEST_FIRST_TARGET)])
        te = te.assign(pred=predict(m, te))
        known = e[(e.origin == O) & (e.target >= TEST_FIRST_TARGET)]
        te["pred_known_rain"] = predict(m, known)
        parts.append(te)
        print("test origin", O, "rows", len(te))
    T = pd.concat(parts, ignore_index=True)
    TD = T[T.level == "district"].copy()
    TD["evidence"] = TD.n_obs.map(n_group)
    TD["horizon"] = TD.h.map(h_group)

    # Case D: a district forecast from state evidence only (as if the district had no records)
    TS = T[T.level == "state"][["crop", "season", "state", "origin", "target", "pred"]].rename(columns={"pred": "pred_state"})
    proxy = TD.merge(TS, on=["crop", "season", "state", "origin", "target"], how="inner")

    report = {
        "overall_district": compare(TD), "overall_district_area_500ha_plus": compare(TD[TD.area_t >= 500]),
        "known_rain_district": metrics(TD.y, TD.pred_known_rain),
        "by_horizon": {g: compare(TD[TD.horizon == g]) for _, _, g in H_GROUPS},
        "by_evidence": {g: compare(TD[TD.evidence == g]) for _, _, g in N_GROUPS},
        "by_crop": {c: compare(TD[TD.crop == c]) for c in sorted(TD.crop.unique())},
        "by_origin": {int(o): compare(TD[TD.origin == o]) for o in TEST_ORIGINS},
        "state_series": compare(T[T.level == "state"]),
        "state_evidence_for_district": {"Model on state evidence": metrics(proxy.y, proxy.pred_state),
                                        "Same district, own records": metrics(proxy.y, proxy.pred)},
        "zero": {"actual_zero_rows": int((TD.y == 0).sum()), "predicted_zero_rows": int((TD.pred == 0).sum())},
    }

    # 3. reliability table from the held-out test: typical error by horizon x evidence (n >= 30 only)
    rel = []
    groups = [(g, TD[TD.evidence == g]) for _, _, g in N_GROUPS] + [("state evidence only", proxy.assign(pred=proxy.pred_state))]
    for ev, df in groups:
        df = df.assign(horizon=df.h.map(h_group))
        for _, _, hg in H_GROUPS:
            s = df[df.horizon == hg]
            if len(s) < 30:
                continue
            err = s.y - s.pred
            pos = s.pred > 0
            ratio = (s.y[pos] / s.pred[pos]) if pos.any() else pd.Series(dtype=float)
            rel.append({"evidence": ev, "horizon": hg, "n": int(len(s)), "mae": round(float(err.abs().mean()), 1),
                        "median_abs_error": round(float(err.abs().median()), 1),
                        "wape_pct": round(float(err.abs().sum() / max(s.y.abs().sum(), 1e-9) * 100), 1),
                        "ratio_p10": round(float(ratio.quantile(0.1)), 3) if len(ratio) >= 30 else None,
                        "ratio_p90": round(float(ratio.quantile(0.9)), 3) if len(ratio) >= 30 else None})

    (RES / "validation.json").write_text(json.dumps({"chosen": chosen, "origin": VAL_ORIGIN, "targets": VAL_TARGETS,
                                                     "scores": val}, indent=1))
    (RES / "test_report.json").write_text(json.dumps(report, indent=1, default=str))
    (RES / "reliability.json").write_text(json.dumps(rel, indent=1))
    pd.DataFrame([{"group": "horizon " + g, "model": k, **v} for g, c in report["by_horizon"].items() for k, v in c.items()] +
                 [{"group": "evidence " + g, "model": k, **v} for g, c in report["by_evidence"].items() for k, v in c.items()]
                 ).to_csv(RES / "test_table.csv", index=False)
    print(json.dumps({"overall": report["overall_district"], "by_horizon": {g: {k: v["mae"] for k, v in c.items()}
                      for g, c in report["by_horizon"].items()}}, indent=1))

    ship(e, d, dist, state, chosen, val, report, rel)


# ------------------------------------------------------------------ export
def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _patch_skl2onnx_hgb() -> None:
    import skl2onnx.common.tree_ensemble as tm
    if getattr(tm.add_node, "_vrps", False):
        return
    orig = tm.add_node

    def add_node(*a, nodes_missing_value_tracks_true=0, **k):
        # skl2onnx 1.20 + scikit-learn 1.9: HistGradientBoosting gives this flag as a bool; ONNX wants an int.
        return orig(*a, nodes_missing_value_tracks_true=int(nodes_missing_value_tracks_true), **k)
    add_node._vrps = True
    tm.add_node = add_node


def history_json(d: pd.DataFrame, state: dict) -> dict:
    """Every DES row (with its flag) per series for display, plus the usable state series."""
    out = {}
    for (c, s, st, di), g in d.groupby(["Crop", "Season", "State", "District"]):
        out[f"{c}|{s}|{st}|{di}"] = [
            [int(r.Crop_Year), None if pd.isna(r.Yield_kg_ha) else round(float(r.Yield_kg_ha), 1),
             round(float(r.Area_ha), 1), r.flag,
             None if pd.isna(r.Season_Rain_mm) else round(float(r.Season_Rain_mm), 1)]
            for r in g.sort_values("Crop_Year").itertuples()]
    normals = (d.dropna(subset=["Normal_Rain_mm"]).groupby(["Crop", "Season", "State", "District"]).Normal_Rain_mm
               .first().round(1))
    states = {f"{c}|{s}|{st}": [[int(y), round(v, 1), round(ser.area[y], 1)] for y, v in zip(ser.years, ser.vals)]
              for (c, s, st), ser in state.items()}
    return {"version": VERSION, "columns": ["year", "yield_kg_ha", "area_ha", "flag", "season_rain_mm"],
            "series": out, "normal_rain_mm": {"|".join(k): float(v) for k, v in normals.items()}, "state_series": states}


def ship(e, d, dist, state, chosen, val, report, rel) -> None:
    import onnxruntime as ort
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType, StringTensorType
    _patch_skl2onnx_hgb()
    final = fit(candidates()[chosen], e)          # every example, targets up to the latest year
    initial = [(c, FloatTensorType([None, 1])) for c in NUM] + [(c, StringTensorType([None, 1])) for c in CAT]
    if chosen == "XGBoost":
        from onnxmltools.convert.xgboost.operator_converters.XGBoost import convert_xgboost
        from skl2onnx import update_registered_converter
        from skl2onnx.common.shape_calculator import calculate_linear_regressor_output_shapes
        from xgboost import XGBRegressor
        update_registered_converter(XGBRegressor, "XGBoostXGBRegressor", calculate_linear_regressor_output_shapes,
                                    convert_xgboost)
    onx = convert_sklearn(final, initial_types=initial, target_opset={"": 15, "ai.onnx.ml": 3})
    path = ART / MODEL_FILE
    path.write_bytes(onx.SerializeToString())
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    sample = e.sample(min(5000, len(e)), random_state=SEED)
    feeds = {c: sample[[c]].to_numpy().astype(np.float32) for c in NUM}
    feeds.update({c: sample[[c]].to_numpy().astype(object) for c in CAT})
    diff = float(np.abs(sess.run(None, feeds)[0].reshape(-1) - final.predict(sample)).max())

    hist = history_json(d, state)
    (ART / "history_v5.json").write_text(json.dumps(hist, separators=(",", ":")))
    ok = d[d.flag == "ok"]
    o = report["overall_district"]
    holdout = {"mae": o["Model"]["mae"], "recent_mean": {"mae": o["Recent mean (last 5 records)"]["mae"]},
               "persistence": {"mae": o["Last usable record"]["mae"]}, "hist_mean": {"mae": o["Historical mean"]["mae"]},
               "trend": {"mae": o["Historical linear trend"]["mae"]}, "r2": o["Model"]["r2"],
               "wape_pct": o["Model"]["wape_pct"], "n": o["Model"]["n"], "unit": "kg/ha",
               "note": "rolling-origin test (origins 2007, 2011, 2014, 2018; targets 2012-2022), forecast mode"}
    schema = {
        "module": "module_05_crop_yield", "version": VERSION, "task": "regression",
        "crop": "Millets: Bajra (pearl millet), Jowar (sorghum), Ragi (finger millet), Small millets",
        "crops": sorted(ok.Crop.unique()),
        "seasons_by_crop": {c: sorted(g.Season.unique()) for c, g in ok.groupby("Crop")},
        "target": {"name": "Yield_kg_ha", "unit": "kg/ha"},
        "framework": "onnxruntime",
        "android": {"runtime": "onnxruntime-android", "model_file": MODEL_FILE, "history_file": "history_v5.json",
                    "onnx_inputs": [n for n, _ in initial],
                    "onnx_output": "change from the series' recent mean (kg/ha); add the recent mean for the yield"},
        "inputs": [
            {"name": "Crop", "type": "string"}, {"name": "Season", "type": "string"},
            {"name": "State", "type": "string"}, {"name": "District", "type": "string"},
            {"name": "Crop_Year", "type": "float", "note": "any year from 1998; years after the records are forecasts"},
            {"name": "Area_ha", "type": "float", "optional": True,
             "note": "for total production only; blank = last recorded district area"},
            {"name": "Season_Rain_mm", "type": "float", "optional": True,
             "note": "this season's rain if known; blank = normal rain (never invented)"},
        ],
        "optional_inputs": ["Area_ha", "Season_Rain_mm"],
        "feature_order": ["Crop", "Season", "State", "District", "Crop_Year", "Area_ha", "Season_Rain_mm"],
        "model_features": {"numeric": NUM, "categorical": CAT, "target": "yield - recent mean"},
        "lookback_years": LOOKBACK, "max_tested_horizon": H_MAX, "data_end_year": int(d.Crop_Year.max()),
        "data_start_year": int(d.Crop_Year.min()),
        "recommended_policy": "show_model_with_recent_mean_and_last_record",
        "honesty": (f"v5: pooled multi-horizon model on DES district records 1997-2022 with gaps kept as gaps. "
                    f"Rolling-origin test MAE {o['Model']['mae']} kg/ha vs recent mean {o['Recent mean (last 5 records)']['mae']}, "
                    f"last record {o['Last usable record']['mae']}, historical mean {o['Historical mean']['mae']}, "
                    f"trend {o['Historical linear trend']['mae']}. Error grows with horizon; district averages, not farms."),
        "metrics_holdout": holdout,
        "reliability": rel,
        "train": {"algorithm": chosen, "seed": SEED, "validation": f"origin {VAL_ORIGIN}, targets {VAL_TARGETS}",
                  "test": f"origins {TEST_ORIGINS}, targets >= {TEST_FIRST_TARGET}", "examples": int(len(e)),
                  "shipped_model": "refit on all examples after testing",
                  "sources": ["DES district APY (data.desagri.gov.in)", "IMD 0.25 deg gridded rainfall"]},
        "onnx_vs_sklearn_max_abs_diff_kg_ha": round(diff, 4),
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2))
    (ART / "manifest.json").write_text(json.dumps({
        MODEL_FILE: _sha(path), "schema.json": _sha(ART / "schema.json"), "history_v5.json": _sha(ART / "history_v5.json"),
        "model_bytes": path.stat().st_size, "dataset": "data/processed/millets_district_v5.csv",
        "legacy": {"schema_v4.json": _sha(ART / "schema_v4.json"), "schema_v2.json": _sha(ART / "schema_v2.json")}}, indent=2))
    (ROOT / "results/metrics.json").write_text(json.dumps({
        "model_version": VERSION, "unit": "kg/ha", "mae": holdout["mae"], "metrics_holdout": holdout,
        "chosen_model": chosen, "validation_mae": {k: v["mae"] for k, v in val.items()},
        "by_horizon_mae": {g: c["Model"]["mae"] for g, c in report["by_horizon"].items()},
        "by_crop_mae": {c: v["Model"]["mae"] for c, v in report["by_crop"].items()},
        "details": "results/v5/", "onnx_vs_sklearn_max_abs_diff_kg_ha": round(diff, 4)}, indent=2))
    print(f"shipped {MODEL_FILE} ({path.stat().st_size} bytes), onnx diff {diff:.5f} kg/ha")


if __name__ == "__main__":
    main()
