"""Mandi & Market Rates, schemes banner and disease care card (market_api.py).

Run from pilot/dashboard:
    .venv/bin/python -m unittest tests.test_market -v

The data.gov.in API is replaced by a fake, so this needs no internet.
"""
from __future__ import annotations

import sys
import unittest
import urllib.parse
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import market_api  # noqa: E402

ROWS = [
    {"state": "Uttar Pradesh", "district": "Gorakhpur", "market": "Gorakhpur APMC", "commodity": "Wheat",
     "variety": "Dara", "grade": "FAQ", "arrival_date": "24/12/2026", "min_price": 2500, "max_price": 2600, "modal_price": 2550},
    {"state": "Uttar Pradesh", "district": "Agra", "market": "Agra APMC", "commodity": "Wheat",
     "variety": "Dara", "grade": "FAQ", "arrival_date": "24/12/2026", "min_price": 2700, "max_price": 2800, "modal_price": 2750},
    {"state": "Uttar Pradesh", "district": "Agra", "market": "Achnera APMC", "commodity": "Wheat",
     "variety": "Other", "grade": "FAQ", "arrival_date": "24/12/2026", "min_price": 2400, "max_price": 2450, "modal_price": "NA"},
]


class FakeAPI:
    def __init__(self, rows=ROWS, fail=False):
        self.rows, self.fail, self.calls = rows, fail, []

    def __call__(self, url, timeout=20):
        self.calls.append(url)
        if self.fail:
            raise OSError("network down")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        off, lim = int(q.get("offset", 0)), int(q.get("limit", 10))
        return {"status": "ok", "total": len(self.rows), "records": self.rows[off:off + lim]}


def client(fake):
    app = FastAPI()
    app.include_router(market_api.build_router(fetch=fake))
    return TestClient(app)


class MandiTests(unittest.TestCase):
    def test_live_prices_sorted_with_summary_and_msp(self):
        fake = FakeAPI()
        d = client(fake).get("/api/market/mandi", params={"commodity": "Wheat", "state": "Uttar Pradesh"}).json()
        self.assertTrue(d["ok"])
        self.assertEqual([r["market"] for r in d["records"]], ["Agra APMC", "Gorakhpur APMC"])  # NA price dropped
        self.assertEqual(d["summary"]["highest"], 2750)
        self.assertEqual(d["msp"]["price"], 2610)
        self.assertIn("9ef84268", fake.calls[0])                       # today -> current-day dataset
        self.assertIn("filters%5Bstate.keyword%5D=Uttar+Pradesh", fake.calls[0])

    def test_past_date_uses_history_dataset(self):
        fake = FakeAPI()
        client(fake).get("/api/market/mandi", params={"commodity": "Wheat", "date": "2026-12-20"})
        self.assertIn("35985678", fake.calls[0])
        self.assertIn("20%2F12%2F2026", fake.calls[0])

    def test_failure_returns_no_prices(self):
        d = client(FakeAPI(fail=True)).get("/api/market/mandi", params={"commodity": "Wheat"}).json()
        self.assertFalse(d["ok"])
        self.assertNotIn("records", d)

    def test_future_date_refused(self):
        d = client(FakeAPI()).get("/api/market/mandi", params={"commodity": "Wheat", "date": "2999-01-01"}).json()
        self.assertFalse(d["ok"])

    def test_pages_through_sample_key_limit(self):
        rows = [dict(ROWS[0], market=f"M{i}", modal_price=2000 + i) for i in range(25)]
        fake = FakeAPI(rows)
        d = client(fake).get("/api/market/mandi", params={"commodity": "Bajra(Pearl Millet/Cumbu)"}).json()
        self.assertEqual(d["shown"], 25)
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual(d["msp"]["price"], 2900)


class ReferenceTests(unittest.TestCase):
    def test_schemes_hide_expired_and_non_official(self):
        data = {"schemes": [
            {"id": "a", "url": "https://pmkisan.gov.in/", "status": "active"},
            {"id": "b", "url": "https://pmkisan.gov.in/", "ends_on": "2020-01-01"},
            {"id": "c", "url": "http://example.com/"},
            {"id": "d", "url": "https://x.gov.in/", "status": "closed"},
        ]}
        self.assertEqual([s["id"] for s in market_api.active_schemes(data, date(2026, 12, 24))], ["a"])

    def test_schemes_endpoint(self):
        d = client(FakeAPI()).get("/api/schemes").json()
        self.assertTrue(d["schemes"])
        for s in d["schemes"]:
            self.assertTrue(s["url"].startswith("https://"))
            self.assertTrue(s["name_en"] and s["name_hi"] and s["desc_en"] and s["desc_hi"])

    def test_disease_care_covers_every_model_class(self):
        care = client(FakeAPI()).get("/api/disease/care").json()
        for cls in ("Healthy", "Rust", "Blast", "Downy mildew"):
            c = care["diseases"][cls]
            self.assertIn("curable", c)
            for pid in c["products"]:
                links = care["products"][pid]["links"]
                self.assertTrue(all(l["url"].startswith(("https://www.amazon.in/", "https://www.flipkart.com/")) for l in links))
        self.assertFalse(care["diseases"]["Downy mildew"]["curable"])

    def test_reference_never_invents_seed_prices(self):
        ref = client(FakeAPI()).get("/api/market/reference").json()
        self.assertNotIn("price", ref["seeds"]["crops"][0])
        self.assertTrue(all(r["links"] for r in ref["fertilizer"]["rows"]))


if __name__ == "__main__":
    unittest.main()
