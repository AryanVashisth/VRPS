"""Agronomic validation against ICAR, FAO, peer-reviewed and government sources. All evidence was frozen in evidence/
before any prediction was run; the pass rules below were written at the same time."""
from common import *
import numpy as np, pandas as pd
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s, m = Suite("external"), CropRecommendationModel()
REQ, R = evidence("requirements.json"), m.ranges
CR, CD, CT, CN = "Crop requirements against authorities", "Fertilizer doses against ICAR", "ICAR field trials", "Districts named by authorities"
UNIT = {"Temperature": "C", "pH": "", "Rainfall": "mm"}
iv = lambda v: f"{v[0] if v[0] is not None else '...'}-{v[1] if v[1] is not None else '...'}"
def share(a, b):
    """Share of interval a that lies inside b (a point counts as 0 or 1); an open end of b has no limit."""
    lo, hi = -1e9 if b[0] is None else b[0], 1e9 if b[1] is None else b[1]
    return float(lo <= a[0] <= hi) if a[0] == a[1] else max(0.0, min(a[1], hi) - max(a[0], lo)) / (a[1] - a[0])

# ---------------------------------------------------------------- published ranges stored in the app
# Rule A: an authority supports the app when at least half of its optimum lies inside the app's range (a farmer with
#         the authority's best conditions is told that the crop fits).
# Rule B: an authority supports the app when at least half of the app's range lies inside what the authority tolerates.
# All authorities support: PASS. None does: FAIL. They disagree with each other, or none gives a figure: UNVERIFIED.
i = 0
def judge(votes):
    txt = "; ".join(f"{a} {iv(v)}: {p:.0%}" for a, v, p in votes)
    if not votes: return UNVERIFIED, "no authority read gives a figure"
    ok = [p >= .5 for *_, p in votes]
    return (True if all(ok) else False if not any(ok) else UNVERIFIED), txt, "" if all(ok) or not any(ok) else "The authorities disagree with each other."
for rule, key, title in (("A", "optimum", "covers the best conditions"), ("B", "tolerated", "stays inside what the crop stands")):
    for c in MILLETS:
        for f in ("Temperature", "pH", "Rainfall"):
            i += 1
            v = [(a, q[c][f][key], share(q[c][f][key], R[c][f]) if rule == "A" else share(R[c][f], q[c][f][key])) for a, q in REQ.items() if f in q.get(c, {}) and q[c][f][key]]
            s.check(f"REQ-{i:02d}", CR, f"{nice(c)}, {f.lower() if f != 'pH' else f}: the app's range {title}", f"app {iv(R[c][f])} {UNIT[f]}".strip(), "at least half covered, for every authority", f"rule {rule}", lambda v=v: judge(v), ", ".join(a for a, *_ in v) or "none", "High" if rule == "A" else "Medium")
s.check("REQ-43", CR, "Humidity ranges of the 7 millets", {c: iv(R[c]["Humidity"]) for c in MILLETS}, "a published figure", "train.py says humidity has no published figure and was set from climate descriptions", lambda: (UNVERIFIED, "no authority read gives a humidity range", "Humidity decides which millets fit looked-up values, without a published basis."))

# ---------------------------------------------------------------- best conditions of each authority, typed as looked-up values
k = 0
for a, q in REQ.items():
    if a == "ICAR-2020": continue  # fewer than two figures per millet
    for c in MILLETS:
        v = {f: round(sum(q[c][f]["optimum"]) / 2, 2) for f in ("Temperature", "pH", "Rainfall") if c in q and f in q[c] and q[c][f]["optimum"]}
        if len(v) < 2: continue
        k += 1
        def opt(c=c, v=v):
            o = m.predict_one({**{f: None for f in FEATURES}, **v, "value_source": "guide"}); cards = names(o)
            return c in on_page(o), {"cards": cards, "close": names(o, "near_range")}, "" if c in cards else ("named as close only" if c in on_page(o) else "")
        s.check(f"OPT-{k:02d}", CR, f"Best conditions of {nice(c)} by {a}, entered as looked-up values: the page names it", v, c, "middle of the authority's optimum; humidity and N, P, K left empty", opt, a, "High")

# ---------------------------------------------------------------- doses
D = pd.read_csv(M3 / "data/reference/millet_recommended_dose.csv")
for j, c in enumerate(MILLETS, 1):
    def dose(c=c):
        d = D[D.crop == c]; inside = lambda col, f: ((d[col] >= R[c][f][0]) & (d[col] <= R[c][f][1]))
        a = inside("N", "N") & inside("P2O5", "P") & inside("K2O", "K")
        return a.mean() >= .5, f"{int(a.sum())} of {len(d)} ICAR doses fit; N {int(inside('N', 'N').sum())}, P {int(inside('P2O5', 'P').sum())}, K {int(inside('K2O', 'K').sum())}", "ICAR's tables give K2O 0 in " + str(int((d.K2O == 0).sum())) + f" of {len(d)} doses; the app asks for at least {R[c]['K'][0]}"
    s.check(f"DOS-{j:02d}", CD, f"{nice(c)}: ICAR's recommended doses fit the app's N-P-K range", {x: iv(R[c][x]) for x in "NPK"}, "at least half of the doses", "ICAR GAP manual 2025, tables 9, 22, 26, 28, 30 and text", dose, "ICAR-2025", "High")
    def ask(c=c):
        d, r = D[D.crop == c], []
        mid = {f: sum(R[c][f]) / 2 for f in ("pH", "Temperature", "Humidity", "Rainfall")}
        for w in d.itertuples(): r.append(c in names(m.predict_one({**mid, "N": w.N, "P": w.P2O5, "K": w.K2O, "value_source": "guide"})))
        return sum(r) / len(r) >= .9, f"on the cards for {sum(r)} of {len(r)} doses"
    s.check(f"DOS-{j + 7:02d}", CD, f"{nice(c)}: a farmer who looks up ICAR's dose still gets this millet", "ICAR dose, other inputs in the middle of the app's range", "on the cards for at least 90% of the doses", "QA threshold", ask, "ICAR-2025", "High")

# ---------------------------------------------------------------- ICAR trials: never used to train or tune the application
W = pd.read_csv(EVID / "icar_trials.csv"); W = W[W.rejected_by_icar != "yes"].copy()
TR = pd.read_csv(M3 / "data/processed/real_places_v1.csv")
def near_km(la, lo):
    a, b = np.radians(TR[["latitude", "longitude"]].to_numpy()), np.radians([la, lo])
    return float((6371 * 2 * np.arcsin(np.sqrt(np.sin((a[:, 0] - b[0]) / 2) ** 2 + np.cos(a[:, 0]) * np.cos(b[0]) * np.sin((a[:, 1] - b[1]) / 2) ** 2))).min())
PL = ["pH", "Temperature", "Humidity", "Rainfall"]; EMPTY = {"N": None, "P": None, "K": None}
j = 0; C = []
for (cen, st), d in W.groupby(["centre", "state"]):
    j += 1; crops = sorted(d.crop.unique()); v = {f: round(float(d.drop_duplicates(["year"])[f].mean()), 2) for f in PL}; o = m.predict_one({**EMPTY, **v}); rank = list(o["probabilities"])
    C.append({"centre": cen, "state": st, "crops": crops, "n": len(crops), "top1": rank[0] in crops, "top2": bool(set(rank[:2]) & set(crops)), "top3": bool(set(rank[:3]) & set(crops)), "rank": rank, "km": near_km(d.latitude.iloc[0], d.longitude.iloc[0]), **v})
    s.check(f"TRI-{j:02d}", CT, f"{cen}, {st}: the page shows a millet that ICAR grew there", v, "one of: " + ", ".join(nice(c) for c in crops), "a trial harvest accepted by ICAR shows that the millet grows there", lambda o=o, crops=crops, rank=rank: (bool(set(rank[:3]) & set(crops)), ", ".join(nice(c) for c in rank[:3]), "only as the third, small line" if not set(rank[:2]) & set(crops) and rank[2] in crops else ""), "AICRP-PM" if crops == ["pearl_millet"] else "AICRP-SM")
C = pd.DataFrame(C); one = C[C.n == 1]
chance = lambda n, q: 1 - math.comb(7 - n, q) / math.comb(7, q)
met = {"centres": len(C), "single_crop_centres": len(one)}
for q in (1, 2, 3): met[f"top{q}"] = int(C[f"top{q}"].sum()); met[f"top{q}_chance"] = float(np.mean([chance(n, q) for n in C.n])); met[f"top{q}_ci"] = wilson(met[f"top{q}"], len(C))
met["always_pearl_top1"] = int(C.crops.map(lambda c: "pearl_millet" in c).sum()); met["always_pearl_finger_top2"] = int(C.crops.map(lambda c: bool({"pearl_millet", "finger_millet"} & set(c))).sum())
far = C[C.km > 50]; met["over_50km_from_training"] = {"centres": len(far), "top1": int(far.top1.sum()), "top2": int(far.top2.sum())}
s.metrics["icar_centres"] = met
T = len(C)
s.check("TRI-A1", CT, "All centres together: the first millet was grown there by ICAR", f"{T} centres", f"better than always answering pearl millet ({met['always_pearl_top1']})", "QA", lambda: (met["top1"] > met["always_pearl_top1"], f"{met['top1']} of {T} ({met['top1'] / T:.0%}); chance {met['top1_chance']:.0%}"), "AICRP-SM", "High")
s.check("TRI-A2", CT, "All centres together: one of the 2 on the cards was grown there", f"{T} centres", f"better than always answering pearl and finger millet ({met['always_pearl_finger_top2']})", "QA", lambda: (met["top2"] > met["always_pearl_finger_top2"], f"{met['top2']} of {T} ({met['top2'] / T:.0%}); chance {met['top2_chance']:.0%}"), "AICRP-SM", "High")
# row by row: the trialled millet itself
K = W[W[["N", "P", "K"]].notna().all(axis=1)]
def score(d, npk):
    r = [list(m.predict_one({**(({x: float(w[x]) for x in "NPK"}) if npk else EMPTY), **{f: float(w[f]) for f in PL}})["probabilities"]).index(w.crop) + 1 for _, w in d.iterrows()]; r = np.array(r)
    return {"n": len(r), "top1": float((r <= 1).mean()), "top2": float((r <= 2).mean()), "top3": float((r <= 3).mean())}, r
ro, rk = score(K, False); rn, rk2 = score(K, True)
s.metrics["icar_rows"] = {"without_npk": ro, "with_npk": rn, "by_crop_top2": {c: [int((rk[(K.crop == c).to_numpy()] <= 2).sum()), int((K.crop == c).sum())] for c in MILLETS}, "always_pearl": float((K.crop == "pearl_millet").mean())}
base = s.metrics["icar_rows"]["always_pearl"]
s.check("TRI-B1", CT, "Each trial: the trialled millet comes first (no N, P, K)", f"{len(K)} trial rows", f"better than always answering pearl millet ({base:.1%})", "QA", lambda: (ro["top1"] > base, f"{ro['top1']:.1%}; top 2 {ro['top2']:.1%}, top 3 {ro['top3']:.1%}", "Most centres grow several millets in the same field, so a single right answer does not exist."), "AICRP-SM", "High")
s.check("TRI-B2", CT, "Each trial: the same with the fertilizer dose", f"{len(K)} trial rows", "at least 91.9%, the accuracy the dashboard reports", "documented claim, applied to outside data", lambda: (rn["top1"] >= .919, f"{rn['top1']:.1%}; top 2 {rn['top2']:.1%}, top 3 {rn['top3']:.1%}", "For small millets the dose follows from the millet, so even this figure is helped by the answer."), "AICRP-SM", "High")
# where several millets stood side by side: does the order follow the harvest?
best = []
for (cen, yr), d in K.groupby(["centre", "year"]):
    h = d.groupby("crop").grain_yield_kg_ha.mean()
    if len(h) < 2: continue
    v = {f: float(d[f].iloc[0]) for f in PL}; rank = [c for c in m.predict_one({**EMPTY, **v})["probabilities"] if c in h.index]
    best.append({"cen": cen, "first": rank[0] == h.idxmax(), "two": h.idxmax() in rank[:2], "chance": 1 / len(h), "gain": h[rank[0]] / h.mean(), "finger": h.idxmax() == "finger_millet", "fgain": (h.get("finger_millet", h.mean())) / h.mean()})
Bd = pd.DataFrame(best); s.metrics["side_by_side"] = {"n": len(Bd), "centres": int(Bd.cen.nunique()), "best_first": int(Bd["first"].sum()), "best_in_two": int(Bd.two.sum()), "chance": float(Bd.chance.mean()), "always_finger": int(Bd.finger.sum()), "yield_of_first_vs_mean": float(Bd.gain.mean()), "yield_finger_vs_mean": float(Bd.fgain.mean())}
s.check("TRI-C1", CT, "Side by side trials: the model's favourite of the millets grown there yielded most", f"{len(Bd)} centre-years with 2 to 6 millets", f"more often than chance ({Bd.chance.mean():.0%})", "QA", lambda: (Bd["first"].mean() > Bd.chance.mean(), f"{int(Bd['first'].sum())} of {len(Bd)} ({Bd['first'].mean():.0%})"), "AICRP-SM")
s.check("TRI-C2", CT, "Side by side trials: better than always choosing finger millet", f"{len(Bd)} centre-years", f"more than {int(Bd.finger.sum())}", "QA", lambda: (Bd["first"].sum() > Bd.finger.sum(), f"{int(Bd['first'].sum())} against {int(Bd.finger.sum())}", "The model ranks suitability, not yield. It should not be presented as the most productive millet."), "AICRP-SM", "Low")

# ---------------------------------------------------------------- districts that authorities name
j = 0; tot = []
for p in evidence("named_districts.json"):
    j += 1; o = m.predict_one({**EMPTY, **{f: p[f] for f in PL}}); rank = list(o["probabilities"]); G = f"{p['Temperature']} C, {p['Humidity']}%, {p['Rainfall']} mm, pH {p['pH']}"
    if not p["accepted"]:
        s.check(f"DIS-{j:02d}", CN, f"{p['district']}, {p['state']}: says that the place is unusual for millets", G, "a warning", p["authority"], lambda o=o: (bool(o["warnings"]), o["warnings"]), p["source"], "High"); continue
    if p["level"] == "district": tot.append((bool(set(rank[:1]) & set(p["accepted"])), bool(set(rank[:2]) & set(p["accepted"])), bool(set(rank[:3]) & set(p["accepted"])), len(p["accepted"])))
    def dis(p=p, rank=rank):
        ok = bool(set(rank[:3]) & set(p["accepted"])); weak = p["level"] != "district"
        return (UNVERIFIED if weak else ok), ", ".join(nice(c) for c in rank[:3]), ("State-level evidence only; the millet is " + ("" if ok else "not ") + "shown." if weak else "only as the third, small line" if ok and not set(rank[:2]) & set(p["accepted"]) else "")
    s.check(f"DIS-{j:02d}", CN, f"{p['district']}, {p['state']}: the page shows {' or '.join(nice(c) for c in p['accepted'])}", G, " or ".join(nice(c) for c in p["accepted"]), p["authority"], dis, p["source"])
t = np.array([x[:3] for x in tot]); ch2 = float(np.mean([chance(x[3], 2) for x in tot]))
s.metrics["named_districts"] = {"n": len(t), "top1": int(t[:, 0].sum()), "top2": int(t[:, 1].sum()), "top3": int(t[:, 2].sum()), "top2_chance": ch2, "top2_ci": wilson(int(t[:, 1].sum()), len(t))}
s.check("DIS-A1", CN, "All named districts together: the millet is on one of the 2 cards", f"{len(t)} districts", f"better than chance ({ch2:.0%}), p < 0.05", "QA", lambda: (binom_tail(int(t[:, 1].sum()), len(t), ch2) < .05, f"{int(t[:, 1].sum())} of {len(t)} ({t[:, 1].mean():.0%}); first {int(t[:, 0].sum())}, top 3 {int(t[:, 2].sum())}"), "ICAR-2025", "High")
def fao():
    bad = n = 0; ex = []
    for _, w in pd.concat([W[PL], pd.read_csv(M3 / "data/reference/real_test_places.csv")[PL]]).iterrows():
        o = m.predict_one({**EMPTY, **w.to_dict()}); q = REQ["FAO-ECOCROP"][o["crop"]]; n += 1
        x = [f for f in ("Temperature", "pH", "Rainfall") if not q[f]["tolerated"][0] <= w[f] <= q[f]["tolerated"][1]]
        if x and not o["warnings"]: bad += 1; ex.append((o["crop"], {f: round(float(w[f]), 1) for f in x}))
    return bad / n <= .05, f"{bad} of {n} first answers outside FAO's absolute limits without a warning", str(ex[:3])
s.check("DIS-A2", CN, "The first millet stays inside FAO's absolute limits, or a warning is shown", "ICAR trial rows and 100 test places", "at most 5% outside without a warning", "QA threshold", fao, "FAO-ECOCROP")
s.check("DIS-A3", CN, "Advice for the rabi and summer seasons", "a field sown in October or February", "a source-backed check", "the model was trained on June-September weather only", lambda: (UNVERIFIED, "the model has no season input and does not say that it covers kharif only in its answer"), "ICAR-2025", "High")
s.save()
