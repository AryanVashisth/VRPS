"""Documented behaviour, files, edge cases and robustness of Module 3."""
import hashlib, subprocess, itertools, random
from concurrent.futures import ThreadPoolExecutor
from common import *
import numpy as np, pandas as pd
from module_03_crop_recommendation.src.infer import CropRecommendationModel, CROP_NAMES_HI

s, m = Suite("functional"), CropRecommendationModel()
ART = M3 / "artifacts"
schema = json.loads((ART / "schema.json").read_text(encoding="utf-8"))
R = schema["train"]["published_ranges"]
BASE = {"N": 40, "P": 20, "K": 20, "pH": 7.5, "Temperature": 31.0, "Humidity": 50.0, "Rainfall": 400.0}
MANY = {"N": 40, "P": 20, "K": 20, "pH": 5.5, "Temperature": 27.0, "Humidity": 70, "Rainfall": 700}
NONE = {"N": 60, "P": 30, "K": 30, "pH": 7.0, "Temperature": 30.0, "Humidity": 75, "Rainfall": 1500}
G = lambda v, **k: m.predict_one({**v, "value_source": "guide", **k})
P = m.predict_one
A, F, E, B = "Artifact integrity", "Functional correctness", "Edge cases", "Robustness"
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
SPEC = "specification (README, schema.json)"

# ---------------------------------------------------------------- files
man = json.loads((ART / "manifest.json").read_text(encoding="utf-8"))
for i, f in enumerate(("crop_recommendation_v1.onnx", "schema.json", "labels.json"), 1):
    s.check(f"ART-{i:02d}", A, f"{f} matches its manifest checksum", f, man[f][:16] + "...", SPEC, lambda f=f: (sha(ART / f) == man[f], sha(ART / f)[:16] + "..."), severity="High")
s.check("ART-04", A, "Seven millet labels, the same in labels.json and schema.json", "labels", MILLETS, SPEC,
        lambda: ([m.labels[i] for i in range(7)] == MILLETS == [l["name"] for l in schema["labels"]], [m.labels[i] for i in range(7)]), severity="High")
def onnx_ok():
    import onnx
    g = onnx.load(str(ART / "crop_recommendation_v1.onnx")); onnx.checker.check_model(g)
    shape = [d.dim_value or "n" for d in g.graph.input[0].type.tensor_type.shape.dim]
    return shape == ["n", 7] and [o.name for o in g.graph.output] == ["label", "probabilities"], {"input": shape, "outputs": [o.name for o in g.graph.output]}
s.check("ART-05", A, "ONNX graph is valid and has the documented interface", "onnx.checker", "input [n, 7], outputs label and probabilities", SPEC, onnx_ok, severity="High")
s.check("ART-06", A, "Input order is the documented one", "feature_order", FEATURES, SPEC, lambda: (m.feature_order == FEATURES, m.feature_order), severity="High")
def rows():
    a, b = len(pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv")), len(pd.read_csv(M3 / "data/processed/real_places_v1.csv"))
    return (a, b) == (man["dataset_rows"], man["real_place_rows"]), {"dataset": a, "real places": b}
s.check("ART-07", A, "Row counts in the manifest match the data files", "manifest", {"dataset": man["dataset_rows"], "real places": man["real_place_rows"]}, SPEC, rows)
def dupes():
    d = pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv")
    return d.duplicated(FEATURES + ["crop"]).sum() == 0 and d.groupby(FEATURES).crop.nunique().max() == 1, {"repeated rows": int(d.duplicated(FEATURES + ["crop"]).sum()), "same inputs, different millet": int((d.groupby(FEATURES).crop.nunique() > 1).sum())}
s.check("ART-08", A, "Training data has no repeated or contradictory rows", "2,100 rows", "0 and 0", "QA", dupes)
def leak():
    t, p = pd.read_csv(M3 / "data/reference/real_test_places.csv"), pd.read_csv(M3 / "data/processed/real_places_v1.csv")
    wx = ["Temperature", "Humidity", "Rainfall"]  # places in one NASA cell have identical weather; district -1 means "not in a district"
    out = {"shared districts": len((set(t.district_id) & set(p.district_id)) - {-1}), "shared weather cells": len(t.merge(p.astype({"Rainfall": float}), on=wx)), "shared records": len(set(t.record.astype(str)) & set(p.record.astype(str)))}
    return not any(out.values()), out
s.check("ART-09", A, "The 100 test places are not in the training places", "district, NASA weather cell, record id", "no overlap", SPEC, leak, severity="High")
s.check("ART-10", A, "The origin of the 2,100-row dataset is documented", "MODULE_NOTES.md", "a named, checkable source", "QA",
        lambda: (UNVERIFIED if "is not recorded" in (M3 / "docs/MODULE_NOTES.md").read_text(encoding="utf-8") else True,
                 "MODULE_NOTES.md says the source of the raw file is not recorded (exactly 300 rows per crop)", "Until the source is known, dataset accuracy says nothing certain about real fields."))

# ---------------------------------------------------------------- documented behaviour
s.check("FUN-01", F, "README example: hot, dry place gives pearl millet", BASE, "pearl_millet", SPEC, lambda: (P(BASE)["crop"] == "pearl_millet", P(BASE)["crop"]), severity="High")
def shape():
    for v in (BASE, MANY, NONE):
        o = P(v); p = o["probabilities"]; r = list(p)
        if not (abs(sum(p.values()) - 1) < 1e-5 and set(p) == set(MILLETS) and list(p.values()) == sorted(p.values(), reverse=True) and o["crop"] == r[0] and m.labels[o["crop_id"]] == o["crop"]
                and names(o) == r[:2] and names(o, "top3") == r[:3] and abs(o["confidence"] - p[r[0]]) < 1e-9): return False, o
    return True, "sum 1, sorted, label = first, recommended = first 2, top3 = first 3"
s.check("FUN-02", F, "Probabilities, ranking, label, top 2 and top 3 agree", "3 inputs", "consistent", SPEC, shape, severity="High")
s.check("FUN-03", F, "Every millet has a Hindi name", "CROP_NAMES_HI", "7 distinct Devanagari names", "QA", lambda: (set(CROP_NAMES_HI) == set(MILLETS) and len(set(CROP_NAMES_HI.values())) == 7 and all(any("\u0900" <= c <= "\u097f" for c in v) for v in CROP_NAMES_HI.values()), CROP_NAMES_HI))
s.check("FUN-04", F, "Hindi names are the correct ones", "ICAR common names", "सांवा, रागी, कंगनी, कोदो, कुटकी, बाजरा, चीना", "ICAR common names of the millets",
        lambda: (all(CROP_NAMES_HI[c].startswith(h) for c, h in zip(MILLETS, ("सांवा", "रागी", "कंगनी", "कोदो", "कुटकी", "बाजरा", "चीना"))), CROP_NAMES_HI), "ICAR-2025", "High")
for i, u in enumerate(("kg/ha", "mg/kg"), 5):
    def soil(u=u):
        a, b, c = P({**BASE, "N": 280, "P": 12, "K": 250, "npk_unit": u}), P({**BASE, "N": 10, "P": 60, "K": 5, "npk_unit": u}), P({**BASE, "N": None, "P": None, "K": None})
        return a["probabilities"] == b["probabilities"] == c["probabilities"] and not a["npk_used"], {"npk_used": a["npk_used"], "same answer for different soil values": a["probabilities"] == b["probabilities"]}
    s.check(f"FUN-{i:02d}", F, f"A soil reading in {u} does not choose the crop", {"N": 280, "P": 12, "K": 250, "npk_unit": u}, "npk_used false; answer does not depend on N, P, K", SPEC, soil, severity="High")
def dose_edge():
    big = schema["npk_units"]["largest_dose"]; on = P({**BASE, **big})["npk_used"]; off = [P({**BASE, **big, k: v + 1})["npk_used"] for k, v in big.items()]
    return on and not any(off), {"at the limit": on, "one above": off}
s.check("FUN-07", F, "The largest dose (120-80-50) counts as a dose, one more does not", schema["npk_units"]["largest_dose"], "used at the limit, not above", SPEC, dose_edge)
def many(v): o = [P(x) for x in v]; return m.predict_many(v) == o, "identical"
s.check("FUN-08", F, "Batch call equals single calls", "3 rows", "identical", "QA", lambda: many([BASE, MANY, NONE]))

# looked-up values (value_source = guide)
s.check("FUN-09", F, "No source given is the same as 'field'", "3 inputs", "identical", SPEC, lambda: (all(P(v) == P({**v, "value_source": "field"}) for v in (BASE, MANY, NONE)), "identical"))
def g_many(): o = G(MANY); return set(names(o)) == {"finger_millet", "little_millet", "barnyard_millet"} and o["crop"] == names(o)[0] and m.labels[o["crop_id"]] == o["crop"], names(o)
s.check("FUN-10", F, "Looked-up values: every millet that fits is listed", MANY, "finger, little and barnyard millet", SPEC, g_many, severity="High")
def g_rank(): q = [r["probability"] for r in G(MANY)["recommended"]]; return q == sorted(q, reverse=True), q
s.check("FUN-11", F, "Looked-up values: the millets are ordered by the model's match", MANY, "falling", SPEC, g_rank)
def g_none(): o = G(NONE); return not o["fits_published_range"] and len(names(o)) == 2 and o["warnings"][0].startswith("No millet's published range") and len(o["warnings"]) == len(o["warnings_hi"]), {"recommended": names(o), "warning": o["warnings"][0]}
s.check("FUN-12", F, "Looked-up values that fit nothing: 2 likeliest and a warning in both languages", NONE, "warning names the nearest millet and the input that is outside", SPEC, g_none, severity="High")
def g_near():
    o = G({"N": 20, "P": 20, "K": 10, "pH": 7.0, "Temperature": 24.5, "Humidity": 72, "Rainfall": 872}); n = {r["crop"]: r for r in o["near_range"]}
    return "little_millet" in n and n["little_millet"]["input"] == "pH" and n["little_millet"]["low"] == 5.0 and n["little_millet"]["high"] == 6.5, {c: r["input"] for c, r in n.items()}
s.check("FUN-13", F, "Looked-up values: a millet that misses by one input is named with that input", "pH 7.0, little millet 5.0-6.5", "little_millet: pH", SPEC, g_near)
def g_soil(): o = G({**BASE, "N": 280, "P": 12, "K": 250}, npk_unit="kg/ha"); w = ref_outside(BASE, R, soil=True); return set(o["fits_published_range"]) == {c for c in w if not w[c]}, o["fits_published_range"]
s.check("FUN-14", F, "Looked-up values: a soil reading is not compared with dose ranges", "N 280, P 12, K 250 kg/ha soil", sorted(c for c, v in ref_outside(BASE, R, soil=True).items() if not v), SPEC, g_soil)
def same_rule():
    """The page's range rule (infer.py) against the one inside the model (ONNX factor 0.3): a misfit counts 0.3 when some millet fits."""
    rng = np.random.default_rng(1); bad = 0
    for _ in range(400):
        c = MILLETS[rng.integers(7)]; v = {f: float(round(rng.uniform(*R[c][f]), 2)) for f in FEATURES}
        o, w = G(v), ref_outside(v, R); bad += set(o["fits_published_range"]) != {k for k in w if not w[k]}
    return bad == 0, f"{400 - bad} of 400 equal"
s.check("FUN-15", F, "Listed millets equal an independent calculation of the range rule", "400 inputs drawn inside published ranges", "400 of 400", "independent reimplementation", same_rule, severity="High")

def run(*a, script=("-m", "src.infer"), text=True):
    r = subprocess.run([sys.executable, *script, *a], cwd=M3, capture_output=True, timeout=90, stdin=subprocess.DEVNULL, env={k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")})
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
args = lambda v: [x for k, q in v.items() for x in (f"--{k.lower()}", str(q))]
CLI = {"CLI-01": ("README command predict.py prints the crop", lambda: (lambda r: (r[0] == 0 and "pearl_millet" in r[1], r[1].splitlines()[:2]))(run(*args(BASE), script=("predict.py",))), "pearl_millet"),
       "CLI-02": ("python -m src.infer prints valid JSON with Hindi names", lambda: (lambda r: (r[0] == 0 and json.loads(r[1])["crop_hi"] == "बाजरा", json.loads(r[1])["crop_hi"]))(run(*args(BASE))), "बाजरा"),
       "CLI-03": ("--source guide lists the millets that fit", lambda: (lambda r: (r[0] == 0 and len(json.loads(r[1])["fits_published_range"]) == 3, json.loads(r[1])["fits_published_range"]))(run(*args(MANY), "--source", "guide")), "3 millets"),
       "CLI-04": ("Only some values: the missing ones are named", lambda: (lambda r: (r[0] != 0 and "--rainfall" in r[2] and not r[1], r[2].strip().splitlines()[-1]))(run("--n", "40")), "error naming --rainfall"),
       "CLI-05": ("Text instead of a number is refused", lambda: (lambda r: (r[0] != 0 and "invalid float" in r[2], r[2].strip().splitlines()[-1]))(run("--n", "forty")), "error"),
       "CLI-06": ("An impossible value is refused without a traceback", lambda: (lambda r: (r[0] != 0 and "pH" in r[2] and "Traceback" not in r[2], r[2].strip().splitlines()[-1]))(run(*args({**BASE, "pH": 75}))), "error naming pH"),
       "CLI-07": ("predict.py refuses an impossible value without a traceback", lambda: (lambda r: (r[0] != 0 and "Traceback" not in r[2], r[2].strip().splitlines()[-1] + (" (with traceback)" if "Traceback" in r[2] else "")))(run(*args({**BASE, "pH": 75}), script=("predict.py",))), "clean error message")}
for k, (title, fn, want) in CLI.items():
    s.check(k, F, title, "command line", want, SPEC if k != "CLI-07" else "QA", fn, severity="Low" if k == "CLI-07" else "Medium")

# ---------------------------------------------------------------- edge cases
bad = [("pH", -1), ("pH", 15), ("pH", 75), ("pH", 2.9), ("pH", 11.1), ("Temperature", 88), ("Temperature", -60), ("Humidity", 101), ("Humidity", -5), ("Rainfall", -1), ("Rainfall", 50000),
       ("Rainfall", float("inf")), ("Temperature", float("nan")), ("pH", "acidic"), ("Rainfall", "1,200"), ("N", float("-inf")), ("N", [40]), ("Humidity", 10**400), ("pH", "")]
for i, (f, v) in enumerate(bad, 1):
    why = {("Temperature", 88): " (Fahrenheit)", ("pH", 75): " (decimal point forgotten)", ("Rainfall", "1,200"): " (with a comma)", ("Humidity", 10**400): ""}.get((f, v) if not isinstance(v, list) else None, "")
    vv = "1e400" if isinstance(v, int) and v > 10**300 else v
    s.check(f"EDG-{i:02d}", E, f"Impossible value is refused: {f} = {vv!r}{why}", {f: str(vv)}, "refused, not answered", "QA; limits in schema.json", lambda f=f, v=v: refused(lambda: P({**BASE, f: v})), severity="High")
k = len(bad)
def add(title, given, want, fn, sev="Medium", basis="QA"):
    global k; k += 1; s.check(f"EDG-{k:02d}", E, title, given, want, basis, fn, severity=sev)
for f in ("pH", "Rainfall"): add(f"Field left out of the request is refused: {f}", f"no {f}", "refused, names the field", lambda f=f: (lambda r: (r[0] and f in r[1], r[1]))(refused(lambda: P({x: v for x, v in BASE.items() if x != f}))))
add("Empty request is refused", {}, "refused", lambda: refused(lambda: P({})))
add("No pH and no weather: refused", "only N, P, K", "refused", lambda: refused(lambda: P({**BASE, "pH": None, "Temperature": None, "Humidity": None, "Rainfall": None})), "High")
for f in ("pH", "Temperature", "Humidity", "Rainfall"):
    add(f"{f} not measured: answered with a warning", {f: None}, f"answer and a warning about {f}", lambda f=f: (lambda o: (len(o["warnings"]) == 1 and f in o["warnings"][0], o["warnings"]))(P({**BASE, f: None})))
add("Unknown unit is refused", "npk_unit = lb/acre", "refused", lambda: refused(lambda: P({**BASE, "npk_unit": "lb/acre"})))
add("Unknown value source is refused", "value_source = web", "refused", lambda: refused(lambda: P({**BASE, "value_source": "web"})))
add("Numbers sent as text give the same answer", "'40', ' 7.5 '", "same answer", lambda: (P({f: f" {v} " for f, v in BASE.items()})["probabilities"] == P(BASE)["probabilities"], "same"))
add("Numbers in Devanagari digits give the same answer", "४०", "same answer", lambda: (P({**BASE, "N": "४०"})["probabilities"] == P(BASE)["probabilities"], "same"))
add("True / False is not accepted as a number", {"pH": True, "Humidity": True}, "refused", lambda: refused(lambda: P({**BASE, "Humidity": True})), "Low")
add("Negative N, P, K is not used as a dose", {"N": -5}, "refused, or npk_used false", lambda: (not P({**BASE, "N": -5})["npk_used"], {"npk_used": P({**BASE, "N": -5})["npk_used"]}))
add("A 'dose' far above any recommendation is flagged", {"N": 900, "npk_unit": "dose"}, "refused, or a warning", lambda: (bool(P({**BASE, "N": 900})["warnings"]), {"npk_used": P({**BASE, "N": 900})["npk_used"], "warnings": P({**BASE, "N": 900})["warnings"]}, "The value is left out (npk_used = false) without a warning in the answer; the dashboard adds a note that calls it a soil reading."), "Low")
def lim():
    out = {}
    for f, (lo, hi) in schema["input_checks"]["limits"].items():
        out[f] = [not refused(lambda v=v: P({**BASE, f: v}))[0] for v in (lo, hi)] + [refused(lambda v=v: P({**BASE, f: v}))[0] for v in (lo - .01, hi + .01)]
    return all(all(v) for v in out.values()), out
add("Hard limits are applied exactly (16 checks)", schema["input_checks"]["limits"], "accepted at the limit, refused 0.01 outside", lim, "High", SPEC)
def seen():
    out = {}
    for f, (lo, hi) in schema["input_checks"]["seen"].items():
        w = lambda v: any(x.startswith(f) for x in P({**BASE, f: v})["warnings"]); out[f] = [not w(lo), not w(hi), w(lo - .2), w(hi + .2)]
    return all(all(v) for v in out.values()), out
add("Warning limits are applied exactly (16 checks)", schema["input_checks"]["seen"], "no warning at the limit, warning 0.2 outside", seen, "Medium", SPEC)
for c in MILLETS:
    def ends(c=c):
        wrong = [(f, e) for f in FEATURES for e in (0, 1) if c not in G({x: R[c][x][e] if x == f else sum(R[c][x]) / 2 for x in FEATURES})["fits_published_range"]]
        wrong += [(f, e, "just outside") for f in FEATURES for e in (0, 1) if c in G({x: R[c][x][e] + (.05 if e else -.05) if x == f else sum(R[c][x]) / 2 for x in FEATURES})["fits_published_range"]]
        return not wrong, wrong or "28 of 28 as expected"
    add(f"Ends of the published ranges: {nice(c)} (28 checks)", "each input at its low and high end, and 0.05 outside", "inside fits, outside does not", ends, "High", SPEC)
add("Rainfall typed in cm instead of mm is flagged", {"Rainfall": 60}, "warning or refusal", lambda: (bool(P({**BASE, "Rainfall": 60})["warnings"]), P({**BASE, "Rainfall": 60})["warnings"]))
add("Temperature and humidity swapped is flagged", {"Temperature": 50, "Humidity": 31}, "warning or refusal", lambda: (bool(P({**BASE, "Temperature": 50, "Humidity": 31})["warnings"]), P({**BASE, "Temperature": 50, "Humidity": 31})["warnings"]))

# ---------------------------------------------------------------- robustness
rng = np.random.default_rng(SEED)
def rnd(): return {"N": float(rng.uniform(0, 150)), "P": float(rng.uniform(0, 90)), "K": float(rng.uniform(0, 60)), "pH": float(rng.uniform(3, 11)), "Temperature": float(rng.uniform(-10, 50)), "Humidity": float(rng.uniform(0, 100)), "Rainfall": float(rng.uniform(0, 12000))}
def fuzz():
    bad = []
    for i in range(3000):
        v = rnd(); o = P({**v, "value_source": "guide" if i % 2 else "field"}); q = list(o["probabilities"].values())
        if not (all(math.isfinite(x) and 0 <= x <= 1 for x in q) and abs(sum(q) - 1) < 1e-4 and o["crop"] in MILLETS and o["recommended"]): bad.append(v)
    return not bad, f"{3000 - len(bad)} of 3000 valid"
s.check("ROB-01", B, "Random valid inputs always give a valid answer", "3,000 random inputs over the whole accepted space", "3000 of 3000", "QA", fuzz, severity="High")
s.check("ROB-02", B, "Same input, same answer", "200 repeats", "1 distinct answer", "QA", lambda: (lambda n: (n == 1, f"{n} distinct"))(len({json.dumps(P(MANY)) for _ in range(200)})))
s.check("ROB-03", B, "Order of the fields and extra fields do not matter", "reversed order, 2 unknown fields", "same answer", "QA", lambda: (P({**dict(reversed(BASE.items())), "x": 1, "crop": "rice"}) == P(BASE), "same"))
def threads():
    v = [rnd() for _ in range(300)]; a = [P(x)["probabilities"] for x in v]
    with ThreadPoolExecutor(8) as ex: b = list(ex.map(lambda x: P(x)["probabilities"], v))
    return a == b, "300 of 300 equal" if a == b else "differs"
s.check("ROB-04", B, "8 threads on one model give the single-thread answers", "300 inputs", "equal", "QA", threads)
def mutate(): v = dict(BASE, value_source="guide"); w = dict(v); P(v); return v == w, "unchanged"
s.check("ROB-05", B, "The caller's input is not changed", BASE, "unchanged", "QA", mutate)
T = pd.read_csv(M3 / "data/reference/real_test_places.csv")
def noise():
    r = np.random.default_rng(7); same = top2 = n = 0
    for v in T[FEATURES].to_dict("records"):
        v = {**v, "N": None, "P": None, "K": None}; a = P(v)
        for _ in range(20):
            o = P({**v, "pH": float(np.clip(v["pH"] + r.normal(0, .2), 3, 11)), "Temperature": v["Temperature"] + float(r.normal(0, .5)), "Humidity": float(np.clip(v["Humidity"] + r.normal(0, 3), 0, 100)), "Rainfall": v["Rainfall"] * float(r.uniform(.9, 1.1))})
            same += o["crop"] == a["crop"]; top2 += a["crop"] in names(o); n += 1
    s.metrics["noise"] = {"n": n, "first_unchanged": round(same / n, 4), "first_still_in_top2": round(top2 / n, 4)}; return same / n, top2 / n
n1, n2 = noise()
NO = "100 test places x 20: pH sd 0.2, temperature sd 0.5 C, humidity sd 3 points, rain +/-10%"
s.check("ROB-06", B, "Normal measuring error: the first millet stays", NO, "at least 90%", "QA threshold", lambda: (n1 >= .9, f"{n1:.1%}"))
s.check("ROB-07", B, "Normal measuring error: the first millet stays in the top 2 shown", NO, "at least 95%", "QA threshold", lambda: (n2 >= .95, f"{n2:.1%}"))
grow = lambda c, **k: float(np.mean([P({**BASE, "N": None, "P": None, "K": None, "pH": ph, **k})["probabilities"][c] for ph in (6.0, 6.5, 7.0, 7.5)]))
DIR = [("pearl_millet", "hot and dry against cool and wet", dict(Temperature=31, Humidity=55, Rainfall=450), dict(Temperature=23, Humidity=82, Rainfall=1300), "ICAR-2025", "25-30 C, 100-750 mm, no waterlogging"),
       ("pearl_millet", "450 mm against 1,500 mm of rain", dict(Temperature=30, Humidity=70, Rainfall=450), dict(Temperature=30, Humidity=70, Rainfall=1500), "ICAR-2025", "cultivated with 100-750 mm"),
       ("finger_millet", "moist and mild against hot and dry", dict(Temperature=26, Humidity=78, Rainfall=1000), dict(Temperature=33, Humidity=48, Rainfall=300), "ICAR-2025", "prefers moist climates, about 100 cm"),
       ("kodo_millet", "warm and wet against cool and dry", dict(Temperature=26, Humidity=80, Rainfall=1100), dict(Temperature=20, Humidity=50, Rainfall=300), "KUMAR-2018", "25-27 C, 800-1200 mm"),
       ("proso_millet", "350 mm against 1,300 mm of rain", dict(Temperature=25, Humidity=50, Rainfall=350), dict(Temperature=25, Humidity=82, Rainfall=1300), "KUMAR-2018", "20-50 cm"),
       ("foxtail_millet", "24 C against 34 C", dict(Temperature=24, Humidity=65, Rainfall=550), dict(Temperature=34, Humidity=65, Rainfall=550), "ICAR-2025", "better at 16-26 C"),
       ("barnyard_millet", "pH 6 against pH 8.5", None, None, "KUMAR-2018", "pH 4.6-7.4")]
for i, (c, t, good, poor, src, why) in enumerate(DIR, 8):
    def d(c=c, good=good, poor=poor):
        a, b = (grow(c, **good), grow(c, **poor)) if good else tuple(P({**BASE, "N": None, "P": None, "K": None, "pH": ph, "Temperature": 27, "Humidity": 75, "Rainfall": 750})["probabilities"][c] for ph in (6.0, 8.5))
        return a > b, f"{a:.3f} against {b:.3f}"
    s.check(f"ROB-{i:02d}", B, f"{nice(c)}: suitable conditions score higher ({t})", why, "higher in the suitable conditions", "direction stated by the source", d, src)
s.save()
