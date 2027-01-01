"""Dashboard API around both modules, Module 3 -> Module 4 chain, live season weather. Gemini is never called."""
import json, os
from common import *
sys.path.insert(0, str(PILOT / "dashboard"))
import app, live, verify
os.environ.pop("GEMINI_API_KEY", None)   # verify.py loads dashboard/.env on import; the key must not be used by a test
sent = []
_real = verify.urllib.request.urlopen
from fastapi.testclient import TestClient

s = Suite("api_integration", "Integration")
c = TestClient(app.app, raise_server_exceptions=False)
CROP, FERT = "module_03_crop_recommendation", "module_04_fertilizer_recommendation"
A, I = "API", "Integration"
inf = lambda mod, x: c.post(f"/api/infer/{mod}", json={"features": x})
X3 = app._sample_for(CROP, {"x": 1}); X4 = app._sample_for(FERT, {"x": 1})
st = lambda r: f"HTTP {r.status_code}: {r.text[:160]}"
s.check("API-01", A, "Health lists both modules as ready", "GET /api/health", [CROP, FERT], "specification", lambda: ({CROP, FERT} <= set((r := c.get("/api/health").json())["ready"]), r["ready"]), "P01", "High")
s.check("API-02", A, "Module list has version, inputs and sample", "GET /api/modules", "version 3.1.0 and a sample for both", "specification", lambda: ((g := {x["id"]: (x["version"], bool(x["sample"]), len(x["feature_order"])) for x in c.get("/api/modules").json() if x["id"] in (CROP, FERT)}) == {CROP: ("3.1.0", True, 7), FERT: ("3.1.0", True, 8)}, g), "P01")
s.check("API-03", A, "Crop sample through the API", X3, "HTTP 200, pearl_millet", "specification", lambda: ((r := inf(CROP, X3)).status_code == 200 and r.json()["result"]["crop"] == "pearl_millet", st(r)), "P01", "High")
s.check("API-04", A, "Fertilizer sample through the API", X4, "HTTP 200, Urea", "specification", lambda: ((r := inf(FERT, X4)).status_code == 200 and r.json()["result"]["fertilizer"] == "Urea", st(r)), "P01", "High")
for i, (mod, x, why, want) in enumerate(((CROP, {"N": 1}, "crop, missing fields", 400), (FERT, {"Nitrogen": 1}, "fertilizer, missing fields", 400), ("module_99", {}, "unknown module", 404), (FERT, {**X4, "Nitrogen": 382, "Phosphorous": 5, "Potassium": 317}, "soil test sent as a need", 400)), 5):
    s.check(f"API-0{i}", A, f"Clear error for: {why}", x or mod, f"HTTP {want}", "QA criterion", lambda mod=mod, x=x, want=want: ((r := inf(mod, x)).status_code == want, st(r)), "QA")
s.check("API-09", A, "Body that is not JSON is refused", "text body", "HTTP 422", "QA criterion", lambda: ((r := c.post(f"/api/infer/{CROP}", content="hello", headers={"content-type": "application/json"})).status_code == 422, st(r)), "QA")
s.check("API-10", A, "Impossible crop input is refused or flagged at the API", {**X3, "Humidity": 150, "Rainfall": -100}, "HTTP 400, or a warning", "QA criterion", lambda: ((r := inf(CROP, {**X3, "Humidity": 150, "Rainfall": -100})).status_code == 400 or "warning" in r.text, st(r), "The dashboard page asks for a range check after every answer and shows the warning (INT-05). Other users of the API get none"), "QA", "Medium")
s.check("API-11", A, "Text 'NaN' in a number field is refused", {**X3, "pH": "NaN"}, "HTTP 400", "QA criterion", lambda: ((r := inf(CROP, {**X3, "pH": "NaN"})).status_code == 400, st(r)), "QA")
s.check("API-12", A, "Dose endpoint", {"fertilizer": "DAP", "crop": "Pearl Millet", "area": 2}, "53 kg: 30 / 0.46 x 0.4047 x 2", "specification", lambda: ((r := c.post("/api/fertilizer/dose", json={"fertilizer": "DAP", "crop": "Pearl Millet", "area": 2})).json()["dose"]["total_kg"] == 53, r.json()["dose"]["total_kg"]), "P01", "High")
s.check("API-13", A, "Dose endpoint refuses a negative field and text", "area -1; area 'big'", "HTTP 400 and 422", "QA criterion", lambda: ((g := [c.post("/api/fertilizer/dose", json={"fertilizer": "DAP", "crop": "Pearl Millet", "area": a}).status_code for a in (-1, "big")]) == [400, 422], g), "QA")
loc = {p["district"]: p for p in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"]}
rc = lambda x, crop: c.post(f"/api/verify/{CROP}", json={"features": x, "result": {"crop": crop, "probabilities": {crop: 1.0}}}).json()["range_check"]
for i, n in enumerate(("Leh", "Sohra (Cherrapunji)"), 14):
    x = {"N": 0, "P": 0, "K": 0, "npk_unit": "kg/ha", **{f: loc[n][f] for f in FEATURES[3:]}}
    def far(x=x):
        o = inf(CROP, x).json()["result"]["crop"]; r = rc(x, o); return not r["inside"] and not r["crops_fitting_all"], {"model": o, "outside": [q["feature"] for q in r["outside"]], "crops that fit": r["crops_fitting_all"]}
    s.check(f"API-{i}", A, f"Dashboard range check warns for an unsuitable place: {n}", x, "inputs outside the range, no crop fits", "external", far, "S01, S17", "High")
s.check("API-16", A, "Range check does not judge a soil reading as a dose", "N-P-K 382-5-317 kg/ha, dry warm place", "no N, P, K in 'outside'", "specification", lambda: ((r := [o["feature"] for o in rc({**X3, "N": 382, "P": 5, "K": 317, "npk_unit": "kg/ha"}, "pearl_millet")["outside"]]) == [], {"outside": r}), "P01")
ctx = lambda k, probs: c.post(f"/api/verify/{CROP}", json={"features": X3, "result": {"crop": max(probs, key=probs.get), "probabilities": probs}, "context": k}).json()["context_check"]
s.check("API-17", A, "Context check knows bajra is grown in Barmer in kharif", "Rajasthan, Barmer, kharif, sandy", "grown_here_this_season", "external", lambda: ((r := ctx({"state": "Rajasthan", "district": "Barmer", "season": "kharif", "soil_type": "sandy"}, {"pearl_millet": .9, "finger_millet": .1}))["millets"]["pearl_millet"]["region"] == "grown_here_this_season", r["millets"]["pearl_millet"]), "S02")
s.check("API-18", A, "Context check: sandy soil suits pearl millet", "soil_type sandy", "suitable: ICAR says the crop 'prefers light-textured soil' (p.26); zone A1 is sandy (p.25)", "external", lambda: ((r := ctx({"soil_type": "sandy"}, {"pearl_millet": .9, "barnyard_millet": .1}))["millets"]["pearl_millet"]["soil"] == "suitable", {"soil": r["millets"]["pearl_millet"]["soil"], "pick": r["pick"]}, "Probabilities set by the tester (pearl 0.9, barnyard 0.1), no district given. With real answers and a Rajasthan district the pick stays pearl millet (INT-06)"), "S01", "Medium")
def nogem():
    def block(*a, **k): sent.append(a); raise OSError("blocked by the harness")
    verify.urllib.request.urlopen = block
    try:
        x = {**X4}; res = inf(FERT, x).json()["result"]; a = c.post(f"/api/verify/{FERT}", json={"features": x, "result": res}).json(); b = c.post(f"/api/verify/{CROP}", json={"features": X3, "result": {"crop": "pearl_millet", "probabilities": {}}, "ai": True}).json()["ai"]
    finally: verify.urllib.request.urlopen = _real
    return a == {} and not sent and b["ok"] is False and bool(b.get("error_hi")), {"without the button": a, "without a key": b["error"][:60], "requests sent": len(sent)}
s.check("API-19", A, "Nothing is sent to Gemini without the button or without a key", "verify calls, network blocked", "0 requests, a clear message in both languages", "specification", nogem, "P01", "High")
def chain():
    g = {}
    for crop in MILLETS:
        x = {"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Loamy", "Crop Type": crop.replace("_", " ").title(), "Nitrogen": 300, "Phosphorous": 8, "Potassium": 200, "npk_unit": "kg/ha"}; f = inf(FERT, x).json()["result"]["fertilizer"]; g[crop] = [f, c.post("/api/fertilizer/dose", json={"fertilizer": f, "crop": x["Crop Type"], "area": 1}).json()["dose"]["total_kg"]]
    return len(g) == 7, g
s.check("INT-01", I, "Every crop from Module 3 goes through Module 4 and the dose calculator", "7 crops, soil 300-8-200 kg/ha", "7 products and doses", "specification", chain, "P01", "High")
s.check("INT-02", I, "Module 3's crop name is accepted by Module 4 as it is", {"Crop Type": "pearl_millet", "npk_unit": "kg/ha"}, "HTTP 200, or a shared list of names", "QA criterion", lambda: ((r := inf(FERT, {**X4, "Nitrogen": 300, "Phosphorous": 8, "Potassium": 200, "npk_unit": "kg/ha", "Crop Type": "pearl_millet"})).status_code == 200, st(r)), "QA", "Low")
def flow(x, ctx=None):
    res = inf(CROP, x).json()["result"]; v = c.post(f"/api/verify/{CROP}", json={"features": x, "result": res, "context": ctx or {}}).json(); return res, v
BAD = (("pH", -1), ("pH", 15), ("pH", 75), ("Humidity", -5), ("Humidity", 150), ("Temperature", -60), ("Temperature", 95), ("Rainfall", -100), ("Rainfall", 50000), ("pH", "NaN"), ("Rainfall", "Infinity"))
def warned():
    # refused by the model (the page shows the message), or answered and listed by the range check
    miss = [f"{f} = {v}" for f, v in BAD if not ((q := inf(CROP, {**X3, f: v})).status_code == 400 and f in q.text) and (q.status_code != 200 or f not in [o["feature"] for o in flow({**X3, f: v})[1]["range_check"]["outside"]])]; return not miss, f"{len(BAD) - len(miss)}/{len(BAD)} flagged" + (f", missed: {miss}" if miss else "")
s.check("INT-05", I, "Every impossible value is refused by name or flagged on the dashboard", "11 impossible values of pH, temperature, humidity and rainfall", "HTTP 400 that names the field, or the field listed as outside the range", "QA criterion", warned, "QA", "High")
def rajasthan():
    g = {}
    for d in ("Barmer", "Jodhpur", "Nagaur", "Churu", "Jaipur"):
        res, v = flow({"N": 0, "P": 0, "K": 0, "npk_unit": "kg/ha", **{f: loc[d][f] for f in FEATURES[3:]}}, {"state": "Rajasthan", "district": d, "season": "kharif", "soil_type": "sandy"}); g[d] = [res["crop"], v["context_check"]["pick"]["crop"], v["context_check"]["pick"]["reason"]]
    return all(a == b == "pearl_millet" for a, b, _ in g.values()), g
s.check("INT-06", I, "Rajasthan farmer on sandy soil ends with pearl millet", "real season weather of 5 districts, kharif, sandy", "model and final pick: pearl_millet", "external", rajasthan, "S01, S02", "High")
def season():
    p = loc["Jodhpur"]
    try: v = live.fetch_season(p["lat"], p["lon"])["values"]
    except Exception as e: return NOT_EXECUTED, "not run", f"NASA POWER not reachable: {e}"
    return all(abs(v[k] - p[k]) <= t for k, t in (("Temperature", .3), ("Humidity", 1), ("Rainfall", 5))), v
s.check("INT-03", I, "Live season weather for Jodhpur equals an independent query", "live.fetch_season (one NASA POWER call)", {k: loc["Jodhpur"][k] for k in ("Temperature", "Humidity", "Rainfall")}, "external", season, "S17", "High")
s.skip("API-20", A, "Gemini second opinion gives a usable answer", "verify with ai = true", "verdict, best crop and reasons in both languages", "Would spend the team's Gemini quota and send data outside; Gemini is also not an authority", "P01")
s.skip("INT-04", I, "Values from the NPK sensor reach both modules", "Arduino on USB", "live values in the form", "No sensor connected", "P01")
s.save()
