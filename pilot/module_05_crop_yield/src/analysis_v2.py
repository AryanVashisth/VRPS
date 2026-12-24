"""Extra analysis of the v2 yield model: input ablation, error by test year, error by yield level.

Run: python -m src.analysis_v2   ->  results/v2_analysis.json
Uses exactly the data, split and estimator settings of src/train.py. Changes no model files.
"""
from __future__ import annotations

import json

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from .train_v2 import RES, SEED, TARGET, latest_years, load


def gb(cat: list[str], num: list[str]) -> Pipeline:
    parts = []
    if cat:
        parts.append(("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat))
    if num:
        parts.append(("num", "passthrough", num))
    return Pipeline([("pre", ColumnTransformer(parts)), ("model", HistGradientBoostingRegressor(
        max_iter=200, learning_rate=0.06, l2_regularization=1.0, random_state=SEED))])


def sc(y, p) -> dict:
    return {"mae": round(float(mean_absolute_error(y, p)), 1), "rmse": round(float(root_mean_squared_error(y, p)), 1)}


def main() -> None:
    df, _ = load()
    test_years = latest_years(df)
    tr, te = df[~df["Crop_Year"].isin(test_years)], df[df["Crop_Year"].isin(test_years)]
    y = te[TARGET].to_numpy()

    # 1. Ablation: remove one input at a time (same estimator, same split).
    sets = {
        "All four inputs (v2)": (["District"], ["Crop_Year", "Area_ha", "Previous_Yield_kg_ha"]),
        "Without last year's yield": (["District"], ["Crop_Year", "Area_ha"]),
        "Without district": ([], ["Crop_Year", "Area_ha", "Previous_Yield_kg_ha"]),
        "Without area": (["District"], ["Crop_Year", "Previous_Yield_kg_ha"]),
        "Without year": (["District"], ["Area_ha", "Previous_Yield_kg_ha"]),
        "Last year's yield only": ([], ["Previous_Yield_kg_ha"]),
    }
    ablation, full_pred = {}, None
    for name, (cat, num) in sets.items():
        p = gb(cat, num).fit(tr[cat + num], tr[TARGET]).predict(te[cat + num])
        ablation[name] = sc(y, p)
        if full_pred is None:
            full_pred = p
    ablation["Persistence (no model)"] = sc(y, te["Previous_Yield_kg_ha"].to_numpy())

    # 2. Error by test year.
    pers = te["Previous_Yield_kg_ha"].to_numpy()
    by_year = {}
    for yr in test_years:
        m = (te["Crop_Year"] == yr).to_numpy()
        by_year[str(yr)] = {"n": int(m.sum()), "model_mae": round(float(np.abs(full_pred[m] - y[m]).mean()), 1),
                            "persistence_mae": round(float(np.abs(pers[m] - y[m]).mean()), 1),
                            "mean_yield": round(float(y[m].mean()), 1)}
    wins = sum(v["model_mae"] < v["persistence_mae"] for v in by_year.values())

    # 3. Error by yield level (quartiles of the true test yield).
    q = np.quantile(y, [0.25, 0.5, 0.75])
    bands = {"Lowest 25%": y <= q[0], "25-50%": (y > q[0]) & (y <= q[1]), "50-75%": (y > q[1]) & (y <= q[2]),
             "Highest 25%": y > q[2]}
    by_level = {k: {"n": int(m.sum()), "yield_range": f"{y[m].min():.0f}-{y[m].max():.0f}",
                    "model_mae": round(float(np.abs(full_pred[m] - y[m]).mean()), 1),
                    "persistence_mae": round(float(np.abs(pers[m] - y[m]).mean()), 1)} for k, m in bands.items()}

    # 4. Large misses: share of rows off by more than 500 kg/ha.
    big = {"model": round(float((np.abs(full_pred - y) > 500).mean()), 4),
           "persistence": round(float((np.abs(pers - y) > 500).mean()), 4)}

    out = {"ablation_test_mae_kg_ha": ablation, "by_test_year": by_year,
           "years_model_better": f"{wins} of {len(test_years)}", "by_yield_level": by_level,
           "share_of_rows_off_by_more_than_500_kg_ha": big}
    (RES / "v2_analysis.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
