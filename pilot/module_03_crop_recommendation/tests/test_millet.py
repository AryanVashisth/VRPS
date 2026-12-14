"""Tests for MILLETIQ (Uttar Pradesh NPK reference matching).  Run: python -m pytest -q tests"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.infer import CropRecommendationModel  # noqa: E402
from src.millet import factor_score  # noqa: E402
from src.milletiq import REFERENCE, MilletIQ, similarity  # noqa: E402

ENV = {"pH": 6.5, "Temperature": 27, "Humidity": 60}
CONVENTIONAL = {"rice", "maize", "chickpea", "kidneybeans", "pigeonpeas", "mothbeans", "mungbean", "blackgram",
                "lentil", "pomegranate", "banana", "mango", "grapes", "watermelon", "muskmelon", "apple",
                "orange", "papaya", "coconut", "cotton", "jute", "coffee"}


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.ref = json.loads(REFERENCE.read_text())

    def test_uttar_pradesh_only(self):
        self.assertEqual(self.ref["region"], "Uttar Pradesh")
        text = REFERENCE.read_text().lower()
        self.assertNotIn('"state"', text)

    def test_verified_values_as_published(self):
        doses = {p["id"]: (p["N"], p["P2O5"], p["K2O"]) for p in self.ref["profiles"]}
        self.assertEqual(doses["pearl_millet_rainfed"], (40, 20, 20))
        self.assertEqual(doses["pearl_millet_irrigated"], (60, 20, 40))
        self.assertEqual(doses["proso_millet_up"], (40, 20, 0))
        self.assertEqual(doses["barnyard_millet_up"], (40, 20, 0))
        for p in self.ref["profiles"]:
            for key in ("N", "P2O5", "K2O", "unit", "variety", "condition", "source", "verification"):
                self.assertIn(key, p)
            self.assertEqual(p["unit"], "kg/ha")
            self.assertIn(p["source"], self.ref["sources"])

    def test_unverified_varieties_have_no_values(self):
        unver = {x.get("variety") for x in self.ref["not_verified"]}
        self.assertTrue({"finger_millet", "foxtail_millet", "little_millet", "kodo_millet", "sorghum"} <= unver)
        profiled = {p["variety"] for p in self.ref["profiles"]}
        self.assertFalse(profiled & {"finger_millet", "foxtail_millet", "little_millet", "kodo_millet", "sorghum"})


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = MilletIQ()

    def rec(self, n, p, k, **kw):
        return self.e.recommend({"N": n, "P": p, "K": k, **ENV, **kw})

    def test_converted_mode_is_default(self):
        # published kg/ha doses are converted to mg/kg before comparing with the mg/kg readings
        self.assertEqual(self.e.mode, "converted")
        t = {p["id"]: p["target_mg_kg"] for p in self.e.profiles}
        self.assertEqual(t["pearl_millet_rainfed"], {"N": 17.86, "P": 3.9, "K": 7.41})   # 40/2.24, 20*.4364/2.24, 20*.8301/2.24
        self.assertEqual(t["pearl_millet_irrigated"], {"N": 26.79, "P": 3.9, "K": 14.82})
        self.assertIsNone(t["proso_millet_up"]["K"])  # 0 -> no target

    def test_direct_mode_still_available(self):
        import tempfile
        ref = json.loads(REFERENCE.read_text())
        ref["matching"]["comparison_mode"] = "direct"
        path = Path(tempfile.mkdtemp()) / "ref.json"
        path.write_text(json.dumps(ref))
        t = {p["id"]: p["target_mg_kg"] for p in MilletIQ(path).profiles}
        self.assertEqual(t["pearl_millet_rainfed"], {"N": 40.0, "P": 20.0, "K": 20.0})   # numbers as written

    def test_similarity_continuous_and_categories(self):
        self.assertEqual(similarity(0, 10), 1.0)
        self.assertAlmostEqual(similarity(10, 10), 0.5)
        self.assertAlmostEqual(similarity(20, 10), 0.25)
        self.assertGreater(similarity(9.9, 10), similarity(10.1, 10))
        self.assertEqual(self.e.category(2), "very close match")
        self.assertEqual(self.e.category(5), "good match")
        self.assertEqual(self.e.category(9), "within tolerance")
        self.assertEqual(self.e.category(12), "outside tolerance (reduced similarity)")

    def test_close_reading_matches_its_reference(self):
        # 40:20:20 kg/ha = 17.86 / 3.90 / 7.41 mg/kg
        for npk in ((18, 4, 7), (20, 5, 9), (16, 3, 6)):
            r = self.rec(*npk)
            self.assertEqual(r["recommended"], "pearl_millet", npk)
            self.assertEqual(r["ranking"][0]["condition"], "rainfed")
        self.assertEqual(self.rec(17.86, 3.9, 7.41)["npk_similarity"], 100.0)
        self.assertEqual(self.rec(26.79, 3.9, 14.82)["ranking"][0]["profile"], "pearl_millet_irrigated")  # 60:20:40
        self.assertLess(self.rec(40, 20, 20)["npk_similarity"], 100.0)   # 40 mg/kg is not 40 kg/ha
        # K far above every pearl target -> the 40:20:0 references (no K target) win
        self.assertIn(self.rec(18, 4, 40)["recommended"], {"proso_millet", "barnyard_millet"})
        self.assertEqual(self.rec(18, 4, 40, Temperature=22)["recommended"], "proso_millet")

    def test_evidence_rule_and_categories_in_mg_kg(self):
        r = self.rec(18, 4, 7)
        k = r["ranking"][0]["nutrients"]["K"]
        self.assertEqual((k["reference_mg_kg"], k["reference_kg_ha"], k["interval"], k["category"]),
                         (7.41, 20, [0.0, 17.41], "very close match"))
        self.assertIn("within ±10", r["ranking"][0]["tie_break"])
        self.assertNotEqual(self.rec(18, 4, 40)["recommended"], "pearl_millet")  # K far from 7.41 and 14.82

    def test_zero_k_reference_not_penalised(self):
        low, high = self.rec(40, 20, 0.5), self.rec(40, 20, 300)
        proso = lambda r: next(c for c in r["ranking"] if c["variety"] == "proso_millet")
        self.assertEqual(proso(low)["npk_similarity"], proso(high)["npk_similarity"])
        self.assertFalse(proso(high)["nutrients"]["K"]["compared"])
        # proso and barnyard share the UP dose 40:20:0; the environment (10 %) orders them
        self.assertIn(self.rec(40, 20, 300)["recommended"], {"proso_millet", "barnyard_millet"})

    def test_equal_dose_tie_broken_by_optimum_centre_not_alphabet(self):
        # proso (opt 20-30 C) and barnyard (opt 27-33 C) share 40:20:0 and are both 100 % suitable at 27-30 C
        self.assertEqual(self.rec(18, 4, 40, Temperature=28)["recommended"], "proso_millet")
        self.assertEqual(self.rec(18, 4, 40, Temperature=30)["recommended"], "barnyard_millet")
        self.assertEqual(self.rec(18, 4, 40, Temperature=32)["recommended"], "barnyard_millet")

    def test_npk_dominates_environment(self):
        # freezing (cultivation 0 %) does not change which reference matches best
        warm, cold = self.rec(60, 20, 40), self.rec(60, 20, 40, Temperature=3)
        self.assertEqual(warm["recommended"], cold["recommended"])
        self.assertEqual(cold["cultivation_suitability"], 0)
        self.assertLessEqual(warm["match_score"] - cold["match_score"], 10.0001)
        self.assertTrue(any("not suitable for growing" in c for c in cold["caveats"]))

    def test_far_reading_is_weak_match_but_still_nearest(self):
        r = self.rec(300, 200, 400)  # far from every reference
        self.assertTrue(r["ok"])
        self.assertEqual(r["status"], "weak_match")
        self.assertIsNotNone(r["recommended"])

    def test_irrigation_setting_selects_references(self):
        r = self.rec(60, 20, 40, Irrigated="no")
        self.assertNotIn("irrigated", [c["condition"] for c in r["ranking"]])
        r = self.rec(40, 20, 20, Irrigated="yes")
        self.assertNotIn("rainfed", [c["condition"] for c in r["ranking"]])

    def test_only_verified_varieties_ranked(self):
        r = self.rec(17, 24, 49)
        self.assertEqual({c["variety"] for c in r["ranking"]}, {"pearl_millet", "proso_millet", "barnyard_millet"})
        self.assertEqual(len(r["unverified"]), 5)
        self.assertTrue(all(u["status"] == "UP-specific NPK reference not yet verified" for u in r["unverified"]))

    def test_invalid_readings_rejected(self):
        for bad in ({"N": 0, "P": 0, "K": 0, "pH": 6.5, "Temperature": 25},
                    {"N": 10, "P": 10, "K": 10, "pH": 14, "Temperature": 25},
                    {"N": -5, "P": 10, "K": 10, "pH": 6.5, "Temperature": 25},
                    {"N": "abc", "P": 10, "K": 10, "pH": 6.5, "Temperature": 25}):
            r = self.e.recommend(bad)
            self.assertFalse(r["ok"], bad)
            self.assertEqual(r["status"], "invalid_input")

    def test_rainfall_not_assessed_without_seasonal_value(self):
        r = self.rec(40, 20, 20)
        self.assertNotIn("seasonal rainfall", r["factors_assessed"])
        r = self.rec(40, 20, 20, Seasonal_Rainfall=450)
        self.assertIn("seasonal rainfall", r["factors_assessed"])

    def test_ecocrop_trapezoid(self):
        self.assertEqual(factor_score(25, 10, 20, 30, 40), 1.0)
        self.assertAlmostEqual(factor_score(15, 10, 20, 30, 40), 0.5)
        self.assertEqual(factor_score(45, 10, 20, 30, 40), 0.0)


class InferIntegrationTests(unittest.TestCase):
    def test_final_recommendation_is_always_a_millet(self):
        m = CropRecommendationModel()
        for npk in [(90, 42, 43), (20, 28, 56), (5, 5, 5), (300, 200, 400), (17, 24, 49), (120, 60, 200)]:
            r = m.predict_one({"N": npk[0], "P": npk[1], "K": npk[2], "pH": 6.5, "Temperature": 25,
                               "Humidity": 70, "Rainfall": 100})
            self.assertNotIn(r["crop"].lower(), CONVENTIONAL)
            self.assertIn("millet", r["crop"].lower())
            for key in ("crop", "confidence", "probabilities", "top3", "model_version"):
                self.assertIn(key, r)
            self.assertTrue(all("millet" in t["crop"].lower() for t in r["top3"]))


if __name__ == "__main__":
    unittest.main()
