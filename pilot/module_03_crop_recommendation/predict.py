"""MILLETIQ terminal recommendation: millets ranked by verified Uttar Pradesh NPK references."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.infer import CropRecommendationModel

FEATURES = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
DEFAULT_ART = Path(__file__).resolve().parent / "artifacts"


def get_feature_value(value, prompt, parser):
    if value is not None:
        return value
    try:
        return float(input(prompt))
    except ValueError:
        parser.error(f"{prompt.rstrip(': ')} must be a number.")


def main():
    parser = argparse.ArgumentParser(
        description="Recommend a millet from sensor NPK (mg/kg) using verified Uttar Pradesh references."
    )
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ART, help="Artifacts directory.")
    parser.add_argument("--n", type=float, help="Nitrogen, mg/kg (sensor)")
    parser.add_argument("--p", type=float, help="Phosphorus, mg/kg (sensor)")
    parser.add_argument("--k", type=float, help="Potassium, mg/kg (sensor)")
    parser.add_argument("--ph", type=float, help="Soil pH")
    parser.add_argument("--temperature", type=float, help="Temperature")
    parser.add_argument("--humidity", type=float, help="Humidity")
    parser.add_argument("--rainfall", type=float, help="Rainfall")
    # optional inputs (Uttar Pradesh is the only reference context: there is no state option)
    parser.add_argument("--seasonal-rainfall", type=float, help="Growing-season rainfall in mm")
    parser.add_argument("--soil-type", help="Soil type, e.g. 'sandy loam' (shown only)")
    cond = parser.add_mutually_exclusive_group()
    cond.add_argument("--irrigated", action="store_true", help="Compare irrigated references only")
    cond.add_argument("--rainfed", action="store_true", help="Compare rainfed references only")
    args = parser.parse_args()

    if not (args.artifacts / "schema.json").is_file():
        parser.error(f"Artifacts not found in {args.artifacts}. Run: python -m src.train")

    values = {
        "N": get_feature_value(args.n, "Nitrogen (N): ", parser),
        "P": get_feature_value(args.p, "Phosphorus (P): ", parser),
        "K": get_feature_value(args.k, "Potassium (K): ", parser),
        "pH": get_feature_value(args.ph, "Soil pH: ", parser),
        "Temperature": get_feature_value(args.temperature, "Temperature: ", parser),
        "Humidity": get_feature_value(args.humidity, "Humidity: ", parser),
        "Rainfall": get_feature_value(args.rainfall, "Rainfall: ", parser),
    }

    extra = {"Seasonal_Rainfall": args.seasonal_rainfall, "Soil_Type": args.soil_type,
             "Irrigated": True if args.irrigated else (False if args.rainfed else None)}
    values.update({k: v for k, v in extra.items() if v is not None})
    result = CropRecommendationModel(args.artifacts).predict_one(values)
    print_millet(result["millet"])


def print_millet(m):
    print("=== MILLETIQ recommendation (Uttar Pradesh references) ===")
    if not m.get("ok"):
        print(m.get("message"))
        return
    print(m["message"] + (" [WEAK MATCH]" if m["status"] == "weak_match" else ""))
    print(f"Best match: {m['recommended_name']}  match score {m['match_score']}  "
          f"(NPK similarity {m['npk_similarity']}, cultivation suitability {m['cultivation_suitability']}%)")
    print("Top 3:")
    for t in m["top3"]:
        unit = "" if m["units"].get("mode") == "direct" else " kg/ha"
        print(f"  {t['name']} [{t['condition']}, reference {t['reference']}{unit}]: match {t['match_score']}, "
              f"NPK {t['npk_similarity']}, cultivation {t['cultivation_suitability']}%")
    s = m["sensor"]
    print(f"Sensor NPK: N {s['N']:g}, P {s['P']:g}, K {s['K']:g} {s['unit']}   "
          f"tolerance ±{m['tolerance']['value']:g} {m['tolerance']['unit']}")
    print(f"Units: {m['units']['conversion']} ({m['units']['status']})")
    print("Why:")
    for line in m["explanation"]:
        print(f"  - {line}")
    print("Not ranked (no verified Uttar Pradesh NPK reference): "
          + ", ".join(u["name"] for u in m["unverified"]))
    for c in m["caveats"]:
        print(f"Note: {c}")


if __name__ == "__main__":
    main()
