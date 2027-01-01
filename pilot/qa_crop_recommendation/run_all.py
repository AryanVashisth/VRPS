"""Runs the whole harness and writes results/ and logs/. Takes one to two minutes.

    python qa_crop_recommendation/run_all.py      (from the pilot folder; extra packages: requirements-qa.txt)

1. SHA-256 of every application file    2. five suites in parallel
3. planted faults, next to the project's own tests    4. performance, alone    5. SHA-256 again
"""
from __future__ import annotations
import csv, hashlib, json, os, platform, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path

QA = Path(__file__).resolve().parent; PILOT = QA.parent; RES, LOG = QA / "results", QA / "logs"
OWN = [["test_models", "test_module3_inputs", "test_report"], ["test_module3_real_data", "test_module4_real_inputs", "test_real_places"], ["test_context", "test_dashboard_advice", "test_dose", "test_fertilizer_opinion", "test_live_inputs", "test_module1_units", "test_module3_guide_values"]]
STATUS = ["PASS", "FAIL", "UNVERIFIED", "NOT EXECUTED", "ERROR"]
FIELDS = ["id", "suite", "category", "title", "input", "expected", "actual", "status", "severity", "basis", "source", "note", "duration_ms"]
lines: list[str] = []

def say(t): lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {t}"); print(lines[-1], flush=True)
def fingerprint():
    out = subprocess.run(["git", "ls-files", "-z", "-c", "-o", "--exclude-standard"], cwd=PILOT, capture_output=True, check=True).stdout.decode().split("\0")
    return {f: hashlib.sha256((PILOT / f).read_bytes()).hexdigest() for f in [*out, "dashboard/.env"] if f and not f.startswith("qa_crop_recommendation/") and (PILOT / f).is_file()}
def env(**k): return {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "OMP_NUM_THREADS": "2", **k}
def suite(n):
    t = time.time(); r = subprocess.run([sys.executable, "-B", str(QA / f"harness/{n}.py")], cwd=PILOT, env=env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT); o = r.stdout.decode("utf-8", "replace").strip()
    (LOG / f"{n}.console.log").write_text(o + "\n", encoding="utf-8"); say(f"{n}: exit {r.returncode}, {time.time() - t:.1f} s | {o.splitlines()[-1] if o else ''}"); return r.returncode
def own(i):
    t = time.time(); r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-v", "-p", "no:cacheprovider", "-p", "nonet", *[f"tests/{f}.py" for f in OWN[i]]], cwd=PILOT, env=env(PYTHONPATH=os.pathsep.join([str(QA / "harness"), os.environ.get("PYTHONPATH", "")])), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    o = r.stdout.decode("utf-8", "replace").replace(str(PILOT), "pilot").replace(sys.executable, "python"); (LOG / f"project_own_tests_{i + 1}.log").write_text(o, encoding="utf-8"); n = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|error|skipped)", o.strip().splitlines()[-1])}; say(f"project's own tests, part {i + 1}: exit {r.returncode}, {time.time() - t:.1f} s | {n}"); return n

def main() -> int:
    for d in (RES / "raw", LOG): d.mkdir(parents=True, exist_ok=True)
    for f in (RES / "raw").glob("*.json"): f.unlink()  # only this harness's own previous output
    (LOG / "server.console.log").write_bytes(b""); t0 = time.time(); before = fingerprint(); say(f"application fingerprint: {len(before)} files")
    first = ["functional", "accuracy", "external", "api", "ui"]
    with ThreadPoolExecutor(5) as ex: codes = dict(zip(first, ex.map(suite, first)))
    with ThreadPoolExecutor(4) as ex: mu = ex.submit(suite, "mutation"); parts = list(ex.map(own, range(3))); codes["mutation"] = mu.result()
    codes["performance"] = suite("performance")
    after = fingerprint(); changed = sorted(f for f in {*before, *after} if before.get(f) != after.get(f)); say(f"application files changed by the run: {len(changed)} {changed}")
    data = {n: json.loads(f.read_text(encoding="utf-8")) for n in codes if (f := RES / f"raw/{n}.json").is_file()}; lost = [n for n in codes if n not in data]
    cases = [{k: c[k] for k in FIELDS} for d in data.values() for c in d["cases"]]
    cases.append({**dict.fromkeys(FIELDS, ""), "id": "MUT-99", "suite": "run_all", "category": "Harness self-test", "title": "The test run did not change the application", "input": f"SHA-256 of {len(before)} files before and after", "expected": "0 files changed", "actual": f"{len(changed)} files changed", "status": "FAIL" if changed else "PASS", "basis": "QA", "source": "QA", "duration_ms": 0})
    assert len({c["id"] for c in cases}) == len(cases), "duplicate case ids"
    src = json.loads((QA / "evidence/sources.json").read_text(encoding="utf-8"))
    bad = {e for c in cases for e in c["source"].split(", ") if e not in src and e not in ("QA", "none")}; assert not bad, f"sources without an entry: {bad}"
    count = lambda r: {"designed": len(r), "executed": sum(x["status"] != "NOT EXECUTED" for x in r), **{s.lower().replace(" ", "_"): sum(x["status"] == s for x in r) for s in STATUS}}
    app, me = [c for c in cases if c["category"] != "Harness self-test"], [c for c in cases if c["category"] == "Harness self-test"]
    git = lambda *a: subprocess.run(["git", *a], cwd=PILOT, capture_output=True, text=True).stdout.strip()
    S = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - t0, 1), "commit": git("rev-parse", "--short", "HEAD"), "uncommitted_module_files": [l[3:] for l in git("status", "--short", "--", "module_03_crop_recommendation", "dashboard", "tests").splitlines()], "application_files_checked": len(before), "application_files_changed": changed,
         "suite_exit_codes": codes, "suites_without_result": lost, "suite_seconds": {n: d["seconds"] for n, d in data.items()}, "python": platform.python_version(), "packages": {p: version(p) for p in ("numpy", "pandas", "scikit-learn", "onnxruntime", "fastapi", "psutil", "websockets")},
         "totals": count(app), "harness_self_test": count(me), "project_own_tests": {k: sum(p.get(k, 0) for p in parts) for k in ("passed", "failed", "error", "skipped")}, "by_category": {v: count([c for c in app if c["category"] == v]) for v in dict.fromkeys(c["category"] for c in app)}, "metrics": {k: v for d in data.values() for k, v in d["metrics"].items()}}
    (RES / "test_results.json").write_text(json.dumps({"summary": S, "sources": src, "cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8"); (RES / "summary.json").write_text(json.dumps(S, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(RES / "test_results.csv", "w", newline="", encoding="utf-8-sig") as fh: w = csv.DictWriter(fh, FIELDS); w.writeheader(); w.writerows(cases)
    say(f"application: {S['totals']}"); say(f"harness self-test: {S['harness_self_test']}"); say(f"finished in {S['seconds']} s"); (LOG / "execution.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if any(codes.values()) or lost or changed or S["totals"]["error"] else 0

if __name__ == "__main__": sys.exit(main())
