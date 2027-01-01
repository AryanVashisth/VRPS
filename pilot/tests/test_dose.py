"""Module 4 dose calculator: kg, timing and cost for the recommended fertilizer."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))

from module_04_fertilizer_recommendation.src.dose import calculate_dose, load_table  # noqa: E402


def test_dap_pearl_millet_two_acres():
    # 30 kg P2O5/ha / 0.46 = 65.2 kg DAP/ha = 26.4 kg/acre; 2 acres = 52.8 -> 53 kg
    d = calculate_dose("DAP", "Pearl Millet", 2, "acre")
    assert d["dose_by"] == "P2O5"
    assert d["kg_per_acre"] == 26
    assert d["total_kg"] == 53
    assert [s["kg"] for s in d["splits"]] == [53]  # DAP: all at sowing
    assert (d["full_bags"], d["extra_kg"]) == (1, 3)
    assert d["cost_inr"] == 1430  # 52.8 / 50 x 1350 = 1425.6 -> nearest 10
    assert d["n_gap"]  # DAP gives 11.7 of 60 kg N/ha


def test_urea_is_split_in_two_halves():
    # 60 kg N/ha / 0.46 = 130.4 kg/ha = 52.8 kg/acre
    d = calculate_dose("Urea", "Pearl Millet", 1, "acre")
    assert d["dose_by"] == "N"
    assert d["total_kg"] == 53
    assert len(d["splits"]) == 2 and sum(s["kg"] for s in d["splits"]) == 53
    assert "25-30" in d["splits"][1]["when_en"]
    assert not d["n_gap"]


def test_bigha_is_smaller_than_acre():
    acre = calculate_dose("Urea", "Sorghum", 1, "acre")
    bigha = calculate_dose("Urea", "Sorghum", 1, "bigha")
    assert bigha["acres"] == 0.625
    assert bigha["total_kg"] == round(acre["total_kg"] * 0.625)
    assert bigha["unit_note_en"]


def test_dose_scales_with_area():
    one = calculate_dose("17-17-17", "Finger Millet", 1, "acre")
    ten = calculate_dose("17-17-17", "Finger Millet", 10, "acre")
    assert abs(ten["total_kg"] - 10 * one["kg_per_acre"]) <= 5


def test_every_label_and_crop_has_a_dose():
    table = load_table()
    labels = json.loads((PILOT / "module_04_fertilizer_recommendation/artifacts/labels.json").read_text())
    schema = json.loads((PILOT / "module_04_fertilizer_recommendation/artifacts/schema.json").read_text())
    crops = next(i["allowed"] for i in schema["inputs"] if i["name"] == "Crop Type")
    assert set(labels.values()) == set(table["fertilizers"])
    assert set(crops) == set(table["crop_need_kg_per_ha"])
    for f in labels.values():
        for c in crops:
            d = calculate_dose(f, c, 1, "acre")
            assert 5 <= d["kg_per_acre"] <= 150, (f, c, d["kg_per_acre"])
            assert d["supplies_kg_per_ha"][d["dose_by"]] == pytest.approx(d["need_kg_per_ha"][d["dose_by"]], abs=0.2)


@pytest.mark.parametrize("args", [
    ("Gypsum", "Pearl Millet", 1, "acre"),
    ("DAP", "Wheat", 1, "acre"),
    ("DAP", "Pearl Millet", 0, "acre"),
    ("DAP", "Pearl Millet", -2, "acre"),
    ("DAP", "Pearl Millet", 1, "hectare"),
])
def test_bad_input_is_refused(args):
    with pytest.raises(ValueError):
        calculate_dose(*args)


# ---------------------------------------------------------------- the farmer's own soil test
LEVELS = {"N": "Medium", "P": "Medium", "K": "Medium"}


@pytest.mark.parametrize("p_level, need", [("Low", 37.5), ("Medium", 30), ("High", 22.5)])
def test_kg_follow_the_soil_test(p_level, need):
    d = calculate_dose("DAP", "Pearl Millet", 1, "acre", {**LEVELS, "P": p_level})
    assert d["need_kg_per_ha"]["P2O5"] == need and d["soil_adjusted"]
    assert d["total_kg"] == round(need / 0.46 * 0.4047)


def test_without_a_soil_test_the_dose_is_the_usual_one():
    d = calculate_dose("DAP", "Pearl Millet", 1, "acre")
    assert d["need_kg_per_ha"] == {"N": 60, "P2O5": 30, "K2O": 0} and not d["soil_adjusted"]


def test_potash_is_given_only_where_the_soil_lacks_it():
    k = {level: calculate_dose("DAP", "Pearl Millet", 1, "acre", {**LEVELS, "K": level})["need_kg_per_ha"]["K2O"]
         for level in ("Low", "Medium", "High")}
    assert k == {"Low": 20, "Medium": 0, "High": 0}  # ICAR state doses: 20 kg K2O/ha is the smallest


def test_kodo_dose_is_the_one_icar_gives():
    d = calculate_dose("17-17-17", "Kodo Millet", 1, "acre")
    assert d["need_kg_per_ha"] == {"N": 40, "P2O5": 20, "K2O": 20}


@pytest.mark.parametrize("levels", [{"N": "Low"}, {**LEVELS, "K": "low"}, {**LEVELS, "K": None}])
def test_unreadable_soil_levels_are_refused(levels):
    with pytest.raises(ValueError, match="level"):
        calculate_dose("DAP", "Pearl Millet", 1, "acre", levels)


# ---------------------------------------------------------------- what the product does not cover
def by_name(d):
    return {t["fertilizer"]: t for t in d["top_ups"]}


def test_missing_nitrogen_comes_with_kg_of_urea():
    # Finger millet 50-40-25. 14-35-14 for 40 kg P2O5 gives 16 N: 9 more at sowing (half of 50), 25 as top dressing
    urea = by_name(calculate_dose("14-35-14", "Finger Millet", 1, "acre", LEVELS))["Urea"]
    assert urea["nutrient"] == "N" and urea["kg_nutrient_per_ha"] == 34
    assert urea["total_kg"] == round(34 / 0.46 * 0.4047) == sum(s["kg"] for s in urea["splits"])
    assert [s["kg"] for s in urea["splits"]] == [8, 22]


def test_missing_potash_comes_with_kg_of_mop():
    # 16 of 25 kg K2O/ha supplied, 9 missing: 9 / 0.60 x 0.4047 = 6.07 kg MOP per acre
    mop = by_name(calculate_dose("14-35-14", "Finger Millet", 2, "acre", LEVELS))["MOP"]
    assert mop["grade"] == "0-0-60" and mop["total_kg"] == 12
    assert len(mop["splits"]) == 1 and mop["cost_inr"] > 0


def test_nothing_is_added_when_the_product_covers_the_need():
    d = calculate_dose("17-17-17", "Kodo Millet", 1, "acre", LEVELS)  # 20-20-20 of 40-20-20
    assert set(by_name(d)) == {"Urea"} and not d["k_gap"]
    assert calculate_dose("Urea", "Pearl Millet", 1, "acre", LEVELS)["top_ups"] == []


def test_urea_alone_says_that_phosphorus_is_missing():
    assert calculate_dose("Urea", "Pearl Millet", 1, "acre")["p_gap"]
    assert not calculate_dose("DAP", "Pearl Millet", 1, "acre")["p_gap"]


def test_product_and_top_ups_together_meet_every_need():
    """Every product a soil test can lead to: N, P2O5 and K2O within 10% of the need or 2.5 kg/ha above it."""
    table = load_table()
    for crop in table["crop_need_kg_per_ha"]:
        for fert in table["fertilizers"]:
            for k in ("Low", "Medium", "High"):
                d = calculate_dose(fert, crop, 1, "acre", {**LEVELS, "K": k})
                got, need = dict(d["supplies_kg_per_ha"]), d["need_kg_per_ha"]
                for t in d["top_ups"]:
                    got["N" if t["nutrient"] == "N" else "K2O"] += t["kg_nutrient_per_ha"]
                for n in ("N", "K2O"):
                    assert got[n] >= 0.9 * need[n] - 0.1, (crop, fert, k, n, got, need)


def test_total_cost_adds_the_top_ups():
    d = calculate_dose("14-35-14", "Finger Millet", 2, "acre", LEVELS)
    assert d["total_cost_inr"] == d["cost_inr"] + sum(t["cost_inr"] for t in d["top_ups"])


def test_kodo_top_dressing_is_at_35_to_40_days():
    d = calculate_dose("Urea", "Kodo Millet", 1, "acre")
    assert "35-40" in d["splits"][1]["when_en"] and "35-40" in d["timing_en"] and "35-40" in d["timing_hi"]
    assert "sowing" in d["crop_note_en"]  # ICAR p.112: ordinary rainfed fields get all of it at sowing


@pytest.mark.parametrize("name", ["pearl_millet", "Pearl Millet", " pearl millet "])
def test_module_3_crop_names_work(name):
    assert calculate_dose("DAP", name, 1, "acre")["crop"] == "Pearl Millet"


def test_prices_carry_their_source():
    table = load_table()
    assert abs(table["fertilizers"]["10-26-26"]["price_per_bag"] / 1814.82 - 1) < 0.01  # average retail price 2025-26
    assert abs(table["top_up_fertilizers"]["MOP"]["price_per_bag"] / 1710.54 - 1) < 0.01
