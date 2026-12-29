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
