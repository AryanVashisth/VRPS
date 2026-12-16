"""Build the SYNTHETIC millet NPK dataset (millet-npk-synthetic-v1). No model is trained here.

    python3 src/build_millet_npk_dataset.py            # writes data/millet/synthetic/

Why synthetic: no public dataset pairs per-sample soil N, P, K (and pH, temperature, rainfall) with the
millet grown there (searched ICAR, IIMR, FAO and Kaggle on 5 Dec 2026; see data/millet/DATA_SOURCES.md).
Every row here is GENERATED from published values. A model trained on it learns those published values,
so its test accuracy means "agreement with the ICAR / Uttar Pradesh references", not accuracy on farms.

Where each column comes from (nothing is typed in this file; all values are read at run time):
- N, P, K (mg/kg, whole numbers like the Arduino probe): the verified Uttar Pradesh doses in
  up_npk_reference_v1.json, converted to mg/kg exactly as MILLETIQ does (MilletIQ._prepare), plus Gaussian
  sensor noise. A 0 kg/ha dose is "no target" in MILLETIQ, so that nutrient is drawn uniformly over the
  range the other references span plus the tolerance.
- pH, Temperature, Rainfall: each variety's optimum and absolute ranges in millet_consolidated_v1.csv
  (ICAR-IIMR + FAO ECOCROP, with page numbers). Values follow the suitability trapezoid: flat over the
  optimum, falling linearly to 0 at the absolute limits (rejection sampling).
- Humidity: no source gives per-variety humidity, so it is drawn from the SAME range for every crop
  and carries no information about the label.

Engineering choices (not from any source; stored in the metadata so they can be changed and re-run):
NOISE_SD_MG_KG, HUMIDITY_RANGE, ROWS_PER_CROP, TEST_SHARE, SEED.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.milletiq import REFERENCE, MilletIQ  # noqa: E402

DATASET_VERSION = "millet-npk-synthetic-v1"
OUT_DIR = ROOT / "data" / "millet" / "synthetic"
CSV_NAME = "millet_npk_synthetic_v1.csv"
META_NAME = "millet_npk_synthetic_v1.meta.json"

SEED = 42
ROWS_PER_CROP = 1000          # balanced classes; split evenly over a crop's verified profiles
TEST_SHARE = 0.20             # fixed, stratified by profile, so any later model uses the same test rows
NOISE_SD_MG_KG = 3.0          # = the "very close match" band of MILLETIQ (0.3 x tolerance 10 mg/kg)
HUMIDITY_RANGE = (30.0, 90.0)  # % RH, same for every crop (no per-crop source)

COLUMNS = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall", "crop", "profile_id",
           "n_target_mg_kg", "p_target_mg_kg", "k_target_mg_kg", "split", "sample_id"]
DECIMALS = {"pH": 2, "Temperature": 1, "Humidity": 1, "Rainfall": 0}


def trapezoid(x: float, a: float, b: float, c: float, d: float) -> float:
    """Suitability: 0 at a, rising to 1 at b, flat to c, falling to 0 at d (a<=b<=c<=d)."""
    if x < a or x > d:
        return 0.0
    if b <= x <= c:
        return 1.0
    if x < b:
        return (x - a) / (b - a) if b > a else 1.0
    return (d - x) / (d - c) if d > c else 1.0


def sample_trapezoid(rng: random.Random, a: float, b: float, c: float, d: float) -> float:
    while True:
        x = rng.uniform(a, d)
        if rng.random() <= trapezoid(x, a, b, c, d):
            return x


def load_inputs() -> tuple[list[dict], dict, float]:
    iq = MilletIQ()
    tol = float(iq.ref["matching"]["tolerance"])
    profiles = [p for p in iq.profiles if p["verification"] == "verified"]
    ranges = {}
    for p in profiles:
        v = iq.varieties[p["variety"]]
        ranges[p["variety"]] = {
            key: tuple(float(v[f"{key}_{edge}"]) for edge in ("abs_min", "opt_min", "opt_max", "abs_max"))
            for key in ("temp", "rain", "ph")
        }
    return profiles, ranges, tol


def build(seed: int = SEED, rows_per_crop: int = ROWS_PER_CROP) -> tuple[list[dict], dict]:
    rng = random.Random(seed)
    profiles, ranges, tol = load_inputs()

    # "no target" (0 dose) nutrients: uniform over 0 .. (largest target of that nutrient + tolerance)
    free_hi = {n: max((p["target_mg_kg"][n] or 0.0) for p in profiles) + tol for n in ("N", "P", "K")}

    by_crop: dict[str, list[dict]] = {}
    for p in profiles:
        by_crop.setdefault(p["variety"], []).append(p)

    rows: list[dict] = []
    for crop, profs in sorted(by_crop.items()):
        per = [rows_per_crop // len(profs)] * len(profs)
        per[0] += rows_per_crop - sum(per)
        for prof, n_rows in zip(profs, per):
            ids = list(range(n_rows))
            rng.shuffle(ids)
            test_ids = set(ids[: round(n_rows * TEST_SHARE)])
            r = ranges[crop]
            for i in range(n_rows):
                row = {}
                for n in ("N", "P", "K"):
                    t = prof["target_mg_kg"][n]
                    x = rng.gauss(t, NOISE_SD_MG_KG) if t is not None else rng.uniform(0.0, free_hi[n])
                    row[n] = max(0, round(x))
                row["pH"] = sample_trapezoid(rng, *r["ph"])
                row["Temperature"] = sample_trapezoid(rng, *r["temp"])
                row["Humidity"] = rng.uniform(*HUMIDITY_RANGE)
                row["Rainfall"] = sample_trapezoid(rng, *r["rain"])
                for k, dp in DECIMALS.items():
                    row[k] = round(row[k], dp) if dp else int(round(row[k]))
                t = prof["target_mg_kg"]
                row.update(crop=crop, profile_id=prof["id"],
                           n_target_mg_kg=t["N"] if t["N"] is not None else "",
                           p_target_mg_kg=t["P"] if t["P"] is not None else "",
                           k_target_mg_kg=t["K"] if t["K"] is not None else "",
                           split="test" if i in test_ids else "train")
                rows.append(row)

    rng.shuffle(rows)
    for k, row in enumerate(rows):
        row["sample_id"] = f"MNS_{k:05d}"

    meta = {
        "dataset": DATASET_VERSION,
        "synthetic": True,
        "warning": ("Generated from published reference values, not field observations. A model trained on it "
                    "measures agreement with the ICAR / Uttar Pradesh references, not accuracy on farms."),
        "seed": seed,
        "rows": len(rows),
        "rows_per_crop": rows_per_crop,
        "test_share": TEST_SHARE,
        "noise_sd_mg_kg": NOISE_SD_MG_KG,
        "humidity_range_pct": list(HUMIDITY_RANGE),
        "no_target_uniform_upper_mg_kg": {n: round(v, 2) for n, v in free_hi.items()},
        "tolerance_mg_kg": tol,
        "features": ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"],
        "label": "crop",
        "units": {"N": "mg/kg", "P": "mg/kg (elemental, assumed as in MILLETIQ)", "K": "mg/kg (elemental, assumed)",
                  "pH": "pH", "Temperature": "deg C", "Humidity": "% RH", "Rainfall": "mm per growing season"},
        "profiles": [{"id": p["id"], "crop": p["variety"], "condition": p["condition"],
                      "dose_kg_ha": {"N": p["N"], "P2O5": p["P2O5"], "K2O": p["K2O"]},
                      "target_mg_kg": p["target_mg_kg"], "source": p["source"],
                      "location_in_source": p["location_in_source"]} for p in profiles],
        "environment_ranges_abs_min_opt_min_opt_max_abs_max": ranges,
        "inputs_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in {
            "up_npk_reference_v1.json": REFERENCE,
            "millet_consolidated_v1.csv": ROOT / "data" / "millet" / "millet_consolidated_v1.csv"}.items()},
    }
    return rows, meta


def summarise(rows: list[dict]) -> dict:
    out: dict = {}
    for crop in sorted({r["crop"] for r in rows}):
        sub = [r for r in rows if r["crop"] == crop]
        out[crop] = {"rows": len(sub),
                     "train": sum(r["split"] == "train" for r in sub),
                     "test": sum(r["split"] == "test" for r in sub),
                     "profiles": {p: sum(r["profile_id"] == p for r in sub) for p in sorted({r["profile_id"] for r in sub})}}
        for f in ("N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"):
            vals = sorted(r[f] for r in sub)
            out[crop][f] = {"min": vals[0], "median": vals[len(vals) // 2], "max": vals[-1]}
    return out


def milletiq_agreement(rows: list[dict]) -> dict:
    """How often the MILLETIQ rule engine names the row's crop on the TEST rows (a reference figure for a
    later model; no training). Rainfall is passed as the seasonal rainfall."""
    iq = MilletIQ()
    test = [r for r in rows if r["split"] == "test"]
    pairs: dict[str, int] = {}
    hits = 0
    for r in test:
        out = iq.recommend({k: float(r[k]) for k in ("N", "P", "K", "pH", "Temperature", "Humidity")},
                           seasonal_rainfall=float(r["Rainfall"]))
        pred = out.get("recommended") or "none"
        hits += pred == r["crop"]
        key = f"{r['crop']} -> {pred}"
        pairs[key] = pairs.get(key, 0) + 1
    return {"engine": MilletIQ.__module__, "test_rows": len(test), "agree": hits,
            "agreement": round(hits / len(test), 4), "actual_to_predicted": dict(sorted(pairs.items()))}


def main() -> None:
    rows, meta = build()
    meta["summary"] = summarise(rows)
    meta["milletiq_rule_agreement_test"] = milletiq_agreement(rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / CSV_NAME, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    meta["csv_sha256"] = hashlib.sha256((OUT_DIR / CSV_NAME).read_bytes()).hexdigest()
    (OUT_DIR / META_NAME).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} rows -> {OUT_DIR / CSV_NAME}")
    for crop, s in meta["summary"].items():
        print(f"  {crop}: {s['rows']} rows ({s['train']} train / {s['test']} test) {s['profiles']}")
    a = meta["milletiq_rule_agreement_test"]
    print(f"  MILLETIQ rules agree with the label on {a['agree']}/{a['test_rows']} test rows ({a['agreement']:.1%})")


if __name__ == "__main__":
    main()
