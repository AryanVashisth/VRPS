"""Crop health records: scans, crop profile, community reports, expert requests, sync outbox.

One SQLite file (data/crop_health.db, override with VRPS_HEALTH_DB) and a folder of
downscaled scan photos (data/disease_scans/). Both sit in data/, which git ignores, so
farmer photos and locations never reach the repository.

Privacy rules enforced HERE, not in the page:
  * a community report stores only a coarse grid cell (0.1 degree, roughly 11 km), never the
    farm's coordinates, and only when consent=True;
  * photos are re-encoded (EXIF, including GPS, is dropped) and shrunk to 640 px.
"""
from __future__ import annotations

import io
import json
import math
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("VRPS_HEALTH_DB") or HERE / "data" / "crop_health.db")
GRID_DEG = 0.1          # community grid cell size (about 11 km north-south)
CLUSTER_MIN = 3         # project setting: 3+ similar reports in a cell within the window = cluster
CLUSTER_DAYS = 14

_SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, field TEXT NOT NULL DEFAULT 'main',
  disease TEXT, status TEXT, confidence REAL, severity TEXT, symptom_share REAL, score INTEGER,
  stage TEXT, days_after_sowing INTEGER, result_json TEXT NOT NULL,
  treatment TEXT, follow_up TEXT, image TEXT
);
CREATE INDEX IF NOT EXISTS ix_scans_time ON scans(created_at);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, crop TEXT NOT NULL, disease TEXT NOT NULL,
  cell_lat REAL NOT NULL, cell_lon REAL NOT NULL, verification TEXT NOT NULL DEFAULT 'unverified',
  origin TEXT NOT NULL DEFAULT 'local', ai_confidence REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS consultations (
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
  scan_id TEXT, symptoms TEXT, details TEXT, ai_json TEXT, contact TEXT,
  expert_name TEXT, expert_diagnosis TEXT, expert_notes TEXT, answered_at TEXT, forwarded TEXT
);
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, kind TEXT NOT NULL,
  payload TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, sent_at TEXT
);
"""


def now_iso() -> str:
    # microseconds: two scans in the same second must still sort in the order they were taken
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def cell(lat: float, lon: float) -> tuple[float, float]:
    """Centre of the 0.1-degree cell holding the point. The exact point is never stored."""
    return (round(math.floor(lat / GRID_DEG) * GRID_DEG + GRID_DEG / 2, 2),
            round(math.floor(lon / GRID_DEG) * GRID_DEG + GRID_DEG / 2, 2))


def km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class HealthStore:
    def __init__(self, path: Path = DB_PATH, image_dir: Path | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.image_dir = Path(image_dir or self.path.parent / "disease_scans")
        self.image_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        with self._db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # ---------------------------------------------------------------- key/value (profile)
    def get(self, key: str, default: Any = None) -> Any:
        with self._db() as db:
            r = db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(r["v"]) if r else default

    def put(self, key: str, value: Any) -> None:
        with self.lock, self._db() as db:
            db.execute("INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                       (key, json.dumps(value)))

    # ---------------------------------------------------------------- images
    def save_image(self, data: bytes) -> str:
        """Re-encode (drops EXIF/GPS), shrink to 640 px, store under a random name."""
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((640, 640))
        name = f"{uuid.uuid4().hex}.jpg"
        im.save(self.image_dir / name, "JPEG", quality=85)
        return name

    def image_path(self, name: str) -> Path | None:
        p = self.image_dir / name
        return p if p.parent == self.image_dir and p.exists() else None

    # ---------------------------------------------------------------- scans
    def add_scan(self, rec: dict) -> str:
        sid = uuid.uuid4().hex
        with self.lock, self._db() as db:
            db.execute(
                "INSERT INTO scans(id, created_at, field, disease, status, confidence, severity, symptom_share, score,"
                " stage, days_after_sowing, result_json, treatment, follow_up, image)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, rec.get("created_at") or now_iso(), rec.get("field") or "main", rec.get("disease"),
                 rec.get("status"), rec.get("confidence"), rec.get("severity"), rec.get("symptom_share"),
                 rec.get("score"), rec.get("stage"), rec.get("days_after_sowing"),
                 json.dumps(rec.get("result") or {}), rec.get("treatment"), rec.get("follow_up"), rec.get("image")))
        return sid

    @staticmethod
    def _scan(r: sqlite3.Row, full: bool = False) -> dict:
        d = dict(r)
        res = json.loads(d.pop("result_json") or "{}")
        if full:
            d["result"] = res
        d["image_url"] = f"/api/health/scans/{d['id']}/image" if d.get("image") else None
        d.pop("image", None)
        return d

    def scans(self, field: str | None = None, limit: int = 200) -> list[dict]:
        q, args = "SELECT * FROM scans", []
        if field:
            q, args = q + " WHERE field=?", [field]
        with self._db() as db:
            rows = db.execute(q + " ORDER BY created_at DESC, rowid DESC LIMIT ?", (*args, limit)).fetchall()
        return [self._scan(r) for r in rows]

    def scan(self, sid: str) -> dict | None:
        with self._db() as db:
            r = db.execute("SELECT * FROM scans WHERE id=?", (sid,)).fetchone()
        return self._scan(r, full=True) if r else None

    def scan_image_name(self, sid: str) -> str | None:
        with self._db() as db:
            r = db.execute("SELECT image FROM scans WHERE id=?", (sid,)).fetchone()
        return r["image"] if r else None

    def update_scan(self, sid: str, treatment: str | None = None, follow_up: str | None = None,
                    stage: str | None = None) -> bool:
        sets, args = [], []
        for col, val in (("treatment", treatment), ("follow_up", follow_up), ("stage", stage)):
            if val is not None:
                sets.append(f"{col}=?")
                args.append(val[:2000])
        if not sets:
            return False
        with self.lock, self._db() as db:
            return db.execute(f"UPDATE scans SET {', '.join(sets)} WHERE id=?", (*args, sid)).rowcount > 0

    def delete_scan(self, sid: str) -> bool:
        name = self.scan_image_name(sid)
        with self.lock, self._db() as db:
            ok = db.execute("DELETE FROM scans WHERE id=?", (sid,)).rowcount > 0
        if ok and name and (p := self.image_path(name)):
            p.unlink(missing_ok=True)
        return ok

    def score_series(self, field: str = "main") -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT created_at, score, disease, severity, id FROM scans WHERE field=? AND status='ok'"
                              " ORDER BY created_at, rowid", (field,)).fetchall()
        return [{"time": r["created_at"], "score": r["score"], "disease": r["disease"],
                 "severity": r["severity"], "id": r["id"]} for r in rows]

    # ---------------------------------------------------------------- community reports
    def add_report(self, crop: str, disease: str, lat: float, lon: float, consent: bool,
                   ai_confidence: float | None = None, note: str | None = None, origin: str = "local",
                   created_at: str | None = None, rid: str | None = None, verification: str = "unverified") -> dict:
        if not consent:
            raise PermissionError("A report is stored only with the farmer's consent.")
        clat, clon = cell(lat, lon)
        rid = rid or uuid.uuid4().hex
        with self.lock, self._db() as db:
            db.execute("INSERT OR IGNORE INTO reports(id, created_at, crop, disease, cell_lat, cell_lon, verification,"
                       " origin, ai_confidence, note) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (rid, created_at or now_iso(), crop[:60], disease[:80], clat, clon, verification, origin,
                        ai_confidence, (note or "")[:300]))
        return {"id": rid, "cell_lat": clat, "cell_lon": clon}

    def reports(self, days: int = 60) -> list[dict]:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._db() as db:
            rows = db.execute("SELECT * FROM reports WHERE created_at>=? ORDER BY created_at DESC", (since,)).fetchall()
        return [dict(r) for r in rows]

    def set_verification(self, rid: str, status: str) -> bool:
        if status not in ("unverified", "expert_verified", "rejected"):
            raise ValueError("status must be unverified, expert_verified or rejected")
        with self.lock, self._db() as db:
            return db.execute("UPDATE reports SET verification=? WHERE id=?", (status, rid)).rowcount > 0

    def clusters(self, near: tuple[float, float] | None, crop: str | None = None, radius_km: float = 50,
                 days: int = CLUSTER_DAYS) -> dict:
        reps = [r for r in self.reports(days) if r["verification"] != "rejected" and (not crop or r["crop"] == crop)]
        groups: dict[tuple, list] = {}
        for r in reps:
            groups.setdefault((r["cell_lat"], r["cell_lon"], r["disease"]), []).append(r)
        cells = []
        for (la, lo, dis), rs in groups.items():
            dist = round(km(near[0], near[1], la, lo), 1) if near else None
            verified = sum(1 for r in rs if r["verification"] == "expert_verified")
            cells.append({"cell_lat": la, "cell_lon": lo, "disease": dis, "reports": len(rs), "verified": verified,
                          "first": min(r["created_at"] for r in rs), "last": max(r["created_at"] for r in rs),
                          "distance_km": dist, "cluster": len(rs) >= CLUSTER_MIN,
                          "label": ("verified cluster" if verified and len(rs) >= CLUSTER_MIN else
                                    "cluster of unverified reports" if len(rs) >= CLUSTER_MIN else "single reports")})
        cells.sort(key=lambda c: (c["distance_km"] if c["distance_km"] is not None else 1e9))
        alerts = [c for c in cells if c["cluster"] and (c["distance_km"] is None or c["distance_km"] <= radius_km)]
        return {"cells": cells, "alerts": alerts, "radius_km": radius_km, "days": days,
                "rule_en": f"A cluster is {CLUSTER_MIN} or more reports of the same disease in one ~11 km grid cell "
                           f"within {days} days (project setting). Unverified reports are never called an outbreak."}

    # ---------------------------------------------------------------- expert consultations
    def add_consultation(self, rec: dict) -> str:
        cid = uuid.uuid4().hex
        with self.lock, self._db() as db:
            db.execute("INSERT INTO consultations(id, created_at, scan_id, symptoms, details, ai_json, contact)"
                       " VALUES(?,?,?,?,?,?,?)",
                       (cid, now_iso(), rec.get("scan_id"), json.dumps(rec.get("symptoms") or []),
                        (rec.get("details") or "")[:2000], json.dumps(rec.get("ai") or {}), (rec.get("contact") or "")[:200]))
        return cid

    def consultations(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM consultations ORDER BY created_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["symptoms"] = json.loads(d["symptoms"] or "[]")
            d["ai"] = json.loads(d.pop("ai_json") or "{}")
            out.append(d)
        return out

    def answer_consultation(self, cid: str, expert_name: str, diagnosis: str, notes: str = "") -> bool:
        with self.lock, self._db() as db:
            return db.execute("UPDATE consultations SET status='answered', expert_name=?, expert_diagnosis=?,"
                              " expert_notes=?, answered_at=? WHERE id=?",
                              (expert_name[:100], diagnosis[:200], notes[:2000], now_iso(), cid)).rowcount > 0

    def mark_forwarded(self, cid: str, how: str) -> None:
        with self.lock, self._db() as db:
            db.execute("UPDATE consultations SET forwarded=? WHERE id=?", (how, cid))

    # ---------------------------------------------------------------- outbox (sync when online)
    def enqueue(self, kind: str, payload: dict) -> None:
        with self.lock, self._db() as db:
            db.execute("INSERT INTO outbox(created_at, kind, payload) VALUES(?,?,?)", (now_iso(), kind, json.dumps(payload)))

    def pending(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM outbox WHERE sent_at IS NULL ORDER BY id").fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    def mark_sent(self, oid: int, error: str | None = None) -> None:
        with self.lock, self._db() as db:
            if error:
                db.execute("UPDATE outbox SET attempts=attempts+1, last_error=? WHERE id=?", (error[:300], oid))
            else:
                db.execute("UPDATE outbox SET attempts=attempts+1, sent_at=?, last_error=NULL WHERE id=?", (now_iso(), oid))
