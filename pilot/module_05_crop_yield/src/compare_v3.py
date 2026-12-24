"""Module 5 v3 experiment: which inputs from v1 and v2 (plus API weather) predict Bajra yield best?

Run: python -m src.compare_v3   (after python -m src.build_dataset_v3)

Every feature set is scored on the same rows and the same chronological split:
  rows    : ICRISAT pearl millet district-years 1981-2017 with last year's yield and NASA POWER weather
  test    : latest 20% of years; validation: the 20% of years before that; fit: the rest
  model   : RF, Extra Trees and HistGradientBoosting tried per feature set; chosen on VALIDATION MAE only
  baseline: last year's yield (persistence) and the district mean, always reported
Weather is scored two ways: "season" uses the real June-September weather of the target year (known only
after the season); "at sowing" swaps in the district's 1981-2009 Kharif averages, which is all the model
would know when a farmer asks in June.
Outputs: results/v3/comparison.json, results/v3/comparison_table.csv
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import HuberRegressor, RidgeCV
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/bajra_district_weather_v3.csv"
OUT = ROOT / "results/v3"
SEED, SHARE = 42, 0.2
T = "Yield_kg_ha"

FEATURE_SETS = {
    "A v1 inputs (state, year, area, annual rain)": (["State"], ["Crop_Year", "Area_ha", "Annual_Rain_mm"]),
    "B v2 inputs (district, year, area, last year)": (["District"], ["Crop_Year", "Area_ha", "Prev_Yield"]),
    "C v2 + annual rain": (["District"], ["Crop_Year", "Area_ha", "Prev_Yield", "Annual_Rain_mm"]),
    "D v2 + Kharif rain and temperature": (["District"], ["Crop_Year", "Area_ha", "Prev_Yield", "Kharif_Rain_mm",
                                                           "Kharif_Tmean_C"]),
    "E D + rain vs normal": (["District"], ["Crop_Year", "Area_ha", "Prev_Yield", "Kharif_Rain_mm",
                                            "Kharif_Tmean_C", "Rain_vs_Normal"]),
    "F E + state": (["District", "State"], ["Crop_Year", "Area_ha", "Prev_Yield", "Kharif_Rain_mm",
                                            "Kharif_Tmean_C", "Rain_vs_Normal"]),
    "G v1 + v2 (no weather) + state": (["District", "State"], ["Crop_Year", "Area_ha", "Prev_Yield"]),
    "H trees: v2 + 5-year average + weather anomalies": (["District"], ["Crop_Year", "Area_ha", "Prev_Yield", "Recent5",
                                                                       "Prev_dev", "Rain_anom", "T_anom"]),
    # Linear change models: next year = last year + a*(last year - 5-year average) + b*rain anomaly + c*temp anomaly
    "L1 linear: pull back to 5-year average": ([], ["Prev_dev"]),
    "L2 linear: L1 + Kharif rain vs normal": ([], ["Prev_dev", "Rain_anom"]),
    "L3 linear: L2 + Kharif temperature vs normal": ([], ["Prev_dev", "Rain_anom", "T_anom"]),
}
WEATHER = ["Annual_Rain_mm", "Kharif_Rain_mm", "Kharif_Tmean_C", "Rain_vs_Normal", "Rain_anom", "T_anom"]
LINEAR = ("L1", "L2", "L3")


def models() -> dict:
    return {
        "Random Forest": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Extra Trees": ExtraTreesRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Gradient Boosting": HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06,
                                                           l2_regularization=1.0, random_state=SEED),
    }


def linear_models() -> dict:
    return {"Ridge": RidgeCV(alphas=np.logspace(-2, 3, 20)), "Huber": HuberRegressor(max_iter=1000)}


def pipe(cat, num, est) -> Pipeline:
    parts = [("num", "passthrough", num)]
    if cat:
        parts.insert(0, ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat))
    pre = ColumnTransformer(parts)
    return Pipeline([("pre", pre), ("model", est)])


def sc(y, p) -> dict:
    return {"n": int(len(y)), "mae": round(float(mean_absolute_error(y, p)), 1),
            "rmse": round(float(root_mean_squared_error(y, p)), 1), "r2": round(float(r2_score(y, p)), 3)}


def latest(frame, share=SHARE) -> list[int]:
    ys = sorted(frame["Crop_Year"].unique())
    return [int(y) for y in ys[-max(1, int(np.ceil(len(ys) * share))):]]


def load() -> pd.DataFrame:
    d = pd.read_csv(DATA).sort_values(["Dist_Code", "Crop_Year"])
    g = d.groupby("Dist_Code")
    d["Prev_Yield"] = g[T].shift(1)
    d["gap"] = d["Crop_Year"] - g["Crop_Year"].shift(1)
    # average of the district's 5 previous observed yields (past only), and last year's distance from it
    d["Recent5"] = g[T].transform(lambda x: x.shift(1).rolling(5, min_periods=2).mean())
    d["Prev_dev"] = d["Prev_Yield"] - d["Recent5"]
    d = d[(d["gap"] == 1) & d["Prev_Yield"].notna() & d["Recent5"].notna()]  # last year's yield must be last year's
    d = d.dropna(subset=["Kharif_Rain_mm", "Kharif_Tmean_C", "Annual_Rain_mm"])
    d["District"] = d["District"] + " | " + d["State"]           # same name in two states stays two districts
    return d.reset_index(drop=True)


def add_normals(d: pd.DataFrame, upto: int) -> pd.DataFrame:
    base = d[d["Crop_Year"] <= upto].groupby("Dist_Code")[["Kharif_Rain_mm", "Kharif_Tmean_C", "Annual_Rain_mm"]].mean()
    d = d.join(base.add_suffix("_norm"), on="Dist_Code")
    for c in ["Kharif_Rain_mm", "Kharif_Tmean_C", "Annual_Rain_mm"]:
        d[c + "_norm"] = d[c + "_norm"].fillna(d[c].mean())
    d["Rain_vs_Normal"] = d["Kharif_Rain_mm"] / d["Kharif_Rain_mm_norm"].clip(lower=1)
    d["Rain_anom"] = d["Rain_vs_Normal"] - 1
    d["T_anom"] = d["Kharif_Tmean_C"] - d["Kharif_Tmean_C_norm"]
    return d


def at_sowing(frame: pd.DataFrame) -> pd.DataFrame:
    f = frame.copy()
    for c in ["Kharif_Rain_mm", "Kharif_Tmean_C", "Annual_Rain_mm"]:
        f[c] = f[c + "_norm"]
    f["Rain_vs_Normal"], f["Rain_anom"], f["T_anom"] = 1.0, 0.0, 0.0
    return f


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    d = load()
    test_years = latest(d)
    trainall = d[~d["Crop_Year"].isin(test_years)]
    val_years = latest(trainall)
    d = add_normals(d, upto=min(test_years) - 1)                # normals use pre-test years only
    train, test = d[~d["Crop_Year"].isin(test_years)], d[d["Crop_Year"].isin(test_years)]
    fit, val = train[~train["Crop_Year"].isin(val_years)], train[train["Crop_Year"].isin(val_years)]
    y = test[T].to_numpy()

    res = {"data": {"rows": int(len(d)), "districts": int(d["Dist_Code"].nunique()),
                    "states": int(d["State"].nunique()), "years": [int(d["Crop_Year"].min()), int(d["Crop_Year"].max())],
                    "fit_years": [int(fit["Crop_Year"].min()), int(fit["Crop_Year"].max())],
                    "validation_years": val_years, "test_years": test_years,
                    "rows_fit": int(len(fit)), "rows_val": int(len(val)), "rows_test": int(len(test))},
           "baselines": {"Last year's yield (persistence)": sc(y, test["Prev_Yield"]),
                         "5-year district average": sc(y, test["Recent5"]),
                         "District mean": sc(y, test["Dist_Code"].map(train.groupby("Dist_Code")[T].mean())
                                             .fillna(train[T].mean()))},
           "sets": {}}
    preds = {}
    for name, (cat, num) in FEATURE_SETS.items():
        lin = name.startswith(LINEAR)
        fam = linear_models if lin else models
        targets = ["change"] if lin else (["level", "change"] if "Prev_Yield" in num else ["level"])
        for target in targets:
            key = name + (" [predict change]" if target == "change" and not lin else "")
            off_f = fit["Prev_Yield"] if target == "change" else 0
            val_res = {}
            for mname, est in fam().items():
                p = pipe(cat, num, est).fit(fit[cat + num], fit[T] - off_f)
                off_v = val["Prev_Yield"] if target == "change" else 0
                val_res[mname] = sc(val[T], p.predict(val[cat + num]) + off_v)
            best = min(val_res, key=lambda m: val_res[m]["mae"])
            off_t = train["Prev_Yield"] if target == "change" else 0
            p = pipe(cat, num, fam()[best]).fit(train[cat + num], train[T] - off_t)
            off = test["Prev_Yield"].to_numpy() if target == "change" else 0
            pt = p.predict(test[cat + num]) + off
            entry = {"categorical": cat, "numeric": num, "target": target, "validation": val_res, "chosen": best,
                     "validation_mae": val_res[best]["mae"], "test_season_weather": sc(y, pt)}
            if lin:
                entry["coefficients"] = dict(zip(num, np.round(p.named_steps["model"].coef_, 3).tolist()))
            if any(c in WEATHER for c in num):
                entry["test_at_sowing"] = sc(y, p.predict(at_sowing(test)[cat + num]) + off)
            preds[key] = pt
            res["sets"][key] = entry
            print(f"{key:58s} {best:18s} val {val_res[best]['mae']:6.1f}  test {entry['test_season_weather']['mae']:6.1f}"
                  + (f"  at-sowing {entry['test_at_sowing']['mae']:6.1f}" if "test_at_sowing" in entry else ""))

    # Winner chosen on validation MAE (never on test)
    win = min(res["sets"], key=lambda k: res["sets"][k]["validation_mae"])
    v2k = "B v2 inputs (district, year, area, last year)"
    res["winner_by_validation"] = win

    # Year-block bootstrap of the test MAE difference winner - v2 and winner - persistence
    rng = np.random.default_rng(SEED)
    yrs = test["Crop_Year"].to_numpy()
    ae = {k: np.abs(preds[k] - y) for k in preds}
    ae["persistence"] = np.abs(test["Prev_Yield"].to_numpy() - y)
    ae["avg5"] = np.abs(test["Recent5"].to_numpy() - y)

    def boot(a, b, n=2000):
        uy = np.unique(yrs)
        diffs = []
        for _ in range(n):
            pick = rng.choice(uy, len(uy), replace=True)
            idx = np.concatenate([np.where(yrs == u)[0] for u in pick])
            diffs.append(ae[a][idx].mean() - ae[b][idx].mean())
        lo, hi = np.percentile(diffs, [2.5, 97.5])
        return {"diff_mae": round(float(ae[a].mean() - ae[b].mean()), 1), "ci95": [round(float(lo), 1), round(float(hi), 1)]}

    res["bootstrap_by_year"] = {"winner_minus_v2": boot(win, v2k), "winner_minus_persistence": boot(win, "persistence"),
                                "winner_minus_5yr_average": boot(win, "avg5"),
                                "v2_minus_persistence": boot(v2k, "persistence")}
    by_year = {}
    for yv in sorted(set(yrs)):
        m = yrs == yv
        by_year[int(yv)] = {"winner": round(float(ae[win][m].mean()), 1), "v2": round(float(ae[v2k][m].mean()), 1),
                            "persistence": round(float(ae["persistence"][m].mean()), 1),
                            "avg5": round(float(ae["avg5"][m].mean()), 1), "n": int(m.sum())}
    res["by_test_year"] = by_year
    # Dry vs normal vs wet seasons (rain vs the district normal)
    rv = test["Rain_vs_Normal"].to_numpy()
    bands = {"dry (<80% of normal)": rv < 0.8, "normal (80-120%)": (rv >= 0.8) & (rv <= 1.2), "wet (>120%)": rv > 1.2}
    res["by_season_rain"] = {b: {"n": int(m.sum()), "winner": round(float(ae[win][m].mean()), 1),
                                 "v2": round(float(ae[v2k][m].mean()), 1),
                                 "persistence": round(float(ae["persistence"][m].mean()), 1),
                                 "avg5": round(float(ae["avg5"][m].mean()), 1)} for b, m in bands.items()}
    (OUT / "comparison.json").write_text(json.dumps(res, indent=1))
    rows = [{"feature_set": k, "model": v["chosen"], "validation_mae": v["validation_mae"],
             "test_mae_season": v["test_season_weather"]["mae"], "test_r2_season": v["test_season_weather"]["r2"],
             "test_mae_at_sowing": v.get("test_at_sowing", {}).get("mae")} for k, v in res["sets"].items()]
    rows += [{"feature_set": k, "model": "-", "test_mae_season": v["mae"], "test_r2_season": v["r2"]}
             for k, v in res["baselines"].items()]
    pd.DataFrame(rows).to_csv(OUT / "comparison_table.csv", index=False)
    print(json.dumps({k: res[k] for k in ("data", "baselines", "winner_by_validation", "bootstrap_by_year",
                                          "by_season_rain")}, indent=1))


if __name__ == "__main__":
    main()
