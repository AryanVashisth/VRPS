"""Module 2 live mode: moisture lines feed the history hook; inputs come from it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from live import MOIST_ID, LiveState  # noqa: E402


def test_moisture_inputs_wait_without_history():
    st = LiveState(log=False)
    d = st.inputs_for(MOIST_ID)
    assert d["ok"] is False and d["waiting_for"]


def test_moisture_line_calls_hook_and_inputs_use_history():
    st = LiveState(log=False)
    got = []
    st.on_moisture = lambda t, v: got.append(v)
    st.moisture_features = lambda: {"features": {"lag_0": 0.21, "lag_1": None}, "missing": ["lag_1"], "slots_present": 1}
    st.ingest("Moisture: 21.0", "arduino")
    assert got == [21.0]
    d = st.inputs_for(MOIST_ID)
    assert d["ok"] and d["features"]["lag_0"] == 0.21
    assert d["inputs"]["lag_1"]["source"].startswith("empty") and d["approx"] == ["lag_1"]


def test_hook_failure_does_not_break_ingest():
    st = LiveState(log=False)
    st.on_moisture = lambda t, v: (_ for _ in ()).throw(RuntimeError("db down"))
    assert st.ingest("Moisture: 21.0", "arduino")["status"] == "accepted"
