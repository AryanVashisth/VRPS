"""Build the v3 yield dataset: ICRISAT pearl millet rows + district coordinates + Kharif weather from NASA POWER.

Run: python -m src.build_dataset_v3 [--geocode-only]

Steps
1. data/raw/icrisat_district_level.csv (original ICRISAT District Level Database export): pearl millet
   rows with area > 0; area 1000 ha -> ha; yield kg/ha; State kept (v1 used state).
2. Coordinates per district from the Open-Meteo geocoding API (India only, state must match).
   Cached in data/raw/district_coords.csv; manual fixes go in data/raw/district_coords_manual.csv.
3. Monthly weather 1981-2017 per district from the NASA POWER monthly API (PRECTOTCORR mm/day, T2M degC),
   cached as data/raw/weather_power/<dist_code>.json. Kharif season = June-September.
Output: data/processed/bajra_district_weather_v3.csv and data/processed/district_climate_normals.json.
Weather starts in 1981, so rows before 1981 get no weather columns (they are not used for v3 training).
"""
from __future__ import annotations

import argparse
import calendar
import json
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
ICRISAT = RAW / "icrisat_district_level.csv"
COORDS = RAW / "district_coords.csv"
MANUAL = RAW / "district_coords_manual.csv"
WDIR = RAW / "weather_power"
PROC = ROOT / "data/processed"
OUT = PROC / "bajra_district_weather_v3.csv"
NORMALS = PROC / "district_climate_normals.json"
KHARIF = (6, 7, 8, 9)
W_START, W_END = 1981, 2017
STATE_ALIAS = {"Orissa": "Odisha", "Uttaranchal": "Uttarakhand"}
UA = {"User-Agent": "vrps-pilot-yield-module"}


def _ssl_context() -> ssl.SSLContext:
    # Same approach as pilot/dashboard/weather.py: python.org builds on macOS often lack system certificates.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def get_json(url: str, timeout: int = 90) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
        return json.loads(r.read().decode())


def load_icrisat() -> pd.DataFrame:
    d = pd.read_csv(ICRISAT)
    a, p, y = "PEARL MILLET AREA (1000 ha)", "PEARL MILLET PRODUCTION (1000 tons)", "PEARL MILLET YIELD (Kg per ha)"
    d = d[(d[a] > 0) & (d[y] >= 0)].copy()  # -1 = missing in ICRISAT
    return pd.DataFrame({
        "Dist_Code": d["Dist Code"].astype(int), "State": d["State Name"].str.strip(),
        "District": d["Dist Name"].str.strip(), "Crop_Year": d["Year"].astype(int),
        "Area_ha": d[a] * 1000.0, "Yield_kg_ha": d[y].astype(float),
    }).sort_values(["Dist_Code", "Crop_Year"]).reset_index(drop=True)


def geocode(name: str, state: str) -> dict | None:
    want = STATE_ALIAS.get(state, state).lower()
    rank = {"PPLA2": 0, "PPLA": 1, "ADM2": 2, "PPLA3": 3, "PPL": 4}
    best = None
    for q in (name, f"{name} district"):
        url = ("https://geocoding-api.open-meteo.com/v1/search?count=20&language=en&format=json&name="
               + urllib.parse.quote(q))
        for res in get_json(url).get("results", []) or []:
            if res.get("country_code") != "IN" or str(res.get("admin1", "")).lower() != want:
                continue
            score = rank.get(res.get("feature_code"), 9)
            if best is None or score < best[0]:
                best = (score, res)
        if best:
            break
        time.sleep(0.3)
    if not best:
        return None
    res = best[1]
    return {"lat": round(res["latitude"], 4), "lon": round(res["longitude"], 4),
            "match": f"{res['name']} ({res.get('feature_code')}, {res.get('admin2') or '-'})"}


def build_coords(d: pd.DataFrame) -> pd.DataFrame:
    have = pd.read_csv(COORDS) if COORDS.exists() else pd.DataFrame(columns=["Dist_Code"])
    rows = have.to_dict("records")
    done = set(have["Dist_Code"].astype(int)) if len(have) else set()
    for (code, state, name) in d[["Dist_Code", "State", "District"]].drop_duplicates().itertuples(index=False):
        if int(code) in done:
            continue
        g = geocode(name, state)
        rows.append({"Dist_Code": int(code), "State": state, "District": name,
                     "lat": g["lat"] if g else None, "lon": g["lon"] if g else None,
                     "source": "open-meteo geocoding" if g else "not found", "match": g["match"] if g else ""})
        time.sleep(0.3)
    c = pd.DataFrame(rows)
    if MANUAL.exists():  # manual fixes override
        m = pd.read_csv(MANUAL).set_index("Dist_Code")
        for code, r in m.iterrows():
            c.loc[c["Dist_Code"] == code, ["lat", "lon", "source", "match"]] = [r["lat"], r["lon"], "manual", r["match"]]
    c.to_csv(COORDS, index=False)
    return c


def fetch_weather(c: pd.DataFrame) -> None:
    WDIR.mkdir(parents=True, exist_ok=True)
    for r in c.dropna(subset=["lat", "lon"]).itertuples(index=False):
        path = WDIR / f"{int(r.Dist_Code)}.json"
        if path.exists():
            continue
        url = ("https://power.larc.nasa.gov/api/temporal/monthly/point?parameters=PRECTOTCORR,T2M&community=AG"
               f"&longitude={r.lon}&latitude={r.lat}&start={W_START}&end={W_END}&format=JSON")
        for attempt in range(3):
            try:
                p = get_json(url)["properties"]["parameter"]
                path.write_text(json.dumps({"lat": r.lat, "lon": r.lon, "PRECTOTCORR": p["PRECTOTCORR"],
                                            "T2M": p["T2M"]}))
                break
            except Exception as exc:  # noqa: BLE001
                print("retry", r.District, exc)
                time.sleep(5 * (attempt + 1))
        time.sleep(1.0)


def season(p: dict, year: int) -> dict | None:
    rain, temp = 0.0, []
    for m in KHARIF:
        key = f"{year}{m:02d}"
        pr, t = p["PRECTOTCORR"].get(key), p["T2M"].get(key)
        if pr is None or t is None or pr < 0 or t < -90:
            return None
        rain += pr * calendar.monthrange(year, m)[1]
        temp.append(t)
    ann = p["PRECTOTCORR"].get(f"{year}13")
    return {"Kharif_Rain_mm": round(rain, 1), "Kharif_Tmean_C": round(sum(temp) / 4, 2),
            "Annual_Rain_mm": round(ann * (366 if calendar.isleap(year) else 365), 1) if ann is not None and ann >= 0 else None}


def main(geocode_only: bool = False) -> None:
    d = load_icrisat()
    c = build_coords(d)
    print("districts", len(c), "located", int(c["lat"].notna().sum()))
    if geocode_only:
        print(c[c["lat"].isna()][["Dist_Code", "State", "District"]].to_string())
        return
    fetch_weather(c)
    rows, normals = [], {}
    for code, g in d.groupby("Dist_Code"):
        path = WDIR / f"{code}.json"
        p = json.loads(path.read_text()) if path.exists() else None
        seas = {}
        if p:
            seas = {y: season(p, y) for y in range(W_START, W_END + 1)}
            # monthly normals 1981-2010 for filling months that have not happened yet at prediction time
            normals[str(code)] = {"lat": p["lat"], "lon": p["lon"], "months": {
                str(m): {"rain_mm_per_day": round(sum(p["PRECTOTCORR"][f"{y}{m:02d}"] for y in range(1981, 2011)) / 30, 3),
                         "t2m_c": round(sum(p["T2M"][f"{y}{m:02d}"] for y in range(1981, 2011)) / 30, 2)} for m in KHARIF}}
        for r in g.itertuples(index=False):
            w = seas.get(r.Crop_Year) or {}
            rows.append({**r._asdict(), **{k: w.get(k) for k in ("Kharif_Rain_mm", "Kharif_Tmean_C", "Annual_Rain_mm")}})
    out = pd.DataFrame(rows)
    PROC.mkdir(exist_ok=True)
    out.to_csv(OUT, index=False)
    NORMALS.write_text(json.dumps(normals, indent=1))
    print("rows", len(out), "with weather", int(out["Kharif_Rain_mm"].notna().sum()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--geocode-only", action="store_true")
    main(ap.parse_args().geocode_only)
