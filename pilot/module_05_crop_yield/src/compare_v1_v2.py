"""Module 5 old vs new: v1 all-crop RF against the v2 method (Bajra, previous-year yield). Run: python -m src.compare_v1_v2

Test A: pilot's own table and split (train <= 2016, test 2017-2020), Bajra rows.
Test B: candidate's district table, candidate's own chronological split (latest 20% of years).
Writes results/v1_vs_v2_comparison.json only.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import onnxruntime as ort
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error, median_absolute_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

PILOT = str(Path(__file__).resolve().parents[1])
CAND = f"{PILOT}/data/raw/bajra_district_icrisat.csv"
SEED = 42


def scores(y, p):
    return {"n": int(len(y)), "mae": round(float(mean_absolute_error(y, p)), 4),
            "median_ae": round(float(median_absolute_error(y, p)), 4),
            "rmse": round(float(root_mean_squared_error(y, p)), 4),
            "r2": round(float(r2_score(y, p)), 4)}


def candidate_models():
    # Exactly the three estimators in Yield Prediction/app.py
    return {
        "Random Forest": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Extra Trees": ExtraTreesRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=-1),
        "Gradient Boosting": HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, l2_regularization=1.0,
                                                           random_state=SEED),
    }


def candidate_pipe(est, cat, num):
    pre = ColumnTransformer([
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                          ("oh", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat),
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num),
    ])
    return Pipeline([("pre", pre), ("model", est)])


out = {}

# ---------------- Test A: pilot data, pilot split --------------------------------------------
df = pd.read_csv(f"{PILOT}/data/raw/crop_yield.csv")
for c in ["Crop", "Season", "State"]:
    df[c] = df[c].astype(str).str.strip()
df = df.dropna(subset=["Crop_Year", "Area", "Annual_Rainfall", "Yield"])
df = df[df["Area"] > 0].reset_index(drop=True)

schema = json.load(open(f"{PILOT}/artifacts/schema_v1.json"))
maps = schema["categorical_encoding"]["maps"]
sess = ort.InferenceSession(f"{PILOT}/artifacts/yield_v1.onnx", providers=["CPUExecutionProvider"])


def v1_predict(rows):
    X = np.column_stack([rows["Crop_Year"], rows["Area"], rows["Annual_Rainfall"]] +
                        [rows[c].map(maps[c]).fillna(-1) for c in ["Crop", "Season", "State"]]).astype(np.float32)
    return sess.run(None, {sess.get_inputs()[0].name: X})[0].reshape(-1)


b = df[df["Crop"] == "Bajra"].sort_values(["State", "Season", "Crop_Year"]).copy()
# previous observed yield for the same state + season (the candidate's lag feature)
b["prev_yield"] = b.groupby(["State", "Season"])["Yield"].shift(1)
train_a = b[b["Crop_Year"] <= 2016]
test_a = b[b["Crop_Year"] > 2016]
test_lag = test_a.dropna(subset=["prev_yield"])
train_lag = train_a.dropna(subset=["prev_yield"])

A = {"bajra_test_rows_all": int(len(test_a)), "bajra_test_rows_with_prev_year": int(len(test_lag)),
     "train_rows_with_prev_year": int(len(train_lag))}
A["v1_pilot_rf_all_85_rows"] = scores(test_a["Yield"], v1_predict(test_a))
A["v1_pilot_rf"] = scores(test_lag["Yield"], v1_predict(test_lag))
A["persistence_prev_year"] = scores(test_lag["Yield"], test_lag["prev_yield"])
feats = ["State", "Season", "Crop_Year", "Area", "prev_yield"]
for name, est in candidate_models().items():
    p = candidate_pipe(est, ["State", "Season"], ["Crop_Year", "Area", "prev_yield"])
    p.fit(train_lag[feats], train_lag["Yield"])
    A[f"candidate_{name}"] = scores(test_lag["Yield"], p.predict(test_lag[feats]))
# robustness: drop the extreme outlier rows (yield > 10 t/ha is not a real bajra yield)
sane = test_lag[test_lag["Yield"] <= 10]
A["rows_yield_le_10"] = int(len(sane))
A["v1_pilot_rf_yield_le_10"] = scores(sane["Yield"], v1_predict(sane))
A["persistence_yield_le_10"] = scores(sane["Yield"], sane["prev_yield"])
p = candidate_pipe(candidate_models()["Random Forest"], ["State", "Season"], ["Crop_Year", "Area", "prev_yield"])
p.fit(train_lag[feats], train_lag["Yield"])
A["candidate_Random Forest_yield_le_10"] = scores(sane["Yield"], p.predict(sane[feats]))
A["outlier_rows"] = test_lag[test_lag["Yield"] > 10][["State", "Season", "Crop_Year", "Yield"]].to_dict("records")
out["test_A_pilot_data"] = A

# ---------------- Test B: candidate district data, candidate split -------------------------------
d = pd.read_csv(CAND)
d = d[d["crop"].str.lower().str.replace(" ", "").isin(["bajra", "pearlmillet", "pearlmillet(bajra)"])]
B = {}
d = pd.read_csv(CAND)
d = d[d["crop"] == "Pearl Millet (Bajra)"].copy()
d["year_num"] = d["year"].astype(int)
d = d.dropna(subset=["yield_kg_ha"])
d = d[d["yield_kg_ha"] >= 0]
B["bajra_rows"] = int(len(d))
B["zero_yield_rows"] = int((d["yield_kg_ha"] == 0).sum())
d = d.sort_values(["district", "crop", "season", "year_num"])
d["prev"] = d.groupby(["district", "crop", "season"])["yield_kg_ha"].shift(1)
d["prev_gap_years"] = d["year_num"] - d.groupby(["district", "crop", "season"])["year_num"].shift(1)
d = d.dropna(subset=["prev"])
years = sorted(d["year_num"].unique())
test_years = years[-max(1, int(np.ceil(len(years) * 0.2))):]
tr, te = d[~d["year_num"].isin(test_years)], d[d["year_num"].isin(test_years)]
B.update({"usable_rows": int(len(d)), "districts": int(d["district"].nunique()),
          "train_rows": int(len(tr)), "test_rows": int(len(te)), "test_years": [int(y) for y in test_years],
          "test_prev_gap_gt1_years": int((te["prev_gap_years"] > 1).sum())})
B["persistence_prev_year"] = scores(te["yield_kg_ha"], te["prev"])
mean_d = tr.groupby("district")["yield_kg_ha"].mean()
B["district_mean_baseline"] = scores(te["yield_kg_ha"], te["district"].map(mean_d).fillna(tr["yield_kg_ha"].mean()))
fcols = ["district", "season", "year_num", "area_ha", "prev"]
fitted = {}
for name, est in candidate_models().items():
    p = candidate_pipe(est, ["district", "season"], ["year_num", "area_ha", "prev"])
    p.fit(tr[fcols], tr["yield_kg_ha"])
    pr = p.predict(te[fcols])
    B[f"candidate_{name}"] = scores(te["yield_kg_ha"], pr)
    fitted[name] = pr
# v1-style model: same RF settings as the pilot, no previous-year input (no rainfall in this table)
p = candidate_pipe(RandomForestRegressor(n_estimators=100, max_depth=16, min_samples_leaf=5, random_state=SEED,
                                         n_jobs=-1), ["district", "season"], ["year_num", "area_ha"])
p.fit(tr[fcols], tr["yield_kg_ha"])
B["v1_style_rf_no_prev_year"] = scores(te["yield_kg_ha"], p.predict(te[fcols]))
# validation-based choice (no peeking at test): last 20% of TRAIN years as validation
tr_years = sorted(tr["year_num"].unique())
val_years = tr_years[-max(1, int(np.ceil(len(tr_years) * 0.2))):]
tr2, va = tr[~tr["year_num"].isin(val_years)], tr[tr["year_num"].isin(val_years)]
val = {}
for name, est in candidate_models().items():
    p = candidate_pipe(est, ["district", "season"], ["year_num", "area_ha", "prev"])
    p.fit(tr2[fcols], tr2["yield_kg_ha"])
    val[name] = round(float(mean_absolute_error(va["yield_kg_ha"], p.predict(va[fcols]))), 2)
B["validation_mae_for_model_choice"] = val
B["chosen_on_validation"] = min(val, key=val.get)
out["test_B_candidate_data"] = B

print(json.dumps(out, indent=1))
json.dump(out, open(f"{PILOT}/results/v1_vs_v2_comparison.json", "w"), indent=1)
