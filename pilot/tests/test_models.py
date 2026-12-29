"""Accuracy and prediction tests for all six pilot modules.

Run from the pilot folder:
    python -m pytest tests -v

Accuracy floors sit a little below the measured numbers (see
MODEL_ACCURACY_REPORT.md), so a retrain that makes a model clearly worse fails.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import evaluate_models as ev  # noqa: E402

# ------------------------------------------------------------------ accuracy
FLOORS = {  # minimum accepted accuracy % on unseen data
    ev.eval_module_1: 94.0,  # v3 (kg/ha only, false N = 0 rows removed): 95.5%
    ev.eval_module_2: 95.0,
    ev.eval_module_3: 90.0,  # v3: 92.1%. v2.2 had 94%, but named a millet grown there at 58 of 100 real places (v3: 90)
    ev.eval_module_4: 99.0,
    ev.eval_module_5: 45.0,
    ev.eval_module_6: 93.0,  # v5 ConvNeXt-V2: 94.0% (v4 EfficientNet was 97.8%)
}


@pytest.mark.parametrize("fn", list(FLOORS), ids=lambda f: f.__name__)
def test_accuracy_floor(fn):
    r = fn()
    print(f"\n{r['module']}: {r['accuracy_pct']}% on {r['tested_on']}")
    assert r["accuracy_pct"] >= FLOORS[fn], f"{r['module']} accuracy {r['accuracy_pct']}% < {FLOORS[fn]}%"


def test_module_1_every_class_mostly_right():
    # Highly Fertile: only 63 rows in the data, 13 in the holdout (8 right); ~69% in cross-validation.
    small = {"Highly Fertile": 50}
    for name, acc in ev.eval_module_1()["per_class_accuracy_pct"].items():
        assert acc >= small.get(name, 90), f"{name}: {acc}%"


def test_module_2_close_to_persistence():
    r = ev.eval_module_2()
    # shipped ridge model must not be much worse than "tomorrow = today"
    assert r["mae"] <= r["persistence_baseline"]["mae"] * 1.3


def test_module_6_every_disease_mostly_right():
    # v5 test recall: Blast 91.0% (38 of 420 called Rust), Seedling blight 60.0%, Wilt 75.0%.
    # The small ragi classes rest on ~10 distinct photos per split, so their scores swing a lot.
    small = {"Blast": 88, "Mottle streak": 85, "Seedling blight": 50, "Wilt": 70}
    for name, acc in ev.eval_module_6()["per_class_accuracy_pct"].items():
        assert acc >= small.get(name, 95), f"{name}: {acc}%"


# --------------------------------------------------------------- predictions
def _check_probs(probs: dict, labels):
    assert set(probs) == set(labels)
    assert math.isclose(sum(probs.values()), 1.0, abs_tol=1e-3)


def test_module_1_prediction():
    from sklearn.model_selection import train_test_split

    from module_01_soil_fertility.src.infer import SoilFertilityModel

    m = SoilFertilityModel()
    data = pd.read_csv(PILOT / "module_01_soil_fertility/data/processed/soil_fertility_india_v1.csv")
    _, test = train_test_split(data, test_size=0.2, stratify=data["fertility"], random_state=ev.SEED)
    sample = test.groupby("fertility").sample(n=13, random_state=0)  # 13 = all Highly Fertile holdout rows
    right = 0
    for row in sample.to_dict("records"):
        out = m.predict_one({k: row[k] for k in ("N", "P", "K", "ph")})
        _check_probs(out["probabilities"], m.labels.values())
        assert out["confidence"] == max(out["probabilities"].values())
        right += out["fertility_id"] == row["fertility"]
    assert right / len(sample) >= 0.85


def test_module_1_lab_labelled_data():
    # the only source with lab-assigned labels; weaker than the rule-labelled sources
    r = ev.eval_module_1()["per_source_accuracy"]["public_soil_fertility_labeled"]
    assert r["accuracy_pct"] >= 82, r  # v3: 84.8% on 164 rows; ~87% in cross-validation


def test_module_2_prediction_and_validation():
    from module_02_soil_moisture.src.infer import SoilMoistureModel

    m = SoilMoistureModel()
    row = pd.read_csv(PILOT / "module_02_soil_moisture/data/processed/port1_4h_test_features.csv").iloc[0]
    out = m.predict_one({f: row[f] for f in m.feature_order})
    assert 0 <= out["water_content_4h"] <= 1
    assert abs(out["water_content_4h"] - row["target"]) <= 0.01
    with pytest.raises(ValueError):  # 22 sent as percent instead of 0.22
        m.predict_one({**{f: row[f] for f in m.feature_order}, "lag_0": 22})


@pytest.mark.parametrize("crop", ["pearl_millet", "finger_millet", "foxtail_millet", "proso_millet", "kodo_millet"])
def test_module_3_prediction(crop):
    from module_03_crop_recommendation.src.infer import CropRecommendationModel

    m = CropRecommendationModel()
    data = pd.read_csv(PILOT / "module_03_crop_recommendation/data/processed/crop_recommendation_v1.csv")
    # typical (median) conditions of the crop; single training rows can sit where crops overlap
    row = data.loc[data["crop"] == crop, m.feature_order].median()
    out = m.predict_one({f: row[f] for f in m.feature_order})
    _check_probs(out["probabilities"], m.labels.values())
    assert out["crop"] == crop
    assert len(out["top3"]) == 3


def test_module_4_prediction():
    from module_04_fertilizer_recommendation.src.infer import FertilizerModel
    from module_04_fertilizer_recommendation.src.train import load_clean

    m = FertilizerModel()
    df, _ = load_clean()
    for row in df.groupby("Fertilizer Name").head(1).to_dict("records"):
        out = m.predict_one({**row, "Soil Type": row["Soil_Type"], "Crop Type": row["Crop_Type"]})
        _check_probs(out["probabilities"], m.labels.values())
        assert out["fertilizer"] == row["Fertilizer Name"]


def test_module_5_prediction():
    from module_05_crop_yield.src.infer import CropYieldModel

    m = CropYieldModel()
    base = {"Crop_Year": 2018, "Area": 5000, "Annual_Rainfall": 900.0, "Season": "Kharif", "State": "Maharashtra"}
    bajra = m.predict_one({**base, "Crop": "Bajra"})["yield_pred"]
    assert 0 < bajra < 10  # pearl millet yields in this table are a few units per hectare
    unknown = m.predict_one({**base, "Crop": "Unknown Crop"})["yield_pred"]
    assert math.isfinite(unknown)


def test_module_6_demo_images():
    from module_06_pearl_millet_disease.src.infer import PearlMilletDiseaseModel

    m = PearlMilletDiseaseModel()
    images = sorted((PILOT / "module_06_pearl_millet_disease/data/demo_images").glob("*"))
    assert images
    alias = {"sclerospora graminicola": "downy mildew"}
    for p in images:
        out = m.predict_from_image(p)
        _check_probs(out["probabilities"], m.labels.values())
        true = p.name.split("__")[0].replace("_", " ").lower()
        assert out["disease"].lower() == alias.get(true, true), p.name
