"""Dose calculator for Module 4: how much of the recommended fertilizer, when, and rough cost.

The model only names the product. The dose comes from fixed agronomy rules in
artifacts/dose_table.json (the Android app reads the same file):
  - The crop's dose is raised or lowered by the farmer's soil test (soil_levels). Without one, the usual dose is used.
  - Urea is dosed to meet the crop's N need and is split (half basal, half top dressing).
  - Every other product is dosed to meet the crop's P2O5 need and goes in at sowing.
  - Nitrogen and potash the product does not cover come as top-ups: Urea and MOP, with their own kg and cost.
  dose kg/ha = need kg/ha / (nutrient % / 100);  kg/acre = kg/ha x 0.4047.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, Mapping

_TABLE = Path(__file__).resolve().parents[1] / "artifacts" / "dose_table.json"
MAX_ACRES = 1000.0
GAP_SHARE = 0.9  # below this share of a nutrient's need, the rest is given as a top-up
SOIL_NUTRIENT = {"N": "N", "P2O5": "P", "K2O": "K"}  # fertilizer nutrient -> soil test column
AT_SOWING = {"when_en": "At sowing (basal)", "when_hi": "बुवाई के समय (बेसल)"}


@lru_cache(maxsize=1)
def load_table(path: str | None = None) -> dict:
    return json.loads(Path(path or _TABLE).read_text(encoding="utf-8"))


def crop_name(crop: object) -> str:
    """The table's name of a crop. Module 3's names (pearl_millet) work as well."""
    name = " ".join(str(crop).replace("_", " ").split()).title()
    if name not in load_table()["crop_need_kg_per_ha"]:
        raise ValueError(f"Unknown Crop Type: {crop} (use one of {list(load_table()['crop_need_kg_per_ha'])})")
    return name


def crop_need(crop: str, soil_levels: Mapping[str, str] | None = None) -> Dict[str, float]:
    """N, P2O5, K2O the crop needs in the season (kg/ha), adjusted to the soil test if there is one."""
    table, crop = load_table(), crop_name(crop)
    usual = table["crop_need_kg_per_ha"][crop]
    if soil_levels is None:
        return dict(usual)
    factor = table["soil_test"]["dose_factor"]
    if any(soil_levels.get(column) not in factor for column in "NPK"):
        raise ValueError(f"Soil levels must give N, P and K as one of {list(factor)}")
    need = {nutrient: usual[nutrient] * factor[soil_levels[column]] for nutrient, column in SOIL_NUTRIENT.items()}
    if not usual["K2O"] and soil_levels["K"] == "Low":
        need["K2O"] = table["k2o_when_soil_is_low"].get(crop, 0)
    return need


def _top_up(name: str, fert: dict, nutrient: str, missing: float, missing_at_sowing: float, acres: float, later: dict) -> dict:
    """The product `name` for the `missing` kg/ha of a nutrient: kg, when and cost."""
    per_acre = missing / (fert[nutrient] / 100.0) * load_table()["hectare_per_acre"]
    total_kg = max(1, round(per_acre * acres))
    first = round(total_kg * missing_at_sowing / missing)
    parts = [{**AT_SOWING, "kg": first}, {**later, "kg": total_kg - first}]
    return {
        "fertilizer": name,
        "name_en": fert.get("name_en", name),
        "name_hi": fert.get("name_hi", name),
        "grade": fert["grade"],
        "nutrient": nutrient,
        "kg_nutrient_per_ha": round(missing, 1),
        "kg_per_acre": round(per_acre),
        "total_kg": total_kg,
        "splits": [p for p in parts if p["kg"]],
        "bag_kg": fert["bag_kg"],
        "price_per_bag": fert["price_per_bag"],
        "cost_inr": _cost(per_acre * acres, fert),
    }


def _cost(kg: float, fert: dict) -> int:
    return max(round(kg / fert["bag_kg"] * fert["price_per_bag"] / 10) * 10, 10)


def calculate_dose(fertilizer: str, crop: str, area: float, unit: str = "acre",
                   soil_levels: Mapping[str, str] | None = None) -> Dict[str, object]:
    """soil_levels: {"N": "Low" | "Medium" | "High", "P": ..., "K": ...}, as FertilizerModel returns them."""
    table = load_table()
    fert = table["fertilizers"].get(fertilizer)
    if fert is None:
        raise ValueError(f"Unknown fertilizer: {fertilizer}")
    crop = crop_name(crop)
    need = crop_need(crop, soil_levels)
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
    days = table["top_dressing_days"].get(crop, table["top_dressing_days"]["default"])
    later = {"when_en": f"{days} days after sowing (top dressing)", "when_hi": f"बुवाई के {days} दिन बाद (टॉप ड्रेसिंग)"}
    if fert["split"]:
        first = round(total_kg / 2)
        splits = [{**AT_SOWING, "kg": first}, {**later, "kg": total_kg - first}]
        timing_en, timing_hi = timing["split_en"].format(days=days), timing["split_hi"].format(days=days)
    else:
        splits = [{**AT_SOWING, "kg": total_kg}]
        timing_en, timing_hi = timing["basal_en"], timing["basal_hi"]

    supplied = {k: kg_per_ha * fert[k] / 100.0 for k in ("N", "P2O5", "K2O")}
    gap = {k: round(supplied[k], 1) < GAP_SHARE * need[k] for k in supplied}
    top_ups = []
    if gap["N"]:
        at_sowing = max(0.0, need["N"] * table["soil_test"]["n_share_at_sowing"] - supplied["N"])
        top_ups.append(_top_up("Urea", table["fertilizers"]["Urea"], "N", need["N"] - supplied["N"], at_sowing, acres, later))
    if gap["K2O"]:
        missing = need["K2O"] - supplied["K2O"]
        top_ups.append(_top_up("MOP", table["top_up_fertilizers"]["MOP"], "K2O", missing, missing, acres, later))

    bag_kg, cost = fert["bag_kg"], _cost(total, fert)
    note = table["crop_notes"].get(crop, {})
    return {
        "fertilizer": fertilizer,
        "grade": fert["grade"],
        "crop": crop,
        "area": area,
        "unit": unit,
        "acres": round(acres, 3),
        "dose_by": by,
        "need_kg_per_ha": {k: round(v, 1) for k, v in need.items()},
        "soil_adjusted": soil_levels is not None,
        "supplies_kg_per_ha": {k: round(v, 1) for k, v in supplied.items()},
        "n_share_of_need": round(supplied["N"] / need["N"], 2) if need["N"] else None,
        "n_gap": gap["N"],
        "p_gap": gap["P2O5"],
        "k_gap": gap["K2O"],
        "top_ups": top_ups,
        "kg_per_acre": round(kg_per_acre),
        "total_kg": total_kg,
        "splits": splits,
        "timing_en": timing_en,
        "timing_hi": timing_hi,
        "crop_note_en": note.get("en", ""),
        "crop_note_hi": note.get("hi", ""),
        "bag_kg": bag_kg,
        "full_bags": total_kg // bag_kg,
        "extra_kg": total_kg % bag_kg,
        "price_per_bag": fert["price_per_bag"],
        "cost_inr": cost,
        "total_cost_inr": cost + sum(t["cost_inr"] for t in top_ups),
        "price_note_en": table["price_note_en"],
        "price_note_hi": table["price_note_hi"],
        "unit_note_en": units[unit].get("note_en", ""),
        "unit_note_hi": units[unit].get("note_hi", ""),
        "source": table["crop_need_source"],
    }


if __name__ == "__main__":
    print(json.dumps(calculate_dose("DAP", "Pearl Millet", 2, "acre"), indent=2, ensure_ascii=False))
