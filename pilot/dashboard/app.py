"""VRPS pilot console: local FastAPI front for all ONNX pilot modules.

Run from this folder:
  uvicorn app:app --reload --port 8765
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))
import context  # noqa: E402  (dashboard/context.py)
import live  # noqa: E402  (dashboard/live.py)
import report  # noqa: E402  (dashboard/report.py)
import verify  # noqa: E402  (dashboard/verify.py)

PILOT_ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"

MODULE_DIRS = {
    "module_01_soil_fertility": PILOT_ROOT / "module_01_soil_fertility",
    "module_02_soil_moisture": PILOT_ROOT / "module_02_soil_moisture",
    "module_03_crop_recommendation": PILOT_ROOT / "module_03_crop_recommendation",
    "module_04_fertilizer_recommendation": PILOT_ROOT / "module_04_fertilizer_recommendation",
    "module_05_crop_yield": PILOT_ROOT / "module_05_crop_yield",
    "module_06_pearl_millet_disease": PILOT_ROOT / "module_06_pearl_millet_disease",
}

DISPLAY = {
    "module_01_soil_fertility": {
        "short": "Soil fertility",
        "original": "Original #1",
        "task": "classification",
    },
    "module_02_soil_moisture": {
        "short": "Soil moisture (4h)",
        "original": "Original #2",
        "task": "regression",
    },
    "module_03_crop_recommendation": {
        "short": "Crop recommendation",
        "original": "Original #6",
        "task": "classification",
    },
    "module_04_fertilizer_recommendation": {
        "short": "Fertilizer",
        "original": "Original #4",
        "task": "classification",
    },
    "module_05_crop_yield": {
        "short": "Crop yield",
        "original": "Original #5",
        "task": "regression",
    },
    "module_06_pearl_millet_disease": {
        "short": "Pearl millet disease",
        "original": "Original #3",
        "task": "classification",
    },
}

app = FastAPI(title="VRPS Pilot Console", version="0.1.0")
_loaders: dict[str, Any] = {}
_models: dict[str, tuple[float, Any]] = {}  # module -> (time of its newest artifact, loaded model)


def _load_schema(module_id: str) -> dict | None:
    path = MODULE_DIRS[module_id] / "artifacts" / "schema.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def _ensure_path(module_id: str) -> Path:
    root = MODULE_DIRS.get(module_id)
    if root is None or not root.exists():
        raise HTTPException(404, f"Unknown module: {module_id}")
    return root


def _import_infer(module_id: str):
    if module_id in _loaders:
        return _loaders[module_id]
    root = _ensure_path(module_id)
    src = root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    # Clear sibling module name collisions by importing via path files
    import importlib.util

    infer_path = src / "infer.py"
    if not infer_path.exists():
        raise HTTPException(503, f"{module_id} has no infer.py yet")
    spec = importlib.util.spec_from_file_location(f"vrps_{module_id}_infer", infer_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    _loaders[module_id] = mod
    return mod


def _model(module_id: str, Model: Any) -> Any:
    """The module's model, loaded once. A retrained model (newer artifacts) is loaded again."""
    art = MODULE_DIRS[module_id] / "artifacts"
    newest = max(f.stat().st_mtime for f in art.iterdir())
    if module_id not in _models or _models[module_id][0] != newest:
        _models[module_id] = (newest, Model(art))
    return _models[module_id][1]


class InferBody(BaseModel):
    features: dict[str, Any] = Field(default_factory=dict)


@app.get("/api/health")
def health() -> dict:
    ready = []
    missing = []
    for mid in MODULE_DIRS:
        schema = _load_schema(mid)
        onnx_ok = any((MODULE_DIRS[mid] / "artifacts").glob("*.onnx")) if MODULE_DIRS[mid].exists() else False
        if schema and onnx_ok:
            ready.append(mid)
        else:
            missing.append(mid)
    return {"status": "ok", "ready": ready, "pending": missing}


def _feature_order(schema: dict | None) -> list[str]:
    if not schema:
        return []
    # Prefer human form fields (yield encodes cats outside ONNX).
    nums = list(schema.get("numeric_features") or [])
    cats = list(schema.get("categorical_features") or [])
    if nums or cats:
        return nums + cats
    if schema.get("inputs"):
        return [item["name"] for item in schema["inputs"]]
    return list(schema.get("feature_order") or [])


def _accuracy() -> dict[int, float]:
    """Module number -> accuracy % on unseen data (tests/evaluate_models.py writes the file)."""
    path = PILOT_ROOT / "tests" / "model_accuracy.json"
    if not path.exists():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {int(r["module"].split()[0]): r["accuracy_pct"] for r in rows}


@app.get("/api/modules")
def list_modules() -> list[dict]:
    out = []
    accuracy = _accuracy()
    for mid, meta in DISPLAY.items():
        schema = _load_schema(mid)
        metrics = None
        mpath = MODULE_DIRS[mid] / "results" / "metrics.json"
        if mpath.exists():
            metrics = json.loads(mpath.read_text())
        onnx_ok = any((MODULE_DIRS[mid] / "artifacts").glob("*.onnx")) if MODULE_DIRS[mid].exists() else False
        out.append(
            {
                "id": mid,
                "short": meta["short"],
                "original": meta["original"],
                "task": meta["task"],
                "ready": bool(schema) and onnx_ok,
                "version": (schema or {}).get("version"),
                "feature_order": _feature_order(schema),
                "labels": (schema or {}).get("labels"),
                "schema": schema,
                "metrics": metrics,
                "accuracy_pct": accuracy.get(int(mid.split("_")[1])),
                "sample": _sample_for(mid, schema),
            }
        )
    return out


def _sample_for(module_id: str, schema: dict | None) -> dict:
    if not schema:
        return {}
    samples = {
        "module_01_soil_fertility": {"N": 286, "P": 12, "K": 253, "ph": 7.1, "npk_unit": "kg/ha"},
        "module_02_soil_moisture": {
            "lag_0": 0.22, "lag_1": 0.22, "lag_4": 0.21, "lag_16": 0.20, "lag_96": 0.19,
            "mean_last_4h": 0.215, "std_last_4h": 0.004, "delta_1": 0.0, "delta_4": 0.01,
        },
        "module_03_crop_recommendation": {
            "N": 40, "P": 20, "K": 20, "pH": 7.5, "Temperature": 31.0,
            "Humidity": 50.0, "Rainfall": 400.0,
        },
        "module_04_fertilizer_recommendation": {
            "Temperature": 26, "Humidity": 52, "Moisture": 38,
            "Nitrogen": 37, "Potassium": 0, "Phosphorous": 0,
            "Soil Type": "Sandy", "Crop Type": "Pearl Millet",
        },
        "module_05_crop_yield": {
            "Crop_Year": 2018, "Area": 1200.0, "Annual_Rainfall": 850.0,
            "Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan",
        },
        "module_06_pearl_millet_disease": {},
    }
    return samples.get(module_id, {})


@app.post("/api/infer/{module_id}")
def infer(module_id: str, body: InferBody) -> dict:
    _ensure_path(module_id)
    mod = _import_infer(module_id)
    try:
        if module_id == "module_01_soil_fertility":
            model = _model(module_id, mod.SoilFertilityModel)
            return {"ok": True, "result": model.predict_one(body.features)}
        if module_id == "module_02_soil_moisture":
            # Prefer class name from module
            Model = getattr(mod, "SoilMoistureModel", None) or getattr(mod, "MoistureModel", None)
            if Model is None:
                # fall back to any callable predict_one at module level
                if hasattr(mod, "predict_one"):
                    return {"ok": True, "result": mod.predict_one(body.features)}
                raise AttributeError("No moisture model class")
            model = _model(module_id, Model)
            return {"ok": True, "result": model.predict_one(body.features)}
        if module_id == "module_03_crop_recommendation":
            Model = getattr(mod, "CropRecommendationModel", None) or getattr(mod, "CropModel", None)
            if Model is None and hasattr(mod, "predict_one"):
                return {"ok": True, "result": mod.predict_one(body.features)}
            model = _model(module_id, Model)
            return {"ok": True, "result": model.predict_one(body.features)}
        if module_id == "module_04_fertilizer_recommendation":
            Model = getattr(mod, "FertilizerModel", None) or getattr(mod, "FertilizerRecommendationModel", None)
            model = _model(module_id, Model)
            return {"ok": True, "result": model.predict_one(body.features)}
        if module_id == "module_05_crop_yield":
            Model = getattr(mod, "YieldModel", None) or getattr(mod, "CropYieldModel", None)
            model = _model(module_id, Model)
            return {"ok": True, "result": model.predict_one(body.features)}
        if module_id == "module_06_pearl_millet_disease":
            Model = getattr(mod, "DiseaseModel", None) or getattr(mod, "PearlMilletDiseaseModel", None)
            model = _model(module_id, Model)
            if body.features:
                if hasattr(model, "predict_from_features"):
                    return {"ok": True, "result": model.predict_from_features(body.features)}
                return {"ok": True, "result": model.predict_one(body.features)}
            raise HTTPException(400, "Disease module expects an image upload or feature vector")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Inference failed: {exc}") from exc
    raise HTTPException(404, module_id)


# ---------------------------------------------------------------- Module 4: dose calculator
# The model names the fertilizer; module_04 .../src/dose.py turns it into kg for
# the field, when to apply it and a rough cost (rules in artifacts/dose_table.json).

class DoseBody(BaseModel):
    fertilizer: str
    crop: str
    area: float
    unit: str = "acre"
    soil_levels: dict[str, str | None] | None = None  # N, P, K as Low / Medium / High, from the fertilizer answer


_dose_mod = None


def _dose_module():
    global _dose_mod
    if _dose_mod is None:
        import importlib.util

        path = MODULE_DIRS["module_04_fertilizer_recommendation"] / "src" / "dose.py"
        spec = importlib.util.spec_from_file_location("vrps_m4_dose", path)
        _dose_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_dose_mod)
    return _dose_mod


@app.post("/api/fertilizer/dose")
def fertilizer_dose(body: DoseBody) -> dict:
    try:
        dose = _dose_module().calculate_dose(body.fertilizer, body.crop, body.area, body.unit, body.soil_levels)
        return {"ok": True, "dose": dose}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/infer/{module_id}/image")
async def infer_image(module_id: str, file: UploadFile = File(...)) -> dict:
    if module_id != "module_06_pearl_millet_disease":
        raise HTTPException(400, "Image upload is only for disease module")
    _ensure_path(module_id)
    mod = _import_infer(module_id)
    Model = getattr(mod, "DiseaseModel", None) or getattr(mod, "PearlMilletDiseaseModel", None)
    model = _model(module_id, Model)
    suffix = Path(file.filename or "leaf.jpg").suffix or ".jpg"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(await file.read())
        path = tmp.name
    try:
        result = model.predict_from_image(path)
        return {"ok": True, "result": result}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Image inference failed: {exc}") from exc
    finally:
        Path(path).unlink(missing_ok=True)


# ---------------------------------------------------------------- live inputs
# NPK from the USB serial port (Arduino auto-detected), Temperature/Humidity/Rainfall
# from Open-Meteo.
# These only pre-fill the form; every field stays editable by hand.

LIVE_FIELD_MAP = {
    # module -> {live key: form field name}
    "module_01_soil_fertility": {"N": "N", "P": "P", "K": "K"},
    # Soil moisture sensor only (no NPK, no weather). The browser fills all 9
    # lag features from /api/live/moisture, not just lag_0.
    "module_02_soil_moisture": {"Moisture": "lag_0"},
    # N, P, K of Module 3 are the fertilizer dose, not the soil's content, so the sensor does not fill them.
    "module_03_crop_recommendation": {
        "Temperature": "Temperature", "Humidity": "Humidity", "Rainfall": "Rainfall",
    },
    "module_04_fertilizer_recommendation": {
        "N": "Nitrogen", "P": "Phosphorous", "K": "Potassium",
        "Temperature": "Temperature", "Humidity": "Humidity",
    },
}
SEASON_MODULES = ["module_03_crop_recommendation"]  # these get the season's normal instead of the current weather


class SerialConnectBody(BaseModel):
    port: str = live.AUTO_PORT  # "auto" = find the Arduino by itself
    baud: int | None = None


@app.get("/api/live/config")
def live_config() -> dict:
    return {
        "field_map": LIVE_FIELD_MAP,
        "season_modules": SEASON_MODULES,
        "default_lat": live.DEFAULT_LAT,
        "default_lon": live.DEFAULT_LON,
        "default_baud": live.DEFAULT_BAUD,
        "auto_port": live.AUTO_PORT,
        "rain_days": live.RAIN_DAYS,
        "npk_unit": live.NPK_UNIT,
    }


@app.get("/api/live/serial/ports")
def live_serial_ports() -> list[dict]:
    return live.list_serial_ports()


@app.post("/api/live/serial/connect")
def live_serial_connect(body: SerialConnectBody) -> dict:
    live.serial_npk.connect(body.port.strip(), body.baud)
    return live.serial_npk.snapshot()


@app.post("/api/live/serial/disconnect")
def live_serial_disconnect() -> dict:
    live.serial_npk.disconnect()
    return live.serial_npk.snapshot()


@app.get("/api/live/npk")
def live_npk() -> dict:
    return live.serial_npk.snapshot()


@app.get("/api/live/moisture")
def live_moisture() -> dict:
    return live.serial_npk.moisture_snapshot()


@app.get("/api/live/weather")
def live_weather(lat: float | None = None, lon: float | None = None, force: bool = False) -> dict:
    try:
        return live.fetch_weather(lat, lon, force=force)
    except Exception as exc:  # noqa: BLE001 - offline, DNS, API down
        raise HTTPException(502, f"Weather API failed: {exc}") from exc


class VerifyBody(BaseModel):
    features: dict[str, Any]
    result: dict[str, Any]
    ai: bool = False  # True: also ask Gemini (costs a free-tier request)
    context: dict[str, Any] | None = None  # optional {state, district, season, soil_type}


@app.get("/api/crop/context-options")
def crop_context_options() -> dict:
    return context.context_options()


@app.get("/api/verify/status")
def verify_status() -> dict:
    return {"gemini_configured": verify.gemini_configured(), "gemini_model": verify.gemini_model()}


@app.post("/api/verify/module_03_crop_recommendation")
def verify_crop(body: VerifyBody) -> dict:
    crop = body.result.get("crop")
    if not crop:
        raise HTTPException(400, "result.crop is missing")
    try:
        check = verify.range_check(body.features, crop)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, f"Range check failed: {exc}") from exc
    out: dict[str, Any] = {"range_check": check}
    probs = body.result.get("probabilities") or {}
    fits = body.result.get("fits_published_range")
    if fits:  # looked-up values: choose only among the millets that are shown
        probs = {c: p for c, p in probs.items() if c in fits}
    cc = context.context_check(body.context, probs, model_pick=crop) if body.context else None
    if cc:
        out["context_check"] = cc
    if body.ai:
        out["ai"] = verify.ask_gemini(body.features, body.result, check, context_check=cc)
    return out


@app.post("/api/verify/module_04_fertilizer_recommendation")
def verify_fertilizer(body: VerifyBody) -> dict:
    """Gemini's second opinion on the fertilizer. Nothing is sent unless the user asks for it."""
    if not body.result.get("fertilizer") or not body.result.get("need_kg_per_ha"):
        raise HTTPException(400, "result.fertilizer or result.need_kg_per_ha is missing")
    return {"ai": verify.ask_gemini_fertilizer(body.features, body.result)} if body.ai else {}


class ReportBody(BaseModel):
    html: str = Field(max_length=1_000_000)


@app.post("/api/report/pdf")
def report_pdf(body: ReportBody) -> Response:
    try:
        return Response(report.html_to_pdf(body.html), media_type="application/pdf")
    except Exception as exc:  # noqa: BLE001  (the page then opens the print dialog)
        raise HTTPException(503, f"PDF not available: {exc}") from exc


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
