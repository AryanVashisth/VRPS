"""Home-page weather card: today's weather, a simple field alert and a 7-day forecast.

Mounted by app.py. Uses the SAME saved farm location as NPK Automation (weather.Weather),
and the same provider (Open-Meteo, no key). The place search uses Open-Meteo's geocoding API;
choosing a place saves it as the farm location for the whole dashboard.

Alerts are fixed rules on the forecast (thresholds below), written as general advice.
When the forecast cannot be fetched the card says so; no value is filled in.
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

from fastapi import APIRouter

log = logging.getLogger("vrps.weather_card")
FORECAST = os.environ.get("VRPS_WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
TTL = 30 * 60

RAIN_PROB = 60       # % chance of rain tomorrow that triggers the rain alert
RAIN_MM = 5          # or this much rain forecast for tomorrow
HEAT_C = 40          # day maximum
COLD_C = 4           # night minimum (frost risk)
WIND_KMH = 30        # maximum wind: avoid spraying

# WMO weather codes -> short text + icon
CODES = [
    ((0,), "Clear sky", "साफ आसमान", "☀️"), ((1, 2), "Partly cloudy", "आंशिक बादल", "⛅"), ((3,), "Cloudy", "बादल", "☁️"),
    ((45, 48), "Fog", "कोहरा", "🌫️"), ((51, 53, 55, 56, 57), "Drizzle", "बूंदाबांदी", "🌦️"),
    ((61, 63, 65, 66, 67, 80, 81, 82), "Rain", "बारिश", "🌧️"), ((71, 73, 75, 77, 85, 86), "Snow", "बर्फ", "🌨️"),
    ((95, 96, 99), "Thunderstorm", "आंधी-तूफान", "⛈️"),
]


def describe(code) -> dict:
    for codes, en, hi, icon in CODES:
        if code in codes:
            return {"en": en, "hi": hi, "icon": icon}
    return {"en": "—", "hi": "—", "icon": "🌡️"}


def _ssl_ctx() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _get_json(url: str, timeout: float = 12) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "VRPS-dashboard/1.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as resp:
        return json.loads(resp.read())


def alerts(daily: dict) -> list[dict]:
    """Rule-based field alerts for today and tomorrow."""
    def at(key, i):
        v = daily.get(key) or []
        return v[i] if len(v) > i else None
    out = []
    p, mm = at("precipitation_probability_max", 1), at("precipitation_sum", 1)
    if (p is not None and p >= RAIN_PROB) or (mm is not None and mm >= RAIN_MM):
        out.append({"kind": "rain",
                    "en": f"Rain expected tomorrow ({p if p is not None else '—'}% chance). Check field drainage and do not spray today.",
                    "hi": f"कल बारिश की संभावना है ({p if p is not None else '—'}%)। खेत की जल-निकासी जाँच लें और आज छिड़काव न करें।"})
    tmax = max([v for v in (at("temperature_2m_max", 0), at("temperature_2m_max", 1)) if v is not None], default=None)
    if tmax is not None and tmax >= HEAT_C:
        out.append({"kind": "heat", "en": f"Very hot ({round(tmax)}°C). Irrigate in the early morning or evening.",
                    "hi": f"बहुत गर्मी ({round(tmax)}°C)। सिंचाई सुबह जल्दी या शाम को करें।"})
    tmin = min([v for v in (at("temperature_2m_min", 0), at("temperature_2m_min", 1)) if v is not None], default=None)
    if tmin is not None and tmin <= COLD_C:
        out.append({"kind": "cold", "en": f"Cold night ({round(tmin)}°C): frost risk. A light irrigation helps protect the crop.",
                    "hi": f"ठंडी रात ({round(tmin)}°C): पाले का खतरा। हल्की सिंचाई फसल को बचाने में मदद करती है।"})
    wind = max([v for v in (at("wind_speed_10m_max", 0), at("wind_speed_10m_max", 1)) if v is not None], default=None)
    if wind is not None and wind >= WIND_KMH:
        out.append({"kind": "wind", "en": f"Strong wind (up to {round(wind)} km/h). Avoid spraying.",
                    "hi": f"तेज हवा ({round(wind)} किमी/घंटा तक)। छिड़काव न करें।"})
    return out


def build_router(weather, fetch=_get_json) -> APIRouter:
    r = APIRouter()
    cache: dict = {}
    lock = threading.Lock()

    @r.get("/api/weather/card")
    def card() -> dict:
        loc = weather.location
        if loc is None:
            return {"ok": False, "reason": "no_location"}
        key = (round(loc["lat"], 3), round(loc["lon"], 3))
        with lock:
            hit = cache.get(key)
            if hit and time.time() - hit[0] < TTL:
                return {**hit[1], "location": loc}
        q = urllib.parse.urlencode({
            "latitude": loc["lat"], "longitude": loc["lon"],
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                     "precipitation_sum,wind_speed_10m_max",
            "forecast_days": 7, "timezone": "auto",
        })
        try:
            raw = fetch(f"{FORECAST}?{q}")
            cur, daily = raw["current"], raw["daily"]
        except Exception as exc:  # noqa: BLE001
            log.warning("weather card fetch failed: %s", exc)
            return {"ok": False, "reason": "unavailable", "detail": str(exc), "location": loc}
        n = len(daily.get("time") or [])
        col = lambda k, i: (daily.get(k) or [None] * n)[i] if i < len(daily.get(k) or []) else None  # noqa: E731
        days = [{"date": daily["time"][i], "max_c": col("temperature_2m_max", i), "min_c": col("temperature_2m_min", i),
                 "rain_prob": col("precipitation_probability_max", i), "rain_mm": col("precipitation_sum", i),
                 "wind_kmh": col("wind_speed_10m_max", i), "sky": describe(col("weather_code", i))} for i in range(n)]
        out = {
            "ok": True,
            "now": {"temp_c": cur.get("temperature_2m"), "humidity_pct": cur.get("relative_humidity_2m"),
                    "wind_kmh": cur.get("wind_speed_10m"), "sky": describe(cur.get("weather_code")),
                    "rain_prob_today": days[0]["rain_prob"] if days else None, "time": cur.get("time")},
            "days": days, "alerts": alerts(daily),
            "source": {"name": "Open-Meteo", "url": "https://open-meteo.com/"},
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        with lock:
            cache[key] = (time.time(), out)
        return {**out, "location": loc}

    @r.get("/api/weather/places")
    def places(q: str) -> dict:
        q = q.strip()
        if len(q) < 2:
            return {"ok": True, "places": []}
        try:
            raw = fetch(f"{GEOCODE}?{urllib.parse.urlencode({'name': q, 'count': 8, 'language': 'en', 'format': 'json'})}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": str(exc), "places": []}
        res = raw.get("results") or []
        res.sort(key=lambda p: p.get("country_code") != "IN")          # Indian places first
        return {"ok": True, "places": [
            {"name": ", ".join(x for x in (p.get("name"), p.get("admin1"), None if p.get("country_code") == "IN" else p.get("country")) if x),
             "lat": p["latitude"], "lon": p["longitude"]} for p in res if "latitude" in p]}

    return r
