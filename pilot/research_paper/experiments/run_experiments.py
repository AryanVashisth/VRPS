"""Every number in the paper that is not already in the modules' own results comes from this script.

It only reads the two modules (their data, recipes and ONNX files) and writes JSON into research_paper/experiments/results/.
Parts are independent, so they can run side by side:

    python research_paper/experiments/run_experiments.py baselines     # dataset-only classifiers
    python research_paper/experiments/run_experiments.py combined      # the proposed model and rivals on the same training data
    python research_paper/experiments/run_experiments.py ablation      # the proposed model with one part taken out
    python research_paper/experiments/run_experiments.py repeats       # unseen districts, ten other divisions into folds
    python research_paper/experiments/run_experiments.py testplaces    # the 100 test places with and without their N, P, K
    python research_paper/experiments/run_experiments.py fertilizer    # Module 4 comparisons and the soil-test reading error
    python research_paper/experiments/run_experiments.py cost          # price of the advice against DAP, Urea and MOP
    python research_paper/experiments/run_experiments.py endtoend      # real Soil Health Card samples through both modules
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.discriminant_analysis import QuadraticDiscriminantAnalysis
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support, top_k_accuracy_score
from sklearn.model_selection import GroupKFold, StratifiedKFold, cross_val_predict, train_test_split
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

warnings.filterwarnings("ignore")
PILOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PILOT))
OUT = Path(__file__).resolve().parent / "results"
M1, M3, M4 = (PILOT / n for n in ("module_01_soil_fertility", "module_03_crop_recommendation", "module_04_fertilizer_recommendation"))
SEED = 42


def save(name: str, data: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=1, default=float), encoding="utf-8")
    print(name, "saved")


def wilson(k: int, n: int, z: float = 1.959964) -> list[float]:
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def mcnemar(a: np.ndarray, b: np.ndarray) -> dict:
    """Exact two-sided McNemar test on two boolean vectors of right answers."""
    from scipy.stats import binomtest
    w, l = int((a & ~b).sum()), int((~a & b).sum())
    return {"only_first": w, "only_second": l, "p": float(binomtest(w, w + l).pvalue) if w + l else 1.0}


# ---------------------------------------------------------------- crop: data and shared checks
def crop_setup():
    from module_03_crop_recommendation.src import train as T
    data = pd.read_csv(T.DATASET_CSV)
    data = data[data.crop.str.endswith("_millet")].drop_duplicates([*T.FEATURES, "crop"]).reset_index(drop=True)
    places, test = pd.read_csv(T.PLACES_CSV), pd.read_csv(T.TEST_PLACES)
    gov = places[places.source == "government"].drop_duplicates("district_id").reset_index(drop=True)
    return T, data, places, test, gov


GROUP = lambda c: c.replace("_millet", "") if c in ("pearl_millet", "finger_millet") else "small"  # noqa: E731


def dataset_cv(T, make, data) -> dict:
    X, y = data[T.FEATURES], data.crop.to_numpy(dtype=object)
    rows, top3, fit_s = [], [], []
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, y):
        t = time.perf_counter()
        m = make().fit(X.iloc[tr], y[tr])
        fit_s.append(time.perf_counter() - t)
        proba = m.predict_proba(X.iloc[te])
        pred = m.classes_[proba.argmax(1)]
        p, r, f, _ = precision_recall_fscore_support(y[te], pred, average="macro", zero_division=0)
        rows.append([accuracy_score(y[te], pred), p, r, f])
        top3.append(top_k_accuracy_score(y[te], proba, k=3, labels=m.classes_))
    mean, sd = np.mean(rows, 0), np.std(rows, 0)
    return {"accuracy": mean[0], "accuracy_sd": sd[0], "precision": mean[1], "recall": mean[2], "f1": mean[3],
            "top3": np.mean(top3), "fit_seconds": np.mean(fit_s)}


def place_scores(T, model, test) -> dict:
    order = model.classes_[np.argsort(-model.predict_proba(test[T.FEATURES]), axis=1)]
    grown = np.array([o[0] in g.split(";") for o, g in zip(order, test.grown_here)])
    named = np.array([o[0] in g.split(";") for o, g in zip(order, test.named_records)])
    first = order[:, 0] == test.recorded_crop.to_numpy()
    top3 = np.array([c in o[:3] for o, c in zip(order, test.recorded_crop)])
    return {"grown": int(grown.sum()), "named": int(named.sum()), "first": int(first.sum()), "top3": int(top3.sum()),
            "_grown": grown, "_top3": top3}


def predict_time(T, model, data) -> float:
    row = data[T.FEATURES].iloc[:1]
    model.predict_proba(row)
    t = time.perf_counter()
    for _ in range(20):
        model.predict_proba(row)
    return (time.perf_counter() - t) / 20 * 1000


def district_scores(ok: np.ndarray, truth: np.ndarray) -> dict:
    return {"accuracy": ok.mean(), "ci95": wilson(int(ok.sum()), len(ok)), "right": int(ok.sum()), "n": len(ok),
            "recall": {g: ok[truth == g].mean() for g in ("pearl", "finger", "small")}}


def held_out(T, make_fit, places, gov, by_state: bool) -> np.ndarray:
    """Right or wrong per district; the district (or its whole state) is out of the training data. make_fit(places) -> model."""
    ok = np.zeros(len(gov), bool)
    groups = gov.state if by_state else gov.district_id
    folds = [np.flatnonzero(groups == v) for v in groups.unique()] if by_state else [te for _, te in GroupKFold(5).split(gov, groups=groups)]
    for te in folds:
        h = gov.iloc[te]
        keep = places[~places.district_id.isin(set(h.district_id))]
        if by_state:
            keep = keep[~keep.state.isin(set(h.state))]
        pred = make_fit(keep).predict(h.assign(N=np.nan, P=np.nan, K=np.nan)[T.FEATURES])
        ok[te] = [GROUP(c) == g for c, g in zip(pred, h.main_group)]
    return ok


# ---------------------------------------------------------------- parts
def baselines() -> None:
    T, data, places, test, gov = crop_setup()
    X, y, truth = data[T.FEATURES], data.crop.to_numpy(dtype=object), gov.main_group.to_numpy()
    imp = lambda: SimpleImputer(strategy="median")  # noqa: E731
    models = {
        "Logistic regression": lambda: make_pipeline(imp(), StandardScaler(), LogisticRegression(C=1.0, max_iter=3000)),
        "k-NN (k = 7)": lambda: make_pipeline(imp(), StandardScaler(), KNeighborsClassifier(7)),
        "Gaussian naive Bayes": lambda: make_pipeline(imp(), GaussianNB()),
        "Decision tree": lambda: make_pipeline(imp(), DecisionTreeClassifier(random_state=SEED)),
        "SVM (RBF)": lambda: make_pipeline(imp(), StandardScaler(), SVC(C=3, gamma=0.1, probability=True, random_state=SEED)),
        "Random forest": lambda: make_pipeline(imp(), RandomForestClassifier(300, random_state=SEED, n_jobs=4)),
        "Extra trees": lambda: make_pipeline(imp(), ExtraTreesClassifier(300, random_state=SEED, n_jobs=4)),
        "QDA": lambda: make_pipeline(imp(), QuadraticDiscriminantAnalysis(reg_param=0.03)),
    }
    out = {}
    for name, make in models.items():
        fitted = make().fit(X, y)
        pred = fitted.predict(gov.assign(N=np.nan, P=np.nan, K=np.nan)[T.FEATURES])
        ok = np.array([GROUP(c) == g for c, g in zip(pred, truth)])
        out[name] = {"dataset": dataset_cv(T, make, data), "districts": district_scores(ok, truth),
                     "places": {k: v for k, v in place_scores(T, fitted, test).items() if k[0] != "_"}, "predict_ms": predict_time(T, fitted, data)}
        d = out[name]
        print(f"{name:22s} dataset {d['dataset']['accuracy']:.3f} districts {d['districts']['accuracy']:.3f} places {d['places']}", flush=True)
    # what the two sources say about the same crop
    weather = {c: {"dataset": data[data.crop == c][T.PLACE].mean().to_dict(), "places": places[places.crop == c][T.PLACE].mean().to_dict(),
                   "n_government": int(((places.crop == c) & (places.source == "government")).sum()),
                   "n_gbif": int(((places.crop == c) & (places.source == "gbif")).sum()), "n_dataset": int((data.crop == c).sum())} for c in T.CLASS_NAMES}
    save("baselines", {"models": out, "weather": weather, "gov_districts": len(gov), "states": int(gov.state.nunique()),
                       "dataset_ranges": data[T.FEATURES].agg(["min", "max", "mean"]).to_dict(), "place_ranges": places[T.PLACE].agg(["min", "max", "mean"]).to_dict()})


class PlainCombined:
    """An ordinary classifier on pH and weather, trained on the same rows and weights as the proposed model."""

    def __init__(self, T, estimator, step: str):
        self.T, self.estimator, self.step = T, estimator, step

    def fit(self, X, y, places):
        T = self.T
        rows, labels, weights = [X[T.PLACE].to_numpy()], [y], [T.MilletModel._weight(y, np.ones(len(y)), "dataset")]
        for source in ("government", "gbif"):
            part = places[places.source == source]
            crops = part.crop.to_numpy(dtype=object)
            rows.append(part[T.PLACE].to_numpy(float)); labels.append(crops)
            weights.append(T.MilletModel._weight(crops, part.weight.to_numpy(float), source))
        w = np.concatenate(weights)
        self.estimator.fit(np.vstack(rows), np.concatenate(labels), **{f"{self.step}__sample_weight": w * len(w)})
        self.classes_ = self.estimator.classes_
        return self

    def predict_proba(self, X):
        return self.estimator.predict_proba(X[self.T.PLACE].to_numpy(float))

    def predict(self, X):
        return self.classes_[self.predict_proba(X).argmax(1)]


def map_lookup(places, query, k=5) -> np.ndarray:
    """No soil, no weather: the commonest main millet among the k nearest training districts."""
    t = places[places.source == "government"].drop_duplicates("district_id")
    out = []
    for la, lo in query[["latitude", "longitude"]].to_numpy(float):
        d = np.hypot(t.latitude - la, (t.longitude - lo) * np.cos(np.radians(la))).to_numpy()
        near = list(t.main_group.to_numpy()[np.argsort(d)[:k]])
        out.append(max(dict.fromkeys(near), key=near.count))
    return np.array(out)


def combined() -> None:
    T, data, places, test, gov = crop_setup()
    X, y, truth = data[T.FEATURES], data.crop.to_numpy(dtype=object), gov.main_group.to_numpy()
    out, right = {}, {}
    # the proposed model
    make = lambda pl=places: T.make_pipeline().set_params(places=pl)  # noqa: E731
    t = time.perf_counter()
    fitted = make().fit(X, y)
    seconds = time.perf_counter() - t
    ps = place_scores(T, fitted, test)
    right["district"] = held_out(T, lambda pl: make(pl).fit(X, y), places, gov, False)
    right["state"] = held_out(T, lambda pl: make(pl).fit(X, y), places, gov, True)
    proba = fitted.predict_proba(test[T.FEATURES])
    out["Proposed"] = {"dataset": dataset_cv(T, make, data), "districts": district_scores(right["district"], truth), "states": district_scores(right["state"], truth),
                       "places": {k: v for k, v in ps.items() if k[0] != "_"}, "fit_seconds_all": seconds, "mean_confidence_places": proba.max(1).mean(),
                       "top3_by_crop": {c: [int(ps["_top3"][test.recorded_crop == c].sum()), int((test.recorded_crop == c).sum())] for c in T.CLASS_NAMES}}
    # rivals with the same data
    for name, build in {
        "Random forest, same data": lambda: PlainCombined(T, make_pipeline(SimpleImputer(strategy="median"), RandomForestClassifier(300, min_samples_leaf=5, random_state=SEED, n_jobs=4)), "randomforestclassifier"),
        "Logistic regression, same data": lambda: PlainCombined(T, make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=3000)), "logisticregression"),
    }.items():
        d, s = (held_out(T, lambda pl: build().fit(X, y, pl), places, gov, st) for st in (False, True))
        wrap = lambda: type("W", (), {"fit": lambda self, a, b: build().fit(a, b, places)})()  # noqa: E731
        out[name] = {"dataset": dataset_cv(T, wrap, data), "districts": district_scores(d, truth), "states": district_scores(s, truth),
                     "places": {k: v for k, v in place_scores(T, build().fit(X, y, places), test).items() if k[0] != "_"}}
        print(name, out[name]["dataset"]["accuracy"], out[name]["districts"]["accuracy"], out[name]["states"]["accuracy"], out[name]["places"], flush=True)
    # answers without any model
    near = {}
    for key, by_state in (("district", False), ("state", True)):
        ok, groups = np.zeros(len(gov), bool), gov.state if by_state else gov.district_id
        folds = [np.flatnonzero(groups == v) for v in groups.unique()] if by_state else [te for _, te in GroupKFold(5).split(gov, groups=groups)]
        for te in folds:
            h = gov.iloc[te]
            keep = places[~places.district_id.isin(set(h.district_id))]
            keep = keep[~keep.state.isin(set(h.state))] if by_state else keep
            ok[te] = map_lookup(keep, h) == h.main_group.to_numpy()
        near[key] = ok
    pearl = truth == "pearl"
    out["Map lookup"] = {"districts": district_scores(near["district"], truth), "states": district_scores(near["state"], truth)}
    out["Always pearl millet"] = {"districts": district_scores(pearl, truth), "states": district_scores(pearl, truth),
                                  "places": {"grown": int(test.grown_here.str.contains("pearl_millet").sum()), "named": int(test.named_records.str.contains("pearl_millet").sum()),
                                             "first": int((test.recorded_crop == "pearl_millet").sum())}}
    from itertools import combinations
    count = test.recorded_crop.value_counts()
    best = max(combinations(count.index, 3), key=lambda c: count[list(c)].sum())
    qda = T.make_baseline().fit(X, y)
    qda_ok = np.array([GROUP(c) == g for c, g in zip(qda.predict(gov.assign(N=np.nan, P=np.nan, K=np.nan)[T.FEATURES]), truth)])
    qda_ps = place_scores(T, qda, test)
    tests = {"district_vs_map": mcnemar(right["district"], near["district"]), "state_vs_map": mcnemar(right["state"], near["state"]),
             "state_vs_pearl": mcnemar(right["state"], pearl), "district_vs_pearl": mcnemar(right["district"], pearl),
             "district_vs_qda": mcnemar(right["district"], qda_ok), "state_vs_qda": mcnemar(right["state"], qda_ok),
             "places_grown_vs_qda": mcnemar(ps["_grown"], qda_ps["_grown"]), "places_top3_vs_qda": mcnemar(ps["_top3"], qda_ps["_top3"]),
             "places_grown_vs_pearl": mcnemar(ps["_grown"], test.grown_here.str.contains("pearl_millet").to_numpy())}
    # holdout confusion matrix, as in the module's own report
    a, b, c, d = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    pred = make().fit(a, c).predict(b)
    save("combined", {"models": out, "tests": tests, "best_constant_top3": [list(best), int(count[list(best)].sum())],
                      "confusion": confusion_matrix(d, pred, labels=T.CLASS_NAMES).tolist(), "labels": T.CLASS_NAMES,
                      "holdout_accuracy": accuracy_score(d, pred), "wilson_places": {k: wilson(v, 100) for k, v in out["Proposed"]["places"].items()}})
    print(json.dumps(tests), out["Proposed"]["dataset"]["accuracy"], out["Proposed"]["districts"], out["Proposed"]["states"], out["Proposed"]["places"], out["Map lookup"])


def ablation() -> None:
    T, data, places, test, gov = crop_setup()
    X, y, truth = data[T.FEATURES], data.crop.to_numpy(dtype=object), gov.main_group.to_numpy()
    base = T.MilletModel
    no_vote = type("NoVote", (base,), {"npk_used": lambda self, X: np.zeros(len(X), bool)})
    variants = {
        "Full model": (base, {}, lambda p: p),
        "No official statistics": (base, {}, lambda p: p[p.source == "gbif"]),
        "No GBIF records": (base, {}, lambda p: p[p.source == "government"]),
        "No smooth model": (type("NoSmooth", (base,), {"SMOOTH": 0.0}), {}, lambda p: p),
        "No N-P-K vote": (no_vote, {}, lambda p: p),
        "No published-range rule": (type("NoRange", (base,), {"MISFIT": 1.0}), {}, lambda p: p),
        "No wet-season rule": (type("NoWet", (base,), {"PEARL_WET": dict(start=800.0, scale=500.0, most=0.0)}), {}, lambda p: p),
    }
    cases = pd.read_csv(T.GOOGLE_CASES)
    out = {}
    for name, (cls, kw, cut) in variants.items():
        make = lambda pl=places: cls(places=cut(pl), **kw)  # noqa: E731, B023
        fitted = make().fit(X, y)
        pub = fitted.predict(cases[T.FEATURES])
        out[name] = {"dataset": dataset_cv(T, make, data), "places": {k: v for k, v in place_scores(T, fitted, test).items() if k[0] != "_"},
                     "districts": district_scores(held_out(T, lambda pl: make(pl).fit(X, y), places, gov, False), truth),
                     "states": district_scores(held_out(T, lambda pl: make(pl).fit(X, y), places, gov, True), truth),
                     "published": int(sum(p in str(ok).split(";") or p == g for p, ok, g in zip(pub, cases.crops_in_published_range, cases.google_crop)))}
        d = out[name]
        print(f"{name:26s} {d['dataset']['accuracy']:.4f} {d['districts']['accuracy']:.4f} {d['states']['accuracy']:.4f} {d['places']} {d['published']}", flush=True)
    save("ablation", {"variants": out, "published_cases": len(cases)})


def fertilizer() -> None:
    from module_04_fertilizer_recommendation.src import need as N
    from module_04_fertilizer_recommendation.src import train as F
    df, _ = F.load_clean()
    points, public, table = F.distinct_needs(df), F.load_public(), F.dose_table()
    grades = table["fertilizers"]
    soil_needs, random_needs = F.soil_test_needs(table), F.random_needs()
    follow = lambda m, needs: float(np.mean([p in F.closest_products(n, grades) for p, n in zip(m.predict(F._frame(needs)), needs)]))  # noqa: E731
    recipe = lambda est, *pre: lambda: F._recipe(est(), *[(n, c()) for n, c in pre])  # noqa: E731
    models = {
        "Logistic regression": recipe(lambda: LogisticRegression(max_iter=5000), ("scale", StandardScaler)),
        "Gaussian naive Bayes": recipe(GaussianNB),
        "k-NN (k = 5)": recipe(lambda: KNeighborsClassifier(5), ("scale", StandardScaler)),
        "Decision tree": recipe(lambda: DecisionTreeClassifier(random_state=SEED)),
        "Random forest": recipe(lambda: RandomForestClassifier(300, random_state=SEED, n_jobs=4)),
        "SVM (RBF)": F.RECIPES["svc_C10_g0.2_v3.0"],
        "GradeMatch (proposed)": F.RECIPES["grade_match"],
    }
    out, y = {}, points[F.TARGET]
    for name, make in models.items():
        oof = cross_val_predict(make(), points, y, cv=StratifiedKFold(5, shuffle=True, random_state=SEED))
        t = time.perf_counter()
        m = make().fit(points, y)
        sec = time.perf_counter() - t
        p, r, f, _ = precision_recall_fscore_support(y, oof, average="macro", zero_division=0)
        out[name] = {"accuracy": accuracy_score(y, oof), "precision": p, "recall": r, "f1": f, "public": int((m.predict(public) == public[F.TARGET]).sum()),
                     "soil_needs": follow(m, soil_needs), "random_needs": follow(m, random_needs), "fit_seconds": sec}
        print(f"{name:24s}", {k: round(v, 4) for k, v in out[name].items()}, flush=True)
    # repeated N-P-K points across a random split of all rows
    tr, te = train_test_split(df, test_size=0.2, stratify=df[F.TARGET], random_state=SEED)
    seen = set(map(tuple, tr[F.NPK].to_numpy()))
    repeated = float(np.mean([tuple(v) in seen for v in te[F.NPK].to_numpy()]))
    # a soil test given to the model as if it were the crop's need
    shc = pd.read_csv(M1 / "data/processed/soil_fertility_india_v1.csv")
    model = F.make_pipeline().fit(points, y)
    crops = list(table["crop_need_kg_per_ha"])
    reading = {}
    for source, part in shc.groupby("source"):
        part = part.dropna(subset=["N", "P", "K"]).drop_duplicates(["N", "P", "K"])
        raw = model.predict(F._frame([{"N": n, "P2O5": p, "K2O": k} for n, p, k in part[["N", "P", "K"]].to_numpy(float)]))
        differ, right_products, levels = [], [], None
        for crop in crops:
            both = [N.need_from_soil(n, p, k, "kg/ha", crop) for n, p, k in part[["N", "P", "K"]].to_numpy(float)]
            good = model.predict(F._frame([b[0] for b in both]))
            differ.append(float(np.mean(good != raw)))
            right_products.append(pd.Series(good).value_counts(normalize=True).round(4).to_dict())
            levels = pd.DataFrame([b[1] for b in both])
        reading[source] = {"samples": len(part), "changed_by_crop": dict(zip(crops, differ)), "changed": float(np.mean(differ)),
                           "raw_products": pd.Series(raw).value_counts(normalize=True).round(4).to_dict(), "converted_products": dict(zip(crops, right_products)),
                           "levels": {c: levels[c].value_counts(normalize=True).round(4).to_dict() for c in "NPK"}}
        print(source, len(part), "changed", reading[source]["changed"], reading[source]["raw_products"], reading[source]["levels"], flush=True)
    save("fertilizer", {"models": out, "rows": len(df), "points": len(points), "public_rows": len(public), "soil_needs": len(soil_needs), "random_needs": len(random_needs),
                        "test_rows_with_a_point_seen_in_training": repeated, "class_counts": y.value_counts().to_dict(), "reading_error": reading,
                        "npk_ranges": points[F.NPK].agg(["min", "max"]).to_dict()})
    print("repeated points in a random split:", repeated)


def endtoend() -> None:
    import onnxruntime as ort
    from module_04_fertilizer_recommendation.src.dose import calculate_dose, crop_need
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel
    T, data, places, test, gov = crop_setup()
    shc = pd.read_csv(M1 / "data/processed/soil_fertility_india_v1.csv")
    shc = shc[shc.source == "india_shc_ahmedpur_latur_mh"].dropna(subset=["N", "P", "K", "ph"]).drop_duplicates(["N", "P", "K", "ph"]).reset_index(drop=True)
    latur = places[(places.district == "Latur") & (places.source == "government")]
    print("Latur rows in the training places:", latur[["crop", "weight", "pH", "Temperature", "Humidity", "Rainfall"]].to_string())
    if latur.empty:
        raise SystemExit("no Latur weather in real_places_v1.csv")
    w = latur.iloc[0]
    # the district leaves the training data first, so that the crop answer is not a lookup of its own record
    model = T.make_pipeline().set_params(places=places[places.district_id != w.district_id]).fit(data[T.FEATURES], data.crop.to_numpy(dtype=object))
    frame = pd.DataFrame({"N": np.nan, "P": np.nan, "K": np.nan, "pH": shc.ph, "Temperature": w.Temperature, "Humidity": w.Humidity, "Rainfall": w.Rainfall})[T.FEATURES]
    order = model.classes_[np.argsort(-model.predict_proba(frame), axis=1)]
    fert, rows = FertilizerModel(), []
    for (n, p, k), o in zip(shc[["N", "P", "K"]].to_numpy(float), order):
        crop = o[0].replace("_", " ").title()
        r = fert.predict_one({**dict.fromkeys(("Temperature", "Humidity", "Moisture", "Soil Type")), "Nitrogen": n, "Phosphorous": p, "Potassium": k, "Crop Type": crop, "npk_unit": "kg/ha"})
        d = calculate_dose(r["fertilizer"], crop, 1, "acre", r["soil_levels"])
        usual, need = crop_need(crop), crop_need(crop, r["soil_levels"])
        rows.append({"crop": crop, "second": o[1], "third": o[2], "product": r["fertilizer"], **{f"level_{a}": b for a, b in r["soil_levels"].items()},
                     **{f"usual_{a}": b for a, b in usual.items()}, **{f"need_{a}": b for a, b in need.items()}, "kg": d["total_kg"], "cost": d["total_cost_inr"], "top_ups": len(d["top_ups"])})
    t = pd.DataFrame(rows)
    # speed of the shipped files
    speed = {}
    for name, path, feed in (("crop", M3 / "artifacts/crop_recommendation_v1.onnx", {"features": np.array([[40, 20, 20, 7.5, 27, 74, 700]], np.float32)}),
                             ("fertilizer", M4 / "artifacts/model.onnx", {**{c: np.array([[20.0]], np.float32) for c in ("Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous")},
                                                                          "Soil_Type": np.array([["Loamy"]], object), "Crop_Type": np.array([["Pearl Millet"]], object)})):
        s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        s.run(None, feed)
        ms = []
        for _ in range(2000):
            a = time.perf_counter(); s.run(None, feed); ms.append((time.perf_counter() - a) * 1000)
        speed[name] = {"median_ms": np.median(ms), "p95_ms": np.percentile(ms, 95), "size_kb": path.stat().st_size / 1024}
    share = lambda c: t[c].value_counts(normalize=True).round(4).to_dict()  # noqa: E731
    save("endtoend", {"samples": len(t), "place": w[["state", "district", "Temperature", "Humidity", "Rainfall"]].to_dict(), "recorded": latur[["crop", "weight"]].values.tolist(),
                      "crop": share("crop"), "second": share("second"), "product": share("product"), "levels": {c: share(f"level_{c}") for c in "NPK"},
                      "usual": {c: t[f"usual_{c}"].mean() for c in ("N", "P2O5", "K2O")}, "need": {c: t[f"need_{c}"].mean() for c in ("N", "P2O5", "K2O")},
                      "need_same_as_usual": float(np.mean((t.need_N == t.usual_N) & (t.need_P2O5 == t.usual_P2O5) & (t.need_K2O == t.usual_K2O))),
                      "level_combinations": int(t[["level_N", "level_P", "level_K"]].drop_duplicates().shape[0]),
                      "by_level": t.groupby(["crop", "level_N", "level_P", "level_K", "product"]).agg(n=("kg", "size"), kg=("kg", "first"), cost=("cost", "first"), need_N=("need_N", "first"), need_P=("need_P2O5", "first"), need_K=("need_K2O", "first")).reset_index().sort_values("n", ascending=False).head(12).to_dict("records"),
                      "cost_per_acre": {"median": t.cost.median(), "min": t.cost.min(), "max": t.cost.max()}, "with_top_up": float((t.top_ups > 0).mean()), "speed": speed})
    print(json.dumps(json.loads((OUT / "endtoend.json").read_text()), indent=1)[:4500])


def repeats() -> None:
    """Unseen districts again with ten other divisions into five folds: one division alone moves the score by a few points."""
    T, data, places, test, gov = crop_setup()
    X, y, truth = data[T.FEATURES], data.crop.to_numpy(dtype=object), gov.main_group.to_numpy()
    blank = gov.assign(N=np.nan, P=np.nan, K=np.nan)[T.FEATURES]
    score = {"Proposed": [], "Random forest, same data": [], "Logistic regression, same data": [], "Map lookup": []}
    for seed in range(10):
        ok = {k: np.zeros(len(gov), bool) for k in score}
        for _, te in GroupKFold(5, shuffle=True, random_state=seed).split(gov, groups=gov.district_id):
            keep = places[~places.district_id.isin(set(gov.iloc[te].district_id))]
            forest = PlainCombined(T, make_pipeline(SimpleImputer(strategy="median"), RandomForestClassifier(300, min_samples_leaf=5, random_state=SEED, n_jobs=4)), "randomforestclassifier")
            linear = PlainCombined(T, make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=3000)), "logisticregression")
            for name, pred in (("Proposed", [GROUP(c) for c in T.make_pipeline().set_params(places=keep).fit(X, y).predict(blank.iloc[te])]),
                               ("Random forest, same data", [GROUP(c) for c in forest.fit(X, y, keep).predict(blank.iloc[te])]),
                               ("Logistic regression, same data", [GROUP(c) for c in linear.fit(X, y, keep).predict(blank.iloc[te])]),
                               ("Map lookup", map_lookup(keep, gov.iloc[te]))):
                ok[name][te] = np.asarray(pred) == truth[te]
        for k in score:
            score[k].append(float(ok[k].mean()))
    out = {k: {"mean": np.mean(v), "sd": np.std(v, ddof=1), "min": min(v), "max": max(v)} for k, v in score.items()}
    print(json.dumps(out, default=float))
    save("repeats", out)


def testplaces() -> None:
    """Do the N, P, K given with the 100 test places give the answer away? Also: training time, one model at a time."""
    T, data, places, test, gov = crop_setup()
    X, y = data[T.FEATURES], data.crop.to_numpy(dtype=object)
    doses = {c: g[["N", "P", "K"]].drop_duplicates().values.tolist() for c, g in test.groupby("recorded_crop")}
    t = time.perf_counter(); model = T.make_pipeline().fit(X, y); seconds = time.perf_counter() - t
    t = time.perf_counter(); qda = T.make_baseline().fit(X, y); qda_seconds = time.perf_counter() - t
    blank = test.assign(N=np.nan, P=np.nan, K=np.nan)
    strip = lambda d: {k: v for k, v in d.items() if k[0] != "_"}  # noqa: E731
    out = {"doses_by_recorded_crop": doses, "with_dose": strip(place_scores(T, model, test)), "without_dose": strip(place_scores(T, model, blank)),
           "qda_without_dose": strip(place_scores(T, qda, blank)), "fit_seconds": seconds, "qda_fit_seconds": qda_seconds}
    print(json.dumps(out, default=float))
    save("testplaces", out)


def cost() -> None:
    """The advised product with its top-ups against DAP, Urea and MOP for the same need, for every soil-test result."""
    from itertools import product
    from module_04_fertilizer_recommendation.src import train as F
    from module_04_fertilizer_recommendation.src.dose import calculate_dose, crop_need
    df, _ = F.load_clean()
    points, table = F.distinct_needs(df), F.dose_table()
    model = F.make_pipeline().fit(points, points[F.TARGET])
    fert = {**table["fertilizers"], **table["top_up_fertilizers"]}
    rupees = lambda name, kg: kg / fert[name]["bag_kg"] * fert[name]["price_per_bag"]  # noqa: E731
    extra, straight_same = [], 0
    for crop in table["crop_need_kg_per_ha"]:
        for levels in product(("Low", "Medium", "High"), repeat=3):
            soil = dict(zip("NPK", levels))
            need = crop_need(crop, soil)
            name = model.predict(F._frame([{**need, "N": need["N"] * table["soil_test"]["n_share_at_sowing"]}]))[0]
            advised = calculate_dose(name, crop, 100, "acre", soil)["total_cost_inr"] / 100
            dap = need["P2O5"] / 0.46
            urea = max(0.0, need["N"] - dap * 0.18) / 0.46
            simple = (rupees("DAP", dap) + rupees("Urea", urea) + rupees("MOP", need["K2O"] / 0.60)) * table["hectare_per_acre"]
            extra.append(advised / simple - 1)
    out = {"cases": len(extra), "median": np.median(extra), "min": min(extra), "max": max(extra), "share_over_25_percent": np.mean(np.array(extra) > .25)}
    print(json.dumps(out, default=float))
    save("cost", out)


PARTS = {f.__name__: f for f in (baselines, combined, ablation, repeats, testplaces, fertilizer, cost, endtoend)}
if __name__ == "__main__":
    for part in sys.argv[1:] or PARTS:
        start = time.perf_counter()
        PARTS[part]()
        print(f"{part}: {time.perf_counter() - start:.0f} s")
