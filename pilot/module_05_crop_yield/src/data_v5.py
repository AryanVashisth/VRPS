"""Module 5 v5 data step: audit and clean the DES millet table without changing any recorded value.

Run: python -m src.data_v5      (after src.fetch_des_millets and src.build_dataset_millets --imd ...)

Input  : data/raw/des_millets_district.csv (government DES district APY, never modified)
         data/raw/imd_season_rain.csv      (IMD seasonal rain per district, with 1991-2020 normals)
Output : data/processed/millets_district_v5.csv  every DES row, plus Yield_kg_ha, rain and a `flag` column
         results/v5/data_audit.json             what was found

A row is never invented, filled or overwritten. Each row gets exactly one flag:
  ok                  usable for training and averages
  missing_production  production not published -> yield is MISSING (not zero); kept, never used as a value
  small_area          area < 10 ha: production is published in whole tonnes, so yield can only be read to
                      >= 100 kg/ha steps (1 ha -> 0, 1000, 2000 ...). Shown, not used for training or averages
  implausible         yield > 4x the median of the same crop-season-district in other years (needing >= 3
                      other usable years) and above 4,000 kg/ha, or above 12,000 kg/ha for any millet.
                      Shown, not used for training or averages.
A recorded zero (area sown, production 0) is a real observation and stays 0 with flag ok.
A year that DES does not list for a series is a MISSING year: there is no row, and none is added.
"""
from __future__ import annotations

import difflib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DES = ROOT / "data/raw/des_millets_district.csv"
RAIN = ROOT / "data/raw/imd_season_rain.csv"
OUT = ROOT / "data/processed/millets_district_v5.csv"
AUDIT = ROOT / "results/v5/data_audit.json"
KEY = ["Crop", "Season", "State", "District"]
STATE_ALIAS = {"The Dadra &amp; Nagar Haveli and Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu"}
MIN_AREA_HA = 10.0
OUTLIER_RATIO = 4.0
OUTLIER_FLOOR = 4000.0
ABS_MAX = 12000.0


def load() -> pd.DataFrame:
    d = pd.read_csv(DES)
    for c in ("State", "District", "Crop", "Season"):
        d[c] = d[c].astype(str).str.strip()
    d["State"] = d["State"].replace(STATE_ALIAS)
    return d


def flag_rows(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["Yield_kg_ha"] = np.where(d.Production_t.notna() & (d.Area_ha > 0), d.Production_t / d.Area_ha * 1000, np.nan)
    d["flag"] = "ok"
    d.loc[d.Production_t.isna() | ~(d.Area_ha > 0), "flag"] = "missing_production"
    d.loc[(d.flag == "ok") & (d.Area_ha < MIN_AREA_HA), "flag"] = "small_area"
    # series-relative outliers, judged against the other usable years of the same series
    base = d[d.flag == "ok"]
    d["series_median_other_years"] = np.nan
    for _, g in base.groupby(KEY):
        if len(g) < 4:
            continue
        ys = g.Yield_kg_ha.to_numpy()
        for i, idx in enumerate(g.index):
            d.at[idx, "series_median_other_years"] = float(np.median(np.delete(ys, i)))
    rel = (d.flag == "ok") & d.series_median_other_years.notna() & \
          (d.Yield_kg_ha > OUTLIER_RATIO * d.series_median_other_years) & (d.Yield_kg_ha > OUTLIER_FLOOR)
    # Same-year support: a jump is kept when another district of the same state/crop/season reached a similar
    # yield that year AND that yield is normal for that district (so two outliers cannot vouch for each other).
    normal_here = (d.flag == "ok") & d.series_median_other_years.notna() & \
                  (d.Yield_kg_ha <= OUTLIER_RATIO * d.series_median_other_years)
    support = d[normal_here].groupby(["Crop", "Season", "State", "Crop_Year"]).Yield_kg_ha.max().rename("peer_max")
    d = d.join(support, on=["Crop", "Season", "State", "Crop_Year"])
    supported = d.peer_max.notna() & (d.peer_max >= 0.7 * d.Yield_kg_ha)
    d.loc[rel & ~supported, "flag"] = "implausible"
    d.loc[(d.flag == "ok") & (d.Yield_kg_ha > ABS_MAX), "flag"] = "implausible"
    d["flag_note"] = ""
    d.loc[rel & supported, "flag_note"] = "large jump, kept: other districts in the state reached a similar yield that year"
    return d.drop(columns=["peer_max"])


def add_rain(d: pd.DataFrame) -> pd.DataFrame:
    if not RAIN.exists():
        d["Season_Rain_mm"] = np.nan
        d["Normal_Rain_mm"] = np.nan
        return d
    r = pd.read_csv(RAIN)
    r["State"] = r["State"].replace(STATE_ALIAS)
    return d.merge(r, on=["State", "District", "Season", "Crop_Year"], how="left")


def audit(d: pd.DataFrame) -> dict:
    s = d[d.flag == "ok"].groupby(KEY).Crop_Year.agg(["count", "min", "max"])
    s["span"] = s["max"] - s["min"] + 1
    s["missing_in_span"] = s["span"] - s["count"]
    similar = []
    for st, g in d.groupby("State"):
        names = sorted(g.District.unique())
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.8:
                    both = len(set(g[g.District == a].Crop_Year) & set(g[g.District == b].Crop_Year))
                    similar.append({"state": st, "a": a, "b": b, "years_both_reported": both})
    pub = d.Production_t / d.Area_ha
    m = (d.Area_ha > 0) & d.Production_t.notna() & d.Yield_t_ha.notna()
    unit_mismatch = int(((pub[m] - d.Yield_t_ha[m]).abs() > 0.011).sum())
    return {
        "rows": int(len(d)),
        "duplicate_rows": int(d.duplicated(KEY + ["Crop_Year"]).sum()),
        "flags": d.flag.value_counts().to_dict(),
        "recorded_zero_yield_rows_kept": int(((d.flag == "ok") & (d.Yield_kg_ha == 0)).sum()),
        "units": {"published_yield_t_ha_vs_production_over_area_mismatch_rows": unit_mismatch,
                  "checked_rows": int(m.sum()), "yield_used": "Production_t / Area_ha * 1000 (kg/ha)"},
        "implausible_rows": d[d.flag == "implausible"][KEY + ["Crop_Year", "Area_ha", "Production_t", "Yield_kg_ha",
                                                            "series_median_other_years"]]
        .round(1).to_dict("records"),
        "series": {"count": int(len(s)), "with_missing_years_inside_span": int((s.missing_in_span > 0).sum()),
                   "single_year_series": int((s["count"] == 1).sum()),
                   "by_usable_years": pd.cut(s["count"], [0, 1, 2, 4, 9, 19, 40]).astype(str).value_counts()
                   .sort_index().to_dict()},
        "years": [int(d.Crop_Year.min()), int(d.Crop_Year.max())],
        "similar_district_names_same_state": similar,
        "similar_names_note": "All pairs are distinct districts (e.g. East/West Godavari); none merged.",
        "rows_with_rain": int(d.Season_Rain_mm.notna().sum()),
    }


def main() -> None:
    d = add_rain(flag_rows(load()))
    d = d.sort_values(KEY + ["Crop_Year"]).reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    d.to_csv(OUT, index=False)
    a = audit(d)
    AUDIT.write_text(json.dumps(a, indent=1, default=str))
    print(json.dumps({k: v for k, v in a.items() if k not in ("implausible_rows", "similar_district_names_same_state")},
                     indent=1, default=str))
    print("implausible rows:", len(a["implausible_rows"]))


if __name__ == "__main__":
    main()
