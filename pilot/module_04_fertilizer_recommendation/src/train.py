"""Train Module 4 fertilizer recommender, compare recipes, export ONNX, write metrics and plots.

Dataset: data/raw/millet_fertilizer_dataset_clean.csv (14,000 rows, 8 millet crops, 7 fertilizers). The label
depends only on N, P, K: it is the product whose N-P2O5-K2O grade is closest in proportion to the crop's need
(20-20 and 28-28 have the same proportion; 28-28 is for the larger need). The other five inputs do not change it.

v3.1: v3.0 learned where the products meet from the dataset's own points, so it missed about 3% of other needs, all near-ties.
GradeMatch now gives the model how close the need is to every product's grade in proportion, plus the amount, which is
all the label depends on. v3.0's recipe is kept below for comparison.
Rows that repeat the same N-P-K are dropped before training and scoring: only 3,583 of the 14,000 points differ,
so v2.0's cross-validation had the same point on both sides of the split.
data/raw/fertilizer_prediction.csv (the public table) is never trained on; it is an outside check.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
import pandas as pd
import sklearn
from skl2onnx import convert_sklearn, update_registered_converter
from skl2onnx.algebra.onnx_ops import (
    OnnxConcat, OnnxDiv, OnnxExp, OnnxMatMul, OnnxMax, OnnxMin, OnnxMul, OnnxReduceMax, OnnxReduceSumApi11, OnnxSqrt, OnnxSub,
)
from skl2onnx.common.data_types import FloatTensorType, StringTensorType
from skl2onnx.proto import onnx_proto
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

try:
    from .dose import crop_need
except ImportError:  # python src/train.py
    from dose import crop_need

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/millet_fertilizer_dataset_clean.csv"
PUBLIC = ROOT / "data/raw/fertilizer_prediction.csv"
ART, RES = ROOT / "artifacts", ROOT / "results"
MODULE = "module_04_fertilizer_recommendation"
MODEL_FILE = "model.onnx"
VERSION = "3.1.0"
SEED = 42

NUMERIC = ["Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous"]
CATEGORICAL = ["Soil_Type", "Crop_Type"]  # shown as "Soil Type" / "Crop Type" in schema
TARGET = "Fertilizer Name"
DISPLAY = {c: c.replace("_", " ") for c in NUMERIC + CATEGORICAL}
NPK = ["Nitrogen", "Potassium", "Phosphorous"]
NUTRIENTS = {"Nitrogen": "N", "Potassium": "K2O", "Phosphorous": "P2O5"}
LIMITS = {"Temperature": [-10, 60], "Humidity": [0, 100], "Moisture": [0, 100]}  # outside these a value is a mistake


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dose_table() -> dict:
    return json.loads((ART / "dose_table.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- data
def _read(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    df = df.rename(columns={"Temparature": "Temperature", "Soil Type": "Soil_Type", "Crop Type": "Crop_Type"})
    for c in CATEGORICAL + [TARGET]:
        df[c] = df[c].astype(str).str.strip()
    df[TARGET] = df[TARGET].replace({"10/26/2026": "10-26-26"})  # Excel turned the grade into a date
    return df


def load_clean() -> tuple[pd.DataFrame, dict]:
    df = _read(RAW)
    rows_in = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    return df, {"rows_in_file": rows_in, "rows_after_dedupe": len(df)}


def distinct_needs(df: pd.DataFrame) -> pd.DataFrame:
    """One row per N-P-K point: the other inputs do not change the label."""
    return df.drop_duplicates([*NPK, TARGET]).reset_index(drop=True)


def load_public() -> pd.DataFrame:
    return _read(PUBLIC).drop_duplicates().reset_index(drop=True)


# ---------------------------------------------------------------- model
class ShrinkToRange(TransformerMixin, BaseEstimator):
    """v3.0's step: scale N, K, P down together when any is above its training maximum."""

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.largest_, self.n_features_in_ = X.max(axis=0), X.shape[1]
        return self

    def transform(self, X):
        X = np.asarray(X, dtype=float)
        return X / np.maximum(1.0, (X / self.largest_).max(axis=1, keepdims=True))


def grade_mixes() -> list[list[float]]:
    """N-K-P direction of every product's grade; 20-20 and 28-28 are the same mix and appear once."""
    rows = [np.array([f["N"], f["K2O"], f["P2O5"]], float) for f in dose_table()["fertilizers"].values()]
    return sorted({tuple(np.round(v / np.linalg.norm(v), 9)) for v in rows})


class GradeMatch(TransformerMixin, BaseEstimator):
    """How close the need N-K-P is to each product's mix: 1 for the closest, falling to 0 for others; `width` is the
    difference in cosine at which two mixes count as nearly the same. The last column is the amount, only for needs with
    the mix 1-0-1, where the amount decides between 20-20 and 28-28.
    """

    def __init__(self, mixes, width=0.002):
        self.mixes, self.width = mixes, width

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.largest_, self.n_features_in_ = float(X.sum(axis=1).max()), X.shape[1]
        self.equal_ = int(np.argmax(np.asarray(self.mixes) @ np.array([1.0, 0.0, 1.0])))
        return self

    def transform(self, X):
        X = np.asarray(X, dtype=float)
        size = np.maximum(np.sqrt((X * X).sum(axis=1, keepdims=True)), 1e-6)
        match = (X / size) @ np.asarray(self.mixes).T
        match = np.exp((match - match.max(axis=1, keepdims=True)) / self.width)
        amount = np.minimum(X.sum(axis=1, keepdims=True) / self.largest_, 1.0)
        return np.hstack([match, match[:, [self.equal_]] * amount])


def _match_shape(operator) -> None:
    operator.outputs[0].type = FloatTensorType([None, len(operator.raw_operator.mixes) + 1])


def _match_convert(scope, operator, container) -> None:
    opv, x, m = container.target_opset, operator.inputs[0], operator.raw_operator
    f = lambda v: np.asarray(v, dtype=np.float32)  # noqa: E731
    total = lambda v: OnnxReduceSumApi11(v, axes=[1], keepdims=1, op_version=opv)  # noqa: E731
    size = OnnxMax(OnnxSqrt(total(OnnxMul(x, x, op_version=opv)), op_version=opv), f([1e-6]), op_version=opv)
    match = OnnxMatMul(OnnxDiv(x, size, op_version=opv), f(m.mixes).T, op_version=opv)
    best = OnnxReduceMax(match, axes=[1], keepdims=1, op_version=opv)
    match = OnnxExp(OnnxDiv(OnnxSub(match, best, op_version=opv), f([m.width]), op_version=opv), op_version=opv)
    amount = OnnxMin(OnnxDiv(total(x), f([m.largest_]), op_version=opv), f([1.0]), op_version=opv)
    pick = f(np.eye(len(m.mixes))[:, [m.equal_]])
    last = OnnxMul(OnnxMatMul(match, pick, op_version=opv), amount, op_version=opv)
    OnnxConcat(match, last, axis=1, op_version=opv, output_names=operator.outputs[:1]).add_to(scope, container)


update_registered_converter(GradeMatch, "VrpsGradeMatch", _match_shape, _match_convert)


def _recipe(estimator, *prepare) -> Pipeline:
    npk = Pipeline([("imputer", SimpleImputer(strategy="median")), *prepare])
    return Pipeline([("prep", ColumnTransformer([("npk", npk, NPK)], remainder="drop")), ("model", estimator)])


RECIPES = {
    "svc_C10_g0.2_v3.0": lambda: _recipe(CalibratedClassifierCV(SVC(C=10, gamma=0.2), ensemble=False, cv=5),
                                         ("shrink", ShrinkToRange()), ("scaler", StandardScaler())),
    "grade_match": lambda: _recipe(LogisticRegression(C=1000, max_iter=5000), ("match", GradeMatch(grade_mixes()))),
}
SHIPPED = "grade_match"


def make_pipeline() -> Pipeline:
    """The shipped recipe."""
    return RECIPES[SHIPPED]()


# ---------------------------------------------------------------- checks
def _frame(needs: list[dict]) -> pd.DataFrame:
    """Rows for the pipeline from needs {N, P2O5, K2O}; the unused inputs stay empty."""
    rows = [{npk: need[nutrient] for npk, nutrient in NUTRIENTS.items()} for need in needs]
    return pd.DataFrame(rows, columns=NUMERIC + CATEGORICAL)


def closest_products(need: dict, grades: dict) -> set[str]:
    """Products whose grade is closest in proportion to the need (the rule behind the dataset's labels)."""
    want = np.array([need["N"], need["P2O5"], need["K2O"]], float)
    match = {g: want @ np.array([f["N"], f["P2O5"], f["K2O"]]) / np.linalg.norm([f["N"], f["P2O5"], f["K2O"]])
             for g, f in grades.items()}
    return {g for g, m in match.items() if m >= max(match.values()) - 1e-9}


def soil_test_needs(table: dict) -> list[dict]:
    """Every need a soil test can give: 8 crops x low, medium or high N, P and K."""
    factor, share = table["soil_test"]["dose_factor"], table["soil_test"]["n_share_at_sowing"]
    return [{**(need := crop_need(crop, dict(zip("NPK", levels)))), "N": need["N"] * share}
            for crop in table["crop_need_kg_per_ha"] for levels in product(factor, repeat=3)]


def random_needs(n: int = 20000) -> list[dict]:
    """Needs of any size and mix, up to the largest the module accepts."""
    top = dose_table()["soil_test"]["largest_need_kg_per_ha"]
    values = np.random.default_rng(SEED + 1).uniform(0, 1, (n, 3))
    return [{"N": a * top["N"], "P2O5": b * top["P2O5"], "K2O": c * top["K2O"]} for a, b, c in values]


def check(name: str, points: pd.DataFrame, public: pd.DataFrame, table: dict) -> dict:
    oof = cross_val_predict(RECIPES[name](), points, points[TARGET], cv=StratifiedKFold(5, shuffle=True, random_state=SEED))
    fitted = RECIPES[name]().fit(points, points[TARGET])
    follows = lambda needs: [p in closest_products(n, table["fertilizers"]) for p, n in zip(fitted.predict(_frame(needs)), needs)]  # noqa: E731
    right = follows(soil_test_needs(table))
    return {"cv5_accuracy": round(float(accuracy_score(points[TARGET], oof)), 4),
            "cv5_macro_f1": round(float(f1_score(points[TARGET], oof, average="macro")), 4),
            "public_table_right": int((fitted.predict(public) == public[TARGET]).sum()), "public_table_rows": int(len(public)),
            "soil_test_needs_right": int(sum(right)), "soil_test_needs": len(right),
            "random_needs_right": round(float(np.mean(follows(random_needs()))), 4)}


def scores(y, p) -> dict:
    return {
        "accuracy": round(float(accuracy_score(y, p)), 4),
        "macro_precision": round(float(precision_score(y, p, average="macro", zero_division=0)), 4),
        "macro_recall": round(float(recall_score(y, p, average="macro", zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y, p, average="macro", zero_division=0)), 4),
    }


def save_confusion(y_true, y_pred, names, path: Path, title: str) -> None:
    m = confusion_matrix(y_true, y_pred, labels=names)
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(m, cmap="Blues")
    ax.set_xticks(range(len(names)), names, rotation=30, ha="right")
    ax.set_yticks(range(len(names)), names)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Actual")
    ax.set_title(title)
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            ax.text(j, i, int(m[i, j]), ha="center", va="center")
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def to_onnx_frame(X: pd.DataFrame) -> dict:
    return {c: X[c].to_numpy(dtype=np.float32 if c in NUMERIC else object).reshape(-1, 1) for c in NUMERIC + CATEGORICAL}


# ---------------------------------------------------------------- run
def main() -> None:
    ART.mkdir(exist_ok=True)
    RES.mkdir(exist_ok=True)
    df, notes = load_clean()
    points, public, table = distinct_needs(df), load_public(), dose_table()
    names = sorted(points[TARGET].unique())
    notes["distinct_npk_points"] = len(points)

    compared = {}
    for name in RECIPES:
        compared[name] = check(name, points, public, table)
        print(name, compared[name], flush=True)

    # Holdout: 20% of the distinct points
    tr, te = train_test_split(points, test_size=0.2, stratify=points[TARGET], random_state=SEED)
    hold_pred = make_pipeline().fit(tr, tr[TARGET]).predict(te)
    holdout = {"n_train": len(tr), "n_test": len(te), **scores(te[TARGET], hold_pred)}
    save_confusion(te[TARGET], hold_pred, names, RES / "confusion_matrix_holdout.png", f"Holdout ({len(te)} unseen N-P-K points)")
    oof = cross_val_predict(make_pipeline(), points, points[TARGET], cv=StratifiedKFold(5, shuffle=True, random_state=SEED))
    save_confusion(points[TARGET], oof, names, RES / "confusion_matrix_cv.png", "Out-of-fold (5-fold), distinct N-P-K points")
    report = classification_report(points[TARGET], oof, labels=names, zero_division=0, digits=3)

    # Shipped model: all distinct points, class ids as labels
    label_id = {n: i for i, n in enumerate(names)}
    final = make_pipeline().fit(points, points[TARGET].map(label_id).astype(int))
    initial = [(c, FloatTensorType([None, 1])) for c in NUMERIC] + [(c, StringTensorType([None, 1])) for c in CATEGORICAL]
    onx = convert_sklearn(final, initial_types=initial, target_opset={"": 15, "ai.onnx.ml": 3},
                          options={id(final.named_steps["model"]): {"zipmap": False}})
    onnx_path = ART / MODEL_FILE
    onnx_path.write_bytes(onx.SerializeToString())

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    assert [i.name for i in sess.get_inputs()] == NUMERIC + CATEGORICAL, "ONNX must keep all 8 inputs for the app"
    large = df.head(2000).assign(**{c: df[c].head(2000) * 3 for c in NPK})  # needs above the training range as well
    every = pd.concat([df, large], ignore_index=True)
    ort_label, ort_proba = sess.run(None, to_onnx_frame(every))
    agreement = float(np.mean(ort_label.reshape(-1) == final.predict(every)))
    max_diff = float(np.abs(ort_proba - final.predict_proba(every)).max())

    shipped = compared[SHIPPED]
    schema = {
        "module": MODULE,
        "version": VERSION,
        "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "Runs on-device. No network required for inference.",
            "model_file": MODEL_FILE,
        },
        "inputs": (
            [{"name": DISPLAY[c], "onnx_input": c, "dtype": "float32", "shape": [1, 1],
              "unit": f"{NUTRIENTS[c]} the crop needs, kg/ha" if c in NPK else None,
              **({"limits": LIMITS[c]} if c in LIMITS else {})} for c in NUMERIC]
            + [{"name": DISPLAY[c], "onnx_input": c, "dtype": "string", "shape": [1, 1],
                "allowed": sorted(df[c].unique().tolist())} for c in CATEGORICAL]
        ),
        "npk_units": {
            "model": "need",
            "to_model": {"need": 1.0, **table["soil_test"]["to_kg_per_ha"]},
            "note": ("The model takes the crop's need. Soil Health Card (kg/ha) and sensor (mg/kg) readings are turned "
                     "into a need by src/need.py first, with the rules in dose_table.json -> soil_test."),
        },
        "outputs": ["label (int64[1])", "probabilities (float32[1,7], index = label id)"],
        "preprocessing": {
            "bundled_in_onnx": True,
            "numeric": "median imputer + closeness of the need to every product's N-K-P mix, and the amount",
            "categorical": "not used by the model",
            "features_used": NPK,
            "note": "All 8 inputs are required by the ONNX graph; features not in features_used are ignored.",
        },
        "labels": [{"id": i, "name": n} for i, n in enumerate(names)],
        "train": {
            "seed": SEED,
            "algorithm": "logistic regression (C=1000) on the closeness of N, P, K to every product's grade",
            "variant": SHIPPED,
            "selection": "both recipes read the dataset equally well; this one also gives the closest product for needs far from the dataset's points",
            "dataset": RAW.name,
            "n_rows": int(len(df)),
            "n_distinct_npk": int(len(points)),
            "class_counts": {n: int((points[TARGET] == n).sum()) for n in names},
            "cleaning": ["exact duplicates dropped", "whitespace stripped", "one row per N-P-K point"],
            "numeric_ranges": {c: [float(df[c].min()), float(df[c].max())] for c in NUMERIC},
            "recipes": compared,
        },
        "metrics": {
            "cv5_accuracy_mean": shipped["cv5_accuracy"],
            "cv5_macro_f1_mean": shipped["cv5_macro_f1"],
            "holdout_accuracy": holdout["accuracy"],
            "holdout_macro_f1": holdout["macro_f1"],
            "public_table_accuracy": round(shipped["public_table_right"] / shipped["public_table_rows"], 4),
            "public_table_rows": shipped["public_table_rows"],
            "soil_test_needs_accuracy": round(shipped["soil_test_needs_right"] / shipped["soil_test_needs"], 4),
            "random_needs_accuracy": shipped["random_needs_right"],
            "onnx_sklearn_agreement": round(agreement, 6),
        },
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
    (ART / "labels.json").write_text(json.dumps({str(i): n for i, n in enumerate(names)}, indent=2), encoding="utf-8")
    (ART / "manifest.json").write_text(json.dumps({
        MODEL_FILE: sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dose_table.json": sha256(ART / "dose_table.json"),
        "dataset": f"data/raw/{RAW.name}",
        "dataset_rows_after_dedupe": int(len(df)),
        "distinct_npk_points": int(len(points)),
        "sklearn": sklearn.__version__,
        "version": VERSION,
    }, indent=2), encoding="utf-8")
    (RES / "metrics.json").write_text(json.dumps({
        "version": VERSION, "cleaning": notes, "recipes": compared, "shipped": SHIPPED, "holdout": holdout,
        "onnx_check": {"rows": int(len(every)), "label_agreement": round(agreement, 6), "max_abs_proba_diff": max_diff},
        "classification_report_oof": report,
    }, indent=2), encoding="utf-8")
    print(json.dumps({"holdout": holdout, "onnx_agreement": agreement, "max_proba_diff": max_diff,
                      "onnx_KB": onnx_path.stat().st_size // 1024}))


if __name__ == "__main__":
    main()
