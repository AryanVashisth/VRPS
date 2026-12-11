"""Copy the six ONNX models into the Android app and write test cases with the
outputs Python ONNX Runtime gives, so the phone can check it gets the same.

Run from the pilot folder before building the app:
    python mobile_test_android/tools/make_test_cases.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

PILOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PILOT))
ASSETS = PILOT / "mobile_test_android/app/src/main/assets"
SEED = 42

MODELS = {
    "m1.onnx": "module_01_soil_fertility/artifacts/soil_fertility_v1.onnx",
    "m2.onnx": "module_02_soil_moisture/artifacts/soil_moisture_4h_v1.onnx",
    "m3.onnx": "module_03_crop_recommendation/artifacts/crop_recommendation_v1.onnx",
    "m4.onnx": "module_04_fertilizer_recommendation/artifacts/model.onnx",
    "m5.onnx": "module_05_crop_yield/artifacts/model.onnx",
    "m6.onnx": "module_06_pearl_millet_disease/artifacts/disease_v3.onnx",
}


def labels(module: str) -> list[str]:
    raw = json.loads((PILOT / module / "artifacts/labels.json").read_text())
    return [raw[str(i)] for i in range(len(raw))]


def module_1() -> dict:
    from module_01_soil_fertility.src.infer import SoilFertilityModel

    m = SoilFertilityModel()
    d = pd.read_csv(PILOT / "module_01_soil_fertility/data/processed/soil_fertility_india_v1.csv")
    _, te = train_test_split(d, test_size=0.2, stratify=d["fertility"], random_state=SEED)
    cases = []
    for r in te.groupby("fertility").head(2).to_dict("records"):
        out = m.predict_one({k: r[k] for k in m.feature_order})
        cases.append({"input": [float(r[k]) for k in m.feature_order], "true": m.labels[r["fertility"]],
                      "expected_label": out["fertility"], "expected_probs": list(out["probabilities"].values())})
    return {"labels": labels("module_01_soil_fertility"), "cases": cases}


def module_2() -> dict:
    from module_02_soil_moisture.src.infer import SoilMoistureModel

    m = SoilMoistureModel()
    t = pd.read_csv(PILOT / "module_02_soil_moisture/data/processed/port1_4h_test_features.csv")
    cases = []
    for r in t.iloc[::1850].head(5).to_dict("records"):
        out = m.predict_one({f: r[f] for f in m.feature_order})
        cases.append({"input": [float(r[f]) for f in m.feature_order], "true": float(r["target"]),
                      "expected_value": out["water_content_4h"]})
    return {"feature_order": m.feature_order, "cases": cases}


def module_3() -> dict:
    from module_03_crop_recommendation.src.infer import CropRecommendationModel

    m = CropRecommendationModel()
    d = pd.read_csv(PILOT / "module_03_crop_recommendation/data/processed/crop_recommendation_v1.csv")
    _, te = train_test_split(d, test_size=0.2, stratify=d["crop"], random_state=SEED)
    cases = []
    for r in te[te["crop"].isin(["rice", "maize", "chickpea", "cotton", "coffee", "mango"])].groupby("crop").head(1).to_dict("records"):
        out = m.predict_one({f: r[f] for f in m.feature_order})
        probs = [out["probabilities"][m.labels[i]] for i in range(len(m.labels))]
        cases.append({"input": [float(r[f]) for f in m.feature_order], "true": r["crop"],
                      "expected_label": out["crop"], "expected_probs": probs})
    return {"labels": labels("module_03_crop_recommendation"), "cases": cases}


def module_4() -> dict:
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel
    from module_04_fertilizer_recommendation.src.train import load_clean

    m = FertilizerModel()
    df, _ = load_clean()
    cases = []
    for r in df.groupby("Fertilizer Name").head(1).to_dict("records"):
        feats = {**r, "Soil Type": r["Soil_Type"], "Crop Type": r["Crop_Type"]}
        out = m.predict_one(feats)
        cases.append({"input": {s["onnx_input"]: feats[s["name"]] for s in m.inputs}, "true": r["Fertilizer Name"],
                      "expected_label": out["fertilizer"], "expected_probs": list(out["probabilities"].values())})
    return {"labels": labels("module_04_fertilizer_recommendation"),
            "inputs": [{"onnx_input": s["onnx_input"], "dtype": s["dtype"]} for s in m.inputs], "cases": cases}


def module_5() -> dict:
    from module_05_crop_yield.src.infer import CropYieldModel
    from module_05_crop_yield.src.train import TRAIN_LAST_YEAR, load_clean

    m = CropYieldModel()
    df, _ = load_clean()
    te = df[df["Crop_Year"] > TRAIN_LAST_YEAR]
    rows = pd.concat([te[te["Crop"] == "Bajra"].head(2), te[te["Crop"] == "Rice"].head(2), te[te["Crop"] == "Wheat"].head(1)])
    keys = m.schema["numeric_features"] + m.schema["categorical_features"]
    cases = []
    for r in rows.to_dict("records"):
        f = {k: r[k] for k in keys}
        cases.append({"input": f, "true": float(r["Yield"]), "expected_value": m.predict_one(f)["yield_pred"]})
    unknown = {**cases[0]["input"], "Crop": "Unknown Crop"}  # app must map it to the unknown code
    cases.append({"input": unknown, "true": None, "expected_value": m.predict_one(unknown)["yield_pred"]})
    for c in cases:
        c["input"] = {k: (v if isinstance(v, str) else float(v)) for k, v in c["input"].items()}
    return {"numeric": m.schema["numeric_features"], "categorical": m.schema["categorical_features"],
            "maps": m.maps, "unknown_code": m.unknown, "cases": cases}


def module_6() -> dict:
    from module_06_pearl_millet_disease.src.infer import PearlMilletDiseaseModel

    m = PearlMilletDiseaseModel()
    demo = PILOT / "module_06_pearl_millet_disease/data/demo_images"
    (ASSETS / "images").mkdir(parents=True, exist_ok=True)
    cases, seen = [], set()
    for p in sorted(demo.glob("*")):
        cls = p.name.split("__")[0]
        if cls in seen:
            continue
        seen.add(cls)
        name = f"{cls}{p.suffix.lower()}"
        shutil.copy(p, ASSETS / "images" / name)
        out = m.predict_from_image(p)
        cases.append({"image": f"images/{name}", "true": cls, "expected_label": out["disease"],
                      "expected_probs": list(out["probabilities"].values())})
    return {"labels": labels("module_06_pearl_millet_disease"), "image_size": 224, "cases": cases}


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    for dst, src in MODELS.items():
        shutil.copy(PILOT / src, ASSETS / dst)
    cases = {"m1": module_1(), "m2": module_2(), "m3": module_3(), "m4": module_4(), "m5": module_5(), "m6": module_6()}
    (ASSETS / "test_cases.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    for k, v in cases.items():
        print(k, len(v["cases"]), "cases")
    print("assets ->", ASSETS)


if __name__ == "__main__":
    main()
