"""On-device-style inference for Module 2 soil moisture (4-hour ahead).

Inputs are checked before the model runs:
- Errors (ValueError, no prediction): missing or non-numeric value, NaN/inf,
  moisture outside 0-1 (e.g. 22 sent as percent), negative std, all readings 0.
- Warnings (prediction runs, confidence "low"): values outside the training
  range, deltas that do not match the lags, unusually large 4 h swing.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Mapping, Tuple

import numpy as np
import onnxruntime as ort

_ART = Path(__file__).resolve().parents[1] / "artifacts"

# Features that are a moisture reading (volumetric water content fraction, 0-1).
LEVEL_FEATURES = ("lag_0", "lag_1", "lag_4", "lag_16", "lag_96", "mean_last_4h")
DELTA_FEATURES = {"delta_1": "lag_1", "delta_4": "lag_4"}  # delta_n = lag_0 - lag_n

# Ranges seen in the v1 training split (Zenodo port 1, before 2022-08-12 05:00).
TRAIN_LEVEL_RANGE = (0.142, 0.327)
TRAIN_STD_MAX = 0.055
TRAIN_DELTA_RANGE = {"delta_1": (-0.003, 0.099), "delta_4": (-0.011, 0.167)}
DELTA_TOL = 0.0015      # rounding slack when checking delta_n against lag_0 - lag_n
MAX_STD = 0.6           # std of values in 0-1 cannot exceed ~0.52 for 16 samples


def validate_features(features: Mapping[str, object], feature_order: List[str]) -> Tuple[Dict[str, float], List[str]]:
    """Return (clean float features, warnings). Raise ValueError on input that must not be used."""
    missing = [f for f in feature_order if f not in features]
    if missing:
        raise ValueError(f"Missing features: {missing}")

    clean: Dict[str, float] = {}
    errors: List[str] = []
    for name in feature_order:
        raw = features[name]
        if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
            errors.append(f"{name}: no value")
            continue
        try:
            val = float(raw)
        except (TypeError, ValueError):
            errors.append(f"{name}: not a number ({raw!r})")
            continue
        if not math.isfinite(val):
            errors.append(f"{name}: {val} (sensor read failed?)")
            continue
        clean[name] = val

    for name in LEVEL_FEATURES:
        v = clean.get(name)
        if v is None:
            continue
        if 1 < v <= 100:
            errors.append(f"{name}={v:g} looks like percent; send a 0-1 fraction ({v / 100:g})")
        elif not 0 <= v <= 1:
            errors.append(f"{name}={v:g} outside 0-1 (volumetric water content fraction)")
    std = clean.get("std_last_4h")
    if std is not None and not 0 <= std <= MAX_STD:
        errors.append(f"std_last_4h={std:g} must be between 0 and {MAX_STD}")
    for name in DELTA_FEATURES:
        v = clean.get(name)
        if v is not None and not -1 <= v <= 1:
            errors.append(f"{name}={v:g} outside -1..1 (looks like percent points?)")
    levels = [clean[n] for n in LEVEL_FEATURES if n in clean]
    if levels and len(levels) == len(LEVEL_FEATURES) and all(v == 0 for v in levels):
        errors.append("all moisture readings are 0 (sensor disconnected?)")
    if errors:
        raise ValueError("Invalid input: " + "; ".join(errors))

    warnings: List[str] = []
    lo, hi = TRAIN_LEVEL_RANGE
    out = [f"{n}={clean[n]:g}" for n in LEVEL_FEATURES if not lo <= clean[n] <= hi]
    if out:
        warnings.append(f"outside training range {lo}-{hi}: {', '.join(out)}")
    for name, lag in DELTA_FEATURES.items():
        expect = clean["lag_0"] - clean[lag]
        if abs(clean[name] - expect) > DELTA_TOL:
            warnings.append(f"{name}={clean[name]:g} does not match lag_0 - {lag} = {expect:.4f}")
        dlo, dhi = TRAIN_DELTA_RANGE[name]
        if not dlo - DELTA_TOL <= clean[name] <= dhi + DELTA_TOL:
            warnings.append(f"{name}={clean[name]:g} outside training range {dlo}..{dhi}")
    if clean["std_last_4h"] > TRAIN_STD_MAX:
        warnings.append(f"std_last_4h={clean['std_last_4h']:g} larger than any 4 h swing in training ({TRAIN_STD_MAX})")
    return clean, warnings


class SoilMoistureModel:
    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text())
        self.feature_order = list(self.schema["feature_order"])
        self.session = ort.InferenceSession(
            str(art / self.schema["android"]["model_file"]),
            providers=["CPUExecutionProvider"],
        )
        self._input = self.session.get_inputs()[0].name

    def predict_one(self, features: Mapping[str, object]) -> Dict:
        clean, warnings = validate_features(features, self.feature_order)
        x = np.asarray([[clean[f] for f in self.feature_order]], dtype=np.float32)
        pred = float(np.asarray(self.session.run(None, {self._input: x})[0]).reshape(-1)[0])
        if not 0 <= pred <= 1:
            warnings.append(f"model output {pred:.4f} clipped to 0-1")
            pred = min(max(pred, 0.0), 1.0)
        persistence = clean["lag_0"]
        return {
            "water_content_4h": pred,
            "persistence_4h": persistence,
            "recommended": pred if self.schema.get("ship_model_beats_persistence") else persistence,
            "policy": self.schema.get("recommended_policy"),
            "input_ok": not warnings,
            "confidence": "low" if warnings else "normal",
            "warnings": warnings,
            "model_version": self.schema["version"],
        }


def demo() -> None:
    model = SoilMoistureModel()
    sample = {
        "lag_0": 0.22, "lag_1": 0.22, "lag_4": 0.221, "lag_16": 0.218, "lag_96": 0.210,
        "mean_last_4h": 0.220, "std_last_4h": 0.002, "delta_1": 0.0, "delta_4": -0.001,
    }
    print(json.dumps(model.predict_one(sample), indent=2))


if __name__ == "__main__":
    demo()
