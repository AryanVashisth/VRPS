"""Module 4 (fertilizer recommendation): artifacts, soil-to-need, product, dose calculator, edge cases, robustness."""
import hashlib, itertools, json, math, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from common import *
from module_04_fertilizer_recommendation.src.dose import calculate_dose
from module_04_fertilizer_recommendation.src.infer import FertilizerModel
from module_04_fertilizer_recommendation.src.need import need_from_soil, soil_level

s = Suite("m4_functional", "M4 Fertilizer")
C, F, E, R = "Artifact integrity", "Functional correctness", "Edge cases", "Robustness"
m = FertilizerModel()
ART = M4 / "artifacts"
T, schema, manifest = (json.loads((ART / f).read_text(encoding="utf-8")) for f in ("dose_table.json", "schema.json", "manifest.json"))
GR = {n: (f["N"], f["P2O5"], f["K2O"]) for n, f in T["fertilizers"].items()}
CROPS = list(T["crop_need_kg_per_ha"])
def ask(n, p, k, crop="Pearl Millet", unit=None, **kw):
    return m.predict_one({"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Loamy", "Crop Type": crop, "Nitrogen": n, "Phosphorous": p, "Potassium": k, **({"npk_unit": unit} if unit else {}), **kw})
b = lambda o: {"fertilizer": o["fertilizer"], "need": o["need_kg_per_ha"], "levels": o["soil_levels"]}
# independent copy of the documented rules
LIM, FAC = {"N": (280, 560), "P": (10, 25), "K": (140, 336)}, {"Low": 1.25, "Medium": 1.0, "High": .75}
lev = lambda n, v: "Low" if v < LIM[n][0] else "Medium" if v < LIM[n][1] else "High"
# K2O on low-potassium soil for crops without potash in the usual dose, read from the ICAR manual by the tester (pearl p.31, foxtail p.90, little p.98, proso p.104, barnyard p.118)
LOWK = {"Pearl Millet": 20, "Foxtail Millet": 30, "Little Millet": 20, "Proso Millet": 10, "Barnyard Millet": 20}
def season(crop, lv):
    d = T["crop_need_kg_per_ha"][crop]
    if lv is None: return d["N"], d["P2O5"], d["K2O"]
    return d["N"] * FAC[lv["N"]], d["P2O5"] * FAC[lv["P"]], d["K2O"] * FAC[lv["K"]] if d["K2O"] else (LOWK[crop] if lv["K"] == "Low" else 0)
def need(n, p, k, crop):
    q = season(crop, {"N": lev("N", n), "P": lev("P", p), "K": lev("K", k)}); return q[0] / 2, q[1], q[2]

def hashes():
    files = ("model.onnx", "schema.json", "labels.json", "dose_table.json"); h = lambda x: hashlib.sha256(x).hexdigest(); bad = [f for f in files if h((ART / f).read_bytes()) != manifest[f]]
    note = {f: manifest[f] in (h((ART / f).read_bytes().replace(b"\r\n", b"\n")), h((ART / f).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))) for f in bad}
    return not bad, "all 4 match" if not bad else f"different: {bad}", f"matches after newline conversion: {note}" if bad else ""
s.check("M4-ART-01", C, "Shipped files match manifest checksums", "SHA-256 of model, schema, labels, dose table", "all equal manifest.json", "specification", hashes, "P01", "Medium")
s.check("M4-ART-02", C, "Every product label has a grade and price in the dose table", "labels.json vs dose_table.json", sorted(GR), "specification", lambda: (set(m.labels.values()) == set(GR), sorted(m.labels.values())), "P01", "High")
s.check("M4-ART-03", C, "Every crop in the schema has a dose", "schema Crop Type list vs dose table", sorted(CROPS), "specification", lambda: (set(next(i["allowed"] for i in schema["inputs"] if i["name"] == "Crop Type")) == set(CROPS), sorted(CROPS)), "P01", "High")
s.check("M4-ART-04", C, "Version number is consistent", "schema and manifest", "3.1.0", "specification", lambda: (schema["version"] == manifest["version"] == "3.1.0", [schema["version"], manifest["version"]]), "P01", "Low")
s.check("M4-ART-05", C, "Every crop Module 3 can answer exists in Module 4", MILLETS, "7 of 7", "specification", lambda: ((n := sum(c.replace("_", " ").title() in CROPS for c in MILLETS)) == 7, f"{n} of 7"), "P01", "High")

s.check("M4-FUN-01", F, "README example", "need 12-12-0, Pearl Millet", "20-20 or 28-28 (same proportion)", "specification", lambda: ((o := ask(12, 12, 0))["fertilizer"] in closest((12, 12, 0), GR), b(o)), "P01", "High")
s.check("M4-FUN-02", F, "Values are a need by default and nitrogen-only need gives Urea", "37-0-0", "Urea, unit need, no soil levels", "specification", lambda: ((o := ask(37, 0, 0))["fertilizer"] == "Urea" and o["npk_unit"] == "need" and o["soil_levels"] is None, b(o)), "P01", "High")
def sane():
    bad = 0
    for n, p, k in itertools.product((5, 40, 90), (0, 20, 60), (0, 20, 60)):
        o = ask(n, p, k); v = o["probabilities"]; bad += not (abs(sum(v.values()) - 1) < 1e-3 and set(v) == set(GR) and o["fertilizer"] == max(v, key=v.get) and abs(o["confidence"] - max(v.values())) < 1e-9)
    return bad == 0, f"{27 - bad}/27 consistent"
s.check("M4-FUN-03", F, "Probabilities, label and confidence agree", "27 needs", "sum 1, 7 products, label = highest probability", "specification", sane, "P01", "High")
for i, n in enumerate("NPK", 4):
    lo, hi = LIM[n]; pts = (lo - .01, lo, hi - .01, hi)
    s.check(f"M4-FUN-0{i}", F, f"Soil level limits for {n}", pts, ["Low", "Medium", "Medium", "High"], "specification", lambda n=n, pts=pts: ((g := [soil_level(n, v) for v in pts]) == ["Low", "Medium", "Medium", "High"], g), "P01", "High")
s.check("M4-FUN-07", F, "Sensor reading (mg/kg) and the same soil in kg/ha give the same need", "125-6-100 mg/kg vs 280-13.44-224 kg/ha", "same need and product", "specification", lambda: ((x := ask(125.1, 6, 100, unit="mg/kg"))["need_kg_per_ha"] == (y := ask(125.1 * 2.24, 13.44, 224, unit="kg/ha"))["need_kg_per_ha"] and x["fertilizer"] == y["fertilizer"], [b(x), b(y)]), "P01", "High")
SOILS = list(itertools.product((200, 400, 700), (5, 15, 40), (100, 250, 500)))
for i, crop in enumerate(CROPS, 8):
    def one(crop=crop):
        nb = pb = 0
        for so in SOILS:
            o, w = ask(*so, crop, "kg/ha"), need(*so, crop); g = o["need_kg_per_ha"]
            nb += any(abs(a - c) > .006 for a, c in zip((g["N"], g["P2O5"], g["K2O"]), w)); pb += o["fertilizer"] not in closest(w, GR)
        return nb == 0 and pb == 0, f"need right {27 - nb}/27, product right {27 - pb}/27"
    s.check(f"M4-FUN-{i:02d}", F, f"{crop}: need and product for every kind of soil", "27 soils: low, medium, high N x P x K (kg/ha)", "need by the +/-25% rule with half of N; product with the closest N-P-K proportion", "specification", one, "P01", "High")

def dose_ok(f, c, area, unit, lv):
    d, g, q = calculate_dose(f, c, area, unit, lv), T["fertilizers"][f], dict(zip(("N", "P2O5", "K2O"), season(c, lv)))
    by = "N" if f == "Urea" else "P2O5"; ha = q[by] / g[by] * 100; tot = ha * .4047 * area * {"acre": 1, "bigha": .625}[unit]
    sup = {k: ha * g[k] / 100 for k in ("N", "P2O5", "K2O")}
    acres = area * {"acre": 1, "bigha": .625}[unit]; want = {}   # top-ups: Urea (46% N) and MOP (60% K2O) for what is missing below 90%
    if round(sup["N"], 1) < .9 * q["N"]: want["Urea"] = ((q["N"] - sup["N"]) / .46 * .4047 * acres, max(0, q["N"] / 2 - sup["N"]) / (q["N"] - sup["N"]))
    if round(sup["K2O"], 1) < .9 * q["K2O"]: want["MOP"] = ((q["K2O"] - sup["K2O"]) / .60 * .4047 * acres, 1)
    got = {t["fertilizer"]: t for t in d["top_ups"]}
    if set(got) != set(want): return False
    for n, (kg, basal) in want.items():
        t = got[n]; at = sum(x["kg"] for x in t["splits"] if "sowing (basal)" in x["when_en"])
        if abs(t["total_kg"] - max(1, kg)) > .51 or sum(x["kg"] for x in t["splits"]) != t["total_kg"] or abs(at - t["total_kg"] * basal) > .51: return False
    return (abs(d["total_kg"] - tot) <= .51 and sum(x["kg"] for x in d["splits"]) == d["total_kg"] and d["full_bags"] * g["bag_kg"] + d["extra_kg"] == d["total_kg"] and abs(d["cost_inr"] - tot / g["bag_kg"] * g["price_per_bag"]) <= 5.01
            and all(abs(d["supplies_kg_per_ha"][k] - v) <= .051 for k, v in sup.items()) and d["n_gap"] == (f != "Urea" and sup["N"] < .9 * q["N"]) and len(d["splits"]) == (2 if f == "Urea" else 1))
for i, f in enumerate(GR, 1):
    def one(f=f):
        lvs = [None] + [dict(zip("NPK", v)) for v in itertools.product(FAC, repeat=3)]
        t = [(c, a, u, lv) for c in CROPS for a, u in ((1, "acre"), (2.5, "acre"), (7, "bigha")) for lv in lvs]; ok = sum(dose_ok(f, *x) for x in t); return ok == len(t), f"{ok}/{len(t)} right"
    s.check(f"M4-DOS-0{i}", F, f"Dose calculator for {f}: kg, splits, bags, cost, nitrogen gap, top-ups", "8 crops x 3 field sizes x (no soil test + 27 soil tests)", "equals an independent calculation", "specification", one, "P01", "High")
s.check("M4-DOS-08", F, "Dose grows in proportion to the field", "DAP, Pearl Millet, 1 and 100 acres", "100 times the amount (+/- 1 kg per acre rounding)", "QA criterion", lambda: (abs(calculate_dose("DAP", "Pearl Millet", 100)["total_kg"] - 100 * 30 / .46 * .4047) < 1, calculate_dose("DAP", "Pearl Millet", 100)["total_kg"]), "QA")
for i, (a, why) in enumerate(((("Gypsum", "Pearl Millet", 1, "acre"), "unknown product"), (("DAP", "Wheat", 1, "acre"), "unknown crop"), (("DAP", "Pearl Millet", 1, "hectare"), "unknown area unit"), (("DAP", "Pearl Millet", 0, "acre"), "field size 0"), (("DAP", "Pearl Millet", -2, "acre"), "negative field size"), (("DAP", "Pearl Millet", float("nan"), "acre"), "field size NaN"), (("DAP", "Pearl Millet", 1001, "acre"), "field above 1,000 acres")), 9):
    s.check(f"M4-DOS-{i:02d}", E, f"Dose calculator refuses: {why}", a, "error", "specification", lambda a=a: refused(lambda: calculate_dose(*a)), "P01")

BAD = [((-1, 5, 5), "kg/ha", {}, "negative nitrogen", "Medium"), ((0, 0, 0), "mg/kg", {}, "all zero, sensor unplugged", "High"), ((None, 5, 5), "kg/ha", {}, "nitrogen missing", "High"), ((382, 5.3, 317), None, {}, "soil test typed as a need", "High"),
       ((150.1, 10, 10), None, {}, "need above the 150-100-100 limit", "Medium"), ((10, 5, 5), "ppm", {}, "unknown unit", "Medium"), ((300, 15, 200), "kg/ha", {"Crop Type": "Wheat"}, "crop the module does not know, soil reading", "High"),
       ((30, 15, 0), None, {"Crop Type": "Wheat"}, "crop the module does not know, need given", "Medium"), ((30, 15, 0), None, {"Soil Type": "Moon dust"}, "soil type outside the schema list", "Low"), ((30, 15, 0), None, {"Temperature": -300}, "temperature below absolute zero", "Low"),
       ((float("nan"), 15, 10), None, {}, "nitrogen is NaN, need", "High"), ((300, float("nan"), 200), "kg/ha", {}, "phosphorus is NaN, soil reading", "High"), ((float("inf"), 15, 200), "kg/ha", {}, "infinite nitrogen, soil reading", "Medium"), ((99999, 15, 200), "kg/ha", {}, "impossible soil nitrogen of 99,999 kg/ha", "Medium")]
for i, (v, u, kw, why, sev) in enumerate(BAD, 1):
    def one(v=v, u=u, kw=kw):
        ok, o = refused(lambda: ask(*v, unit=u, **kw)); return ok, o if ok else f"accepted: {o['fertilizer']} at {o['confidence']:.0%}, need {o['need_kg_per_ha']}, levels {o['soil_levels']}"
    s.check(f"M4-EDG-{i:02d}", E, f"Bad input is refused: {why}", {"N": v[0], "P": v[1], "K": v[2], "unit": u or "need", **kw}, "error message", "QA criterion", one, "QA", sev)
s.check("M4-EDG-15", E, "Largest allowed need is accepted", "150-100-100", "an answer", "specification", lambda: (True, b(ask(150, 100, 100))), "P01")
s.check("M4-EDG-16", E, "Missing field is refused", "no Soil Type", "error that names the field", "QA criterion", lambda: refused(lambda: m.predict_one({"Nitrogen": 1})), "QA")

s.check("M4-ROB-01", R, "Same input, same answer", "30-15-0 x 100", "1 distinct answer", "QA criterion", lambda: ((n := len({json.dumps(ask(30, 15, 0)) for _ in range(100)})) == 1, f"{n} distinct"), "QA", "High")
def scale():
    bad = []
    for q in ((30, 30, 0), (10, 26, 26), (17, 17, 17), (14, 35, 14), (18, 46, 0), (40, 0, 0), (25, 40, 25)):
        for z in (.4, .7, 1, 1.5, 2.1): bad += [] if (o := ask(*(z * v for v in q))["fertilizer"]) in closest(q, GR) else [(q, z, o)]
    return not bad, f"{35 - len(bad)}/35 keep the product", str(bad[:4]) if bad else ""
s.check("M4-ROB-02", R, "Same proportion, same product at any size", "7 needs x 5 sizes", "35/35", "specification", scale, "P01", "High")
def richer():
    a = [ask(n, 15, 200, "Pearl Millet", "kg/ha")["need_kg_per_ha"]["N"] for n in range(100, 900, 50)]; return a == sorted(a, reverse=True), f"{a[0]} down to {a[-1]} kg/ha"
s.check("M4-ROB-03", R, "More nitrogen in the soil never raises the nitrogen need", "soil N 100-850 kg/ha", "need never rises", "external", richer, "S08", "High")
s.check("M4-ROB-04", R, "Nitrogen-rich soil is not told to buy Urea", "soil N 700, P 5, K 300, all 8 crops", "no Urea", "external", lambda: ("Urea" not in (g := [ask(700, 5, 300, c, "kg/ha")["fertilizer"] for c in CROPS]), g), "S08", "High")
def unused():
    r = ask(30, 15, 10); g = {json.dumps(ask(30, 15, 10, c, None, **{"Soil Type": t, "Moisture": w, "Temperature": h})["probabilities"]) for c in CROPS for t in ("Black", "Sandy") for w in (20, 70) for h in (20, 42)}; return g == {json.dumps(r["probabilities"])}, f"{len(g)} distinct answer(s) in 64 combinations"
s.check("M4-ROB-05", R, "Documented: crop, soil type, moisture and temperature do not change the product for a given need", "64 combinations at need 30-15-10", "1 distinct answer (README)", "specification", unused, "P01", "Low")
def threads():
    xs = [(n, p, 10) for n in range(5, 45) for p in (5, 20)]; ref = [ask(*x) for x in xs]
    with ThreadPoolExecutor(8) as ex: got = list(ex.map(lambda x: ask(*x), xs * 5))
    return got == ref * 5, f"{sum(a == c for a, c in zip(got, ref * 5))}/400 equal"
s.check("M4-ROB-06", R, "8 threads on one model give the single-thread answers", "400 calls", "400/400 equal", "QA criterion", threads, "QA", "High")
def cli():
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}; r = subprocess.run([sys.executable, "-m", "src.infer"], cwd=M4, capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=60); return r.returncode == 0 and "fertilizer" in r.stdout, f"exit {r.returncode}"
s.check("M4-CLI-01", F, "README command python -m src.infer works", "demo", "exit 0 and JSON", "specification", cli, "P01", "Medium")
s.skip("M4-ANR-01", "Mobile parity", "Android dose calculator gives the same kg and cost as Python", "DoseCalculator.kt on a phone", "same numbers", "The Android app was left out: it needs a device or an emulator, and the request names the crop and fertilizer modules", "P01")
s.save()
