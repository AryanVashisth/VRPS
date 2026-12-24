"""Crop health API: the upgraded disease page (scan history, forecast, treatment, alerts ...).

Mounted by app.py. Everything it needs from the rest of the dashboard is passed in, so it
reuses the SAME disease model, weather location, NPK readings (NPK Automation / history),
soil moisture log (Module 2) and yield model (Module 5) as the other pages; it adds no
sensor feed of its own.

Optional integrations, all off unless an environment variable is set (none needs a key
to run the dashboard):
  VRPS_COMMUNITY_URL    base URL of another VRPS dashboard acting as the community hub.
                        Reports (grid cell only) are queued and sent when online, and
                        nearby reports are fetched from it. Unset = reports stay local.
  VRPS_EXPERT_WEBHOOK   URL that receives expert requests as JSON (e.g. a KVK system).
  VRPS_EXPERT_EMAIL / VRPS_EXPERT_PHONE   shown to the farmer as contact links.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, List

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import assistant
import llm
from health_store import HealthStore, cell

log = logging.getLogger("vrps.health")
HERE = Path(__file__).resolve().parent
PILOT = HERE.parent
M06_SRC = PILOT / "module_06_pearl_millet_disease" / "src"
QUALITY_JS = PILOT / "vrps_app" / "www" / "js" / "engine" / "quality.js"
MAX_UPLOAD = 15 * 1024 * 1024
FORECAST_TTL = 30 * 60
FORECAST_MAX_AGE = 24 * 3600
OPEN_METEO = os.environ.get("VRPS_WEATHER_URL", "https://api.open-meteo.com/v1/forecast")

if str(M06_SRC) not in sys.path:
    sys.path.insert(0, str(M06_SRC))
import crop_health as ch  # noqa: E402
import risk as risk_mod  # noqa: E402
import projection as proj  # noqa: E402
import severity as sev  # noqa: E402


class ProfileBody(BaseModel):
    sowing_date: str | None = None
    duration_days: float | None = None
    stage_override: str | None = None
    acres: float | None = None
    state: str | None = None
    district: str | None = None
    field: str | None = None
    soil: str | None = None


class ScanPatch(BaseModel):
    treatment: str | None = None
    follow_up: str | None = None
    stage: str | None = None


class DiffBody(BaseModel):
    scan_id: str | None = None
    cues: list[str] = Field(default_factory=list)


class CostBody(BaseModel):
    product_id: str
    acres: float
    price_per_kg: float | None = None
    sprays: int = 1
    labour_days_per_acre: float | None = None
    wage_per_day: float | None = None
    other_cost: float = 0.0


class YieldBody(BaseModel):
    scan_id: str | None = None
    dm_counts: dict[str, int] | None = None


class Turn(BaseModel):
    role: str
    text: str = Field(max_length=4000)


class AskBody(BaseModel):
    question: str = Field(max_length=500)
    lang: str = "en"
    history: List[Turn] = []
    state: dict | None = None        # what the previous answer returned, for follow-ups


class ReportBody(BaseModel):
    disease: str
    crop: str = "Pearl millet"
    consent: bool = False
    scan_id: str | None = None
    note: str | None = None


class HubReport(BaseModel):
    id: str
    created_at: str
    crop: str
    disease: str
    cell_lat: float
    cell_lon: float
    ai_confidence: float | None = None


class VerifyBody(BaseModel):
    status: str


class ConsultBody(BaseModel):
    scan_id: str | None = None
    symptoms: list[str] = Field(default_factory=list)
    details: str | None = None
    contact: str | None = None


class AnswerBody(BaseModel):
    expert_name: str
    diagnosis: str
    notes: str = ""


def _fetch_json(url: str, data: dict | None = None, timeout: float = 10) -> dict:
    import ssl
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        body = resp.read()
    return json.loads(body) if body else {}


class Forecast:
    """Hourly forecast for the farm, shared by disease risk and the spray advisor.

    Cached for 30 min; when the internet is down the last forecast is used for up to 24 h
    and marked stale. Older than that: no forecast (never an invented one)."""

    def __init__(self, location: Callable[[], dict | None], fetch=_fetch_json, cache_file: Path | None = None):
        self.location = location
        self.fetch = fetch
        self.cache_file = cache_file
        self.lock = threading.Lock()
        self.data: dict | None = None
        self.at = 0.0
        self.key = None
        if cache_file and cache_file.exists():
            try:
                c = json.loads(cache_file.read_text())
                self.data, self.at, self.key = c["data"], c["at"], tuple(c["key"])
            except Exception:  # noqa: BLE001
                pass

    def get(self) -> dict:
        loc = self.location()
        if loc is None:
            return {"ok": False, "reason": "No farm location set. Set it on the NPK Automation page (Environmental data)."}
        key = (round(loc["lat"], 3), round(loc["lon"], 3))
        with self.lock:
            fresh = self.data is not None and self.key == key and time.time() - self.at < FORECAST_TTL
            if not fresh:
                q = urllib.parse.urlencode({
                    "latitude": loc["lat"], "longitude": loc["lon"], "forecast_days": 7, "timezone": "auto",
                    "hourly": "temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,wind_speed_10m",
                })
                try:
                    raw = self.fetch(f"{OPEN_METEO}?{q}")
                    self.data, self.at, self.key = raw.get("hourly") or {}, time.time(), key
                    if self.cache_file:
                        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
                        self.cache_file.write_text(json.dumps({"data": self.data, "at": self.at, "key": list(key)}))
                except Exception as exc:  # noqa: BLE001
                    log.warning("forecast fetch failed: %s", exc)
                    if not (self.data and self.key == key and time.time() - self.at < FORECAST_MAX_AGE):
                        return {"ok": False, "reason": f"Weather service not reachable and no recent forecast saved ({exc})."}
            age = time.time() - self.at
            return {"ok": True, "hourly": self.data, "location": loc, "age_min": round(age / 60),
                    "stale": age > FORECAST_TTL,
                    "fetched_at": datetime.fromtimestamp(self.at).astimezone().isoformat(timespec="minutes")}


def build_router(get_model: Callable, weather, pipeline=None, history=None, moisture_log=None,
                 yield_predict: Callable | None = None, store: HealthStore | None = None,
                 fetch=_fetch_json, community_url: str | None = None) -> APIRouter:
    store = store or HealthStore()
    forecast = Forecast(lambda: weather.location, fetch=fetch, cache_file=store.path.parent / "forecast_cache.json")
    hub = (community_url if community_url is not None else os.environ.get("VRPS_COMMUNITY_URL", "")).rstrip("/")
    r = APIRouter()
    r.store, r.forecast = store, forecast
    last_cost: dict = {}

    # ------------------------------------------------------------ inputs from other modules
    def profile() -> dict:
        return store.get("profile", {}) or {}

    def stage_info() -> dict:
        p = profile()
        try:
            return ch.growth_stage(p.get("sowing_date"), duration_days=p.get("duration_days"),
                                   override=p.get("stage_override") or None)
        except ValueError as exc:
            return {"stage": None, "error": str(exc), "calendar": []}

    def soil_reading() -> dict:
        """NPK from NPK Automation (live Arduino) or the last saved NPK prediction. Never invented."""
        if pipeline is not None and getattr(pipeline, "latest_arduino", None):
            a = pipeline.latest_arduino
            rec = history.latest() if history is not None else None
            return {"available": True, "source": "NPK Automation (live)", "N": a.get("N"), "P": a.get("P"),
                    "K": a.get("K"), "ph": a.get("ph"), "fertility": (rec or {}).get("soil_fertility"),
                    "at": (rec or {}).get("timestamp_utc")}
        rec = history.latest() if history is not None else None
        if rec and rec.get("nitrogen") is not None:
            return {"available": True, "source": f"last saved NPK prediction ({rec.get('input_source')})",
                    "N": rec.get("nitrogen"), "P": rec.get("phosphorus"), "K": rec.get("potassium"),
                    "ph": rec.get("soil_ph"), "fertility": rec.get("soil_fertility"), "at": rec.get("timestamp_utc")}
        return {"available": False, "reason": "No NPK reading yet (connect the Arduino or upload a CSV on NPK Automation)."}

    def moisture() -> dict:
        if moisture_log is None:
            return {"available": False, "reason": "Moisture log not connected."}
        p = profile()
        settings = {}
        sf = HERE / "data" / "moisture_settings.json"
        if sf.exists():
            try:
                settings = json.loads(sf.read_text())
            except ValueError:
                pass
        soil = p.get("soil") or settings.get("soil")
        try:
            a = moisture_log.analysis(soil=soil, fc=settings.get("fc"), wp=settings.get("wp"))
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "reason": f"Moisture analysis failed: {exc}"}
        if not a.get("latest"):
            return {"available": False, "reason": "No soil moisture reading yet."}
        age = a.get("latest_age_h")
        if age is not None and age > 24:
            return {"available": False, "reason": f"Latest soil moisture reading is {round(age)} h old."}
        return {"available": True, "value_pct": a["latest"]["value_pct"], "age_h": age,
                "level": a["status"].get("level"), "basis": a["status"].get("basis"),
                "source": a["latest"].get("source")}

    def weather_risk() -> dict | None:
        f = forecast.get()
        if not f["ok"]:
            return None
        return risk_mod.assess(f["hourly"])

    def baseline_yield() -> dict | None:
        p = profile()
        if yield_predict is None or not (p.get("state") and p.get("district")):
            return None
        try:
            res = yield_predict({"Crop": "Bajra", "Season": "Kharif", "State": p["state"], "District": p["district"],
                                 "Crop_Year": date.today().year, "Area_ha": "", "Season_Rain_mm": ""})
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
        y = res.get("yield_pred")
        if y is None or res.get("status") == "insufficient_data":
            return {"error": "The Crop Yield module has too few records for this district."}
        return {"yield_kg_ha": float(y), "district": p["district"], "state": p["state"],
                "model_version": res.get("model_version"), "source": "Crop Yield module (Module 5)"}

    def scan_or_latest(scan_id: str | None) -> dict | None:
        if scan_id:
            s = store.scan(scan_id)
            if s is None:
                raise HTTPException(404, "scan not found")
            return s
        lst = store.scans(field=profile().get("field") or "main", limit=1)
        return store.scan(lst[0]["id"]) if lst else None

    def field_trend() -> dict:
        return ch.trend(store.score_series(profile().get("field") or "main"))

    def forecast_for(scan: dict | None) -> dict:
        res = (scan or {}).get("result") or {}
        disease = res.get("disease") if res.get("status") == "ok" else None
        g = stage_info()
        return ch.spread_forecast(disease, weather_risk(), severity=res.get("severity"), stage=g.get("stage"),
                                  trend=field_trend().get("trend"), moisture=moisture(),
                                  days_after_sowing=g.get("days_after_sowing"))

    # ------------------------------------------------------------ context + profile
    @r.get("/api/health/context")
    def context() -> dict:
        f = forecast.get()
        return {"profile": profile(), "stage": stage_info(), "soil": soil_reading(), "moisture": moisture(),
                "weather": {"ok": f["ok"], "reason": f.get("reason"), "stale": f.get("stale"),
                            "fetched_at": f.get("fetched_at"), "location": f.get("location")},
                "integrations": {"community_hub": bool(hub), "expert_webhook": bool(os.environ.get("VRPS_EXPERT_WEBHOOK")),
                                 "expert_email": os.environ.get("VRPS_EXPERT_EMAIL") or None,
                                 "expert_phone": os.environ.get("VRPS_EXPERT_PHONE") or None},
                "symptom_cues": ch.FARMER_CUES, "pending_sync": len(store.pending()),
                "products": {k: v["name"] for k, v in ch.kb()["treatments"]["products"].items()}}

    @r.get("/api/health/profile")
    def get_profile() -> dict:
        return profile()

    @r.put("/api/health/profile")
    def put_profile(body: ProfileBody) -> dict:
        p = {k: v for k, v in body.model_dump().items() if v not in (None, "")}
        if "sowing_date" in p:
            try:
                date.fromisoformat(p["sowing_date"])
            except ValueError:
                raise HTTPException(400, "sowing_date must be YYYY-MM-DD") from None
        try:
            ch.growth_stage(p.get("sowing_date"), duration_days=p.get("duration_days"),
                            override=p.get("stage_override") or None)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if "acres" in p and not 0 < p["acres"] <= 1000:
            raise HTTPException(400, "acres must be between 0 and 1000")
        store.put("profile", p)
        return {"ok": True, "profile": p, "stage": stage_info()}

    @r.get("/api/health/calendar")
    def calendar() -> dict:
        return stage_info()

    # ------------------------------------------------------------ scan
    @r.post("/api/health/scan")
    async def scan(file: UploadFile = File(...), field: str = Form("main"), save: bool = Form(True),
                   regions: bool = Form(True)) -> dict:
        data = await file.read()
        if not data:
            raise HTTPException(400, "Empty file.")
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Photo is larger than 15 MB.")
        import io
        from PIL import Image, UnidentifiedImageError
        try:
            img = sev.load(io.BytesIO(data))
        except (UnidentifiedImageError, OSError):
            raise HTTPException(400, "This file is not a photo the app can read (use JPG or PNG).") from None
        if min(img.size) < 64:
            raise HTTPException(400, "The photo is too small (at least 64 x 64 pixels).")
        model = get_model()
        import tempfile
        import uuid
        heat_dir = Path(tempfile.gettempdir()) / "vrps_disease_heatmaps"
        heat_dir.mkdir(parents=True, exist_ok=True)
        heat = heat_dir / f"{uuid.uuid4().hex}.png"
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            img.save(tmp, "PNG")
            path = tmp.name
        try:
            res = model.predict_from_image(path, explain=True, heatmap_path=heat)
        finally:
            Path(path).unlink(missing_ok=True)
        if res.get("heatmap"):
            res["heatmap"]["url"] = f"/api/disease/heatmap/{heat.name}"
            res["heatmap"].pop("path", None)
        else:
            heat.unlink(missing_ok=True)
        res["category"] = (ch.kb()["model_classes"].get(res.get("disease"), {}) or {}).get("category") \
            if res.get("status") == "ok" else None
        if res.get("status") == "uncertain" and res.get("probabilities"):
            alts = sorted(res["probabilities"].items(), key=lambda kv: -kv[1])[:3]
            res["alternatives"] = [{"disease": d, "share": p} for d, p in alts]
        symptom = sev.visible_symptom_share(img) if res.get("status") in ("ok", "uncertain") else {"available": False}
        region = sev.scan_regions(model, img) if regions and res.get("status") in ("ok", "uncertain", "no_millet") else None
        res["symptom_area"] = symptom
        res["regions"] = region
        res["severity"] = sev.severity_from(res, symptom, region)
        res["health_score"] = ch.health_score(res, symptom, res["severity"])
        if region and res.get("status") == "no_millet" and region.get("confident"):
            res["regions_note_en"] = ("The whole photo was not recognised as one millet leaf, but some regions were. "
                                      "Take a close-up of one leaf to confirm.")
        g = stage_info()
        if save and res.get("status") != "bad_photo":
            name = store.save_image(data)
            sid = store.add_scan({"field": field or "main", "disease": res.get("disease"), "status": res.get("status"),
                                  "confidence": res.get("confidence"), "severity": res["severity"].get("level"),
                                  "symptom_share": symptom.get("symptom_share"), "score": res["health_score"].get("score"),
                                  "stage": (g.get("stage") or {}).get("id"), "days_after_sowing": g.get("days_after_sowing"),
                                  "result": res, "image": name})
            res["scan_id"] = sid
            res["trend"] = field_trend()
        res["next_steps"] = _next_steps(res)
        return {"ok": True, "result": res}

    def _next_steps(res: dict) -> list[str]:
        st = res.get("status")
        if st == "bad_photo":
            return ["Retake the photo following the advice above."]
        if st == "no_millet":
            return ["Take a close-up of one pearl millet leaf so it fills the frame."]
        if st == "uncertain":
            return ["The model is not sure. Take a sharper close-up of the affected area, and the underside of the leaf.",
                    "Tick the symptoms you see under 'Disease or deficiency?'.",
                    "Send the photos to an expert (Expert help) for a second opinion."]
        if res.get("disease") == "Healthy":
            return ["Check a few more plants in different parts of the field before deciding the crop is clean."]
        return ["Check the treatment and the cost for your field.", "Check the spraying weather before you spray.",
                "Scan the same plants again in 3-7 days to see whether it is improving."]

    # ------------------------------------------------------------ history
    @r.get("/api/health/scans")
    def scans(field: str | None = None, limit: int = 100) -> dict:
        return {"scans": store.scans(field=field, limit=max(1, min(limit, 500)))}

    @r.get("/api/health/scans/{sid}")
    def get_scan(sid: str) -> dict:
        s = store.scan(sid)
        if s is None:
            raise HTTPException(404, "scan not found")
        return s

    @r.patch("/api/health/scans/{sid}")
    def patch_scan(sid: str, body: ScanPatch) -> dict:
        if not store.update_scan(sid, body.treatment, body.follow_up, body.stage):
            raise HTTPException(404, "scan not found or nothing to change")
        return {"ok": True}

    @r.delete("/api/health/scans/{sid}")
    def delete_scan(sid: str) -> dict:
        if not store.delete_scan(sid):
            raise HTTPException(404, "scan not found")
        return {"ok": True}

    @r.get("/api/health/scans/{sid}/image")
    def scan_image(sid: str) -> FileResponse:
        name = store.scan_image_name(sid)
        p = store.image_path(name) if name else None
        if p is None:
            raise HTTPException(404, "no image")
        return FileResponse(p, media_type="image/jpeg")

    @r.get("/api/health/timeline")
    def timeline(field: str | None = None) -> dict:
        f = field or profile().get("field") or "main"
        series = store.score_series(f)
        return {"field": f, "series": series, "trend": ch.trend(series), "trend_band": ch.TREND_BAND}

    # ------------------------------------------------------------ forecast, scenarios, differential
    @r.get("/api/health/forecast")
    def get_forecast(scan_id: str | None = None) -> dict:
        s = scan_or_latest(scan_id)
        fc = forecast_for(s)
        disease = ((s or {}).get("result") or {}).get("disease")
        f = forecast.get()
        return {"scan_id": (s or {}).get("id"), "forecast": fc, "scenarios": ch.scenarios(disease, fc),
                "weather": {"ok": f["ok"], "stale": f.get("stale"), "fetched_at": f.get("fetched_at"),
                            "reason": f.get("reason")},
                "risk_all": weather_risk()}

    @r.post("/api/health/differential")
    def differential(body: DiffBody) -> dict:
        s = scan_or_latest(body.scan_id)
        soil = soil_reading()
        m = moisture()
        return ch.differential((s or {}).get("result"), body.cues, soil=soil if soil.get("available") else None,
                               moisture=m if m.get("available") else None, weather_risk=weather_risk(),
                               stage=stage_info().get("stage"))

    # ------------------------------------------------------------ treatment, cost, spray, yield
    @r.get("/api/health/treatment")
    def treatment(disease: str | None = None, scan_id: str | None = None) -> dict:
        if disease is None:
            s = scan_or_latest(scan_id)
            res = (s or {}).get("result") or {}
            disease = res.get("disease") if res.get("status") == "ok" else None
        return ch.treatment_plan(disease, stage_info().get("stage"))

    @r.post("/api/health/cost")
    def cost(body: CostBody) -> dict:
        try:
            out = ch.treatment_cost(**body.model_dump())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        last_cost.clear()
        last_cost.update(out)
        return out

    @r.get("/api/health/spray")
    def spray(product_id: str | None = None) -> dict:
        f = forecast.get()
        if not f["ok"]:
            return {"available": False, "reason_en": f["reason"]}
        return {**ch.spray_advice(f["hourly"], product_id), "stale": f["stale"], "fetched_at": f["fetched_at"]}

    @r.post("/api/health/yield")
    def yield_impact(body: YieldBody) -> dict:
        s = scan_or_latest(body.scan_id)
        res = (s or {}).get("result") or {}
        disease = res.get("disease") if res.get("status") == "ok" else None
        try:
            return ch.yield_impact(disease, baseline_yield(), body.dm_counts, severity=res.get("severity"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ progression illustrations
    _proj: dict = {}

    def projection_for(sid: str) -> dict:
        """Build (and keep for this run) the two illustrated strips for one saved scan."""
        if sid in _proj:
            return _proj[sid]
        scan = store.scan(sid)
        if scan is None:
            raise HTTPException(404, "scan not found")
        res = scan.get("result") or {}
        sym = (res.get("symptom_area") or {})
        name = store.scan_image_name(sid)
        path = store.image_path(name) if name else None
        if res.get("status") != "ok" or res.get("disease") == "Healthy":
            return {"available": False, "reason_en": "Shown only for a scan with a confirmed disease."}
        if path is None:
            return {"available": False, "reason_en": "The photo for this scan is no longer saved."}
        if not sym.get("available"):
            return {"available": False,
                    "reason_en": "The affected area could not be measured in this photo, so the two pictures "
                                 "cannot be drawn. " + (sym.get("reason") or "")}
        cycle = ch.kb()["disease_facts"].get(res["disease"], {}).get("cycle_days")
        out = proj.project(sev.load(path), res["disease"], sym["symptom_share"], cycle)
        _proj[sid] = out
        return out

    @r.get("/api/health/projection/{sid}")
    def projection(sid: str) -> dict:
        p = projection_for(sid)
        if not p.get("available", True):
            return p
        frame = lambda f, kind, i: {"day": f["day"], "symptom_share": f["symptom_share"],  # noqa: E731
                                    "url": f"/api/health/projection/{sid}/{kind}/{i}.png"}
        return {"available": True, "scan_id": sid, "disease": p["disease"], "step_days": p["step_days"],
                "cycle_sourced": p["cycle_sourced"], "explain_en": p["explain_en"], "warning_en": p["warning_en"],
                "basis": p["basis"], "today": frame(p["today"], "today", 0),
                "no_action": [frame(f, "no_action", i) for i, f in enumerate(p["no_action"])],
                "with_care": [frame(f, "with_care", i) for i, f in enumerate(p["with_care"])]}

    @r.get("/api/health/projection/{sid}/{kind}/{idx}.png")
    def projection_image(sid: str, kind: str, idx: int):
        if kind not in ("today", "no_action", "with_care"):
            raise HTTPException(404, "not found")
        p = projection_for(sid)
        if not p.get("available", True):
            raise HTTPException(404, p.get("reason_en", "not available"))
        frames = [p["today"]] if kind == "today" else p[kind]
        if not 0 <= idx < len(frames):
            raise HTTPException(404, "not found")
        import io
        buf = io.BytesIO()
        frames[idx]["image"].save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------ assistant
    def ask_context(full: bool) -> dict:
        """What the assistant may answer from. `full` adds the parts only Claude can use."""
        s = scan_or_latest(None)
        res = (s or {}).get("result") or {}
        disease = res.get("disease") if res.get("status") == "ok" else None
        f = forecast.get()
        soil = soil_reading()
        m = moisture()
        ctx: dict[str, Any] = {"scan": s, "forecast": forecast_for(s), "stage": stage_info(),
                               "soil": soil if soil.get("available") else None,
                               "spray": ch.spray_advice(f["hourly"]) if f["ok"] else None,
                               "cost": dict(last_cost) or None,
                               "yield": None, "differential": None}
        if disease:
            ctx["differential"] = ch.differential(res, [], soil=ctx["soil"], weather_risk=weather_risk(),
                                                  moisture=m if m.get("available") else None,
                                                  stage=ctx["stage"].get("stage"))
        if not full:
            return ctx
        ctx["moisture"] = m if m.get("available") else None
        ctx["weather_ok"] = {"ok": f["ok"], "reason": f.get("reason"), "stale": f.get("stale"),
                             "location": f.get("location")}
        ctx["treatment"] = ch.treatment_plan(disease, ctx["stage"].get("stage")) if disease else None
        ctx["scenarios"] = ch.scenarios(disease, ctx["forecast"]) if disease else None
        ctx["risk_all"] = weather_risk()
        ctx["timeline"] = {"series": store.score_series(profile().get("field") or "main")[-8:],
                           "trend": field_trend()}
        try:
            ctx["yield"] = ch.yield_impact(disease, baseline_yield(), None, severity=res.get("severity")) if disease else None
        except ValueError:
            ctx["yield"] = None
        ctx["calendar"] = {k: v for k, v in ctx["stage"].items() if k != "stages"}
        ctx["calendar"]["this_stage"] = next((x for x in ctx["stage"].get("stages", [])
                                              if x.get("key") == ctx["stage"].get("stage")), None)
        near = _near()
        if near:
            try:
                ctx["alerts"] = store.clusters(near, crop="Pearl millet", radius_km=50)
            except Exception:  # noqa: BLE001  - nearby reports are optional context
                ctx["alerts"] = None
        ctx["profile"] = profile()
        ctx["sources"] = ch.kb()["sources"]
        ctx["today"] = date.today().isoformat()
        return ctx

    @r.get("/api/health/assistant/status")
    def assistant_status() -> dict:
        st = llm.available()
        return {"engine": st["engine"], "model": st["model"], "reason": st["reason"],
                "offline_topics": sorted(assistant.TOPIC_NAMES)}

    @r.post("/api/health/assistant")
    def ask(body: AskBody) -> dict:
        st = llm.available()
        ctx = ask_context(True)
        if st["ok"]:
            try:
                return llm.answer(body.question, body.lang, ctx, [t.model_dump() for t in body.history])
            except llm.Unavailable as exc:
                note = str(exc)
            except Exception as exc:  # noqa: BLE001  - never lose the answer to a client bug
                note = f"{type(exc).__name__}: {exc}"
        else:
            note = st["reason"]
        out = assistant.answer(body.question, body.lang, ctx, body.state)
        return {**out, "engine": "offline", "engine_note": note}

    # ------------------------------------------------------------ community reports
    def _near() -> tuple[float, float] | None:
        loc = weather.location
        return (loc["lat"], loc["lon"]) if loc else None

    @r.post("/api/health/reports")
    def submit_report(body: ReportBody) -> dict:
        near = _near()
        if near is None:
            raise HTTPException(400, "Set the farm location first (it is turned into an ~11 km grid cell; the exact point is not stored).")
        conf = None
        if body.scan_id and (s := store.scan(body.scan_id)):
            conf = (s.get("result") or {}).get("confidence")
        try:
            rep = store.add_report(body.crop, body.disease, near[0], near[1], body.consent, ai_confidence=conf, note=body.note)
        except PermissionError as exc:
            raise HTTPException(400, str(exc)) from exc
        queued = False
        if hub:
            full = next(x for x in store.reports(1) if x["id"] == rep["id"])
            store.enqueue("report", {k: full[k] for k in ("id", "created_at", "crop", "disease", "cell_lat",
                                                          "cell_lon", "ai_confidence")})
            queued = True
            threading.Thread(target=sync, daemon=True).start()
        return {"ok": True, "report": rep, "queued_for_hub": queued,
                "privacy_en": "Stored as a ~11 km grid cell; your exact location is not saved or shared."}

    @r.get("/api/health/alerts")
    def alerts(radius_km: float = 50, crop: str = "Pearl millet") -> dict:
        if hub:
            pull()
        return {**store.clusters(_near(), crop=crop, radius_km=max(5, min(radius_km, 300))),
                "farm_cell": list(cell(*_near())) if _near() else None,
                "hub": bool(hub)}

    @r.post("/api/health/reports/{rid}/verify")
    def verify(rid: str, body: VerifyBody) -> dict:
        try:
            ok = store.set_verification(rid, body.status)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not ok:
            raise HTTPException(404, "report not found")
        return {"ok": True}

    # Hub endpoints: another dashboard can send its (grid-cell) reports here and read them back.
    @r.post("/api/community/reports")
    def hub_receive(body: HubReport) -> dict:
        store.add_report(body.crop, body.disease, body.cell_lat, body.cell_lon, consent=True,
                         ai_confidence=body.ai_confidence, origin="remote", created_at=body.created_at, rid=body.id)
        return {"ok": True}

    @r.get("/api/community/reports")
    def hub_list(days: int = 30) -> dict:
        reps = store.reports(max(1, min(days, 90)))
        return {"reports": [{k: x[k] for k in ("id", "created_at", "crop", "disease", "cell_lat", "cell_lon",
                                               "verification", "ai_confidence")} for x in reps]}

    def pull() -> None:
        try:
            data = fetch(f"{hub}/api/community/reports?days=30")
        except Exception as exc:  # noqa: BLE001
            log.info("community hub not reachable: %s", exc)
            return
        for x in data.get("reports", []):
            try:
                store.add_report(x["crop"], x["disease"], x["cell_lat"], x["cell_lon"], consent=True,
                                 ai_confidence=x.get("ai_confidence"), origin="remote", created_at=x["created_at"],
                                 rid=x["id"], verification=x.get("verification", "unverified"))
            except (KeyError, TypeError, ValueError):
                continue

    # ------------------------------------------------------------ expert second opinion
    @r.post("/api/health/consultations")
    def consult(body: ConsultBody) -> dict:
        s = store.scan(body.scan_id) if body.scan_id else scan_or_latest(None)
        res = (s or {}).get("result") or {}
        ai = {"disease": res.get("disease"), "status": res.get("status"), "confidence": res.get("confidence"),
              "severity": (res.get("severity") or {}).get("level"), "probabilities": res.get("probabilities")}
        g = stage_info()
        details = (body.details or "")
        if g.get("stage"):
            details = f"[Stage: {g['stage']['name_en']}, day {g.get('days_after_sowing')}] " + details
        cid = store.add_consultation({"scan_id": (s or {}).get("id"), "symptoms": body.symptoms, "details": details,
                                      "ai": ai, "contact": body.contact})
        forwarded = None
        if os.environ.get("VRPS_EXPERT_WEBHOOK"):
            store.enqueue("consultation", {"id": cid, "ai": ai, "symptoms": body.symptoms, "details": details,
                                           "image_url": (s or {}).get("image_url")})
            forwarded = "queued for the expert webhook"
            threading.Thread(target=sync, daemon=True).start()
        return {"ok": True, "id": cid, "forwarded": forwarded,
                "contact": {"email": os.environ.get("VRPS_EXPERT_EMAIL") or None,
                            "phone": os.environ.get("VRPS_EXPERT_PHONE") or None,
                            "kisan_call_centre": "1800-180-1551"}}

    @r.get("/api/health/consultations")
    def consultations() -> dict:
        return {"consultations": store.consultations()}

    @r.post("/api/health/consultations/{cid}/answer")
    def answer_consult(cid: str, body: AnswerBody) -> dict:
        if not body.expert_name.strip() or not body.diagnosis.strip():
            raise HTTPException(400, "expert name and diagnosis are required")
        if not store.answer_consultation(cid, body.expert_name, body.diagnosis, body.notes):
            raise HTTPException(404, "consultation not found")
        return {"ok": True}

    # ------------------------------------------------------------ sync + shared assets
    def sync() -> dict:
        sent = failed = 0
        for item in store.pending():
            url = (f"{hub}/api/community/reports" if item["kind"] == "report" else os.environ.get("VRPS_EXPERT_WEBHOOK"))
            if not url or (item["kind"] == "report" and not hub):
                continue
            try:
                fetch(url, item["payload"])
                store.mark_sent(item["id"])
                if item["kind"] == "consultation":
                    store.mark_forwarded(item["payload"]["id"], "sent to expert webhook")
                sent += 1
            except Exception as exc:  # noqa: BLE001
                store.mark_sent(item["id"], error=str(exc))
                failed += 1
        return {"sent": sent, "failed": failed, "pending": len(store.pending())}

    r.sync = sync

    @r.post("/api/health/sync")
    def sync_now() -> dict:
        return sync()

    @r.get("/api/health/quality-limits")
    def quality_limits() -> dict:
        return {"limits": get_model().quality_limits}

    @r.get("/api/health/quality.js")
    def quality_js() -> Response:
        # the field app's on-device photo check, reused as-is for the live camera guide
        if not QUALITY_JS.exists():
            raise HTTPException(404, "quality.js not found")
        return Response(QUALITY_JS.read_text(), media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    return r
