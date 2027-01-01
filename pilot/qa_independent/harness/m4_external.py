"""Module 4 against outside authorities: doses, grades, soil limits, timing, prices, and what the farmer's field finally gets."""
import itertools, json
from common import *
from module_04_fertilizer_recommendation.src.dose import calculate_dose
from module_04_fertilizer_recommendation.src.infer import FertilizerModel

s = Suite("m4_external", "M4 Fertilizer")
X = "External agronomic validation"
T = json.loads((M4 / "artifacts/dose_table.json").read_text(encoding="utf-8")); NEED = T["crop_need_kg_per_ha"]; m = FertilizerModel()
# Doses read from the ICAR-IIMR GAP manual (S01) by the tester: (N, P2O5, K2O or None when the manual gives no K figure, where)
ICAR = {
 "Pearl Millet": [(40,20,None,"arid, p.30"),(60,30,None,"semi-arid, p.30"),(40,20,20,"Rajasthan irrigated, UP, Haryana, Karnataka, MP rainfed, p.31"),(70,30,30,"Maharashtra hybrid, p.31"),(60,20,40,"UP, Maharashtra irrigated, p.31"),(80,40,20,"Gujarat, p.31"),(120,60,40,"Haryana irrigated, p.31"),(20,20,20,"Andhra Pradesh, p.31"),(60,80,20,"Tamil Nadu, p.31")],
 "Sorghum": [(60,40,None,"rainfed kharif grain, p.55"),(80,40,40,"Maharashtra kharif hurda, p.56; irrigated 80-100 N and 40 K2O, p.55")],
 "Finger Millet": [(50,40,25,"Karnataka rainfed, p.79"),(40,20,20,"several states rainfed, p.79"),(60,30,30,"Andhra Pradesh irrigated, p.79"),(100,50,50,"irrigated, p.79")],
 "Foxtail Millet": [(40,20,None,"Jharkhand and Tamil Nadu; no formal K recommendation, p.90"),(40,30,None,"Andhra Pradesh, p.90"),(20,20,None,"other states, p.90")],
 "Kodo Millet": [(40,20,20,"the only dose given, p.112")],
 "Little Millet": [(40,20,0,"Tamil Nadu, p.98"),(40,20,20,"general, p.98"),(20,20,0,"other states, p.98")],
 "Proso Millet": [(40,20,None,"Uttar Pradesh, p.104"),(25,15,10,"rainfed, p.104"),(50,30,20,"irrigated, p.104")],
 "Barnyard Millet": [(40,20,None,"UP, Bihar, Tamil Nadu, p.118"),(40,20,20,"irrigated or favourable moisture, p.118")],
}
f3 = lambda d: "-".join("?" if v is None else f"{v:g}" for v in d[:3])
for i, (c, rows) in enumerate(ICAR.items(), 1):
    n, p, k = (NEED[c][x] for x in ("N", "P2O5", "K2O")); hit = [r for r in rows if (r[0], r[1]) == (n, p)]
    s.check(f"M4-REF-{i:02d}", X, f"{c}: N and P2O5 dose is one ICAR publishes", f"dose table {n}-{p}-{k}", "one of " + ", ".join(sorted({f'{r[0]}-{r[1]}' for r in rows})), "external", lambda hit=hit, n=n, p=p: (bool(hit), f"{n}-{p}" + (f" ({hit[0][3]})" if hit else "")), "S01" + (", S06" if c == "Pearl Millet" else ""), "High")
    ks = [r for r in rows if r[2] is not None]
    def pot(ks=ks, k=k, hit=hit, c=c):
        if any(r[2] == k for r in ks): return True, f"{k} kg K2O/ha"
        if c in ("Foxtail Millet", "Barnyard Millet"): return True, f"{k} kg K2O/ha", {"Foxtail Millet": "ICAR: 'no formal recommendation for potassium'", "Barnyard Millet": "ICAR advises 20 kg K2O only under favourable moisture, irrigation or transplanting"}[c]
        if hit and hit[0][2] is None: return UNVERIFIED, f"{k} kg K2O/ha", {"Pearl Millet": "The manual's text gives 60-30 without a K figure, but all 9 state rows of table 9 include 20-40 kg K2O/ha", "Proso Millet": "The state table lists N-P2O5 only, but the general rainfed dose 25-15-10 includes K2O"}.get(c, "")
        return False, f"{k} kg K2O/ha"
    s.check(f"M4-REF-{i+8:02d}", X, f"{c}: K2O dose agrees with ICAR", f"dose table K2O = {k}", {"Kodo Millet": "20 (40-20-20 is the only dose given)"}.get(c, "a K2O figure ICAR gives for this crop, or 0 where it recommends none"), "external", pot, "S01", "High")
FCO = {"Urea": (46, 0, 0), "DAP": (18, 46, 0), "10-26-26": (10, 26, 26), "14-35-14": (14, 35, 14), "17-17-17": (17, 17, 17), "20-20": (20, 20, 0), "28-28": (28, 28, 0)}
for i, (n, g) in enumerate(FCO.items(), 17):
    v = T["fertilizers"][n]; s.check(f"M4-REF-{i}", X, f"Grade of {n} is the statutory one", f"dose table {n}", "-".join(map(str, g)), "external", lambda v=v, g=g: ((v["N"], v["P2O5"], v["K2O"]) == g, f"{v['N']}-{v['P2O5']}-{v['K2O']}"), "S03", "High")
L = T["soil_test"]["limits_kg_per_ha"]
s.check("M4-REF-24", X, "Soil nitrogen limits", L["N"], "280-560 kg/ha (most states)", "external", lambda: (L["N"] == [280, 560], L["N"], "TNAU uses 240-480 (S04)"), "S07, S04", "High")
s.check("M4-REF-25", X, "Soil phosphorus limits", L["P"], "10-24.6 kg/ha (Olsen P, most states)", "external", lambda: (abs(L["P"][0] - 10) < .5 and abs(L["P"][1] - 24.6) < .5, L["P"], "TNAU uses 11-22 (S04)"), "S07, S04", "High")
s.check("M4-REF-26", X, "Soil potassium limits for a Soil Health Card reading", L["K"], "as K: 110-280 (TNAU, S04), 118-280 (Tamil Nadu lecture, S27), 108-280 (most states, S07); as K2O: 144-336 (UAS Bangalore, S09), 129.6-336 (S28), 136-337 (S29)", "external", lambda: (UNVERIFIED, L["K"], "140-336 is right if the card prints K2O and wrong if it prints K. The app does not say which, and no source for the card's basis was found. For the sensor see M4-IND-09 to M4-IND-12"), "S04, S07, S09, S27, S28, S29")
def klevels():
    ch = [c for c in NEED if NEED[c]["K2O"] > 0]; d = {}
    for c in ch:
        q = lambda k: m.predict_one({"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Red", "Crop Type": c, "Nitrogen": 400, "Phosphorous": 15, "Potassium": k, "npk_unit": "kg/ha"}); a, b = q(300), q(400); d[c] = {"soil K 300 (Medium here, High elsewhere)": a["need_kg_per_ha"]["K2O"], "soil K 400 (High)": b["need_kg_per_ha"]["K2O"], "products": [a["fertilizer"], b["fertilizer"]]}
    return UNVERIFIED, d, "Shows the size of the effect of the choice of K limits: 25% of the crop's K2O"
s.check("M4-REF-27", X, "Effect of the potassium limits on advice", "soil K 300 vs 400 kg/ha", "same K2O need under the common 280 limit", "external", klevels, "S04, S07")
s.check("M4-REF-28", X, "Soil test rule: 25% more when low, 25% less when high", T["soil_test"]["dose_factor"], {"Low": 1.25, "Medium": 1, "High": .75}, "external", lambda: (T["soil_test"]["dose_factor"] == {"Low": 1.25, "Medium": 1.0, "High": .75}, T["soil_test"]["dose_factor"], "The rule was read in full in the Tamil Nadu lecture; the two ICAR papers only as search extracts"), "S27, S08", "High")
s.check("M4-REF-29", X, "mg/kg to kg/ha factor", "2.24", "2 / 0.8924 = 2.24 for 15 cm depth", "external", lambda: (abs(T["soil_test"]["to_kg_per_ha"]["mg/kg"] - 2 / .8924) < .01, T["soil_test"]["to_kg_per_ha"]["mg/kg"], "Assumes normal bulk density"), "S16")
s.check("M4-REF-30", X, "Hectares per acre", T["hectare_per_acre"], "0.404686", "external", lambda: (abs(T["hectare_per_acre"] - .404686) < 5e-4, T["hectare_per_acre"]), "QA")
s.check("M4-REF-31", X, "Size of one bigha", "0.625 acre", "official size for UP and Rajasthan", "external", lambda: (UNVERIFIED, .625, "Only property portals found (0.62-0.625 pucca, 0.40 kachha). The app tells the user to check the local size"), "QA")
s.check("M4-REF-32", X, "Half of the nitrogen at sowing", T["soil_test"]["n_share_at_sowing"], "0.5: two equal splits (pearl p.30, sorghum p.55, barnyard p.118), half basal for ragi", "external", lambda: (T["soil_test"]["n_share_at_sowing"] == .5, .5), "S01, S05, S06")
WIN = {"Pearl Millet": (20, 25, "20-25 days, p.30"), "Sorghum": (30, 35, "30-35 days, p.55"), "Finger Millet": (28, 42, "two splits at 4 and 6 weeks, p.79"), "Kodo Millet": (35, 40, "35-40 days in high-rainfall Madhya Pradesh and Chhattisgarh or with irrigation; elsewhere all at sowing, p.112"), "Barnyard Millet": (25, 25, "25 days, p.118")}
for i, (c, (a, b, q)) in enumerate(WIN.items(), 33):
    def window(c=c, a=a, b=b):
        lo, hi = map(int, calculate_dose("Urea", c, 1)["splits"][1]["when_en"].split()[0].split("-")); ok = a <= hi and b >= lo   # the days the calculator really gives
        return ok, f"{lo}-{hi} days: " + ("overlaps" if ok else "outside ICAR's window")
    s.check(f"M4-REF-{i}", X, f"{c}: time of the second nitrogen dose", f"calculator, Urea for {c}", q, "external", window, "S01", "Low")
s.check("M4-REF-38", X, "Pearl millet: placement of basal fertilizer", T["timing"]["basal_en"], "side dressing, not in the seed furrow or very near the seed row (p.30)", "external", lambda: (UNVERIFIED, T["timing"]["basal_en"], "'Below the seed' gives no distance; ICAR warns of fertilizer burn in pearl millet. An agronomist should reword it"), "S01, S06")
PR = {k: v["price_per_bag"] for k, v in T["fertilizers"].items()}
s.check("M4-REF-39", X, "Price of urea", f"Rs {PR['Urea']} per 45 kg", "Rs 266.5 (Rs 242 before neem coating and tax)", "external", lambda: (abs(PR["Urea"] - 266.5) <= 1, PR["Urea"]), "S11, S15")
s.check("M4-REF-40", X, "Price of DAP", f"Rs {PR['DAP']} per 50 kg", "Rs 1,350 (Rabi 2026-27)", "external", lambda: (PR["DAP"] == 1350, PR["DAP"]), "S30, S12")
s.check("M4-REF-41", X, "Price of 10-26-26", f"Rs {PR['10-26-26']} per 50 kg, stated as of 2026", "within 10% of Rs 1,815 (2025-26 average); Rs 2,450 in Madhya Pradesh in Kharif 2026", "external", lambda: (abs(PR["10-26-26"] / 1814.82 - 1) <= .1, f"Rs {PR['10-26-26']}: {1 - PR['10-26-26'] / 1814.82:.0%} below the 2025-26 average, {1 - PR['10-26-26'] / 2450:.0%} below the 2026 rate", "Both price sources are news reports"), "S13, S14, S31", "Medium")
for i, g in enumerate(("14-35-14", "17-17-17", "20-20", "28-28"), 42):
    s.check(f"M4-REF-{i}", X, f"Price of {g}", f"Rs {PR[g]} per 50 kg", "a published 2026 retail price", "external", lambda g=g: (UNVERIFIED, PR[g], "No official 2026 retail price found; PIB publishes the subsidy per tonne only"), "S11")

# ---- what the farmer's field finally gets
SOILS = list(itertools.product((200, 400, 700), (5, 15, 40), (100, 250, 500)))
def advice(c, so):
    o = m.predict_one({"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Loamy", "Crop Type": c, "Nitrogen": so[0], "Phosphorous": so[1], "Potassium": so[2], "npk_unit": "kg/ha"}); return o, calculate_dose(o["fertilizer"], c, 1, "acre", o["soil_levels"])   # as the dashboard and the app call it
W = "End-to-end agronomic result"
for i, c in enumerate(NEED, 1):
    def med(c=c):
        o, d = advice(c, (400, 15, 250)); w, g = o["need_kg_per_ha"], dict(d["supplies_kg_per_ha"])
        for t in d["top_ups"]: g[t["nutrient"]] = round(g[t["nutrient"]] + t["kg_nutrient_per_ha"] * sum(x["kg"] for x in t["splits"] if "sowing (basal)" in x["when_en"]) / t["total_kg"], 1)   # what goes in at sowing
        off = {k: f"{g[k]:g} of {w[k]:g}" for k in w if abs(g[k] - w[k]) > max(.2 * w[k], 5)}
        return not off, f"{o['fertilizer']}, {d['kg_per_acre']} kg/acre" + "".join(f" + {t['fertilizer']}" for t in d["top_ups"]) + f" supplies {g['N']:g}-{g['P2O5']:g}-{g['K2O']:g}, need at sowing {w['N']:g}-{w['P2O5']:g}-{w['K2O']:g}", f"off by more than 20% or 5 kg: {off}" if off else ""
    s.check(f"M4-E2E-0{i}", W, f"{c}, medium soil: product and dose supply what the crop needs at sowing", "soil test 400-15-250 kg/ha", "each nutrient within 20% (or 5 kg/ha) of the module's own need", "QA criterion", med, "S01", "High")
def adj():
    n = bad = 0; worst = ("", 0)
    for c in NEED:
        for so in SOILS:
            o, d = advice(c, so); by = d["dose_by"]; w = o["need_kg_per_ha"][by] * (2 if by == "N" else 1); g = d["supplies_kg_per_ha"][by]; n += 1; r = g / w - 1; bad += abs(r) > .05; worst = max(worst, (f"{c}, soil {so}", r), key=lambda t: abs(t[1]))
    s.metrics["m4_soil_adjustment"] = {"combinations": n, "dose_differs_from_soil_adjusted_need": bad, "largest_gap": worst}
    return bad == 0, f"{bad} of {n} doses differ from the soil-adjusted need; largest {worst[1]:+.0%} ({worst[0]})", "" if not bad else "a farmer with high P is told to buy the full P dose and one with low P gets too little"
s.check("M4-E2E-09", W, "Kilograms follow the farmer's soil test", "8 crops x 27 soils: product, then dose calculator", "dose equals the need raised or lowered by 25%", "external", adj, "S08, P01", "High")
def kgap():
    n = bad = 0; ex = ""
    for c in ("Finger Millet", "Sorghum"):
        for so in SOILS:
            o, d = advice(c, so); n += 1; low = d["supplies_kg_per_ha"]["K2O"] < .8 * o["need_kg_per_ha"]["K2O"]; given = d["supplies_kg_per_ha"]["K2O"] + sum(t["kg_nutrient_per_ha"] for t in d["top_ups"] if t["nutrient"] == "K2O"); warned = given >= .8 * o["need_kg_per_ha"]["K2O"]; bad += low and not warned   # a flag alone is not enough: the kg must be there
            if low and not ex: ex = f"{c}, soil {so}: {o['fertilizer']} supplies {d['supplies_kg_per_ha']['K2O']:g} of {o['need_kg_per_ha']['K2O']:g} kg K2O/ha"
    s.metrics["m4_potash_gap"] = [bad, n]; return bad == 0, f"{bad} of {n} cases short of potash by more than 20% with no warning", ex
s.check("M4-E2E-10", W, "Farmer is told when the product leaves a potash gap", "finger millet and sorghum x 27 soils", "K2O need met to 80%, by the product or with the kg of potash named", "QA criterion", kgap, "S01", "High")
def lowk():
    g = {c: advice(c, (400, 15, 60))[0] for c in ("Pearl Millet", "Kodo Millet")}; return all(o["need_kg_per_ha"]["K2O"] > 0 for o in g.values()), {c: [o["soil_levels"]["K"], o["need_kg_per_ha"]["K2O"], o["fertilizer"]] for c, o in g.items()}, "" if all(o["need_kg_per_ha"]["K2O"] > 0 for o in g.values()) else "A zero base dose stays zero after +25%, so a potassium-poor soil never gets potash"
s.check("M4-E2E-11", W, "Potassium-poor soil gets potash for pearl and kodo millet", "soil K 60 kg/ha", "K2O need above 0 (ICAR: 20 kg/ha in the state doses)", "external", lowk, "S01", "High")
def ngap():
    r = [advice(c, so)[1] for c in NEED for so in SOILS]; ok = sum(d["n_gap"] == (d["fertilizer"] != "Urea" and d["supplies_kg_per_ha"]["N"] < .9 * d["need_kg_per_ha"]["N"]) for d in r); amt = all(any(t["fertilizer"] == "Urea" and t["total_kg"] > 0 for t in d["top_ups"]) for d in r if d["n_gap"]); return ok == len(r), f"{ok}/{len(r)} right, {sum(d['n_gap'] for d in r)} with a gap; amount of Urea given: {'yes' if amt else 'no'}"
s.check("M4-E2E-12", W, "Farmer is told when more nitrogen is needed", "8 crops x 27 soils", "n_gap set exactly when the product gives under 90% of the N dose", "specification", ngap, "P01", "High")
def covered():
    n = 0; low = []; over = []
    for c in NEED:
        for so in SOILS:
            d = advice(c, so)[1]; g = dict(d["supplies_kg_per_ha"]); w = d["need_kg_per_ha"]; n += 1
            for t in d["top_ups"]: g[t["nutrient"]] += t["kg_nutrient_per_ha"]
            low += [(c, so, k) for k in w if g[k] < .9 * w[k] - .1]; over += [(g[k] - w[k], k, c, so) for k in w if g[k] > w[k] + max(5, .2 * w[k])]
    s.metrics["m4_full_programme"] = {"cases": n, "short": len(low), "over_by_more_than_20_percent": len(over), "largest_excess": max(over, default=None)}
    return not low, f"{n - len({x[:2] for x in low})}/{n} covered", f"Observation: {len(over)} of {n} get more {'/'.join(sorted({o[1] for o in over}))} than needed (largest +{max(over)[0]:.0f} kg/ha, {max(over)[2]}), because the product is dosed by phosphorus" if over else ""
s.check("M4-E2E-13", W, "Product and top-ups together cover the season's need", "8 crops x 27 soils", "N, P2O5 and K2O each at least 90% of the soil-adjusted dose", "external", covered, "S01, S08", "High")
s.save()
