"""ONNX inference for Module 6 millet leaf disease (v5, ConvNeXt-V2, image input).

The ONNX graph holds the whole model (normalisation, ConvNeXt-V2, head,
softmax). This file only resizes the photo to 224x224 and scales it to 0-1.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
import onnxruntime as ort

try:
    from .features import image_array
except ImportError:  # loaded as a loose file by the pilot console
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from features import image_array

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"


class PearlMilletDiseaseModel:
    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text())
        self.labels = {int(k): v for k, v in json.loads((art / "labels.json").read_text()).items()}
        model_file = self.schema.get("android", {}).get("model_file", "disease_v5.onnx")
        if not (art / model_file).exists():
            raise FileNotFoundError(f"{art / model_file} not found. Train it first: python -m src.train")
        self.session = ort.InferenceSession(str(art / model_file), providers=["CPUExecutionProvider"])
        self._input = self.session.get_inputs()[0].name

    def predict_from_image(self, path) -> Dict:
        probs = self.session.run(None, {self._input: image_array(path)[None]})[0][0]
        label = int(np.argmax(probs))
        return {
            "disease_id": label,
            "disease": self.labels[label],
            "confidence": float(probs[label]),
            "probabilities": {self.labels[i]: float(probs[i]) for i in range(len(self.labels))},
            "model_version": self.schema["version"],
        }

    def predict_from_features(self, features) -> Dict:
        raise ValueError("Module 6 takes a leaf image, not a feature vector. Use predict_from_image.")


_default: PearlMilletDiseaseModel | None = None


def _model() -> PearlMilletDiseaseModel:
    global _default
    if _default is None:
        _default = PearlMilletDiseaseModel()
    return _default


def predict_from_image(path) -> Dict:
    return _model().predict_from_image(path)


def demo() -> None:
    import sys
    demo_dir = _ROOT / "data" / "demo_images"
    paths = sys.argv[1:] or sorted(demo_dir.glob("*"))
    for p in paths:
        r = predict_from_image(p)
        print(f"{Path(p).name[:50]:50s} -> {r['disease']:13s} {r['confidence']:.2f}")


if __name__ == "__main__":
    demo()
