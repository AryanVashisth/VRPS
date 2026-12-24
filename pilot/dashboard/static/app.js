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
const YIELD_ID = "module_05_crop_yield";
const YIELD_HINTS = { // v5: any year from 1998; blank optional fields are never invented
  Crop_Year: "any year, e.g. 2028",
  Area_ha: "blank = last recorded area (for production)",
  Season_Rain_mm: "blank = normal rain (future rain is unknown)",
};
let yieldOptions = null; // crops / seasons / districts from /api/yield/options
const MILLET_NAMES = {
  Bajra: "Bajra (pearl millet)", Jowar: "Jowar (sorghum)", Ragi: "Ragi (finger millet)",
  "Small millets": "Small millets (kodo, kutki, foxtail ...)",
};
// Season list follows the chosen millet (from the model's schema); keeps the current season if still valid.
function fillYieldSeasons(mod) {
  const crop = document.getElementById("f_Crop");
  const season = document.getElementById("f_Season");
  if (!crop || !season || season.tagName !== "SELECT") return;
  const keep = season.value;
  const list = (mod.schema?.seasons_by_crop || {})[crop.value] || [];
  season.innerHTML = list.map((s) => `<option value="${escH(s)}">${escH(s)}</option>`).join("");
  season.value = list.includes(keep) ? keep : (list.includes("Kharif") ? "Kharif" : list[0] || "");
}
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
  if (hold.avg5 && hold.avg5.mae != null) rows.push(["5-yr average MAE", hold.avg5.mae]);
  if (hold.recent_mean && hold.recent_mean.mae != null) rows.push(["Recent-mean MAE", hold.recent_mean.mae]);
  if (hold.persistence && hold.persistence.mae != null) rows.push([mod.id === YIELD_ID ? "Last-record MAE" : "Persistence MAE", hold.persistence.mae]);
  if (hold.ridge && hold.ridge.mae != null) rows.push(["Ridge MAE", hold.ridge.mae]);
  if (m.bajra_mae != null) rows.push(["Bajra MAE", m.bajra_mae]);
  if (m.macro_f1 != null && !rows.find((r) => r[0] === "Macro F1")) rows.push(["Macro F1", m.macro_f1]);
  if (m.mae != null && !rows.find((r) => r[0] === "MAE")) rows.push(["MAE", m.mae]);
  return rows.slice(0, 3);
}

window.openModule = function openModule(id) {
  if (id === "live") window.selectLive();
  else if (id === "auto") window.selectAuto();
  else if (id === "market") window.selectMarket && window.selectMarket();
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

  const marketLi = document.createElement("li");
  marketLi.innerHTML = `<button type="button" class="module-btn" data-id="market" aria-current="${state.current === "market" ? "true" : "false"}" onclick="openModule('market')">
    <span class="name">Mandi &amp; Market Rates</span>
    <span class="meta"><span class="pill ready">live</span><span>Agmarknet</span></span>
  </button>`;
  els.list.appendChild(marketLi);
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
  window.hideMarket && window.hideMarket();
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
  window.hideMarket && window.hideMarket();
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
  const riskRow = document.getElementById("riskRow");
  if (riskRow) {
    riskRow.hidden = !isDisease;
    if (riskRow.style) riskRow.style.display = isDisease ? "" : "none"; // weather disease risk: disease page only, whatever the CSS
    if (!isDisease) document.getElementById("riskOut").innerHTML = "";
  }

  const order = mod.feature_order || [];
  if (!order.length && isDisease) {
    els.formGrid.innerHTML = `<div class="field span-2"><p style="margin:0;color:var(--muted)">Upload a photo of one pearl millet leaf. The model predicts Healthy, Rust, Blast or Downy mildew; any other object (car, tomato, person ...) is answered with "No pearl millet leaf detected".</p></div>`;
    return;
  }

  for (const name of order) {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const isCat = ["Soil Type", "Crop Type", "Crop", "Season", "State", "District"].includes(name);
    const list = mod.id === YIELD_ID && isCat ? ` list="dl_${name}"` : "";
    if (mod.id === YIELD_ID && (name === "Crop" || name === "Season")) {
      // v4 yield: choose the millet and season from what the model has records for
      const opts = name === "Crop" ? (mod.schema?.crops || []) : [];
      wrap.innerHTML = `<label for="f_${name}">${name === "Crop" ? "Crop (millet)" : "Season"}</label><select id="f_${name}" name="${name}">${
        opts.map((c) => `<option value="${escH(c)}">${escH(MILLET_NAMES[c] || c)}</option>`).join("")}</select>`;
    } else if (isCat) {
      wrap.innerHTML = `<label for="f_${name}">${name}</label><input id="f_${name}" name="${name}" type="text" autocomplete="off"${list} /><datalist id="dl_${name}"></datalist>`;
    } else {
      const unit = mod.id === CROP_ID && ["N", "P", "K"].includes(name) ? " (mg/kg)" : "";
      const hint = mod.id === YIELD_ID && YIELD_HINTS[name] ? ` placeholder="${YIELD_HINTS[name]}"` : "";
      wrap.innerHTML = `<label for="f_${name}">${name}${unit}</label><input id="f_${name}" name="${name}" type="number" step="any"${hint} />`;
    }
    els.formGrid.appendChild(wrap);
  }
  if (mod.id === YIELD_ID) {
    const crop = document.getElementById("f_Crop");
    if (crop && mod.sample?.Crop) crop.value = mod.sample.Crop;
    fillYieldSeasons(mod); // season options must exist before fillSample sets the sample season
    crop?.addEventListener("change", () => fillYieldSeasons(mod));
    setupYieldLists();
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

// Yield v4: suggest only names the model has records for (crop -> seasons, state -> districts).
async function setupYieldLists() {
  try {
    if (!yieldOptions) {
      const r = await fetch("/api/yield/options");
      const j = await r.json();
      if (!j.ok || !j.options) return;
      yieldOptions = j.options;
    }
  } catch (e) {
    return; // suggestions are a convenience; typing still works
  }
  const fill = (name, values) => {
    const dl = document.getElementById(`dl_${name}`);
    if (dl) dl.innerHTML = values.map((v) => `<option value="${escH(v)}"></option>`).join("");
  };
  const refresh = () => {
    const crop = (document.getElementById("f_Crop")?.value || "").trim().toLowerCase();
    const state = (document.getElementById("f_State")?.value || "").trim().toLowerCase();
    const cropKey = yieldOptions.crops.find((c) => c.toLowerCase() === crop);
    const stateKey = Object.keys(yieldOptions.districts).find((s) => s.toLowerCase() === state);
    fill("Crop", yieldOptions.crops);
    fill("Season", cropKey ? yieldOptions.seasons_by_crop[cropKey] || [] : []);
    fill("State", Object.keys(yieldOptions.districts));
    fill("District", stateKey ? yieldOptions.districts[stateKey] : []);
  };
  for (const n of ["Crop", "State"]) document.getElementById(`f_${n}`)?.addEventListener("input", refresh);
  refresh();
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
    if (raw === "" && (mod.schema?.optional_inputs || []).includes(name)) {
      features[name] = null; // optional (yield v4: area / rain are filled from the district's records)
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
    ? rows.map(([k, v]) => `<div class="metric"><div class="k">${k}</div><div class="v">${mod.id === YIELD_ID && typeof v === "number" ? `${v.toFixed(1)} kg/ha` : fmt(v)}</div></div>`).join("")
    : `<div class="metric"><div class="k">Status</div><div class="v">${mod.ready ? "Artifacts present" : "Pending build"}</div></div>`;

  const honesty = [];
  if (mod.schema?.recommended_policy) honesty.push(`policy: ${mod.schema.recommended_policy}`);
  if (mod.schema?.train?.sources) honesty.push(`sources: ${(mod.schema.train.sources || []).join(", ")}`);
  if (mod.schema?.honesty) honesty.push(mod.schema.honesty);
  if (mod.id === "module_03_crop_recommendation") honesty.push("crop table has no pearl millet class");
  if (mod.id === "module_06_pearl_millet_disease") honesty.push("image CNN v2: Healthy, Rust, Blast, Downy mildew; rejects non-millet images; Blast comes from one field dataset only");
  if (mod.id === YIELD_ID) honesty.push(`v${mod.schema?.version || ""}: millet district yield in kg/ha (Bajra, Jowar, Ragi, Small millets) for any year; MAE from a rolling-origin test (targets 2012-2022, horizons 1-15 years) against the recent mean, last record, historical mean and trend${mod.schema?.metrics_holdout?.wape_pct != null ? `; WAPE ${mod.schema.metrics_holdout.wape_pct}%, R² ${mod.schema.metrics_holdout.r2}` : ""}`);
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

  const yieldLabel = result.avg5_kg_ha != null && result.yield_pred != null // yield v4 (its result also has a "crop" field)
    ? `${Math.round(result.yield_pred).toLocaleString("en-IN")} ${result.unit || "kg/ha"}` : null;
  const label =
    yieldLabel ||
    result.fertility ||
    result.crop ||
    result.fertilizer ||
    result.disease ||
    (result.yield_pred != null ? `${result.avg5_kg_ha != null ? Math.round(result.yield_pred).toLocaleString("en-IN") : fmt(result.yield_pred)}${result.unit ? " " + result.unit : ""}` : null) ||
    (result.recommended != null ? fmt(result.recommended) : null) ||
    (result.prediction != null ? fmt(result.prediction) : null);

  const agri = (y) => `${y}-${String(y + 1).slice(2)}`;
  const conf = result.confidence != null ? `confidence ${fmt(result.confidence)}`
    : result.avg5_kg_ha != null ? [ // yield v4
      `${result.crop} ${result.season}, ${result.district} ${agri(result.crop_year)}`,
      result.method && result.method !== "model"
        ? `recent average of ${(result.history_years_used || []).length} recorded years (model not used)`
        : `5-yr average ${Math.round(result.avg5_kg_ha).toLocaleString("en-IN")} kg/ha`,
      result.persistence_kg_ha != null ? `last recorded ${Math.round(result.persistence_kg_ha).toLocaleString("en-IN")} kg/ha (${agri(result.persistence_year)})` : "",
    ].filter(Boolean).join(" · ")
    : result.persistence_kg_ha != null ? `last year ${fmt(result.persistence_kg_ha)} kg/ha${result.known_district === false ? " · district not in training data" : ""}` : "";
  const warn = result.warning ? `<p class="note-line warn">${escH(result.warning)}</p>` : "";
  const version = result.model_version ? `v${result.model_version}` : "";

  let probs = "";
  if (result.probabilities && typeof result.probabilities === "object") {
    const entries = Object.entries(result.probabilities).sort((a, b) => b[1] - a[1]).slice(0, 6);
    probs = `<dl class="kv">${entries.map(([k, v]) => `<dt>${k}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  if (result.millet_detected !== undefined) { // disease module v2: image CNN with non-millet rejection
    els.resultView.innerHTML = renderDiseaseView(result, version);
    return;
  }
  if (result.case && String(result.model_version || "").startsWith("5")) { // yield v5: cases A-E, any year
    els.resultView.innerHTML = renderYield(result, version) +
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
    ${warn}
    ${renderBuy(result.buy)}
    ${probs}
    <pre class="note">${JSON.stringify(result, null, 2)}</pre>
  `;
}

// ---------------------------------------------------------------- yield v5
const nIN = (v, d = 0) => (v == null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d }));
const agriY = (y) => `${y}-${String(y + 1).slice(2)}`;
const CASE_TEXT = {
  A: "district records (good coverage)", B: "district records (incomplete)", C: "few district records + state context",
  D: "state-level evidence (no usable district records)", E: "insufficient data",
};

function renderYield(r, version) {
  const msgs = (r.messages || []).map((m) => `<li class="${m.level === "warn" ? "warn-text" : ""}">${escH(m.text)}</li>`).join("");
  const where = `${r.crop} ${r.season || ""}, ${r.district}, ${r.state} · ${agriY(r.crop_year)}`;
  if (r.status === "insufficient_data") {
    return `
      <div class="answer warn">
        <div class="label">Yield estimate</div>
        <div class="value">Insufficient data</div>
        <div class="sub">${escH(where)} · no estimate made</div>
      </div>
      <ul class="advice-list yield-msgs">${msgs}</ul>
      ${yieldChart(r)}`;
  }
  const h = r.horizon || {}, a = r.availability || {}, rel = r.reliability;
  const diff = r.difference_from_historical_mean_kg_ha;
  const pct = r.historical_mean_kg_ha ? Math.round((diff / r.historical_mean_kg_ha) * 100) : null;
  const rows = [
    ["Predicted yield", `${nIN(r.yield_pred)} kg/ha (${r.yield_t_ha} t/ha)`],
    ["Estimated production", r.production_tonnes_estimate != null ? `${nIN(r.production_tonnes_estimate, 1)} t (${nIN(r.area_ha)} ha × yield; area ${r.area_source})` : r.area_source],
    ["Crop · season", `${r.crop} · ${r.season}${r.season_source !== "given" ? " (" + r.season_source + ")" : ""}`],
    [`Historical average (${r.history_level})`, r.historical_mean_kg_ha != null ? `${nIN(r.historical_mean_kg_ha)} kg/ha · ${r.historical_mean_basis}` : "—"],
    ["Last usable record", r.persistence_year != null ? `${nIN(r.persistence_kg_ha)} kg/ha (${agriY(r.persistence_year)})` : "—"],
    ["Difference from average", diff != null ? `${diff >= 0 ? "+" : ""}${nIN(diff)} kg/ha${pct != null ? ` (${pct >= 0 ? "+" : ""}${pct}%)` : ""}` : "—"],
    ["Recent mean used as anchor", `${nIN(r.recent_mean_kg_ha)} kg/ha (${(r.recent_mean_years || []).join(", ")})`],
    ["Data available", a.usable_years ? `${a.usable_years} usable years, ${agriY(a.first_year)} to ${agriY(a.last_year)}; ${(a.years_without_des_record || []).length} gap year(s); DES data end ${agriY(a.data_end_year)}` : "—"],
    ["Forecast horizon", h.beyond_records ? `${h.years_ahead} year(s) beyond the records (from ${h.origin_year})${h.tested ? "" : " · beyond the tested 15 years"}` : `within the record period (uses records up to ${h.origin_year})`],
    ["Evidence", `Case ${r.case}: ${CASE_TEXT[r.case] || ""}`],
    ["Rain", r.rain?.source === "given" ? `${nIN(r.rain.season_rain_mm)} mm (${r.rain.percent_of_normal}% of normal)` : (r.rain?.source || "—")],
    ["Typical error here", rel ? `±${nIN(rel.typical_abs_error_kg_ha)} kg/ha MAE (WAPE ${rel.wape_pct}%; ${nIN(rel.n_test_cases)} test cases, ${rel.basis.replace("rolling-origin test, ", "")})` : "not available for this horizon / evidence"],
    ...(rel && rel.range_80pct_kg_ha ? [["80% of past outcomes", `${nIN(rel.range_80pct_kg_ha[0])}–${nIN(rel.range_80pct_kg_ha[1])} kg/ha`]] : []),
    ...(r.actual_record_kg_ha != null ? [["DES record for this year", `${nIN(r.actual_record_kg_ha)} kg/ha (check)`]] : []),
  ];
  return `
    <div class="answer${r.case === "D" ? " warn" : ""}">
      <div class="label">${h.beyond_records ? "Yield forecast" : "Yield estimate"}</div>
      <div class="value">${nIN(r.yield_pred)} kg/ha</div>
      <div class="sub">${escH([where, `Case ${r.case}`, version].join(" · "))}</div>
    </div>
    <ul class="advice-list yield-msgs">${msgs}</ul>
    ${yieldChart(r)}
    <dl class="kv yield-kv">${rows.map(([k, v]) => `<dt>${escH(k)}</dt><dd>${escH(v)}</dd>`).join("")}</dl>
    <p class="note-line">Method: ${escH(r.method)}. Historical values are DES records; missing years are left as gaps, never filled.</p>`;
}

// Recorded yields (gaps kept: lines join consecutive years only), unusable rows hollow, forecast as a dashed diamond.
function yieldChart(r) {
  const hist = r.history || [];
  const pts = hist.filter((p) => p.yield_kg_ha != null);
  const fy = r.crop_year, fv = r.yield_pred;
  if (!pts.length && fv == null) return "";
  const end = r.availability?.data_end_year || Math.max(...hist.map((p) => p.year), fy);
  const x0 = Math.min(...hist.map((p) => p.year), fy) - 0.5, x1 = Math.max(end, fy) + 0.5;
  const vals = pts.map((p) => p.yield_kg_ha).concat(fv != null ? [fv] : []);
  if (r.reliability?.range_80pct_kg_ha) vals.push(r.reliability.range_80pct_kg_ha[1]);
  const vmax = Math.max(100, ...vals) * 1.08;
  const W = 560, H = 210, L = 46, R = 10, T = 12, B = 26;
  const X = (y) => L + ((y - x0) / (x1 - x0)) * (W - L - R);
  const Y = (v) => T + (1 - v / vmax) * (H - T - B);
  let s = "";
  if (fy > end) s += `<rect x="${X(end + 0.5)}" y="${T}" width="${X(x1) - X(end + 0.5)}" height="${H - T - B}" fill="#b86a2a" opacity="0.08"/>
    <text x="${X(end + 0.5) + 4}" y="${T + 11}" font-size="10" fill="#7a4214">beyond DES records</text>`;
  for (let i = 0; i <= 4; i++) {
    const v = (vmax / 4) * i;
    s += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#c5cec3" stroke-width="0.5"/><text x="${L - 4}" y="${Y(v) + 3}" font-size="9" text-anchor="end" fill="#5c6b61">${Math.round(v)}</text>`;
  }
  const step = x1 - x0 > 30 ? 5 : x1 - x0 > 12 ? 2 : 1;
  for (let y = Math.ceil(x0); y <= x1; y++) if (y % step === 0) s += `<text x="${X(y)}" y="${H - 8}" font-size="9" text-anchor="middle" fill="#5c6b61">${y}</text>`;
  const ok = pts.filter((p) => p.flag === "ok").sort((a, b) => a.year - b.year);
  for (let i = 1; i < ok.length; i++) if (ok[i].year === ok[i - 1].year + 1)
    s += `<line x1="${X(ok[i - 1].year)}" y1="${Y(ok[i - 1].yield_kg_ha)}" x2="${X(ok[i].year)}" y2="${Y(ok[i].yield_kg_ha)}" stroke="#2f6b45" stroke-width="1.5"/>`;
  for (const p of pts) {
    const used = p.flag === "ok";
    s += `<circle cx="${X(p.year)}" cy="${Y(p.yield_kg_ha)}" r="${used ? 2.8 : 3.2}" fill="${used ? "#2f6b45" : "none"}" stroke="${used ? "#2f6b45" : "#8f3b2c"}" stroke-width="1.2"><title>${agriY(p.year)}: ${nIN(p.yield_kg_ha)} kg/ha${used ? "" : " (" + p.flag.replace("_", " ") + ", not used)"}</title></circle>`;
  }
  for (const p of hist.filter((q) => q.yield_kg_ha == null))
    s += `<text x="${X(p.year)}" y="${H - B - 3}" font-size="10" text-anchor="middle" fill="#8f3b2c">×<title>${agriY(p.year)}: production not published</title></text>`;
  if (fv != null) {
    const band = r.reliability?.range_80pct_kg_ha;
    if (band) s += `<line x1="${X(fy)}" x2="${X(fy)}" y1="${Y(band[0])}" y2="${Y(band[1])}" stroke="#b86a2a" stroke-width="2" opacity="0.45"/>`;
    const lastOk = ok.filter((p) => p.year < fy).pop();
    if (lastOk) s += `<line x1="${X(lastOk.year)}" y1="${Y(lastOk.yield_kg_ha)}" x2="${X(fy)}" y2="${Y(fv)}" stroke="#b86a2a" stroke-width="1.2" stroke-dasharray="4 3"/>`;
    const cx = X(fy), cy = Y(fv);
    s += `<path d="M${cx} ${cy - 6}L${cx + 6} ${cy}L${cx} ${cy + 6}L${cx - 6} ${cy}Z" fill="#b86a2a" stroke="#7a4214"><title>${agriY(fy)}: ${nIN(fv)} kg/ha (model)</title></path>`;
  }
  return `<figure class="yield-chart">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Recorded yields and the estimate">${s}</svg>
    <figcaption><span class="lg ok"></span>DES record (used) <span class="lg flag"></span>DES row not used <span class="lg x">×</span>production not published <span class="lg fc"></span>model estimate${r.reliability?.range_80pct_kg_ha ? " (bar: 80% range)" : ""} · gaps = no DES record · ${r.history_level === "state" ? "state-level series" : "district series"}</figcaption>
  </figure>`;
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

// Disease page: one simple card for the farmer (disease, health score, curable or not,
// prevention, treatment, what to spray and where to buy). Text comes from
// reference/disease_care.json in the chosen language; model details sit under "Technical details".
let diseaseCare = null;
let lastDisease = null;
Promise.resolve().then(() => fetch("/api/disease/care")).then((r) => r.json()).then((c) => { diseaseCare = c; rerenderDisease(); }).catch(() => {});
function rerenderDisease() {
  if (!lastDisease || !els.resultView || els.resultView.hidden || !els.resultView.querySelector(".farm-card")) return;
  els.resultView.innerHTML = renderDiseaseView(lastDisease.r, lastDisease.version);
}
if (typeof document.addEventListener === "function") document.addEventListener("vrps:lang", rerenderDisease);
for (const ev of typeof window.addEventListener === "function" ? ["online", "offline"] : []) window.addEventListener(ev, rerenderDisease);
const L = (obj, k) => (obj ? obj[`${k}_${(window.vrpsLang && window.vrpsLang()) || "en"}`] ?? obj[`${k}_en`] : null);
const isHi = () => window.vrpsLang && window.vrpsLang() === "hi";

function renderDiseaseView(r, version) {
  return renderDisease(r, version) +
    `<details><summary>Raw output</summary><pre class="note">${escH(JSON.stringify(r, null, 2))}</pre></details>`;
}

function renderDisease(r, version) {
  lastDisease = { r, version };
  const pct = (v) => `${Math.round(v * 1000) / 10}%`;
  const probs = Object.entries(r.probabilities || {}).sort((a, b) => b[1] - a[1]);
  const technical = `<details class="tech"><summary>Technical details</summary>
      <p class="note-line">${escH([r.confidence != null ? `confidence ${pct(r.confidence)}` : "", version].filter(Boolean).join(" · "))}</p>
      ${probs.length ? `<dl class="kv">${probs.map(([k, v]) => `<dt>${escH(k)}</dt><dd>${pct(v)}</dd>`).join("")}</dl>` : ""}
      ${renderRunnerUp(r)}
      ${renderSeverity(r)}
      ${renderHeatmap(r.heatmap)}
      ${renderRegions(r.regions, r.regions_note_en)}
      ${renderAdvice(r.advice)}
    </details>`;

  if (r.status === "no_millet" || r.status === "bad_photo") {
    return `<div class="farm-card">
      <div class="answer warn"><div class="label">${r.status === "no_millet" ? "Image check" : "Photo check"}</div>
        <div class="value">${escH(r.disease)}</div><div class="sub">no disease predicted</div></div>
      <p class="note">${escH(r.message || "")}</p>
      ${renderQuality(r.quality)}
    </div>${technical}`;
  }
  if (r.status === "uncertain") {
    return `<div class="farm-card">${renderUncertain(r)}</div>${technical}`;
  }

  const care = diseaseCare && diseaseCare.diseases ? diseaseCare.diseases[r.disease] : null;
  const name = (r.advice && (isHi() ? r.advice.name_hi : r.advice.name_en)) || r.disease;
  const hs = (r.health_score || {}).score;
  const hsCls = hs == null ? "" : hs >= 75 ? "good" : hs >= 50 ? "mid" : "low";
  const cur = care ? care.curable : undefined;
  const curText = cur === true ? (isHi() ? "हाँ" : "Yes") : cur === false ? (isHi() ? "नहीं" : "No") : (isHi() ? "रोग नहीं" : "No disease");
  const list = (arr) => (arr && arr.length ? `<ul class="advice-list">${arr.map((x) => `<li>${escH(x)}</li>`).join("")}</ul>` : "");
  const online = navigator.onLine;
  const prods = care ? (care.products || []).map((id) => {
    const p = diseaseCare.products[id];
    if (!p) return "";
    const links = (p.links || []).filter((l) => BUY_HOSTS.some((h) => String(l.url).startsWith(h)))
      .map((l) => `<a class="btn buy" href="${escH(l.url)}" target="_blank" rel="noopener noreferrer"${online ? "" : ' aria-disabled="true" tabindex="-1"'}>${isHi() ? `${escH(l.platform)} पर खरीदें` : `Buy on ${escH(l.platform)}`}</a>`).join("");
    return `<div class="spray"><div><strong>${escH(p.name)}</strong><span class="muted-s"> · ${escH(L(p, "dose"))}</span></div><div class="buy-links">${links}</div></div>`;
  }).join("") : "";

  return `<div class="farm-card" data-i18n-skip>
    <div class="answer${r.disease === "Healthy" ? "" : " sick"}">
      <div class="label">${isHi() ? "रोग जाँच" : "Disease check"}</div>
      <div class="value">${escH(name)}</div>
      ${r.advice ? `<div class="sub">${escH(L(r.advice, "what"))}</div>` : ""}
    </div>
    <div class="metrics farm-tiles">
      <div class="metric"><div class="k">${isHi() ? "फसल स्वास्थ्य अंक" : "Crop health score"}</div>
        <div class="v hs-${hsCls}">${hs != null ? `${hs} / 100` : "—"}</div>
        ${hs == null ? `<div class="muted-s">${isHi() ? "इस फ़ोटो से नापा नहीं जा सका। एक हरी पत्ती का पास से फ़ोटो लें।" : "Could not be measured from this photo. Take a close photo of one green leaf."}</div>` : ""}</div>
      <div class="metric"><div class="k">${isHi() ? "क्या इलाज संभव है?" : "Can it be cured?"}</div>
        <div class="v cure-${cur === true ? "yes" : cur === false ? "no" : "none"}">${escH(curText)}</div></div>
    </div>
    ${care ? `<p class="cure-line">${escH(L(care, "curable"))}</p>` : (diseaseCare ? "" : `<p class="note-line">${isHi() ? "सलाह लोड हो रही है…" : "Loading advice…"}</p>`)}
    ${care && (L(care, "cure") || []).length ? `<h5>${isHi() ? "इलाज कैसे करें" : "How to treat it"}</h5>${list(L(care, "cure"))}` : ""}
    ${care ? `<h5>${isHi() ? "बचाव कैसे करें" : "How to prevent it"}</h5>${list(L(care, "prevent"))}` : ""}
    ${prods ? `<h5>${isHi() ? "क्या छिड़कें और कहाँ से खरीदें" : "What to spray and where to buy"}</h5>${prods}
      ${online ? "" : `<p class="note-line warn">${isHi() ? "इंटरनेट नहीं है: ऑनलाइन होने पर खरीद लिंक काम करेंगे।" : "No internet connection: the buy links work again when you are online."}</p>`}
      <p class="note-line">${escH(L(diseaseCare, "buy_note"))}</p>` : ""}
    ${care && r.disease !== "Healthy" ? `<p class="note-line warn-text">${escH(L(diseaseCare, "safety"))}</p>` : ""}
    ${diseaseCare ? `<details class="src"><summary>${isHi() ? "स्रोत" : "Sources"}</summary><ul class="src-list">${(diseaseCare.sources || []).map((x) => `<li><a href="${escH(x.url)}" target="_blank" rel="noopener">${escH(x.title)}</a></li>`).join("")}</ul></details>` : ""}
  </div>${technical}`;
}

const CAT_TEXT = { fungal: "Fungal disease", bacterial: "Bacterial disease", viral: "Viral disease", pest: "Pest damage",
  nutrient: "Nutrient deficiency", environmental: "Environmental stress", unknown: "Unknown or inconclusive" };

// Low confidence: show the alternatives as possibilities, never as a diagnosis.
function renderUncertain(r) {
  if (r.status === "ok") return renderRunnerUp(r);
  if (r.status !== "uncertain") return "";
  const probs = Object.entries(r.probabilities || {}).sort((a, b) => b[1] - a[1]);
  const alts = (r.alternatives || probs.map(([disease, share]) => ({ disease, share })))
    .map((a) => `<li>${escH(a.disease)} <span class="muted-s">${Math.round(a.share * 100)}%</span></li>`).join("");
  return `<div class="quality-box"><strong>Not a diagnosis.</strong> Possible conditions, most likely first:
    <ul class="advice-list">${alts}</ul>
    ${r.margin != null && r.margin < 0.2 ? `<p class="note-line">The top two are only ${Math.round(r.margin * 100)} points apart, so the app will not pick one for you. Rust and downy mildew in particular look alike on a photo.</p>` : ""}
    <p class="note-line">Retake a close-up of one leaf in daylight, or show the plant to your local KVK or agriculture officer.</p></div>`;
}

// Even a confident answer says what came second, so a wrong name is visible instead of hidden.
function renderRunnerUp(r) {
  const probs = Object.entries(r.probabilities || {}).sort((a, b) => b[1] - a[1]);
  if (probs.length < 2 || r.disease === "Healthy") return "";
  const [, second] = probs[1];
  if (second < 0.1) return "";
  return `<p class="note-line">Second reading: ${escH(probs[1][0])} at ${Math.round(second * 100)}%. The photo model
    learned from a fixed set of photos, so a leaf shot differently can land on the wrong name — if what you see on the
    plant fits the second one better, trust your eyes and ask your local KVK.</p>`;
}

function renderSeverity(r) {
  if (r.status !== "ok" && r.status !== "uncertain") return "";
  const s = r.severity || {};
  const hs = r.health_score || {};
  const t = r.trend || {};
  const lvl = s.level || "unknown";
  const tiles = [
    ["Category", r.category ? CAT_TEXT[r.category] : (r.disease === "Healthy" ? "No disease seen" : "—")],
    ["Severity (image estimate)", lvl === "unknown" ? "not measurable" : lvl === "none" ? "none" : `${lvl} · ${Math.round((s.symptom_share || 0) * 1000) / 10}% of leaf`],
    ["Crop health score", hs.score != null ? `${hs.score} / 100` : "not scored"],
    ["Trend (this field)", t.trend ? `${t.trend}${t.change != null ? ` (${t.change > 0 ? "+" : ""}${t.change})` : ""}` : "need 2 scans"],
  ];
  return `<div class="metrics sev-row">${tiles.map(([k, v]) => `<div class="metric"><div class="k">${escH(k)}</div><div class="v sev-${escH(String(v).split(" ")[0])}">${escH(v)}</div></div>`).join("")}</div>
    <details><summary>How severity and score are measured</summary>
      <p class="note-line info">${escH(s.method_en || s.reason_en || hs.reason_en || "")}</p>
      ${s.basis_en ? `<p class="note-line info">${escH(s.basis_en)}</p>` : ""}
      ${(hs.breakdown || []).length ? `<ul class="advice-list">${hs.breakdown.map((b) => `<li>${b.points} — ${escH(b.why_en)}</li>`).join("")}</ul>` : ""}
      ${hs.method_en ? `<p class="note-line info">${escH(hs.method_en)}</p>` : ""}
      ${t.rule_en ? `<p class="note-line info">${escH(t.rule_en)}</p>` : ""}
    </details>`;
}

function renderRegions(g, note) {
  if (!g || !g.tiles) return "";
  const cells = g.tiles.map((t) => {
    const cls = t.status === "skipped" ? "skip" : t.status !== "ok" ? "unsure" : t.disease === "Healthy" ? "healthy" : "sick";
    const label = t.status === "skipped" ? "—" : t.status === "ok" ? t.disease : t.status === "no_millet" ? "not leaf" : "unsure";
    return `<div class="rg ${cls}" title="${escH(label)}">${escH(label)}</div>`;
  }).join("");
  const counts = Object.entries(g.counts || {}).map(([k, v]) => `${escH(k)}: ${v}`).join(" · ") || "no confident region";
  return `<details class="heat-box"><summary>Multiple-leaf scan: ${g.confident} of ${g.analysed} regions read${g.diseased_share != null ? ` · ${Math.round(g.diseased_share * 100)}% of read regions show disease` : ""}</summary>
    <div class="region-grid" style="grid-template-columns:repeat(${g.grid},1fr)">${cells}</div>
    <p class="note-line info">${escH(counts)}</p>
    <p class="note-line">${escH(g.note_en)}</p>${note ? `<p class="note-line">${escH(note)}</p>` : ""}</details>`;
}

// What was wrong with the photo, and the measurements behind that judgement.
function renderQuality(q) {
  if (!q || q.ok) return "";
  const m = q.measurements || {};
  const lim = q.limits || {};
  const rows = [["sharpness", m.sharpness, `min ${lim.min_sharpness}`],
                ["brightness", m.brightness, `${lim.min_brightness}–${lim.max_brightness}`],
                ["bright spots", m.clipping, `max ${lim.max_clipping}`],
                ["leaf fills frame", m.leaf_share, `min ${lim.min_leaf_share}`]];
  return `<div class="quality-box">
    <ul class="advice-list">${(q.advice || []).map((a) => `<li>${escH(a)}</li>`).join("")}</ul>
    <details><summary>Photo measurements</summary>
      <table class="mini"><thead><tr><th>measure</th><th>this photo</th><th>accepted</th></tr></thead>
      <tbody>${rows.map(([k, v, l]) => `<tr><td>${escH(k)}</td><td class="mono">${escH(v)}</td><td class="mono">${escH(l)}</td></tr>`).join("")}</tbody></table>
      <p class="note-line">Limits are the 1st/99th percentile of the photos the model was trained on, taken per photo source.</p>
    </details></div>`;
}

// Grad-CAM overlay: which pixels decided the answer.
function renderHeatmap(h) {
  if (!h || !h.url) return "";
  return `<details class="heat-box" open>
    <summary>Where the model looked</summary>
    <img class="heatmap" src="${escH(h.url)}" alt="Heatmap over the leaf photo showing which areas the model used">
    <p class="note-line">Red marks the pixels that decided the answer. Attention in the outer ring:
      ${escH(h.border_share)} (0.44 would mean the model is spread evenly over the whole photo, so a
      lower number means it is reading the leaf, not the background).</p>
  </details>`;
}

// What the disease is and what to do, from published TNAU / ICRISAT material.
function renderAdvice(a) {
  if (!a) return "";
  const src = (a.sources || []).map((s) => `<li><a href="${escH(s.url)}" target="_blank" rel="noopener">${escH(s.title)}</a></li>`).join("");
  return `<div class="advice-box">
    <h4>${escH(a.name_en)}</h4>
    <p>${escH(a.what_en)}</p>
    ${a.favours_en ? `<p class="note-line"><strong>Weather that favours it:</strong> ${escH(a.favours_en)}</p>` : ""}
    <h5>What to do</h5>
    <ul class="advice-list">${(a.do_en || []).map((d) => `<li>${escH(d)}</li>`).join("")}</ul>
    <p class="note-line warn-text">${escH(a.disclaimer_en || "")}</p>
    ${src ? `<details><summary>Sources</summary><ul class="src-list">${src}</ul></details>` : ""}
  </div>`;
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
    const photo = mod.id === "module_06_pearl_millet_disease" ? currentLeafPhoto() : null;
    if (photo) {
      // crop-health scan: same model and answer as /api/infer/.../image, plus severity, regions,
      // health score and a saved history entry (crop_health_api.py)
      const fd = new FormData();
      fd.append("file", photo);
      fd.append("field", (document.getElementById("scanField")?.value || "main").trim() || "main");
      const res = await fetch("/api/health/scan", { method: "POST", body: fd });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Image inference failed");
    } else if (mod.id === "module_06_pearl_millet_disease" && !(mod.feature_order || []).length) {
      throw new Error("Choose or take a leaf photo first.");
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

// Leaf photo from the file picker, the phone camera input or the guided camera (health.js sets
// window.hxCapturedPhoto); whichever was chosen last wins.
let lastPhoto = null;
function currentLeafPhoto() { return lastPhoto; }
for (const id of ["leafImage", "leafCapture"]) {
  document.getElementById(id)?.addEventListener("change", (e) => {
    if (e.target.files[0]) { lastPhoto = e.target.files[0]; window.hxPhotoChosen && window.hxPhotoChosen(lastPhoto); }
  });
}
window.setLeafPhoto = (file) => { lastPhoto = file; window.hxPhotoChosen && window.hxPhotoChosen(file); };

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


// ---- Weather-based disease risk (no photo): /api/disease/risk
const riskBtn = document.getElementById("riskBtn");
if (riskBtn) {
  riskBtn.addEventListener("click", async () => {
    const out = document.getElementById("riskOut");
    out.innerHTML = `<p class="note">Checking the forecast ...</p>`;
    riskBtn.disabled = true;
    try {
      const res = await fetch("/api/disease/risk?days=7");
      const data = await res.json();
      out.innerHTML = renderRisk(data);
    } catch (e) {
      out.innerHTML = `<p class="note warn-text">Could not get the forecast: ${escH(e.message)}</p>`;
    } finally {
      riskBtn.disabled = false;
    }
  });
}

function renderRisk(data) {
  if (!data.ok) return `<p class="note warn-text">${escH(data.reason || "Not available")}</p>`;
  const r = data.risk;
  if (!r || !r.available) return `<p class="note warn-text">${escH((r && r.reason) || "No forecast")}</p>`;
  const order = { high: 0, moderate: 1, low: 2 };
  const rows = Object.entries(r.diseases)
    .sort((a, b) => order[a[1].level] - order[b[1].level])
    .map(([name, d]) => `<tr class="risk-${escH(d.level)}">
      <td>${escH(name)}</td>
      <td><span class="risk-pill risk-${escH(d.level)}">${escH(d.level)}</span></td>
      <td class="mono">${d.favourable_day_count} / ${r.days_in_forecast}</td>
      <td>${escH(d.condition_en)}${d.estimated ? ' <span class="muted-s">(dew estimated from humidity)</span>' : ""}</td>
    </tr>`).join("");
  return `<div class="risk-box">
    <table class="mini"><thead><tr><th>Disease</th><th>Risk</th><th>Favourable days</th><th>Condition</th></tr></thead>
      <tbody>${rows}</tbody></table>
    <p class="note-line warn-text">${escH(r.disclaimer_en)}</p>
    <details><summary>How this is decided</summary>
      <p class="note-line">${escH(r.rule.explanation_en)}</p>
      <p class="note-line">${escH(r.rule.caveat_en)}</p>
      <p class="note-line">Thresholds: Thakur, Sharma and Rao (2011), Screening Techniques for Pearl Millet
        Diseases, ICRISAT Information Bulletin 89.</p>
    </details></div>`;
}
