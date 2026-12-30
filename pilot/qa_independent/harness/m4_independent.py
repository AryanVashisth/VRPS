"""Module 4 against authorities the project did not use (TNAU, soil laboratories, PIB), plus an independent recalculation.

`programme` below is written from the published rules, not copied from the application: soil level, need, product, kg,
top-ups and cost of a whole field are worked out twice and compared.
"""
import itertools, json, math, statistics
import numpy as np
from common import *
from module_04_fertilizer_recommendation.src.dose import calculate_dose
from module_04_fertilizer_recommendation.src.infer import FertilizerModel

s = Suite("m4_independent", "M4 Fertilizer")
X, W, R = "Independent agronomic validation", "End-to-end agronomic result", "Robustness"
T = json.loads((M4 / "artifacts/dose_table.json").read_text(encoding="utf-8")); NEED = T["crop_need_kg_per_ha"]; m = FertilizerModel()
ask = lambda c, n, p, k, unit="kg/ha": m.predict_one({"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Loamy", "Crop Type": c, "Nitrogen": n, "Phosphorous": p, "Potassium": k, "npk_unit": unit})

# ---------------------------------------------------------------- doses: a second authority
TNAU = {"Pearl Millet": [(70, 35, 35, "varieties"), (80, 40, 40, "hybrids")], "Sorghum": [(90, 45, 45, "irrigated")], "Finger Millet": [(60, 30, 30, "irrigated"), (40, 20, 20, "rainfed")],
        "Foxtail Millet": [(44, 22, 0, "N and P only")], "Kodo Millet": [(44, 22, 0, "N and P only")], "Little Millet": [(44, 22, 0, "N and P only")],
        "Proso Millet": [(44, 22, 0, "N and P only"), (60, 30, 20, "irrigated"), (30, 15, 10, "rainfed")], "Barnyard Millet": [(40, 30, 50, "")]}
f3 = lambda d: "-".join(f"{v:g}" for v in d[:3])
for i, (c, rows) in enumerate(TNAU.items(), 1):
    mine = tuple(NEED[c][k] for k in ("N", "P2O5", "K2O"))
    def tnau(c=c, rows=rows, mine=mine):
        off = [{k: f"{a:g} against {b:g}" for k, a, b in zip(("N", "P2O5", "K2O"), mine, r) if abs(a - b) > max(10, .25 * b)} for r in rows]; best = min(range(len(rows)), key=lambda j: len(off[j]))
        if not off[best]: return True, f"{f3(mine)}, near TNAU's {f3(rows[best])}"
        return UNVERIFIED, f"{f3(mine)}; differs from TNAU in {off[best]}", "Two authorities disagree: the dose table follows an ICAR dose (see the ICAR cases), TNAU publishes another"
    s.check(f"M4-IND-0{i}", X, f"{c}: usual dose against Tamil Nadu Agricultural University", f"dose table {f3(mine)}", "within 10 kg/ha (or 25%) of " + " or ".join(f"{f3(r)}{' (' + r[3] + ')' if r[3] else ''}" for r in rows), "external", tnau, "S26", "High")

# ---------------------------------------------------------------- potassium limits: oxide limits on an elemental reading
EL = {"TNAU chart": (110, 280), "Tamil Nadu soil lecture": (118, 280)}
def level(k, lim): return "Low" if k < lim[0] else "Medium" if k <= lim[1] else "High"
for i, ppm in ((9, 60), (10, 140)):
    want = {n: level(ppm * 2.24, l) for n, l in EL.items()}; right = next(iter(want.values()))
    def klim(ppm=ppm, right=right):
        o = {c: ask(c, 180, 8, ppm, "mg/kg") for c in ("Finger Millet", "Pearl Millet")}; g = o["Finger Millet"]["soil_levels"]["K"]
        return g == right, f"{g}; K2O need: finger {o['Finger Millet']['need_kg_per_ha']['K2O']:g}, pearl {o['Pearl Millet']['need_kg_per_ha']['K2O']:g} kg/ha", "The app's 140-336 is the K2O scale (UAS Bangalore 144-336, IJCS 129.6-336, J&K laboratory 136-337 kg K2O/ha), while a reading in mg/kg x 2.24 is elemental K. Its phosphorus limits 10-25 are on the elemental scale. Assumes the sensor reports K, as mg/kg soil tests do"
    s.check(f"M4-IND-{i:02d}", X, f"Sensor potassium of {ppm} mg/kg gets the level of the elemental scale", f"K {ppm} mg/kg = {ppm * 2.24:.0f} kg K/ha", f"{right} (elemental limits: {', '.join(f'{n} {l[0]}-{l[1]}' for n, l in EL.items())} kg K/ha)", "external", klim, "S04, S27, S09, S28, S29", "High")
s.check("M4-IND-11", X, "Phosphorus limits are on the elemental scale the reading uses", T["soil_test"]["limits_kg_per_ha"]["P"], "22.9-56 kg P2O5/ha x 0.4364 = 10.0-24.4 kg P/ha", "external", lambda: ((lambda l: abs(l[0] - 22.9 * .4364) < 1 and abs(l[1] - 56 * .4364) < 1)(T["soil_test"]["limits_kg_per_ha"]["P"]), T["soil_test"]["limits_kg_per_ha"]["P"]), "S09, S28", "High")
def kshare():
    # share of the sensor range where the two scales give another level, and what it does to a finger millet field
    r = np.arange(20, 201); diff = [x for x in r if level(x * 2.24, (118, 280)) != ask("Finger Millet", 180, 8, float(x), "mg/kg")["soil_levels"]["K"]]
    s.metrics["m4_k_scale"] = {"range_mg_per_kg": [20, 200], "readings_with_another_level": len(diff), "readings": len(r), "bands_mg_per_kg": [[int(min(b)), int(max(b))] for b in ([x for x in diff if x < 90], [x for x in diff if x >= 90]) if b]}
    return len(diff) <= .05 * len(r), f"{len(diff)}/{len(r)} readings get another level: {s.metrics['m4_k_scale']['bands_mg_per_kg']} mg/kg", "Each of them changes the potash dose by 25% of the usual dose, or adds or drops the potash top-up"
s.check("M4-IND-12", X, "How many sensor readings the potassium scale affects", "K 20 to 200 mg/kg in steps of 1", "<= 5% get a level other than on the elemental scale (118-280)", "external", kshare, "S04, S27", "High")

# ---------------------------------------------------------------- prices and grade
MOP = T["top_up_fertilizers"]["MOP"]
s.check("M4-IND-13", X, "Price of MOP (potash top-up)", f"Rs {MOP['price_per_bag']} per {MOP['bag_kg']} kg", "within 10% of Rs 1,710.54 (2025-26 average)", "external", lambda: (abs(MOP["price_per_bag"] / 1710.54 - 1) <= .1, MOP["price_per_bag"], "News report of a government reply"), "S31")
s.check("M4-IND-14", X, "Grade of MOP is the statutory one", "dose table MOP", "60% water-soluble K2O", "external", lambda: (MOP["K2O"] == 60 and not MOP.get("N") and not MOP.get("P2O5"), f"{MOP['K2O']}% K2O, grade {MOP['grade']}"), "S03", "High")

# ---------------------------------------------------------------- the whole advice, worked out twice
G = {n: (v["N"], v["P2O5"], v["K2O"]) for n, v in T["fertilizers"].items()}
half = lambda v: math.floor(v + .5)
def programme(c, soil, acres):
    f = [1.25 if v < lo else 1 if v < hi else .75 for v, (lo, hi) in zip(soil, ((280, 560), (10, 25), (140, 336)))]
    n, p, k = (NEED[c][x] * q for x, q in zip(("N", "P2O5", "K2O"), f))
    if NEED[c]["K2O"] == 0: k = T["k2o_when_soil_is_low"].get(c, 0) if f[2] == 1.25 else 0
    names = closest((n / 2, p, k), G); ha = acres * .4047; out = {}
    for g in names:
        a = G[g]; kg = n / .46 if g == "Urea" else p / (a[1] / 100); left = (n - kg * a[0] / 100, k - kg * a[2] / 100)
        out[g] = {"main": kg * ha, "Urea": left[0] / .46 * ha if round(n - left[0], 1) < .9 * n else 0, "MOP": left[1] / .60 * ha if round(k - left[1], 1) < .9 * k else 0}
    return out
rng = np.random.default_rng(SEED)
def twice():
    N = 5000; bad = []
    for _ in range(N):
        c = list(NEED)[rng.integers(8)]; soil = (rng.uniform(80, 800), rng.uniform(2, 60), rng.uniform(40, 700)); acres = float(rng.uniform(.5, 25)); want = programme(c, soil, acres)
        o = ask(c, *soil); d = calculate_dose(o["fertilizer"], c, acres, "acre", o["soil_levels"]); up = {t["fertilizer"]: t["total_kg"] for t in d["top_ups"]}; w = want.get(o["fertilizer"])
        cost = 0 if w is None else sum(w[a] / b["bag_kg"] * b["price_per_bag"] for a, b in (("main", T["fertilizers"][o["fertilizer"]]), ("Urea", T["fertilizers"]["Urea"]), ("MOP", MOP)))
        ok = w is not None and abs(d["total_kg"] - w["main"]) <= 1 and all(abs(up.get(x, 0) - w[x]) <= 1.01 for x in ("Urea", "MOP")) and abs(d["total_cost_inr"] - cost) <= 20 and sum(x["kg"] for x in d["splits"]) == d["total_kg"]
        if not ok: bad.append((c, [round(v) for v in soil], round(acres, 1), o["fertilizer"], d["total_kg"], up, d["total_cost_inr"], {k: {a: round(b, 1) for a, b in v.items()} for k, v in want.items()}))
    s.metrics["m4_recalculated"] = {"fields": N, "different": len(bad)}
    return not bad, f"{N - len(bad)}/{N} equal", f"first difference: {bad[0]}" if bad else ""
s.check("M4-IND-15", "Functional correctness", "Product, kilograms, top-ups and cost equal an independent recalculation", "5,000 random fields: crop, soil test in kg/ha, 0.5-25 acres", "same product, every kg within 1, cost within Rs 20", "specification", twice, "P01", "High")

# ---------------------------------------------------------------- robustness
def noise():
    same = 0; N = 2000
    for _ in range(N):
        c = list(NEED)[rng.integers(8)]; v = np.array([rng.uniform(100, 700), rng.uniform(3, 50), rng.uniform(60, 600)]); same += ask(c, *v)["fertilizer"] == ask(c, *(v * rng.uniform(.95, 1.05, 3)))["fertilizer"]
    s.metrics["m4_noise"] = {"soils": N, "same_product": same}; return same >= .9 * N, f"{same / N:.1%} keep the product"
s.check("M4-IND-16", R, "Normal laboratory error does not change the product", "2,000 random soil tests, each value moved by up to 5%", ">= 90% unchanged", "QA criterion", noise, "QA")
def dead():
    o = ask("Finger Millet", 180, 8, 0, "mg/kg"); told = any(k in o for k in ("warning", "warnings")); return told, {"fertilizer": o["fertilizer"], "soil_levels": o["soil_levels"], "warning": told}, "All three at 0 are refused, but one dead channel is read as a very poor soil and raises the dose by 25%. No soil has 0 available potassium"
s.check("M4-IND-17", R, "One dead sensor channel is refused or flagged", "sensor N 180, P 8, K 0 mg/kg", "an error or a warning", "QA criterion", dead, "QA", "Medium")
def poor():
    same = 0; N = 1000; ex = ""
    for _ in range(N):
        c = list(NEED)[rng.integers(8)]; v = rng.uniform(60, 150), rng.uniform(3, 30), rng.uniform(50, 100); a, b = ask(c, *v), ask(c, *v, "need"); eq = a["fertilizer"] == b["fertilizer"]; same += eq
        if not eq and not ex: ex = f"{c}, soil {v[0]:.0f}-{v[1]:.0f}-{v[2]:.0f}: {b['fertilizer']} instead of {a['fertilizer']}"
    s.metrics["m4_poor_soil_as_need"] = {"soils": N, "other_product": N - same}
    return N - same <= .1 * N, f"{N - same}/{N} get another product, no warning", f"The guard stops needs above 150-100-100 only, so the poorest soils pass as a need. 'What the crop needs' is the default unit. Example: {ex}"
s.check("M4-IND-18", R, "Soil test of a poor field entered with the default unit is noticed", "1,000 soils with N 60-150, P 3-30, K 50-100 kg/ha, sent as a need", "refused or flagged, or the same product (>= 90%)", "QA criterion", poor, "QA", "Medium")
def small():
    d = calculate_dose("DAP", "Pearl Millet", .01, "acre"); want = 30 / .46 * .4047 * .01; return abs(d["total_kg"] - want) <= .2 * want, f"{d['total_kg']} kg; the dose is {want:.2f} kg", "Every amount is rounded to whole kilograms with a minimum of 1 kg"
s.check("M4-IND-19", R, "Kitchen garden or trial plot gets the right amount", "DAP, pearl millet, 0.01 acre (40 m2)", "within 20% of 0.26 kg", "QA criterion", small, "QA", "Low")
def typed():
    o = ask("Sorghum", 60, 60, 60, "need"); d = calculate_dose(o["fertilizer"], "Sorghum", 1, "acre", o["soil_levels"]); return abs(d["supplies_kg_per_ha"]["P2O5"] - 60) <= 6, f"{o['fertilizer']}, {d['kg_per_acre']} kg/acre = {d['supplies_kg_per_ha']['P2O5']:g} kg P2O5/ha", "Documented: without a soil test the calculator uses the crop's usual dose. The product follows the typed need, the kilograms do not"
s.check("M4-IND-20", W, "Kilograms follow a need the user typed", "sorghum, need 60-60-60 kg/ha", "about 60 kg P2O5/ha", "QA criterion", typed, "P01", "Medium")
def urea():
    d = [calculate_dose("Urea", c, 1) for c in NEED]; return all(x["p_gap"] for x in d), f"{sum(x['p_gap'] for x in d)}/8 crops flagged", "The page then asks for a soil test. No kilograms of phosphate are named"
s.check("M4-IND-21", W, "Farmer is told that Urea alone leaves phosphorus out", "Urea for all 8 crops without a soil test", "p_gap set for every crop", "specification", urea, "P01", "High")
def dearer():
    price = {k: T["fertilizers"][k]["price_per_bag"] / T["fertilizers"][k]["bag_kg"] for k in ("DAP", "Urea")}; price["MOP"] = MOP["price_per_bag"] / MOP["bag_kg"]; r = []
    for c, so in itertools.product(NEED, itertools.product((200, 400, 700), (5, 15, 40), (100, 250, 500))):
        o = ask(c, *so); d = calculate_dose(o["fertilizer"], c, 10, "acre", o["soil_levels"]); w = d["need_kg_per_ha"]; dap = w["P2O5"] / .46; base = (dap * price["DAP"] + max(0, w["N"] - .18 * dap) / .46 * price["Urea"] + w["K2O"] / .60 * price["MOP"]) * 4.047; r.append((d["total_cost_inr"] / base - 1, c, so, o["fertilizer"]))
    med = statistics.median(x[0] for x in r); top = max(r); s.metrics["m4_cost_against_straights"] = {"cases": len(r), "median": round(med, 3), "largest": round(top[0], 3), "largest_case": top[1:], "share_over_25_percent": round(sum(x[0] > .25 for x in r) / len(r), 3)}
    return med <= .25, f"median {med:+.0%}, largest {top[0]:+.0%} ({top[1]}, soil {'-'.join(map(str, top[2]))}, {top[3]})", f"{sum(x[0] > .25 for x in r)} of {len(r)} programmes cost over 25% more than DAP, Urea and MOP for the same nutrients, at the app's own prices"
s.check("M4-IND-22", W, "The advised programme is not much dearer than DAP, Urea and MOP", "8 crops x 27 soils, same nutrients", "median at most 25% dearer", "QA criterion", dearer, "P01", "Medium")
s.save()
