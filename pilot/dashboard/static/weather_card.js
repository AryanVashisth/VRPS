// Home-page weather card: today's weather, a simple field alert and a 7-day forecast for the
// saved farm location (the same one NPK Automation uses). Data: /api/weather/card (Open-Meteo).
// Rendered in the chosen language; nothing is shown as a value when the forecast is unavailable.
(function () {
  const box = document.getElementById("wxCard");
  if (!box) return;
  const e = (t) => escH(t);
  const hi = () => (window.vrpsLang ? window.vrpsLang() === "hi" : false);
  const T = (en, h) => (hi() ? h : en);
  const n0 = (v, unit) => (v == null ? "—" : `${Math.round(v)}${unit}`);
  const W = { data: null, open: false, picking: false, places: [], msg: "" };

  async function load() {
    try {
      const res = await fetch("/api/weather/card");
      W.data = res.status === 404 ? { ok: false, reason: "restart" } : await res.json();
    } catch (err) {
      W.data = { ok: false, reason: "unavailable", detail: err.message };
    }
    render();
  }

  function placeName(loc) {
    if (!loc) return "";
    return loc.name || `${loc.lat.toFixed(2)}°N, ${loc.lon.toFixed(2)}°E`;
  }
  const dayName = (iso, i) => (i === 0 ? T("Today", "आज") : i === 1 ? T("Tomorrow", "कल")
    : new Date(`${iso}T00:00:00`).toLocaleDateString(hi() ? "hi-IN" : "en-IN", { weekday: "short", day: "numeric", month: "short" }));

  function picker() {
    if (!W.picking) return "";
    return `<form class="wx-pick" id="wxPickForm">
        <input id="wxPlace" type="search" placeholder="${e(T("Town or district, e.g. Ghaziabad", "शहर या ज़िला, जैसे गाज़ियाबाद"))}" aria-label="${e(T("Search place", "स्थान खोजें"))}" />
        <button class="btn" type="submit">${T("Search", "खोजें")}</button>
        <button class="btn" type="button" id="wxPickCancel">${T("Cancel", "रद्द करें")}</button>
      </form>
      ${W.msg ? `<p class="note-line">${e(W.msg)}</p>` : ""}
      ${W.places.length ? `<ul class="wx-places">${W.places.map((p, i) => `<li><button type="button" class="btn" data-place="${i}">${e(p.name)}</button></li>`).join("")}</ul>` : ""}
      <p class="note-line">${T("The place you choose is also used as the farm location by NPK Automation and the other modules.", "चुना गया स्थान NPK स्वचालन और बाकी मॉड्यूल में भी खेत के स्थान के रूप में उपयोग होगा।")}</p>`;
  }

  function render() {
    const d = W.data;
    if (!d) return;
    const change = `<button type="button" class="btn sm-link" id="wxChange">${d.location ? T("Change place", "स्थान बदलें") : T("Set place", "स्थान चुनें")}</button>`;
    if (!d.ok) {
      const why = d.reason === "restart"
        ? T("The dashboard was updated: restart it (Ctrl+C, then run start_dashboard.sh again) to show the weather.", "डैशबोर्ड अपडेट हुआ है: मौसम देखने के लिए इसे दोबारा शुरू करें (Ctrl+C, फिर start_dashboard.sh चलाएँ)।")
        : d.reason === "no_location"
        ? T("Choose your village, town or district to see the weather.", "मौसम देखने के लिए अपना गाँव, शहर या ज़िला चुनें।")
        : T("Weather is unavailable right now. Check the internet connection and try again later.", "अभी मौसम उपलब्ध नहीं है। इंटरनेट जाँचें और बाद में फिर कोशिश करें।");
      box.innerHTML = `<div class="wx-head"><strong>${T("Today's Weather", "आज का मौसम")}${d.location ? ` – ${e(placeName(d.location))}` : ""}</strong>${change}</div>
        <p class="note">${e(why)}</p>${picker()}`;
      box.hidden = false;
      return;
    }
    const now = d.now;
    const tiles = [
      ["🌡️", T("Temperature", "तापमान"), n0(now.temp_c, "°C")],
      ["🌧️", T("Rain chance today", "आज बारिश की संभावना"), n0(now.rain_prob_today, "%")],
      ["💧", T("Humidity", "नमी"), n0(now.humidity_pct, "%")],
      ["💨", T("Wind speed", "हवा की गति"), n0(now.wind_kmh, T(" km/h", " किमी/घंटा"))],
    ];
    const al = d.alerts.length
      ? d.alerts.map((a) => `<p class="wx-alert">⚠️ <strong>${T("Weather Alert", "मौसम चेतावनी")}:</strong> ${e(hi() ? a.hi : a.en)}</p>`).join("")
      : `<p class="wx-ok">✓ ${T("No weather alert for today and tomorrow.", "आज और कल के लिए कोई मौसम चेतावनी नहीं।")}</p>`;
    const table = W.open ? `<div class="mk-table"><table class="stack-table wx-week">
        <thead><tr><th>${T("Day", "दिन")}</th><th>${T("Sky", "आसमान")}</th><th class="num">${T("Max / Min", "अधिकतम / न्यूनतम")}</th>
          <th class="num">${T("Rain chance", "बारिश संभावना")}</th><th class="num">${T("Rain", "बारिश")}</th><th class="num">${T("Wind", "हवा")}</th></tr></thead>
        <tbody>${d.days.map((x, i) => `<tr><td><b>${e(dayName(x.date, i))}</b></td><td>${x.sky.icon} ${e(hi() ? x.sky.hi : x.sky.en)}</td>
          <td class="num">${n0(x.max_c, "°")} / ${n0(x.min_c, "°")}</td><td class="num">${n0(x.rain_prob, "%")}</td>
          <td class="num">${x.rain_mm == null ? "—" : `${x.rain_mm} mm`}</td><td class="num">${n0(x.wind_kmh, T(" km/h", " किमी/घं"))}</td></tr>`).join("")}</tbody>
      </table></div>` : "";
    box.innerHTML = `
      <div class="wx-head"><strong>${T("Today's Weather", "आज का मौसम")} – ${e(placeName(d.location))}</strong>
        <span class="wx-sky">${now.sky.icon} ${e(hi() ? now.sky.hi : now.sky.en)}</span>${change}</div>
      ${picker()}
      <div class="wx-tiles">${tiles.map(([ic, k, v]) => `<div class="wx-tile"><span class="wx-ic" aria-hidden="true">${ic}</span><span class="wx-k">${e(k)}</span><span class="wx-v">${e(v)}</span></div>`).join("")}</div>
      ${al}
      <div class="wx-foot">
        <button type="button" class="btn" id="wxWeek" aria-expanded="${W.open}">${W.open ? T("Hide 7-Day Forecast", "7 दिन का पूर्वानुमान छिपाएँ") : T("View 7-Day Forecast →", "7 दिन का पूर्वानुमान देखें →")}</button>
        <span class="muted-s">${T("Source", "स्रोत")}: <a href="${e(d.source.url)}" target="_blank" rel="noopener">${e(d.source.name)}</a> · ${T("updated", "अपडेट")} ${e(new Date(d.fetched_at).toLocaleTimeString(hi() ? "hi-IN" : "en-IN", { hour: "2-digit", minute: "2-digit" }))}</span>
      </div>
      ${table}`;
    box.hidden = false;
  }

  box.addEventListener("click", async (ev) => {
    const t = ev.target.closest("button");
    if (!t) return;
    if (t.id === "wxWeek") { W.open = !W.open; render(); }
    else if (t.id === "wxChange") { W.picking = true; W.places = []; W.msg = ""; render(); document.getElementById("wxPlace")?.focus(); }
    else if (t.id === "wxPickCancel") { W.picking = false; render(); }
    else if (t.dataset.place != null) {
      const p = W.places[Number(t.dataset.place)];
      W.msg = T("Saving…", "सहेजा जा रहा है…"); render();
      try {
        const res = await fetch("/api/auto/weather/location", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lat: p.lat, lon: p.lon, name: p.name }) });
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
        W.picking = false; W.places = []; W.msg = "";
        await load();
      } catch (err) { W.msg = err.message; render(); }
    }
  });
  box.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const q = (document.getElementById("wxPlace")?.value || "").trim();
    if (q.length < 2) return;
    W.msg = T("Searching…", "खोज रहे हैं…"); W.places = []; render();
    try {
      const d = await (await fetch(`/api/weather/places?q=${encodeURIComponent(q)}`)).json();
      W.places = d.places || [];
      W.msg = d.ok ? (W.places.length ? "" : T("No place found. Try the district name.", "कोई स्थान नहीं मिला। ज़िले का नाम लिखें।")) : T("Place search is unavailable right now.", "अभी स्थान खोज उपलब्ध नहीं है।");
    } catch (err) { W.msg = err.message; }
    render();
    const inp = document.getElementById("wxPlace");
    if (inp) inp.value = q;
  });
  document.addEventListener("vrps:lang", render);
  load();
  setInterval(() => { if (!box.closest("[hidden]") && !W.picking) load(); }, 30 * 60 * 1000);
})();
