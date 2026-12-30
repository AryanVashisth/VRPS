"""Build the real-place rows for the crop model from public sources.

Output
- data/processed/real_places_v1.csv        training rows: one millet at one real place or district
- data/reference/real_test_places.csv      adds district and recorded millets to the 100 frozen test places

Sources (downloaded once into data/cache/, which git ignores)
- Official crop statistics 1997-2015: data/raw/apy_crop_production.csv (see data/reference/README.md)
- GBIF: places where a millet was collected or seen in India, https://www.gbif.org
- NASA POWER climatology 2001-2025: season (June-September) temperature, humidity, rainfall
- ISRIC SoilGrids 2.0: soil pH, 0-5 cm
- District outlines: https://github.com/geohacker/india (used only to join the sources, not stored)

No row is generated: every row is a recorded millet at a real location. Rows in a district or a weather
cell that holds one of the 100 test places are left out, so the test stays unseen. This includes districts whose
mean weather is taken from such a cell.

Statistics often say only "Small millets". There the millet is the one that the ICAR-IIMR manual lists for
that state and that GBIF records most around the district (see STATE_SMALL_MILLETS).

Run:  python scripts/build_real_places.py
"""
from __future__ import annotations

import difflib
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.path import Path as Polygon
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
STATS = ROOT / "data" / "raw" / "apy_crop_production.csv"
OUT = ROOT / "data" / "processed" / "real_places_v1.csv"
TEST = ROOT / "data" / "reference" / "real_test_places.csv"

SEASON = {"JUN": 30, "JUL": 31, "AUG": 31, "SEP": 30}  # kharif months and their days
MIN_AREA_HA = 500    # districts with less millet than this say little about what suits them
MIN_SHARE = 0.10     # a millet needs this share of the district's millet area to give a row

GBIF_TAXA = {"pearl_millet": 5828197, "finger_millet": 2705957, "foxtail_millet": 5289698, "kodo_millet": 2705610,
             "little_millet": 2705079, "barnyard_millet": 2702822, "proso_millet": 2705090}
SMALL = ["foxtail_millet", "little_millet", "kodo_millet", "barnyard_millet", "proso_millet"]
STAT_NAMES = {"Bajra": "pearl_millet", "Ragi": "finger_millet", "Korra": "foxtail_millet", "Samai": "little_millet",
              "Varagu": "kodo_millet", "Small millets": "small"}

# Small millets grown per state: ICAR-IIMR GAP manual (2025), chapters on each millet. States as named on the map.
_NORTH_EAST = ["Arunachal Pradesh", "Nagaland", "Meghalaya", "Assam", "Manipur", "Mizoram", "Tripura", "Sikkim"]
STATE_SMALL_MILLETS = {
    "Andhra Pradesh": ["foxtail_millet", "little_millet", "proso_millet"],
    "Karnataka": ["foxtail_millet", "little_millet"],
    "Tamil Nadu": ["little_millet", "kodo_millet", "barnyard_millet"],
    "Maharashtra": ["little_millet", "foxtail_millet", "barnyard_millet"],
    "Madhya Pradesh": ["kodo_millet", "little_millet"],
    "Chhattisgarh": ["kodo_millet", "little_millet"],
    "Orissa": ["little_millet"],
    "Jharkhand": ["little_millet"],
    "Gujarat": ["little_millet", "kodo_millet"],
    "Rajasthan": ["foxtail_millet", "kodo_millet"],
    "Uttar Pradesh": ["kodo_millet", "barnyard_millet", "proso_millet"],
    "Uttaranchal": ["barnyard_millet", "little_millet"],
    "Bihar": ["kodo_millet", "little_millet", "foxtail_millet", "barnyard_millet", "proso_millet"],
    "West Bengal": ["kodo_millet", "little_millet"],
    **{s: ["foxtail_millet"] for s in _NORTH_EAST},
}
# Names that differ between the statistics and the map
STATE_ALIAS = {"telangana": "andhrapradesh", "odisha": "orissa", "uttarakhand": "uttaranchal"}
DISTRICT_ALIAS = {"spsrnellore": "nellore", "kadapa": "cuddapah", "visakhapatanam": "vishakhapatnam",
                  "belagavi": "belgaum", "ballari": "bellary", "kalaburagi": "gulbarga", "vijayapura": "bijapur",
                  "shivamogga": "shimoga", "mysuru": "mysore", "tumakuru": "tumkur", "chikkamagaluru": "chikmagalur",
                  "davangere": "davanagere", "kaimurbhabua": "bhabua", "thenilgiris": "nilgiris",
                  "tuticorin": "thoothukudi", "khandwa": "eastnimar", "khargone": "westnimar", "sonepat": "sonipat",
                  "mewat": "gurgaon", "anantnag": "anantnagkashmirsouth"}


# ------------------------------------------------------------------ downloads
def _get(url: str, tries: int = 4) -> bytes:
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                return r.read()
        except Exception:  # noqa: BLE001 - network hiccup: wait and retry, then give up loudly
            if i == tries - 1:
                raise
            time.sleep(3)
    raise RuntimeError(url)


def _cached(name: str, make) -> bytes:
    path = CACHE / name
    if not path.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        print("downloading", name, flush=True)
        path.write_bytes(make())
    return path.read_bytes()


def gbif_records() -> pd.DataFrame:
    """Every georeferenced record of the 7 millets in India, without botanic-garden plants."""
    base = "https://api.gbif.org/v1/occurrence/search?country=IN&hasCoordinate=true&limit=300"

    def make() -> bytes:
        def page(job):
            crop, offset = job
            return crop, json.loads(_get(f"{base}&taxonKey={GBIF_TAXA[crop]}&offset={offset}"))["results"]

        counts = {c: json.loads(_get(f"{base}&taxonKey={k}&limit=0"))["count"] for c, k in GBIF_TAXA.items()}
        jobs = [(c, o) for c, n in counts.items() for o in range(0, n, 300)]
        rows = {}
        with ThreadPoolExecutor(5) as pool:
            for crop, results in pool.map(page, jobs):
                for r in results:
                    if r["basisOfRecord"] != "LIVING_SPECIMEN":
                        rows[(crop, r["key"])] = [crop, r["key"], r["decimalLatitude"], r["decimalLongitude"]]
        return json.dumps(sorted(rows.values(), key=lambda v: (v[0], v[1]))).encode()

    return pd.DataFrame(json.loads(_cached("gbif_india.json", make)), columns=["crop", "record", "latitude", "longitude"])


def season_grid() -> pd.DataFrame:
    """June-September mean temperature (degC), mean humidity (%) and total rainfall (mm) per NASA POWER cell."""
    def make() -> bytes:
        boxes = [(a, b, c, d) for a, b in ((6, 15.9), (16, 25.9), (26, 35.9)) for c, d in ((67, 76.9), (77, 86.9), (87, 97))]
        cells: dict[str, dict] = {}

        def one(job):
            par, (y0, y1, x0, x1) = job
            q = urllib.parse.urlencode({"latitude-min": y0, "latitude-max": y1, "longitude-min": x0, "longitude-max": x1,
                                        "parameters": par, "community": "AG", "format": "JSON"})
            return par, json.loads(_get(f"https://power.larc.nasa.gov/api/temporal/climatology/regional?{q}"))["features"]

        with ThreadPoolExecutor(4) as pool:
            for par, features in pool.map(one, [(p, b) for p in ("T2M", "RH2M", "PRECTOTCORR") for b in boxes]):
                for f in features:
                    x, y = f["geometry"]["coordinates"][:2]
                    months = f["properties"]["parameter"][par]
                    cells.setdefault(f"{y:.3f},{x:.3f}", {})[par] = [months[m] for m in SEASON]
        return json.dumps(cells).encode()

    days = np.array(list(SEASON.values()), float)
    rows = [(*map(float, k.split(",")), np.dot(v["T2M"], days) / days.sum(), np.dot(v["RH2M"], days) / days.sum(),
             np.dot(v["PRECTOTCORR"], days))
            for k, v in json.loads(_cached("nasa_power_season.json", make)).items() if len(v) == 3]
    return pd.DataFrame(rows, columns=["latitude", "longitude", "Temperature", "Humidity", "Rainfall"])


class PhMap:
    """SoilGrids pH (0-5 cm) on a 0.025 degree grid over India."""
    WEST, EAST, SOUTH, NORTH, N = 68.0, 97.5, 7.5, 37.0, 1180

    def __init__(self) -> None:
        crs = "http://www.opengis.net/def/crs/EPSG/0/4326"
        url = ("https://maps.isric.org/mapserv?map=%2Fmap%2Fphh2o.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage"
               "&COVERAGEID=phh2o_0-5cm_mean&FORMAT=GEOTIFF_INT16"
               f"&SUBSET=long({self.WEST},{self.EAST})&SUBSET=lat({self.SOUTH},{self.NORTH})"
               f"&SUBSETTINGCRS={crs}&OUTPUTCRS={crs}&SCALESIZE=long({self.N}),lat({self.N})")
        _cached("soilgrids_ph.tif", lambda: _get(url))
        self.grid = np.array(Image.open(CACHE / "soilgrids_ph.tif"), float) / 10  # the map stores pH x 10
        y, x = np.mgrid[0:self.N:4, 0:self.N:4]
        self.points = np.c_[self.WEST + (x.ravel() + .5) / self.N * 29.5, self.NORTH - (y.ravel() + .5) / self.N * 29.5]
        self.values = self.grid[y.ravel(), x.ravel()]

    def at(self, lat: float, lon: float) -> float:
        y, x = int((self.NORTH - lat) / 29.5 * self.N), int((lon - self.WEST) / 29.5 * self.N)
        if not (1 <= y < self.N - 1 and 1 <= x < self.N - 1):
            return np.nan
        near = self.grid[y - 1:y + 2, x - 1:x + 2]
        return float(near[near > 0].mean()) if (near > 0).any() else np.nan

    def over(self, polygons: list[Polygon], box: tuple) -> float:
        west, east, south, north = box
        p = self.points
        s = (p[:, 0] >= west) & (p[:, 0] <= east) & (p[:, 1] >= south) & (p[:, 1] <= north) & (self.values > 0)
        if not s.any():
            return np.nan
        inside = np.any([q.contains_points(p[s]) for q in polygons], axis=0)
        return float(self.values[s][inside].mean() if inside.any() else self.values[s].mean())


# ------------------------------------------------------------------ districts
def _norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


class Districts:
    def __init__(self, weather: pd.DataFrame, ph: PhMap) -> None:
        raw = _cached("india_districts.geojson", lambda: _get(
            "https://raw.githubusercontent.com/geohacker/india/master/district/india_district.geojson"))
        cell_xy = weather[["longitude", "latitude"]].to_numpy()
        self.rows, self.names = [], {}
        for i, f in enumerate(json.loads(raw)["features"]):
            g, prop = f["geometry"], f["properties"]
            rings = [np.array(p[0])[:, :2] for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]])]
            polygons = [Polygon(r) for r in rings]
            every = np.vstack(rings)
            box = (every[:, 0].min(), every[:, 0].max(), every[:, 1].min(), every[:, 1].max())
            lon, lat = self._centre(max(rings, key=lambda r: np.ptp(r[:, 0]) * np.ptp(r[:, 1])))
            inside = np.any([p.contains_points(cell_xy) for p in polygons], axis=0)
            if not inside.any():  # small district: use the nearest weather cell
                inside = np.arange(len(cell_xy)) == ((cell_xy - [lon, lat]) ** 2).sum(axis=1).argmin()
            self.rows.append({"district_id": i, "state": prop["NAME_1"], "district": prop["NAME_2"], "latitude": lat,
                              "longitude": lon, "polygons": polygons, "box": box, "cells": set(np.flatnonzero(inside)), "pH": ph.over(polygons, box),
                              **weather.loc[inside, ["Temperature", "Humidity", "Rainfall"]].mean().to_dict()})
            alternatives = (prop.get("VARNAME_2") or "").split("|")
            for name in [prop["NAME_2"], *alternatives]:
                if name:
                    self.names.setdefault(_norm(prop["NAME_1"]), {})[_norm(name)] = i

    @staticmethod
    def _centre(ring: np.ndarray) -> tuple[float, float]:
        x, y = ring[:, 0], ring[:, 1]
        a = x[:-1] * y[1:] - x[1:] * y[:-1]
        return ((x[:-1] + x[1:]) * a).sum() / (3 * a.sum()), ((y[:-1] + y[1:]) * a).sum() / (3 * a.sum())

    def at(self, lat: float, lon: float) -> int:
        for d in self.rows:
            w, e, s, n = d["box"]
            if w <= lon <= e and s <= lat <= n and any(p.contains_point((lon, lat)) for p in d["polygons"]):
                return d["district_id"]
        return -1

    def by_name(self, state: str, district: str) -> int:
        names = self.names.get(STATE_ALIAS.get(_norm(state), _norm(state)), {})
        key = DISTRICT_ALIAS.get(_norm(district), _norm(district))
        if key not in names:
            key = next(iter(difflib.get_close_matches(key, list(names), 1, 0.8)), None)
        return names.get(key, -1)


def official_areas(districts: Districts) -> pd.DataFrame:
    """Mean yearly area (ha) per district and millet name used in the statistics."""
    if not STATS.is_file():
        raise FileNotFoundError(f"Missing {STATS}; see data/reference/README.md for the source")
    t = pd.read_csv(STATS)
    t = t[t["Crop"].isin(STAT_NAMES) & (t["Area"] > 0)]
    key = ["State_Name", "District_Name"]
    years = t.groupby(key)["Crop_Year"].nunique()
    area = t.assign(millet=t["Crop"].map(STAT_NAMES)).groupby([*key, "millet"])["Area"].sum().unstack(fill_value=0)
    area = area.div(years, axis=0)
    area.index = [districts.by_name(s, d.strip()) for s, d in area.index]
    lost = int((area.index < 0).sum())
    print(f"official statistics: {len(area)} districts with millets, {lost} not found on the map")
    return area[area.index >= 0].groupby(level=0).sum()


def _km(lat, lon, lats, lons):
    a, b, la, lo = map(np.radians, (lat, lon, lats, lons))
    h = np.sin((la - a) / 2) ** 2 + np.cos(la) * np.cos(a) * np.sin((lo - b) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(h))


def name_small_millet(d: dict, area: pd.Series, records: pd.DataFrame) -> str | None:
    """Which small millet a district grows when the statistics only say "Small millets"."""
    allowed = STATE_SMALL_MILLETS.get(d["state"], SMALL)
    named = area.reindex([c for c in SMALL if c in area.index and c in allowed]).dropna()
    if len(named) and named.max() >= 0.3 * area.reindex(["small", *SMALL]).fillna(0).sum() and named.max() > 0:
        return str(named.idxmax())
    near = np.exp(-(_km(d["latitude"], d["longitude"], records["latitude"], records["longitude"]) / 120) ** 2)
    near = near / np.sqrt(records["crop"].map(records["crop"].value_counts()))  # some millets were collected far more often
    score = near.groupby(records["crop"]).sum().reindex(allowed).fillna(0)
    return str(score.idxmax()) if len(score) else None


# ------------------------------------------------------------------ build
def build() -> tuple[pd.DataFrame, pd.DataFrame]:
    weather, ph = season_grid(), PhMap()
    districts = Districts(weather, ph)
    area = official_areas(districts)
    cell_xy = weather[["latitude", "longitude"]].to_numpy()
    cell_of = lambda la, lo: int(((cell_xy - [la, lo]) ** 2).sum(axis=1).argmin())  # noqa: E731

    gbif = gbif_records()
    where = {k: districts.at(*k) for k in {(a, b) for a, b in zip(gbif["latitude"], gbif["longitude"])}}
    gbif["district_id"] = [where[k] for k in zip(gbif["latitude"], gbif["longitude"])]

    test = pd.read_csv(TEST)
    test["district_id"] = [districts.at(a, b) for a, b in zip(test["latitude"], test["longitude"])]
    held_districts = set(test["district_id"]) - {-1}
    held_cells = set()
    for a, b in zip(test["latitude"], test["longitude"]):  # a place halfway between two cells holds out both
        distance = ((cell_xy - [a, b]) ** 2).sum(axis=1)
        held_cells |= set(np.flatnonzero(distance <= distance.min() + 1e-9))

    # one GBIF row per millet and 0.1 degree square, outside the held-out districts and weather cells
    places = gbif.assign(sq=[(round(a, 1), round(b, 1)) for a, b in zip(gbif["latitude"], gbif["longitude"])])
    places = places.drop_duplicates(["crop", "sq"])
    rows = []
    for r in places.itertuples():
        cell, soil = cell_of(r.latitude, r.longitude), ph.at(r.latitude, r.longitude)
        if r.district_id in held_districts or cell in held_cells or np.isnan(soil):
            continue
        d = districts.rows[r.district_id] if r.district_id >= 0 else {"state": "", "district": ""}
        rows.append({"source": "gbif", "record": r.record, "crop": r.crop, "weight": 1.0, "main_group": "",
                     "district_id": r.district_id, "state": d["state"], "district": d["district"],
                     "latitude": r.latitude, "longitude": r.longitude, "pH": soil,
                     **weather.loc[cell, ["Temperature", "Humidity", "Rainfall"]].to_dict()})

    # one row per millet with a real share of a district's millet area
    # outside the held-out districts and weather cells as well
    small_records = places[places["crop"].isin(SMALL) & ~places["record"].isin(test["record"])]
    for i, a in area.iterrows():
        d, total = districts.rows[i], a.sum()
        if total < MIN_AREA_HA or np.isnan(d["pH"]) or i in held_districts or d["cells"] & held_cells:
            continue
        share = {"pearl_millet": a.get("pearl_millet", 0) / total, "finger_millet": a.get("finger_millet", 0) / total}
        share["small"] = 1 - sum(share.values())
        group = max(share, key=share.get).replace("_millet", "")
        for name, s in share.items():
            crop = name_small_millet(d, a, small_records) if name == "small" else name
            if s >= MIN_SHARE and crop:
                rows.append({"source": "government", "record": f"{d['state']}/{d['district']}", "crop": crop,
                             "weight": round(s, 3), "main_group": group,
                             **{k: d[k] for k in ("district_id", "state", "district", "latitude", "longitude", "pH",
                                                  "Temperature", "Humidity", "Rainfall")}})
    train = pd.DataFrame(rows).round({"latitude": 3, "longitude": 3, "pH": 2, "Temperature": 2, "Humidity": 2, "Rainfall": 1})

    # what is known to grow in each test district
    by_district = gbif[gbif["district_id"] >= 0].groupby("district_id")["crop"].agg(set)
    for j, r in test.iterrows():
        i = r["district_id"]
        d = districts.rows[i] if i >= 0 else {"state": "", "district": ""}
        a = area.loc[i] if i in area.index else pd.Series(dtype=float)
        named = {r["recorded_crop"]} | {c for c in GBIF_TAXA if a.get(c, 0) > 0} | set(by_district.get(i, set()))
        listed = set(STATE_SMALL_MILLETS.get(d["state"], [])) if a.get("small", 0) > 0 else set()
        groups = pd.Series({"pearl": a.get("pearl_millet", 0), "finger": a.get("finger_millet", 0),
                            "small": a.reindex(["small", *SMALL]).fillna(0).sum()})
        test.loc[j, ["state", "district"]] = [d["state"], d["district"]]
        test.loc[j, "named_records"] = ";".join(sorted(named))
        test.loc[j, "grown_here"] = ";".join(sorted(named | listed))
        test.loc[j, "main_group"] = groups.idxmax() if groups.sum() >= MIN_AREA_HA else ""
    return train, test


def main() -> None:
    train, test = build()
    train.to_csv(OUT, index=False)
    test.to_csv(TEST, index=False)
    print(pd.crosstab(train["crop"], train["source"]))
    print(f"{len(train)} training rows -> {OUT}\n{len(test)} test places -> {TEST}")


if __name__ == "__main__":
    main()
