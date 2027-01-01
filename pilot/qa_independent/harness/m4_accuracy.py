"""Module 4: independent re-measurement of the published accuracy claims, and how well the model copies its rule."""
import json
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from common import *
from module_04_fertilizer_recommendation.src import train as T   # recipe and loaders only; main() is never called
from module_04_fertilizer_recommendation.src.infer import FertilizerModel

s = Suite("m4_accuracy", "M4 Fertilizer")
A, D = "Prediction accuracy", "Dataset quality"
m = FertilizerModel(); TB = T.dose_table(); GR = {n: (f["N"], f["P2O5"], f["K2O"]) for n, f in TB["fertilizers"].items()}
claim = json.loads((M4 / "artifacts/schema.json").read_text(encoding="utf-8"))["metrics"]
df, notes = T.load_clean(); pts = T.distinct_needs(df); y = pts[T.TARGET].to_numpy(); names = sorted(set(y)); lab = np.array([m.labels[i] for i in range(7)])
def onnx(n, p, k):
    z = len(n); f = lambda v: np.asarray(v, np.float32).reshape(-1, 1); t = np.full((z, 1), "x", dtype=object)
    l, q = m.session.run(None, {"Temperature": f(np.zeros(z)), "Humidity": f(np.zeros(z)), "Moisture": f(np.zeros(z)), "Nitrogen": f(n), "Potassium": f(k), "Phosphorous": f(p), "Soil_Type": t, "Crop_Type": t}); return lab[l.reshape(-1)], q
rule = lambda n, p, k: [closest(v, GR) for v in zip(n, p, k)]

oof = cross_val_predict(T.make_pipeline(), pts, y, cv=StratifiedKFold(5, shuffle=True, random_state=SEED)); a = accuracy_score(y, oof)
s.metrics["m4_cv5"] = {"rows": len(y), "accuracy": round(a, 4), "macro_f1": round(f1_score(y, oof, average="macro"), 4), "claimed": claim["cv5_accuracy_mean"], "labels": names, "confusion": confusion_matrix(y, oof, labels=names).tolist()}
s.check("M4-ACC-01", A, "5-fold cross-validation claim is reproducible", f"{len(y)} different N-P-K values", f"{claim['cv5_accuracy_mean']:.4f} +/- 0.005", "documented claim", lambda: (abs(a - claim["cv5_accuracy_mean"]) <= .005, round(a, 4)), "P01", "High")
def hold():
    tr, te = train_test_split(pts, test_size=.2, stratify=y, random_state=SEED); v = accuracy_score(te[T.TARGET], T.make_pipeline().fit(tr, tr[T.TARGET]).predict(te)); s.metrics["m4_holdout"] = round(v, 4); return abs(v - claim["holdout_accuracy"]) <= .005, f"{v:.4f} on {len(te)} rows"
s.check("M4-ACC-02", A, "Holdout claim is reproducible", "20% of the different values", f"{claim['holdout_accuracy']:.4f} +/- 0.005", "documented claim", hold, "P01", "High")
pub = T.load_public(); pl, _ = onnx(pub.Nitrogen, pub.Phosphorous, pub.Potassium); pr = int((pl == pub[T.TARGET]).sum()); s.metrics["m4_public_table"] = [pr, len(pub)]
s.check("M4-ACC-03", A, "Public fertilizer table, never trained on (claim)", f"{len(pub)} rows of fertilizer_prediction.csv, shipped ONNX", "97/99", "documented claim", lambda: (pr >= 97, f"{pr}/{len(pub)}"), "P01", "High")
R = rule(pts.Nitrogen, pts.Phosphorous, pts.Potassium); ex = sum(l in r for l, r in zip(y, R))
s.check("M4-ACC-04", A, "Dataset labels follow the closest-proportion rule (claim)", f"{len(y)} different values, own implementation of the rule", "all rows", "documented claim", lambda: (ex == len(y), f"{ex}/{len(y)}", "The label carries no agronomic information beyond this formula"), "P01")
rng = np.random.default_rng(SEED); N, P, K = rng.uniform(1, 150, 20000), rng.uniform(0, 100, 20000), rng.uniform(0, 100, 20000); rl, _ = onnx(N, P, K); ok = np.array([l in r for l, r in zip(rl, rule(N, P, K))]); s.metrics["m4_random_needs"] = round(float(ok.mean()), 4)
cosine = lambda v, g: float(np.dot(v, GR[g]) / np.linalg.norm(GR[g]) / np.linalg.norm(v))
gap = lambda v, got: max(cosine(v, g) for g in GR) - cosine(v, got)
miss = [gap(v, l) for v, l, o in zip(zip(N, P, K), rl, ok) if not o]; tie = float(np.mean(np.array(miss) < .01)) if miss else 1.0; s.metrics["m4_random_misses_near_tie"] = round(tie, 3)
s.check("M4-ACC-05", A, "Model follows the rule on needs it never saw, over the whole allowed range", "20,000 random needs up to 150-100-100", ">= 97% equal the closest product", "QA criterion", lambda: (ok.mean() >= .97, f"{ok.mean():.2%}", f"{tie:.0%} of the misses are near-ties (similarity within 0.01 of the best product)"), "QA", "Low")
dose = pd.read_csv(M3 / "data/reference/millet_recommended_dose.csv"); dl, dq = onnx(dose.N, dose.P2O5, dose.K2O); dr = rule(dose.N, dose.P2O5, dose.K2O); do = [l in r for l, r in zip(dl, dr)]
wrong = [f"{c} {st}: {int(n)}-{int(p)}-{int(k)} gave {l}, closest {'/'.join(sorted(r))}" for c, st, n, p, k, l, r, g in zip(dose.crop, dose.state, dose.N, dose.P2O5, dose.K2O, dl, dr, do) if not g]; s.metrics["m4_icar_doses"] = [int(sum(do)), len(do)]
s.check("M4-ACC-06", A, "Model follows its rule on every ICAR-IIMR state dose", f"{len(dose)} published N-P2O5-K2O doses (manual tables 9, 22, 26, 28, 30)", "all rows", "external", lambda: (all(do), f"{sum(do)}/{len(do)}", "; ".join(wrong[:4])), "S01", "Low")
s.check("M4-DAT-01", D, "Repeated rows are counted correctly (claim)", "14,000 rows", {"rows": 14000, "different N-P-K": 3583}, "documented claim", lambda: (len(df) == 14000 and len(pts) == 3583, {"rows": len(df), "different N-P-K": len(pts)}), "P01", "Low")
mx = df[["Nitrogen", "Phosphorous", "Potassium"]].max(); cov = ((dose.N <= mx.Nitrogen) & (dose.P2O5 <= mx.Phosphorous) & (dose.K2O <= mx.Potassium)).mean()
s.check("M4-DAT-02", D, "Training needs cover the doses ICAR recommends", "largest training values vs 51 ICAR doses", ">= 90% of ICAR doses inside the training range", "external", lambda: (cov >= .9, f"{cov:.0%} inside; training maximum {mx.Nitrogen:.0f}-{mx.Phosphorous:.0f}-{mx.Potassium:.0f}, largest ICAR dose {dose.N.max()}-{dose.P2O5.max()}-{dose.K2O.max()}", "The model compares proportions, so a need above the training range still gets the closest product (M4-ACC-05, M4-ACC-06)"), "S01", "Low")
s.check("M4-DAT-03", D, "Dataset labels come from a real source (trial, soil laboratory or expert)", "provenance of millet_fertilizer_dataset_clean.csv", "a named, checkable source", "external", lambda: (UNVERIFIED, "no source recorded; project notes say the data is probably generated"), "P01")
s.check("M4-DAT-04", D, "Choosing one product by N-P-K proportion is a published fertilizer method", "search of ICAR, TNAU and state guidance", "an authority that describes this rule", "external", lambda: (UNVERIFIED, "no authority found; ICAR and TNAU give nutrient doses in kg/ha, not one product by proportion"), "S01, S05")
s.save()
