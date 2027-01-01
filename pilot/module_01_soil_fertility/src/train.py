"""Rebuild Module 1 pilot dataset, model, ONNX artifact, and metrics."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import onnxruntime as ort

from .parse_shc import FEATURES, parse_ahmedpur

ROOT = Path(__file__).resolve().parents[1]
RAW, PROC, ART, RES = ROOT / "data/raw", ROOT / "data/processed", ROOT / "artifacts", ROOT / "results"
LABELS = {0: "Less Fertile", 1: "Fertile", 2: "Highly Fertile"}
SEED = 42

# The model works in kg/ha, the Soil Health Card unit. Sensors report mg/kg.
# kg/ha = mg/kg x bulk density (g/cm3) x depth (cm) / 10; 2.24 = the usual 15 cm furrow
# slice (2.24 million kg of soil per ha). infer.py and the Android app read these factors
# from schema.json, so the conversion is defined only here.
NPK_UNITS = {"model": "kg/ha", "to_model": {"kg/ha": 1.0, "mg/kg": 2.24}}
MAX_P_KG_HA = 200  # two card rows above this (up to 1074) are typing errors


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_dataset() -> pd.DataFrame:
    shc = parse_ahmedpur(RAW / "india_shc_ahmedpur_maharashtra.csv")
    lab = pd.read_csv(RAW / "soil_fertility_labeled.csv").drop_duplicates(subset=FEATURES).copy()
    lab["source"] = "public_soil_fertility_labeled"
    lab["sample_id"] = [f"LAB_{i:05d}" for i in range(len(lab))]

    data = pd.concat(
        [
            lab[FEATURES + ["fertility", "source", "sample_id"]],
            shc[FEATURES + ["fertility", "source", "sample_id"]],
        ],
        ignore_index=True,
    )
    data = data[(data["ph"].isna()) | ((data["ph"] >= 3.5) & (data["ph"] <= 10.5))]
    # 0 means "not measured": the card rows with N = 0 do have organic carbon, so their N
    # cannot be zero, and their label was computed from that false "low". Drop them.
    data = data[(data[["N", "P", "K"]] > 0).all(axis=1) & (data["P"] <= MAX_P_KG_HA)]
    data = data.drop_duplicates(subset=FEATURES + ["fertility"])
    PROC.mkdir(parents=True, exist_ok=True)
    data.to_csv(PROC / "soil_fertility_india_v1.csv", index=False)
    return data


def main() -> None:
    for p in (ART, RES):
        p.mkdir(parents=True, exist_ok=True)
    data = build_dataset()
    X, y = data[FEATURES], data["fertility"].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=SEED
    )
    pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
        ("model", RandomForestClassifier(
            n_estimators=200, max_depth=12, min_samples_leaf=3,
            class_weight="balanced", random_state=SEED, n_jobs=1,
        )),
    ])
    pipe.fit(X_train, y_train)
    pred = pipe.predict(X_test)
    acc = accuracy_score(y_test, pred)
    p, r, f1, _ = precision_recall_fscore_support(y_test, pred, average="macro", zero_division=0)
    cv_f1 = cross_val_score(
        pipe, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=SEED),
        scoring="f1_macro", n_jobs=1,
    )
    report = classification_report(
        y_test, pred, target_names=[LABELS[i] for i in sorted(LABELS)], digits=3
    )

    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    ConfusionMatrixDisplay(
        confusion_matrix(y_test, pred), display_labels=["Less", "Fertile", "High"]
    ).plot(ax=ax, cmap="Blues", colorbar=False)
    ax.set_title("Pilot Module 1 soil fertility (test)")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close()

    onx = convert_sklearn(
        pipe,
        initial_types=[("input", FloatTensorType([None, len(FEATURES)]))],
        target_opset=12,
        options={id(pipe.named_steps["model"]): {"zipmap": False}},
    )
    onnx_path = ART / "soil_fertility_v1.onnx"
    onnx_path.write_bytes(onx.SerializeToString())

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    ort_pred = sess.run(None, {sess.get_inputs()[0].name: X_test.to_numpy(dtype=np.float32)})[0]
    ort_pred = np.asarray(ort_pred).reshape(-1).astype(int)
    agree = float(np.mean(ort_pred == pred))

    schema = {
        "module": "module_01_soil_fertility",
        "version": "3.0.0",
        "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "Runs on-device. No network bridge or tunnel required for inference.",
            "input_tensor": f"float32[1,{len(FEATURES)}]",
            "model_file": "soil_fertility_v1.onnx",
        },
        "features": [
            {"name": f, "index": i, "dtype": "float32",
             "unit": NPK_UNITS["model"] if f in ("N", "P", "K") else None,
             "source": "serial NPK sensor" if f in ("N", "P", "K") else "manual"}
            for i, f in enumerate(FEATURES)
        ],
        "feature_order": FEATURES,
        "npk_units": NPK_UNITS,
        "labels": [{"id": k, "name": v} for k, v in LABELS.items()],
        "preprocessing": {
            "missing": "median imputer fitted on train",
            "scale": "standard scaler fitted on train",
            "bundled_in_onnx": True,
        },
        "train": {
            "seed": SEED,
            "algorithm": "RandomForestClassifier",
            "n_estimators": 200,
            "max_depth": 12,
            "min_samples_leaf": 3,
            "class_weight": "balanced",
            "n_rows_total": int(len(data)),
            "n_train": int(len(X_train)),
            "n_test": int(len(X_test)),
            "sources": sorted(data["source"].unique().tolist()),
        },
        "metrics_holdout": {
            "accuracy": round(float(acc), 4),
            "macro_precision": round(float(p), 4),
            "macro_recall": round(float(r), 4),
            "macro_f1": round(float(f1), 4),
            "cv5_macro_f1_mean": round(float(cv_f1.mean()), 4),
            "cv5_macro_f1_std": round(float(cv_f1.std()), 4),
            "onnx_sklearn_agreement": round(agree, 6),
        },
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2))
    (ART / "labels.json").write_text(json.dumps(LABELS, indent=2))
    (ART / "manifest.json").write_text(json.dumps({
        "soil_fertility_v1.onnx": sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dataset": "data/processed/soil_fertility_india_v1.csv",
        "dataset_rows": int(len(data)),
    }, indent=2))
    (RES / "metrics.json").write_text(json.dumps({"holdout": schema["metrics_holdout"], "classification_report": report}, indent=2))
    (RES / "classification_report.txt").write_text(report)
    imp = pd.DataFrame(
        {"feature": FEATURES, "importance": pipe.named_steps["model"].feature_importances_}
    ).sort_values("importance", ascending=False)
    imp.to_csv(RES / "feature_importance.csv", index=False)
    fig, ax = plt.subplots(figsize=(5.5, 3))
    ax.barh(imp["feature"][::-1], imp["importance"][::-1])
    ax.set_title("Pilot Module 1 feature importance")
    fig.tight_layout()
    fig.savefig(RES / "feature_importance.png", dpi=140)
    plt.close()
    print(json.dumps(schema["metrics_holdout"], indent=2))


if __name__ == "__main__":
    main()
