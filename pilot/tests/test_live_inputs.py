"""Dashboard: what the live sensor and weather send to the crop (Module 3) and fertilizer (Module 4) models.

Run from the pilot folder:
    python -m pytest tests/test_live_inputs.py -v
"""
from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
from pathlib import Path

import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT / "dashboard"))
os.environ.setdefault("VRPS_SERIAL_AUTO", "0")  # do not look for an Arduino during tests

import app  # noqa: E402
import live  # noqa: E402
import verify  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

CROP, FERT = "module_03_crop_recommendation", "module_04_fertilizer_recommendation"
client = TestClient(app.app)
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def nasa(t, rh, rain):
    """A NASA POWER climatology answer: one value per month for each parameter."""
    row = lambda v: dict(zip(MONTHS, v))  # noqa: E731
    return {"properties": {"parameter": {"T2M": row(t), "RH2M": row(rh), "PRECTOTCORR": row(rain)}}}


NOW = {"current": {"temperature_2m": 9.0, "relative_humidity_2m": 88, "time": "2026-12-29T02:00"},
       "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%"}, "timezone": "Asia/Kolkata",
       "daily": {"time": ["2026-11-29"] * 31, "precipitation_sum": [0.0] * 31}}
SEASON = nasa([10] * 5 + [34, 31, 30, 29] + [12] * 3, [90] * 5 + [50, 70, 74, 68] + [90] * 3, [0] * 5 + [2, 7, 8, 4] + [0] * 3)


@pytest.fixture
def web(monkeypatch):
    """Answer Open-Meteo and NASA POWER from memory; a missing answer is a network failure."""
    answers = {"open-meteo": NOW, "nasa": SEASON}

    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        for name, body in answers.items():
            if name in url and body is not None:
                return io.BytesIO(json.dumps(body).encode())
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(live.urllib.request, "urlopen", urlopen)
    live._weather_cache.clear()
    live._season_cache.clear()
    return answers


def test_season_weather_is_the_june_to_september_normal(web):
    s = live.fetch_season(26.9, 75.8)
    assert s["values"]["Temperature"] == pytest.approx((34 * 30 + 31 * 31 + 30 * 31 + 29 * 30) / 122, abs=0.06)
    assert s["values"]["Humidity"] == pytest.approx((50 * 30 + 70 * 31 + 74 * 31 + 68 * 30) / 122, abs=0.06)
    assert s["values"]["Rainfall"] == pytest.approx(2 * 30 + 7 * 31 + 8 * 31 + 4 * 30, abs=0.6)


def test_weather_answer_carries_now_and_season(web):
    w = live.fetch_weather(26.9, 75.8, force=True)
    assert w["values"]["Temperature"] == 9.0  # a winter night: right for "now", wrong for choosing a millet
    assert w["season"]["values"]["Temperature"] > 29


def test_current_weather_still_works_when_the_season_source_is_down(web):
    web["nasa"] = None
    w = live.fetch_weather(26.9, 75.8, force=True)
    assert w["values"]["Temperature"] == 9.0 and w["season"] is None


def test_live_values_per_module():
    cfg = client.get("/api/live/config").json()
    assert cfg["season_modules"] == [CROP]
    assert not {"N", "P", "K"} & set(cfg["field_map"][CROP])  # soil N, P, K are not the fertilizer dose it learned
    assert {"N", "P", "K"} <= set(cfg["field_map"][FERT])


def infer(module, **features):
    r = client.post(f"/api/infer/{module}", json={"features": features})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_crop_sample_is_a_dry_place_for_pearl_millet():
    out = infer(CROP, **app._sample_for(CROP, {"x": 1}))
    assert out["crop"] == "pearl_millet" and out["npk_used"]


def test_sensor_reading_through_the_api_is_read_as_soil():
    sample = {**app._sample_for(FERT, {"x": 1}), "Nitrogen": 312, "Phosphorous": 2.4, "Potassium": 140, "npk_unit": "mg/kg"}
    out = infer(FERT, **sample)
    assert out["soil_levels"] == {"N": "High", "P": "Low", "K": "Medium"}
    assert out["fertilizer"] != "Urea"


def test_soil_values_without_a_unit_get_a_clear_message():
    sample = {**app._sample_for(FERT, {"x": 1}), "Nitrogen": 382, "Phosphorous": 5, "Potassium": 317}
    r = client.post(f"/api/infer/{FERT}", json={"features": sample})
    assert r.status_code == 400 and "soil test" in r.json()["detail"]


PLACE = {"N": 170, "P": 2.4, "K": 142, "pH": 7.5, "Temperature": 31, "Humidity": 50, "Rainfall": 400}


def test_range_check_does_not_judge_soil_readings_as_a_dose():
    soil = verify.range_check({**PLACE, "npk_unit": "mg/kg"}, "pearl_millet")
    assert soil["inside"] and soil["outside"] == []
    dose = verify.range_check(PLACE, "pearl_millet")
    assert {o["feature"] for o in dose["outside"]} == {"N", "P", "K"}
    assert {o["unit"] for o in dose["outside"]} == {"kg/ha"}


def test_second_opinion_prompt_says_what_npk_is():
    result = {"crop": "pearl_millet", "probabilities": {"pearl_millet": 1.0}}
    soil = {**PLACE, "npk_unit": "mg/kg"}
    text = verify._prompt(soil, result, verify.range_check(soil, "pearl_millet"))
    assert "- N: 170" not in text and "mg/kg" not in text
    text = verify._prompt(PLACE, result, verify.range_check(PLACE, "pearl_millet"))
    assert "- N: 170 kg/ha" in text and "fertilizer dose" in text
