"""The dashboard as a user meets it: a real server process over HTTP, and the real page in headless Chrome, in both languages."""
import http.client, json, re, socket, statistics, struct, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
import psutil, pymupdf
from common import *
from cdp import Page
sys.path.insert(0, str(PILOT / "dashboard"))
import report

s = Suite("live_server", "Integration")
A, U, P = "Live server", "User interface", "Performance"
SHOT = OUT / "results" / "screenshots"; SHOT.mkdir(parents=True, exist_ok=True)
CROP, FERT = "module_03_crop_recommendation", "module_04_fertilizer_recommendation"
loc = {p["district"]: p for p in json.loads((EVID / "locations.json").read_text(encoding="utf-8"))["places"]}
J = {"N": 0, "P": 0, "K": 0, "npk_unit": "kg/ha", **{f: loc["Jodhpur"][f] for f in FEATURES[3:]}}
F = {"Temperature": 28, "Humidity": 60, "Moisture": 40, "Soil Type": "Loamy", "Crop Type": "Pearl Millet", "Nitrogen": 300, "Phosphorous": 8, "Potassium": 200, "npk_unit": "kg/ha"}

class Server:
    def __init__(self):
        with socket.socket() as k: k.bind(("127.0.0.1", 0)); self.port = k.getsockname()[1]
        self.log = open(LOGS / "server.console.log", "ab"); t = time.perf_counter()
        self.p = subprocess.Popen([sys.executable, "-B", str(QA / "harness" / "serve.py"), str(self.port)], stdout=self.log, stderr=subprocess.STDOUT, cwd=PILOT)
        while time.perf_counter() - t < 60:
            try:
                if self.get("/")[0] == 200: break
            except OSError: time.sleep(.05)
        self.start_s = round(time.perf_counter() - t, 2)
    def call(self, method, path, body=None, head=None, timeout=60):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try: c.request(method, path, body, head or {}); r = c.getresponse(); return r.status, r.read()
        finally: c.close()
    def get(self, path): return self.call("GET", path)
    def post(self, path, obj): return self.call("POST", path, json.dumps(obj).encode(), {"content-type": "application/json"})
    def infer(self, mod, x): st, b = self.post(f"/api/infer/{mod}", {"features": x}); return st, json.loads(b)
    def stop(self): self.p.terminate(); self.p.wait(15); self.log.close()
(LOGS / "server.console.log").write_bytes(b"")

def cold():
    bad = []; starts = []
    for _ in range(3):
        v = Server(); starts.append(v.start_s)
        try:
            with ThreadPoolExecutor(12) as ex: r = list(ex.map(lambda i: v.infer(*((CROP, J) if i % 2 else (FERT, F))), range(12)))
        finally: v.stop()
        bad += [q for i, q in enumerate(r) if q[0] != 200 or (q[1]["result"]["crop"] != "pearl_millet" if i % 2 else q[1]["result"]["fertilizer"] != r[0][1]["result"]["fertilizer"])]
    s.metrics["server_start_s"] = starts; return not bad, f"36 requests, {len(bad)} wrong; server ready in {', '.join(f'{x:g}' for x in starts)} s", str(bad[0])[:200] if bad else ""
s.check("LIV-01", A, "First requests arriving together on a fresh server", "3 fresh servers, 12 simultaneous first requests each", "36 correct answers", "QA criterion", cold, "QA", "High")
v = Server(); proc = max([psutil.Process(v.p.pid), *psutil.Process(v.p.pid).children(recursive=True)], key=lambda q: q.memory_info().rss)   # python.exe of a virtual environment only starts the real process
try:
    s.check("LIV-02", A, "Health over HTTP", "GET /api/health", "200, both modules ready", "specification", lambda: ((r := v.get("/api/health"))[0] == 200 and {CROP, FERT} <= set(json.loads(r[1])["ready"]), json.loads(r[1])["ready"]), "P01", "High")
    PATHS = ["/.env", "/static/.env", "/static/../.env", "/static/%2e%2e/.env", "/static/..%2f.env", "/static/..%5c.env", "/static/%2e%2e%5c.env", "/static/../app.py", "/static//../../dashboard/.env"]
    s.check("LIV-03", A, "The key file cannot be downloaded", PATHS, "no path answers 200", "QA criterion", lambda: ((g := {q: v.get(q)[0] for q in PATHS}) and 200 not in g.values(), g), "QA", "Critical")
    def broken():
        g = {"half a JSON": v.call("POST", f"/api/infer/{CROP}", b'{"features": {', {"content-type": "application/json"})[0], "GET on a POST address": v.get(f"/api/infer/{CROP}")[0], "a list instead of an object": v.call("POST", f"/api/infer/{CROP}", b"[1]", {"content-type": "application/json"})[0], "5 MB of text in pH": v.infer(CROP, {**J, "pH": "9" * 5_000_000})[0], "nested object in pH": v.infer(CROP, {**J, "pH": {"a": 1}})[0], "after that, a normal request": v.infer(CROP, J)[0]}
        return all(400 <= c < 500 for k, c in g.items() if "normal" not in k) and g["after that, a normal request"] == 200, g
    s.check("LIV-04", A, "Broken requests are refused and the server lives on", "5 broken requests, then a normal one", "4xx for each, then 200", "QA criterion", broken, "QA", "High")
    BODY = "<!doctype html><html><body><h1>खेत रिपोर्ट</h1><p>फसल: बाजरा. DAP 26 kg/acre</p></body></html>"
    txt = lambda b: "".join(q.get_text() for q in pymupdf.open(stream=b, filetype="pdf"))
    def pdf():
        t = time.perf_counter(); c, b = v.post("/api/report/pdf", {"html": BODY}); sec = time.perf_counter() - t; s.metrics["pdf_report_s"] = round(sec, 2); x = txt(b) if c == 200 else ""
        return c == 200 and b[:4] == b"%PDF" and "DAP 26" in x and any("\u0900" <= ch <= "\u097f" for ch in x) and sec <= 15, f"HTTP {c}, {len(b) / 1000:.0f} kB, {sec:.1f} s, Hindi letters in the text: {any(chr(0x900) <= ch <= chr(0x97f) for ch in x)}"
    s.check("LIV-05", A, "Farm report as PDF with Hindi text", "POST /api/report/pdf", "a PDF with the Hindi and English text within 15 s", "specification", pdf, "P01", "High")
    def leak():
        c, b = v.post("/api/report/pdf", {"html": "<!doctype html><html><body>START <iframe src='file:///C:/Windows/win.ini'></iframe><script>document.write('SCRIPT-RAN')</script> END</body></html>"}); x = txt(b) if c == 200 else ""
        return c == 200 and "START" in x and "fonts" not in x.lower() and "SCRIPT-RAN" not in x, f"HTTP {c}, text: {' '.join(x.split())[:80]}"
    s.check("LIV-06", A, "The PDF maker neither runs scripts nor reads local files", "report page with a script and file:///C:/Windows/win.ini", "neither appears in the PDF", "QA criterion", leak, "QA", "Critical")
    def load():
        N, K = 1200, 16; t0 = time.perf_counter(); lat = []; bad = [0]; lock = threading.Lock()
        def one(i):
            t = time.perf_counter(); c, o = v.infer(*((CROP, J) if i % 2 else (FERT, F))); d = (time.perf_counter() - t) * 1000; ok = c == 200 and (o["result"].get("crop") == "pearl_millet" or "fertilizer" in o["result"])
            with lock: lat.append(d); bad[0] += not ok
        with ThreadPoolExecutor(K) as ex: list(ex.map(one, range(N)))
        q = statistics.quantiles(lat, n=100); M = {"requests": N, "clients": K, "errors": bad[0], "per_s": round(N / (time.perf_counter() - t0)), "p50_ms": round(q[49], 1), "p95_ms": round(q[94], 1), "p99_ms": round(q[98], 1)}; s.metrics["http_load"] = M
        return bad[0] == 0 and q[94] <= 500, M, "Server and clients shared this computer"
    s.check("LIV-07", P, "Load over HTTP", "1,200 requests from 16 clients, both modules", "0 errors, p95 <= 500 ms", "QA criterion", load, "QA", "High", module="Performance")
    mb = lambda: proc.memory_info().rss / 1e6; tl = threading.local()
    def keep(i):
        if not hasattr(tl, "c"): tl.c = http.client.HTTPConnection("127.0.0.1", v.port, timeout=60)
        m, x = (CROP, J) if i % 2 else (FERT, F); tl.c.request("POST", f"/api/infer/{m}", json.dumps({"features": x}).encode(), {"content-type": "application/json"}); r = tl.c.getresponse(); r.read(); return r.status
    def once(i):    # closed with a reset, so that Windows gives the port back at once
        m, x = (CROP, J) if i % 2 else (FERT, F); c = http.client.HTTPConnection("127.0.0.1", v.port, timeout=60); c.connect(); c.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        c.request("POST", f"/api/infer/{m}", json.dumps({"features": x}).encode(), {"content-type": "application/json"}); r = c.getresponse(); r.read(); s_ = r.status; c.close(); return s_
    def grow(hit, key, rounds):
        def f():
            with ThreadPoolExecutor(8) as ex:
                set(ex.map(hit, range(2000))); a = mb(); q = []       # warm-up: the worker threads start here
                for _ in range(rounds): bad = {c for c in ex.map(hit, range(2000))} - {200}; q.append(round(mb()))
            s.metrics[key] = {"after_warm_up_mb": round(a), "after_each_2000_requests_mb": q}; g = max(q) - a
            return g <= 30 and not bad, f"{g:+.0f} MB at the most; after each 2,000 requests: {', '.join(map(str, q))} MB", "" if g <= 30 else "Closed connections are cleaned up late. In a longer probe (27,000 requests) memory levelled off at 700-890 MB, so it is not an endless leak, and an empty FastAPI application swings as well (evidence/memory_probe.txt). Browsers reuse connections and do not trigger it"
        return f
    s.check("LIV-08", P, "Server memory stays flat: clients that reuse their connection, as browsers do", "6,000 requests after a warm-up of 2,000", "growth <= 30 MB", "QA criterion", grow(keep, "server_memory_reused_connections", 3), "QA", "Medium", module="Performance")
    s.check("LIV-09", P, "Server memory stays flat: a new connection for every request", "10,000 requests after a warm-up of 2,000", "growth <= 30 MB", "QA criterion", grow(once, "server_memory_new_connections", 5), "QA", "Low", module="Performance")

    # ------------------------------------------------------------ the page in Chrome
    b = report.find_browser()
    if not b: s.skip("UI-00", U, "The page in a browser", "Chrome or Edge", "the page works", "no browser found")
    else:
        g = Page(b); url = f"http://127.0.0.1:{v.port}/"
        try:
            def go(lang):
                g.cmd("Page.navigate", url=url); g.wait("document.readyState === 'complete' && document.querySelectorAll('#moduleList .module-btn').length > 3"); g.js(f"document.querySelector('.lang-switch button[data-lang={lang}]').click()")
            def fill(mod, x):
                g.js(f"openModule('{mod}')"); g.wait("!!document.getElementById('f_npk_unit')")
                g.js("for (const i of ['liveAuto','liveAutoPredict']) { const e = document.getElementById(i); if (e && e.checked) e.click(); }")
                g.js("(x => { for (const [k, v] of Object.entries(x)) { const e = document.getElementById('f_' + k); if (e.disabled) e.disabled = false; e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); } })(" + json.dumps(x) + ")")
            def run(): 
                g.js("document.getElementById('formError').hidden = true; document.getElementById('resultView').hidden = true; document.getElementById('runBtn').click()")
                g.wait("!document.getElementById('formError').hidden || !document.getElementById('resultView').hidden"); time.sleep(.6)
                return {"error": g.js("document.getElementById('formError').hidden ? '' : document.getElementById('formError').innerText"), "text": " ".join((g.js("document.getElementById('resultView').hidden ? '' : document.getElementById('resultView').innerText") or "").split())}
            def first():
                go("en"); n = g.js("[...document.querySelectorAll('#moduleList .module-btn')].map(e => e.dataset.id)"); g.shot(SHOT / "01_start_en.png"); return {CROP, FERT} <= set(n) and not g.errors, f"{len(n)} entries, {len(g.errors)} script errors", "Outside hosts were blocked, so the page also works without the web fonts"
            s.check("UI-01", U, "Page opens without script errors", "GET / in Chrome, no internet", "both modules in the list, 0 errors", "specification", first, "P01", "High")
            def crop_en(): fill(CROP, J); r = run(); g.shot(SHOT / "02_crop_en.png"); return "pearl millet" in r["text"].lower() and not r["error"], r["text"][:200] or r["error"]
            s.check("UI-02", U, "Crop page: Jodhpur's season gives pearl millet", J, "Pearl millet in the result", "external", crop_en, "S17, S18", "High")
            def leh(): fill(CROP, {**J, **{f: loc["Leh"][f] for f in FEATURES[3:]}}); r = run(); g.shot(SHOT / "03_crop_leh_warning.png"); k = r["text"].lower().find("outside"); return k >= 0, r["text"][max(0, k - 60):k + 200] if k >= 0 else r["text"][:260]
            s.check("UI-03", U, "Crop page warns for a place that suits no millet", "Leh", "a visible warning that values are outside the known range", "external", leh, "S17, S18", "High")
            def bad(x, word):
                def f(): fill(CROP, {**J, **x}); r = run(); return word in r["error"] and not r["text"], r["error"] or r["text"][:150]
                return f
            s.check("UI-04", U, "Crop page: impossible pH shows a clear message", {"pH": 75}, "message names pH, no recommendation", "QA criterion", bad({"pH": 75}, "pH"), "QA", "High")
            s.check("UI-05", U, "Crop page: empty field shows a clear message", {"pH": ""}, "message names pH, no recommendation", "QA criterion", bad({"pH": ""}, "pH"), "QA", "High")
            want = v.infer(FERT, F)[1]["result"]; dose = json.loads(v.post("/api/fertilizer/dose", {"fertilizer": want["fertilizer"], "crop": "Pearl Millet", "area": 2, "soil_levels": want["soil_levels"]})[1])["dose"]
            def fert(name, mark, kg="kg"):
                def f():
                    fill(FERT, F); r = run(); g.wait("!!document.getElementById('dose_area')"); g.js("(e => { e.value = 2; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); })(document.getElementById('dose_area'))"); time.sleep(1.2)
                    x = " ".join(g.js("document.getElementById('resultView').innerText").split()); g.js("document.getElementById('dose_area').scrollIntoView({block: 'center'})"); g.shot(SHOT / name); parts = [want["fertilizer"], f'{dose["total_kg"]} {kg}', mark, *[f'{t["total_kg"]} {kg}' for t in dose["top_ups"]]]; miss = [q for q in parts if not re.search(r"(?<![\d.])" + re.escape(q), x)]; return not miss, f"shown: {', '.join(q for q in parts if q not in miss)}" + (f"; missing: {miss}" if miss else "")
                return f
            s.check("UI-06", U, "Fertilizer page shows the server's product and kilograms", {**F, "field": "2 acres"}, f"{want['fertilizer']}, {dose['total_kg']} kg and the top-ups", "specification", fert("04_fertilizer_en.png", "sowing"), "P01", "High")
            def soil_as_need(): fill(FERT, {**F, "npk_unit": "need"}); r = run(); return bool(r["error"]) and not r["text"], r["error"] or r["text"][:150]
            s.check("UI-07", U, "Fertilizer page: soil test entered as a need shows a clear message", {**F, "npk_unit": "need"}, "message, no recommendation", "QA criterion", soil_as_need, "QA", "High")
            def phone():
                g.size(360, 740, True); w = {}
                for m in (CROP, FERT): g.js(f"openModule('{m}')"); time.sleep(.4); w[m[7:9]] = g.js("document.documentElement.scrollWidth")
                g.js("document.getElementById('workGrid').scrollIntoView()"); time.sleep(.2); g.shot(SHOT / "05_phone_width.png"); g.size(1280, 900); return all(q <= 362 for q in w.values()), f"page width on a 360 px screen: {w}", "Part of the page is cut off until the user scrolls sideways"
            s.check("UI-08", U, "Pages fit a small phone screen", "360 x 740 px, both modules", "no sideways scrolling", "QA criterion", phone, "QA", "Low")
            def hindi():
                go("hi"); fill(CROP, J); r = run(); g.shot(SHOT / "06_crop_hi.png"); return "बाजरा" in r["text"], r["text"][:200]
            s.check("UI-09", U, "Crop page in Hindi", J, "बाजरा in the result", "specification", hindi, "P01", "High")
            s.check("UI-10", U, "Fertilizer page in Hindi", {**F, "field": "2 acres"}, f"{want['fertilizer']}, {dose['total_kg']} किलो, बुवाई", "specification", fert("07_fertilizer_hi.png", "बुवाई", "किलो"), "P01", "High")
            def inject():
                g.js("openModule('module_all')") if g.js("!!document.querySelector('.module-btn[data-id=module_all]')") else g.js("document.querySelectorAll('#moduleList .module-btn')[1].click()")
                g.wait("!document.getElementById('allRunBtn').disabled && document.querySelectorAll('#allCards > *').length > 1", 40); g.js("document.getElementById('reportBtn').click()"); time.sleep(1)
                g.js("(e => { e.value = '<img src=x onerror=\"parent.HACKED=1\"><b id=inj>Test</b>'; e.dispatchEvent(new Event('change', {bubbles: true})); })(document.getElementById('reportName'))"); g.js("document.getElementById('reportUpdate').click()")
                g.wait("(document.getElementById('reportFrame').contentDocument?.body?.innerText || '').includes('Test')", 30); g.shot(SHOT / "08_report_hi.png"); q = g.js("({tags: document.getElementById('reportFrame').contentDocument.querySelectorAll('#inj, img[src=x]').length, ran: !!window.HACKED, text: document.getElementById('reportFrame').contentDocument.body.innerText.slice(0, 3000)})")
                return q["tags"] == 0 and not q["ran"] and "बाजरा" in q["text"], f"tags created: {q['tags']}, script ran: {q['ran']}, crop in the report: {'बाजरा' in q['text']}"
            s.check("UI-11", U, "Farm report shows the crop, and HTML typed as a name stays text", "farmer name with <img onerror> and <b>", "no element created, no script run, crop shown", "QA criterion", inject, "QA", "High")
            s.check("UI-12", U, "No script error during the whole visit", "all steps above", "0 errors", "QA criterion", lambda: (not g.errors, g.errors or "0 errors"), "QA", "Medium")
        finally: g.close()
finally: v.stop()
s.save()
