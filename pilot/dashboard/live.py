"""Live sensor feed: parse serial lines, gate quality, stabilise, feed the pilot models.

The bridge (serial_bridge.py) only forwards raw lines. Everything that decides
whether a reading is trustworthy lives here so it can be tested without hardware.

Pipeline per line:
    parse -> quality gate -> per-variable window -> settled median -> module inputs
"""
from __future__ import annotations

import csv
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# --- vocabulary ------------------------------------------------------------

ALIASES = {
    "n": "Nitrogen", "nitrogen": "Nitrogen",
    "p": "Phosphorous", "phosphorous": "Phosphorous", "phosphorus": "Phosphorous",
    "k": "Potassium", "potassium": "Potassium",
    "t": "Temperature", "temp": "Temperature", "temperature": "Temperature",
    "h": "Humidity", "hum": "Humidity", "humidity": "Humidity", "rh": "Humidity",
    "moisture": "Moisture", "soilmoisture": "Moisture", "vwc": "Moisture",
    "ph": "ph", "ec": "ec",
    "qualityflag": "_flag", "flag": "_flag", "qf": "_flag",
    "area": "_area", "site": "_area", "location": "_area",
}

NPK = ("Nitrogen", "Phosphorous", "Potassium")
CLIMATE = ("Temperature", "Humidity")

# hard physical limits per variable (reject outside)
RANGE = {
    "Nitrogen": (0, 1999), "Phosphorous": (0, 1999), "Potassium": (0, 1999),
    "Temperature": (-20, 60), "Humidity": (0, 100),
    "Moisture": (0, 100), "ph": (3, 10), "ec": (0, 20000),
}
# largest believable change between two consecutive samples
RATE = {"Temperature": 0.5, "Humidity": 2.0}
HOLDOFF_SAMPLES = 8
# a window is "settled" when its spread is within max(abs, rel * median)
SETTLE = {
    "Nitrogen": (2, 0.10), "Phosphorous": (2, 0.10), "Potassium": (2, 0.10),
    "Temperature": (0.5, 0.0), "Humidity": (2.0, 0.0),
    "Moisture": (2.0, 0.0), "ph": (0.2, 0.0), "ec": (50, 0.0),
}
WINDOW = 5
STALE_SECONDS = 30
BRIDGE_OFFLINE_SECONDS = 6

# live variable -> feature name inside each pilot module
LIVE_MAP = {
    "module_01_soil_fertility": {
        "Nitrogen": "N", "Phosphorous": "P", "Potassium": "K", "ph": "ph", "ec": "ec",
    },
    "module_03_crop_recommendation": {
        "Nitrogen": "N", "Phosphorous": "P", "Potassium": "K",
        "Temperature": "Temperature", "Humidity": "Humidity", "ph": "pH",
    },
    "module_04_fertilizer_recommendation": {
        "Nitrogen": "Nitrogen", "Phosphorous": "Phosphorous", "Potassium": "Potassium",
        "Temperature": "Temperature", "Humidity": "Humidity", "Moisture": "Moisture",
    },
}
# Module 2 takes past readings (lags), not one live value: its inputs are built from the
# sensor moisture history (moisture_features, set by app.py), not from LIVE_MAP.
MOIST_ID = "module_02_soil_moisture"

# features no sensor provides yet; entered by hand in the console.
# N, P, K, pH, temperature, humidity and rainfall are not here: while NPK Automation reads the
# Arduino they are the values of its latest prediction; otherwise the sensor, pH 6.5 default
# and the weather API (see `env`).
MANUAL_DEFAULTS = {
    "module_04_fertilizer_recommendation": {"Moisture": 40.0, "Soil Type": "Loamy", "Crop Type": "Maize"},
}
# module 1 may leave these empty (ONNX imputer fills them); others must be complete
OPTIONAL = {
    "module_01_soil_fertility": {"ec", "oc", "S", "zn", "fe", "cu", "Mn", "B", "ph"},
}
REQUIRED = {
    "module_01_soil_fertility": ["N", "P", "K", "ph", "ec", "oc", "S", "zn", "fe", "cu", "Mn", "B"],
    "module_03_crop_recommendation": ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"],
    "module_04_fertilizer_recommendation": [
        "Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous",
        "Soil Type", "Crop Type",
    ],
}

_PAIR = re.compile(r"([A-Za-z_][A-Za-z_ ]*?)\s*[:=]\s*(-?\d+(?:\.\d+)?)")
LOG_DIR = Path(__file__).resolve().parent / "live_logs"


def _norm(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _num(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


class LiveState:
    def __init__(self, predict: Callable[[str, dict], dict] | None = None, log: bool = True,
                 env: Callable[[], dict] | None = None) -> None:
        self.lock = threading.RLock()
        self.predict_fn = predict
        # env() -> {name: (value, source)} fallbacks for values the sensor does not send,
        # keyed by live variable ("ph", "Temperature", "Humidity") or feature ("Rainfall").
        self.env_fn = env
        # on_moisture(epoch, percent): store an accepted moisture reading (app.py -> moisture log)
        self.on_moisture: Callable[[float, float], None] | None = None
        # moisture_features() -> {"features", "missing", "slots_present"} for Module 2
        self.moisture_features: Callable[[], dict] | None = None
        self.log_enabled = log
        self.reset()

    # ---- lifecycle -------------------------------------------------------
    def reset(self) -> None:
        with self.lock:
            self.headers: dict[str, list[str]] = {}
            self.win: dict[str, deque] = {}
            self.prev_raw: dict[str, float] = {}
            self.holdoff: dict[str, int] = {}
            self.stable: dict[str, dict] = {}
            self.last_ok: dict[str, float] = {}
            self.counts = {"lines": 0, "accepted": 0, "rejected": {}}
            self.recent: deque = deque(maxlen=40)
            self.area: str | None = None
            self.bridge: dict[str, Any] = {}
            self.bridge_seen = 0.0
            self.manual = {m: dict(v) for m, v in MANUAL_DEFAULTS.items()}
            self.pred_key: dict[str, tuple] = {}
            self.preds: dict[str, dict] = {}
            self.session = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # ---- parsing ---------------------------------------------------------
    def parse(self, line: str, source: str = "serial", columns: list[str] | None = None) -> dict | None:
        """Return {'values': {...}, 'flag': int|None, 'area': str|None} or None."""
        line = line.strip().strip("\x00")
        if not line:
            return None
        header = columns or self.headers.get(source)
        parts = [p.strip() for p in line.split(",")]

        found = _PAIR.findall(line)
        if found:  # "N: 19 P: 27 K: 55" or "Temp=24.7,Hum=57"
            pairs = found
        elif len(parts) >= 2 and all(_num(p) is None for p in parts):
            self.headers[source] = parts  # a header row: remember it for this source
            return {"header": True}
        elif header and len(parts) == len(header):
            pairs = zip(header, parts)  # plain CSV row under a known header
        else:
            return None

        values: dict[str, float] = {}
        flag = None
        area = None
        for key, raw in pairs:
            name = ALIASES.get(_norm(key))
            if name is None:
                continue
            if name == "_area":
                area = str(raw).strip()
            elif name == "_flag":
                n = _num(str(raw))
                flag = None if n is None else int(n)
            else:
                n = _num(str(raw))
                if n is not None:
                    values[name] = n
        if not values:
            return None
        return {"values": values, "flag": flag, "area": area}

    # ---- quality gate ----------------------------------------------------
    def _gate(self, values: dict[str, float], flag: int | None) -> str | None:
        """Return a rejection reason, or None if the line is acceptable."""
        if flag == 0:
            return "device_flag"
        for name, v in values.items():
            lo, hi = RANGE[name]
            if not (lo <= v <= hi):
                return "range"
        if all(k in values for k in NPK) and all(values[k] == 0 for k in NPK):
            return "settle_zero"
        reason = None
        for name in CLIMATE:
            if name not in values:
                continue
            prev = self.prev_raw.get(name)
            jump = prev is not None and abs(values[name] - prev) > RATE[name]
            left = self.holdoff.get(name, 0)
            if jump:
                self.holdoff[name] = HOLDOFF_SAMPLES
                reason = reason or "spike"
            elif left > 0:
                self.holdoff[name] = left - 1
                reason = reason or "holdoff"
        for name in CLIMATE:
            if name in values:
                self.prev_raw[name] = values[name]
        return reason

    # ---- ingest ----------------------------------------------------------
    def ingest(self, line: str, source: str = "serial", columns: list[str] | None = None) -> dict:
        with self.lock:
            now = time.time()
            self.counts["lines"] += 1
            parsed = self.parse(line, source, columns)
            if parsed is None:
                return self._record(line, "rejected", "parse", now)
            if parsed.get("header"):
                self.counts["lines"] -= 1
                return {"status": "header", "reason": None}

            values, flag, area = parsed["values"], parsed["flag"], parsed["area"]
            if area and area != self.area:
                self._new_site(area, values)
            reason = self._gate(values, flag)
            if reason:
                return self._record(line, "rejected", reason, now)

            for name, v in values.items():
                self.win.setdefault(name, deque(maxlen=WINDOW)).append(v)
                self.last_ok[name] = now
                self._refresh(name, now)
            self.counts["accepted"] += 1
            if "Moisture" in values and self.on_moisture:
                try:
                    self.on_moisture(now, float(values["Moisture"]))
                except Exception:  # noqa: BLE001  (history is best effort; live values still work)
                    pass
            return self._record(line, "accepted", None, now, values)

    def _new_site(self, area: str, values: dict) -> None:
        """A new Area label means a new probe position: do not blend windows."""
        self.area = area
        for name in values:
            if name in NPK or name in ("Moisture", "ph", "ec"):
                self.win.pop(name, None)
                self.stable.pop(name, None)

    def _refresh(self, name: str, now: float) -> None:
        w = self.win[name]
        ordered = sorted(w)
        median = ordered[len(ordered) // 2]
        abs_tol, rel_tol = SETTLE[name]
        spread = ordered[-1] - ordered[0]
        settled = len(w) == w.maxlen and spread <= max(abs_tol, rel_tol * abs(median))
        prev = self.stable.get(name)
        if settled:
            self.stable[name] = {"value": round(median, 3), "settled": True, "n": len(w), "t": now}
        elif prev:
            self.stable[name] = {**prev, "settled": False}
        else:
            self.stable[name] = {"value": None, "settled": False, "n": len(w), "t": now}

    def _record(self, line: str, status: str, reason: str | None, now: float, values: dict | None = None) -> dict:
        if status == "rejected":
            rej = self.counts["rejected"]
            rej[reason] = rej.get(reason, 0) + 1
        self.recent.appendleft({
            "t": datetime.fromtimestamp(now).strftime("%H:%M:%S"),
            "line": line.strip()[:120], "status": status, "reason": reason,
        })
        self._log("lines", [datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="milliseconds"),
                            line.strip(), status, reason or ""],
                  ["utc", "line", "status", "reason"])
        return {"status": status, "reason": reason}

    # ---- bridge ---------------------------------------------------------
    def heartbeat(self, info: dict) -> None:
        with self.lock:
            self.bridge = {k: info.get(k) for k in ("source", "port", "state", "lines_read", "baud")}
            self.bridge_seen = time.time()

    def set_manual(self, module_id: str, values: dict) -> None:
        with self.lock:
            if module_id in MANUAL_DEFAULTS:
                for k, v in values.items():
                    if k in MANUAL_DEFAULTS[module_id]:
                        self.manual[module_id][k] = v
                self.pred_key.pop(module_id, None)

    # ---- model inputs ----------------------------------------------------
    def _live_value(self, name: str, now: float) -> tuple[float | None, str]:
        st = self.stable.get(name)
        if not st:
            return None, "missing"
        if now - self.last_ok.get(name, 0) > STALE_SECONDS:
            return None, "stale"
        if st["value"] is None:
            return None, "settling"
        return st["value"], "live" if st["settled"] else "holding"

    def _env(self) -> dict:
        if not self.env_fn:
            return {}
        try:
            return {k: v for k, v in self.env_fn().items() if v[0] is not None}
        except Exception:  # noqa: BLE001  (weather down: just no fallback)
            return {}

    def inputs_for(self, module_id: str) -> dict:
        """The features this module would get from the live values right now."""
        with self.lock:
            if module_id == MOIST_ID:
                return self._moisture_inputs()
            feats, meta, missing = self._inputs(module_id, time.time())
            # reading_seq goes up with every accepted sensor line: module pages use it to run
            # inference on a new reading only, not on every poll
            return {"ok": not missing, "features": feats, "inputs": meta, "waiting_for": missing,
                    "reading_seq": self.counts["accepted"]}

    def _moisture_inputs(self) -> dict:
        """Module 2 live inputs: lag features from real sensor moisture readings only."""
        seq = self.counts["accepted"]
        d = self.moisture_features() if self.moisture_features else None
        if not d or d.get("features") is None:
            return {"ok": False, "features": {}, "inputs": {"lag_0": {"value": None, "source": "missing"}},
                    "waiting_for": ["a soil moisture reading from the Arduino in the last 15 min"],
                    "reading_seq": seq}
        meta = {k: ({"value": v, "source": "live"} if v is not None else
                    {"value": None, "source": "empty (not enough sensor history yet)"})
                for k, v in d["features"].items()}
        return {"ok": True, "features": d["features"], "inputs": meta, "waiting_for": [],
                "approx": d["missing"], "slots_present": d["slots_present"], "reading_seq": seq}

    def _inputs(self, module_id: str, now: float) -> tuple[dict, dict, list[str]]:
        mapping = LIVE_MAP[module_id]
        env = self._env()
        feats: dict[str, Any] = {}
        meta: dict[str, dict] = {}
        missing: list[str] = []
        inv = {feat: var for var, feat in mapping.items()}
        for feat in REQUIRED[module_id]:
            if feat in inv and env.get(inv[feat], (None, ""))[1] == "NPK Automation":
                # NPK Automation is reading the Arduino: use exactly the values of its latest
                # prediction, so every module with the same inputs matches it
                if inv[feat] in NPK and self._live_value(inv[feat], now)[1] == "stale":
                    missing.append(f"{feat} (stale)")  # sensor went quiet: do not reuse old values
                    meta[feat] = {"value": None, "source": "stale"}
                    continue
                v, how = env[inv[feat]]
                feats[feat], meta[feat] = v, {"value": v, "source": how}
                continue
            if feat in inv and inv[feat] in NPK and "_wait" in env:
                missing.append(f"{feat} (waiting for NPK Automation)")
                meta[feat] = {"value": None, "source": "waiting for NPK Automation"}
                continue
            if feat in inv:
                val, src = self._live_value(inv[feat], now)
                if src == "holding":  # window is moving again: wait rather than predict on a drifting value
                    val = None
                if val is None:
                    if src == "missing" and inv[feat] in env:  # sensor does not send it: pH default / weather
                        v, how = env[inv[feat]]
                        feats[feat], meta[feat] = v, {"value": v, "source": how}
                    elif feat in self.manual.get(module_id, {}) and src == "missing":
                        v = self.manual[module_id][feat]  # sensor not wired yet: use the typed value
                        feats[feat], meta[feat] = v, {"value": v, "source": "manual"}
                    elif feat in OPTIONAL.get(module_id, ()):
                        feats[feat], meta[feat] = None, {"value": None, "source": "empty (imputed)"}
                    else:
                        missing.append(f"{feat} ({src})")
                        meta[feat] = {"value": None, "source": src}
                else:
                    feats[feat], meta[feat] = val, {"value": val, "source": src}
            elif feat in env:  # e.g. Rainfall from the weather API
                v, how = env[feat]
                feats[feat], meta[feat] = v, {"value": v, "source": how}
            elif feat in self.manual.get(module_id, {}):
                v = self.manual[module_id][feat]
                feats[feat], meta[feat] = v, {"value": v, "source": "manual"}
            elif feat in OPTIONAL.get(module_id, ()):
                feats[feat], meta[feat] = None, {"value": None, "source": "empty (imputed)"}
            else:
                missing.append(f"{feat} (no source)")
                meta[feat] = {"value": None, "source": "none"}
        return feats, meta, missing

    def _predict(self, module_id: str, now: float) -> dict:
        feats, meta, missing = self._inputs(module_id, now)
        if missing:
            self.pred_key.pop(module_id, None)
            return {"ok": False, "waiting_for": missing, "inputs": meta}
        key = tuple(sorted((k, v) for k, v in feats.items()))
        if self.pred_key.get(module_id) == key and module_id in self.preds:
            return {**self.preds[module_id], "inputs": meta}
        try:
            result = self.predict_fn(module_id, feats) if self.predict_fn else None
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "inputs": meta}
        self.pred_key[module_id] = key
        self.preds[module_id] = {"ok": True, "result": result}
        label = result.get("fertility") or result.get("crop") or result.get("fertilizer")
        self._log("predictions", [datetime.now(timezone.utc).isoformat(timespec="seconds"), module_id,
                                  label, result.get("confidence"), str(feats)],
                  ["utc", "module", "label", "confidence", "inputs"])
        return {"ok": True, "result": result, "inputs": meta}

    # ---- snapshot for the UI --------------------------------------------
    def snapshot_link(self) -> str:
        with self.lock:
            if self.bridge_seen == 0:
                return "waiting"
            if time.time() - self.bridge_seen > BRIDGE_OFFLINE_SECONDS:
                return "offline"
            return self.bridge.get("state") or "connected"

    def snapshot(self) -> dict:
        with self.lock:
            now = time.time()
            variables = {}
            for name, st in self.stable.items():
                age = now - self.last_ok.get(name, now)
                state = "stale" if age > STALE_SECONDS else ("settled" if st["settled"] else "settling")
                variables[name] = {
                    "value": st["value"], "state": state, "age_s": round(age, 1),
                    "raw": list(self.win.get(name, []))[-1] if self.win.get(name) else None,
                }
            link = self.snapshot_link()
            preds = {}
            if self.predict_fn:
                for mid in LIVE_MAP:
                    preds[mid] = self._predict(mid, now)
            total = self.counts["lines"] or 1
            return {
                "link": link,
                "bridge": self.bridge,
                "area": self.area,
                "variables": variables,
                "counts": {**self.counts, "accept_rate": round(self.counts["accepted"] / total, 3)},
                "recent": list(self.recent)[:14],
                "manual": self.manual,
                "predictions": preds,
                "session": self.session,
                "unit_note": "NPK units are unconfirmed. Values are passed through unchanged: software test only.",
            }

    # ---- csv logs --------------------------------------------------------
    def _log(self, kind: str, row: list, header: list[str]) -> None:
        if not self.log_enabled:
            return
        LOG_DIR.mkdir(exist_ok=True)
        path = LOG_DIR / f"{kind}_{self.session}.csv"
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(header)
            w.writerow(row)
