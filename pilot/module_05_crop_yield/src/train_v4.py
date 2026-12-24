"""LEGACY (replaced by v5 on 18 Dec 2026; run: python -m src.train_v4). Module 5 v4: millet-only district yield model (Bajra, Jowar, Ragi, Small millets) on DES 1997-2022 + IMD rain.

Run: python -m src.train      (after src.fetch_des_millets and src.build_dataset_millets)
This is the live model since 18 Dec 2026 (v2 is kept as src/train_v2.py / src/infer_v2.py).

Unit: one series = crop x season x district. Every input is known before or during the season:
  avg5          mean yield of the previous 5 years (at least 3 present)      <- the anchor
  prev_gap      last year's yield minus avg5 (0 when last year is missing)
  trend5        slope of the previous 5 years (kg/ha per year)
  sd5           spread of the previous 5 years
  log_area, area_ratio   this year's area (log) and area vs the 5-year mean area
  rain_ratio    season rain / 1991-2020 normal (IMD 0.25 deg); 'at sowing' uses 1.0 (normal)
  dry, wet      max(0, 0.8 - rain_ratio), max(0, rain_ratio - 1.3)
  crop x season indicators (and their interaction with rain for the linear model)
Target: yield - avg5 (the change from the 5-year average); prediction = avg5 + model.

Split by year (no shuffling): fit 2002-2015, validation 2016-2018 (model choice), test 2019-2022 (scored once,
after refitting the chosen model on 2002-2018). Rows with area < MIN_AREA ha or yield > 6000 kg/ha are dropped
(tiny plots and obvious recording errors). Baselines: last year's yield, 5-year average, district mean.
Ship: the chosen model is refit on every row (2002-2022) and exported to ONNX (it outputs the change from avg5;
src/infer.py adds avg5 back). Outputs: results/v4/metrics.json, results/v4/model_table.csv, results/metrics.json
(summary the dashboard reads), artifacts/yield_v4.onnx, artifacts/schema.json, artifacts/history_v4.json,
artifacts/manifest.json
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    from .features_v4 import NUM as _NUM, series_features
except ImportError:  # run as a plain script
    from features_v4 import NUM as _NUM, series_features

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/millets_district_v4.csv"
RES = ROOT / "results/v4"
ART = ROOT / "artifacts"
MIN_AREA = 500.0
MAX_YIELD = 6000.0
FIT, VAL, TEST = (2002, 2015), (2016, 2018), (2019, 2022)
NUM = list(_NUM)
VERSION = "4.0.0"
MODEL_FILE = "yield_v4.onnx"
CAT = ["crop_season"]
SEED = 0


def features(d: pd.DataFrame) -> pd.DataFrame:
    d = d[(d.Area_ha > 0) & d.Yield_kg_ha.notna()].copy()
    d = d[d.Yield_kg_ha <= MAX_YIELD]
    d["crop_season"] = d.Crop + " | " + d.Season
    d = d.sort_values(["Crop", "Season", "State", "District", "Crop_Year"])
    rows = []
    for _, g in d.groupby(["Crop", "Season", "State", "District"], sort=False):
        yr = dict(zip(g.Crop_Year, g.Yield_kg_ha))
        ar = dict(zip(g.Crop_Year, g.Area_ha))
        for r in g.itertuples(index=False):
            rain = getattr(r, "Season_Rain_mm", np.nan)
            norm = getattr(r, "Normal_Rain_mm", np.nan)
            rr = float(rain / norm) if pd.notna(rain) and pd.notna(norm) and norm > 0 else None
            x = series_features(yr, ar, int(r.Crop_Year), float(r.Area_ha), rr)
            if x is None:
                continue
            x.pop("past_years")
            rows.append({"Crop": r.Crop, "Season": r.Season, "State": r.State, "District": r.District,
                         "crop_season": r.crop_season, "Crop_Year": r.Crop_Year, "Area_ha": r.Area_ha,
                         "y": r.Yield_kg_ha, **x, "prev": x["prev"] if x["prev"] is not None else np.nan,
                         "rain_known": rr is not None})
    f = pd.DataFrame(rows)
    f = f[f.Area_ha >= MIN_AREA].reset_index(drop=True)
    # ONNX feeds float32: train on float32-representable values so tree splits agree exactly (diff ~1e-4 kg/ha).
    f[NUM] = f[NUM].astype(np.float32).astype(np.float64)
    return f


def add_rain_terms(f: pd.DataFrame, at_sowing: bool = False) -> pd.DataFrame:
    """series_features already fills missing rain with normal (1.0); at_sowing forces normal rain."""
    f = f.copy()
    if at_sowing:
        f["rain_ratio"] = 1.0
        f["dry"] = 0.0
        f["wet"] = 0.0
    return f


def metrics(y, p) -> dict:
    y, p = np.asarray(y, float), np.asarray(p, float)
    return {"n": int(len(y)), "mae": round(float(mean_absolute_error(y, p)), 1),
            "median_ae": round(float(np.median(np.abs(y - p))), 1),
            "rmse": round(float(root_mean_squared_error(y, p)), 1), "r2": round(float(r2_score(y, p)), 3),
            "mae_pct_of_mean": round(float(mean_absolute_error(y, p) / max(np.mean(y), 1e-9) * 100), 1)}


def linear(kind: str) -> Pipeline:
    pre = ColumnTransformer([("num", StandardScaler(), NUM + ["rain_x_" + c for c in RAIN_X]),
                             ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    reg = Ridge(alpha=3.0) if kind == "ridge" else HuberRegressor(alpha=1e-3, max_iter=2000)
    return Pipeline([("pre", pre), ("reg", reg)])


def trees(kind: str) -> Pipeline:
    pre = ColumnTransformer([("num", "passthrough", NUM),
                             ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT)])
    if kind == "hgb":
        reg = HistGradientBoostingRegressor(loss="absolute_error", max_iter=400, learning_rate=0.05,
                                            max_leaf_nodes=31, min_samples_leaf=40, random_state=SEED)
    else:
        reg = ExtraTreesRegressor(n_estimators=400, min_samples_leaf=10, max_features=0.6, n_jobs=-1,
                                  random_state=SEED)
    return Pipeline([("pre", pre), ("reg", reg)])


RAIN_X: list[str] = []


def with_interactions(f: pd.DataFrame) -> pd.DataFrame:
    f = f.copy()
    for c in RAIN_X:
        m = (f.crop_season == c).astype(float)
        f["rain_x_" + c] = m * (f.rain_ratio - 1.0)
    return f


MODELS = {"Ridge (linear)": lambda: linear("ridge"), "Huber (linear, robust)": lambda: linear("huber"),
          "HistGradientBoosting": lambda: trees("hgb"), "Extra Trees": lambda: trees("et")}


def fit_predict(make, tr: pd.DataFrame, te: pd.DataFrame, per_crop: bool) -> np.ndarray:
    out = np.zeros(len(te))
    groups = [("all", tr, te)] if not per_crop else [(c, tr[tr.Crop == c], te[te.Crop == c]) for c in te.Crop.unique()]
    for _, a, b in groups:
        if len(b) == 0:
            continue
        m = make()
        m.fit(a, a.y - a.avg5)
        out[te.index.get_indexer(b.index)] = b.avg5.values + m.predict(b)
    return np.clip(out, 0, None)


def baselines(f: pd.DataFrame, hist: pd.DataFrame) -> dict[str, np.ndarray]:
    keys = ["crop_season", "State", "District"]
    mean = hist.groupby(keys).y.mean().rename("dm")
    dm = f.join(mean, on=keys)["dm"].fillna(f.avg5)
    return {"Last year's yield": f.prev.fillna(f.avg5).values, "5-year average": f.avg5.values,
            "District mean (all earlier years)": dm.values}


def boot_ci(y, a, b, groups, n=2000) -> dict:
    """MAE(a) - MAE(b), bootstrap over districts (series)."""
    rng = np.random.default_rng(SEED)
    ea, eb = np.abs(y - a), np.abs(y - b)
    g = pd.Series(groups).astype("category").cat.codes.values
    ng = g.max() + 1
    sa = np.bincount(g, ea, ng)
    sb = np.bincount(g, eb, ng)
    cnt = np.bincount(g, None, ng)
    diffs = []
    for _ in range(n):
        s = rng.integers(0, ng, ng)
        diffs.append((sa[s].sum() - sb[s].sum()) / cnt[s].sum())
    return {"diff_mae": round(float(ea.mean() - eb.mean()), 1),
            "ci95": [round(float(np.percentile(diffs, 2.5)), 1), round(float(np.percentile(diffs, 97.5)), 1)]}


def main() -> None:
    global RAIN_X
    RES.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(DATA)
    f = add_rain_terms(features(raw))
    big = f.crop_season.value_counts()
    RAIN_X = sorted(big[big >= 300].index)
    f = with_interactions(f)
    fit = f[f.Crop_Year.between(*FIT)].reset_index(drop=True)
    val = f[f.Crop_Year.between(*VAL)].reset_index(drop=True)
    test = f[f.Crop_Year.between(*TEST)].reset_index(drop=True)
    trval = f[f.Crop_Year.between(FIT[0], VAL[1])].reset_index(drop=True)
    print("rows fit/val/test", len(fit), len(val), len(test))

    # ---- model choice on validation
    val_scores = {}
    for name, make in MODELS.items():
        for per_crop in (False, True):
            label = f"{name} [{'one model per crop' if per_crop else 'one model, all millets'}]"
            p = fit_predict(make, fit, val, per_crop)
            val_scores[label] = metrics(val.y, p)
            print("val", label, val_scores[label]["mae"])
    for bname, p in baselines(val, fit).items():
        val_scores[bname] = metrics(val.y, p)
    chosen = min((k for k in val_scores if "[" in k), key=lambda k: val_scores[k]["mae"])
    print("chosen:", chosen)

    # ---- test: refit every candidate on fit+val, score once
    test_scores, preds = {}, {}
    for name, make in MODELS.items():
        for per_crop in (False, True):
            label = f"{name} [{'one model per crop' if per_crop else 'one model, all millets'}]"
            preds[label] = fit_predict(make, trval, test, per_crop)
            test_scores[label] = metrics(test.y, preds[label])
    base = baselines(test, trval)
    for bname, p in base.items():
        preds[bname] = p
        test_scores[bname] = metrics(test.y, p)
    sow = with_interactions(add_rain_terms(test, at_sowing=True))
    name, per_crop = chosen.split(" [")[0], "per crop" in chosen
    p_sow = fit_predict(MODELS[name], trval, sow, per_crop)
    test_scores[chosen + " at sowing (normal rain)"] = metrics(test.y, p_sow)

    # ---- breakdowns
    best = preds[chosen]
    by_crop, by_year, by_rain = {}, {}, {}
    for c, g in test.groupby("Crop"):
        i = g.index
        by_crop[c] = {"n": len(i), "mean_yield": round(float(g.y.mean()), 0),
                      "model": metrics(g.y, best[i]), "last_year": metrics(g.y, base["Last year's yield"][i]),
                      "avg5": metrics(g.y, base["5-year average"][i]), "at_sowing": metrics(g.y, p_sow[i])}
    for y, g in test.groupby("Crop_Year"):
        i = g.index
        by_year[int(y)] = {"n": len(i), "model": round(float(np.abs(g.y - best[i]).mean()), 1),
                           "last_year": round(float(np.abs(g.y - base["Last year's yield"][i]).mean()), 1),
                           "avg5": round(float(np.abs(g.y - base["5-year average"][i]).mean()), 1)}
    bins = pd.cut(test.rain_ratio, [-1, 0.8, 1.2, 99], labels=["dry (<80% of normal)", "normal", "wet (>120%)"])
    for b, g in test.groupby(bins, observed=True):
        i = g.index
        by_rain[str(b)] = {"n": len(i), "model": round(float(np.abs(g.y - best[i]).mean()), 1),
                           "last_year": round(float(np.abs(g.y - base["Last year's yield"][i]).mean()), 1),
                           "avg5": round(float(np.abs(g.y - base["5-year average"][i]).mean()), 1)}
    grp = (test.crop_season + "|" + test.State + "|" + test.District).values
    ci = {"model_minus_avg5": boot_ci(test.y.values, best, base["5-year average"], grp),
          "model_minus_last_year": boot_ci(test.y.values, best, base["Last year's yield"], grp)}

    out = {
        "model_version": "4.0.0", "unit": "kg/ha", "chosen_on_validation": chosen,
        "data": {"source": "DES district APY (data.desagri.gov.in) + IMD 0.25 deg gridded rain",
                 "crops": sorted(f.Crop.unique()), "rows_used": len(f), "series": int(len(set(grp)) and f.groupby(["crop_season", "State", "District"]).ngroups),
                 "districts": int(f[["State", "District"]].drop_duplicates().shape[0]),
                 "rows_by_crop": f.Crop.value_counts().to_dict(), "min_area_ha": MIN_AREA,
                 "rows_with_rain": int(f.rain_known.sum()),
                 "fit_years": FIT, "validation_years": VAL, "test_years": TEST,
                 "rows_fit": len(fit), "rows_val": len(val), "rows_test": len(test)},
        "validation": val_scores, "test": test_scores, "test_by_crop": by_crop, "test_by_year": by_year,
        "test_by_season_rain": by_rain, "bootstrap_by_district": ci,
    }
    (RES / "metrics.json").write_text(json.dumps(out, indent=1, default=str))
    tab = pd.DataFrame([{"model": k, "validation_mae": val_scores.get(k, {}).get("mae"), **{f"test_{m}": v for m, v in s.items()}}
                        for k, s in test_scores.items()]).sort_values("test_mae")
    tab.to_csv(RES / "model_table.csv", index=False)
    print(tab.to_string(index=False))
    print(json.dumps({"by_crop": {c: {k: v["mae"] if isinstance(v, dict) else v for k, v in d.items()} for c, d in by_crop.items()},
                      "by_year": by_year, "by_rain": by_rain, "ci": ci}, indent=1))
    ship(f, raw, chosen, out, test)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _history(raw: pd.DataFrame) -> dict:
    """Recorded yields/areas per crop x season x district (all sizes), plus the 1991-2020 season rain normal."""
    d = raw[(raw.Area_ha > 0) & raw.Yield_kg_ha.notna() & (raw.Yield_kg_ha <= MAX_YIELD)]
    series = {}
    for (c, s, st, di), g in d.groupby(["Crop", "Season", "State", "District"]):
        norm = g["Normal_Rain_mm"].dropna() if "Normal_Rain_mm" in g else pd.Series(dtype=float)
        series[f"{c}|{s}|{st}|{di}"] = {
            "y": {str(int(y)): round(float(v), 1) for y, v in zip(g.Crop_Year, g.Yield_kg_ha)},
            "a": {str(int(y)): round(float(v), 1) for y, v in zip(g.Crop_Year, g.Area_ha)},
            "normal_rain_mm": round(float(norm.iloc[0]), 1) if len(norm) else None,
        }
    return series


def _honesty(t: dict, chosen: str) -> str:
    last = t["Last year's yield"]["mae"]
    return (f"v4: millet-only district model (DES 1997-2022 + IMD rain). Test 2019-2022 MAE {t[chosen]['mae']} kg/ha "
            f"vs 5-year average {t['5-year average']['mae']} and last year {last}. District averages, not farms; "
            "needs 3 of the previous 5 years recorded; seasonal rain adds little.")


def ship(f: pd.DataFrame, raw: pd.DataFrame, chosen: str, out: dict, test: pd.DataFrame) -> None:
    """Refit the chosen model on every row, export ONNX + schema + history for src/infer.py and the dashboard."""
    import onnxruntime as ort
    import skl2onnx.common.tree_ensemble as trees_mod
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType, StringTensorType

    add_node = trees_mod.add_node
    if not getattr(add_node, "_vrps_int_patch", False):
        def _int_missing(*a, nodes_missing_value_tracks_true=0, **k):
            # skl2onnx 1.20 + scikit-learn 1.9: HistGradientBoosting gives this flag as a bool; ONNX wants an int.
            return add_node(*a, nodes_missing_value_tracks_true=int(nodes_missing_value_tracks_true), **k)
        _int_missing._vrps_int_patch = True
        trees_mod.add_node = _int_missing

    name, per_crop = chosen.split(" [")[0], "per crop" in chosen
    if per_crop:
        raise SystemExit("ship() exports one pooled model; the chosen model is per crop - extend ship() first")
    final = MODELS[name]()
    final.fit(f, f.y - f.avg5)
    pre = final.named_steps["pre"]
    num_cols = [c for t, _, cols in pre.transformers if t == "num" for c in cols]
    cat_cols = [c for t, _, cols in pre.transformers if t == "cat" for c in cols]
    initial = [(c, FloatTensorType([None, 1])) for c in num_cols] + [(c, StringTensorType([None, 1])) for c in cat_cols]
    onx = convert_sklearn(final, initial_types=initial, target_opset={"": 15, "ai.onnx.ml": 3})
    path = ART / MODEL_FILE
    path.write_bytes(onx.SerializeToString())
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    feeds = {c: test[[c]].to_numpy().astype(np.float32) for c in num_cols}
    feeds.update({c: test[[c]].to_numpy().astype(object) for c in cat_cols})
    diff = float(np.abs(sess.run(None, feeds)[0].reshape(-1) - final.predict(test)).max())

    hist = _history(raw)
    (ART / "history_v4.json").write_text(json.dumps({"version": VERSION, "series": hist}, separators=(",", ":")))
    seasons = {c: sorted(g.Season.unique()) for c, g in f.groupby("Crop")}
    t = out["test"]
    holdout = {"mae": t[chosen]["mae"], "avg5": {"mae": t["5-year average"]["mae"]},
               "persistence": {"mae": t["Last year's yield"]["mae"]}, "unit": "kg/ha",
               "test_years": list(TEST), "n": t[chosen]["n"]}
    schema = {
        "module": "module_05_crop_yield", "version": VERSION, "task": "regression",
        "crop": "Millets: Bajra (pearl millet), Jowar (sorghum), Ragi (finger millet), Small millets",
        "crops": sorted(f.Crop.unique()), "seasons_by_crop": seasons,
        "states": sorted(raw.State.unique()),
        "target": {"name": "Yield_kg_ha", "unit": "kg/ha", "note": "District yield of the chosen millet and season"},
        "framework": "onnxruntime",
        "android": {"runtime": "onnxruntime-android", "model_file": MODEL_FILE, "history_file": "history_v4.json",
                    "onnx_output": "change from the 5-year average (kg/ha); add avg5 for the yield",
                    "onnx_inputs": [n for n, _ in initial]},
        # Form fields the dashboard shows (src/infer.py turns them into the ONNX inputs using history_v4.json)
        "inputs": [
            {"name": "Crop", "type": "string", "note": "Bajra, Jowar, Ragi or Small millets"},
            {"name": "Season", "type": "string", "note": "Kharif, Rabi, Summer, ... as DES records it"},
            {"name": "State", "type": "string"},
            {"name": "District", "type": "string", "note": "DES district name"},
            {"name": "Crop_Year", "type": "float", "note": "first year of the agricultural year, e.g. 2023 for 2023-24"},
            {"name": "Area_ha", "type": "float", "optional": True,
             "note": "area sown to this crop in the district, ha; blank = last recorded area"},
            {"name": "Season_Rain_mm", "type": "float", "optional": True,
             "note": "season rain so far/expected; blank = district normal (forecast at sowing)"},
        ],
        "optional_inputs": ["Area_ha", "Season_Rain_mm"],
        "feature_order": ["Crop", "Season", "State", "District", "Crop_Year", "Area_ha", "Season_Rain_mm"],
        "model_features": {"numeric": num_cols, "categorical": cat_cols, "target": "yield - avg5"},
        "recommended_policy": "report_model_with_5yr_average",
        "policy_note": "Show the model value with the district's 5-year average and last year's yield beside it. "
                       "For Ragi the model is no better than the 5-year average.",
        "honesty": _honesty(t, chosen),
        "metrics_holdout": holdout,
        "train": {"algorithm": chosen, "seed": SEED, "split": f"fit {FIT}, validation {VAL}, test {TEST}",
                  "shipped_model": "refit on all rows 2002-2022 after evaluation", "rows": len(f),
                  "min_area_ha": MIN_AREA, "sources": ["DES district APY (data.desagri.gov.in)",
                                                       "IMD 0.25 deg gridded rainfall"]},
        "history_last_year": int(raw.Crop_Year.max()),
        "onnx_vs_sklearn_max_abs_diff_kg_ha": round(diff, 4),
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema_v4.json").write_text(json.dumps(schema, indent=2))
    manifest = {
        MODEL_FILE: _sha256(path), "schema_v4.json": _sha256(ART / "schema_v4.json"),
        "history_v4.json": _sha256(ART / "history_v4.json"), "model_bytes": path.stat().st_size,
        "dataset": "data/processed/millets_district_v4.csv", "rows_used": len(f),
        "legacy_v2": {"yield_v2.onnx": _sha256(ART / "yield_v2.onnx"), "schema_v2.json": _sha256(ART / "schema_v2.json")},
        "legacy_v1": {"yield_v1.onnx": _sha256(ART / "yield_v1.onnx"), "schema_v1.json": _sha256(ART / "schema_v1.json")},
    }
    (ART / "manifest_v4.json").write_text(json.dumps(manifest, indent=2))
    summary = {
        "model_version": VERSION, "unit": "kg/ha", "mae": t[chosen]["mae"],
        "bajra_mae": out["test_by_crop"].get("Bajra", {}).get("model", {}).get("mae"),
        "metrics_holdout": holdout, "chosen_model": chosen,
        "mae_by_crop": {c: v["model"]["mae"] for c, v in out["test_by_crop"].items()},
        "data": out["data"], "details": "results/v4/metrics.json",
        "onnx_vs_sklearn_max_abs_diff_kg_ha": round(diff, 4),
    }
    (ROOT / "results/v4/summary_metrics.json").write_text(json.dumps(summary, indent=2, default=str))
    print(f"shipped {MODEL_FILE} ({path.stat().st_size} bytes), onnx vs sklearn max diff {diff:.4f} kg/ha, "
          f"{len(hist)} series in history")


if __name__ == "__main__":
    main()
