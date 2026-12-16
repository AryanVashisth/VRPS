"""Tests for the synthetic millet NPK dataset builder.  Run: python3 -m pytest -q tests"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import build_millet_npk_dataset as b  # noqa: E402
from src.milletiq import MilletIQ  # noqa: E402

ROWS, META = b.build(rows_per_crop=300)


def test_reproducible_with_seed():
    again, _ = b.build(rows_per_crop=300)
    assert again == ROWS


def test_balanced_classes_from_verified_profiles_only():
    verified = {p["id"]: p["variety"] for p in MilletIQ().profiles}
    assert {r["profile_id"] for r in ROWS} == set(verified)
    for crop in set(verified.values()):
        assert sum(r["crop"] == crop for r in ROWS) == 300
    for r in ROWS:
        assert verified[r["profile_id"]] == r["crop"]


def test_targets_match_milletiq_conversion():
    targets = {p["id"]: p["target_mg_kg"] for p in MilletIQ().profiles}
    assert targets["pearl_millet_rainfed"] == {"N": 17.86, "P": 3.9, "K": 7.41}
    for r in ROWS:
        t = targets[r["profile_id"]]
        assert r["k_target_mg_kg"] == ("" if t["K"] is None else t["K"])


def test_environment_within_absolute_limits():
    _, ranges, _ = b.load_inputs()
    for r in ROWS:
        rg = ranges[r["crop"]]
        for col, key in (("pH", "ph"), ("Temperature", "temp"), ("Rainfall", "rain")):
            lo, _, _, hi = rg[key]
            assert lo - 0.5 <= r[col] <= hi + 0.5, (col, r)
        assert b.HUMIDITY_RANGE[0] <= r["Humidity"] <= b.HUMIDITY_RANGE[1]
        assert min(r["N"], r["P"], r["K"]) >= 0 and all(isinstance(r[n], int) for n in "NPK")


def test_split_is_stratified_by_profile():
    for pid in {r["profile_id"] for r in ROWS}:
        sub = [r for r in ROWS if r["profile_id"] == pid]
        share = sum(r["split"] == "test" for r in sub) / len(sub)
        assert abs(share - b.TEST_SHARE) < 0.01


def test_metadata_marks_dataset_synthetic():
    assert META["synthetic"] is True and "not field observations" in META["warning"]
    assert META["features"] == ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]


def test_written_file_matches_columns():
    path = b.OUT_DIR / b.CSV_NAME
    if path.exists():
        with open(path, newline="") as fh:
            assert next(csv.reader(fh)) == b.COLUMNS
