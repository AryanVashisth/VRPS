"""Module 3 must train on dataset rows only: no rows generated from published ranges.

Run from the pilot folder:
    python -m pytest tests/test_module3_real_data.py -v
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
M3 = PILOT / "module_03_crop_recommendation"


def test_training_rows_are_all_from_the_dataset():
    from module_03_crop_recommendation.src import train
    data = train.build_dataset()
    assert set(data["source"]) == {"crop_recommendation_v2_clean"}
    assert not data.get("sample_id", pd.Series(dtype=str)).astype(str).str.startswith("PUB_").any()


def test_legacy_copy_has_no_generated_rows():
    from module_03_crop_recommendation.src import train
    n = len(train.build_dataset())
    assert len(pd.read_csv(M3 / "data" / "millet_data.csv")) == n


def test_shipped_artifacts_say_no_synthetic_rows():
    schema = json.loads((M3 / "artifacts" / "schema.json").read_text(encoding="utf-8"))
    assert schema["train"].get("synthetic_rows_per_crop", 0) == 0
    manifest = json.loads((M3 / "artifacts" / "manifest.json").read_text(encoding="utf-8"))
    clean = pd.read_csv(M3 / "data" / "processed" / "crop_recommendation_v2_clean.csv")
    label = "label" if "label" in clean.columns else "crop"
    assert manifest["dataset_rows"] == int(clean[label].astype(str).str.endswith("_millet").sum())


def test_top3_accuracy_is_measured_on_unseen_raw_rows():
    schema = json.loads((M3 / "artifacts" / "schema.json").read_text(encoding="utf-8"))
    h = schema["metrics_holdout"]
    assert h["realworld_top1_accuracy_mean"] == h["realworld_accuracy_mean"]
    assert h["realworld_top1_accuracy_mean"] <= h["realworld_top2_accuracy_mean"] <= h["realworld_top3_accuracy_mean"] <= 1
    assert h["realworld_top3_accuracy_mean"] >= 0.99
