"""Tests for the NPK automation (CSV upload, shared pipeline, history, export, weather, Arduino).

Run from pilot/dashboard:
    python3 -m unittest discover -s tests -v

Arduino tests use SIMULATED serial lines and mock ports. They do not prove the
physical board works; that still needs a real USB test.
"""
from __future__ import annotations

import csv
import io
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app as dashboard  # noqa: E402  (real app: real ONNX models)
from arduino import ArduinoReader, find_arduino_port  # noqa: E402
from automation_api import build_router  # noqa: E402
from csv_input import detect_columns, read_csv  # noqa: E402
from history import COLUMNS, History  # noqa: E402
from pipeline import Pipeline  # noqa: E402
from weather import Weather  # noqa: E402

NPK_LOG = HERE.parents[1] / "Sensor logs" / "NPK LOG.csv"
PREDICT = dashboard._live_predict


def fake_api_reply(temp=24.0, hum=60.0, rain_days=30, rain_each=2.0):
    return {"current": {"time": "2026-12-03T10:00", "temperature_2m": temp, "relative_humidity_2m": hum},
            "daily": {"precipitation_sum": [rain_each] * rain_days + [0.0]}}


class FakeWeather:
    """Stands in for Weather in pipeline tests."""

    def __init__(self, available=True):
        self.data = {"temperature_c": 24.0, "humidity_pct": 60.0, "rainfall_mm": 60.0,
                     "rainfall_note": "total of the last 30 days", "available": True}
        if not available:
            self.data = {"temperature_c": None, "humidity_pct": None, "rainfall_mm": None,
                         "rainfall_note": "", "available": False}

    def current(self):
        return dict(self.data)


def tmp_history():
    return History(Path(tempfile.mkdtemp()) / "h.db")


# ------------------------------------------------------------------ CSV reading
class CsvTests(unittest.TestCase):
    def test_column_name_variations(self):
        cols = detect_columns(["﻿Area", "Timestamp", "Nitrogen (mg/kg)", "Phosphorous", "Potassium", "Quality Flag"])
        self.assertEqual(cols["N"], "Nitrogen (mg/kg)")
        self.assertEqual(cols["P"], "Phosphorous")
        self.assertEqual(cols["K"], "Potassium")
        self.assertEqual(cols["flag"], "Quality Flag")
        self.assertEqual(cols["area"], "﻿Area")
        cols = detect_columns(["n", "P", "K", "pH", "temp", "RH", "Rainfall"])
        self.assertEqual({k: cols[k] for k in ("N", "P", "K", "ph", "temperature", "humidity", "rainfall")},
                         {"N": "n", "P": "P", "K": "K", "ph": "pH", "temperature": "temp", "humidity": "RH", "rainfall": "Rainfall"})
        cols = detect_columns(["Phosphorus", "Potassium", "Nitrogen"])
        self.assertEqual(cols["P"], "Phosphorus")

    def test_real_npk_log(self):
        out = read_csv(NPK_LOG.read_bytes())
        self.assertEqual(out["total_rows"], 212)
        self.assertEqual(len(out["valid"]) + len(out["rejected"]), 212)
        reasons = {r["reason"] for r in out["rejected"]}
        self.assertTrue(any("quality flag" in r for r in reasons))
        # every flag-1 row with non-zero NPK is kept
        for r in out["valid"]:
            self.assertNotEqual(r["flag"], "0")

    def test_empty_file(self):
        for data in (b"", b"   \n\n"):
            with self.assertRaisesRegex(ValueError, "empty"):
                read_csv(data)

    def test_header_only(self):
        with self.assertRaisesRegex(ValueError, "no data rows"):
            read_csv(b"N,P,K\n")

    def test_missing_columns(self):
        with self.assertRaisesRegex(ValueError, "Potassium|K"):
            read_csv(b"Nitrogen,Phosphorus,Moisture\n1,2,3\n")

    def test_invalid_values_and_malformed_rows(self):
        data = b"N,P,K,pH\n10,20,30,6.1\nabc,20,30,6\n10,20\n0,0,0,6\n10,20,5000,6\n,20,30,6\n11,21,31,\n"
        out = read_csv(data)
        self.assertEqual(out["total_rows"], 7)
        self.assertEqual([r["row"] for r in out["valid"]], [2, 8])
        reasons = " | ".join(r["reason"] for r in out["rejected"])
        for text in ("not a number", "fields", "all 0", "outside", "missing"):
            self.assertIn(text, reasons)

    def test_binary_garbage(self):
        with self.assertRaises(ValueError):
            read_csv(bytes(range(256)) * 10)

    def test_semicolon_delimiter(self):
        out = read_csv(b"N;P;K\n10;20;30\n")
        self.assertEqual(len(out["valid"]), 1)


# ------------------------------------------------------------------ pipeline
class PipelineTests(unittest.TestCase):
    def test_uses_existing_models_with_exact_features(self):
        p = Pipeline(PREDICT, tmp_history(), FakeWeather())
        rec = p.process({"N": "19", "P": "27", "K": "55"}, "CSV Upload")
        # compare with calling the existing models directly
        fert = PREDICT("module_01_soil_fertility", {"N": 19, "P": 27, "K": 55, "ph": 6.5, "ec": None, "oc": None,
                                                     "S": None, "zn": None, "fe": None, "cu": None, "Mn": None, "B": None})
        crop = PREDICT("module_03_crop_recommendation", {"N": 19, "P": 27, "K": 55, "pH": 6.5, "Temperature": 24.0,
                                                          "Humidity": 60.0, "Rainfall": 60.0})
        self.assertEqual(rec["soil_fertility"], fert["fertility"])
        self.assertEqual(rec["recommended_crop"], crop["crop"])
        self.assertEqual(rec["soil_ph"], 6.5)
        self.assertEqual(rec["ph_source"], "default 6.5")
        self.assertEqual(rec["data_status"], "ok")

    def test_same_input_same_prediction_any_source(self):
        p = Pipeline(PREDICT, tmp_history(), FakeWeather())
        a = p.process({"N": 40, "P": 30, "K": 60}, "CSV Upload")
        b = p.process({"N": 40.0, "P": 30.0, "K": 60.0}, "Arduino")
        for key in ("soil_fertility", "fertility_confidence", "recommended_crop", "crop_confidence"):
            self.assertEqual(a[key], b[key])

    def test_reading_values_are_not_overwritten(self):
        p = Pipeline(PREDICT, tmp_history(), FakeWeather())
        rec = p.process({"N": 40, "P": 30, "K": 60, "ph": "7.2", "temperature": "30", "humidity": "40", "rainfall": "150"}, "CSV Upload")
        self.assertEqual((rec["soil_ph"], rec["temperature_c"], rec["humidity_pct"], rec["rainfall_mm"]), (7.2, 30.0, 40.0, 150.0))
        self.assertEqual((rec["ph_source"], rec["weather_source"], rec["rainfall_source"]), ("reading", "reading", "reading"))

    def test_invalid_optional_value_falls_back(self):
        p = Pipeline(PREDICT, tmp_history(), FakeWeather())
        rec = p.process({"N": 40, "P": 30, "K": 60, "ph": "99"}, "CSV Upload")
        self.assertEqual(rec["soil_ph"], 6.5)

    def test_no_weather_means_no_crop_and_no_invented_values(self):
        h = tmp_history()
        p = Pipeline(PREDICT, h, FakeWeather(available=False))
        rec = p.process({"N": 40, "P": 30, "K": 60}, "CSV Upload")
        self.assertIsNotNone(rec["soil_fertility"])
        self.assertIsNone(rec["recommended_crop"])
        self.assertIsNone(rec["temperature_c"])
        self.assertIsNone(rec["rainfall_mm"])
        self.assertIn("crop skipped", rec["data_status"])
        self.assertEqual(h.count(), 1)

    def test_bad_reading_not_saved(self):
        h = tmp_history()
        p = Pipeline(PREDICT, h, FakeWeather())
        with self.assertRaises(ValueError):
            p.process({"N": 0, "P": 0, "K": 0}, "Arduino")
        self.assertEqual(h.count(), 0)


# ------------------------------------------------------------------ weather
class WeatherTests(unittest.TestCase):
    def make(self, fetch):
        w = Weather(fetch=fetch, location_file=Path(tempfile.mkdtemp()) / "loc.json")
        return w

    def test_no_location(self):
        w = self.make(lambda url: fake_api_reply())
        w.location = None
        cur = w.current()
        self.assertFalse(cur["available"])
        self.assertIsNone(cur["temperature_c"])
        self.assertIn("No location", cur["error"])

    def test_values_and_rainfall_sum(self):
        urls = []
        w = self.make(lambda url: urls.append(url) or fake_api_reply())
        w.set_location(26.9, 75.8, "test")
        cur = w.current()
        self.assertTrue(cur["available"])
        self.assertEqual((cur["temperature_c"], cur["humidity_pct"], cur["rainfall_mm"]), (24.0, 60.0, 60.0))
        self.assertIn("latitude=26.9", urls[0])
        w.current()
        self.assertEqual(len(urls), 1, "second call must use the cache")

    def test_api_error_keeps_cache_and_reports(self):
        replies = [fake_api_reply(temp=20.0)]

        def fetch(url):
            if replies:
                return replies.pop()
            raise OSError("network down")

        w = self.make(fetch)
        w.set_location(1, 2)
        self.assertEqual(w.current()["temperature_c"], 20.0)
        w.refresh(force=True)
        cur = w.current()
        self.assertEqual(cur["temperature_c"], 20.0)
        self.assertIn("network down", cur["error"])

    def test_api_error_without_cache(self):
        def fetch(url):
            raise OSError("network down")
        w = self.make(fetch)
        w.set_location(1, 2)
        cur = w.current()
        self.assertFalse(cur["available"])
        self.assertIsNone(cur["temperature_c"])

    def test_incomplete_rainfall_is_none(self):
        reply = fake_api_reply()
        reply["daily"]["precipitation_sum"][3] = None
        w = self.make(lambda url: reply)
        w.set_location(1, 2)
        cur = w.current()
        self.assertEqual(cur["temperature_c"], 24.0)
        self.assertIsNone(cur["rainfall_mm"])

    def test_bad_location(self):
        w = self.make(lambda url: fake_api_reply())
        with self.assertRaises(ValueError):
            w.set_location(200, 0)


# ------------------------------------------------------------------ API: upload, history, export
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.history = tmp_history()
        self.weather = Weather(fetch=lambda url: fake_api_reply(), location_file=Path(tempfile.mkdtemp()) / "l.json")
        self.weather.set_location(26.9, 75.8)
        router = build_router(PREDICT, self.history, self.weather)
        self.router = router
        app = FastAPI()
        app.include_router(router)
        self.c = TestClient(app)

    def upload(self, data: bytes, name="npk.csv"):
        return self.c.post("/api/auto/csv/upload", files={"file": (name, data, "text/csv")})

    def read_download(self, path):
        res = self.c.get(path)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn("text/csv", res.headers["content-type"])
        self.assertIn("attachment", res.headers["content-disposition"])
        return list(csv.DictReader(io.StringIO(res.text)))

    def test_full_csv_flow(self):
        up = self.upload(NPK_LOG.read_bytes(), "NPK LOG.csv").json()
        self.assertEqual(up["total_rows"], 212)
        self.assertLessEqual(len(up["preview"]), 10)
        self.assertEqual(self.history.count(), 0, "upload alone must not predict")

        out = self.c.post("/api/auto/csv/process", json={"batch_id": up["batch_id"]}).json()
        s = out["summary"]
        self.assertEqual(s["rows_uploaded"], 212)
        self.assertEqual(s["rows_processed"], up["valid_rows"])
        self.assertEqual(s["rows_invalid"], up["rejected_count"])
        self.assertEqual(s["predictions_generated"], up["valid_rows"])
        self.assertEqual(self.history.count(), up["valid_rows"])

        rows = self.read_download("/api/auto/export/history.csv")
        self.assertEqual(list(rows[0].keys()), COLUMNS)
        self.assertEqual(len(rows), up["valid_rows"])
        self.assertEqual(len({r["prediction_id"] for r in rows}), len(rows))
        first = rows[0]
        self.assertEqual(first["input_source"], "CSV Upload")
        self.assertTrue(first["soil_fertility"] and first["recommended_crop"])
        self.assertEqual(first["soil_ph"], "6.5")
        self.assertEqual(first["temperature_c"], "24.0")
        self.assertTrue(first["sensor_timestamp"])  # original timestamp preserved
        self.assertTrue(first["area"])

        # the exported row must match the model's answer for those inputs
        direct = PREDICT("module_03_crop_recommendation", {
            "N": float(first["nitrogen"]), "P": float(first["phosphorus"]), "K": float(first["potassium"]),
            "pH": 6.5, "Temperature": 24.0, "Humidity": 60.0, "Rainfall": 60.0})
        self.assertEqual(first["recommended_crop"], direct["crop"])

        latest = self.read_download("/api/auto/export/latest.csv")
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0]["prediction_id"], self.history.latest()["prediction_id"])

    def test_second_upload_keeps_old_records_and_batch_export(self):
        up1 = self.upload(b"N,P,K\n10,20,30\n11,21,31\n").json()
        self.c.post("/api/auto/csv/process", json={"batch_id": up1["batch_id"]})
        up2 = self.upload(b"Nitrogen,Phosphorus,Potassium,pH\n50,40,30,7.0\n").json()
        self.c.post("/api/auto/csv/process", json={"batch_id": up2["batch_id"]})
        self.assertEqual(self.history.count(), 3)
        batch = self.read_download("/api/auto/export/batch.csv")  # current = latest batch
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0]["soil_ph"], "7.0")
        old = self.read_download(f"/api/auto/export/batch.csv?batch_id={up1['batch_id']}")
        self.assertEqual(len(old), 2)
        hist = self.c.get("/api/auto/history").json()
        self.assertEqual(hist["count"], 3)

    def test_upload_errors(self):
        self.assertEqual(self.upload(b"").status_code, 400)
        res = self.upload(b"Area,Moisture\nx,1\n")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Could not find", res.json()["detail"])
        self.assertEqual(self.c.post("/api/auto/csv/process", json={"batch_id": "nope"}).status_code, 404)

    def test_exports_when_empty(self):
        self.assertEqual(self.c.get("/api/auto/export/latest.csv").status_code, 404)
        self.assertEqual(self.c.get("/api/auto/export/batch.csv").status_code, 404)
        rows = self.read_download("/api/auto/export/history.csv")
        self.assertEqual(rows, [])

    def test_clear_needs_confirmation(self):
        up = self.upload(b"N,P,K\n10,20,30\n").json()
        self.c.post("/api/auto/csv/process", json={"batch_id": up["batch_id"]})
        self.assertEqual(self.c.post("/api/auto/history/clear", json={"confirm": "yes"}).status_code, 400)
        self.assertEqual(self.history.count(), 1)
        self.assertEqual(self.c.post("/api/auto/history/clear", json={"confirm": "DELETE"}).json()["removed"], 1)
        self.assertEqual(self.history.count(), 0)

    def test_status_and_mode(self):
        s = self.c.get("/api/auto/status").json()
        self.assertEqual(s["mode"], "csv")
        self.assertEqual(s["default_ph"], 6.5)
        self.assertTrue(s["weather"]["available"])
        self.assertEqual(self.c.post("/api/auto/mode", json={"mode": "bluetooth"}).status_code, 400)


# ------------------------------------------------------------------ Arduino (SIMULATED)
def port(device, vid=None, description="", manufacturer=""):
    return SimpleNamespace(device=device, vid=vid, description=description, manufacturer=manufacturer)


class FakeSerial:
    """Mock serial port: returns the given lines, then raises (like an unplugged cable) or idles."""

    def __init__(self, lines, fail_at_end=True):
        self.lines = list(lines)
        self.fail_at_end = fail_at_end

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def readline(self):
        if self.lines:
            return (self.lines.pop(0) + "\r\n").encode()
        if self.fail_at_end:
            raise OSError("device disconnected")
        time.sleep(0.05)
        return b""


class ArduinoTests(unittest.TestCase):
    def setUp(self):
        self.history = tmp_history()
        self.pipeline = Pipeline(PREDICT, self.history, FakeWeather())

    def test_port_detection(self):
        ports = [port("/dev/cu.Bluetooth-Incoming-Port", description="n/a"),
                 port("/dev/cu.debug-console"),
                 port("/dev/cu.usbmodem14201", vid=0x2341, description="Arduino Uno")]
        self.assertEqual(find_arduino_port(ports), "/dev/cu.usbmodem14201")
        self.assertEqual(find_arduino_port([port("/dev/cu.wchusbserial1410", vid=0x1A86)]), "/dev/cu.wchusbserial1410")
        self.assertEqual(find_arduino_port([port("/dev/cu.usbserial-A10", vid=None)]), "/dev/cu.usbserial-A10")
        self.assertEqual(find_arduino_port([port("COM5", description="USB-SERIAL CH340 (COM5)")]), "COM5")
        self.assertIsNone(find_arduino_port([port("/dev/cu.Bluetooth-Incoming-Port")]))
        self.assertIsNone(find_arduino_port([]))

    def test_log_format_rows_without_header(self):
        r = ArduinoReader(self.pipeline)
        rec = None
        for _ in range(5):
            rec = r.handle_line("Temple opp side,14:16:44.802,15,22,44,1") or rec
        self.assertIsNotNone(rec)
        self.assertEqual(rec["input_source"], "Arduino")
        self.assertEqual((rec["nitrogen"], rec["phosphorus"], rec["potassium"]), (15.0, 22.0, 44.0))
        self.assertEqual(rec["area"], "Temple opp side")
        # identical readings afterwards: no duplicate predictions
        for _ in range(5):
            self.assertIsNone(r.handle_line("Temple opp side,14:16:44.802,15,22,44,1"))
        self.assertEqual(self.history.count(), 1)

    def test_header_then_rows_and_rejections(self):
        r = ArduinoReader(self.pipeline)
        lines = ["Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag",
                 "Herbal garden,14:09:38.135,0,0,0,0",     # settling zeros, flag 0
                 "Herbal garden,14:09:41.290,19,27,55,0",  # flag 0
                 "garbage ### ~~",
                 "", "\x00\x00",
                 ] + ["Herbal garden,14:10:0%d.000,19,27,55,1" % i for i in range(5)]
        recs = [x for x in (r.handle_line(l) for l in lines) if x]
        self.assertEqual(len(recs), 1)
        self.assertEqual(r.bad_lines, 3)

    def test_key_value_and_plain_formats(self):
        r = ArduinoReader(self.pipeline)
        recs = [x for x in (r.handle_line("N: 30 P: 20 K: 60") for _ in range(5)) if x]
        self.assertEqual(len(recs), 1)
        r2 = ArduinoReader(Pipeline(PREDICT, tmp_history(), FakeWeather()))
        recs = [x for x in (r2.handle_line("31,21,61") for _ in range(5)) if x]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["nitrogen"], 31.0)

    def test_one_nutrient_per_line(self):
        r = ArduinoReader(self.pipeline)
        recs = []
        for _ in range(5):
            for line in ("Nitrogen: 19 mg/kg", "Phosphorous: 27 mg/kg", "Potassium: 55 mg/kg", "-----"):
                recs.append(r.handle_line(line))
        recs = [x for x in recs if x]
        self.assertEqual(len(recs), 1)
        self.assertEqual((recs[0]["nitrogen"], recs[0]["phosphorus"], recs[0]["potassium"]), (19.0, 27.0, 55.0))

    def test_unstable_readings_wait(self):
        r = ArduinoReader(self.pipeline)
        for n in (10, 40, 10, 40, 10, 40):
            self.assertIsNone(r.handle_line(f"N: {n} P: 20 K: 60"))
        self.assertEqual(self.history.count(), 0)

    def test_area_change_resets_window(self):
        r = ArduinoReader(self.pipeline)
        for _ in range(4):
            r.handle_line("A block,1,20,20,20,1")
        self.assertIsNone(r.handle_line("B block,1,20,20,20,1"))  # window restarted at the new site
        self.assertEqual(len(r.window), 1)

    def test_background_thread_reconnects(self):
        """Mock: port missing -> port busy -> data then unplug -> data again."""
        calls = {"scan": 0, "open": 0}

        def list_ports():
            calls["scan"] += 1
            return [] if calls["scan"] == 1 else [port("/dev/cu.usbmodem1101", vid=0x2341)]

        def open_serial(p, baud):
            calls["open"] += 1
            if calls["open"] == 1:
                raise OSError("Resource busy")
            if calls["open"] == 2:
                return FakeSerial(["Site A,t,19,27,55,1"] * 5, fail_at_end=True)
            return FakeSerial(["Site B,t,23,33,66,1"] * 5, fail_at_end=False)

        import arduino
        old = arduino.RETRY_SECONDS
        arduino.RETRY_SECONDS = 0.05
        try:
            r = ArduinoReader(self.pipeline, list_ports=list_ports, open_serial=open_serial)
            r.start()
            deadline = time.time() + 5
            while time.time() < deadline and self.history.count() < 2:
                time.sleep(0.05)
            status = r.status()
            r.stop()
        finally:
            arduino.RETRY_SECONDS = old
        self.assertEqual(self.history.count(), 2)
        self.assertGreaterEqual(status["reconnects"], 2)
        self.assertEqual(status["port"], "/dev/cu.usbmodem1101")
        self.assertEqual(status["state"], "connected")
        self.assertEqual(r.status()["state"], "stopped")
        sources = {row["input_source"] for row in self.history.rows()}
        self.assertEqual(sources, {"Arduino"})


class SharedReadingsTests(unittest.TestCase):
    """Every module with the same inputs must use exactly NPK Automation's values."""

    SHARED = {  # module -> {feature: key in the NPK Automation record}
        "module_01_soil_fertility": {"N": "nitrogen", "P": "phosphorus", "K": "potassium", "ph": "soil_ph"},
        "module_03_crop_recommendation": {"N": "nitrogen", "P": "phosphorus", "K": "potassium", "pH": "soil_ph",
                                          "Temperature": "temperature_c", "Humidity": "humidity_pct",
                                          "Rainfall": "rainfall_mm"},
        "module_04_fertilizer_recommendation": {"Nitrogen": "nitrogen", "Phosphorous": "phosphorus",
                                                "Potassium": "potassium", "Temperature": "temperature_c",
                                                "Humidity": "humidity_pct"},
    }

    def setUp(self):
        from live import LiveState
        self.wx = FakeWeather()
        self.pipeline = Pipeline(PREDICT, tmp_history(), self.wx)
        self.active = True  # app.py: True while NPK Automation reads the Arduino
        self.live = LiveState(predict=PREDICT, log=False,
                              env=lambda: self.pipeline.live_env(arduino_active=self.active))
        self.reader = ArduinoReader(self.pipeline,
                                    on_line=lambda text, cols: self.live.ingest(text, "arduino", cols))

    def feed(self, line, n=5):
        for _ in range(n):
            self.reader.handle_line(line)

    def assert_matches_automation(self):
        rec = self.pipeline.history.latest()
        for mid, keys in self.SHARED.items():
            d = self.live.inputs_for(mid)
            self.assertTrue(d["ok"], (mid, d["waiting_for"]))
            for feat, key in keys.items():
                self.assertEqual(d["inputs"][feat], {"value": rec[key], "source": "NPK Automation"}, (mid, feat))
        return rec

    def test_same_prediction_everywhere(self):
        self.feed("N: 26 P: 36 K: 72\n")
        self.reader.handle_line("Raw HEX: 1 3 2 0 1A 39 8F")  # debug line: ignored by both
        rec = self.assert_matches_automation()
        preds = self.live.snapshot()["predictions"]
        self.assertEqual(preds["module_01_soil_fertility"]["result"]["fertility"], rec["soil_fertility"])
        self.assertEqual(preds["module_03_crop_recommendation"]["result"]["crop"], rec["recommended_crop"])
        self.assertTrue(preds["module_04_fertilizer_recommendation"]["ok"])

    def test_npk_follow_automation_while_readings_wobble(self):
        # the Live feed's own 5-reading window would give a different median than NPK Automation
        self.feed("26,36,72")
        for line in ("27,36,73", "26,37,72", "27,36,72"):
            self.reader.handle_line(line)
        self.assert_matches_automation()

    def test_weather_changes_after_prediction(self):
        self.feed("26,36,72")
        self.wx.data.update(temperature_c=15.0, humidity_pct=90.0, rainfall_mm=5.0)
        rec = self.assert_matches_automation()
        self.assertEqual((rec["temperature_c"], rec["humidity_pct"], rec["rainfall_mm"]), (24.0, 60.0, 60.0))
        crop = self.live.snapshot()["predictions"]["module_03_crop_recommendation"]["result"]["crop"]
        self.assertEqual(crop, rec["recommended_crop"])

    def test_new_prediction_updates_every_module(self):
        self.feed("26,36,72")
        self.feed("60,20,40")
        rec = self.assert_matches_automation()
        self.assertEqual(rec["nitrogen"], 60.0)

    def test_sensor_temperature_used_by_automation_and_modules(self):
        self.feed("N: 26 P: 36 K: 72 Temp: 30.0 Hum: 40")
        rec = self.assert_matches_automation()
        self.assertEqual((rec["temperature_c"], rec["humidity_pct"]), (30.0, 40.0))

    def test_waits_for_automation_first_prediction(self):
        self.feed("26,36,72", n=2)
        d = self.live.inputs_for("module_03_crop_recommendation")
        self.assertFalse(d["ok"])
        self.assertIn("N (waiting for NPK Automation)", d["waiting_for"])

    def test_without_automation_uses_same_fallbacks(self):
        self.active = False  # CSV mode / serial bridge: no NPK Automation predictions
        self.feed("26,36,72")
        d = self.live.inputs_for("module_03_crop_recommendation")
        self.assertEqual(d["inputs"]["N"], {"value": 26.0, "source": "live"})
        self.assertEqual(d["inputs"]["pH"], {"value": 6.5, "source": "default 6.5"})
        self.assertEqual(d["inputs"]["Rainfall"], {"value": 60.0, "source": "weather API"})

    def test_stale_sensor_stops_predictions(self):
        import live as live_mod
        self.feed("26,36,72")
        for name in ("Nitrogen", "Phosphorous", "Potassium"):
            self.live.last_ok[name] -= live_mod.STALE_SECONDS + 1
        d = self.live.inputs_for("module_01_soil_fertility")
        self.assertFalse(d["ok"])
        self.assertIn("N (stale)", d["waiting_for"])

    def test_live_feed_error_never_breaks_automation(self):
        def boom(text, cols):
            raise RuntimeError("live feed down")
        r = ArduinoReader(self.pipeline, on_line=boom)
        for _ in range(5):
            r.handle_line("26,36,72")
        self.assertEqual(r.predictions, 1)

    def test_reading_seq_counts_new_readings_only(self):
        seq0 = self.live.inputs_for("module_01_soil_fertility")["reading_seq"]
        self.reader.handle_line("Raw HEX: 1 3 2 0 1A 39 8F")  # not a reading
        self.assertEqual(self.live.inputs_for("module_01_soil_fertility")["reading_seq"], seq0)
        self.reader.handle_line("26,36,72")
        self.assertEqual(self.live.inputs_for("module_01_soil_fertility")["reading_seq"], seq0 + 1)
        self.reader.handle_line("0,0,0")  # invalid (probe not settled)
        self.assertEqual(self.live.inputs_for("module_01_soil_fertility")["reading_seq"], seq0 + 1)
        self.assertFalse(self.live.inputs_for("module_03_crop_recommendation")["ok"])

class MilletIntegrationTests(unittest.TestCase):
    """Millet recommendation through CSV upload, Arduino and the history database."""

    def setUp(self):
        self.history = tmp_history()
        self.weather = Weather(fetch=lambda url: fake_api_reply(), location_file=Path(tempfile.mkdtemp()) / "l.json")
        self.weather.set_location(26.9, 75.8)
        app = FastAPI()
        app.include_router(build_router(PREDICT, self.history, self.weather))
        self.c = TestClient(app)

    def process(self, data: bytes):
        up = self.c.post("/api/auto/csv/upload", files={"file": ("npk.csv", data, "text/csv")}).json()
        self.c.post("/api/auto/csv/process", json={"batch_id": up["batch_id"]})
        return self.history.rows()

    def test_csv_with_seasonal_rainfall_and_soil(self):
        # a State column is ignored: Uttar Pradesh is the only reference context
        rows = self.process(b"N,P,K,pH,Seasonal_Rainfall,Soil_Type,State\n18,4,7,6.8,450,sandy,Rajasthan\n")
        r = rows[-1]
        self.assertEqual(r["recommended_millet"], "Pearl millet (Bajra)")
        self.assertEqual(r["recommended_crop"], r["recommended_millet"])  # final recommendation is the millet
        self.assertIsInstance(r["millet_match_score"], (int, float))
        self.assertIsInstance(r["millet_npk_similarity"], (int, float))
        self.assertIsInstance(r["millet_suitability"], (int, float))
        self.assertIn("40:20:20 N:P2O5:K2O kg/ha (converted to mg/kg)", r["millet_reference"])
        self.assertEqual(r["millet_top3"].count(";"), 2)
        self.assertNotIn("rainfall not assessed", r["millet_status"])

    def test_no_conventional_crop_is_recommended(self):
        conventional = {"rice", "maize", "chickpea", "kidneybeans", "pigeonpeas", "mothbeans", "mungbean", "blackgram",
                        "lentil", "pomegranate", "banana", "mango", "grapes", "watermelon", "muskmelon", "apple",
                        "orange", "papaya", "coconut", "cotton", "jute", "coffee"}
        rows = self.process(b"N,P,K\n90,42,43\n20,28,56\n5,5,5\n300,200,400\n17,24,49\n")
        for r in rows:
            self.assertNotIn(str(r["recommended_crop"]).lower(), conventional)
            self.assertIn("millet", str(r["recommended_crop"]).lower())

    def test_csv_without_seasonal_rainfall_says_so(self):
        r = self.process(b"N,P,K\n25,12,60\n")[-1]
        self.assertIn("rainfall not assessed", r["millet_status"])

    def test_arduino_reading_gets_millet(self):
        pipeline = Pipeline(PREDICT, self.history, FakeWeather())
        reader = ArduinoReader(pipeline)
        for _ in range(5):
            reader.handle_line("26,36,72")
        rec = self.history.latest()
        self.assertEqual(rec["input_source"], "Arduino")
        self.assertTrue(rec["recommended_millet"] or "none" in (rec["millet_status"] or ""))

    def test_old_history_database_is_migrated(self):
        import sqlite3
        from history import COLUMNS
        path = Path(tempfile.mkdtemp()) / "old.db"
        old_cols = COLUMNS[:COLUMNS.index("data_status") + 1]
        db = sqlite3.connect(path)
        db.execute(f"CREATE TABLE predictions ({', '.join(old_cols)})")
        db.execute(f"INSERT INTO predictions VALUES ({','.join('?' * len(old_cols))})",
                   ["old1"] + [None] * (len(old_cols) - 1))
        db.commit(); db.close()
        h = History(path)
        self.assertEqual(h.count(), 1)
        self.assertIsNone(h.latest()["recommended_millet"])
        h.add({"prediction_id": "new1", "recommended_millet": "Pearl millet (Bajra)"})
        self.assertEqual(h.latest()["recommended_millet"], "Pearl millet (Bajra)")


if __name__ == "__main__":
    unittest.main()
