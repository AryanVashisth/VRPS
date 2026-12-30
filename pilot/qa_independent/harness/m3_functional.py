"""Module 3 (crop recommendation): artifacts, functional behaviour, edge cases, robustness."""
import hashlib, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np, onnx, pandas as pd

from common import *
from module_03_crop_recommendation.src.infer import CropRecommendationModel, CROP_NAMES_HI

s = Suite("m3_functional", "M3 Crop")
m = CropRecommendationModel()
ART = M3 / "artifacts"
schema, manifest = (json.loads((ART / f).read_text(encoding="utf-8")) for f in ("schema.json", "manifest.json"))
BASE = {"N": 40, "P": 20, "K": 20, "pH": 7.5, "Temperature": 31.0, "Humidity": 50.0, "Rainfall": 400.0}  # README example
MOIST = {"N": 60, "P": 30, "K": 30, "pH": 6.5, "Temperature": 26.0, "Humidity": 75.0, "Rainfall": 900.0}
brief = lambda o: {"crop": o["crop"], "confidence": round(o["confidence"], 3), "npk_used": o["npk_used"]}
C, F, E, R = "Artifact integrity", "Functional correctness", "Edge cases", "Robustness"

# ------------------------------------------------------------ artifacts
def hashes():
    bad = {f: "differs" for f in ("crop_recommendation_v1.onnx", "schema.json", "labels.json") if hashlib.sha256((ART / f).read_bytes()).hexdigest() != manifest[f]}
    lf = {f: hashlib.sha256((ART / f).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == manifest[f] or hashlib.sha256((ART / f).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest() == manifest[f] for f in bad}
    return not bad, bad or "all 3 match", f"matches after newline conversion: {lf}" if bad else ""
s.check("M3-ART-01", C, "Shipped files match manifest checksums", "SHA-256 of model, schema, labels", "all equal manifest.json", "specification", hashes, "P01", "Medium")
s.check("M3-ART-02", C, "Seven millet labels, same in labels.json and schema", "labels.json, schema.json", MILLETS, "specification", lambda: (list(m.labels.values()) == MILLETS == [x["name"] for x in schema["labels"]], list(m.labels.values())), "P01", "High")
def graph():
    g = onnx.load(str(ART / "crop_recommendation_v1.onnx")); onnx.checker.check_model(g)
    i, o = m.session.get_inputs()[0], [x.type for x in m.session.get_outputs()]
    return i.shape[1] == 7 and i.type == "tensor(float)" and o == ["tensor(int64)", "tensor(float)"], {"input": [i.shape, i.type], "outputs": o}
s.check("M3-ART-03", C, "ONNX graph is valid with the documented interface", "onnx.checker + session signature", "float32[?,7] in; int64 label and float32 probabilities out", "specification", graph, "P01", "High")
vers = lambda: {"schema": schema["version"], "manifest": manifest["version"], "metrics": json.loads((M3 / "results/metrics.json").read_text(encoding="utf-8"))["version"]}
s.check("M3-ART-04", C, "Version number is consistent", "schema, manifest, metrics", "3.1.0 everywhere", "specification", lambda: (set(vers().values()) == {"3.1.0"}, vers()), "P01", "Low")
rows = lambda: {"dataset": len(pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv")), "real_places": len(pd.read_csv(M3 / "data/processed/real_places_v1.csv"))}
s.check("M3-ART-05", C, "Manifest row counts match the data files", "row counts", {"dataset": 2100, "real_places": 1278}, "specification", lambda: (rows() == {"dataset": manifest["dataset_rows"], "real_places": manifest["real_place_rows"]}, rows()), "P01", "Low")
s.check("M3-ART-06", C, "Legacy copy models/crop_rf.onnx is the same model", "byte comparison", "identical to the artifact (README)", "specification", lambda: ((M3 / "models/crop_rf.onnx").read_bytes() == (ART / "crop_recommendation_v1.onnx").read_bytes(), "identical" if (M3 / "models/crop_rf.onnx").read_bytes() == (ART / "crop_recommendation_v1.onnx").read_bytes() else "different"), "P01", "Low")

# ------------------------------------------------------------ functional
KEYS = {"crop_id", "crop", "crop_hi", "confidence", "probabilities", "top3", "names_hi", "npk_used", "model_version"}
s.check("M3-FUN-01", F, "README example recommends pearl millet for a hot dry place", BASE, "pearl_millet", "specification", lambda: ((o := m.predict_one(BASE))["crop"] == "pearl_millet", brief(o)), "P01", "High")
s.check("M3-FUN-02", F, "Answer has every documented field", BASE, sorted(KEYS), "specification", lambda: (KEYS <= set(o := m.predict_one(BASE)), sorted(o)), "P01")
def sane():
    rng, bad = np.random.default_rng(0), []
    for _ in range(300):
        x = dict(zip(FEATURES, map(float, rng.uniform([0, 0, 0, 4.5, 15, 30, 150], [120, 80, 50, 8.5, 38, 90, 1500]))))
        o = m.predict_one(x); p = o["probabilities"]; v = list(p.values())
        ok = abs(sum(v) - 1) < 1e-4 and all(0 <= q <= 1 for q in v) and set(p) == set(MILLETS) and v == sorted(v, reverse=True) and o["crop"] == next(iter(p)) and o["confidence"] == v[0] and [t["crop"] for t in o["top3"]] == list(p)[:3]
        bad += [] if ok else [x]
    return not bad, f"{300 - len(bad)}/300 answers consistent", str(bad[:1])if bad else ""
s.check("M3-FUN-03", F, "Probabilities, ranking, top 3 and label agree", "300 random valid inputs", "sum 1, 7 crops, sorted, label = highest probability, confidence = its probability", "specification", sane, "P01", "High")
s.check("M3-FUN-04", F, "Every crop has a Hindi name", MILLETS, "7 names in Devanagari", "specification", lambda: (all(any("\u0900" <= ch <= "\u097f" for ch in CROP_NAMES_HI.get(c, "")) for c in MILLETS), CROP_NAMES_HI), "P01", "Low")
noNPK = {**MOIST, "N": None, "P": None, "K": None}
for i, unit in enumerate(("kg/ha", "mg/kg"), 5):
    s.check(f"M3-FUN-0{i}", F, f"Soil reading in {unit} does not choose the crop", {**MOIST, "N": 280, "P": 15, "K": 200, "npk_unit": unit}, "npk_used False and same probabilities as without N, P, K", "specification",
            lambda u=unit: ((o := m.predict_one({**MOIST, "N": 280, "P": 15, "K": 200, "npk_unit": u}))["npk_used"] is False and o["probabilities"] == m.predict_one(noNPK)["probabilities"], brief(o)), "P01", "High")
s.check("M3-FUN-07", F, "A small soil value marked mg/kg is still not read as a dose", {**MOIST, "N": 40, "P": 20, "K": 20, "npk_unit": "mg/kg"}, "npk_used False", "specification", lambda: ((o := m.predict_one({**MOIST, "N": 40, "P": 20, "K": 20, "npk_unit": "mg/kg"}))["npk_used"] is False, brief(o)), "P01", "High")
def dose_edges():
    got = {str(v): m.predict_one({**MOIST, "N": v[0], "P": v[1], "K": v[2]})["npk_used"] for v in ((120, 80, 50), (120.1, 80, 50), (120, 80.1, 50), (120, 80, 50.1), (0, 0, 0))}
    return list(got.values()) == [True, False, False, False, True], got
s.check("M3-FUN-08", F, "Limits of a fertilizer dose (120-80-50) are applied exactly", "120-80-50, each value +0.1, and 0-0-0", [True, False, False, False, True], "specification", dose_edges, "P01")
s.check("M3-FUN-09", F, "One missing nutrient switches the whole N-P-K vote off", {**MOIST, "K": None}, "npk_used False, answer equals no N-P-K", "specification", lambda: ((o := m.predict_one({**MOIST, "K": None}))["npk_used"] is False and o["probabilities"] == m.predict_one(noNPK)["probabilities"], brief(o)), "P01")
s.check("M3-FUN-10", F, "Batch call equals single calls", "predict_many on 2 rows", "identical answers", "specification", lambda: (m.predict_many([BASE, MOIST]) == [m.predict_one(BASE), m.predict_one(MOIST)], "identical"), "P01")

env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
def cli(*args, stdin=""):
    r = subprocess.run([sys.executable, *args], cwd=M3, capture_output=True, input=stdin, encoding="utf-8", errors="replace", env=env, timeout=60)
    return r.returncode, r.stdout.strip(), r.stderr.strip()
FULL = ["--n", "40", "--p", "20", "--k", "20", "--ph", "7.5", "--temperature", "31", "--humidity", "50", "--rainfall", "400"]
def c1():
    rc, out, err = cli("predict.py", *FULL); return rc == 0 and "pearl_millet" in out, f"exit {rc}: {out[:200] or err[-200:]}"
def c2():
    rc, out, err = cli("-m", "src.infer", *FULL); return rc == 0 and '"crop": "pearl_millet"' in out, f"exit {rc}: {(out[:120] if rc == 0 else err.splitlines()[-1])}"
def c3():
    rc, out, err = cli("-X", "utf8", "-m", "src.infer", "--n", "10", "--p", "5"); shown = "demo" in (out + err).lower() or "missing" in (out + err).lower()
    return rc != 0 or shown, f"exit {rc}, prints a recommendation ({json.loads(out)['crop']}) for the built-in sample, no message" if rc == 0 and not shown else f"exit {rc}"
def c4():
    rc, out, err = cli("predict.py", *FULL[:-1], "lots"); return rc == 2, f"exit {rc}: {err.splitlines()[-1]}"
s.check("M3-CLI-01", F, "README command predict.py works", " ".join(FULL), "exit 0, pearl_millet", "specification", c1, "P01", "High")
s.check("M3-CLI-02", F, "README command python -m src.infer works when its output is piped or saved (Windows)", "python -m src.infer <7 values> > file", "exit 0 and JSON with the Hindi names", "specification", c2, "P01", "Low")
s.check("M3-CLI-03", F, "python -m src.infer with only some values asks for the rest", "--n 10 --p 5 (5 values missing)", "error, or a message that a demo is shown", "QA criterion", c3, "QA", "Medium")
s.check("M3-CLI-04", F, "Text instead of a number is refused on the command line", "--rainfall lots", "exit code 2 with a message", "QA criterion", c4, "QA")

# ------------------------------------------------------------ edge cases
s.check("M3-EDG-01", E, "Missing field is refused", "no Rainfall key", "error that names the field", "QA criterion", lambda: refused(lambda: m.predict_one({k: v for k, v in BASE.items() if k != "Rainfall"})), "QA", "High")
s.check("M3-EDG-02", E, "Empty request is refused", {}, "error", "QA criterion", lambda: refused(lambda: m.predict_one({})), "QA", "High")
s.check("M3-EDG-03", E, "Unknown N-P-K unit is refused", {**BASE, "npk_unit": "lb/acre"}, "error that lists the units", "QA criterion", lambda: refused(lambda: m.predict_one({**BASE, "npk_unit": "lb/acre"})), "QA")
s.check("M3-EDG-04", E, "Text in a number field is refused", {**BASE, "pH": "acidic"}, "error", "QA criterion", lambda: refused(lambda: m.predict_one({**BASE, "pH": "acidic"})), "QA")
s.check("M3-EDG-05", E, "Number written as text gives the same answer", {**BASE, "pH": "7.5"}, "same as pH 7.5", "QA criterion", lambda: (m.predict_one({**BASE, "pH": "7.5"}) == m.predict_one(BASE), "same answer"), "QA", "Low")
s.check("M3-EDG-06", E, "Negative N-P-K is not used", {**BASE, "N": -40}, "refused, or npk_used False", "QA criterion", lambda: ((o := m.predict_one({**BASE, "N": -40}))["npk_used"] is False, brief(o)), "QA")
IMPOSSIBLE = [("pH", -1, "pH below 0"), ("pH", 15, "pH above 14"), ("pH", 75, "pH typed without the decimal point"), ("Humidity", -5, "negative humidity"), ("Humidity", 150, "humidity above 100%"),
              ("Temperature", -60, "temperature of -60 C"), ("Temperature", 95, "temperature in Fahrenheit"), ("Rainfall", -100, "negative rainfall"), ("Rainfall", 50000, "rainfall of 50,000 mm"),
              ("Rainfall", float("inf"), "infinite rainfall"), ("Temperature", float("nan"), "temperature is NaN")]
def impossible(f, v):
    ok, out = refused(lambda: m.predict_one({**BASE, f: v}))
    if ok: return True, out
    flagged = [k for k in out if k in ("warnings", "warning", "flags", "out_of_range") and out[k]]  # an empty list is no warning
    return bool(flagged), f"accepted: {out['crop']} at {out['confidence']:.0%}, no warning"
for i, (f, v, what) in enumerate(IMPOSSIBLE, 7):
    s.check(f"M3-EDG-{i:02d}", E, f"Impossible value is refused or flagged: {what}", f"{f} = {v}, rest as README example", "error or a warning in the answer", "QA criterion", lambda f=f, v=v: impossible(f, v), "QA", "Medium")
def nothing():
    ok, out = refused(lambda: m.predict_one({f: None for f in FEATURES}))
    return ok, out if ok else f"accepted: {out['crop']} at {out['confidence']:.0%}, no warning"
s.check("M3-EDG-18", E, "Request with no values at all is refused", "all seven values None", "error: nothing to base a recommendation on", "QA criterion", nothing, "QA", "High")
loc = {p["district"]: p for p in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"]}
for i, name in enumerate(("Leh", "Sohra (Cherrapunji)"), 19):
    p = loc[name]; x = {"N": None, "P": None, "K": None, **{f: p[f] for f in FEATURES[3:]}}
    s.check(f"M3-EDG-{i}", E, f"Model says when a place suits none of the 7 millets: {name}", x, f"low-suitability flag ({p['authority']})", "external", lambda x=x: (bool((o := m.predict_one(x)).get("warnings")), f"{o['crop']} at {o['confidence']:.0%}, " + ("; ".join(o.get("warnings") or []) or "no suitability flag")), "S01, S17", "Medium")

def ordinary():
    f = [n for n, p in loc.items() if n not in ("Leh", "Sohra (Cherrapunji)") and m.predict_one({"N": None, "P": None, "K": None, **{f: p[f] for f in FEATURES[3:]}}).get("warnings")]
    return len(f) <= 1, f"{len(f)} of {len(loc) - 2} flagged {f or ''}"
s.check("M3-EDG-21", E, "No false alarm: districts that ICAR or DES name for a millet get no warning", "the 32 districts of M3-EXT", "at most 1 of 32 flagged", "QA criterion", ordinary, "S01, S17", "Medium")

# ------------------------------------------------------------ robustness
def strict():
    # added after mutation.py showed that "refused or flagged" does not notice when the hard limits are switched off
    bad = []; lim = json.loads((M3 / "artifacts/schema.json").read_text(encoding="utf-8"))["input_checks"]["limits"]
    for f, (lo, hi) in lim.items():
        bad += [f"{f} {v:g} accepted" for v in (lo - .1, hi + .1) if not refused(lambda: m.predict_one({**BASE, f: v}))[0]] + [f"{f} {v:g} refused" for v in (lo, hi) if refused(lambda: m.predict_one({**BASE, f: v}))[0]]
    return not bad and len(lim) == 4, f"{4 * len(lim) - len(bad)}/16 as documented", "; ".join(bad)
s.check("M3-EDG-22", E, "Documented hard limits are applied exactly", "pH 3-11, temperature -10-50, humidity 0-100, rain 0-12000: each limit and 0.1 beyond it", "8 limits accepted, 8 values beyond refused", "specification", strict, "P01", "High")
s.check("M3-ROB-01", R, "Same input, same answer", "README example x 100", "1 distinct answer", "QA criterion", lambda: ((n := len({json.dumps(m.predict_one(BASE)) for _ in range(100)})) == 1, f"{n} distinct"), "QA", "High")
s.check("M3-ROB-02", R, "Order of the fields and extra fields do not matter", "reversed keys + field 'farmer'", "same answer", "QA criterion", lambda: (m.predict_one({**dict(reversed(BASE.items())), "farmer": "x"}) == m.predict_one(BASE), "same answer"), "QA")
def threads():
    xs = [{**BASE, "Rainfall": 300 + 10 * i} for i in range(80)]; ref = [m.predict_one(x) for x in xs]
    with ThreadPoolExecutor(8) as ex: got = list(ex.map(m.predict_one, xs * 5))
    return got == ref * 5, f"{sum(a == b for a, b in zip(got, ref * 5))}/400 equal"
s.check("M3-ROB-03", R, "8 threads on one model give the single-thread answers", "400 calls", "400/400 equal", "QA criterion", threads, "QA", "High")
places = pd.read_csv(M3 / "data/reference/real_test_places.csv")
def noise():
    rng = np.random.default_rng(SEED); X = np.repeat(places[FEATURES].to_numpy(float), 20, axis=0); Z = X.copy()
    Z[:, 3] += rng.normal(0, .1, len(Z)); Z[:, 4] += rng.normal(0, .5, len(Z)); Z[:, 5] += rng.normal(0, 2, len(Z)); Z[:, 6] *= 1 + rng.normal(0, .03, len(Z))
    run = lambda A: m.session.run(None, {m._input: A.astype(np.float32)})
    a, pa = run(X); b, pb = run(Z); same = float((a == b).mean()); kept = float(np.mean([x in np.argsort(-q)[:3] for x, q in zip(a, pb)]))
    s.metrics["m3_noise"] = {"top1_unchanged": round(same, 4), "top1_still_in_top3": round(kept, 4)}
    return same >= .9 and kept >= .95, f"first choice unchanged {same:.1%}; still in top 3 {kept:.1%}"
s.check("M3-ROB-04", R, "Normal measuring error does not change the advice", "100 real places x 20 noisy copies: pH +/-0.1, 0.5 C, 2% RH, 3% rain (1 sd)", "first choice unchanged >= 90%, still in top 3 >= 95%", "QA criterion", noise, "QA")
prob = lambda c, **k: m.predict_one({"N": None, "P": None, "K": None, "pH": 7.0, "Temperature": 28, "Humidity": 65, "Rainfall": 600, **k})["probabilities"][c]
TREND = [("pearl_millet", dict(pH=7.5), dict(pH=5.0), "does not tolerate soil acidity (p.26)", dict(Temperature=31, Humidity=55, Rainfall=400)), ("pearl_millet", dict(Rainfall=450, Humidity=58), dict(Rainfall=1600, Humidity=85), "100-750 mm, no waterlogging (p.25)", dict(pH=7.0, Temperature=28)),
         ("finger_millet", dict(Rainfall=1000, Humidity=78), dict(Rainfall=220, Humidity=48), "moist climate, about 100 cm rain (p.74)", dict(Temperature=26, pH=6.2)), ("foxtail_millet", dict(Temperature=24), dict(Temperature=35), "grows better at 16-26 C (p.88)", dict(Rainfall=600)),
         ("proso_millet", dict(Rainfall=340, Humidity=48), dict(Rainfall=1300, Humidity=82), "330-350 mm is enough, drought resistant (p.102)", dict(Temperature=26, pH=6.0)), ("kodo_millet", dict(Temperature=28), dict(Temperature=17), "best at 25-35 C, slow below 20 C (p.110)", dict(Humidity=78, Rainfall=1000))]
def wet_note():
    p = lambda ph, t: " vs ".join(f"{prob('pearl_millet', pH=ph, Temperature=t, Humidity=h, Rainfall=r):.2f}" for r, h in ((450, 58), (1600, 85)))
    return f"Depends on temperature and pH. Dry vs wet at 30 C, pH 7: {p(7.0, 30)}; at 31 C, pH 7.5: {p(7.5, 31)}"
for i, (c, good, bad, why, base) in enumerate(TREND, 5):
    s.check(f"M3-ROB-{i:02d}", R, f"{c}: favourable conditions score higher than unfavourable", {"favourable": good, "unfavourable": bad, "rest": {"pH": 7.0, "Temperature": 28, "Humidity": 65, "Rainfall": 600, **base}}, f"higher probability when favourable: {why}", "external",
            lambda i=i, c=c, good=good, bad=bad, base=base: ((a := prob(c, **{**base, **good})) > (b := prob(c, **{**base, **bad})), f"{a:.3f} vs {b:.3f}", wet_note() if i == 6 else ""), "S01", "Medium" if i == 6 else "High")
s.skip("M3-ANR-01", "Mobile parity", "Android app gives the same crop as Python", "SelfTest on a phone", "same label and probabilities", "The Android app was left out: it needs a device or an emulator, and the request names the crop and fertilizer modules", "P01")
s.save()
