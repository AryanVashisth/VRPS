"""On-device-style inference for Module 1 soil fertility.

Uses ONNX Runtime only (Android: onnxruntime-android). Preprocessing is inside the ONNX graph.

The model works in kg/ha (Soil Health Card unit). Pass "npk_unit": "mg/kg" with raw sensor
values and they are converted here, once. Do not convert before calling. Default: "kg/ha".
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

import numpy as np
import onnxruntime as ort

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"
NPK = ("N", "P", "K")

# Low below the first limit, High from the second (N, P, K in kg/ha): the limits behind the
# statuses printed on the Maharashtra Soil Health Cards in data/raw. Not used by the model.
LEVEL_LIMITS = {"N": (280, 560), "P": (10, 25), "K": (140, 336), "ph": (6.5, 7.5)}


def level(name: str, value: float) -> str | None:
    if math.isnan(value):
        return None
    low, high = LEVEL_LIMITS[name]
    if name == "ph":
        return "Acidic" if value < low else ("Alkaline" if value > high else "Neutral")
    return "Low" if value < low else ("Medium" if value < high else "High")


class SoilFertilityModel:
    """Pilot-ready soil fertility classifier."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text())
        self.labels = {int(k): v for k, v in json.loads((art / "labels.json").read_text()).items()}
        self.feature_order: List[str] = list(self.schema["feature_order"])
        self.npk_unit: str = self.schema["npk_units"]["model"]
        self.npk_factors: Dict[str, float] = self.schema["npk_units"]["to_model"]
        self.session = ort.InferenceSession(
            str(art / "soil_fertility_v1.onnx"),
            providers=["CPUExecutionProvider"],
        )
        self._input = self.session.get_inputs()[0].name

    def _vector(self, features: Mapping[str, Any]) -> np.ndarray:
        """One row in model units (N, P, K in kg/ha). Missing values stay NaN for the imputer."""
        missing = [f for f in self.feature_order if f not in features]
        if missing:
            raise KeyError(f"Missing features: {missing}")
        unit = features.get("npk_unit") or self.npk_unit
        if unit not in self.npk_factors:
            raise ValueError(f"Unknown npk_unit {unit!r}; use one of {list(self.npk_factors)}")
        vals = {f: float(features[f]) if features[f] is not None else math.nan for f in self.feature_order}
        if any(vals[f] < 0 for f in NPK):
            raise ValueError("N, P, K cannot be negative")
        if all(vals[f] == 0 for f in NPK):
            raise ValueError("N, P, K are all 0 (sensor disconnected?)")
        row = [vals[f] * self.npk_factors[unit] if f in NPK else vals[f] for f in self.feature_order]
        return np.asarray([row], dtype=np.float32)

    def predict_one(self, features: Mapping[str, Any]) -> Dict[str, Any]:
        x = self._vector(features)
        outs = self.session.run(None, {self._input: x})
        label = int(np.asarray(outs[0]).reshape(-1)[0])
        probs_raw = np.asarray(outs[1])
        if probs_raw.ndim == 2:
            probs = probs_raw[0]
        else:
            probs = probs_raw
        prob_map = {self.labels[i]: float(probs[i]) for i in range(len(self.labels))}
        return {
            "fertility_id": label,
            "fertility": self.labels[label],
            "confidence": float(max(prob_map.values())),
            "probabilities": prob_map,
            "npk_unit": features.get("npk_unit") or self.npk_unit,
            "npk_kg_ha": {f: None if math.isnan(v) else round(float(v), 2)
                          for f, v in zip(self.feature_order, x[0]) if f in NPK},
            "nutrients": {f: level(f, round(float(v), 4)) for f, v in zip(self.feature_order, x[0])},
            "model_version": self.schema["version"],
        }

    def predict_many(self, rows: Sequence[Mapping[str, Any]]) -> List[Dict]:
        return [self.predict_one(r) for r in rows]


def demo() -> None:
    model = SoilFertilityModel()
    # raw sensor reading in mg/kg = N 291, P 22, K 336 kg/ha
    sample = {"N": 130, "P": 10, "K": 150, "ph": 7.0, "npk_unit": "mg/kg"}
    print(json.dumps(model.predict_one(sample), indent=2))


if __name__ == "__main__":
    demo()
