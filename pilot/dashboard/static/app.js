const state = {
  modules: [],
  current: null,
  inputs: {},  // module id -> values last typed on its page
  results: {}, // module id -> { result, at, source } last prediction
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
  // Module 3: the cleaned-file holdout is ~100% by construction; show the real-world check instead
  if (hold.realworld_accuracy_mean != null) {
    if (hold.realworld_top3_accuracy_mean != null) rows.push(["Top-3 accuracy", hold.realworld_top3_accuracy_mean]);
    rows.push(["Top-1 accuracy", hold.realworld_accuracy_mean]);
    if (hold.google_exact != null) rows.push(["Published cases", `${hold.google_exact}/${hold.google_cases}`]);
    return rows;
  }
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
  renderMetrics(mod);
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
  if (mod.id === CROP_MODULE) buildContextBlock();
  fillSample(mod);
  for (const [k, v] of Object.entries(state.inputs[mod.id] || {})) {
    const input = document.getElementById(`f_${k}`);
    if (input) input.value = v;
  }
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
  if (mod.id === "module_03_crop_recommendation") honesty.push("v2.2 QDA, 7 millets, real dataset rows only (no generated rows); real-world check 93.7%; published guidance test cases: 13/20 same crop, 16/20 within a published range");
  if (mod.id === "module_06_pearl_millet_disease") honesty.push("v4 CNN, 8 classes; finger millet + pearl millet photos; small classes 150-230 train photos; not field-tested");
  if (mod.id === "module_05_crop_yield") honesty.push("coconut dominates all-crop MAE; check Bajra slice");
  if (mod.id === "module_04_fertilizer_recommendation") honesty.push("Millet dataset, 14,000 rows; model uses N-P-K only (soil, crop, weather are ignored)");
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
  const conf = result.confidence != null ? `${t("confidence")} ${fmt(result.confidence)}` : "";
  const version = result.model_version ? `v${result.model_version}` : "";

  let probs = "";
  if (result.probabilities && typeof result.probabilities === "object") {
    const entries = Object.entries(result.probabilities).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const hi = result.names_hi || {};
    probs = `<dl class="kv">${entries.map(([k, v]) => `<dt>${k}${hi[k] ? ` (${hi[k]})` : ""}</dt><dd>${fmt(v)}</dd>`).join("")}</dl>`;
  }

  const top3 = cropTop3Html(result, version);
  els.resultView.innerHTML = top3 ? `${top3}${probs}<pre class="note">${JSON.stringify(result, null, 2)}</pre>` : `
    <div class="answer">
      <div class="label">${t("Prediction")}</div>
      <div class="value">${label ?? t("see raw")}</div>
      <div class="sub">${[conf, version].filter(Boolean).join(" · ")}</div>
    </div>
    ${probs}
    <pre class="note">${JSON.stringify(result, null, 2)}</pre>
  `;
  if (result.fertilizer) els.resultView.querySelector(".answer").after(buyOnlineBox(result.fertilizer));
  // Input-check warnings (e.g. Module 2): prediction ran, but say why to trust it less.
  if (Array.isArray(result.warnings) && result.warnings.length) {
    const box = document.createElement("div");
    box.className = "result-warn";
    const head = document.createElement("strong");
    head.textContent = t("Low confidence: check inputs");
    const ul = document.createElement("ul");
    for (const w of result.warnings) {
      const li = document.createElement("li");
      li.textContent = w;
      ul.appendChild(li);
    }
    box.append(head, ul);
    els.resultView.querySelector(".answer").after(box);
  }
  if (state.current === CROP_MODULE && result.crop && verifyState.features) addVerifyBox(result);
}

// Module 3: show the 3 most likely millets, same size. Top-3 accuracy is measured on unseen raw rows.
function cropTop3Html(result, version) {
  if (state.current !== CROP_MODULE || !Array.isArray(result.top3) || result.top3.length < 2) return "";
  const mod = state.modules.find((m) => m.id === CROP_MODULE);
  const hold = mod?.schema?.metrics_holdout || {};
  const pct = (v) => `${(v * 100).toFixed(1)}%`;
  const cards = result.top3.map((r, i) => {
    const pretty = r.crop.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    return `<div class="top3-card"><div class="top3-rank">${i + 1}</div>
      <div class="top3-name">${escapeHtml(LANG === "hi" && r.crop_hi ? r.crop_hi : pretty)}</div>
      <div class="top3-en">${escapeHtml(LANG === "hi" ? pretty : r.crop_hi || "")}</div>
      <div class="top3-prob">${t("probability")} ${pct(r.probability)}</div></div>`;
  }).join("");
  const acc = hold.realworld_top3_accuracy_mean != null
    ? t("The right millet is among these 3 in {p} of unseen test rows (top-3 accuracy).", { p: pct(hold.realworld_top3_accuracy_mean) })
    : "";
  return `<div class="answer answer-top3">
      <div class="label">${t("Top 3 millets for these conditions")}</div>
      <div class="top3">${cards}</div>
      <div class="sub">${[acc, version].filter(Boolean).join(" · ")}</div>
    </div>`;
}

// ---------------------------------------------------------------- Module 3: result check
// 1) published-range check (offline, runs automatically)  2) Gemini second opinion (button)
const CROP_MODULE = "module_03_crop_recommendation";
const verifyState = { features: null, key: null, range: null, ai: null, busyKey: null, gemini: null };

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
    aiArea.replaceChildren();
    const ai = verifyState.ai;
    if (ai && ai.ok) {
      const label = {
        agree: t("Gemini agrees: at least one of the 3 millets fits"),
        uncertain: t("Gemini is not sure"),
        disagree: t("Gemini disagrees: none of the 3 millets fits"),
      }[ai.verdict];
      aiArea.append(el("div", `verify-verdict v-${ai.verdict}`, `🤖 ${label}`));
      if (ai.best_crop) aiArea.append(el("div", "verify-best", t("Best: {crop}", { crop: cropName(result, ai.best_crop) })));
      if (ai.also_ok?.length) {
        aiArea.append(el("div", "verify-sub", t("Can also be grown: {list}", { list: ai.also_ok.map((c) => cropName(result, c)).join(", ") })));
      }
      aiArea.append(el("div", null, (LANG === "hi" && ai.reason_hi) || ai.reason_en));
      aiArea.append(el("div", "verify-sub", t("AI second opinion ({model}), not ground truth.", { model: ai.model })));
    } else if (ai && !ai.ok) {
      aiArea.append(el("div", "verify-warn", ai.error));
    }
    if (verifyState.gemini && !verifyState.gemini.gemini_configured) {
      aiArea.append(el("div", "verify-sub", t("Gemini check is off: set GEMINI_API_KEY in dashboard/.env and restart.")));
    } else if (!(ai && ai.ok)) {
      const btn = el("button", "btn verify-btn", verifyState.busyKey === verifyState.key ? t("Asking Gemini…") : t("Ask Gemini (AI second opinion)"));
      btn.type = "button";
      btn.disabled = verifyState.busyKey === verifyState.key;
      btn.addEventListener("click", () => runVerify(result, true, draw));
      aiArea.append(btn);
    }
  };

  draw();
  if (!verifyState.gemini) {
    fetch("/api/verify/status").then((r) => r.json()).then((s) => { verifyState.gemini = s; draw(); }).catch(() => {});
  }
  if (!verifyState.range) await runVerify(result, false, draw);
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
    if (ai) verifyState.ai = { ok: false, error: err.message || String(err) };
  } finally {
    if (ai && verifyState.busyKey === key) verifyState.busyKey = null;
    if (verifyState.key === key) draw();
  }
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
  const top = (result.top3 || []).map((r) => r.crop);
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
      const features = readFeatures(mod);
      const res = await fetch(`/api/infer/${mod.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ features }),
      });
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || t("Inference failed"));
      if (mod.id === CROP_MODULE) verifyState.features = features;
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

function predictionLabel(result) {
  return (
    result.fertility ||
    (Array.isArray(result.top3) && result.top3.length ? result.top3.map((r) => r.crop_hi ? `${r.crop} (${r.crop_hi})` : r.crop).join(" · ") : null) ||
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
    const used = Object.entries(vals).map(([k, v]) => `${t(k)} ${v === "" ? "—" : v}`).join(" · ");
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
  const conf = r.confidence != null ? `${t("confidence")} ${fmt(r.confidence)}` : "";
  const version = r.model_version ? `v${r.model_version}` : "";
  const warn =
    Array.isArray(r.warnings) && r.warnings.length
      ? `<div class="result-warn"><strong>${t("Low confidence: check inputs")}</strong><ul>${r.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`
      : "";
  box.innerHTML = `<div class="answer">
      <div class="label">${t("Prediction")}</div>
      <div class="value">${escapeHtml(predictionLabel(r) ?? t("see raw"))}</div>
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
      renderAllCard(mod, t("Missing {name}. Fill it on the module page.", { name: t(name) }));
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
    if (!res.ok) throw new Error(data.detail || t("Inference failed"));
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
  els.allStatus.textContent = t("refreshing…");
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
  input.title = t("Filled from {src}. Edit to override.", { src: source });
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
  if (autoNpk && !(live.npk && live.npk.complete && !live.npk.stale)) return setStable("warn", t("Waiting for NPK sensor"));
  if (autoNpk && !npk) return setStable("warn", t("Stabilizing NPK {a}/{b}", { a: live.npkHist.length, b: STABLE_READS }));
  if (wantsWx && lv.auto.checked && !live.wx) return setStable("warn", t("Waiting for weather"));
  const m = live.moist;
  if (wantsMoist && lv.auto.checked && !(m && !m.stale && m.history && m.history.features)) {
    return setStable("warn", t("Waiting for moisture sensor"));
  }
  if (!filled) return setStable("warn", t("Fill all fields"));
  const left = SETTLE_MS - (now - live.sigSince);
  if (left > 0) return setStable("warn", t("Settling {s}s", { s: Math.ceil(left / 1000) }));
  if (wantsMoist && lv.auto.checked && m.history.approx.length) {
    setStable("warn", `Approx · ${moistHistoryText(m.history)}`); // still predicts, flagged
  } else {
    setStable("ok", t("Stable ✓"));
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
  setStable("warn", t("Checking inputs…"));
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
  lv.wxVal.textContent = t("off · manual entry");
  lv.wxRaw.textContent = t("Live weather is off. Type Temperature, Humidity, Rainfall in the form.");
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
