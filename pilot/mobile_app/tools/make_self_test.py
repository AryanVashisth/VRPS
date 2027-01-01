"""Write the app's self-test data: test inputs plus the answers Python ONNX Runtime gives.

Run from the pilot folder, then rebuild the app:
    python mobile_app/tools/make_self_test.py

Reuses the case builders in mobile_test_android/tools/make_test_cases.py.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

PILOT = Path(__file__).resolve().parents[2]
OUT = PILOT / "mobile_app/app/src/main/assets/selftest"

spec = importlib.util.spec_from_file_location("make_test_cases", PILOT / "mobile_test_android/tools/make_test_cases.py")
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)


def soil_and_dose() -> tuple[dict, dict]:
    """Module 4 as a farmer uses it: a soil reading, the product, and the dose. Every product with every crop."""
    from itertools import product

    from module_04_fertilizer_recommendation.src.dose import calculate_dose, load_table
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel

    model, table = FertilizerModel(), load_table()
    crops, soils = list(table["crop_need_kg_per_ha"]), list(product((200, 400, 700), (5, 15, 40), (100, 250, 500)))
    reading = []
    for i, soil in enumerate(soils):  # every kind of soil: low, medium or high N, P and K
        row = {"Temperature": 28.0, "Humidity": 60.0, "Moisture": 40.0, "Nitrogen": soil[0], "Phosphorous": soil[1],
               "Potassium": soil[2], "Soil Type": "Red", "Crop Type": crops[i % len(crops)], "npk_unit": "kg/ha"}
        out = model.predict_one(row)
        reading.append({"input": row, "levels": out["soil_levels"], "expected_label": out["fertilizer"],
                        "expected_probs": list(out["probabilities"].values())})
    fields = [(1.0, "acre"), (2.5, "acre"), (7.0, "bigha")]
    doses = []
    for i, (fertilizer, crop) in enumerate(product(table["fertilizers"], crops)):
        area, unit = fields[i % 3]
        levels = reading[i % len(reading)]["levels"] if i % 4 else None  # every fourth one without a soil test
        d = calculate_dose(fertilizer, crop, area, unit, levels)
        parts = [d, *d["top_ups"]]
        doses.append({"fertilizer": fertilizer, "crop": crop, "area": area, "unit": unit, "levels": levels,
                      "names": [p["fertilizer"] for p in parts], "kg": [[s["kg"] for s in p["splits"]] for p in parts],
                      "cost": [p["cost_inr"] for p in parts], "timing": d["timing_en"], "p_gap": d["p_gap"]})
    return {"labels": mt.labels("module_04_fertilizer_recommendation"), "cases": reading}, {"cases": doses}


def bad_inputs() -> dict:
    """Values that both the dashboard and the app must refuse: N, P, K, pH, temperature, humidity, rainfall."""
    good = [40.0, 20.0, 20.0, 7.5, 31.0, 50.0, 400.0]
    return {"cases": [{"input": good[:i] + [v] + good[i + 1:]} for i, v in
                      ((3, 75.0), (3, -1.0), (4, 95.0), (4, -60.0), (5, 150.0), (6, -100.0), (6, 50000.0))]}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mt.ASSETS = OUT  # module_6 copies its demo photos to ASSETS/images
    cases = {"m1": mt.module_1(), "m2": mt.module_2(), "m3": mt.module_3(),
             "m4": mt.module_4(), "m5": mt.module_5(), "m6": mt.module_6()}
    cases["m4_soil"], cases["dose"] = soil_and_dose()
    cases["m3_bad"] = bad_inputs()
    (OUT / "test_cases.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    print("self-test cases:", {k: len(v["cases"]) for k, v in cases.items()}, "->", OUT)


if __name__ == "__main__":
    main()
