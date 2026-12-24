"""Module 5 legacy v2 tests (v2 kept as src/infer_v2.py). Run from the module folder: python3 -m unittest discover -s tests -v"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from infer_v2 import CropYieldModel  # noqa: E402
from infer_v1 import CropYieldModel as CropYieldModelV1  # noqa: E402


class YieldV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = CropYieldModel()
        cls.metrics = json.loads((ROOT / "results/v2/metrics.json").read_text())

    def row(self, district="Jaipur", **kw):
        last = self.m.last_observed(district)
        base = {"District": district, "Crop_Year": last["year"] + 1, "Area_ha": last["area_ha"],
                "Previous_Yield_kg_ha": last["yield_kg_ha"]}
        base.update(kw)
        return base

    def test_known_district_gives_plausible_yield(self):
        out = self.m.predict_one(self.row("Jaipur"))
        self.assertTrue(out["known_district"])
        self.assertEqual(out["unit"], "kg/ha")
        self.assertEqual(out["model_version"], "2.0.0")
        self.assertGreater(out["yield_pred"], 100)
        self.assertLess(out["yield_pred"], 5000)
        self.assertAlmostEqual(out["yield_t_ha"], out["yield_pred"] / 1000, places=2)

    def test_persistence_returned_beside_model(self):
        out = self.m.predict_one(self.row("Agra", Previous_Yield_kg_ha=1500))
        self.assertEqual(out["persistence_kg_ha"], 1500.0)
        self.assertEqual(out["policy"], "report_model_with_persistence")

    def test_previous_yield_moves_the_estimate(self):
        low = self.m.predict_one(self.row("Jaipur", Previous_Yield_kg_ha=300))["yield_pred"]
        high = self.m.predict_one(self.row("Jaipur", Previous_Yield_kg_ha=2500))["yield_pred"]
        self.assertGreater(high, low)

    def test_unknown_district_runs_but_is_flagged(self):
        out = self.m.predict_one({"District": "Nowhere", "Crop_Year": 2018, "Area_ha": 1000,
                                  "Previous_Yield_kg_ha": 900})
        self.assertFalse(out["known_district"])
        self.assertIn("warning", out)

    def test_missing_or_bad_input_rejected(self):
        with self.assertRaises(KeyError):
            self.m.predict_one({"District": "Jaipur", "Crop_Year": 2018, "Area_ha": 1000})
        with self.assertRaises(ValueError):
            self.m.predict_one(self.row("Jaipur", Area_ha=-5))

    def test_metrics_match_comparison_claim(self):
        hold = self.metrics["metrics_holdout"]
        self.assertLess(hold["mae"], self.metrics["test"]["v1-style RF (no previous year)"]["mae"])
        self.assertLess(self.metrics["onnx_vs_sklearn_max_abs_diff_kg_ha"], 0.01)

    def test_legacy_v1_still_loads(self):
        out = CropYieldModelV1().predict_one({"Crop_Year": 2018, "Area": 1200, "Annual_Rainfall": 850,
                                              "Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan"})
        self.assertEqual(out["model_version"], "1.0.0")


if __name__ == "__main__":
    unittest.main()
