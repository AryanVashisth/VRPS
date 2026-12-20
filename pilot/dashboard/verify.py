"""Second opinion for the crop recommendation (Module 3).

Two checks:
1. range_check: are the inputs inside the published requirements (ICAR, TNAU, FAO)
   of the crop the model picked? Offline, free, uses artifacts/schema.json.
2. ask_gemini: send the inputs, the model's answer and the range check to Google
   Gemini and ask whether it agrees. Needs GEMINI_API_KEY (free key from
   https://aistudio.google.com/apikey). Gemini is a second opinion, not ground truth.

Config (dashboard/.env with KEY=value lines; it overrides environment variables):
  GEMINI_API_KEY   required for the AI check
  GEMINI_MODEL     optional, default "gemini-flash-lite-latest" (fast, free tier).
                   If it is busy (503, 429, timeout) the lite model is tried once.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CROP_SCHEMA = HERE.parent / "module_03_crop_recommendation" / "artifacts" / "schema.json"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
UNITS = {"N": "kg/ha", "P": "kg/ha", "K": "kg/ha", "pH": "", "Temperature": "°C", "Humidity": "%", "Rainfall": "mm"}
VERDICTS = {"agree", "uncertain", "disagree"}
FALLBACK_MODEL = "gemini-flash-lite-latest"
RETRY_CODES = {429, 500, 503, 504}


def load_env_file(path: Path = HERE / ".env") -> None:
    """Read KEY=value lines into os.environ. The file wins over the system environment,
    so a stale or placeholder GEMINI_API_KEY set in Windows does not hide the real key."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ[key.strip()] = value


load_env_file()


def gemini_model() -> str:
    return os.environ.get("GEMINI_MODEL") or FALLBACK_MODEL


def gemini_configured() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def published_ranges() -> dict[str, dict[str, list[float]]]:
    schema = json.loads(CROP_SCHEMA.read_text(encoding="utf-8"))
    return schema["train"]["published_ranges"]


def range_check(features: dict, crop: str) -> dict:
    """Compare inputs with the published range of `crop` and list every crop whose range fits."""
    ranges = published_ranges()
    values = {f: float(features[f]) for f in UNITS}
    outside = []
    for f, (lo, hi) in ranges.get(crop, {}).items():
        if not lo <= values[f] <= hi:
            outside.append({"feature": f, "value": values[f], "low": lo, "high": hi, "unit": UNITS[f]})
    fits = [c for c, r in ranges.items() if all(r[f][0] <= values[f] <= r[f][1] for f in r)]
    # crops ranked by how many inputs fall in their range (helps when none fits fully)
    score = {c: sum(r[f][0] <= values[f] <= r[f][1] for f in r) for c, r in ranges.items()}
    closest = sorted(score, key=score.get, reverse=True)[:3]
    return {
        "crop": crop,
        "known_crop": crop in ranges,
        "inside": crop in ranges and not outside,
        "outside": outside,
        "crops_fitting_all": fits,
        "closest_crops": [{"crop": c, "inputs_in_range": score[c], "of": len(UNITS)} for c in closest],
        "source": "published requirements (ICAR, IIMR, TNAU, Vikaspedia, FAO) stored in schema.json",
    }


def _context_text(cc: dict | None) -> str:
    """The field context and its check, for the prompt ('' when no context was given)."""
    if not cc or not any(cc["given"].values()):
        return ""
    given = ", ".join(f"{k}: {v}" for k, v in cc["given"].items() if v)
    rows = "\n".join(
        f"- {m}: region {i['region']}" + (f" ({i['years_recorded']} years recorded)" if i["years_recorded"] else "")
        + f", soil {i['soil']}"
        for m, i in cc["millets"].items()
    )
    return f"""
Field context given by the user (not a model input): {given}.
Check against government district-season records (1997-2015) and ICAR-IIMR soil guidance:
{rows}
(no_district_data / no_data_in_state mean the records do not cover it, not that it cannot grow there.)
"""


def _prompt(features: dict, result: dict, check: dict, context_check: dict | None = None) -> str:
    ranges = published_ranges()
    probs = result.get("probabilities") or {}
    top = [(c, probs.get(c, 0.0)) for c in _top3(result)]
    inputs = "\n".join(f"- {f}: {features[f]} {UNITS[f]}".rstrip() for f in UNITS)
    top_txt = "\n".join(f"- {c}: {p:.0%}" for c, p in top) or f"- {result.get('crop')}"
    outside = "; ".join(f"{o['feature']} {o['value']} (range {o['low']}-{o['high']})" for o in check["outside"]) or "none"
    return f"""A crop recommendation model for Indian farms picked a millet from these field conditions.

Field conditions:
{inputs}
(N, P, K are the recommended fertiliser dose in kg/ha. Humidity is average relative humidity in the growing season.)

Model's answer, top 3 with probability:
{top_txt}

Published-range check for the model's answer: inputs outside the range: {outside}.
Crops whose published range fits every input: {", ".join(check["crops_fitting_all"]) or "none"}.

Published ranges used by the model (low-high):
{json.dumps(ranges)}

The model can only answer one of: {", ".join(sorted(ranges))}.
{_context_text(context_check)}
The farmer is shown all 3 of the model's top millets as equal options.
Using your own agronomy knowledge of these millets in India, and the data above, judge the 3 together.
Reply with JSON only, with these keys:
- "verdict": "agree" if at least one of the 3 is suitable for these conditions, "disagree" if none is, "uncertain" if you cannot tell
- "best_crop": the most suitable of the 3 (if none is suitable, the most suitable crop from the names listed above)
- "also_ok": a list of the other millets from the 3 that are also suitable (can be empty)
- "reason_en": at most 2 short sentences in simple English: which one is best and why, and whether the others can also be grown
- "reason_hi": the same reason in simple Hindi (Devanagari)"""


def ask_gemini(features: dict, result: dict, check: dict, timeout: float = 30,
               context_check: dict | None = None) -> dict:
    """Ask the configured model; if it is busy, try the lite model once."""
    models = [gemini_model()]
    if models[0] != FALLBACK_MODEL:
        models.append(FALLBACK_MODEL)
    out: dict = {}
    for model in models:
        out = _ask_model(model, features, result, check, timeout, context_check)
        if out.get("ok") or not out.get("retry"):
            break
    out.pop("retry", None)
    return out


def _ask_model(model: str, features: dict, result: dict, check: dict, timeout: float,
               context_check: dict | None = None) -> dict:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {"ok": False, "error": "GEMINI_API_KEY is not set: add it to dashboard/.env and restart the dashboard."}
    body = {
        "contents": [{"role": "user", "parts": [{"text": _prompt(features, result, check, context_check)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    req = urllib.request.Request(
        GEMINI_URL.format(model=model),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        if exc.code == 429:
            detail = f"Gemini free-tier limit reached, try again later. ({detail})"
        return {"ok": False, "error": f"Gemini HTTP {exc.code}: {detail}", "retry": exc.code in RETRY_CODES}
    except TimeoutError:
        return {"ok": False, "error": f"Gemini ({model}) did not answer in {timeout:.0f} s.", "retry": True}
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            return {"ok": False, "error": f"Gemini ({model}) did not answer in {timeout:.0f} s.", "retry": True}
        return {"ok": False, "error": f"Cannot reach Gemini: {exc.reason}"}

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        answer = json.loads(text.removeprefix("```json").removesuffix("```").strip())
    except (KeyError, IndexError, TypeError, ValueError):
        reason = (data.get("promptFeedback") or {}).get("blockReason") or "unexpected response"
        return {"ok": False, "error": f"Gemini gave no usable answer ({reason})."}

    return _clean_answer(answer, model, result)


def _top3(result: dict) -> list[str]:
    """The 3 millets the dashboard shows: result.top3, else the 3 highest probabilities."""
    top = [r.get("crop") for r in result.get("top3") or [] if isinstance(r, dict) and r.get("crop")]
    if not top:
        probs = result.get("probabilities") or {}
        top = sorted(probs, key=probs.get, reverse=True)
    return top[:3] or ([result["crop"]] if result.get("crop") else [])


def _label(v) -> str:
    return str(v or "").strip().lower().replace(" ", "_")


def _clean_answer(answer: dict, model: str, result: dict) -> dict:
    """Keep only known values: verdict, a known best crop, and also_ok limited to the other top-3 millets."""
    labels = set(published_ranges())
    verdict = str(answer.get("verdict", "")).lower()
    best = _label(answer.get("best_crop"))
    best = best if best in labels else None
    also = answer.get("also_ok")
    top3 = _top3(result)
    also_ok = []
    if isinstance(also, list):
        for c in map(_label, also):
            if c in top3 and c != best and c not in also_ok:
                also_ok.append(c)
    return {
        "ok": True,
        "model": model,
        "verdict": verdict if verdict in VERDICTS else "uncertain",
        "best_crop": best,
        "also_ok": also_ok,
        "reason_en": str(answer.get("reason_en", ""))[:600],
        "reason_hi": str(answer.get("reason_hi", ""))[:600],
    }
