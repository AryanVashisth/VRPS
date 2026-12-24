"""Download district-level millet Area / Production / Yield from the DES crop APY portal (Govt. of India).

Run: python -m src.fetch_des_millets            (all states, all four millets, 1997-98 .. latest)

Source: https://data.desagri.gov.in/website/crops-apy-report-web (Directorate of Economics & Statistics,
Ministry of Agriculture & Farmers Welfare). The page posts its filter form to
/report/crop/horizontal_crop_vertical_year and returns an HTML table; this script does the same per state
and crop, with every season, and parses the table.

Crops (DES codes): 3 Jowar (sorghum), 4 Bajra (pearl millet), 6 Ragi (finger millet), 9 Small millets.
Output: data/raw/des_millets_district.csv with
  State, District, Crop, Season, Crop_Year (start year of the agri year, e.g. 2022 for 2022-23),
  Area_ha, Production_t, Yield_t_ha (as published).
"""
from __future__ import annotations

import re
import ssl
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/des_millets_district.csv"
PAGE = "https://data.desagri.gov.in/website/crops-apy-report-web"
POST = "https://data.desagri.gov.in/report/crop/horizontal_crop_vertical_year"
CROPS = {3: "Jowar", 4: "Bajra", 6: "Ragi", 9: "Small millets"}
START, END = 1997, 2030  # END is clipped by the portal to its latest year
UA = "vrps-pilot-yield-module"


def _ctx() -> ssl.SSLContext:
    # The portal's certificate chains to a new Let's Encrypt root that certifi may not have yet; the OS store does.
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        pass
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class _Table(HTMLParser):
    """Collect <tr> rows as lists of (text, colspan, rowspan)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, int, int]]] = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = ""
            self._cs = int(a.get("colspan") or 1)
            self._rs = int(a.get("rowspan") or 1)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append((" ".join(self._cell.split()), self._cs, self._rs))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell += data


def _num(s: str) -> float | None:
    s = s.replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _strip_index(s: str) -> str:
    return re.sub(r"^\d+\.\s*", "", s).strip()


def parse(html: str, crop: str) -> list[dict]:
    t = _Table()
    t.feed(html)
    rows = t.rows
    # Header: row with 'State', then a row of seasons (colspan 3 each), then A/P/Y labels.
    try:
        h = next(i for i, r in enumerate(rows) if r and r[0][0] == "State")
    except StopIteration:
        return []
    seasons = [c[0] for c in rows[h + 1]]
    out = []
    state = district = None
    state_left = dist_left = 0
    for r in rows[h + 3:]:
        cells = list(r)
        if not cells:
            continue
        if state_left == 0:
            state, _, state_left = cells.pop(0)
            state = _strip_index(state)
        if dist_left == 0:
            if not cells:
                continue
            district, _, dist_left = cells.pop(0)
            district = _strip_index(district)
        state_left -= 1
        dist_left -= 1
        if not cells:
            continue
        year = cells.pop(0)[0]
        m = re.match(r"(\d{4})", year)
        if not m:
            continue
        vals = [c[0] for c in cells]
        for k, season in enumerate(seasons):
            a, p, y = (vals[3 * k: 3 * k + 3] + [""] * 3)[:3]
            a, p, y = _num(a), _num(p), _num(y)
            if a is None and p is None:
                continue
            out.append({"State": state, "District": district, "Crop": crop, "Season": season,
                        "Crop_Year": int(m.group(1)), "Area_ha": a, "Production_t": p, "Yield_t_ha": y})
    return out


def main() -> None:
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar),
                                         urllib.request.HTTPSHandler(context=_ctx()))
    opener.addheaders = [("User-Agent", UA)]
    page = opener.open(PAGE, timeout=60).read().decode("utf-8", "replace")
    token = re.search(r'name="_token" value="([^"]+)"', page).group(1)
    sel = page[page.index('id="fltrstates"'):]
    sel = sel[: sel.index("</select>")]
    states = {int(v): n.strip() for v, n in re.findall(r'<option value="(\d+)"\s*>([^<]+)', sel)}
    years = [int(y) for y in re.findall(r'<option value="((?:19|20)\d\d)"', page)]
    end = min(END, max(years))
    rows: list[dict] = []
    for sc, sname in sorted(states.items(), key=lambda x: x[1]):
        for cc, cname in CROPS.items():
            form = [("reportformat", "horizontal_crop_vertical_year"), ("fltrstates[]", str(sc)),
                    ("fltrdistricts[]", "all"), ("fltrcrops[]", str(cc)), ("fltrseason[]", ""),
                    ("fltrstartyear", str(START)), ("fltrendyear", str(end)),
                    ("fltrrptformat", "scrview"), ("_token", token)]
            req = urllib.request.Request(POST, data=urllib.parse.urlencode(form).encode(),
                                         headers={"Referer": PAGE, "X-Requested-With": "XMLHttpRequest"})
            for attempt in range(3):
                try:
                    html = opener.open(req, timeout=180).read().decode("utf-8", "replace")
                    break
                except Exception as e:  # noqa: BLE001 - retry on any network error
                    print(f"  retry {sname} {cname}: {e}")
                    time.sleep(5)
            else:
                continue
            got = parse(html, cname)
            rows += got
            print(f"{sname:35s} {cname:14s} {len(got):5d} rows")
            time.sleep(0.4)
    df = pd.DataFrame(rows).drop_duplicates()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"wrote {OUT} ({len(df)} rows, years {df.Crop_Year.min()}-{df.Crop_Year.max()})")


if __name__ == "__main__":
    main()
