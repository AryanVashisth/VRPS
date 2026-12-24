(function () {
  const $ = (id) => document.getElementById(id);
  const panel = $("livePanel");
  let timer = null;
  let lastManualKey = "";

  const NAMES = {
    module_01_soil_fertility: "Soil fertility",
    module_03_crop_recommendation: "Crop recommendation",
    module_04_fertilizer_recommendation: "Fertilizer",
  };
  const CATEGORICAL = { "Soil Type": ["Sandy", "Loamy", "Black", "Red", "Clayey"], "Crop Type": null };
  const REASONS = {
    device_flag: "device flag 0",
    settle_zero: "settling zeros",
    spike: "jump too large",
    holdoff: "holdoff after jump",
    range: "out of range",
    parse: "not a reading",
  };
  const esc = (t) => String(t).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const num = (v) => (v == null ? "" : Number.isInteger(v) ? v : v.toFixed(2));

  window.selectLive = function () {
    window.hideLive();
    window.hideMarket && window.hideMarket();
    window.hideAuto && window.hideAuto();
    document.getElementById("overview").hidden = true;
    document.getElementById("overview").classList.remove("active");
    document.getElementById("workGrid").hidden = true;
    panel.hidden = false;
    $("title").textContent = "Live feed";
    $("subtitle").textContent = "Serial monitor lines in, quality gate, stable values, predictions out.";
    document.querySelectorAll(".module-btn").forEach((b) =>
      b.setAttribute("aria-current", b.dataset.id === "live" ? "true" : "false")
    );
    window.__liveActive = true;
    poll();
    if (!timer) timer = setInterval(poll, 1000);
  };

  window.hideLive = function () {
    panel.hidden = true;
    window.__liveActive = false;
    if (timer) clearInterval(timer);
    timer = null;
  };

  window.liveReset = async function () {
    await fetch("/api/live/reset", { method: "POST" });
    lastManualKey = "";
    poll();
  };

  async function setManual(moduleId, key, raw) {
    const cat = key in CATEGORICAL;
    const value = cat ? raw : Number(raw);
    if (!cat && Number.isNaN(value)) return;
    await fetch("/api/live/manual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ module_id: moduleId, values: { [key]: value } }),
    });
  }
  window.liveManualChange = setManual;

  function renderManual(s) {
    const key = JSON.stringify(s.manual);
    if (key === lastManualKey && $("liveManual").children.length) return;
    if ($("liveManual").contains(document.activeElement)) return; // do not steal focus while typing
    lastManualKey = key;
    $("liveManual").innerHTML = Object.entries(s.manual)
      .map(
        ([mid, fields]) => `<div class="manual-group"><div class="manual-title">${NAMES[mid]}</div>
        <div class="form-grid">${Object.entries(fields)
          .map(([k, v]) => {
            const t = typeof v === "number" ? "number" : "text";
            return `<div class="field"><label>${esc(k)}</label><input type="${t}" step="any" value="${esc(v)}"
              onchange="liveManualChange('${mid}','${k}',this.value)" /></div>`;
          })
          .join("")}</div></div>`
      )
      .join("");
  }

  function renderPreds(s) {
    $("livePreds").innerHTML = Object.entries(s.predictions)
      .map(([mid, p]) => {
        if (!p.ok) {
          const why = p.error ? esc(p.error) : "waiting for " + esc((p.waiting_for || []).join(", "));
          return `<div class="pred wait"><div class="pred-name">${NAMES[mid]}</div><div class="pred-state">${why}</div></div>`;
        }
        const r = p.result;
        const label = r.fertility || r.crop || r.fertilizer || "n/a";
        const low = r.confidence != null && r.confidence < 0.5;
        const conf = r.confidence != null ? `confidence ${Number(r.confidence).toFixed(2)}${low ? " (low: treat as a software test)" : ""}` : "";
        const all = Object.entries(p.inputs);
        const empty = all.filter(([, v]) => v.source.startsWith("empty"));
        const inputs =
          all
            .filter(([, v]) => !v.source.startsWith("empty"))
            .map(([k, v]) => `<span class="src ${v.source.split(" ")[0]}">${esc(k)} ${esc(v.source)}</span>`)
            .join("") + (empty.length ? `<span class="src">${empty.length} fields left to the imputer</span>` : "");
        const m = r.millet;
        if (m) { // crop recommendation = MILLETIQ millet (Uttar Pradesh NPK references)
          const head = m.ok ? m.recommended_name : "No millet recommendation";
          const sub = m.ok
            ? `match ${m.match_score} · NPK similarity ${m.npk_similarity} · cultivation ${m.cultivation_suitability}%` +
              `${m.status === "weak_match" ? " · weak match" : ""}<br>top 3: ${esc(m.top3.map((t) => t.name.split(" (")[0] + " " + t.match_score).join(", "))}`
            : esc(m.message);
          return `<div class="pred"><div class="pred-name">${NAMES[mid]} (millet, UP references)</div>
          <div class="pred-label">${esc(head)}</div><div class="pred-state">${sub}</div>
          <div class="srcs">${inputs}</div></div>`;
        }
        return `<div class="pred"><div class="pred-name">${NAMES[mid]}</div>
          <div class="pred-label">${esc(label)}</div><div class="pred-state">${conf}</div>
          <div class="srcs">${inputs}</div></div>`;
      })
      .join("");
  }

  if (location.hash === "#live") setTimeout(() => window.selectLive(), 600);

  async function poll() {
    if (!window.__liveActive) return;
    let s;
    try {
      s = await (await fetch("/api/live/state")).json();
    } catch (e) {
      $("liveLinkText").textContent = "console unreachable";
      $("liveLink").dataset.state = "offline";
      return;
    }
    $("liveLink").dataset.state = s.link;
    const b = s.bridge || {};
    const where = b.port ? ` · ${b.port.split("/").pop()}${b.baud ? " @ " + b.baud : ""}` : "";
    $("liveLinkText").textContent = { waiting: "waiting for bridge", offline: "bridge offline" }[s.link] || s.link.replace(/_/g, " ") + where;
    const nav = $("navLivePill");
    if (nav) nav.textContent = s.link;

    const c = s.counts;
    $("liveStats").innerHTML = `<span><b>${c.lines}</b> lines</span><span><b>${c.accepted}</b> accepted</span><span><b>${Math.round(c.accept_rate * 100)}%</b> pass rate</span>`;
    $("liveArea").textContent = s.area ? "site: " + s.area : "no site label";
    $("liveUnit").textContent = s.unit_note;

    const vars = Object.entries(s.variables);
    $("liveVars").querySelector("tbody").innerHTML = vars.length
      ? vars
          .map(
            ([k, v]) => `<tr><td>${k}</td><td class="mono">${num(v.raw)}</td>
          <td class="mono strong">${v.value == null ? "settling" : num(v.value)}</td>
          <td><span class="pill ${v.state === "settled" ? "ready" : "pending"}">${v.state}</span></td>
          <td class="mono">${v.age_s}s</td></tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="empty">No accepted readings yet.</td></tr>`;

    const rej = Object.entries(c.rejected);
    $("liveReject").textContent = rej.length ? rej.map(([k, n]) => `${REASONS[k] || k} ${n}`).join(" · ") : "nothing rejected";

    $("liveLines").querySelector("tbody").innerHTML = s.recent
      .map(
        (r) => `<tr class="${r.status}"><td class="mono">${r.t}</td><td class="mono line">${esc(r.line)}</td>
        <td>${r.status === "accepted" ? '<span class="pill ready">accepted</span>' : `<span class="pill bad">${REASONS[r.reason] || r.reason}</span>`}</td></tr>`
      )
      .join("");

    renderPreds(s);
    renderManual(s);
  }
})();
