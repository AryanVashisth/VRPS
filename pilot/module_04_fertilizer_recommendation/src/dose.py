"""Dose calculator for Module 4: how much of the recommended fertilizer, when, and rough cost.

The model only names the product. The dose comes from fixed agronomy rules in
artifacts/dose_table.json (the Android app reads the same file):
  - Urea is dosed to meet the crop's N need and is split (half basal, half top dressing).
  - Every other product is dosed to meet the crop's P2O5 need and goes in at sowing.
  dose kg/ha = need kg/ha / (nutrient % / 100);  kg/acre = kg/ha x 0.4047.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict

_TABLE = Path(__file__).resolve().parents[1] / "artifacts" / "dose_table.json"
MAX_ACRES = 1000.0
N_GAP_SHARE = 0.9  # below this share of the crop's N need, say that more N may be needed


@lru_cache(maxsize=1)
def load_table(path: str | None = None) -> dict:
    return json.loads(Path(path or _TABLE).read_text(encoding="utf-8"))


def calculate_dose(fertilizer: str, crop: str, area: float, unit: str = "acre") -> Dict[str, object]:
    table = load_table()
    fert = table["fertilizers"].get(fertilizer)
    if fert is None:
        raise ValueError(f"Unknown fertilizer: {fertilizer}")
    need = table["crop_need_kg_per_ha"].get(crop)
    if need is None:
        raise ValueError(f"Unknown crop: {crop}")
    units = table["area_units"]
    if unit not in units:
        raise ValueError(f"Unknown area unit: {unit} (use one of {sorted(units)})")
    area = float(area)
    acres = area * units[unit]["acres"]
    if not (0 < acres <= MAX_ACRES):
        raise ValueError(f"Field size must be more than 0 and at most {MAX_ACRES:g} acres")

    by = fert["dose_by"]
    kg_per_ha = need[by] / (fert[by] / 100.0)
    kg_per_acre = kg_per_ha * table["hectare_per_acre"]
    total = kg_per_acre * acres
    total_kg = max(1, round(total))

    timing = table["timing"]
    if fert["split"]:
        first = round(total_kg / 2)
        splits = [
            {"when_en": "At sowing (basal)", "when_hi": "बुवाई के समय (बेसल)", "kg": first},
            {"when_en": "25-30 days after sowing (top dressing)", "when_hi": "बुवाई के 25-30 दिन बाद (टॉप ड्रेसिंग)",
             "kg": total_kg - first},
        ]
        timing_en, timing_hi = timing["split_en"], timing["split_hi"]
    else:
        splits = [{"when_en": "At sowing (basal)", "when_hi": "बुवाई के समय (बेसल)", "kg": total_kg}]
        timing_en, timing_hi = timing["basal_en"], timing["basal_hi"]

    supplies = {k: round(kg_per_ha * fert[k] / 100.0, 1) for k in ("N", "P2O5", "K2O")}
    n_gap = fertilizer != "Urea" and need["N"] > 0 and supplies["N"] < N_GAP_SHARE * need["N"]

    bag_kg = fert["bag_kg"]
    cost = round(total / bag_kg * fert["price_per_bag"] / 10) * 10

    return {
        "fertilizer": fertilizer,
        "grade": fert["grade"],
        "crop": crop,
        "area": area,
        "unit": unit,
        "acres": round(acres, 3),
        "dose_by": by,
        "need_kg_per_ha": dict(need),
        "supplies_kg_per_ha": supplies,
        "n_share_of_need": round(supplies["N"] / need["N"], 2) if need["N"] else None,
        "n_gap": n_gap,
        "kg_per_acre": round(kg_per_acre),
        "total_kg": total_kg,
        "splits": splits,
        "timing_en": timing_en,
        "timing_hi": timing_hi,
        "bag_kg": bag_kg,
        "full_bags": total_kg // bag_kg,
        "extra_kg": total_kg % bag_kg,
        "price_per_bag": fert["price_per_bag"],
        "cost_inr": max(cost, 10),
        "price_note_en": table["price_note_en"],
        "price_note_hi": table["price_note_hi"],
        "unit_note_en": units[unit].get("note_en", ""),
        "unit_note_hi": units[unit].get("note_hi", ""),
        "source": table["crop_need_source"],
    }


if __name__ == "__main__":
    print(json.dumps(calculate_dose("DAP", "Pearl Millet", 2, "acre"), indent=2, ensure_ascii=False))
