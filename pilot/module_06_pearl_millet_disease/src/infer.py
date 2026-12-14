"""ONNX inference for Module 6: pearl millet leaf disease, v2 (image CNN with non-millet rejection).

Classes: Healthy, Rust, Blast, Downy mildew. Anything that is not a pearl millet leaf
(car, tomato, person, other objects) is answered with "No pearl millet leaf detected"
and NO disease probabilities, so no fake disease prediction is shown.

Decision rule (thresholds in artifacts/disease_v2.json, calibrated on the validation split):
  1. "Not millet" class wins, or P(not millet) >= p_not_millet          -> no millet
  2. embedding is far from every millet class (cosine < min_similarity) -> no millet
  3. best disease share among the 4 millet classes < min_confidence     -> uncertain
  4. otherwise                                                          -> the disease class

The legacy v1 colour-feature model is in infer_v1.py (predict_from_features still uses it).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"
NO_MILLET = "No pearl millet leaf detected"
UNCERTAIN = "Uncertain (retake photo)"


class PearlMilletDiseaseModel:
    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.cfg = json.loads((art / "disease_v2.json").read_text())
        self.classes = self.cfg["classes"]
        self.millet = self.cfg["millet_classes"]
        self.gate = self.cfg["gate"]
        self.centroids = np.load(art / "disease_v2_centroids.npy")
        self.session = ort.InferenceSession(str(art / "disease_v2.onnx"), providers=["CPUExecutionProvider"])
        pp = self.cfg["preprocess"]
        self.size = tuple(pp["resize"])
        self.mean = np.array(pp["mean"], dtype=np.float32)
        self.std = np.array(pp["std"], dtype=np.float32)
        self._legacy = None

    def _tensor(self, path) -> np.ndarray:
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGB").resize(self.size[::-1], Image.BILINEAR)
        x = (np.asarray(im, dtype=np.float32) / 255.0 - self.mean) / self.std
        return x.transpose(2, 0, 1)[None].astype(np.float32)

    def predict_from_image(self, path) -> Dict:
        logits, emb = self.session.run(None, {"image": self._tensor(path)})
        z = logits[0] - logits[0].max()
        p = np.exp(z) / np.exp(z).sum()
        nm = self.classes.index("Not millet")
        sim = float((emb[0] @ self.centroids.T).max())
        p_not = float(p[nm])
        mp = p[:nm] / p[:nm].sum()
        base = {"model_version": self.cfg["version"], "p_not_millet": round(p_not, 4),
                "millet_similarity": round(sim, 4)}

        if p.argmax() == nm or p_not >= self.gate["p_not_millet"] or sim < self.gate["min_similarity"]:
            why = ("the image looks like something other than a pearl millet leaf" if sim >= self.gate["min_similarity"]
                   else "the image is unlike every pearl millet leaf the model was trained on")
            return {**base, "disease_id": -1, "disease": NO_MILLET, "status": "no_millet", "millet_detected": False,
                    "confidence": None, "probabilities": {},  # no disease is predicted, so no confidence
                    "message": f"No pearl millet leaf detected: {why}. No disease is predicted. "
                               "Upload a clear close-up photo of one pearl millet leaf."}

        best = int(mp.argmax())
        probs = {c: round(float(v), 4) for c, v in zip(self.millet, mp)}
        if mp[best] < self.gate["min_confidence"]:
            return {**base, "disease_id": -2, "disease": UNCERTAIN, "status": "uncertain", "millet_detected": True,
                    "confidence": round(float(mp[best]), 4), "probabilities": probs,
                    "message": "Pearl millet leaf detected, but the model cannot tell the condition apart "
                               "confidently. Retake a sharper, well-lit close-up of the affected area."}
        return {**base, "disease_id": best, "disease": self.millet[best], "status": "ok", "millet_detected": True,
                "confidence": round(float(mp[best]), 4), "probabilities": probs,
                "message": f"Pearl millet leaf detected: {self.millet[best]}."}

    def predict_from_features(self, features) -> Dict:
        """Legacy path: the v1 colour-feature model (30 numbers instead of an image)."""
        if self._legacy is None:
            try:
                from .infer_v1 import PearlMilletDiseaseModel as V1
            except ImportError:
                import importlib.util
                spec = importlib.util.spec_from_file_location("vrps_disease_v1", Path(__file__).with_name("infer_v1.py"))
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                V1 = m.PearlMilletDiseaseModel
            self._legacy = V1()
        return {**self._legacy.predict_from_features(features), "note": "legacy v1 colour-feature model"}


_default: PearlMilletDiseaseModel | None = None


def _model() -> PearlMilletDiseaseModel:
    global _default
    if _default is None:
        _default = PearlMilletDiseaseModel()
    return _default


def predict_from_image(path) -> Dict:
    return _model().predict_from_image(path)


def predict_from_features(features) -> Dict:
    return _model().predict_from_features(features)


def demo() -> None:
    import sys
    paths = sys.argv[1:] or sorted((_ROOT / "data" / "demo_images").glob("*"))
    for path in paths:
        r = predict_from_image(path)
        print(f"{Path(path).name}: {r['disease']} ({r['confidence']})  p_not={r['p_not_millet']} sim={r['millet_similarity']}")


if __name__ == "__main__":
    demo()
