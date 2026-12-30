"""Module 3 on real places: the model must name a millet that is really grown there.

The 100 places in data/reference/real_test_places.csv and their districts are never trained on.

Run from the pilot folder:
    python -m pytest tests/test_real_places.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
M3 = PILOT / "module_03_crop_recommendation"

from module_03_crop_recommendation.src.infer import CropRecommendationModel  # noqa: E402
from module_03_crop_recommendation.src.train import FEATURES, PUBLISHED_RANGES  # noqa: E402

SENSOR = {"N": 170.0, "P": 2.4, "K": 142.0}  # median Soil Health Card reading of Ahmedpur, Latur, in mg/kg


@pytest.fixture(scope="module")
def model():
    return CropRecommendationModel()


@pytest.fixture(scope="module")
def places():
    return pd.read_csv(M3 / "data/reference/real_test_places.csv")


def _answers(model, rows, **change):
    return [model.predict_one({**{f: r[f] for f in FEATURES}, **change}) for r in rows.to_dict("records")]


def test_test_places_and_their_districts_are_not_trained_on(places):
    train = pd.read_csv(M3 / "data/processed/real_places_v1.csv")
    assert set(train["source"]) == {"gbif", "government"}  # recorded places only, nothing generated
    assert not set(train["district_id"]) & (set(places["district_id"]) - {-1})
    assert not set(train["record"].astype(str)) & set(places["record"].astype(str))


def test_test_places_do_not_share_their_weather_with_training_rows(places):
    """A district's weather is the mean of its weather cells, so a district next to a test place can hold the same cell."""
    train = pd.read_csv(M3 / "data/processed/real_places_v1.csv")
    weather, digits = ["Temperature", "Humidity", "Rainfall"], [0.0501, 0.0501, 0.501]  # precision of the test file
    rows = train[weather].to_numpy(float)
    same = [i for i, r in enumerate(places[weather].to_numpy(float)) if (np.abs(rows - r) <= digits).all(axis=1).any()]
    assert not same, places.loc[same, ["district", "recorded_crop"]].to_dict("records")


def test_answer_is_grown_in_the_district(model, places):
    out = _answers(model, places)
    right = sum(o["crop"] in g.split(";") for o, g in zip(out, places["grown_here"]))
    assert right >= 80, f"{right}/100"  # v2.2: 58


def test_recorded_millet_is_in_the_top_3(model, places):
    out = _answers(model, places)
    right = sum(c in [t["crop"] for t in o["top3"]] for o, c in zip(out, places["recorded_crop"]))
    assert right >= 55, f"{right}/100"  # v2.2: 48


@pytest.mark.parametrize("unit", ["mg/kg", "kg/ha"])
def test_soil_readings_do_not_choose_the_millet(model, places, unit):
    """N, P, K in the training data are fertilizer doses. v2.2 answered pearl millet for 98 of 100 places on sensor values."""
    with_soil = _answers(model, places, **SENSOR, npk_unit=unit)
    without = _answers(model, places, N=None, P=None, K=None)
    assert [o["crop"] for o in with_soil] == [o["crop"] for o in without]
    assert not with_soil[0]["npk_used"]


def test_sensor_values_sent_without_a_unit_are_also_ignored(model, places):
    out = _answers(model, places, **SENSOR)
    share = pd.Series([o["crop"] for o in out]).value_counts(normalize=True)
    assert share.max() < 0.7, share.to_dict()
    assert not any(o["npk_used"] for o in out)


def test_dose_is_used_when_it_is_a_dose(model):
    base = {"pH": 6.5, "Temperature": 26, "Humidity": 70, "Rainfall": 750}
    small = model.predict_one({**base, "N": 25, "P": 15, "K": 12})
    large = model.predict_one({**base, "N": 60, "P": 35, "K": 30})
    assert small["npk_used"] and large["npk_used"]
    assert large["probabilities"]["finger_millet"] > small["probabilities"]["finger_millet"]


def test_unknown_unit_is_rejected(model, places):
    with pytest.raises(ValueError):
        _answers(model, places.head(1), npk_unit="ppm?")


@pytest.mark.parametrize("crop", sorted(PUBLISHED_RANGES))
def test_typical_published_values_give_that_millet(model, crop):
    out = model.predict_one({f: float(np.mean(v)) for f, v in PUBLISHED_RANGES[crop].items()})
    assert out["crop"] == crop, out["top3"]


def test_published_cases(model):
    """Values taken from published guidance: the answer must be a millet whose published range they fit."""
    cases = pd.read_csv(M3 / "data/google_test_cases.csv")
    out = _answers(model, cases)
    fits = sum(o["crop"] in str(ok).split(";") for o, ok in zip(out, cases["crops_in_published_range"]))
    exact = sum(o["crop"] == c for o, c in zip(out, cases["google_crop"]))
    assert fits >= 32, f"{fits}/34"  # v2.2: 25
    assert exact >= 23, f"{exact}/34"  # v2.2: 21; half of the cases fit more than one millet


def test_values_inside_one_published_range_only(model):
    """Every value fits finger millet and no other millet: the answer must be finger millet."""
    out = model.predict_one({"N": 58, "P": 45, "K": 45, "pH": 7.2, "Temperature": 29.5, "Humidity": 61, "Rainfall": 520})
    assert out["crop"] == "finger_millet", out["top3"]
