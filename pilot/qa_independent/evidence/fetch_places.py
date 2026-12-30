"""Freeze the inputs of the NEW external places (sources the project never used to build the model).

Fixed before any prediction was run (30 December 2026):
  inclusion  every district that sources S20-S23 name for a specific millet, unless the pair (district, millet) was
             already in the earlier suite. Entries that only say "millet products" name no millet and are left out.
  inputs     district headquarters; NASA POWER June-September normals; SoilGrids topsoil pH (0-5 cm); no N, P, K
  pass rule  a millet the source names is among the three the application shows to the farmer
Writes evidence/new_places.json. The harness only reads that frozen file.
"""
import json, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
MONTHS = {"JUN": 30, "JUL": 31, "AUG": 31, "SEP": 30}
F, K, L, B, X, P, R = ("finger_millet", "kodo_millet", "little_millet", "barnyard_millet", "foxtail_millet", "proso_millet", "pearl_millet")
H = "ICAR, Millets in the Indian Himalaya (2019)"
PLACES = [  # accepted millets, district, state, lat, lon, source, what the source says
 ([F], "Kullu", "Himachal Pradesh", 31.96, 77.11, "S20", f"{H} p.27: ragi is mainly grown in Kullu, Mandi, Kangra and Sirmour"),
 ([F], "Mandi", "Himachal Pradesh", 31.71, 76.93, "S20", f"{H} p.27: ragi is mainly grown in Kullu, Mandi, Kangra and Sirmour"),
 ([F], "Kangra", "Himachal Pradesh", 32.10, 76.27, "S20", f"{H} p.27: ragi is mainly grown in Kullu, Mandi, Kangra and Sirmour"),
 ([F], "Sirmaur", "Himachal Pradesh", 30.56, 77.30, "S20", f"{H} p.27: ragi is mainly grown in Kullu, Mandi, Kangra and Sirmour"),
 ([K], "Shimla", "Himachal Pradesh", 31.10, 77.17, "S20", f"{H} p.28: kodo is only grown in Simla district"),
 ([F], "Darjeeling", "West Bengal", 27.04, 88.26, "S20", f"{H} p.38: nearly 0.1 lakh ha under ragi"),
 ([X], "Cooch Behar", "West Bengal", 26.32, 89.45, "S20", f"{H} p.38: foxtail millet grown in limited areas"),
 ([X, P], "Doda", "Jammu and Kashmir", 33.15, 75.55, "S20", f"{H} p.24: foxtail and proso millet"),
 ([X, P], "Kishtwar", "Jammu and Kashmir", 33.31, 75.77, "S20", f"{H} p.24: foxtail and proso millet"),
 ([F], "Dang", "Gujarat", 20.76, 73.69, "S21", "ODOP list: Finger Millet (Ragi) based products"),
 ([K, L], "Balaghat", "Madhya Pradesh", 21.81, 80.19, "S21", "ODOP list: Kodo-Kutki"),
 ([K, L], "Sukma", "Chhattisgarh", 18.40, 81.66, "S21", "ODOP list: millet based products (Jowar, Kodo-kutki)"),
 ([F], "Nandurbar", "Maharashtra", 21.37, 74.24, "S21", "ODOP list: hill millet, finger millet"),
 ([F], "Thane", "Maharashtra", 19.22, 72.98, "S21", "ODOP list: hill millet / ragi"),
 ([R], "Bhind", "Madhya Pradesh", 26.56, 78.78, "S21", "ODOP list: Bajra"),
 ([F], "Almora", "Uttarakhand", 29.60, 79.66, "S22", "NITI Aayog 2023, table 6: 852 quintals of finger millet procured, Hawalbagh block"),
 ([L, B], "Kurnool", "Andhra Pradesh", 15.83, 78.04, "S22", "NITI Aayog 2023: little and barnyard millet from 150 acres under buyback"),
 ([F], "Gajapati", "Odisha", 18.78, 84.09, "S22", "NITI Aayog 2023: record procurement of 1,400 quintals of ragi in 2019"),
 ([F], "Koraput", "Odisha", 18.81, 82.71, "S23", "among the highest ragi procurement, kharif 2022-23"),
 ([F], "Rayagada", "Odisha", 19.17, 83.42, "S23", "among the highest ragi procurement, kharif 2022-23"),
 ([F], "Malkangiri", "Odisha", 18.35, 81.89, "S23", "among the highest ragi procurement, kharif 2022-23"),
 ([F], "Kalahandi", "Odisha", 19.91, 83.16, "S23", "among the highest ragi procurement, kharif 2022-23"),
 ([F], "Sundargarh", "Odisha", 22.12, 84.04, "S23", "among the highest ragi procurement, kharif 2022-23"),
]


def get(url, tries=3):
    err = None
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            err = e; time.sleep(1 + k)
    return {"error": repr(err)}


def climate(p):
    q = urllib.parse.urlencode({"latitude": p[3], "longitude": p[4], "parameters": "T2M,RH2M,PRECTOTCORR", "community": "AG", "format": "JSON"})
    j = get("https://power.larc.nasa.gov/api/temporal/climatology/point?" + q)
    if "error" in j:
        return j
    m, days = j["properties"]["parameter"], sum(MONTHS.values())
    tot = {k: sum(m[k][x] * d for x, d in MONTHS.items()) for k in m}
    return {"Temperature": round(tot["T2M"] / days, 1), "Humidity": round(tot["RH2M"] / days, 1), "Rainfall": round(tot["PRECTOTCORR"])}


def ph(p):
    """SoilGrids masks towns: step a few km out until the grid has a value."""
    for dy, dx in ((0, 0), (.08, 0), (0, .08), (-.08, 0), (0, -.08), (.15, .15)):
        j = get(f"https://rest.isric.org/soilgrids/v2.0/properties/query?lon={p[4]+dx:.3f}&lat={p[3]+dy:.3f}&property=phh2o&depth=0-5cm&value=mean", 2)
        try:
            v = j["properties"]["layers"][0]["depths"][0]["values"]["mean"]
        except (KeyError, IndexError):
            v = None
        if v:
            return {"pH": v / 10, "ph_point": [round(p[3] + dy, 3), round(p[4] + dx, 3)]}
    return {"pH": None, "ph_point": None}


if __name__ == "__main__":
    with ThreadPoolExecutor(8) as a, ThreadPoolExecutor(4) as b:
        c, h = a.map(climate, PLACES), b.map(ph, PLACES)
        out = [{"accepted": p[0], "district": p[1], "state": p[2], "lat": p[3], "lon": p[4], "source": p[5], "authority": p[6], **x, **y} for p, x, y in zip(PLACES, c, h)]
    (HERE / "new_places.json").write_text(json.dumps({"frozen": time.strftime("%Y-%m-%d %H:%M:%S"), "rule": __doc__, "places": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in out:
        print(r["district"], r.get("pH"), r.get("Temperature"), r.get("Humidity"), r.get("Rainfall"), r.get("error", ""))
