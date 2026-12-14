"""Live crop recommendation from an Arduino Uno NPK sensor, in the terminal (no dashboard).

    Arduino (USB) -> N, P, K  +  pH 6.5  +  weather API  ->  crop model  ->  terminal + CSV log

Run (from this folder):
    python3 arduino_live.py --lat 29.0 --lon 77.0                 # auto-detect the Arduino
    python3 arduino_live.py --lat 29.0 --lon 77.0 --rainfall 100   # use your own rainfall value
    python3 arduino_live.py --list                                 # show serial ports
    python3 arduino_live.py --simulate "../../Sensor logs/NPK LOG.csv"   # test without hardware

Stop with Ctrl+C. Close the Arduino IDE Serial Monitor first (only one program can use the port).
Every prediction is added to results/arduino_predictions.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from src.infer import CropRecommendationModel  # noqa: E402  (existing model, unchanged)

LOG_FILE = HERE / "results" / "arduino_predictions.csv"
SAVED_LOCATION = HERE.parent / "dashboard" / "data" / "weather_location.json"  # set from the dashboard, if any
KNOWN_VIDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}  # Arduino, CH340 clones, FTDI, CP210x
NAME_HINTS = ("usbmodem", "usbserial", "ttyacm", "ttyusb", "wchusbserial", "arduino", "ch340")
LOG_LAYOUT = ["area", "timestamp", "n", "p", "k", "flag"]  # same layout as NPK LOG.csv
WINDOW = 5  # readings that must agree before predicting

NAMES = {"n": "N", "nitrogen": "N", "p": "P", "phosphorus": "P", "phosphorous": "P",
         "k": "K", "potassium": "K", "qualityflag": "flag", "flag": "flag", "area": "area"}
PAIR = re.compile(r"([A-Za-z][A-Za-z ]*?)\s*[:=]\s*(-?\d+(?:\.\d+)?)")


def norm(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def number(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ weather
class Weather:
    """Air temperature, air humidity and last-N-days rainfall from Open-Meteo (no API key)."""

    def __init__(self, lat, lon, rain_days=30):
        self.lat, self.lon, self.rain_days = lat, lon, rain_days
        self.data, self.when, self.last_try = None, 0.0, 0.0

    def get(self) -> dict | None:
        now = time.time()
        if self.lat is None or (self.data and now - self.when < 900) or now - self.last_try < 60:
            return self.data
        self.last_try = now
        query = urllib.parse.urlencode({
            "latitude": self.lat, "longitude": self.lon, "timezone": "auto",
            "current": "temperature_2m,relative_humidity_2m",
            "daily": "precipitation_sum", "past_days": self.rain_days, "forecast_days": 1})
        try:
            try:
                import certifi
                ctx = ssl.create_default_context(cafile=certifi.where())
            except ImportError:
                ctx = ssl.create_default_context()
            with urllib.request.urlopen(f"https://api.open-meteo.com/v1/forecast?{query}", timeout=10, context=ctx) as r:
                raw = json.loads(r.read())
            past = raw["daily"]["precipitation_sum"][: self.rain_days]
            self.data = {
                "temperature": float(raw["current"]["temperature_2m"]),
                "humidity": float(raw["current"]["relative_humidity_2m"]),
                "rainfall": round(sum(past), 1) if None not in past and len(past) == self.rain_days else None,
            }
            self.when = now
            print(f"  [weather] {self.data['temperature']} °C, {self.data['humidity']} % humidity, "
                  f"rain last {self.rain_days} days: {self.data['rainfall']} mm")
        except Exception as exc:  # noqa: BLE001
            print(f"  [weather] not available: {exc}  (keeping last good values: {self.data})")
        return self.data


# ------------------------------------------------------------------ parsing serial lines
class Parser:
    """Turns serial lines into {'N','P','K','flag','area'} readings. Formats:
    CSV with header | NPK LOG layout rows | 19,27,55 | N: 19 P: 27 K: 55 | one nutrient per line."""

    def __init__(self):
        self.header: list[str] | None = None
        self.partial: dict = {}

    def feed(self, line: str) -> dict | None:
        line = line.strip().strip("\x00")
        parts = [x.strip() for x in line.split(",")]
        values = {}
        pairs = PAIR.findall(line)
        if pairs:
            values = {NAMES[norm(k)]: number(v) for k, v in pairs if norm(k) in NAMES}
        elif len(parts) >= 2 and all(number(x) is None for x in parts):
            self.header = [NAMES.get(norm(x), norm(x)) for x in parts]  # a header row
            return None
        else:
            cols = self.header if self.header and len(self.header) == len(parts) else \
                LOG_LAYOUT if len(parts) == 6 else ["N", "P", "K"] if len(parts) == 3 else None
            if cols is None:
                return None
            cols = [NAMES.get(c, c) for c in cols]
            values = {c: (v if c == "area" else number(v)) for c, v in zip(cols, parts) if c in ("N", "P", "K", "flag", "area")}
        self.partial.update({k: v for k, v in values.items() if v is not None})
        if all(k in self.partial for k in ("N", "P", "K")):
            reading, self.partial = self.partial, {}
            return reading
        return None


def problem(r: dict) -> str | None:
    """Why a reading can't be used, or None."""
    if r.get("flag") == 0:
        return "sensor quality flag 0"
    if any(not 0 <= r[k] <= 1999 for k in ("N", "P", "K")):
        return "value out of range"
    if r["N"] == r["P"] == r["K"] == 0:
        return "all zeros (probe settling)"
    return None


# ------------------------------------------------------------------ main loop
class Live:
    def __init__(self, args):
        self.model = CropRecommendationModel()
        self.args = args
        self.weather = Weather(args.lat, args.lon, args.rain_days)
        self.parser = Parser()
        self.window: deque = deque(maxlen=WINDOW)
        self.last_key = None
        LOG_FILE.parent.mkdir(exist_ok=True)

    def line(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        print(f"  serial> {text}")
        reading = self.parser.feed(text)
        if reading is None:
            return
        why = problem(reading)
        if why:
            print(f"          skipped: {why}")
            return
        if self.window and self.window[-1].get("area") != reading.get("area"):
            self.window.clear()  # probe moved to a new site
        self.window.append(reading)
        if len(self.window) < WINDOW:
            print(f"          settling {len(self.window)}/{WINDOW}")
            return
        mid = {}
        for k in ("N", "P", "K"):
            vals = sorted(r[k] for r in self.window)
            if vals[-1] - vals[0] > max(2, 0.1 * vals[WINDOW // 2]):
                print("          readings still changing, waiting")
                return
            mid[k] = vals[WINDOW // 2]
        key = (mid["N"], mid["P"], mid["K"])
        if key != self.last_key:
            self.last_key = key
            self.predict(mid, reading.get("area"))

    def predict(self, npk: dict, area) -> None:
        wx = self.weather.get() or {}
        temp, hum = wx.get("temperature"), wx.get("humidity")
        rain = self.args.rainfall if self.args.rainfall is not None else wx.get("rainfall")
        if None in (temp, hum, rain):
            print("  !! No prediction: weather missing. Give --lat/--lon (and internet), "
                  "or --rainfall if only rainfall is missing. No values are made up.")
            return
        features = {"N": npk["N"], "P": npk["P"], "K": npk["K"], "pH": self.args.ph,
                    "Temperature": temp, "Humidity": hum, "Rainfall": rain}
        result = self.model.predict_one(features)
        others = ", ".join(f"{t['crop']} {t['probability']:.0%}" for t in result["top3"][1:])
        print("\n  ================= CROP RECOMMENDATION =================")
        print(f"  Recommended crop : {result['crop'].upper()}   (confidence {result['confidence']:.0%})")
        print(f"  Next best        : {others}")
        print(f"  Inputs           : N {npk['N']:g}, P {npk['P']:g}, K {npk['K']:g}, pH {self.args.ph}, "
              f"temp {temp} °C, humidity {hum} %, rainfall {rain} mm")
        if result["confidence"] < 0.5:
            print("  Note             : low confidence, treat as a software test")
        print("  =======================================================\n")
        new = not LOG_FILE.exists()
        with LOG_FILE.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "area", "nitrogen", "phosphorus", "potassium", "soil_ph", "temperature_c",
                            "humidity_pct", "rainfall_mm", "rainfall_source", "recommended_crop", "confidence"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), area or "", npk["N"], npk["P"], npk["K"],
                        self.args.ph, temp, hum, rain, "manual (--rainfall)" if self.args.rainfall is not None
                        else f"weather API last {self.args.rain_days} days", result["crop"], round(result["confidence"], 4)])


def find_port() -> str | None:
    from serial.tools import list_ports
    ports = list_ports.comports()
    for p in ports:
        if p.vid in KNOWN_VIDS:
            return p.device
    for p in ports:
        text = f"{p.device} {p.description} {p.manufacturer}".lower()
        if "bluetooth" not in text and any(h in text for h in NAME_HINTS):
            return p.device
    return None


def run_serial(live: Live, port: str, baud: int) -> None:
    import serial
    while True:
        target = find_port() if port == "auto" else port
        if not target:
            print("  [arduino] not found. Plug in the USB cable... (retrying every 2 s)")
            time.sleep(2)
            continue
        try:
            with serial.Serial(target, baud, timeout=1) as ser:
                print(f"  [arduino] connected on {target} @ {baud} baud. Waiting for readings...")
                while True:
                    raw = ser.readline()
                    if raw:
                        live.line(raw.decode("utf-8", errors="replace"))
        except (serial.SerialException, OSError) as exc:
            print(f"  [arduino] disconnected / port error: {exc}. Reconnecting in 2 s")
            time.sleep(2)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=os.environ.get("VRPS_SERIAL_PORT", "auto"), help="serial port, or auto (default)")
    ap.add_argument("--baud", type=int, default=int(os.environ.get("VRPS_SERIAL_BAUD", "9600")))
    ap.add_argument("--lat", type=float, default=number(os.environ.get("VRPS_LAT")), help="farm latitude")
    ap.add_argument("--lon", type=float, default=number(os.environ.get("VRPS_LON")), help="farm longitude")
    ap.add_argument("--ph", type=float, default=6.5, help="soil pH (default 6.5)")
    ap.add_argument("--rainfall", type=float, help="use this rainfall (mm) instead of the weather API")
    ap.add_argument("--rain-days", type=int, default=30, help="days of past rain to add up (default 30)")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--simulate", type=Path, help="replay a saved NPK log instead of the Arduino (testing)")
    ap.add_argument("--speed", type=float, default=0.05, help="seconds between simulated lines")
    args = ap.parse_args()

    if args.list:
        from serial.tools import list_ports
        for p in list_ports.comports():
            print(f"{p.device}\t{p.description}")
        print("auto-detect picks:", find_port())
        return
    if args.lat is None and SAVED_LOCATION.exists():  # reuse the location set on the dashboard
        saved = json.loads(SAVED_LOCATION.read_text())
        args.lat, args.lon = saved["lat"], saved["lon"]
        print(f"  [weather] using the dashboard's saved location {args.lat}, {args.lon}")
    if args.lat is None or args.lon is None:
        print("  [weather] no location given (--lat/--lon): predictions need weather, so they will be skipped")

    live = Live(args)
    print(f"  Crop recommendation live. pH = {args.ph}. Log: {LOG_FILE}\n  Ctrl+C to stop.\n")
    try:
        if args.simulate:
            print("  *** SIMULATION: replaying a file, not a real Arduino ***")
            for text in args.simulate.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                live.line(text)
                time.sleep(args.speed)
        else:
            run_serial(live, args.port, args.baud)
    except KeyboardInterrupt:
        print("\n  stopped")


if __name__ == "__main__":
    main()
