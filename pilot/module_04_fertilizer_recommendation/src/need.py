"""From a soil reading to what the crop needs, for Module 4.

The model picks the product from the crop's nutrient need. A soil test says what the soil already holds, which is
the opposite: feeding it in directly made v2.0 answer Urea exactly where the soil had the most nitrogen.
Rules and numbers are in artifacts/dose_table.json -> "soil_test" (the Android app reads the same file):
  1. rate N, P, K of the soil as Low, Medium or High (Soil Health Card limits, same as Module 1)
  2. crop's recommended dose +25% for a Low nutrient, -25% for a High one (ICAR)
  3. at sowing: half of the nitrogen, all phosphorus and potash. The other half of N is top-dressed as Urea.
"""
from __future__ import annotations

from typing import Dict, Tuple

try:
    from .dose import load_table
except ImportError:  # the dashboard loads these files by path, without a package
    from dose import load_table

NUTRIENTS = {"N": "N", "P": "P2O5", "K": "K2O"}  # soil test column -> fertilizer nutrient


def soil_level(nutrient: str, kg_per_ha: float) -> str:
    low, high = load_table()["soil_test"]["limits_kg_per_ha"][nutrient]
    return "Low" if kg_per_ha < low else ("Medium" if kg_per_ha < high else "High")


def need_from_soil(n: float, p: float, k: float, unit: str, crop: str) -> Tuple[Dict[str, float], Dict[str, str]]:
    """Need at sowing in kg/ha (N, P2O5, K2O) and the soil's levels, from a soil reading in `unit`."""
    table = load_table()
    rules = table["soil_test"]
    dose = table["crop_need_kg_per_ha"].get(str(crop).strip())
    if dose is None:
        raise ValueError(f"Unknown crop: {crop}")
    factor = rules["to_kg_per_ha"][unit]
    levels = {name: soil_level(name, value * factor) for name, value in (("N", n), ("P", p), ("K", k))}
    need = {NUTRIENTS[name]: dose[NUTRIENTS[name]] * rules["dose_factor"][level] for name, level in levels.items()}
    need["N"] *= rules["n_share_at_sowing"]
    return need, levels
