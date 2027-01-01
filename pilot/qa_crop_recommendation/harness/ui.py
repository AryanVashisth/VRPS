"""The real page in headless Edge or Chrome against the real server. Hosts outside this computer are blocked for the browser."""
import shutil
from common import *
from cdp import Page
from server import Server
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s, m = Suite("ui"), CropRecommendationModel(); U = "User interface"; SHOT = OUT / "results/screenshots"; SHOT.mkdir(parents=True, exist_ok=True)
B = next((b for b in (r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", r"C:/Program Files/Google/Chrome/Application/chrome.exe", *(shutil.which(x) or "" for x in ("google-chrome", "chromium", "msedge"))) if b and Path(b).is_file()), None)
G = {"N": 40, "P": 20, "K": 20, "pH": 5.5, "Temperature": 27, "Humidity": 70, "Rainfall": 700}   # several millets fit
Q = {"N": 20, "P": 20, "K": 10, "pH": 7, "Temperature": 24.5, "Humidity": 72, "Rainfall": 872}    # one input away from some
Z = {"N": 60, "P": 30, "K": 30, "pH": 7, "Temperature": 30, "Humidity": 75, "Rainfall": 1500}     # fits none
SP = "specification (dashboard/README.md, INTERN_USER_MANUAL.md)"
v = Server(); p = Page(B, 1280, 1500)
fill = lambda o: p.js("(()=>{const o=%s;for(const k in o){const i=document.getElementById('f_'+k);i.value=o[k];i.dispatchEvent(new Event('input',{bubbles:true}))}})()" % json.dumps(o))
src = lambda x: p.js(f"(()=>{{const s=document.getElementById('f_value_source');s.value='{x}';s.dispatchEvent(new Event('change',{{bubbles:true}}))}})()")
def run():
    p.js("els.resultView.innerHTML='';runInference(false)"); p.wait("els.resultView.querySelector('.answer')!==null")
    return p.js("({cards:[...els.resultView.querySelectorAll('.top3-card .top3-name')].map(x=>x.textContent.trim()),en:[...els.resultView.querySelectorAll('.top3-card .top3-en')].map(x=>x.textContent.trim()),title:els.resultView.querySelector('.label').textContent,more:[...els.resultView.querySelectorAll('.top3-third')].map(x=>x.textContent),warn:[...els.resultView.querySelectorAll('.result-warn li')].map(x=>x.textContent)})")
T = lambda c: nice(c).title()
try:
    p.cmd("Page.navigate", url=f"http://127.0.0.1:{v.port}/"); p.wait("typeof state!=='undefined'&&state.modules&&state.modules.length>0&&typeof selectModule==='function'")
    p.js("setLang('en');selectModule(CROP_MODULE)"); p.wait("document.getElementById('f_value_source')!==null")
    s.check("UI-01", U, "The crop form has the 7 inputs and the question where the values come from", "open the crop page", "7 inputs, 2 choices", SP, lambda: ((r := p.js("({n:[...els.formGrid.querySelectorAll('input')].map(i=>i.id.slice(2)),o:[...document.getElementById('f_value_source').options].map(o=>o.value)})"))["n"] == FEATURES and r["o"] == ["field", "guide"], r), severity="High")
    src("guide")
    s.check("UI-02", U, "Choosing 'Google or a guide book' empties the live weather fields", "switch the source", "no live field left", SP, lambda: ((n := p.js("els.formGrid.querySelectorAll('input.is-live').length")) == 0, f"{n} live fields"), severity="High")
    fill(G); r = run(); want = m.predict_one({**G, "value_source": "guide"})
    s.check("UI-03", U, "Looked-up values: one card for each millet that fits, in the model's order", G, [T(x) for x in names(want)], SP, lambda: (r["cards"] == [T(x) for x in names(want)], r["cards"]), severity="High"); p.shot(SHOT / "guide_en.png")
    fill(Q); r2 = run(); w2 = m.predict_one({**Q, "value_source": "guide"})
    s.check("UI-04", U, "Looked-up values: millets that miss by one input are named with the reason", Q, [T(x["crop"]) + ": " + x["input"] for x in w2["near_range"]], SP, lambda: (len(w2["near_range"]) > 0 and len(r2["more"]) == len(w2["near_range"]) and all(T(x["crop"]) in t for x, t in zip(w2["near_range"], r2["more"])), r2["more"]))
    fill(Z); r3 = run()
    s.check("UI-05", U, "Values that fit no millet: the page says so", Z, "a warning that names the nearest millet", SP, lambda: (any("No millet's published range" in x for x in r3["warn"]), r3["warn"]), severity="High")
    src("field"); J = {"N": 40, "P": 20, "K": 20, "pH": 7.3, "Temperature": 31.8, "Humidity": 56.1, "Rainfall": 308}; p.js("(async()=>{await new Promise(r=>setTimeout(r,1500))})()"); fill(J); r4 = run()
    s.check("UI-06", U, "Field values: 2 cards and a third, smaller line", J, "2 cards, 1 line", SP, lambda: (len(r4["cards"]) == 2 and len(r4["more"]) == 1, {"cards": r4["cards"], "more": r4["more"]}), severity="High")
    s.check("UI-07", U, "Jodhpur district: bajra comes first on the page", J, "Pearl Millet first", "Jodhpur has the second largest bajra area of India", lambda: (r4["cards"][0] == "Pearl Millet", r4["cards"]), "DES", "High"); p.shot(SHOT / "field_en.png")
    def err():
        fill({"pH": 75}); p.js("els.resultView.innerHTML='';runInference(false)"); p.js("(async()=>{await new Promise(r=>setTimeout(r,1200))})()"); t = p.js("document.body.innerText"); i = t.find("cannot be right"); return i >= 0 and not p.js("els.resultView.querySelector('.top3-card')!==null"), t[max(0, i - 30): i + 60] if i >= 0 else "no message found"
    s.check("UI-08", U, "An impossible pH gives a message instead of a millet", "pH 75", "the reason is shown, no card", SP, err, severity="High")
    def empty():
        fill({"pH": ""}); p.js("els.resultView.innerHTML='';runInference(false)"); p.js("(async()=>{await new Promise(r=>setTimeout(r,800))})()"); t = p.js("document.body.innerText"); return "Missing pH" in t, "Missing pH shown" if "Missing pH" in t else "no message"
    s.check("UI-09", U, "An empty field is named", "pH empty", "Missing pH", SP, empty)
    src("guide"); fill(G); p.js("setLang('hi')"); p.js("(async()=>{await new Promise(r=>setTimeout(r,800))})()"); hi_kept = p.js("({s:document.getElementById('f_value_source').value,r:document.getElementById('f_Rainfall').value})"); src("guide"); fill(G); h = run()
    s.check("UI-10", U, "Hindi: crop names and headings are in Hindi", "switch to Hindi", [x["crop_hi"] for x in want["recommended"]], SP, lambda: (h["cards"] == [x["crop_hi"] for x in want["recommended"]] and any("ऀ" <= q <= "ॿ" for q in h["title"]), {"cards": h["cards"], "title": h["title"]}), severity="High"); p.shot(SHOT / "guide_hi.png")
    s.check("UI-11", U, "Switching the language keeps the typed values", "English to Hindi", "source guide, rainfall 700", "QA", lambda: (hi_kept == {"s": "guide", "r": "700"}, hi_kept))
    fill(Z); h3 = run(); s.check("UI-12", U, "Hindi: the warning is in Hindi", Z, "warning in Hindi", SP, lambda: (bool(h3["warn"]) and all(any("ऀ" <= q <= "ॿ" for q in x) for x in h3["warn"]), h3["warn"]))
    def narrow():
        p.size(390, 844, True); fill(G); run(); w = p.js("({page:document.documentElement.scrollWidth,screen:innerWidth})"); p.js("els.resultView.scrollIntoView()"); p.shot(SHOT / "phone_hi.png"); p.size(1280, 1500); return w["page"] <= 391, w
    s.check("UI-13", U, "No sideways scrolling on a phone-sized screen", "390 x 844", "page not wider than the screen", "QA", narrow)
    s.check("UI-14", U, "No script error during the whole session", "all steps above", "0 errors", "QA", lambda: (not p.errors, p.errors or "0 errors"), severity="High")
finally:
    p.close(); v.stop()
s.save()
