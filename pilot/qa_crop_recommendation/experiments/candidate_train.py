"""Train the millet recommender, check it on real places, export ONNX + metrics.

v3.2: two averages instead of one blend, chosen on training rows only (see docs/MODULE_NOTES.md):
- Field models: extra trees, logistic regression and a support vector machine, trained on the dataset and real places.
- Dataset models: four models trained on the dataset rows alone. Everywhere they would reach 95% on dataset rows but name
  a millet grown in the district at only 56 of 100 real places (v3.1: 91). So they count only where pH and weather look
  like the dataset and not like a real place, and only when N, P, K are a dose.
v3.1: three changes, chosen on training rows only (see docs/MODULE_NOTES.md):
- The trees are blended with a smooth model (30%), so the answer changes less from one place to the next.
- Pearl millet loses weight above 800 mm of season rain (ICAR: 100-750 mm, no waterlogging).
- Districts that share a weather cell with a test place are no longer trained on.
v3.0: real places join the training data. v2.2 learned only the dataset, whose source is unknown. On districts
it had not seen it named the main millet 45% of the time, against about 80% now. Two causes, two changes:
- Weather. The dataset's weather per millet does not match real fields (pearl millet: humidity 33-59% in the
  dataset, about 71% on average in June-September at real places). Now the model also learns from
  data/processed/real_places_v1.csv: official crop statistics and GBIF records with NASA POWER season weather
  and SoilGrids pH. scripts/build_real_places.py builds it; no row is generated.
- N, P, K. In the dataset they are fertilizer doses, but the dashboard sent soil readings from the sensor, and
  the model then answered pearl millet for 82-98% of places. Now N, P, K only vote, only when they can be a dose,
  and a millet is never marked down for a dose that ICAR recommends for it
  (data/reference/millet_recommended_dose.csv).
- Published values. When all seven inputs lie inside the published range of one or more millets, the others count
  less, so values looked up in ICAR, TNAU or FAO guidance lead to a millet they fit.
Cost: accuracy on dataset rows drops from about 95% to about 92%, because the dataset and real places disagree.
The 100 places in data/reference/real_test_places.csv and their districts are never trained on.

v2.2: dataset rows only; the 100 generated rows per millet of v2.1 were removed (project rule: no generated data).
v2.0-v2.2 trained on data/processed/crop_recommendation_v2_clean.csv, where overlapping rows were removed.
v3 uses all 2,100 millet rows again: that scores better on unseen dataset rows.
v1.3: millet-only. Rows whose label does not end in "_millet" (sorghum in the raw file) are dropped.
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
import onnx
import onnxruntime as ort
import pandas as pd
from onnx import TensorProto, compose, helper, numpy_helper
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.discriminant_analysis import QuadraticDiscriminantAnalysis
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
    top_k_accuracy_score,
)
from sklearn.model_selection import GroupKFold, StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.svm import SVC

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ART = ROOT / "artifacts"
RES = ROOT / "results"
MODELS = ROOT / "models"

FEATURES = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
NPK, PLACE = FEATURES[:3], FEATURES[3:]
TARGET = "crop"
SEED = 42
VERSION = "3.2.0"
MILLET_SUFFIX = "_millet"
DATASET_CSV = DATA / "processed" / "crop_recommendation_v1.csv"
PLACES_CSV = DATA / "processed" / "real_places_v1.csv"
TEST_PLACES = DATA / "reference" / "real_test_places.csv"
DOSES_CSV = DATA / "reference" / "millet_recommended_dose.csv"
GOOGLE_CASES = DATA / "google_test_cases.csv"

# Published requirements per millet: (low, high). N, P, K are the recommended fertilizer dose in kg/ha,
# Temperature degC, Rainfall mm over the season. Humidity has no published figure; it is set from each
# source's climate description (arid 35-55, semi-arid 45-60, moderately humid 60-85).
# Sources: Vikaspedia and ICAR AICRP (pearl), IIMR/TNAU (finger, little, proso),
# ICAR Indian Farming (foxtail, kodo, small millets), FAO EcoCrop (little),
# Krishi Jagran and IIMR GAP (barnyard), FAO and MDPI 9(3):389 (proso).
PUBLISHED_RANGES = {
    "pearl_millet":    dict(N=(40, 80), P=(20, 40), K=(15, 40), pH=(6.5, 8.0), Temperature=(28, 35), Humidity=(35, 55), Rainfall=(300, 800)),
    "finger_millet":   dict(N=(40, 60), P=(20, 50), K=(20, 50), pH=(4.5, 7.5), Temperature=(24, 30), Humidity=(60, 80), Rainfall=(500, 1000)),
    "foxtail_millet":  dict(N=(30, 40), P=(15, 20), K=(10, 20), pH=(5.5, 8.3), Temperature=(22, 30), Humidity=(45, 60), Rainfall=(300, 700)),
    "kodo_millet":     dict(N=(20, 40), P=(20, 30), K=(10, 20), pH=(6.0, 7.5), Temperature=(25, 28), Humidity=(60, 75), Rainfall=(500, 1200)),
    "little_millet":   dict(N=(20, 44), P=(20, 22), K=(10, 20), pH=(5.0, 6.5), Temperature=(22, 28), Humidity=(65, 80), Rainfall=(350, 1200)),
    "barnyard_millet": dict(N=(20, 40), P=(20, 30), K=(10, 20), pH=(4.6, 7.5), Temperature=(15, 33), Humidity=(70, 85), Rainfall=(600, 1000)),
    "proso_millet":    dict(N=(20, 60), P=(10, 30), K=(10, 20), pH=(5.5, 7.0), Temperature=(22, 30), Humidity=(40, 55), Rainfall=(200, 500)),
}
CLASS_NAMES = sorted(PUBLISHED_RANGES)
# Outside these a value is a typing mistake and is refused. Rainfall: June-September in Cherrapunji can pass 9,000 mm.
LIMITS = {"pH": (3.0, 11.0), "Temperature": (-10.0, 50.0), "Humidity": (0.0, 100.0), "Rainfall": (0.0, 12000.0)}
RANGE_EPS = 1e-3  # so that a value on the edge of a range counts as inside in float32 as well

# Share of the training weight per source, and how far millets are evened out inside it (1 = every millet counts
# the same, 0 = by number of rows). Chosen on training rows only: unseen districts, unseen dataset rows, published cases.
SOURCE_WEIGHT = {"dataset": 0.5, "government": 0.4, "gbif": 0.1}
BALANCE = {"dataset": 1.0, "government": 0.5, "gbif": 0.5}


# ---------------------------------------------------------------- data
def build_dataset() -> pd.DataFrame:
    """The 2,100 millet rows of the crop dataset (all seven inputs). Real places are added by MilletModel."""
    data = pd.read_csv(DATASET_CSV)
    data = data[data[TARGET].astype(str).str.endswith(MILLET_SUFFIX)]
    data = data.drop_duplicates(subset=[*FEATURES, TARGET]).reset_index(drop=True)
    # Keep the legacy path usable for the old CLI
    data[[*FEATURES, TARGET]].rename(columns={TARGET: "Millet"}).to_csv(DATA / "millet_data.csv", index=False)
    return data


def load_places() -> pd.DataFrame:
    if not PLACES_CSV.is_file():
        raise FileNotFoundError(f"Missing {PLACES_CSV}; run: python scripts/build_real_places.py")
    return pd.read_csv(PLACES_CSV)


# ---------------------------------------------------------------- model
class MilletModel(ClassifierMixin, BaseEstimator):
    """Average of three field models on pH and season weather, times a vote from N, P, K; where the values look like
    dataset rows, the average of four dataset models instead.

    fit() takes dataset rows (all 7 features) and adds the real places itself.
    The vote is one Gaussian per millet on the dataset's N, P, K. It counts only when N, P and K can all be a
    fertilizer dose (up to the largest one ICAR recommends for a millet). Soil and sensor readings are above that
    and change nothing. VOTE_FLOOR: N, P, K alone never rule a millet out. OFFICIAL_VOTE: the least a millet gets
    when N and P are a dose that ICAR recommends for it.
    MISFIT: if all seven inputs lie inside the published range of some millet, the millets they do not fit are
    multiplied by this. Real field weather rarely fits a published range, so it changes little there.
    SHARPNESS: the dataset models get the share s**SHARPNESS, where s is the chance (from a model on pH and weather)
    that the values come from the dataset and not from a real place. A higher figure keeps them out of real fields.
    PEARL_WET: pearl millet is multiplied by exp(-(rain - start) / scale) above `start` mm, at most `most` scales.
    """

    VOTE_FLOOR, OFFICIAL_VOTE, SAME_DOSE_KG, MISFIT = 0.02, 0.5, 1.0, 0.3
    SHARPNESS, PEARL_WET = 6, dict(start=800.0, scale=500.0, most=3.0)

    def __init__(self, n_estimators: int = 100, min_samples_leaf: int = 2, max_features: int = 3,
                 places: pd.DataFrame | None = None, random_state: int = SEED):
        self.n_estimators, self.min_samples_leaf, self.max_features = n_estimators, min_samples_leaf, max_features
        self.places, self.random_state = places, random_state

    @staticmethod
    def _weight(crops: np.ndarray, base: np.ndarray, source: str) -> np.ndarray:
        w = base / pd.Series(crops).map(pd.Series(crops).value_counts()).to_numpy(float) ** BALANCE[source]
        return SOURCE_WEIGHT[source] * w / w.sum()

    def fit(self, X, y):
        X, y = pd.DataFrame(X, columns=FEATURES).astype(float), np.asarray(y)
        self.classes_ = np.unique(y)
        as_ids = np.issubdtype(y.dtype, np.integer)  # callers may pass class ids instead of names
        encode = lambda names: np.searchsorted(CLASS_NAMES, names.astype(str)) if as_ids else names  # noqa: E731

        places = load_places() if self.places is None else self.places
        rows, labels, weights = [X[PLACE].to_numpy()], [y], [self._weight(y, np.ones(len(y)), "dataset")]
        for source in ("government", "gbif"):
            part = places[places["source"] == source]
            crops = encode(part[TARGET].to_numpy(dtype=object))
            rows.append(part[PLACE].to_numpy(float))
            labels.append(crops)
            weights.append(self._weight(crops, part["weight"].to_numpy(float), source))
        # pH and weather of 99% of the dataset rows and of 99% of the real places, whichever is wider: for the warnings
        tails = np.array([np.percentile(part, [0.5, 99.5], axis=0) for part in (rows[0], np.vstack(rows[1:]))])
        self.seen_ = np.c_[tails[:, 0].min(axis=0), tails[:, 1].max(axis=0)]
        rows, labels, weight = np.vstack(rows), np.concatenate(labels), np.concatenate(weights)
        weight = weight * len(weight)
        fill = lambda: ("imputer", SimpleImputer(strategy="median"))  # noqa: E731
        trees = lambda **more: ExtraTreesClassifier(self.n_estimators, random_state=self.random_state, n_jobs=-1, **more)  # noqa: E731
        curves = lambda c: [fill(), ("scale", StandardScaler()), ("curves", PolynomialFeatures(2, include_bias=False)),  # noqa: E731
                            ("rescale", StandardScaler()), ("model", LogisticRegression(C=c, max_iter=3000))]
        kernel = lambda gamma: [fill(), ("scale", StandardScaler()),  # noqa: E731
                                ("model", SVC(C=3, gamma=gamma, probability=True, random_state=self.random_state))]
        self.field_models_ = {
            "trees": Pipeline([fill(), ("model", trees(min_samples_leaf=self.min_samples_leaf, max_features=self.max_features))]),
            "smooth": Pipeline(curves(1.0)),
            "kernel": Pipeline(kernel(0.3)),
        }
        for m in self.field_models_.values():
            m.fit(rows, labels, model__sample_weight=weight)
        self.dataset_models_ = {
            "gauss": Pipeline([fill(), ("model", QuadraticDiscriminantAnalysis(reg_param=0.03))]),
            "kernel7": Pipeline(kernel(0.1)),
            "smooth7": Pipeline(curves(0.3)),
            "trees7": Pipeline([fill(), ("model", trees(min_samples_leaf=self.min_samples_leaf))]),
        }
        for m in self.dataset_models_.values():
            m.fit(X.to_numpy(), y)
        # does a row look like the dataset (1) or like a real place (0)? Both groups count the same.
        self.origin_model_ = Pipeline([fill(), ("model", trees(min_samples_leaf=5, class_weight="balanced"))])
        self.origin_model_.fit(rows, (np.arange(len(rows)) < len(X)).astype(np.int64))

        dose = X[NPK].to_numpy()
        self.low_, self.high_ = dose.min(axis=0), dose.max(axis=0)
        self.vote_model_ = QuadraticDiscriminantAnalysis(reg_param=0.05).fit(dose, y)
        official = pd.read_csv(DOSES_CSV)
        self.largest_dose_ = official[["N", "P2O5", "K2O"]].max().to_numpy(float)
        self.official_ = official[["N", "P2O5"]].to_numpy(float)
        owner = encode(official[TARGET].to_numpy(dtype=object))
        self.official_owner_ = (owner[:, None] == self.classes_[None, :]).astype(np.float32)  # doses x classes
        names = [CLASS_NAMES[c] if as_ids else c for c in self.classes_]
        self.is_pearl_ = np.array([c == "pearl_millet" for c in names], float)
        self.published_ = np.array([[PUBLISHED_RANGES[c][f] for f in FEATURES] for c in names], float)  # classes x inputs x 2
        return self

    def npk_used(self, X) -> np.ndarray:
        npk = pd.DataFrame(X, columns=FEATURES)[NPK].to_numpy(float)
        return ((npk >= 0) & (npk <= self.largest_dose_)).all(axis=1)  # a missing value compares as False

    def predict_proba(self, X) -> np.ndarray:
        X = pd.DataFrame(X, columns=FEATURES).astype(float)
        place, used = X[PLACE].to_numpy(), self.npk_used(X)
        p = sum(m.predict_proba(place) for m in self.field_models_.values()) / len(self.field_models_)
        if used.any():
            npk = X.loc[used, NPK].to_numpy()
            vote = np.clip(self.vote_model_.predict_proba(np.clip(npk, self.low_, self.high_)), self.VOTE_FLOOR, 1.0)
            same = (np.abs(npk[:, None, :2] - self.official_[None]) <= self.SAME_DOSE_KG).all(axis=2)
            vote = np.maximum(vote, self.OFFICIAL_VOTE * (same.astype(float) @ self.official_owner_ > 0))
            p[used] *= np.sqrt(vote)
        rain, wet = np.nan_to_num(X["Rainfall"].to_numpy(), nan=0.0), self.PEARL_WET
        over = np.clip((rain - wet["start"]) / wet["scale"], 0.0, wet["most"])
        x = X.to_numpy()[:, None, :]
        fits = ((x >= self.published_[..., 0] - RANGE_EPS) & (x <= self.published_[..., 1] + RANGE_EPS)).all(axis=2)
        rules = np.exp(-over[:, None] * self.is_pearl_) * np.where(fits.any(axis=1, keepdims=True) & ~fits, self.MISFIT, 1.0)
        p = p * rules
        p /= p.sum(axis=1, keepdims=True)
        if used.any():
            q = sum(m.predict_proba(X.to_numpy()[used]) for m in self.dataset_models_.values()) * rules[used]
            share = self.origin_model_.predict_proba(place[used])[:, [1]] ** self.SHARPNESS
            p[used] = share * q / q.sum(axis=1, keepdims=True) + (1 - share) * p[used]
        return p

    def predict(self, X) -> np.ndarray:
        return self.classes_[self.predict_proba(X).argmax(axis=1)]


BASELINE, SHIPPED = "qda_dataset_only_v2", "two_averages_v3.2"


def make_baseline() -> Pipeline:
    """The v2 recipe (dataset only, one Gaussian per millet), kept as the comparison baseline."""
    return Pipeline([("imputer", SimpleImputer(strategy="median")),
                     ("classifier", QuadraticDiscriminantAnalysis(reg_param=0.03))])


def make_pipeline() -> MilletModel:
    """The shipped recipe."""
    return MilletModel()


RECIPES = {BASELINE: make_baseline, SHIPPED: make_pipeline}


def export_onnx(model: MilletModel) -> onnx.ModelProto:
    """predict_proba in ONNX ops. Same interface as before: float32[1,7] in; label (int64) and probabilities out."""
    def part(estimator, name: str, width: int) -> onnx.ModelProto:
        m = convert_sklearn(estimator, initial_types=[("x", FloatTensorType([None, width]))], target_opset=15,
                            options={"zipmap": False})
        return compose.add_prefix(m, f"{name}_")

    field = {n: part(m, n, len(PLACE)) for n, m in model.field_models_.items()}
    dataset = {n: part(m, n, len(FEATURES)) for n, m in model.dataset_models_.items()}
    vote, origin = part(model.vote_model_, "vote", len(NPK)), part(model.origin_model_, "origin", len(PLACE))
    parts = [*field.values(), *dataset.values(), vote, origin]
    f32 = lambda name, v: numpy_helper.from_array(np.asarray(v, dtype=np.float32), name)  # noqa: E731
    i64 = lambda name, v: numpy_helper.from_array(np.asarray(v, dtype=np.int64), name)  # noqa: E731
    node = helper.make_node
    constants = [
        i64("npk_columns", [0, 1, 2]), i64("np_columns", [0, 1]), i64("place_columns", [3, 4, 5, 6]), i64("axis_1", [1]),
        i64("rain_column", [6]), f32("field_count", len(field)), f32("sharpness", model.SHARPNESS), i64("from_dataset", [1]),
        f32("wet_start", model.PEARL_WET["start"]), f32("wet_scale", model.PEARL_WET["scale"]),
        f32("wet_most", model.PEARL_WET["most"]), f32("minus_pearl", -model.is_pearl_[None]),
        f32("zero", 0.0), f32("one", 1.0), f32("largest_dose", model.largest_dose_), f32("low", model.low_),
        f32("high", model.high_), f32("vote_floor", model.VOTE_FLOOR), f32("official_vote", model.OFFICIAL_VOTE),
        f32("official", model.official_[None]), f32("official_owner", model.official_owner_),
        f32("same_dose_kg", model.SAME_DOSE_KG), f32("misfit", model.MISFIT),
        f32("range_low", model.published_[None, ..., 0] - RANGE_EPS), f32("range_high", model.published_[None, ..., 1] + RANGE_EPS),
    ]
    before = [
        node("Gather", ["features", "place_columns"], ["place"], axis=1),
        *(node("Identity", ["place"], [f"{name}_x"]) for name in (*field, "origin")),
        *(node("Identity", ["features"], [f"{name}_x"]) for name in dataset),
        node("Gather", ["features", "npk_columns"], ["npk"], axis=1),
        # is it a dose? N, P and K all between 0 and the largest dose (a missing value is not)
        node("GreaterOrEqual", ["npk", "zero"], ["not_negative"]),
        node("LessOrEqual", ["npk", "largest_dose"], ["not_soil"]),
        node("And", ["not_negative", "not_soil"], ["fits"]),
        node("Cast", ["fits"], ["fits_f"], to=TensorProto.FLOAT),
        node("ReduceMin", ["fits_f"], ["is_dose_f"], axes=[1], keepdims=1),
        node("Cast", ["is_dose_f"], ["is_dose"], to=TensorProto.BOOL),
        node("Where", ["is_dose", "npk", "low"], ["dose"]),
        node("Max", ["dose", "low"], ["dose_from_low"]),
        node("Min", ["dose_from_low", "high"], ["vote_x"]),
    ]
    after = [
        # average of the field models; pearl millet loses weight in a very wet season
        node("Sum", [f"{name}_probabilities" for name in field], ["field_sum"]),
        node("Div", ["field_sum", "field_count"], ["blend"]),
        node("Gather", ["features", "rain_column"], ["rain"], axis=1),
        node("IsNaN", ["rain"], ["no_rain"]),
        node("Where", ["no_rain", "zero", "rain"], ["rain_mm"]),
        node("Sub", ["rain_mm", "wet_start"], ["rain_over"]),
        node("Div", ["rain_over", "wet_scale"], ["rain_scaled"]),
        node("Clip", ["rain_scaled", "zero", "wet_most"], ["wetness"]),
        node("Mul", ["wetness", "minus_pearl"], ["wet_log"]),
        node("Exp", ["wet_log"], ["wet_factor"]),
        node("Clip", ["vote_probabilities", "vote_floor", "one"], ["vote_clipped"]),
        # official doses equal to this N and P: their millets get at least official_vote
        node("Gather", ["dose", "np_columns"], ["dose_np"], axis=1),
        node("Unsqueeze", ["dose_np", "axis_1"], ["dose_np_3d"]),
        node("Sub", ["dose_np_3d", "official"], ["gap"]),
        node("Abs", ["gap"], ["gap_abs"]),
        node("ReduceMax", ["gap_abs"], ["gap_max"], axes=[2], keepdims=0),
        node("LessOrEqual", ["gap_max", "same_dose_kg"], ["same"]),
        node("Cast", ["same"], ["same_f"], to=TensorProto.FLOAT),
        node("MatMul", ["same_f", "official_owner"], ["official_hits"]),
        node("Greater", ["official_hits", "zero"], ["is_official"]),
        node("Where", ["is_official", "official_vote", "zero"], ["least_vote"]),
        node("Max", ["vote_clipped", "least_vote"], ["vote_protected"]),
        node("Sqrt", ["vote_protected"], ["vote_strength"]),
        node("Where", ["is_dose", "vote_strength", "one"], ["vote_final"]),
        node("Mul", ["blend", "vote_final"], ["voted"]),
        # published ranges: if every input fits some millet, the others count less
        node("Unsqueeze", ["features", "axis_1"], ["features_3d"]),
        node("GreaterOrEqual", ["features_3d", "range_low"], ["over_low"]),
        node("LessOrEqual", ["features_3d", "range_high"], ["under_high"]),
        node("And", ["over_low", "under_high"], ["in_range"]),
        node("Cast", ["in_range"], ["in_range_f"], to=TensorProto.FLOAT),
        node("ReduceMin", ["in_range_f"], ["fits_all_f"], axes=[2], keepdims=0),
        node("ReduceMax", ["fits_all_f"], ["fits_any_f"], axes=[1], keepdims=1),
        node("Greater", ["fits_any_f", "fits_all_f"], ["is_misfit"]),
        node("Where", ["is_misfit", "misfit", "one"], ["fit_factor"]),
        node("Mul", ["wet_factor", "fit_factor"], ["rules"]),
        node("Mul", ["voted", "rules"], ["score"]),
        node("ReduceSum", ["score", "axis_1"], ["total"], keepdims=1),
        node("Div", ["score", "total"], ["field_answer"]),
        # average of the dataset models, used as far as the values look like the dataset and N, P, K are a dose
        node("Sum", [f"{name}_probabilities" for name in dataset], ["dataset_sum"]),
        node("Mul", ["dataset_sum", "rules"], ["dataset_score"]),
        node("ReduceSum", ["dataset_score", "axis_1"], ["dataset_total"], keepdims=1),
        node("Div", ["dataset_score", "dataset_total"], ["dataset_answer"]),
        node("Gather", ["origin_probabilities", "from_dataset"], ["likeness"], axis=1),
        node("Pow", ["likeness", "sharpness"], ["sharp_likeness"]),
        node("Mul", ["sharp_likeness", "is_dose_f"], ["share"]),
        node("Sub", ["one", "share"], ["field_share"]),
        node("Mul", ["dataset_answer", "share"], ["dataset_part"]),
        node("Mul", ["field_answer", "field_share"], ["field_part"]),
        node("Add", ["dataset_part", "field_part"], ["probabilities"]),
        node("ArgMax", ["probabilities"], ["label"], axis=1, keepdims=0),
    ]
    graph = helper.make_graph(
        [*before, *(n for m in parts for n in m.graph.node), *after], "millet_model",
        [helper.make_tensor_value_info("features", TensorProto.FLOAT, [None, len(FEATURES)])],
        [helper.make_tensor_value_info("label", TensorProto.INT64, [None]),
         helper.make_tensor_value_info("probabilities", TensorProto.FLOAT, [None, len(model.classes_)])],
        initializer=[*constants, *(i for m in parts for i in m.graph.initializer)])
    opsets = {o.domain: o.version for m in parts for o in m.opset_import} | {"": 15}
    out = helper.make_model(graph, opset_imports=[helper.make_opsetid(d, v) for d, v in opsets.items()],
                            ir_version=min(m.ir_version for m in parts), producer_name="vrps")
    onnx.checker.check_model(out)
    return out


# ---------------------------------------------------------------- checks
def dataset_check(make, data: pd.DataFrame) -> dict:
    """5-fold cross-validation over all dataset rows: every row is scored by a model that did not see it."""
    top = {1: [], 2: [], 3: []}
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(data, data[TARGET]):
        m = make().fit(data.iloc[tr][FEATURES], data.iloc[tr][TARGET].to_numpy(dtype=object))
        proba = m.predict_proba(data.iloc[te][FEATURES])
        for k, scores in top.items():
            scores.append(top_k_accuracy_score(data.iloc[te][TARGET], proba, k=k, labels=m.classes_))
    mean = {k: round(float(np.mean(v)), 4) for k, v in top.items()}
    return {"cv_accuracy_mean": mean[1], "cv_accuracy_std": round(float(np.std(top[1])), 4),
            "realworld_accuracy_mean": mean[1], "realworld_top1_accuracy_mean": mean[1],
            "realworld_top2_accuracy_mean": mean[2], "realworld_top3_accuracy_mean": mean[3]}


def google_check(model) -> dict:
    """Score a fitted model on the test cases taken from published guidance. Half of them fit more than one millet."""
    cases = pd.read_csv(GOOGLE_CASES)
    pred = model.predict(cases[FEATURES])
    exact = int(np.sum(pred == cases["google_crop"]))
    in_range = int(sum(p in str(ok).split(";") or p == g
                       for p, ok, g in zip(pred, cases["crops_in_published_range"], cases["google_crop"])))
    return {"google_cases": int(len(cases)), "google_exact": exact, "google_in_published_range": in_range,
            "google_wrong_cases": [int(c) for c, p, g in zip(cases["case"], pred, cases["google_crop"]) if p != g]}


def district_check(make, data: pd.DataFrame) -> dict:
    """Share of districts the model never saw where it names the main millet (pearl, finger or a small millet)."""
    places = load_places()
    gov = places[places["source"] == "government"].reset_index(drop=True)
    group = lambda c: c.replace("_millet", "") if c in ("pearl_millet", "finger_millet") else "small"  # noqa: E731
    right = {}
    for _, te in GroupKFold(5).split(gov, groups=gov["district_id"]):
        held = gov.iloc[te].drop_duplicates("district_id")
        m = make()
        if isinstance(m, MilletModel):
            m.set_params(places=places[~places["district_id"].isin(set(held["district_id"]))])
        m.fit(data[FEATURES], data[TARGET].to_numpy(dtype=object))
        pred = m.predict(held.assign(N=np.nan, P=np.nan, K=np.nan)[FEATURES])
        right.update({d: group(c) == g for d, c, g in zip(held["district_id"], pred, held["main_group"])})
    return {"unseen_districts": len(right), "unseen_districts_main_millet": round(float(np.mean(list(right.values()))), 4),
            "always_pearl_millet": round(float((gov.drop_duplicates("district_id")["main_group"] == "pearl").mean()), 4)}


def place_check(model) -> dict:
    """The 100 real places that no version was trained on."""
    t = pd.read_csv(TEST_PLACES)
    order = np.asarray(CLASS_NAMES)[np.argsort(-model.predict_proba(t[FEATURES]), axis=1)]
    return {"test_places": int(len(t)),
            "test_places_grown_in_district": int(sum(o[0] in g.split(";") for o, g in zip(order, t["grown_here"]))),
            "test_places_recorded_millet_first": int((order[:, 0] == t["recorded_crop"]).sum()),
            "test_places_recorded_millet_top3": int(sum(c in o[:3] for o, c in zip(order, t["recorded_crop"]))),
            "test_places_always_pearl_millet": int(t["grown_here"].str.contains("pearl_millet").sum())}


def _metric_bundle(y_true, y_pred) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0, labels=CLASS_NAMES)
    return {"accuracy": round(float(accuracy_score(y_true, y_pred)), 4), "macro_precision": round(float(p), 4),
            "macro_recall": round(float(r), 4), "macro_f1": round(float(f1), 4)}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- run
def main() -> None:
    for path in (ART, RES, MODELS):
        path.mkdir(parents=True, exist_ok=True)
    data = build_dataset()
    X, y = data[FEATURES], data[TARGET].to_numpy(dtype=object)

    # 1) both recipes on the same checks
    table = {}
    for name, make in RECIPES.items():
        fitted = make().fit(X, y)
        table[name] = {**dataset_check(make, data), **google_check(fitted), **district_check(make, data), **place_check(fitted)}
        print(name, json.dumps(table[name]), flush=True)

    # 2) holdout of 20% of the dataset rows, for the report and the plots
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    model = make_pipeline().fit(X_train, y_train)
    pred = model.predict(X_test)
    holdout = {**_metric_bundle(y_test, pred), "selected_variant": SHIPPED, **table[SHIPPED]}
    baseline = {**_metric_bundle(y_test, make_baseline().fit(X_train, y_train).predict(X_test)), **table[BASELINE]}
    report = classification_report(y_test, pred, digits=3, zero_division=0)

    fig, ax = plt.subplots(figsize=(10, 8))
    ConfusionMatrixDisplay(confusion_matrix(y_test, pred, labels=CLASS_NAMES), display_labels=CLASS_NAMES).plot(
        ax=ax, cmap="Blues", colorbar=False, xticks_rotation=45)
    ax.set_title(f"Crop recommendation v{VERSION}, {len(y_test)} unseen dataset rows, accuracy {holdout['accuracy']:.3f}")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    pi = permutation_importance(model, X_test, y_test, n_repeats=10, random_state=SEED, scoring="accuracy")
    importance = pd.DataFrame({"feature": FEATURES, "importance": pi.importances_mean.round(4),
                               "std": pi.importances_std.round(4)}).sort_values("importance", ascending=False)
    importance.to_csv(RES / "feature_importance.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(importance["feature"][::-1], importance["importance"][::-1], color="#2F6F4E")
    ax.set_xlabel("Accuracy drop when the feature is shuffled (unseen dataset rows)")
    ax.set_title("Permutation importance")
    fig.tight_layout()
    fig.savefig(RES / "feature_importance.png", dpi=140)
    plt.close(fig)

    # 3) shipped model: all dataset rows + real places
    model = make_pipeline().fit(X, y)
    onnx_path = ART / "crop_recommendation_v1.onnx"
    onnx_path.write_bytes(export_onnx(model).SerializeToString())
    (MODELS / "crop_rf.onnx").write_bytes(onnx_path.read_bytes())

    # ONNX vs Python: dataset rows, published cases, and real places with a dose, without N-P-K and with a soil reading
    places = pd.read_csv(TEST_PLACES)[FEATURES]
    check = pd.concat([X, pd.read_csv(GOOGLE_CASES)[FEATURES], places, places.assign(N=np.nan, P=np.nan, K=np.nan), places.assign(N=170, P=2.4, K=142)])
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    label, proba = sess.run(None, {sess.get_inputs()[0].name: check.to_numpy(dtype=np.float32)})
    holdout["onnx_sklearn_agreement"] = round(float(np.mean(model.classes_[label.reshape(-1)] == model.predict(check))), 6)
    holdout["onnx_max_prob_diff"] = float(np.abs(proba - model.predict_proba(check)).max())

    schema = {
        "module": "crop_recommendation",
        "scope": "millet-only: 7 millets; sorghum rows of the raw file are dropped",
        "version": VERSION,
        "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "Runs on-device. Output 0 = label (int64), output 1 = probabilities float32[1,n_classes].",
            "input_tensor": f"float32[1,{len(FEATURES)}]",
            "model_file": onnx_path.name,
        },
        "feature_order": FEATURES,
        "labels": [{"id": i, "name": name} for i, name in enumerate(CLASS_NAMES)],
        "npk_units": {
            "model": "dose",
            "to_model": {"dose": 1.0, "kg/ha": None, "mg/kg": None},
            "largest_dose": dict(zip(NPK, model.largest_dose_.tolist())),
            "note": ("N, P, K are the recommended fertilizer dose in kg/ha. Soil Health Card (kg/ha) and sensor (mg/kg) "
                     "readings are soil content: they are not used to choose the millet."),
        },
        "input_checks": {
            "limits": {f: list(v) for f, v in LIMITS.items()},
            "seen": {f: [round(v, 1) for v in r] for f, r in zip(PLACE, model.seen_.tolist())},
            "note": "outside limits: refused; outside seen (99% of the training rows): answered with a warning",
        },
        "weather": "Temperature and Humidity: June-September mean. Rainfall: June-September total in mm.",
        "preprocessing": {
            "missing": "median for pH and weather; without N, P, K the answer rests on pH and weather",
            "scale": "none",
            "bundled_in_onnx": True,
        },
        "train": {
            "seed": SEED,
            "algorithm": ("field models: mean of ExtraTreesClassifier, quadratic LogisticRegression and SVC (pH, weather) x "
                          "QuadraticDiscriminantAnalysis vote (N, P, K); dataset models: mean of QuadraticDiscriminantAnalysis, SVC, "
                          "quadratic LogisticRegression and ExtraTreesClassifier (all inputs), used where the values look like the "
                          "dataset; both x published-range fit x pearl millet rain limit"),
            "variant": SHIPPED,
            "selection": ("settings chosen on training rows for three things at once: unseen districts of the official crop "
                          "statistics, unseen dataset rows, published cases"),
            "note": "quote test_places_* and unseen_districts_main_millet for field use; realworld_* are unseen dataset rows",
            "source_weight": SOURCE_WEIGHT,
            "cv_candidates": table,
            "n_rows_total": int(len(data)),
            "n_train": int(len(X_train)),
            "n_test": int(len(X_test)),
            "n_classes": len(CLASS_NAMES),
            "sources": sorted([*data["source"].unique(), *load_places()["source"].unique()]),
            "real_place_rows": int(len(load_places())),
            "exported_model": "refit on all dataset rows and all real training places",
            "synthetic_rows_per_crop": 0,
            "published_ranges": {c: {f: list(v) for f, v in r.items()} for c, r in PUBLISHED_RANGES.items()},
        },
        "metrics_holdout": holdout,
        "metrics_baseline_holdout": baseline,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
    (ART / "labels.json").write_text(json.dumps(dict(enumerate(CLASS_NAMES)), indent=2), encoding="utf-8")
    (ART / "manifest.json").write_text(json.dumps({
        onnx_path.name: sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dataset": "data/processed/crop_recommendation_v1.csv",
        "dataset_rows": int(len(data)),
        "real_places": "data/processed/real_places_v1.csv",
        "real_place_rows": int(len(load_places())),
        "version": VERSION,
    }, indent=2), encoding="utf-8")

    keys = ("accuracy", "cv_accuracy_mean", "google_exact", "google_in_published_range", "unseen_districts_main_millet",
            "test_places_grown_in_district", "test_places_recorded_millet_top3")
    delta = {k: round(holdout[k] - baseline[k], 4) for k in keys}
    (RES / "metrics.json").write_text(json.dumps({
        "version": VERSION, "holdout_enhanced": holdout, "holdout_baseline": baseline,
        "delta": delta, "cv_candidates": table, "classification_report": report,
    }, indent=2), encoding="utf-8")
    (RES / "classification_report.txt").write_text(report, encoding="utf-8")
    print(report)
    print(json.dumps({"delta": delta, "onnx_agreement": holdout["onnx_sklearn_agreement"],
                      "onnx_max_prob_diff": holdout["onnx_max_prob_diff"], "onnx_MB": round(onnx_path.stat().st_size / 1e6, 2)}))


if __name__ == "__main__":
    main()
