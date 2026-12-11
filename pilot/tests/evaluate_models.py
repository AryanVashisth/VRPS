"""Accuracy check for every pilot module: how often does each model guess right?

Run from the pilot folder:
    python tests/evaluate_models.py

Every number is measured on rows the model did NOT train on:
- Module 1, 2, 5: the shipped ONNX model was trained on the train split only,
  so it is run directly on the test split.
- Module 3, 4, 6: the shipped model was refit on all rows, so testing it on any
  of them would be cheating. The same recipe is retrained on the train split
  (or per CV fold) and scored on the held-out rows. The shipped ONNX model is
  also run on all rows, reported separately as "on seen data".

Regression modules (2, 5) have no right/wrong answer, so "accuracy" there is
the share of predictions within a stated tolerance of the true value.

Writes tests/MODEL_ACCURACY_REPORT.md and tests/model_accuracy.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, r2_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold, cross_val_predict, train_test_split

PILOT = Path(__file__).resolve().parents[1]
if str(PILOT) not in sys.path:
    sys.path.insert(0, str(PILOT))

SEED = 42
MOISTURE_TOL = 0.01      # +/- 0.01 volumetric water content (1 percentage point)
YIELD_TOL = 0.20         # +/- 20 % of the true yield


def pct(x: float) -> float:
    return round(100 * float(x), 2)


# ---------------------------------------------------------------- Module 1
def eval_module_1() -> dict:
    from module_01_soil_fertility.src.infer import SoilFertilityModel

    d = PILOT / "module_01_soil_fertility"
    data = pd.read_csv(d / "data/processed/soil_fertility_india_v1.csv")
    feats = ["N", "P", "K", "ph"]
    y = data["fertility"].astype(int)
    _, te = train_test_split(data, test_size=0.2, stratify=y, random_state=SEED)
    X_te, y_te = te[feats], te["fertility"].astype(int)

    model = SoilFertilityModel()
    out = model.session.run(None, {model._input: X_te.to_numpy(np.float32)})
    pred = np.asarray(out[0]).reshape(-1).astype(int)
    per_class = {model.labels[c]: pct(np.mean(pred[y_te.to_numpy() == c] == c)) for c in sorted(model.labels)}
    ok = pred == y_te.to_numpy()
    per_source = {s: {"rows": int((te["source"] == s).sum()), "accuracy_pct": pct(ok[(te["source"] == s).to_numpy()].mean())}
                  for s in sorted(te["source"].unique())}
    return {
        "module": "1 Soil fertility", "task": "classification",
        "tested_on": f"holdout 20% ({len(y_te)} rows), shipped ONNX",
        "accuracy_pct": pct(accuracy_score(y_te, pred)),
        "macro_f1": round(f1_score(y_te, pred, average="macro"), 4),
        "per_class_accuracy_pct": per_class,
        "per_source_accuracy": per_source,
        "note": "only public_soil_fertility_labeled has lab-assigned labels; the other sources are labelled by rule",
    }


# ---------------------------------------------------------------- Module 2
def eval_module_2() -> dict:
    from module_02_soil_moisture.src.infer import SoilMoistureModel

    d = PILOT / "module_02_soil_moisture"
    test = pd.read_csv(d / "data/processed/port1_4h_test_features.csv")
    model = SoilMoistureModel()
    X = test[model.feature_order].to_numpy(np.float32)
    pred = np.asarray(model.session.run(None, {model._input: X})[0]).reshape(-1)
    y = test["target"].to_numpy()
    persist = test["lag_0"].to_numpy()
    return {
        "module": "2 Soil moisture (4 h ahead)", "task": "regression",
        "tested_on": f"chronological test split ({len(y)} rows), shipped ONNX",
        "accuracy_pct": pct(np.mean(np.abs(pred - y) <= MOISTURE_TOL)),
        "accuracy_rule": f"prediction within +/-{MOISTURE_TOL} water content of the true value",
        "mae": round(mean_absolute_error(y, pred), 5),
        "r2": round(r2_score(y, pred), 4),
        "persistence_baseline": {
            "accuracy_pct": pct(np.mean(np.abs(persist - y) <= MOISTURE_TOL)),
            "mae": round(mean_absolute_error(y, persist), 5),
        },
    }


# ---------------------------------------------------------------- Module 3
def eval_module_3() -> dict:
    from module_03_crop_recommendation.src.infer import CropRecommendationModel
    from module_03_crop_recommendation.src.train import FEATURES, TARGET, make_baseline

    d = PILOT / "module_03_crop_recommendation"
    data = pd.read_csv(d / "data/processed/crop_recommendation_v1.csv")
    model = CropRecommendationModel()
    name_to_id = {v: k for k, v in model.labels.items()}
    X, y = data[FEATURES], data[TARGET].astype(str).map(name_to_id).to_numpy()
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    pred = make_baseline().fit(X_tr, y_tr).predict(X_te)
    ship = np.asarray(model.session.run(None, {model._input: X.to_numpy(np.float32)})[0]).reshape(-1)
    wrong = pd.Series([model.labels[t] for t, p in zip(y_te, pred) if t != p]).value_counts().to_dict()
    return {
        "module": "3 Crop recommendation", "task": "classification",
        "tested_on": f"holdout 20% ({len(y_te)} rows), same recipe retrained on train split",
        "accuracy_pct": pct(accuracy_score(y_te, pred)),
        "macro_f1": round(f1_score(y_te, pred, average="macro"), 4),
        "shipped_onnx_on_seen_data_pct": pct(np.mean(ship == y)),
        "wrong_guesses_by_true_crop": wrong,
    }


# ---------------------------------------------------------------- Module 4
def eval_module_4() -> dict:
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel
    from module_04_fertilizer_recommendation.src.train import CATEGORICAL, NUMERIC, TARGET, load_clean, make_pipeline

    df, _ = load_clean()
    names = sorted(df[TARGET].unique())
    X, y = df[NUMERIC + CATEGORICAL], df[TARGET].map({n: i for i, n in enumerate(names)}).to_numpy()
    oof = cross_val_predict(make_pipeline(), X, y, cv=StratifiedKFold(5, shuffle=True, random_state=SEED))

    model = FertilizerModel()
    ship_ok = 0
    for row, true in zip(df.to_dict("records"), df[TARGET]):
        row = {**row, "Soil Type": row["Soil_Type"], "Crop Type": row["Crop_Type"]}
        ship_ok += model.predict_one(row)["fertilizer"] == true
    return {
        "module": "4 Fertilizer recommendation", "task": "classification",
        "tested_on": f"5-fold cross-validation, every row predicted while held out ({len(y)} rows)",
        "accuracy_pct": pct(accuracy_score(y, oof)),
        "macro_f1": round(f1_score(y, oof, average="macro"), 4),
        "shipped_onnx_on_seen_data_pct": pct(ship_ok / len(df)),
        "note": "only 99 unique rows, so each wrong guess moves accuracy by ~1 point",
    }


# ---------------------------------------------------------------- Module 5
def eval_module_5() -> dict:
    from module_05_crop_yield.src.infer import CropYieldModel
    from module_05_crop_yield.src.train import CATEGORICAL, NUMERIC, TRAIN_LAST_YEAR, load_clean

    df, _ = load_clean()
    test = df[df["Crop_Year"] > TRAIN_LAST_YEAR].reset_index(drop=True)
    model = CropYieldModel()
    cols = [test[c].to_numpy(np.float32) for c in NUMERIC]
    cols += [test[c].map(model.maps[c]).fillna(model.unknown).to_numpy(np.float32) for c in CATEGORICAL]
    pred = np.asarray(model.session.run(None, {"input": np.column_stack(cols).astype(np.float32)})[0]).reshape(-1)
    y = test["Yield"].to_numpy()

    def within(mask):
        yy, pp = y[mask & (y > 0)], pred[mask & (y > 0)]
        return pct(np.mean(np.abs(pp - yy) <= YIELD_TOL * yy))

    bajra = (test["Crop"] == "Bajra").to_numpy()
    return {
        "module": "5 Crop yield", "task": "regression",
        "tested_on": f"years after {TRAIN_LAST_YEAR} ({len(y)} rows), shipped ONNX",
        "accuracy_pct": within(np.ones(len(y), bool)),
        "accuracy_rule": f"prediction within +/-{int(YIELD_TOL * 100)}% of the true yield (rows with yield > 0)",
        "mae": round(mean_absolute_error(y, pred), 4),
        "r2": round(r2_score(y, pred), 4),
        "bajra_only": {"rows": int(bajra.sum()), "accuracy_pct": within(bajra),
                       "mae": round(mean_absolute_error(y[bajra], pred[bajra]), 4)},
    }


# ---------------------------------------------------------------- Module 6
def eval_module_6() -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    from module_06_pearl_millet_disease.src.infer import PearlMilletDiseaseModel

    d = PILOT / "module_06_pearl_millet_disease"
    df = pd.read_csv(d / "data/processed/pearl_millet_images_v3.csv")
    X = np.load(d / "data/cache/embeddings_v3.npz")["X"].astype(np.float32)
    assert len(X) == len(df), "embedding cache does not match the image index"
    model = PearlMilletDiseaseModel()
    C = model.schema["train"]["logreg_C"]
    y, orig = df["label_id"].to_numpy(), (df["aug"] == 0).to_numpy()

    # same photo-group folds as train.py: augmented copies never leak into the test fold
    o = df[orig].reset_index()
    oof = np.full(len(df), -1)
    for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(o, o["label_id"], o["group"]):
        is_te = df["group"].isin(set(o.loc[te, "group"])).to_numpy()
        tr_idx, te_idx = np.where(~is_te)[0], np.where(is_te & orig)[0]
        sc = StandardScaler().fit(X[tr_idx])
        clf = LogisticRegression(C=C, class_weight="balanced", max_iter=3000, random_state=SEED)
        clf.fit(sc.transform(X[tr_idx]), y[tr_idx])
        oof[te_idx] = clf.predict(sc.transform(X[te_idx]))

    idx = np.where(orig)[0]
    per_class = {model.labels[c]: pct(np.mean(oof[idx][y[idx] == c] == c)) for c in sorted(model.labels)}

    demo = sorted((d / "data/demo_images").glob("*"))
    demo_ok = 0
    for p in demo:
        true = p.name.split("__")[0].replace("_", " ").lower()
        got = model.predict_from_image(p)["disease"].lower()
        demo_ok += got == true or (true == "sclerospora graminicola" and got == "downy mildew")
    return {
        "module": "6 Pearl millet disease", "task": "classification (image)",
        "tested_on": f"5-fold photo-group CV on original photos ({len(idx)} images), head retrained per fold",
        "accuracy_pct": pct(accuracy_score(y[idx], oof[idx])),
        "macro_f1": round(f1_score(y[idx], oof[idx], average="macro"), 4),
        "per_class_accuracy_pct": per_class,
        "shipped_onnx_on_demo_images": f"{demo_ok}/{len(demo)} correct (demo photos were in training)",
    }


EVALS = [eval_module_1, eval_module_2, eval_module_3, eval_module_4, eval_module_5, eval_module_6]


def write_report(results: list[dict]) -> str:
    lines = [
        "# Model accuracy report", "",
        "Generated by `python tests/evaluate_models.py`. Every accuracy is on data the model did not train on.", "",
        "| Module | Task | Accuracy | Tested on |", "|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['module']} | {r['task']} | **{r['accuracy_pct']}%** | {r['tested_on']} |")
    lines += ["", "## Details", ""]
    for r in results:
        lines += [f"### {r['module']}", "", "```json", json.dumps(r, indent=2), "```", ""]
    return "\n".join(lines)


def main() -> None:
    results = []
    for fn in EVALS:
        try:
            r = fn()
        except Exception as exc:  # keep going so one broken module does not hide the others
            r = {"module": fn.__name__, "task": "-", "accuracy_pct": "ERROR", "tested_on": repr(exc)}
        results.append(r)
        print(f"{r['module']:32s} {str(r['accuracy_pct']):>7}%   {r['tested_on']}")
        if "accuracy_rule" in r:
            print(f"{'':32s}          rule: {r['accuracy_rule']}")
    out = Path(__file__).resolve().parent
    (out / "model_accuracy.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (out / "MODEL_ACCURACY_REPORT.md").write_text(write_report(results), encoding="utf-8")
    print(f"\nReport: {out / 'MODEL_ACCURACY_REPORT.md'}")


if __name__ == "__main__":
    main()
