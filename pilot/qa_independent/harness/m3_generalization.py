"""Module 3: does the accuracy hold in states the model never saw, against a map lookup, and without its built-in answers?

Refits the project's own recipe in memory. train.main() and train.build_dataset() are never called: both write files.
"""
import json
import numpy as np, pandas as pd
from sklearn.model_selection import GroupKFold
from common import *
from module_03_crop_recommendation.src import train as T

s = Suite("m3_generalization", "M3 Crop")
G = "Generalization and baselines"
data = pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv"); X, y = data[FEATURES], data["crop"].to_numpy(dtype=object)
places = pd.read_csv(M3 / "data/processed/real_places_v1.csv"); test = pd.read_csv(M3 / "data/reference/real_test_places.csv")
claim = json.loads((M3 / "artifacts/schema.json").read_text(encoding="utf-8"))["metrics_holdout"]["unseen_districts_main_millet"]
gov = places[places.source == "government"].drop_duplicates("district_id").reset_index(drop=True)
group = lambda c: c.replace("_millet", "") if c in ("pearl_millet", "finger_millet") else "small"
nonpk = lambda d: d.assign(N=np.nan, P=np.nan, K=np.nan)[FEATURES]
fit = lambda pl, seed=SEED: T.make_pipeline().set_params(places=pl, random_state=seed).fit(X, y)

def lookup(tr, q, k=5):
    """The simplest rival: the commonest main millet among the k nearest training districts on the map."""
    t = tr[tr.source == "government"].drop_duplicates("district_id"); out = []
    for la, lo in q[["latitude", "longitude"]].to_numpy(float):
        d = np.hypot(t.latitude - la, (t.longitude - lo) * np.cos(np.radians(la))); out.append(t.main_group.to_numpy()[np.argsort(d.to_numpy())[:k]])
    return np.array([max(dict.fromkeys(o), key=list(o).count) for o in out])

def held_out(groups, folds=None):
    pred, near = np.empty(len(gov), object), np.empty(len(gov), object); g = np.asarray(groups)
    splits = [np.flatnonzero(g == v) for v in np.unique(g)] if folds is None else [te for _, te in GroupKFold(folds).split(gov, groups=g)]
    for te in splits:
        h = gov.iloc[te]; keep = places[~places.district_id.isin(set(h.district_id))]
        if folds is None: keep = keep[~keep.state.isin(set(h.state))]        # GBIF rows of the state leave as well
        pred[te], near[te] = [group(c) for c in fit(keep).predict(nonpk(h))], lookup(keep, h)
    truth = gov.main_group.to_numpy(); return pred == truth, near == truth, truth
state_ok, state_near, truth = held_out(gov.state); dist_ok, dist_near, _ = held_out(gov.district_id, 5); pearl = truth == "pearl"; n = len(gov)
rec = {g: round(float(state_ok[truth == g].mean()), 3) for g in ("pearl", "finger", "small")}
s.metrics["m3_unseen_states"] = {"districts": n, "states": int(gov.state.nunique()), "accuracy": round(float(state_ok.mean()), 4), "ci95": wilson(int(state_ok.sum()), n), "always_pearl": round(float(pearl.mean()), 4), "map_lookup": round(float(state_near.mean()), 4), "recall": rec,
                                 "unseen_districts": round(float(dist_ok.mean()), 4), "unseen_districts_ci95": wilson(int(dist_ok.sum()), n), "unseen_districts_map_lookup": round(float(dist_near.mean()), 4), "claimed_unseen_districts": claim}
def versus(a, b, na, nb, better=True):
    w, l, p = mcnemar(a, b); return (a.mean() > b.mean() and p < .05) if better else a.mean() >= b.mean(), f"{na} {a.mean():.1%}, {nb} {b.mean():.1%}; only the first right {w}, only the second right {l}, McNemar p = {p:.3g}"
s.check("M3-GEN-01", G, "Whole states never seen: better than always answering pearl millet", f"{n} districts, one state left out at a time ({gov.state.nunique()} states)", "more districts right, p < 0.05", "QA criterion", lambda: versus(state_ok, pearl, "model", "always pearl"), "QA", "High")
s.check("M3-GEN-02", G, "The accuracy published for new districts (82%) also holds for whole states never seen", f"published {claim:.1%}, measured on random districts (reproduced in M3-ACC-20)", f">= {claim - .1:.0%} (10 points of tolerance)", "QA criterion", lambda: (state_ok.mean() >= claim - .1, f"{state_ok.mean():.1%} (95% CI {wilson(int(state_ok.sum()), n)[0]:.0%}-{wilson(int(state_ok.sum()), n)[1]:.0%})", "Random districts leave neighbours with nearly the same weather in the training data, so 82% describes gaps inside known states, not new states"), "P01", "High")
s.check("M3-GEN-03", G, "Whole states never seen: every group is found", "recall of pearl, finger and small millets", "every recall >= 0.50", "QA criterion", lambda: (min(rec.values()) >= .5, rec), "QA", "High")
s.check("M3-GEN-04", G, "Unseen districts: at least as good as a map lookup", "same 5 folds; rival: commonest main millet of the 5 nearest training districts", "model >= lookup", "QA criterion", lambda: (*versus(dist_ok, dist_near, "model", "map lookup", False), "The lookup uses only latitude and longitude, no soil and no weather"), "QA", "Medium")

def seeds():
    base = fit(places).predict_proba(nonpk(test)).argmax(1); same = [float((fit(places, sd).predict_proba(nonpk(test)).argmax(1) == base).mean()) for sd in (1, 2, 3)]
    s.metrics["m3_seed_stability"] = same; return min(same) >= .9, f"first choice unchanged at {', '.join(f'{v:.0%}' for v in same)} of 100 places"
s.check("M3-GEN-05", G, "Retraining with another random seed gives the same advice", "seeds 1, 2, 3 on the 100 test places", "first choice unchanged at >= 90%", "QA criterion", seeds, "QA")
def circular():
    c = pd.read_csv(M3 / "data/google_test_cases.csv"); f = fit(places)
    score = lambda: int(sum(p in str(ok).split(";") or p == g for p, ok, g in zip(f.predict(c[FEATURES]), c.crops_in_published_range, c.google_crop)))
    a = score(); f.MISFIT = 1.0; b = score(); f.OFFICIAL_VOTE = 0.0; d = score(); s.metrics["m3_published_cases"] = {"cases": len(c), "shipped": a, "without_range_rule": b, "without_range_and_dose_rules": d}
    return b >= a - 2, f"{a}/{len(c)} with the built-in ranges, {b}/{len(c)} without them", "The model multiplies crops outside the published ranges by 0.3, and the cases are judged by the same ranges. MODULE_NOTES.md says so too"
s.check("M3-GEN-06", G, "The 33 of 34 published cases do not depend on the answers being built in", "34 cases with the range rule on and off", "at most 2 cases fewer without the rule", "QA criterion", circular, "P01", "Medium")
s.save()
