"""Tests for the Module 3 field context check (district, season, soil type).

Run from the pilot folder:
    python -m pytest tests/test_context.py -v
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
M3 = PILOT / "module_03_crop_recommendation"
REF = M3 / "data" / "reference"
MILLETS = {"barnyard_millet", "finger_millet", "foxtail_millet", "kodo_millet",
           "little_millet", "pearl_millet", "proso_millet"}
SOILS = {"red", "black", "sandy", "loamy", "clayey", "alluvial"}


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------ Task 1: build data
def test_build_maps_crops_and_seasons():
    b = _load(M3 / "scripts" / "build_context_data.py", "build_context_data")
    raw = pd.DataFrame([
        ("Rajasthan", "JODHPUR ", 2001, "Kharif     ", "Bajra", 100.0, 50.0),
        ("Rajasthan", "Jodhpur", 2002, "Kharif", "Bajra", 300.0, 60.0),
        ("Rajasthan", "Jodhpur", 2003, "Kharif", "Bajra", 0.0, 0.0),
        ("Karnataka", "Hassan", 2001, "Summer", "Ragi", 10.0, 5.0),
        ("Odisha", "Koraput", 2001, "Winter", "Ragi", 10.0, 5.0),
        ("Tamil Nadu", "Salem", 2001, "Whole Year ", "Korra", 10.0, 5.0),
        ("Tamil Nadu", "Salem", 2001, "Kharif", "Small millets", 10.0, 5.0),
    ], columns=["State_Name", "District_Name", "Crop_Year", "Season", "Crop", "Area", "Production"])
    out = b.build(raw)
    assert set(out.millet) == {"pearl_millet", "finger_millet", "foxtail_millet"}
    assert set(out.season) == {"kharif", "zaid", "rabi", "all"}
    bajra = out[out.millet == "pearl_millet"].iloc[0]
    assert (bajra.state, bajra.district, bajra.years_recorded) == ("Rajasthan", "Jodhpur", 2)
    assert (bajra.first_year, bajra.last_year, bajra.mean_area_ha) == (2001, 2002, 200.0)
    assert list(out.columns) == ["state", "district", "season", "millet", "years_recorded",
                                 "first_year", "last_year", "mean_area_ha"]


def test_build_rejects_unknown_season():
    b = _load(M3 / "scripts" / "build_context_data.py", "build_context_data")
    raw = pd.DataFrame([("A", "B", 2001, "Monsoon", "Bajra", 1.0, 1.0)],
                       columns=["State_Name", "District_Name", "Crop_Year", "Season", "Crop", "Area", "Production"])
    with pytest.raises(ValueError):
        b.build(raw)


def test_committed_reference_table():
    t = pd.read_csv(REF / "millet_district_season.csv")
    assert set(t.millet) == {"pearl_millet", "finger_millet", "foxtail_millet", "little_millet", "kodo_millet"}
    assert set(t.season) <= {"kharif", "rabi", "zaid", "all"}
    districts = json.loads((REF / "districts.json").read_text(encoding="utf-8"))
    assert "Jodhpur" in districts["Rajasthan"]


# ------------------------------------------------------------ Task 2: soil guidance
def test_soils_file_valid():
    data = json.loads((REF / "millet_soils.json").read_text(encoding="utf-8"))
    assert set(data["labels"]) == SOILS
    assert all(set(v) == {"en", "hi"} for v in data["labels"].values())
    assert set(data["millets"]) == MILLETS
    for millet, entry in data["millets"].items():
        assert set(entry["soils"]) <= SOILS, millet
        assert set(entry.get("less_suitable", [])) <= SOILS, millet
        assert not set(entry["soils"]) & set(entry.get("less_suitable", [])), millet
        assert entry["sources"], millet
        for s in entry["sources"]:
            assert s["url"].startswith("http") and s["quote"].strip(), millet
