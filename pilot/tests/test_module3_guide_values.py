"""Module 3: the answer shown is the top 2 millets, or, for looked-up values (Google, a guide book),
every millet whose published range fits them.

Run from the pilot folder:
    python -m pytest tests/test_module3_guide_values.py -v
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
sys.path.insert(0, str(PILOT / "dashboard"))
os.environ.setdefault("VRPS_SERIAL_AUTO", "0")  # do not look for an Arduino during tests

import app  # noqa: E402
import verify  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from module_03_crop_recommendation.src.infer import CropRecommendationModel  # noqa: E402

M3 = PILOT / "module_03_crop_recommendation"
CROP = "module_03_crop_recommendation"
INPUTS = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
ONE_FIT = {"N": 60, "P": 30, "K": 30, "pH": 7.0, "Temperature": 30.0, "Humidity": 50, "Rainfall": 600}     # pearl only
MANY_FIT = {"N": 40, "P": 20, "K": 20, "pH": 5.5, "Temperature": 27.0, "Humidity": 70, "Rainfall": 700}    # finger, little, barnyard
NO_FIT = {"N": 60, "P": 30, "K": 30, "pH": 7.0, "Temperature": 30.0, "Humidity": 75, "Rainfall": 1500}
CASES = pd.read_csv(M3 / "data/google_test_cases.csv")
client = TestClient(app.app)


@pytest.fixture(scope="module")
def model():
    return CropRecommendationModel()


def guide(model, values, **more):
    return model.predict_one({**values, "value_source": "guide", **more})


def names(out):
    return [r["crop"] for r in out["recommended"]]


# ---------------------------------------------------------------- top 2
def test_field_values_show_the_two_likeliest(model):
    out = model.predict_one(ONE_FIT)
    assert names(out) == list(out["probabilities"])[:2] and names(out)[0] == out["crop"]
    assert out["value_source"] == "field" and out["fits_published_range"] == [] and len(out["top3"]) == 3


def test_field_answer_is_the_same_as_when_the_source_is_not_given(model):
    for values in (ONE_FIT, MANY_FIT, NO_FIT):
        assert model.predict_one(values) == model.predict_one({**values, "value_source": "field"})


# ---------------------------------------------------------------- looked-up values
def test_every_case_gives_exactly_the_millets_that_fit(model):
    """The 34 published cases list which millets fit. The looked-up millet is always in that list, also when its
    values lie outside the ranges stored here (guides differ), so it is added before comparing."""
    for case in CASES.to_dict("records"):
        out = guide(model, {f: case[f] for f in INPUTS})
        fits = out["fits_published_range"]
        assert {*fits, case["google_crop"]} == set(case["crops_in_published_range"].split(";")), case["case"]
        assert names(out) == fits or (not fits and len(names(out)) == 2)


def test_the_looked_up_millet_is_rarely_hidden(model):
    """29 of 34 among the cards; 4 more miss by one input and are named as close. Case 28 misses by two."""
    shown, hidden = 0, []
    for case in CASES.to_dict("records"):
        out = guide(model, {f: case[f] for f in INPUTS})
        shown += case["google_crop"] in names(out)
        if case["google_crop"] not in names(out) + [r["crop"] for r in out["near_range"]]:
            hidden.append(case["case"])
    assert shown == 29 and hidden == [28]


def test_near_millet_names_the_one_input_that_is_outside(model):
    out = guide(model, {"N": 20, "P": 20, "K": 10, "pH": 7.0, "Temperature": 24.5, "Humidity": 72, "Rainfall": 872})
    near = {r["crop"]: r for r in out["near_range"]}
    assert "little_millet" in near and not set(near) & set(names(out))
    assert (near["little_millet"]["input"], near["little_millet"]["low"], near["little_millet"]["high"]) == ("pH", 5.0, 6.5)
    assert model.predict_one(MANY_FIT)["near_range"] == []


def test_one_fit_gives_one_millet_and_several_fits_give_all(model):
    assert names(guide(model, ONE_FIT)) == ["pearl_millet"]
    out = guide(model, MANY_FIT)
    assert set(names(out)) == {"finger_millet", "little_millet", "barnyard_millet"}
    shares = [r["probability"] for r in out["recommended"]]
    assert shares == sorted(shares, reverse=True)
    assert out["crop"] == names(out)[0] and model.labels[out["crop_id"]] == out["crop"]
    assert out["confidence"] == shares[0]


def test_the_ends_of_every_range_still_fit(model):
    for crop, limits in model.ranges.items():
        for end in (0, 1):
            assert crop in names(guide(model, {f: limits[f][end] for f in INPUTS})), (crop, end)


def test_no_fit_says_so_and_names_what_is_outside(model):
    out = guide(model, NO_FIT)
    assert out["fits_published_range"] == [] and len(names(out)) == 2
    assert names(out) == names(model.predict_one(NO_FIT))
    assert "No millet's published range" in out["warnings"][0] and "(range " in out["warnings"][0]
    assert len(out["warnings"]) == len(out["warnings_hi"])


def test_a_soil_reading_and_a_missing_value_are_not_judged(model):
    soil = {**ONE_FIT, "N": 280, "P": 12, "K": 250}
    assert set(names(guide(model, soil, npk_unit="kg/ha"))) == {"pearl_millet", "foxtail_millet"}  # pH and weather fit both
    assert guide(model, soil)["fits_published_range"] == []  # the same numbers as a dose fit no millet
    assert "pearl_millet" in names(guide(model, {**ONE_FIT, "N": None, "P": None, "K": None}))


def test_unknown_source_and_impossible_value_are_refused(model):
    with pytest.raises(ValueError, match="value_source"):
        model.predict_one({**ONE_FIT, "value_source": "web"})
    with pytest.raises(ValueError, match="pH"):
        guide(model, {**ONE_FIT, "pH": 75})


# ---------------------------------------------------------------- dashboard
def infer(values, **more):
    r = client.post(f"/api/infer/{CROP}", json={"features": {**values, **more}})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_dashboard_passes_the_source_on():
    assert names(infer(ONE_FIT, value_source="guide")) == ["pearl_millet"]
    assert len(names(infer(ONE_FIT))) == 2
    assert client.post(f"/api/infer/{CROP}", json={"features": {**ONE_FIT, "value_source": "web"}}).status_code == 400


def test_gemini_judges_the_millets_that_are_shown():
    out = infer(MANY_FIT, value_source="guide")
    text = verify._prompt({**MANY_FIT, "value_source": "guide"}, out, verify.range_check(MANY_FIT, out["crop"]))
    shown = text.split("with probability:")[1].split("Published-range check")[0]
    assert all(c in shown for c in names(out)) and "pearl_millet" not in shown and "these 3 millets" in text
    one = infer(ONE_FIT, value_source="guide")
    assert "shown this millet" in verify._prompt(ONE_FIT, one, verify.range_check(ONE_FIT, one["crop"]))


def test_field_context_picks_only_a_millet_that_is_shown():
    """Jodhpur records favour pearl millet, which does not fit these looked-up values."""
    out = infer(MANY_FIT, value_source="guide")
    out["probabilities"] = {**out["probabilities"], "pearl_millet": 0.5}
    body = {"features": MANY_FIT, "result": out, "context": {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif"}}
    pick = client.post(f"/api/verify/{CROP}", json=body).json()["context_check"]["pick"]
    assert pick["crop"] in names(out)
