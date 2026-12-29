"""Report PDF endpoint of the dashboard."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboard"))
import app  # noqa: E402
import report  # noqa: E402

client = TestClient(app.app)


def test_pdf_download():
    if not report.find_browser():
        pytest.skip("no Chrome or Edge")
    r = client.post("/api/report/pdf", json={"html": "<h1>खेत रिपोर्ट</h1>"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-") and len(r.content) > 2000


def test_no_browser_gives_503_so_the_page_can_print_instead(monkeypatch):
    monkeypatch.setattr(report, "find_browser", lambda: None)
    assert client.post("/api/report/pdf", json={"html": "x"}).status_code == 503


def test_modules_carry_their_measured_accuracy():
    acc = {m["id"][:9]: m["accuracy_pct"] for m in client.get("/api/modules").json()}
    assert all(0 < v <= 100 for v in acc.values()) and len(acc) == 6
