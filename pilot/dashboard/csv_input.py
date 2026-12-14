"""Read an uploaded NPK CSV: find the columns, check every row, build readings.

Only the standard library csv module is used.
"""
from __future__ import annotations

import csv
import io
import re

from pipeline import check_npk

# normalised header name -> our field name
ALIASES = {
    "N": {"n", "nitrogen", "soiln", "nvalue"},
    "P": {"p", "phosphorus", "phosphorous", "soilp", "pvalue"},
    "K": {"k", "potassium", "soilk", "kvalue"},
    "ph": {"ph", "soilph"},
    "temperature": {"temperature", "temp", "airtemperature", "airtemp"},
    "humidity": {"humidity", "hum", "rh", "relativehumidity", "airhumidity"},
    "rainfall": {"rainfall", "rain", "precipitation"},
    # optional, for the millet recommendation
    "seasonal_rainfall": {"seasonalrainfall", "seasonrainfall", "annualrainfall", "growingseasonrainfall"},
    "soil_type": {"soiltype", "soil"},
    "sensor_timestamp": {"timestamp", "time", "datetime", "date", "datetimeutc"},
    "flag": {"qualityflag", "flag", "qf", "quality"},
    "area": {"area", "site", "location", "field", "plot"},
}
MAX_BYTES = 5 * 1024 * 1024


def normalise(header: str) -> str:
    """'Nitrogen (mg/kg)' -> 'nitrogen'; '\\ufeffArea' -> 'area'."""
    header = re.sub(r"[\(\[].*?[\)\]]", "", header.replace("﻿", ""))
    return re.sub(r"[^a-z0-9]", "", header.lower())


def detect_columns(headers: list[str]) -> dict[str, str]:
    """Map our field names to the CSV's own header names."""
    found: dict[str, str] = {}
    for h in headers:
        key = normalise(h)
        for field, names in ALIASES.items():
            if key in names and field not in found:
                found[field] = h
    return found


def decode(data: bytes) -> str:
    if not data or not data.strip():
        raise ValueError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is larger than 5 MB.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def read_csv(data: bytes) -> dict:
    """Parse and validate. Returns columns, valid readings and rejected rows.

    Raises ValueError for problems with the whole file (empty, malformed, no N/P/K).
    """
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel  # fall back to plain comma CSV
    try:
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error as exc:
        raise ValueError(f"The CSV is malformed: {exc}") from exc
    rows = [r for r in rows if any(cell.strip() for cell in r)]  # drop blank lines
    if not rows:
        raise ValueError("The file has no rows.")

    headers = [h.strip() for h in rows[0]]
    columns = detect_columns(headers)
    missing = [x for x in ("N", "P", "K") if x not in columns]
    if missing:
        raise ValueError(
            "Could not find column(s) for " + ", ".join(missing)
            + f". Found headers: {', '.join(headers)}. Use names like Nitrogen/N, Phosphorus/P, Potassium/K."
        )
    if len(rows) < 2:
        raise ValueError("The file has a header but no data rows.")

    index = {field: headers.index(name) for field, name in columns.items()}
    valid, rejected = [], []
    for line_no, row in enumerate(rows[1:], start=2):
        if len(row) != len(headers):
            rejected.append({"row": line_no, "values": ",".join(row)[:120],
                             "reason": f"has {len(row)} fields, header has {len(headers)}"})
            continue
        reading = {field: row[i].strip() for field, i in index.items()}
        reason = check_npk(reading)
        if reason:
            rejected.append({"row": line_no, "values": ",".join(row)[:120], "reason": reason})
        else:
            reading["row"] = line_no
            valid.append(reading)

    return {
        "headers": headers,
        "columns": columns,
        "total_rows": len(rows) - 1,
        "valid": valid,
        "rejected": rejected,
    }
