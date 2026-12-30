"""Builds report/VRPS_Crop_Fertilizer_QA_Report.pdf from results/test_results.json. Chrome or Edge prints it, so Hindi is shaped correctly.

    python qa_independent/report/build_report.py        (after run_all.py; same packages)

Every number comes from the recorded run. The script stops if a failed case is missing from the findings.
"""
import base64, html, json, os, sys, tempfile, time
from collections import Counter
from pathlib import Path
QA = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(QA / "harness"), str(QA.parent / "dashboard")]
from cdp import Page
from common import wilson
import report as project_report     # only for find_browser

D = json.loads((QA / "results/test_results.json").read_text(encoding="utf-8")); SUM, SRC = D["summary"], D["sources"]; M = SUM["metrics"]; T = SUM["totals"]
ALL = {c["id"]: c for c in D["cases"]}; APP = [c for c in D["cases"] if c["module"] != "Harness"]; ids = lambda st: [c["id"] for c in APP if c["status"] == st]
e = lambda v: html.escape(str(v)); nice = lambda c: c.replace("_millet", "").capitalize()
SC = {"PASS": "#0aac23", "UNVERIFIED": "#fbb315", "FAIL": "#dc3c3d", "NOT EXECUTED": "#c2c2c2", "ERROR": "#191919"}; WORD = {"PASS": "Pass", "FAIL": "Fail", "UNVERIFIED": "Unverified", "NOT EXECUTED": "Not executed", "ERROR": "Error"}
st = lambda s: f'<span class="st"><i style="background:{SC[s]}"></i>{WORD[s]}</span>'
def table(head, rows, cls="", widths=None):
    col = "<colgroup>" + "".join(f'<col style="width:{w}">' for w in widths) + "</colgroup>" if widths else ""
    return f'<table class="{cls}">{col}<thead><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table>"
pct = lambda v, d=0: f"{v:.{d}%}"

# ------------------------------------------------------------------ findings: every failed case belongs to exactly one
F = [
 ("High", "Potash limits use the wrong scale for sensor readings", ["M4-IND-09", "M4-IND-10", "M4-IND-12"],
  "Soil with 118 to 280 kg K/ha is rated Medium, as TNAU and the Tamil Nadu soil course do.",
  f"The module uses 140 to 336. That range is meant for K<sub>2</sub>O, but a sensor reading in mg/kg is taken to be potassium itself (K), as in ordinary mg/kg soil tests. {M['m4_k_scale']['readings_with_another_level']} of {M['m4_k_scale']['readings']} readings between 20 and 200 mg/kg get another level: those of 53 to 62 and 126 to 149 mg/kg.",
  "For crops that get potash, the dose is a step too high in both bands. At 60 mg/kg, pearl millet is told to buy potash that a Medium soil would not get. Module 1 uses the same limits (module_01_soil_fertility/src/infer.py, line 24).", "S04, S27; K<sub>2</sub>O scale: S09, S28, S29"),
 ("High", "The crop model is much weaker in states it has not seen", ["M3-GEN-02", "M3-GEN-03"],
  "The published 82% for new districts also holds, within 10 points, for new states, and every millet group is found at least half of the time.",
  f"{pct(M['m3_unseen_states']['accuracy'])} of {M['m3_unseen_states']['districts']} districts are right when their whole state is left out of training. Only {pct(M['m3_unseen_states']['recall']['finger'])} of finger millet districts are found.",
  "The 82% describes new districts between known neighbours. It should not be quoted for a state without training data.", "Refit of the project's own recipe, 25 states left out in turn"),
 ("High", "Several millets are missed where records or reference data place them", ["M3-ACC-13", "M3-ACC-15", "M3-ACC-19", "M3-EXT-12", "M3-EXT-13", "M3-EXT-14", "M3-EXT-27", "M3-EXT-28", "M3-EXT-31", "M3-EXT-32", "M3-IND-13", "M3-IND-17", "M3-IND-25", "M3-IND-30", "M3-IND-31"],
  "The millet that a record, ICAR, the government or FAO names for a place is among the three shown.",
  "At held-out real places, barnyard millet is shown at 3 of 14, proso at 4 of 14 and foxtail at 6 of 14; three random millets would reach 6 of 14. Nine places named by sources are missed, among them Kadapa, Anantapur and Mahabubnagar for foxtail; three of the nine are named by state or region only. FAO's optimum for barnyard, pearl and proso millet does not lead to them.",
  "A farmer in a proso or barnyard area will usually not see that crop. For Kurnool, the list does include foxtail, which ICAR names there, but not little or barnyard millet.", "S01, S02, S21, S22, S25"),
 ("High", "By named records, the first choice is no better than always saying pearl millet", ["M3-ACC-11"],
  "More of the 100 real places right than with the fixed answer pearl millet.", "80 against 81 places. With all evidence counted, the model does better: 91 against 81 (M3-ACC-10, pass).",
  "The headline 91 of 100 leans on weaker evidence for some places, and pearl millet alone reaches 81.", "S02 and the project's test places"),
 ("Medium", "Advice for unsuitable conditions carries no warning", ["M3-IND-33"],
  "At most 5% of first choices lie outside FAO's absolute limits for that crop.", f"{pct(M['m3_fao_limits_grid']['outside'] / 5000)} of 5,000 random inputs inside the range that the model calls normal. Most often little millet on soil or in rain that FAO calls impossible for it.",
  f"At real places the problem is small: {M['m3_fao_limits_places']['outside']} of {M['m3_fao_limits_places']['places']} (M3-IND-32, pass). It matters for unusual combinations and typing errors.", "S25"),
 ("Medium", "Match percentages and first choices are less certain than they look", ["M3-ACC-22", "M3-ACC-23", "M3-ROB-04"],
  "The shown percentage is within 10 points of the hit rate, and normal measuring error leaves the first choice unchanged at 90% of places.",
  f"The gap is 13 points on dataset rows (on the cautious side) and 25 points at real places. Measuring error changes the first choice in {pct(1 - M['m3_noise']['top1_unchanged'])} of cases; it stays in the top 3 in {pct(M['m3_noise']['top1_still_in_top3'])}.",
  "The three millets together are dependable; their order and percentages are not.", "Tester's criteria"),
 ("Medium", "Three fertilizer inputs give a wrong amount or product without a warning", ["M4-IND-17", "M4-IND-18", "M4-IND-20"],
  "A dead sensor channel, a soil test entered as a need, and a typed need are flagged or followed.",
  f"Potassium 0 from the sensor counts as a very poor soil. {M['m4_poor_soil_as_need']['other_product']} of {M['m4_poor_soil_as_need']['soils']:,} tests of poor soils, sent with the default unit, get another product. For a typed need of 60-60-60, the kilograms cover 40 kg P<sub>2</sub>O<sub>5</sub>, the crop's usual dose.",
  "The guard catches rich soils typed as a need, but not poor ones. The last point is documented behaviour.", "Tester's criteria, project documentation"),
 ("Medium", "The advised programme costs about half as much again as plain DAP, Urea and MOP", ["M4-IND-22"],
  "Median cost at most 25% above DAP, Urea and MOP for the same nutrients.", f"Median {M['m4_cost_against_straights']['median']:+.0%}, largest {M['m4_cost_against_straights']['largest']:+.0%}, over 8 crops and 27 soils, at the module's own prices.",
  "The product is chosen by nutrient proportion only; price plays no part. Four of the product prices have no official source (section 6).", "Module's price table; S30, S31"),
 ("Medium", "The result on the published examples is partly built in", ["M3-GEN-06"],
  "At most two examples fewer when the built-in ranges are switched off.", f"{M['m3_published_cases']['shipped']} of 34 with the ranges, {M['m3_published_cases']['without_range_rule']} of 34 without. The examples are judged by the same ranges.",
  "The 33 of 34 should not be quoted as independent accuracy. The project's notes say so too.", "P01"),
 ("Low", "Smaller points", ["M4-IND-19", "M4-DAT-02", "UI-08", "LIV-09"],
  "Right amounts for very small plots, training data that covers ICAR's doses, pages that fit a phone, and flat server memory.",
  f"A 40 m<sup>2</sup> plot is told 1 kg instead of 0.26 kg. Training needs cover 65% of ICAR's doses, though the answers there are still right. Pages are 381 and 405 px wide on a 360 px screen. Memory reaches {max(M['server_memory_new_connections']['after_each_2000_requests_mb'])} MB when every request opens a new connection, then levels off.",
  "None of these changes the advice for an ordinary field.", "S01, tester's criteria"),
]
listed = [i for f in F for i in f[2]]; assert len(listed) == len(set(listed)) and set(listed) == set(ids("FAIL")), set(listed) ^ set(ids("FAIL"))
assert M["m4_k_scale"]["bands_mg_per_kg"] == [[53, 62], [126, 149]] and M["m3_places"]["named_evidence_only"] == 80 and M["m3_places"]["grown_in_district"] == 91 and T["error"] == 0 and not SUM["application_files_changed"]

# ------------------------------------------------------------------ charts (static: labels stand in for tooltips)
def bar(n, width=150, top=max(v["designed"] for v in SUM["by_category"].values())):
    x, out = 0, ""
    for k, s in (("pass", "PASS"), ("unverified", "UNVERIFIED"), ("fail", "FAIL"), ("not_executed", "NOT EXECUTED")):
        w = n[k] / top * width
        if n[k]: out += f'<rect x="{x:.1f}" y="1" width="{max(w - 1.5, 1.5):.1f}" height="9" rx="1.5" fill="{SC[s]}"/>'; x += max(w, 3)
    return f'<svg width="{width + 12}" height="11">{out}</svg>'
def accuracy():
    n = M["m3_unseen_states"]["districts"]; r = [("Dataset rows kept out of training", 420, round(M["m3_holdout"]["accuracy"] * 420), 60), ("Districts never seen", n, round(M["m3_unseen_districts"]["accuracy"] * n), round(M["m3_unseen_districts"]["always_pearl"] * n)), ("Whole states never seen", n, round(M["m3_unseen_states"]["accuracy"] * n), round(M["m3_unseen_states"]["always_pearl"] * n)), ("Real places, all evidence", 100, 91, 81), ("Real places, named records only", 100, 80, 81)]
    X = lambda v: 235 + v * 390; out = "".join(f'<line x1="{X(g / 4)}" y1="8" x2="{X(g / 4)}" y2="176" stroke="#e7e7e7"/><text x="{X(g / 4)}" y="192" text-anchor="middle" class="ax">{g * 25}%</text>' for g in range(5))
    for i, (t, k, a, b) in enumerate(r):
        y = 24 + i * 34; lo, hi = wilson(a, k); near = abs(a - b) / k < .06
        out += f'<text x="222" y="{y}" text-anchor="end" class="lb">{t}</text><text x="222" y="{y + 12}" text-anchor="end" class="ax">{k} cases</text><line x1="{X(lo)}" y1="{y}" x2="{X(hi)}" y2="{y}" stroke="#257de0" stroke-width="2"/><circle cx="{X(b / k)}" cy="{y + (9 if near else 0)}" r="5" fill="#f47230" stroke="#fff" stroke-width="2"/><circle cx="{X(a / k)}" cy="{y}" r="5.5" fill="#257de0" stroke="#fff" stroke-width="2"/><text x="{X(hi) + 7}" y="{y + 4}" class="vl">{a / k:.0%}</text><text x="{X(b / k) - 9}" y="{y + (13 if near else 4)}" text-anchor="end" class="ax">{b / k:.0%}</text>'
    return f'<svg viewBox="0 0 680 196" class="chart">{out}</svg>'
def recall():
    v = M["m3_places_top3_by_crop"]; o = sorted(v, key=lambda c: -v[c][0] / v[c][1]); X = lambda q: 130 + q * 440; out = ""
    for i, c in enumerate(o): a, k = v[c]; y = 10 + i * 24; out += f'<text x="120" y="{y + 11}" text-anchor="end" class="lb">{nice(c)}</text><path d="M130 {y}h{a / k * 440 - 4}a4 4 0 0 1 4 4v6a4 4 0 0 1 -4 4h-{a / k * 440 - 4}z" fill="#257de0"/><text x="{X(a / k) + 7}" y="{y + 11}" class="vl">{a} of {k}</text>'
    return f'<svg viewBox="0 0 680 200" class="chart"><line x1="130" y1="4" x2="130" y2="176" stroke="#c2c2c2"/>{out}<line x1="{X(3 / 7)}" y1="4" x2="{X(3 / 7)}" y2="180" stroke="#666" stroke-width="1.5" stroke-dasharray="6 4"/><text x="{X(3 / 7)}" y="194" text-anchor="middle" class="ax">Three random millets: 43%</text></svg>'
def kscale():
    X = lambda q: 150 + (q - 20) / 180 * 490; ramp = ("#84b9f3", "#338ced", "#1757ac"); ink = ("#0b0b0b", "#fff", "#fff"); out = "".join(f'<rect x="{X(a)}" y="6" width="{X(b) - X(a)}" height="86" fill="#efefef"/>' for a, b in ((52.7, 62.5), (125, 150)))
    for y, t, l in ((14, "Module 4", (62.5, 150)), (54, "Elemental K scale", (52.7, 125))):
        p = (20, *l, 200); out += f'<text x="140" y="{y + 19}" text-anchor="end" class="lb">{t}</text>' + "".join(f'<rect x="{X(p[i]) + 1}" y="{y}" width="{X(p[i + 1]) - X(p[i]) - 2}" height="28" rx="4" fill="{ramp[i]}"/><text x="{X(p[i]) + 9}" y="{y + 18}" style="fill:{ink[i]}" class="lb">{n}</text>' for i, n in enumerate(("Low", "Medium", "High")))
    return f'<svg viewBox="0 0 680 124" class="chart">{out}' + "".join(f'<text x="{X(q)}" y="108" text-anchor="middle" class="ax">{q:g}</text>' for q in (20, 53, 62.5, 125, 150, 200)) + '<text x="395" y="122" text-anchor="middle" class="ax">Sensor potassium, mg/kg</text></svg>'
def key(*p): return '<p class="key">' + "".join(f'<span><i style="background:{c}"></i>{t}</span>' for c, t in p) + "</p>"

# ------------------------------------------------------------------ text
order = ["Functional correctness", "Edge cases", "Robustness", "Artifact integrity", "API", "Integration", "Live server", "User interface", "Performance", "Prediction accuracy", "Generalization and baselines", "Data leakage", "Dataset quality", "External agronomic validation", "Independent agronomic validation", "End-to-end agronomic result", "Mobile parity"]
C = SUM["by_category"]; assert set(order) == set(C), set(order) ^ set(C)
num = ("designed", "executed", "pass", "fail", "unverified", "not_executed"); code = ["Functional correctness", "Edge cases", "Artifact integrity", "API", "Integration", "Live server"]; assert all(C[k]["fail"] == 0 for k in code)
basis = Counter((c["basis"], c["status"]) for c in APP); decided = T["pass"] + T["fail"]
tiles = "".join(f'<div><b>{v}</b><span>{t}</span></div>' for v, t in ((T["designed"], "designed"), (T["executed"], "executed"), (T["pass"], "passed"), (T["fail"], "failed"), (T["unverified"], "unverified"), (T["not_executed"], "not executed")))
sev = Counter(ALL[i]["severity"] for i in ids("FAIL"))
new = M["m3_new_places"]; old = M["m3_external_places"]; src_of = {c["title"].split(",")[0]: c for c in APP if c["id"].startswith("M3-IND-") and int(c["id"][-2:]) <= 23}
places = [[e(r["district"]), e(r["state"]), " or ".join(nice(c) for c in r["accepted"]), ", ".join(nice(c) for c in r["top3"]), r["rank"], "yes" if r["in_training"] else "no", e(src_of[r["district"]]["evidence"].split(",")[0]), st("PASS" if r["rank"] <= 3 else "FAIL")] for r in new["rows"]]
dt = json.loads((QA.parent / "module_04_fertilizer_recommendation/artifacts/dose_table.json").read_text(encoding="utf-8")); need = dt["crop_need_kg_per_ha"]
ICAR = {"Pearl Millet": "60-30, no K figure (p. 30); state doses add 20 to 40 K<sub>2</sub>O", "Sorghum": "80-40-40 (p. 56)", "Finger Millet": "50-40-25 (p. 79)", "Foxtail Millet": "40-20, no formal K advice (p. 90)", "Kodo Millet": "40-20-20 (p. 112)", "Little Millet": "40-20-0 (p. 98)", "Proso Millet": "40-20 (p. 104); general rainfed dose 25-15-10", "Barnyard Millet": "40-20 (p. 118)"}
TNAU = {"Pearl Millet": "70-35-35 or 80-40-40", "Sorghum": "90-45-45", "Finger Millet": "60-30-30 or 40-20-20", "Foxtail Millet": "44-22-0", "Kodo Millet": "44-22-0", "Little Millet": "44-22-0", "Proso Millet": "44-22-0", "Barnyard Millet": "40-30-50"}
doses = [[c, "-".join(f"{need[c][k]:g}" for k in ("N", "P2O5", "K2O")), ICAR[c], st(ALL[f"M4-REF-{i + 8:02d}"]["status"]), TNAU[c], st(ALL[f"M4-IND-{i:02d}"]["status"])] for i, c in enumerate(need, 1)]
assert [ALL[f"M4-IND-{i:02d}"]["title"].split(":")[0] for i in range(1, 9)] == list(need) == [ALL[f"M4-REF-{i:02d}"]["title"].split(":")[0] for i in range(1, 9)]
fert = {k: v for k, v in dt["fertilizers"].items()}; price = lambda i: st(ALL[i]["status"])
prices = [["Urea, 45 kg", fert["Urea"]["price_per_bag"], "266.50", "S11, S15", price("M4-REF-39")], ["DAP, 50 kg", fert["DAP"]["price_per_bag"], "1,350 (Rabi 2026-27)", "S30", price("M4-REF-40")], ["10-26-26, 50 kg", fert["10-26-26"]["price_per_bag"], "1,814.82 (2025-26 average); 2,450 in Madhya Pradesh in 2026", "S31, S13", price("M4-REF-41")], ["MOP, 50 kg", dt["top_up_fertilizers"]["MOP"]["price_per_bag"], "1,710.54 (2025-26 average)", "S31", price("M4-IND-13")]] + [[f"{g}, 50 kg", fert[g]["price_per_bag"], "no official retail price found", "", price(f"M4-REF-{i}")] for i, g in enumerate(("14-35-14", "17-17-17", "20-20", "28-28"), 42)]
a, b, h = M["M3"], M["M4"], M["http_load"]
perf = [["Model file", f"{a['size_mb']:.1f} MB", f"{b['size_mb']:.3f} MB", "10 MB at most"], ["Loading the model, 95th percentile", f"{a['load_ms']['p95']:.0f} ms", f"{b['load_ms']['p95']:.0f} ms", "1,000 ms"], ["One recommendation, median", f"{a['predict_ms']['p50']:.2f} ms", f"{b['predict_ms']['p50']:.2f} ms", ""], ["One recommendation, 95th percentile", f"{a['predict_ms']['p95']:.2f} ms", f"{b['predict_ms']['p95']:.2f} ms", "50 ms"], ["Through the API, 95th percentile", f"{a['api_ms']['p95']:.1f} ms", f"{b['api_ms']['p95']:.1f} ms", "500 ms"], ["Calls per second, 8 threads", f"{a['calls_per_s_8_threads']:,}", f"{b['calls_per_s_8_threads']:,}", "100 at least"], ["Memory growth over 5,000 calls", f"{a['memory_growth_mb']:.1f} MB", f"{b['memory_growth_mb']:.1f} MB", "20 MB"]]
img = lambda n: "data:image/png;base64," + base64.b64encode((QA / "results/screenshots" / n).read_bytes()).decode()
WHO = {"M3-RNG": "Agronomist", "M4-IND": "Agronomist", "M4-REF-09": "Agronomist", "M4-REF-15": "Agronomist", "M4-REF-26": "Project team: ask the laboratory whether the card prints K or K<sub>2</sub>O", "M4-REF-27": "Follows from M4-REF-26", "M4-REF-31": "State revenue department", "M4-REF-38": "Agronomist", "M4-REF-4": "Fertilizer dealer or department", "M3-DAT": "Project team: source of the dataset", "M4-DAT-03": "Project team: source of the dataset", "M4-DAT-04": "Agronomist", "M3-ANR": "Android device", "M4-ANR": "Android device", "API-20": "Permission to use the Gemini key", "INT-04": "The NPK sensor"}
who = lambda i: next(v for k, v in sorted(WHO.items(), key=lambda q: -len(q[0])) if i.startswith(k))
cut = lambda v, n: e(v if len(v) <= n else v[:n - 1].rstrip() + "…")
open_rows = [[c["id"], st(c["status"]), e(c["title"]), cut(c["note"] or c["actual"], 230), who(c["id"])] for c in APP if c["status"] in ("UNVERIFIED", "NOT EXECUTED")]; assert len(open_rows) == T["unverified"] + T["not_executed"]
app_rows = "".join(f'<tr class="grp"><td colspan="7">{k}: {C[k]["designed"]} cases</td></tr>' + "".join(f"<tr><td>{c['id']}</td><td>{e(c['title'])}</td><td>{cut(c['input'], 130)}</td><td>{cut(c['expected'], 150)}</td><td>{cut(c['actual'], 190)}</td><td>{st(c['status'])}</td><td>{e(c['evidence'])}</td></tr>" for c in APP if c["category"] == k) for k in order)
self_rows = [[c["id"], e(c["title"]), e(c["actual"]), st(c["status"])] for c in D["cases"] if c["module"] == "Harness"]
read = sum("ONLY" not in v["access"] for k, v in SRC.items() if k[0] == "S"); only = [k for k, v in SRC.items() if "ONLY" in v["access"]]
find = "".join(f'<section class="find"><h3>{i}. {t}</h3><p class="meta">{s} severity. Cases: {", ".join(c)}</p><table class="ea"><tr><th>Expected</th><td>{x}</td></tr><tr><th>Actual</th><td>{y}</td></tr><tr><th>Effect</th><td>{z}</td></tr><tr><th>Evidence</th><td>{q}</td></tr></table></section>' for i, (s, t, c, x, y, z, q) in enumerate(F, 1))
CSS = """
@page{size:A4;margin:17mm 16mm 18mm;@bottom-left{content:"Crop and fertilizer recommendation: QA validation";font:8pt 'Segoe UI';color:#666}@bottom-right{content:counter(page) " of " counter(pages);font:8pt 'Segoe UI';color:#666}}
@page land{size:A4 landscape;margin:13mm 12mm 15mm;@bottom-left{content:"Crop and fertilizer recommendation: QA validation";font:8pt 'Segoe UI';color:#666}@bottom-right{content:counter(page) " of " counter(pages);font:8pt 'Segoe UI';color:#666}}
*{box-sizing:border-box}body{font:9.6pt/1.45 'Segoe UI','Nirmala UI',sans-serif;color:#191919;margin:0;-webkit-print-color-adjust:exact}
h1{font-size:22pt;line-height:1.15;margin:0 0 4pt;font-weight:600;letter-spacing:-.2pt}h2{font-size:14.5pt;margin:20pt 0 6pt;font-weight:600;break-after:avoid}h3{font-size:10.8pt;margin:12pt 0 3pt;font-weight:600;break-after:avoid}
p{margin:0 0 6pt;max-width:165mm}.sub{color:#666;margin-bottom:12pt}.lead{font-size:12.5pt;line-height:1.4;margin:0 0 8pt}ol,ul{margin:0 0 8pt;padding-left:15pt}li{margin-bottom:3pt;max-width:160mm}
.tiles{display:grid;grid-template-columns:repeat(6,1fr);border-top:1.5pt solid #191919;border-bottom:.6pt solid #c2c2c2;margin:10pt 0 12pt}.tiles div{padding:7pt 0 6pt}.tiles b{display:block;font-size:19pt;font-weight:600;line-height:1.1}.tiles span{color:#666;font-size:8.6pt}
table{border-collapse:collapse;width:100%;margin:4pt 0 10pt;font-size:8.6pt;line-height:1.35}th{text-align:left;font-weight:600;color:#666;border-bottom:.8pt solid #191919;padding:3pt 7pt 3pt 0;vertical-align:bottom}td{border-bottom:.5pt solid #e7e7e7;padding:3pt 7pt 3pt 0;vertical-align:top;overflow-wrap:anywhere}thead{display:table-header-group}tr{break-inside:avoid}
.n td:nth-child(n+2):nth-child(-n+7),.n th:nth-child(n+2):nth-child(-n+7){text-align:right;font-variant-numeric:tabular-nums}.n tr:last-child td{font-weight:600;border-top:.8pt solid #191919;border-bottom:0}.n td:last-child{padding-left:8pt}
.r td:nth-child(n+2):nth-child(-n+4),.r th:nth-child(n+2):nth-child(-n+4){text-align:right}
.st{white-space:nowrap}.st i,.key i{display:inline-block;width:7pt;height:7pt;border-radius:50%;margin-right:4pt}.key{color:#666;font-size:8.6pt;margin:2pt 0 4pt}.key span{margin-right:12pt}.key{break-after:avoid}
.find{break-inside:avoid}.meta{color:#666;font-size:8.6pt;margin-bottom:2pt;max-width:none}.ea th{width:19mm;border-bottom:.5pt solid #e7e7e7;vertical-align:top}.ea{margin-top:2pt}
.chart{width:100%;height:auto;display:block;margin:2pt 0 8pt}.chart text{font-family:'Segoe UI';fill:#191919}.chart .ax{fill:#666;font-size:10px}.chart .lb{font-size:11.5px}.chart .vl{font-size:11.5px;font-weight:600}
figure{margin:6pt 0 10pt;break-inside:avoid}figcaption{font-weight:600;font-size:9.4pt;margin-bottom:1pt}figure p{color:#666;font-size:8.6pt;margin:0 0 3pt}
.shots{display:grid;grid-template-columns:66mm 66mm;gap:9mm;break-inside:avoid;margin-bottom:8pt}.crop{height:82mm;overflow:hidden;border:.5pt solid #c2c2c2;margin-bottom:3pt}.crop img{display:block;width:290%}.shots p{font-size:8.6pt;color:#666}
.land{page:land;break-before:page}.land table{font-size:7.2pt;table-layout:fixed}.land .grp td{font-weight:600;font-size:8.6pt;padding-top:9pt;border-bottom:.8pt solid #191919;break-after:avoid}.code{font:8.6pt Consolas,monospace;background:#f4f4f4;padding:6pt 8pt;white-space:pre-wrap;margin:0 0 8pt}.src td:last-child{font-size:7.8pt}
"""
BODY = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Crop and fertilizer recommendation: QA validation report</title><style>{CSS}</style></head><body>
<h1>Crop and fertilizer recommendation: QA validation report</h1>
<p class="sub">VRPS pilot, Modules 3 and 4, version 3.1.0. Tested on {time.strftime('%d %B %Y', time.strptime(SUM['run_at'], '%Y-%m-%d %H:%M:%S')).lstrip('0')}, working copy on commit {SUM['commit']} with {SUM['uncommitted_application_files']} changed or new files not yet committed.</p>
<p class="lead">The software does what its documentation says. The farming advice is not yet good enough to follow without an expert's check.</p>
<div class="tiles">{tiles}</div>
<p>{T['pass']} of the {decided} cases with a clear verdict passed ({pct(T['pass'] / decided)}). All {sum(C[k]['executed'] for k in code)} executed cases on functions, bad input, files, API, server and integration passed, and 5,000 random fertilizer programmes matched an independent recalculation. The {T['fail']} failures are mostly about the advice itself; {sev['High']} are rated high, {sev['Medium']} medium and {sev['Low']} low. Three matter most:</p>
<ol><li><b>Potash doses are wrong for some sensor readings.</b> The soil limits belong to K<sub>2</sub>O, while a sensor reading in mg/kg is normally K. {pct(M['m4_k_scale']['readings_with_another_level'] / M['m4_k_scale']['readings'])} of readings between 20 and 200 mg/kg get the wrong soil level.</li>
<li><b>The crop model is weaker in new states.</b> It is right in {pct(M['m3_unseen_states']['accuracy'])} of districts when their state is new to it, against the published {pct(M['m3_unseen_districts']['claimed'])} for new districts, and finds only {pct(M['m3_unseen_states']['recall']['finger'])} of finger millet districts.</li>
<li><b>Barnyard, proso and foxtail millet are often missed.</b> They were among the three millets shown at 3, 4 and 6 of 14 places where they are recorded. Three random millets would do as well or better.</li></ol>
<p>Nothing in the application was changed or repaired. A checksum of {SUM['application_files_checked']} files before and after the run shows no difference.</p>

<h2>1. What the verdicts mean</h2>
{table(["Verdict", "Meaning"], [[st("PASS"), "The actual result met the expected result written down for the case."], [st("FAIL"), "It did not."], [st("UNVERIFIED"), "The case ran, but the authorities disagree or no checkable source was found, so neither pass nor fail would be honest."], [st("NOT EXECUTED"), "The case needs a device, a sensor or a paid service that was not available."]], widths=["26mm", "auto"])}
<p>Each expected result has one of four bases. "Tester's criterion" is a limit set by the tester where the project states none, such as 500 ms for an API answer. The severity of a failure is the tester's judgement.</p>
{table(["Basis of the expected result", "Pass", "Fail", "Unverified"], [[n, basis[(k, "PASS")], basis[(k, "FAIL")], basis[(k, "UNVERIFIED")]] for k, n in (("external", "Outside authority (ICAR, universities, government, FAO, research)"), ("specification", "Project documentation and schema"), ("documented claim", "Accuracy published by the project"), ("QA criterion", "Tester's criterion"))], "r", ["100mm", "auto", "auto", "auto"])}

<h2 style="break-before:page;margin-top:0">2. Results by category</h2>
{key((SC["PASS"], "Pass"), (SC["UNVERIFIED"], "Unverified"), (SC["FAIL"], "Fail"), (SC["NOT EXECUTED"], "Not executed"))}
{table(["Category", "Designed", "Executed", "Pass", "Fail", "Unver.", "Not ex.", ""], [[k, *[C[k][q] for q in num], bar(C[k])] for k in order] + [["All", *[T[q] for q in num], ""]], "n", ["52mm", "15mm", "15mm", "11mm", "10mm", "12mm", "13mm", "auto"])}
{table(["Module", "Designed", "Executed", "Pass", "Fail", "Unver.", "Not ex."], [[n, *[SUM["by_module"][k][q] for q in num]] for k, n in (("M3 Crop", "Module 3, crop"), ("M4 Fertilizer", "Module 4, fertilizer"), ("Integration", "Dashboard, API and live server"), ("Performance", "Load and memory of the live server"))] + [["All", *[T[q] for q in num]]], "n")}
<p>"External" cases mostly use the authorities the project itself worked from. "Independent" cases use others: ICAR's Himalaya report, the government's district product list, NITI Aayog, TNAU's crop pages, soil laboratories and FAO's crop database. The project had used FAO only for little millet. The project's own {SUM['project_own_tests']['passed']} tests also ran, with the network blocked, and all passed. They are not in the counts above.</p>

<h2 style="break-before:page;margin-top:0">3. Findings</h2>
<p>The {T['fail']} failed cases, grouped by cause and ordered by severity. Nothing here has been fixed.</p>{find}

<h2>4. Crop recommendation: accuracy</h2>
<figure><figcaption>The model beats a fixed answer, except on places named in records</figcaption><p>Share of cases with the right first choice. For districts and states, right means the right group: pearl, finger or small millets. Lines show the 95% confidence interval.</p>{key(("#257de0", "Model"), ("#f47230", "Always the same millet"))}{accuracy()}</figure>
<p>The project's published figures were all reproduced: {pct(M['m3_holdout']['accuracy'], 1)} on held-out rows, {pct(M['m3_cv5']['mean'], 1)} in cross-validation, {pct(M['m3_unseen_districts']['accuracy'], 1)} on unseen districts and 91, 61 and 27 of 100 at real places. A plain map lookup, which takes the commonest millet of the five nearest known districts, reaches {pct(M['m3_unseen_states']['unseen_districts_map_lookup'], 1)} on new districts, the same as the model in that test, and {pct(M['m3_unseen_states']['map_lookup'], 1)} on new states.</p>
<figure><figcaption>Barnyard and proso millet are found less often than by chance</figcaption><p>Held-out real places where the millet is recorded, and how often it was among the three shown</p>{recall()}</figure>

<h2>5. Crop recommendation: outside sources</h2>
<p>The {new['n']} places below come from sources that the project did not use. Places, inputs and the pass rule were fixed before the first prediction. The weather is NASA POWER's June to September normal and the pH is from SoilGrids.</p>
{table(["District", "State", "Millet named", "Model's top 3", "Rank", "In training", "Source", "Verdict"], places, "", ["23mm", "27mm", "27mm", "auto", "10mm", "15mm", "13mm", "15mm"])}
<p>{new['top3']} of {new['n']} have the named millet in the top 3; {new['chance']:.0f} would be expected by chance. Of the {new['unseen_n']} places outside the training data, {new['unseen_top3']} pass. This result is weaker than it looks: {sum(r['accepted'] == ['finger_millet'] for r in new['rows'])} of the {new['n']} places are named for finger millet, and always answering finger, foxtail and kodo would also reach {new['best_constant_top3'][0]}.</p>
{table(["Other checks", "Expected", "Actual", "Verdict"], [["32 places named by ICAR and government records (M3-EXT)", "Named millet in the top 3", f"{old['top3']} of {old['n']}; {old['unseen_top3']} of {old['unseen_n']} outside the training districts", "25 pass, 7 fail"], ["Tamil Nadu districts, TNAU's lists (M3-IND-34)", "80% of the millets shown are listed for the district", e(ALL['M3-IND-34']['actual'].split(';')[0]), st(ALL['M3-IND-34']['status'])], ["FAO optimum of each millet (M3-IND-25 to 31)", "That millet in the top 3", "4 of 7; barnyard, pearl and proso are missed", "4 pass, 3 fail"], ["First choice inside FAO's absolute limits at real places (M3-IND-32)", "95%", e(ALL['M3-IND-32']['actual']), st(ALL['M3-IND-32']['status'])], ["The same for 5,000 random inputs (M3-IND-33)", "95%", f"{pct(1 - M['m3_fao_limits_grid']['outside'] / 5000)}", st(ALL['M3-IND-33']['status'])]], "", ["60mm", "42mm", "auto", "22mm"])}

<h2>6. Fertilizer recommendation: outside sources</h2>
<h3>Usual doses, N-P<sub>2</sub>O<sub>5</sub>-K<sub>2</sub>O in kg/ha</h3>
{table(["Crop", "Module 4", "ICAR-IIMR manual (S01)", "Potash verdict", "TNAU (S26)", "TNAU verdict"], doses, "", ["27mm", "19mm", "auto", "24mm", "35mm", "24mm"])}
<p>All eight N and P<sub>2</sub>O<sub>5</sub> doses are ones that ICAR publishes. The open question is potash for pearl, proso, barnyard and kodo millet, where the authorities differ.</p>
<figure><figcaption>Between the two scales, Module 4 rates potassium one level too low</figcaption><p>Soil level given for a sensor reading. The grey bands mark readings where the two differ. Elemental scale: 118 to 280 kg K/ha (S27).</p>{kscale()}</figure>
<h3>Soil limits, kg/ha for Medium</h3>
{table(["Nutrient", "Module 4", "Outside sources", "Verdict"], [["Nitrogen", "280 to 560", "280 to 560 in most states (S07); TNAU 240 to 480 (S04)", st(ALL['M4-REF-24']['status'])], ["Phosphorus", "10 to 25", "10 to 24.6 as P (S07); 22.9 to 56 as P<sub>2</sub>O<sub>5</sub>, which is 10.0 to 24.4 as P (S09, S28)", st(ALL['M4-REF-25']['status'])], ["Potassium, sensor", "140 to 336", "As K: 110 to 280 (S04), 118 to 280 (S27). As K<sub>2</sub>O: 144 to 336 (S09), 129.6 to 336 (S28), 136 to 337 (S29)", st(ALL['M4-IND-12']['status'])], ["Potassium, Soil Health Card", "140 to 336", "The same sources; it is not known whether the card prints K or K<sub>2</sub>O", st(ALL['M4-REF-26']['status'])], ["Low and High soils", "+25% and −25%", "+25% and −25% (S27)", st(ALL['M4-REF-28']['status'])]], "", ["38mm", "26mm", "auto", "24mm"])}
<h3>Prices, rupees per bag</h3>
{table(["Product", "Module 4", "Outside price", "Source", "Verdict"], [[x[0], f"{x[1]:,}", *x[2:]] for x in prices], "", ["34mm", "20mm", "auto", "22mm", "24mm"])}
<p>All seven product grades and the 60% potash of MOP agree with the Fertiliser Control Order (S03). Product, kilograms, top-ups and cost of {M['m4_recalculated']['fields']:,} random fields equal an independent recalculation from the published rules. The model picks the closest product for {pct(M['m4_random_needs'], 1)} of random needs. Whether choosing one product by nutrient proportion is good farming practice could not be confirmed: no authority was found that describes this method.</p>

<h2>7. Performance and interface</h2>
{table(["Measure", "Module 3", "Module 4", "Limit (tester's)"], perf, "", ["70mm", "32mm", "32mm", "auto"])}
{table(["Live server over HTTP", "Result", "Limit (tester's)", "Verdict"], [["1,200 requests from 16 clients", f"{h['errors']} errors, {h['per_s']} per second, 95th percentile {h['p95_ms']:.0f} ms", "0 errors, 500 ms", st(ALL['LIV-07']['status'])], ["36 first requests on three fresh servers", "36 correct; ready in " + ", ".join(f"{x:.1f}" for x in M['server_start_s']) + " s", "36 correct", st(ALL['LIV-01']['status'])], ["Farm report as PDF, with Hindi", f"{M['pdf_report_s']:.1f} s", "15 s", st(ALL['LIV-05']['status'])], ["Memory, connections reused", f"{M['server_memory_reused_connections']['after_warm_up_mb']} MB, flat over 6,000 requests", "30 MB growth", st(ALL['LIV-08']['status'])], ["Memory, a new connection each time", f"{M['server_memory_new_connections']['after_warm_up_mb']} MB, at most {max(M['server_memory_new_connections']['after_each_2000_requests_mb'])} MB", "30 MB growth", st(ALL['LIV-09']['status'])]], "", ["58mm", "auto", "32mm", "20mm"])}
<p>Measured on a laptop with {M['machine']['logical_cores']} logical cores and {M['machine']['ram_gb']:.0f} GB of memory, with server and clients on the same machine and about {M['background_cpu_percent_before']:.0f}% background load.</p>
<div class="shots"><div><div class="crop"><img style="margin:-17% 0 0 -179%" src="{img('04_fertilizer_en.png')}"></div><p>Fertilizer page in English: 28-28, 108 kg for 2 acres, as the server calculated (UI-06)</p></div><div><div class="crop"><img style="margin:-36% 0 0 -181%" src="{img('07_fertilizer_hi.png')}"></div><p>The same field in Hindi (UI-10)</p></div></div>
<p>The page was driven in a real browser in both languages, with the internet blocked. Results, messages for bad input, warnings and the farm report worked without script errors. The key file could not be downloaded, and the PDF maker neither ran scripts nor read local files.</p>

<h2>8. Unverified and not executed cases</h2>
{table(["Case", "Verdict", "What was checked", "Why it is open", "Who can settle it"], open_rows, "", ["19mm", "23mm", "42mm", "auto", "32mm"])}

<h2>9. How the test was done</h2>
<h3>What was tested</h3>
{table(["Part", "How it works"], [["Module 3, crop", "Takes N, P, K, pH, temperature, humidity and June to September rainfall, and ranks seven millets. The model combines extra trees (70%) and logistic regression (30%) with a vote from the fertilizer dose, and lowers the score of millets outside published ranges. Runs as ONNX."], ["Module 4, fertilizer", "Turns a soil test into the crop's need, picks one of seven products by nutrient proportion, then calculates kilograms, timing, top-ups and cost from a fixed table."], ["Dashboard", "FastAPI server and a web page in English and Hindi, with live weather, a range check and a PDF farm report."], ["Data", "Module 3: 2,100 dataset rows, 1,278 rows of real places, 100 held-out places. Module 4: 14,000 rows, of which 3,583 have different N-P-K. The origin of both main datasets is not recorded."], ["Main packages", ", ".join(f"{k} {v}" for k, v in SUM["packages"].items()) + f"; Python {SUM['python']}"]], "", ["34mm", "auto"])}
<h3>Safeguards</h3>
<ul><li>The harness only reads the application. It ran in the project's own Python environment, with its extra packages kept outside the project.</li>
<li>The Gemini key was removed from every test process, and no request was sent to Gemini.</li>
<li>To test the harness itself, {M['mutation']['planted']} faults were planted one at a time in a temporary copy, such as swapped soil factors or mixed-up acres and hectares. It caught all {M['mutation']['caught']}. A first try missed one, and a stricter case (M3-EDG-22) was added for it.</li></ul>
<h3>Limits of this validation</h3>
<ul><li>No field trial, soil laboratory or agronomist took part. Agreement with a published source shows that advice is plausible, not that it raises yield.</li>
<li>Sources name the millets of a district; they do not say that other millets fail there. A miss is a warning sign, not proof of bad advice.</li>
<li>FAO gives yearly rain, while the model uses June to September rain. FAO comparisons are therefore approximate.</li>
<li>{len(only)} of the {len([k for k in SRC if k[0] == 'S'])} outside sources could be read only as search extracts ({", ".join(only)}). The appendix marks them.</li>
<li>The groups of 14 or 15 places per millet are small, so those shares are indications.</li>
<li>An earlier test run is kept in qa_validation/. Its 293 application cases were run again here with the same verdicts; {len(APP) - 293} cases are new.</li></ul>

<div class="land"><h2 style="margin-top:0">Appendix A. All test cases, expected against actual</h2><p>Long texts are shortened here. results/test_results.csv holds the full text, the severity, the basis and the notes.</p>
<table><colgroup><col style="width:17mm"><col style="width:52mm"><col style="width:46mm"><col style="width:52mm"><col><col style="width:21mm"><col style="width:16mm"></colgroup><thead><tr><th>Case</th><th>What was tested</th><th>Input</th><th>Expected</th><th>Actual</th><th>Verdict</th><th>Source</th></tr></thead><tbody>{app_rows}</tbody></table>
<h2>Appendix B. Checks of the harness itself</h2><p>Not part of the totals.</p>{table(["Case", "What was tested", "Actual", "Verdict"], self_rows, "", ["17mm", "90mm", "auto", "21mm"])}
<h2>Appendix C. Sources</h2>{table(["No.", "Source", "Type", "How it was read", "Used for", "Address"], [[k, e(v["title"]), e(v["type"]), e(v["access"]), e(v["used_for"]), e(v["url"])] for k, v in SRC.items()], "src", ["10mm", "68mm", "26mm", "50mm", "55mm", "auto"])}
<h2>Appendix D. Running it again</h2><p>From the pilot folder, in the project's environment, with the packages of qa_independent/requirements-qa.txt. The run takes about {SUM['seconds'] / 60:.1f} minutes.</p>
<div class="code">python qa_independent/run_all.py\npython qa_independent/report/build_report.py</div></div>
</body></html>"""
out = QA / "report" / "VRPS_Crop_Fertilizer_QA_Report.pdf"
with tempfile.TemporaryDirectory(prefix="qa_report_", ignore_cleanup_errors=True) as tmp:
    f = Path(tmp) / "report.html"; f.write_text(BODY, encoding="utf-8"); g = Page(project_report.find_browser())
    try:
        g.cmd("Page.navigate", url=f.as_uri()); g.wait("document.readyState === 'complete' && document.title.startsWith('Crop')"); g.js("document.fonts.ready.then(() => 1)")
        out.write_bytes(base64.b64decode(g.cmd("Page.printToPDF", printBackground=True, preferCSSPageSize=True, generateTaggedPDF=True, generateDocumentOutline=True)["data"]))
    finally: g.close()
print(out.name, f"{out.stat().st_size / 1e6:.1f} MB")
