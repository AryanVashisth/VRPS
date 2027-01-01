"""Does the harness notice faults? Known faults are planted one at a time in a temporary copy. The application is not touched.
A fault is caught when a case that passes on the clean copy stops passing. Checksum and parity cases do not count."""
import shutil, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from common import *

s = Suite("mutation"); C = "Harness self-test"; D = "module_03_crop_recommendation"; I = f"{D}/src/infer.py"
def js(f): return lambda t: (d := json.loads(t), f(d), json.dumps(d, ensure_ascii=False))[2]
def swap(d): a, b = (next(k for k, x in d.items() if x == c) for c in ("pearl_millet", "finger_millet")); d[a], d[b] = d[b], d[a]
FAULTS = [("Two crop labels swapped", f"{D}/artifacts/labels.json", js(swap)),
 ("Temperature and humidity swapped", I, ("row = [np.nan if soil", "value['Temperature'], value['Humidity'] = value['Humidity'], value['Temperature']\n        row = [np.nan if soil")),
 ("Impossible values accepted", I, ("if value[f] < low or value[f] > high:", "if False:")),
 ("Warnings switched off", I, ("return english, hindi\n", "return [], []\n")),
 ("Soil reading used as a fertilizer dose", I, ('soil = unit != self.npk_units["model"]\n', "soil = False\n")),
 ("Only one millet recommended", I, ("shown = ranked[:2]", "shown = ranked[:1]")),
 ("Ranking turned upside down", I, ("key=lambda item: item[1], reverse=True)", "key=lambda item: item[1])")),
 ("Looked-up values: limits of the range excluded", I, ("if not r[f][0] <= v <= r[f][1]]", "if not r[f][0] < v < r[f][1]]")),
 ("Looked-up values: near millets dropped", I, ("if len(outside[name]) == 1 for f", "if False for f")),
 ("Kodo millet rainfall range changed", f"{D}/artifacts/schema.json", js(lambda d: d["train"]["published_ranges"]["kodo_millet"].update(Rainfall=[100, 300])))]
SUITES = ["functional", "external"]; IGN = ("ART-",)
with tempfile.TemporaryDirectory(prefix="qa_mutants_", ignore_cleanup_errors=True) as tmp:
    tmp = Path(tmp); files = [f for f in subprocess.run(["git", "ls-files", "-z", "-c", "-o", "--exclude-standard", "--", D], cwd=PILOT, capture_output=True, check=True).stdout.decode().split("\0") if f and (PILOT / f).is_file()]
    def job(i):
        root = tmp / f"copy_{i}"
        for f in files: (d := root / f).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(PILOT / f, d)
        if i >= 0:
            _, f, how = FAULTS[i]; p = root / f; t = p.read_text(encoding="utf-8"); assert callable(how) or t.count(how[0]) == 1, f"fault {i}: text found {t.count(how[0])} times"
            p.write_text(how(t) if callable(how) else t.replace(*how), encoding="utf-8")
        got = {}
        for q in SUITES:
            subprocess.run([sys.executable, "-B", str(QA / f"harness/{q}.py")], env={**os.environ, "QA_APP_ROOT": str(root), "QA_OUT": str(root / "_qa"), "OMP_NUM_THREADS": "1"}, cwd=root, capture_output=True, timeout=240); f = root / f"_qa/results/raw/{q}.json"
            got |= {c["id"]: c["status"] for c in json.loads(f.read_text(encoding="utf-8"))["cases"]} if f.is_file() else {f"{q} stopped": ERROR}
        return got
    with ThreadPoolExecutor(6) as ex: clean, *res = ex.map(job, range(-1, len(FAULTS)))
ok = {k for k, x in clean.items() if x == PASS}
s.check("MUT-00", C, "The clean copy behaves like the application", "functional and external suites", "every passing case passes on the copy too", "QA", lambda: ((d := [r["id"] for n in SUITES for r in json.loads((RAW / f"{n}.json").read_text(encoding="utf-8"))["cases"] if r["status"] != clean.get(r["id"])]) == [], f"{len(ok)} cases pass; different: {d or 'none'}"))
n = 0
for i, ((t, f, _), r) in enumerate(zip(FAULTS, res), 1):
    hit = sorted(k for k, x in r.items() if (k in ok or "stopped" in k) and x in (FAIL, ERROR) and not k.startswith(IGN)); n += bool(hit)
    s.check(f"MUT-{i:02d}", C, f"Planted fault is caught: {t}", f, "at least one case fails", "QA", lambda hit=hit: (bool(hit), f"{len(hit)} cases fail: {', '.join(hit[:5])}" if hit else "not noticed"))
s.metrics["mutation"] = {"planted": len(FAULTS), "caught": n}
s.save()
