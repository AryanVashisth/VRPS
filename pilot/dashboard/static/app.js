const state = {
  modules: [],
  current: null,
  inputs: {},  // module id -> values last typed on its page
  results: {}, // module id -> { result, at, source } last prediction
  liveFields: {}, // module id -> fields last filled by a sensor or weather, not typed
  typed: {}, // module id -> fields the user typed: auto-fill leaves them alone
  failed: {},  // module id -> why the last refresh gave no result
  health: null, // last /api/health answer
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

window.openModule = function openModule(id) {
  if (id === "overview") selectOverview();
  else if (id === ALL_VIEW) selectAll();
  else selectModule(id);
};

function renderNav() {
  els.list.innerHTML = "";
  const overviewLi = document.createElement("li");
  overviewLi.innerHTML = `<button type="button" class="module-btn" data-id="overview" aria-current="${state.current ? "false" : "true"}" onclick="openModule('overview')">
    <span class="name">${t("Stack overview")}</span>
    <span class="meta"><span class="pill">${t("{n} modules", { n: state.modules.length })}</span></span>
  </button>`;
  els.list.appendChild(overviewLi);

  const allLi = document.createElement("li");
  allLi.innerHTML = `<button type="button" class="module-btn" data-id="${ALL_VIEW}" aria-current="${state.current === ALL_VIEW ? "true" : "false"}" onclick="openModule('${ALL_VIEW}')">
    <span class="name">${t("All predictions")}</span>
    <span class="meta"><span class="pill">${t("one page")}</span></span>
  </button>`;
  els.list.appendChild(allLi);

  for (const mod of state.modules) {
    const li = document.createElement("li");
    const current = state.current === mod.id;
    li.innerHTML = `<button type="button" class="module-btn" data-id="${mod.id}" aria-current="${current ? "true" : "false"}" onclick="openModule('${mod.id}')">
      <span class="name">${t(mod.short)}</span>
      <span class="meta">
        <span class="pill ${mod.ready ? "ready" : "pending"}">${t(mod.ready ? "ready" : "pending")}</span>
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
      <td>${t(m.short)}</td>
      <td>${m.original}</td>
      <td>${t(m.task)}</td>
      <td>${m.version || "—"}</td>
      <td><span class="pill ${m.ready ? "ready" : "pending"}">${t(m.ready ? "ready" : "pending")}</span></td>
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
  els.title.textContent = t("Pilot stack");
  els.subtitle.textContent = t("Run each shipped module with the same schema the Android path will use.");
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
  setModuleHeader(mod);
  buildForm(mod);
  clearResult();
  renderNav();
  refreshLiveBox();
}

function setModuleHeader(mod) {
  els.title.textContent = t(mod.short);
  els.subtitle.textContent = `${mod.id} · ${mod.original} · ${t(mod.task)}`;
  els.taskPill.textContent = t(mod.task);
}

function buildForm(mod) {
  els.formGrid.innerHTML = "";
  els.formError.hidden = true;
  const isDisease = mod.id === "module_06_pearl_millet_disease";
  els.imageRow.hidden = !isDisease;

  const order = mod.feature_order || [];
  if (!order.length && isDisease) {
    els.formGrid.innerHTML = `<div class="field span-2"><p style="margin:0;color:var(--muted)">${t("Upload a millet leaf image (pearl or finger millet). It is resized to 224x224 and sent straight to the ONNX CNN model.")}</p></div>`;
    return;
  }

  for (const name of order) {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const isCat = ["Soil Type", "Crop Type", "Crop", "Season", "State"].includes(name);
    const allowed = allowedValues(mod, name);
    if (isCat && allowed.length) {
      // Fixed list from the schema: a dropdown, so nobody has to remember the names.
      const opts = allowed.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(tBoth(v))}</option>`).join("");
      wrap.innerHTML = `<label for="f_${name}">${escapeHtml(t(name))}</label><select id="f_${name}" name="${name}">${opts}</select>`;
    } else if (isCat) {
      wrap.innerHTML = `<label for="f_${name}">${escapeHtml(t(name))}</label><input id="f_${name}" name="${name}" type="text" autocomplete="off" />`;
    } else {
      wrap.innerHTML = `<label for="f_${name}">${escapeHtml(t(name))}</label><input id="f_${name}" name="${name}" type="number" step="any" />`;
    }
    els.formGrid.appendChild(wrap);
  }
  addNpkUnitField(mod);
  if (mod.id === CROP_MODULE) {
    addValueSourceField();
    buildContextBlock();
  }
  fillSample(mod);
  for (const [k, v] of Object.entries(state.inputs[mod.id] || {})) {
    const input = document.getElementById(`f_${k}`);
    if (input) input.value = v;
  }
}

// What the typed N, P, K are (Modules 1, 3, 4). The page never converts: it sends the unit with the
// values and the module's infer.py does the rest, so it cannot happen twice.
function addNpkUnitField(mod) {
  const units = Object.keys(mod.schema?.npk_units?.to_model || {});
  if (!units.length) return;
  const wrap = el("div", "field");
  const label = el("label", null, t("Unit of N, P, K"));
  label.htmlFor = "f_npk_unit";
  const sel = el("select");
  sel.id = "f_npk_unit";
  const names = {
    "kg/ha": "kg/ha (Soil Health Card)", "mg/kg": "mg/kg (NPK sensor)",
    need: "What the crop needs (kg/ha)", dose: "Recommended fertilizer dose (kg/ha)",
  };
  for (const u of units) sel.append(new Option(t(names[u] || u), u));
  wrap.append(label, sel);
  els.formGrid.append(wrap);
}

// Crop: are the values from the field, or looked up (Google, a guide book)? Looked-up values describe a crop,
// so the answer is then every millet whose published range fits them (module_03 .../src/infer.py).
function addValueSourceField() {
  const wrap = el("div", "field span-2");
  const label = el("label", null, t("Where are these values from?"));
  label.htmlFor = "f_value_source";
  const sel = el("select");
  sel.id = "f_value_source";
  sel.append(new Option(t("My field (sensor, soil report, weather)"), "field"), new Option(t("Google or a guide book"), "guide"));
  sel.value = state.inputs[CROP_MODULE]?.value_source || "field";
  sel.addEventListener("change", () => {
    if (sel.value === "guide") clearLiveFields();
    else typedFields(CROP_MODULE).clear(); // back to the field: live weather may replace the looked-up values
    refreshLiveBox();
  });
  wrap.append(label, sel);
  els.formGrid.append(wrap);
}

// True while the crop page's values are looked up: live weather must then not fill or replace them.
function isGuide(moduleId) {
  if (moduleId !== CROP_MODULE) return false;
  const sel = state.current === CROP_MODULE && document.getElementById("f_value_source");
  return (sel ? sel.value : state.inputs[CROP_MODULE]?.value_source) === "guide";
}

// Today's weather is not a looked-up value: empty those fields, so that they get typed.
function clearLiveFields() {
  for (const input of els.formGrid.querySelectorAll("input.is-live")) {
    input.value = "";
    input.classList.remove("is-live");
    delete input.dataset.liveSource;
    input.title = "";
  }
}

// Sensor values are always in the sensor's unit, so the unit is fixed while N, P or K is live.
function lockNpkUnit() {
  const sel = document.getElementById("f_npk_unit");
  if (!sel) return;
  const map = liveMap() || {}; // N, P, K are called Nitrogen, Phosphorous, Potassium in Module 4
  const liveNpk = NPK_KEYS.some((k) => document.getElementById(`f_${map[k] || k}`)?.classList.contains("is-live"));
  if (liveNpk) sel.value = live.config.npk_unit;
  sel.disabled = liveNpk;
}

// Allowed values for a categorical input, from the module's schema.json (empty if none).
function allowedValues(mod, name) {
  const inputs = Array.isArray(mod.schema?.inputs) ? mod.schema.inputs : [];
  const spec = inputs.find((i) => i && i.name === name);
  return Array.isArray(spec?.allowed) ? spec.allowed : [];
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
  lockNpkUnit();
}

function readFeatures(mod) {
  const features = {};
  for (const name of mod.feature_order || []) {
    const input = document.getElementById(`f_${name}`);
    if (!input) continue;
    const raw = input.value;
    if (raw === "") throw new Error(t("Missing {name}", { name: t(name) }));
    const numeric = !["Soil Type", "Crop Type", "Crop", "Season", "State"].includes(name);
    features[name] = numeric ? Number(raw) : raw;
  }
  const unit = document.getElementById("f_npk_unit");
  if (unit) features.npk_unit = unit.value;
  if (isGuide(mod.id)) features.value_source = "guide";
  return features;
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
  els.latency.textContent = `${auto ? "auto · " : ""}${at} · ${ms.toFixed(0)} ms`;

  const label = predictionLabel(result);
  const conf = result.confidence != null ? `${scoreName(result)} ${fmt(result.confidence)}` : "";
  const version = result.model_version ? `v${result.model_version}` : "";

  let probs = "";
  if (result.probabilities && typeof result.probabilities === "object") {
    const entries = Object.entries(result.probabilities).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const hi = result.names_hi || {};
    probs = `<dl class="kv">${entries.map(([k, v]) => `<dt>${k}${hi[k] ? ` (${hi[k]})` : ""}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  const top3 = cropTop3Html(result, version);
  // Keep the dose box (and the cursor in it) when a live re-run gives the same answer.
  const oldDose = els.resultView.querySelector(".dose-box");
  const doseFocus = oldDose?.contains(document.activeElement) ? document.activeElement : null;
  els.resultView.innerHTML = top3 ? `${top3}${probs}` : `
    <div class="answer">
      <div class="label">${t("Prediction")}</div>
      <div class="value">${label ?? "—"}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>
    ${probs}
  `;
  if (result.fertilizer) {
    const answer = els.resultView.querySelector(".answer");
    answer.after(buyOnlineBox(result.fertilizer));
    if (state.current === FERT_MODULE) {
      const key = doseKey(result);
      answer.after(oldDose?.dataset.key === key ? oldDose : doseBox(result));
      doseFocus?.focus();
    }
  }
  // Input-check warnings (Modules 2 and 3): prediction ran, but say why to trust it less.
  const warnings = warningsOf(result);
  if (warnings.length) {
    const box = document.createElement("div");
    box.className = "result-warn";
    const head = document.createElement("strong");
    head.textContent = t("Low confidence: check inputs");
    const ul = document.createElement("ul");
    for (const w of warnings) {
      const li = document.createElement("li");
      li.textContent = w;
      ul.appendChild(li);
    }
    box.append(head, ul);
    els.resultView.querySelector(".answer").after(box);
  }
  for (const note of [npkNote(result), weatherNote()]) {
    if (note) els.resultView.querySelector(".answer").after(el("div", "npk-note", note));
  }
  if (state.current === CROP_MODULE && result.crop && verifyState.features) addVerifyBox(result);
  if (state.current === FERT_MODULE && result.fertilizer && fertOpinion.features) addFertOpinion(result);
}

function warningsOf(result) {
  return (LANG === "hi" && result.warnings_hi) || result.warnings || [];
}

// How N, P, K were read: Module 3 leaves soil readings out, Module 4 turns them into the crop's need.
function npkNote(result) {
  if (state.current === CROP_MODULE && result.npk_used === false) {
    return t("N, P, K were not used: they are a soil reading, and this model needs the fertilizer dose. The answer rests on pH and season weather.");
  }
  if (state.current === FERT_MODULE && result.soil_levels) {
    const need = result.need_kg_per_ha;
    const levels = ["N", "P", "K"].map((k) => `${k} ${t(result.soil_levels[k])}`).join(" · ");
    return t("Your soil: {levels}. So the crop needs N {n}, P₂O₅ {p}, K₂O {k} kg/ha at sowing.", {
      levels, n: Math.round(need.N), p: Math.round(need.P2O5), k: Math.round(need.K2O),
    });
  }
  return "";
}

// Crop: the form shows the live temperature and humidity, so say next to the answer what the model got.
function weatherNote() {
  const s = state.current === CROP_MODULE && verifyState.season;
  if (!s || !Object.keys(s).length) return "";
  const used = [s.Temperature != null && `${s.Temperature} °C`, s.Humidity != null && `${s.Humidity} %`].filter(Boolean).join(" · ");
  return t("Weather used for this answer: June-September average of this place, {w}, not the live values.", { w: used });
}

// Module 3: the 2 likeliest millets, with the third in small below. Looked-up values: every millet whose
// published range fits. The first figure is from real places kept out of training, the second from the dataset.
function cropTop3Html(result, version) {
  if (state.current !== CROP_MODULE || !result.recommended?.length) return "";
  const mod = state.modules.find((m) => m.id === CROP_MODULE);
  const hold = mod?.schema?.metrics_holdout || {};
  const pct = (v) => `${(v * 100).toFixed(1)}%`;
  const fits = result.fits_published_range?.length > 0;
  const prettyName = (r) => r.crop.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const cards = result.recommended.map((r, i) => {
    const pretty = prettyName(r);
    return `<div class="top3-card"><div class="top3-rank">${i + 1}</div>
      <div class="top3-name">${escapeHtml(LANG === "hi" && r.crop_hi ? r.crop_hi : pretty)}</div>
      <div class="top3-en">${escapeHtml(LANG === "hi" ? pretty : r.crop_hi || "")}</div>
      <div class="top3-prob">${t("match")} ${pct(r.probability)}</div></div>`;
  }).join("");
  const title = !fits ? t("Top 2 millets for these conditions")
    : result.recommended.length > 1 ? t("These millets' published ranges fit your values: any of them can be right")
      : t("The only millet whose published range fits your values");
  const shortName = (r) => escapeHtml(LANG === "hi" && r.crop_hi ? r.crop_hi : prettyName(r));
  const third = fits ? null : result.top3[2];
  const more = third ? [`${t("Also possible: {crop}", { crop: shortName(third) })} · ${t("match")} ${pct(third.probability)}`]
    : (result.near_range || []).map((r) => t("Close too: {crop}, only {f} {v} is outside its range ({a}–{b})",
      { crop: shortName(r), f: t(r.input), v: r.value, a: r.low, b: r.high }));
  const top2 = !fits && hold.realworld_top2_accuracy_mean != null
    ? t("On dataset rows kept out of training, the right millet is one of the first 2 in {p} of 100.", { p: Math.round(hold.realworld_top2_accuracy_mean * 100) })
    : "";
  const acc = !fits && hold.test_places_grown_in_district != null
    ? t("At {a} of {b} real places kept out of training, the first millet is grown in that district.", { a: hold.test_places_grown_in_district, b: hold.test_places })
    : "";
  return `<div class="answer answer-top3">
      <div class="label">${title}</div>
      <div class="top3">${cards}</div>
      ${more.map((line) => `<div class="top3-third">${line}</div>`).join("")}
      <div class="sub">${[top2, acc, version].filter(Boolean).join(" · ")}</div>
      <div class="sub">${t("Match compares the 7 millets with each other. It is not the chance of a good harvest.")}</div>
    </div>`;
}

// ---------------------------------------------------------------- Module 3: result check
// 1) published-range check (offline, runs automatically)  2) Gemini second opinion (button)
const CROP_MODULE = "module_03_crop_recommendation";
const verifyState = { features: null, season: null, key: null, range: null, ai: null, busyKey: null, gemini: null };

// The millets on the page: top 2 and the third below them, or all that fit looked-up values.
function cropsShown(result) {
  return (result.fits_published_range?.length ? result.recommended : result.top3) || [];
}

function cropName(result, crop) {
  if (!crop) return "";
  const pretty = crop.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  const hi = result.names_hi?.[crop];
  return LANG === "hi" && hi ? `${pretty} (${hi})` : pretty;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

async function addVerifyBox(result) {
  const key = JSON.stringify([verifyState.features, result.crop, contextPayload()]);
  if (verifyState.key !== key) Object.assign(verifyState, { key, range: null, ai: null, context: null });
  verifyState.result = result;
  els.resultView.querySelector(".verify-box")?.remove();
  const box = el("div", "verify-box");
  box.append(el("strong", null, t("Result check")));
  const rangeLine = el("div", "verify-range", t("Checking published ranges…"));
  const ctxArea = el("div", "verify-ctx");
  const aiArea = el("div", "verify-ai");
  box.append(rangeLine, ctxArea, aiArea);
  const anchor = els.resultView.querySelector(".kv") || els.resultView.querySelector(".answer");
  anchor.after(box);

  const draw = () => {
    rangeLine.replaceChildren();
    const r = verifyState.range;
    if (r) {
      const name = cropName(result, r.crop);
      if (r.inside) {
        rangeLine.append(el("div", "verify-ok", "✅ " + t("All inputs are inside the published range for {crop}.", { crop: name })));
      } else {
        rangeLine.append(el("div", "verify-warn", "⚠️ " + t("Outside the published range for {crop}:", { crop: name })));
        const ul = el("ul");
        for (const o of r.outside) ul.append(el("li", null, `${t(o.feature)} ${o.value} ${o.unit} (${t("range")} ${o.low}–${o.high})`));
        rangeLine.append(ul);
      }
      const fits = r.crops_fitting_all.map((c) => cropName(result, c));
      rangeLine.append(el("div", "verify-sub", fits.length
        ? t("Crops whose published range fits all inputs: {list}", { list: fits.join(", ") })
        : t("No crop's published range fits all inputs.")));
    }
    drawContextCheck(ctxArea, result, verifyState.context);
    drawAiOpinion(aiArea, verifyState, {
      agree: t("Gemini agrees: at least one of these millets fits"),
      disagree: t("Gemini disagrees: none of these millets fits"),
      best: (c) => t("Best: {crop}", { crop: cropName(result, c) }),
      also: (list) => t("Can also be grown: {list}", { list: list.map((c) => cropName(result, c)).join(", ") }),
    }, () => runVerify(result, true, draw));
  };

  draw();
  loadGeminiStatus(draw);
  if (!verifyState.range) await runVerify(result, false, draw);
}

// Gemini's second opinion, for the crop and the fertilizer. `s` keeps the answer, `words` the module's own texts.
function drawAiOpinion(area, s, words, ask) {
  area.replaceChildren();
  const ai = s.ai;
  if (ai && ai.ok) {
    const label = { agree: words.agree, uncertain: t("Gemini is not sure"), disagree: words.disagree }[ai.verdict];
    const best = ai.best_crop || ai.best_product;
    area.append(el("div", `verify-verdict v-${ai.verdict}`, `🤖 ${label}`));
    if (best) area.append(el("div", "verify-best", words.best(best)));
    if (ai.also_ok?.length) area.append(el("div", "verify-sub", words.also(ai.also_ok)));
    area.append(el("div", null, (LANG === "hi" && ai.reason_hi) || ai.reason_en));
    area.append(el("div", "verify-sub", t("AI second opinion ({model}), not ground truth.", { model: ai.model })));
  } else if (ai) {
    area.append(el("div", "verify-warn", (LANG === "hi" && ai.error_hi) || ai.error));
  }
  if (verifyState.gemini && !verifyState.gemini.gemini_configured) {
    area.append(el("div", "verify-sub", t("Gemini check is off: set GEMINI_API_KEY in dashboard/.env and restart.")));
  } else if (!(ai && ai.ok)) {
    const busy = s.busyKey !== null && s.busyKey === s.key;
    const btn = el("button", "btn verify-btn", busy ? t("Asking Gemini…") : t("Ask Gemini (AI second opinion)"));
    btn.type = "button";
    btn.disabled = busy;
    btn.addEventListener("click", ask);
    area.append(btn);
  }
}

function loadGeminiStatus(draw) {
  if (verifyState.gemini) return;
  fetch("/api/verify/status").then((r) => r.json()).then((s) => { verifyState.gemini = s; draw(); }).catch(() => {});
}

function askFailed(err) {
  return { ok: false, error: err.message || String(err), error_hi: "Gemini से नहीं पूछ पाए. फिर कोशिश करें." };
}

async function runVerify(result, ai, draw) {
  const key = verifyState.key;
  if (ai) { verifyState.busyKey = key; draw(); }
  try {
    const res = await fetch(`/api/verify/${CROP_MODULE}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ features: verifyState.features, result, ai, context: contextPayload() }),
    });
    const data = await res.json();
    if (verifyState.key !== key) return; // inputs changed meanwhile
    if (!res.ok) throw new Error(data.detail || "verify failed");
    verifyState.range = data.range_check;
    verifyState.context = data.context_check || null;
    if (ai) verifyState.ai = data.ai;
  } catch (err) {
    if (ai) verifyState.ai = askFailed(err);
  } finally {
    if (ai && verifyState.busyKey === key) verifyState.busyKey = null;
    if (verifyState.key === key) draw();
  }
}

// ---------------------------------------------------------------- Module 4: Gemini second opinion
// Same box, key and model as for the crop. Asked only when the button is pressed.
const fertOpinion = { features: null, key: null, ai: null, busyKey: null };

function addFertOpinion(result) {
  const s = fertOpinion;
  const key = JSON.stringify([s.features, result.fertilizer]);
  if (s.key !== key) Object.assign(s, { key, ai: null });
  const box = el("div", "verify-box");
  const area = el("div", "verify-ai");
  box.append(el("strong", null, t("Result check")), area);
  (els.resultView.querySelector(".kv") || els.resultView.querySelector(".answer")).after(box);

  const draw = () => drawAiOpinion(area, s, {
    agree: t("Gemini agrees: this fertilizer fits"),
    disagree: t("Gemini disagrees: this fertilizer does not fit"),
    best: (f) => t("Best fertilizer: {f}", { f }),
    also: (list) => t("Can also be used: {list}", { list: list.join(", ") }),
  }, ask);

  async function ask() {
    s.busyKey = key;
    draw();
    let ai;
    try {
      const res = await fetch(`/api/verify/${FERT_MODULE}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ features: s.features, result, ai: true }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "verify failed");
      ai = data.ai;
    } catch (err) {
      ai = askFailed(err);
    }
    if (s.busyKey === key) s.busyKey = null;
    if (s.key !== key) return; // inputs changed meanwhile
    s.ai = ai;
    // the result may have been drawn again while waiting (live re-run, language switch): draw the box on the page
    if (area.isConnected) draw();
    else if (state.current === FERT_MODULE && els.resultView.querySelector(".verify-box")) {
      els.resultView.querySelector(".verify-box").remove();
      addFertOpinion(result);
    }
  }

  draw();
  loadGeminiStatus(draw);
}

// ---------------------------------------------------------------- Module 3: field context
// District, season and soil type. Not model inputs: they are checked against government
// district-season records and ICAR-IIMR soil guidance (dashboard/context.py).
const cropContext = { state: "", district: "", season: "", soil_type: "" };
let contextOptions = null;
const SEASON_NAMES = { kharif: "Kharif", rabi: "Rabi", zaid: "Zaid" };

function contextPayload() {
  return Object.values(cropContext).some(Boolean) ? { ...cropContext } : null;
}

async function buildContextBlock() {
  const block = el("div", "field span-2 ctx-block");
  els.formGrid.appendChild(block);
  if (!contextOptions) {
    try {
      const res = await fetch("/api/crop/context-options");
      if (!res.ok) throw new Error(res.statusText);
      contextOptions = await res.json();
    } catch {
      block.append(el("div", "verify-sub", t("Field context is not available.")));
      return;
    }
  }
  if (block.isConnected) drawContextBlock(block);
}

function setContext(key, value) {
  cropContext[key] = value;
  if (key === "state") cropContext.district = "";
  const block = els.formGrid.querySelector(".ctx-block");
  if (block) drawContextBlock(block);
  // re-check the shown crop result with the new context
  if (state.current === CROP_MODULE && verifyState.result && els.resultView.querySelector(".verify-box")) {
    addVerifyBox(verifyState.result);
  }
}

function drawContextBlock(block) {
  const o = contextOptions;
  block.replaceChildren();
  block.append(el("strong", null, t("Field context (optional)")));
  block.append(el("div", "verify-sub", t("Not used by the model itself. Checked against government district records and ICAR-IIMR soil guidance.")));

  const row = el("div", "ctx-row");
  const mkSelect = (id, label, values, current, placeholder, onChange, disabled) => {
    const wrap = el("label", "ctx-field");
    wrap.append(el("span", null, label));
    const sel = el("select");
    sel.id = id;
    sel.disabled = disabled;
    sel.append(new Option(placeholder, ""));
    for (const v of values) sel.append(new Option(v, v, false, v === current));
    sel.addEventListener("change", () => onChange(sel.value));
    wrap.append(sel);
    return wrap;
  };
  const districts = o.states[cropContext.state] || [];
  row.append(mkSelect("ctx_state", t("Your state"), Object.keys(o.states), cropContext.state, t("Select state"), (v) => setContext("state", v), false));
  row.append(mkSelect("ctx_district", t("District"), districts, cropContext.district,
    cropContext.state ? t("Select district") : t("Select a state first"), (v) => setContext("district", v), !cropContext.state));

  const seasons = el("div", "ctx-field");
  seasons.append(el("span", null, t("Season")));
  const seasonBtns = el("div", "season-btns");
  seasonBtns.setAttribute("role", "group");
  for (const s of o.seasons) {
    const b = el("button", "season-btn", t(SEASON_NAMES[s] || s));
    b.type = "button";
    b.setAttribute("aria-pressed", String(cropContext.season === s));
    b.addEventListener("click", () => setContext("season", cropContext.season === s ? "" : s));
    seasonBtns.append(b);
  }
  seasons.append(seasonBtns);
  row.append(seasons);
  block.append(row);

  // soil type: a plain dropdown like state and district, Hindi + English names
  const soilWrap = el("label", "ctx-field");
  soilWrap.append(el("span", null, t("Soil type")));
  const soilSel = el("select");
  soilSel.id = "ctx_soil";
  soilSel.append(new Option(t("Select soil type"), ""));
  for (const [label, names] of Object.entries(o.soils)) {
    const text = LANG === "hi" ? `${names.hi} (${names.en})` : `${names.en} (${names.hi})`;
    soilSel.append(new Option(text, label, false, cropContext.soil_type === label));
  }
  soilSel.addEventListener("change", () => setContext("soil_type", soilSel.value));
  soilWrap.append(soilSel);
  row.insertBefore(soilWrap, seasons);
}

const REGION_TEXT = {
  grown_here_this_season: (i) => "✅ " + t("Grown here this season ({n} years on record)", { n: i.years_recorded }),
  grown_here_any_season: (i) => "✅ " + t("Grown in this district ({n} years on record)", { n: i.years_recorded }),
  grown_here_other_season: (i) => "⚠️ " + t("Grown here, but in: {list}", { list: i.seasons_here.map((s) => s === "all" ? t("Whole year") : t(SEASON_NAMES[s] || s)).join(", ") }),
  not_recorded_here: () => "❌ " + t("Not recorded in this district"),
  no_data_in_state: () => "– " + t("No records for this state"),
  no_district_data: (i, given) => "– " + (given.district ? t("No district records for this millet") : t("District not given")),
};
const SOIL_TEXT = { // [icon, English key]
  suitable: ["✅", "Suitable soil"],
  less_suitable: ["⚠️", "Less suitable soil"],
  not_mentioned: ["–", "Soil not named in guidance"],
  not_given: ["–", "Soil not given"],
};

function drawContextCheck(area, result, cc) {
  area.replaceChildren();
  if (!cc) return;
  const table = el("table", "ctx-table");
  const head = el("tr");
  for (const h of [t("Millet"), t("Your district and season"), t("Your soil")]) head.append(el("th", null, h));
  table.append(head);
  const top = cropsShown(result).map((r) => r.crop);
  for (const crop of top) {
    const i = cc.millets[crop];
    if (!i) continue;
    const tr = el("tr");
    const [icon, soilKey] = SOIL_TEXT[i.soil];
    tr.append(
      el("td", null, cropName(result, crop)),
      el("td", null, REGION_TEXT[i.region](i, cc.given)),
      el("td", null, `${icon} ${t(soilKey)}`),
    );
    table.append(tr);
  }
  area.append(table);
  const p = cc.pick;
  if (p) {
    const text = p.reason === "moved"
      ? t("Considering your field: {crop} (model's own pick: {model})", { crop: cropName(result, p.crop), model: cropName(result, result.crop) })
      : p.reason === "fits"
        ? t("The model's pick fits your field records.")
        : t("No record supports a different millet; the model's pick stays.");
    area.append(el("div", p.moved ? "ctx-pick moved" : "ctx-pick", "🌾 " + text));
  }
  area.append(el("div", "verify-sub", t("Based on government district records 1997–2015 and ICAR-IIMR soil guidance; this check has no measured accuracy.")));
}

els.sampleBtn.addEventListener("click", () => {
  const mod = state.modules.find((m) => m.id === state.current);
  if (!mod) return;
  typedFields(mod.id).clear();
  fillSample(mod);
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
    els.formError.textContent = t("This module is not ready yet (missing artifacts).");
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
      if (!res.ok) throw new Error(data.detail || t("Image inference failed"));
    } else {
      const season = seasonFor(mod.id, liveInForm());
      const features = { ...readFeatures(mod), ...season };
      const res = await fetch(`/api/infer/${mod.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ features }),
      });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || t("Inference failed"));
      if (mod.id === CROP_MODULE) Object.assign(verifyState, { features, season });
      if (mod.id === FERT_MODULE) fertOpinion.features = features;
    }
    showResult(data.result, performance.now() - t0, auto);
    saveCurrentInputs();
    recordResult(mod.id, data.result, auto ? "auto on module page" : "module page");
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

// ---------------------------------------------------------------- buy online (Module 4)
// Search links only: the stores' own sort does the work (cheapest first / best rated
// first). We do not check prices or sellers ourselves.

const FERTILIZER_QUERY = {
  "10-26-26": "NPK 10-26-26 fertilizer",
  "14-35-14": "NPK 14-35-14 fertilizer",
  "17-17-17": "NPK 17-17-17 fertilizer",
  "20-20": "NPK 20-20-0-13 fertilizer",
  "28-28": "NPK 28-28-0 fertilizer",
  "DAP": "DAP fertilizer 18-46-0",
  "Urea": "Urea fertilizer 46% nitrogen",
};

const BUY_TIP_EN =
  "Compare the price per kg (small packs look cheapest), and pick a seller rated above 4★ with an ISI / FCO mark. " +
  "Urea and DAP are government-subsidised, so they are often cheaper at the cooperative society (PACS) or a local dealer than online.";
const BUY_TIP_HI =
  "दाम को प्रति किलो के हिसाब से मिलाएँ (छोटे पैकेट सबसे सस्ते दिखते हैं), और 4★ से ऊपर रेटिंग और ISI / FCO मार्क वाला विक्रेता चुनें. " +
  "यूरिया और DAP पर सरकारी सब्सिडी है, इसलिए ये अक्सर सहकारी समिति (PACS) या लोकल डीलर पर ऑनलाइन से सस्ते मिलते हैं.";

function buyOnlineBox(fertilizer) {
  const q = encodeURIComponent(FERTILIZER_QUERY[fertilizer] || `${fertilizer} fertilizer`);
  const links = [
    [LANG === "hi" ? "Amazon: सबसे सस्ता" : "Amazon: cheapest", `https://www.amazon.in/s?k=${q}&s=price-asc-rank`],
    [LANG === "hi" ? "Amazon: सबसे अच्छी रेटिंग" : "Amazon: best rated", `https://www.amazon.in/s?k=${q}&s=review-rank`],
    [LANG === "hi" ? "Flipkart: सबसे सस्ता" : "Flipkart: cheapest", `https://www.flipkart.com/search?q=${q}&sort=price_asc`],
    [LANG === "hi" ? "Flipkart: लोकप्रिय" : "Flipkart: popular", `https://www.flipkart.com/search?q=${q}&sort=popularity`],
  ];
  const box = document.createElement("div");
  box.className = "buy-online";
  box.innerHTML = `
    <strong>${escapeHtml(t("Online purchase link: {f}", { f: fertilizer }))}</strong>
    <div class="buy-links">${links
      .map(([text, url]) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${text}</a>`)
      .join("")}</div>
    <p>${LANG === "hi" ? BUY_TIP_HI : BUY_TIP_EN}</p>`;
  return box;
}

// ---------------------------------------------------------------- dose calculator (Module 4)
// Field size in, then: kg to buy, when to apply it, rough cost. The numbers come from
// /api/fertilizer/dose (module_04 .../src/dose.py + artifacts/dose_table.json), so the
// dashboard and the Android app use the same rules.

const FERT_MODULE = "module_04_fertilizer_recommendation";
const DOSE_KEY = "vrps.dose";
const doseState = (() => {
  try {
    return { area: "", unit: "acre", ...JSON.parse(localStorage.getItem(DOSE_KEY) || "{}") };
  } catch {
    return { area: "", unit: "acre" };
  }
})();
let doseSeq = 0;

function rupees(n) {
  return `₹${Number(n).toLocaleString("en-IN")}`;
}

function doseKey(result) { // new language or new soil test: new box
  return [LANG, result.fertilizer, document.getElementById("f_Crop Type")?.value || "", JSON.stringify(result.soil_levels)].join("|");
}

function doseBox(result) {
  const fertilizer = result.fertilizer;
  const crop = document.getElementById("f_Crop Type")?.value || "";
  const box = el("div", "dose-box");
  box.dataset.key = doseKey(result);
  box.append(el("strong", null, t("Dose calculator")));

  const row = el("div", "dose-row");
  const label = el("label", null, t("Field size"));
  const area = document.createElement("input");
  area.type = "number";
  area.min = "0";
  area.step = "0.1";
  area.inputMode = "decimal";
  area.placeholder = "2";
  area.value = doseState.area;
  area.id = "dose_area";
  label.htmlFor = area.id;
  const unit = document.createElement("select");
  for (const u of ["acre", "bigha"]) {
    const o = el("option", null, t(u));
    o.value = u;
    unit.append(o);
  }
  unit.value = doseState.unit;
  row.append(label, area, unit);
  const out = el("div", "dose-out");
  box.append(row, out);

  let timer = null;
  const update = async () => {
    doseState.area = area.value;
    doseState.unit = unit.value;
    localStorage.setItem(DOSE_KEY, JSON.stringify(doseState));
    const value = Number(area.value);
    if (area.value === "" || !(value > 0)) {
      out.replaceChildren(el("p", "dose-hint", t("Enter your field size to see how much to buy, when to apply it and the rough cost.")));
      return;
    }
    if (!crop) {
      out.replaceChildren(el("p", "dose-hint", t("Pick the crop type first.")));
      return;
    }
    const seq = ++doseSeq;
    try {
      const res = await fetch("/api/fertilizer/dose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fertilizer, crop, area: value, unit: unit.value, soil_levels: result.soil_levels }),
      });
      const data = await res.json();
      if (seq !== doseSeq) return; // a newer request is on its way
      if (!res.ok) throw new Error(data.detail || "dose failed");
      out.replaceChildren(...doseLines(data.dose));
    } catch (err) {
      if (seq === doseSeq) out.replaceChildren(el("p", "dose-error", err.message || String(err)));
    }
  };
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(update, 250);
  };
  area.addEventListener("input", later);
  unit.addEventListener("change", update);
  update();
  return box;
}

function doseLines(d) {
  const hi = LANG === "hi";
  const lines = [];
  const unitName = LANG === "en" && d.area !== 1 ? `${d.unit}s` : t(d.unit); // "2 acres"

  const qty = el("div", "dose-qty");
  qty.append(
    el("div", "dose-main", t("{f}: {k} kg per acre", { f: d.fertilizer, k: d.kg_per_acre })),
    el("div", "dose-total", t("For your {a} {u}: {kg} kg", { a: d.area, u: unitName, kg: d.total_kg })),
  );
  const bags = d.full_bags
    ? t("About {b} bag(s) of {bk} kg", { b: d.full_bags, bk: d.bag_kg }) + (d.extra_kg ? t(" + {x} kg", { x: d.extra_kg }) : "")
    : t("Less than one {bk} kg bag", { bk: d.bag_kg });
  qty.append(el("div", "dose-sub", bags));
  lines.push(qty);

  const when = el("div", "dose-when");
  when.append(el("div", "dose-head", t("When to apply")), el("div", null, hi ? d.timing_hi : d.timing_en));
  if (d.splits.length > 1) {
    const ul = el("ul");
    for (const s of d.splits) ul.append(el("li", null, `${hi ? s.when_hi : s.when_en}: ${s.kg} kg`));
    when.append(ul);
  }
  if (d.crop_note_en) when.append(el("div", "dose-sub", hi ? d.crop_note_hi : d.crop_note_en));
  lines.push(when);

  // What the product does not cover: Urea for nitrogen, MOP for potash
  for (const u of d.top_ups) {
    const box = el("div", "dose-gap");
    box.append(el("div", null, t("Also needed: {f}, {kg} kg in all ({k} kg per acre), about {c}. {main} does not cover the crop's {n} need.", {
      f: hi ? u.name_hi : u.name_en, kg: u.total_kg, k: u.kg_per_acre, c: rupees(u.cost_inr), main: d.fertilizer, n: t(u.nutrient === "N" ? "N" : "K"),
    })));
    const ul = el("ul");
    for (const s of u.splits) ul.append(el("li", null, `${hi ? s.when_hi : s.when_en}: ${s.kg} kg`));
    box.append(ul);
    lines.push(box);
  }
  if (d.p_gap) lines.push(el("div", "dose-gap", t("{f} gives no phosphorus (P). Test your soil, then choose the unit of the soil reading above to get a product with phosphorus.", { f: d.fertilizer })));

  const cost = el("div", "dose-cost");
  cost.append(
    el("div", "dose-head", t("Approximate cost: {c}", { c: rupees(d.total_cost_inr) })
      + (d.top_ups.length ? ` (${[[d.fertilizer, d.cost_inr], ...d.top_ups.map((u) => [u.fertilizer, u.cost_inr])].map(([f, c]) => `${f} ${rupees(c)}`).join(" + ")})` : "")),
    el("div", "dose-sub", t("Reference price {p} per {bk} kg bag.", { p: rupees(d.price_per_bag), bk: d.bag_kg })
      + " " + (hi ? d.price_note_hi : d.price_note_en)),
  );
  lines.push(cost);

  const n = d.need_kg_per_ha;
  const soil = t(d.soil_adjusted ? "The dose is set for your soil test." : "Usual dose for average soil: no soil test was used.");
  const basis = soil + " " + t("Based on: {crop} needs {n}-{p}-{k} kg/ha of N-P₂O₅-K₂O; {f} ({g}) is dosed to meet the {by} need.", {
    crop: d.crop, n: n.N, p: n.P2O5, k: n.K2O, f: d.fertilizer, g: d.grade, by: d.dose_by === "N" ? "N" : "P₂O₅",
  });
  const unitNote = hi ? d.unit_note_hi : d.unit_note_en;
  lines.push(el("p", "dose-basis", unitNote ? `${basis} ${unitNote}` : basis));
  return lines;
}

// Crop and fertilizer scores compare the choices with each other; they are not a chance of being right.
const scoreName = (r) => t(r.crop || r.fertilizer ? "match" : "confidence");

function predictionLabel(result) {
  return (
    result.fertility ||
    (Array.isArray(result.recommended) && result.recommended.length ? result.recommended.map((r) => r.crop_hi ? `${r.crop} (${r.crop_hi})` : r.crop).join(" · ") : null) ||
    (result.crop && result.crop_hi ? `${result.crop} (${result.crop_hi})` : result.crop) ||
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
  const unit = document.getElementById("f_npk_unit");
  if (unit) vals.npk_unit = unit.value;
  if (isGuide(mod.id)) vals.value_source = "guide";
  state.inputs[mod.id] = vals;
  state.liveFields[mod.id] = Object.keys(vals).filter((k) => document.getElementById(`f_${k}`)?.classList.contains("is-live"));
}

function inputsFor(mod) {
  return state.inputs[mod.id] || mod.sample || {};
}

function recordResult(modId, result, source) {
  delete state.failed[modId];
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
        <h2>${escapeHtml(t(mod.short))}</h2>
        <span class="pill ${mod.ready ? "" : "pending"}">${escapeHtml(t(mod.ready ? mod.task : "pending"))}</span>
      </header>
      <div class="body">
        <div class="all-result"></div>
        <div class="all-inputs"></div>
        <div class="all-foot">
          <span class="status-chip" data-time></span>
          <button type="button" class="btn small">${t("Change values")}</button>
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
    inputsEl.textContent = t("input: leaf image (upload on the module page)");
  } else {
    const vals = inputsFor(mod);
    const liveNow = state.liveFields[mod.id] || [];
    const used = Object.entries({ ...vals, ...seasonFor(mod.id, liveNow) }).map(([k, v]) => {
      const tag = valueTag(mod.id, k, liveNow);
      if (k === "value_source") return t("values from Google or a guide book");
      return `${t(k === "npk_unit" ? "Unit of N, P, K" : k)} ${v === "" ? "—" : v}${tag && ` (${tag})`}`;
    }).join(" · ");
    inputsEl.textContent = `${t(state.inputs[mod.id] ? "inputs" : "sample inputs")}: ${used || "—"}`;
  }

  if (error) {
    box.innerHTML = `<div class="error">${escapeHtml(error)}</div>`;
    timeEl.textContent = "";
    return;
  }
  if (!mod.ready) {
    box.innerHTML = `<div class="result-empty">${t("Module not ready (missing artifacts).")}</div>`;
    return;
  }
  if (!saved) {
    box.innerHTML = `<div class="result-empty">${t(mod.id === DISEASE_ID ? "No prediction yet. Upload a leaf image on the module page." : "No prediction yet.")}</div>`;
    timeEl.textContent = "";
    return;
  }
  const r = saved.result || {};
  const conf = r.confidence != null ? `${scoreName(r)} ${fmt(r.confidence)}` : "";
  const version = r.model_version ? `v${r.model_version}` : "";
  const warn =
    warningsOf(r).length
      ? `<div class="result-warn"><strong>${t("Low confidence: check inputs")}</strong><ul>${warningsOf(r).map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`
      : "";
  box.innerHTML = `<div class="answer">
      <div class="label">${t("Prediction")}</div>
      <div class="value">${escapeHtml(predictionLabel(r) ?? "—")}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>${warn}`;
  timeEl.textContent = `${t(saved.source)} · ${new Date(saved.at).toLocaleTimeString()}`;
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
      state.failed[mod.id] = t("Missing {name}. Fill it on the module page.", { name: t(name) });
      renderAllCard(mod, state.failed[mod.id]);
      return "error";
    }
    features[name] = CAT_FIELDS.includes(name) ? raw : Number(raw);
  }
  if (vals.npk_unit) features.npk_unit = vals.npk_unit;
  if (vals.value_source) features.value_source = vals.value_source;
  Object.assign(features, seasonFor(mod.id, state.liveFields[mod.id] || []));
  card && card.classList.add("is-busy");
  try {
    const res = await fetch(`/api/infer/${mod.id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ features }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || t("Inference failed"));
    recordResult(mod.id, data.result, "refreshed");
    renderAllCard(mod);
    return "ok";
  } catch (err) {
    state.failed[mod.id] = err.message || String(err);
    renderAllCard(mod, state.failed[mod.id]);
    return "error";
  } finally {
    card && card.classList.remove("is-busy");
  }
}

// Sensors are not polled on this page, so take their newest reading before a refresh.
// Only fields a sensor or weather had filled are touched; typed values stay.
async function refreshLiveValues() {
  if (!lv.auto.checked || !live.config) return;
  const waiting = [pollNpk()];
  if (moistOn()) waiting.push(pollMoist());
  if (lv.wxOn.checked && Object.values(state.liveFields).some((f) => f.includes("Temperature"))) waiting.push(loadWeather(false));
  await Promise.all(waiting);
  const npk = live.npk?.connected && !live.npk.stale && live.npk.complete ? live.npk.values : {};
  const moist = moistOn() && live.moist && !live.moist.stale ? live.moist.history?.features || {} : {};
  for (const [id, fields] of Object.entries(state.liveFields)) {
    const fresh = { ...moist };
    const wx = lv.wxOn.checked ? weatherFor(id).values : {};
    for (const [key, field] of Object.entries(live.config.field_map[id] || {})) {
      const v = { ...npk, ...wx }[key];
      if (v != null) fresh[field] = v;
    }
    for (const f of fields) if (fresh[f] != null) state.inputs[id][f] = String(fresh[f]);
  }
}

async function refreshAll() {
  els.allRunBtn.disabled = true;
  els.allStatus.textContent = t("refreshing…");
  await refreshLiveValues();
  const outcomes = await Promise.all(state.modules.map((m) => refreshCard(m)));
  const n = (k) => outcomes.filter((o) => o === k).length;
  const failed = n("error") ? ` · ${t("{n} failed", { n: n("error") })}` : "";
  els.allStatus.textContent = `${t("{n} updated", { n: n("ok") })}${failed} · ${new Date().toLocaleTimeString()}`;
  els.allRunBtn.disabled = false;
}

function selectAll() {
  saveCurrentInputs();
  state.current = ALL_VIEW;
  els.overview.classList.remove("active");
  els.overview.hidden = true;
  els.workGrid.hidden = true;
  els.allView.hidden = false;
  els.title.textContent = t("All predictions");
  els.subtitle.textContent = t("Results from every module. Change values on each module's own page.");
  buildAll();
  renderNav();
  if (typeof refreshLiveBox === "function" && lv.box) refreshLiveBox(); // stops live polling here
  refreshAll();
}

els.allRunBtn.addEventListener("click", refreshAll);

function renderHealth() {
  const h = state.health;
  if (h) els.health.textContent = t("{r} ready · {p} pending", { r: h.ready.length, p: h.pending.length });
}

async function boot() {
  const [mods, health] = await Promise.all([
    fetch("/api/modules").then((r) => r.json()),
    fetch("/api/health").then((r) => r.json()),
  ]);
  state.modules = mods;
  state.health = health;
  renderHealth();
  renderNav();
  renderOverview();
  if (location.hash === "#all") return selectAll(); // direct link to the one-page view
  // Open straight on Soil fertility so live NPK predictions show without any click.
  const first = state.modules.find((m) => m.id === "module_01_soil_fertility" && m.ready);
  if (first) selectModule(first.id);
  else selectOverview();
}

boot().catch((err) => {
  els.health.textContent = t("API offline");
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
const WX_SOURCE = "Open-Meteo";
const SEASON_SOURCE = "NASA POWER, June-September average";
const LIVE_SHOWN = ["Temperature", "Humidity"]; // crop page: shown live, but the model gets their season average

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
  if (isGuide(state.current)) return null;
  return (live.config && live.config.field_map[state.current]) || null;
}

// Weather shown in a module's form. Crop page: the live temperature and humidity, and the season's rain.
// Without the season's average nothing is filled there, or the model would get one day's weather.
function weatherFor(moduleId) {
  const season = !!live.config?.season_modules?.includes(moduleId);
  const now = live.wx?.values || {};
  const avg = live.wx?.season?.values;
  if (!season) return { season, values: now };
  return { season, values: avg ? { ...now, Rainfall: avg.Rainfall } : {} };
}

function fillWeather(moduleId, auto = false) {
  const { season, values } = weatherFor(moduleId);
  fillFields(values, season ? LIVE_SHOWN : WX_KEYS, WX_SOURCE, auto);
  if (season) fillFields(values, ["Rainfall"], SEASON_SOURCE, auto);
}

function typedFields(moduleId) {
  return (state.typed[moduleId] ??= new Set());
}

// What the model gets instead of a live value. The crop model learned whole-season weather, so for a live
// temperature or humidity it gets the June-September average of the place. Typed values go as typed.
function seasonFor(moduleId, liveFields) {
  if (isGuide(moduleId)) return {};
  const avg = live.config?.season_modules?.includes(moduleId) ? live.wx?.season?.values : null;
  if (!avg) return {};
  return Object.fromEntries(LIVE_SHOWN.filter((k) => liveFields.includes(k) && avg[k] != null).map((k) => [k, avg[k]]));
}

// What a filled value is, for the overview card and the report ("" = typed or a plain live value).
function valueTag(moduleId, key, liveFields) {
  if (key in seasonFor(moduleId, liveFields)) return t("June-Sept average");
  const seasonRain = key === "Rainfall" && liveFields.includes(key) && live.config?.season_modules?.includes(moduleId);
  return seasonRain ? t("June-Sept total") : "";
}

function liveInForm() {
  return [...els.formGrid.querySelectorAll("input.is-live")].map((i) => i.id.replace(/^f_/, ""));
}

function setDot(dot, status) {
  dot.className = `dot ${status}`;
}

function markLive(input, source) {
  input.classList.add("is-live");
  input.dataset.liveSource = source;
  // Say what the value is next to the field's name. The season's rain is not a live value.
  const label = input.closest(".field")?.querySelector("label");
  if (label) label.dataset.tag = t(source === SEASON_SOURCE ? "June-Sept total" : "live");
  input.title = t("Filled from {src}. Edit to override.", { src: source });
}

// auto: the regular refresh, which skips typed fields. The Fill buttons replace typed values as well.
function fillFields(values, keys, source, auto = false) {
  const map = liveMap();
  const typed = typedFields(state.current);
  if (!map) return 0;
  let n = 0;
  for (const key of keys) {
    const field = map[key];
    const v = values[key];
    if (!field || v === null || v === undefined) continue;
    const input = document.getElementById(`f_${field}`);
    if (!input || (auto && typed.has(field))) continue;
    typed.delete(field);
    if (input.value !== String(v) || !input.classList.contains("is-live")) n += 1;
    input.value = v;
    markLive(input, source);
  }
  lockNpkUnit();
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
      ? `N ${fmt(v.N)} · P ${fmt(v.P)} · K ${fmt(v.K)}${live.config ? ` ${live.config.npk_unit}` : ""}`
      : t(s.connected ? "waiting for data…" : "not connected");
  const ageMax = Object.values(s.age_s || {}).reduce((a, b) => Math.max(a, b), 0);
  const parts = [];
  if (s.connected) parts.push(`${s.auto ? "auto: " : ""}${s.port} @ ${s.baud}${ageMax ? ` · ${ageMax}s ago` : ""}`);
  if (s.error && !s.connected) parts.push(s.auto ? s.error : `error: ${s.error}`);
  if (s.last_line) parts.push(`last line: ${s.last_line}`);
  lv.npkRaw.textContent = parts.join("  |  ");
  lv.connect.dataset.action = s.connected || s.auto || (s.port && s.error) ? "Disconnect" : "Connect";
  lv.connect.textContent = t(lv.connect.dataset.action);
  lv.npkFill.disabled = !s.complete;
  // Arduino plugged in / moved to another COM port: rebuild the dropdown.
  if (s.port !== live.portsFor) loadPorts();
}

function renderWx(errMsg) {
  if (errMsg) {
    setDot(lv.wxDot, "bad");
    lv.wxVal.textContent = t("unavailable");
    lv.wxRaw.textContent = errMsg;
    lv.wxFill.disabled = true;
    return;
  }
  const w = live.wx;
  if (!w) return;
  const list = (from, keys) => keys.map((k) => `${from.values[k] ?? "—"} ${from.units[k] || ""}`.trim()).join(" · ");
  setDot(lv.wxDot, "ok");
  if (weatherFor(state.current).season) {
    lv.wxVal.textContent = t("Now: {now}", { now: list(w, LIVE_SHOWN) });
    lv.wxRaw.textContent = w.season
      ? t("Temperature and humidity in the form are live. The prediction uses the June-September average of this place, {avg} (NASA POWER), because a crop grows through the whole season. A value you type yourself is used as typed.", { avg: list(w.season, WX_KEYS) })
      : t("The season's weather could not be loaded. Type the June-September average temperature and humidity, and the total rainfall.");
    lv.wxFill.disabled = !w.season;
    return;
  }
  lv.wxVal.textContent = list(w, WX_KEYS);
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
  const autoLabel = s.auto && s.port ? `${t("Auto-detect Arduino")} (${s.port})` : t("Auto-detect Arduino");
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
  if (mod && mod.id === DISEASE_ID) { // the photo is the input
    const f = els.leafImage.files[0];
    return { sig: JSON.stringify([mod.id, f ? [f.name, f.size, f.lastModified] : null]), filled: !!f };
  }
  const vals = (mod && mod.feature_order ? mod.feature_order : []).map((n) => {
    const el = document.getElementById(`f_${n}`);
    return el ? el.value.trim() : "";
  });
  const unit = document.getElementById("f_npk_unit")?.value;
  return { sig: JSON.stringify([state.current, vals, unit, isGuide(mod?.id)]), filled: vals.length > 0 && vals.every((v) => v !== "") };
}

function setStable(status, text) {
  lv.stable.className = `stable-badge ${status}`;
  lv.stable.textContent = text;
}

// Dim the shown result when the form no longer matches what it was computed from.
function markResultStale() {
  const stale = live.predictedSig !== null && live.sig !== live.predictedSig;
  els.resultView.classList.toggle("is-stale", stale);
  if (stale && !els.resultView.hidden) els.latency.textContent = t("values changing · waiting for stable inputs");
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
    lv.moistVal.textContent = t(m.connected ? "waiting for moisture line…" : "sensor not connected");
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
  lv.moistToggle.textContent = t(on ? "Live sensor: ON" : "Live sensor: OFF");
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
  lv.moistVal.textContent = t("off · manual entry");
  lv.moistRaw.textContent = t("Live sensor is off. Type the 9 fields by hand, or click Load sample.");
  for (const input of els.formGrid.querySelectorAll("input.is-live")) {
    if ((input.dataset.liveSource || "").startsWith("moisture")) {
      input.classList.remove("is-live");
      delete input.dataset.liveSource;
      input.title = "";
    }
  }
}

// True while the form still holds the built-in sample, so its result is not taken for a real field.
function isSampleForm() {
  const sample = Object.entries(state.modules.find((m) => m.id === state.current)?.sample || {});
  return sample.length > 0 && sample.every(([k, v]) => document.getElementById(`f_${k}`)?.value === String(v));
}

async function tick() {
  if (!state.modules.some((m) => m.id === state.current)) return; // overview / all predictions
  const keys = Object.keys(liveMap() || {}); // empty: no live inputs (yield, disease), typed values only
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
        fillFields(npk, NPK_KEYS, "serial NPK", true);
        live.npkFilled = npk;
      }
    }
    if (wantsWx && live.wx) fillWeather(mod, true);
  }

  // 2. Whole form must be filled and unchanged for SETTLE_MS.
  const { sig, filled } = formSignature();
  const now = Date.now();
  if (sig !== live.sig) {
    live.sig = sig;
    live.sigSince = now;
  }
  markResultStale();

  // Wait for a sensor only while it is really sending. Not connected or silent:
  // the typed values are the input, and they must still auto-predict.
  const npkSending = wantsNpk && lv.auto.checked && !!live.npk && live.npk.connected && !live.npk.stale;
  if (npkSending && !live.npk.complete) return setStable("warn", t("Waiting for NPK sensor"));
  if (npkSending && !npk) return setStable("warn", t("Stabilizing NPK {a}/{b}", { a: live.npkHist.length, b: STABLE_READS }));
  const m = live.moist;
  const moistSending = wantsMoist && lv.auto.checked && !!m && m.connected && !m.stale;
  if (moistSending && !m.history?.features) {
    return setStable("warn", t("Waiting for moisture sensor"));
  }
  if (!filled) return setStable("warn", t(mod === DISEASE_ID ? "Choose a leaf image" : "Fill all fields"));
  const left = SETTLE_MS - (now - live.sigSince);
  if (left > 0) return setStable("warn", t("Settling {s}s", { s: Math.ceil(left / 1000) }));
  if (moistSending && m.history.approx.length) {
    setStable("warn", `Approx · ${moistHistoryText(m.history)}`); // still predicts, flagged
  } else {
    setStable("ok", t(isSampleForm() ? "Stable ✓ · sample values" : "Stable ✓"));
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
  if (!state.modules.some((m) => m.id === state.current)) {
    lv.box.hidden = true; // overview / all predictions
    lv.box.style.display = "none";
    return;
  }
  // Crop yield and disease have no live inputs: only the auto-predict switch and badge show.
  const keys = Object.keys(map || {});
  lv.auto.parentElement.hidden = !map;
  lv.box.querySelector('[data-i18n="Live inputs"]').hidden = !map;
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
  setStable("warn", t("Checking inputs…"));
  applyWxOn();
  tick();
  live.timer = setInterval(tick, NPK_POLL_MS);
}

// Typing in a live-filled field turns it back into a manual value, which auto-fill then keeps.
// An emptied field goes back to live.
els.formGrid.addEventListener("input", (e) => {
  const t = e.target;
  if (t.id?.startsWith("f_")) {
    const typed = typedFields(state.current);
    if (t.value === "") typed.delete(t.id.slice(2));
    else typed.add(t.id.slice(2));
  }
  if (t.classList && t.classList.contains("is-live")) {
    t.classList.remove("is-live");
    delete t.dataset.liveSource;
    t.title = "";
    lockNpkUnit();
  }
});

lv.refresh.addEventListener("click", loadPorts);
lv.connect.addEventListener("click", async () => {
  if (lv.connect.dataset.action === "Disconnect") {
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
lv.wxFill.addEventListener("click", () => live.wx && fillWeather(state.current));

// Live weather on/off. Off: no Open-Meteo fetch, no auto-fill, and the weather
// fields already in the form become plain manual values. Choice is remembered.
const WX_ON_KEY = "vrps.liveWeather";

function applyWxOn() {
  const on = lv.wxOn.checked;
  lv.wxRow.classList.toggle("is-off", !on);
  lv.wxRaw.classList.toggle("is-off", !on);
  lv.wxLat.disabled = lv.wxLon.disabled = lv.wxFetch.disabled = !on;
  if (on) {
    lv.wxFill.disabled = weatherFor(state.current).values.Temperature == null;
    return;
  }
  lv.wxFill.disabled = true;
  setDot(lv.wxDot, "");
  lv.wxVal.textContent = t("off · manual entry");
  lv.wxRaw.textContent = t("Live weather is off. Type Temperature, Humidity, Rainfall in the form.");
  const map = liveMap() || {};
  for (const key of WX_KEYS) {
    const input = map[key] && document.getElementById(`f_${map[key]}`);
    if (input && [WX_SOURCE, SEASON_SOURCE].includes(input.dataset.liveSource)) {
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

// ---------------------------------------------------------------- language (i18n.js)
// Redraw everything that was built from text, keeping typed values and the last result.
function onLangChange() {
  if (!state.modules.length) return;
  renderNav();
  renderOverview();
  renderHealth();
  if (state.current === ALL_VIEW) {
    els.title.textContent = t("All predictions");
    els.subtitle.textContent = t("Results from every module. Change values on each module's own page.");
    for (const mod of state.modules) {
      const card = els.allCards.querySelector(`[data-card="${mod.id}"]`);
      if (!card) continue;
      card.querySelector("h2").textContent = t(mod.short);
      card.querySelector(".pill").textContent = t(mod.ready ? mod.task : "pending");
      card.querySelector("button").textContent = t("Change values");
      renderAllCard(mod);
    }
    if (!rep.reportPanel.hidden) drawReport();
  } else if (state.current) {
    const mod = state.modules.find((m) => m.id === state.current);
    saveCurrentInputs();
    setModuleHeader(mod);
    buildForm(mod);
    const saved = state.results[mod.id];
    if (saved && !els.resultView.hidden) {
      const latency = els.latency.textContent;
      showResult(saved.result, 0);
      els.latency.textContent = latency;
    }
  } else {
    els.title.textContent = t("Pilot stack");
    els.subtitle.textContent = t("Run each shipped module with the same schema the Android path will use.");
  }
  // Live box texts
  if (live.npk) renderNpk();
  if (live.wx) renderWx();
  applyWxOn();
  if (!lv.moistRow.hidden) {
    lv.moistToggle.textContent = t(moistOn() ? "Live sensor: ON" : "Live sensor: OFF");
    if (moistOn()) renderMoist();
    else applyMoistOn();
  }
  loadPorts();
  tick();
}

applyStaticText();
