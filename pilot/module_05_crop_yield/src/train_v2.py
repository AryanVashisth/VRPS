"""LEGACY (replaced by v4 on 18 Dec 2026; run: python -m src.train_v2). Train Module 5 v2: district-level Bajra (pearl millet) yield, export ONNX, write metrics.

Method from the RI-01 "Yield Prediction" project (Streamlit app.py): district + year + area + the
previous observed yield for the same district, chronological test on the latest 20% of years,
three tree models compared. Here the model is chosen on a validation block inside the training
years (not on the test years), and persistence (last year's yield) is always reported beside it.

Data: data/raw/bajra_district_icrisat.csv, the pearl millet rows of the ICRISAT district-level
database as reshaped in the RI-01 project (area in ha, yield in kg/ha, one row per district-year).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd
import sklearn
import skl2onnx.common.tree_ensemble as _skl2onnx_trees
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType, StringTensorType
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, median_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/bajra_district_icrisat.csv"
ART, RES = ROOT / "artifacts", ROOT / "results"
MODULE = "module_05_crop_yield"
VERSION = "2.0.0"
MODEL_FILE = "yield_v2.onnx"
SEED = 42
TEST_SHARE = 0.2  # latest 20% of distinct years, as in the RI-01 app

_add_node = _skl2onnx_trees.add_node


def _add_node_int_missing(*args, nodes_missing_value_tracks_true=0, **kwargs):
    # skl2onnx 1.20 + scikit-learn 1.9: HistGradientBoosting gives this flag as a bool, ONNX wants an int.
    return _add_node(*args, nodes_missing_value_tracks_true=int(nodes_missing_value_tracks_true), **kwargs)


_skl2onnx_trees.add_node = _add_node_int_missing

CATEGORICAL = ["District"]
NUMERIC = ["Crop_Year", "Area_ha", "Previous_Yield_kg_ha"]
FEATURES = CATEGORICAL + NUMERIC
TARGET = "Yield_kg_ha"


def candidates() -> dict:
    # Same three estimators and settings as the RI-01 app.
    return {
        "Random Forest": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Extra Trees": ExtraTreesRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Gradient Boosting": HistGradientBoostingRegressor(
            max_iter=200, learning_rate=0.06, l2_regularization=1.0, random_state=SEED),
    }


def pipeline(estimator) -> Pipeline:
    # Trees need no scaling and the cleaned table has no missing values, so the RI-01 imputer and
    # scaler are left out; this keeps the ONNX graph simple. One-hot ignores unseen districts.
    pre = ColumnTransformer([
        ("district", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
        ("num", "passthrough", NUMERIC),
    ])
    return Pipeline([("pre", pre), ("model", estimator)])


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scores(y, p) -> dict:
    return {
        "n": int(len(y)),
        "mae": round(float(mean_absolute_error(y, p)), 2),
        "median_ae": round(float(median_absolute_error(y, p)), 2),
        "rmse": round(float(root_mean_squared_error(y, p)), 2),
        "r2": round(float(r2_score(y, p)), 4),
    }


def load() -> tuple[pd.DataFrame, dict]:
    raw = pd.read_csv(RAW)
    df = pd.DataFrame({
        "District": raw["district"].astype(str).str.strip(),
        "Crop_Year": pd.to_numeric(raw["year"], errors="coerce"),
        "Area_ha": pd.to_numeric(raw["area_ha"], errors="coerce"),
        TARGET: pd.to_numeric(raw["yield_kg_ha"], errors="coerce"),
    }).dropna()
    df = df[df[TARGET] >= 0].sort_values(["District", "Crop_Year"])
    # Previous observed yield for the same district (strictly earlier year; production never used).
    df["Previous_Yield_kg_ha"] = df.groupby("District")[TARGET].shift(1)
    df["gap_years"] = df["Crop_Year"] - df.groupby("District")["Crop_Year"].shift(1)
    notes = {"rows_in_file": int(len(raw)), "zero_yield_rows_kept": int((df[TARGET] == 0).sum())}
    df = df.dropna(subset=["Previous_Yield_kg_ha"]).reset_index(drop=True)
    notes["rows_with_previous_year"] = int(len(df))
    notes["districts"] = int(df["District"].nunique())
    notes["years"] = [int(df["Crop_Year"].min()), int(df["Crop_Year"].max())]
    return df, notes


def latest_years(frame: pd.DataFrame) -> list[int]:
    years = sorted(frame["Crop_Year"].unique())
    return [int(y) for y in years[-max(1, int(np.ceil(len(years) * TEST_SHARE))):]]


def main() -> None:
    ART.mkdir(exist_ok=True)
    RES.mkdir(exist_ok=True)
    df, notes = load()

    test_years = latest_years(df)
    train, test = df[~df["Crop_Year"].isin(test_years)], df[df["Crop_Year"].isin(test_years)]
    val_years = latest_years(train)
    fit, val = train[~train["Crop_Year"].isin(val_years)], train[train["Crop_Year"].isin(val_years)]

    # 1. Choose the model on validation years only.
    validation = {}
    for name, est in candidates().items():
        p = pipeline(est).fit(fit[FEATURES], fit[TARGET])
        validation[name] = scores(val[TARGET], p.predict(val[FEATURES]))
    chosen = min(validation, key=lambda n: validation[n]["mae"])

    # 2. Score everything on the test years (models trained on all training years).
    y = test[TARGET].to_numpy()
    test_scores, test_pred = {}, {}
    for name, est in candidates().items():
        p = pipeline(est).fit(train[FEATURES], train[TARGET])
        test_pred[name] = p.predict(test[FEATURES])
        test_scores[name] = scores(y, test_pred[name])
    persistence = test["Previous_Yield_kg_ha"].to_numpy()
    test_scores["Persistence (previous year)"] = scores(y, persistence)
    dmean = train.groupby("District")[TARGET].mean()
    test_scores["District mean"] = scores(y, test["District"].map(dmean).fillna(train[TARGET].mean()))
    v1_style = Pipeline([("pre", ColumnTransformer([
        ("district", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
        ("num", "passthrough", ["Crop_Year", "Area_ha"])])),
        ("model", RandomForestRegressor(n_estimators=100, max_depth=16, min_samples_leaf=5, random_state=SEED, n_jobs=-1))])
    v1_style.fit(train[FEATURES], train[TARGET])
    test_scores["v1-style RF (no previous year)"] = scores(y, v1_style.predict(test[FEATURES]))

    chosen_pred = test_pred[chosen]
    abs_m, abs_p = np.abs(chosen_pred - y), np.abs(persistence - y)
    head_to_head = {
        "model_closer_share": round(float((abs_m < abs_p).mean()), 4),
        "persistence_closer_share": round(float((abs_p < abs_m).mean()), 4),
        "consecutive_year_rows": scores(y[test["gap_years"].to_numpy() == 1],
                                        chosen_pred[test["gap_years"].to_numpy() == 1]),
        "consecutive_year_rows_persistence": scores(y[test["gap_years"].to_numpy() == 1],
                                                    persistence[test["gap_years"].to_numpy() == 1]),
    }

    # 3. Ship: chosen model refit on every labelled row (for forecasting years after the data).
    final = pipeline(candidates()[chosen]).fit(df[FEATURES], df[TARGET])
    initial = [("District", StringTensorType([None, 1]))] + [(c, FloatTensorType([None, 1])) for c in NUMERIC]
    onx = convert_sklearn(final, initial_types=initial, target_opset={"": 15, "ai.onnx.ml": 3})
    onnx_path = ART / MODEL_FILE
    onnx_path.write_bytes(onx.SerializeToString())
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    feeds = {"District": test[["District"]].to_numpy().astype(object)}
    feeds.update({c: test[[c]].to_numpy().astype(np.float32) for c in NUMERIC})
    ort_pred = sess.run(None, feeds)[0].reshape(-1)
    onnx_diff = float(np.abs(ort_pred - final.predict(test[FEATURES])).max())

    districts = sorted(df["District"].unique())
    last = df.sort_values("Crop_Year").groupby("District").tail(1)
    schema = {
        "module": MODULE,
        "version": VERSION,
        "task": "regression",
        "crop": "Bajra (pearl millet) only",
        "target": {"name": TARGET, "unit": "kg/ha", "note": "District yield of pearl millet, kg per hectare"},
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "Runs on-device. No network required for inference.",
            "model_file": MODEL_FILE,
            "inputs": "District: string[1,1]; Crop_Year, Area_ha, Previous_Yield_kg_ha: float32[1,1] each",
        },
        "inputs": [
            {"name": "District", "type": "string", "note": "ICRISAT district name; unknown names still run (flagged)"},
            {"name": "Crop_Year", "type": "float", "note": "Year to estimate"},
            {"name": "Area_ha", "type": "float", "note": "Pearl millet area in the district, hectares"},
            {"name": "Previous_Yield_kg_ha", "type": "float", "note": "Observed yield of the previous year, kg/ha"},
        ],
        "feature_order": FEATURES,
        "numeric_features": NUMERIC,
        "categorical_features": CATEGORICAL,
        "known_districts": districts,
        "preprocessing": {"bundled_in_onnx": True, "note": "One-hot of District is inside the ONNX graph."},
        "excluded_features": ["production_tonnes (leaks yield)", "season (always 'Total')", "crop (Bajra only)"],
        "recommended_policy": "report_model_with_persistence",
        "policy_note": ("The model and last year's yield have almost the same test MAE; infer.py returns both. "
                        "Use the model value, and quote last year's value beside it."),
        "honesty": ("v2: Bajra only, district level, ICRISAT 1966-2017. Previous-year yield carries most of the "
                    "skill. Not a farm-level or weather-aware forecast."),
        "metrics_holdout": {
            "mae": test_scores[chosen]["mae"],
            "persistence": {"mae": test_scores["Persistence (previous year)"]["mae"]},
            "unit": "kg/ha",
        },
        "train": {
            "seed": SEED,
            "algorithm": f"{chosen} (chosen on validation years {val_years[0]}-{val_years[-1]})",
            "split": f"test years {test_years[0]}-{test_years[-1]} (latest 20%), train earlier",
            "n_train": int(len(train)),
            "n_test": int(len(test)),
            "shipped_model": "refit on all rows after evaluation (for years after 2017)",
        },
        "last_observed": {r.District: {"year": int(r.Crop_Year), "yield_kg_ha": round(float(r.Yield_kg_ha), 1),
                                       "area_ha": float(r.Area_ha)} for r in last.itertuples()},
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema_v2.json").write_text(json.dumps(schema, indent=2))
    manifest = {
        MODEL_FILE: sha256(onnx_path),
        "schema_v2.json": sha256(ART / "schema_v2.json"),
        "dataset": "data/raw/bajra_district_icrisat.csv",
        "dataset_rows_used": int(len(df)),
        "model_bytes": onnx_path.stat().st_size,
        "sklearn": sklearn.__version__,
        "legacy_v1": {"yield_v1.onnx": sha256(ART / "yield_v1.onnx"), "schema_v1.json": sha256(ART / "schema_v1.json")},
    }
    (ART / "manifest_v2.json").write_text(json.dumps(manifest, indent=2))

    out = {
        "model_version": VERSION,
        "mae": test_scores[chosen]["mae"],
        "bajra_mae": test_scores[chosen]["mae"],
        "unit": "kg/ha",
        "metrics_holdout": schema["metrics_holdout"],
        "data": notes,
        "split": {"train_rows": int(len(train)), "test_rows": int(len(test)), "test_years": test_years,
                  "validation_years": val_years},
        "validation_for_model_choice": validation,
        "chosen_model": chosen,
        "test": test_scores,
        "chosen_vs_persistence": head_to_head,
        "onnx_vs_sklearn_max_abs_diff_kg_ha": round(onnx_diff, 4),
    }
    ((RES / "v2").mkdir(exist_ok=True) or RES / "v2" / "metrics.json").write_text(json.dumps(out, indent=2))
    pd.DataFrame([{"model": k, **v} for k, v in test_scores.items()]).to_csv(RES / "model_comparison_v2.csv", index=False)
    print(json.dumps(out, indent=2))
    print("model bytes", onnx_path.stat().st_size)


if __name__ == "__main__":
    main()
