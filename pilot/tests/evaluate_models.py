"""Accuracy check for every pilot module: how often does each model guess right?

Run from the pilot folder:
    python tests/evaluate_models.py

Every number is measured on rows the model did NOT train on:
- Module 1, 2, 5: the shipped ONNX model was trained on the train split only,
  so it is run directly on the test split.
- Module 6: the shipped head was trained on train+val; it is scored on the
  dataset's own leak-free test split (from cached embeddings, same weights).
- Module 3, 4: the shipped model was refit on all rows, so testing it on any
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
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split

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
    from module_03_crop_recommendation.src.train import FEATURES, TARGET, make_pipeline

    d = PILOT / "module_03_crop_recommendation"
    data = pd.read_csv(d / "data/processed/crop_recommendation_v1.csv")
    model = CropRecommendationModel()
    name_to_id = {v: k for k, v in model.labels.items()}
    X, y = data[FEATURES], data[TARGET].astype(str).map(name_to_id).to_numpy()
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    pred = make_pipeline().fit(X_tr, y_tr).predict(X_te)
    ship = np.asarray(model.session.run(None, {model._input: X.to_numpy(np.float32)})[0]).reshape(-1)
    wrong = pd.Series([model.labels[t] for t, p in zip(y_te, pred) if t != p]).value_counts().to_dict()

    # real places: never trained on, nor any other row from their districts
    places = pd.read_csv(d / "data/reference/real_test_places.csv")
    out = [model.predict_one({f: r[f] for f in FEATURES}) for r in places.to_dict("records")]
    grown = sum(o["crop"] in g.split(";") for o, g in zip(out, places["grown_here"]))
    top3 = sum(c in [t["crop"] for t in o["top3"]] for o, c in zip(out, places["recorded_crop"]))
    return {
        "module": "3 Crop recommendation", "task": "classification",
        "real_places": {
            "places": len(places),
            "first_millet_grown_in_the_district_pct": pct(grown / len(places)),
            "always_answering_pearl_millet_would_give_pct": pct(places["grown_here"].str.contains("pearl_millet").mean()),
            "recorded_millet_in_top_3_pct": pct(top3 / len(places)),
        },
        "unseen_districts_main_millet_pct": pct(model.schema["metrics_holdout"]["unseen_districts_main_millet"]),
        "tested_on": f"holdout 20% ({len(y_te)} dataset rows), same recipe retrained on train split; real places below",
        "accuracy_pct": pct(accuracy_score(y_te, pred)),
        "macro_f1": round(f1_score(y_te, pred, average="macro"), 4),
        "shipped_onnx_on_seen_data_pct": pct(np.mean(ship == y)),
        "wrong_guesses_by_true_crop": wrong,
    }


# ---------------------------------------------------------------- Module 4
def eval_module_4() -> dict:
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel
    from module_04_fertilizer_recommendation.src.train import (
        CATEGORICAL, NUMERIC, TARGET, distinct_needs, load_clean, load_public, make_pipeline)

    df = distinct_needs(load_clean()[0])  # rows with the same N-P-K must not sit on both sides of a split
    names = sorted(df[TARGET].unique())
    X, y = df[NUMERIC + CATEGORICAL], df[TARGET].map({n: i for i, n in enumerate(names)}).to_numpy()
    oof = cross_val_predict(make_pipeline(), X, y, cv=StratifiedKFold(5, shuffle=True, random_state=SEED))

    model = FertilizerModel()

    def right(rows: pd.DataFrame) -> int:
        # the model does not use soil and crop type, and the public table has crops that this module does not cover
        return sum(model.predict_one({**r, "Soil Type": None, "Crop Type": None})["fertilizer"] == r[TARGET]
                   for r in rows.to_dict("records"))

    ship_ok, public = right(df), load_public()
    return {
        "module": "4 Fertilizer recommendation", "task": "classification",
        "public_table_never_trained_on": f"{right(public)}/{len(public)} right",
        "every_soil_test_need_pct": pct(model.schema["metrics"]["soil_test_needs_accuracy"]),
        "tested_on": f"5-fold cross-validation, every row predicted while held out ({len(y)} different N-P-K values)",
        "accuracy_pct": pct(accuracy_score(y, oof)),
        "macro_f1": round(f1_score(y, oof, average="macro"), 4),
        "shipped_onnx_on_seen_data_pct": pct(ship_ok / len(df)),
        "note": "labels of the 14,000-row dataset follow one rule (closest N-P-K proportion), so 100% here is not a field result",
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
    from module_06_pearl_millet_disease.src.infer import PearlMilletDiseaseModel

    d = PILOT / "module_06_pearl_millet_disease"
    model = PearlMilletDiseaseModel()
    # per-image test predictions written by src.train from the exported ONNX (test split never trained on)
    te = pd.read_csv(d / "results/test_predictions.csv")
    y, pred = te["label_id"].to_numpy(), te["pred_id"].to_numpy()
    per_class = {model.labels[c]: pct(np.mean(pred[y == c] == c)) for c in sorted(model.labels) if (y == c).any()}

    demo = sorted((d / "data/demo_images").glob("*"))
    demo_ok = 0
    for p in demo:
        true = p.name.split("__")[0].replace("_", " ").lower()
        demo_ok += model.predict_from_image(p)["disease"].lower() == true
    return {
        "module": "6 Millet disease", "task": f"classification (image, {len(model.labels)} classes)",
        "tested_on": f"test split ({len(te)} images), exported ONNX v{model.schema['version']}",
        "accuracy_pct": pct(accuracy_score(y, pred)),
        "macro_f1": round(f1_score(y, pred, average="macro"), 4),
        "per_class_accuracy_pct": per_class,
        "shipped_onnx_on_demo_images": f"{demo_ok}/{len(demo)} correct (test photos, picked where the model is right)",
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
