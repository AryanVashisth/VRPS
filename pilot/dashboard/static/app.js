const state = {
  modules: [],
  current: null,
};

const els = {
  list: document.getElementById("moduleList"),
  title: document.getElementById("title"),
  subtitle: document.getElementById("subtitle"),
  health: document.getElementById("healthChip"),
  overview: document.getElementById("overview"),
  workGrid: document.getElementById("workGrid"),
  workbench: document.getElementById("workbench"),
  stackBody: document.querySelector("#stackTable tbody"),
  formGrid: document.getElementById("formGrid"),
  form: document.getElementById("inferForm"),
  sampleBtn: document.getElementById("sampleBtn"),
  imageRow: document.getElementById("imageRow"),
  leafImage: document.getElementById("leafImage"),
  taskPill: document.getElementById("taskPill"),
  formError: document.getElementById("formError"),
  resultEmpty: document.getElementById("resultEmpty"),
  resultView: document.getElementById("resultView"),
  latency: document.getElementById("latencyChip"),
  metricsRow: document.getElementById("metricsRow"),
  schemaNote: document.getElementById("schemaNote"),
  liveFillRow: document.getElementById("liveFillRow"),
  liveFill: document.getElementById("liveFill"),
  liveFillNote: document.getElementById("liveFillNote"),
  runBtn: document.getElementById("runBtn"),
};

// Modules that take NPK + environment: their forms fill from the same Arduino readings
// (and pH default / weather API fallbacks) as NPK Automation and the Live feed.
const LIVE_MODULES = new Set([
  "module_01_soil_fertility", "module_02_soil_moisture", "module_03_crop_recommendation",
  "module_04_fertilizer_recommendation",
]);
// Soil moisture: live inputs are past readings (lags) built from the sensor's moisture history.
const MOIST_ID = "module_02_soil_moisture";
// Live mode ON in these modules: no Run button, inference runs by itself on each new valid
// Arduino reading. Live mode OFF: manual inputs + Run button only.
const AUTO_ONLY = new Set([
  "module_01_soil_fertility", "module_02_soil_moisture", "module_03_crop_recommendation",
  "module_04_fertilizer_recommendation",
]);
const FILL_SOURCES = ["live", "weather API", "default 6.5", "NPK Automation"];
// Manual mode still fills these from the farm location's weather / NPK Automation (same values as
// everywhere else), but only into empty fields or fields still holding the last auto-filled value.
const WEATHER_FIELDS = new Set(["Temperature", "Humidity", "Rainfall", "pH", "ph"]);
const manualAuto = {}; // field id -> value we last auto-filled in manual mode
// Crop recommendation: optional extra inputs for the millet-focused recommendation.
const CROP_ID = "module_03_crop_recommendation";
const MILLET_EXTRAS = [
  { name: "Seasonal_Rainfall", label: "Seasonal rainfall for millet (mm, optional)", type: "number" },
  { name: "Soil_Type", label: "Soil type (optional, e.g. sandy loam)", type: "text" },
  { name: "Irrigated", label: "Irrigated? (selects rainfed / irrigated UP references)", type: "select" },
];
const live = {
  timer: null, firstFill: true, lastRunKey: "",
  lastSeq: null,    // reading_seq seen on the previous poll (null = no baseline yet)
  gen: 0,           // bumped on module / mode switch: results of older requests are dropped
  busyGen: null,    // gen of the auto inference in flight, if any
  queued: false,    // a newer reading arrived while that inference was running
};

function autoOnly(mod) {
  return !!mod && AUTO_ONLY.has(mod.id) && els.liveFill.checked;
}

// Show / hide the Run button and lock live-filled fields for the current mode.
function applyLiveMode(mod) {
  const auto = autoOnly(mod);
  els.runBtn.hidden = auto;
  document.querySelectorAll("#formGrid input").forEach((i) => {
    if (!auto) {
      i.readOnly = false;
      if (AUTO_ONLY.has(mod.id)) i.classList.remove("from-live");
    }
  });
}

function resetLiveSession() {
  live.gen += 1;
  live.firstFill = true;
  live.lastRunKey = "";
  live.lastSeq = null;
  live.queued = false;
}

function fmt(n) {
  if (n === null || n === undefined) return "—";
  if (typeof n === "number") return Number.isInteger(n) ? String(n) : n.toFixed(4);
  return String(n);
}

function pickMetrics(mod) {
  const m = mod.metrics || {};
  const hold = (mod.schema && mod.schema.metrics_holdout) || m.metrics_holdout || m;
  const rows = [];
  if (hold.macro_f1 != null) rows.push(["Macro F1", hold.macro_f1]);
  if (hold.accuracy != null) rows.push(["Accuracy", hold.accuracy]);
  if (hold.mae != null) rows.push(["MAE", hold.mae]);
  if (hold.persistence && hold.persistence.mae != null) rows.push(["Persistence MAE", hold.persistence.mae]);
  if (hold.ridge && hold.ridge.mae != null) rows.push(["Ridge MAE", hold.ridge.mae]);
  if (m.bajra_mae != null) rows.push(["Bajra MAE", m.bajra_mae]);
  if (m.macro_f1 != null && !rows.find((r) => r[0] === "Macro F1")) rows.push(["Macro F1", m.macro_f1]);
  if (m.mae != null && !rows.find((r) => r[0] === "MAE")) rows.push(["MAE", m.mae]);
  return rows.slice(0, 3);
}

window.openModule = function openModule(id) {
  if (id === "live") window.selectLive();
  else if (id === "auto") window.selectAuto();
  else if (id === "overview") selectOverview();
  else selectModule(id);
};

function renderNav() {
  els.list.innerHTML = "";
  const overviewLi = document.createElement("li");
  overviewLi.innerHTML = `<button type="button" class="module-btn" data-id="overview" aria-current="${state.current ? "false" : "true"}" onclick="openModule('overview')">
    <span class="name">Stack overview</span>
    <span class="meta"><span class="pill">${state.modules.length} modules</span></span>
  </button>`;
  els.list.appendChild(overviewLi);

  const liveLi = document.createElement("li");
  liveLi.innerHTML = `<button type="button" class="module-btn" data-id="live" aria-current="${state.current === "live" ? "true" : "false"}" onclick="openModule('live')">
    <span class="name">Live feed</span>
    <span class="meta"><span class="pill" id="navLivePill">serial</span></span>
  </button>`;
  els.list.appendChild(liveLi);

  const autoLi = document.createElement("li");
  autoLi.innerHTML = `<button type="button" class="module-btn" data-id="auto" aria-current="false" onclick="openModule('auto')">
    <span class="name">NPK Automation</span>
    <span class="meta"><span class="pill">CSV · Arduino</span></span>
  </button>`;
  els.list.appendChild(autoLi);


  for (const mod of state.modules) {
    const li = document.createElement("li");
    const current = state.current === mod.id;
    li.innerHTML = `<button type="button" class="module-btn" data-id="${mod.id}" aria-current="${current ? "true" : "false"}" onclick="openModule('${mod.id}')">
      <span class="name">${mod.short}</span>
      <span class="meta">
        <span class="pill ${mod.ready ? "ready" : "pending"}">${mod.ready ? "ready" : "pending"}</span>
        <span>${mod.original}</span>
      </span>
    </button>`;
    els.list.appendChild(li);
  }
}

function renderOverview() {
  els.stackBody.innerHTML = state.modules
    .map(
      (m) => `<tr>
      <td>${m.short}</td>
      <td>${m.original}</td>
      <td>${m.task}</td>
      <td>${m.version || "—"}</td>
      <td><span class="pill ${m.ready ? "ready" : "pending"}">${m.ready ? "ready" : "pending"}</span></td>
    </tr>`
    )
    .join("");
}

function selectOverview() {
  state.current = null;
  window.hideLive && window.hideLive();
  window.hideAuto && window.hideAuto();
  els.overview.classList.add("active");
  els.overview.hidden = false;
  els.workGrid.hidden = true;
  els.title.textContent = "Pilot stack";
  els.subtitle.textContent = "Run each shipped module with the same schema the Android path will use.";
  renderNav();
}

function selectModule(id) {
  const mod = state.modules.find((m) => m.id === id);
  if (!mod) return;
  state.current = id;
  window.hideLive && window.hideLive();
  window.hideAuto && window.hideAuto();
  els.overview.classList.remove("active");
  els.overview.hidden = true;
  els.workGrid.hidden = false;
  els.title.textContent = mod.short;
  els.subtitle.textContent = `${mod.id} · ${mod.original} · ${mod.task}`;
  els.taskPill.textContent = mod.task;
  buildForm(mod);
  renderMetrics(mod);
  clearResult();
  renderNav();
  startLiveFill(mod);
}

function startLiveFill(mod) {
  resetLiveSession();
  applyLiveMode(mod);
  const on = LIVE_MODULES.has(mod.id);
  els.liveFillRow.hidden = !on;
  els.liveFillNote.hidden = !on;
  els.liveFillNote.textContent = "";
  if (on && !live.timer) live.timer = setInterval(liveFillTick, 2000);
  if (on) liveFillTick();
}

async function liveFillTick() {
  const mod = state.modules.find((m) => m.id === state.current);
  if (!mod || !LIVE_MODULES.has(mod.id) || els.workGrid.hidden) return;
  if (!els.liveFill.checked) {
    document.querySelectorAll("#formGrid input.from-live").forEach((i) => i.classList.remove("from-live"));
    const base = AUTO_ONLY.has(mod.id)
      ? "Manual mode: enter the values and click Run inference."
      : "Using the values typed in the form.";
    els.liveFillNote.textContent = base;
    return fillWeatherManual(mod, base);
  }
  const gen = live.gen;
  let d;
  try {
    d = await (await fetch(`/api/live/inputs/${mod.id}`)).json();
  } catch (e) {
    els.liveFillNote.textContent = "Console unreachable.";
    return;
  }
  if (mod.id !== state.current || gen !== live.gen || !els.liveFill.checked) return; // switched meanwhile
  const auto = AUTO_ONLY.has(mod.id);
  const used = [];
  for (const [k, m] of Object.entries(d.inputs || {})) {
    const input = document.getElementById(`f_${k}`);
    if (!input) continue;
    if (FILL_SOURCES.includes(m.source) && m.value != null) {
      if (document.activeElement !== input) input.value = m.value;
      input.classList.add("from-live");
      if (auto) input.readOnly = true; // live mode: these come from the sensor, not the keyboard
      used.push(`${k} ${fmtShort(m.value)} (${m.source === "live" ? "Arduino" : m.source})`);
    } else {
      input.classList.remove("from-live");
      // other soil nutrients: left empty for the model's imputer, exactly like NPK Automation
      if ((live.firstFill || mod.id === MOIST_ID) && m.source.startsWith("empty")) input.value = "";
    }
  }
  live.firstFill = false;
  const link = d.link === "connected" ? "Arduino connected" : `Arduino ${String(d.link).replace(/_/g, " ")}`;
  els.liveFillNote.className = "note-line info";
  els.liveFillNote.textContent = d.ok
    ? `${link} · live: ${used.join(" · ")}. Prediction updates automatically${auto ? " on each new reading" : ""}.`
    : `${link} · waiting for ${(d.waiting_for || []).join(", ")}.`;
  if (d.ok && d.approx && d.approx.length) {
    els.liveFillNote.textContent += ` Not enough sensor history yet for ${d.approx.join(", ")}: left empty, filled by the model's imputer (approximate).`;
  }
  if (auto) return autoTrigger(mod, d);
  if (!d.ok) return;
  let key;
  try {
    key = JSON.stringify(readFeatures(mod));
  } catch (e) {
    return;
  }
  if (key !== live.lastRunKey) {
    live.lastRunKey = key;
    runInference(mod);
  }
}

// Manual mode: weather (farm location set on NPK Automation) and the pH default, never N/P/K.
async function fillWeatherManual(mod, base) {
  const gen = live.gen;
  let d;
  try {
    d = await (await fetch(`/api/live/inputs/${mod.id}`)).json();
  } catch (e) {
    return;
  }
  if (mod.id !== state.current || gen !== live.gen || els.liveFill.checked) return; // switched meanwhile
  const used = [];
  for (const [k, m] of Object.entries(d.inputs || {})) {
    if (!WEATHER_FIELDS.has(k) || m.value == null || !FILL_SOURCES.includes(m.source)) continue;
    const input = document.getElementById(`f_${k}`);
    if (!input || document.activeElement === input) continue;
    const id = `f_${k}`;
    const v = String(m.value);
    if (String(input.value) === "" || String(input.value) === manualAuto[id]) {
      input.value = v;
      manualAuto[id] = v;
    }
    if (String(input.value) === manualAuto[id]) used.push(`${k} ${fmtShort(m.value)} (${m.source})`);
  }
  if (used.length) els.liveFillNote.textContent = `${base} Filled for you: ${used.join(" · ")}. Type over any value to change it.`;
}

// Soil fertility / Crop: run only when a NEW accepted reading has arrived, every required
// input is present and valid, and the inputs differ from the last run (no duplicates).
function autoTrigger(mod, d) {
  const seq = d.reading_seq;
  const isNew = live.lastSeq !== null && seq !== live.lastSeq;
  live.lastSeq = seq; // the first poll after switching on only sets the baseline
  if (!isNew || !d.ok) return;
  const bad = Object.entries(d.inputs || {}).some(
    ([, m]) => FILL_SOURCES.includes(m.source) && !(typeof m.value === "number" && Number.isFinite(m.value))
  );
  if (bad) return;
  let key;
  try {
    key = JSON.stringify(readFeatures(mod));
  } catch (e) {
    return; // a required field is empty
  }
  if (key === live.lastRunKey) return; // same reading as last time
  autoRun(mod, key);
}

async function autoRun(mod, key) {
  if (live.busyGen === live.gen) { // one at a time: remember that a newer reading is waiting
    live.queued = true;
    return;
  }
  const gen = live.gen;
  live.busyGen = gen;
  live.lastRunKey = key;
  await runInference(mod, gen);
  if (live.busyGen === gen) live.busyGen = null;
  if (gen !== live.gen || !live.queued) return;
  live.queued = false;
  let next;
  try {
    next = JSON.stringify(readFeatures(mod));
  } catch (e) {
    return;
  }
  if (next !== live.lastRunKey) autoRun(mod, next); // catch up with the latest reading
}

function fmtShort(v) {
  return typeof v === "number" ? String(Math.round(v * 100) / 100) : String(v);
}

function buildForm(mod) {
  els.formGrid.innerHTML = "";
  els.formError.hidden = true;
  const isDisease = mod.id === "module_06_pearl_millet_disease";
  els.imageRow.hidden = !isDisease;

  const order = mod.feature_order || [];
  if (!order.length && isDisease) {
    els.formGrid.innerHTML = `<div class="field span-2"><p style="margin:0;color:var(--muted)">Upload a photo of one pearl millet leaf. The model predicts Healthy, Rust, Blast or Downy mildew; any other object (car, tomato, person ...) is answered with "No pearl millet leaf detected".</p></div>`;
    return;
  }

  for (const name of order) {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const isCat = ["Soil Type", "Crop Type", "Crop", "Season", "State", "District"].includes(name);
    if (isCat) {
      wrap.innerHTML = `<label for="f_${name}">${name}</label><input id="f_${name}" name="${name}" type="text" autocomplete="off" />`;
    } else {
      const unit = mod.id === CROP_ID && ["N", "P", "K"].includes(name) ? " (mg/kg)" : "";
      wrap.innerHTML = `<label for="f_${name}">${name}${unit}</label><input id="f_${name}" name="${name}" type="number" step="any" />`;
    }
    els.formGrid.appendChild(wrap);
  }
  if (mod.id === CROP_ID) {
    for (const x of MILLET_EXTRAS) {
      const wrap = document.createElement("div");
      wrap.className = "field";
      wrap.innerHTML = x.type === "select"
        ? `<label for="f_${x.name}">${x.label}</label><select id="f_${x.name}" name="${x.name}"><option value="">Not specified (compare both)</option><option value="no">No (rainfed)</option><option value="yes">Yes (irrigated)</option></select>`
        : `<label for="f_${x.name}">${x.label}</label><input id="f_${x.name}" name="${x.name}" type="${x.type}" step="any" autocomplete="off" />`;
      els.formGrid.appendChild(wrap);
    }
  }
  fillSample(mod);
}

function fillSample(mod) {
  const sample = mod.sample || {};
  for (const [k, v] of Object.entries(sample)) {
    const input = document.getElementById(`f_${k}`);
    if (input) input.value = v;
  }
}

function readFeatures(mod) {
  const features = {};
  for (const name of mod.feature_order || []) {
    const input = document.getElementById(`f_${name}`);
    if (!input) continue;
    const raw = input.value;
    if (raw === "" && mod.id === "module_01_soil_fertility" && name !== "N" && name !== "P" && name !== "K") {
      features[name] = null; // optional nutrient: the model's built-in imputer fills it
      continue;
    }
    if (raw === "" && mod.id === MOIST_ID && name !== "lag_0") {
      features[name] = null; // not enough sensor history yet: the model's built-in imputer fills it
      continue;
    }
    if (raw === "") throw new Error(`Missing ${name}`);
    const numeric = !["Soil Type", "Crop Type", "Crop", "Season", "State", "District"].includes(name);
    features[name] = numeric ? Number(raw) : raw;
  }
  if (mod.id === CROP_ID) {
    for (const x of MILLET_EXTRAS) {
      const input = document.getElementById(`f_${x.name}`);
      const raw = input ? String(input.value).trim() : "";
      if (raw === "") continue; // optional: the server falls back to millet_config.json
      if (x.type === "number" && !Number.isFinite(Number(raw))) throw new Error(`${x.label} must be a number`);
      features[x.name] = x.type === "number" ? Number(raw) : raw;
    }
  }
  return features;
}

function renderMetrics(mod) {
  const rows = pickMetrics(mod);
  els.metricsRow.innerHTML = rows.length
    ? rows.map(([k, v]) => `<div class="metric"><div class="k">${k}</div><div class="v">${fmt(v)}</div></div>`).join("")
    : `<div class="metric"><div class="k">Status</div><div class="v">${mod.ready ? "Artifacts present" : "Pending build"}</div></div>`;

  const honesty = [];
  if (mod.schema?.recommended_policy) honesty.push(`policy: ${mod.schema.recommended_policy}`);
  if (mod.schema?.train?.sources) honesty.push(`sources: ${(mod.schema.train.sources || []).join(", ")}`);
  if (mod.schema?.honesty) honesty.push(mod.schema.honesty);
  if (mod.id === "module_03_crop_recommendation") honesty.push("crop table has no pearl millet class");
  if (mod.id === "module_06_pearl_millet_disease") honesty.push("image CNN v2: Healthy, Rust, Blast, Downy mildew; rejects non-millet images; Blast comes from one field dataset only");
  if (mod.id === "module_05_crop_yield") honesty.push("v2: Bajra (pearl millet) district yield in kg/ha; last year's yield is shown beside the model (almost the same test MAE)");
  if (mod.id === "module_04_fertilizer_recommendation") honesty.push("99 rows after dedupe; CV macro F1 is the trust metric");
  els.schemaNote.textContent = honesty.join("\n") || "schema loaded";
}

function clearResult() {
  els.resultEmpty.hidden = false;
  els.resultView.hidden = true;
  els.resultView.innerHTML = "";
  els.latency.textContent = "";
}

function showResult(result, ms) {
  els.resultEmpty.hidden = true;
  els.resultView.hidden = false;
  els.latency.textContent = `${ms.toFixed(0)} ms`;

  const label =
    result.fertility ||
    result.crop ||
    result.fertilizer ||
    result.disease ||
    (result.yield_pred != null ? `${fmt(result.yield_pred)}${result.unit ? " " + result.unit : ""}` : null) ||
    (result.recommended != null ? fmt(result.recommended) : null) ||
    (result.prediction != null ? fmt(result.prediction) : null);

  const conf = result.confidence != null ? `confidence ${fmt(result.confidence)}`
    : result.persistence_kg_ha != null ? `last year ${fmt(result.persistence_kg_ha)} kg/ha${result.known_district === false ? " · district not in training data" : ""}` : "";
  const version = result.model_version ? `v${result.model_version}` : "";

  let probs = "";
  if (result.probabilities && typeof result.probabilities === "object") {
    const entries = Object.entries(result.probabilities).sort((a, b) => b[1] - a[1]).slice(0, 6);
    probs = `<dl class="kv">${entries.map(([k, v]) => `<dt>${k}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  if (result.millet_detected !== undefined) { // disease module v2: image CNN with non-millet rejection
    els.resultView.innerHTML = renderDisease(result, version) +
      `<details><summary>Raw output</summary><pre class="note">${escH(JSON.stringify(result, null, 2))}</pre></details>`;
    return;
  }
  if (result.millet) { // crop module: the millet recommendation is the prediction
    els.resultView.innerHTML = `
      ${renderMillet(result.millet)}
      <details><summary>Raw output</summary><pre class="note">${escH(JSON.stringify(result.millet, null, 2))}</pre></details>
    `;
    return;
  }
  els.resultView.innerHTML = `
    <div class="answer">
      <div class="label">Prediction</div>
      <div class="value">${label ?? "see raw"}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>
    ${renderBuy(result.buy)}
    ${probs}
    <pre class="note">${JSON.stringify(result, null, 2)}</pre>
  `;
}

// Fertilizer: Amazon India / Flipkart search links for the predicted product (no prices).
const BUY_HOSTS = ["https://www.amazon.in/", "https://www.flipkart.com/"];
function renderBuy(buy) {
  if (!buy || !Array.isArray(buy.links)) return "";
  const online = navigator.onLine;
  const links = buy.links
    .filter((l) => BUY_HOSTS.some((h) => String(l.url).startsWith(h)))
    .map((l) => `<a class="btn buy" href="${escH(l.url)}" target="_blank" rel="noopener noreferrer"${online ? "" : ' aria-disabled="true" tabindex="-1"'}>Buy now on ${escH(l.platform)}</a>`)
    .join("");
  return `<div class="buy-box">
    <div class="buy-head"><strong>Buy online:</strong> <span>${escH(buy.product)}</span> <span class="mono">(${escH(buy.grade)})</span></div>
    <div class="buy-links">${links}</div>
    ${online ? "" : '<p class="note-line warn">No internet connection: the buy links work again when you are online.</p>'}
    <p class="note-line">${escH(buy.note)}</p>
    <p class="note-line">${escH(buy.subsidy_note)}</p>
  </div>`;
}
// re-draw the buy buttons when the connection changes
for (const ev of typeof window.addEventListener === "function" ? ["online", "offline"] : []) {
  window.addEventListener(ev, () => {
    const box = document.querySelector("#resultView .buy-box");
    const pre = document.querySelector("#resultView pre.note");
    if (!box || !pre) return;
    try { box.outerHTML = renderBuy(JSON.parse(pre.textContent).buy); } catch (e) { /* no result */ }
  });
}

function renderDisease(r, version) {
  const pct = (v) => `${Math.round(v * 1000) / 10}%`;
  const probs = Object.entries(r.probabilities || {}).sort((a, b) => b[1] - a[1]);
  const sub = r.status === "no_millet"
    ? "no disease predicted"
    : [`confidence ${pct(r.confidence)}`, version].filter(Boolean).join(" · ");
  return `
    <div class="answer">
      <div class="label">${r.status === "no_millet" ? "Image check" : "Leaf condition"}</div>
      <div class="value">${escH(r.disease)}</div>
      <div class="sub">${escH(sub)}</div>
    </div>
    <p class="note">${escH(r.message || "")}</p>
    ${probs.length ? `<dl class="kv">${probs.map(([k, v]) => `<dt>${escH(k)}</dt><dd>${pct(v)}</dd>`).join("")}</dl>` : ""}`;
}

const escH = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Millet-focused recommendation panel (data from src/millet.py via predict_one()["millet"]).
function renderMillet(m) {
  if (!m.ok) {
    return `<div class="millet-block"><div class="answer warn"><div class="label">Millet recommendation</div>
      <div class="value">Not available</div><div class="sub">${escH(m.message)}</div></div></div>`;
  }
  const best = m.ranking[0];
  const weak = m.status === "weak_match";
  const n2 = (v) => (v == null ? "—" : typeof v === "number" ? String(+v.toFixed(2)) : escH(v));
  const top3 = m.top3.map((t, i) => `<tr><td>${i + 1}</td><td>${escH(t.name)}<br><span class="muted-s">${escH(t.condition)} · reference ${escH(t.reference)}${m.units.mode === "direct" ? "" : " kg/ha"}</span></td>
      <td><span class="bar"><span style="width:${t.match_score}%"></span></span> ${n2(t.match_score)}${t.equal_npk_to_best ? `<br><span class="muted-s">equal NPK match to #1; environment decided the order</span>` : ""}${i > 0 && t.match_score > m.match_score ? `<br><span class="muted-s">higher score, but #1 also meets its K target within ±${n2(m.tolerance.value)} (evidence rule)</span>` : ""}</td>
      <td class="mono">${n2(t.npk_similarity)}</td><td class="mono">${n2(t.cultivation_suitability)}%</td></tr>`).join("");
  const npkRows = ["N", "P", "K"].map((k) => {
    const x = best.nutrients[k];
    if (!x.compared) {
      return `<tr><td>${k}</td><td class="mono">${n2(x.reading)}</td><td class="mono">0</td><td>no target</td><td>—</td>
        <td class="muted-s">not compared: the UP schedule gives 0 (no extra fertilizer), not a soil requirement</td></tr>`;
    }
    return `<tr><td>${k}</td><td class="mono">${n2(x.reading)}</td>
      <td class="mono">${m.units.mode === "direct" ? n2(x.reference_mg_kg) : `${n2(x.reference_kg_ha)} kg/ha → ${n2(x.reference_mg_kg)}`}</td>
      <td class="mono">${n2(x.interval[0])}–${n2(x.interval[1])}</td><td class="mono">${n2(x.difference)}</td>
      <td>${escH(x.category)} (${Math.round(x.similarity * 100)}%)</td></tr>`;
  }).join("");
  const env = best.environment;
  const envRows = Object.values(env.factors).map((f) => `<tr><td>${escH(f.label)}</td><td class="mono">${n2(f.value)}</td>
      <td class="mono">${n2(f.optimum[0])}–${n2(f.optimum[1])}</td><td>${escH(f.status)} (${Math.round(f.score * 100)}%)</td></tr>`).join("");
  const hum = m.inputs.Humidity == null ? "not given" : `${n2(m.inputs.Humidity)}% (recorded, not scored)`;
  const rain = m.inputs.Seasonal_Rainfall == null ? "not assessed (no seasonal figure)" : `${n2(m.inputs.Seasonal_Rainfall)} mm`;
  const ref = best.reference;
  const unver = m.unverified.map((u) => `<li>${escH(u.name)}: ${escH(u.status)}${u.cultivation_suitability != null ? ` · cultivation suitability ${u.cultivation_suitability}%` : ""}</li>`).join("");
  return `<div class="millet-block">
    <div class="answer${weak ? " warn" : ""}"><div class="label">MILLET RECOMMENDATION · Uttar Pradesh references</div>
      <div class="value">${escH(m.recommended_name)}</div>
      <div class="sub">match score ${n2(m.match_score)} · ${escH(best.condition)}${weak ? " · weak match" : ""}</div>
      <div class="sub">${escH(m.message)}</div></div>
    <div class="metrics" style="margin-top:0.6rem">
      <div class="metric"><div class="k">NPK reference similarity</div><div class="v">${n2(m.npk_similarity)}</div></div>
      <div class="metric"><div class="k">Cultivation suitability (environment)</div><div class="v">${n2(m.cultivation_suitability)}% · ${escH(best.cultivation_band)}</div></div>
    </div>
    <p class="note-line info">NPK reference similarity = how close the sensor reading is to the published UP fertilizer dose (converted to mg/kg; a dose is not a soil-test value). Cultivation suitability = whether temperature, pH and rainfall suit the crop. They answer different questions.</p>
    <h3 class="millet-h">Top 3 millet matches</h3>
    <table class="stack-table"><thead><tr><th>#</th><th>Millet</th><th>Match score</th><th>NPK similarity</th><th>Cultivation</th></tr></thead><tbody>${top3}</tbody></table>
    <h3 class="millet-h">NPK: actual readings vs reference (${escH(best.name)})</h3>
    <table class="stack-table"><thead><tr><th></th><th>Reading (mg/kg)</th><th>Reference${m.units.mode === "direct" ? " (compared as mg/kg)" : " dose → mg/kg"}</th><th>±${n2(m.tolerance.value)} range</th><th>Difference</th><th>Match</th></tr></thead><tbody>${npkRows}</tbody></table>
    <p class="note-line info">Matching tolerance ±${n2(m.tolerance.value)} ${escH(m.tolerance.unit)} (0–3 very close, 4–7 good, 8–10 within tolerance, more = reduced similarity). Conversion: ${escH(m.units.conversion)}. Status: <b>${escH(m.units.status)}</b>.</p>
    <h3 class="millet-h">Environmental assessment</h3>
    <table class="stack-table"><thead><tr><th>Factor</th><th>Value</th><th>Optimum</th><th>Result</th></tr></thead><tbody>${envRows}</tbody></table>
    <dl class="kv"><dt>Humidity</dt><dd>${escH(hum)}</dd><dt>Seasonal rainfall</dt><dd>${escH(rain)}</dd>
      <dt>Soil pH class</dt><dd>${escH(m.soil_analysis.ph_class)}</dd></dl>
    <h3 class="millet-h">Explanation</h3>
    <ul class="millet-why">${m.explanation.map((l) => `<li>${escH(l)}</li>`).join("")}</ul>
    <h3 class="millet-h">Agricultural reference source</h3>
    <dl class="kv"><dt>Reference</dt><dd>${escH(ref.dose_kg_ha)} (${escH(m.units.mode === "direct" ? "N:P2O5:K2O, published as kg/ha, compared as mg/kg numbers" : ref.unit)}) · ${escH(ref.condition)}</dd>
      <dt>Source</dt><dd>${escH(ref.source)}${ref.url ? ` · <a href="${escH(ref.url)}" target="_blank" rel="noopener">PDF</a>` : ""}</dd>
      <dt>Where</dt><dd>${escH(ref.location)}</dd><dt>Verification</dt><dd>${escH(ref.verification)}</dd>
      ${ref.conflict_note ? `<dt>Note</dt><dd>${escH(ref.conflict_note)}</dd>` : ""}</dl>
    <h3 class="millet-h">Not ranked</h3>
    <ul class="millet-why">${unver}</ul>
    ${m.caveats.map((c) => `<p class="note-line">${escH(c)}</p>`).join("")}
    <p class="note-line info">Method: ${escH(m.method)}.</p>
  </div>`;
}

els.sampleBtn.addEventListener("click", () => {
  const mod = state.modules.find((m) => m.id === state.current);
  if (mod) fillSample(mod);
});

els.liveFill.addEventListener("change", () => {
  const mod = state.modules.find((m) => m.id === state.current);
  resetLiveSession(); // drops any auto result still in flight
  if (mod) applyLiveMode(mod);
  liveFillTick();
});

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  const mod = state.modules.find((m) => m.id === state.current);
  if (!mod || autoOnly(mod)) return; // live mode: inference is automatic only
  if (els.runBtn.disabled) return;  // a manual run is already in progress
  runInference(mod);
});

// gen: set for automatic runs; the result is dropped if the module or mode changed meanwhile.
async function runInference(mod, gen) {
  const stale = () => mod.id !== state.current || (gen !== undefined && gen !== live.gen);
  els.formError.hidden = true;
  els.latency.textContent = gen !== undefined ? "auto: running…" : "running…";
  els.runBtn.disabled = true;
  try {
    await runInferenceRequest(mod, stale, gen !== undefined);
  } finally {
    els.runBtn.disabled = false;
  }
}

async function runInferenceRequest(mod, stale, isAuto) {
  if (!mod.ready) {
    els.formError.textContent = "This module is not ready yet (missing artifacts).";
    els.formError.hidden = false;
    els.latency.textContent = "";
    return;
  }

  const t0 = performance.now();
  try {
    let data;
    if (mod.id === "module_06_pearl_millet_disease" && els.leafImage.files[0]) {
      const fd = new FormData();
      fd.append("file", els.leafImage.files[0]);
      const res = await fetch(`/api/infer/${mod.id}/image`, { method: "POST", body: fd });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Image inference failed");
    } else {
      const features = readFeatures(mod);
      const res = await fetch(`/api/infer/${mod.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ features }),
      });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Inference failed");
    }
    if (stale()) return;
    showResult(data.result, performance.now() - t0);
    if (isAuto) els.latency.textContent = `auto · ${els.latency.textContent}`;
  } catch (err) {
    if (stale()) return;
    els.formError.textContent = err.message || String(err);
    els.formError.hidden = false;
    clearResult();
  }
}

async function boot() {
  const [mods, health] = await Promise.all([
    fetch("/api/modules").then((r) => r.json()),
    fetch("/api/health").then((r) => r.json()),
  ]);
  state.modules = mods;
  els.health.textContent = `${health.ready.length} ready · ${health.pending.length} pending`;
  renderNav();
  renderOverview();
  selectOverview();
}

// Phone access box in the left rail (start_dashboard.sh --phone turns it on)
async function loadPhoneBox() {
  const box = document.getElementById("phoneBox");
  if (!box) return;
  const p = await (await fetch("/api/phone")).json();
  box.hidden = false;
  if (p.enabled && p.url) {
    box.className = "phone-box";
    box.innerHTML = `<b>📱 Open on phone</b>Same Wi-Fi as this Mac:<br><a href="${escH(p.url)}">${escH(p.url)}</a>`;
  } else {
    box.className = "phone-box off";
    box.innerHTML = `<b>📱 Phone access: off</b>Restart with <code>--phone</code>:<br><code>${escH(p.how)}</code>`;
  }
}
loadPhoneBox().catch(() => {});

boot().catch((err) => {
  els.health.textContent = "API offline";
  els.formError.hidden = false;
  els.formError.textContent = String(err);
});
