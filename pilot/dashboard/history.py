"""Prediction history: one SQLite file, one table, one row per prediction.

SQLite ships with Python, so no new dependency. The file lives in
pilot/dashboard/data/prediction_history.db and is never overwritten by uploads.
"""
from __future__ import annotations

import csv
import io
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

# set VRPS_HISTORY_DB to use another file (e.g. for testing)
DB_PATH = Path(os.environ.get("VRPS_HISTORY_DB") or Path(__file__).resolve().parent / "data" / "prediction_history.db")

# Column order used everywhere: database, history table and CSV exports.
COLUMNS = [
    "prediction_id", "timestamp_utc", "input_source", "batch_id", "area", "sensor_timestamp",
    "nitrogen", "phosphorus", "potassium",
    "soil_ph", "ph_source",
    "temperature_c", "humidity_pct", "weather_source",
    "rainfall_mm", "rainfall_source",
    "soil_fertility", "fertility_confidence",
    "recommended_crop", "crop_confidence",
    "data_status",
    # millet-focused recommendation (added 5 Dec 2026; appended so older databases migrate cleanly)
    "recommended_millet", "millet_suitability", "millet_top3", "millet_status",
    # MILLETIQ Uttar Pradesh reference matching (added 5 Dec 2026, appended for the same reason)
    "millet_match_score", "millet_npk_similarity", "millet_reference",
]


class History:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        with self._connect() as db:
            # no declared type: numbers stay numbers, text stays text
            cols = ", ".join(c if c != "prediction_id" else "prediction_id TEXT PRIMARY KEY" for c in COLUMNS)
            db.execute(f"CREATE TABLE IF NOT EXISTS predictions ({cols})")
            # migrate a database made before new columns were added: append them (old rows get NULL)
            have = {r[1] for r in db.execute("PRAGMA table_info(predictions)")}
            for c in COLUMNS:
                if c not in have:
                    db.execute(f"ALTER TABLE predictions ADD COLUMN {c}")

    @contextmanager
    def _connect(self):
        """Open, commit and always close the database."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add(self, record: dict) -> None:
        values = [record.get(c) for c in COLUMNS]
        with self.lock, self._connect() as db:
            db.execute(f"INSERT INTO predictions VALUES ({','.join('?' * len(COLUMNS))})", values)

    def rows(self, batch_id: str | None = None, limit: int | None = None, newest_first: bool = False) -> list[dict]:
        sql = "SELECT * FROM predictions"
        args: list = []
        if batch_id:
            sql += " WHERE batch_id = ?"
            args.append(batch_id)
        sql += " ORDER BY rowid " + ("DESC" if newest_first else "ASC")
        if limit:
            sql += " LIMIT ?"
            args.append(int(limit))
        with self.lock, self._connect() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def latest(self) -> dict | None:
        rows = self.rows(limit=1, newest_first=True)
        return rows[0] if rows else None

    def count(self) -> int:
        with self.lock, self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]

    def clear(self) -> int:
        with self.lock, self._connect() as db:
            n = db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
            db.execute("DELETE FROM predictions")
            return n


def to_csv(rows: list[dict]) -> str:
    """Turn prediction records into CSV text with a header row."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in COLUMNS})
    return buf.getvalue()
