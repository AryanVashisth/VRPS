"""Module 4 v2: soil-test-aware fertilizer advisor (rule-based, fully offline).

Why this exists next to the v1 ONNX classifier
----------------------------------------------
The v1 classifier (artifacts/model.onnx) scores ~98% on its 99-row dataset, but an audit
(results/audit_v2.json) showed that the label is a 7-leaf rule on N, P, K alone: crop, soil
type, temperature, humidity and moisture carry no signal, and the rule recommends low-N
products for N-poor soil and high-P products for P-rich soil. Its N/P/K scale (4-42) is also
not the sensor's mg/kg scale. It is kept, unchanged, as a reference output only.

What the advisor does
---------------------
1. Crop dose: the VERIFIED Uttar Pradesh recommended dose (N : P2O5 : K2O kg/ha) from
   module_03 up_npk_reference_v1.json. No verified dose -> no quantity is given.
2. Soil test (optional): probe N, P, K in mg/kg -> kg/ha (x 2.24) -> Low/Medium/High, and
   the dose of each tested nutrient is adjusted: Low x1.25, Medium x1.0, High x0.75 (general
   soil-test rule; sources in data/advisor_reference_v2.json). Untested nutrients keep the
   standard dose.
3. Products: straight-fertilizer plans computed exactly from statutory grades
   (Plan A: DAP + MOP + Urea; Plan B: SSP + MOP + Urea).
4. Method and precautions: from the cited manual pages only.
5. Purchase: Amazon India / Flipkart SEARCH links. No prices are shown (none verified).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "data" / "advisor_reference_v2.json"
DOSES = ROOT.parent / "module_03_crop_recommendation" / "data" / "millet" / "up_npk_reference_v1.json"
ACRE_HA = 0.404686
VERSION = "2.1.0"


class InsufficientInput(ValueError):
    """Raised when a recommendation would need information we do not have."""


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _num(v: Any) -> float | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _r(x: float, step: float = 0.5) -> float:
    return round(round(x / step) * step, 2)


def purchase_links(product_key: str, ref: dict) -> dict:
    p = ref["products"][product_key]
    q = quote_plus(p["search"])
    return {
        "product": p["name"], "grade": p["grade"],
        "price": None, "price_status": ref["purchase"]["price_status"],
        "listings": [
            {"platform": "Amazon India", "kind": "search", "url": f"https://www.amazon.in/s?k={q}"},
            {"platform": "Flipkart", "kind": "search", "url": f"https://www.flipkart.com/search?q={q}"},
        ],
    }


class FertilizerAdvisor:
    def __init__(self, ref_path: Path = REF, doses_path: Path = DOSES) -> None:
        self.ref = _load(ref_path)
        doses = _load(doses_path)
        self.dose_sources = doses.get("sources", {})
        self.profiles = [p for p in doses["profiles"] if p.get("verification") == "verified"]
        self.unverified = {p.get("variety"): p for p in doses.get("not_verified", []) if p.get("variety")}
        self.kg_ha_per_mg_kg = float(doses["units"]["kg_ha_per_mg_kg"])

    # ------------------------------------------------------------------ catalogue
    def crops(self) -> list[dict]:
        out: dict[str, dict] = {}
        for p in self.profiles:
            c = out.setdefault(p["variety"], {"id": p["variety"], "name": p["name"], "conditions": [], "verified": True})
            c["conditions"].append({"profile_id": p["id"], "condition": p["condition"],
                                    "dose": f'{p["N"]}:{p["P2O5"]}:{p["K2O"]}'})
        for v, p in self.unverified.items():
            out.setdefault(v, {"id": v, "name": p["name"], "conditions": [], "verified": False,
                               "reason": p.get("verification")})
        return list(out.values())

    # ------------------------------------------------------------------ pieces
    def _pick_profile(self, crop: str, condition: str | None, profile_id: str | None) -> dict:
        if crop in self.unverified and not any(p["variety"] == crop for p in self.profiles):
            raise InsufficientInput(
                f"No verified Uttar Pradesh fertilizer dose for {self.unverified[crop]['name']} "
                f"({self.unverified[crop].get('verification')}). Ask your Krishi Vigyan Kendra for the local dose.")
        cands = [p for p in self.profiles if p["variety"] == crop]
        if not cands:
            raise InsufficientInput(f"Unknown crop '{crop}'. Choose one of: "
                                    + ", ".join(sorted({p['variety'] for p in self.profiles})))
        if profile_id:
            m = [p for p in cands if p["id"] == profile_id]
            if not m:
                raise InsufficientInput(f"Profile '{profile_id}' does not belong to {crop}.")
            return m[0]
        conds = {p["condition"] for p in cands}
        if len(cands) == 1:
            return cands[0]
        if condition in conds:
            return next(p for p in cands if p["condition"] == condition)
        raise InsufficientInput(f"{cands[0]['name']} has different doses for: {', '.join(sorted(conds))}. "
                                "Choose one (for example rainfed or irrigated).")

    def soil_ratings(self, n: float | None, p: float | None, k: float | None) -> dict:
        r = self.ref["soil_test_ratings"]
        out = {}
        for key, v in (("N", n), ("P", p), ("K", k)):
            if v is None:
                out[key] = {"mg_kg": None, "kg_ha": None, "rating": "not tested"}
                continue
            kg = v * self.kg_ha_per_mg_kg
            lim = r[key]
            rating = "Low" if kg < lim["low_below"] else "High" if kg > lim["high_above"] else "Medium"
            out[key] = {"mg_kg": v, "kg_ha": round(kg, 1), "rating": rating}
        return out

    def _plans(self, N: float, P2O5: float, K2O: float, area_ha: float) -> list[dict]:
        pr = self.ref["products"]

        def line(key: str, kg_ha: float) -> dict | None:
            if kg_ha <= 0:
                return None
            bag = pr[key]["bag_kg"]
            total = kg_ha * area_ha
            return {"product_key": key, "product": pr[key]["name"], "grade": pr[key]["grade"],
                    "kg_per_ha": _r(kg_ha), "kg_for_area": _r(total),
                    "bags_for_area": round(total / bag, 2) if bag else None, "bag_kg": bag}

        plans = []
        # Plan A: DAP covers P (and some N), MOP covers K, urea tops up N
        dap = P2O5 / (pr["dap"]["P2O5"] / 100)
        n_from_dap = dap * pr["dap"]["N"] / 100
        urea_a = max(0.0, N - n_from_dap) / (pr["urea"]["N"] / 100)
        mop = K2O / (pr["mop"]["K2O"] / 100)
        a = [x for x in (line("dap", dap), line("mop", mop), line("urea", urea_a)) if x]
        plans.append({"id": "A", "name": "DAP + MOP + Urea", "items": a,
                      "supplies_kg_ha": {"N": round(n_from_dap + urea_a * 0.46, 1), "P2O5": round(P2O5, 1),
                                         "K2O": round(K2O, 1)},
                      "note": ("DAP alone already gives more N than the dose." if n_from_dap > N + 0.5 else None)})
        # Plan B: SSP for P (adds sulphur, calcium), MOP for K, urea for all N
        ssp = P2O5 / (pr["ssp"]["P2O5"] / 100)
        urea_b = N / (pr["urea"]["N"] / 100)
        b = [x for x in (line("ssp", ssp), line("mop", mop), line("urea", urea_b)) if x]
        plans.append({"id": "B", "name": "SSP + MOP + Urea", "items": b,
                      "supplies_kg_ha": {"N": round(N, 1), "P2O5": round(P2O5, 1), "K2O": round(K2O, 1)},
                      "note": "SSP also supplies sulphur and calcium; it is bulkier (more bags)."})
        return plans

    def _schedule(self, plan: dict, N: float, method: dict) -> list[dict]:
        """Split a plan into basal and top-dress amounts (verified split only)."""
        items = {it["product_key"]: it for it in plan["items"]}
        basal_n = N * float(method["basal_n_fraction"])
        n_basal_from_p = 0.0
        basal, top = [], []
        for key in ("dap", "ssp", "mop"):
            if key in items:
                basal.append({"product": items[key]["product"], "kg_per_ha": items[key]["kg_per_ha"],
                              "kg_for_area": items[key]["kg_for_area"]})
                n_basal_from_p += items[key]["kg_per_ha"] * self.ref["products"][key]["N"] / 100
        if "urea" in items:
            total = items["urea"]["kg_per_ha"]
            ratio = items["urea"]["kg_for_area"] / total if total else 0
            u_basal = min(total, max(0.0, basal_n - n_basal_from_p) / 0.46)
            u_top = max(0.0, total - u_basal)
            if u_basal > 0:
                basal.append({"product": "Urea", "kg_per_ha": _r(u_basal), "kg_for_area": _r(u_basal * ratio)})
            if u_top > 0:
                top.append({"product": "Urea", "kg_per_ha": _r(u_top), "kg_for_area": _r(u_top * ratio)})
        return [{"when": "Basal, at sowing", "items": basal},
                {"when": f"Top dressing, {method['topdress_days']}", "items": top}]

    # ------------------------------------------------------------------ main
    def recommend(self, inputs: Mapping[str, Any]) -> dict:
        crop = str(inputs.get("crop") or "").strip()
        if not crop:
            raise InsufficientInput("Choose the crop first: the dose depends on the crop.")
        prof = self._pick_profile(crop, inputs.get("condition"), inputs.get("profile_id"))

        area = _num(inputs.get("area"))
        unit = (inputs.get("area_unit") or "ha").lower()
        if area is not None and area <= 0:
            raise InsufficientInput("Area must be more than 0.")
        area_ha = 1.0 if area is None else (area * ACRE_HA if unit.startswith("acre") else area)

        n, p, k = (_num(inputs.get(x)) for x in ("N", "P", "K"))
        for name, v in (("N", n), ("P", p), ("K", k)):
            if v is not None and not 0 <= v <= 1999:
                raise InsufficientInput(f"{name}={v:g} mg/kg is outside 0-1999; check the reading.")
        ph = _num(inputs.get("ph"))
        if ph is not None and not 3 <= ph <= 10:
            raise InsufficientInput(f"pH {ph:g} is outside 3-10; check the reading.")

        soil = self.soil_ratings(n, p, k)
        tested = [x for x in ("N", "P", "K") if soil[x]["rating"] != "not tested"]
        warnings: list[str] = []
        if n is not None and p is not None and k is not None and n == p == k == 0:
            warnings.append("N, P and K are all 0: the probe has probably not settled. Soil ratings ignored.")
            soil = self.soil_ratings(None, None, None)
            tested = []

        base = {"N": float(prof["N"]), "P2O5": float(prof["P2O5"]), "K2O": float(prof["K2O"])}
        factors = self.ref["soil_test_ratings"].get("dose_adjustment") or {}
        adjusted = {}
        for key, nut in (("N", "N"), ("P", "P2O5"), ("K", "K2O")):
            f = float(factors.get(soil[key]["rating"], 1.0))
            adjusted[nut] = round(base[nut] * f, 1)
        N, P2O5, K2O = adjusted["N"], adjusted["P2O5"], adjusted["K2O"]
        dose_changed = adjusted != base
        method = self.ref["methods"].get(prof["variety"])
        plans = self._plans(N, P2O5, K2O, area_ha)
        if method:
            for plan in plans:
                plan["schedule"] = self._schedule(plan, N, method)

        # Why: the dose, and which deficiencies the soil test points to
        why = [f"{prof['name']} ({prof['condition']}) in Uttar Pradesh: standard recommended dose "
               f"{prof['N']}:{prof['P2O5']}:{prof['K2O']} kg/ha N:P2O5:K2O "
               f"({prof['source']}, {prof['location_in_source']})."]
        if dose_changed:
            why.append(f"Adjusted for your soil test to {N:g}:{P2O5:g}:{K2O:g} kg/ha "
                       "(Low +25%, Medium unchanged, High -25%).")
        addresses = []
        for key, nutrient, need in (("N", "Nitrogen", N), ("P", "Phosphorus", P2O5), ("K", "Potassium", K2O)):
            rating = soil[key]["rating"]
            if rating == "Low" and need > 0:
                addresses.append(f"{nutrient}: soil reading is Low, so the dose is raised 25% to {need:g} kg/ha.")
            elif rating == "Low" and need == 0:
                addresses.append(f"{nutrient}: soil reading is Low but the verified dose has no {nutrient.lower()}. "
                                 "Confirm with a laboratory soil test before adding any.")
            elif rating == "High" and need > 0:
                addresses.append(f"{nutrient}: soil reading is High, so the dose is cut 25% to {need:g} kg/ha.")
            elif rating == "Medium" and need > 0:
                addresses.append(f"{nutrient}: soil reading is Medium; standard dose {need:g} kg/ha.")
        if not tested:
            why.append("No soil test entered: this is the general recommended dose for the crop, not tailored to your field.")

        precautions = []
        if method and method.get("placement"):
            precautions.append(method["placement"])
        precautions += [
            "Do not mix fertilizer with seed.",
            "Wear gloves; wash hands after handling. Keep bags dry and away from children and animals.",
        ]
        if ph is not None and ph < 6.0 and prof["variety"] == "pearl_millet":
            precautions.append(f"Soil pH {ph:g} is acidic. Pearl millet does not tolerate soil acidity "
                               "(GAP2025 pdf p.26): get a laboratory test and liming advice before sowing.")
        elif ph is not None and ph > 8.5:
            precautions.append(f"Soil pH {ph:g} is high (alkaline). Get a laboratory test; urea N is lost "
                               "more easily from alkaline soil, so cover or incorporate it.")
        moist = (inputs.get("moisture_status") or "").lower()
        if moist == "low":
            precautions.append("Soil moisture is Low: top-dress urea only after rain or irrigation, when the soil is moist.")
        elif moist == "high":
            precautions.append("Soil moisture is High: wait until excess water drains before applying; N is lost from waterlogged soil.")
            if prof["variety"] == "pearl_millet":
                precautions.append("GAP2025 (pdf p.30): with excess soil moisture in the vegetative phase, "
                                   "an additional 20 kg/ha N is recommended.")
        if any(soil[x]["rating"] != "not tested" for x in ("N", "P", "K")):
            precautions.append("NPK probe readings are estimates from soil conductivity, not laboratory soil tests. "
                               "Use a Soil Health Card test for final decisions.")

        purchase = [purchase_links(it["product_key"], self.ref)
                    for it in plans[0]["items"]]
        if method and any("ZnSO4" in n_ for n_ in method.get("notes", [])):
            purchase.append({**purchase_links("znso4", self.ref), "only_if": "zinc-deficient soil (lab test)"})

        return {
            "ok": True,
            "advisor_version": VERSION,
            "reference_version": self.ref["version"],
            "crop": {"id": prof["variety"], "name": prof["name"], "condition": prof["condition"],
                     "profile_id": prof["id"], "dose_kg_ha": base, "adjusted_dose_kg_ha": adjusted,
                     "source": self.dose_sources.get(prof["source"], prof["source"]),
                     "location_in_source": prof["location_in_source"],
                     "conflict_note": prof.get("conflict_note")},
            "area": {"value": area if area is not None else 1.0, "unit": "acre" if unit.startswith("acre") else "ha",
                     "hectares": round(area_ha, 4), "assumed": area is None},
            "soil_test": {"ratings": soil, "tested": tested, "units_note": self.ref["sources"]["PROJECT_UNITS"],
                          "ratings_source": self.ref["sources"]["SHC"],
                          "dose_adjusted": dose_changed, "factors": factors,
                          "dose_adjustment_note": self.ref["soil_test_ratings"]["dose_adjustment_source"] + " "
                          + self.ref["soil_test_ratings"]["dose_adjustment_caveat"]},
            "recommended": plans[0],
            "alternatives": plans[1:],
            "why": why,
            "addresses": addresses,
            "application": ({"split": method["split"], "basal_n_fraction": method["basal_n_fraction"],
                             "topdress_when": method["topdress_days"], "organic": method["organic"],
                             "notes": method["notes"],
                             "source": f'{method["source"]}, {method["location"]}'} if method else
                            {"split": None, "note": "No verified application method for this crop in the reference data."}),
            "precautions": precautions,
            "warnings": warnings,
            "purchase": {"items": purchase, "note": self.ref["purchase"]["note"],
                         "subsidy_note": self.ref["purchase"]["subsidy_note"]},
        }


def demo() -> None:
    a = FertilizerAdvisor()
    print(json.dumps(a.recommend({"crop": "pearl_millet", "condition": "rainfed", "area": 1, "area_unit": "acre",
                                  "N": 45, "P": 3, "K": 120, "ph": 7.2, "moisture_status": "low"}), indent=2))


if __name__ == "__main__":
    demo()
