"""Weather-based disease risk for pearl millet: a warning before any leaf is spotted.

This needs no photo. It reads the hourly forecast for the farm and counts, per day,
how many hours sit inside the conditions that published work says favour each disease.

The thresholds are taken from ICRISAT Information Bulletin No. 89 (Thakur, Sharma and
Rao 2011), "Screening Techniques for Pearl Millet Diseases", and are quoted in
artifacts/disease_risk.json so they can be checked:

  Downy mildew  85-90% RH, 20-30 C                 (bulletin, Epidemiology, 2.4)
  Blast         >90% RH, 25-30 C                   (bulletin, section 3)
  Rust          clear cool nights below 20 C with dew   (bulletin, Epidemiology, 4.4)

What the counts mean is a choice made here, not something the bulletin states, and it
is written down in the JSON as "rule": a day is "favourable" when at least 6 hours of
that day meet the condition, and the risk over the forecast window is high when 3 or
more days are favourable, moderate at 1-2, low at 0. Six hours is used because the
bulletin's own field screening keeps high humidity and leaf wetness going for hours at
a time to get infection; it is a reasonable reading, not a validated number, and the
output says so.

For rust the bulletin's condition is dew, which Open-Meteo does not report. Dew is
estimated the usual way, by the hours when relative humidity is at or above 90%
(Sentelhas et al. 2008, Agricultural and Forest Meteorology 148:392-400, found an
RH >= 90% threshold the best of the simple estimators of leaf wetness duration). The
output labels this as estimated.

NOTHING here says a disease is present. It says the weather suits it, so the farmer
should walk the field and look. That wording is in the messages.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

_ART = Path(__file__).resolve().parents[1] / "artifacts"


def thresholds() -> dict:
    return json.loads((_ART / "disease_risk.json").read_text())


def assess(hourly: Dict[str, List], cfg: dict | None = None) -> dict:
    """Score the forecast.

    hourly needs the Open-Meteo keys: time, temperature_2m, relative_humidity_2m
    (precipitation is used only to report it, never to decide).
    Returns one entry per disease with level, favourable days and an explanation.
    """
    cfg = cfg or thresholds()
    times = hourly.get("time") or []
    temp = hourly.get("temperature_2m") or []
    rh = hourly.get("relative_humidity_2m") or []
    rain = hourly.get("precipitation") or [None] * len(times)
    n = min(len(times), len(temp), len(rh))
    if n == 0:
        return {"available": False, "reason": "no hourly forecast", "diseases": {}}

    days: Dict[str, Dict[str, float]] = {}
    for i in range(n):
        t, c, h = times[i], temp[i], rh[i]
        if c is None or h is None:
            continue
        day = str(t)[:10]
        hour = int(str(t)[11:13]) if len(str(t)) >= 13 else 12
        d = days.setdefault(day, {k: 0 for k in cfg["diseases"]})
        d.setdefault("_hours", 0)
        d["_hours"] += 1
        d["_rain"] = d.get("_rain", 0.0) + (rain[i] or 0.0 if i < len(rain) else 0.0)
        for name, spec in cfg["diseases"].items():
            w = spec["window"]
            ok = (w["rh_min"] <= h <= w.get("rh_max", 100)
                  and w["temp_min"] <= c <= w["temp_max"])
            if w.get("night_only"):
                ok = ok and (hour >= w["night_from_hour"] or hour <= w["night_to_hour"])
            if ok:
                d[name] += 1

    out: Dict[str, dict] = {}
    rule = cfg["rule"]
    for name, spec in cfg["diseases"].items():
        fav = sorted(day for day, d in days.items() if d[name] >= rule["favourable_hours_per_day"])
        if len(fav) >= rule["high_days"]:
            level = "high"
        elif fav:
            level = "moderate"
        else:
            level = "low"
        out[name] = {
            "level": level,
            "favourable_days": fav,
            "favourable_day_count": len(fav),
            "hours_per_day": {day: d[name] for day, d in sorted(days.items())},
            "condition_en": spec["condition_en"],
            "condition_hi": spec["condition_hi"],
            "estimated": bool(spec["window"].get("estimated_proxy")),
            "message_en": _message(name, level, len(fav), spec, "en"),
            "message_hi": _message(name, level, len(fav), spec, "hi"),
        }
    return {
        "available": True,
        "days_in_forecast": len(days),
        "rainfall_mm_per_day": {day: round(d.get("_rain", 0.0), 1) for day, d in sorted(days.items())},
        "generated_at": datetime.now().astimezone().isoformat(timespec="minutes"),
        "rule": rule,
        "diseases": out,
        "disclaimer_en": cfg["disclaimer_en"],
        "disclaimer_hi": cfg["disclaimer_hi"],
    }


def _message(name: str, level: str, days: int, spec: dict, lang: str) -> str:
    if lang == "hi":
        if level == "low":
            return f"अगले दिनों का मौसम {spec['name_hi']} के लिए अनुकूल नहीं दिख रहा।"
        d = "दिन" if days == 1 else "दिन"
        head = ("अधिक जोखिम" if level == "high" else "कुछ जोखिम")
        return (f"{spec['name_hi']}: {head}। अगले दिनों में {days} {d} का मौसम इस रोग के लिए अनुकूल है "
                f"({spec['condition_hi']})। खेत में जाकर पत्तियाँ देखें। इसका मतलब रोग लग गया है, ऐसा नहीं है।")
    if level == "low":
        return f"The next few days do not look favourable for {spec['name_en'].lower()}."
    head = "High risk" if level == "high" else "Some risk"
    d = "day" if days == 1 else "days"
    return (f"{spec['name_en']}: {head}. {days} {d} in the forecast suit this disease "
            f"({spec['condition_en']}). Walk the field and check the leaves. "
            "This does not mean the disease is present.")
