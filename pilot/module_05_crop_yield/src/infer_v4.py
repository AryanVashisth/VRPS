"""LEGACY Module 5 v4 inference (replaced by v5 on 18 Dec 2026): millet district yield (Bajra, Jowar, Ragi, Small millets), ONNX Runtime only.

The farmer-facing inputs are crop, season, state, district and year (area and season rain are optional).
The district's recorded yields come from artifacts/history_v4.json (DES 1997-2022); from them the same
features as in training are built (src/features_v4.py), the ONNX model predicts the change from the
5-year average, and the 5-year average is added back.

Legacy models: src/infer_v2.py (Bajra, ICRISAT), src/infer_v1.py (all crops, state level).
"""
from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import Dict, Mapping

import numpy as np
import onnxruntime as ort

try:
    from .features_v4 import MIN_PAST, WINDOW, series_features
except ImportError:  # loaded by file path (dashboard) or as a plain script
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("vrps_m5_features_v4", Path(__file__).with_name("features_v4.py"))
    _fv4 = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_fv4)
    MIN_PAST, WINDOW, series_features = _fv4.MIN_PAST, _fv4.WINDOW, _fv4.series_features

_ART = Path(__file__).resolve().parents[1] / "artifacts"
MIN_AREA_VALIDATED = 500.0
FALLBACK_YEARS = 10  # window for the recent-average fallback when the model's 5-year window is too gappy


def _norm(s: object) -> str:
    return " ".join(str(s or "").split()).lower()


class CropYieldModel:
    """Same class name and predict_one() call as v1/v2, so the dashboard keeps working."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema_v4.json").read_text())
        self.history = json.loads((art / self.schema["android"]["history_file"]).read_text())["series"]
        self.session = ort.InferenceSession(str(art / self.schema["android"]["model_file"]),
                                            providers=["CPUExecutionProvider"])
        self.inputs = self.schema["model_features"]
        self.last_year = int(self.schema["history_last_year"])
        # case-insensitive lookup: crop|season|state|district -> canonical key
        self._keys = {}
        for k in self.history:
            c, s, st, d = k.split("|")
            self._keys[(_norm(c), _norm(s), _norm(st), _norm(d))] = k

    # ---------------------------------------------------------------- lookups
    def options(self) -> dict:
        """Crops, seasons per crop, states and districts per state (for forms)."""
        out: dict = {"crops": self.schema["crops"], "seasons_by_crop": self.schema["seasons_by_crop"], "districts": {}}
        for k in self.history:
            _, _, st, d = k.split("|")
            out["districts"].setdefault(st, set()).add(d)
        out["districts"] = {st: sorted(v) for st, v in sorted(out["districts"].items())}
        return out

    def _find(self, crop: str, season: str | None, state: str, district: str) -> tuple[str, str]:
        c, st, d = _norm(crop), _norm(state), _norm(district)
        cands = [(k, v) for k, v in self._keys.items() if k[0] == c and k[2] == st and k[3] == d]
        if not cands:
            names = sorted({key[3] for key in self._keys if key[0] == c and key[2] == st})
            if not names:
                crops = sorted({key[0] for key in self._keys})
                if c not in crops:
                    raise ValueError(f"Unknown crop '{crop}'. Use one of: {', '.join(self.schema['crops'])}")
                raise ValueError(f"No {crop} records for state '{state}'")
            close = difflib.get_close_matches(d, names, n=3, cutoff=0.6)
            hint = f" Did you mean: {', '.join(n.title() for n in close)}?" if close else ""
            raise ValueError(f"No {crop} records for district '{district}' in {state}.{hint}")
        if season and str(season).strip():
            s = _norm(season)
            for k, v in cands:
                if k[1] == s:
                    return v, "given"
            have = ", ".join(sorted(v.split("|")[1] for _, v in cands))
            raise ValueError(f"No {crop} {season} records for {district}; recorded seasons: {have}")
        # no season given: the season with the most area recently
        best = max(cands, key=lambda kv: sum(self.history[kv[1]]["a"].values()))
        return best[1], "most-grown season (none given)"

    def last_observed(self, crop: str, state: str, district: str, season: str | None = None) -> dict | None:
        try:
            key, _ = self._find(crop, season, state, district)
        except ValueError:
            return None
        h = self.history[key]
        y = max(int(v) for v in h["y"])
        return {"year": y, "yield_kg_ha": h["y"][str(y)], "area_ha": h["a"].get(str(y)), "season": key.split("|")[1]}

    # ---------------------------------------------------------------- prediction
    def predict_one(self, features: Mapping[str, object]) -> Dict[str, object]:
        for name in ("Crop", "State", "District", "Crop_Year"):
            if features.get(name) is None or str(features.get(name)).strip() == "":
                raise KeyError(f"Missing feature: {name}")
        key, season_note = self._find(str(features["Crop"]), features.get("Season"),
                                      str(features["State"]), str(features["District"]))
        crop, season, state, district = key.split("|")
        h = self.history[key]
        yields = {int(y): float(v) for y, v in h["y"].items()}
        areas = {int(y): float(v) for y, v in h["a"].items()}
        year = int(float(features["Crop_Year"]))
        if year < 1998 or year > 2100:
            raise ValueError("Crop_Year must be between 1998 and 2100")
        warnings = []

        # Years after the history: anchor the 5-year window on the latest recorded year.
        anchor = year
        recorded_before = [y for y in yields if y < year]
        if recorded_before and len([y for y in range(year - WINDOW, year) if y in yields]) < MIN_PAST:
            if year > max(recorded_before) + 1:
                anchor = max(recorded_before) + 1
                warnings.append(f"Records end in {max(recorded_before)}-{str(max(recorded_before) + 1)[2:]}: "
                                f"estimate uses the latest recorded years as if forecasting {anchor}-{str(anchor + 1)[2:]}")

        area_raw = features.get("Area_ha")
        if area_raw is None or str(area_raw).strip() == "":
            last_area_year = max((y for y in areas if y < anchor), default=None)
            if last_area_year is None:
                raise ValueError("Area_ha is needed: no earlier area recorded for this district")
            area = areas[last_area_year]
            area_note = f"last recorded area ({last_area_year}-{str(last_area_year + 1)[2:]})"
        else:
            area = float(area_raw)
            area_note = "given"
        if not np.isfinite(area) or area <= 0:
            raise ValueError("Area_ha must be a positive number")
        if area < MIN_AREA_VALIDATED:
            warnings.append(f"Area under {int(MIN_AREA_VALIDATED)} ha: small plantings were not part of the test; "
                            "treat the estimate as rough")

        normal = h.get("normal_rain_mm")
        rain_raw = features.get("Season_Rain_mm")
        if rain_raw is None or str(rain_raw).strip() == "":
            rain, ratio, rain_note = None, None, "normal rain assumed (forecast at sowing)"
        else:
            rain = float(rain_raw)
            if not np.isfinite(rain) or rain < 0:
                raise ValueError("Season_Rain_mm must be a non-negative number")
            if normal:
                ratio, rain_note = rain / normal, "given"
            else:
                ratio, rain_note = None, "given, but no rain normal for this district: normal rain assumed"

        x = series_features(yields, areas, anchor, area, ratio)
        if x is not None:
            feeds = {c: np.array([[x[c]]], dtype=np.float32) for c in self.inputs["numeric"]}
            for c in self.inputs["categorical"]:
                feeds[c] = np.array([[f"{crop} | {season}"]], dtype=object)
            delta = float(np.asarray(self.session.run(None, feeds)[0]).reshape(-1)[0])
            avg5 = float(np.float32(x["avg5"]))
            y = max(0.0, avg5 + delta)
            method, used = "model", x["past_years"]
        else:
            # Gappy records (common where a millet is barely grown): the model needs 3 of the previous 5 years,
            # so fall back to the plain average of the latest recorded years in a wider window. Not the model.
            recent = sorted(y for y in yields if anchor - FALLBACK_YEARS <= y < anchor)[-WINDOW:]
            if len(recent) < MIN_PAST:
                have = ", ".join(f"{y}-{str(y + 1)[2:]}" for y in sorted(yields)[-6:]) or "none"
                raise ValueError(
                    f"Not enough records for {crop} {season} in {district} to estimate {year}-{str(year + 1)[2:]}: "
                    f"at least {MIN_PAST} recorded years in the {FALLBACK_YEARS} years before are needed "
                    f"(latest recorded: {have}). This millet is hardly grown here; try another season or district.")
            avg5 = sum(yields[y] for y in recent) / len(recent)
            y = avg5
            method, used = "recent-average fallback", recent
            warnings.insert(0, f"Model not used: only {len([y for y in range(anchor - WINDOW, anchor) if y in yields])} "
                               f"of the {WINDOW} years before {anchor}-{str(anchor + 1)[2:]} are recorded, so this is the "
                               f"average of the latest recorded years ({', '.join(str(y) for y in recent)})")

        last_rec = max(recorded_before) if recorded_before else None
        out = {
            "yield_pred": round(y, 1), "unit": "kg/ha", "yield_t_ha": round(y / 1000, 3),
            "crop": crop, "season": season, "state": state, "district": district, "crop_year": year,
            "avg5_kg_ha": round(avg5, 1),
            "difference_from_avg5_kg_ha": round(y - avg5, 1),
            "persistence_kg_ha": round(yields[last_rec], 1) if last_rec is not None else None,
            "persistence_year": last_rec,
            "history_years_used": used,
            "method": method,
            "area_ha": round(area, 1), "area_source": area_note,
            "rain": {"season_rain_mm": rain, "normal_mm": normal,
                     "percent_of_normal": round(ratio * 100) if ratio is not None else None, "source": rain_note},
            "season_source": season_note,
            "production_tonnes_estimate": round(y * area / 1000, 1),  # yield x area, not a separate prediction
            "known_district": True,
            "policy": self.schema["recommended_policy"],
            "model_version": self.schema["version"],
        }
        if crop == "Ragi":
            warnings.append("For Ragi the model tested no better than the 5-year average: both are shown")
        if warnings:
            out["warning"] = "; ".join(warnings)
        return out


def demo() -> None:
    m = CropYieldModel()
    rows = [
        {"Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan", "District": "Jaipur", "Crop_Year": 2023},
        {"Crop": "Jowar", "Season": "Rabi", "State": "Maharashtra", "District": "Solapur", "Crop_Year": 2023},
        {"Crop": "Ragi", "State": "Karnataka", "District": "Tumkur", "Crop_Year": 2023, "Season_Rain_mm": 300},
    ]
    for r in rows:
        try:
            print(json.dumps(m.predict_one(r)))
        except ValueError as e:
            print(r["District"], "->", e)


if __name__ == "__main__":
    demo()
