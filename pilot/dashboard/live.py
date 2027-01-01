"""Live inputs for the pilot console.

- NPK: read live from the USB serial port (Arduino / ESP32 printing the soil
  NPK sensor). The Arduino's port is found automatically: plug it in and the
  reader connects; unplug it and the reader waits for it to come back.
- Soil moisture: read from the same serial line (Module 2). Readings are kept
  in 15-minute buckets (logged to data/moisture_log.csv) to build Module 2's
  lag features.
- Temperature, humidity and rainfall: Open-Meteo for a lat/lon.

Everything else on the dashboard stays manual. Live values only pre-fill the
form; the user can still edit them before running inference.

Config (environment variables, all optional):
  VRPS_SERIAL_PORT   fix a port, e.g. COM3 or /dev/ttyUSB0 (default: auto-detect)
  VRPS_SERIAL_AUTO   set to 0 to not start auto-detect at launch
  VRPS_SERIAL_BAUD   default 9600
  VRPS_LAT, VRPS_LON default: ABESIT campus, Ghaziabad
  VRPS_MOIST_LOG     soil moisture log file (default: data/moisture_log.csv)
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DEFAULT_LAT = float(os.environ.get("VRPS_LAT", "28.6303"))
DEFAULT_LON = float(os.environ.get("VRPS_LON", "77.4385"))
DEFAULT_BAUD = int(os.environ.get("VRPS_SERIAL_BAUD", "9600"))

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_TTL_S = 300  # Open-Meteo current values update every 15 min; 5 min cache is enough.
STALE_AFTER_S = 30   # NPK reading older than this is flagged stale in the UI.
NPK_UNIT = "mg/kg"   # what the USB NPK sensor prints; Module 1 converts it to kg/ha itself
RAIN_DAYS = 30       # Rainfall = total precipitation over the last RAIN_DAYS days (mm).
# Module 3 learned whole-season weather, so it gets the kharif normal of the place, not today's values.
NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
SEASON_MONTHS = {"JUN": 30, "JUL": 31, "AUG": 31, "SEP": 30}  # month -> days
SEASON_RETRY_S = 600  # after a failed request, wait this long before asking again
AUTO_PORT = "auto"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- NPK parsing
# Accepts the common sketch outputs, one per line or all on one line:
#   "Nitrogen: 40 mg/kg"   "N=40"   "N: 40, P: 20, K: 30"
#   "Phosphorous: 20"      "Potassium = 30"
#   "40,20,30"  (bare CSV, taken as N,P,K)
#   {"N": 40, "P": 20, "K": 30}
_SEP = r"\b(?:\s*\([^)]*\))?\s*[:=]?\s*(-?\d+(?:\.\d+)?)"  # optional "(mg/kg)" then ":" or "="
_KEY_PATTERNS = {
    "N": re.compile(r"\b(?:n|nitrogen)" + _SEP, re.I),
    "P": re.compile(r"\b(?:p|phosphorous|phosphorus)" + _SEP, re.I),
    "K": re.compile(r"\b(?:k|potassium)" + _SEP, re.I),
}
_CSV3 = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*$")


def parse_npk_line(line: str) -> dict[str, float]:
    """Return whichever of N, P, K the line contains (may be empty)."""
    line = line.strip()
    if not line:
        return {}
    if line.startswith("{"):
        try:
            obj = json.loads(line)
            out = {}
            for key, aliases in (("N", ("N", "n", "nitrogen")), ("P", ("P", "p", "phosphorous", "phosphorus")),
                                 ("K", ("K", "k", "potassium"))):
                for a in aliases:
                    if a in obj:
                        out[key] = float(obj[a])
                        break
            return out
        except (ValueError, TypeError):
            return {}
    m = _CSV3.match(line)
    if m:
        return {"N": float(m.group(1)), "P": float(m.group(2)), "K": float(m.group(3))}
    out = {}
    for key, pat in _KEY_PATTERNS.items():
        hit = pat.search(line)
        if hit:
            out[key] = float(hit.group(1))
    return out


# ---------------------------------------------------------------- soil moisture
# Accepts, on its own line or mixed with NPK:
#   "Moisture: 22.5 %"   "Soil moisture = 0.225"   "SM: 22.5"   "VWC: 0.225"
#   {"moisture": 22.5}   {"soil_moisture": 0.225}   {"vwc": 0.225}
# Value <= 1 is taken as a fraction, 1..100 (or a trailing %) as percent.
# Raw ADC counts (> 100) are rejected: calibrate on the Arduino and print % instead.
_MOIST_RE = re.compile(
    r"\b(?:soil[\s_-]*)?(?:moisture|vwc|sm)\b(?:\s*\([^)]*\))?\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*(%)?", re.I
)
_MOIST_JSON_KEYS = ("moisture", "soil_moisture", "soilMoisture", "Moisture", "vwc", "VWC", "sm", "SM")


def parse_moisture_line(line: str) -> tuple[float, bool] | None:
    """Return (value, has_percent_sign) if the line carries a soil moisture reading."""
    line = line.strip()
    if line.startswith("{"):
        try:
            obj = json.loads(line)
        except ValueError:
            return None
        for k in _MOIST_JSON_KEYS:
            if k in obj:
                try:
                    return float(obj[k]), False
                except (TypeError, ValueError):
                    return None
        return None
    hit = _MOIST_RE.search(line)
    return (float(hit.group(1)), bool(hit.group(2))) if hit else None


def moisture_to_fraction(value: float, percent: bool) -> float:
    """Convert a sensor value to volumetric water content fraction (Module 2 unit)."""
    if percent or value > 1:
        if value > 100:
            raise ValueError(f"moisture {value} looks like a raw ADC count; print % or a 0-1 fraction")
        value = value / 100.0
    if not 0 <= value <= 1:
        raise ValueError(f"moisture {value} out of range 0-1")
    return value


SLOT_S = 15 * 60          # Module 2 was trained on 15-minute readings
HISTORY_SLOTS = 96        # lag_96 = 24 h back
MOIST_LOG = os.environ.get("VRPS_MOIST_LOG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "moisture_log.csv")
MOIST_LOG_EVERY_S = 60    # write at most one log row a minute


class MoistureHistory:
    """15-minute buckets of live soil moisture, for Module 2's lag features.

    Each bucket holds the mean of the readings in that 15 minutes. Readings are
    also appended to data/moisture_log.csv so history survives a restart.
    """

    def __init__(self, log_path: str = MOIST_LOG) -> None:
        self._lock = threading.Lock()
        self.log_path = log_path
        self.buckets: dict[int, list[float]] = {}  # bucket -> [sum, count]
        self._last_log = 0.0
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.log_path):
            return
        keep_from = time.time() - (HISTORY_SLOTS + 2) * SLOT_S
        try:
            with open(self.log_path, encoding="utf-8") as fh:
                for row in fh:
                    parts = row.strip().split(",")
                    if len(parts) < 2 or parts[0] == "epoch":
                        continue
                    try:
                        ts, val = float(parts[0]), float(parts[1])
                    except ValueError:
                        continue
                    if ts >= keep_from:
                        self._add(ts, val)
        except OSError:
            pass

    def _add(self, ts: float, frac: float) -> None:
        b = self.buckets.setdefault(int(ts // SLOT_S), [0.0, 0])
        b[0] += frac
        b[1] += 1

    def add(self, ts: float, frac: float) -> None:
        with self._lock:
            self._add(ts, frac)
            oldest = int(ts // SLOT_S) - HISTORY_SLOTS - 2
            for k in [k for k in self.buckets if k < oldest]:
                del self.buckets[k]
            if ts - self._last_log < MOIST_LOG_EVERY_S:
                return
            self._last_log = ts
        try:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
            new = not os.path.exists(self.log_path)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                if new:
                    fh.write("epoch,water_content,utc\n")
                fh.write(f"{ts:.0f},{frac:.4f},{datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec='seconds')}\n")
        except OSError:
            pass  # logging is best effort; live values still work

    def features(self, now: float | None = None) -> dict:
        """Module 2 features from the bucket history.

        A missing 15-min slot takes the nearest newer slot's value; those features
        are listed in "approx" so the UI can say the prediction is approximate.
        """
        now = time.time() if now is None else now
        cur = int(now // SLOT_S)
        with self._lock:
            raw = [self.buckets.get(cur - k) for k in range(HISTORY_SLOTS + 1)]
        # Round to 3 dp like the training data, so sensor jitter does not keep changing the form.
        slots = [round(b[0] / b[1], 3) if b and b[1] else None for b in raw]
        present = sum(v is not None for v in slots)
        if slots[0] is None:
            return {"features": None, "approx": [], "complete": False, "slots_present": present,
                    "slots_needed": HISTORY_SLOTS + 1}
        filled, missing_k = [], set()
        last = slots[0]
        for k, v in enumerate(slots):
            if v is None:
                missing_k.add(k)
                v = last
            filled.append(v)
            last = v
        win = filled[:16]
        mean = sum(win) / 16
        std = (sum((x - mean) ** 2 for x in win) / 15) ** 0.5  # sample std, as in training
        feats = {
            "lag_0": filled[0], "lag_1": filled[1], "lag_4": filled[4], "lag_16": filled[16], "lag_96": filled[96],
            "mean_last_4h": round(mean, 5), "std_last_4h": round(std, 5),
            "delta_1": round(filled[0] - filled[1], 3), "delta_4": round(filled[0] - filled[4], 3),
        }
        approx = [f"lag_{k}" for k in (1, 4, 16, 96) if k in missing_k]
        if missing_k & set(range(16)):
            approx += ["mean_last_4h", "std_last_4h"]
        if 1 in missing_k:
            approx.append("delta_1")
        if 4 in missing_k:
            approx.append("delta_4")
        return {"features": feats, "approx": approx, "complete": not approx, "slots_present": present,
                "slots_needed": HISTORY_SLOTS + 1}


moisture_history = MoistureHistory()


# ---------------------------------------------------------------- serial reader
class SerialNPK:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.port: str | None = None
        self.baud: int = DEFAULT_BAUD
        self.values: dict[str, float] = {}
        self.updated: dict[str, float] = {}  # key -> epoch seconds
        self.last_line: str | None = None
        self.error: str | None = None
        self.connected = False
        self.auto = False
        # Soil moisture arrives on the same serial line as NPK (same Arduino).
        self.moisture: float | None = None       # fraction 0-1
        self.moisture_raw: str | None = None     # as the sensor printed it
        self.moisture_at: float | None = None
        self.moisture_error: str | None = None

    # -- control
    def connect(self, port: str, baud: int | None = None) -> None:
        """Connect to a fixed port, or pass "auto" to find the Arduino by itself."""
        self.disconnect()
        auto = port.strip().lower() == AUTO_PORT
        with self._lock:
            self.auto = auto
            self.port = None if auto else port
            self.baud = baud or DEFAULT_BAUD
            self.error = None
            self.values, self.updated = {}, {}
            self.last_line = None
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="vrps-serial", daemon=True)
        self._thread.start()

    def disconnect(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self._thread = None
        with self._lock:
            self.connected = False
            self.auto = False

    # -- worker
    def _run(self) -> None:
        try:
            import serial  # pyserial
        except ImportError:
            with self._lock:
                self.error = "pyserial not installed: pip install pyserial"
            return
        while not self._stop.is_set():
            if self.auto:
                found = detect_arduino_port()
                with self._lock:
                    self.port = found
                    if not found:
                        self.connected = False
                        self.error = "No Arduino found. Plug in the USB cable."
                if not found:
                    self._stop.wait(2)
                    continue
            try:
                # serial_for_url accepts COM3 / /dev/ttyUSB0 and also socket://host:port for testing.
                with serial.serial_for_url(self.port, self.baud, timeout=1) as ser:
                    with self._lock:
                        self.connected, self.error = True, None
                    while not self._stop.is_set():
                        raw = ser.readline()
                        if not raw:
                            continue
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        parsed = parse_npk_line(line)
                        moist = parse_moisture_line(line)
                        now = time.time()
                        frac, merr = None, None
                        if moist is not None:
                            try:
                                frac = moisture_to_fraction(*moist)
                            except ValueError as exc:
                                merr = str(exc)
                        with self._lock:
                            self.last_line = line[:200]
                            for k, v in parsed.items():
                                self.values[k] = v
                                self.updated[k] = now
                            if moist is not None:
                                self.moisture_raw = f"{moist[0]:g}{'%' if moist[1] else ''}"
                                self.moisture_error = merr
                                if frac is not None:
                                    self.moisture, self.moisture_at = frac, now
                        if frac is not None:
                            moisture_history.add(now, frac)
            except Exception as exc:  # noqa: BLE001 - port busy, unplugged, etc.
                with self._lock:
                    self.connected = False
                    self.error = str(exc)
                # Retry (board unplugged / Arduino IDE Serial Monitor holding the port).
                # In auto mode the next pass rescans, so a new COM number is picked up.
                self._stop.wait(2)

    # -- read
    def snapshot(self) -> dict:
        with self._lock:
            now = time.time()
            ages = {k: round(now - t, 1) for k, t in self.updated.items()}
            complete = all(k in self.values for k in ("N", "P", "K"))
            stale = (not complete) or any(a > STALE_AFTER_S for a in ages.values())
            return {
                "port": self.port,
                "auto": self.auto,
                "baud": self.baud,
                "connected": self.connected,
                "values": dict(self.values),
                "age_s": ages,
                "complete": complete,
                "stale": stale,
                "last_line": self.last_line,
                "error": self.error,
                "unit_note": "Sensor unit is taken as mg/kg. Module 1 converts it to kg/ha; Module 4 turns it into the crop's need.",
            }

    def moisture_snapshot(self) -> dict:
        with self._lock:
            age = round(time.time() - self.moisture_at, 1) if self.moisture_at else None
            out = {
                "port": self.port,
                "auto": self.auto,
                "connected": self.connected,
                "error": self.error,
                "value": self.moisture,
                "percent": round(self.moisture * 100, 1) if self.moisture is not None else None,
                "raw": self.moisture_raw,
                "moisture_error": self.moisture_error,
                "age_s": age,
                "stale": age is None or age > STALE_AFTER_S,
                "last_line": self.last_line,
            }
        out["history"] = moisture_history.features()
        return out


# USB vendor ids of Arduino boards and the USB-serial chips on clones / ESP boards.
_ARDUINO_VIDS = {
    0x2341: "Arduino", 0x2A03: "Arduino", 0x1B4F: "SparkFun", 0x239A: "Adafruit",
    0x1A86: "CH340", 0x0403: "FTDI", 0x10C4: "CP210x", 0x303A: "Espressif",
}
_ARDUINO_WORDS = ("arduino", "ch340", "ch341", "ch910", "wch", "cp210", "ftdi", "usb-serial", "usb serial", "esp32")


def _port_score(p) -> int:
    """Higher = more likely to be the Arduino. 0 = not a USB serial device."""
    text = f"{p.description or ''} {p.manufacturer or ''} {p.product or ''}".lower()
    if "bluetooth" in text:
        return 0
    if p.vid in (0x2341, 0x2A03) or "arduino" in text:
        return 3
    if p.vid in _ARDUINO_VIDS or any(w in text for w in _ARDUINO_WORDS):
        return 2
    if p.vid is not None:  # some other USB serial device
        return 1
    return 0


def detect_arduino_port() -> str | None:
    """Return the device name of the most Arduino-like USB serial port, or None."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    best = max(((_port_score(p), p.device) for p in list_ports.comports()), default=(0, None))
    return best[1] if best[0] > 0 else None


def list_serial_ports() -> list[dict]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    ports = sorted(list_ports.comports(), key=_port_score, reverse=True)
    return [{"device": p.device, "description": p.description, "arduino": _port_score(p) >= 2} for p in ports]


# ---------------------------------------------------------------- weather
_weather_cache: dict[tuple[float, float], tuple[float, dict]] = {}
_weather_lock = threading.Lock()


_season_cache: dict[tuple[float, float], dict] = {}
_season_failed: dict[tuple[float, float], float] = {}


def fetch_season(lat: float, lon: float) -> dict:
    """June-September normal of a place (NASA POWER, 2001 onwards): mean temperature and humidity, total rainfall."""
    key = (round(lat, 2), round(lon, 2))
    if key in _season_cache:
        return _season_cache[key]
    query = urllib.parse.urlencode({"latitude": key[0], "longitude": key[1], "parameters": "T2M,RH2M,PRECTOTCORR",
                                    "community": "AG", "format": "JSON"})
    with urllib.request.urlopen(f"{NASA_POWER_URL}?{query}", timeout=10) as resp:
        months = json.loads(resp.read().decode("utf-8"))["properties"]["parameter"]
    total = {name: [float(months[name][m]) * days for m, days in SEASON_MONTHS.items()] for name in months}
    if any(months[name][m] < -900 for name in months for m in SEASON_MONTHS):  # NASA POWER marks no data with -999
        raise ValueError("NASA POWER has no data for this place")
    days = sum(SEASON_MONTHS.values())
    out = {
        "values": {
            "Temperature": round(sum(total["T2M"]) / days, 1),
            "Humidity": round(sum(total["RH2M"]) / days, 1),
            "Rainfall": round(sum(total["PRECTOTCORR"])),
        },
        "units": {"Temperature": "°C", "Humidity": "%", "Rainfall": "mm"},
        "period": "June-September",
        "source": "NASA POWER climatology",
    }
    _season_cache[key] = out
    return out


def _season_or_none(lat: float, lon: float) -> dict | None:
    """The season normal, or None if its source cannot be reached: the current weather must still work."""
    key = (round(lat, 2), round(lon, 2))
    if time.time() - _season_failed.get(key, 0) < SEASON_RETRY_S:
        return None
    try:
        return fetch_season(lat, lon)
    except Exception:  # noqa: BLE001 - offline, DNS, API down
        _season_failed[key] = time.time()
        return None


def fetch_weather(lat: float | None = None, lon: float | None = None, force: bool = False) -> dict:
    lat = DEFAULT_LAT if lat is None else lat
    lon = DEFAULT_LON if lon is None else lon
    key = (round(lat, 4), round(lon, 4))
    with _weather_lock:
        hit = _weather_cache.get(key)
        if hit and not force and time.time() - hit[0] < WEATHER_TTL_S:
            return {**hit[1], "cached": True}

    query = urllib.parse.urlencode(
        {
            "latitude": key[0],
            "longitude": key[1],
            "current": "temperature_2m,relative_humidity_2m",
            "daily": "precipitation_sum",
            "past_days": RAIN_DAYS,
            "forecast_days": 1,
            "timezone": "auto",
        }
    )
    req = urllib.request.Request(f"{OPEN_METEO_URL}?{query}", headers={"User-Agent": "vrps-pilot-console"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cur = data.get("current") or {}
    units = data.get("current_units") or {}
    daily = data.get("daily") or {}
    # past_days rows come first, then today's (partly forecast) row: sum only the past days.
    past_dates = (daily.get("time") or [])[:RAIN_DAYS]
    rain_days = [r for r in (daily.get("precipitation_sum") or [])[:RAIN_DAYS] if r is not None]
    rainfall = round(sum(rain_days), 1) if rain_days else None
    out = {
        "lat": key[0],
        "lon": key[1],
        "time": cur.get("time"),
        "timezone": data.get("timezone"),
        "values": {
            "Temperature": cur.get("temperature_2m"),
            "Humidity": cur.get("relative_humidity_2m"),
            "Rainfall": rainfall,
        },
        "units": {
            "Temperature": units.get("temperature_2m", "°C"),
            "Humidity": units.get("relative_humidity_2m", "%"),
            "Rainfall": f"mm / {RAIN_DAYS} d",
        },
        "rain_window": {
            "days": len(rain_days),
            "from": past_dates[0] if past_dates else None,
            "to": past_dates[-1] if past_dates else None,
        },
        "season": _season_or_none(key[0], key[1]),
        "fetched_utc": _now_iso(),
        "source": "open-meteo current (air at 2 m, model grid, not an on-field sensor)",
    }
    with _weather_lock:
        _weather_cache[key] = (time.time(), out)
    return {**out, "cached": False}


serial_npk = SerialNPK()
if os.environ.get("VRPS_SERIAL_PORT"):
    serial_npk.connect(os.environ["VRPS_SERIAL_PORT"])
elif os.environ.get("VRPS_SERIAL_AUTO", "1") != "0":
    serial_npk.connect(AUTO_PORT)  # find the Arduino by itself, keep watching for it
