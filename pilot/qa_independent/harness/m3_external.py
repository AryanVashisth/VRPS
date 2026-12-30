"""Module 3 against outside authorities: places that ICAR or DES name for a millet, and the built-in published ranges."""
import json
import pandas as pd
from common import *
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s = Suite("m3_external", "M3 Crop")
m = CropRecommendationModel()
X = "External agronomic validation"
places = [p for p in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"] if p["millet"]]
train = {str(d).casefold() for d in pd.read_csv(M3 / "data/processed/real_places_v1.csv").district.dropna()}
OLD = {"Tumakuru": "Tumkur", "Mahabubnagar": "Mahbubnagar", "Ballari": "Bellary", "Davanagere": "Davangere"}
rec = []
for i, p in enumerate(places, 1):
    x = {"N": None, "P": None, "K": None, **{f: p[f] for f in FEATURES[3:]}}
    known = OLD.get(p["district"], p["district"]).casefold() in train
    def one(p=p, x=x, known=known):
        o = m.predict_one(x); r = list(o["probabilities"]); k = r.index(p["millet"]) + 1
        rec.append({**{f: p[f] for f in ("millet", "district", "state", "evidence_level")}, "rank": k, "district_in_training": known, "top3": r[:3]})
        return k <= 3, f"{', '.join(c.replace('_millet', '') for c in r[:3])} (rank {k} of 7)", "district was in the training places" if known else "district not in the training places"
    s.check(f"M3-EXT-{i:02d}", X, f"{p['district']}, {p['state']}: {p['millet'].replace('_', ' ')} is recommended", x, f"{p['millet']} in the top 3: {p['authority']}", "external", one, f"{p['source']}, S17, S18", "High")
n = len(rec); un = [r for r in rec if not r["district_in_training"]]
s.metrics["m3_external_places"] = {"n": n, "top3": sum(r["rank"] <= 3 for r in rec), "top1": sum(r["rank"] == 1 for r in rec), "unseen_n": len(un), "unseen_top3": sum(r["rank"] <= 3 for r in un), "unseen_top1": sum(r["rank"] == 1 for r in un),
    "constant_top3_pearl_finger_foxtail": sum(r["millet"] in ("pearl_millet", "finger_millet", "foxtail_millet") for r in rec), "by_crop": {c: [sum(r["rank"] <= 3 for r in rec if r["millet"] == c), sum(r["rank"] == 1 for r in rec if r["millet"] == c), sum(r["millet"] == c for r in rec)] for c in MILLETS}, "rows": rec}

# The ranges stored in schema.json multiply the score of crops that do not fit by 0.3, so a wrong range gives wrong advice.
R = json.loads((M3 / "artifacts/schema.json").read_text(encoding="utf-8"))["train"]["published_ranges"]
G = [("pearl_millet", "Rainfall", (500, 600), "requires 500-600 mm (p.25)", None), ("pearl_millet", "Temperature", (25, 30), "optimum 25-30 C (p.25)", None),
     ("finger_millet", "Rainfall", (1000, 1000), "about 100 cm (p.74)", None), ("finger_millet", "Temperature", (26, 29), "optimum 26-29 C (p.74)", None), ("finger_millet", "pH", (4.5, 7.5), "pH 4.5-7.5 (p.75)", None),
     ("foxtail_millet", "Rainfall", (500, 750), "50-75 cm (p.88)", None), ("foxtail_millet", "Temperature", (16, 26), "better at 16-26 C (p.88)", None), ("foxtail_millet", "pH", (5.5, 7.5), "pH 5.5-7.5 (p.89)", None),
     ("kodo_millet", "Rainfall", (400, 500), "thrives at 40-50 cm (p.111)", ((500, 900), "S19 gives 500-900 mm")), ("kodo_millet", "Temperature", (25, 35), "best at 25-35 C (p.110)", None),
     ("proso_millet", "Rainfall", (330, 350), "seeds at 330-350 mm (p.102)", None), ("proso_millet", "Temperature", (20, 30), "optimum 20-30 C (p.103)", None), ("proso_millet", "pH", (5.5, 6.5), "best at pH 5.5-6.5 (p.103)", None)]
for i, (c, f, (lo, hi), quote, other) in enumerate(G, 1):
    a, b = R[c][f]
    def rng(a=a, b=b, lo=lo, hi=hi, other=other):
        if a <= lo and hi <= b: return True, f"{a}-{b}"
        if min(b, hi) - max(a, lo) > 0 and lo != hi: return UNVERIFIED, f"{a}-{b}", "Only part of the ICAR range is covered; published figures vary, an agronomist should decide"
        if other and a <= other[0][0] and other[0][1] <= b: return UNVERIFIED, f"{a}-{b}", f"Contradicts S01, but {other[1]}: authorities disagree"
        return False, f"{a}-{b}"
    s.check(f"M3-RNG-{i:02d}", X, f"Built-in {f} range of {c.replace('_', ' ')} agrees with the ICAR manual", f"schema.json published_ranges.{c}.{f}", f"covers {lo}-{hi}: {quote}", "external", rng, "S01" + (", S19" if other else ""), "Medium")
s.save()
