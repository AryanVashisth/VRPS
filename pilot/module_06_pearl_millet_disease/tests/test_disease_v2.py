"""Tests for the v2 pearl millet disease model.  Run: python -m pytest -q tests"""
from __future__ import annotations

import glob
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from infer import NO_MILLET, PearlMilletDiseaseModel  # noqa: E402

HOME = Path.home()
FIELD = HOME / "Documents/millet_disease_test/dataset"
EXT = ROOT / "data/external"


def first(pattern):
    hits = sorted(glob.glob(str(pattern)))
    return hits[0] if hits else None


class DiseaseV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = PearlMilletDiseaseModel()

    def check_no_millet(self, path):
        r = self.m.predict_from_image(path)
        self.assertEqual(r["status"], "no_millet", (path, r))
        self.assertEqual(r["disease"], NO_MILLET)
        self.assertFalse(r["millet_detected"])
        self.assertEqual(r["probabilities"], {})  # no fake disease scores
        self.assertIsNone(r["confidence"])

    def test_output_keys_kept_for_dashboard(self):
        p = first(FIELD / "Rust/*")
        if not p:
            self.skipTest("field dataset not present")
        r = self.m.predict_from_image(p)
        for k in ("disease_id", "disease", "confidence", "probabilities", "model_version", "status", "message"):
            self.assertIn(k, r)
        self.assertEqual(set(r["probabilities"]), {"Healthy", "Rust", "Blast", "Downy mildew"})

    def test_known_disease_images(self):
        for cls in ("Rust", "Blast"):
            p = first(FIELD / f"{cls}/{cls}normal0DSC_09*")
            if not p:
                self.skipTest("field dataset not present")
            self.assertEqual(self.m.predict_from_image(p)["disease"], cls, p)

    def test_cars_tomatoes_and_objects_rejected(self):
        paths = [first(EXT / "cifar_png/automobile_*"), first(EXT / "cifar_png/truck_*"),
                 first(EXT / "plantvillage/raw/color/Tomato___healthy/*"),
                 first(EXT / "imagenette2-160/val/n03028079/*"),   # church: never seen in training
                 first(EXT / "imagenette2-160/val/n03445777/*")]   # golf ball: never seen in training
        paths = [p for p in paths if p]
        if not paths:
            self.skipTest("negative datasets not present")
        for p in paths:
            self.check_no_millet(p)

    def test_blank_and_noise_images_rejected(self):
        d = tempfile.mkdtemp()
        rng = np.random.default_rng(0)
        for name, arr in (("black.png", np.zeros((300, 300, 3), np.uint8)),
                          ("white.png", np.full((300, 300, 3), 255, np.uint8)),
                          ("noise.png", rng.integers(0, 255, (300, 300, 3), dtype=np.uint8))):
            p = os.path.join(d, name)
            Image.fromarray(arr).save(p)
            self.check_no_millet(p)

    def test_legacy_feature_path_still_works(self):
        r = self.m.predict_from_features([0.4] * 30)
        self.assertIn("disease", r)


if __name__ == "__main__":
    unittest.main()
