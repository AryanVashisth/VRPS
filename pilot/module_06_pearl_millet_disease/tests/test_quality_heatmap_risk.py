"""Tests for the v2.2 additions: photo quality, Grad-CAM heatmap, advice, weather risk.

    python3 -m pytest -q tests/test_quality_heatmap_risk.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import heatmap as hm  # noqa: E402
import quality  # noqa: E402
import risk  # noqa: E402
from infer import BAD_PHOTO, PearlMilletDiseaseModel  # noqa: E402

DEMO = sorted((ROOT / "data" / "demo_images").glob("*.jpg"))


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = next(p for p in DEMO if "healthy" in p.name)
        cls.limits = quality.limits()

    def test_real_photo_passes(self):
        for p in DEMO:
            with self.subTest(photo=p.name):
                self.assertTrue(quality.check(p)["ok"], quality.check(p))

    def test_blur_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.jpg"
            Image.open(self.good).filter(ImageFilter.GaussianBlur(8)).save(p, quality=92)
            r = quality.check(p)
            self.assertFalse(r["ok"])
            self.assertIn("blurred", r["problems"])
            self.assertTrue(any("still" in a for a in r["advice"]))

    def test_dark_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "d.jpg"
            ImageEnhance.Brightness(Image.open(self.good)).enhance(0.1).save(p, quality=92)
            self.assertIn("dark", quality.check(p)["problems"])

    def test_bright_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.jpg"
            ImageEnhance.Brightness(Image.open(self.good)).enhance(3.5).save(p, quality=92)
            self.assertIn("bright", quality.check(p)["problems"])

    def test_leaf_too_far_is_caught(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.open(self.good).convert("RGB")
            w, h = im.size
            canvas = Image.new("RGB", (w, h), (130, 128, 125))
            canvas.paste(im.resize((w // 8, h // 8)), (w // 2, h // 2))
            p = Path(d) / "f.jpg"
            canvas.save(p, quality=92)
            self.assertIn("far", quality.check(p)["problems"])

    def test_limits_come_from_calibration_file(self):
        f = ROOT / "artifacts" / "quality.json"
        self.assertTrue(f.exists(), "artifacts/quality.json missing: run src/calibrate_quality.py")
        cfg = json.loads(f.read_text())
        self.assertEqual(set(cfg["limits"]), set(quality.DEFAULT_LIMITS))
        self.assertGreater(cfg["photos_measured"], 1000)

    def test_every_problem_has_advice(self):
        self.assertEqual(set(quality.MESSAGES), {"blurred", "dark", "bright", "glare", "far"})


class InferGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = PearlMilletDiseaseModel()
        cls.good = next(p for p in DEMO if "healthy" in p.name)

    def test_bad_photo_short_circuits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.jpg"
            Image.open(self.good).filter(ImageFilter.GaussianBlur(10)).save(p, quality=92)
            r = self.m.predict_from_image(p)
            self.assertEqual(r["status"], "bad_photo")
            self.assertEqual(r["disease"], BAD_PHOTO)
            self.assertIsNone(r["confidence"])
            self.assertEqual(r["probabilities"], {})     # no disease guessed from a bad photo
            self.assertIn("blurred", r["quality"]["problems"])

    def test_quality_can_be_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.jpg"
            Image.open(self.good).filter(ImageFilter.GaussianBlur(10)).save(p, quality=92)
            r = self.m.predict_from_image(p, check_quality=False)
            self.assertNotEqual(r["status"], "bad_photo")

    def test_good_photo_still_predicts_and_reports_quality(self):
        r = self.m.predict_from_image(self.good)
        self.assertEqual(r["status"], "ok")
        self.assertTrue(r["quality"]["ok"])

    def test_advice_only_when_asked(self):
        self.assertNotIn("advice", self.m.predict_from_image(self.good))
        r = self.m.predict_from_image(self.good, explain=True)
        self.assertIn("advice", r)
        self.assertTrue(r["advice"]["do_en"])
        self.assertTrue(r["advice"]["do_hi"])
        self.assertTrue(r["advice"]["disclaimer_en"])


class AdviceContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = json.loads((ROOT / "artifacts" / "disease_advice.json").read_text())

    def test_every_model_class_has_advice(self):
        classes = json.loads((ROOT / "artifacts" / "disease_v2.json").read_text())["millet_classes"]
        for c in classes:
            self.assertIn(c, self.cfg["diseases"], f"no advice written for {c}")

    def test_english_and_hindi_match_in_length(self):
        for name, d in self.cfg["diseases"].items():
            with self.subTest(disease=name):
                self.assertEqual(len(d["do_en"]), len(d["do_hi"]))
                for k in ("name", "what"):
                    self.assertTrue(d[f"{k}_en"] and d[f"{k}_hi"])

    def test_treatment_advice_is_sourced(self):
        ids = {s["id"] for s in self.cfg["sources"]}
        for name, d in self.cfg["diseases"].items():
            if name == "Healthy":
                continue
            with self.subTest(disease=name):
                self.assertTrue(d["sources"], f"{name} advice cites no source")
                self.assertTrue(set(d["sources"]) <= ids)

    def test_sources_have_titles_and_urls(self):
        for s in self.cfg["sources"]:
            self.assertTrue(s["title"] and s["url"].startswith("http"))


class HeatmapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = PearlMilletDiseaseModel()
        cls.w = hm.CamWeights(ROOT / "artifacts" / "disease_v2.onnx")
        cls.photo = next(p for p in DEMO if "sclerospora" in p.name)
        x = cls.m._tensor(cls.photo)
        cls.logits, _, cls.feats = cls.m.session.run(["logits", "embedding", "features"], {"image": x})

    def test_model_exposes_feature_map(self):
        self.assertTrue(self.m.has_features)
        self.assertEqual(self.feats.shape[1:], (960, 7, 7))

    def test_cam_is_normalised_and_non_negative(self):
        m = hm.cam(self.feats[0], 3, self.w)
        self.assertEqual(m.shape, (7, 7))
        self.assertGreaterEqual(m.min(), 0.0)
        self.assertAlmostEqual(float(m.max()), 1.0, places=5)

    def test_gradient_matches_numerical_gradient(self):
        """The closed-form Grad-CAM weights must equal a finite-difference gradient."""
        f = self.feats[0]
        cls = int(self.logits[0].argmax())
        g = self.w.channel_weights(f, cls)

        def logit(a):
            z = self.w.embed_w @ a + self.w.embed_b
            h = z * np.clip(z + 3, 0, 6) / 6          # hardswish
            return float(self.w.head_w[cls] @ h)

        a0 = f.mean(axis=(1, 2))
        rng = np.random.RandomState(0)
        for k in rng.choice(len(a0), 12, replace=False):
            step = 1e-3
            a1, a2 = a0.copy(), a0.copy()
            a1[k] += step
            a2[k] -= step
            num = (logit(a1) - logit(a2)) / (2 * step)
            self.assertAlmostEqual(num, float(g[k]), places=2,
                                   msg=f"channel {k}: closed form {g[k]} vs numerical {num}")

    def test_overlay_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "h.png"
            r = self.m.predict_from_image(self.photo, heatmap_path=out)
            self.assertTrue(out.exists() and out.stat().st_size > 1000)
            self.assertIn("border_share", r["heatmap"])
            self.assertTrue(0.0 <= r["heatmap"]["border_share"] <= 1.0)

    def test_attention_is_not_mostly_on_the_border(self):
        """The outer ring is 44% of the area; a model reading the leaf scores below that."""
        m = hm.upsample(hm.cam(self.feats[0], int(self.logits[0].argmax()), self.w), (224, 224))
        self.assertLess(hm.attention_stats(m)["border_share"], 0.44)


class RiskTests(unittest.TestCase):
    def hours(self, temp, rh, days=4, hour_values=None):
        times, t, h = [], [], []
        for d in range(days):
            for k in range(24):
                times.append(f"2026-07-{d + 1:02d}T{k:02d}:00")
                t.append(temp)
                h.append(rh)
        return {"time": times, "temperature_2m": t, "relative_humidity_2m": h,
                "precipitation": [0.0] * len(times)}

    def test_downy_mildew_high_in_its_window(self):
        out = risk.assess(self.hours(25, 88))
        self.assertEqual(out["diseases"]["Downy mildew"]["level"], "high")
        self.assertIn("Walk the field", out["diseases"]["Downy mildew"]["message_en"])

    def test_dry_weather_is_low_for_all(self):
        out = risk.assess(self.hours(35, 30))
        for name, d in out["diseases"].items():
            self.assertEqual(d["level"], "low", name)

    def test_blast_needs_higher_humidity_than_downy_mildew(self):
        out = risk.assess(self.hours(27, 88))     # 88% suits downy mildew, not blast (>90)
        self.assertEqual(out["diseases"]["Downy mildew"]["level"], "high")
        self.assertEqual(out["diseases"]["Blast"]["level"], "low")

    def test_rust_only_counts_night_hours(self):
        d = self.hours(15, 95)
        day_only = {**d, "time": [t.replace("T00", "T12").replace("T01", "T13") for t in d["time"]]}
        out_all = risk.assess(d)
        self.assertEqual(out_all["diseases"]["Rust"]["level"], "high")
        # all hours moved into the afternoon -> no night hours -> not favourable
        noon = {"time": [f"2026-07-{i // 24 + 1:02d}T12:00" for i in range(96)],
                "temperature_2m": [15] * 96, "relative_humidity_2m": [95] * 96,
                "precipitation": [0.0] * 96}
        self.assertEqual(risk.assess(noon)["diseases"]["Rust"]["level"], "low")
        self.assertTrue(out_all["diseases"]["Rust"]["estimated"])  # dew is a proxy, flagged

    def test_empty_forecast_is_handled(self):
        out = risk.assess({"time": [], "temperature_2m": [], "relative_humidity_2m": []})
        self.assertFalse(out["available"])

    def test_never_claims_the_disease_is_present(self):
        out = risk.assess(self.hours(25, 88))
        for d in out["diseases"].values():
            self.assertNotIn("has", d["message_en"].lower().split())
        self.assertIn("not that the disease is present", out["disclaimer_en"])

    def test_thresholds_are_quoted_from_the_source(self):
        cfg = risk.thresholds()
        self.assertIn("icrisat", cfg["source"]["url"])
        for name, spec in cfg["diseases"].items():
            with self.subTest(disease=name):
                self.assertTrue(spec["quote"], f"{name} has no quote from the bulletin")
                self.assertTrue(spec["source_section"])
        self.assertIn("not numbers given in the source", cfg["rule"]["caveat_en"])



class HeatmapDependencyTests(unittest.TestCase):
    """The dashboard's environment has onnxruntime but not the `onnx` package. A heatmap
    that needs `onnx` made every photo fail there (16 Dec 2026). These keep it fixed."""

    def test_heatmap_works_without_the_onnx_package(self):
        import subprocess
        code = (
            "import sys; sys.modules['onnx'] = None\n"          # any `import onnx` now fails
            f"sys.path.insert(0, {str(ROOT / 'src')!r})\n"
            "from infer import PearlMilletDiseaseModel\n"
            "import tempfile, pathlib\n"
            "out = pathlib.Path(tempfile.mkdtemp()) / 'h.png'\n"
            f"r = PearlMilletDiseaseModel().predict_from_image({str(next(p for p in DEMO if 'healthy' in p.name))!r}, "
            "explain=True, heatmap_path=out)\n"
            "assert 'heatmap_error' not in r, r.get('heatmap_error')\n"
            "assert r.get('heatmap') and out.exists(), r\n"
            "print('ok')\n")
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        self.assertIn("ok", res.stdout)

    def test_cache_matches_the_model_file(self):
        z = np.load(ROOT / "artifacts" / "cam_weights.npz", allow_pickle=False)
        self.assertEqual(str(z["source_sha256"]), hm._sha256(ROOT / "artifacts" / "disease_v2.onnx"),
                         "cam_weights.npz is stale: run `python -m src.heatmap --export`")

    def test_stale_cache_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "other.onnx"
            fake.write_bytes(b"not the shipped model")
            with self.assertRaises(RuntimeError):
                hm.CamWeights(onnx_path=fake)

    def test_heatmap_failure_does_not_lose_the_diagnosis(self):
        m = PearlMilletDiseaseModel()
        def broken(*a, **k):
            raise RuntimeError("simulated heatmap failure")
        m.save_heatmap = broken
        good = next(p for p in DEMO if "healthy" in p.name)
        with tempfile.TemporaryDirectory() as d:
            r = m.predict_from_image(good, explain=True, heatmap_path=Path(d) / "h.png")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["disease"], "Healthy")
        self.assertNotIn("heatmap", r)
        self.assertIn("simulated", r["heatmap_error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
