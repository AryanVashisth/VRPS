"""Module 3: independent re-measurement of the published accuracy claims, baselines, leakage and calibration."""
import json
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score
from sklearn.model_selection import GroupKFold, StratifiedKFold, train_test_split

from common import *
from module_03_crop_recommendation.src import train as T   # recipe only: build_dataset() and main() write files and are never called
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s = Suite("m3_accuracy", "M3 Crop")
A, L, D = "Prediction accuracy", "Data leakage", "Dataset quality"
m = CropRecommendationModel()
data = pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv")
X, y = data[FEATURES], data["crop"].to_numpy(dtype=object)
places = pd.read_csv(M3 / "data/processed/real_places_v1.csv")
test = pd.read_csv(M3 / "data/reference/real_test_places.csv")
claim = json.loads((M3 / "artifacts/schema.json").read_text(encoding="utf-8"))["metrics_holdout"]
names = np.array(MILLETS)
def onnx(df): 
    l, p = m.session.run(None, {m._input: df[FEATURES].to_numpy(np.float32)}); return names[l], p
near = lambda got, want, tol: abs(got - want) <= tol

Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.2, stratify=y, random_state=SEED)
hold = T.make_pipeline().fit(Xtr, ytr); hp = hold.predict_proba(Xte); hy = hold.classes_[hp.argmax(1)]
acc = accuracy_score(yte, hy)
s.metrics["m3_holdout"] = {"rows": len(yte), "accuracy": round(acc, 4), "macro_f1": round(f1_score(yte, hy, average="macro"), 4), "claimed": claim["accuracy"], "labels": MILLETS,
                           "confusion": confusion_matrix(yte, hy, labels=MILLETS).tolist(), "recall": dict(zip(MILLETS, recall_score(yte, hy, labels=MILLETS, average=None).round(3).tolist()))}
s.check("M3-ACC-01", A, "Holdout accuracy claim is reproducible", "same recipe retrained on 80%, 420 unseen dataset rows", f"{claim['accuracy']:.4f} +/- 0.01", "documented claim", lambda: (near(acc, claim["accuracy"], .01), round(acc, 4)), "P01", "High")
def cv():
    a = [accuracy_score(y[te], T.make_pipeline().fit(X.iloc[tr], y[tr]).predict(X.iloc[te])) for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, y)]
    s.metrics["m3_cv5"] = {"mean": round(float(np.mean(a)), 4), "std": round(float(np.std(a)), 4), "claimed": claim["cv_accuracy_mean"]}
    return near(np.mean(a), claim["cv_accuracy_mean"], .01), f"{np.mean(a):.4f} +/- {np.std(a):.4f}"
s.check("M3-ACC-02", A, "5-fold cross-validation claim is reproducible", "2,100 dataset rows", f"{claim['cv_accuracy_mean']:.4f} +/- 0.01", "documented claim", cv, "P01", "High")
def seeds():
    a = []
    for sd in (1, 2, 3, 4, 5):
        p = train_test_split(X, y, test_size=.2, stratify=y, random_state=sd); a.append(accuracy_score(p[3], T.make_pipeline().fit(p[0], p[2]).predict(p[1])))
    s.metrics["m3_other_seeds"] = [round(v, 4) for v in a]; return near(np.mean(a), claim["accuracy"], .02), f"mean {np.mean(a):.4f}, range {min(a):.4f}-{max(a):.4f}"
s.check("M3-ACC-03", A, "Holdout result does not depend on the chosen split", "5 other random splits", f"mean within 0.02 of {claim['accuracy']:.4f}", "QA criterion", seeds, "QA")
rc = s.metrics["m3_holdout"]["recall"]
s.check("M3-ACC-04", A, "Every millet is recognised, not only the easy ones", "recall per crop, 60 unseen rows each", "every recall >= 0.80", "QA criterion", lambda: (min(rc.values()) >= .8, rc), "QA", "High")
seen, _ = onnx(data); SEEN = next(r["shipped_onnx_on_seen_data_pct"] for r in json.loads((PILOT / "tests/model_accuracy.json").read_text(encoding="utf-8")) if r["module"].startswith("3 "))  # the project's published number
s.check("M3-ACC-05", A, "Shipped ONNX on the rows it was trained on", "2,100 seen rows", f"{SEEN}% (+/- 0.2), documented as seen data", "documented claim", lambda: (near(100 * np.mean(seen == y), SEEN, .2), f"{100 * np.mean(seen == y):.2f}%"), "P01", "Low")
def parity():
    f = T.make_pipeline().fit(X, y); Z = pd.concat([X, test[FEATURES], test[FEATURES].assign(N=np.nan, P=np.nan, K=np.nan)], ignore_index=True)
    l, p = onnx(Z); q = f.predict_proba(Z); return bool((l == f.classes_[q.argmax(1)]).mean() > .999 and np.abs(p - q).max() < 1e-4), f"labels equal {np.mean(l == f.classes_[q.argmax(1)]):.4f}, largest probability gap {np.abs(p - q).max():.1e}"
s.check("M3-ACC-06", A, "Shipped ONNX equals the recipe retrained from the repository", "2,300 rows, retrained model vs ONNX", "labels >= 99.9% equal, gap < 1e-4", "documented claim", parity, "P01", "High")

# ---- 100 held-out real places
l, p = onnx(test); order = names[np.argsort(-p, axis=1)]
grown = np.array([a in g.split(";") for a, g in zip(l, test.grown_here)]); named = np.array([a in g.split(";") for a, g in zip(l, test.named_records)])
pg, pn = (test[c].str.contains("pearl_millet").to_numpy() for c in ("grown_here", "named_records"))
first, top3 = l == test.recorded_crop.to_numpy(), np.array([c in o[:3] for c, o in zip(test.recorded_crop, order)])
s.metrics["m3_places"] = {"grown_in_district": int(grown.sum()), "named_evidence_only": int(named.sum()), "always_pearl_grown": int(pg.sum()), "always_pearl_named": int(pn.sum()), "recorded_first": int(first.sum()), "recorded_top3": int(top3.sum())}
for i, (t, got, want) in enumerate((("First choice is grown in the district", grown.sum(), 91), ("Recorded millet is in the top 3", top3.sum(), 61), ("Recorded millet comes first", first.sum(), 27)), 7):
    s.check(f"M3-ACC-{i:02d}", A, f"100 real places: {t.lower()} (claim)", "100 held-out places, shipped ONNX", f"{want}/100 +/- 1", "documented claim", lambda got=got, want=want: (abs(int(got) - want) <= 1, f"{got}/100"), "P01", "High")
def mcnemar(a, b):
    from math import comb
    n01, n10 = int((a & ~b).sum()), int((~a & b).sum()); n = n01 + n10
    return n01, n10, min(1.0, 2 * sum(comb(n, k) for k in range(min(n01, n10) + 1)) / 2 ** n) if n else 1.0
def base(a, b, what):
    w, x, pv = mcnemar(a, b); return a.sum() > b.sum() and pv < .05, f"model {a.sum()}, always pearl millet {b.sum()}; only model right {w}, only baseline right {x}, exact McNemar p = {pv:.3f}"
s.check("M3-ACC-10", A, "Better than always answering pearl millet (all evidence)", "100 real places, column grown_here", "more places right, p < 0.05", "QA criterion", lambda: base(grown, pg, ""), "QA", "High")
s.check("M3-ACC-11", A, "Better than always answering pearl millet (named records only)", "100 real places, column named_records (statistics or GBIF name the millet there)", "more places right, p < 0.05", "QA criterion", lambda: base(named, pn, ""), "QA", "High")
def chance():
    from math import comb
    k, n, q = int(top3.sum()), 100, 3 / 7; pv = sum(comb(n, i) * q**i * (1 - q)**(n - i) for i in range(k, n + 1)); return pv < .05, f"{k}/100 vs {100*q:.0f} by chance, p = {pv:.4f}"
s.check("M3-ACC-12", A, "Top 3 is better than three random millets", "recorded millet in top 3, 100 places", "above 43/100, p < 0.05", "QA criterion", chance, "QA", "High")
per = pd.Series(top3).groupby(test.recorded_crop.to_numpy()).agg(["sum", "size"]); s.metrics["m3_places_top3_by_crop"] = {c: [int(per.loc[c, "sum"]), int(per.loc[c, "size"])] for c in MILLETS}
for i, c in enumerate(MILLETS, 13):
    k, n = s.metrics["m3_places_top3_by_crop"][c]
    s.check(f"M3-ACC-{i}", A, f"Real places where {c} is recorded: it is in the top 3", f"{n} held-out places", "in the top 3 more often than chance (3/7 = 43%)", "QA criterion", lambda k=k, n=n: (k / n > 3 / 7 + 1e-9, f"{k}/{n} = {k/n:.0%}", f"Only {n} places: read as an indication"), "QA", "High")

# ---- unseen districts (own implementation of the grouped check)
def districts():
    g = places[places.source == "government"].reset_index(drop=True); grp = lambda c: c if c in ("pearl_millet", "finger_millet") else "small"; r = []
    for _, te in GroupKFold(5).split(g, groups=g.district_id):
        h = g.iloc[te].drop_duplicates("district_id"); f = T.make_pipeline().set_params(places=places[~places.district_id.isin(set(h.district_id))]).fit(X, y)
        r += [(a, grp(b)) for a, b in zip(h.main_group.map({"pearl": "pearl_millet", "finger": "finger_millet", "small": "small"}), f.predict(h.assign(N=np.nan, P=np.nan, K=np.nan)[FEATURES]))]
    r = np.array(r); ok = r[:, 0] == r[:, 1]; rec = {c: round(float(ok[r[:, 0] == c].mean()), 3) for c in ("pearl_millet", "finger_millet", "small")}
    s.metrics["m3_unseen_districts"] = {"n": len(r), "accuracy": round(float(ok.mean()), 4), "claimed": claim["unseen_districts_main_millet"], "always_pearl": round(float((r[:, 0] == "pearl_millet").mean()), 4), "recall": rec}
    return s.metrics["m3_unseen_districts"]
U = districts()
s.check("M3-ACC-20", A, "Unseen-district claim is reproducible", f"{U['n']} districts, grouped 5-fold, own implementation", f"{claim['unseen_districts_main_millet']:.4f} +/- 0.01", "documented claim", lambda: (near(U["accuracy"], U["claimed"], .01), U["accuracy"]), "P01", "High")
s.check("M3-ACC-21", A, "Unseen districts: each group is found, not only pearl millet", "recall for pearl, finger, small millets", "every recall >= 0.60", "QA criterion", lambda: (min(U["recall"].values()) >= .6, U["recall"]), "QA", "High")
def ece(conf, ok, k=10):
    b = np.minimum((conf * k).astype(int), k - 1); return float(sum(abs(conf[b == i].mean() - ok[b == i].mean()) * (b == i).mean() for i in range(k) if (b == i).any()))
e1, e2 = ece(hp.max(1), hy == yte), ece(p.max(1), first); s.metrics["m3_calibration"] = {"ece_dataset": round(e1, 3), "ece_real_places_first_choice": round(e2, 3), "mean_confidence_real_places": round(float(p.max(1).mean()), 3), "first_choice_right_real_places": float(first.mean())}
s.check("M3-ACC-22", A, "Shown confidence matches the hit rate on dataset rows", "420 unseen rows, 10 bins", "expected calibration error <= 0.10", "QA criterion", lambda: (e1 <= .1, f"{e1:.3f}: mean confidence {hp.max(1).mean():.0%}, accuracy {acc:.0%}", "Confidence is lower than the accuracy, so the error is on the cautious side" if hp.max(1).mean() < acc else ""), "QA")
s.check("M3-ACC-23", A, "Shown confidence matches the hit rate at real places", "100 real places, recorded millet as truth", "expected calibration error <= 0.10", "QA criterion", lambda: (e2 <= .1, f"{e2:.3f}: mean confidence {p.max(1).mean():.0%}, recorded millet first {first.mean():.0%}"), "QA", "Medium")

# ---- leakage and dataset
shared = set(places.district_id) & (set(test.district_id) - {-1})
s.check("M3-LEK-01", L, "No test district is in the training places", "district ids", "0 shared", "documented claim", lambda: (not shared, f"{len(shared)} shared"), "P01", "High")
# The test file stores 1 decimal (rainfall 0), the training file 2 (rainfall 1): equal means equal at the test file's precision.
W = ["Temperature", "Humidity", "Rainfall"]; tol = np.array([.0501, .0501, .501]); pw = places[W].astype(float).to_numpy()
twin = np.array([(np.abs(pw - r) <= tol).all(1).any() for r in test[W].astype(float).to_numpy()]); same = int(twin.sum())
gov = np.array([(np.abs(pw[(places.source == "government").to_numpy()] - r) <= tol).all(1).any() for r in test[W].astype(float).to_numpy()])
s.metrics["m3_shared_weather"] = {"places": same, "with_government_rows": int(gov.sum()), "grown_shared": int(grown[twin].sum()), "grown_not_shared": int(grown[~twin].sum()), "n_not_shared": int((~twin).sum())}
s.check("M3-LEK-02", L, "No test place shares its weather cell with training", "temperature, humidity and rainfall equal to a training row, at the stored precision", "0 shared: MODULE_NOTES.md says the weather cells were kept out of training", "documented claim", lambda: (same == 0, f"{same}/100 places have the weather of a training row ({int(gov.sum())} of a government row)", ("" if not same else "build_real_places.py filters weather cells for GBIF rows but not for government rows. ") + f"Score by group: {int(grown[twin].sum())}/{same} right with shared weather, {int(grown[~twin].sum())}/{int((~twin).sum())} = {grown[~twin].mean():.0%} without" if same else ""), "P01", "Medium")
s.check("M3-LEK-03", L, "No test record is in the training places", "GBIF record numbers", "0 shared", "documented claim", lambda: ((n := len(set(places.record.astype(str)) & set(test.record.astype(str)))) == 0, f"{n} shared"), "P01", "High")
dup, con = int(data.duplicated(FEATURES).sum()), int((data.groupby(FEATURES)["crop"].nunique() > 1).sum())
s.check("M3-DAT-01", D, "No repeated or contradictory dataset rows", "2,100 rows", "0 duplicates, 0 conflicts", "QA criterion", lambda: (dup == 0 and con == 0, f"{dup} duplicates, {con} conflicts"), "QA")
def reality():
    loc = [q for q in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"] if q["millet"] == "pearl_millet"]; r = data[data.crop == "pearl_millet"]
    lo, hi = r[W].min(), r[W].max(); inside = [all(lo[f] <= q[f] <= hi[f] for f in W) for q in loc]
    return all(inside), f"{sum(inside)}/{len(loc)} districts inside; dataset humidity {lo.Humidity:.0f}-{hi.Humidity:.0f}%, districts {min(q['Humidity'] for q in loc):.0f}-{max(q['Humidity'] for q in loc):.0f}%; dataset rain {lo.Rainfall:.0f}-{hi.Rainfall:.0f} mm, districts {min(q['Rainfall'] for q in loc)}-{max(q['Rainfall'] for q in loc)} mm"
s.check("M3-DAT-02", D, "Pearl millet rows cover the climate of the main bajra districts", "NASA POWER June-September of 5 Rajasthan districts vs dataset range", "all 5 districts inside the dataset's range", "external", reality, "S02, S17", "Medium")
def forensic():
    r = [np.abs(np.corrcoef(g[FEATURES].to_numpy(float).T)[np.triu_indices(7, 1)]).mean() for _, g in data.groupby("crop")]; n = data.crop.value_counts().unique().tolist()
    s.metrics["m3_dataset_forensics"] = {"rows_per_crop": n, "mean_abs_within_crop_correlation": round(float(np.mean(r)), 4)}
    return UNVERIFIED, f"exactly {n} rows per crop; mean |correlation| between inputs inside a crop {np.mean(r):.3f}", "Exactly equal class sizes are unusual for field records, but the file alone proves neither a real nor a generated origin. Project notes say the source is not recorded."
s.check("M3-DAT-03", D, "Dataset rows are real field records", "provenance and statistical signature of 2,100 rows", "a named, checkable source", "external", forensic, "P01")
s.save()
