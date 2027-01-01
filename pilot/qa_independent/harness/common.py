"""Shared pieces of the QA harness: paths, the case recorder, statistics and the safety guards.

The harness only reads the application. It never calls train.main() or train.build_dataset() (both write files),
keeps the serial reader and the moisture log off, removes the Gemini key and writes only below qa_independent/.
QA_APP_ROOT tests another copy of the application (mutation.py uses it); QA_OUT writes the results elsewhere.
"""
from __future__ import annotations

import json, logging, math, os, sys, time, traceback, warnings
from pathlib import Path

sys.dont_write_bytecode = True
QA = Path(__file__).resolve().parents[1]
PILOT = Path(os.environ.get("QA_APP_ROOT") or QA.parent).resolve()
OUT = Path(os.environ.get("QA_OUT") or QA).resolve()
M3 = PILOT / "module_03_crop_recommendation"
M4 = PILOT / "module_04_fertilizer_recommendation"
RAW, LOGS, EVID = OUT / "results" / "raw", OUT / "logs", QA / "evidence"
for d in (RAW, LOGS):
    d.mkdir(parents=True, exist_ok=True)
os.environ.update(VRPS_SERIAL_AUTO="0", PYTHONDONTWRITEBYTECODE="1", VRPS_MOIST_LOG=str(RAW / "unused_moisture_log.csv"))
os.environ.pop("VRPS_SERIAL_PORT", None)
sys.path.insert(0, str(PILOT))
warnings.filterwarnings("ignore")
SEED = 42
FEATURES = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
MILLETS = ["barnyard_millet", "finger_millet", "foxtail_millet", "kodo_millet", "little_millet", "pearl_millet", "proso_millet"]
PASS, FAIL, UNVERIFIED, NOT_EXECUTED, ERROR = "PASS", "FAIL", "UNVERIFIED", "NOT EXECUTED", "ERROR"


def short(v, n: int = 700) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 3] + "..."


class Suite:
    """Records one row per test case: what was sent, what was expected and why, what came back, and the verdict.

    check(...) takes a function that returns (verdict, actual) or (verdict, actual, note). verdict is True, False or
    one of the status words. An exception inside the function is recorded as ERROR, never hidden.
    """

    def __init__(self, name: str, module: str):
        self.name, self.module, self.rows, self.metrics = name, module, [], {}
        self.log = logging.getLogger(name)
        self.log.setLevel(logging.INFO)
        h = logging.FileHandler(LOGS / f"{name}.log", mode="w", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        self.log.handlers = [h]
        self.log.propagate = False
        self.t0 = time.perf_counter()
        self.log.info("suite %s started, python %s, application %s", name, sys.version.split()[0], PILOT.name)

    def check(self, cid, category, title, given, expected, basis, fn, evidence="QA", severity="Medium", module=None):
        t = time.perf_counter()
        note = ""
        try:
            out = fn()
            verdict, actual = out[0], out[1]
            note = out[2] if len(out) > 2 else ""
            status = verdict if isinstance(verdict, str) else (PASS if bool(verdict) else FAIL)  # bool() also covers numpy booleans
        except Exception as exc:  # noqa: BLE001
            status, actual = ERROR, f"{type(exc).__name__}: {exc}"
            self.log.error("%s raised\n%s", cid, traceback.format_exc())
        self._add(cid, category, title, given, expected, actual, status, basis, evidence, severity, note, module, (time.perf_counter() - t) * 1000)

    def skip(self, cid, category, title, given, expected, reason, evidence="QA", module=None):
        self._add(cid, category, title, given, expected, "not run", NOT_EXECUTED, "blocked", evidence, "", reason, module, 0.0)

    def _add(self, cid, category, title, given, expected, actual, status, basis, evidence, severity, note, module, ms):
        row = {"id": cid, "module": module or self.module, "category": category, "title": title, "input": short(given), "expected": short(expected),
               "actual": short(actual), "status": status, "severity": severity if status in (FAIL, ERROR) else "", "basis": basis,
               "evidence": evidence, "note": note, "duration_ms": round(ms, 2)}
        self.rows.append(row)
        (self.log.info if status in (PASS, NOT_EXECUTED) else self.log.warning)(
            "%-12s %-12s %s | input=%s | expected=%s | actual=%s%s", cid, status, title, row["input"], row["expected"], row["actual"], f" | note={note}" if note else "")

    def save(self):
        ids = [r["id"] for r in self.rows]
        assert len(ids) == len(set(ids)), f"duplicate ids in {self.name}"
        sec = round(time.perf_counter() - self.t0, 1)
        self.log.info("suite finished: %d cases in %.1f s", len(self.rows), sec)
        (RAW / f"{self.name}.json").write_text(json.dumps({"suite": self.name, "seconds": sec, "cases": self.rows, "metrics": self.metrics}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        n = {}
        for r in self.rows:
            n[r["status"]] = n.get(r["status"], 0) + 1
        print(f"{self.name:20s} {len(self.rows):4d} cases {sec:6.1f} s  {n}", flush=True)


def refused(fn, *types):
    """(True, message) when fn raises one of `types` (ValueError/KeyError/TypeError by default), else (False, answer)."""
    try:
        out = fn()
    except (types or (ValueError, KeyError, TypeError)) as exc:
        return True, f"refused: {type(exc).__name__}: {exc}"
    return False, out


def closest(need, grades, eps=1e-9):
    """Independent copy of the closest-proportion rule: products with the highest cosine to the need."""
    import numpy as np
    need = np.asarray(need, float)
    m = {g: float(need @ np.array(v, float) / np.linalg.norm(v)) for g, v in grades.items()}
    top = max(m.values())
    return {g for g, x in m.items() if x >= top - eps}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    """95% confidence interval of a proportion (Wilson score)."""
    if not n:
        return [0.0, 1.0]
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(mid - half, 3), round(mid + half, 3)]


def mcnemar(a, b):
    """(only a right, only b right, exact two-sided p) for two boolean arrays over the same cases."""
    n01, n10 = int((a & ~b).sum()), int((~a & b).sum())
    n = n01 + n10
    return n01, n10, min(1.0, 2 * sum(math.comb(n, k) for k in range(min(n01, n10) + 1)) / 2 ** n) if n else 1.0
