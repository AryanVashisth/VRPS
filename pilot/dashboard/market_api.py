"""Mandi & Market Rates, government schemes banner and the disease "farmer card" data.

Mounted by app.py. Nothing here touches the ML modules.

Live data:
  Mandi prices come from the Agmarknet datasets published by the Ministry of Agriculture on
  data.gov.in (the official open-data API):
    - today:      "Current Daily Price of Various Commodities from Various Markets (Mandi)"
    - past dates: "Variety-wise Daily Market Prices Data of Commodity"
  Set DATA_GOV_IN_API_KEY to your own free key from data.gov.in (My Account > API key).
  Without it the public sample key is used, which returns 10 rows per call; the server then
  pages through the results (up to MAX_ROWS rows).

Fixed reference figures (reference/*.json, each with its source and the date it was checked):
  MSP, fertilizer MRP, seed sources, the schemes list and the disease care card.
  If a live source fails, the answer says so; no price is ever filled in or guessed.
"""
from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter

log = logging.getLogger("vrps.market")
REF = Path(__file__).resolve().parent / "reference"
API = "https://api.data.gov.in/resource/"
TODAY_RES = "9ef84268-d588-465a-a308-a864a43d0070"
HIST_RES = "35985678-0d79-46b4-9ed6-6f13308a1d24"
SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"  # data.gov.in public sample key
MAX_ROWS = 300
CACHE_TTL = 20 * 60
SOURCE = {"name": "Agmarknet, Ministry of Agriculture & Farmers Welfare (via data.gov.in)",
          "url": "https://www.data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi"}


def _ssl_ctx() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _get_json(url: str, timeout: float = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "VRPS-dashboard/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as resp:
        return json.loads(resp.read())


def _ref(name: str) -> dict:
    return json.loads((REF / name).read_text(encoding="utf-8"))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _norm(rec: dict) -> dict:
    """Both datasets -> one shape (the past-date dataset capitalises its field names)."""
    g = {k.lower(): v for k, v in rec.items()}
    return {"state": g.get("state"), "district": g.get("district"), "market": (g.get("market") or "").strip(),
            "commodity": g.get("commodity"), "variety": g.get("variety"), "grade": g.get("grade"),
            "arrival_date": g.get("arrival_date"), "min_price": _num(g.get("min_price")),
            "max_price": _num(g.get("max_price")), "modal_price": _num(g.get("modal_price"))}


class Mandi:
    def __init__(self, fetch=_get_json):
        self.fetch = fetch
        self.cache: dict = {}
        self.lock = threading.Lock()

    @staticmethod
    def key() -> tuple[str, bool]:
        k = os.environ.get("DATA_GOV_IN_API_KEY", "").strip()
        return (k, True) if k else (SAMPLE_KEY, False)

    def prices(self, commodity: str, state: str = "", district: str = "", day: str = "") -> dict:
        today = date.today()
        try:
            d = date.fromisoformat(day) if day else today
        except ValueError:
            return {"ok": False, "reason": "Date must be YYYY-MM-DD."}
        if d > today:
            return {"ok": False, "reason": "Prices are not available for a future date."}
        ck = (commodity, state, district, d.isoformat())
        with self.lock:
            hit = self.cache.get(ck)
            if hit and time.time() - hit[0] < CACHE_TTL:
                return hit[1]
        api_key, own = self.key()
        if d == today:
            res, filters = TODAY_RES, {"state.keyword": state, "district": district, "commodity": commodity}
        else:
            res, filters = HIST_RES, {"State": state, "District": district, "Commodity": commodity,
                                      "Arrival_Date": d.strftime("%d/%m/%Y")}
        q = {"api-key": api_key, "format": "json", "limit": 1000 if own else 10}
        q.update({f"filters[{k}]": v for k, v in filters.items() if v})
        base = f"{API}{res}?{urllib.parse.urlencode(q)}"
        try:
            first = self.fetch(f"{base}&offset=0")
            if str(first.get("status", "ok")).lower() == "error" or "records" not in first:
                raise RuntimeError(first.get("message") or "unexpected reply")
            rows = list(first.get("records") or [])
            total = int(first.get("total") or len(rows))
            step = max(len(rows), 1)
            offsets = list(range(step, min(total, MAX_ROWS), step))
            if offsets:
                with ThreadPoolExecutor(max_workers=6) as ex:
                    for page in ex.map(lambda o: self.fetch(f"{base}&offset={o}"), offsets):
                        rows.extend(page.get("records") or [])
        except Exception as exc:  # noqa: BLE001
            log.warning("mandi fetch failed: %s", exc)
            return {"ok": False, "reason": f"Live mandi data is unavailable right now ({exc}). No prices are shown.",
                    "source": SOURCE}
        recs = [r for r in (_norm(x) for x in rows) if r["modal_price"] is not None]
        recs.sort(key=lambda r: -r["modal_price"])
        modal = [r["modal_price"] for r in recs]
        out = {
            "ok": True, "commodity": commodity, "state": state or None, "district": district or None,
            "date": d.isoformat(), "records": recs, "total_available": total, "shown": len(recs),
            "truncated": total > len(recs),
            "summary": ({"markets": len({(r["district"], r["market"]) for r in recs}), "highest": max(modal),
                         "lowest": min(modal), "average": round(sum(modal) / len(modal), 2)} if modal else None),
            "msp": msp_for(commodity), "source": SOURCE, "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "own_api_key": own,
        }
        with self.lock:
            self.cache[ck] = (time.time(), out)
            if len(self.cache) > 200:
                self.cache.pop(next(iter(self.cache)))
        return out


def msp_for(commodity: str) -> dict | None:
    m = _ref("market.json")["msp"]
    for s in m["seasons"]:
        if commodity in s["prices"]:
            return {"price": s["prices"][commodity], "unit": m["unit"], "season_en": s["season_en"],
                    "season_hi": s["season_hi"], "source": s["source"], "url": s["url"]}
    return None


def _links(platforms: dict, search: str) -> list[dict]:
    return [{"platform": p, "url": base + urllib.parse.quote_plus(search)} for p, base in platforms.items()]


def active_schemes(data: dict, today: date | None = None) -> list[dict]:
    """Drop anything whose end date has passed or that lacks an official https link."""
    today = today or date.today()
    out = []
    for s in data.get("schemes", []):
        end = s.get("ends_on")
        if end:
            try:
                if date.fromisoformat(end) < today:
                    continue
            except ValueError:
                continue
        if not str(s.get("url", "")).startswith("https://") or s.get("status") == "closed":
            continue
        out.append(s)
    return out


def build_router(fetch=_get_json) -> APIRouter:
    r = APIRouter()
    mandi = Mandi(fetch)
    r.mandi = mandi

    @r.get("/api/schemes")
    def schemes() -> dict:
        data, origin = None, "reference/schemes.json"
        feed = os.environ.get("VRPS_SCHEMES_URL")
        if feed:
            try:
                data, origin = fetch(feed), feed
            except Exception as exc:  # noqa: BLE001
                log.warning("schemes feed failed, using the local list: %s", exc)
        data = data or _ref("schemes.json")
        return {"ok": True, "verified_on": data.get("verified_on"), "origin": origin,
                "schemes": active_schemes(data)}

    @r.get("/api/disease/care")
    def disease_care() -> dict:
        care = _ref("disease_care.json")
        for p in care["products"].values():
            p["links"] = _links(care["platforms"], p["search"])
        return care

    @r.get("/api/market/reference")
    def reference() -> dict:
        m = _ref("market.json")
        for row in m["fertilizer"]["rows"]:
            row["links"] = _links(m["platforms"], row["search"])
        for c in m["seeds"]["crops"]:
            c["links"] = _links(m["platforms"], c["search"])
        return {"ok": True, "checked_on": m["checked_on"], "commodities": m["commodities"], "states": m["states"],
                "msp": m["msp"], "fertilizer": m["fertilizer"], "seeds": m["seeds"], "today": date.today().isoformat()}

    @r.get("/api/market/mandi")
    def mandi_prices(commodity: str, state: str = "", district: str = "", date: str = "") -> dict:  # noqa: A002
        return mandi.prices(commodity.strip(), state.strip(), district.strip(), date.strip())

    return r
