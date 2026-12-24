"""Disease photo endpoint, run in the dashboard's own environment.

Run from pilot/dashboard:
    .venv/bin/python -m unittest discover -s tests -v

On 16 Dec 2026 every photo failed here with "No module named onnx": the heatmap read
its weights with the `onnx` package, which this environment does not have, and no
test posted a photo. These tests post real demo photos.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from fastapi.testclient import TestClient  # noqa: E402

import app as dash  # noqa: E402

DEMO = HERE.parent / "module_06_pearl_millet_disease" / "data" / "demo_images"
URL = "/api/infer/module_06_pearl_millet_disease/image"


class DiseaseEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(dash.app)

    def post(self, name: str) -> dict:
        path = DEMO / name
        with open(path, "rb") as fh:
            r = self.client.post(URL, files={"file": (path.name, fh, "image/jpeg")})
        self.assertEqual(r.status_code, 200, r.text[:500])
        return r.json()["result"]

    def test_photo_gives_answer_heatmap_and_advice(self):
        res = self.post("sclerospora_graminicola__PESGL_SCLPGR_1.jpg")
        self.assertEqual(res["disease"], "Downy mildew")
        self.assertNotIn("heatmap_error", res)
        self.assertTrue(res["heatmap"]["url"].startswith("/api/disease/heatmap/"))
        self.assertNotIn("path", res["heatmap"])          # no server paths leak to the page
        self.assertTrue(res["advice"]["sources"])
        img = self.client.get(res["heatmap"]["url"])
        self.assertEqual(img.status_code, 200)
        self.assertEqual(img.headers["content-type"], "image/png")

    def test_healthy_photo(self):
        res = self.post("healthy__PESGL_1.jpg")
        self.assertEqual(res["disease"], "Healthy")
        self.assertIn("heatmap", res)

    def test_heatmap_names_cannot_escape_the_folder(self):
        for bad in ("..%2f..%2fapp.py", "x.png", "../app.py", "A" * 32 + ".png"):
            self.assertEqual(self.client.get(f"/api/disease/heatmap/{bad}").status_code, 404, bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
