"""Module 5 v4 (live) tests. Run from the module folder: python3 -m unittest discover -s tests -v"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from features_v4 import series_features  # noqa: E402
from infer_v4 import CropYieldModel  # noqa: E402

JAIPUR = {"Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan", "District": "Jaipur", "Crop_Year": 2023}


class YieldV4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = CropYieldModel()
        cls.metrics = json.loads((ROOT / "results/v4/summary_metrics.json").read_text())

    def test_schema_is_v4_and_metrics_beat_both_baselines(self):
        self.assertEqual(self.m.schema["version"], "4.0.0")
        hold = self.metrics["metrics_holdout"]
        self.assertLess(hold["mae"], hold["avg5"]["mae"])
        self.assertLess(hold["mae"], hold["persistence"]["mae"])
        self.assertLess(self.metrics["onnx_vs_sklearn_max_abs_diff_kg_ha"], 0.01)

    def test_jaipur_bajra_plausible_and_reports_baselines(self):
        out = self.m.predict_one(JAIPUR)
        self.assertEqual(out["unit"], "kg/ha")
        self.assertEqual(out["model_version"], "4.0.0")
        self.assertGreater(out["yield_pred"], 300)
        self.assertLess(out["yield_pred"], 4000)
        self.assertEqual(out["history_years_used"], [2018, 2019, 2020, 2021, 2022])
        self.assertIsNotNone(out["avg5_kg_ha"])
        self.assertEqual(out["persistence_year"], 2022)
        self.assertAlmostEqual(out["difference_from_avg5_kg_ha"], out["yield_pred"] - out["avg5_kg_ha"], places=0)

    def test_names_are_case_insensitive(self):
        a = self.m.predict_one(JAIPUR)
        b = self.m.predict_one({**JAIPUR, "Crop": "bajra", "Season": "KHARIF", "State": "rajasthan", "District": " jaipur "})
        self.assertEqual(a["yield_pred"], b["yield_pred"])

    def test_misspelt_district_suggests_names(self):
        with self.assertRaisesRegex(ValueError, "Tumkur"):
            self.m.predict_one({"Crop": "Ragi", "State": "Karnataka", "District": "Tumakuru", "Crop_Year": 2023})

    def test_unknown_crop_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown crop"):
            self.m.predict_one({**JAIPUR, "Crop": "Wheat"})

    def test_rain_changes_input_and_blank_means_normal(self):
        normal = self.m.predict_one(JAIPUR)
        self.assertIsNone(normal["rain"]["percent_of_normal"])
        given = self.m.predict_one({**JAIPUR, "Season_Rain_mm": normal["rain"]["normal_mm"]})
        self.assertEqual(given["rain"]["percent_of_normal"], 100)
        self.assertAlmostEqual(given["yield_pred"], normal["yield_pred"], delta=0.2)
        dry = self.m.predict_one({**JAIPUR, "Season_Rain_mm": 0.4 * normal["rain"]["normal_mm"]})
        self.assertEqual(dry["rain"]["percent_of_normal"], 40)

    def test_future_year_uses_latest_records_with_warning(self):
        out = self.m.predict_one({**JAIPUR, "Crop_Year": 2026})
        self.assertEqual(out["history_years_used"], [2018, 2019, 2020, 2021, 2022])
        self.assertIn("Records end", out["warning"])

    def test_small_area_warns(self):
        out = self.m.predict_one({**JAIPUR, "Area_ha": 100})
        self.assertIn("rough", out["warning"])

    def test_bad_numbers_rejected(self):
        with self.assertRaises(ValueError):
            self.m.predict_one({**JAIPUR, "Area_ha": -5})
        with self.assertRaises(ValueError):
            self.m.predict_one({**JAIPUR, "Season_Rain_mm": -1})
        with self.assertRaises(KeyError):
            self.m.predict_one({k: v for k, v in JAIPUR.items() if k != "District"})

    def test_features_use_only_past_years(self):
        ys = {2015: 1000.0, 2016: 1100.0, 2017: 1200.0, 2018: 900.0, 2019: 1300.0, 2020: 99999.0}
        x = series_features(ys, {}, 2020, 1000.0, None)
        self.assertAlmostEqual(x["avg5"], np.mean([1000, 1100, 1200, 900, 1300]))
        self.assertEqual(x["prev"], 1300.0)
        self.assertIsNone(series_features({2018: 1.0, 2019: 2.0}, {}, 2020, 10.0, None))

    def test_infer_matches_training_pipeline_on_a_recorded_year(self):
        """Dashboard path (history + ONNX) equals the training feature path for a recorded year."""
        import pandas as pd
        sys.path.insert(0, str(ROOT))
        from src import train_v4 as T
        raw = pd.read_csv(T.DATA)
        g = raw[(raw.Crop == "Bajra") & (raw.Season == "Kharif") & (raw.District == "Jaipur") & (raw.Crop_Year == 2021)]
        r = g.iloc[0]
        out = self.m.predict_one({**JAIPUR, "Crop_Year": 2021, "Area_ha": r.Area_ha, "Season_Rain_mm": r.Season_Rain_mm})
        f = T.features(raw[(raw.Crop == "Bajra") & (raw.Season == "Kharif") & (raw.District == "Jaipur")])
        row = f[f.Crop_Year == 2021].iloc[0]
        self.assertAlmostEqual(out["avg5_kg_ha"], row.avg5, delta=0.05)
        self.assertEqual(out["rain"]["percent_of_normal"], round(row.rain_ratio * 100))

    def test_gappy_history_falls_back_to_recent_average(self):
        out = self.m.predict_one({"Crop": "Jowar", "Season": "Kharif", "State": "Uttar Pradesh",
                                  "District": "Ghaziabad", "Crop_Year": 2018})
        self.assertEqual(out["method"], "recent-average fallback")
        self.assertEqual(out["history_years_used"], [2010, 2011, 2012, 2013, 2017])
        self.assertAlmostEqual(out["yield_pred"], (800 + 750 + 1125 + 500 + 1000) / 5, delta=0.5)
        self.assertIn("Model not used", out["warning"])

    def test_almost_no_records_gives_clear_error(self):
        with self.assertRaisesRegex(ValueError, "hardly grown here"):
            self.m.predict_one({"Crop": "Ragi", "Season": "Rabi", "State": "Uttar Pradesh",
                                "District": "Ghaziabad", "Crop_Year": 2018})

    def test_normal_series_uses_model(self):
        self.assertEqual(self.m.predict_one(JAIPUR)["method"], "model")


if __name__ == "__main__":
    unittest.main()
