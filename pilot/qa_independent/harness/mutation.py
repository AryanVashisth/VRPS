"""Does the harness notice faults? Known faults are planted in a temporary copy of the application, one at a time.

The application itself is never touched. dashboard/.env is not copied. A fault counts as caught when a case that
passed on the clean copy stops passing. The checksum case is ignored, because it would notice any change to a file.
"""
import json, shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from common import *

s = Suite("mutation", "Harness")
M = "Harness self-test"
D3, D4 = "module_03_crop_recommendation", "module_04_fertilizer_recommendation"
FAULTS = [  # title, file, text, replacement, suites to run
 ("Low and High soil factors swapped", f"{D4}/artifacts/dose_table.json", lambda t: (d := json.loads(t), d["soil_test"]["dose_factor"].update(Low=.75, High=1.25), json.dumps(d, ensure_ascii=False))[2], None, ["m4_functional", "m4_external"]),
 ("mg/kg not converted to kg/ha", f"{D4}/artifacts/dose_table.json", lambda t: (d := json.loads(t), d["soil_test"]["to_kg_per_ha"].update({"mg/kg": 1.0}), json.dumps(d, ensure_ascii=False))[2], None, ["m4_functional", "m4_external"]),
 ("Outdated DAP price", f"{D4}/artifacts/dose_table.json", lambda t: (d := json.loads(t), d["fertilizers"]["DAP"].update(price_per_bag=1200), json.dumps(d, ensure_ascii=False))[2], None, ["m4_functional", "m4_external"]),
 ("Limit value counted as Low", f"{D4}/src/need.py", '"Low" if kg_per_ha < low', '"Low" if kg_per_ha <= low', ["m4_functional"]),
 ("Whole nitrogen dose at sowing", f"{D4}/src/need.py", 'need["N"] *= rules["n_share_at_sowing"]', "pass", ["m4_functional"]),
 ("Acres and hectares mixed up", f"{D4}/src/dose.py", 'kg_per_acre = kg_per_ha * table["hectare_per_acre"]', 'kg_per_acre = kg_per_ha / table["hectare_per_acre"]', ["m4_functional"]),
 ("Potash top-up forgotten", f"{D4}/src/dose.py", 'if gap["K2O"]:', "if False:", ["m4_functional", "m4_external"]),
 ("Negative N-P-K accepted", f"{D4}/src/infer.py", "if min(n, p, k) < 0:", "if False:", ["m4_functional"]),
 ("Temperature and humidity swapped", f"{D3}/src/infer.py", "row = [np.nan if soil", "value['Temperature'], value['Humidity'] = value['Humidity'], value['Temperature']\n        row = [np.nan if soil", ["m3_functional"]),
 ("Impossible values accepted", f"{D3}/src/infer.py", "if value[f] < low or value[f] > high:", "if False:", ["m3_functional"]),
 ("Warnings switched off", f"{D3}/src/infer.py", "return english, hindi", "return [], []", ["m3_functional"]),
 ("Soil reading used as a dose", f"{D3}/src/infer.py", 'soil = unit != self.npk_units["model"]', "soil = False", ["m3_functional"]),
 ("Two crop labels swapped", f"{D3}/artifacts/labels.json", lambda t: (d := json.loads(t), a := [k for k, x in d.items() if x == "pearl_millet"][0], b := [k for k, x in d.items() if x == "finger_millet"][0], d.update({a: "finger_millet", b: "pearl_millet"}), json.dumps(d))[4], None, ["m3_functional"]),
]
IGNORE = {"M3-ART-01", "M4-ART-01"}
with tempfile.TemporaryDirectory(prefix="qa_mutants_", ignore_cleanup_errors=True) as tmp:
    tmp = Path(tmp); files = [f for f in subprocess.run(["git", "ls-files", "-z", "--", D3, D4], cwd=PILOT, capture_output=True, check=True).stdout.decode().split("\0") if f and (PILOT / f).is_file()]
    def copy(name):
        for f in files: (d := tmp / name / f).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(PILOT / f, d)
        return tmp / name
    def run(root, suites):
        got = {}
        for q in suites:
            out = root / "_qa"; env = {**os.environ, "QA_APP_ROOT": str(root), "QA_OUT": str(out), "OMP_NUM_THREADS": "2"}
            r = subprocess.run([sys.executable, "-B", str(QA / "harness" / f"{q}.py")], env=env, cwd=root, capture_output=True, timeout=180); f = out / "results/raw" / f"{q}.json"
            got |= {c["id"]: c["status"] for c in json.loads(f.read_text(encoding="utf-8"))["cases"]} if f.is_file() else {f"{q} stopped": "ERROR"}
        return got
    def job(i):
        if i < 0: return run(copy("clean"), ["m3_functional", "m4_functional", "m4_external"])
        _, f, a, b, suites = FAULTS[i]; root = copy(f"fault_{i}"); p = root / f; t = p.read_text(encoding="utf-8"); n = a(t) if callable(a) else t.replace(a, b)
        assert callable(a) or t.count(a) == 1, f"fault {i}: text found {t.count(a)} times"
        p.write_text(n, encoding="utf-8"); r = run(root, suites); shutil.rmtree(root, ignore_errors=True); return r
    with ThreadPoolExecutor(3) as ex: clean, *res = ex.map(job, range(-1, len(FAULTS)))
passing = {k for k, x in clean.items() if x == "PASS"}
s.check("MUT-00", M, "The copy behaves like the application", "clean copy, 3 suites", "the cases that pass on the application pass on the copy", "QA criterion", lambda: (len(passing) >= 150, f"{len(passing)} of {len(clean)} cases pass"), "QA")
found = []
for i, ((title, f, *_), r) in enumerate(zip(FAULTS, res), 1):
    hit = sorted(k for k, x in r.items() if (k in passing or "stopped" in k) and x in ("FAIL", "ERROR") and k not in IGNORE); found.append(bool(hit))
    s.check(f"MUT-{i:02d}", M, f"Planted fault is caught: {title}", f, "at least one case fails", "QA criterion", lambda hit=hit: (bool(hit), f"{len(hit)} cases fail: {', '.join(hit[:5])}" if hit else "not noticed"), "QA", "High")
s.metrics["mutation"] = {"planted": len(FAULTS), "caught": sum(found)}
s.save()
