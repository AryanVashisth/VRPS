"""Crop health upgrade of the disease page (crop_health_api.py, health_store.py, assistant.py,
module 6 crop_health.py / severity.py).

Run from pilot/dashboard:
    .venv/bin/python -m unittest discover -s tests -v

Uses real demo photos and the real model; the weather forecast is a fixed fake so the
results do not depend on the internet or the date.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "module_06_pearl_millet_disease" / "src"))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

import assistant  # noqa: E402
import llm  # noqa: E402
import crop_health as ch  # noqa: E402
from crop_health_api import build_router  # noqa: E402
from health_store import HealthStore, cell  # noqa: E402

DEMO = HERE.parent / "module_06_pearl_millet_disease" / "data" / "demo_images"
FARM = {"lat": 26.9124, "lon": 75.7873, "name": "test"}


def fake_hourly(days=7, rh=88.0, temp=25.0, wind=5.0, rain=0.0, pop=0):
    start = datetime.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    t = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(days * 24)]
    n = len(t)
    return {"time": t, "temperature_2m": [temp] * n, "relative_humidity_2m": [rh] * n,
            "precipitation": [rain] * n, "precipitation_probability": [pop] * n, "wind_speed_10m": [wind] * n}


class FakeWeather:
    def __init__(self, loc=FARM):
        self.location = loc


_MODEL = {}


def model():
    if "m" not in _MODEL:
        # load module 6's infer.py by path: several modules have an infer.py on sys.path
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "vrps_m06_infer_test", HERE.parent / "module_06_pearl_millet_disease" / "src" / "infer.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _MODEL["m"] = mod.PearlMilletDiseaseModel()
    return _MODEL["m"]


def make_client(hourly=None, loc=FARM, fetch=None, community_url=""):
    tmp = Path(tempfile.mkdtemp())
    store = HealthStore(tmp / "h.db")
    hourly = hourly or fake_hourly()

    def default_fetch(url, data=None, timeout=10):
        return {"hourly": hourly}

    app = FastAPI()
    r = build_router(model, FakeWeather(loc), store=store, fetch=fetch or default_fetch, community_url=community_url)
    app.include_router(r)
    return TestClient(app), store, r


def post_photo(c, name, field="main"):
    with open(DEMO / name, "rb") as fh:
        res = c.post("/api/health/scan", files={"file": (name, fh, "image/jpeg")}, data={"field": field})
    return res


class LogicTests(unittest.TestCase):
    def test_stage_scales_with_variety_duration(self):
        sow = (date.today() - timedelta(days=45)).isoformat()
        self.assertEqual(ch.growth_stage(sow)["stage"]["id"], "flowering")          # 85-day default
        self.assertEqual(ch.growth_stage(sow, duration_days=120)["stage"]["id"], "booting")
        self.assertEqual(ch.growth_stage(sow, override="tillering")["stage"]["id"], "tillering")
        self.assertIsNone(ch.growth_stage(None)["stage"])
        with self.assertRaises(ValueError):
            ch.growth_stage(sow, duration_days=10)

    def test_cost_uses_published_dose_and_only_typed_prices(self):
        c = ch.treatment_cost("metalaxyl_mancozeb", acres=2)
        self.assertAlmostEqual(c["quantity_g"], 500 * 2 * 0.404686, places=0)
        self.assertIsNone(c["total"])                                 # no price typed -> no money figure
        self.assertFalse(c["complete"])
        c = ch.treatment_cost("mancozeb_75wp", acres=1, sprays=2, price_per_kg=500, labour_days_per_acre=1, wage_per_day=300)
        self.assertAlmostEqual(c["product_cost"], 1000 * 0.404686 * 2 / 1000 * 500, places=1)
        self.assertEqual(c["labour_cost"], 600)
        with self.assertRaises(ValueError):
            ch.treatment_cost("not_a_product", acres=1)

    def test_dm_severity_follows_icrisat_scale(self):
        self.assertEqual(ch.dm_severity({"1": 10})["severity_pct"], 0.0)
        self.assertEqual(ch.dm_severity({"5": 10})["severity_pct"], 100.0)
        self.assertEqual(ch.dm_severity({"3": 10})["severity_pct"], 50.0)
        lo, hi = ch.dm_severity({"1": 15, "3": 5})["range_pct"]
        self.assertLess(lo, 12.5)
        self.assertGreater(hi, 12.5)
        with self.assertRaises(ValueError):
            ch.dm_severity({"1": 3})

    def test_yield_percent_is_scaled_from_the_published_maximum(self):
        # no measured severity -> no percentage, only the published context
        y = ch.yield_impact("Blast", {"yield_kg_ha": 1500})
        self.assertFalse(y["available"])
        self.assertIn("80%", y["context_en"])
        # blast: published maximum 80%, scaled by the share of leaf area affected
        y = ch.yield_impact("Blast", {"yield_kg_ha": 1500}, severity={"symptom_share": 0.25})
        self.assertTrue(y["available"])
        self.assertEqual(y["loss_pct"], 20.0)
        self.assertEqual(y["loss_range_pct"], [10.0, 20.0])
        self.assertEqual(y["loss_kg_ha_range"], [150, 300])
        self.assertEqual(y["kept_kg_ha_range"], [1200, 1350])
        # rust: the source says losses start only above 50% severity
        y = ch.yield_impact("Rust", None, severity={"symptom_share": 0.2})
        self.assertEqual(y["method"], "below_threshold")
        self.assertEqual(y["loss_range_pct"], [0.0, 0.0])
        y = ch.yield_impact("Rust", None, severity={"symptom_share": 0.8})
        self.assertEqual(y["method"], "scaled_from_photo")
        self.assertGreater(y["loss_pct"], 0)
        # downy mildew: plant counts beat the photo when both are available
        y = ch.yield_impact("Downy mildew", None, {"1": 16, "5": 4}, severity={"symptom_share": 0.9})
        self.assertEqual(y["method"], "icrisat_counts")
        self.assertEqual(y["loss_pct"], 20.0)

    def test_differential_needs_evidence(self):
        d = ch.differential(None, [])
        self.assertEqual(d["category"], "unknown")
        self.assertTrue(d["questions"])
        d = ch.differential({"status": "ok", "disease": "Healthy", "confidence": 0.97},
                            ["yellow_tips", "yellowing_older", "stunted"], soil={"fertility": "Less Fertile"})
        self.assertEqual(d["category"], "nutrient")
        self.assertEqual(d["nutrient_hints"][0]["nutrient"], "Nitrogen")
        d = ch.differential({"status": "ok", "disease": "Rust", "confidence": 0.95}, ["pustules"])
        self.assertEqual(d["category"], "fungal")
        d = ch.differential(None, ["wilting"], moisture={"level": "Low"})
        self.assertEqual(d["category"], "environmental")
        self.assertIn("bacterial", d["reasons"])                       # explains it cannot judge bacteria

    def test_trend_rules(self):
        self.assertIsNone(ch.trend([{"score": 90, "disease": "Rust"}])["trend"])
        self.assertEqual(ch.trend([{"score": 80, "disease": "Rust"}, {"score": 90, "disease": "Rust"}])["trend"], "improving")
        self.assertEqual(ch.trend([{"score": 90, "disease": "Rust"}, {"score": 88, "disease": "Rust"}])["trend"], "stable")
        self.assertEqual(ch.trend([{"score": 100, "disease": "Healthy"}, {"score": None, "disease": "Downy mildew"}])["trend"], "worsening")
        self.assertIsNone(ch.trend([{"score": 90, "disease": "Rust"}, {"score": None, "disease": "Rust"}])["trend"])

    def test_spray_flags_wind_rain_and_night(self):
        h = fake_hourly(wind=20)
        s = ch.spray_advice(h)
        self.assertTrue(all(r["status"] == "not_recommended" for r in s["hours"]))
        self.assertIsNone(s["next_window"])
        s = ch.spray_advice(fake_hourly(wind=4, temp=22, rh=60))
        day = [r for r in s["hours"] if 6 <= int(r["time"][11:13]) < 19]
        self.assertTrue(all(r["status"] == "suitable" for r in day))
        self.assertIsNotNone(s["next_window"])
        self.assertEqual(s["basis"], "project")

    def test_forecast_is_indicative_and_needs_weather(self):
        self.assertFalse(ch.spread_forecast("Downy mildew", None)["available"])
        self.assertFalse(ch.spread_forecast("Healthy", {"available": True})["available"])
        import risk
        f = ch.spread_forecast("Downy mildew", risk.assess(fake_hourly()), severity={"level": "high"})
        self.assertTrue(f["indicative"])
        self.assertEqual(f["level"], "high")
        self.assertTrue(any(t.get("symptoms_may_show_on") for t in f["timeline"]))   # 7-day cycle note


class AssistantTests(unittest.TestCase):
    def test_example_questions_map_to_intents(self):
        cases = {
            "Meri fasal mein ye bimari kyun ho rahi hai?": "why",
            "Iska ilaaj kya hai?": "treatment",
            "Kya meri fasal mein bimari fail sakti hai?": "spread",
            "Mujhe kitna kharcha aayega?": "cost",
            "Mujhe dobara kab scan karna chahiye?": "rescan",
            "मेरी फसल में यह बीमारी क्यों हो रही है?": "why",
            "Can I spray today?": "spray_weather",
        }
        for q, want in cases.items():
            self.assertEqual(assistant.detect_intent(q, "hi"), want, q)

    def test_answers_say_what_is_missing(self):
        a = assistant.answer("Iska ilaaj kya hai?", "hi", {})
        self.assertIn("स्कैन", a["text"])
        self.assertEqual(a["speech_lang"], "hi-IN")
        a = assistant.answer("how much will it cost", "en", {})
        self.assertIn("cost calculator is switched off", a["text"])


class ApiTests(unittest.TestCase):
    def test_scan_saves_history_with_severity_and_score(self):
        c, store, _ = make_client()
        r = post_photo(c, "healthy__PESGL_1.jpg")
        self.assertEqual(r.status_code, 200, r.text[:300])
        res = r.json()["result"]
        self.assertEqual(res["disease"], "Healthy")
        self.assertEqual(res["severity"]["level"], "none")
        self.assertGreaterEqual(res["health_score"]["score"], 95)   # a healthy leaf keeps its score
        self.assertIn("regions", res)
        self.assertTrue(res["scan_id"])
        r2 = post_photo(c, "sclerospora_graminicola__PESGL_SCLPGR_1.jpg")
        res2 = r2.json()["result"]
        self.assertEqual(res2["disease"], "Downy mildew")
        self.assertIsNone(res2["health_score"]["score"])               # green ear: not measurable, not invented
        self.assertEqual(res2["trend"]["trend"], "worsening")
        lst = c.get("/api/health/scans").json()["scans"]
        self.assertEqual([s["disease"] for s in lst], ["Downy mildew", "Healthy"])
        img = c.get(lst[0]["image_url"])
        self.assertEqual(img.headers["content-type"], "image/jpeg")
        self.assertTrue(c.patch(f"/api/health/scans/{lst[0]['id']}", json={"treatment": "rogued 20 plants"}).json()["ok"])
        self.assertEqual(c.get(f"/api/health/scans/{lst[0]['id']}").json()["treatment"], "rogued 20 plants")
        self.assertEqual(c.delete(f"/api/health/scans/{lst[1]['id']}").status_code, 200)
        self.assertEqual(len(c.get("/api/health/scans").json()["scans"]), 1)

    def test_saved_photo_drops_exif(self):
        _, store, _ = make_client()
        im = Image.new("RGB", (800, 600), (40, 140, 40))
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"
        buf = io.BytesIO()
        im.save(buf, "JPEG", exif=exif.tobytes())
        name = store.save_image(buf.getvalue())
        with Image.open(store.image_path(name)) as saved:
            self.assertEqual(len(saved.getexif()), 0)
            self.assertLessEqual(max(saved.size), 640)

    def test_rejects_non_images_and_tiny_images(self):
        c, _, _ = make_client()
        r = c.post("/api/health/scan", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
        self.assertEqual(r.status_code, 400)
        buf = io.BytesIO()
        Image.new("RGB", (20, 20)).save(buf, "PNG")
        r = c.post("/api/health/scan", files={"file": ("t.png", buf.getvalue(), "image/png")})
        self.assertEqual(r.status_code, 400)

    def test_forecast_treatment_spray_yield_after_scan(self):
        c, _, _ = make_client()
        post_photo(c, "sclerospora_graminicola__PESGL_SCLPGR_10.jpg")
        f = c.get("/api/health/forecast").json()
        self.assertTrue(f["forecast"]["available"])
        self.assertEqual(f["forecast"]["disease"], "Downy mildew")
        self.assertTrue(f["scenarios"]["available"])
        t = c.get("/api/health/treatment").json()
        self.assertIn("Metalaxyl 4% + Mancozeb 64% WP", [p["name"] for p in t["chemical"]])
        self.assertIsNone(t["pre_harvest_interval"])
        self.assertTrue(c.get("/api/health/spray").json()["available"])
        y = c.post("/api/health/yield", json={}).json()
        self.assertEqual(y["needs"], "dm_counts")   # green ear: no leaf area to scale from
        y = c.post("/api/health/yield", json={"dm_counts": {"1": 16, "5": 4}}).json()
        self.assertEqual(y["loss_pct"], 20.0)
        self.assertEqual(c.post("/api/health/yield", json={"dm_counts": {"1": 2}}).status_code, 400)

    def test_without_location_nothing_is_invented(self):
        c, _, _ = make_client(loc=None)
        post_photo(c, "sclerospora_graminicola__PESGL_SCLPGR_10.jpg")
        self.assertFalse(c.get("/api/health/forecast").json()["forecast"]["available"])
        self.assertFalse(c.get("/api/health/spray").json()["available"])
        self.assertEqual(c.post("/api/health/reports", json={"disease": "Rust", "consent": True}).status_code, 400)
        ctx = c.get("/api/health/context").json()
        self.assertFalse(ctx["soil"]["available"])
        self.assertFalse(ctx["moisture"]["available"])

    def test_offline_uses_saved_forecast_then_none(self):
        calls = {"n": 0}

        def flaky(url, data=None, timeout=10):
            calls["n"] += 1
            if calls["n"] > 1:
                raise OSError("offline")
            return {"hourly": fake_hourly()}

        c, _, r = make_client(fetch=flaky)
        self.assertTrue(c.get("/api/health/spray").json()["available"])
        r.forecast.at -= 3600                                            # older than the 30-min cache
        s = c.get("/api/health/spray").json()
        self.assertTrue(s["available"])
        self.assertTrue(s["stale"])
        r.forecast.at -= 2 * 24 * 3600                                   # older than 24 h: refused
        self.assertFalse(c.get("/api/health/spray").json()["available"])

    def test_reports_need_consent_store_grid_cell_and_never_say_outbreak(self):
        c, store, _ = make_client()
        self.assertEqual(c.post("/api/health/reports", json={"disease": "Rust", "consent": False}).status_code, 400)
        for _ in range(3):
            self.assertEqual(c.post("/api/health/reports", json={"disease": "Rust", "consent": True}).status_code, 200)
        reps = store.reports()
        self.assertEqual((reps[0]["cell_lat"], reps[0]["cell_lon"]), cell(FARM["lat"], FARM["lon"]))
        self.assertNotIn(FARM["lat"], [r["cell_lat"] for r in reps])
        a = c.get("/api/health/alerts").json()
        self.assertEqual(len(a["alerts"]), 1)
        self.assertEqual(a["alerts"][0]["label"], "cluster of unverified reports")
        self.assertNotIn("outbreak", str(a["alerts"]).lower())
        rid = reps[0]["id"]
        self.assertTrue(c.post(f"/api/health/reports/{rid}/verify", json={"status": "expert_verified"}).json()["ok"])
        self.assertEqual(c.get("/api/health/alerts").json()["alerts"][0]["label"], "verified cluster")

    def test_reports_sync_to_a_hub_dashboard(self):
        hub_client, hub_store, _ = make_client()

        def via_hub(url, data=None, timeout=10):
            if url.startswith("http://hub"):
                path = url[len("http://hub"):]
                resp = hub_client.post(path, json=data) if data is not None else hub_client.get(path)
                resp.raise_for_status()
                return resp.json()
            return {"hourly": fake_hourly()}

        c, store, r = make_client(fetch=via_hub, community_url="http://hub")
        c.post("/api/health/reports", json={"disease": "Blast", "consent": True})
        r.sync()
        self.assertEqual(store.pending(), [])
        self.assertEqual([x["origin"] for x in hub_store.reports()], ["remote"])
        self.assertEqual(hub_store.reports()[0]["cell_lat"], cell(FARM["lat"], FARM["lon"])[0])

    def test_failed_sync_stays_queued(self):
        def down(url, data=None, timeout=10):
            if url.startswith("http://hub"):
                raise OSError("no network")
            return {"hourly": fake_hourly()}

        c, store, r = make_client(fetch=down, community_url="http://hub")
        c.post("/api/health/reports", json={"disease": "Blast", "consent": True})
        r.sync()
        pend = store.pending()
        self.assertEqual(len(pend), 1)
        self.assertGreaterEqual(pend[0]["attempts"], 1)

    def test_expert_request_and_answer(self):
        c, _, _ = make_client()
        post_photo(c, "exserohilum_rostratum__PESGL_DRECRO_1.jpg")
        res = c.post("/api/health/consultations", json={"symptoms": ["spots_lesions"], "details": "spots on many plants"}).json()
        self.assertEqual(res["contact"]["kisan_call_centre"], "1800-180-1551")
        lst = c.get("/api/health/consultations").json()["consultations"]
        self.assertEqual(lst[0]["ai"]["disease"], "Blast")
        self.assertEqual(c.post(f"/api/health/consultations/{res['id']}/answer",
                                json={"expert_name": "KVK", "diagnosis": "Exserohilum leaf spot"}).status_code, 200)
        self.assertEqual(c.get("/api/health/consultations").json()["consultations"][0]["status"], "answered")

    def test_profile_and_assistant_use_real_data(self):
        c, _, _ = make_client()
        sow = (date.today() - timedelta(days=20)).isoformat()
        self.assertEqual(c.put("/api/health/profile", json={"sowing_date": sow, "acres": 3}).status_code, 200)
        self.assertEqual(c.put("/api/health/profile", json={"sowing_date": "18/12/2026"}).status_code, 400)
        self.assertEqual(c.get("/api/health/calendar").json()["stage"]["id"], "vegetative")
        post_photo(c, "sclerospora_graminicola__PESGL_SCLPGR_1.jpg")
        a = c.post("/api/health/assistant", json={"question": "Kya meri fasal mein bimari fail sakti hai?", "lang": "hi"}).json()
        self.assertEqual(a["intent"], "spread")
        self.assertIn("forecast", a["used"])
        a = c.post("/api/health/assistant", json={"question": "what stage is my crop", "lang": "en"}).json()
        self.assertIn("Day 20", a["text"])

    def test_projection_draws_two_futures_from_the_saved_photo(self):
        c, _, _ = make_client()
        sid = post_photo(c, "exserohilum_rostratum__PESGL_DRECRO_1.jpg").json()["result"]["scan_id"]
        p = c.get(f"/api/health/projection/{sid}").json()
        self.assertTrue(p["available"])
        self.assertEqual(len(p["no_action"]), 3)
        self.assertEqual(len(p["with_care"]), 3)
        # the drawing must move in opposite directions and say what it is
        self.assertGreater(p["no_action"][-1]["symptom_share"], p["today"]["symptom_share"])
        self.assertLess(p["with_care"][-1]["symptom_share"], p["today"]["symptom_share"])
        self.assertIn("not photographs", p["warning_en"])
        self.assertEqual(p["basis"], "project")
        img = c.get(p["no_action"][0]["url"])
        self.assertEqual(img.status_code, 200)
        self.assertEqual(img.headers["content-type"], "image/png")
        self.assertEqual(c.get(f"/api/health/projection/{sid}/no_action/9.png").status_code, 404)
        self.assertEqual(c.get(f"/api/health/projection/{sid}/other/0.png").status_code, 404)

    def test_projection_refused_for_healthy_and_unmeasurable_photos(self):
        c, _, _ = make_client()
        sid = post_photo(c, "healthy__PESGL_1.jpg").json()["result"]["scan_id"]
        self.assertFalse(c.get(f"/api/health/projection/{sid}").json()["available"])
        sid = post_photo(c, "sclerospora_graminicola__PESGL_SCLPGR_1.jpg").json()["result"]["scan_id"]
        p = c.get(f"/api/health/projection/{sid}").json()
        self.assertFalse(p["available"])
        self.assertIn("could not be measured", p["reason_en"])
        self.assertEqual(c.get("/api/health/projection/nosuchscan").status_code, 404)

    def test_live_camera_reuses_field_app_quality_check(self):
        c, _, _ = make_client()
        r = c.get("/api/health/quality.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("export function check", r.text)
        self.assertIn("min_leaf_share", c.get("/api/health/quality-limits").json()["limits"])


class FakeBlock:
    type = "text"

    def __init__(self, text):
        self.text = text


class FakeMessage:
    stop_reason = "end_turn"
    model = "claude-opus-5-5"

    def __init__(self, text):
        self.content = [FakeBlock(text)]


class FakeMessages:
    def __init__(self, box):
        self.box = box

    def create(self, **kw):
        self.box.append(kw)
        if self.box[0] == "boom":
            raise RuntimeError("the SDK blew up")
        return FakeMessage("Ye blast jaisa dikh raha hai. Pehle rogue karein.")


class FakeAnthropic:
    """Enough of the SDK for the router: records the request, returns one answer."""

    AuthenticationError = type("AuthenticationError", (Exception,), {})
    RateLimitError = type("RateLimitError", (Exception,), {})
    APIStatusError = type("APIStatusError", (Exception,), {})
    APIConnectionError = type("APIConnectionError", (Exception,), {})

    def __init__(self, box):
        self.box = box

    def Anthropic(self, **kw):  # noqa: N802  - mirrors the SDK's class name
        box = self.box
        return type("Client", (), {"messages": FakeMessages(box)})()


class LlmAssistantTests(unittest.TestCase):
    """The conversational assistant, with the SDK stubbed out (no network, no key)."""

    def setUp(self):
        self.box = []
        self.fake = FakeAnthropic(self.box)
        sys.modules["anthropic"] = self.fake
        self._env = {k: os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "VRPS_LLM")}
        os.environ["ANTHROPIC_API_KEY"] = "sk-ant-test"
        os.environ.pop("VRPS_LLM", None)

    def tearDown(self):
        sys.modules.pop("anthropic", None)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_status_reports_which_assistant_is_answering(self):
        c, _, _ = make_client()
        self.assertEqual(c.get("/api/health/assistant/status").json()["engine"], "claude")
        os.environ["VRPS_LLM"] = "off"
        st = c.get("/api/health/assistant/status").json()
        self.assertEqual(st["engine"], "offline")
        self.assertIn("switched off", st["reason"])

    def test_answer_is_grounded_in_this_farm_and_keeps_the_conversation(self):
        c, _, _ = make_client()
        post_photo(c, "exserohilum_rostratum__PESGL_DRECRO_1.jpg")
        r = c.post("/api/health/assistant", json={
            "question": "aur agar main kuch na karun?", "lang": "hi",
            "history": [{"role": "user", "text": "iska ilaaj kya hai"},
                        {"role": "assistant", "text": "Carbendazim 500 g/ha."}]}).json()
        self.assertEqual(r["engine"], "claude")
        self.assertIn("blast", r["text"].lower())
        self.assertEqual(r["speech_lang"], "hi-IN")
        sent = self.box[-1]
        # the farm's own measurements travel with the first message, the history after it
        first = sent["messages"][0]["content"]
        self.assertIn("FARM DATA", first)
        self.assertIn("iska ilaaj kya hai", first)
        self.assertEqual([m["role"] for m in sent["messages"]], ["user", "assistant", "user"])
        self.assertEqual(sent["messages"][-1]["content"], "aur agar main kuch na karun?")
        self.assertIn("Never invent a pesticide", sent["system"][0]["text"])
        # the pack carries the modules' live readings, and no image bytes
        pack = first.split("FARM DATA (JSON, this farm only):\n", 1)[1]
        for key in ("\"stage\"", "\"forecast\"", "\"treatment\"", "\"scan\"", "\"sources\""):
            self.assertIn(key, pack)
        self.assertNotIn("\"image\"", pack)

    def test_a_broken_sdk_falls_back_to_the_fixed_answers(self):
        c, _, _ = make_client()
        self.box.append("boom")
        r = c.post("/api/health/assistant", json={"question": "Can I spray today?", "lang": "en"}).json()
        self.assertEqual(r["engine"], "offline")
        self.assertIn("blew up", r["engine_note"])
        self.assertIn("Spraying now", r["text"])

    def test_without_a_key_the_keyword_assistant_answers_and_says_so(self):
        c, _, _ = make_client()
        os.environ.pop("ANTHROPIC_API_KEY", None)
        os.environ["VRPS_LLM"] = "off"
        r = c.post("/api/health/assistant", json={"question": "Can I spray today?", "lang": "en"}).json()
        self.assertEqual(r["engine"], "offline")
        self.assertEqual(r["intent"], "spray_weather")
        self.assertEqual(self.box, [])


class OfflineBrainTests(unittest.TestCase):
    """The assistant with no model at all: understanding, the book, follow-ups."""

    def ctx(self):
        return {"scan": {"result": {"status": "ok", "disease": "Blast", "confidence": 0.95,
                                    "severity": {"level": "trace", "symptom_share": 0.03},
                                    "advice": {"what_en": "Fungus Magnaporthe grisea.", "do_en": ["Spray carbendazim."],
                                               "disclaimer_en": "Check the label."}}},
                "forecast": {"available": True, "disease": "Blast", "level": "moderate",
                             "timeline": [{"favourable": True}] * 7},
                "stage": ch.growth_stage("2026-11-05"),
                "soil": {"available": True, "n": 39, "p": 54, "k": 109, "fertility": "Fertile"},
                "moisture": {"available": True, "value_pct": 22, "level": "dry"},
                "spray": {"available": True, "now": {"status": "suitable", "reasons": []}, "next_window": None},
                "treatment": ch.treatment_plan("Blast", ch.growth_stage("2026-11-05")["stage"]),
                "timeline": {"series": [{"score": 60}, {"score": 55}], "trend": {"trend": "worsening"}},
                "weather_ok": {"ok": True}}

    def test_every_question_type_reaches_its_own_answer(self):
        c = self.ctx()
        want = {
            "what is wrong with my crop": "result", "how do I treat it": "treatment",
            "can I spray today": "spray_weather", "will it spread to my other plants": "spread",
            "what if I do nothing": "future", "how much yield will I lose": "yield",
            "how much carbendazim per acre": "dose", "can I control it without chemicals": "organic",
            "do I need to water the field": "water", "what is my soil npk": "soil",
            "which stage is my crop in": "stage", "what insects should I watch for": "pest",
            "is spraying dangerous for me": "safety", "how do I take a good photo": "scan",
            "when should I scan again": "rescan", "has my field been getting better": "history",
            "how do I talk to an expert": "expert", "who are you": "identity", "hello": "greeting",
            "tell me about zinc deficiency": "about",
        }
        seen = {}
        for q, topic in want.items():
            a = assistant.answer(q, "en", c)
            seen[q] = a["intent"]
            self.assertTrue(a["text"], q)
        self.assertEqual(seen, want)
        # ...and the answers differ from each other, which was the whole complaint
        texts = {assistant.answer(q, "en", c)["text"] for q in want}
        self.assertGreaterEqual(len(texts), len(want) - 1)

    def test_hindi_and_hinglish_reach_the_same_answers(self):
        c = self.ctx()
        for q, topic in {"iska ilaaj kya hai": "treatment", "aaj chhidkav karu kya": "spray_weather",
                         "kitni dava daalni hai": "dose", "bina dawa ke kaise rokun": "organic",
                         "paani dena chahiye": "water", "दोबारा कब स्कैन करूँ": "rescan",
                         "जिंक की कमी कैसे ठीक करें": "nutrient", "मिट्टी में कितना नाइट्रोजन है": "soil",
                         "कुछ न करूँ तो क्या होगा": "future"}.items():
            a = assistant.answer(q, "hi", c)
            self.assertEqual(a["intent"], topic, q)
            self.assertEqual(a["speech_lang"], "hi-IN")

    def test_a_follow_up_keeps_the_subject(self):
        c = self.ctx()
        first = assistant.answer("what is wrong with my crop", "en", c)
        second = assistant.answer("and how do I stop it", "en", c, first["state"])
        self.assertEqual(second["intent"], "treatment")
        third = assistant.answer("how much?", "en", c, second["state"])
        self.assertEqual(third["intent"], "dose")
        self.assertIn("g/ha", third["text"])

    def test_an_unknown_question_asks_back_instead_of_reciting_a_menu(self):
        a = assistant.answer("qwerty zxcvb", "en", self.ctx())
        self.assertIsNone(a["intent"])
        self.assertTrue(a["text"])

    def test_the_book_answers_what_no_topic_covers(self):
        a = assistant.answer("sclerotia in the harvested grain", "en", self.ctx())
        self.assertIn("knowledge base", a["used"])
        self.assertIn("sclerotia", a["text"].lower())

    def test_nothing_is_invented_when_the_data_is_missing(self):
        bare = {"scan": None, "forecast": {"available": False, "reason_en": "no scan"}, "stage": {},
                "soil": None, "moisture": None, "spray": None}
        for q in ("what is wrong with my crop", "do I need to water the field", "what is my soil npk",
                  "can I spray today"):
            t = assistant.answer(q, "en", bare)["text"].lower()
            self.assertTrue(any(w in t for w in ("no ", "not ", "enter", "set ")), (q, t))


class ScoreAndMarginTests(unittest.TestCase):
    """The two things the farmer spotted: a high score on a sick leaf, and a hidden second guess."""

    def test_a_diseased_leaf_cannot_score_like_a_healthy_one(self):
        sick = ch.health_score({"status": "ok", "disease": "Blast"}, {"available": True, "symptom_share": 0.03},
                               {"level": "trace"})
        well = ch.health_score({"status": "ok", "disease": "Healthy"}, {"available": True, "symptom_share": 0.0}, None)
        self.assertEqual(well["score"], 100)
        self.assertLessEqual(sick["score"], 60)
        self.assertTrue(any("Blast" in b["why_en"] for b in sick["breakdown"]))
        severe = ch.health_score({"status": "ok", "disease": "Blast"}, {"available": True, "symptom_share": 0.5},
                                 {"level": "high"})
        self.assertLess(severe["score"], sick["score"])
        dm = ch.health_score({"status": "ok", "disease": "Downy mildew"}, {"available": True, "symptom_share": 0.03},
                             {"level": "trace"})
        self.assertLess(dm["score"], sick["score"])          # systemic: no recovery
        self.assertEqual(sick["basis"], "project")

    def test_two_close_classes_are_never_reported_as_one_diagnosis(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "vrps_m06_infer_margin", str(HERE.parent / "module_06_pearl_millet_disease" / "src" / "infer.py"))
        infer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(infer)
        self.assertLessEqual(infer.MIN_MARGIN, 0.25)
        self.assertGreater(infer.MIN_MARGIN, 0.0)


if __name__ == "__main__":
    unittest.main()
