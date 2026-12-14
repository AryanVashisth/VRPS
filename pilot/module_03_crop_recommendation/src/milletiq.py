"""MILLETIQ: millet recommendation from Uttar Pradesh NPK references (milletiq-up-1.0.0).

Reference-based engine; no machine learning and no synthetic data.

1. NPK reference similarity (90 % of the score; N 30 %, P 30 %, K 30 %).
   The sensor's (or typed) N, P, K in mg/kg are compared with the verified Uttar Pradesh
   reference numbers (data/millet/up_npk_reference_v1.json, N : P2O5 : K2O).
   comparison_mode "converted" (default since 6 Dec 2026): the kg/ha doses are converted to mg/kg first
   (N = kg/ha / 2.24; P = P2O5 x 0.4364 / 2.24; K = K2O x 0.8301 / 2.24; 40:20:20 -> 17.86 / 3.90 / 7.41).
   comparison_mode "direct": the numbers as written, no conversion (40:20:0 -> 40, 20, -). For each nutrient with a non-zero reference, d = |reading - reference|:
       d <= T : similarity = 1 - 0.5 d / T        (T = tolerance, default 10 mg/kg)
       d >  T : similarity = 0.5 T / d
   A 0 kg/ha dose is "no target": not compared, its weight is shared by the other nutrients.
   Evidence rule: equally close on the shared nutrients + an extra target (e.g. K) met within the
   tolerance -> that reference ranks first (a 0/no-target nutrient is never penalised).
2. Environmental assessment (10 %): the FAO EcoCrop suitability of temperature, soil pH and
   seasonal rainfall (when known), from data/millet/millet_consolidated_v1.csv
   (weakest factor, 0-100 %). It is also shown on its own as "cultivation suitability".

Match score = 100 x (0.9 x NPK similarity + 0.1 x environment). Rainfall or temperature can
move the score by at most 10 points, so they never override the NPK assessment.

Varieties without a verified Uttar Pradesh dose are listed as
"UP-specific NPK reference not yet verified" and are never recommended.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "millet"
REFERENCE = DATA / "up_npk_reference_v1.json"
VERSION = "milletiq-up-1.0.0"
NUTRIENTS = ("N", "P", "K")
NAMES = {"N": "Nitrogen", "P": "Phosphorus", "K": "Potassium"}


def _sibling(name: str):
    """Import src/<name>.py whether loaded as a package (src.x) or by file path (dashboard)."""
    try:
        return importlib.import_module(f"src.{name}")
    except ImportError:
        key = f"vrps_{name}"
        if key not in sys.modules:
            spec = importlib.util.spec_from_file_location(key, Path(__file__).with_name(f"{name}.py"))
            mod = importlib.util.module_from_spec(spec)
            sys.modules[key] = mod
            spec.loader.exec_module(mod)
        return sys.modules[key]


_eco = _sibling("millet")  # EcoCrop ranges, input validation, pH classes


def similarity(d: float, tol: float) -> float:
    """Continuous distance score: 1 at d=0, 0.5 at d=tol, then 0.5*tol/d."""
    if d <= tol:
        return 1.0 - 0.5 * d / tol
    return 0.5 * tol / d


def load_settings() -> dict:
    """Seasonal rainfall, soil type, irrigated (None = not specified). No state setting: UP only."""
    cfg = {"seasonal_rainfall_mm": None, "soil_type": None, "irrigated": None}
    if _eco.CONFIG.is_file():
        raw = json.loads(_eco.CONFIG.read_text())
        cfg.update({k: raw.get(k) for k in cfg if k in raw})
    import os
    for key, var in (("seasonal_rainfall_mm", "VRPS_SEASONAL_RAINFALL_MM"), ("soil_type", "VRPS_SOIL_TYPE"),
                     ("irrigated", "VRPS_IRRIGATED")):
        if os.environ.get(var):
            cfg[key] = os.environ[var]
    cfg["irrigated"] = _flag(cfg["irrigated"])
    return cfg


def _flag(v) -> bool | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "irrigated"):
        return True
    if s in ("0", "false", "no", "rainfed"):
        return False
    return None


class MilletIQ:
    def __init__(self, reference: Path = REFERENCE) -> None:
        self.ref = json.loads(Path(reference).read_text(encoding="utf-8"))
        self.eco = _eco.MilletRecommender()
        self.varieties = {v["variety"]: v for v in self.eco.varieties}
        u = self.ref["units"]
        self.f_area, self.f_p, self.f_k = u["kg_ha_per_mg_kg"], u["p2o5_to_p"], u["k2o_to_k"]
        self.mode = self.ref["matching"].get("comparison_mode", "direct")
        if self.mode not in ("direct", "converted"):
            raise ValueError(f"comparison_mode must be 'direct' or 'converted', not {self.mode!r}")
        self.profiles = [self._prepare(p) for p in self.ref["profiles"] if p["verification"] == "verified"]
        self.unverified = {x["variety"]: x for x in self.ref["not_verified"] if x.get("variety")}

    # ---- reference preparation ---------------------------------------------
    def _prepare(self, p: dict) -> dict:
        """Reference -> mg/kg target. direct: numbers as written; converted: dose-equivalent.
        0 -> no target."""
        dose = {"N": p["N"], "P": p["P2O5"], "K": p["K2O"]}
        if self.mode == "direct":
            target = {n: (float(dose[n]) if dose[n] else None) for n in NUTRIENTS}
        else:
            conv = {"N": 1.0, "P": self.f_p, "K": self.f_k}
            target = {n: (round(dose[n] * conv[n] / self.f_area, 2) if dose[n] else None) for n in NUTRIENTS}
        return {**p, "dose": dose, "target_mg_kg": target}

    def category(self, d: float) -> str:
        m = self.ref["matching"]
        tol = m["tolerance"]
        for c in m["categories"]:
            if d <= c["max_difference"] * tol / 10:
                return c["label"]
        return m["beyond_tolerance_label"]

    # ---- matching ---------------------------------------------------------
    def match_profile(self, reading: dict, prof: dict) -> dict:
        tol = self.ref["matching"]["tolerance"]
        w = self.ref["weights"]
        per, num, den = {}, 0.0, 0.0
        for n in NUTRIENTS:
            t = prof["target_mg_kg"][n]
            if t is None:
                per[n] = {"compared": False, "reading": reading[n], "reference_kg_ha": 0,
                          "note": (f"no target: this Uttar Pradesh schedule prescribes 0 kg/ha "
                                   f"{'K2O' if n == 'K' else ('P2O5' if n == 'P' else 'N')}; "
                                   "not a soil requirement, so the reading is not penalised")}
                continue
            d = abs(reading[n] - t)
            s = similarity(d, tol)
            per[n] = {"compared": True, "reading": reading[n], "reference_mg_kg": t,
                      "reference_kg_ha": prof["dose"][n], "interval": [round(max(0.0, t - tol), 2), round(t + tol, 2)],
                      "difference": round(d, 2), "similarity": round(s, 3), "category": self.category(d)}
            num += w[n] * s
            den += w[n]
        npk = num / den if den else 0.0
        return {"npk_similarity": round(100 * npk, 1), "nutrients": per,
                "compared": [n for n in NUTRIENTS if per[n]["compared"]]}

    def environment(self, vals: dict, v: dict, rain: float | None, irrigated: bool | None) -> dict:
        f = {"temperature": self.eco._factor("Temperature", vals["Temperature"], v, "temp", " °C"),
             "ph": self.eco._factor("Soil pH", vals["pH"], v, "ph", "")}
        if rain is not None:
            r = self.eco._factor("Seasonal rainfall", rain, v, "rain", " mm")
            if irrigated and rain < v["rain_opt_min"]:
                r.update(score=1.0, status="met by irrigation",
                         text=f"Seasonal rainfall {rain:g} mm is below the optimum {v['rain_opt_min']:g}-"
                              f"{v['rain_opt_max']:g} mm, met by irrigation")
            f["rainfall"] = r
        score = round(100 * min(x["score"] for x in f.values()))
        return {"cultivation_suitability": score, "band": _eco.band(score), "factors": f,
                "limiting": min(f.values(), key=lambda x: x["score"])["label"] if score < 100 else None}

    @staticmethod
    def optimum_offset(vals: dict, v: dict, rain: float | None) -> float:
        """Mean distance of temperature, pH (and seasonal rainfall, if known) from the middle of the
        variety's optimum range, in half-range units: 0 = centre, 1 = edge of the optimum, >1 = outside.
        Used only to break full ties."""
        parts = [("temp", vals["Temperature"]), ("ph", vals["pH"])] + ([("rain", rain)] if rain is not None else [])
        out = []
        for key, x in parts:
            lo, hi = v[f"{key}_opt_min"], v[f"{key}_opt_max"]
            half = (hi - lo) / 2 or 1.0
            out.append(abs(x - (lo + hi) / 2) / half)
        return round(sum(out) / len(out), 3)

    # ---- main ---------------------------------------------------------------
    def recommend(self, features: Mapping[str, Any], seasonal_rainfall: float | None = None,
                  irrigated: bool | None = None, soil_type: str | None = None) -> dict:
        cfg = load_settings()
        feats = dict(features)
        if seasonal_rainfall is None:
            seasonal_rainfall = _eco._num(feats.get("Seasonal_Rainfall"))
            if seasonal_rainfall is None:
                seasonal_rainfall = _eco._num(cfg["seasonal_rainfall_mm"])
        feats["Seasonal_Rainfall"] = seasonal_rainfall
        if irrigated is None:
            irrigated = _flag(feats.get("Irrigated"))
            if irrigated is None:
                irrigated = cfg["irrigated"]
        soil_type = soil_type or (str(feats.get("Soil_Type")).strip() if feats.get("Soil_Type") not in (None, "") else None) \
            or cfg["soil_type"]

        vals, problems = self.eco.validate(feats)
        if problems:
            return {"ok": False, "version": VERSION, "status": "invalid_input", "problems": problems,
                    "message": "No millet recommendation: " + "; ".join(problems)}

        reading = {n: vals[n] for n in NUTRIENTS}
        rain = vals["Seasonal_Rainfall"]
        w = self.ref["weights"]
        w_npk = w["N"] + w["P"] + w["K"]
        w_env = w["environment"]

        # every verified profile that fits the irrigation setting
        cands = []
        for prof in self.profiles:
            if irrigated is True and prof["condition"] == "rainfed":
                continue
            if irrigated is False and prof["condition"] == "irrigated":
                continue
            v = self.varieties[prof["variety"]]
            m = self.match_profile(reading, prof)
            env = self.environment(vals, v, rain, irrigated)
            env["optimum_offset"] = self.optimum_offset(vals, v, rain)
            score = (w_npk * m["npk_similarity"] + w_env * env["cultivation_suitability"]) / (w_npk + w_env)
            cands.append({"variety": prof["variety"], "name": prof["name"], "profile": prof["id"],
                          "condition": prof["condition"], "match_score": round(score, 1),
                          "npk_similarity": m["npk_similarity"], "nutrients": m["nutrients"],
                          "compared": m["compared"],
                          "cultivation_suitability": env["cultivation_suitability"],
                          "cultivation_band": env["band"], "environment": env,
                          "reference": self._ref_view(prof)})
        # one entry per variety: its best-matching verified profile
        best: dict[str, dict] = {}
        for c in sorted(cands, key=lambda c: (-c["match_score"], -len(c["compared"]), -c["npk_similarity"], c["profile"])):
            best.setdefault(c["variety"], {**c, "other_profiles": []})
            if best[c["variety"]]["profile"] != c["profile"]:
                best[c["variety"]]["other_profiles"].append(
                    {"profile": c["profile"], "condition": c["condition"], "match_score": c["match_score"]})
        # full ties (e.g. proso and barnyard: same dose, both fully suitable): the variety whose
        # conditions sit nearest the middle of its optimum ranges, then an uncontested reference, then name
        ranked = sorted(best.values(), key=lambda c: (-c["match_score"], -c["npk_similarity"],
                                                       -c["cultivation_suitability"],
                                                       c["environment"]["optimum_offset"],
                                                       bool(c["reference"].get("conflict_note")), c["variety"]))
        # evidence rule: if b is at least as close as a on the nutrients they share and b also has
        # targets (e.g. K) that the reading meets within the tolerance, b goes first. A 0 (no-target)
        # nutrient is never penalised; it simply gives no evidence either way.
        tol = self.ref["matching"]["tolerance"]
        for _ in range(len(ranked)):
            for i in range(len(ranked) - 1):
                a, b = ranked[i], ranked[i + 1]
                if self._more_evidence(b, a, tol):
                    ranked[i], ranked[i + 1] = b, a
                    extra = [n for n in b["compared"] if n not in a["compared"]]
                    b["tie_break"] = (f"ranked above {a['name']}: equally close on "
                                      f"{', '.join(a['compared'])}, and its {', '.join(NAMES[n] for n in extra)} "
                                      f"target is also met within ±{tol:g}")
        for i, c in enumerate(ranked, 1):
            c["rank"] = i

        unverified = []
        for key, info in self.unverified.items():
            v = self.varieties.get(key)
            env = self.environment(vals, v, rain, irrigated) if v else None
            unverified.append({"variety": key, "name": info["name"], "status": info["verification"],
                               "finding": info["finding"],
                               "cultivation_suitability": env["cultivation_suitability"] if env else None,
                               "cultivation_band": env["band"] if env else None})

        top = ranked[0] if ranked else None
        weak = top is None or top["match_score"] < self.ref["matching"]["weak_match_below"]
        status = "weak_match" if weak else "recommended"
        caveats = [self.ref["units"]["status_note"]]
        if rain is None:
            caveats.append("Rainfall not assessed: no seasonal rainfall given (the weather API's 30-day total is not "
                           "a seasonal figure). Set it in data/millet/millet_config.json, VRPS_SEASONAL_RAINFALL_MM, "
                           "a CSV column or the form.")
        caveats.append("Humidity is recorded but not scored: the IIMR/UP sources give no numeric humidity requirement "
                       "for the verified varieties.")
        if top and top["cultivation_suitability"] < 20:
            caveats.append(f"Current conditions are not suitable for growing {top['name']} "
                           f"({top['environment']['limiting']} limits it), even though its NPK reference matches.")
        message = (f"Closest Uttar Pradesh NPK reference: {top['name']} ({top['condition']})"
                   if top else "No verified Uttar Pradesh reference available")
        if weak and top:
            message += " - weak match: the reading is far from every verified reference"

        return {
            "ok": True, "version": VERSION, "region": self.ref["region"], "status": status, "message": message,
            "recommended": top["variety"] if top else None,
            "recommended_name": top["name"] if top else None,
            "match_score": top["match_score"] if top else None,
            "npk_similarity": top["npk_similarity"] if top else None,
            "cultivation_suitability": top["cultivation_suitability"] if top else None,
            "top3": [{**self._short(c), "equal_npk_to_best": bool(i and top and
                                                                abs(c["npk_similarity"] - top["npk_similarity"]) < 0.05)}
                     for i, c in enumerate(ranked[:3])],
            "ranking": ranked,
            "unverified": unverified,
            "sensor": {**reading, "unit": self.ref["units"]["sensor"],
                       "p_form": self.ref["units"]["sensor_p_form"], "k_form": self.ref["units"]["sensor_k_form"]},
            "tolerance": {"value": self.ref["matching"]["tolerance"], "unit": self.ref["matching"]["tolerance_unit"],
                          "categories": self.ref["matching"]["categories"]},
            "weights": w,
            "units": {"compatible": self.ref["units"]["compatible"], "status": self.ref["units"]["status"],
                      "mode": self.mode,
                      "conversion": ("none: reference numbers compared as mg/kg, as written" if self.mode == "direct"
                                     else f"kg/ha converted to mg/kg: N = N / {self.f_area}; P = P2O5 x {self.f_p} / {self.f_area}; "
                                          f"K = K2O x {self.f_k} / {self.f_area}"),
                      "note": self.ref["units"]["status_note"]},
            "inputs": {"N": reading["N"], "P": reading["P"], "K": reading["K"], "pH": vals["pH"],
                       "Temperature": vals["Temperature"], "Humidity": vals["Humidity"],
                       "Seasonal_Rainfall": rain, "Soil_Type": soil_type,
                       "Irrigated": irrigated},
            "factors_assessed": ["temperature", "soil pH"] + (["seasonal rainfall"] if rain is not None else []),
            "soil_analysis": self.eco.soil_analysis(vals, soil_type),
            "explanation": self._explain(top, ranked, reading) if top else [],
            "caveats": caveats,
            "sources": self.ref["sources"],
            "method": ("MILLETIQ reference matching: NPK similarity to verified Uttar Pradesh fertilizer doses "
                       f"(N {w['N']:.0%}, P {w['P']:.0%}, K {w['K']:.0%}) + environment {w_env:.0%} (FAO EcoCrop)"),
        }

    def _more_evidence(self, b: dict, a: dict, tol: float) -> bool:
        """b compared on a strict superset of a's nutrients, at least as close on the shared ones,
        and every extra target of b met within the tolerance."""
        shared, extra = a["compared"], [n for n in b["compared"] if n not in a["compared"]]
        if not extra or not set(shared) <= set(b["compared"]):
            return False
        w = self.ref["weights"]
        sim = lambda c: sum(w[n] * c["nutrients"][n]["similarity"] for n in shared) / sum(w[n] for n in shared)
        return sim(b) >= sim(a) - 1e-9 and all(b["nutrients"][n]["difference"] <= tol for n in extra)

    def _ref_view(self, prof: dict) -> dict:
        src = self.ref["sources"][prof["source"]]
        return {"dose_kg_ha": f"{prof['N']}:{prof['P2O5']}:{prof['K2O']}", "unit": "N:P2O5:K2O kg/ha",
                "dose_equivalent_mg_kg": prof["target_mg_kg"], "condition": prof["condition"],
                "source": src.split(". http")[0], "source_key": prof["source"], "url": "http" + src.split(". http")[1]
                if ". http" in src else None, "location": prof["location_in_source"],
                "verification": prof["verification"], "conflict_note": prof.get("conflict_note")}

    @staticmethod
    def _short(c: dict) -> dict:
        return {"variety": c["variety"], "name": c["name"], "condition": c["condition"],
                "match_score": c["match_score"], "npk_similarity": c["npk_similarity"],
                "cultivation_suitability": c["cultivation_suitability"],
                "reference": c["reference"]["dose_kg_ha"]}

    def _explain(self, top: dict, ranked: list[dict], reading: dict) -> list[str]:
        lines = [f"{top['name']} has the closest verified Uttar Pradesh NPK reference "
                 f"({top['reference']['dose_kg_ha']} N:P2O5:K2O"
                 f"{', compared as mg/kg' if self.mode == 'direct' else ' kg/ha'}, {top['condition']}; "
                 f"{top['reference']['source_key']}). Match score {top['match_score']} = "
                 f"90% NPK similarity ({top['npk_similarity']}) + 10% environment ({top['cultivation_suitability']})."]
        for n in NUTRIENTS:
            x = top["nutrients"][n]
            if x["compared"]:
                how = ("published value, compared as mg/kg" if self.mode == "direct"
                       else f"{x['reference_kg_ha']} kg/ha converted to mg/kg")
                lines.append(f"{NAMES[n]}: reading {x['reading']:g} mg/kg vs reference {x['reference_mg_kg']:g} mg/kg "
                             f"({how}); difference {x['difference']:g} -> "
                             f"{x['category']}.")
            else:
                lines.append(f"{NAMES[n]}: reading {x['reading']:g} mg/kg; {x['note']}.")
        if top.get("tie_break"):
            lines.append("Tie-break: " + top["tie_break"] + ".")
        same = [c["name"] for c in ranked[1:] if c["npk_similarity"] == top["npk_similarity"]]
        if same:
            lines.append(f"Same NPK similarity as {', '.join(same)} (identical Uttar Pradesh doses); "
                         "the environmental part decided the order.")
            tied = [c for c in ranked[1:] if c["npk_similarity"] == top["npk_similarity"]
                    and c["cultivation_suitability"] == top["cultivation_suitability"]]
            if tied:
                lines.append(f"Equally suitable as {', '.join(c['name'] for c in tied)}; {top['name']} ranks first because "
                             "the current temperature and pH are nearer the middle of its optimum ranges "
                             f"(offset {top['environment']['optimum_offset']:g} vs "
                             f"{', '.join(f'{c['environment']['optimum_offset']:g}' for c in tied)}; 0 = centre).")
        env = top["environment"]
        lines.append(f"Environment: cultivation suitability {env['cultivation_suitability']}% ({env['band']})"
                     + (f", limited by {env['limiting']}." if env["limiting"] else "."))
        return lines


_ENGINE: MilletIQ | None = None


def recommend(features: Mapping[str, Any], **kw) -> dict:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = MilletIQ()
    return _ENGINE.recommend(features, **kw)
