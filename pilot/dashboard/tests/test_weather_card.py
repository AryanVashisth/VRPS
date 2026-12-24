"""Home-page weather card (weather_card.py). Open-Meteo is replaced by a fake: no internet needed.

Run from pilot/dashboard:  .venv/bin/python -m unittest tests.test_weather_card -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import weather_card  # noqa: E402

DAILY = {"time": [f"2026-12-{d}" for d in range(24, 31)], "weather_code": [0, 61, 3, 95, 3, 2, 0],
         "temperature_2m_max": [23.7, 24.8, 24.9, 21.0, 20.5, 17.2, 17.4],
         "temperature_2m_min": [9.0, 10.1, 11.0, 9.5, 8.0, 6.0, 5.5],
         "precipitation_probability_max": [10, 70, 20, 80, 10, 0, 0],
         "precipitation_sum": [0, 6.2, 0, 12.0, 0, 0, 0], "wind_speed_10m_max": [8, 12, 10, 25, 9, 7, 6]}
REPLY = {"current": {"time": "2026-12-24T18:45", "temperature_2m": 18.5, "relative_humidity_2m": 85,
                     "wind_speed_10m": 7.2, "weather_code": 0}, "daily": DAILY}


class FakeWeather:
    def __init__(self, loc):
        self.location = loc


def client(loc, fetch):
    app = FastAPI()
    app.include_router(weather_card.build_router(FakeWeather(loc), fetch=fetch))
    return TestClient(app)


class WeatherCardTests(unittest.TestCase):
    LOC = {"lat": 28.67, "lon": 77.44, "name": "Ghaziabad, Uttar Pradesh"}

    def test_card_today_week_and_rain_alert(self):
        d = client(self.LOC, lambda url, timeout=12: REPLY).get("/api/weather/card").json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["now"]["temp_c"], 18.5)
        self.assertEqual(d["now"]["rain_prob_today"], 10)
        self.assertEqual(len(d["days"]), 7)
        self.assertEqual([a["kind"] for a in d["alerts"]], ["rain"])
        self.assertEqual(d["location"]["name"], "Ghaziabad, Uttar Pradesh")

    def test_no_location(self):
        d = client(None, lambda url, timeout=12: REPLY).get("/api/weather/card").json()
        self.assertEqual(d, {"ok": False, "reason": "no_location"})

    def test_failure_shows_no_values(self):
        def boom(url, timeout=12):
            raise OSError("offline")
        d = client(self.LOC, boom).get("/api/weather/card").json()
        self.assertFalse(d["ok"])
        self.assertNotIn("now", d)

    def test_heat_cold_wind_rules(self):
        daily = {"temperature_2m_max": [41, 30], "temperature_2m_min": [3, 10],
                 "precipitation_probability_max": [0, 10], "precipitation_sum": [0, 0], "wind_speed_10m_max": [35, 5]}
        self.assertEqual([a["kind"] for a in weather_card.alerts(daily)], ["heat", "cold", "wind"])
        self.assertEqual(weather_card.alerts({}), [])

    def test_place_search_puts_india_first(self):
        geo = {"results": [{"name": "Ghāzīābād", "admin1": "Kunar", "country": "Afghanistan", "country_code": "AF", "latitude": 34.8, "longitude": 70.1},
                           {"name": "Ghaziabad", "admin1": "Uttar Pradesh", "country": "India", "country_code": "IN", "latitude": 28.66, "longitude": 77.43}]}
        d = client(self.LOC, lambda url, timeout=12: geo).get("/api/weather/places", params={"q": "Ghaziabad"}).json()
        self.assertEqual(d["places"][0]["name"], "Ghaziabad, Uttar Pradesh")


if __name__ == "__main__":
    unittest.main()
