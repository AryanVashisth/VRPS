"""Module 4 on real inputs: soil readings, the public fertilizer table, and needs larger than the training data.

Expected product = the one whose N-P2O5-K2O grade is closest in proportion to the crop's need. That rule is
worked out here, without the model; it explains every label in the training file.

Run from the pilot folder:
    python -m pytest tests/test_module4_real_inputs.py -v
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
M4 = PILOT / "module_04_fertilizer_recommendation"

from module_01_soil_fertility.src.infer import LEVEL_LIMITS  # noqa: E402
from module_04_fertilizer_recommendation.src.infer import FertilizerModel  # noqa: E402

TABLE = json.loads((M4 / "artifacts/dose_table.json").read_text(encoding="utf-8"))
GRADES = {name: (f["N"], f["P2O5"], f["K2O"]) for name, f in TABLE["fertilizers"].items()}
OTHER = {"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Black"}  # not used by the model


@pytest.fixture(scope="module")
def model():
    return FertilizerModel()


def ask(model, n, p, k, crop="Pearl Millet", unit=None):
    row = {**OTHER, "Crop Type": crop, "Nitrogen": n, "Phosphorous": p, "Potassium": k}
    return model.predict_one({**row, "npk_unit": unit} if unit else row)


def closest(need):
    """Products whose grade has the most similar N:P2O5:K2O proportion (20-20 and 28-28 are the same proportion)."""
    need = np.asarray(need, float)
    match = {g: need @ np.array(v) / np.linalg.norm(v) for g, v in GRADES.items()}
    return {g for g, m in match.items() if m >= max(match.values()) - 1e-9}


def expected_need(n, p, k, crop):
    """ICAR: +25% of the crop's dose when the soil is low in a nutrient, -25% when high. Half of N goes in at sowing."""
    factor = lambda v, limits: 1.25 if v < limits[0] else (1.0 if v < limits[1] else 0.75)  # noqa: E731
    dose = TABLE["crop_need_kg_per_ha"][crop]
    # Crops with no potash in the usual dose get a fixed amount where the soil is low in it (figures from ICAR's manual)
    potash = {"Pearl Millet": 20, "Foxtail Millet": 30, "Little Millet": 20, "Proso Millet": 10, "Barnyard Millet": 20}
    k2o = dose["K2O"] * factor(k, LEVEL_LIMITS["K"]) or (potash[crop] if k < LEVEL_LIMITS["K"][0] else 0)
    return dose["N"] * factor(n, LEVEL_LIMITS["N"]) / 2, dose["P2O5"] * factor(p, LEVEL_LIMITS["P"]), k2o


def test_rule_explains_the_training_labels():
    d = pd.read_csv(M4 / "data/raw/millet_fertilizer_dataset_clean.csv")
    d = d.drop_duplicates(["Nitrogen", "Phosphorous", "Potassium"])
    assert all(r[3] in closest(r[:3]) for r in d[["Nitrogen", "Phosphorous", "Potassium", "Fertilizer Name"]].to_numpy())


@pytest.mark.parametrize("need", [(12, 36, 0), (12, 12, 12), (6, 18, 18), (8, 28, 9), (30, 0, 0), (24, 24, 0)])
def test_same_proportion_same_product_at_any_size(model, need):
    for size in (0.5, 1, 2):
        out = ask(model, *(size * v for v in need))
        assert out["fertilizer"] in closest(need), (size, need, out["fertilizer"])


def test_public_table_that_is_never_trained_on(model):
    d = pd.read_csv(M4 / "data/raw/fertilizer_prediction.csv").drop_duplicates()
    d.columns = [c.strip() for c in d.columns]
    d["Fertilizer Name"] = d["Fertilizer Name"].replace({"10/26/2026": "10-26-26"})  # Excel turned the grade into a date
    right = sum(ask(model, r["Nitrogen"], r["Phosphorous"], r["Potassium"])["fertilizer"] == r["Fertilizer Name"]
                for r in d.to_dict("records"))
    assert right >= 97, f"{right}/{len(d)}"  # v2.0: 96


def test_soil_card_reading_becomes_the_crop_need(model):
    out = ask(model, 382, 5.3, 317, unit="kg/ha")  # median card of Ahmedpur: medium N, low P, medium K
    assert out["soil_levels"] == {"N": "Medium", "P": "Low", "K": "Medium"}
    assert out["need_kg_per_ha"] == pytest.approx({"N": 30, "P2O5": 37.5, "K2O": 0})
    assert out["fertilizer"] in {"20-20", "28-28"}


def test_sensor_and_card_values_of_the_same_soil_agree(model):
    a, b = ask(model, 382, 5.6, 317, unit="kg/ha"), ask(model, 382 / 2.24, 5.6 / 2.24, 317 / 2.24, unit="mg/kg")
    assert a["need_kg_per_ha"] == pytest.approx(b["need_kg_per_ha"])
    assert a["probabilities"] == pytest.approx(b["probabilities"], abs=1e-6)


@pytest.mark.parametrize("crop", sorted(TABLE["crop_need_kg_per_ha"]))
def test_nitrogen_rich_soil_is_not_told_to_buy_urea(model, crop):
    """v2.0 answered Urea exactly where the soil had the most nitrogen."""
    assert ask(model, 700, 5, 300, crop, "kg/ha")["fertilizer"] != "Urea"


def test_every_kind_of_soil_gets_the_closest_product(model):
    """A soil reading acts only through its low / medium / high levels, so 27 soils x 8 crops cover every reading."""
    wrong = []
    for crop in TABLE["crop_need_kg_per_ha"]:
        for n in (200, 400, 700):
            for p in (5, 15, 40):
                for k in (100, 250, 500):
                    out = ask(model, n, p, k, crop, "kg/ha")
                    if out["fertilizer"] not in closest(expected_need(n, p, k, crop)):
                        wrong.append((crop, n, p, k, out["fertilizer"]))
    assert not wrong


def test_real_soil_cards(model):
    d = pd.read_csv(PILOT / "module_01_soil_fertility/data/processed/soil_fertility_india_v1.csv")
    cards = d[d["source"] == "india_shc_ahmedpur_latur_mh"].dropna(subset=["N", "P", "K"]).sample(200, random_state=0)
    for i, r in enumerate(cards.to_dict("records")):
        crop = list(TABLE["crop_need_kg_per_ha"])[i % 8]
        out = ask(model, r["N"], r["P"], r["K"], crop, "kg/ha")
        assert out["fertilizer"] in closest(expected_need(r["N"], r["P"], r["K"], crop)), (r, crop, out["fertilizer"])


def test_need_is_still_the_default(model):
    out = ask(model, 37, 0, 0)
    assert out["fertilizer"] == "Urea" and out["npk_unit"] == "need"
    assert out["need_kg_per_ha"] == {"N": 37, "P2O5": 0, "K2O": 0} and out["soil_levels"] is None


def test_soil_values_typed_as_a_need_are_refused(model):
    with pytest.raises(ValueError, match="soil"):
        ask(model, 382, 5.3, 317)


@pytest.mark.parametrize("bad", [(-1, 5, 5, "kg/ha"), (0, 0, 0, "mg/kg"), (0, 0, 0, None), (10, 5, 5, "ppm?")])
def test_bad_input_is_refused(model, bad):
    with pytest.raises(ValueError):
        ask(model, *bad[:3], unit=bad[3])


def test_soil_limits_are_the_same_as_in_module_1():
    limits = TABLE["soil_test"]["limits_kg_per_ha"]
    assert {k: tuple(v) for k, v in limits.items()} == {k: LEVEL_LIMITS[k] for k in "NPK"}


NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("npk, unit", [((NAN, 15, 10), None), ((300, NAN, 200), "kg/ha"), ((300, 15, NAN), "mg/kg"),
                                       ((INF, 15, 200), "kg/ha"), ((99999, 15, 200), "kg/ha"), ((2300, 15, 200), "mg/kg")])
def test_unreadable_or_impossible_npk_is_refused(model, npk, unit):
    with pytest.raises(ValueError):
        ask(model, *npk, unit=unit)


@pytest.mark.parametrize("change", [{"Crop Type": "Wheat"}, {"Soil Type": "Moon dust"}, {"Temperature": -300},
                                    {"Temperature": NAN}, {"Humidity": 130}, {"Moisture": -5}, {"Temperature": "hot"}])
def test_other_fields_are_checked_too(model, change):
    row = {**OTHER, "Crop Type": "Pearl Millet", "Nitrogen": 30, "Phosphorous": 15, "Potassium": 0, **change}
    with pytest.raises(ValueError, match=next(iter(change))):
        model.predict_one(row)


def test_fields_the_model_does_not_use_may_be_empty(model):
    row = {"Temperature": None, "Humidity": None, "Moisture": None, "Soil Type": None, "Crop Type": "Pearl Millet"}
    assert model.predict_one({**row, "Nitrogen": 37, "Phosphorous": 0, "Potassium": 0})["fertilizer"] == "Urea"


def test_module_3_crop_name_is_accepted(model):
    a, b = (ask(model, 300, 8, 200, crop, "kg/ha") for crop in ("pearl_millet", "Pearl Millet"))
    assert a == b


def test_random_needs_get_the_closest_product(model):
    """Needs of any size and mix, never seen in training. Only true ties may go either way."""
    rng = np.random.default_rng(7)
    needs = rng.uniform((1, 0, 0), (150, 100, 100), (1500, 3))
    right = np.mean([ask(model, *v)["fertilizer"] in closest(v) for v in needs])
    assert right >= 0.99, right


def test_every_published_icar_dose_gets_the_closest_product(model):
    d = pd.read_csv(PILOT / "module_03_crop_recommendation/data/reference/millet_recommended_dose.csv")
    wrong = [v for v in d[["N", "P2O5", "K2O"]].to_numpy(float) if ask(model, *v)["fertilizer"] not in closest(v)]
    assert not wrong
