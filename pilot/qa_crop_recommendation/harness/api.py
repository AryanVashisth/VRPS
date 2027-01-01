"""The dashboard's web addresses for crop recommendation, called in-process with the key removed."""
from common import *
sys.path.insert(0, str(PILOT / "dashboard"))
import app, verify
os.environ.pop("GEMINI_API_KEY", None)
from fastapi.testclient import TestClient
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s, m, c = Suite("api"), CropRecommendationModel(), TestClient(app.app)
I = "Integration (API)"; U3 = "module_03_crop_recommendation"
V = {"N": 40, "P": 20, "K": 20, "pH": 7.3, "Temperature": 31.8, "Humidity": 56.1, "Rainfall": 308}
G = {"N": 40, "P": 20, "K": 20, "pH": 5.5, "Temperature": 27, "Humidity": 70, "Rainfall": 700, "value_source": "guide"}
inf = lambda x: c.post(f"/api/infer/{U3}", json={"features": x}); ver = lambda x, r, **k: c.post(f"/api/verify/{U3}", json={"features": x, "result": r, **k})
SP = "specification (dashboard/README.md)"
s.check("API-01", I, "Health lists the crop module as ready", "GET /api/health", "200, crop module ready", SP, lambda: ((r := c.get("/api/health")).status_code == 200 and U3 in r.json()["ready"], r.json()["ready"]), severity="High")
s.check("API-02", I, "Module list carries schema, sample and input order", "GET /api/modules", "7 inputs in model order", SP, lambda: (next(x for x in c.get("/api/modules").json() if x["id"] == U3)["feature_order"] == FEATURES, next(x for x in c.get("/api/modules").json() if x["id"] == U3)["feature_order"]))
s.check("API-03", I, "Prediction through the API equals the model", V, "identical result", SP, lambda: (inf(V).json()["result"] == m.predict_one(V), names(inf(V).json()["result"])), severity="High")
s.check("API-04", I, "Looked-up values through the API equal the model", G, "identical result", SP, lambda: (inf(G).json()["result"] == m.predict_one(G), names(inf(G).json()["result"])), severity="High")
def grid():
    import numpy as np
    rng = np.random.default_rng(SEED); bad = 0
    for _ in range(200):
        x = {"N": int(rng.integers(0, 121)), "P": int(rng.integers(0, 81)), "K": int(rng.integers(0, 51)), "pH": round(float(rng.uniform(4, 9)), 1), "Temperature": round(float(rng.uniform(16, 36)), 1), "Humidity": round(float(rng.uniform(36, 89)), 1), "Rainfall": int(rng.integers(150, 2500)), "value_source": str(rng.choice(["field", "guide"]))}
        bad += inf(x).json()["result"] != m.predict_one(x)
    return bad == 0, f"{200 - bad} of 200 identical"
s.check("API-05", I, "200 random fields: API and model agree", "random values, both value sources", "200 identical", "QA", grid, severity="High")
for i, (t, x) in enumerate({"pH 75": {**V, "pH": 75}, "text in pH": {**V, "pH": "abc"}, "missing input": {k: v for k, v in V.items() if k != "Rainfall"}, "unknown value source": {**V, "value_source": "x"}, "nested object": {**V, "pH": {"a": 1}}, "unknown unit": {**V, "npk_unit": "ppm?"}}.items(), 6):
    s.check(f"API-{i:02d}", I, f"Bad request is refused clearly: {t}", x, "HTTP 400 with a reason", SP, lambda x=x: ((r := inf(x)).status_code == 400 and len(r.json()["detail"]) > 15, f"{r.status_code}: {r.json()['detail']}"))
s.check("API-12", I, "Broken JSON is refused and the next request works", '{"features": {', "4xx, then 200", "QA", lambda: ((a := c.post(f"/api/infer/{U3}", content=b'{"features": {', headers={"content-type": "application/json"}).status_code) in (400, 422) and inf(V).status_code == 200, f"{a}, then {inf(V).status_code}"), severity="High")
s.check("API-13", I, "Unknown module", "POST /api/infer/module_99", "404", "QA", lambda: ((r := c.post("/api/infer/module_99", json={"features": V})).status_code == 404, r.status_code), severity="Low")
s.check("API-14", I, "Result check: a fitting crop is reported inside its range", G, "inside = true", SP, lambda: ((r := ver(G, inf(G).json()["result"]).json()["range_check"])["inside"] is True, {"crop": r["crop"], "inside": r["inside"], "fits": r["crops_fitting_all"]}))
def same_fit():
    import pandas as pd
    bad = [i for i, x in enumerate(pd.read_csv(M3 / "data/google_test_cases.csv")[FEATURES].to_dict("records")) if set(ver(x, (r := m.predict_one({**x, "value_source": "guide"}))).json()["range_check"]["crops_fitting_all"]) != set(r["fits_published_range"])]
    return not bad, f"{34 - len(bad)} of 34 agree"
s.check("API-15", I, "Result check and model list the same fitting millets", "34 looked-up cases", "34 of 34 agree", "QA (two implementations of one rule)", same_fit, severity="High")
s.check("API-16", I, "Result check counts an outside input", {**V, "Rainfall": 2000}, "Rainfall reported outside", SP, lambda: ("Rainfall" in str(o := ver({**V, "Rainfall": 2000}, {"crop": "pearl_millet"}).json()["range_check"]["outside"]), o))
s.check("API-17", I, "Result check accepts what the prediction accepts: one value not measured", {**V, "Humidity": None}, "HTTP 200 for both", "QA (consistency)", lambda: ((a := inf({**V, "Humidity": None})).status_code == 200 and (b := ver({**V, "Humidity": None}, a.json()["result"])).status_code == 200, f"prediction {a.status_code}, result check {b.status_code}: {str(b.json())[:160]}", "The page always sends all 7 values, so only other clients meet this."), severity="Low")
s.check("API-18", I, "Result check without a crop", {"result": {}}, "HTTP 400", SP, lambda: ((r := ver(V, {})).status_code == 400, f"{r.status_code}: {r.json()['detail']}"), severity="Low")
def ctx():
    st = next(k for k in c.get("/api/crop/context-options").json().values() if k); r = ver(V, inf(V).json()["result"], context={"state": "Rajasthan", "season": "Kharif"}); x = r.json().get("context_check")
    return r.status_code == 200 and bool(x), x
s.check("API-19", I, "State and season add local context", {"state": "Rajasthan", "season": "Kharif"}, "a context check is returned", SP, ctx)
def nokey():
    called = []; old = verify.urllib.request.urlopen; verify.urllib.request.urlopen = lambda *a, **k: called.append(1)
    try: r = ver(V, inf(V).json()["result"], ai=True).json()
    finally: verify.urllib.request.urlopen = old
    return not r["ai"]["ok"] and not called and bool(r["range_check"]), f"{r['ai']['error']} Requests sent: {len(called)}"
s.check("API-20", I, "Second opinion without a key: clear message, nothing sent", "ai = true, no key", "reason shown, 0 requests, range check still there", SP, nokey, severity="High")
s.skip("API-21", I, "Second opinion by Gemini with a real key", "ai = true, real key", "agrees or disagrees with a reason", "Would send data to an outside service and use the owner's quota.")
s.skip("API-22", "Mobile parity", "The Android app gives the same answers as Python", "the same inputs on a phone", "same first millet", "No model file is tracked in mobile_app and no Android device or emulator was used.")
s.save()
