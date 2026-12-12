const state = {
  modules: [],
  current: null,
  inputs: {},  // module id -> values last typed on its page
  results: {}, // module id -> { result, at, source } last prediction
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
  allView: document.getElementById("allView"),
  allCards: document.getElementById("allCards"),
  allRunBtn: document.getElementById("allRunBtn"),
  allStatus: document.getElementById("allStatus"),
};

const ALL_VIEW = "__all__";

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
  if (id === "overview") selectOverview();
  else if (id === ALL_VIEW) selectAll();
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

  const allLi = document.createElement("li");
  allLi.innerHTML = `<button type="button" class="module-btn" data-id="${ALL_VIEW}" aria-current="${state.current === ALL_VIEW ? "true" : "false"}" onclick="openModule('${ALL_VIEW}')">
    <span class="name">All predictions</span>
    <span class="meta"><span class="pill">one page</span></span>
  </button>`;
  els.list.appendChild(allLi);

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
  saveCurrentInputs();
  state.current = null;
  els.overview.classList.add("active");
  els.overview.hidden = false;
  els.workGrid.hidden = true;
  els.allView.hidden = true;
  els.title.textContent = "Pilot stack";
  els.subtitle.textContent = "Run each shipped module with the same schema the Android path will use.";
  renderNav();
  if (typeof refreshLiveBox === "function" && lv.box) refreshLiveBox();
}

function selectModule(id) {
  const mod = state.modules.find((m) => m.id === id);
  if (!mod) return;
  saveCurrentInputs();
  state.current = id;
  els.overview.classList.remove("active");
  els.overview.hidden = true;
  els.workGrid.hidden = false;
  els.allView.hidden = true;
  els.title.textContent = mod.short;
  els.subtitle.textContent = `${mod.id} · ${mod.original} · ${mod.task}`;
  els.taskPill.textContent = mod.task;
  buildForm(mod);
  renderMetrics(mod);
  clearResult();
  renderNav();
  refreshLiveBox();
}

function buildForm(mod) {
  els.formGrid.innerHTML = "";
  els.formError.hidden = true;
  const isDisease = mod.id === "module_06_pearl_millet_disease";
  els.imageRow.hidden = !isDisease;

  const order = mod.feature_order || [];
  if (!order.length && isDisease) {
    els.formGrid.innerHTML = `<div class="field span-2"><p style="margin:0;color:var(--muted)">Upload a millet leaf image (pearl or finger millet). It is resized to 224x224 and sent straight to the ONNX CNN model.</p></div>`;
    return;
  }

  for (const name of order) {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const isCat = ["Soil Type", "Crop Type", "Crop", "Season", "State"].includes(name);
    if (isCat) {
      wrap.innerHTML = `<label for="f_${name}">${name}</label><input id="f_${name}" name="${name}" type="text" autocomplete="off" />`;
    } else {
      wrap.innerHTML = `<label for="f_${name}">${name}</label><input id="f_${name}" name="${name}" type="number" step="any" />`;
    }
    els.formGrid.appendChild(wrap);
  }
  fillSample(mod);
  for (const [k, v] of Object.entries(state.inputs[mod.id] || {})) {
    const input = document.getElementById(`f_${k}`);
    if (input) input.value = v;
  }
}

function fillSample(mod) {
  const sample = mod.sample || {};
  for (const [k, v] of Object.entries(sample)) {
    const input = document.getElementById(`f_${k}`);
    if (input) {
      input.value = v;
      input.classList.remove("is-live");
      input.title = "";
    }
  }
}

function readFeatures(mod) {
  const features = {};
  for (const name of mod.feature_order || []) {
    const input = document.getElementById(`f_${name}`);
    if (!input) continue;
    const raw = input.value;
    if (raw === "") throw new Error(`Missing ${name}`);
    const numeric = !["Soil Type", "Crop Type", "Crop", "Season", "State"].includes(name);
    features[name] = numeric ? Number(raw) : raw;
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
  if (mod.id === "module_03_crop_recommendation") honesty.push("v1.2 QDA, 8 millets + sorghum; holdout 94.8%; confidence unreliable far outside training ranges");
  if (mod.id === "module_06_pearl_millet_disease") honesty.push("v4 CNN, 8 classes; finger millet + pearl millet photos; small classes 150-230 train photos; not field-tested");
  if (mod.id === "module_05_crop_yield") honesty.push("coconut dominates all-crop MAE; check Bajra slice");
  if (mod.id === "module_04_fertilizer_recommendation") honesty.push("99 rows after dedupe; CV macro F1 is the trust metric");
  els.schemaNote.textContent = honesty.join("\n") || "schema loaded";
}

function clearResult() {
  els.resultEmpty.hidden = false;
  els.resultView.hidden = true;
  els.resultView.innerHTML = "";
  els.latency.textContent = "";
}

function showResult(result, ms, auto = false) {
  els.resultEmpty.hidden = true;
  els.resultView.hidden = false;
  const at = new Date().toLocaleTimeString();
  els.latency.textContent = `${auto ? "live · " : ""}${at} · ${ms.toFixed(0)} ms`;

  const label = predictionLabel(result);
  const conf = result.confidence != null ? `confidence ${fmt(result.confidence)}` : "";
  const version = result.model_version ? `v${result.model_version}` : "";

  let probs = "";
  if (result.probabilities && typeof result.probabilities === "object") {
    const entries = Object.entries(result.probabilities).sort((a, b) => b[1] - a[1]).slice(0, 6);
    probs = `<dl class="kv">${entries.map(([k, v]) => `<dt>${k}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  els.resultView.innerHTML = `
    <div class="answer">
      <div class="label">Prediction</div>
      <div class="value">${label ?? "see raw"}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>
    ${probs}
    <pre class="note">${JSON.stringify(result, null, 2)}</pre>
  `;
  // Input-check warnings (e.g. Module 2): prediction ran, but say why to trust it less.
  if (Array.isArray(result.warnings) && result.warnings.length) {
    const box = document.createElement("div");
    box.className = "result-warn";
    const head = document.createElement("strong");
    head.textContent = "Low confidence: check inputs";
    const ul = document.createElement("ul");
    for (const w of result.warnings) {
      const li = document.createElement("li");
      li.textContent = w;
      ul.appendChild(li);
    }
    box.append(head, ul);
    els.resultView.querySelector(".answer").after(box);
  }
}

els.sampleBtn.addEventListener("click", () => {
  const mod = state.modules.find((m) => m.id === state.current);
  if (mod) fillSample(mod);
});

let inferBusy = false;
let inferAgain = false; // a live reading arrived while a request was in flight

// auto = true when fired by live data (no click). Same request as the button.
async function runInference(auto = false) {
  const mod = state.modules.find((m) => m.id === state.current);
  if (!mod) return;
  if (inferBusy) {
    if (auto) inferAgain = true;
    return;
  }
  inferBusy = true;
  els.formError.hidden = true;
  if (!mod.ready) {
    els.formError.textContent = "This module is not ready yet (missing artifacts).";
    els.formError.hidden = false;
    inferBusy = false;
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
    showResult(data.result, performance.now() - t0, auto);
    saveCurrentInputs();
    recordResult(mod.id, data.result, auto ? "live on module page" : "module page");
    if (!auto && typeof formSignature === "function") live.predictedSig = formSignature().sig; // manual Predict
    els.resultView.classList.remove("is-stale");
  } catch (err) {
    els.formError.textContent = err.message || String(err);
    els.formError.hidden = false;
    clearResult();
  } finally {
    inferBusy = false;
    if (inferAgain) {
      inferAgain = false;
      runInference(true);
    }
  }
}

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  runInference(false);
});

function predictionLabel(result) {
  return (
    result.fertility ||
    result.crop ||
    result.fertilizer ||
    result.disease ||
    (result.yield_pred != null ? `${fmt(result.yield_pred)}` : null) ||
    (result.recommended != null ? fmt(result.recommended) : null) ||
    (result.prediction != null ? fmt(result.prediction) : null)
  );
}

// ---------------------------------------------------------------- all predictions
// Results only. Values are entered on each module's own page; this page shows
// the prediction for the values last used there (sample values if never opened).

const CAT_FIELDS = ["Soil Type", "Crop Type", "Crop", "Season", "State"];
const DISEASE_ID = "module_06_pearl_millet_disease";

function escapeHtml(v) {
  return String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// Remember what is typed on a module page, so it survives switching pages.
function saveCurrentInputs() {
  const mod = state.modules.find((m) => m.id === state.current);
  if (!mod) return;
  const vals = {};
  for (const name of mod.feature_order || []) {
    const input = document.getElementById(`f_${name}`);
    if (input) vals[name] = input.value;
  }
  state.inputs[mod.id] = vals;
}

function inputsFor(mod) {
  return state.inputs[mod.id] || mod.sample || {};
}

function recordResult(modId, result, source) {
  state.results[modId] = { result, at: Date.now(), source };
  if (state.current === ALL_VIEW) renderAllCard(state.modules.find((m) => m.id === modId));
}

function buildAll() {
  els.allCards.innerHTML = "";
  for (const mod of state.modules) {
    const card = document.createElement("div");
    card.className = "panel all-card";
    card.dataset.card = mod.id;
    card.innerHTML = `
      <header>
        <h2>${escapeHtml(mod.short)}</h2>
        <span class="pill ${mod.ready ? "" : "pending"}">${mod.ready ? escapeHtml(mod.task) : "pending"}</span>
      </header>
      <div class="body">
        <div class="all-result"></div>
        <div class="all-inputs"></div>
        <div class="all-foot">
          <span class="status-chip" data-time></span>
          <button type="button" class="btn small">Change values</button>
        </div>
      </div>`;
    card.querySelector("button").addEventListener("click", () => selectModule(mod.id));
    els.allCards.appendChild(card);
    renderAllCard(mod);
  }
}

function renderAllCard(mod, error) {
  const card = mod && els.allCards.querySelector(`[data-card="${mod.id}"]`);
  if (!card) return;
  const box = card.querySelector(".all-result");
  const timeEl = card.querySelector("[data-time]");
  const inputsEl = card.querySelector(".all-inputs");
  const saved = state.results[mod.id];

  if (mod.id === DISEASE_ID) {
    inputsEl.textContent = "input: leaf image (upload on the module page)";
  } else {
    const vals = inputsFor(mod);
    const used = Object.entries(vals).map(([k, v]) => `${k} ${v === "" ? "—" : v}`).join(" · ");
    inputsEl.textContent = `${state.inputs[mod.id] ? "inputs" : "sample inputs"}: ${used || "—"}`;
  }

  if (error) {
    box.innerHTML = `<div class="error">${escapeHtml(error)}</div>`;
    timeEl.textContent = "";
    return;
  }
  if (!mod.ready) {
    box.innerHTML = `<div class="result-empty">Module not ready (missing artifacts).</div>`;
    return;
  }
  if (!saved) {
    box.innerHTML = `<div class="result-empty">${mod.id === DISEASE_ID ? "No prediction yet. Upload a leaf image on the module page." : "No prediction yet."}</div>`;
    timeEl.textContent = "";
    return;
  }
  const r = saved.result || {};
  const conf = r.confidence != null ? `confidence ${fmt(r.confidence)}` : "";
  const version = r.model_version ? `v${r.model_version}` : "";
  const warn =
    Array.isArray(r.warnings) && r.warnings.length
      ? `<div class="result-warn"><strong>Low confidence: check inputs</strong><ul>${r.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`
      : "";
  box.innerHTML = `<div class="answer">
      <div class="label">Prediction</div>
      <div class="value">${escapeHtml(predictionLabel(r) ?? "see raw")}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>${warn}`;
  timeEl.textContent = `${saved.source} · ${new Date(saved.at).toLocaleTimeString()}`;
}

// Re-run one module with the values from its own page. The disease module needs
// the image, so it keeps its last result from the module page.
async function refreshCard(mod) {
  if (!mod.ready || mod.id === DISEASE_ID) return "skip";
  const card = els.allCards.querySelector(`[data-card="${mod.id}"]`);
  const vals = inputsFor(mod);
  const features = {};
  for (const name of mod.feature_order || []) {
    const raw = vals[name];
    if (raw === undefined || raw === "") {
      renderAllCard(mod, `Missing ${name}. Fill it on the module page.`);
      return "error";
    }
    features[name] = CAT_FIELDS.includes(name) ? raw : Number(raw);
  }
  card && card.classList.add("is-busy");
  try {
    const res = await fetch(`/api/infer/${mod.id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ features }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Inference failed");
    recordResult(mod.id, data.result, "refreshed");
    renderAllCard(mod);
    return "ok";
  } catch (err) {
    renderAllCard(mod, err.message || String(err));
    return "error";
  } finally {
    card && card.classList.remove("is-busy");
  }
}

async function refreshAll() {
  els.allRunBtn.disabled = true;
  els.allStatus.textContent = "refreshing…";
  const outcomes = await Promise.all(state.modules.map((m) => refreshCard(m)));
  const n = (k) => outcomes.filter((o) => o === k).length;
  const failed = n("error") ? ` · ${n("error")} failed` : "";
  els.allStatus.textContent = `${n("ok")} updated${failed} · ${new Date().toLocaleTimeString()}`;
  els.allRunBtn.disabled = false;
}

function selectAll() {
  saveCurrentInputs();
  state.current = ALL_VIEW;
  els.overview.classList.remove("active");
  els.overview.hidden = true;
  els.workGrid.hidden = true;
  els.allView.hidden = false;
  els.title.textContent = "All predictions";
  els.subtitle.textContent = "Results from every module. Change values on each module's own page.";
  buildAll();
  renderNav();
  if (typeof refreshLiveBox === "function" && lv.box) refreshLiveBox(); // stops live polling here
  refreshAll();
}

els.allRunBtn.addEventListener("click", refreshAll);

async function boot() {
  const [mods, health] = await Promise.all([
    fetch("/api/modules").then((r) => r.json()),
    fetch("/api/health").then((r) => r.json()),
  ]);
  state.modules = mods;
  els.health.textContent = `${health.ready.length} ready · ${health.pending.length} pending`;
  renderNav();
  renderOverview();
  if (location.hash === "#all") return selectAll(); // direct link to the one-page view
  // Open straight on Soil fertility so live NPK predictions show without any click.
  const first = state.modules.find((m) => m.id === "module_01_soil_fertility" && m.ready);
  if (first) selectModule(first.id);
  else selectOverview();
}

boot().catch((err) => {
  els.health.textContent = "API offline";
  els.formError.hidden = false;
  els.formError.textContent = String(err);
});

// ---------------------------------------------------------------- live inputs
// NPK live from the USB serial port (Arduino found automatically), and
// Temperature/Humidity/Rainfall from Open-Meteo. Only pre-fills the form; every
// field stays editable. Filled fields get a "live" tag until edited.

const NPK_POLL_MS = 2000;
const WX_REFRESH_MS = 60000; // server caches 5 min anyway
const WX_KEYS = ["Temperature", "Humidity", "Rainfall"];
const NPK_KEYS = ["N", "P", "K"];

// Stability gate: auto-predict runs only once the inputs stop moving.
const STABLE_READS = 3;     // NPK: this many polls in a row (~6 s at 2 s/poll)...
const NPK_TOL_ABS = 2;      // ...each of N, P, K within max(2 mg/kg,
const NPK_TOL_REL = 0.05;   //    5% of its mean) across those polls
const SETTLE_MS = 3000;     // whole form unchanged this long before predicting

const live = {
  config: null,
  npk: null,
  wx: null,
  wxAt: 0,
  timer: null,
  portsFor: undefined, // port the dropdown was last built for
  npkHist: [],         // recent complete, fresh NPK readings
  npkFilled: null,     // stable NPK last written into the form
  sig: "",             // form values as of the last tick
  sigSince: 0,         // when they last changed
  predictedSig: null,  // form values the shown result belongs to
  moist: null,         // last /api/live/moisture snapshot (Module 2)
  moistFilledSig: null, // moisture features last written into the form
};

const lv = {
  box: document.getElementById("liveBox"),
  auto: document.getElementById("liveAuto"),
  autoPredict: document.getElementById("liveAutoPredict"),
  stable: document.getElementById("liveStable"),
  wxOn: document.getElementById("liveWxOn"),
  npkRow: document.getElementById("liveNpkRow"),
  wxRow: document.getElementById("liveWxRow"),
  port: document.getElementById("serialPort"),
  baud: document.getElementById("serialBaud"),
  refresh: document.getElementById("serialRefresh"),
  connect: document.getElementById("serialConnect"),
  npkDot: document.getElementById("npkDot"),
  npkVal: document.getElementById("npkVal"),
  npkRaw: document.getElementById("npkRaw"),
  npkFill: document.getElementById("npkFill"),
  wxDot: document.getElementById("wxDot"),
  wxVal: document.getElementById("wxVal"),
  wxRaw: document.getElementById("wxRaw"),
  wxLat: document.getElementById("wxLat"),
  wxLon: document.getElementById("wxLon"),
  wxFetch: document.getElementById("wxFetch"),
  wxFill: document.getElementById("wxFill"),
  moistRow: document.getElementById("liveMoistRow"),
  moistRaw: document.getElementById("moistRaw"),
  moistDot: document.getElementById("moistDot"),
  moistVal: document.getElementById("moistVal"),
  moistHist: document.getElementById("moistHist"),
  moistToggle: document.getElementById("moistToggle"),
};

function liveMap() {
  return (live.config && live.config.field_map[state.current]) || null;
}

function setDot(dot, status) {
  dot.className = `dot ${status}`;
}

function markLive(input, source) {
  input.classList.add("is-live");
  input.dataset.liveSource = source;
  input.title = `Filled from ${source}. Edit to override.`;
}

function fillFields(values, keys, source) {
  const map = liveMap();
  if (!map) return 0;
  let n = 0;
  for (const key of keys) {
    const field = map[key];
    const v = values[key];
    if (!field || v === null || v === undefined) continue;
    const input = document.getElementById(`f_${field}`);
    if (!input) continue;
    if (input.value !== String(v) || !input.classList.contains("is-live")) n += 1;
    input.value = v;
    markLive(input, source);
  }
  return n; // how many fields actually changed
}

function renderNpk() {
  const s = live.npk;
  if (!s) return;
  if (s.error && !s.connected) setDot(lv.npkDot, "bad");
  else if (s.connected && !s.stale) setDot(lv.npkDot, "ok");
  else if (s.connected) setDot(lv.npkDot, "warn");
  else setDot(lv.npkDot, "");

  const v = s.values || {};
  lv.npkVal.textContent =
    ["N", "P", "K"].some((k) => v[k] != null)
      ? `N ${fmt(v.N)} · P ${fmt(v.P)} · K ${fmt(v.K)}`
      : s.connected ? "waiting for data…" : "not connected";
  const ageMax = Object.values(s.age_s || {}).reduce((a, b) => Math.max(a, b), 0);
  const parts = [];
  if (s.connected) parts.push(`${s.auto ? "auto: " : ""}${s.port} @ ${s.baud}${ageMax ? ` · ${ageMax}s ago` : ""}`);
  if (s.error && !s.connected) parts.push(s.auto ? s.error : `error: ${s.error}`);
  if (s.last_line) parts.push(`last line: ${s.last_line}`);
  lv.npkRaw.textContent = parts.join("  |  ");
  lv.connect.textContent = s.connected || s.auto || (s.port && s.error) ? "Disconnect" : "Connect";
  lv.npkFill.disabled = !s.complete;
  // Arduino plugged in / moved to another COM port: rebuild the dropdown.
  if (s.port !== live.portsFor) loadPorts();
}

function renderWx(errMsg) {
  if (errMsg) {
    setDot(lv.wxDot, "bad");
    lv.wxVal.textContent = "unavailable";
    lv.wxRaw.textContent = errMsg;
    lv.wxFill.disabled = true;
    return;
  }
  const w = live.wx;
  if (!w) return;
  setDot(lv.wxDot, "ok");
  lv.wxVal.textContent = WX_KEYS.map((k) => `${fmt(w.values[k])} ${w.units[k] || ""}`.trim()).join(" · ");
  const rw = w.rain_window || {};
  const rain = rw.from ? ` · rain ${rw.from} → ${rw.to}` : "";
  lv.wxRaw.textContent = `obs ${w.time} (${w.timezone})${rain} · ${w.source}`;
  lv.wxFill.disabled = w.values.Temperature == null;
}

async function pollNpk() {
  try {
    live.npk = await fetch("/api/live/npk").then((r) => r.json());
    renderNpk();
  } catch (_) {
    setDot(lv.npkDot, "bad");
  }
}

async function loadWeather(force = false) {
  if (!lv.wxOn.checked) return;
  const lat = lv.wxLat.value;
  const lon = lv.wxLon.value;
  const q = new URLSearchParams({ lat, lon, force: force ? "true" : "false" });
  try {
    const res = await fetch(`/api/live/weather?${q}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Weather fetch failed");
    live.wx = data;
    live.wxAt = Date.now();
    renderWx();
  } catch (err) {
    renderWx(err.message || String(err));
  }
}

async function loadPorts() {
  live.portsFor = (live.npk || {}).port; // set before await so polls don't stack requests
  const ports = await fetch("/api/live/serial/ports").then((r) => r.json()).catch(() => []);
  const s = live.npk || {};
  const autoLabel = s.auto && s.port ? `Auto-detect Arduino (${s.port})` : "Auto-detect Arduino";
  lv.port.innerHTML =
    `<option value="${(live.config && live.config.auto_port) || "auto"}">${autoLabel}</option>` +
    ports.map((p) => `<option value="${p.device}">${p.device} — ${p.description}${p.arduino ? " ★" : ""}</option>`).join("");
  if (!s.auto && s.port && ports.some((p) => p.device === s.port)) lv.port.value = s.port;
}

function npkTol(mean) {
  return Math.max(NPK_TOL_ABS, Math.abs(mean) * NPK_TOL_REL);
}

// Track NPK readings; return the stable mean, or null while still moving.
function npkStableValues() {
  const s = live.npk;
  if (!s || !s.complete || s.stale) {
    live.npkHist = [];
    return null;
  }
  live.npkHist.push({ ...s.values });
  if (live.npkHist.length > STABLE_READS) live.npkHist.shift();
  if (live.npkHist.length < STABLE_READS) return null;
  const mean = {};
  for (const k of NPK_KEYS) {
    const vals = live.npkHist.map((r) => Number(r[k]));
    const m = vals.reduce((a, b) => a + b, 0) / vals.length;
    if (Math.max(...vals) - Math.min(...vals) > npkTol(m)) return null;
    mean[k] = Math.round(m * 10) / 10;
  }
  return mean;
}

function formSignature() {
  const mod = state.modules.find((m) => m.id === state.current);
  const vals = (mod && mod.feature_order ? mod.feature_order : []).map((n) => {
    const el = document.getElementById(`f_${n}`);
    return el ? el.value.trim() : "";
  });
  return { sig: JSON.stringify([state.current, vals]), filled: vals.length > 0 && vals.every((v) => v !== "") };
}

function setStable(status, text) {
  lv.stable.className = `stable-badge ${status}`;
  lv.stable.textContent = text;
}

// Dim the shown result when the form no longer matches what it was computed from.
function markResultStale() {
  const stale = live.predictedSig !== null && live.sig !== live.predictedSig;
  els.resultView.classList.toggle("is-stale", stale);
  if (stale && !els.resultView.hidden) els.latency.textContent = "values changing · waiting for stable inputs";
}

// ---------------------------------------------------------------- live soil moisture (Module 2)
// The sensor gives one value; Module 2 needs 9 lag features. The server keeps
// 15-minute buckets of the readings and builds the features from them.
const MOIST_ON_KEY = "vrps.liveMoisture";

function moistOn() {
  return lv.moistToggle.getAttribute("aria-pressed") === "true";
}

function moistHistoryText(h) {
  if (!h) return "history —";
  const hrs = (h.slots_present * 0.25).toFixed(1);
  const need = ((h.slots_needed - 1) * 0.25).toFixed(0);
  return `history ${hrs} / ${need} h`;
}

function renderMoist() {
  const m = live.moist;
  if (!m || !moistOn()) return;
  if (m.moisture_error || (m.error && !m.connected)) setDot(lv.moistDot, "bad");
  else if (m.connected && !m.stale) setDot(lv.moistDot, "ok");
  else if (m.connected) setDot(lv.moistDot, "warn");
  else setDot(lv.moistDot, "");

  if (m.value != null) {
    lv.moistVal.textContent = `${m.percent}% · ${m.value.toFixed(3)}${m.stale ? " (old)" : ""}`;
  } else {
    lv.moistVal.textContent = m.connected ? "waiting for moisture line…" : "sensor not connected";
  }
  const h = m.history || {};
  lv.moistHist.textContent = moistHistoryText(h);

  const parts = [];
  if (m.connected) parts.push(`${m.auto ? "auto: " : ""}${m.port}${m.age_s != null ? ` · ${m.age_s}s ago` : ""}`);
  if (m.error && !m.connected) parts.push(m.error);
  if (m.moisture_error) parts.push(`rejected: ${m.moisture_error}`);
  if (m.raw) parts.push(`sensor: ${m.raw}`);
  if (h.features && h.approx && h.approx.length) parts.push(`approx (history incomplete): ${h.approx.join(", ")}`);
  if (m.last_line) parts.push(`last line: ${m.last_line}`);
  lv.moistRaw.textContent = parts.join("  |  ");
}

async function pollMoist() {
  try {
    live.moist = await fetch("/api/live/moisture").then((r) => r.json());
    renderMoist();
  } catch (_) {
    setDot(lv.moistDot, "bad");
  }
}

// Write the 9 features into the form, only when they actually changed, so a
// value typed by hand is not overwritten every poll.
function fillMoist() {
  const m = live.moist;
  const f = m && !m.stale && m.history && m.history.features;
  if (!f) return;
  const sig = JSON.stringify(f);
  if (sig === live.moistFilledSig) return;
  live.moistFilledSig = sig;
  const approx = new Set(m.history.approx || []);
  for (const [name, v] of Object.entries(f)) {
    const input = document.getElementById(`f_${name}`);
    if (!input) continue;
    input.value = v;
    markLive(input, approx.has(name) ? "moisture sensor (approx, history incomplete)" : "moisture sensor");
  }
}

async function applyMoistOn() {
  const on = moistOn();
  lv.moistToggle.classList.toggle("on", on);
  lv.moistToggle.textContent = on ? "Live sensor: ON" : "Live sensor: OFF";
  lv.moistRow.classList.toggle("is-off", !on);
  lv.moistRaw.classList.toggle("is-off", !on);
  live.moistFilledSig = null;
  if (on) {
    // Serial was disconnected by hand (e.g. on the NPK page): go back to auto-detect.
    const s = live.npk || live.moist;
    if (s && !s.connected && !s.auto) {
      live.npk = await fetch("/api/live/serial/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ port: (live.config && live.config.auto_port) || "auto", baud: null }),
      }).then((r) => r.json()).catch(() => live.npk);
    }
    renderMoist();
    return;
  }
  setDot(lv.moistDot, "");
  lv.moistVal.textContent = "off · manual entry";
  lv.moistRaw.textContent = "Live sensor is off. Type the 9 fields by hand, or click Load sample.";
  for (const input of els.formGrid.querySelectorAll("input.is-live")) {
    if ((input.dataset.liveSource || "").startsWith("moisture")) {
      input.classList.remove("is-live");
      delete input.dataset.liveSource;
      input.title = "";
    }
  }
}

async function tick() {
  const map = liveMap();
  if (!map) return;
  const keys = Object.keys(map);
  const wantsNpk = keys.includes("N");
  const wantsWx = lv.wxOn.checked && WX_KEYS.some((k) => keys.includes(k));
  const wantsMoist = keys.includes("Moisture") && moistOn();
  const mod = state.current;
  if (wantsNpk) await pollNpk();
  if (wantsMoist) await pollMoist();
  if (wantsWx && Date.now() - live.wxAt > WX_REFRESH_MS) await loadWeather(false);
  if (state.current !== mod) return; // module switched while fetching
  if (wantsMoist && lv.auto.checked) fillMoist();

  // 1. NPK: fill the form only with a stable mean, and only when it has really
  //    moved, so sensor jitter does not keep rewriting the form.
  const npk = wantsNpk ? npkStableValues() : null;
  if (lv.auto.checked) {
    if (npk) {
      const moved = !live.npkFilled || NPK_KEYS.some((k) => Math.abs(npk[k] - live.npkFilled[k]) > npkTol(npk[k]));
      if (moved) {
        fillFields(npk, NPK_KEYS, "serial NPK");
        live.npkFilled = npk;
      }
    }
    if (wantsWx && live.wx) fillFields(live.wx.values, WX_KEYS, "Open-Meteo");
  }

  // 2. Whole form must be filled and unchanged for SETTLE_MS.
  const { sig, filled } = formSignature();
  const now = Date.now();
  if (sig !== live.sig) {
    live.sig = sig;
    live.sigSince = now;
  }
  markResultStale();

  const autoNpk = wantsNpk && lv.auto.checked;
  if (autoNpk && !(live.npk && live.npk.complete && !live.npk.stale)) return setStable("warn", "Waiting for NPK sensor");
  if (autoNpk && !npk) return setStable("warn", `Stabilizing NPK ${live.npkHist.length}/${STABLE_READS}`);
  if (wantsWx && lv.auto.checked && !live.wx) return setStable("warn", "Waiting for weather");
  const m = live.moist;
  if (wantsMoist && lv.auto.checked && !(m && !m.stale && m.history && m.history.features)) {
    return setStable("warn", "Waiting for moisture sensor");
  }
  if (!filled) return setStable("warn", "Fill all fields");
  const left = SETTLE_MS - (now - live.sigSince);
  if (left > 0) return setStable("warn", `Settling ${Math.ceil(left / 1000)}s`);
  if (wantsMoist && lv.auto.checked && m.history.approx.length) {
    setStable("warn", `Approx · ${moistHistoryText(m.history)}`); // still predicts, flagged
  } else {
    setStable("ok", "Stable ✓");
  }

  // 3. Stable and not yet predicted for these exact values -> predict once.
  if (lv.autoPredict.checked && sig !== live.predictedSig) {
    live.predictedSig = sig;
    runInference(true);
  }
}

function refreshLiveBox() {
  const map = liveMap();
  clearInterval(live.timer);
  live.timer = null;
  if (!map) {
    // No live inputs for this module (e.g. Crop yield, Pearl millet disease).
    lv.box.hidden = true;
    lv.box.style.display = "none";
    return;
  }
  const keys = Object.keys(map);
  lv.box.hidden = false;
  lv.box.style.display = "";
  lv.npkRow.hidden = lv.npkRaw.hidden = !keys.includes("N");
  lv.wxRow.hidden = lv.wxRaw.hidden = !WX_KEYS.some((k) => keys.includes(k));
  document.getElementById("liveWxOnLabel").hidden = lv.wxRow.hidden;
  lv.moistRow.hidden = lv.moistRaw.hidden = !keys.includes("Moisture");
  if (!lv.moistRow.hidden) applyMoistOn();
  live.wxAt = 0; // fresh weather when a module opens
  live.npkHist = [];
  live.npkFilled = null;
  live.sig = "";
  live.predictedSig = null;
  setStable("warn", "Checking inputs…");
  applyWxOn();
  tick();
  live.timer = setInterval(tick, NPK_POLL_MS);
}

// Typing in a live-filled field turns it back into a manual value.
els.formGrid.addEventListener("input", (e) => {
  const t = e.target;
  if (t.classList && t.classList.contains("is-live")) {
    t.classList.remove("is-live");
    delete t.dataset.liveSource;
    t.title = "";
  }
});

lv.refresh.addEventListener("click", loadPorts);
lv.connect.addEventListener("click", async () => {
  if (lv.connect.textContent === "Disconnect") {
    live.npk = await fetch("/api/live/serial/disconnect", { method: "POST" }).then((r) => r.json());
  } else {
    live.npk = await fetch("/api/live/serial/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port: lv.port.value, baud: Number(lv.baud.value) || null }),
    }).then((r) => r.json());
  }
  renderNpk();
});
lv.npkFill.addEventListener("click", () => live.npk && fillFields(live.npk.values, NPK_KEYS, "serial NPK"));
lv.wxFetch.addEventListener("click", () => loadWeather(true));
lv.wxFill.addEventListener("click", () => live.wx && fillFields(live.wx.values, WX_KEYS, "Open-Meteo"));

// Live weather on/off. Off: no Open-Meteo fetch, no auto-fill, and the weather
// fields already in the form become plain manual values. Choice is remembered.
const WX_ON_KEY = "vrps.liveWeather";

function applyWxOn() {
  const on = lv.wxOn.checked;
  lv.wxRow.classList.toggle("is-off", !on);
  lv.wxRaw.classList.toggle("is-off", !on);
  lv.wxLat.disabled = lv.wxLon.disabled = lv.wxFetch.disabled = !on;
  if (on) {
    lv.wxFill.disabled = !(live.wx && live.wx.values.Temperature != null);
    return;
  }
  lv.wxFill.disabled = true;
  setDot(lv.wxDot, "");
  lv.wxVal.textContent = "off · manual entry";
  lv.wxRaw.textContent = "Live weather is off. Type Temperature, Humidity, Rainfall in the form.";
  const map = liveMap() || {};
  for (const key of WX_KEYS) {
    const input = map[key] && document.getElementById(`f_${map[key]}`);
    if (input && input.dataset.liveSource === "Open-Meteo") {
      input.classList.remove("is-live");
      delete input.dataset.liveSource;
      input.title = "";
    }
  }
}

lv.wxOn.checked = localStorage.getItem(WX_ON_KEY) !== "off";
applyWxOn();
lv.wxOn.addEventListener("change", () => {
  localStorage.setItem(WX_ON_KEY, lv.wxOn.checked ? "on" : "off");
  applyWxOn();
  if (lv.wxOn.checked) {
    live.wxAt = 0; // fetch fresh now, then fill + predict
    if (live.wx) renderWx();
    tick();
  }
});
// Live soil moisture on/off button (Module 2). Off: no sensor fill, fields are
// plain manual values. On: fill from the sensor history again. Remembered.
lv.moistToggle.setAttribute("aria-pressed", localStorage.getItem(MOIST_ON_KEY) === "off" ? "false" : "true");
lv.moistToggle.addEventListener("click", async () => {
  const on = !moistOn();
  lv.moistToggle.setAttribute("aria-pressed", on ? "true" : "false");
  localStorage.setItem(MOIST_ON_KEY, on ? "on" : "off");
  await applyMoistOn();
  if (on) {
    live.predictedSig = null; // predict again from the sensor values
    tick();
  }
});

lv.auto.addEventListener("change", () => {
  live.moistFilledSig = null; // re-enabling auto-fill writes the sensor values again
  tick();
});
lv.autoPredict.addEventListener("change", () => {
  // Turning it on: the next stable tick predicts, even for unchanged values.
  if (lv.autoPredict.checked) {
    live.predictedSig = null;
    tick();
  }
});

async function bootLive() {
  live.config = await fetch("/api/live/config").then((r) => r.json());
  lv.baud.value = live.config.default_baud;
  lv.wxLat.value = live.config.default_lat;
  lv.wxLon.value = live.config.default_lon;
  await pollNpk();
  await loadPorts();
}

bootLive().catch(() => {});
