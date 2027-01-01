// Farm report on the "All predictions" page: every module's latest result on one sheet,
// with a PDF download. Opening, updating and downloading all re-run the modules first.
// Loaded after app.js; uses its state, inputsFor, refreshAll, doseState, escapeHtml, t.

Object.assign(HI, {
  "Report": "रिपोर्ट",
  "Farm report": "खेत रिपोर्ट",
  "Farmer name": "किसान का नाम",
  "Village / field": "गाँव / खेत",
  "Report language": "रिपोर्ट की भाषा",
  "Some values are missing or not valid. Check them on the module page.": "कुछ मान खाली या गलत हैं. मॉड्यूल के पेज पर जाँच लें.",
  "Update": "अपडेट करें",
  "Download PDF": "PDF डाउनलोड करें",
  "Close": "बंद करें",
  "Updating report…": "रिपोर्ट अपडेट हो रही है…",
  "Making PDF…": "PDF बन रहा है…",
  "Report downloaded.": "रिपोर्ट डाउनलोड हो गई.",
  "Direct PDF is not available. Choose “Save as PDF” in the print window.": "सीधा PDF नहीं बन पाया. प्रिंट विंडो में “Save as PDF” चुनें.",
  "Updated": "अपडेट",
  "What to do now": "अब क्या करें",
  "Soil": "मिट्टी",
  "Soil moisture": "मिट्टी की नमी",
  "Suitable millets": "उपयुक्त मिलेट फसलें",
  "Fertilizer": "खाद",
  "Expected yield": "अनुमानित उपज",
  "Leaf disease": "पत्ती का रोग",
  "Low": "कम", "Medium": "मध्यम", "High": "ज़्यादा",
  "Acidic": "अम्लीय", "Neutral": "सामान्य", "Alkaline": "क्षारीय",
  "Less Fertile": "कम उपजाऊ", "Fertile": "उपजाऊ", "Highly Fertile": "बहुत उपजाऊ",
  "Healthy": "स्वस्थ", "Blast": "ब्लास्ट (झुलसा)", "Downy mildew": "डाउनी मिल्ड्यू (हरित बाली)", "Rust": "रतुआ (रस्ट)",
  "Mottle streak": "मॉटल स्ट्रीक", "Seedling blight": "पौध झुलसा", "Smut": "कंडुआ (स्मट)", "Wilt": "उकठा (विल्ट)",
  "Not checked": "जाँच नहीं हुई",
  "SAMPLE": "नमूना",
  "Sample values, not your field. Fill them on the module page.": "ये नमूना मान हैं, आपके खेत के नहीं. मॉड्यूल के पेज पर अपने मान भरें.",
  "Still the same as the sample, please check: {list}": "अब भी नमूने जैसे हैं, जाँच लें: {list}",
  "Indian state": "राज्य",
  "Values used": "इस्तेमाल किए मान",
  "sensor / weather": "सेंसर / मौसम",
  "Now": "अभी",
  "In 4 hours": "4 घंटे बाद",
  "{n} is low in your soil.": "आपकी मिट्टी में {n} कम है.",
  "Nitrogen (N)": "नाइट्रोजन (N)", "Phosphorus (P)": "फॉस्फोरस (P)", "Potassium (K)": "पोटैशियम (K)",
  "Millets that suit these conditions: {list}.": "इन हालात में उपयुक्त मिलेट: {list}.",
  "For {crop}: {f}, {k} kg per acre.": "{crop} के लिए: {f}, {k} किलो प्रति एकड़.",
  "Total {k} kg for {a} {u}, about {c}.": "{a} {u} के लिए कुल {k} किलो, लगभग {c}.",
  "Leaf photo shows {d}. Show the plant to your Krishi Vigyan Kendra before spraying.": "पत्ती की फोटो में {d} दिखा. दवा छिड़कने से पहले पौधा कृषि विज्ञान केंद्र (KVK) को दिखाएँ.",
  "Fill your own values on the module pages to get advice here.": "यहाँ सलाह पाने के लिए मॉड्यूल के पेज पर अपने मान भरें.",
  "Fertilizer advice is held back: {why}": "खाद की सलाह रोकी गई है: {why}",
  "your soil already has high {n}. Ask your Krishi Vigyan Kendra first.": "आपकी मिट्टी में {n} पहले से ज़्यादा है. पहले कृषि विज्ञान केंद्र (KVK) से पूछें.",
  "Also {f}: {k} kg in all, about {c}": "साथ में {f}: कुल {k} किलो, लगभग {c}",
  "Also {f}: {k} kg per acre": "साथ में {f}: {k} किलो प्रति एकड़",
  "Unit as in government statistics (tonnes per hectare for most crops).": "इकाई सरकारी आँकड़ों जैसी (ज़्यादातर फसलों में टन प्रति हेक्टेयर).",
  "Photo result from {time}": "फोटो का नतीजा, समय {time}",
  "How far to trust this": "इस पर कितना भरोसा करें",
  "Right on about {p} of 100 test samples.": "100 में से लगभग {p} टेस्ट नमूनों पर सही.",
  "“Highly Fertile” is much less reliable.": "“बहुत उपजाऊ” का नतीजा काफ़ी कम भरोसेमंद है.",
  "Within 20% of the true yield in about {p} of 100 tests: a rough guess only.": "100 में से लगभग {p} टेस्ट में असली उपज के 20% के अंदर: सिर्फ़ मोटा अंदाज़ा.",
  "Trained on sensors from Italy, not on Indian fields.": "इटली के सेंसर डेटा पर बना है, भारतीय खेतों पर नहीं.",
  "Dose from ICAR's usual figures, changed by your soil test if you gave one. State advice can differ: confirm with your Krishi Vigyan Kendra.":
    "मात्रा ICAR के आम आँकड़ों से है, और मिट्टी की जाँच दी हो तो उसके हिसाब से बदली गई है. राज्य की सलाह अलग हो सकती है: कृषि विज्ञान केंद्र (KVK) से पुष्टि करें.",
  "Pilot report made by computer models. Not tested on real fields yet. Confirm with a soil test or your Krishi Vigyan Kendra before spending money.":
    "यह पायलट रिपोर्ट कंप्यूटर मॉडल से बनी है. असली खेतों पर अभी जाँची नहीं गई. पैसा खर्च करने से पहले मिट्टी जाँच या कृषि विज्ञान केंद्र (KVK) से पुष्टि करें.",
  "Low, Medium and High use the limits printed on Maharashtra Soil Health Cards (kg/ha): N 280 / 560, P 10 / 25, K 140 / 336.":
    "कम, मध्यम, ज़्यादा की सीमा महाराष्ट्र के मृदा स्वास्थ्य कार्ड के अनुसार (kg/ha): N 280 / 560, P 10 / 25, K 140 / 336.",
});

const M_SOIL = "module_01_soil_fertility";
const M_MOIST = "module_02_soil_moisture";
const M_YIELD = "module_05_crop_yield";
const NUTRIENTS = { N: "Nitrogen (N)", P: "Phosphorus (P)", K: "Potassium (K)" };
const REPORT_KEY = "vrps.report";

const rep = Object.fromEntries(["reportBtn", "reportPanel", "reportFrame", "reportStatus", "reportName", "reportPlace",
  "reportArea", "reportUnit", "reportLang", "reportUpdate", "reportPdf", "reportClose"].map((id) => [id, document.getElementById(id)]));
let reportHtml = "";
let reportBusy = false;
let reportLangChosen = ""; // "" = same as the console until the person picks one

// The report has its own language. t() reads LANG, so switch it only while the page is
// built; job must not be async, or the console itself would change language.
function inReportLang(job) {
  const consoleLang = LANG;
  LANG = rep.reportLang.value;
  try {
    return job();
  } finally {
    LANG = consoleLang;
  }
}

// ---------------------------------------------------------------- what goes in

// Which values still equal the built-in sample. all = every value the person should have
// typed is the sample's, so the result says nothing about their field.
function sampleUse(mod) {
  const vals = inputsFor(mod);
  const liveNow = state.liveFields[mod.id] || [];
  const typed = Object.keys(mod.sample || {}).filter((k) => k !== "npk_unit" && !liveNow.includes(k));
  const same = typed.filter((k) => String(vals[k]) === String(mod.sample[k]));
  return { all: typed.length > 0 && same.length === typed.length, same: same.filter((k) => !CAT_FIELDS.includes(k)) };
}

// One module for the report: null result if it did not run (never an old answer).
function reportItem(id) {
  const mod = state.modules.find((m) => m.id === id);
  const saved = state.results[id];
  const failed = state.failed[id];
  const use = id === DISEASE_ID ? { all: false, same: [] } : sampleUse(mod);
  return { mod, r: failed || !saved ? null : saved.result, at: saved?.at, failed, sample: use.all, same: use.all ? [] : use.same };
}

async function collectReport() {
  const [soil, moist, crop, fert, yld, leaf] = [M_SOIL, M_MOIST, CROP_MODULE, FERT_MODULE, M_YIELD, DISEASE_ID].map(reportItem);
  const area = Number(doseState.area) > 0 ? Number(doseState.area) : null;
  let dose = null;
  const cropType = inputsFor(fert.mod)["Crop Type"];
  if (fert.r && cropType) {
    try {
      const res = await fetch("/api/fertilizer/dose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fertilizer: fert.r.fertilizer, crop: cropType, area: area || 1, unit: area ? doseState.unit : "acre", soil_levels: fert.r.soil_levels }),
      });
      if (res.ok) dose = (await res.json()).dose;
    } catch { /* the report still shows the fertilizer's name */ }
  }
  // Reason not to act on the fertilizer model's answer (a function: it is worded later, in the report's language)
  let hold = null;
  if (dose && soil.r && !soil.sample) {
    const main = dose.dose_by === "N" ? "N" : "P";
    if (soil.r.nutrients?.[main] === "High") hold = () => t("your soil already has high {n}. Ask your Krishi Vigyan Kendra first.", { n: t(NUTRIENTS[main]) });
  }
  return { soil, moist, crop, fert, yld, leaf, dose, area, cropType, hold };
}

function doseText(d) {
  const first = t("For {crop}: {f}, {k} kg per acre.", { crop: tBoth(d.cropType), f: d.dose.fertilizer, k: d.dose.kg_per_acre });
  const total = d.area
    ? " " + t("Total {k} kg for {a} {u}, about {c}.", { k: d.dose.total_kg, a: d.area, u: t(doseState.unit), c: rupees(d.dose.cost_inr) })
    : "";
  const hi = LANG === "hi";
  const more = d.dose.top_ups.map((u) => " " + (d.area
    ? t("Also {f}: {k} kg in all, about {c}", { f: hi ? u.name_hi : u.name_en, k: u.total_kg, c: rupees(u.cost_inr) })
    : t("Also {f}: {k} kg per acre", { f: hi ? u.name_hi : u.name_en, k: u.kg_per_acre }))
    + ` (${u.splits.map((s) => `${hi ? s.when_hi : s.when_en}${u.splits.length > 1 ? `: ${s.kg} kg` : ""}`).join("; ")}).`).join("");
  const note = hi ? d.dose.crop_note_hi : d.dose.crop_note_en;
  return first + total + " " + (hi ? d.dose.timing_hi : d.dose.timing_en) + more + (note ? " " + note : "");
}

function reportActions(d) {
  const out = [];
  if (d.soil.r && !d.soil.sample) {
    for (const k of ["N", "P", "K"]) if (d.soil.r.nutrients?.[k] === "Low") out.push(t("{n} is low in your soil.", { n: t(NUTRIENTS[k]) }));
  }
  if (d.crop.r && !d.crop.sample) {
    out.push(t("Millets that suit these conditions: {list}.", { list: d.crop.r.recommended.filter((x) => x.probability >= 0.05 || d.crop.r.fits_published_range.length).map((x) => cropName(d.crop.r, x.crop)).join(", ") }));
  }
  if (d.fert.r && !d.fert.sample) {
    if (d.hold) out.push(t("Fertilizer advice is held back: {why}", { why: d.hold() }));
    else if (d.dose) out.push(doseText(d));
  }
  if (d.leaf.r && d.leaf.r.disease !== "Healthy") {
    out.push(t("Leaf photo shows {d}. Show the plant to your Krishi Vigyan Kendra before spraying.", { d: t(d.leaf.r.disease) }));
  }
  return out.length ? out : [t("Fill your own values on the module pages to get advice here.")];
}

// ---------------------------------------------------------------- how it looks

const REPORT_CSS = `
@page{size:A4;margin:9mm 11mm}*{box-sizing:border-box}
body{margin:0;padding:18px;color:#14201a;background:#fff;font:12.5px/1.42 "Nirmala UI","Noto Sans Devanagari","Segoe UI",sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
@media print{body{padding:0}}
header{display:flex;justify-content:space-between;gap:16px;border-bottom:3px solid #2f6b45;padding-bottom:8px}
h1{margin:0;font-size:22px;color:#2f6b45}header div:last-child{text-align:right;color:#5c6b61}
h2{margin:0 0 4px;font-size:14px;color:#2f6b45;display:flex;justify-content:space-between;gap:8px}
.do{margin:12px 0;padding:10px 14px;background:#e9f2ea;border-left:5px solid #2f6b45}.do ol{margin:0;padding-left:20px}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:8px}
section{border:1px solid #c5cec3;border-radius:4px;padding:8px 11px;break-inside:avoid}
.big{font-size:17px;font-weight:600}.sub,.vals{color:#5c6b61;font-size:11px}.vals{margin-top:6px;border-top:1px dashed #c5cec3;padding-top:4px;overflow-wrap:anywhere}
.warn{color:#8f3b2c;font-size:12px}.tag{font-size:10px;background:#fff0d6;color:#7a4214;border:1px solid #d9a441;border-radius:3px;padding:0 6px}
.sample .big,.sample table{opacity:.45}
table{border-collapse:collapse;width:100%;margin-top:4px}td{padding:2px 4px;border-bottom:1px solid #e2e7df}td:last-child{text-align:right;font-weight:600}
.Low,.Acidic,.Alkaline{color:#8f3b2c}.Medium{color:#9a6b16}.High,.Neutral{color:#2f6b45}
footer{margin-top:12px;color:#5c6b61;font-size:11px;break-inside:avoid}footer ul{margin:2px 0 6px;padding-left:18px}`;

function reportSection(title, item, body) {
  const h = escapeHtml;
  let main = body;
  if (!item.r) main = `<div class="big">${h(t("Not checked"))}</div>${item.failed ? `<div class="warn">${h(t("Some values are missing or not valid. Check them on the module page."))}</div>` : ""}`;
  else if (item.sample) main += `<div class="warn">${h(t("Sample values, not your field. Fill them on the module page."))}</div>`;
  else if (item.same.length) main += `<div class="warn">${h(t("Still the same as the sample, please check: {list}", { list: item.same.map((k) => t(k)).join(", ") }))}</div>`;
  let vals = "";
  if (item.r && item.mod.id !== DISEASE_ID && item.mod.id !== M_MOIST) { // moisture: 9 lag features, no use to a reader
    const liveNow = state.liveFields[item.mod.id] || [];
    const tag = (k) => valueTag(item.mod.id, k, liveNow) || (liveNow.includes(k) ? t("sensor / weather") : "");
    vals = Object.entries({ ...inputsFor(item.mod), ...seasonFor(item.mod.id, liveNow) }).map(([k, v]) => // what the model got
      k === "value_source" ? t("values from Google or a guide book") :
      `${t({ npk_unit: "Unit of N, P, K", State: "Indian state" }[k] || k).replaceAll("_", " ")}: ${CAT_FIELDS.includes(k) ? tBoth(v) : v}${tag(k) && ` (${tag(k)})`}`).join(" · ");
    vals = `<div class="vals">${h(t("Values used"))}: ${h(vals)}</div>`;
  }
  return `<section class="${item.r && item.sample ? "sample" : ""}"><h2>${h(t(title))}${item.r && item.sample ? `<span class="tag">${h(t("SAMPLE"))}</span>` : ""}</h2>${main}${vals}</section>`;
}

function buildReportHtml(d) {
  const h = escapeHtml;
  const conf = (r) => `<div class="sub">${h(t(r.fertilizer ? "match" : "confidence"))} ${Math.round(r.confidence * 100)}%</div>`;
  const acc = (item) => Math.round(item.mod.accuracy_pct);
  const pc = (v) => `${(v * 100).toFixed(1)}%`;
  const now = new Date();

  const soil = d.soil.r && `<div class="big">${h(t(d.soil.r.fertility))}</div>${conf(d.soil.r)}<table>${["N", "P", "K"].map((k) => {
    const lv2 = d.soil.r.nutrients?.[k];
    const v = d.soil.r.npk_kg_ha?.[k];
    return `<tr><td>${h(t(NUTRIENTS[k]))}</td><td>${v == null ? "—" : `${fmt(v)} kg/ha`}</td><td class="${lv2 || ""}">${h(lv2 ? t(lv2) : "—")}</td></tr>`;
  }).join("")}<tr><td>pH</td><td>${h(inputsFor(d.soil.mod).ph)}</td><td class="${d.soil.r.nutrients?.ph || ""}">${h(t(d.soil.r.nutrients?.ph || "—"))}</td></tr></table>`;

  const moist = d.moist.r && `<div class="big">${h(t("In 4 hours"))}: ${pc(d.moist.r.recommended)}</div>
    <div class="sub">${h(t("Now"))}: ${pc(d.moist.r.persistence_4h)}</div>${(d.moist.r.warnings || []).map((w) => `<div class="warn">${h(w)}</div>`).join("")}`;

  const crop = d.crop.r && `${warningsOf(d.crop.r).map((w) => `<div class="warn">${h(w)}</div>`).join("")}<table>${cropsShown(d.crop.r).map((x, i) => `<tr><td>${i + 1}. ${h(cropName(d.crop.r, x.crop))}</td><td>${Math.round(x.probability * 100)}%</td></tr>`).join("")}</table>`;

  const fert = d.fert.r && `<div class="big">${h(d.fert.r.fertilizer)}</div>${conf(d.fert.r)}${d.hold
    ? `<div class="warn">${h(t("Fertilizer advice is held back: {why}", { why: d.hold() }))}</div>`
    : d.dose ? `<div>${h(doseText(d))}</div>` : ""}`;

  const yld = d.yld.r && `<div class="big">${d.yld.r.yield_pred.toFixed(2)}</div><div class="sub">${h(t("Unit as in government statistics (tonnes per hectare for most crops)."))}</div>`;
  const leaf = d.leaf.r && `<div class="big">${h(t(d.leaf.r.disease))}</div>${conf(d.leaf.r)}<div class="sub">${h(t("Photo result from {time}", { time: new Date(d.leaf.at).toLocaleString() }))}</div>`;

  const right = (item) => t("Right on about {p} of 100 test samples.", { p: acc(item) });
  const trust = [
    ["Soil", `${right(d.soil)} ${t("“Highly Fertile” is much less reliable.")}`],
    ["Soil moisture", t("Trained on sensors from Italy, not on Indian fields.")],
    ["Suitable millets", right(d.crop)],
    ["Fertilizer", t("Dose from ICAR's usual figures, changed by your soil test if you gave one. State advice can differ: confirm with your Krishi Vigyan Kendra.")],
    ["Expected yield", t("Within 20% of the true yield in about {p} of 100 tests: a rough guess only.", { p: acc(d.yld) })],
    ["Leaf disease", right(d.leaf)],
  ];
  const who = [rep.reportName.value.trim(), rep.reportPlace.value.trim(), d.area ? `${d.area} ${t(doseState.unit)}` : ""].filter(Boolean).map(h).join(" · ");

  return `<!doctype html><html lang="${LANG}"><head><meta charset="utf-8"><title>${h(t("Farm report"))}</title><style>${REPORT_CSS}</style></head><body>
<header><div><h1>${h(t("Farm report"))}</h1><div>${who}</div></div><div>VRPS<br>${h(t("Updated"))}: ${h(now.toLocaleString(LANG === "hi" ? "hi-IN" : "en-IN", { dateStyle: "medium", timeStyle: "short" }))}</div></header>
<div class="do"><h2>${h(t("What to do now"))}</h2><ol>${reportActions(d).map((a) => `<li>${h(a)}</li>`).join("")}</ol></div>
<div class="cards">${reportSection("Soil", d.soil, soil)}${reportSection("Suitable millets", d.crop, crop)}${reportSection("Fertilizer", d.fert, fert)}${reportSection("Soil moisture", d.moist, moist)}${reportSection("Expected yield", d.yld, yld)}${reportSection("Leaf disease", d.leaf, leaf)}</div>
<footer><b>${h(t("How far to trust this"))}</b><ul>${trust.map(([k, v]) => `<li>${h(t(k))}: ${h(v)}</li>`).join("")}</ul>
${h(t("Low, Medium and High use the limits printed on Maharashtra Soil Health Cards (kg/ha): N 280 / 560, P 10 / 25, K 140 / 336."))}<br>
<b>${h(t("Pilot report made by computer models. Not tested on real fields yet. Confirm with a soil test or your Krishi Vigyan Kendra before spending money."))}</b></footer>
</body></html>`;
}

// ---------------------------------------------------------------- buttons

async function drawReport() {
  const data = await collectReport();
  if (!reportLangChosen) rep.reportLang.value = LANG;
  reportHtml = inReportLang(() => buildReportHtml(data));
  rep.reportFrame.srcdoc = reportHtml;
}

async function reportJob(status, job) {
  if (reportBusy) return;
  reportBusy = true;
  rep.reportUpdate.disabled = rep.reportPdf.disabled = true;
  rep.reportStatus.textContent = t(status);
  try {
    await refreshAll(); // newest sensor and weather values, every module run again
    await drawReport();
    rep.reportStatus.textContent = (await job?.()) || `${t("Updated")} ${new Date().toLocaleTimeString()}`;
  } catch (err) {
    rep.reportStatus.textContent = err.message || String(err);
  } finally {
    reportBusy = false;
    rep.reportUpdate.disabled = rep.reportPdf.disabled = false;
  }
}

async function downloadReport() {
  const res = await fetch("/api/report/pdf", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ html: reportHtml }),
  }).catch(() => null);
  if (!res || !res.ok) {
    rep.reportFrame.contentWindow.print();
    return t("Direct PDF is not available. Choose “Save as PDF” in the print window.");
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  const d = new Date();
  const two = (n) => String(n).padStart(2, "0");
  a.download = `VRPS_report_${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}_${two(d.getHours())}${two(d.getMinutes())}_${rep.reportLang.value === "hi" ? "Hindi" : "English"}.pdf`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  return t("Report downloaded.");
}

rep.reportBtn.addEventListener("click", () => {
  rep.reportPanel.hidden = false;
  rep.reportArea.value = doseState.area; // may have changed on the fertilizer page
  rep.reportUnit.value = doseState.unit;
  reportJob("Updating report…");
});
rep.reportClose.addEventListener("click", () => { rep.reportPanel.hidden = true; });
rep.reportUpdate.addEventListener("click", () => reportJob("Updating report…"));
rep.reportPdf.addEventListener("click", () => reportJob("Making PDF…", downloadReport));

try {
  const saved = JSON.parse(localStorage.getItem(REPORT_KEY) || "{}");
  rep.reportName.value = saved.name || "";
  rep.reportPlace.value = saved.place || "";
  reportLangChosen = ["hi", "en"].includes(saved.lang) ? saved.lang : "";
  rep.reportLang.value = reportLangChosen || LANG;
} catch { /* start empty */ }
rep.reportLang.addEventListener("change", () => { reportLangChosen = rep.reportLang.value; }); // before the save below
for (const input of [rep.reportName, rep.reportPlace, rep.reportArea, rep.reportUnit, rep.reportLang]) {
  input.addEventListener("change", () => {
    localStorage.setItem(REPORT_KEY, JSON.stringify({ name: rep.reportName.value, place: rep.reportPlace.value, lang: reportLangChosen }));
    doseState.area = rep.reportArea.value;
    doseState.unit = rep.reportUnit.value;
    localStorage.setItem(DOSE_KEY, JSON.stringify(doseState));
    if (!reportBusy) drawReport();
  });
}
applyStaticText();
