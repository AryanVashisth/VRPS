"""Module 5 v5 inference: millet district yield for any year from 1998, with gappy records (ONNX Runtime only).

Evidence used, in order (all from actual DES records in artifacts/history_v5.json):
  A  district series with 10+ usable records in the 15 years before the origin and a recent record
  B  district series with 3-9 usable records, or with long gaps
  C  district series with 1-2 usable records: the model leans on the same-state context it was trained with
  D  no usable district record for this crop and season: the same model on the STATE series (area-weighted
     from the state's usable district records), clearly reported as state-level evidence
  E  no usable record for this crop and season in the state in the 15 years before the origin:
     status "insufficient_data", no number is produced
The origin is the latest year whose records may be used: the year before the selected year, or the last
year of the data (forecast). Horizons 1-15 years were trained and tested (src/train.py); beyond 15 the
15-year model is used and no error figure is claimed. Missing years stay missing; recorded zeros stay zero;
a model output below zero is shown as 0 (a yield cannot be negative) and said so.

Legacy: src/infer_v4.py, src/infer_v2.py (Android app), src/infer_v1.py.
"""
from __future__ import annotations

import difflib
import json
import math
from pathlib import Path
from typing import Dict, Mapping

import numpy as np
import onnxruntime as ort

try:
    from .features_v5 import H_MAX, LOOKBACK, Series, make_features
except ImportError:  # loaded by file path (dashboard)
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("vrps_m5_features_v5", Path(__file__).with_name("features_v5.py"))
    _f5 = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_f5)
    H_MAX, LOOKBACK, Series, make_features = _f5.H_MAX, _f5.LOOKBACK, _f5.Series, _f5.make_features

_ART = Path(__file__).resolve().parents[1] / "artifacts"
H_GROUPS = [(1, 1, "1 year"), (2, 3, "2-3 years"), (4, 6, "4-6 years"), (7, 10, "7-10 years"), (11, 15, "11-15 years")]
FLAG_TEXT = {"small_area": "area under 10 ha (yield too coarse to use)", "implausible": "likely recording error",
             "missing_production": "production not published"}


def _n(s: object) -> str:
    return " ".join(str(s or "").split()).lower()


def _agri(y: int) -> str:
    return f"{y}-{str(y + 1)[2:]}"


def _hgroup(h: int) -> str | None:
    for lo, hi, name in H_GROUPS:
        if lo <= h <= hi:
            return name
    return None


class CropYieldModel:
    """Same class name and predict_one() as earlier versions, so the dashboard keeps working."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text())
        h = json.loads((art / self.schema["android"]["history_file"]).read_text())
        self.rows = h["series"]                      # key -> [[year, yield|None, area, flag, rain|None], ...]
        self.normals = h["normal_rain_mm"]
        self.state_rows = h["state_series"]          # "crop|season|state" -> [[year, yield, area], ...]
        self.session = ort.InferenceSession(str(art / self.schema["android"]["model_file"]),
                                            providers=["CPUExecutionProvider"])
        self.num = self.schema["model_features"]["numeric"]
        self.cat = self.schema["model_features"]["categorical"]
        self.data_end = int(self.schema["data_end_year"])
        self.rel = self.schema.get("reliability", [])
        self.states, self.districts = {}, {}
        for k in self.rows:
            c, s, st, d = k.split("|")
            self.states[_n(st)] = st
            self.districts.setdefault(st, {})[_n(d)] = d

    # ---------------------------------------------------------------- lookups
    def options(self) -> dict:
        return {"crops": self.schema["crops"], "seasons_by_crop": self.schema["seasons_by_crop"],
                "districts": {st: sorted(v.values()) for st, v in sorted(self.districts.items())}}

    def _canon(self, crop, season, state, district) -> tuple[str, str | None, str, str]:
        crops = {_n(c): c for c in self.schema["crops"]}
        if _n(crop) not in crops:
            raise ValueError(f"Unknown crop '{crop}'. Use one of: {', '.join(self.schema['crops'])}")
        crop = crops[_n(crop)]
        if _n(state) not in self.states:
            close = difflib.get_close_matches(_n(state), list(self.states), n=3, cutoff=0.6)
            hint = f" Did you mean: {', '.join(self.states[c] for c in close)}?" if close else ""
            raise ValueError(f"Unknown state '{state}'.{hint}")
        state = self.states[_n(state)]
        dists = self.districts[state]
        if _n(district) not in dists:
            close = difflib.get_close_matches(_n(district), list(dists), n=3, cutoff=0.6)
            hint = f" Did you mean: {', '.join(dists[c] for c in close)}?" if close else ""
            raise ValueError(f"No district '{district}' in {state} in the DES records.{hint}")
        district = dists[_n(district)]
        if season is not None and str(season).strip():
            seasons = {_n(s): s for s in self.schema["seasons_by_crop"].get(crop, [])}
            if _n(season) not in seasons:
                raise ValueError(f"{crop} has no '{season}' season in the records; use one of: "
                                 f"{', '.join(self.schema['seasons_by_crop'].get(crop, []))}")
            season = seasons[_n(season)]
        else:
            season = None
        return crop, season, state, district

    def _pick_season(self, crop, state, district) -> str | None:
        best, best_area = None, -1.0
        for k, rows in self.rows.items():
            c, s, st, d = k.split("|")
            if c == crop and st == state and d == district:
                a = sum(r[2] for r in rows if r[3] == "ok")
                if a > best_area:
                    best, best_area = s, a
        if best:
            return best
        for k, rows in self.state_rows.items():
            c, s, st = k.split("|")
            if c == crop and st == state:
                a = sum(r[2] for r in rows)
                if a > best_area:
                    best, best_area = s, a
        return best

    def _reliability(self, evidence: str, h: int) -> dict | None:
        g = _hgroup(h)
        for r in self.rel:
            if r["evidence"] == evidence and r["horizon"] == g:
                return r
        return None

    # ---------------------------------------------------------------- prediction
    def predict_one(self, features: Mapping[str, object]) -> Dict[str, object]:
        for name in ("Crop", "State", "District", "Crop_Year"):
            if features.get(name) is None or str(features.get(name)).strip() == "":
                raise KeyError(f"Missing feature: {name}")
        crop, season, state, district = self._canon(features["Crop"], features.get("Season"),
                                                    features["State"], features["District"])
        try:
            year = int(float(features["Crop_Year"]))
        except (TypeError, ValueError):
            raise ValueError("Crop_Year must be a year such as 2028") from None
        if year < 1998 or year > 2100:
            raise ValueError("Crop_Year must be between 1998 and 2100")
        season_note = "given"
        if season is None:
            season = self._pick_season(crop, state, district)
            season_note = "most-grown season (none given)"
            if season is None:
                return self._insufficient(crop, None, state, district, year, [],
                                          f"No {crop} records at all for {state} in the DES data.")
        key = f"{crop}|{season}|{state}|{district}"
        skey = f"{crop}|{season}|{state}"
        rows = self.rows.get(key, [])
        usable = {r[0]: r[1] for r in rows if r[3] == "ok"}
        dser = Series(usable, {r[0]: r[2] for r in rows if r[3] == "ok"})
        srows = self.state_rows.get(skey, [])
        sser = Series({r[0]: r[1] for r in srows}, {r[0]: r[2] for r in srows}) if srows else None

        T = min(year - 1, self.data_end)
        h = year - T
        t_eff = T + min(h, H_MAX)
        msgs: list[dict] = []

        def info(text): msgs.append({"level": "info", "text": text})
        def warn(text): msgs.append({"level": "warn", "text": text})

        # rain: only a value the user gives; otherwise normal rain (nothing invented)
        normal = self.normals.get(key)
        rain_raw = features.get("Season_Rain_mm")
        rain = ratio = None
        if rain_raw is not None and str(rain_raw).strip() != "":
            rain = float(rain_raw)
            if not math.isfinite(rain) or rain < 0:
                raise ValueError("Season_Rain_mm must be a non-negative number")
            if normal:
                ratio = rain / normal
            else:
                warn("No rain normal for this district and season: the rain you entered could not be used; normal rain assumed")
        rain_info = {"season_rain_mm": rain, "normal_mm": normal,
                     "percent_of_normal": round(ratio * 100) if ratio is not None else None,
                     "source": "given" if ratio is not None else "normal rain assumed (future rain is not known)"}

        f = make_features(dser, sser, T, t_eff, ratio, is_state=False)
        level = "district"
        if f is None:
            if sser is not None:
                f = make_features(sser, None, T, t_eff, ratio, is_state=True)
                level = "state"
            if f is None:
                last_any = max(usable) if usable else (max(r[0] for r in srows) if srows else None)
                why = (f"No usable {crop} {season} records for {district} or anywhere in {state} in the "
                       f"{LOOKBACK} years up to {T}" + (f" (latest usable record: {_agri(last_any)})" if last_any else "") + ".")
                return self._insufficient(crop, season, state, district, year, rows, why)

        x = f["x"]
        feeds = {c: np.array([[x[c]]], dtype=np.float32) for c in self.num}
        for c in self.cat:
            feeds[c] = np.array([[f"{crop} | {season}"]], dtype=object)
        delta = float(np.asarray(self.session.run(None, feeds)[0]).reshape(-1)[0])
        anchor = float(np.float32(f["anchor"]))
        raw = anchor + delta
        if not math.isfinite(raw):
            raise ValueError("The model returned a non-numeric value")
        y = round(max(0.0, raw), 1)  # the shown value; production is computed from it
        if raw < 0:
            warn("The model's estimate was below zero; a yield cannot be negative, so 0 is shown")

        n_used = int(x["n_obs"])
        if level == "district":
            evidence = "district, 10+ records" if n_used >= 10 else "district, 3-9 records" if n_used >= 3 else "district, 1-2 records"
            case = "A" if n_used >= 10 and T - f["last_year"] <= 2 else "B" if n_used >= 3 else "C"
        else:
            evidence, case = "state evidence only", "D"
        rel = self._reliability(evidence, h) if h <= H_MAX else None

        # history and statistics from actual records only
        hist_src = rows if level == "district" else [[r[0], r[1], r[2], "ok", None] for r in srows]
        ok_years = sorted(r[0] for r in hist_src if r[3] == "ok")
        ok_vals = {r[0]: r[1] for r in hist_src if r[3] == "ok"}
        hist_mean = sum(ok_vals.values()) / len(ok_vals) if ok_vals else None
        last_year = max(ok_years) if ok_years else None
        span_missing = [yy for yy in range(ok_years[0], ok_years[-1] + 1) if yy not in ok_vals] if ok_years else []
        listed = {r[0] for r in hist_src}
        not_listed = [yy for yy in span_missing if yy not in listed]
        unusable = [yy for yy in span_missing if yy in listed]

        # messages, all from the data
        src = f"{district}" if level == "district" else f"{state} (state total)"
        if ok_years:
            info(f"Usable {crop} {season} records for {src}: {len(ok_years)} years, {_agri(ok_years[0])} to {_agri(last_year)}")
        info(f"DES records available until {_agri(self.data_end)}")
        if not_listed:
            info(f"{len(not_listed)} year(s) inside that period have no DES record (kept as gaps, not filled): "
                 + ", ".join(str(v) for v in not_listed[:12]) + (" ..." if len(not_listed) > 12 else ""))
        if unusable:
            info(f"{len(unusable)} year(s) have a DES row that is not used for the estimate ("
                 + "; ".join(f"{yy}: {FLAG_TEXT.get(next(r[3] for r in hist_src if r[0] == yy), 'not usable')}" for yy in unusable[:6]) + ")")
        if year > self.data_end:
            info(f"Forecast {h} year(s) beyond the latest DES records ({_agri(self.data_end)}), made from records up to {T}")
            if h > H_MAX:
                warn(f"{year} is {h} years beyond the records: horizons up to {H_MAX} years were tested, so the "
                     f"{H_MAX}-year estimate is shown and no error figure is available")
            elif h >= 7:
                warn(f"Long-range forecast ({h} years ahead): errors grow with horizon; treat it as indicative")
        else:
            if year in ok_vals and level == "district":
                info(f"DES records {crop} {season} in {district} for {_agri(year)}: {ok_vals[year]:.0f} kg/ha. "
                     "The estimate uses only earlier records (as a check)")
            else:
                info(f"No usable DES record for {_agri(year)}: the estimate uses records up to {T}")
        if level == "state":
            warn(f"{district} has no usable {crop} {season} record in the {LOOKBACK} years up to {T}: this estimate "
                 f"uses {state} state-level evidence, not district records")
        elif case == "C":
            warn(f"Only {n_used} usable district record(s): the estimate leans on {state} context and is less reliable")
        if f["last_year"] < T - 3 and level == "district":
            warn(f"The latest usable district record is from {_agri(f['last_year'])}, {T - f['last_year']} years before the origin")
        if rel is None and h <= H_MAX:
            warn("Too few test cases at this horizon and data level to state a typical error")

        # production = yield x area (area from the user, else the latest recorded district area)
        area_raw = features.get("Area_ha")
        if area_raw is not None and str(area_raw).strip() != "":
            area = float(area_raw)
            if not math.isfinite(area) or area <= 0:
                raise ValueError("Area_ha must be a positive number")
            area_src = "given"
        elif level == "state":  # an old, tiny district area would make a meaningless total
            area, area_src = None, "not available: no recent district area; enter Area_ha to get total production"
        else:
            rec = [r for r in rows if r[2] and r[2] > 0]
            if rec:
                last = max(rec, key=lambda r: r[0])
                area, area_src = float(last[2]), f"last recorded district area ({_agri(last[0])})"
            else:
                area, area_src = None, "not available: enter Area_ha to get total production"
        if area is not None and area < 500:
            warn(f"Area {area:.0f} ha: small plantings give noisier district yields")

        last_rec = [r for r in rows if r[3] == "ok"]
        out = {
            "status": "ok", "yield_pred": round(y, 1), "unit": "kg/ha", "yield_t_ha": round(y / 1000, 3),
            "crop": crop, "season": season, "state": state, "district": district, "crop_year": year,
            "season_source": season_note, "case": case, "evidence_level": level, "evidence_group": evidence,
            "method": "pooled multi-horizon model (" + self.schema["train"]["algorithm"] + ")" +
                      (" on state-level evidence" if level == "state" else ""),
            "historical_mean_kg_ha": round(hist_mean, 1) if hist_mean is not None else None,
            "historical_mean_basis": f"mean of {len(ok_vals)} usable {('district' if level == 'district' else 'state')} records",
            "difference_from_historical_mean_kg_ha": round(y - hist_mean, 1) if hist_mean is not None else None,
            "recent_mean_kg_ha": round(anchor, 1), "recent_mean_years": f["recent_years"],
            "persistence_kg_ha": round(max(last_rec)[1], 1) if last_rec and level == "district" else (
                round(ok_vals[last_year], 1) if last_year else None),
            "persistence_year": (max(last_rec)[0] if last_rec and level == "district" else last_year),
            "actual_record_kg_ha": ok_vals.get(year) if level == "district" else None,
            "availability": {"usable_years": len(ok_years), "first_year": ok_years[0] if ok_years else None,
                             "last_year": last_year, "years_without_des_record": not_listed,
                             "years_with_unusable_row": unusable, "data_end_year": self.data_end,
                             "years_used_by_model": f["used_years"]},
            "horizon": {"origin_year": T, "years_ahead": h, "beyond_records": year > self.data_end,
                        "mode": "forecast beyond records" if year > self.data_end else "within record period",
                        "tested": h <= H_MAX},
            "reliability": ({"basis": f"rolling-origin test, {rel['evidence']}, horizon {rel['horizon']}",
                             "n_test_cases": rel["n"], "typical_abs_error_kg_ha": rel["mae"],
                             "median_abs_error_kg_ha": rel["median_abs_error"], "wape_pct": rel["wape_pct"],
                             "range_80pct_kg_ha": ([round(y * rel["ratio_p10"]), round(y * rel["ratio_p90"])]
                                                   if rel.get("ratio_p10") is not None and y > 0 else None)}
                            if rel else None),
            "rain": rain_info,
            "area_ha": round(area, 1) if area is not None else None, "area_source": area_src,
            "production_tonnes_estimate": round(y * area / 1000, 1) if area is not None else None,
            "history": [{"year": r[0], "yield_kg_ha": r[1], "flag": r[3]} for r in hist_src],
            "history_level": level,
            "messages": msgs,
            "policy": self.schema["recommended_policy"], "model_version": self.schema["version"],
        }
        warns = [m["text"] for m in msgs if m["level"] == "warn"]
        if warns:
            out["warning"] = "; ".join(warns)
        return out

    def _insufficient(self, crop, season, state, district, year, rows, why) -> dict:
        return {"status": "insufficient_data", "yield_pred": None, "unit": "kg/ha", "crop": crop, "season": season,
                "state": state, "district": district, "crop_year": year, "case": "E", "reason": why,
                "history": [{"year": r[0], "yield_kg_ha": r[1], "flag": r[3]} for r in rows],
                "messages": [{"level": "warn", "text": why + " No estimate is made rather than a made-up one."}],
                "warning": why, "model_version": self.schema["version"]}

    def last_observed(self, crop: str, state: str, district: str, season: str | None = None) -> dict | None:
        crop, season, state, district = self._canon(crop, season, state, district)
        season = season or self._pick_season(crop, state, district)
        ok = [r for r in self.rows.get(f"{crop}|{season}|{state}|{district}", []) if r[3] == "ok"]
        if not ok:
            return None
        r = max(ok)
        return {"year": r[0], "yield_kg_ha": r[1], "area_ha": r[2], "season": season}


def demo() -> None:
    m = CropYieldModel()
    for r in ({"Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan", "District": "Jaipur", "Crop_Year": 2028},
              {"Crop": "Jowar", "Season": "Kharif", "State": "Uttar Pradesh", "District": "Ghaziabad", "Crop_Year": 2030},
              {"Crop": "Ragi", "Season": "Rabi", "State": "Uttar Pradesh", "District": "Ghaziabad", "Crop_Year": 2029}):
        o = m.predict_one(r)
        print(json.dumps({k: o.get(k) for k in ("status", "yield_pred", "case", "evidence_level", "reliability", "warning")}))


if __name__ == "__main__":
    demo()
