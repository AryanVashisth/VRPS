// NPK Automation page: input mode, CSV upload, Arduino status, weather, results, history & export.
(function () {
  const $ = (id) => document.getElementById(id);
  const panel = $("autoPanel");
  let timer = null;
  let pendingBatch = null;
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const show = (v, unit = "") => (v == null || v === "" ? "—" : `${typeof v === "number" ? +v.toFixed(2) : esc(v)}${unit}`);
  const metric = (k, v) => `<div class="metric"><div class="k">${k}</div><div class="v">${v}</div></div>`;

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
    return data;
  }
  const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  // ---- navigation -------------------------------------------------------
  window.selectAuto = function () {
    window.hideLive && window.hideLive();
    window.hideMarket && window.hideMarket();
    $("overview").hidden = true;
    $("overview").classList.remove("active");
    $("workGrid").hidden = true;
    panel.hidden = false;
    $("title").textContent = "NPK Automation";
    $("subtitle").textContent = "CSV upload or Arduino USB → soil fertility + MILLETIQ millet recommendation (Uttar Pradesh references) → prediction history.";
    document.querySelectorAll(".module-btn").forEach((b) => b.setAttribute("aria-current", b.dataset.id === "auto" ? "true" : "false"));
    poll();
    autoLoadHistory();
    if (!timer) timer = setInterval(poll, 2000);
  };
  window.hideAuto = function () {
    panel.hidden = true;
    if (timer) clearInterval(timer);
    timer = null;
  };
  if (location.hash === "#auto") setTimeout(() => window.selectAuto(), 600);

  // ---- input mode -------------------------------------------------------
  window.autoSetMode = async function (mode) {
    await post("/api/auto/mode", { mode });
    poll();
  };

  // ---- CSV: upload -> preview -> process --------------------------------
  window.autoUpload = async function () {
    const file = $("csvFile").files[0];
    $("csvError").hidden = true;
    $("csvPreview").hidden = true;
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const p = await api("/api/auto/csv/upload", { method: "POST", body: fd });
      pendingBatch = p.batch_id;
      $("csvPill").textContent = file.name;
      const cols = Object.entries(p.columns).map(([k, v]) => `<span class="pill ready">${esc(k)} ← ${esc(v)}</span>`).join(" ");
      const head = ["row", ...Object.keys(p.columns)];
      const rows = p.preview.map((r) => `<tr>${head.map((h) => `<td class="mono">${esc(r[h])}</td>`).join("")}</tr>`).join("");
      const rej = p.rejected.slice(0, 8).map((r) => `<tr><td class="mono">${r.row}</td><td class="mono">${esc(r.values)}</td><td><span class="pill bad">${esc(r.reason)}</span></td></tr>`).join("");
      $("csvPreview").innerHTML = `
        <p style="margin:0 0 0.5rem">Columns found: ${cols}</p>
        <div class="metrics">${metric("Rows in file", p.total_rows)}${metric("Valid rows", p.valid_rows)}${metric("Rejected rows", p.rejected_count)}</div>
        <p class="note-line info">Preview (first ${p.preview.length} valid rows):</p>
        <div style="overflow-x:auto"><table class="stack-table"><thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
        ${rej ? `<p class="note-line">Rejected rows (first 8 of ${p.rejected_count}):</p><table class="stack-table"><tbody>${rej}</tbody></table>` : ""}
        <div class="actions"><button type="button" class="btn primary" id="processBtn" onclick="autoProcess()" ${p.valid_rows ? "" : "disabled"}>
          Run predictions on all ${p.valid_rows} valid rows</button></div>`;
      $("csvPreview").hidden = false;
    } catch (e) {
      $("csvError").textContent = e.message;
      $("csvError").hidden = false;
      $("csvPill").textContent = "upload failed";
    }
  };

  window.autoProcess = async function () {
    if (!pendingBatch) return;
    $("processBtn").disabled = true;
    $("processBtn").textContent = "Processing…";
    try {
      const out = await post("/api/auto/csv/process", { batch_id: pendingBatch });
      pendingBatch = null;
      $("processBtn").textContent = `Done: ${out.summary.rows_processed} rows processed`;
      poll();
      autoLoadHistory();
    } catch (e) {
      $("csvError").textContent = e.message;
      $("csvError").hidden = false;
      $("processBtn").disabled = false;
    }
  };

  // ---- weather ----------------------------------------------------------
  window.autoSetLocation = async function (ev) {
    ev.preventDefault();
    try {
      await post("/api/auto/weather/location", { lat: Number($("wxLat").value), lon: Number($("wxLon").value) });
    } catch (e) {
      alert(e.message);
    }
    poll();
  };
  window.autoRefreshWeather = async function () {
    await post("/api/auto/weather/refresh", {});
    poll();
  };

  // ---- history ----------------------------------------------------------
  const HIST_COLS = ["timestamp_utc", "input_source", "area", "nitrogen", "phosphorus", "potassium", "soil_ph",
    "temperature_c", "humidity_pct", "rainfall_mm", "soil_fertility", "fertility_confidence", "recommended_millet", "millet_match_score", "millet_npk_similarity", "millet_suitability", "millet_reference", "millet_top3", "data_status", "prediction_id"];

  window.autoLoadHistory = async function () {
    const h = await api("/api/auto/history?limit=200");
    $("histCount").textContent = `${h.count} records`;
    $("histTable").querySelector("thead").innerHTML = `<tr>${HIST_COLS.map((c) => `<th>${c}</th>`).join("")}</tr>`;
    $("histTable").querySelector("tbody").innerHTML = h.rows.length
      ? h.rows.map((r) => `<tr>${HIST_COLS.map((c) => `<td class="mono">${show(r[c])}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${HIST_COLS.length}" class="empty">No predictions saved yet.</td></tr>`;
    $("histMsg").textContent = h.count > h.rows.length ? `Showing newest ${h.rows.length}. Download the complete history for all ${h.count}.` : "";
  };

  window.autoClearHistory = async function () {
    const typed = prompt("This permanently deletes ALL saved predictions.\nDownload the complete history first if you need it.\n\nType DELETE to confirm:");
    if (typed !== "DELETE") return;
    const out = await post("/api/auto/history/clear", { confirm: "DELETE" });
    $("histMsg").textContent = `Deleted ${out.removed} records.`;
    autoLoadHistory();
    poll();
  };

  // ---- live status ------------------------------------------------------
  async function poll() {
    if (panel.hidden) return;
    let s;
    try {
      s = await api("/api/auto/status");
    } catch (e) {
      $("autoInputStatus").textContent = "Dashboard server not reachable.";
      return;
    }
    const csv = s.mode === "csv";
    $("modeCsv").classList.toggle("active", csv);
    $("modeArduino").classList.toggle("active", !csv);
    $("autoModePill").textContent = csv ? "CSV Upload" : "Arduino USB";
    $("csvBox").hidden = !csv;
    const a = s.arduino;
    $("autoInputStatus").className = "note-line info";
    $("autoInputStatus").textContent = csv
      ? "Current mode: CSV Upload. Choose a file below; the preview appears before predictions run."
      : `Current mode: Arduino USB (${a.state}). Predictions run automatically when 5 readings in a row agree.`;

    // B. hardware
    $("hwPill").textContent = a.connected ? "connected" : a.state === "stopped" ? "stopped" : "disconnected";
    $("hwPill").className = "pill " + (a.connected ? "ready" : a.state === "stopped" ? "" : "pending");
    $("hwStatus").innerHTML = [
      ["Arduino", a.connected ? "Connected" : "Disconnected"],
      ["Serial port", a.port || "not detected"],
      ["State", a.state + (a.reconnects ? ` (reconnects: ${a.reconnects})` : "")],
      ["Latest reading", a.last_reading_time || "—"],
      ["Lines read / unusable", `${a.lines} / ${a.bad_lines}`],
      ["Stability", a.settling],
      ["Last line", a.last_line || "—"],
      ["Message", a.error || "—"],
    ].map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");

    // C. sensor readings (latest processed reading, or the live Arduino value)
    const r = (!csv && a.last_reading) || s.latest_reading || {};
    $("autoSensor").innerHTML = metric("Nitrogen", show(r.N)) + metric("Phosphorus", show(r.P)) + metric("Potassium", show(r.K));
    $("autoSensorNote").className = "note-line";
    $("autoSensorNote").textContent = "NPK units from the probe are not yet confirmed against the training data: treat results as a software test.";

    // D. environment
    const w = s.weather;
    const lp = s.latest_prediction;
    $("autoEnv").innerHTML =
      metric("Air temperature", show(w.temperature_c, " °C")) + metric("Air humidity", show(w.humidity_pct, " %")) +
      metric("Soil pH", `${s.default_ph} (default)`) + metric("Rainfall", show(w.rainfall_mm, " mm"));
    $("wxPill").textContent = w.available ? "weather OK" : "weather missing";
    $("wxPill").className = "pill " + (w.available ? "ready" : "pending");
    const loc = w.location ? `${w.location.lat}, ${w.location.lon}${w.location.name ? " (" + w.location.name + ")" : ""} [from ${w.location.from}]` : "not set";
    $("wxNote").className = w.available ? "note-line info" : "note-line";
    $("wxNote").textContent = `Location: ${loc}. Last update: ${w.last_success_utc || "never"}. Rainfall = ${w.rainfall_note}. ${w.error || ""}`;
    if (w.location && !$("wxLat").value && document.activeElement.tagName !== "INPUT") {
      $("wxLat").value = w.location.lat;
      $("wxLon").value = w.location.lon;
    }

    // E. latest prediction
    $("autoResult").innerHTML = lp
      ? `<div class="metrics">${metric("Soil fertility", show(lp.soil_fertility))}${metric("Confidence", show(lp.fertility_confidence))}</div>
         <div class="metrics" style="margin-top:0.6rem">${metric("Recommended millet (UP references)", show(lp.recommended_millet))}${metric("Match score", show(lp.millet_match_score))}</div>
         <div class="metrics" style="margin-top:0.6rem">${metric("NPK reference similarity", show(lp.millet_npk_similarity))}${metric("Cultivation suitability", lp.millet_suitability == null ? "—" : lp.millet_suitability + "%")}</div>
         <dl class="kv" style="margin-top:0.6rem"><dt>Time (UTC)</dt><dd>${esc(lp.timestamp_utc)}</dd><dt>Source</dt><dd>${esc(lp.input_source)}</dd>
         <dt>Inputs</dt><dd>N ${show(lp.nitrogen)}, P ${show(lp.phosphorus)}, K ${show(lp.potassium)}, pH ${show(lp.soil_ph)} (${esc(lp.ph_source)}),
           temp ${show(lp.temperature_c)}, humidity ${show(lp.humidity_pct)} (${esc(lp.weather_source)}), rain ${show(lp.rainfall_mm)}</dd>
         <dt>Millet top 3</dt><dd>${esc(lp.millet_top3 || "—")} ${lp.millet_status ? "(" + esc(lp.millet_status) + ")" : ""}</dd>
         <dt>Reference</dt><dd>${esc(lp.millet_reference || "—")}</dd>
         <dt>Status</dt><dd>${esc(lp.data_status)}</dd></dl>`
      : `<div class="result-empty">No predictions yet.</div>`;

    // F. CSV summary
    const b = s.batch;
    $("autoSummary").innerHTML = b
      ? metric("Rows uploaded", b.rows_uploaded) + metric("Rows processed", b.rows_processed) +
        metric("Invalid rows", b.rows_invalid) + metric("Predictions", b.predictions_generated) +
        (b.crop_skipped ? metric("Millet skipped (no weather)", b.crop_skipped) : "")
      : `<div class="result-empty">No CSV processed yet.</div>`;
    if (s.history_count !== lastCount) {
      lastCount = s.history_count;
      autoLoadHistory(); // new predictions arrived (e.g. from the Arduino): refresh the table
    }
  }
  let lastCount = null;
})();
