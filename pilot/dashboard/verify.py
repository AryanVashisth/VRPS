"""Second opinion for the crop recommendation (Module 3) and the fertilizer (Module 4).

Crop, two checks:
1. range_check: are the inputs inside the published requirements (ICAR, TNAU, FAO)
   of the crop the model picked? Offline, free, uses artifacts/schema.json.
2. ask_gemini: send the inputs, the model's answer and the range check to Google
   Gemini and ask whether it agrees. Needs GEMINI_API_KEY (free key from
   https://aistudio.google.com/apikey). Gemini is a second opinion, not ground truth.
Fertilizer: ask_gemini_fertilizer sends the crop, its N-P-K need, the soil's levels and the
model's product to the same Gemini model, with the same key.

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
DOSE_TABLE = HERE.parent / "module_04_fertilizer_recommendation" / "artifacts" / "dose_table.json"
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


def _judged(features: dict) -> list[str]:
    """Inputs that can be compared with the published ranges. A soil reading of N, P, K is not a fertilizer dose."""
    soil = features.get("npk_unit") not in (None, "", "dose")
    return [f for f in UNITS if not (soil and f in ("N", "P", "K"))]


def range_check(features: dict, crop: str) -> dict:
    """Compare inputs with the published range of `crop` and list every crop whose range fits."""
    values = {f: float(features[f]) for f in _judged(features)}
    ranges = {c: {f: v for f, v in r.items() if f in values} for c, r in published_ranges().items()}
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
        "closest_crops": [{"crop": c, "inputs_in_range": score[c], "of": len(values)} for c in closest],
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
    judged = _judged(features)
    inputs = "\n".join(f"- {f}: {features[f]} {UNITS[f]}".rstrip() for f in judged)
    npk = "N, P, K are the fertilizer dose planned for the crop. " if "N" in judged else ""
    top_txt = "\n".join(f"- {c}: {p:.0%}" for c, p in top) or f"- {result.get('crop')}"
    outside = "; ".join(f"{o['feature']} {o['value']} (range {o['low']}-{o['high']})" for o in check["outside"]) or "none"
    n = len(top)
    return f"""A crop recommendation model for Indian farms picked a millet from these field conditions.

Field conditions:
{inputs}
({npk}Temperature and humidity are growing-season averages, rainfall is the season's total.)

Model's answer, {n} millet(s) with probability:
{top_txt}

Published-range check for the model's answer: inputs outside the range: {outside}.
Crops whose published range fits every input: {", ".join(check["crops_fitting_all"]) or "none"}.

Published ranges used by the model (low-high):
{json.dumps(ranges)}

The model can only answer one of: {", ".join(sorted(ranges))}.
{_context_text(context_check)}
The farmer is shown {"these " + str(n) + " millets as options" if n > 1 else "this millet"}.
Using your own agronomy knowledge of these millets in India, and the data above, judge {"them together" if n > 1 else "it"}.
Reply with JSON only, with these keys:
- "verdict": "agree" if at least one of the millets shown is suitable for these conditions, "disagree" if none is, "uncertain" if you cannot tell
- "best_crop": the most suitable of the millets shown (if none is suitable, the most suitable crop from the names listed above)
- "also_ok": a list of the other millets shown that are also suitable (can be empty)
- "reason_en": at most 2 short sentences in simple English: which one is best and why, and whether the others can also be grown
- "reason_hi": the same reason in simple Hindi (Devanagari)"""


def products() -> dict[str, str]:
    """The products Module 4 can answer, with their N-P2O5-K2O grade."""
    table = json.loads(DOSE_TABLE.read_text(encoding="utf-8"))
    return {name: spec["grade"] for name, spec in table["fertilizers"].items()}


def _fertilizer_prompt(features: dict, result: dict) -> str:
    need = result["need_kg_per_ha"]
    levels = result.get("soil_levels")
    soil = ""
    if levels:
        soil = ("- Soil test of the field: " + ", ".join(f"{k} {v}" for k, v in levels.items())
                + " (Soil Health Card limits)\n")
    names = "\n".join(f"- {name} ({grade})" for name, grade in products().items())
    probs = result.get("probabilities") or {}
    return f"""A fertilizer recommendation model for Indian millet farms picked one product to apply at sowing.

Field:
- Crop: {features.get("Crop Type")}
- Soil type: {features.get("Soil Type")}
{soil}- What the crop needs at sowing, in kg/ha: N {need["N"]:g}, P2O5 {need["P2O5"]:g}, K2O {need["K2O"]:g}

Model's answer: {result["fertilizer"]} (probability {probs.get(result["fertilizer"], 0.0):.0%})

The model can only answer one of these products (N-P2O5-K2O grade in brackets):
{names}

Nitrogen the product does not cover is given as Urea, and potash as MOP.
Using your own agronomy knowledge of millets in India, and the data above, judge the model's product.
Reply with JSON only, with these keys:
- "verdict": "agree" if the product is a suitable choice at sowing for this need, "disagree" if it is not, "uncertain" if you cannot tell
- "best_product": the most suitable product from the list above
- "also_ok": a list of the other products from the list that are also suitable (can be empty)
- "reason_en": at most 2 short sentences in simple English: why this product fits or not, and which one is best
- "reason_hi": the same reason in simple Hindi (Devanagari), with everyday farm words such as बुवाई, खाद, मिट्टी"""


def ask_gemini(features: dict, result: dict, check: dict, timeout: float = 30,
               context_check: dict | None = None) -> dict:
    """Gemini's opinion on the millets the crop page shows."""
    return _ask(_prompt(features, result, check, context_check),
                lambda answer, model: _clean_answer(answer, model, result), timeout)


def ask_gemini_fertilizer(features: dict, result: dict, timeout: float = 30) -> dict:
    """Gemini's opinion on the fertilizer model's product."""
    product = {"type": "STRING", "enum": list(products())}
    text = {"type": "STRING"}
    fields = {"verdict": {"type": "STRING", "enum": sorted(VERDICTS)}, "best_product": product,
              "also_ok": {"type": "ARRAY", "items": product}, "reason_en": text, "reason_hi": text}
    schema = {"type": "OBJECT", "properties": fields, "required": list(fields), "propertyOrdering": list(fields)}
    return _ask(_fertilizer_prompt(features, result), _clean_fertilizer_answer, timeout, schema)


def _ask(prompt: str, clean, timeout: float, schema: dict | None = None) -> dict:
    """Ask the configured model; if it is busy, try the lite model once. A broken reply is asked again once."""
    models = [gemini_model()]
    if models[0] != FALLBACK_MODEL:
        models.append(FALLBACK_MODEL)
    out: dict = {}
    for model in models:
        out = _ask_model(model, prompt, clean, timeout, schema)
        if out.get("broken"):  # rare, and the same question usually works the second time
            out = _ask_model(model, prompt, clean, timeout, schema)
        if out.get("ok") or not out.get("retry"):
            break
    out.pop("retry", None)
    out.pop("broken", None)
    return out


def _failed(error: str, error_hi: str, retry: bool = False) -> dict:
    return {"ok": False, "error": error, "error_hi": error_hi, "retry": retry}


def _ask_model(model: str, prompt: str, clean, timeout: float, schema: dict | None = None) -> dict:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return _failed("GEMINI_API_KEY is not set: add it to dashboard/.env and restart the dashboard.",
                       "GEMINI_API_KEY सेट नहीं है: इसे dashboard/.env में डालें और डैशबोर्ड दोबारा चालू करें.")
    slow = _failed(f"Gemini ({model}) did not answer in {timeout:.0f} s.",
                   f"Gemini ({model}) ने {timeout:.0f} सेकंड में जवाब नहीं दिया. फिर कोशिश करें.", retry=True)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                             **({"responseSchema": schema} if schema else {})},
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
        detail_hi = f"Gemini से जवाब नहीं मिला (HTTP {exc.code}): {detail}"
        if exc.code == 429:
            detail = f"Gemini free-tier limit reached, try again later. ({detail})"
            detail_hi = "Gemini की मुफ़्त सीमा पूरी हो गई है. थोड़ी देर बाद कोशिश करें."
        elif exc.code in RETRY_CODES:
            detail_hi = f"Gemini अभी बहुत व्यस्त है (HTTP {exc.code}). थोड़ी देर बाद कोशिश करें."
        return _failed(f"Gemini HTTP {exc.code}: {detail}", detail_hi, retry=exc.code in RETRY_CODES)
    except TimeoutError:
        return slow
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            return slow
        return _failed(f"Cannot reach Gemini: {exc.reason}", "Gemini तक नहीं पहुँच पा रहे. इंटरनेट देखें.")

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        answer = json.loads(text.removeprefix("```json").removesuffix("```").strip())
        if not isinstance(answer, dict):
            raise ValueError("not a JSON object")
    except (KeyError, IndexError, TypeError, ValueError):
        reason = (data.get("promptFeedback") or {}).get("blockReason") or "unexpected response"
        return {**_failed(f"Gemini gave no usable answer ({reason}).", "Gemini ने काम का जवाब नहीं दिया. फिर कोशिश करें."),
                "broken": True}

    return clean(answer, model)


def _top3(result: dict) -> list[str]:
    """The millets the dashboard shows: result.top3, else the 3 highest probabilities.
    For looked-up values: every millet whose published range fits them."""
    if result.get("fits_published_range"):
        return list(result["fits_published_range"])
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


def _clean_fertilizer_answer(answer: dict, model: str) -> dict:
    """Keep only products Module 4 knows, whether Gemini names them or gives their grade."""
    known = {alias.lower(): name for name, grade in products().items() for alias in (name, grade)}
    find = lambda v: known.get(str(v or "").split(" (")[0].strip().lower())  # "DAP (18-46-0)" -> DAP  # noqa: E731
    verdict = str(answer.get("verdict", "")).lower()
    best = find(answer.get("best_product"))
    also = answer.get("also_ok")
    named = [find(v) for v in also] if isinstance(also, list) else []
    return {
        "ok": True,
        "model": model,
        "verdict": verdict if verdict in VERDICTS else "uncertain",
        "best_product": best,
        "also_ok": [p for p in dict.fromkeys(named) if p and p != best],
        "reason_en": str(answer.get("reason_en", ""))[:600],
        "reason_hi": str(answer.get("reason_hi", ""))[:600],
    }
