"""Crop health intelligence for Module 6: everything that comes AFTER the photo.

Pure functions, no I/O apart from reading artifacts/crop_health_kb.json. The dashboard
supplies the live inputs (sensor NPK, soil moisture status, weather forecast, history);
when one is missing the functions say so instead of filling a value in.

Two kinds of numbers appear in the output and the app keeps them apart:
  * sourced   - quoted from ICRISAT IB89 or TNAU (doses, weather windows, the 7-day
                downy mildew cycle, the ICRISAT 1-5 downy mildew scale);
  * settings  - this project's choices for turning those statements into a label
                (stage day ranges, severity bands, spray thresholds, differential
                weights, the +/-5 point trend band). Each one carries basis="project".
Nothing here is a validated forecast.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional

_ART = Path(__file__).resolve().parents[1] / "artifacts"
HA_PER_ACRE = 0.404686  # 1 acre = 0.404686 ha (exact definition: 4046.856 m2)
_KB: Optional[dict] = None
LEVELS = ["low", "moderate", "high"]


def kb() -> dict:
    global _KB
    if _KB is None:
        _KB = json.loads((_ART / "crop_health_kb.json").read_text())
    return _KB


def sources(ids: Iterable[str]) -> List[dict]:
    s = kb()["sources"]
    return [{"id": i, **s[i]} for i in ids if i in s]


# ------------------------------------------------------------------ growth stage
def growth_stage(sowing: Optional[str], today: Optional[date] = None, duration_days: Optional[float] = None,
                 override: Optional[str] = None) -> Dict:
    """Approximate stage from the sowing date, scaled to the variety's duration."""
    st = kb()["stages"]
    ref = st["reference_duration_days"]
    dur = float(duration_days) if duration_days else float(ref)
    if not 50 <= dur <= 150:
        raise ValueError("days to maturity must be between 50 and 150")
    scale = dur / ref
    today = today or date.today()
    calendar = []
    sow = date.fromisoformat(sowing) if sowing else None
    for s in st["list"]:
        a, b = round(s["from"] * scale), round(s["to"] * scale)
        row = {**s, "day_from": a, "day_to": b}
        if sow:
            row["date_from"] = (sow + timedelta(days=a)).isoformat()
            row["date_to"] = (sow + timedelta(days=b)).isoformat()
        row["pest_details"] = [{"id": p, **kb()["pests"][p]} for p in s["pests"]]
        calendar.append(row)
    out = {"basis": "project", "basis_en": st["basis_en"], "duration_days": dur, "calendar": calendar,
           "sowing_date": sowing}
    if override:
        cur = next((c for c in calendar if c["id"] == override), None)
        if cur is None:
            raise ValueError(f"unknown stage {override}")
        out.update(stage=cur, source="farmer")
    if sow is None:
        out.setdefault("source", None)
        out.setdefault("stage", None)
        out["days_after_sowing"] = None
        return out
    das = (today - sow).days
    out["days_after_sowing"] = das
    if das < 0:
        out.setdefault("stage", None)
        out["note_en"] = "The sowing date is in the future."
        return out
    if "stage" not in out:
        cur = next((c for c in calendar if c["day_from"] <= das < c["day_to"]), None)
        if cur is None:
            cur = calendar[-1] if das >= calendar[-1]["day_from"] else calendar[0]
        out.update(stage=cur, source="sowing date")
    return out


# ------------------------------------------------------------------ differential
FARMER_CUES = {
    "yellow_tips": "Yellowing from the leaf tip / margins toward the base",
    "yellowing_older": "Older (lower) leaves yellow first",
    "young_pale": "Young (new) leaves pale or yellow",
    "interveinal": "Yellow between veins, veins stay green",
    "white_patches": "Bleached white patches on leaves",
    "purple_red": "Dark red / purple colour on leaves",
    "margin_scorch": "Leaf edges dry and brown with red streaks",
    "stunted": "Plants stunted, thin",
    "uniform_pale": "Whole plant evenly pale",
    "spots_lesions": "Distinct spots or lesions with an edge",
    "pustules": "Raised orange/brown powdery pustules",
    "white_growth_under": "White downy growth under the leaf (morning)",
    "dead_heart": "Central shoot dried (dead heart)",
    "holes": "Holes / shot holes in leaves or stem",
    "midrib_mining": "Red mining in the midrib",
    "insects_seen": "Insects or larvae seen on plants",
    "empty_grain": "Empty, chaffy or shrivelled grains",
    "wilting": "Leaves rolling or wilting in the afternoon",
    "patchy_dry": "Dry patches in one part of the field",
}
_FUNGAL_CUES = {"spots_lesions", "pustules", "white_growth_under"}
_PEST_CUES = {"dead_heart", "holes", "midrib_mining", "insects_seen", "empty_grain"}
_ENV_CUES = {"wilting", "patchy_dry"}
WEIGHTS_EN = ("Scoring weights are this project's settings: model diagnosis up to 3 points (confidence x 3), "
              "each matching symptom 1 point (pest signs 1.5), low soil moisture 1.5, soil fertility rated "
              "'Less Fertile' 1, weather favouring a disease 0.5. A category needs at least 1.5 points and a "
              "0.5-point lead to be named; otherwise the answer is 'inconclusive'.")


def differential(diagnosis: Optional[dict], cues: Iterable[str] = (), soil: Optional[dict] = None,
                 moisture: Optional[dict] = None, weather_risk: Optional[dict] = None,
                 stage: Optional[dict] = None) -> Dict:
    """Disease vs pest vs nutrient vs environment, with the reasons behind each point."""
    K = kb()
    cues = [c for c in cues if c in FARMER_CUES]
    score = {k: 0.0 for k in K["categories"]}
    why: Dict[str, List[str]] = {k: [] for k in K["categories"]}
    used, missing = [], []

    # 1. the photo
    if diagnosis and diagnosis.get("status") == "ok":
        d = diagnosis["disease"]
        if d != "Healthy":
            cat = K["model_classes"].get(d, {}).get("category") or "fungal"
            pts = round(3 * float(diagnosis.get("confidence") or 0), 2)
            score[cat] += pts
            why[cat].append(f"Photo model: {d} at {round(100 * diagnosis['confidence'])}% (+{pts}). "
                            + K["model_classes"].get(d, {}).get("note_en", ""))
        else:
            why["fungal"].append("Photo model found no Rust, Blast or Downy mildew on this leaf (0).")
        used.append("photo")
    elif diagnosis and diagnosis.get("status") == "uncertain":
        score["fungal"] += 1.0
        why["fungal"].append("Photo model sees a millet leaf but cannot tell the condition apart (+1).")
        used.append("photo (uncertain)")
    else:
        missing.append("a clear leaf photo")

    # 2. farmer-reported symptoms
    for c in cues:
        label = FARMER_CUES[c]
        if c in _FUNGAL_CUES:
            score["fungal"] += 1
            why["fungal"].append(f"You saw: {label} (+1).")
        if c in _PEST_CUES:
            score["pest"] += 1.5
            pests = [p["name_en"] for p in K["pests"].values() if c in p["cues"]]
            why["pest"].append(f"You saw: {label} (+1.5)" + (f" - matches {', '.join(pests)} (TNAU)." if pests else "."))
        if c in _ENV_CUES:
            score["environmental"] += 1
            why["environmental"].append(f"You saw: {label} (+1).")
        nut = [n["name_en"] for k, n in K["nutrients"].items() if not k.startswith("_") and c in n["cues"]]
        if nut:
            score["nutrient"] += 1
            why["nutrient"].append(f"You saw: {label} (+1) - fits {', '.join(nut)} deficiency (TNAU).")
    if cues:
        used.append("your symptoms")
    else:
        missing.append("what you see on the plants (symptom list)")

    # 3. soil fertility from the live NPK reading (Module 1)
    if soil and soil.get("fertility"):
        f = soil["fertility"]
        if f == "Less Fertile":
            score["nutrient"] += 1
            why["nutrient"].append("Soil fertility module rates the current NPK reading 'Less Fertile' (+1).")
        else:
            why["nutrient"].append(f"Soil fertility module rates the current NPK reading '{f}' (0): "
                                   "it does not point to a general shortage.")
        used.append("soil NPK (Module 1)")
    else:
        missing.append("a soil NPK reading")

    # 4. soil moisture (Module 2, FAO-56 status)
    lvl = (moisture or {}).get("level")
    if lvl in ("Low", "Moderate", "High"):
        if lvl == "Low":
            score["environmental"] += 1.5
            why["environmental"].append("Soil moisture is Low: more than 55% of available water used (FAO-56, Module 2) (+1.5).")
        else:
            why["environmental"].append(f"Soil moisture is {lvl} (Module 2): not a drought signal (0).")
        used.append("soil moisture (Module 2)")
    else:
        missing.append("a soil moisture reading with the soil type set (Module 2)")

    # 5. weather
    if weather_risk and weather_risk.get("available"):
        hot = [n for n, d in weather_risk["diseases"].items() if d["level"] in ("moderate", "high")]
        if hot:
            score["fungal"] += 0.5
            why["fungal"].append(f"Forecast weather suits {', '.join(hot)} (+0.5).")
        used.append("weather forecast")
    else:
        missing.append("the weather forecast (farm location)")

    for k in ("bacterial", "viral"):
        why[k].append("This app has no model and no verified symptom guide for bacterial or viral diseases of "
                      "pearl millet, so it cannot point to them. If you suspect one, ask an expert.")

    ranked = sorted(((k, round(v, 2)) for k, v in score.items() if k != "unknown"), key=lambda kv: -kv[1])
    top, second = ranked[0], ranked[1]
    decided = top[1] >= 1.5 and top[1] - second[1] >= 0.5
    result = top[0] if decided else "unknown"
    questions = []
    if not decided:
        if "what you see on the plants (symptom list)" in missing:
            questions.append("Tick the symptoms you see on the plants.")
        questions.append("Are the older (lower) leaves or the young (top) leaves affected first?")
        questions.append("Is the problem in patches, along one side, or spread across the field?")
        questions.append("Take a soil test or connect the NPK sensor; send photos to an expert if unsure.")
    nutrient_hints = []
    if result == "nutrient" or score["nutrient"] >= 1:
        for k, n in K["nutrients"].items():
            if k.startswith("_"):
                continue
            hits = [c for c in cues if c in n["cues"]]
            if hits:
                nutrient_hints.append({"nutrient": n["name_en"], "matches": len(hits), "symptom_en": n["symptom_en"],
                                       "fix_en": n["fix_en"], "source": sources([n["source"]])})
        nutrient_hints.sort(key=lambda h: -h["matches"])
    return {
        "category": result,
        "category_en": K["categories"][result]["en"],
        "category_hi": K["categories"][result]["hi"],
        "scores": dict(ranked),
        "reasons": {k: v for k, v in why.items() if v},
        "inputs_used": used,
        "inputs_missing": missing,
        "questions": questions,
        "nutrient_hints": nutrient_hints,
        "nutrient_caveat_en": K["nutrients"]["_caveat_en"],
        "basis": "project",
        "weights_en": WEIGHTS_EN,
        "stage": (stage or {}).get("name_en"),
    }


# ------------------------------------------------------------------ spread forecast
def _shift(level: str, by: int) -> str:
    return LEVELS[max(0, min(len(LEVELS) - 1, LEVELS.index(level) + by))]


def spread_forecast(disease: Optional[str], weather_risk: Optional[dict], severity: Optional[dict] = None,
                    stage: Optional[dict] = None, trend: Optional[str] = None, moisture: Optional[dict] = None,
                    days_after_sowing: Optional[int] = None) -> Dict:
    """Indicative 3-7 day risk of the detected disease progressing. Never a forecast of fact."""
    K = kb()
    base = {"indicative": True,
            "label_en": "Indicative risk assessment - not a validated forecast. No field records were "
                        "available to test it.",
            "disease": disease}
    if not disease or disease not in ("Rust", "Blast", "Downy mildew"):
        return {**base, "available": False,
                "reason_en": "Progression is assessed only after the photo model confirms Rust, Blast or Downy mildew."}
    if not weather_risk or not weather_risk.get("available"):
        return {**base, "available": False,
                "reason_en": "No weather forecast: set the farm location and connect to the internet. "
                             "Without the forecast no risk is given."}
    d = weather_risk["diseases"].get(disease)
    if d is None:
        return {**base, "available": False, "reason_en": "No weather window for this disease."}
    level = d["level"]
    factors = [{"factor": "Weather", "effect": 0, "detail_en": d["message_en"], "source": "ICRISAT IB89 windows"}]
    sev = (severity or {}).get("level")
    if sev in ("moderate", "high"):
        level = _shift(level, 1)
        factors.append({"factor": "Severity", "effect": +1,
                        "detail_en": f"Image severity estimate is {sev}: more infected tissue means more spores for nearby plants."})
    elif sev in ("trace", "low"):
        factors.append({"factor": "Severity", "effect": 0, "detail_en": f"Image severity estimate is {sev}."})
    if trend == "worsening":
        level = _shift(level, 1)
        factors.append({"factor": "History", "effect": +1, "detail_en": "Your previous scans show symptoms getting worse."})
    elif trend in ("improving", "stable"):
        factors.append({"factor": "History", "effect": 0, "detail_en": f"Your previous scans show symptoms {trend}."})
    else:
        factors.append({"factor": "History", "effect": 0, "detail_en": "No earlier scan of this field to compare."})
    sid = (stage or {}).get("id")
    if disease == "Rust" and sid in ("grain_filling", "maturity"):
        level = _shift(level, -1)
        factors.append({"factor": "Crop stage", "effect": -1,
                        "detail_en": "ICRISAT: rust causes substantial losses when infection comes BEFORE flowering; the crop is past that."})
    elif disease == "Rust" and sid in ("tillering", "booting", "vegetative"):
        factors.append({"factor": "Crop stage", "effect": 0,
                        "detail_en": "Before flowering: the stage when rust losses are largest (ICRISAT)."})
    elif disease == "Downy mildew" and days_after_sowing is not None:
        note = ("within the first 45 days, when TNAU advises pulling out infected plants"
                if days_after_sowing <= 45 else "past 45 days after sowing (TNAU's roguing window)")
        factors.append({"factor": "Crop stage", "effect": 0, "detail_en": f"Day {days_after_sowing} after sowing: {note}."})
    elif not sid:
        factors.append({"factor": "Crop stage", "effect": 0, "detail_en": "Sowing date not set: stage not considered."})
    factors.append({"factor": "Soil moisture", "effect": 0,
                    "detail_en": ("Not used for this disease: the sources tie it to air humidity, temperature and "
                                  "leaf wetness, not soil moisture.") +
                                 (f" Current soil moisture: {moisture['level']}." if (moisture or {}).get("level") else "")})

    cycle = K["disease_facts"][disease].get("cycle_days")
    timeline = []
    rain = weather_risk.get("rainfall_mm_per_day", {})
    for day, hours in sorted(d["hours_per_day"].items())[:7]:
        fav = hours >= weather_risk["rule"]["favourable_hours_per_day"]
        row = {"date": day, "favourable_hours": hours, "favourable": fav, "rain_mm": rain.get(day)}
        if fav and cycle:
            row["symptoms_may_show_on"] = (date.fromisoformat(day) + timedelta(days=cycle)).isoformat()
        timeline.append(row)
    actions = ["Walk the field and look at plants around the ones you photographed.",
               "Scan again in 3-4 days to see if symptoms spread." if level != "low"
               else "Scan again in about a week, or sooner after rain."]
    actions += K["treatments"]["non_chemical"].get(disease, [])
    return {**base, "available": True, "level": level, "weather_level": d["level"], "factors": factors,
            "timeline": timeline, "cycle_days": cycle,
            "cycle_note_en": (f"ICRISAT: under favourable weather one cycle from infection to new spores takes about "
                              f"{cycle} days, so infections on a favourable day may show about {cycle} days later.")
                             if cycle else None,
            "actions": actions,
            "rule_en": "Starts from the weather level (ICRISAT windows, project day-count rule), then moves one step "
                       "up for moderate/high image severity or worsening history, one step down for rust after flowering. "
                       "These adjustments are project settings.",
            "spread_en": K["disease_facts"][disease]["spread_en"]}


def scenarios(disease: Optional[str], forecast: Optional[dict] = None) -> Dict:
    """'What happens if I do nothing?' - two sourced, qualitative scenarios."""
    K = kb()
    f = K["disease_facts"].get(disease or "")
    if not f or disease not in ("Rust", "Blast", "Downy mildew"):
        return {"available": False, "reason_en": "Shown only for a confirmed Rust, Blast or Downy mildew diagnosis."}
    fav = sum(1 for t in (forecast or {}).get("timeline", []) if t["favourable"])
    days = len((forecast or {}).get("timeline", []))
    wx = (f"{fav} of the next {days} days have weather that suits {disease.lower()}." if days else
          "No forecast available, so the weather part is unknown.")
    return {
        "available": True,
        "disease": disease,
        "no_action": {"symptoms_en": f["untreated_en"], "spread_en": f["spread_en"] + " " + wx,
                      "yield_en": f["yield_loss_en"],
                      "risk": (forecast or {}).get("level")},
        "with_action": {"symptoms_en": f["treated_en"],
                        "spread_en": "Removing infected plants and stubble lowers the amount of spores; a spray at first "
                                     "symptoms is what TNAU lists. How much it helps in your field cannot be predicted "
                                     "from the available data.",
                        "yield_en": "No validated figure for how much yield is saved by treatment was found in the sources."},
        "uncertainty_en": "These are descriptions from ICRISAT and TNAU, not a simulation of your field. "
                          "No numbers are given where the sources give none.",
        "sources": sources(f["sources"]),
    }


# ------------------------------------------------------------------ treatment + cost
def treatment_plan(disease: Optional[str], stage: Optional[dict] = None) -> Dict:
    T = kb()["treatments"]
    if disease in (None, "Healthy"):
        return {"available": False, "reason_en": "No disease confirmed: no treatment is recommended."}
    prods = [{"id": pid, **p, "repeat": (p.get("repeat_en") or {}).get(disease),
              "sources": sources(p["sources"])}
             for pid, p in T["products"].items() if disease in p["diseases"]]
    warn = []
    sid = (stage or {}).get("id")
    if sid in ("grain_filling", "maturity"):
        warn.append("The crop is near harvest: check the pre-harvest waiting period on the label before any spray. "
                    "The sources used here do not give it.")
    return {"available": True, "disease": disease, "non_chemical": T["non_chemical"].get(disease, []),
            "biological_en": T["biological_en"], "chemical": prods, "note_en": T["note_en"],
            "ppe_en": T["ppe_en"], "ppe_sources": sources([T["ppe_source"]]),
            "water_volume_en": T["water_volume_en"], "stage_warnings": warn,
            "pre_harvest_interval": None,
            "pre_harvest_interval_en": "Not given in the sources: read the product label.",
            "expert_en": "Confirm the disease, product and dose with your KVK or agriculture officer before spraying."}


def treatment_cost(product_id: str, acres: float, price_per_kg: Optional[float] = None,
                   sprays: int = 1, labour_days_per_acre: Optional[float] = None,
                   wage_per_day: Optional[float] = None, other_cost: float = 0.0) -> Dict:
    """Quantity from the published per-hectare dose; money only from numbers the farmer typed."""
    P = kb()["treatments"]["products"]
    if product_id not in P:
        raise ValueError(f"unknown product {product_id}")
    if not (0 < acres <= 1000):
        raise ValueError("field size must be between 0 and 1000 acres")
    if not (1 <= sprays <= 5):
        raise ValueError("number of sprays must be 1 to 5")
    p = P[product_id]
    ha = acres * HA_PER_ACRE
    grams = p["dose_per_ha"] * ha * sprays
    out = {"product": p["name"], "acres": acres, "hectares": round(ha, 3), "sprays": sprays,
           "dose_per_ha_g": p["dose_per_ha"], "dose_per_acre_g": round(p["dose_per_ha"] * HA_PER_ACRE, 1),
           "quantity_g": round(grams, 1), "quantity_kg": round(grams / 1000, 3),
           "formula_en": f"{p['dose_per_ha']} g/ha x {round(ha, 3)} ha x {sprays} spray(s); 1 acre = {HA_PER_ACRE} ha.",
           "sources": sources(p["sources"])}
    missing = []
    product_cost = labour_cost = None
    if price_per_kg is not None:
        if price_per_kg < 0:
            raise ValueError("price cannot be negative")
        product_cost = round(grams / 1000 * price_per_kg, 2)
    else:
        missing.append("product price per kg (from your local shop)")
    if labour_days_per_acre is not None and wage_per_day is not None:
        if labour_days_per_acre < 0 or wage_per_day < 0:
            raise ValueError("labour values cannot be negative")
        labour_cost = round(labour_days_per_acre * acres * sprays * wage_per_day, 2)
    else:
        missing.append("labour days per acre and daily wage")
    out.update(product_cost=product_cost, labour_cost=labour_cost, other_cost=round(other_cost, 2),
               total=(round((product_cost or 0) + (labour_cost or 0) + other_cost, 2)
                      if product_cost is not None or labour_cost is not None else None),
               per_acre=(round(((product_cost or 0) + (labour_cost or 0) + other_cost) / acres, 2)
                         if product_cost is not None or labour_cost is not None else None),
               missing=missing, complete=not missing,
               price_note_en="No prices are built in because none can be verified: enter what your shop and labour charge.")
    return out


# ------------------------------------------------------------------ spray advisor
def spray_advice(hourly: dict, product_id: Optional[str] = None, now: Optional[datetime] = None, hours: int = 48) -> Dict:
    """Suitable / Caution / Not recommended for each forecast hour, with the reason."""
    S = kb()["spray"]
    L = S["limits"]
    t = hourly.get("time") or []
    if not t:
        return {"available": False, "reason_en": "No hourly forecast."}
    get = lambda k: hourly.get(k) or [None] * len(t)  # noqa: E731
    temp, rh, wind = get("temperature_2m"), get("relative_humidity_2m"), get("wind_speed_10m")
    pp, pr = get("precipitation_probability"), get("precipitation")
    now = now or datetime.now()
    start = now.strftime("%Y-%m-%dT%H:00")
    rows = []
    last_rain_idx = None
    for i, ts in enumerate(t):
        if (pr[i] or 0) >= L["rain_mm_stop"]:
            last_rain_idx = i
        if ts < start:
            continue
        if len(rows) >= hours:
            break
        reasons, worst = [], 0
        def flag(level, msg):  # noqa: E306
            nonlocal worst
            worst = max(worst, level)
            reasons.append(msg)
        if wind[i] is None:
            flag(1, "wind speed unknown")
        elif wind[i] > L["wind_stop_kmh"]:
            flag(2, f"wind {wind[i]:.0f} km/h - spray drifts")
        elif wind[i] > L["wind_caution_kmh"]:
            flag(1, f"wind {wind[i]:.0f} km/h")
        if (pr[i] or 0) >= L["rain_mm_stop"]:
            flag(2, f"rain {pr[i]} mm this hour")
        nxt = [(pr[j] or 0) for j in range(i + 1, min(i + 1 + L["hours_after_rain_free"], len(t)))]
        if any(v >= L["rain_mm_stop"] for v in nxt):
            flag(2, f"rain forecast within {L['hours_after_rain_free']} h - may wash off")
        if pp[i] is not None:
            if pp[i] >= L["rain_prob_stop"]:
                flag(2, f"rain chance {pp[i]}%")
            elif pp[i] >= L["rain_prob_caution"]:
                flag(1, f"rain chance {pp[i]}%")
        if temp[i] is not None:
            if temp[i] >= L["temp_stop_c"]:
                flag(2, f"{temp[i]:.0f} C - too hot")
            elif temp[i] >= L["temp_caution_c"]:
                flag(1, f"{temp[i]:.0f} C - hot")
        hour = int(ts[11:13])
        if hour < 6 or hour >= 19:
            flag(2, "dark - spray in daylight")
        rows.append({"time": ts, "status": ["suitable", "caution", "not_recommended"][worst],
                     "reasons": reasons, "wind_kmh": wind[i], "rain_prob": pp[i], "rain_mm": pr[i],
                     "temp_c": temp[i], "rh": rh[i]})
    # first stretch of at least 2 consecutive suitable hours
    window, run = None, []
    for r in rows + [None]:
        if r is not None and r["status"] == "suitable":
            run.append(r)
            continue
        if len(run) >= 2:
            window = {"from": run[0]["time"], "to": run[-1]["time"], "hours": len(run)}
            break
        run = []
    now_row = rows[0] if rows else None
    prod = kb()["treatments"]["products"].get(product_id or "")
    return {"available": True, "now": now_row, "next_window": window, "hours": rows,
            "basis": "project", "basis_en": S["basis_en"], "limits": L, "source": sources([S["source"]]),
            "label_en": ("Follow the label of " + prod["name"] + ": its rain-free period and conditions override "
                         "these settings. The sources used here do not give them.") if prod else
                        "Follow the product label: its conditions override these settings."}


# ------------------------------------------------------------------ yield impact
def dm_severity(counts: Dict[str, int]) -> Dict:
    """ICRISAT IB89 downy mildew severity from plants counted in score classes 1-5."""
    n = {int(k): int(v) for k, v in counts.items() if str(k) in "12345" and int(v) >= 0}
    N = sum(n.values())
    if N < 10:
        raise ValueError("count at least 10 plants")
    losses = [((s - 1) / 4) for s, c in n.items() for _ in range(c)]
    mean = sum(losses) / N
    sd = math.sqrt(sum((x - mean) ** 2 for x in losses) / (N - 1)) if N > 1 else 0.0
    half = 1.96 * sd / math.sqrt(N)
    return {"plants": N, "severity_pct": round(100 * mean, 1),
            "range_pct": [round(100 * max(0.0, mean - half), 1), round(100 * min(1.0, mean + half), 1)],
            "formula_en": kb()["disease_facts"]["Downy mildew"]["yield_basis_en"],
            "range_en": "95% range from the plants you counted (sampling only: the more plants, the narrower)."}


def yield_impact(disease: Optional[str], baseline: Optional[dict] = None,
                 dm_counts: Optional[Dict[str, int]] = None, severity: Optional[dict] = None) -> Dict:
    """Estimated grain loss as a RANGE.

    Downy mildew with plant counts -> the ICRISAT 1-5 method (loss read straight off the
    share of infected tillers). Otherwise the published maximum loss for that disease,
    scaled by the symptom share measured in the photo (a project rule, labelled as such).
    """
    K = kb()
    F = K["disease_facts"]
    rule = K["yield_rule"]
    base_kg = (baseline or {}).get("yield_kg_ha")
    out = {"disease": disease, "baseline": baseline,
           "baseline_en": ("Expected yield without disease from the Crop Yield module (district records): "
                           f"{round(base_kg)} kg/ha." if base_kg else
                           "No baseline yield: set state and district in the crop profile, and the loss is also "
                           "shown in kg/ha.")}
    if disease in (None, "Healthy"):
        return {**out, "available": False, "reason_en": "No disease confirmed: no yield loss is estimated."}
    f = F.get(disease)
    if not f:
        return {**out, "available": False, "reason_en": "No data for this disease."}
    out["context_en"] = f["yield_loss_en"]
    out["quote_en"] = f.get("loss_quote")
    out["sources"] = sources(f.get("loss_sources") or f["sources"])

    def with_kg(res: dict) -> dict:
        if base_kg and res.get("loss_range_pct"):
            lo, hi = res["loss_range_pct"]
            res["loss_kg_ha_range"] = [round(base_kg * lo / 100), round(base_kg * hi / 100)]
            res["kept_kg_ha_range"] = [round(base_kg * (1 - hi / 100)), round(base_kg * (1 - lo / 100))]
        return res

    if disease == "Downy mildew" and dm_counts:
        sev = dm_severity(dm_counts)
        return with_kg({**out, "available": True, "method": "icrisat_counts", "loss_pct": sev["severity_pct"],
                        "loss_range_pct": sev["range_pct"], "counts": sev,
                        "method_en": sev["formula_en"], "range_en": sev["range_en"],
                        "assumption_en": "Assumes loss is proportional to the share of infected productive tillers, "
                                         "as the ICRISAT 1-5 scale implies, and that the plants you counted "
                                         "represent the field."})

    share = (severity or {}).get("symptom_share")
    cap = f.get("loss_pct_max")
    thr = f.get("loss_threshold_pct")
    if share is None or cap is None:
        res = {**out, "available": False,
               "reason_en": "The leaf area with symptoms could not be measured in this photo, so no percentage "
                            "is given. The published figures are shown above."}
        if disease == "Downy mildew":
            res["needs"] = "dm_counts"
            res["reason_en"] += " Count 10 or more plants on the ICRISAT 1-5 scale for a figure from your own field."
        return res
    pct = share * 100
    if thr is not None and pct < thr:
        return {**out, "available": True, "method": "below_threshold", "loss_range_pct": [0.0, 0.0],
                "loss_pct": 0.0, "severity_pct": round(pct, 1),
                "method_en": f"The photo shows about {round(pct, 1)}% of the leaf area affected. "
                             f"{f['loss_quote']} ({thr}%), so little or no grain loss is expected yet.",
                "assumption_en": "Keep watching: the same source measured a 76% loss once severity went well past "
                                 "that point in a bad season."}
    scaled = min(cap, cap * share)
    res = {**out, "available": True, "method": "scaled_from_photo", "severity_pct": round(pct, 1),
           "loss_pct": round(scaled, 1), "loss_range_pct": [round(scaled / 2, 1), round(scaled, 1)],
           "method_en": f"About {round(pct, 1)}% of the leaf area in your photo shows symptoms. Published maximum "
                        f"loss for {disease.lower()} is {cap}%, scaled by that share.",
           "assumption_en": rule["basis_en"]}
    if disease == "Downy mildew":
        res["needs"] = "dm_counts"
        res["better_en"] = ("A leaf photo is a weak guide for downy mildew, which kills whole tillers. Count 10 or "
                            "more plants on the ICRISAT 1-5 scale below for a figure from your own field.")
    return with_kg(res)


# ------------------------------------------------------------------ health score + trend
TREND_BAND = 5  # project setting: a change under 5 points is "stable"


# What a confirmed disease and each severity band cost the score. Project settings, not a
# published index: a leaf with 3% of its area in blast lesions is not a 97/100 healthy leaf,
# because the fungus is alive, spreading and will not leave on its own. The same arithmetic runs
# on every scan, so scores of one field stay comparable over time.
DISEASE_PENALTY = 40
BAND_PENALTY = {"trace": 5, "low": 15, "moderate": 30, "high": 45}
SYSTEMIC_PENALTY = {"Downy mildew": 10}      # ICRISAT: an infected plant does not recover
SCORE_FLOOR = 5


def health_score(diagnosis: dict, symptom: Optional[dict], severity: Optional[dict] = None) -> Dict:
    """One number for this leaf, built from parts the farmer can see listed.

    Healthy leaf: the score is simply the share of the leaf without symptoms. Named disease: a
    fixed deduction for having the disease at all, plus the severity band, plus a little more for
    downy mildew, which is systemic. Every deduction is returned in `breakdown`.
    """
    if diagnosis.get("status") != "ok":
        return {"score": None, "reason_en": "No score: the photo did not give a confirmed reading."}
    if not symptom or not symptom.get("available"):
        return {"score": None, "reason_en": "No score: the leaf area could not be measured in this photo "
                                            "(for example a whole earhead or a uniformly yellow leaf)."}
    share = symptom["symptom_share"]
    disease = diagnosis.get("disease")
    band = (severity or {}).get("level")
    if not band:
        import severity as sev_mod          # the bands live with the measurement that produces them
        band = next(name for cut, name in sev_mod.SEVERITY_BANDS if share < cut)
    breakdown = []
    if disease in (None, "Healthy"):
        score = 100 - round(100 * share)
        if share:
            breakdown.append({"points": -round(100 * share), "why_en": f"{round(100 * share)}% of the leaf area "
                                                                       "shows symptoms, but no disease was named"})
        method = ("No disease was named, so the score is the share of the leaf without visible symptoms: "
                  "100 - 100 x symptom area.")
    else:
        score = 100 - DISEASE_PENALTY
        breakdown.append({"points": -DISEASE_PENALTY, "why_en": f"{disease} was read from the photo: a living "
                                                                "infection that spreads if nothing is done"})
        band_cost = BAND_PENALTY.get(band, 0)
        score -= band_cost
        breakdown.append({"points": -band_cost, "why_en": f"severity {band} ({round(100 * share)}% of the leaf area "
                                                          "in this photo)"})
        extra = SYSTEMIC_PENALTY.get(disease, 0)
        if extra:
            score -= extra
            breakdown.append({"points": -extra, "why_en": "downy mildew is systemic: an infected plant does not "
                                                          "recover (ICRISAT)"})
        method = (f"Starts at 100. A named disease costs {DISEASE_PENALTY} points, the severity band costs "
                  f"{BAND_PENALTY['trace']}-{BAND_PENALTY['high']} more, and downy mildew costs "
                  f"{SYSTEMIC_PENALTY['Downy mildew']} extra because an infected plant does not recover.")
    score = max(SCORE_FLOOR, min(100, score))
    return {"score": score, "symptom_share": share, "severity_band": band, "breakdown": breakdown,
            "basis": "project",
            "method_en": method + " The deductions are this project's settings, not a published health index. "
                                  "The same arithmetic runs on every scan, so scores of one field can be compared. "
                                  "It measures one photo, not the whole field.",
            "diagnosis": disease}


def trend(scores: List[dict]) -> Dict:
    """scores: confirmed scans of one field, oldest first, each {"score": int|None, "disease": str, "time": str}.

    Compares the latest scan with the one before it. A change between Healthy and a disease
    decides on its own; otherwise both scans need a score."""
    if len(scores) < 2:
        return {"trend": None, "reason_en": "Need at least two confirmed scans of this field."}
    prev, cur = scores[-2], scores[-1]
    rule = (f"Improving/worsening when the score changes by {TREND_BAND} or more points, or the diagnosis "
            "changes between Healthy and a disease; otherwise stable. The 5-point band is a project setting.")
    base = {"current": cur.get("score"), "previous": prev.get("score"), "rule_en": rule,
            "diagnosis_change": [prev.get("disease"), cur.get("disease")]}
    sick = lambda d: d not in (None, "Healthy")  # noqa: E731
    if sick(prev.get("disease")) and cur.get("disease") == "Healthy":
        return {**base, "trend": "improving", "change": None}
    if prev.get("disease") == "Healthy" and sick(cur.get("disease")):
        return {**base, "trend": "worsening", "change": None}
    if cur.get("score") is None or prev.get("score") is None:
        return {**base, "trend": None, "change": None,
                "reason_en": "One of the last two scans could not be scored, so the change cannot be measured."}
    delta = cur["score"] - prev["score"]
    t = "improving" if delta >= TREND_BAND else "worsening" if delta <= -TREND_BAND else "stable"
    return {**base, "trend": t, "change": delta}
