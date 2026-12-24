// Home-page government schemes banner + "Mandi & Market Rates" page.
// Data: /api/schemes, /api/market/reference, /api/market/mandi (market_api.py).
// Live mandi prices come from Agmarknet (data.gov.in). Nothing here invents a price: when the
// live source fails or has no rows, the page says so. Data blocks are rendered in the chosen
// language (data-i18n-skip) and re-rendered when the language changes.
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (t) => escH(t);
  const hi = () => (window.vrpsLang ? window.vrpsLang() === "hi" : false);
  const T = (en, h) => (hi() ? h : en);
  const rs = (v) => (v == null ? "—" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`);
  const fmtDate = (iso) => {
    if (!iso) return "—";
    const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
    return d.toLocaleDateString(hi() ? "hi-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" });
  };
  async function get(url) {
    const res = await fetch(url);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `${res.status} ${res.statusText}`);
    return data;
  }
  const M = { ref: null, schemes: null, mandi: null, tab: "mandi", district: "" };

  // ------------------------------------------------------------ schemes banner
  function renderSchemes() {
    const box = $("schemeStrip");
    if (!box || !M.schemes) return;
    const list = M.schemes.schemes || [];
    if (!list.length) { box.hidden = true; return; }
    const tag = (s) => {
      const lvl = s.level === "UP" ? T("Uttar Pradesh", "उत्तर प्रदेश") : T("Central", "केंद्र");
      const st = s.status === "new" ? `<span class="sc-tag new">${T("New", "नया")}</span>`
        : s.status === "announced" ? `<span class="sc-tag ann">${T("Announced", "घोषित")}</span>` : "";
      return `<span class="sc-tag lvl">${e(lvl)}</span>${st}`;
    };
    $("schemeRow").innerHTML = list.map((s) => `
      <a class="scheme" href="${e(s.url)}" target="_blank" rel="noopener noreferrer" title="${e(s.url)}">
        <span class="sc-tags">${tag(s)}</span>
        <span class="sc-name">${e(hi() ? s.name_hi : s.name_en)}</span>
        <span class="sc-desc">${e(hi() ? s.desc_hi : s.desc_en)}</span>
        <span class="sc-go">${e(new URL(s.url).hostname.replace(/^www\./, ""))} ↗</span>
      </a>`).join("");
    $("schemeMeta").textContent = M.schemes.verified_on
      ? T(`Official websites only · checked ${fmtDate(M.schemes.verified_on)}`, `केवल सरकारी वेबसाइटें · जाँच ${fmtDate(M.schemes.verified_on)}`) : "";
    box.hidden = false;
  }
  get("/api/schemes").then((d) => { M.schemes = d; renderSchemes(); }).catch(() => { /* banner stays hidden */ });

  // ------------------------------------------------------------ page show / hide
  const panel = $("marketPanel");
  window.selectMarket = function () {
    window.hideLive && window.hideLive();
    window.hideAuto && window.hideAuto();
    $("overview").hidden = true;
    $("overview").classList.remove("active");
    $("workGrid").hidden = true;
    panel.hidden = false;
    $("title").textContent = "Mandi & Market Rates";
    $("subtitle").textContent = "Compare today's mandi prices with MSP, and check fertilizer and seed rates.";
    document.querySelectorAll(".module-btn").forEach((b) => b.setAttribute("aria-current", b.dataset.id === "market" ? "true" : "false"));
    if (location.hash !== "#market") history.replaceState(null, "", "#market");
    loadRef();
  };
  window.hideMarket = function () {
    if (panel) panel.hidden = true;
    if (location.hash === "#market") history.replaceState(null, "", location.pathname);
  };
  if (location.hash === "#market") setTimeout(() => window.selectMarket(), 600);

  $("mkTabs").addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-tab]");
    if (b) showTab(b.dataset.tab);
  });
  function showTab(tab) {
    M.tab = tab;
    document.querySelectorAll("#mkTabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === tab ? "true" : "false"));
    $("mkMandi").hidden = tab !== "mandi";
    $("mkFert").hidden = tab !== "fert";
    $("mkSeed").hidden = tab !== "seed";
  }

  async function loadRef() {
    if (M.ref) return;
    try {
      M.ref = await get("/api/market/reference");
    } catch (err) {
      $("mkOut").innerHTML = `<div class="error">${e(err.message)}</div>`;
      return;
    }
    fillFilters();
    renderFert();
    renderSeed();
    loadMandi();
  }

  // ------------------------------------------------------------ A. mandi prices
  function fillFilters() {
    const r = M.ref;
    const crop = $("mkCrop").value || "Wheat";
    const st = $("mkState").value || "Uttar Pradesh";
    $("mkCrop").innerHTML = r.commodities.map((c) => `<option value="${e(c.agmark)}">${e(hi() ? `${c.hi} (${c.en})` : c.en)}</option>`).join("");
    $("mkCrop").value = crop;
    $("mkState").innerHTML = `<option value="">${T("All states", "सभी राज्य")}</option>` + r.states.map((s) => `<option value="${e(s)}">${e(s)}</option>`).join("");
    $("mkState").value = st;
    const d = $("mkDate");
    d.max = r.today;
    if (!d.value) d.value = r.today;
    [$("mkCrop"), $("mkState")].forEach((el) => el.setAttribute("data-i18n-skip", ""));
  }
  $("mkForm").addEventListener("submit", (ev) => { ev.preventDefault(); M.district = ""; loadMandi(); });
  $("mkDistrict").addEventListener("change", () => { M.district = $("mkDistrict").value; renderMandi(); });

  async function loadMandi() {
    const q = new URLSearchParams({ commodity: $("mkCrop").value, state: $("mkState").value, date: $("mkDate").value });
    $("mkOut").innerHTML = `<p class="note">${T("Loading prices…", "भाव लोड हो रहे हैं…")}</p>`;
    $("mkPill").textContent = "…";
    try {
      M.mandi = await get(`/api/market/mandi?${q}`);
    } catch (err) {
      M.mandi = { ok: false, reason: err.message };
    }
    const dists = M.mandi.ok ? [...new Set(M.mandi.records.map((x) => x.district).filter(Boolean))].sort() : [];
    $("mkDistrict").innerHTML = `<option value="">${T("All districts", "सभी ज़िले")}</option>` + dists.map((x) => `<option value="${e(x)}">${e(x)}</option>`).join("");
    $("mkDistrict").setAttribute("data-i18n-skip", "");
    renderMandi();
  }

  function renderMandi() {
    const out = $("mkOut");
    const m = M.mandi;
    if (!m) return;
    out.setAttribute("data-i18n-skip", "");
    if (!m.ok) {
      $("mkPill").textContent = T("unavailable", "उपलब्ध नहीं");
      out.innerHTML = `<div class="blank"><b>${T("Live mandi data is unavailable", "मंडी का लाइव डेटा उपलब्ध नहीं है")}</b>
        <p>${e(m.reason || "")}</p><p>${T("No prices are shown rather than guessing. Try again in a few minutes.", "अनुमान लगाने के बजाय कोई भाव नहीं दिखाया गया। कुछ मिनट बाद फिर कोशिश करें।")}</p></div>`;
      return;
    }
    $("mkPill").textContent = T("live", "लाइव");
    const crop = (M.ref.commodities.find((c) => c.agmark === m.commodity) || {});
    const cropName = hi() ? crop.hi || m.commodity : crop.en || m.commodity;
    const rows = M.district ? m.records.filter((x) => x.district === M.district) : m.records;
    const msp = m.msp;
    const mspLine = msp
      ? `<div class="msp-line"><strong>MSP ${e(hi() ? msp.season_hi : msp.season_en)}: ${rs(msp.price)} / ${T("quintal", "क्विंटल")}</strong>
         <a href="${e(msp.url)}" target="_blank" rel="noopener">${e(msp.source)}</a></div>`
      : `<div class="msp-line muted">${T("No MSP on our list for this crop.", "इस फसल का MSP हमारी सूची में नहीं है।")}</div>`;
    const foot = `<p class="note-line">${T("Source", "स्रोत")}: <a href="${e(m.source.url)}" target="_blank" rel="noopener">${e(m.source.name)}</a>
      · ${T("price date", "भाव की तारीख")} ${fmtDate(m.date)} · ${T("last updated", "अंतिम अपडेट")} ${e(new Date(m.fetched_at).toLocaleString(hi() ? "hi-IN" : "en-IN"))}
      ${m.truncated ? ` · ${T(`showing ${m.shown} of ${m.total_available} rows (add a DATA_GOV_IN_API_KEY for all)`, `${m.total_available} में से ${m.shown} पंक्तियाँ`)}` : ""}</p>`;
    if (!rows.length) {
      out.innerHTML = `${mspLine}<div class="blank"><b>${T("No prices reported", "कोई भाव दर्ज नहीं")}</b>
        <p>${e(T(`No mandi reported ${cropName}${m.state ? ` in ${m.state}` : ""} on ${fmtDate(m.date)}. Try another date or "All states".`,
          `${fmtDate(m.date)} को ${m.state ? `${m.state} में ` : ""}किसी मंडी ने ${cropName} का भाव दर्ज नहीं किया। कोई दूसरी तारीख या "सभी राज्य" चुनें।`))}</p></div>${foot}`;
      return;
    }
    const modal = rows.map((x) => x.modal_price);
    const avg = modal.reduce((a, b) => a + b, 0) / modal.length;
    const best = rows[0];
    const tiles = [
      [T("Mandis", "मंडियाँ"), new Set(rows.map((x) => `${x.district}|${x.market}`)).size],
      [T("Highest", "सबसे ऊँचा"), rs(Math.max(...modal))],
      [T("Lowest", "सबसे नीचा"), rs(Math.min(...modal))],
      [T("Average", "औसत"), rs(avg)],
    ];
    const vs = (p) => {
      if (!msp) return "";
      const d = p - msp.price;
      return `<span class="${d >= 0 ? "up" : "down"}">${d >= 0 ? "+" : "−"}${rs(Math.abs(d))}</span>`;
    };
    out.innerHTML = `
      <div class="metrics">${tiles.map(([k, v]) => `<div class="metric"><div class="k">${e(k)}</div><div class="v">${e(v)}</div></div>`).join("")}</div>
      ${mspLine}
      <p class="note-line">${e(T(`Best price for ${cropName}: ${best.market} (${best.district}) at ${rs(best.modal_price)} per quintal.`,
        `${cropName} का सबसे अच्छा भाव: ${best.market} (${best.district}) में ${rs(best.modal_price)} प्रति क्विंटल।`))}</p>
      <div class="mk-table"><table class="stack-table">
        <thead><tr><th>${T("Mandi", "मंडी")}</th><th>${T("District", "ज़िला")}</th><th>${T("Variety", "किस्म")}</th>
          <th class="num">${T("Min", "न्यूनतम")}</th><th class="num">${T("Max", "अधिकतम")}</th><th class="num">${T("Modal (usual)", "मॉडल (आम भाव)")}</th>${msp ? `<th class="num">${T("vs MSP", "MSP से तुलना")}</th>` : ""}</tr></thead>
        <tbody>${rows.map((x) => `<tr><td>${e(x.market)}${m.state ? "" : `<div class="muted-s">${e(x.state)}</div>`}</td><td>${e(x.district)}</td><td>${e(x.variety || "")}</td>
          <td class="num">${rs(x.min_price)}</td><td class="num">${rs(x.max_price)}</td><td class="num"><b>${rs(x.modal_price)}</b></td>${msp ? `<td class="num">${vs(x.modal_price)}</td>` : ""}</tr>`).join("")}</tbody>
      </table></div>
      <p class="note-line">${T("Prices are in ₹ per quintal as reported by each mandi. Modal = the price at which most trade happened.", "भाव ₹ प्रति क्विंटल में हैं, जैसा हर मंडी ने दर्ज किया। मॉडल = जिस भाव पर सबसे ज़्यादा सौदा हुआ।")}</p>
      ${foot}`;
  }

  // ------------------------------------------------------------ B. fertilizer
  const buyLinks = (links) => (links || []).map((l) =>
    `<a class="btn buy sm" href="${e(l.url)}" target="_blank" rel="noopener noreferrer">${e(l.platform)} ↗</a>`).join(" ");
  function renderFert() {
    const f = M.ref.fertilizer;
    const box = $("mkFertOut");
    box.setAttribute("data-i18n-skip", "");
    box.innerHTML = `
      <div class="mk-table"><table class="stack-table">
        <thead><tr><th>${T("Product", "उत्पाद")}</th><th>${T("Grade", "ग्रेड")}</th><th>${T("Pack", "पैक")}</th><th class="num">${T("Price (MRP)", "कीमत (MRP)")}</th><th>${T("Basis", "आधार")}</th><th>${T("Compare sellers", "विक्रेता तुलना")}</th></tr></thead>
        <tbody>${f.rows.map((r) => `<tr><td><b>${e(hi() ? r.product_hi : r.product)}</b></td><td class="mono">${e(r.grade)}</td><td>${e(hi() ? r.pack_hi : r.pack)}</td>
          <td class="num">${r.price != null ? `<b>${e(`₹${r.price.toLocaleString("en-IN", { minimumFractionDigits: r.price % 1 ? 2 : 0 })}`)}</b>` : `<span class="muted-s">${T("Not fixed", "तय नहीं")}</span>`}</td>
          <td class="muted-s">${e(hi() ? r.basis_hi : r.basis_en)}</td><td>${buyLinks(r.links)}</td></tr>`).join("")}</tbody>
      </table></div>
      <p class="note-line">${e(hi() ? f.note_hi : f.note_en)}</p>
      <p class="note-line">${T("Seller links open a search; online prices are not checked, so they are not shown.", "विक्रेता लिंक खोज खोलते हैं; ऑनलाइन कीमत जाँची नहीं जाती, इसलिए नहीं दिखाई गई।")}</p>
      <p class="note-line">${T("Source", "स्रोत")}: <a href="${e(f.url)}" target="_blank" rel="noopener">${e(f.source)}</a> · ${T("checked", "जाँच")} ${fmtDate(M.ref.checked_on)}</p>`;
  }

  // ------------------------------------------------------------ C. seeds
  function renderSeed() {
    const s = M.ref.seeds;
    const box = $("mkSeedOut");
    box.setAttribute("data-i18n-skip", "");
    box.innerHTML = `
      <div class="blank"><b>${T("Live seed prices are not available", "बीज की लाइव कीमत उपलब्ध नहीं है")}</b><p>${e(hi() ? s.note_hi : s.note_en)}</p></div>
      <h5>${T("Official seed sources", "सरकारी बीज स्रोत")}</h5>
      <ul class="advice-list">${s.official.map((o) => `<li><a href="${e(o.url)}" target="_blank" rel="noopener noreferrer">${e(hi() ? o.hi : o.en)} ↗</a></li>`).join("")}</ul>
      <h5>${T("Buy online (brand, variety and price shown on the seller's site)", "ऑनलाइन खरीदें (ब्रांड, किस्म और कीमत विक्रेता की साइट पर)")}</h5>
      <div class="mk-table"><table class="stack-table"><tbody>
        ${s.crops.map((c) => `<tr><td><b>${e(hi() ? c.hi : c.en)}</b></td><td>${buyLinks(c.links)}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="note-line">${T("checked", "जाँच")} ${fmtDate(M.ref.checked_on)}</p>`;
  }

  // ------------------------------------------------------------ language change
  document.addEventListener("vrps:lang", () => {
    renderSchemes();
    if (!M.ref) return;
    fillFilters();
    renderFert();
    renderSeed();
    renderMandi();
  });
})();
