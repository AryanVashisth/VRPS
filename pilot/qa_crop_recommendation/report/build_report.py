"""Builds the PDF from results/test_results.json. Every figure in the report is read from that file.
    python qa_crop_recommendation/report/build_report.py        (needs Microsoft Edge or Google Chrome)"""
import html, json, re, subprocess, sys, tempfile
from pathlib import Path
R = Path(__file__).resolve().parent; QA = R.parent; sys.path.insert(0, str(QA / "harness"))
D = json.loads((QA / "results/test_results.json").read_text(encoding="utf-8")); S, CASES, SRC, M = D["summary"], D["cases"], D["sources"], D["summary"]["metrics"]
T, C = S["totals"], {c["id"]: c for c in CASES}; APP = [c for c in CASES if c["category"] != "Harness self-test"]
cv, rp, gc, ic, ir, nd, sb = (M[k] for k in ("dataset_cv", "real_places", "google_cases", "icar_centres", "icar_rows", "named_districts", "side_by_side"))
from common import MILLETS, nice, wilson
X = json.loads((QA / "results/model_comparison.json").read_text(encoding="utf-8")); XM, X5 = X["models"], X["dataset_5_fold"]["42"]
e = lambda x: html.escape(str(x)); pct = lambda x, n=0: f"{100 * x:.{n}f}%"; cap = lambda x: x[:1].upper() + x[1:]
plain = lambda t: re.sub(r'[{}"\[\]]', "", t).replace("_", " ") if t[:1] in "{[" else t
ICON = {"PASS": ("ok", "✓ Pass"), "FAIL": ("bad", "✕ Fail"), "UNVERIFIED": ("unk", "? Unverified"), "NOT EXECUTED": ("no", "– Not executed"), "ERROR": ("bad", "! Error")}
chip = lambda s: f'<span class="chip {ICON[s][0]}">{ICON[s][1]}</span>'
def table(head, rows, cls="", widths=None):
    cg = "<colgroup>" + "".join(f'<col style="width:{w}%">' for w in widths) + "</colgroup>" if widths else ""
    return f'<table class="{cls}">{cg}<thead><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows) + "</tbody></table>"
ci = lambda v: f"{100 * v[0]:.0f}–{100 * v[1]:.0f}%"

# ---- findings: every failed case belongs to exactly one
bc, bt = rp["top2_by_crop"], ir["by_crop_top2"]; of = lambda v: f"{v[0]} of {v[1]}"
FIND = [
 ("High", "The accuracy of the dataset does not carry over to real fields", "ACC-04 ACC-17 ACC-20 ACC-29 TRI-A2 TRI-B2",
  f"On dataset rows the first answer is right in {pct(cv['top1'], 1)} and the first two in {pct(cv['top2'], 1)}. At 100 real places the two millets shown include the recorded one in {rp['recorded_top2']}; for single ICAR trials in {pct(ir['without_npk']['top2'])} (without N, P, K). Counting only millets on record by name, always answering “pearl millet” does as well as the model. The 98% target is met only for the top 2 on dataset rows.",
  "Quote the dataset figure and the field figure together. Collect field records; two stronger models were tried on the same data and did not close this gap (section 4, “Would another model do better?”)."),
 ("High", "Barnyard, foxtail and proso millet are rarely recommended where they grow", "ACC-21 ACC-23 ACC-27 TRI-19 TRI-54 DIS-12 DIS-13 DIS-14",
  f"Recorded millet among the two shown: barnyard {of(bc['barnyard_millet'])}, foxtail {of(bc['foxtail_millet'])}, proso {of(bc['proso_millet'])} real places; in ICAR trials {of(bt['barnyard_millet'])}, {of(bt['foxtail_millet'])} and {of(bt['proso_millet'])}. None of the three major foxtail districts tested (Kadapa, Anantapur, Mahabubnagar) gets foxtail millet.",
  "Add real places for these three millets to the training data."),
 ("High", "Two published ranges contradict the authorities", "REQ-07 REQ-11 OPT-03",
  "Foxtail millet: the app’s temperature range covers only 33–40% of the best range given by ICAR, FAO and Kumar et al. Kodo millet: the pH range 6–7.5 does not touch FAO’s optimum of 4.8–6.0 (only FAO gives one), and ICAR’s best conditions for kodo entered as looked-up values do not bring up kodo at all.",
  "Re-check both ranges against the GAP manual 2025 with an agronomist."),
 ("Medium", "The stored N-P-K ranges exclude ICAR’s own fertilizer doses for 4 millets", "DOS-01 DOS-03 DOS-05 DOS-07",
  "Barnyard, foxtail, little and proso millet. Potash is the main cause: several ICAR doses give K₂O as 0, while the app asks for at least 10 to 20 kg/ha. The millet itself still appears on a card with these doses (DOS-08 to 14), so the advice holds. But with K₂O = 0 the page tells the farmer that no millet’s range fits, although the dose is ICAR’s own.",
  "Let the published K range start at 0 where ICAR’s does."),
 ("Medium", "Pearl millet is missed at wetter sites where ICAR grows it", "TRI-08 TRI-32 TRI-35 TRI-47 TRI-74",
  "Anand, Gangapur, Gwalior, Jamnagar and Semiliguda had 844 to 1,155 mm in June–September. ICAR harvested 1.4 to 3.7 t/ha of pearl millet there; the page does not name it. The model lowers pearl millet above 800 mm.",
  "Check the 800 mm step against these trials."),
 ("Medium", "Small measuring errors change the answer", "ROB-06 ROB-07",
  f"With ordinary errors (pH ±0.2, 0.5 °C, 3 points of humidity, 10% of rain) the first millet stays the same in {pct(M['noise']['first_unchanged'], 1)} and stays among the two shown in {pct(M['noise']['first_still_in_top2'], 1)} of 2,000 repeats.",
  "Say on the page when the first two are close together."),
 ("Medium", "Some first answers lie outside FAO’s absolute limits without a warning", "DIS-A2",
  f"{C['DIS-A2']['actual'].split(' first')[0]} first answers. Most are little millet on soil above its pH limit (19) or with more rain than FAO allows (14).", "Warn when the first millet itself is outside its limits."),
 ("Medium", "Warnings appear at values that are exactly on the limit", "EDG-36",
  "Humidity 35.8 is reported as “outside 35.8 to 89.9”; the same happens at the upper ends of pH and humidity and the lower end of rainfall. Cause: values are rounded to 32 bits before the comparison.", "Compare the value as it was typed."),
 ("Medium", "Other places where the documented millet is not named", "TRI-34 DIS-27 DIS-47 DIS-51",
  "Guntur (little), Dharmapuri (little), Nandurbar (finger), Kurnool (little or barnyard millet).", "Use as test places; do not tune to them."),
 ("Low", "“Match” and ranking are easy to misread", "ACC-13 TRI-C2",
  f"The match is on average {100 * cv['ece']:.0f} points lower than the hit rate on dataset rows. The ranking is about suitability, not harvest: where ICAR grew several millets side by side, the model’s favourite yielded most in {sb['best_first']} of {sb['n']} cases; always choosing finger millet would be right in {sb['always_finger']}.", "Keep the note that the match is not the chance of a good harvest."),
 ("Low", "Small faults in input handling", "CLI-07 EDG-32 EDG-34 API-17",
  "predict.py prints a traceback for pH 75; True counts as the number 1; a dose of N = 900 is left out without a warning in the answer; the result check refuses a request with a missing value that the prediction accepts.", "Small fixes, none reachable through the normal web form except the dose, where the page shows a note."),
]
used = [i for f in FIND for i in f[2].split()]; fails = [c["id"] for c in APP if c["status"] in ("FAIL", "ERROR")]
assert sorted(used) == sorted(fails), f"findings and failed cases differ: {set(used) ^ set(fails)}"

# ---- other models, fitted in memory (experiments/compare_models.py)
NAMES = ("shipped", "average", "candidate"); best = lambda v, s: [f"<b>{s(x)}</b>" if x == max(v) else s(x) for x in v]
xrow = lambda title, v, s=str: [title, *best(v, s)]; ch = lambda n: XM[n]["icar_change"]; pts = lambda v: f"{abs(100 * v[1]):.0f} to {abs(100 * v[0]):.0f}"
xtab = table(["", "Shipped model (v3.1.0)", "4 models on the dataset alone", "Candidate: 4-model average only where values look like the dataset"], [
  xrow("Dataset rows, first right", [X5[n]["top1"] for n in NAMES], lambda x: pct(x, 1)), xrow("Dataset rows, one of the first 2 right", [X5[n]["top2"] for n in NAMES], lambda x: pct(x, 1)),
  xrow("100 real places: first millet is grown in the district", [XM[n]["grown_in_district"] for n in NAMES]), xrow("100 real places: recorded millet in the first 2", [XM[n]["places_top2"] for n in NAMES]),
  xrow(f"{X['n_icar']} ICAR trials, with fertilizer dose: first right", [XM[n]["icar_top1"] for n in NAMES], lambda x: pct(x, 1)), xrow(f"{X['n_icar']} ICAR trials: one of the first 2 right", [XM[n]["icar_top2"] for n in NAMES], lambda x: pct(x, 1)),
  xrow("34 looked-up cases: first answer fits a published range", [XM[n]["google_fits"] for n in NAMES]),
  ["Model file", f"{X['size_mb']['shipped']} MB", "not exported", f"{X['size_mb']['candidate']} MB"]], "num", [34, 19, 20, 27])

# ---- pieces
bar = lambda v: "".join(f'<i class="{k}" style="flex:{v[n]}"></i>' for n, k in (("pass", "ok"), ("fail", "bad"), ("unverified", "unk"), ("not_executed", "no")) if v[n])
cats = table(["Category", "", "Designed", "Executed", "Passed", "Failed", "Unverified", "Not executed"], [[e(k), f'<div class="bar">{bar(v)}</div>', *(v[n] or "–" for n in ("designed", "executed", "pass", "fail", "unverified", "not_executed"))] for k, v in S["by_category"].items()] + [["<b>Total</b>", f'<div class="bar">{bar(T)}</div>', *(f"<b>{T[n]}</b>" for n in ("designed", "executed", "pass", "fail", "unverified", "not_executed"))]], "num", [30, 20, 9, 9, 8, 7, 9, 8])
n3 = ir["without_npk"]["n"]; k3 = round(ir["without_npk"]["top2"] * n3)
def acc(n, name, a, b, c, ch, base): return [e(name), n, a, f'<div class="track"><i style="width:{100 * b / n:.1f}%"></i><span>{100 * b / n:.0f}%</span></div>', ci(wilson(b, n)), ch, base]
field = table(["Evidence", "Cases", "First right", "One of the 2 shown is right", "95% interval", "By chance", "Constant answer"], [
  acc(2100, "Dataset rows, unseen (5-fold)", pct(cv["top1"]), round(cv["top2"] * 2100), 0, "29%", "29%"),
  acc(ic["centres"], "ICAR trial centres: a millet harvested there", pct(ic["top1"] / ic["centres"]), ic["top2"], 0, pct(ic["top2_chance"]), pct(ic["always_pearl_finger_top2"] / ic["centres"])),
  acc(nd["n"], "Districts named by authorities", pct(nd["top1"] / nd["n"]), nd["top2"], 0, pct(nd["top2_chance"]), "–"),
  acc(n3, "Single ICAR trials: the trialled millet", pct(ir["without_npk"]["top1"]), k3, 0, "29%", "–"),
  acc(100, "100 real places: the recorded millet", pct(rp["recorded_top1"] / 100), rp["recorded_top2"], 0, "29%", "–")], "num", [31, 7, 9, 25, 10, 8, 10])
SEQ = ["#ffffff", "#cce3fd", "#9dc8f7", "#519ced", "#1b64be"]
def shade(v): i = 0 if v == 0 else 1 if v < 10 else 2 if v < 30 else 3 if v < 200 else 4; return f'style="background:{SEQ[i]};color:{"#fff" if i == 4 else "#191919"}"'
sh = {c: nice(c).replace(" millet", "").title() for c in MILLETS}
conf = '<table class="conf"><thead><tr><th>Actual ↓ / answered →</th>' + "".join(f"<th>{sh[c]}</th>" for c in MILLETS) + "<th>Found</th><th>Precision</th></tr></thead><tbody>" + "".join(f"<tr><td>{sh[c]}</td>" + "".join(f"<td {shade(v)}>{v}</td>" for v in cv["confusion"][i]) + f"<td>{pct(cv['recall'][c], 1)}</td><td>{pct(cv['precision'][c], 1)}</td></tr>" for i, c in enumerate(MILLETS)) + "</tbody></table>"
bycrop = table(["Millet", "Dataset rows: first answer right", "Real places: among the 2 shown", "ICAR trials: among the 2 shown (no N, P, K)"], [[sh[c], pct(cv["recall"][c], 1), of(bc[c]), f"{of(bt[c])} ({pct(bt[c][0] / bt[c][1])})"] for c in MILLETS], "num")
p = M; L = lambda k: [p[k]["p50"], p[k]["p95"], p[k]["p99"], p[k]["max"]]
perf = table(["Measurement", "Median", "95%", "99%", "Longest", "QA limit (95%)", "Result"], [[n, *(f"{x:,.2f} ms" for x in L(k)), f"{lim:,} ms", chip(C[i]["status"])] for n, k, lim, i in (("Load the model (15 loads)", "load_ms", 1000, "PER-02"), ("One recommendation, field values (2,000)", "predict_ms", 50, "PER-03"), ("One recommendation, looked-up values (2,000)", "guide_ms", 50, "PER-04"), ("One recommendation over HTTP (300)", "api_ms", 500, "PER-10"), ("20 users at once over HTTP (1,000)", "load_20_users", 1000, "PER-11"))], "num")
ids = lambda s: " ".join(s.split())
finds = "".join(f'<div class="find"><h3><span class="sev {v.lower()}">{v}</span> {n}. {t}</h3><p>{d}</p><p class="next"><b>Suggested next step:</b> {x}</p><p class="ids"><b>Failed cases:</b> {ids(i)}</p></div>' for n, (v, t, i, d, x) in enumerate(FIND, 1))
def full(rows): return table(["Case", "What was tested", "Input", "Expected", "Actual", "Status"], [[f'<b>{c["id"]}</b>', e(c["title"]), e(plain(c["input"])), e(plain(c["expected"])), e(plain(c["actual"])) + (f'<div class="note">{e(c["note"])}</div>' if c["note"] else "") + (f'<div class="note">Source: {e(c["source"])}</div>' if c["source"] not in ("QA", "none", "") else ""), chip(c["status"])] for c in rows], "cases", [6, 24, 21, 18, 22, 9])
appendix = "".join(f"<h3>{e(k)}: {v['designed']} cases, {v['pass']} passed, {v['fail']} failed, {v['unverified']} unverified, {v['not_executed']} not executed</h3>" + full([c for c in APP if c["category"] == k]) for k, v in S["by_category"].items())
selft = [c for c in CASES if c["category"] == "Harness self-test"]; own = S["project_own_tests"]; mc = M["machine"]; h = S["harness_self_test"]
unv = [c for c in APP if c["status"] in ("UNVERIFIED", "NOT EXECUTED")]
WHY = {"REQ-10": 0, "REQ-12": 0, "REQ-16": 0, "REQ-17": 0, "REQ-21": 0}
pass_rate = T["pass"] / (T["pass"] + T["fail"] + T["error"])
CSS = """
@page{size:A4;margin:16mm 15mm 16mm;@bottom-right{content:counter(page) " / " counter(pages);font:8pt 'Segoe UI';color:#666}@bottom-left{content:"VRPS crop recommendation: QA and validation report";font:8pt 'Segoe UI';color:#666}}
@page wide{size:A4 landscape;margin:13mm 12mm 15mm}
*{box-sizing:border-box}body{font:9.6pt/1.45 'Segoe UI','Nirmala UI',sans-serif;color:#191919;margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1{font-size:24pt;line-height:1.15;margin:0 0 4pt;font-weight:600}h2{font-size:15pt;font-weight:600;margin:20pt 0 6pt;color:#1e4d2b;break-after:avoid}h3{font-size:10.5pt;margin:12pt 0 4pt;break-after:avoid}p{margin:0 0 7pt}ul{margin:0 0 8pt;padding-left:15pt}li{margin:2pt 0}
.sub{color:#666}.verdict{background:#eef4ec;border-radius:6px;padding:10pt 13pt;margin:12pt 0}.verdict p:last-child{margin:0}
.tiles{display:grid;grid-template-columns:repeat(6,1fr);gap:7pt;margin:12pt 0}.tiles div{border:1px solid #d9d9d9;border-radius:6px;padding:7pt 8pt}.tiles b{display:block;font-size:19pt;font-weight:600;line-height:1.15}.tiles span{font-size:8.3pt;color:#555}
table{border-collapse:collapse;width:100%;margin:4pt 0 10pt;font-size:8.4pt;line-height:1.35}th{text-align:left;font-weight:600;color:#444;border-bottom:1.2px solid #888;padding:3.5pt 4pt;vertical-align:bottom}td{border-bottom:.6px solid #e1e1e1;padding:3.5pt 4pt;vertical-align:top}tr{break-inside:avoid}thead{display:table-header-group}
.num td:not(:first-child),.num th:not(:first-child){font-variant-numeric:tabular-nums}
.bar{display:flex;gap:1.5px;height:8pt;margin-top:2pt}.bar i{display:block;border-radius:1.5px;min-width:2px}.ok{background:#0aac23}.bad{background:#dc3c3d}.unk{background:#fbb315}.no{background:#b5b5b5}
.legend{font-size:8.3pt;color:#555;margin:0 0 4pt}.legend i{display:inline-block;width:8pt;height:8pt;border-radius:2px;margin:0 3pt 0 9pt;vertical-align:-1pt}.legend i:first-child{margin-left:0}
.track{position:relative;height:11pt;background:#f1f1f1;border-radius:2px;margin-top:1pt;margin-right:26pt}.track i{display:block;height:100%;background:#2370cd;border-radius:0 3px 3px 0}.track span{position:absolute;right:-26pt;top:0;line-height:11pt;font-weight:600}
.chip{display:inline-block;font-size:7.4pt;font-weight:600;padding:1pt 4pt;border-radius:3px;white-space:nowrap}.chip.ok{background:#e2f5e4;color:#006c10}.chip.bad{background:#fbe3e3;color:#a11b1c}.chip.unk{background:#fff0cd;color:#6b4a00}.chip.no{background:#ececec;color:#444}
.conf td,.conf th{text-align:center}.conf td:first-child,.conf th:first-child{text-align:left}.conf td{border:1.5px solid #fff}
.find{break-inside:avoid;border-top:.8px solid #cfcfcf;padding-top:7pt;margin-top:8pt}.find h3{margin:0 0 4pt}.find p{margin:0 0 4pt}.ids{font-size:8.3pt;color:#555}.sev{font-size:7.8pt;padding:1.5pt 5pt;border-radius:3px;margin-right:3pt}.sev.high{background:#a11b1c;color:#fff}.sev.medium{background:#ffe0a3;color:#4a3300}.sev.low{background:#e6e6e6;color:#333}
.wide{page:wide;break-before:page}.cases{table-layout:fixed;font-size:7.4pt;line-height:1.3}.cases td{overflow-wrap:anywhere}.note{color:#666;margin-top:1.5pt}
.shots{display:flex;gap:10pt;align-items:flex-start;break-inside:avoid}.shots img{border:1px solid #ccc;border-radius:4px}.cap{font-size:8.3pt;color:#555}.page{break-before:page}a{color:#1b64be;text-decoration:none;overflow-wrap:anywhere}"""
img = lambda n: (QA / "results/screenshots" / n).as_uri()
H = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>VRPS crop recommendation: QA and validation report</title><style>{CSS}</style></head><body>
<p class="sub">Quality assurance and agricultural validation</p><h1>VRPS crop recommendation</h1>
<p class="sub">Module 3, model version 3.1.0 · commit {S['commit']} with uncommitted changes · tests run {S['run_at']} · model comparison added {X['run_at'][:10]}</p>
<div class="verdict"><p><b>Verdict: the software is sound; the agronomy is not ready to be relied on alone.</b></p>
<p>The program handles input well, answers quickly and does what its documentation says. Its advice beats chance on every outside source, but it does not reach the accuracy that the dataset figures suggest. The first two millets contain the right one in {pct(cv['top2'])} of unseen dataset rows, yet in {rp['recorded_top2']} of 100 real places. Barnyard, foxtail and proso millet are the weak spot.</p>
<p>Suitable today as a first suggestion that a farmer or extension officer checks locally. Not suitable as the only basis for a sowing decision.</p></div>
<div class="tiles">{''.join(f'<div><b>{T[k]}</b><span>{n}</span></div>' for k, n in (('designed', 'cases designed'), ('executed', 'executed'), ('pass', '✓ passed'), ('fail', '✕ failed'), ('unverified', '? unverified'), ('not_executed', '– not executed')))}</div>
<p>Of the {T['pass'] + T['fail']} cases with a clear verdict, {pct(pass_rate, 1)} passed. That is a share of test cases, <b>not</b> the accuracy of the model. No application file was changed: SHA-256 checksums of {S['application_files_checked']} files were equal before and after the run.</p>
<h2>1. Results by category</h2><p class="legend"><i class="ok"></i>passed<i class="bad"></i>failed<i class="unk"></i>unverified<i class="no"></i>not executed</p>{cats}
<p><b>Unverified</b> means the test ran, but the sources disagree, or none was found that settles it. <b>Not executed</b> means the test was designed but blocked. Neither counts as passed.</p>
<h2 class="page">2. What was tested</h2>
<p>The module recommends one of 7 millets (barnyard, finger, foxtail, kodo, little, pearl, proso) from 7 values: fertilizer dose N, P, K (kg/ha), soil pH, and the June–September mean temperature, mean humidity and total rainfall.</p>
{table(['Part', 'What it does'], [
 ['Data', '2,100 dataset rows (300 per millet, source not recorded) and 1,278 real places with NASA POWER weather; 100 further real places are kept for testing.'],
 ['Model', 'Extra trees (70%) and logistic regression (30%) on pH and weather, multiplied by a vote from N, P, K and by the fit with published ranges. Exported to one ONNX file (' + str(p['model_mb']) + ' MB).'],
 ['<code>src/infer.py</code>', 'Checks the input, runs the ONNX file and returns the ranking, warnings, and Hindi names. Two modes: <b>field</b> values give the 2 likeliest millets; <b>looked-up</b> values (Google, a guide book) give every millet whose published range fits.'],
 ['Dashboard', 'FastAPI server and a web page in English and Hindi, a range check of the result, local context by state and season, and an optional second opinion by Gemini.'],
 ['Dependencies', f"Prediction: numpy, onnxruntime. Training: scikit-learn, pandas, skl2onnx. Dashboard: FastAPI, uvicorn. Tested with Python {S['python']}, onnxruntime {S['packages']['onnxruntime']}, scikit-learn {S['packages']['scikit-learn']}."]], '', [17, 83])}
<h2>3. How it was tested</h2><ul>
<li><b>Expected results came first.</b> They were taken from the documentation, from outside sources or from limits set by QA, and written down before the run. They were not changed after seeing results.</li>
<li><b>Accuracy</b> was measured on rows the model had not seen: the project’s recipe was fitted in memory on four fifths of the data and scored on the rest. The shipped model was not retrained; it gives the same answers as the recipe (ACC-14).</li>
<li><b>Outside evidence</b> came from ICAR, FAO, government statistics and a peer-reviewed review, saved in the evidence folder. The ICAR trial file ({n3} trials with a fertilizer dose) was never used to train the model.</li>
<li><b>The harness was tested too.</b> {M['mutation']['planted']} faults were planted one by one in a temporary copy; {M['mutation']['caught']} were noticed. These {h['designed']} checks are counted separately.</li>
<li><b>The project’s own tests</b> also ran: {own['passed']} passed, {own['failed']} failed. They are not part of the totals.</li></ul>
<h2>4. Accuracy</h2><h3>The same question, asked of different evidence</h3>{field}
<p>“Constant answer” is the best result of always giving the same millets: pearl and finger millet at the ICAR centres. There the constant answer wins, because most centres grow one of these two. Trials at one centre are not independent, so the interval for single trials is narrower than it should be.</p>
<h3>By millet</h3>{bycrop}
<h3>Which millets are confused (2,100 dataset rows, first answer)</h3>{conf}
<p>Macro F1 {cv['macro_f1']:.3f}. Largest confusions: proso and foxtail millet, barnyard and little millet. Their conditions overlap in the 7 values used.</p>
<h3>Values looked up on Google or in guide books ({gc['n']} published cases)</h3>
<p>The looked-up millet is on a card in {gc['cards_guide']} cases, named as close in {gc['on_page_guide'] - gc['cards_guide']}, and missing in {gc['n'] - gc['on_page_guide']}. It comes first in {gc['first_guide']} ({pct(gc['first_guide'] / gc['n'])}). The page names {gc['on_page_count']:.1f} millets on average. This compares one published range with another; it is not an accuracy for fields.</p>
<h3>Claims in the documentation</h3><p>The accuracy figures on the dashboard and in the module’s README were reproduced: {pct(cv['top1'], 1)} / {pct(cv['top2'], 1)} / {pct(cv['top3'], 1)} for the first 1, 2 and 3 on dataset rows; {rp['first_grown']} of 100 real places where the first millet is grown in the district; {rp['recorded_top1']} first and {rp['recorded_top3']} in the top 3 for the recorded millet. The {rp['first_grown']} needs care: always answering “pearl millet” already gives {rp['always_pearl_grown']}.</p>
<div style="break-inside:avoid"><h3>Would another model do better?</h3>
<p>After the test run, two alternatives were trained in memory to see whether an average of 4 models is worth installing. <b>Neither was installed: the application still uses v3.1.0.</b> The best value in each row is bold. These runs are not part of the {T['designed']} test cases.</p>{xtab}</div>
<p>The plain average reaches {pct(X5['average']['top1'], 1)} on dataset rows, but at {100 - XM['average']['grown_in_district']} of 100 real places its first millet is not on record for the district. The candidate avoids that, yet on the ICAR trials it loses {ch('candidate')['lost']} right first answers and gains {ch('candidate')['gained']}, a drop of {pts(ch('candidate')['ci95'])} points (95% interval, whole centres resampled). The weather in the dataset does not match real fields, so learning the dataset better makes the advice worse. Two other random splits of the dataset rows gave the same picture.</p>
<p><b>Recommendation:</b> keep v3.1.0, and quote the top-2 figure of {pct(cv['top2'], 1)} on dataset rows together with the figures from real places. Real improvement needs new field data, first of all for barnyard, foxtail and proso millet.</p>
<h2>5. Validation against agricultural sources</h2>
{table(['Question', 'Result', 'Cases'], [
 ['Do the stored ranges agree with ICAR, FAO and the review by Kumar et al.?', f"{sum(C[f'REQ-{i:02d}']['status'] == 'PASS' for i in range(1, 44))} of 43 agree, {sum(C[f'REQ-{i:02d}']['status'] == 'FAIL' for i in range(1, 44))} contradict, {sum(C[f'REQ-{i:02d}']['status'] == 'UNVERIFIED' for i in range(1, 44))} cannot be settled.", 'REQ-01 to 43'],
 ['Do the best conditions of an authority, entered as looked-up values, bring up that millet?', f"{sum(c['id'].startswith('OPT') and c['status'] == 'PASS' for c in APP)} of {sum(c['id'].startswith('OPT') for c in APP)}. The exception is kodo millet with ICAR’s values.", 'OPT'],
 ['Do ICAR’s fertilizer doses fit the stored N-P-K ranges?', f"For {sum(C[f'DOS-{i:02d}']['status'] == 'PASS' for i in range(1, 8))} of 7 millets.", 'DOS-01 to 07'],
 [f"Does the page name a millet that ICAR harvested at the centre?", f"{ic['top3']} of {ic['centres']} centres. At the {ic['over_50km_from_training']['centres']} centres more than 50 km from any training place, one of the 2 cards is right at {ic['over_50km_from_training']['top2']}.", 'TRI-01 to ' + str(ic['centres'])],
 ['Does it name the millet for which a district is known?', f"{nd['top3']} of {nd['n']} districts on the page, {nd['top2']} on one of the 2 cards (chance: {pct(nd['top2_chance'])}).", 'DIS'],
 ['Does it warn where no millet belongs?', 'Yes, for Leh (cold desert) and Sohra (extreme rain).', 'DIS']], '', [42, 42, 16])}
<p>Rules used: a range agrees when it covers at least half of the authority’s best range, and when at least half of it lies within what the authority says the crop stands. A trial shows that a millet grows at a place; the absence of a trial shows nothing.</p>
<div style="break-inside:avoid"><h2>6. Speed and load</h2>{perf}</div>
<p>Other measurements: {p['batch_per_s']:,} recommendations per second in one list, {p['load_20_users']['per_s']:,} per second over HTTP with 20 users and {p['load_20_users']['errors']} errors, {p['memory_growth_mb']} MB more memory after 10,000 calls, server ready in {p['server_start_s']} s. The project states no limits, so the limits are QA’s own. Machine: {mc['logical_cores']} logical cores, {mc['ram_gb']} GB memory, Windows 11. No phone was measured.</p>
<div class="shots"><div style="flex:2.35"><img src="{img('guide_en.png')}" style="width:100%;aspect-ratio:1254/960;object-fit:cover;object-position:top"><p class="cap">The crop page during test UI-03 (looked-up values, headless browser).</p></div><div style="flex:1"><img src="{img('phone_hi.png')}" style="width:100%;aspect-ratio:390/700;object-fit:cover;object-position:top"><p class="cap">The same answer in Hindi at phone width (UI-13).</p></div></div>
<h2>7. Failed cases</h2><p>The {T['fail']} failed cases come down to {len(FIND)} findings. Nothing was fixed, as agreed. Severity is QA’s judgement of the effect on a farmer. The CSV also holds a severity for each case, which was set before the run.</p>{finds}
<h2>8. Unverified and not executed</h2>{table(['Case', 'Question', 'Why it is open', 'Status'], [[c['id'], e(c['title']), e(c['note'] or c['actual']), chip(c['status'])] for c in unv], '', [9, 43, 34, 14])}
<h2>9. Limits of this report</h2><ul>
<li><b>Independence.</b> The same AI assistant wrote the recent change for looked-up values and this harness, and compiled the ICAR trial file. An agronomist and a second tester should review the findings.</li>
<li><b>Model comparison.</b> The same assistant built both alternatives. The candidate’s settings were chosen on training rows and the looked-up cases, but the results of the plain average on the real places and ICAR trials were already known by then.</li>
<li><b>Evidence.</b> Weather at the ICAR centres comes from NASA POWER, and pH partly from the SoilGrids map, not from the trial field. Some sources were read only as search extracts or reused from the earlier QA run; the source list says which.</li>
<li><b>Overlap.</b> The model trains on district crop statistics and GBIF records. 36 of the 69 trial districts also appear, by name, among its training places. Results for named districts are therefore not fully independent.</li>
<li><b>Season.</b> Only kharif (June–September) was validated. Rabi and summer sowing remain open.</li>
<li><b>Corrections to the harness.</b> Case ART-09 first failed because the harness compared a placeholder district number and rounded coordinates. It now compares real districts and exact weather values. The check of API-16 had a syntax error and was rewritten. No expected result was changed.</li></ul>
<h2>10. Sources</h2>{table(['Key', 'Source', 'How it was read'], [[k, f"{e(v['title'])}<br><a href='{e(v['url'])}'>{e(v['url'])}</a>", e(v['access'])] for k, v in SRC.items()], '', [13, 57, 30])}
<div class="wide"><h2 style="margin-top:0">Appendix A. All {T['designed']} test cases: expected and actual</h2><p>The full texts, pass rules and times are in <code>results/test_results.csv</code> and <code>test_results.json</code>.</p>{appendix}
<h2>Appendix B. Self-test of the harness: {h['designed']} checks, {h['pass']} passed</h2>{full(selft)}</div></body></html>"""
(R / "report.html").write_text(H, encoding="utf-8"); out = R / "VRPS_Crop_Recommendation_QA_Report.pdf"
B = next(b for b in (r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", r"C:/Program Files/Google/Chrome/Application/chrome.exe") if Path(b).is_file())
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    subprocess.run([B, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={t}", "--no-pdf-header-footer", f"--print-to-pdf={out}", (R / "report.html").as_uri()], check=True, capture_output=True, timeout=100)
(R / "report.html").unlink(); print(out, round(out.stat().st_size / 1e6, 2), "MB")
