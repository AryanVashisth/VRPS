"""Shared pieces of the harness: paths, the case recorder, statistics, and the guards that keep the application unchanged.

The harness only reads the application. It never runs a script of the application that writes files (train.main,
train.build_dataset), keeps the serial port and Gemini off, and writes only below qa_crop_recommendation/.
QA_APP_ROOT points the suites at another copy of the application; QA_OUT sends the results elsewhere (self-test).
"""
from __future__ import annotations

import json, logging, math, os, sys, time, traceback, warnings
from pathlib import Path

sys.dont_write_bytecode = True
QA = Path(__file__).resolve().parents[1]
PILOT = Path(os.environ.get("QA_APP_ROOT") or QA.parent).resolve()
OUT = Path(os.environ.get("QA_OUT") or QA).resolve()
M3 = PILOT / "module_03_crop_recommendation"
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
nice = lambda c: c.replace("_", " ")
evidence = lambda name: json.loads((EVID / name).read_text(encoding="utf-8"))


def short(v, n: int = 600) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 3] + "..."


class Suite:
    """One row per test case. check() takes a function returning (verdict, actual[, note]); verdict is True, False or a
    status word. An exception inside the function is recorded as ERROR, never hidden."""

    def __init__(self, name: str):
        self.name, self.rows, self.metrics, self.t0 = name, [], {}, time.perf_counter()
        self.log = logging.getLogger(name)
        self.log.setLevel(logging.INFO)
        h = logging.FileHandler(LOGS / f"{name}.log", mode="w", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        self.log.handlers, self.log.propagate = [h], False
        self.log.info("suite %s started, python %s", name, sys.version.split()[0])

    def check(self, cid, category, title, given, expected, basis, fn, source="QA", severity="Medium"):
        t, note = time.perf_counter(), ""
        try:
            out = fn()
            verdict, actual, note = out[0], out[1], (out[2] if len(out) > 2 else "")
            status = verdict if isinstance(verdict, str) else (PASS if bool(verdict) else FAIL)
        except Exception as exc:  # noqa: BLE001
            status, actual = ERROR, f"{type(exc).__name__}: {exc}"
            self.log.error("%s raised\n%s", cid, traceback.format_exc())
        self._add(cid, category, title, given, expected, actual, status, basis, source, severity, note, (time.perf_counter() - t) * 1000)

    def skip(self, cid, category, title, given, expected, reason, source="QA"):
        self._add(cid, category, title, given, expected, "not run", NOT_EXECUTED, "blocked", source, "", reason, 0.0)

    def _add(self, cid, category, title, given, expected, actual, status, basis, source, severity, note, ms):
        r = {"id": cid, "suite": self.name, "category": category, "title": title, "input": short(given), "expected": short(expected),
             "actual": short(actual), "status": status, "severity": severity if status in (FAIL, ERROR) else "", "basis": basis,
             "source": source, "note": note, "duration_ms": round(ms, 2)}
        self.rows.append(r)
        (self.log.info if status in (PASS, NOT_EXECUTED) else self.log.warning)(
            "%-11s %-12s %s | input=%s | expected=%s | actual=%s%s", cid, status, title, r["input"], r["expected"], r["actual"], f" | note={note}" if note else "")

    def save(self):
        ids = [r["id"] for r in self.rows]
        assert len(ids) == len(set(ids)), f"duplicate ids in {self.name}"
        sec = round(time.perf_counter() - self.t0, 1)
        self.log.info("suite finished: %d cases in %.1f s", len(ids), sec)
        (RAW / f"{self.name}.json").write_text(json.dumps({"suite": self.name, "seconds": sec, "cases": self.rows, "metrics": self.metrics},
                                                          indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        n = {}
        for r in self.rows:
            n[r["status"]] = n.get(r["status"], 0) + 1
        print(f"{self.name:14s} {len(ids):4d} cases {sec:6.1f} s  {n}", flush=True)


def refused(fn):
    """(True, message) when fn raises a clean input error, else (False, answer)."""
    try:
        out = fn()
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return True, f"refused: {type(exc).__name__}: {exc}"
    return False, out if not isinstance(out, dict) else {k: out[k] for k in ("crop", "warnings") if k in out}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    """95% confidence interval of a proportion."""
    if not n:
        return [0.0, 1.0]
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(mid - half, 3), round(mid + half, 3)]


def binom_tail(k, n, p):
    """Chance of k or more hits in n tries."""
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def ref_outside(values: dict, ranges: dict, soil=False) -> dict:
    """Independent version of the published-range rule: per millet, the given inputs outside its range."""
    use = [f for f in FEATURES if values.get(f) is not None and not (soil and f in "NPK")]
    return {c: [f for f in use if float(values[f]) < r[f][0] or float(values[f]) > r[f][1]] for c, r in ranges.items()}


names = lambda out, key="recommended": [r["crop"] for r in out[key]]
def on_page(out):
    """Every millet the crop page names: the cards, plus the third (field) or the near ones (looked-up values)."""
    return names(out) + (names(out, "near_range") if out["fits_published_range"] else [c for c in names(out, "top3") if c not in names(out)])
