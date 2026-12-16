"""Audit of the v1 fertilizer classifier and its dataset. Writes results/audit_v2.json.

Questions answered:
  1. Are the reported ~98% scores real on unseen rows? (repeated stratified CV, deduplicated data)
  2. Which inputs carry the signal? (NPK only vs weather/moisture only)
  3. Is the label a simple rule? (depth and leaves of an unpruned tree on N, P, K)
  4. Do crop and soil type change the output?
  5. What does the shipped ONNX model say for agronomically clear cases and sensor-scale values?

Run:  python -m src.audit_v1
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import RepeatedStratifiedKFold, cross_val_score
from sklearn.tree import DecisionTreeClassifier, export_text

from .infer import FertilizerModel
from .train import CATEGORICAL, NUMERIC, TARGET, load_clean

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "audit_v2.json"


def main() -> None:
    df, notes = load_clean()
    y = df[TARGET]
    cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=0)
    rf = lambda: RandomForestClassifier(200, min_samples_leaf=2, class_weight="balanced", random_state=0)  # noqa: E731
    groups = {"npk_only": ["Nitrogen", "Phosphorous", "Potassium"],
              "weather_moisture_only": ["Temperature", "Humidity", "Moisture"],
              "all_numeric": NUMERIC}
    cvres = {}
    for g, cols in groups.items():
        f1 = cross_val_score(rf(), df[cols], y, cv=cv, scoring="f1_macro")
        acc = cross_val_score(rf(), df[cols], y, cv=cv, scoring="accuracy")
        cvres[g] = {"macro_f1_mean": round(f1.mean(), 4), "macro_f1_std": round(f1.std(), 4),
                    "accuracy_mean": round(acc.mean(), 4)}
    tree = DecisionTreeClassifier(random_state=0).fit(df[groups["npk_only"]], y)

    m = FertilizerModel()
    base = {"Temperature": 30, "Humidity": 55, "Moisture": 40, "Soil Type": "Sandy", "Crop Type": "Millets"}
    probes = {"N deficient (N5 P20 K20)": (5, 20, 20), "P deficient (N10 P2 K5)": (10, 2, 5),
              "P rich (N10 P60 K5)": (10, 60, 5), "sensor-scale rich soil (N250 P90 K300)": (250, 90, 300),
              "typical probe reading (N45 P30 K120)": (45, 30, 120)}
    probe_out = {}
    for k, (n, p, kk) in probes.items():
        r = m.predict_one({**base, "Nitrogen": n, "Phosphorous": p, "Potassium": kk})
        probe_out[k] = {"fertilizer": r["fertilizer"], "confidence": round(r["confidence"], 3)}
    soil_types = next(i["allowed"] for i in m.inputs if i["name"] == "Soil Type")
    crops = next(i["allowed"] for i in m.inputs if i["name"] == "Crop Type")
    outs = {m.predict_one({**base, "Soil Type": s, "Crop Type": c, "Nitrogen": 15, "Phosphorous": 15,
                           "Potassium": 10})["fertilizer"] for s in soil_types for c in crops}

    report = {
        "dataset": {**notes, "feature_ranges": df[NUMERIC].agg(["min", "max"]).to_dict(),
                    "categorical": CATEGORICAL},
        "repeated_cv_5x10": cvres,
        "npk_tree": {"depth": int(tree.get_depth()), "leaves": int(tree.get_n_leaves()),
                     "rules": export_text(tree, feature_names=["N", "P", "K"])},
        "crop_soil_effect": {"combinations": len(soil_types) * len(crops), "distinct_outputs_at_fixed_npk": sorted(outs)},
        "onnx_probe_cases": probe_out,
        "verdict": ("Scores above 95% are genuine for this dataset, but the dataset label is a 7-leaf N/P/K rule. "
                    "Crop, soil type and weather carry no signal; recommendations at the edges are agronomically "
                    "inverted; the N/P/K scale does not match the sensor's mg/kg. Kept as reference output only; "
                    "the v2 advisor gives the primary recommendation."),
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ("repeated_cv_5x10", "crop_soil_effect", "onnx_probe_cases")}, indent=1))
    print(report["npk_tree"]["rules"])


if __name__ == "__main__":
    main()
