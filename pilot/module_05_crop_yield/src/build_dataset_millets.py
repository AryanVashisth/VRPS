"""Build the v4 millet-only yield dataset: DES district APY (4 millets, 1997-2022) + IMD gridded rainfall.

Run:
  python -m src.fetch_des_millets                  # 1. DES district APY  -> data/raw/des_millets_district.csv
  python -m src.build_dataset_millets --geocode    # 2. district coordinates -> data/raw/des_district_coords.csv
  python -m src.build_dataset_millets --imd DIR    # 3. seasonal rain from IMD 0.25 deg yearly .grd files in DIR
                                                   #    -> data/raw/imd_season_rain.csv, then the processed table

IMD files: https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html (POST rain=<year> to rainfall.php),
one ~25 MB binary per year: float32 [days, 129 lat (6.5..38.5N), 135 lon (66.5..100E)], -999 = missing.
They are not stored in the repo; only the per-district seasonal totals are.

Season windows (Crop_Year = first year of the agricultural year, as DES publishes it):
  Kharif / Autumn : Jun-Sep of Crop_Year
  Rabi / Winter   : Oct of Crop_Year .. Feb of Crop_Year+1
  Summer          : Mar-May of Crop_Year+1
  Whole Year      : Jun of Crop_Year .. May of Crop_Year+1
Rain per district = mean of valid 0.25 deg cells within 0.375 deg (3x3 cells) of the district point.
Output: data/processed/millets_district_v4.csv (one row per crop x season x district x year)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
DES = RAW / "des_millets_district.csv"
OLD_COORDS = RAW / "district_coords.csv"
COORDS = RAW / "des_district_coords.csv"
MANUAL = RAW / "des_district_coords_manual.csv"
RAIN = RAW / "imd_season_rain.csv"
OUT = ROOT / "data/processed/millets_district_v4.csv"
UA = {"User-Agent": "vrps-pilot-yield-module"}
STATE_ALIAS = {"Orissa": "Odisha", "Uttaranchal": "Uttarakhand",
               "The Dadra &amp; Nagar Haveli and Daman and Diu": "Dadra and Nagar Haveli and Daman and Diu"}
SEASON_WINDOW = {  # (first month offset from Jan of Crop_Year, number of months)
    "Kharif": (5, 4), "Autumn": (5, 4), "Rabi": (9, 5), "Winter": (9, 5), "Summer": (14, 3), "Whole Year": (5, 12)}
NORMAL_YEARS = (1991, 2020)


def _ctx() -> ssl.SSLContext:
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())


def get_json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60, context=_ctx()) as r:
        return json.loads(r.read().decode())


def key(state: str, district: str) -> str:
    return f"{STATE_ALIAS.get(state, state).strip().lower()}|{district.strip().lower()}"


def load_des() -> pd.DataFrame:
    d = pd.read_csv(DES)
    d["State"] = d["State"].replace(STATE_ALIAS).str.strip()
    d["District"] = d["District"].str.strip()
    return d


# ---------------------------------------------------------------- geocoding
def _clean(name: str) -> list[str]:
    """Search names to try: DES spells some districts with directions or suffixes."""
    n = name.strip()
    out = [n]
    m = re.match(r"^(.*?)\s+(north|south|east|west|rural|urban|city)$", n, re.I)
    if m:
        out.append(m.group(1))
    m = re.match(r"^(north|south|east|west|upper|lower)\s+(.*)$", n, re.I)
    if m:
        out.append(m.group(2))
    out.append(re.sub(r"\s*\(.*\)", "", n))
    return list(dict.fromkeys(x for x in out if x))


def geocode(name: str, state: str) -> dict | None:
    want = STATE_ALIAS.get(state, state).lower()
    rank = {"ADM2": 0, "PPLA2": 1, "PPLA": 2, "PPLA3": 3, "PPL": 4}
    for q in _clean(name):
        best = None
        for qq in (q, f"{q} district"):
            url = ("https://geocoding-api.open-meteo.com/v1/search?count=20&language=en&format=json&name="
                   + urllib.parse.quote(qq))
            try:
                res_list = get_json(url).get("results", []) or []
            except Exception:  # noqa: BLE001
                time.sleep(3)
                continue
            for res in res_list:
                if res.get("country_code") != "IN" or str(res.get("admin1", "")).lower() != want:
                    continue
                s = rank.get(res.get("feature_code"), 9)
                if best is None or s < best[0]:
                    best = (s, res)
            time.sleep(0.25)
            if best:
                break
        if best:
            r = best[1]
            return {"lat": round(r["latitude"], 4), "lon": round(r["longitude"], 4),
                    "match": f"{r['name']} ({r.get('feature_code')}, {r.get('admin2') or '-'})"}
    return None


def build_coords(d: pd.DataFrame) -> pd.DataFrame:
    have = {}
    if COORDS.exists():
        for r in pd.read_csv(COORDS).itertuples(index=False):
            have[key(r.State, r.District)] = r._asdict()
    old = pd.read_csv(OLD_COORDS)
    old_map = {key(r.State, r.District): r for r in old.itertuples(index=False) if pd.notna(r.lat)}
    rows = []
    for state, dist in d[["State", "District"]].drop_duplicates().itertuples(index=False):
        k = key(state, dist)
        if k in have and pd.notna(have[k].get("lat")):
            rows.append(have[k])
            continue
        if k in old_map:
            o = old_map[k]
            rows.append({"State": state, "District": dist, "lat": o.lat, "lon": o.lon,
                         "source": "v3 coords", "match": o.match})
            continue
        g = geocode(dist, state)
        rows.append({"State": state, "District": dist, "lat": g["lat"] if g else None,
                     "lon": g["lon"] if g else None, "source": "open-meteo geocoding" if g else "not found",
                     "match": g["match"] if g else ""})
    c = pd.DataFrame(rows)
    if MANUAL.exists():
        for r in pd.read_csv(MANUAL).itertuples(index=False):
            m = (c.State == r.State) & (c.District == r.District)
            c.loc[m, ["lat", "lon", "source", "match"]] = [r.lat, r.lon, "manual", r.match]
    c.to_csv(COORDS, index=False)
    return c


# ---------------------------------------------------------------- IMD rainfall
NLAT, NLON = 129, 135
LAT0, LON0, RES = 6.5, 66.5, 0.25


def read_imd(path: Path, year: int) -> np.ndarray:
    days = 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365
    a = np.fromfile(path, dtype="<f4")
    assert a.size == days * NLAT * NLON, f"{path}: unexpected size {a.size}"
    a = a.reshape(days, NLAT, NLON)
    a[a < -1] = np.nan
    return a


def monthly_rain(imd_dir: Path, coords: pd.DataFrame) -> dict[tuple[str, str], dict[str, float]]:
    """{(state, district): {'YYYYMM': mm}} from the yearly grids."""
    pts = coords.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    iy = np.round((pts.lat.values - LAT0) / RES).astype(int)
    ix = np.round((pts.lon.values - LON0) / RES).astype(int)
    out: dict = {(r.State, r.District): {} for r in pts.itertuples(index=False)}
    files = sorted(imd_dir.glob("*.grd"))
    for f in files:
        year = int(f.stem)
        a = read_imd(f, year)
        start = dt.date(year, 1, 1)
        month_of_day = np.array([(start + dt.timedelta(days=i)).month for i in range(a.shape[0])])
        # 3x3 neighbourhood mean (ignoring missing cells) for every point, then monthly sums
        for m in range(1, 13):
            msum = np.nansum(a[month_of_day == m], axis=0)
            valid = ~np.isnan(a[month_of_day == m][0])
            for j, (y0, x0) in enumerate(zip(iy, ix)):
                ys, xs = slice(max(y0 - 1, 0), y0 + 2), slice(max(x0 - 1, 0), x0 + 2)
                v = msum[ys, xs][valid[ys, xs]]
                if v.size:
                    r = pts.iloc[j]
                    out[(r.State, r.District)][f"{year}{m:02d}"] = float(v.mean())
        print("IMD", year, "done")
    return out


def season_rain(month: dict[str, float], season: str, crop_year: int) -> float | None:
    first, n = SEASON_WINDOW.get(season, SEASON_WINDOW["Whole Year"])
    tot = 0.0
    for i in range(first, first + n):
        y, m = crop_year + i // 12, i % 12 + 1
        v = month.get(f"{y}{m:02d}")
        if v is None:
            return None
        tot += v
    return round(tot, 1)


def build_rain(imd_dir: Path, coords: pd.DataFrame, d: pd.DataFrame) -> pd.DataFrame:
    month = monthly_rain(imd_dir, coords)
    rows = []
    seasons = sorted(d["Season"].unique())
    years = range(NORMAL_YEARS[0], int(d.Crop_Year.max()) + 1)
    for (state, dist), mm in month.items():
        if not mm:
            continue
        for s in seasons:
            for y in years:
                rows.append({"State": state, "District": dist, "Season": s, "Crop_Year": y,
                             "Season_Rain_mm": season_rain(mm, s, y)})
    r = pd.DataFrame(rows)
    norm = (r[r.Crop_Year.between(*NORMAL_YEARS)].groupby(["State", "District", "Season"])["Season_Rain_mm"]
            .mean().rename("Normal_Rain_mm").round(1).reset_index())
    r = r.merge(norm, on=["State", "District", "Season"], how="left")
    r.to_csv(RAIN, index=False)
    return r


# ---------------------------------------------------------------- processed table
def build_processed() -> pd.DataFrame:
    d = load_des()
    d = d[(d.Area_ha > 0) & d.Production_t.notna()].copy()
    d["Yield_kg_ha"] = (d.Production_t / d.Area_ha * 1000).round(1)
    if RAIN.exists():
        r = pd.read_csv(RAIN)
        d = d.merge(r, on=["State", "District", "Season", "Crop_Year"], how="left")
    if COORDS.exists():
        c = pd.read_csv(COORDS)[["State", "District", "lat", "lon"]]
        d = d.merge(c, on=["State", "District"], how="left")
    d = d.sort_values(["Crop", "Season", "State", "District", "Crop_Year"]).reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    d.to_csv(OUT, index=False)
    print("wrote", OUT, len(d), "rows;", "with rain", int(d.get("Season_Rain_mm", pd.Series()).notna().sum()))
    return d


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geocode", action="store_true")
    ap.add_argument("--imd", type=Path)
    a = ap.parse_args()
    d = load_des()
    if a.geocode:
        c = build_coords(d)
        print("districts", len(c), "located", int(c.lat.notna().sum()))
        print(c[c.lat.isna()][["State", "District"]].to_string())
        return
    if a.imd:
        build_rain(a.imd, pd.read_csv(COORDS), d)
    build_processed()


if __name__ == "__main__":
    main()
