"""Environmental (agronomic) suitability of the 8 millet varieties: FAO EcoCrop ranges.

Since milletiq-up-1.0.0 the recommendation itself is made by src/milletiq.py (Uttar Pradesh NPK
references). MILLETIQ uses this module for the environmental assessment (temperature, soil pH,
seasonal rainfall), input validation and pH classes. The recommend() below is the earlier
millet-1.0.0 engine, kept for reference; the dashboard and predict.py no longer call it.

Knowledge-based engine, built only from cited requirement ranges
(data/millet/millet_consolidated_v1.csv; sources in data/millet/DATA_SOURCES.md).

Method (FAO EcoCrop, Hijmans et al.): for each factor a variety scores
  1.0 inside its optimum range, 0.0 outside its absolute range, linear in between.
The variety's suitability is its weakest factor (Liebig's law of the minimum).
Scored factors: temperature, seasonal rainfall (when known) and soil pH.
N, P, K do not change suitability (they can be corrected with fertilizer); they
drive the NPK analysis and the soil-test-based fertilizer advice instead.
Humidity and soil type are reported, not scored: the sources give no numbers
for most varieties.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "millet"
CONSOLIDATED = DATA / "millet_consolidated_v1.csv"
STATE_DOSES = DATA / "millet_fertilizer_by_state_v1.csv"
CONFIG = DATA / "millet_config.json"
VERSION = "millet-1.0.0"

# display bands for the suitability score (chosen for this dashboard; documented)
BANDS = [(80, "highly suitable"), (50, "suitable"), (20, "marginal"), (0, "not suitable")]
RECOMMEND_MIN = 50   # a variety is recommended only at or above this score
MARGINAL_MIN = 20    # below this no variety is offered at all

# USDA Soil Survey Manual soil reaction classes
PH_CLASSES = [(3.5, "ultra acid"), (4.5, "extremely acid"), (5.1, "very strongly acid"), (5.6, "strongly acid"),
              (6.1, "moderately acid"), (6.6, "slightly acid"), (7.4, "neutral"), (7.9, "slightly alkaline"),
              (8.5, "moderately alkaline"), (9.1, "strongly alkaline"), (99, "very strongly alkaline")]

# Indian soil test ratings for available nutrients, kg/ha (Muhr et al., 1965)
NPK_RATINGS = {"N": (280, 560), "P": (10, 25), "K": (108, 280)}
NPK_NAMES = {"N": "Nitrogen", "P": "Phosphorus", "K": "Potassium"}
# sensor mg/kg -> kg/ha for the 0-15 cm layer at bulk density 1.5 g/cm3 (assumption, see docs)
MGKG_TO_KGHA = 2.24
# soil-test adjustment of the recommended dose: low +25 %, medium as is, high -25 %
ADJUST = {"low": 1.25, "medium": 1.0, "high": 0.75}

LIMITS = {"N": (0, 1999), "P": (0, 1999), "K": (0, 1999), "pH": (3.0, 10.0),
          "Temperature": (-20.0, 60.0), "Humidity": (0.0, 100.0), "Seasonal_Rainfall": (0.0, 20000.0)}


def _num(v) -> float | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def factor_score(value: float, abs_min: float, opt_min: float, opt_max: float, abs_max: float) -> float:
    """EcoCrop trapezoid: 1 inside optimum, 0 outside absolute limits, linear between."""
    if opt_min <= value <= opt_max:
        return 1.0
    if value < opt_min:
        return 0.0 if value <= abs_min or opt_min == abs_min else (value - abs_min) / (opt_min - abs_min)
    return 0.0 if value >= abs_max or abs_max == opt_max else (abs_max - value) / (abs_max - opt_max)


def band(score: int) -> str:
    return next(name for lo, name in BANDS if score >= lo)


def ph_class(ph: float) -> str:
    return next(name for hi, name in PH_CLASSES if ph < hi)


def load_config() -> dict:
    cfg = {"seasonal_rainfall_mm": None, "soil_type": None, "state": None, "irrigated": False}
    if CONFIG.is_file():
        cfg.update({k: v for k, v in json.loads(CONFIG.read_text()).items() if not k.startswith("_")})
    env = {"seasonal_rainfall_mm": "VRPS_SEASONAL_RAINFALL_MM", "soil_type": "VRPS_SOIL_TYPE",
           "state": "VRPS_STATE", "irrigated": "VRPS_IRRIGATED"}
    for key, var in env.items():
        if os.environ.get(var):
            cfg[key] = os.environ[var]
    cfg["irrigated"] = str(cfg.get("irrigated")).strip().lower() in ("1", "true", "yes")
    return cfg


class MilletRecommender:
    def __init__(self, consolidated: Path = CONSOLIDATED, state_doses: Path = STATE_DOSES) -> None:
        with open(consolidated, newline="", encoding="utf-8") as f:
            self.varieties = list(csv.DictReader(f))
        for v in self.varieties:
            for key in list(v):
                if key.split("_")[0] in ("temp", "rain", "ph") and key.split("_")[-1] in ("min", "max"):
                    v[key] = float(v[key])
        # multi-state doses are archived (MILLETIQ is Uttar Pradesh only); skipped when absent
        self.state_doses: dict[str, dict[str, dict]] = {}
        if Path(state_doses).is_file():
            with open(state_doses, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    self.state_doses.setdefault(r["variety"], {})[r["state"].lower()] = r

    # ---- input checks -------------------------------------------------------
    @staticmethod
    def validate(f: Mapping[str, Any]) -> tuple[dict, list[str]]:
        """Clean inputs. Returns (values, problems); any problem means no recommendation."""
        vals: dict[str, float | None] = {k: _num(f.get(k)) for k in LIMITS}
        problems = []
        for k in ("N", "P", "K", "pH", "Temperature"):
            if vals[k] is None:
                problems.append(f"{k} is missing or not a number")
        for k, (lo, hi) in LIMITS.items():
            v = vals[k]
            if v is not None and not lo <= v <= hi:
                problems.append(f"{k}={v:g} is outside the physical range {lo:g}-{hi:g}")
        if all(vals[k] == 0 for k in ("N", "P", "K")):
            problems.append("N, P and K are all 0: the probe is not reading soil (not a valid soil observation)")
        return vals, problems

    # ---- analysis -----------------------------------------------------------
    @staticmethod
    def npk_analysis(vals: dict, unit: str = "mg/kg") -> dict:
        out = {"unit_in": unit, "conversion": None, "nutrients": {}}
        factor = MGKG_TO_KGHA if unit == "mg/kg" else 1.0
        if unit == "mg/kg":
            out["conversion"] = (f"kg/ha = mg/kg x {MGKG_TO_KGHA} (0-15 cm soil layer, bulk density 1.5 g/cm3). "
                                 "Sensor units are unconfirmed: treat the ratings as indicative.")
        for k in ("N", "P", "K"):
            kgha = vals[k] * factor
            lo, hi = NPK_RATINGS[k]
            rating = "low" if kgha < lo else ("medium" if kgha <= hi else "high")
            out["nutrients"][k] = {"name": NPK_NAMES[k], "value": vals[k], "kg_ha": round(kgha, 1),
                                   "rating": rating, "range_kg_ha": f"low < {lo}, medium {lo}-{hi}, high > {hi}"}
        ratings = [out["nutrients"][k]["rating"] for k in ("N", "P", "K")]
        out["summary"] = ", ".join(f"{NPK_NAMES[k]} {out['nutrients'][k]['rating']}" for k in ("N", "P", "K"))
        out["overall"] = ("low fertility" if ratings.count("low") >= 2 else
                          "high fertility" if ratings.count("high") >= 2 else "medium fertility")
        return out

    @staticmethod
    def soil_analysis(vals: dict, soil_type: str | None) -> dict:
        ph = vals["pH"]
        notes = []
        if ph < 5.5:
            notes.append("Acidic soil: pearl millet and foxtail millet are sensitive to acidity (IIMR). Liming may be needed.")
        elif ph > 7.8:
            notes.append("Alkaline soil: finger, proso and little millet tolerate some alkalinity (IIMR).")
        return {"ph": ph, "ph_class": ph_class(ph), "soil_type": soil_type or None, "notes": notes}

    def fertilizer(self, v: dict, npk: dict, state: str | None, irrigated: bool) -> dict:
        doses = self.state_doses.get(v["variety"], {})
        base, basis = None, None
        if state and state.lower() in doses:
            r = doses[state.lower()]
            base, basis = (float(r["N_kg_ha"]), float(r["P2O5_kg_ha"]), float(r["K2O_kg_ha"])), f"{r['state']}; {r['source']}"
        elif irrigated and v["fert_irrigated"]:
            base, basis = tuple(float(x) for x in v["fert_irrigated"].split(":")), f"{v['fert_irrigated_note']}; {v['fert_source']}"
        elif v["fert_rainfed"]:
            base, basis = tuple(float(x) for x in v["fert_rainfed"].split(":")), f"{v['fert_rainfed_note']}; {v['fert_source']}"
        if base is None:
            return {}
        adj = []
        for dose, k in zip(base, ("N", "P", "K")):
            rating = npk["nutrients"][k]["rating"]
            adj.append(int(round(dose * ADJUST[rating] / 5) * 5))
        return {"recommended_dose": ":".join(f"{d:g}" for d in base), "basis": basis,
                "soil_test_adjusted": ":".join(str(a) for a in adj),
                "rule": "low soil test +25 %, medium as recommended, high -25 % (verify with your Soil Health Card)",
                "units": "N:P2O5:K2O kg/ha"}

    # ---- main ---------------------------------------------------------------
    def recommend(self, features: Mapping[str, Any], seasonal_rainfall: float | None = None,
                  soil_type: str | None = None, state: str | None = None, irrigated: bool | None = None,
                  npk_unit: str = "mg/kg") -> dict:
        cfg = load_config()
        feats = dict(features)
        rain_src = None
        if _num(feats.get("Seasonal_Rainfall")) is not None:
            rain_src = "input"
        elif seasonal_rainfall is not None:
            feats["Seasonal_Rainfall"], rain_src = seasonal_rainfall, "input"
        elif _num(cfg.get("seasonal_rainfall_mm")) is not None:
            feats["Seasonal_Rainfall"], rain_src = cfg["seasonal_rainfall_mm"], "millet_config.json"
        soil_type = soil_type or feats.get("Soil_Type") or cfg.get("soil_type")
        state = state or feats.get("State") or cfg.get("state")
        if irrigated is None:
            raw = feats.get("Irrigated")
            irrigated = cfg["irrigated"] if raw in (None, "") else str(raw).strip().lower() in ("1", "true", "yes")

        vals, problems = self.validate(feats)
        if problems:
            return {"ok": False, "version": VERSION, "status": "invalid_input", "problems": problems,
                    "message": "No millet recommendation: " + "; ".join(problems)}

        rain = vals["Seasonal_Rainfall"]
        npk = self.npk_analysis(vals, npk_unit)
        soil = self.soil_analysis(vals, soil_type)
        ranked = []
        for v in self.varieties:
            factors = {
                "temperature": self._factor("Temperature", vals["Temperature"], v, "temp", "°C"),
                "ph": self._factor("Soil pH", vals["pH"], v, "ph", ""),
            }
            if rain is not None:
                f = self._factor("Seasonal rainfall", rain, v, "rain", " mm")
                if irrigated and rain < v["rain_opt_min"]:
                    f.update(score=1.0, status="met by irrigation",
                             text=f"Seasonal rainfall {rain:g} mm is below the optimum "
                                  f"{v['rain_opt_min']:g}-{v['rain_opt_max']:g} mm, met by irrigation")
                factors["rainfall"] = f
            score = int(round(100 * min(f["score"] for f in factors.values())))
            limiting = min(factors.values(), key=lambda f: f["score"])
            # tie-break: how central the conditions sit inside the optimum ranges (0 = centre)
            centre = sum(abs(f["value"] - sum(f["optimum"]) / 2) / max(f["optimum"][1] - f["optimum"][0], 1e-9)
                         for f in factors.values()) / len(factors)
            ranked.append({
                "variety": v["variety"], "name": v["display_name"], "scientific_name": v["scientific_name"],
                "score": score, "band": band(score), "factors": factors,
                "limiting_factor": limiting["label"] if limiting["score"] < 1 else None,
                "soil_match": self._soil_match(v, soil_type),
                "water_note": v["water_note"], "humidity_note": v["humidity_note"],
                "fertilizer": self.fertilizer(v, npk, state, irrigated),
                "_centre": round(centre, 4),
            })
        ranked.sort(key=lambda r: (-r["score"], r["_centre"], r["name"]))
        best = ranked[0]
        top3 = ranked[:3]
        assessed = ["temperature", "soil pH"] + (["seasonal rainfall"] if rain is not None else [])
        caveats = []
        if rain is None:
            caveats.append("Rainfall not assessed: no seasonal rainfall given. The weather API's 30-day total cannot be "
                           "compared with a crop's seasonal requirement. Enter seasonal rainfall (mm) or set it in "
                           "data/millet/millet_config.json.")
        caveats.append("Temperature is compared with growing-season ranges; a single current reading is only a proxy.")

        if best["score"] >= RECOMMEND_MIN:
            status, rec = "recommended", best
            message = f"{best['name']} is {best['band']} ({best['score']}%)."
        elif best["score"] >= MARGINAL_MIN:
            status, rec = "marginal", best
            message = (f"No variety is fully suitable. Best option: {best['name']} ({best['score']}%, marginal); "
                       f"limited by {best['limiting_factor']}.")
        else:
            status, rec = "none_suitable", None
            lim = sorted({r["limiting_factor"] for r in top3 if r["limiting_factor"]})
            message = ("No millet variety is suitable for these conditions (best score "
                       f"{best['score']}%). Limiting: {', '.join(lim)}.")
        return {
            "ok": True, "version": VERSION, "status": status, "message": message,
            "recommended": rec["variety"] if rec else None,
            "recommended_name": rec["name"] if rec else None,
            "suitability": rec["score"] if rec else best["score"],
            "top3": [{"variety": r["variety"], "name": r["name"], "score": r["score"], "band": r["band"]} for r in top3],
            "ranking": ranked,
            "explanation": self._explain(rec, npk, soil) if rec else [message],
            "soil_analysis": soil, "npk_analysis": npk,
            "inputs": {k: vals[k] for k in ("N", "P", "K", "pH", "Temperature", "Humidity")} |
                      {"Seasonal_Rainfall": rain, "rainfall_source": rain_src, "soil_type": soil_type,
                       "state": state, "irrigated": irrigated},
            "factors_assessed": assessed, "caveats": caveats,
            "method": "FAO EcoCrop suitability (minimum of factor scores) on IIMR/FAO requirement ranges",
        }

    @staticmethod
    def _factor(label: str, value: float, v: dict, key: str, unit: str) -> dict:
        amin, omin, omax, amax = (v[f"{key}_abs_min"], v[f"{key}_opt_min"], v[f"{key}_opt_max"], v[f"{key}_abs_max"])
        s = factor_score(value, amin, omin, omax, amax)
        rng = f"{omin:g}-{omax:g}{unit}"
        if s == 1:
            status, text = "optimal", f"{label} {value:g}{unit} is within the optimum {rng}"
        elif s == 0:
            status, text = "outside limits", (f"{label} {value:g}{unit} is outside the tolerable range "
                                              f"{amin:g}-{amax:g}{unit}")
        else:
            side = "below" if value < omin else "above"
            status, text = f"{side} optimum", f"{label} {value:g}{unit} is {side} the optimum {rng} ({round(100*s)}%)"
        return {"label": label, "value": value, "score": round(s, 3), "status": status, "text": text,
                "optimum": [omin, omax], "absolute": [amin, amax], "source": v[f"{key}_source"]}

    @staticmethod
    def _soil_match(v: dict, soil_type: str | None) -> str | None:
        if not soil_type:
            return None
        s = soil_type.strip().lower()
        words = [w for w in s.replace("-", " ").split() if len(w) > 2 and w != "soil"]
        if v["soils_avoid"] and any(w in v["soils_avoid"].lower() for w in words):
            return f"'{soil_type}' is listed as unsuitable ({v['soils_avoid']})"
        if any(w in v["soils"].lower() for w in words):
            return f"'{soil_type}' matches IIMR-recommended soils"
        return f"'{soil_type}' is not in the IIMR soil list ({v['soils']})"

    @staticmethod
    def _explain(r: dict, npk: dict, soil: dict) -> list[str]:
        lines = [f"{r['name']}: suitability {r['score']}% ({r['band']})."]
        lines += [f["text"] + "." for f in r["factors"].values()]
        if r["limiting_factor"]:
            lines.append(f"Limiting factor: {r['limiting_factor']}.")
        lines.append(f"Soil is {soil['ph_class']} (pH {soil['ph']:g}).")
        if r["soil_match"]:
            lines.append(r["soil_match"] + ".")
        lines.append(f"Soil nutrients: {npk['summary']}. N, P and K do not limit suitability; "
                     "they set the fertilizer dose below.")
        if r["fertilizer"]:
            fz = r["fertilizer"]
            lines.append(f"Fertilizer: IIMR dose {fz['recommended_dose']} {fz['units']}, soil-test adjusted "
                         f"{fz['soil_test_adjusted']} ({fz['basis']}).")
        lines.append(f"Water: {r['water_note']}.")
        return lines


_engine: MilletRecommender | None = None


def recommend(features: Mapping[str, Any], **kw) -> dict:
    """Module-level helper with a cached engine."""
    global _engine
    if _engine is None:
        _engine = MilletRecommender()
    return _engine.recommend(features, **kw)
