"""ONNX-only crop recommendation inference (Android-ready shape)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Union

import numpy as np
import onnxruntime as ort

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"

# Hindi names for the model's labels (shown next to the English name).
CROP_NAMES_HI: Dict[str, str] = {
    "barnyard_millet": "सांवा",
    "finger_millet": "रागी (मडुआ)",
    "foxtail_millet": "कंगनी (काकुन)",
    "kodo_millet": "कोदो",
    "little_millet": "कुटकी",
    "pearl_millet": "बाजरा",
    "proso_millet": "चीना",
}


def crop_name_hi(label: str) -> str:
    """Hindi name of a crop label; falls back to the label itself."""
    return CROP_NAMES_HI.get(label, label)


class CropRecommendationModel:
    """Pilot-ready crop recommender using artifacts/schema + ONNX."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text(encoding="utf-8"))
        self.labels = {
            int(k): v for k, v in json.loads((art / "labels.json").read_text(encoding="utf-8")).items()
        }
        self.feature_order: List[str] = list(self.schema["feature_order"])
        model_name = self.schema.get("android", {}).get("model_file", "crop_recommendation_v1.onnx")
        self.session = ort.InferenceSession(
            str(art / model_name),
            providers=["CPUExecutionProvider"],
        )
        self._input = self.session.get_inputs()[0].name
        self.npk_units = self.schema["npk_units"]

    def _vector(self, features: Mapping[str, float]) -> np.ndarray:
        """One row for the model. N, P, K count only as a fertilizer dose: soil readings are left empty."""
        missing = [f for f in self.feature_order if f not in features]
        if missing:
            raise KeyError(f"Missing features: {missing}")
        unit = features.get("npk_unit") or self.npk_units["model"]
        if unit not in self.npk_units["to_model"]:
            raise ValueError(f"Unknown npk_unit {unit!r}; use one of {list(self.npk_units['to_model'])}")
        soil = unit != self.npk_units["model"]
        row = [np.nan if features[f] is None or (soil and f in self.npk_units["largest_dose"]) else float(features[f])
               for f in self.feature_order]
        return np.asarray([row], dtype=np.float32)

    def _npk_used(self, x: np.ndarray) -> bool:
        """The model itself skips N, P, K unless all three can be a dose (0 to the largest recommended one)."""
        value = dict(zip(self.feature_order, x[0]))
        return all(0 <= value[f] <= largest for f, largest in self.npk_units["largest_dose"].items())

    def predict_one(
        self, features: Mapping[str, float]
    ) -> Dict[str, Union[int, str, float, Dict[str, float]]]:
        x = self._vector(features)
        outs = self.session.run(None, {self._input: x})
        label_id = int(np.asarray(outs[0]).reshape(-1)[0])
        probs_raw = np.asarray(outs[1])
        probs = probs_raw[0] if probs_raw.ndim == 2 else probs_raw
        prob_map = {self.labels[i]: float(probs[i]) for i in range(len(self.labels))}
        ranked = sorted(prob_map.items(), key=lambda item: item[1], reverse=True)
        crop = self.labels[label_id]
        return {
            "crop_id": label_id,
            "crop": crop,
            "crop_hi": crop_name_hi(crop),
            "confidence": float(prob_map[self.labels[label_id]]),
            "probabilities": dict(ranked),
            "top3": [
                {"crop": name, "crop_hi": crop_name_hi(name), "probability": prob}
                for name, prob in ranked[:3]
            ],
            "names_hi": {name: crop_name_hi(name) for name, _ in ranked},
            "npk_used": self._npk_used(x),
            "model_version": self.schema.get("version"),
        }

    def predict_many(self, rows: Sequence[Mapping[str, float]]) -> List[Dict]:
        return [self.predict_one(row) for row in rows]


def demo() -> None:
    model = CropRecommendationModel()
    sample = {
        "N": 90,
        "P": 42,
        "K": 43,
        "pH": 6.5,
        "Temperature": 20.9,
        "Humidity": 82.0,
        "Rainfall": 202.9,
    }
    print(json.dumps(model.predict_one(sample), indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Recommend a crop from soil/weather features.")
    parser.add_argument("--n", type=float)
    parser.add_argument("--p", type=float)
    parser.add_argument("--k", type=float)
    parser.add_argument("--ph", type=float)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--humidity", type=float)
    parser.add_argument("--rainfall", type=float)
    parser.add_argument("--artifacts", type=Path, default=_ART)
    args = parser.parse_args()

    values = {
        "N": args.n,
        "P": args.p,
        "K": args.k,
        "pH": args.ph,
        "Temperature": args.temperature,
        "Humidity": args.humidity,
        "Rainfall": args.rainfall,
    }
    if any(v is None for v in values.values()):
        demo()
        return

    model = CropRecommendationModel(args.artifacts)
    print(json.dumps(model.predict_one(values), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
