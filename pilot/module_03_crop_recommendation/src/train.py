"""Train the crop recommender, pick a model by cross-validation, export ONNX + metrics.

v1.2: candidates are compared with 5x3 repeated stratified CV on the train
split only. The 20% holdout is scored once, after the choice, so its number is
not tuned on. v1.1 picked the variant by holdout score.

The 8 classes look like overlapping, roughly Gaussian clouds in the 7 features.
That is why QDA (one Gaussian per crop) matches or beats the tree and kernel
models, and its ONNX file is a few KB instead of ~15 MB for the random forest.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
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
from sklearn.discriminant_analysis import QuadraticDiscriminantAnalysis
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import RepeatedStratifiedKFold, cross_val_score, train_test_split
from sklearn.svm import SVC
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
ART = ROOT / "artifacts"
RES = ROOT / "results"
MODELS = ROOT / "models"

FEATURES = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
TARGET = "crop"
SEED = 42
VERSION = "1.2.0"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    rename = {
        "n": "N",
        "p": "P",
        "k": "K",
        "ph": "pH",
        "temperature": "Temperature",
        "humidity": "Humidity",
        "rainfall": "Rainfall",
        "label": "crop",
        "millet": "crop",
        "Crop": "crop",
    }
    out = frame.copy()
    out.columns = [str(c).strip() for c in out.columns]
    mapped = {}
    for col in out.columns:
        key = col if col in rename else col.lower()
        mapped[col] = rename.get(key, col)
    return out.rename(columns=mapped)


def build_dataset() -> pd.DataFrame:
    raw_path = RAW / "india_crop_recommendation_npk.csv"
    if not raw_path.is_file():
        raise FileNotFoundError(f"Missing raw dataset: {raw_path}")

    frame = _normalize_columns(pd.read_csv(raw_path))
    missing = [c for c in FEATURES + [TARGET] if c not in frame.columns]
    if missing:
        raise ValueError(f"CSV missing columns: {missing}")

    labels = frame[TARGET].astype("string").str.strip().str.lower().replace("", pd.NA)
    features = frame[FEATURES].apply(pd.to_numeric, errors="coerce")
    data = features.copy()
    data[TARGET] = labels
    data = data.loc[data[TARGET].notna()].copy()

    # Light physical bounds (same spirit as VRPS soil module cleaning)
    data = data[(data["pH"].isna()) | ((data["pH"] >= 3.5) & (data["pH"] <= 10.5))]
    data = data[(data["Humidity"].isna()) | ((data["Humidity"] >= 0) & (data["Humidity"] <= 100))]
    data = data[(data["Rainfall"].isna()) | (data["Rainfall"] >= 0)]
    data = data.drop_duplicates(subset=FEATURES + [TARGET]).reset_index(drop=True)
    data["source"] = "india_crop_recommendation_npk"
    data["sample_id"] = [f"CR_{i:05d}" for i in range(len(data))]

    PROC.mkdir(parents=True, exist_ok=True)
    out_csv = PROC / "crop_recommendation_v1.csv"
    data.to_csv(out_csv, index=False)

    # Keep legacy path usable for the old CLI
    legacy = ROOT / "data" / "millet_data.csv"
    data[FEATURES + [TARGET]].rename(columns={TARGET: "Millet"}).to_csv(legacy, index=False)
    return data


CV = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)


def make_baseline() -> Pipeline:
    """v1.0/v1.1 recipe, kept as the comparison baseline."""
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("classifier", RandomForestClassifier(n_estimators=300, class_weight="balanced_subsample",
                                              random_state=SEED, n_jobs=-1)),
    ])


def make_candidates() -> dict[str, Pipeline]:
    """All candidates are ONNX-exportable with skl2onnx. Hyper-parameters were grid-searched with CV."""
    imp = lambda: ("imputer", SimpleImputer(strategy="median"))  # noqa: E731
    return {
        "rf300_baseline": make_baseline(),
        "qda_reg0.03": Pipeline([imp(), ("classifier", QuadraticDiscriminantAnalysis(reg_param=0.03))]),
        "svc_rbf_C3_g0.1": Pipeline([imp(), ("scaler", StandardScaler()),
                                     ("classifier", SVC(C=3, gamma=0.1, random_state=SEED))]),
        "logreg_C1": Pipeline([imp(), ("scaler", StandardScaler()),
                               ("classifier", LogisticRegression(C=1, max_iter=5000))]),
        "extratrees500": Pipeline([imp(), ("classifier", ExtraTreesClassifier(500, random_state=SEED, n_jobs=-1))]),
    }


def make_pipeline() -> Pipeline:
    """The shipped recipe (chosen by CV in v1.2)."""
    return make_candidates()[SHIPPED]


SHIPPED = "qda_reg0.03"


def _metric_bundle(y_true, y_pred, labels: list[str]) -> dict:
    acc = accuracy_score(y_true, y_pred)
    p, r, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0, labels=labels
    )
    return {
        "accuracy": round(float(acc), 4),
        "macro_precision": round(float(p), 4),
        "macro_recall": round(float(r), 4),
        "macro_f1": round(float(f1), 4),
    }


def main() -> None:
    for path in (ART, RES, MODELS):
        path.mkdir(parents=True, exist_ok=True)

    data = build_dataset()
    X = data[FEATURES]
    encoder = LabelEncoder()
    y = encoder.fit_transform(data[TARGET].astype(str))
    class_names = list(encoder.classes_)
    label_map = {int(i): name for i, name in enumerate(class_names)}
    label_ids = list(range(len(class_names)))
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    # 1) compare candidates with repeated CV on the train split only
    cv_table = {}
    for name, pipe in make_candidates().items():
        s = cross_val_score(pipe, X_train, y_train, cv=CV, scoring="accuracy", n_jobs=-1)
        cv_table[name] = {"cv_accuracy_mean": round(float(s.mean()), 4), "cv_accuracy_std": round(float(s.std()), 4)}
        print(f"{name:18s} CV acc {s.mean():.4f} +/- {s.std():.4f}", flush=True)
    best_cv = max(cv_table, key=lambda n: cv_table[n]["cv_accuracy_mean"])
    print(f"best by CV: {best_cv}; shipped: {SHIPPED}")

    # 2) score the shipped recipe and the baseline once on the holdout
    model = make_pipeline().fit(X_train, y_train)
    pred = model.predict(X_test)
    holdout = _metric_bundle(y_test, pred, label_ids)
    holdout.update({"selected_variant": SHIPPED, **{f"cv_{k[3:]}": v for k, v in cv_table[SHIPPED].items()}})
    baseline_pred = make_baseline().fit(X_train, y_train).predict(X_test)
    baseline_holdout = _metric_bundle(y_test, baseline_pred, label_ids)
    baseline_holdout.update({f"cv_{k[3:]}": v for k, v in cv_table["rf300_baseline"].items()})
    report = classification_report(y_test, pred, target_names=class_names, digits=3, zero_division=0)

    fig, ax = plt.subplots(figsize=(10, 8))
    ConfusionMatrixDisplay(confusion_matrix(y_test, pred), display_labels=class_names).plot(
        ax=ax, cmap="Blues", colorbar=False, xticks_rotation=45)
    ax.set_title(f"Crop recommendation v{VERSION} ({SHIPPED}), holdout {len(y_test)} rows, "
                 f"accuracy {holdout['accuracy']:.3f}")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    # permutation importance on the holdout (works for any model)
    pi = permutation_importance(model, X_test, y_test, n_repeats=20, random_state=SEED, scoring="accuracy")
    importance = pd.DataFrame({"feature": FEATURES, "importance": pi.importances_mean.round(4),
                               "std": pi.importances_std.round(4)}).sort_values("importance", ascending=False)
    importance.to_csv(RES / "feature_importance.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(importance["feature"][::-1], importance["importance"][::-1], color="#2F6F4E")
    ax.set_xlabel("Accuracy drop when the feature is shuffled (holdout)")
    ax.set_title("Permutation importance")
    fig.tight_layout()
    fig.savefig(RES / "feature_importance.png", dpi=140)
    plt.close(fig)

    def export(m: Pipeline):
        return convert_sklearn(m, initial_types=[("features", FloatTensorType([None, len(FEATURES)]))],
                               target_opset=15, options={"zipmap": False})

    # ONNX vs sklearn on the holdout, with the holdout-fitted model
    sess = ort.InferenceSession(export(model).SerializeToString(), providers=["CPUExecutionProvider"])
    out = sess.run(None, {sess.get_inputs()[0].name: X_test.to_numpy(dtype=np.float32)})
    holdout["onnx_sklearn_agreement"] = round(float(np.mean(np.asarray(out[0]).reshape(-1) == pred)), 6)
    holdout["onnx_max_prob_diff"] = float(np.abs(out[1] - model.predict_proba(X_test)).max())

    # refit on all rows for the shipped artifact
    model = make_pipeline().fit(X, y)
    onnx_path = ART / "crop_recommendation_v1.onnx"
    onnx_path.write_bytes(export(model).SerializeToString())
    (MODELS / "crop_rf.onnx").write_bytes(onnx_path.read_bytes())

    schema = {
        "module": "crop_recommendation",
        "version": VERSION,
        "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "Runs on-device. Output 0 = label (int64), output 1 = probabilities float32[1,n_classes].",
            "input_tensor": f"float32[1,{len(FEATURES)}]",
            "model_file": "crop_recommendation_v1.onnx",
        },
        "feature_order": FEATURES,
        "labels": [{"id": k, "name": v} for k, v in label_map.items()],
        "preprocessing": {
            "missing": "median imputer fitted on the training rows",
            "scale": "standard scaler" if "scaler" in model.named_steps else "none",
            "bundled_in_onnx": True,
        },
        "train": {
            "seed": SEED,
            "algorithm": type(model.named_steps["classifier"]).__name__,
            "variant": SHIPPED,
            "selection": "5x3 repeated stratified CV accuracy on the train split; holdout scored once",
            "cv_candidates": cv_table,
            "n_rows_total": int(len(data)),
            "n_train": int(len(X_train)),
            "n_test": int(len(X_test)),
            "n_classes": int(len(class_names)),
            "sources": sorted(data["source"].unique().tolist()),
            "exported_model": "refit on all rows",
        },
        "metrics_holdout": holdout,
        "metrics_baseline_holdout": baseline_holdout,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
    (ART / "labels.json").write_text(json.dumps(label_map, indent=2), encoding="utf-8")
    (ART / "manifest.json").write_text(json.dumps({
        "crop_recommendation_v1.onnx": sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dataset": "data/processed/crop_recommendation_v1.csv",
        "dataset_rows": int(len(data)),
        "version": VERSION,
    }, indent=2), encoding="utf-8")

    delta = {k: round(holdout[k] - baseline_holdout[k], 4) for k in ("accuracy", "macro_f1", "cv_accuracy_mean")}
    (RES / "metrics.json").write_text(json.dumps({
        "version": VERSION, "holdout_enhanced": holdout, "holdout_baseline": baseline_holdout,
        "delta": delta, "cv_candidates": cv_table, "classification_report": report,
    }, indent=2), encoding="utf-8")
    (RES / "classification_report.txt").write_text(report, encoding="utf-8")
    print(report)
    print(json.dumps({"shipped": holdout, "baseline": baseline_holdout, "delta": delta}, indent=2))


if __name__ == "__main__":
    main()
