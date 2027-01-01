"""Run the whole QA harness and write results/ and logs/. Takes about two minutes.

    python qa_independent/run_all.py            (from the pilot folder; packages: requirements-qa.txt)

1. SHA-256 of every application file (tracked, new and dashboard/.env)
2. ten suites, five at a time              3. fault seeding and the project's own tests
4. performance, then the live server, each alone, because other work changes the timings
5. SHA-256 again: any change to the application is reported and fails the run
6. results/test_results.csv, test_results.json, summary.json, logs/execution.log
"""
from __future__ import annotations
import csv, hashlib, json, os, platform, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

QA = Path(__file__).resolve().parent; PILOT = QA.parent; H = QA / "harness"; RES = QA / "results"; LOG = QA / "logs"
PARALLEL = ["m3_generalization", "m3_accuracy", "m3_functional", "m4_independent", "api_integration", "m4_accuracy", "m3_independent", "m4_functional", "m3_external", "m4_external"]
ALONE = ["performance", "live_server"]
OWN = [["test_context", "test_dashboard_advice", "test_dose", "test_fertilizer_opinion", "test_live_inputs", "test_module1_units"], ["test_models", "test_module3_inputs", "test_report"], ["test_module3_real_data", "test_module4_real_inputs", "test_real_places"]]
STATUS = ["PASS", "FAIL", "UNVERIFIED", "NOT EXECUTED", "ERROR"]
FIELDS = ["id", "suite", "module", "category", "title", "input", "expected", "actual", "status", "severity", "basis", "evidence", "note", "duration_ms"]
lines: list[str] = []

def say(t):
    t = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {t}"; lines.append(t); print(t, flush=True)
def fingerprint():
    out = subprocess.run(["git", "ls-files", "-z", "-c", "-o", "--exclude-standard"], cwd=PILOT, capture_output=True, check=True).stdout.decode().split("\0")
    files = {f for f in out if f and not f.startswith(("qa_independent/", "qa_validation/")) and (PILOT / f).is_file()} | ({"dashboard/.env"} if (PILOT / "dashboard/.env").is_file() else set())
    return {f: hashlib.sha256((PILOT / f).read_bytes()).hexdigest() for f in files}
def env(**more): return {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "OMP_NUM_THREADS": "2", **more}
def suite(n):
    t = time.time(); r = subprocess.run([sys.executable, "-B", str(H / f"{n}.py")], cwd=PILOT, env=env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT); out = r.stdout.decode("utf-8", "replace")
    (LOG / f"{n}.console.log").write_text(out, encoding="utf-8"); say(f"{n}: exit {r.returncode}, {time.time() - t:.1f} s | {out.strip().splitlines()[-1] if out.strip() else ''}"); return r.returncode
def own(i):
    t = time.time(); r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-v", "-p", "no:cacheprovider", "-p", "nonet", *[f"tests/{f}.py" for f in OWN[i]]], cwd=PILOT, env=env(PYTHONPATH=os.pathsep.join([str(H), os.environ.get("PYTHONPATH", "")])), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = r.stdout.decode("utf-8", "replace"); (LOG / f"project_own_tests_{i + 1}.log").write_text(out, encoding="utf-8"); n = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|error|skipped)", out.strip().splitlines()[-1])}
    say(f"project's own tests, part {i + 1}: exit {r.returncode}, {time.time() - t:.1f} s | {n}"); return n

def main() -> int:
    if missing := [p for p in ("httpx", "psutil", "pytest", "websockets", "pymupdf") if not find_spec(p)]: sys.exit(f"Missing packages: {', '.join(missing)}. See qa_independent/requirements-qa.txt")
    for d in (RES / "raw", LOG): d.mkdir(parents=True, exist_ok=True)
    for f in (RES / "raw").glob("*.json"): f.unlink()   # only this harness's own output of the last run
    t0 = time.time(); before = fingerprint(); say(f"application fingerprint: {len(before)} files")
    with ThreadPoolExecutor(5) as ex: codes = dict(zip(PARALLEL, ex.map(suite, PARALLEL)))
    say("fault seeding and the project's own tests")
    with ThreadPoolExecutor(4) as ex: mut = ex.submit(suite, "mutation"); parts = list(ex.map(own, range(len(OWN)))); codes["mutation"] = mut.result()
    for n in ALONE: say(f"{n} starts alone"); codes[n] = suite(n)
    after = fingerprint(); changed = sorted(f for f in {*before, *after} if before.get(f) != after.get(f)); say(f"application files changed by the run: {len(changed)} {changed}")
    data = {n: json.loads(f.read_text(encoding="utf-8")) for n in codes if (f := RES / "raw" / f"{n}.json").is_file()}; lost = [n for n in codes if n not in data]
    cases = [{"suite": n, **c} for n, d in data.items() for c in d["cases"]]
    cases.append({**dict.fromkeys(FIELDS, ""), "suite": "run_all", "id": "QAX-01", "module": "Harness", "category": "Harness self-test", "title": "The test run did not change the application", "input": f"SHA-256 of {len(before)} files before and after", "expected": "0 files changed", "actual": f"{len(changed)} files changed", "status": "FAIL" if changed else "PASS", "severity": "Critical" if changed else "", "basis": "QA criterion", "evidence": "QA", "duration_ms": 0})
    ids = [c["id"] for c in cases]; assert len(ids) == len(set(ids)), "duplicate case ids"
    src = json.loads((QA / "evidence/sources.json").read_text(encoding="utf-8")); unknown = {e for c in cases for e in re.split(r"[, ]+", c["evidence"]) if e and e not in src}; assert not unknown, f"sources without an entry: {unknown}"
    count = lambda rows: {"designed": len(rows), "executed": sum(r["status"] != "NOT EXECUTED" for r in rows), **{s.lower().replace(" ", "_"): sum(r["status"] == s for r in rows) for s in STATUS}}
    app = [c for c in cases if c["module"] != "Harness"]; group = lambda k: {v: count([c for c in app if c[k] == v]) for v in dict.fromkeys(c[k] for c in app)}   # the self-test of the harness says nothing about the application
    git = lambda *a: subprocess.run(["git", *a], cwd=PILOT, capture_output=True, text=True).stdout.strip()
    summary = {"run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - t0, 1), "commit": git("rev-parse", "--short", "HEAD"), "uncommitted_application_files": len([l for l in git("status", "--short", "--", ".").splitlines() if "qa_independent" not in l and "qa_validation" not in l]), "application_files_checked": len(before), "application_files_changed": changed,
               "suite_exit_codes": codes, "suites_without_result": lost, "suite_seconds": {n: d["seconds"] for n, d in data.items()}, "python": platform.python_version(), "packages": {p: version(p) for p in ("numpy", "pandas", "scikit-learn", "onnxruntime", "fastapi", "httpx", "psutil", "websockets", "pymupdf")},
               "totals": count(app), "harness_self_test": count([c for c in cases if c["module"] == "Harness"]), "project_own_tests": {k: sum(p.get(k, 0) for p in parts) for k in ("passed", "failed", "error", "skipped")}, "by_module": group("module"), "by_category": group("category"), "metrics": {k: v for d in data.values() for k, v in d["metrics"].items()}}
    (RES / "test_results.json").write_text(json.dumps({"summary": summary, "sources": src, "cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8"); (RES / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(RES / "test_results.csv", "w", newline="", encoding="utf-8-sig") as fh: w = csv.DictWriter(fh, fieldnames=FIELDS); w.writeheader(); w.writerows(cases)
    say(f"application: {summary['totals']}"); say(f"harness self-test: {summary['harness_self_test']}"); say(f"finished in {summary['seconds']} s"); (LOG / "execution.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if any(codes.values()) or lost or changed or summary["totals"]["error"] else 0

if __name__ == "__main__":
    sys.exit(main())
