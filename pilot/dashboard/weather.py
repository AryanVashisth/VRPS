"""Weather for the farm location from Open-Meteo (free, no API key needed).

Gives:
  temperature_c   current AIR temperature at 2 m (not soil temperature)
  humidity_pct    current RELATIVE AIR humidity at 2 m (not soil moisture)
  rainfall_mm     total rainfall over the last N days (default 30)

Location comes from environment variables VRPS_LAT and VRPS_LON, or from the
dashboard form (saved in data/weather_location.json). If no location is set or
the API fails and nothing valid is cached, values are None. Nothing is made up.
"""
from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("vrps.weather")

API_URL = os.environ.get("VRPS_WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
REFRESH_SECONDS = float(os.environ.get("VRPS_WEATHER_REFRESH_MIN", "15")) * 60
RETRY_SECONDS = 60          # after a failure, wait this long before trying again
MAX_AGE_SECONDS = 6 * 3600  # cached values older than this are not used
RAIN_DAYS = int(os.environ.get("VRPS_RAINFALL_DAYS", "30"))
LOCATION_FILE = Path(__file__).resolve().parent / "data" / "weather_location.json"


def _ssl_context() -> ssl.SSLContext:
    # python.org builds on macOS often lack system certificates; certifi fixes that
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10, context=_ssl_context()) as resp:
        return json.loads(resp.read())


class Weather:
    def __init__(self, fetch=_fetch_json, location_file: Path = LOCATION_FILE) -> None:
        self.fetch = fetch
        self.location_file = location_file
        self.lock = threading.Lock()
        self.data: dict | None = None      # last good reading
        self.fetched_at = 0.0              # time of last good reading
        self.last_try = 0.0
        self.error: str | None = None
        self.location = self._load_location()

    # ---- location -------------------------------------------------------
    def _load_location(self) -> dict | None:
        lat, lon = os.environ.get("VRPS_LAT"), os.environ.get("VRPS_LON")
        if lat and lon:
            return {"lat": float(lat), "lon": float(lon), "name": os.environ.get("VRPS_LOCATION_NAME", ""), "from": "environment"}
        if self.location_file.exists():
            try:
                saved = json.loads(self.location_file.read_text())
                return {"lat": float(saved["lat"]), "lon": float(saved["lon"]), "name": saved.get("name", ""), "from": "dashboard"}
            except (ValueError, KeyError, TypeError):
                log.warning("weather_location.json is unreadable; ignoring it")
        return None

    def set_location(self, lat: float, lon: float, name: str = "") -> None:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("latitude must be -90..90 and longitude -180..180")
        with self.lock:
            self.location = {"lat": lat, "lon": lon, "name": name, "from": "dashboard"}
            self.location_file.parent.mkdir(parents=True, exist_ok=True)
            self.location_file.write_text(json.dumps({"lat": lat, "lon": lon, "name": name}))
            self.data, self.fetched_at, self.last_try, self.error = None, 0.0, 0.0, None

    # ---- fetching -------------------------------------------------------
    def refresh(self, force: bool = False) -> None:
        """Fetch new weather if the cache is old. Keeps the old values on failure."""
        with self.lock:
            now = time.time()
            if self.location is None:
                self.error = "No location set (VRPS_LAT / VRPS_LON or the dashboard form)"
                return
            if not force:
                if self.data and now - self.fetched_at < REFRESH_SECONDS:
                    return
                if now - self.last_try < RETRY_SECONDS:
                    return
            self.last_try = now
            query = urllib.parse.urlencode({
                "latitude": self.location["lat"], "longitude": self.location["lon"],
                "current": "temperature_2m,relative_humidity_2m",
                "daily": "precipitation_sum", "past_days": RAIN_DAYS, "forecast_days": 1,
                "timezone": "auto",
            })
            try:
                raw = self.fetch(f"{API_URL}?{query}")
                cur = raw["current"]
                temp, hum = cur.get("temperature_2m"), cur.get("relative_humidity_2m")
                if temp is None or hum is None:
                    raise ValueError("API reply has no temperature or humidity")
                past = (raw.get("daily", {}).get("precipitation_sum") or [])[:RAIN_DAYS]
                # rainfall only if every past day has a value; a gap would understate it
                rain = round(sum(past), 1) if len(past) == RAIN_DAYS and all(v is not None for v in past) else None
                self.data = {
                    "temperature_c": float(temp), "humidity_pct": float(hum), "rainfall_mm": rain,
                    "observed_at": cur.get("time"),
                }
                self.fetched_at = now
                self.error = None
                log.info("weather updated: %s", self.data)
            except Exception as exc:  # noqa: BLE001  (network, JSON, missing keys)
                self.error = f"Weather API error: {exc}"
                log.warning(self.error)

    def current(self) -> dict:
        """Latest usable weather. Values are None when unavailable."""
        self.refresh()
        with self.lock:
            fresh = self.data is not None and time.time() - self.fetched_at < MAX_AGE_SECONDS
            d = self.data if fresh else {}
            return {
                "temperature_c": d.get("temperature_c"),
                "humidity_pct": d.get("humidity_pct"),
                "rainfall_mm": d.get("rainfall_mm"),
                "rainfall_note": f"total of the last {RAIN_DAYS} days",
                "observed_at": d.get("observed_at"),
                "last_success_utc": datetime.fromtimestamp(self.fetched_at, timezone.utc).isoformat(timespec="seconds") if self.fetched_at else None,
                "error": self.error,
                "location": self.location,
                "available": bool(fresh),
            }
