"""Module 2 v2: soil moisture log for manual readings now, sensor readings later.

Rules this module keeps
-----------------------
* Only real observations are stored: a reading typed in by a person ("manual") or sent by a
  sensor ("sensor"). Nothing else is ever written to the readings table.
* The 4-hour monitoring log is DERIVED on request from the stored readings. For every 4-hour
  slot it shows the latest real reading known at that time, how old it was, and whether a new
  reading arrived in the slot. Where no new reading arrived, the value shown is labelled an
  ESTIMATE (carried forward), never an observation. Repeated estimates are never fed back in
  as data, so they cannot be counted as independent observations.
* Forecast = persistence (the latest reading stays the same) with an error band. A backtest on
  real 15-minute sensor data sub-sampled at farmer-like schedules (src/backtest_manual.py,
  results/manual_backtest.json) found that trend extrapolation never beat persistence at
  4-24 h. No forecast is given more than 24 h after the latest reading.
* Trend is DESCRIPTIVE: least-squares slope of real readings in the last 24 h (>= 3 readings
  spanning >= 6 h, and only after the latest irrigation/rain event).
* Status (Low / Moderate / High) uses FAO-56 soil water depletion with the field capacity and
  wilting point of the selected soil, and p = 0.55 for millet (FAO-56 Table 22).

A future sensor posts to the same add_reading(source="sensor"). With dense 15-minute sensor
data, sensor_features_v1() builds the inputs for the v1 ONNX model; nothing else changes.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BACKTEST = ROOT / "results" / "manual_backtest.json"
VERSION = "2.0.0"
SOURCES = ("manual", "sensor")
EVENTS = (None, "irrigation", "rain")
MAX_FORECAST_AGE_H = 24.0
SLOT_H = 4

# Field capacity / wilting point, % volumetric water content. Only values printed in FAO-56
# (Example 36, which takes them from Table 19) are included; anything else must be entered.
SOIL_PRESETS = {
    "loamy_sand": {"name": "Loamy sand", "fc": 15.0, "wp": 6.0},
    "silt": {"name": "Silt", "fc": 32.0, "wp": 15.0},
    "silty_clay": {"name": "Silty clay", "fc": 35.0, "wp": 23.0},
}
SOIL_SOURCE = "FAO Irrigation and Drainage Paper 56, Example 36 (values from Table 19)"
P_DEPLETION = {"millet": 0.55, "sorghum": 0.55}
P_SOURCE = "FAO-56 Table 22 (p at ETc about 5 mm/day)"
STABLE_PP_PER_H = 0.05  # |slope| below ~1.2 percentage points a day is called stable

_SCHEMA = """
CREATE TABLE IF NOT EXISTS moisture_readings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  observed_at TEXT NOT NULL,
  entered_at TEXT NOT NULL,
  value_pct REAL NOT NULL CHECK (value_pct >= 0 AND value_pct <= 100),
  source TEXT NOT NULL CHECK (source IN ('manual', 'sensor')),
  device_id TEXT NOT NULL DEFAULT '',
  event TEXT CHECK (event IS NULL OR event IN ('irrigation', 'rain')),
  note TEXT,
  flags TEXT,
  UNIQUE (source, device_id, observed_at)
);
CREATE INDEX IF NOT EXISTS ix_moisture_observed ON moisture_readings(observed_at);
"""


def _utc(ts: Any = None) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    if isinstance(ts, datetime):
        d = ts
    else:
        s = str(ts).strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(s)
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600.0


def _error_bands() -> dict[int, dict]:
    """Persistence error by horizon from the 30 cm regular-4h backtest (test period)."""
    try:
        r = json.loads(BACKTEST.read_text())["results"]["port1_water_content/regular_4h"]
        return {h: {"mae": r[f"{h}h"]["test"]["persistence"]["mae"],
                    "p90": r[f"{h}h"]["test"]["persistence"]["p90_abs_error"]} for h in (4, 8, 12, 24)}
    except (OSError, KeyError, ValueError):
        return {}


class MoistureLog:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_SCHEMA)
        self.bands = _error_bands()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    # ------------------------------------------------------------------ write
    def add_reading(self, value_pct: Any, observed_at: Any = None, source: str = "manual",
                    event: str | None = None, note: str | None = None, device_id: str | None = None,
                    now: Any = None) -> dict:
        try:
            v = float(value_pct)
        except (TypeError, ValueError):
            raise ValueError("Moisture must be a number (percent volumetric water content).") from None
        if not np.isfinite(v) or not 0 <= v <= 100:
            raise ValueError(f"Moisture {value_pct} is outside 0-100 %.")
        if source not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}")
        event = event or None
        if event not in EVENTS:
            raise ValueError("event must be empty, 'irrigation' or 'rain'")
        now_d = _utc(now)
        obs = _utc(observed_at) if observed_at else now_d
        if obs > now_d + timedelta(minutes=5):
            raise ValueError("The reading time is in the future.")
        prev = self._previous(obs)
        flags = self._flags(v, obs, prev, event)
        with self._lock, self._conn() as c:
            try:
                cur = c.execute(
                    "INSERT INTO moisture_readings (observed_at, entered_at, value_pct, source, device_id, event, note, flags)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (_iso(obs), _iso(now_d), round(v, 2), source, device_id or "", event, (note or "")[:200] or None,
                     json.dumps(flags) if flags else None))
            except sqlite3.IntegrityError:
                raise ValueError(f"A {source} reading for {_iso(obs)} already exists.") from None
            rid = cur.lastrowid
        return {**self.get(rid), "flags": flags}

    def delete_reading(self, rid: int) -> bool:
        with self._lock, self._conn() as c:
            return c.execute("DELETE FROM moisture_readings WHERE id = ?", (rid,)).rowcount > 0

    def _flags(self, v: float, obs: datetime, prev: dict | None, event: str | None) -> list[str]:
        """Soft checks only: a flagged reading is kept and shown, never silently dropped."""
        if prev is None:
            return []
        dt = max(_hours(_utc(prev["observed_at"]), obs), 1e-6)
        d = v - prev["value_pct"]
        flags = []
        if d > 10 and event is None:
            flags.append(f"Rose {d:.1f} points in {dt:.1f} h without irrigation or rain noted: please confirm.")
        if d < -max(5.0, 0.5 * dt):
            flags.append(f"Fell {-d:.1f} points in {dt:.1f} h, faster than soil usually dries: check the reading.")
        return flags

    # ------------------------------------------------------------------ read
    def get(self, rid: int) -> dict:
        with self._conn() as c:
            row = c.execute("SELECT * FROM moisture_readings WHERE id = ?", (rid,)).fetchone()
        return self._row(row) if row else {}

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["flags"] = json.loads(d["flags"]) if d.get("flags") else []
        d["kind"] = "actual"
        return d

    def readings(self, until: datetime | None = None, since: datetime | None = None, limit: int = 1000) -> list[dict]:
        q, args = "SELECT * FROM moisture_readings WHERE 1=1", []
        if since is not None:
            q += " AND observed_at >= ?"
            args.append(_iso(since))
        if until is not None:
            q += " AND observed_at <= ?"
            args.append(_iso(until))
        q += " ORDER BY observed_at DESC, id DESC LIMIT ?"
        args.append(int(limit))
        with self._conn() as c:
            return [self._row(r) for r in c.execute(q, args).fetchall()]

    def _previous(self, obs: datetime) -> dict | None:
        r = self.readings(until=obs, limit=1)
        return r[0] if r else None

    # ------------------------------------------------------------------ analysis
    def band_for(self, age_h: float) -> dict | None:
        """Error band for a persistence estimate this many hours after the reading."""
        if not self.bands or age_h > MAX_FORECAST_AGE_H:
            return None
        hs = sorted(self.bands)
        if age_h <= hs[0]:
            return dict(self.bands[hs[0]])
        for lo, hi in zip(hs, hs[1:]):
            if age_h <= hi:
                w = (age_h - lo) / (hi - lo)
                return {k: round(self.bands[lo][k] + w * (self.bands[hi][k] - self.bands[lo][k]), 3)
                        for k in ("mae", "p90")}
        return dict(self.bands[hs[-1]])

    def trend(self, now: datetime) -> dict:
        rows = list(reversed(self.readings(until=now, since=now - timedelta(hours=24))))
        last_event = max((i for i, r in enumerate(rows) if r["event"]), default=None)
        if last_event is not None:
            rows = rows[last_event:]
        if len(rows) < 3:
            return {"direction": "insufficient readings", "slope_pp_per_h": None, "n": len(rows),
                    "basis": "needs 3 or more readings in the last 24 h (after any irrigation/rain)"}
        t = np.array([_hours(_utc(rows[0]["observed_at"]), _utc(r["observed_at"])) for r in rows])
        if t[-1] - t[0] < 6:
            return {"direction": "insufficient readings", "slope_pp_per_h": None, "n": len(rows),
                    "basis": "readings must span at least 6 h"}
        slope = float(np.polyfit(t, [r["value_pct"] for r in rows], 1)[0])
        direction = "stable" if abs(slope) < STABLE_PP_PER_H else ("rising" if slope > 0 else "falling")
        return {"direction": direction, "slope_pp_per_h": round(slope, 3), "slope_pp_per_day": round(slope * 24, 2),
                "n": len(rows), "span_h": round(float(t[-1] - t[0]), 1),
                "basis": "least-squares slope of actual readings, last 24 h; descriptive only, not used to forecast"}

    @staticmethod
    def soil_limits(soil: str | None = None, fc: Any = None, wp: Any = None) -> dict | None:
        if fc not in (None, "") and wp not in (None, ""):
            fc_f, wp_f = float(fc), float(wp)
            if not 0 < wp_f < fc_f <= 100:
                raise ValueError("Need 0 < wilting point < field capacity <= 100.")
            return {"name": "Custom", "fc": fc_f, "wp": wp_f, "source": "entered by user"}
        if soil in SOIL_PRESETS:
            return {**SOIL_PRESETS[soil], "source": SOIL_SOURCE}
        return None

    @staticmethod
    def status(value: float, limits: dict | None, crop: str = "millet") -> dict:
        if limits is None:
            return {"level": "unknown", "basis": "Choose a soil type or enter field capacity and wilting point."}
        p = P_DEPLETION.get(crop, 0.55)
        fc, wp = limits["fc"], limits["wp"]
        depletion = (fc - value) / (fc - wp)
        if value >= fc:
            level = "High"
        elif depletion >= p:
            level = "Low"
        else:
            level = "Moderate"
        return {"level": level, "depletion_fraction": round(max(depletion, 0.0), 3), "p": p,
                "field_capacity": fc, "wilting_point": wp,
                "basis": f"FAO-56 depletion: Low when more than {int(p*100)}% of available water is used "
                         f"({P_SOURCE}); High at or above field capacity. Soil limits: {limits['source']}."}

    def irrigation(self, latest: dict | None, age_h: float | None, st: dict, layer_m: float) -> dict:
        if latest is None:
            return {"action": "no data", "text": "Enter a soil moisture reading to get advice."}
        if age_h is not None and age_h > MAX_FORECAST_AGE_H:
            return {"action": "take reading",
                    "text": f"The latest reading is {age_h:.0f} h old. Take a new reading before deciding."}
        lvl = st["level"]
        if lvl == "Low":
            deficit_mm = (st["field_capacity"] - latest["value_pct"]) / 100 * layer_m * 1000
            return {"action": "irrigate", "deficit_mm": round(deficit_mm, 1), "layer_m": layer_m,
                    "text": f"Irrigate. Readily available water is used up. About {deficit_mm:.0f} mm refills "
                            f"the top {layer_m:g} m to field capacity."}
        if lvl == "Moderate":
            return {"action": "wait", "text": "No irrigation needed now. Take the next reading within 4 hours."}
        if lvl == "High":
            return {"action": "do not irrigate", "text": "Do not irrigate: soil is at or above field capacity."}
        return {"action": "unknown", "text": "Set the soil type to get irrigation advice."}

    def monitoring_log(self, now: datetime, days: float = 3) -> list[dict]:
        """4-hour slots, newest first. Derived on request; never stored as readings."""
        all_rows = list(reversed(self.readings(until=now, since=now - timedelta(days=days + 1), limit=5000)))
        # slots end at local clock hours 00, 04, 08, ... (the machine running the app)
        local = now.astimezone()
        end_local = local.replace(minute=0, second=0, microsecond=0)
        end_local -= timedelta(hours=end_local.hour % SLOT_H)
        end = end_local.astimezone(timezone.utc)
        out, t = [], end
        start = now - timedelta(days=days)
        while t >= start:
            slot_start = t - timedelta(hours=SLOT_H)
            known = [r for r in all_rows if _utc(r["observed_at"]) <= t]
            in_slot = [r for r in known if _utc(r["observed_at"]) > slot_start]
            entry = {"slot_end": _iso(t), "readings_in_slot": len(in_slot)}
            if not known:
                if out and out[-1]["kind"] == "no data":
                    break  # one "no data" row is enough before the first reading
                entry.update({"kind": "no data", "value_pct": None})
            elif in_slot:
                r = in_slot[-1]
                entry.update({"kind": "actual", "value_pct": r["value_pct"], "source": r["source"],
                              "observed_at": r["observed_at"], "reading_id": r["id"]})
            else:
                r = known[-1]
                age = _hours(_utc(r["observed_at"]), t)
                band = self.band_for(age)
                entry.update({"kind": "estimate" if band else "stale",
                              "value_pct": r["value_pct"] if band else None,
                              "based_on_reading_id": r["id"], "based_on_observed_at": r["observed_at"],
                              "age_h": round(age, 1), "error_band": band,
                              "explanation": ("No new reading in this slot; value carried forward from the "
                                              "last actual reading." if band else
                                              "Last reading is more than 24 h old; no estimate.")})
            out.append(entry)
            t -= timedelta(hours=SLOT_H)
        return out

    def analysis(self, now: Any = None, soil: str | None = None, fc: Any = None, wp: Any = None,
                 crop: str = "millet", layer_m: float = 0.3, days: float = 3) -> dict:
        now_d = _utc(now)
        rows = self.readings(until=now_d, limit=2)
        latest = rows[0] if rows else None
        previous = rows[1] if len(rows) > 1 else None
        age_h = _hours(_utc(latest["observed_at"]), now_d) if latest else None
        limits = self.soil_limits(soil, fc, wp)
        st = self.status(latest["value_pct"], limits, crop) if latest else {"level": "unknown"}
        change = None
        if latest and previous:
            dt = _hours(_utc(previous["observed_at"]), _utc(latest["observed_at"]))
            d = latest["value_pct"] - previous["value_pct"]
            change = {"points": round(d, 2), "hours": round(dt, 2),
                      "points_per_h": round(d / dt, 3) if dt > 0 else None,
                      "direction": "up" if d > 0 else "down" if d < 0 else "no change"}
        forecast = []
        if latest:
            for h in (4, 8, 12, 24):
                total = age_h + h
                band = self.band_for(total)
                forecast.append({"horizon_h": h, "at": _iso(now_d + timedelta(hours=h)), "kind": "forecast",
                                 "value_pct": latest["value_pct"] if band else None,
                                 "error_band": band,
                                 "status": (self.status(latest["value_pct"], limits, crop)["level"] if band else None),
                                 "note": None if band else "More than 24 h after the latest reading: take a new reading."})
        return {
            "version": VERSION, "now": _iso(now_d), "unit": "% volumetric water content",
            "latest": latest, "previous": previous,
            "latest_age_h": round(age_h, 2) if age_h is not None else None,
            "last_updated": latest["entered_at"] if latest else None,
            "change": change, "trend": self.trend(now_d), "status": st,
            "irrigation": self.irrigation(latest, age_h, st, layer_m),
            "forecast": forecast,
            "forecast_method": {"name": "persistence", "evidence": "results/manual_backtest.json",
                                "note": "Backtest on real sensor data sub-sampled at farmer-like schedules: trend "
                                        "extrapolation never beat persistence at 4-24 h. Error band = backtest MAE "
                                        "and 90th-percentile error at 30 cm (Italian field data; indicative)."},
            "monitoring_log": self.monitoring_log(now_d, days),
            "history": self.readings(until=now_d, since=now_d - timedelta(days=30), limit=500),
            "soil": limits, "soil_presets": {**SOIL_PRESETS}, "soil_source": SOIL_SOURCE,
        }

    # ------------------------------------------------------------------ future sensor
    def sensor_features_v1(self, now: Any = None, device_id: str | None = None) -> dict | None:
        """Inputs for the v1 ONNX model (15-minute lags), only from real sensor readings.

        Returns None unless every needed 15-minute slot has a real reading: no gap filling.
        """
        now_d = _utc(now)
        rows = [r for r in self.readings(until=now_d, since=now_d - timedelta(hours=24, minutes=30), limit=5000)
                if r["source"] == "sensor" and (device_id is None or r["device_id"] == (device_id or ""))]
        slots: dict[int, list[float]] = {}
        for r in rows:
            k = int(_hours(_utc(r["observed_at"]), now_d) * 4)  # 15-min slots back from now
            slots.setdefault(k, []).append(r["value_pct"] / 100.0)
        need = set(range(17)) | {96}
        if not need <= set(slots):
            return None
        s = {k: float(np.mean(v)) for k, v in slots.items()}
        win = [s[k] for k in range(16)]
        return {"lag_0": s[0], "lag_1": s[1], "lag_4": s[4], "lag_16": s[16],
                "lag_96": s[96], "mean_last_4h": float(np.mean(win)), "std_last_4h": float(np.std(win, ddof=1)),
                "delta_1": s[0] - s[1], "delta_4": s[0] - s[4]}

    def sensor_features_live(self, now: Any = None, device_id: str | None = None) -> dict:
        """Live-mode inputs for the v1 ONNX model from real sensor readings (15-minute slots).

        Unlike sensor_features_v1, history may be incomplete: a lag without a real reading is
        returned as None (the model's built-in imputer fills it) and listed in "missing".
        lag_0 (a reading in the last 15 minutes) is always required. No value is invented.
        """
        now_d = _utc(now)
        rows = [r for r in self.readings(until=now_d, since=now_d - timedelta(hours=24, minutes=30), limit=20000)
                if r["source"] == "sensor" and (device_id is None or r["device_id"] == (device_id or ""))]
        slots: dict[int, list[float]] = {}
        for r in rows:
            k = int(_hours(_utc(r["observed_at"]), now_d) * 4)
            slots.setdefault(k, []).append(r["value_pct"] / 100.0)
        s = {k: float(np.mean(v)) for k, v in slots.items()}
        if 0 not in s:
            return {"features": None, "missing": ["lag_0"], "slots_present": len(s)}
        lag = lambda k: s.get(k)  # noqa: E731
        win = [s[k] for k in range(16) if k in s]
        full = len(win) == 16
        f = {"lag_0": s[0], "lag_1": lag(1), "lag_4": lag(4), "lag_16": lag(16), "lag_96": lag(96),
             "mean_last_4h": float(np.mean(win)) if full else None,
             "std_last_4h": float(np.std(win, ddof=1)) if full else None,
             "delta_1": s[0] - s[1] if 1 in s else None, "delta_4": s[0] - s[4] if 4 in s else None}
        f = {k: (round(v, 5) if v is not None else None) for k, v in f.items()}
        return {"features": f, "missing": [k for k, v in f.items() if v is None], "slots_present": len(s)}

