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


# ------------------------------------------------------------ Task 3: context check
sys.path.insert(0, str(PILOT / "dashboard"))

TABLE = pd.DataFrame([
    # state, district, season, millet, years, first, last, area
    ("Rajasthan", "Jodhpur", "kharif", "pearl_millet", 15, 1998, 2014, 900.0),
    ("Karnataka", "Hassan", "kharif", "finger_millet", 12, 1998, 2012, 500.0),
    ("Karnataka", "Hassan", "zaid", "finger_millet", 3, 2005, 2008, 20.0),
    ("Karnataka", "Tumkur", "kharif", "finger_millet", 10, 1998, 2010, 300.0),
    ("Tamil Nadu", "Salem", "all", "foxtail_millet", 4, 2001, 2004, 10.0),
], columns=["state", "district", "season", "millet", "years_recorded", "first_year", "last_year", "mean_area_ha"])
SOIL_DATA = {
    "labels": {s: {"en": s, "hi": s} for s in SOILS},
    "millets": {m: {"soils": [], "less_suitable": [], "sources": []} for m in MILLETS},
}
SOIL_DATA["millets"]["pearl_millet"]["soils"] = ["sandy", "red"]
SOIL_DATA["millets"]["finger_millet"]["soils"] = ["red", "loamy"]
SOIL_DATA["millets"]["finger_millet"]["less_suitable"] = ["black"]
SOIL_DATA["millets"]["barnyard_millet"]["soils"] = ["sandy"]


@pytest.fixture
def ctx():
    import context
    context.load(TABLE, SOIL_DATA)
    yield context
    context.load()  # back to the committed files


def _probs(**kw):
    p = {m: 0.0 for m in MILLETS}
    p.update(kw)
    return p


def test_region_states(ctx):
    r = ctx.context_check({"state": "Karnataka", "district": "Hassan", "season": "kharif"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["region"] == "grown_here_this_season"
    assert r["finger_millet"]["years_recorded"] == 12
    assert r["pearl_millet"]["region"] == "no_data_in_state"
    assert r["barnyard_millet"]["region"] == "no_district_data"
    r = ctx.context_check({"state": "Karnataka", "district": "Hassan", "season": "rabi"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["region"] == "grown_here_other_season"
    assert sorted(r["finger_millet"]["seasons_here"]) == ["kharif", "zaid"]
    r = ctx.context_check({"state": "Karnataka", "district": "Hassan"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["region"] == "grown_here_any_season"
    # Rajasthan has pearl millet records, but not in this district
    ctx.load(pd.concat([TABLE, pd.DataFrame([("Rajasthan", "Kota", "rabi", "foxtail_millet", 1, 2001, 2001, 1.0)], columns=TABLE.columns)]), SOIL_DATA)
    r = ctx.context_check({"state": "Rajasthan", "district": "Kota", "season": "kharif"}, _probs(pearl_millet=1.0))["millets"]
    assert r["pearl_millet"]["region"] == "not_recorded_here"


def test_whole_year_counts_for_every_season(ctx):
    for season in ("kharif", "rabi", "zaid"):
        r = ctx.context_check({"state": "Tamil Nadu", "district": "Salem", "season": season}, _probs(foxtail_millet=1.0))
        assert r["millets"]["foxtail_millet"]["region"] == "grown_here_this_season"


def test_soil_states(ctx):
    r = ctx.context_check({"soil_type": "black"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["soil"] == "less_suitable"
    assert r["pearl_millet"]["soil"] == "not_mentioned"
    r = ctx.context_check({"soil_type": "red"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["soil"] == "suitable"
    r = ctx.context_check({"state": "Karnataka"}, _probs(finger_millet=1.0))["millets"]
    assert r["finger_millet"]["soil"] == "not_given"


def test_pick_moves_only_on_positive_evidence(ctx):
    c = {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif"}
    pick = ctx.context_check(c, _probs(foxtail_millet=0.5, barnyard_millet=0.3, pearl_millet=0.2))["pick"]
    assert pick == {"crop": "pearl_millet", "moved": True, "reason": "moved"}
    c2 = {"state": "Karnataka", "district": "Tumkur", "season": "kharif"}  # no pearl/foxtail records there
    pick = ctx.context_check(c2, _probs(foxtail_millet=0.5, barnyard_millet=0.3, pearl_millet=0.2))["pick"]
    assert pick == {"crop": "foxtail_millet", "moved": False, "reason": "no_better"}


def test_pick_stays_when_model_pick_fits(ctx):
    c = {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif", "soil_type": "sandy"}
    pick = ctx.context_check(c, _probs(pearl_millet=0.7, barnyard_millet=0.3))["pick"]
    assert pick == {"crop": "pearl_millet", "moved": False, "reason": "fits"}


def test_pick_ignores_low_probability(ctx):
    c = {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif"}
    pick = ctx.context_check(c, _probs(foxtail_millet=0.95, pearl_millet=0.05))["pick"]
    assert pick == {"crop": "foxtail_millet", "moved": False, "reason": "no_better"}


def test_soil_bad_blocks_support(ctx):
    c = {"state": "Karnataka", "district": "Hassan", "season": "kharif", "soil_type": "black"}
    pick = ctx.context_check(c, _probs(finger_millet=0.8, pearl_millet=0.2))["pick"]
    assert pick == {"crop": "finger_millet", "moved": False, "reason": "no_better"}


def test_soil_only_context(ctx):
    pick = ctx.context_check({"soil_type": "sandy"}, _probs(foxtail_millet=0.6, barnyard_millet=0.4))["pick"]
    assert pick == {"crop": "barnyard_millet", "moved": True, "reason": "moved"}


def test_no_context_no_pick(ctx):
    assert ctx.context_check({}, _probs(pearl_millet=1.0))["pick"] is None
    assert ctx.context_check(None, _probs(pearl_millet=1.0))["pick"] is None


def test_lookup_is_case_and_space_insensitive(ctx):
    r = ctx.context_check({"state": " karnataka", "district": "HASSAN ", "season": "Kharif"}, _probs(finger_millet=1.0))
    assert r["millets"]["finger_millet"]["region"] == "grown_here_this_season"
    assert r["given"]["district"] == "Hassan"


def test_unknown_values_are_ignored(ctx):
    r = ctx.context_check({"state": "Atlantis", "district": "X", "season": "monsoon", "soil_type": "purple"}, _probs(pearl_millet=1.0))
    assert r["given"] == {"state": None, "district": None, "season": None, "soil_type": None}
    assert r["pick"] is None
    assert r["millets"]["pearl_millet"] == {"region": "no_district_data", "years_recorded": None, "seasons_here": [], "soil": "not_given"}


def test_empty_probabilities(ctx):
    r = ctx.context_check({"soil_type": "red"}, {})
    assert set(r["millets"]) == MILLETS
    assert r["pick"] is None


def test_context_options_from_committed_files():
    import context
    context.load()
    o = context.context_options()
    assert "Jodhpur" in o["states"]["Rajasthan"]
    assert o["seasons"] == ["kharif", "rabi", "zaid"]
    assert o["soils"]["red"]["hi"] == "लाल मिट्टी"


def test_verify_endpoint_returns_context_check():
    from fastapi.testclient import TestClient
    import app as dashboard
    client = TestClient(dashboard.app)
    features = {"N": 40, "P": 22, "K": 18, "pH": 7.6, "Temperature": 31.5, "Humidity": 48, "Rainfall": 380}
    result = {"crop": "pearl_millet", "probabilities": _probs(pearl_millet=0.9, foxtail_millet=0.1)}
    res = client.post("/api/verify/module_03_crop_recommendation", json={
        "features": features, "result": result, "ai": False,
        "context": {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif", "soil_type": "sandy"}})
    assert res.status_code == 200, res.text
    cc = res.json()["context_check"]
    assert cc["millets"]["pearl_millet"]["region"] == "grown_here_this_season"
    assert cc["pick"]["crop"] == "pearl_millet"
    res = client.get("/api/crop/context-options")
    assert res.status_code == 200 and "Rajasthan" in res.json()["states"]


def test_gemini_prompt_includes_context(ctx):
    import verify
    features = {"N": 40, "P": 22, "K": 18, "pH": 7.6, "Temperature": 31.5, "Humidity": 48, "Rainfall": 380}
    result = {"crop": "pearl_millet", "probabilities": _probs(pearl_millet=1.0)}
    check = verify.range_check(features, "pearl_millet")
    cc = ctx.context_check({"state": "Rajasthan", "district": "Jodhpur", "season": "kharif", "soil_type": "sandy"}, result["probabilities"])
    text = verify._prompt(features, result, check, cc)
    assert "Jodhpur" in text and "kharif" in text and "sandy" in text
    assert "grown_here_this_season" in text
    assert "Jodhpur" not in verify._prompt(features, result, check)


# ------------------------------------------------------------ final review fixes
def test_pick_uses_model_label_not_top_probability(ctx):
    # SVC: the predicted label can differ from the highest probability
    c = {"state": "Rajasthan", "district": "Jodhpur", "season": "kharif"}
    pick = ctx.context_check(c, _probs(foxtail_millet=0.45, pearl_millet=0.40), model_pick="pearl_millet")["pick"]
    assert pick == {"crop": "pearl_millet", "moved": False, "reason": "fits"}


def test_no_pick_when_nothing_checkable(ctx):
    # only a state or a season: no millet can have support, so no pick line
    assert ctx.context_check({"state": "Rajasthan"}, _probs(pearl_millet=1.0))["pick"] is None
    assert ctx.context_check({"season": "kharif"}, _probs(pearl_millet=1.0))["pick"] is None


# ------------------------------------------------------------ Gemini judges the top 3
TOP3_RESULT = {"crop": "barnyard_millet",
               "probabilities": _probs(barnyard_millet=0.6, little_millet=0.3, kodo_millet=0.1),
               "top3": [{"crop": "barnyard_millet", "probability": 0.6},
                        {"crop": "little_millet", "probability": 0.3},
                        {"crop": "kodo_millet", "probability": 0.1}]}
FEATS = {"N": 30, "P": 20, "K": 10, "pH": 6.0, "Temperature": 25, "Humidity": 75, "Rainfall": 800}


def test_gemini_prompt_asks_about_all_top3():
    import verify
    text = verify._prompt(FEATS, TOP3_RESULT, verify.range_check(FEATS, "barnyard_millet"))
    for crop in ("barnyard_millet", "little_millet", "kodo_millet"):
        assert crop in text
    assert "at least one" in text and '"also_ok"' in text


def test_gemini_answer_keeps_only_top3_in_also_ok():
    import verify
    out = verify._clean_answer({"verdict": "Agree", "best_crop": "Little Millet",
                                "also_ok": ["barnyard_millet", "pearl_millet", "little_millet", "rice"],
                                "reason_en": "fits", "reason_hi": "ठीक"}, "m", TOP3_RESULT)
    assert out["verdict"] == "agree"
    assert out["best_crop"] == "little_millet"
    assert out["also_ok"] == ["barnyard_millet"]  # in the top 3, not the best, valid labels only


def test_gemini_answer_bad_values_fall_back():
    import verify
    out = verify._clean_answer({"verdict": "maybe", "best_crop": "rice", "also_ok": "x"}, "m", TOP3_RESULT)
    assert out["verdict"] == "uncertain" and out["best_crop"] is None and out["also_ok"] == []
