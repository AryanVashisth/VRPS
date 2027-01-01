"""Module 1: N, P, K unit conversion (sensor mg/kg -> model kg/ha) and training data checks."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))

from module_01_soil_fertility.src.infer import SoilFertilityModel  # noqa: E402

CARD = {"N": 291.2, "P": 22.4, "K": 336.0, "ph": 7.0}    # kg/ha
SENSOR = {"N": 130.0, "P": 10.0, "K": 150.0, "ph": 7.0}  # the same soil in mg/kg


@pytest.fixture(scope="module")
def model():
    return SoilFertilityModel()


@pytest.fixture(scope="module")
def data():
    return pd.read_csv(PILOT / "module_01_soil_fertility/data/processed/soil_fertility_india_v1.csv")


def test_sensor_and_card_values_of_same_soil_agree(model):
    a = model.predict_one({**SENSOR, "npk_unit": "mg/kg"})
    b = model.predict_one({**CARD, "npk_unit": "kg/ha"})
    assert a["probabilities"] == pytest.approx(b["probabilities"], abs=1e-6)
    assert a["npk_kg_ha"] == pytest.approx({k: CARD[k] for k in "NPK"})
    assert a["npk_unit"] == "mg/kg"


def test_ph_is_not_converted(model):
    x = model._vector({**SENSOR, "npk_unit": "mg/kg"})
    assert x[0, 3] == pytest.approx(7.0)


def test_kg_ha_is_the_default_and_is_not_converted(model):
    out = model.predict_one(CARD)
    assert out["npk_unit"] == "kg/ha"
    assert out["npk_kg_ha"] == pytest.approx({k: CARD[k] for k in "NPK"})


def test_missing_value_still_goes_to_the_imputer(model):
    out = model.predict_one({**SENSOR, "N": None, "npk_unit": "mg/kg"})
    assert out["npk_kg_ha"]["N"] is None
    assert out["fertility"] in model.labels.values()


@pytest.mark.parametrize("bad", [
    {"npk_unit": "ppm?"}, {"N": -1}, {"N": 0, "P": 0, "K": 0},
])
def test_bad_input_is_rejected(model, bad):
    with pytest.raises(ValueError):
        model.predict_one({**SENSOR, "npk_unit": "mg/kg", **bad})


def test_training_data_has_one_scale_and_no_zero_nitrogen(data):
    assert (data[["N", "P", "K"]] > 0).all().all()  # 0 in the source means "not measured"
    assert not data["source"].str.contains("crop_recommendation").any()  # different, undocumented scale
    assert data["P"].max() <= 200


def test_dashboard_api_converts():
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(PILOT / "dashboard"))
    import app

    client = TestClient(app.app)  # no "with": startup would open the serial port
    url = "/api/infer/module_01_soil_fertility"
    a = client.post(url, json={"features": {**SENSOR, "npk_unit": "mg/kg"}}).json()["result"]
    b = client.post(url, json={"features": {**CARD, "npk_unit": "kg/ha"}}).json()["result"]
    assert a["probabilities"] == pytest.approx(b["probabilities"], abs=1e-6)
    assert client.get("/api/live/config").json()["npk_unit"] == "mg/kg"


def test_nutrient_levels_follow_the_card(model):
    out = model.predict_one({"N": 191, "P": 12.1, "K": 465, "ph": 8.0})
    assert out["nutrients"] == {"N": "Low", "P": "Medium", "K": "High", "ph": "Alkaline"}
    # the same soil from the sensor is judged after conversion: 130 mg/kg = 291 kg/ha
    assert model.predict_one({**SENSOR, "npk_unit": "mg/kg"})["nutrients"]["N"] == "Medium"
    assert model.predict_one({**CARD, "N": None})["nutrients"]["N"] is None


def test_nutrient_levels_match_statuses_printed_on_the_cards():
    from module_01_soil_fertility.src.infer import level
    from module_01_soil_fertility.src.parse_shc import split_val_status

    raw = pd.read_csv(PILOT / "module_01_soil_fertility/data/raw/india_shc_ahmedpur_maharashtra.csv", header=None)
    names = {"L": "Low", "M": "Medium", "H": "High"}
    for feat, col in {"N": 7, "P": 8, "K": 9}.items():
        cells = [split_val_status(c) for c in raw.iloc[4:, col]]
        cells = [(v, s) for v, s in cells if s in names and v > 0]
        assert len(cells) > 2000
        assert all(level(feat, v) == names[s] for v, s in cells), feat
