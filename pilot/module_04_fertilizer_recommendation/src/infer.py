"""On-device-style inference for Module 4 fertilizer recommendation (ONNX Runtime only).

Nitrogen, Phosphorous and Potassium can be given in three ways; say which with "npk_unit":
  "need"   what the crop needs, N-P2O5-K2O in kg/ha (default, and what the model was trained on)
  "kg/ha"  a Soil Health Card reading
  "mg/kg"  an NPK sensor reading
Soil readings are turned into the crop's need first (src/need.py).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, Mapping

import numpy as np
import onnxruntime as ort

try:
    from .dose import crop_name, load_table
    from .need import need_from_soil
except ImportError:  # the dashboard loads this file by its path, without a package
    from dose import crop_name, load_table
    from need import need_from_soil

NPK = ("Nitrogen", "Phosphorous", "Potassium")
_ART = Path(__file__).resolve().parents[1] / "artifacts"


def _number(name: str, value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} is not a number: {value!r}") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} is not a number: {value!r}")
    return number


class FertilizerModel:
    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text())
        self.labels = {int(k): v for k, v in json.loads((art / "labels.json").read_text()).items()}
        self.inputs = self.schema["inputs"]
        self.npk_unit = self.schema["npk_units"]["model"]
        self.npk_units = list(self.schema["npk_units"]["to_model"])
        self.session = ort.InferenceSession(
            str(art / self.schema["android"]["model_file"]), providers=["CPUExecutionProvider"]
        )

    def _need(self, features: Mapping[str, object], unit: str) -> tuple:
        """N, P2O5, K2O the crop needs, plus the soil's levels if the values are a soil reading."""
        if unit not in self.npk_units:
            raise ValueError(f"Unknown npk_unit {unit!r}; use one of {self.npk_units}")
        missing = [f for f in NPK if features.get(f) is None]
        if missing:
            raise ValueError(f"No value for {', '.join(missing)}")
        n, p, k = (_number(f, features[f]) for f in NPK)
        if min(n, p, k) < 0:
            raise ValueError("N, P, K cannot be negative")
        if max(n, p, k) == 0:
            raise ValueError("N, P, K are all 0 (sensor disconnected?)")
        if unit != self.npk_unit:
            return need_from_soil(n, p, k, unit, features["Crop Type"])
        largest = load_table()["soil_test"]["largest_need_kg_per_ha"]
        if n > largest["N"] or p > largest["P2O5"] or k > largest["K2O"]:
            raise ValueError("These N, P, K values are too high for a crop's need and look like a soil test. "
                             "Choose the unit of your soil reading: kg/ha (Soil Health Card) or mg/kg (sensor).")
        return {"N": n, "P2O5": p, "K2O": k}, None

    def _check(self, features: Mapping[str, object]) -> Dict[str, object]:
        """Inputs the model does not use may be empty, but a value that cannot be true is an error, not an answer."""
        out = dict(features)
        if out["Crop Type"] is not None:
            out["Crop Type"] = crop_name(out["Crop Type"]) if str(out["Crop Type"]).strip() else None
        for spec in self.inputs:
            name, value = spec["name"], out[spec["name"]]
            if value is None or name in NPK:
                continue
            if spec["dtype"] == "string":
                out[name] = str(value).strip() or None
                if out[name] is not None and out[name] not in spec["allowed"]:
                    raise ValueError(f"Unknown {name}: {value} (use one of {spec['allowed']})")
            else:
                low, high = spec["limits"]
                if not low <= _number(name, value) <= high:
                    raise ValueError(f"{name} must be between {low:g} and {high:g}")
        return out

    def predict_one(self, features: Mapping[str, object]) -> Dict[str, object]:
        absent = [s["name"] for s in self.inputs if s["name"] not in features]
        if absent:
            raise KeyError(f"Missing feature: {absent[0]}")
        features = self._check(features)
        unit = features.get("npk_unit") or self.npk_unit
        need, levels = self._need(features, unit)
        features = {**features, "Nitrogen": need["N"], "Phosphorous": need["P2O5"], "Potassium": need["K2O"]}
        feed = {}
        for spec in self.inputs:
            name = spec["name"]
            if spec["dtype"] == "string":
                feed[spec["onnx_input"]] = np.array([[features[name] or ""]], dtype=object)
            else:
                v = features[name]
                feed[spec["onnx_input"]] = np.array([[np.nan if v is None else float(v)]], dtype=np.float32)
        label, probs = self.session.run(None, feed)
        fid = int(np.asarray(label).reshape(-1)[0])
        p = np.asarray(probs).reshape(-1)
        prob_map = {self.labels[i]: float(p[i]) for i in range(len(self.labels))}
        return {
            "fertilizer_id": fid,
            "fertilizer": self.labels[fid],
            "confidence": float(p[fid]),
            "probabilities": prob_map,
            "npk_unit": unit,
            "need_kg_per_ha": {name: round(v, 2) for name, v in need.items()},
            "soil_levels": levels,
            "model_version": self.schema["version"],
        }


def demo() -> None:
    sample = {
        "Temperature": 29, "Humidity": 52, "Moisture": 45, "Nitrogen": 12,
        "Potassium": 0, "Phosphorous": 12, "Soil Type": "Loamy", "Crop Type": "Pearl Millet",
    }
    print(json.dumps(FertilizerModel().predict_one(sample), indent=2))


if __name__ == "__main__":
    demo()
