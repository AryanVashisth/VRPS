"""One-off: fill the MILLETIQ millet fields for history rows saved before MILLETIQ existed.

The millet is recomputed from each row's own STORED inputs (N, P, K, pH, temperature, humidity,
rainfall); nothing is invented. recommended_crop / crop_confidence are set to the millet and its
match score / 100, exactly like new rows. millet_status says the row was recomputed. Rows that
already have a millet are left alone. Back up data/prediction_history.db before running.

    python3 backfill_milletiq.py            # show what would change
    python3 backfill_milletiq.py --apply    # write it
    python3 backfill_milletiq.py --recompute --apply   # also redo rows this script filled before
                                                       # (e.g. after changing comparison_mode)
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pipeline import millet_fields  # noqa: E402

sys.path.insert(0, str(HERE.parent / "module_03_crop_recommendation"))
from src.milletiq import recommend  # noqa: E402

DB = HERE / "data" / "prediction_history.db"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--recompute", action="store_true", help="also redo rows previously filled by this script")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    where = "recommended_millet IS NULL OR recommended_millet = ''"
    if args.recompute:
        where += " OR millet_status LIKE '%recomputed with MILLETIQ%'"
    rows = db.execute(f"SELECT * FROM predictions WHERE {where}").fetchall()
    from src.milletiq import MilletIQ
    mode = MilletIQ().mode
    note = f"recomputed with MILLETIQ ({mode} mg/kg comparison) on {date.today().isoformat()} from the stored inputs"
    changes = []
    for r in rows:
        if r["nitrogen"] is None or r["temperature_c"] is None:
            continue  # inputs incomplete: leave the row as it was
        m = recommend({"N": r["nitrogen"], "P": r["phosphorus"], "K": r["potassium"], "pH": r["soil_ph"],
                       "Temperature": r["temperature_c"], "Humidity": r["humidity_pct"]})
        f = millet_fields(m)
        if m.get("ok"):
            f["recommended_crop"] = m["recommended_name"]
            f["crop_confidence"] = round(m["match_score"] / 100, 4)
        else:
            f["recommended_crop"], f["crop_confidence"] = None, None
        f["millet_status"] = f"{f.get('millet_status')}; {note}"
        changes.append((r["prediction_id"], r["timestamp_utc"], r["recommended_crop"], f))

    for pid, ts, old, f in changes:
        print(f"{ts}  {old!s:>12} -> {f['recommended_crop']}  (match {f.get('millet_match_score')})")
    if args.apply and changes:
        with db:
            for pid, _, _, f in changes:
                cols = ", ".join(f"{k} = ?" for k in f)
                db.execute(f"UPDATE predictions SET {cols} WHERE prediction_id = ?", [*f.values(), pid])
    print(f"{len(changes)} row(s) {'updated' if args.apply else 'would be updated (run with --apply)'}")


if __name__ == "__main__":
    main()
