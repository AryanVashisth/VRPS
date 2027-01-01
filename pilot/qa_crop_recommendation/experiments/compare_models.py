"""Would a 4-model average be better than the shipped model? Everything is fitted in memory; the application is only read.

    python qa_crop_recommendation/experiments/compare_models.py        (about a minute)

shipped    the project's recipe (module_03_crop_recommendation/src/train.py, v3.1)
average    mean of 4 models trained on the 2,100 dataset rows alone; without N, P, K the shipped recipe answers
candidate  candidate_train.py: 3 models on dataset and real places, and the 4 dataset models where the values look like
           the dataset. Not installed in the application.
Writes results/model_comparison.json and logs/model_comparison.log."""
import importlib.util, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
from common import *
import numpy as np, pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.svm import SVC

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
O, N = load("shipped_train", M3 / "src/train.py"), load("candidate_train", Path(__file__).with_name("candidate_train.py"))
for k in ("DATASET_CSV", "PLACES_CSV", "TEST_PLACES", "DOSES_CSV", "GOOGLE_CASES"): setattr(N, k, getattr(O, k))
C = np.array(MILLETS); D = pd.read_csv(O.DATASET_CSV); D = D[D.crop.isin(MILLETS)].drop_duplicates([*FEATURES, "crop"]).reset_index(drop=True); Y = D.crop.to_numpy(object)
FOUR = (O.make_baseline, lambda: make_pipeline(StandardScaler(), SVC(C=3, gamma=.1, probability=True, random_state=0)),
        lambda: make_pipeline(StandardScaler(), PolynomialFeatures(2), StandardScaler(), LogisticRegression(C=.3, max_iter=2000)), lambda: ExtraTreesClassifier(100, min_samples_leaf=2, n_jobs=3, random_state=0))
def answers(X, y, sets):
    old, new = O.make_pipeline().fit(X[FEATURES], y), N.make_pipeline().fit(X[FEATURES], y); four = [f().fit(X[FEATURES].to_numpy(), y) for f in FOUR]; out = []
    for Z in sets:
        Z = Z[FEATURES]; a = old.predict_proba(Z); b = a.copy(); u = old.npk_used(Z); b[u] = sum(m.predict_proba(Z[u].to_numpy()) for m in four) / 4; out.append({"shipped": a, "average": b, "candidate": new.predict_proba(Z)})
    return out, new
hit = lambda p, t, k: (np.argsort(-p, 1)[:, :k] == np.searchsorted(C, np.asarray(t).astype(str))[:, None]).any(1)

def dataset(seed):
    P = {n: np.zeros((len(D), 7)) for n in ("shipped", "average", "candidate")}
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(D, Y):
        for n, p in answers(D.iloc[tr], Y[tr], [D.iloc[te]])[0][0].items(): P[n][te] = p
    return {n: {f"top{k}": round(float(hit(p, Y, k).mean()), 4) for k in (1, 2, 3)} for n, p in P.items()}
def outside():
    T, G = pd.read_csv(O.TEST_PLACES), pd.read_csv(O.GOOGLE_CASES); W = pd.read_csv(EVID / "icar_trials.csv"); W = W[(W.rejected_by_icar != "yes") & W[["N", "P", "K"]].notna().all(axis=1)].reset_index(drop=True)
    (t, g, w), new = answers(D, Y, [T, G, W]); r = np.random.default_rng(SEED); out = {"n_icar": len(W), "icar_centres": int(W.centre.nunique()), "models": {}}
    for n in t:
        first, gf = C[t[n].argmax(1)], C[g[n].argmax(1)]
        out["models"][n] = {"grown_in_district": sum(a in b.split(";") for a, b in zip(first, T.grown_here)), **{f"places_top{k}": int(hit(t[n], T.recorded_crop, k).sum()) for k in (1, 2, 3)}, **{f"icar_top{k}": round(float(hit(w[n], W.crop, k).mean()), 4) for k in (1, 2, 3)},
                            "google_first": int((gf == G.google_crop).sum()), "google_fits": sum(a in str(b).split(";") for a, b in zip(gf, G.crops_in_published_range))}
        if n != "shipped":  # paired difference of the first answer on ICAR trials; whole centres are resampled
            a, b = hit(w["shipped"], W.crop, 1), hit(w[n], W.crop, 1); d = pd.Series(b.astype(int) - a.astype(int)).groupby(W.centre.to_numpy()).agg(["sum", "size"]).to_numpy(float); i = r.integers(0, len(d), (4000, len(d)))
            out["models"][n]["icar_change"] = {"gained": int((b & ~a).sum()), "lost": int((a & ~b).sum()), "ci95": np.percentile(d[i, 0].sum(1) / d[i, 1].sum(1), [2.5, 97.5]).round(3).tolist()}
    out["size_mb"] = {"shipped": round((M3 / "artifacts/crop_recommendation_v1.onnx").stat().st_size / 1e6, 1), "candidate": round(len(N.export_onnx(new).SerializeToString()) / 1e6, 1)}
    return out

if __name__ == "__main__":
    if len(sys.argv) > 1: print(json.dumps(outside() if sys.argv[1] == "outside" else dataset(int(sys.argv[1]))))
    else:
        env = {**os.environ, "OMP_NUM_THREADS": "3", "PYTHONWARNINGS": "ignore"}; jobs = {a: subprocess.Popen([sys.executable, "-B", __file__, a], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) for a in ("42", "1", "2", "outside")}; R = {}
        for a, p in jobs.items():
            o, err = p.communicate()
            if p.returncode: sys.exit(f"part {a} failed:\n{err[-2000:]}")
            R[a] = json.loads(o.strip().splitlines()[-1])
        res = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "dataset_5_fold": {a: R[a] for a in ("42", "1", "2")}, **R["outside"]}; t = json.dumps(res, indent=1)
        (OUT / "results/model_comparison.json").write_text(t, encoding="utf-8"); (LOGS / "model_comparison.log").write_text(t + "\n", encoding="utf-8"); print(t)
