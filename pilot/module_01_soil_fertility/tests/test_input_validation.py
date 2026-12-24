import math

import pytest

from src.infer import SoilFertilityModel

GOOD = {"N": 90, "P": 42, "K": 43, "ph": 6.5, "ec": 0.5, "oc": 0.6,
        "S": 12, "zn": 0.6, "fe": 5.0, "cu": 0.3, "Mn": 3.0, "B": 0.5}


@pytest.fixture(scope="module")
def model():
    return SoilFertilityModel()


def test_valid_input_still_predicts(model):
    assert model.predict_one(GOOD)["fertility"] in {"Less Fertile", "Fertile", "Highly Fertile"}


@pytest.mark.parametrize("name", list(GOOD))
def test_negative_value_is_rejected(model, name):
    with pytest.raises(ValueError, match=name):
        model.predict_one({**GOOD, name: -10000})


@pytest.mark.parametrize("ph", [-1, 14.5])
def test_ph_outside_0_14_is_rejected(model, ph):
    with pytest.raises(ValueError, match="ph"):
        model.predict_one({**GOOD, "ph": ph})


@pytest.mark.parametrize("bad", [math.inf, -math.inf, "abc"])
def test_non_numbers_are_rejected(model, bad):
    with pytest.raises(ValueError, match="ec"):
        model.predict_one({**GOOD, "ec": bad})


def test_empty_optional_value_is_imputed(model):
    out = model.predict_one({**GOOD, "ec": None})
    assert "ec" in out["imputed"]


def test_value_outside_training_range_is_flagged(model):
    out = model.predict_one({**GOOD, "ec": 50})
    assert "ec" in out["outside_training_range"]
    assert "ec" not in model.predict_one(GOOD)["outside_training_range"]
