"""Dashboard: Gemini's second opinion on the fertilizer (Module 4), with the same key and model as for the crop.

Run from the pilot folder:
    python -m pytest tests/test_fertilizer_opinion.py -v
"""
from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
from pathlib import Path

import pytest

PILOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PILOT / "dashboard"))
os.environ.setdefault("VRPS_SERIAL_AUTO", "0")  # do not look for an Arduino during tests

import app  # noqa: E402
import verify  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FERT = "module_04_fertilizer_recommendation"
client = TestClient(app.app)
CARD = {"Temperature": 26, "Humidity": 52, "Moisture": 38, "Nitrogen": 382, "Potassium": 317, "Phosphorous": 5.3,
        "Soil Type": "Black", "Crop Type": "Pearl Millet", "npk_unit": "kg/ha"}
ANSWER = {"verdict": "agree", "best_product": "28-28", "also_ok": ["DAP"],
          "reason_en": "Phosphorus is low, so it fits.", "reason_hi": "फॉस्फोरस कम है, इसलिए यह सही है."}


def result_for(features):
    return client.post(f"/api/infer/{FERT}", json={"features": features}).json()["result"]


@pytest.fixture
def gemini(monkeypatch):
    """Stand in for Google's server: keeps what was sent, answers with `reply` (an answer, or an error to raise)."""
    seen = {"reply": ANSWER, "first_reply": None, "calls": []}

    def urlopen(req, timeout=None):
        seen["calls"].append(req)
        if isinstance(seen["reply"], Exception):
            raise seen["reply"]
        reply = seen["first_reply"] if seen["first_reply"] and len(seen["calls"]) == 1 else seen["reply"]
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())

    monkeypatch.setattr(verify.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", verify.FALLBACK_MODEL)
    return seen


def ask(features=CARD, result=None, ai=True):
    return client.post(f"/api/verify/{FERT}", json={"features": features, "result": result or result_for(features), "ai": ai})


def test_opinion_comes_in_both_languages_with_the_same_key(gemini):
    out = ask().json()["ai"]
    assert out["ok"] and out["verdict"] == "agree"
    assert out["best_product"] == "28-28" and out["also_ok"] == ["DAP"]
    assert out["reason_en"] == ANSWER["reason_en"] and out["reason_hi"] == ANSWER["reason_hi"]
    request = gemini["calls"][0]
    assert request.get_header("X-goog-api-key") == "test-key"  # the crop module's GEMINI_API_KEY
    assert verify.FALLBACK_MODEL in request.full_url


@pytest.mark.parametrize("best", ["Urea", "28-28"])
def test_gemini_never_changes_the_prediction(gemini, best):
    """The opinion stands next to the model's answer. Even when Gemini disagrees, the answer stays the same."""
    before = result_for(CARD)
    gemini["reply"] = {**ANSWER, "verdict": "disagree", "best_product": best}
    reply = ask(result=before).json()
    assert set(reply) == {"ai"}  # an opinion only, no new result
    assert result_for(CARD) == before


def test_nothing_is_sent_until_the_button_is_pressed(gemini):
    assert ask(ai=False).json() == {}
    assert gemini["calls"] == []


def test_prompt_explains_a_soil_reading():
    text = verify._fertilizer_prompt(CARD, result_for(CARD))
    assert "Pearl Millet" in text and "28-28" in text
    assert "N Medium" in text and "P Low" in text and "K Medium" in text  # what the soil holds
    assert "N 30" in text and "P2O5 37.5" in text and "K2O 0" in text     # what the crop needs
    for product, spec in verify.products().items():
        assert f"{product} ({spec})" in text


def test_prompt_for_a_need_does_not_mention_soil_levels():
    need = {**CARD, "Nitrogen": 37, "Potassium": 0, "Phosphorous": 0, "npk_unit": "need"}
    text = verify._fertilizer_prompt(need, result_for(need))
    assert "N 37" in text and "Urea" in text
    assert "soil test" not in text.lower()


@pytest.mark.parametrize("said, kept", [("dap", "DAP"), ("28-28-0", "28-28"), ("UREA", "Urea"), ("20-20-0-13", "20-20"),
                                        ("28-28 (28-28-0)", "28-28"), ("DAP (18-46-0)", "DAP"),
                                        ("MOP", None), (None, None)])
def test_only_products_of_the_module_are_shown(gemini, said, kept):
    gemini["reply"] = {**ANSWER, "best_product": said, "also_ok": ["SSP", "urea", said, "DAP", "dap"]}
    out = ask().json()["ai"]
    assert out["best_product"] == kept
    assert out["also_ok"] == [p for p in ("Urea", "DAP") if p != kept]  # known products, once each, without the best


def test_gemini_may_only_name_products_of_the_module(gemini):
    ask()
    schema = json.loads(gemini["calls"][0].data)["generationConfig"]["responseSchema"]["properties"]
    assert schema["best_product"]["enum"] == schema["also_ok"]["items"]["enum"] == list(verify.products())


@pytest.mark.parametrize("broken", ["not json", "[1, 2]"])
def test_a_broken_reply_is_asked_again_once(gemini, broken):
    gemini["first_reply"] = broken
    out = ask().json()["ai"]
    assert out["ok"] and out["best_product"] == "28-28"
    assert len(gemini["calls"]) == 2


def test_the_limit_is_not_asked_again(gemini):
    gemini["reply"] = _http(429)
    assert ask().json()["ai"]["ok"] is False
    assert len(gemini["calls"]) == 1


def test_odd_verdict_becomes_uncertain(gemini):
    gemini["reply"] = {**ANSWER, "verdict": "maybe"}
    assert ask().json()["ai"]["verdict"] == "uncertain"


def _http(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error": {"message": "detail"}}'))


@pytest.mark.parametrize("failure", [_http(429), _http(400), TimeoutError(), urllib.error.URLError("offline"), "not json"])
def test_errors_have_a_hindi_text_too(gemini, failure):
    gemini["reply"] = failure
    out = ask().json()["ai"]
    assert out["ok"] is False and out["error"]
    assert any("\u0900" <= ch <= "\u097f" for ch in out["error_hi"]), out


def test_busy_message_is_fully_hindi(gemini):
    gemini["reply"] = _http(503)
    out = ask().json()["ai"]
    assert "HTTP 503" in out["error"] and "detail" in out["error"]
    assert "detail" not in out["error_hi"]  # Google's own text is English


def test_missing_product_is_a_bad_request(gemini):
    assert client.post(f"/api/verify/{FERT}", json={"features": CARD, "result": {}, "ai": True}).status_code == 400
