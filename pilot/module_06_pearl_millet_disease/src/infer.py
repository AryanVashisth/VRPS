"""ONNX inference for Module 6: pearl millet leaf disease, v2 (image CNN with non-millet rejection).

Classes: Healthy, Rust, Blast, Downy mildew. Anything that is not a pearl millet leaf
(car, tomato, person, other objects) is answered with "No pearl millet leaf detected"
and NO disease probabilities, so no fake disease prediction is shown.

Decision rule (thresholds in artifacts/disease_v2.json, calibrated on the validation split):
  0. the photo fails the quality check (quality.py), unless the model is
     very sure the subject is not millet at all and the fault is not "far" -> retake the photo
  1. "Not millet" class wins, or P(not millet) >= p_not_millet          -> no millet
  2. embedding is far from every millet class (cosine < min_similarity) -> no millet
  3. best disease share among the 4 millet classes < min_confidence     -> uncertain
  4. otherwise                                                          -> the disease class

Step 0 comes first because a blurred, dark or far-away photo otherwise produces either
a wrong disease or a confusing "not millet". On deliberately degraded test photos the
model's accuracy collapses -- a leaf at half size is read correctly 4 times in 120 --
while the quality check catches every one of those, so "move closer" is the honest
answer. The one exception is a photo that is bad AND clearly not a millet leaf (a
blurred photo of a car), which is reported as "not millet"; "far" never takes that
exception, because a real leaf seen from too far away looks like "not millet" to the
model 98.6% of the time. Pass check_quality=False to skip the whole step.

Also returned, when asked for:
  * advice   : what the disease is and what to do, from TNAU and ICRISAT material
               (artifacts/disease_advice.json), with sources. explain=True.
  * heatmap  : where on the leaf the model looked (heatmap.py). heatmap_path=...

The legacy v1 colour-feature model is in infer_v1.py (predict_from_features still uses it).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

_log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"
NO_MILLET = "No single millet leaf in this photo"
UNCERTAIN = "Uncertain (retake photo)"

# Project setting, not a published threshold: how far ahead the top class must be before the app
# calls it by name. 0.20 is chosen so that a leaf the model splits roughly 55/45 is reported as two
# candidates. It costs some named answers and buys back the wrong-name answers that look confident.
MIN_MARGIN = 0.20
BAD_PHOTO = "Photo not clear enough"

try:
    from . import quality as _quality
except ImportError:  # run as a plain script, not a package
    import quality as _quality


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
        self._art = art
        self._advice: Dict | None = None
        self._cam = None
        self.quality_limits = _quality.limits()
        self.has_features = "features" in {o.name for o in self.session.get_outputs()}

    # ---- advice ---------------------------------------------------------
    def advice(self, disease: str) -> Dict | None:
        """What the disease is and what to do, from artifacts/disease_advice.json."""
        if self._advice is None:
            f = self._art / "disease_advice.json"
            self._advice = json.loads(f.read_text()) if f.exists() else {"diseases": {}, "sources": []}
        entry = self._advice.get("diseases", {}).get(disease)
        if entry is None:
            return None
        by_id = {s["id"]: s for s in self._advice.get("sources", [])}
        return {**entry,
                "sources": [by_id[i] for i in entry.get("sources", []) if i in by_id],
                "disclaimer_en": self._advice.get("disclaimer_en"),
                "disclaimer_hi": self._advice.get("disclaimer_hi")}

    def _tensor(self, path) -> np.ndarray:
        src = path if isinstance(path, Image.Image) else ImageOps.exif_transpose(Image.open(path))
        im = src.convert("RGB").resize(self.size[::-1], Image.BILINEAR)
        x = (np.asarray(im, dtype=np.float32) / 255.0 - self.mean) / self.std
        return x.transpose(2, 0, 1)[None].astype(np.float32)

    def predict_from_image(self, path, check_quality: bool = True, explain: bool = False,
                           heatmap_path=None) -> Dict:
        q = _quality.check(path, self.quality_limits) if check_quality else None

        want = ["logits", "embedding"] + (["features"] if (heatmap_path and self.has_features) else [])
        out = self.session.run(want, {"image": self._tensor(path)})
        logits, emb = out[0], out[1]
        feats = out[2] if len(out) > 2 else None
        z = logits[0] - logits[0].max()
        p = np.exp(z) / np.exp(z).sum()
        nm = self.classes.index("Not millet")
        sim = float((emb[0] @ self.centroids.T).max())
        p_not = float(p[nm])
        mp = p[:nm] / p[:nm].sum()
        base = {"model_version": self.cfg["version"], "p_not_millet": round(p_not, 4),
                "millet_similarity": round(sim, 4)}
        if q is not None:
            base["quality"] = q

        # A bad photo is reported as a bad photo, EXCEPT when the model is very sure the
        # subject is not a millet leaf at all: a blurred photo of a car should say so
        # rather than ask for a sharper photo of the car. Measured on the test split:
        #   objects that fail the check  -> 82% have p_not >= 0.9
        #   real leaves that fail it     -> blurred 2.9%, dark 0%  reach p_not >= 0.9
        # "far" is excluded from the override because a genuine leaf photographed from
        # too far away looks like "not millet" to the model 98.6% of the time, so there
        # the honest answer is "move closer", not "this is not a millet leaf".
        if q is not None and not q["ok"]:
            sure_not_millet = p_not >= self.gate.get("override_bad_photo_p_not", 0.9)
            if "far" in q["problems"] or not sure_not_millet:
                return {**base, "disease_id": -3, "disease": BAD_PHOTO, "status": "bad_photo",
                        "millet_detected": None, "confidence": None, "probabilities": {},
                        "message": "This photo is not clear enough to judge. " + " ".join(q["advice"])}

        if p.argmax() == nm or p_not >= self.gate["p_not_millet"] or sim < self.gate["min_similarity"]:
            # The honest claim is about the frame, not about the plant: the model reads ONE leaf that
            # fills the picture. A whole plant, a panicle, a row or a field of real pearl millet also
            # lands here, and telling that farmer "this is not millet" is both wrong and insulting.
            why = ("this does not look like one pearl millet leaf filling the frame"
                   if sim >= self.gate["min_similarity"]
                   else "this photo is unlike every pearl millet leaf the model has seen")
            return {**base, "disease_id": -1, "disease": NO_MILLET, "status": "no_millet", "millet_detected": False,
                    "confidence": None, "probabilities": {},  # no disease is predicted, so no fake disease is shown
                    "message": f"No reading: {why}. If this is a whole plant, an earhead or a field, "
                               "take a close-up of one affected leaf instead - the model only reads single "
                               "leaves. No disease is predicted from this photo."}

        best = int(mp.argmax())
        probs = {c: round(float(v), 4) for c, v in zip(self.millet, mp)}
        order = sorted(range(len(mp)), key=lambda i: -mp[i])
        runner_up = self.millet[order[1]] if len(order) > 1 else None
        margin = float(mp[order[0]] - mp[order[1]]) if len(order) > 1 else 1.0
        if mp[best] < self.gate["min_confidence"]:
            return {**base, "disease_id": -2, "disease": UNCERTAIN, "status": "uncertain", "millet_detected": True,
                    "confidence": round(float(mp[best]), 4), "probabilities": probs,
                    "candidates": [self.millet[i] for i in order[:2]], "margin": round(margin, 4),
                    "message": "Pearl millet leaf detected, but the model cannot tell the condition apart "
                               "confidently. Retake a sharper, well-lit close-up of the affected area."}
        # Two diseases close together are not one diagnosis. The classes the model confuses look
        # alike on a leaf (rust pustules and downy mildew streaks both read as patchy orange-brown
        # on a yellowing leaf), and the published accuracy comes from the same photo sets the model
        # was trained on, so a phone photo taken differently can land between two classes. Below
        # MIN_MARGIN the answer is both names and the symptom check, never one confident label.
        if margin < MIN_MARGIN:
            return {**base, "disease_id": -2, "disease": UNCERTAIN, "status": "uncertain", "millet_detected": True,
                    "confidence": round(float(mp[best]), 4), "probabilities": probs,
                    "candidates": [self.millet[i] for i in order[:2]], "margin": round(margin, 4),
                    "message": f"The photo sits between {self.millet[order[0]]} "
                               f"({round(100 * float(mp[order[0]]))}%) and {self.millet[order[1]]} "
                               f"({round(100 * float(mp[order[1]]))}%). Tick what you can see on the plants under "
                               "'Disease or deficiency?', or retake the photo closer to the symptoms."}
        result = {**base, "disease_id": best, "disease": self.millet[best], "status": "ok", "millet_detected": True,
                  "confidence": round(float(mp[best]), 4), "probabilities": probs,
                  "candidates": [self.millet[i] for i in order[:2]], "margin": round(margin, 4),
                  "message": f"Pearl millet leaf detected: {self.millet[best]}."}
        if explain:
            result["advice"] = self.advice(self.millet[best])
        if heatmap_path is not None and feats is not None:
            # The heatmap is an extra. If it cannot be drawn, the diagnosis still stands.
            try:
                result["heatmap"] = self.save_heatmap(path, feats[0], best, heatmap_path)
            except Exception as exc:  # noqa: BLE001
                _log.warning("heatmap not drawn: %s", exc)
                result["heatmap_error"] = str(exc)
        return result

    def predict_image_obj(self, img, **kw) -> Dict:
        """Same as predict_from_image, for an in-memory PIL image (used by the region scan)."""
        return self.predict_from_image(img, **kw)

    def save_heatmap(self, image_path, features, class_index: int, out_path) -> Dict:
        """Write the Grad-CAM overlay to out_path and return where the model looked."""
        try:
            from . import heatmap as hm
        except ImportError:
            import heatmap as hm
        if self._cam is None:
            self._cam = hm.CamWeights(self._art / "disease_v2.onnx")
        m = hm.cam(features, class_index, self._cam)
        hm.overlay(image_path, features, class_index, self._cam).save(out_path)
        return {"path": str(out_path), **hm.attention_stats(hm.upsample(m, (224, 224)))}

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


def predict_from_image(path, **kw) -> Dict:
    return _model().predict_from_image(path, **kw)


def predict_from_features(features) -> Dict:
    return _model().predict_from_features(features)


def demo() -> None:
    import sys
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    explain = "--explain" in sys.argv
    heat = "--heatmap" in sys.argv
    paths = args or sorted((_ROOT / "data" / "demo_images").glob("*"))
    out_dir = _ROOT / "results" / "heatmaps"
    if heat:
        out_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        hp = out_dir / (Path(path).stem + "_heatmap.png") if heat else None
        r = predict_from_image(path, explain=explain, heatmap_path=hp)
        if r["status"] == "bad_photo":
            print(f"{Path(path).name}: {r['disease']} -> {', '.join(r['quality']['problems'])}")
            continue
        print(f"{Path(path).name}: {r['disease']} ({r['confidence']})  "
              f"p_not={r['p_not_millet']} sim={r['millet_similarity']}")
        if r.get("heatmap"):
            print(f"    heatmap {r['heatmap']['path']}  border_share={r['heatmap']['border_share']}")
        if r.get("advice"):
            print("    " + r["advice"]["what_en"][:100])
            for line in r["advice"]["do_en"][:2]:
                print("      - " + line)


if __name__ == "__main__":
    demo()
