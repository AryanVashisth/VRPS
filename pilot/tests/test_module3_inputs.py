"""Module 3 input checks: a value that cannot be true is refused, an unusual one is answered with a warning.

Run from the pilot folder:
    python -m pytest tests/test_module3_inputs.py -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT))
M3 = PILOT / "module_03_crop_recommendation"

from module_03_crop_recommendation.src.infer import CropRecommendationModel  # noqa: E402

FIELD = {"N": 40, "P": 20, "K": 20, "pH": 7.5, "Temperature": 31.0, "Humidity": 50.0, "Rainfall": 400.0}
NAN, INF = float("nan"), float("inf")


@pytest.fixture(scope="module")
def model():
    return CropRecommendationModel()


@pytest.mark.parametrize("name, value", [
    ("pH", -1), ("pH", 15), ("pH", 75), ("Humidity", -5), ("Humidity", 150), ("Temperature", -60), ("Temperature", 95),
    ("Rainfall", -100), ("Rainfall", 50000), ("Rainfall", INF), ("Temperature", NAN), ("pH", "NaN"), ("pH", "acidic"), ("N", INF)])
def test_impossible_value_is_refused_by_name(model, name, value):
    with pytest.raises(ValueError, match=name):
        model.predict_one({**FIELD, name: value})


def test_nothing_to_go_on_is_refused(model):
    with pytest.raises(ValueError, match="pH"):
        model.predict_one({**FIELD, "pH": None, "Temperature": None, "Humidity": None, "Rainfall": None})


def test_missing_value_is_answered_with_a_warning(model):
    out = model.predict_one({**FIELD, "Rainfall": None})
    assert out["crop"] and len(out["warnings"]) == len(out["warnings_hi"]) == 1 and "Rainfall" in out["warnings"][0]


@pytest.mark.parametrize("place", [
    {"pH": 8.2, "Temperature": 7.8, "Humidity": 47.0, "Rainfall": 106},     # Leh: cold desert
    {"pH": 5.1, "Temperature": 22.1, "Humidity": 91.1, "Rainfall": 1961},   # Sohra (Cherrapunji)
])
def test_place_where_millets_are_not_grown_is_flagged(model, place):
    assert model.predict_one({**FIELD, "N": None, "P": None, "K": None, **place})["warnings"]


@pytest.mark.parametrize("place", [
    {"pH": 7.9, "Temperature": 32.5, "Humidity": 52.6, "Rainfall": 257},    # Barmer: hot and dry, grows bajra
    {"pH": 6.5, "Temperature": 23.9, "Humidity": 77.8, "Rainfall": 432},    # Tumakuru: grows ragi
    FIELD])
def test_normal_field_has_no_warning(model, place):
    assert model.predict_one({**FIELD, **place})["warnings"] == []


def test_real_places_rarely_get_a_warning(model):
    rows = pd.read_csv(M3 / "data/reference/real_test_places.csv").to_dict("records")
    flagged = sum(bool(model.predict_one({f: r[f] for f in FIELD})["warnings"]) for r in rows)
    assert flagged <= 5, f"{flagged}/100"


def test_too_much_rain_counts_against_pearl_millet(model):
    """ICAR: 100-750 mm, no waterlogging. In the official statistics it leads in 5 of 77 districts above 1,000 mm."""
    for ph in (6.5, 7.0, 7.5):
        for t in (28, 30, 32):
            dry, wet = (model.predict_one({**FIELD, "N": None, "pH": ph, "Temperature": t, "Humidity": h, "Rainfall": r})
                        ["probabilities"]["pearl_millet"] for r, h in ((450, 58), (1600, 85)))
            assert dry > wet or dry < 0.05, (ph, t, dry, wet)


# ---------------------------------------------------------------- command line
def run(*args):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, "-m", "src.infer", *args], cwd=M3, capture_output=True, env=env, timeout=60)
    return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8", "replace")


FULL = [v for k, x in FIELD.items() for v in (f"--{k.lower()}", str(x))]


def test_command_line_output_can_be_saved_to_a_file():
    code, out, err = run(*FULL)
    assert code == 0, err
    assert json.loads(out)["crop_hi"] == "बाजरा"


def test_command_line_asks_for_the_missing_values():
    code, out, err = run("--n", "10", "--p", "5")
    assert code != 0 and "--rainfall" in err and not out


def test_command_line_without_values_says_it_is_an_example():
    code, out, err = run()
    assert code == 0 and "example" in err.lower() and json.loads(out)["crop"]
