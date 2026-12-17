"""Build the district-season reference table for the Module 3 field context check.

Source: "District-wise, season-wise crop production statistics", Directorate of
Economics and Statistics, Ministry of Agriculture, published on data.gov.in
(Government Open Data License - India). Mirror used: Kaggle dataset
abhinand05/crop-production-in-india (file crop_production.csv, 246,091 rows, 1997-2015).

Download it (Kaggle account needed) and save it as
    data/raw/apy_crop_production.csv        (git-ignored, about 15 MB)
then run from the module folder:
    python scripts/build_context_data.py

Writes (both committed, so the dashboard does not need the raw file):
    data/reference/millet_district_season.csv
    data/reference/districts.json

Only real records are used. "Small millets" and "Other Cereals & Millets" lump several
millets together, so they are not assigned to any one millet: barnyard and proso millet
have no district rows.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "apy_crop_production.csv"
REF = ROOT / "data" / "reference"

CROP_MAP = {
    "Bajra": "pearl_millet",
    "Ragi": "finger_millet",
    "Korra": "foxtail_millet",
    "Samai": "little_millet",
    "Varagu": "kodo_millet",
}
# Autumn and Winter are the Odisha / West Bengal names for the kharif and rabi sowings.
SEASON_MAP = {
    "Kharif": "kharif",
    "Autumn": "kharif",
    "Rabi": "rabi",
    "Winter": "rabi",
    "Summer": "zaid",
    "Whole Year": "all",
}
COLUMNS = ["state", "district", "season", "millet", "years_recorded", "first_year", "last_year", "mean_area_ha"]


def build(raw: pd.DataFrame) -> pd.DataFrame:
    """One row per state + district + season + millet, from rows with a positive area."""
    d = raw.copy()
    d["Crop"] = d["Crop"].astype(str).str.strip()
    d = d[d["Crop"].isin(CROP_MAP)]
    d = d[pd.to_numeric(d["Area"], errors="coerce") > 0]
    season = d["Season"].astype(str).str.strip()
    unknown = sorted(set(season) - set(SEASON_MAP))
    if unknown:
        raise ValueError(f"unmapped season(s): {unknown}")
    d = d.assign(
        state=d["State_Name"].astype(str).str.strip().str.title(),
        district=d["District_Name"].astype(str).str.strip().str.title(),
        season=season.map(SEASON_MAP),
        millet=d["Crop"].map(CROP_MAP),
        Area=d["Area"].astype(float),
    )
    out = (
        d.groupby(["state", "district", "season", "millet"])
        .agg(
            years_recorded=("Crop_Year", "nunique"),
            first_year=("Crop_Year", "min"),
            last_year=("Crop_Year", "max"),
            mean_area_ha=("Area", "mean"),
        )
        .reset_index()
    )
    out["mean_area_ha"] = out["mean_area_ha"].round(1)
    return out[COLUMNS]


def main() -> None:
    if not RAW.is_file():
        raise SystemExit(f"Raw file not found: {RAW}\nSee the docstring for where to download it.")
    table = build(pd.read_csv(RAW))
    millets = set(table.millet)
    if len(millets) < 5:
        raise SystemExit(f"Expected 5 millets, got {sorted(millets)}")
    REF.mkdir(parents=True, exist_ok=True)
    table.to_csv(REF / "millet_district_season.csv", index=False)
    districts = {s: sorted(g.district.unique()) for s, g in table.groupby("state")}
    (REF / "districts.json").write_text(json.dumps(districts, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(table)} rows, {table.state.nunique()} states, {table.district.nunique()} districts")
    print(table.groupby("millet").agg(rows=("district", "size"), states=("state", "nunique"), districts=("district", "nunique")))
    print(table.groupby("season").size())


if __name__ == "__main__":
    main()
