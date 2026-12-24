"""Legacy Module 5 v2 (replaced by v4 on 18 Dec 2026): district Bajra (pearl millet) yield (ONNX Runtime only).

The legacy v1 all-crop model is in src/infer_v1.py.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Mapping

import numpy as np
import onnxruntime as ort

_ART = Path(__file__).resolve().parents[1] / "artifacts"


class CropYieldModel:
    """Same class name and predict_one() call as v1, so the dashboard keeps working."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema_v2.json").read_text())
        self.known = set(self.schema["known_districts"])
        self.session = ort.InferenceSession(
            str(art / self.schema["android"]["model_file"]), providers=["CPUExecutionProvider"]
        )

    def _feeds(self, f: Mapping[str, object]) -> dict:
        for name in self.schema["feature_order"]:
            if name not in f or f[name] is None or str(f[name]).strip() == "":
                raise KeyError(f"Missing feature: {name}")
        feeds = {"District": np.array([[str(f["District"]).strip()]], dtype=object)}
        for name in self.schema["numeric_features"]:
            value = float(f[name])
            if not np.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be a non-negative number")
            feeds[name] = np.array([[value]], dtype=np.float32)
        return feeds

    def predict_one(self, features: Mapping[str, object]) -> Dict[str, object]:
        y = float(np.asarray(self.session.run(None, self._feeds(features))[0]).reshape(-1)[0])
        y = max(0.0, y)
        district = str(features["District"]).strip()
        previous = float(features["Previous_Yield_kg_ha"])
        out = {
            "yield_pred": round(y, 1),
            "unit": "kg/ha",
            "yield_t_ha": round(y / 1000, 3),
            "persistence_kg_ha": round(previous, 1),
            "difference_from_last_year_kg_ha": round(y - previous, 1),
            "known_district": district in self.known,
            "policy": self.schema["recommended_policy"],
            "model_version": self.schema["version"],
        }
        area = float(features["Area_ha"])
        out["production_tonnes_estimate"] = round(y * area / 1000, 1)  # yield x area, not a separate prediction
        if not out["known_district"]:
            out["warning"] = "District not in the training data: estimate relies on year, area and last year's yield only"
        return out

    def last_observed(self, district: str) -> dict | None:
        """Latest year in the data for a district (helps fill Previous_Yield_kg_ha and Area_ha)."""
        return self.schema["last_observed"].get(str(district).strip())


def demo() -> None:
    m = CropYieldModel()
    for district in ("Jaipur", "Agra", "Not A District"):
        last = m.last_observed(district) or {"year": 2017, "yield_kg_ha": 1000.0, "area_ha": 10000.0}
        row = {"District": district, "Crop_Year": last["year"] + 1, "Area_ha": last["area_ha"],
               "Previous_Yield_kg_ha": last["yield_kg_ha"]}
        print(district, json.dumps(m.predict_one(row)))


if __name__ == "__main__":
    demo()
