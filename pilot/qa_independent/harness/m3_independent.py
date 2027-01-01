"""Module 3 against authorities the project never used: ICAR 2019, the government's ODOP list, NITI Aayog, TNAU and FAO.

The places, their inputs and the pass rule were frozen in evidence/new_places.json before any prediction was run.
"""
import json
import numpy as np, pandas as pd
from common import *
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s = Suite("m3_independent", "M3 Crop")
X = "Independent agronomic validation"
m = CropRecommendationModel()
nice = lambda c: c.replace("_millet", "").replace("_", " ")
train = pd.read_csv(M3 / "data/processed/real_places_v1.csv")
names = {str(d).casefold() for d in train.district.dropna()} | {"sukma"}      # Sukma was cut out of Dantewada, a training district, in 2012
W = ["Temperature", "Humidity", "Rainfall"]
new = json.loads((EVID / "new_places.json").read_text(encoding="utf-8"))["places"]
row = lambda p: {"N": None, "P": None, "K": None, **{f: p[f] for f in FEATURES[3:]}}

# ---------------------------------------------------------------- 23 places named by new sources
rec = []
for i, p in enumerate(new, 1):
    cell = bool((np.abs(train[W].to_numpy(float) - [p[f] for f in W]) <= [.0501, .0501, .501]).all(1).any())
    known = p["district"].casefold() in names or cell
    def one(p=p, known=known):
        r = list(m.predict_one(row(p))["probabilities"]); k = min(r.index(c) for c in p["accepted"]) + 1
        rec.append({"district": p["district"], "state": p["state"], "accepted": p["accepted"], "rank": k, "in_training": known, "top3": r[:3]})
        return k <= 3, f"{', '.join(map(nice, r[:3]))} (named millet at rank {k} of 7)", "district or its weather cell was in the training data" if known else "district not in the training data"
    s.check(f"M3-IND-{i:02d}", X, f"{p['district']}, {p['state']}: {' or '.join(map(nice, p['accepted']))} millet is recommended", row(p), f"{' or '.join(map(nice, p['accepted']))} in the top 3. {p['authority']}", "external", one, f"{p['source']}, S17, S18", "High")

def overall():
    hit = np.array([r["rank"] <= 3 for r in rec]); un = np.array([not r["in_training"] for r in rec]); k = len(rec)
    from itertools import combinations
    from math import comb
    chance = np.array([1 - comb(7 - len(r["accepted"]), 3) / comb(7, 3) for r in rec])
    sim = (np.random.default_rng(SEED).random((100000, k)) < chance).sum(1); pv = float((sim >= hit.sum()).mean())
    const = max(((sum(any(c in t for c in r["accepted"]) for r in rec), t) for t in combinations(MILLETS, 3)), key=lambda z: z[0])
    s.metrics["m3_new_places"] = {"n": k, "top3": int(hit.sum()), "top3_ci95": wilson(int(hit.sum()), k), "top1": sum(r["rank"] == 1 for r in rec), "unseen_n": int(un.sum()), "unseen_top3": int(hit[un].sum()), "unseen_ci95": wilson(int(hit[un].sum()), int(un.sum())),
                                  "chance": round(float(chance.sum()), 1), "p_against_chance": pv, "best_constant_top3": [const[0], [nice(c) for c in const[1]]], "rows": rec}
    return pv < .05, f"{hit.sum()}/{k}; {chance.sum():.1f} expected by chance, p {'< 0.001' if pv < .001 else f'= {pv:.3f}'}", f"Places outside the training data: {hit[un].sum()}/{un.sum()}. A fixed answer of {', '.join(nice(c) for c in const[1])} would get {const[0]}/{k}, because 17 of the 23 places are named for finger millet"
s.check("M3-IND-24", X, "All new places together: better than three random millets", "the 23 places above", "more hits than chance, p < 0.05", "external", overall, "S20, S21, S22, S23", "High")

# ---------------------------------------------------------------- FAO EcoCrop: optimum of each crop
E = json.loads((EVID / "fao_ecocrop.json").read_text(encoding="utf-8"))
for i, c in enumerate(MILLETS, 25):
    e = E[c]; mid = lambda a, b: round((e[a] + e[b]) / 2, 2)
    x = {"N": None, "P": None, "K": None, "pH": mid("PHOPMN", "PHOPMX"), "Temperature": mid("TOPMN", "TOPMX"), "Humidity": None, "Rainfall": mid("ROPMN", "ROPMX")}
    def best(x=x, c=c):
        r = list(m.predict_one(x)["probabilities"]); k = r.index(c) + 1
        return k <= 3, f"{', '.join(map(nice, r[:3]))} (rank {k} of 7)", ("The project used EcoCrop for little millet's range, so this one is not independent. " if c == "little_millet" else "") + "FAO gives yearly rain; the model takes June-September rain"
    s.check(f"M3-IND-{i}", X, f"FAO optimum for {nice(c)} millet leads to {nice(c)} millet", x, f"{nice(c)} in the top 3 at the middle of FAO's optimal temperature, rain and pH ({e['ScientificName']})", "external", best, "S25", "Medium")

# ---------------------------------------------------------------- FAO absolute limits: is the first choice possible at all?
LIM = {c: {"Temperature": (E[c]["TMIN"], E[c]["TMAX"]), "Rainfall": (0, E[c]["RMAX"]), "pH": (E[c]["PHMIN"], E[c]["PHMAX"])} for c in MILLETS}
j = E["barnyard_millet_japanese"]                       # both cultivated barnyard species: the wider limit counts
LIM["barnyard_millet"] = {"Temperature": (min(LIM["barnyard_millet"]["Temperature"][0], j["TMIN"]), max(LIM["barnyard_millet"]["Temperature"][1], j["TMAX"])), "Rainfall": (0, max(LIM["barnyard_millet"]["Rainfall"][1], j["RMAX"])), "pH": (min(LIM["barnyard_millet"]["pH"][0], j["PHMIN"]), max(LIM["barnyard_millet"]["pH"][1], j["PHMAX"]))}
def outside(crop, x):
    return [f for f, (lo, hi) in LIM[crop].items() if not lo <= x[f] <= hi]
test = pd.read_csv(M3 / "data/reference/real_test_places.csv")
def real():
    old = [p for p in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"] if p["millet"]]
    xs = [row(p) for p in [*test[FEATURES[3:]].to_dict("records"), *old, *new]]; bad = {}
    for x in xs:
        c = m.predict_one(x)["crop"]
        for f in outside(c, x): bad.setdefault(f"{nice(c)}: {f}", []).append(x[f])
    n_bad = sum(bool(outside(m.predict_one(x)["crop"], x)) for x in xs); s.metrics["m3_fao_limits_places"] = {"places": len(xs), "outside": n_bad, "why": {k: len(v) for k, v in bad.items()}}
    return n_bad <= .05 * len(xs), f"{len(xs) - n_bad}/{len(xs)} inside", "Outside: " + "; ".join(f"{k} {min(v):g}-{max(v):g} ({len(v)} places)" for k, v in sorted(bad.items(), key=lambda t: -len(t[1]))) if bad else ""
s.check("M3-IND-32", X, "First choice stays inside FAO's absolute limits at real places", "155 real places of all test sets", ">= 95% inside FAO's limits for temperature, pH and highest rain", "external", real, "S25", "High")
def grid():
    lo, hi = np.array([m.seen[f] for f in FEATURES[3:]]).T; Z = np.random.default_rng(SEED).uniform(lo, hi, (5000, 4))
    lab = m.session.run(None, {m._input: np.c_[np.full((5000, 3), np.nan), Z].astype(np.float32)})[0]; bad = {}; n_bad = 0
    for l, z in zip(lab, Z):
        o = outside(MILLETS[int(l)], dict(zip(FEATURES[3:], z))); n_bad += bool(o)
        for f in o: bad[f"{nice(MILLETS[int(l)])}: {f}"] = bad.get(f"{nice(MILLETS[int(l)])}: {f}", 0) + 1
    s.metrics["m3_fao_limits_grid"] = {"inputs": 5000, "outside": n_bad, "why": dict(sorted(bad.items(), key=lambda t: -t[1])[:8])}
    return n_bad <= 250, f"{n_bad / 50:.1f}% of answers are outside FAO's limits and carry no warning", "Most frequent: " + "; ".join(f"{k} {v}" for k, v in sorted(bad.items(), key=lambda t: -t[1])[:4])
s.check("M3-IND-33", X, "No unwarned advice for conditions FAO calls impossible for that crop", "5,000 random inputs inside the range the model calls normal", "<= 5% of first choices outside FAO's absolute limits", "external", grid, "S25", "Medium")

# ---------------------------------------------------------------- TNAU district lists
T = {"little_millet": "Dharmapuri Vellore Tiruvannamalai Erode Salem Namakkal Coimbatore Madurai Dindigul Theni Tirunelveli Thoothukudi",
     "foxtail_millet": "Dharmapuri Krishnagiri Vellore Tiruvannamalai Cuddalore Villupuram Salem Namakkal Erode Coimbatore Tiruchchirappalli Perambalur Karur Madurai Theni Tirunelveli Thoothukudi",
     "kodo_millet": "Vellore Tiruvannamalai Kanchipuram Tiruvallur Dharmapuri Krishnagiri Salem Namakkal Cuddalore Villupuram Tiruchchirappalli Perambalur Karur Thanjavur Tiruvarur Nagapattinam Madurai Dindigul Theni Ramanathapuram",
     "proso_millet": "Vellore Tiruvannamalai Salem Namakkal Dharmapuri Krishnagiri Madurai Dindigul Theni Tirunelveli Thoothukudi",
     "barnyard_millet": "Salem Namakkal Dharmapuri Krishnagiri Coimbatore Tiruchchirappalli Perambalur Karur Pudukottai Madurai Dindigul Theni Ramanathapuram Tirunelveli Thoothukudi"}
listed = lambda d: {"finger_millet", "pearl_millet"} | {c for c, v in T.items() if d in v.split()}   # ragi and cumbu: all districts of these places
def tnau():
    t = test[(test.state == "Tamil Nadu") & test.district.isin({d for v in T.values() for d in v.split()})]; hit = []; chance = []
    for _, p in t.iterrows():
        ok = listed(p.district); hit.append(len(ok & set(list(m.predict_one(row(p))["probabilities"])[:3]))); chance.append(len(ok))
    rng = np.random.default_rng(SEED); sim = np.array([[len(set(rng.choice(7, 3, replace=False)) & set(range(c))) for c in chance] for _ in range(4000)]).sum(1); k, n = sum(hit), 3 * len(t); pv = float((sim >= k).mean())
    s.metrics["m3_tnau_districts"] = {"places": len(t), "shown": n, "listed_by_tnau": k, "chance": round(float(sim.mean()), 1), "p": pv}
    return k / n >= .8 and pv < .05, f"{k}/{n} = {k / n:.0%} of the millets shown are on TNAU's list; {sim.mean():.0f} expected by chance, p {'< 0.001' if pv < .001 else f'= {pv:.3f}'}", "TNAU lists 3 to 7 millets per district; ragi and cumbu are listed almost everywhere"
s.check("M3-IND-34", X, "Tamil Nadu: the three millets shown are ones TNAU lists for the district", "held-out places in districts of TNAU's lists", ">= 80% of the millets shown are listed, and more than chance", "external", tnau, "S24", "High")
s.save()
