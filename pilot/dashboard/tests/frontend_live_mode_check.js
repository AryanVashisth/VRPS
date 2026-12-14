// Usage (from pilot/dashboard): node tests/frontend_live_mode_check.js static/app.js
// Runs the real static/app.js against a stub DOM + fake API and checks the 8 required cases.
const fs = require("fs");
const vm = require("vm");
const appSrc = fs.readFileSync(process.argv[2], "utf8");

function makeEl(id) {
  const cls = new Set();
  return {
    id, hidden: false, disabled: false, readOnly: false, value: "", textContent: "", className: "",
    checked: id === "liveFill", files: [], children: [], _inner: "", listeners: {},
    classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c),
                 toggle: (c, on) => (on ? cls.add(c) : cls.delete(c)) },
    addEventListener(ev, fn) { this.listeners[ev] = fn; },
    appendChild(ch) { this.children.push(ch); },
    contains: () => false,
    set innerHTML(h) { this._inner = h; if (h === "") { if (this.id === "formGrid") inputs.clear(); }
      for (const m of h.matchAll(/id="(f_[^"]+)"/g)) { const e = makeEl(m[1]); inputs.set(m[1], e); } },
    get innerHTML() { return this._inner; },
  };
}
const els = new Map();
const inputs = new Map();
const document = {
  activeElement: null,
  getElementById(id) { if (inputs.has(id)) return inputs.get(id); if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); },
  querySelector(sel) { return document.getElementById(sel); },
  querySelectorAll(sel) {
    if (sel.startsWith("#formGrid input")) {
      const all = [...inputs.values()];
      return sel.endsWith(".from-live") ? all.filter((i) => i.classList.contains("from-live")) : all;
    }
    return [];
  },
  createElement: () => makeEl(null),
};

// ---- fake server -----------------------------------------------------------
const M1 = "module_01_soil_fertility", M3 = "module_03_crop_recommendation";
const srv = { seq: 0, ok: true, N: 26, P: 36, K: 72, infer: [], delay: 0 };
function liveInputs(mid) {
  const npk = { N: { value: srv.N, source: "live" }, P: { value: srv.P, source: "live" }, K: { value: srv.K, source: "live" } };
  if (!srv.ok) npk.K = { value: null, source: "settling" };
  const inputs = mid === M1
    ? { ...npk, ph: { value: 6.5, source: "default 6.5" }, ec: { value: null, source: "empty (imputed)" }, oc: { value: null, source: "empty (imputed)" } }
    : { ...npk, pH: { value: 6.5, source: "default 6.5" }, Temperature: { value: 20.9, source: "weather API" },
        Humidity: { value: 54, source: "weather API" }, Rainfall: { value: 0.8, source: "weather API" } };
  return { ok: srv.ok, inputs, waiting_for: srv.ok ? [] : ["K (settling)"], reading_seq: srv.seq, link: "connected" };
}
const modules = [
  { id: M1, short: "Soil fertility", ready: true, feature_order: ["N", "P", "K", "ph", "ec", "oc"], sample: { N: 90, P: 42, K: 43, ph: 6.5, ec: 0.5, oc: 0.6 } },
  { id: M3, short: "Crop", ready: true, feature_order: ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"], sample: { N: 90, P: 42, K: 43, pH: 6.5, Temperature: 25, Humidity: 80, Rainfall: 200 } },
];
const json = (o) => Promise.resolve({ ok: true, json: () => Promise.resolve(o) });
async function fetch(url, opts) {
  if (url === "/api/modules") return json(modules);
  if (url === "/api/health") return json({ ready: [M1, M3], pending: [] });
  if (url.startsWith("/api/live/inputs/")) return json(liveInputs(url.split("/").pop()));
  if (url.startsWith("/api/infer/")) {
    const features = JSON.parse(opts.body).features;
    srv.infer.push({ mid: url.split("/").pop(), features });
    if (srv.delay) await new Promise((r) => setTimeout(r, srv.delay));
    return json({ ok: true, result: { fertility: "Less Fertile", crop: "muskmelon", confidence: 0.6 } });
  }
  throw new Error("unexpected " + url);
}

const ctx = { document, fetch, console, performance: { now: () => 0 }, setInterval: () => 1, clearInterval() {},
              setTimeout, location: { hash: "" }, window: {}, Promise, JSON, Number, Object, String, Math, Set };
ctx.window = ctx;
vm.createContext(ctx);

const test = `
;(async () => {
  const flush = () => new Promise((r) => setTimeout(r, 5));
  const tick = async () => { await liveFillTick(); await flush(); };
  let fails = 0;
  const check = (name, cond) => { console.log((cond ? "PASS " : "FAIL ") + name); if (!cond) fails++; };
  const srv = __srv;
  const val = (k) => document.getElementById("f_" + k).value;
  const submit = async () => { els.form.listeners.submit({ preventDefault() {} }); await flush(); };
  await boot(); await flush();

  for (const [mid, label] of [["${M1}", "Soil fertility"], ["${M3}", "Crop recommendation"]]) {
    srv.infer.length = 0; srv.ok = true; els.liveFill.checked = true;
    openModule(mid); await flush();
    check(label + ": live ON hides Run button", els.runBtn.hidden === true);
    check(label + ": switching on does not run inference by itself", srv.infer.length === 0);
    srv.seq++; await tick();
    check(label + ": 1. new valid reading auto-runs inference", srv.infer.length === 1 && srv.infer[0].features.N === 26);
    check(label + ": result shown with existing result view", els.resultView.hidden === false && els.latency.textContent.startsWith("auto"));
    check(label + ": live fields filled and locked", val("N") === 26 && document.getElementById("f_N").readOnly);
    srv.seq++; await tick(); srv.seq++; await tick();
    check(label + ": 7. duplicate readings (same values) do not re-run", srv.infer.length === 1);
    await tick();
    check(label + ": polling without a new reading does not run", srv.infer.length === 1);
    srv.N = 30; srv.seq++; await tick();
    check(label + ": changed reading re-runs once", srv.infer.length === 2 && srv.infer[1].features.N === 30);
    srv.ok = false; srv.N = 31; srv.seq++; await tick();
    check(label + ": 6. incomplete/unsettled reading does not run", srv.infer.length === 2);
    srv.ok = true;

    // 8. race: slow inference, new readings meanwhile -> one catch-up run with the latest values, no pile-up
    srv.delay = 60; srv.N = 40; srv.seq++; await tick();
    srv.N = 41; srv.seq++; await tick(); srv.N = 42; srv.seq++; await tick();
    await new Promise((r) => setTimeout(r, 200));
    const ns = srv.infer.slice(2).map((c) => c.features.N);
    check(label + ": no overlapping duplicates; catches up to latest (" + ns.join(",") + ")", ns.length === 2 && ns[0] === 40 && ns[1] === 42);
    srv.delay = 0;

    // 5. switch to manual
    els.liveFill.checked = false; els.liveFill.listeners.change(); await flush();
    check(label + ": live OFF shows Run button", els.runBtn.hidden === false);
    check(label + ": live OFF unlocks fields", document.getElementById("f_N").readOnly === false);
    const before = srv.infer.length;
    srv.N = 50; srv.seq++; await tick(); srv.seq++; await tick();
    check(label + ": 2/4. live OFF: new readings never auto-run", srv.infer.length === before);
    if (mid === "${M3}") { // manual mode still fills weather from the farm location, never over typed values
      document.getElementById("f_Temperature").value = ""; await tick();
      check(label + ": manual mode fills empty Temperature from weather", String(val("Temperature")) === "20.9");
      document.getElementById("f_Temperature").value = "30"; await tick();
      check(label + ": manual mode keeps a typed Temperature", String(val("Temperature")) === "30");
      document.getElementById("f_Temperature").value = "20.9";
    }
    document.getElementById("f_N").value = "77"; await submit();
    check(label + ": 2/4. manual Run uses typed values", srv.infer.length === before + 1 && srv.infer[before].features.N === 77);

    // back to live: latest reading used on the next new reading
    els.liveFill.checked = true; els.liveFill.listeners.change(); await flush();
    check(label + ": back to live hides Run button, fills latest readings", els.runBtn.hidden && val("N") === 50);
    const b2 = srv.infer.length;
    await submit();
    check(label + ": Enter/submit ignored in live mode", srv.infer.length === b2);
    srv.seq++; await tick();
    check(label + ": 5. after switching back, next reading auto-runs with latest values", srv.infer.length === b2 + 1 && srv.infer[b2].features.N === 50);

    // slow auto run, switch to manual mid-flight -> stale result is dropped
    srv.delay = 60; srv.N = 60; srv.seq++; await tick();
    els.resultView.innerHTML = "MANUAL"; els.liveFill.checked = false; els.liveFill.listeners.change();
    await new Promise((r) => setTimeout(r, 120));
    check(label + ": auto result arriving after switch to manual is discarded", els.resultView.innerHTML === "MANUAL");
    srv.delay = 0; srv.N = 26;
  }
  if (srv.infer.find((c) => c.mid === "${M1}" && c.features.ec !== undefined && c.features.ec !== null && c.features.ec !== "") ) {}
  console.log(fails ? fails + " FAILED" : "ALL PASSED");
})().catch((e) => { console.log("ERROR", e); });
`;
ctx.__srv = srv;
vm.runInContext(appSrc + test, ctx);
