"""HTTP routes for the NPK Automation page (CSV upload, Arduino, history, export).

All routes live under /api/auto. app.py adds them with one include_router line.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from arduino import ArduinoReader
from csv_input import read_csv
from history import History, to_csv
from pipeline import DEFAULT_PH, Pipeline
from weather import Weather

log = logging.getLogger("vrps.auto")


class ModeBody(BaseModel):
    mode: str  # "csv" or "arduino"


class BatchBody(BaseModel):
    batch_id: str


class ClearBody(BaseModel):
    confirm: str


class LocationBody(BaseModel):
    lat: float
    lon: float
    name: str = ""


def _csv_download(text: str, name: str) -> Response:
    return Response(text, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def build_router(predict, history: History | None = None, weather: Weather | None = None,
                 reader: ArduinoReader | None = None, on_line=None) -> APIRouter:
    history = history or History()
    weather = weather or Weather()
    pipeline = Pipeline(predict, history, weather)
    reader = reader or ArduinoReader(pipeline, on_line=on_line)
    st = {"mode": "csv", "uploads": {}, "batch": None}  # uploads: batch_id -> parsed CSV
    r = APIRouter(prefix="/api/auto")
    r.state = st          # exposed for tests
    r.pipeline = pipeline
    r.reader = reader

    @r.get("/status")
    def status() -> dict:
        return {
            "mode": st["mode"],
            "arduino": reader.status(),
            "weather": weather.current(),
            "default_ph": DEFAULT_PH,
            "latest_reading": pipeline.latest_reading,
            "latest_prediction": history.latest(),
            "batch": st["batch"],
            "history_count": history.count(),
        }

    @r.post("/mode")
    def set_mode(body: ModeBody) -> dict:
        if body.mode not in ("csv", "arduino"):
            raise HTTPException(400, "mode must be 'csv' or 'arduino'")
        st["mode"] = body.mode
        if body.mode == "arduino":
            reader.start()
        else:
            reader.stop()
        return {"ok": True, "mode": st["mode"]}

    @r.post("/weather/location")
    def set_location(body: LocationBody) -> dict:
        try:
            weather.set_location(body.lat, body.lon, body.name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        weather.refresh(force=True)
        return weather.current()

    @r.post("/weather/refresh")
    def refresh_weather() -> dict:
        weather.refresh(force=True)
        return weather.current()

    # ---- CSV upload: step 1 preview, step 2 process ----------------------
    @r.post("/csv/upload")
    async def upload(file: UploadFile = File(...)) -> dict:
        data = await file.read()
        try:
            parsed = read_csv(data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        batch_id = datetime.now(timezone.utc).strftime("B%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        st["uploads"] = {batch_id: {**parsed, "filename": file.filename}}  # keep only the newest upload
        return {
            "batch_id": batch_id, "filename": file.filename,
            "columns": parsed["columns"], "headers": parsed["headers"],
            "total_rows": parsed["total_rows"], "valid_rows": len(parsed["valid"]),
            "rejected": parsed["rejected"][:50], "rejected_count": len(parsed["rejected"]),
            "preview": parsed["valid"][:10],
        }

    @r.post("/csv/process")
    def process(body: BatchBody) -> dict:
        parsed = st["uploads"].get(body.batch_id)
        if parsed is None:
            raise HTTPException(404, "Upload not found. Please upload the file again.")
        wx = weather.current()  # one weather reading for the whole batch
        done, failed = [], list(parsed["rejected"])
        for reading in parsed["valid"]:
            try:
                done.append(pipeline.process(reading, "CSV Upload", batch_id=body.batch_id, weather=wx))
            except ValueError as exc:
                failed.append({"row": reading.get("row"), "values": "", "reason": str(exc)})
        st["uploads"].pop(body.batch_id, None)
        summary = {
            "batch_id": body.batch_id, "filename": parsed["filename"],
            "rows_uploaded": parsed["total_rows"], "rows_processed": len(done),
            "rows_invalid": len(failed),
            "predictions_generated": sum(1 for d in done if d["soil_fertility"] or d["recommended_crop"]),
            "crop_skipped": sum(1 for d in done if not d["recommended_crop"]),
            "weather_available": wx["available"],
        }
        st["batch"] = summary
        log.info("CSV batch processed: %s", summary)
        return {"summary": summary, "results": done[:200], "rejected": failed[:50]}

    # ---- history and export --------------------------------------------
    @r.get("/history")
    def get_history(limit: int = 200) -> dict:
        return {"count": history.count(), "rows": history.rows(limit=limit, newest_first=True)}

    @r.get("/export/latest.csv")
    def export_latest() -> Response:
        latest = history.latest()
        if not latest:
            raise HTTPException(404, "No predictions yet")
        return _csv_download(to_csv([latest]), f"vrps_latest_prediction_{latest['prediction_id']}.csv")

    @r.get("/export/batch.csv")
    def export_batch(batch_id: str | None = None) -> Response:
        batch_id = batch_id or (st["batch"] or {}).get("batch_id")
        rows = history.rows(batch_id=batch_id) if batch_id else []
        if not rows:
            raise HTTPException(404, "No processed CSV batch yet")
        return _csv_download(to_csv(rows), f"vrps_batch_{batch_id}.csv")

    @r.get("/export/history.csv")
    def export_history() -> Response:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return _csv_download(to_csv(history.rows()), f"vrps_prediction_history_{stamp}.csv")

    @r.post("/history/clear")
    def clear_history(body: ClearBody) -> dict:
        if body.confirm != "DELETE":
            raise HTTPException(400, "Type DELETE to confirm")
        removed = history.clear()
        log.warning("prediction history cleared (%s rows)", removed)
        st["batch"] = None
        return {"ok": True, "removed": removed}

    return r
