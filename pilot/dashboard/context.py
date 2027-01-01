"""Field context check for the crop recommendation (Module 3).

Checks the model's millets against the user's district, season and soil type:
- region: is the millet recorded as grown in that district and season? Real government
  records (data.gov.in district-wise, season-wise crop production, 1997-2015).
- soil: is the soil type named as suitable in ICAR-IIMR's GAP manual?

The model and its accuracy do not change. The "context pick" moves away from the model's
pick only when another likely millet has positive evidence and the model's pick has none;
a millet with no data is never preferred because of missing data.
Files: module_03_crop_recommendation/data/reference/ (see its README.md).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

REF = Path(__file__).resolve().parent.parent / "module_03_crop_recommendation" / "data" / "reference"
MILLETS = ["barnyard_millet", "finger_millet", "foxtail_millet", "kodo_millet",
           "little_millet", "pearl_millet", "proso_millet"]
NO_DISTRICT_ROWS = {"barnyard_millet", "proso_millet"}  # lumped into "Small millets" in the source
SEASONS = ["kharif", "rabi", "zaid"]
MIN_PROB = 0.10  # a millet below this is never the context pick
GROWN = {"grown_here_this_season", "grown_here_any_season"}
BAD_SOIL = {"not_mentioned", "less_suitable"}
SOURCE = ("Government district records 1997-2015 (data.gov.in crop production statistics) and "
          "ICAR-IIMR GAP manual (2025) soil guidance. This check has no measured accuracy.")

_table: pd.DataFrame
_soils: dict
_names: dict  # normalised state -> (State, {normalised district -> District})


def _norm(v) -> str:
    return " ".join(str(v).split()).casefold() if v is not None else ""


def load(table: pd.DataFrame | None = None, soils: dict | None = None) -> None:
    """Load the reference data (the committed files by default; tests pass small ones)."""
    global _table, _soils, _names
    if table is None:
        table = pd.read_csv(REF / "millet_district_season.csv")
    if soils is None:
        soils = json.loads((REF / "millet_soils.json").read_text(encoding="utf-8"))
    _table, _soils = table, soils
    _names = {}
    for state, district in table[["state", "district"]].drop_duplicates().itertuples(index=False):
        _names.setdefault(_norm(state), (state, {}))[1][_norm(district)] = district


def _given(context: dict | None) -> dict:
    """Canonical values; anything unknown counts as not given."""
    c = context or {}
    state = district = None
    hit = _names.get(_norm(c.get("state")))
    if hit:
        state = hit[0]
        district = hit[1].get(_norm(c.get("district")))
    season = _norm(c.get("season")) or None
    soil = _norm(c.get("soil_type")) or None
    return {
        "state": state,
        "district": district,
        "season": season if season in SEASONS else None,
        "soil_type": soil if soil in _soils["labels"] else None,
    }


def _region(millet: str, g: dict) -> dict:
    out = {"region": "no_district_data", "years_recorded": None, "seasons_here": []}
    if millet in NO_DISTRICT_ROWS or not g["district"]:
        return out
    t = _table[(_table.state == g["state"]) & (_table.millet == millet)]
    if t.empty:
        return {**out, "region": "no_data_in_state"}
    t = t[t.district == g["district"]]
    if t.empty:
        return {**out, "region": "not_recorded_here"}
    seasons = sorted(set(t.season))
    if g["season"] is None:
        match, region = t, "grown_here_any_season"
    else:
        match = t[t.season.isin([g["season"], "all"])]
        region = "grown_here_this_season" if not match.empty else "grown_here_other_season"
    years = int(match.years_recorded.max()) if not match.empty else None
    return {"region": region, "years_recorded": years, "seasons_here": seasons}


def _soil(millet: str, soil: str | None) -> str:
    if soil is None:
        return "not_given"
    entry = _soils["millets"].get(millet, {})
    if soil in entry.get("soils", []):
        return "suitable"
    if soil in entry.get("less_suitable", []):
        return "less_suitable"
    return "not_mentioned"


def _supported(info: dict, g: dict) -> bool:
    if g["district"]:
        return info["region"] in GROWN and info["soil"] not in BAD_SOIL
    return g["soil_type"] is not None and info["soil"] == "suitable"


def context_check(context: dict | None, probabilities: dict[str, float], model_pick: str | None = None) -> dict:
    """model_pick: the label the model shows (an SVC label can differ from the top probability)."""
    g = _given(context)
    millets = {m: {**_region(m, g), "soil": _soil(m, g["soil_type"])} for m in MILLETS}
    pick = None
    probs = {m: float(p) for m, p in (probabilities or {}).items() if m in millets}
    checkable = g["district"] or g["soil_type"]  # with only a state or a season nothing can be supported
    if checkable and probs:
        if model_pick not in millets:
            model_pick = max(probs, key=probs.get)
        if _supported(millets[model_pick], g):
            pick = {"crop": model_pick, "moved": False, "reason": "fits"}
        else:
            better = [m for m in sorted(probs, key=probs.get, reverse=True)
                      if probs[m] >= MIN_PROB and _supported(millets[m], g)]
            pick = ({"crop": better[0], "moved": True, "reason": "moved"} if better
                    else {"crop": model_pick, "moved": False, "reason": "no_better"})
    return {"given": g, "millets": millets, "pick": pick, "source": SOURCE}


def context_options() -> dict:
    states = {}
    for state, districts in _names.values():
        states[state] = sorted(districts.values())
    return {"states": dict(sorted(states.items())), "seasons": SEASONS, "soils": _soils["labels"]}


load()
