"""Shared processing pipeline used by BOTH CSV upload and Arduino USB.

    reading -> validate -> fill pH / weather -> existing ML models -> save to history

A reading is a dict with N, P, K and optionally ph, temperature, humidity,
rainfall, area, sensor_timestamp, flag. The same reading always gives the same
prediction, whatever its source.
"""
from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Callable

log = logging.getLogger("vrps.pipeline")

DEFAULT_PH = 6.5
FERTILITY = "module_01_soil_fertility"
CROP = "module_03_crop_recommendation"

# physical limits; values outside are rejected (same limits as live.py)
LIMITS = {
    "N": (0, 1999), "P": (0, 1999), "K": (0, 1999),
    "ph": (3, 10), "temperature": (-20, 60), "humidity": (0, 100), "rainfall": (0, 20000),
}


def to_number(value) -> float | None:
    """'19' -> 19.0; '', 'abc', None -> None."""
    if value is None:
        return None
    try:
        n = float(str(value).strip())
    except ValueError:
        return None
    return n if n == n else None  # drop NaN


def check_npk(reading: dict) -> str | None:
    """Return why a reading must be rejected, or None if N, P, K are usable."""
    for key in ("N", "P", "K"):
        v = to_number(reading.get(key))
        if v is None:
            return f"{key} is missing or not a number"
        lo, hi = LIMITS[key]
        if not lo <= v <= hi:
            return f"{key}={v:g} is outside {lo}-{hi}"
    flag = to_number(reading.get("flag"))
    if flag is not None and flag == 0:
        return "sensor quality flag is 0 (device marked the reading bad)"
    if all(to_number(reading[k]) == 0 for k in ("N", "P", "K")):
        return "N, P and K are all 0 (probe not settled)"
    return None


def millet_fields(m: dict | None) -> dict:
    """History columns for the MILLETIQ recommendation (Uttar Pradesh NPK references)."""
    if not m:
        return {}
    if not m.get("ok"):
        return {"millet_status": m.get("message")}
    top = (m.get("ranking") or [{}])[0]
    ref = top.get("reference", {})
    return {"recommended_millet": m.get("recommended_name"),
            "millet_match_score": m.get("match_score"),
            "millet_npk_similarity": m.get("npk_similarity"),
            "millet_suitability": m.get("cultivation_suitability"),  # environmental cultivation suitability, %
            "millet_reference": (f"{ref.get('dose_kg_ha')} N:P2O5:K2O "
                                 + ("(published kg/ha, compared as mg/kg)" if m.get("units", {}).get("mode") == "direct"
                                    else "kg/ha (converted to mg/kg)")
                                 + f", {ref.get('condition')} ({ref.get('source_key')})") if ref else None,
            "millet_top3": "; ".join(f"{t['name']} {t['match_score']}" for t in m.get("top3", [])),
            "millet_status": m.get("status") + ("" if "seasonal rainfall" in m.get("factors_assessed", [])
                                                else " (rainfall not assessed)")}


def _optional(reading: dict, key: str) -> float | None:
    """A valid optional value from the reading, or None if absent/invalid."""
    v = to_number(reading.get(key))
    if v is None:
        return None
    lo, hi = LIMITS[key]
    return v if lo <= v <= hi else None


class Pipeline:
    def __init__(self, predict: Callable[[str, dict], dict], history, weather) -> None:
        self.predict = predict      # app._live_predict: the existing cached ONNX models
        self.history = history
        self.weather = weather
        self.lock = threading.Lock()
        self.latest_reading: dict | None = None
        # inputs of the latest Arduino prediction (N, P, K, pH, temperature, humidity, rainfall):
        # the Live feed and the module pages reuse them, so every module matches NPK Automation
        self.latest_arduino: dict | None = None

    def live_env(self, arduino_active: bool = True) -> dict:
        """Shared inputs for the Live feed and the module pages: {name: (value, source)}.

        While NPK Automation reads the Arduino, every input it uses (N, P, K, pH, temperature,
        humidity, rainfall) comes from its latest prediction, labelled "NPK Automation", so
        every module with the same inputs gets exactly the same values. Until its first
        prediction, "_wait" asks the modules to wait instead of using other values.
        Without NPK Automation (CSV mode / serial bridge), the same fallbacks it would use:
        pH 6.5 default and the weather API.
        """
        if arduino_active and self.latest_arduino:
            a, src = self.latest_arduino, "NPK Automation"
            return {"Nitrogen": (a["N"], src), "Phosphorous": (a["P"], src), "Potassium": (a["K"], src),
                    "ph": (a["ph"], src), "Temperature": (a["temperature"], src),
                    "Humidity": (a["humidity"], src), "Rainfall": (a["rainfall"], src)}
        wx = self.weather.current()
        env = {"ph": (DEFAULT_PH, "default 6.5"),
               "Temperature": (wx.get("temperature_c"), "weather API"),
               "Humidity": (wx.get("humidity_pct"), "weather API"),
               "Rainfall": (wx.get("rainfall_mm"), "weather API")}
        if arduino_active:
            env["_wait"] = (True, "flag")
        return env

    def process(self, reading: dict, source: str, batch_id: str | None = None, weather: dict | None = None) -> dict:
        """Validate one reading, run both models, save and return the record.

        Raises ValueError if N, P or K are unusable (nothing is saved then).
        """
        reason = check_npk(reading)
        if reason:
            raise ValueError(reason)
        n, p, k = (to_number(reading[x]) for x in ("N", "P", "K"))
        notes: list[str] = []

        # pH: use the reading's own value when valid, else the 6.5 default
        ph = _optional(reading, "ph")
        ph_source = "reading"
        if ph is None:
            ph, ph_source = DEFAULT_PH, "default 6.5"

        # temperature / humidity: reading first, then the weather API
        wx = weather if weather is not None else self.weather.current()
        temp, hum = _optional(reading, "temperature"), _optional(reading, "humidity")
        if temp is not None and hum is not None:
            weather_source = "reading"
        else:
            temp = temp if temp is not None else wx.get("temperature_c")
            hum = hum if hum is not None else wx.get("humidity_pct")
            weather_source = "weather API (at processing time)" if wx.get("available") else "unavailable"

        rain = _optional(reading, "rainfall")
        rain_source = "reading"
        if rain is None:
            rain = wx.get("rainfall_mm")
            rain_source = f"weather API ({wx.get('rainfall_note', '')})" if rain is not None else "unavailable"

        record = {
            "prediction_id": uuid.uuid4().hex[:12],
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input_source": source,
            "batch_id": batch_id,
            "area": reading.get("area") or None,
            "sensor_timestamp": reading.get("sensor_timestamp") or None,
            "nitrogen": n, "phosphorus": p, "potassium": k,
            "soil_ph": ph, "ph_source": ph_source,
            "temperature_c": temp, "humidity_pct": hum, "weather_source": weather_source,
            "rainfall_mm": rain, "rainfall_source": rain_source,
            "soil_fertility": None, "fertility_confidence": None,
            "recommended_crop": None, "crop_confidence": None,
            "recommended_millet": None, "millet_suitability": None, "millet_top3": None, "millet_status": None,
            "millet_match_score": None, "millet_npk_similarity": None, "millet_reference": None,
        }

        with self.lock:
            # Soil fertility: model feature names, other nutrients left empty for the in-model imputer
            fert_in = {"N": n, "P": p, "K": k, "ph": ph,
                       "ec": None, "oc": None, "S": None, "zn": None, "fe": None, "cu": None, "Mn": None, "B": None}
            try:
                fr = self.predict(FERTILITY, fert_in)
                record["soil_fertility"] = fr["fertility"]
                record["fertility_confidence"] = round(fr["confidence"], 4)
            except Exception as exc:  # noqa: BLE001
                log.exception("fertility model failed")
                notes.append(f"fertility model error: {exc}")

            # Crop: needs every feature; skip (do not guess) if weather is missing
            missing = [name for name, v in (("temperature", temp), ("humidity", hum), ("rainfall", rain)) if v is None]
            if missing:
                notes.append("crop skipped: no " + ", ".join(missing))
            else:
                crop_in = {"N": n, "P": p, "K": k, "pH": ph, "Temperature": temp, "Humidity": hum, "Rainfall": rain}
                # optional MILLETIQ inputs (CSV columns); otherwise millet_config.json is used.
                # Uttar Pradesh is the only reference context, so there is no state input.
                for key, field in (("Seasonal_Rainfall", "seasonal_rainfall"), ("Soil_Type", "soil_type")):
                    if reading.get(field) not in (None, ""):
                        crop_in[key] = reading[field]
                try:
                    cr = self.predict(CROP, crop_in)
                    # MILLETIQ: "crop" is the recommended millet, "confidence" its match score / 100
                    record["recommended_crop"] = cr["crop"]
                    record["crop_confidence"] = round(cr["confidence"], 4) if cr.get("confidence") is not None else None
                    record.update(millet_fields(cr.get("millet")))
                except Exception as exc:  # noqa: BLE001
                    log.exception("crop model failed")
                    notes.append(f"crop model error: {exc}")

        record["data_status"] = "ok" if not notes else "partial: " + "; ".join(notes)
        self.history.add(record)
        self.latest_reading = {"N": n, "P": p, "K": k, "source": source, "time": record["timestamp_utc"],
                               "sensor_timestamp": record["sensor_timestamp"]}
        if source == "Arduino":
            self.latest_arduino = {"N": n, "P": p, "K": k, "ph": ph, "temperature": temp,
                                   "humidity": hum, "rainfall": rain, "time": record["timestamp_utc"]}
        return record
