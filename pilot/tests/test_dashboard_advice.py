"""Dashboard API: the dose follows the soil test, bad input gets a clear answer, models are loaded once.

Run from the pilot folder:
    python -m pytest tests/test_dashboard_advice.py -v
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT / "dashboard"))
os.environ.setdefault("VRPS_SERIAL_AUTO", "0")  # do not look for an Arduino during tests

import app  # noqa: E402
import context  # noqa: E402

CROP, FERT = "module_03_crop_recommendation", "module_04_fertilizer_recommendation"
client = TestClient(app.app)
FIELD = {"N": 40, "P": 20, "K": 20, "pH": 7.5, "Temperature": 31.0, "Humidity": 50.0, "Rainfall": 400.0}
CARD = {"Temperature": 28, "Humidity": 60, "Moisture": 40, "Nitrogen": 300, "Potassium": 60, "Phosphorous": 5,
        "Soil Type": "Red", "Crop Type": "Pearl Millet", "npk_unit": "kg/ha"}


def infer(module, features):
    return client.post(f"/api/infer/{module}", json={"features": features})


def test_dose_uses_the_levels_of_the_soil_test():
    levels = infer(FERT, CARD).json()["result"]["soil_levels"]
    ask = {"fertilizer": "DAP", "crop": "Pearl Millet", "area": 1}
    usual, own = (client.post("/api/fertilizer/dose", json={**ask, **extra}).json()["dose"] for extra in ({}, {"soil_levels": levels}))
    assert levels["P"] == "Low" and own["total_kg"] > usual["total_kg"]
    assert own["need_kg_per_ha"]["K2O"] == 20 and {t["fertilizer"] for t in own["top_ups"]} == {"Urea", "MOP"}


def test_unreadable_soil_levels_get_a_400():
    r = client.post("/api/fertilizer/dose", json={"fertilizer": "DAP", "crop": "Pearl Millet", "area": 1, "soil_levels": {"N": "?"}})
    assert r.status_code == 400


@pytest.mark.parametrize("module, features", [(CROP, {**FIELD, "Humidity": 150}), (CROP, {**FIELD, "pH": "NaN"}),
                                              (FERT, {**CARD, "Nitrogen": 99999}), (FERT, {**CARD, "Crop Type": "Wheat"})])
def test_impossible_input_gets_a_400(module, features):
    assert infer(module, features).status_code == 400


def test_crop_name_of_module_3_goes_straight_into_module_4():
    crop = infer(CROP, FIELD).json()["result"]["crop"]
    assert infer(FERT, {**CARD, "Crop Type": crop}).status_code == 200


def test_model_is_loaded_once():
    Model = app._import_infer(FERT).FertilizerModel
    assert app._model(FERT, Model) is app._model(FERT, Model)


def test_a_retrained_model_is_picked_up(tmp_path, monkeypatch):
    Model = app._import_infer(FERT).FertilizerModel
    shutil.copytree(app.MODULE_DIRS[FERT] / "artifacts", tmp_path / "artifacts")
    monkeypatch.setitem(app.MODULE_DIRS, FERT, tmp_path)
    first = app._model(FERT, Model)
    later = (tmp_path / "artifacts/model.onnx").stat().st_mtime + 5
    os.utime(tmp_path / "artifacts/model.onnx", (later, later))
    assert app._model(FERT, Model) is not first


def test_sandy_soil_suits_pearl_millet():
    """ICAR p.25-26: the crop prefers light-textured soil; zone A1, its driest area, has sandy soils."""
    out = context.context_check({"soil_type": "sandy"}, {"pearl_millet": 0.9, "finger_millet": 0.1}, model_pick="pearl_millet")
    assert out["millets"]["pearl_millet"]["soil"] == "suitable"
