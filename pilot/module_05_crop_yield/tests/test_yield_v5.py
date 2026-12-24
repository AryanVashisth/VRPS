"""Module 5 v5 tests: any-year forecasts, cases A-E, data integrity (no invented values), ONNX parity."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.infer import CropYieldModel

ROOT = Path(__file__).resolve().parents[1]
HIST = json.loads((ROOT / "artifacts" / "history_v5.json").read_text())
RAW = ROOT / "data" / "raw" / "des_millets_district.csv"


@pytest.fixture(scope="module")
def m():
    return CropYieldModel()


def q(crop, season, state, district, year, **kw):
    return {"Crop": crop, "Season": season, "State": state, "District": district, "Crop_Year": year, **kw}


@pytest.mark.parametrize("year", [2023, 2028, 2029, 2030, 2035, 2045])
@pytest.mark.parametrize("req", [("Bajra", "Kharif", "Rajasthan", "Jaipur"), ("Jowar", "Rabi", "Maharashtra", "Solapur"),
                                 ("Ragi", "Kharif", "Karnataka", "Tumkur"), ("Jowar", "Kharif", "Uttar Pradesh", "Ghaziabad")])
def test_any_future_year_gives_a_model_estimate(m, req, year):
    o = m.predict_one(q(*req, year))
    assert o["status"] == "ok" and o["yield_pred"] is not None and o["yield_pred"] >= 0
    assert o["horizon"]["beyond_records"] and o["horizon"]["origin_year"] == m.data_end
    assert o["horizon"]["years_ahead"] == year - m.data_end
    if year - m.data_end > 15:
        assert o["reliability"] is None and "no error figure" in o["warning"]


def test_beyond_15_years_uses_the_15_year_model(m):
    a = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2037))
    b = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2045))
    assert a["yield_pred"] == b["yield_pred"]


def test_gappy_series_case_b_and_messages(m):
    o = m.predict_one(q("Jowar", "Kharif", "Uttar Pradesh", "Ghaziabad", 2018))
    assert o["status"] == "ok" and o["case"] in ("B", "C")
    assert o["availability"]["years_without_des_record"], "missing years must be reported, not filled"
    assert all(y < 2018 for y in o["availability"]["years_used_by_model"])


def test_case_d_state_evidence_is_labelled(m):
    o = m.predict_one(q("Bajra", "Kharif", "Andhra Pradesh", "Krishna", 2028))
    assert o["status"] == "ok" and o["case"] == "D" and o["evidence_level"] == "state"
    assert any("state-level evidence" in x["text"] for x in o["messages"])


def test_case_e_insufficient_data_no_number(m):
    o = m.predict_one(q("Ragi", "Rabi", "Uttar Pradesh", "Ghaziabad", 2029))
    assert o["status"] == "insufficient_data" and o["yield_pred"] is None and o["case"] == "E"


def test_within_record_period_uses_only_earlier_years_and_shows_actual(m):
    o = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2015))
    assert o["horizon"]["origin_year"] == 2014 and not o["horizon"]["beyond_records"]
    assert max(o["availability"]["years_used_by_model"]) <= 2014
    rec = {r[0]: r[1] for r in HIST["series"]["Bajra|Kharif|Rajasthan|Jaipur"] if r[3] == "ok"}
    assert o["actual_record_kg_ha"] == rec[2015]


def test_history_is_exactly_the_dataset(m):
    o = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2028))
    assert [[h["year"], h["yield_kg_ha"], h["flag"]] for h in o["history"]] == \
           [[r[0], r[1], r[3]] for r in HIST["series"]["Bajra|Kharif|Rajasthan|Jaipur"]]


def test_historical_mean_from_ok_records_only(m):
    o = m.predict_one(q("Jowar", "Rabi", "Maharashtra", "Solapur", 2030))
    ok = [r[1] for r in HIST["series"]["Jowar|Rabi|Maharashtra|Solapur"] if r[3] == "ok"]
    assert o["historical_mean_kg_ha"] == round(sum(ok) / len(ok), 1)
    assert o["difference_from_historical_mean_kg_ha"] == round(o["yield_pred"] - sum(ok) / len(ok), 1)


def test_history_matches_raw_government_file():
    raw = pd.read_csv(RAW)
    r = raw[(raw.Crop == "Jowar") & (raw.Season == "Rabi") & (raw.State == "Maharashtra") & (raw.District == "Solapur")]
    hist = {h[0]: h[1] for h in HIST["series"]["Jowar|Rabi|Maharashtra|Solapur"] if h[1] is not None}
    for _, x in r.iterrows():
        if x.Area_ha > 0 and pd.notna(x.Production_t):
            assert hist[int(x.Crop_Year)] == pytest.approx(x.Production_t / x.Area_ha * 1000, abs=0.06)


def test_zero_is_kept_and_missing_is_not_zero():
    amb = {r[0]: r for r in HIST["series"]["Bajra|Kharif|Haryana|Ambala"]}
    assert amb[1999][1] == 0.0 and amb[1999][3] == "ok"          # a recorded zero stays zero
    gaya = {r[0]: r for r in HIST["series"]["Bajra|Kharif|Bihar|Gaya"]}
    assert gaya[2010][1] is None and gaya[2010][3] == "missing_production"  # missing stays missing
    for rows in HIST["series"].values():
        for r in rows:
            assert (r[1] is None) == (r[3] == "missing_production")


def test_missing_years_are_not_filled():
    for key in ("Jowar|Kharif|Uttar Pradesh|Ghaziabad", "Bajra|Kharif|Andhra Pradesh|Krishna"):
        years = [r[0] for r in HIST["series"][key]]
        assert len(years) == len(set(years))
        raw = pd.read_csv(RAW)
        c, s, st, d = key.split("|")
        assert set(years) == set(raw[(raw.Crop == c) & (raw.Season == s) & (raw.State == st) & (raw.District == d)].Crop_Year)


def test_production_is_yield_times_area(m):
    o = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2029, Area_ha=1000))
    assert o["production_tonnes_estimate"] == round(o["yield_pred"] * 1000 / 1000, 1) and o["area_source"] == "given"
    o = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2029))
    assert o["area_source"].startswith("last recorded district area")
    assert o["production_tonnes_estimate"] == pytest.approx(o["yield_pred"] * o["area_ha"] / 1000, abs=0.1)


def test_rain_input_changes_nothing_invented(m):
    base = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2028))
    assert base["rain"]["source"].startswith("normal rain assumed")
    dry = m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2028, Season_Rain_mm=150))
    assert dry["rain"]["source"] == "given" and dry["rain"]["percent_of_normal"] is not None


def test_bad_inputs(m):
    with pytest.raises(ValueError):
        m.predict_one(q("Wheat", "Kharif", "Rajasthan", "Jaipur", 2028))
    with pytest.raises(ValueError, match="Did you mean"):
        m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipr", 2028))
    with pytest.raises(KeyError):
        m.predict_one({"Crop": "Bajra", "State": "Rajasthan", "District": "Jaipur"})
    with pytest.raises(ValueError):
        m.predict_one(q("Bajra", "Kharif", "Rajasthan", "Jaipur", 2028, Area_ha=-5))


def test_season_optional_picks_most_grown(m):
    o = m.predict_one(q("Bajra", "", "Rajasthan", "Jaipur", 2028))
    assert o["season"] == "Kharif" and o["season_source"].startswith("most-grown")


def test_holdout_beats_baselines():
    s = json.loads((ROOT / "artifacts" / "schema.json").read_text())["metrics_holdout"]
    assert s["mae"] < s["recent_mean"]["mae"] < s["hist_mean"]["mae"]
    assert s["mae"] < s["persistence"]["mae"] and s["mae"] < s["trend"]["mae"]


def test_onnx_matches_sklearn_record():
    s = json.loads((ROOT / "artifacts" / "schema.json").read_text())
    assert s["onnx_vs_sklearn_max_abs_diff_kg_ha"] < 0.01


def test_options(m):
    o = m.options()
    assert set(o["crops"]) >= {"Bajra", "Jowar", "Ragi"} and "Jaipur" in o["districts"]["Rajasthan"]


def test_case_d_production_needs_given_area(m):
    o = m.predict_one(q("Bajra", "Kharif", "Andhra Pradesh", "Krishna", 2030))
    assert o["production_tonnes_estimate"] is None and "enter Area_ha" in o["area_source"]
    o = m.predict_one(q("Bajra", "Kharif", "Andhra Pradesh", "Krishna", 2030, Area_ha=500))
    assert o["production_tonnes_estimate"] == round(o["yield_pred"] * 500 / 1000, 1)
