from datetime import datetime, timedelta, timezone

import pytest

from src.manual_log import MoistureLog

T0 = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)


def at(h):
    return T0 + timedelta(hours=h)


@pytest.fixture
def log(tmp_path):
    return MoistureLog(tmp_path / "m.db")


def test_rejects_bad_values(log):
    for bad in (-1, 101, "abc", None, float("nan")):
        with pytest.raises(ValueError):
            log.add_reading(bad, at(0), now=at(1))


def test_rejects_future_and_duplicate(log):
    with pytest.raises(ValueError, match="future"):
        log.add_reading(20, at(5), now=at(1))
    log.add_reading(20, at(0), now=at(1))
    with pytest.raises(ValueError, match="already exists"):
        log.add_reading(21, at(0), now=at(1))


def test_survives_restart(tmp_path):
    MoistureLog(tmp_path / "m.db").add_reading(22.5, at(0), now=at(0))
    again = MoistureLog(tmp_path / "m.db")
    assert again.readings()[0]["value_pct"] == 22.5


def test_monitoring_log_labels_estimates_and_never_stores_them(log, monkeypatch):
    import time
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    log.add_reading(20, at(1), now=at(1))
    log.add_reading(19, at(9), now=at(9))
    slots = log.monitoring_log(at(16), days=1)
    kinds = {s["slot_end"]: s["kind"] for s in slots}
    assert kinds["2026-12-10T04:00:00Z"] == "actual"     # reading at 01:00
    assert kinds["2026-12-10T08:00:00Z"] == "estimate"   # carried forward, labelled
    assert kinds["2026-12-10T12:00:00Z"] == "actual"     # reading at 09:00
    assert kinds["2026-12-10T16:00:00Z"] == "estimate"
    assert len(log.readings()) == 2                      # estimates never written as readings
    monkeypatch.undo()
    time.tzset()


def test_stale_reading_gives_no_estimate_or_forecast(log):
    log.add_reading(20, at(0), now=at(0))
    a = log.analysis(now=at(30), soil="loamy_sand")
    assert all(f["value_pct"] is None for f in a["forecast"])
    assert a["irrigation"]["action"] == "take reading"
    assert a["monitoring_log"][0]["kind"] == "stale"


def test_forecast_is_persistence_with_band(log):
    log.add_reading(12, at(0), now=at(0))
    a = log.analysis(now=at(1), soil="loamy_sand")
    f4 = a["forecast"][0]
    assert f4["kind"] == "forecast" and f4["value_pct"] == 12 and f4["error_band"]["mae"] > 0
    assert a["forecast"][-1]["value_pct"] is None  # 1 + 24 h > 24 h


def test_change_and_trend(log):
    for h, v in [(0, 14), (4, 13.6), (8, 13.2), (12, 12.8)]:
        log.add_reading(v, at(h), now=at(h))
    a = log.analysis(now=at(12), soil="loamy_sand")
    assert a["change"]["points"] == pytest.approx(-0.4)
    assert a["trend"]["direction"] == "falling"
    assert a["trend"]["slope_pp_per_h"] == pytest.approx(-0.1, abs=1e-6)


def test_trend_restarts_after_irrigation(log):
    log.add_reading(10, at(0), now=at(0))
    log.add_reading(9, at(4), now=at(4))
    log.add_reading(16, at(5), event="irrigation", now=at(5))
    a = log.analysis(now=at(6), soil="loamy_sand")
    assert a["trend"]["direction"] == "insufficient readings"


def test_status_thresholds_loamy_sand(log):
    # FC 15, WP 6, p 0.55 -> Low below 15 - 0.55*9 = 10.05
    assert log.status(16, log.soil_limits("loamy_sand"))["level"] == "High"
    assert log.status(12, log.soil_limits("loamy_sand"))["level"] == "Moderate"
    assert log.status(10, log.soil_limits("loamy_sand"))["level"] == "Low"
    assert log.status(10, None)["level"] == "unknown"


def test_irrigation_amount(log):
    log.add_reading(9, at(0), now=at(0))
    a = log.analysis(now=at(1), soil="loamy_sand", layer_m=0.3)
    assert a["irrigation"]["action"] == "irrigate"
    assert a["irrigation"]["deficit_mm"] == pytest.approx(18.0)  # (15-9)% of 300 mm


def test_outlier_flags_kept_not_dropped(log):
    log.add_reading(10, at(0), now=at(0))
    r = log.add_reading(25, at(1), now=at(1))
    assert r["flags"] and len(log.readings()) == 2
    r2 = log.add_reading(40, at(2), event="rain", now=at(2))
    assert not any("Rose" in f for f in r2["flags"])


def test_custom_soil_limits_validated(log):
    with pytest.raises(ValueError):
        log.soil_limits(fc=10, wp=20)
    assert log.soil_limits(fc=28, wp=12)["name"] == "Custom"


def test_sensor_features_need_dense_real_data(log):
    now = at(30)
    assert log.sensor_features_v1(now) is None
    for k in range(0, 97):
        log.add_reading(20 + 0.01 * k, now - timedelta(minutes=15 * k) + timedelta(minutes=1),
                        source="sensor", device_id="p1", now=now)
    f = log.sensor_features_v1(now + timedelta(minutes=2))
    assert f is not None and set(f) >= {"lag_0", "lag_96", "mean_last_4h"}


def test_sensor_features_live_partial_history(log):
    now = at(30)
    assert log.sensor_features_live(now)["features"] is None          # no reading yet
    log.add_reading(22.0, now - timedelta(minutes=20), source="sensor", device_id="arduino", now=now)
    log.add_reading(21.0, now - timedelta(minutes=2), source="sensor", device_id="arduino", now=now)
    d = log.sensor_features_live(now, device_id="arduino")
    f = d["features"]
    assert f["lag_0"] == 0.21 and f["lag_1"] == 0.22 and f["delta_1"] == pytest.approx(-0.01)
    assert f["lag_96"] is None and "lag_96" in d["missing"] and "mean_last_4h" in d["missing"]


def test_manual_readings_not_used_as_sensor_history(log):
    now = at(30)
    log.add_reading(22.0, now - timedelta(minutes=2), source="manual", now=now)
    assert log.sensor_features_live(now)["features"] is None


def test_infer_accepts_missing_lags():
    from src.infer import SoilMoistureModel
    m = SoilMoistureModel()
    feats = {f: None for f in m.feature_order} | {"lag_0": 0.21}
    r = m.predict_one(feats)
    assert r["recommended"] == 0.21 and "lag_96" in r["imputed_features"]
    with pytest.raises(ValueError):
        m.predict_one({f: None for f in m.feature_order})
