// Loads models and data bundled in the app, checks each file against integrity.json (SHA-256)
// before use, and runs the six pilot modules on the device. Nothing here talks to a server.
import * as ort from '../vendor/ort/ort.wasm.min.mjs';
import { MilletIQ } from './engine/milletiq.js';
import { toTensorData, decide, pilResizeBilinear, BAD_PHOTO } from './engine/disease.js';
import * as qc from './engine/quality.js';
import * as camlib from './engine/cam.js';

ort.env.wasm.numThreads = 1;          // no SharedArrayBuffer / worker threads needed
ort.env.wasm.proxy = false;
ort.env.logLevel = 'error';

let manifestP = null;
const cache = new Map();

async function manifest() {
  if (!manifestP) {
    manifestP = fetch('./integrity.json', { cache: 'no-store' }).then((r) => {
      if (!r.ok) throw new Error('integrity.json missing');
      return r.json();
    });
  }
  return manifestP;
}

const hex = (buf) => Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');

// Fetch a bundled file and refuse it if its SHA-256 does not match the build manifest.
export async function verified(path) {
  if (cache.has(path)) return cache.get(path);
  const p = (async () => {
    const m = await manifest();
    const want = m[path];
    if (!want) throw new Error(`${path} is not in the integrity manifest`);
    const r = await fetch(`./${path}`);
    if (!r.ok) throw new Error(`${path} could not be read`);
    const buf = await r.arrayBuffer();
    const got = hex(await crypto.subtle.digest('SHA-256', buf));
    if (got !== want.sha256) throw new Error(`${path} failed its integrity check; reinstall the app`);
    return buf;
  })();
  cache.set(path, p);
  p.catch(() => cache.delete(path));
  return p;
}

const json = async (path) => JSON.parse(new TextDecoder().decode(await verified(path)));
export const config = () => json('data/config.json');

let wasmReady = null;
async function ensureWasm() {
  if (!wasmReady) {
    wasmReady = (async () => {
      ort.env.wasm.wasmBinary = await verified('vendor/ort/ort-wasm-simd-threaded.wasm');
      ort.env.wasm.wasmPaths = { mjs: new URL('../vendor/ort/ort-wasm-simd-threaded.mjs', import.meta.url).href };
    })();
  }
  return wasmReady;
}

const sessions = new Map();
async function session(name) {
  if (!sessions.has(name)) {
    sessions.set(name, (async () => {
      await ensureWasm();
      const bytes = await verified(`models/${name}.onnx`);
      return ort.InferenceSession.create(new Uint8Array(bytes), { executionProviders: ['wasm'] });
    })());
    sessions.get(name).catch(() => sessions.delete(name));
  }
  return sessions.get(name);
}

const f32 = (v) => new ort.Tensor('float32', Float32Array.from([v]), [1, 1]);
const str = (v) => new ort.Tensor('string', [v], [1, 1]);
const toNum = (v) => (v === '' || v === null || v === undefined ? NaN : Number(v));

function requireFinite(obj, keys, { min = -Infinity, max = Infinity } = {}) {
  for (const k of keys) {
    const v = obj[k];
    if (!Number.isFinite(v)) throw new Error(`${k} must be a number`);
    if (v < min || v > max) throw new Error(`${k} must be between ${min} and ${max}`);
  }
}

// ---- Module 1: soil fertility ---------------------------------------------------------------
export async function soilFertility(values) {
  const cfg = (await config()).soil_fertility;
  const x = cfg.feature_order.map((k) => toNum(values[k]));
  requireFinite(Object.fromEntries(['N', 'P', 'K', 'ph'].map((k) => [k, toNum(values[k])])), ['N', 'P', 'K', 'ph'], { min: 0, max: 5000 });
  for (const [i, v] of x.entries()) if (!Number.isNaN(v) && (!Number.isFinite(v) || v < 0)) throw new Error(`${cfg.feature_order[i]} must be a non-negative number`);
  const s = await session('soil_fertility');
  const o = await s.run({ [s.inputNames[0]]: new ort.Tensor('float32', Float32Array.from(x), [1, x.length]) });
  const id = Number(o.label.data[0]);
  const probs = Array.from(o.probabilities.data);
  return { fertility: cfg.labels[id], confidence: Math.max(...probs),
    probabilities: Object.fromEntries(cfg.labels.map((l, i) => [l, probs[i]])),
    imputed: cfg.feature_order.filter((k, i) => Number.isNaN(x[i])), model_version: cfg.version };
}

// ---- Module 2: soil moisture, 4 h ahead ----------------------------------------------------
// Values are water content as a fraction (m3/m3). Only lag_0 (the reading now) is required: any
// other feature may be blank and is filled by the Imputer inside the ONNX model, as on the dashboard.
export async function soilMoisture(values) {
  const cfg = (await config()).soil_moisture;
  const v = Object.fromEntries(cfg.feature_order.map((k) => [k, toNum(values[k])]));
  requireFinite({ lag_0: v.lag_0 }, ['lag_0'], { min: 0, max: 1 });
  for (const k of cfg.feature_order) {
    if (!Number.isNaN(v[k]) && (!Number.isFinite(v[k]) || v[k] < -1 || v[k] > 1)) throw new Error(`${k} must be between -1 and 1`);
  }
  const s = await session('soil_moisture');
  const o = await s.run({ [s.inputNames[0]]: new ort.Tensor('float32', Float32Array.from(cfg.feature_order.map((k) => v[k])), [1, cfg.feature_order.length]) });
  const pred = Number(o[s.outputNames[0]].data[0]);
  return { water_content_4h: pred, persistence_4h: v.lag_0, recommended: cfg.beats_persistence ? pred : v.lag_0,
    imputed: cfg.feature_order.filter((k) => Number.isNaN(v[k])), policy: cfg.policy, model_version: cfg.version };
}

// ---- Module 4: fertilizer --------------------------------------------------------------------
export async function fertilizer(values) {
  const cfg = (await config()).fertilizer;
  const feeds = {};
  for (const spec of cfg.inputs) {
    const raw = values[spec.name];
    if (spec.dtype === 'string') {
      if (!spec.allowed.includes(raw)) throw new Error(`${spec.name} must be one of: ${spec.allowed.join(', ')}`);
      feeds[spec.onnx_input] = str(raw);
    } else {
      const v = toNum(raw);
      if (!Number.isFinite(v) || v < 0 || v > 1000) throw new Error(`${spec.name} must be a number between 0 and 1000`);
      feeds[spec.onnx_input] = f32(v);
    }
  }
  const s = await session('fertilizer');
  const o = await s.run(feeds);
  const id = Number(o.label.data[0]);
  const probs = Array.from(o.probabilities.data);
  return { fertilizer: cfg.labels[id], confidence: probs[id],
    probabilities: Object.fromEntries(cfg.labels.map((l, i) => [l, probs[i]])), model_version: cfg.version };
}

// ---- Module 5: Bajra yield -----------------------------------------------------------------
export async function cropYield(values) {
  const cfg = (await config()).yield;
  const district = String(values.District || '').trim();
  if (!district) throw new Error('Choose a district');
  const v = { Crop_Year: toNum(values.Crop_Year), Area_ha: toNum(values.Area_ha), Previous_Yield_kg_ha: toNum(values.Previous_Yield_kg_ha) };
  requireFinite(v, ['Area_ha', 'Previous_Yield_kg_ha'], { min: 0, max: 1e7 });
  requireFinite(v, ['Crop_Year'], { min: 1960, max: 2100 });
  const s = await session('yield');
  const o = await s.run({ District: str(district), Crop_Year: f32(v.Crop_Year), Area_ha: f32(v.Area_ha),
    Previous_Yield_kg_ha: f32(v.Previous_Yield_kg_ha) });
  const y = Math.max(0, Number(o[s.outputNames[0]].data[0]));
  const r1 = (x) => Math.round(x * 10) / 10;
  const out = { yield_pred: r1(y), unit: 'kg/ha', yield_t_ha: Math.round(y) / 1000, persistence_kg_ha: r1(v.Previous_Yield_kg_ha),
    difference_from_last_year_kg_ha: r1(y - v.Previous_Yield_kg_ha), known_district: cfg.known_districts.includes(district),
    production_tonnes_estimate: r1(y * v.Area_ha / 1000), model_version: cfg.version };
  if (!out.known_district) out.warning = 'District not in the training data: estimate relies on year, area and last year\'s yield only';
  return out;
}

// ---- Module 3: MilletIQ crop recommendation ---------------------------------------------
let milletEngine = null;
export async function milletiq(values) {
  if (!milletEngine) milletEngine = new MilletIQ(await json('data/milletiq.json'));
  return milletEngine.recommend(values);
}

// ---- Module 6: leaf disease ------------------------------------------------------------------
let centroids = null;
let camWeights = null;
const MAX_SIDE = 4096;   // very large photos are scaled down first to protect phone memory

// Some Android WebViews cannot decode a picker File directly with createImageBitmap,
// so read the bytes first and, if that still fails, fall back to an <img> element
// (which applies the photo's EXIF orientation by default, like 'from-image').
async function decodeImage(file) {
  const blob = new Blob([await file.arrayBuffer()], { type: file.type });
  try {
    return await createImageBitmap(blob, { imageOrientation: 'from-image' });
  } catch (_) {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.decoding = 'async';
    img.src = url;
    try { await img.decode(); } catch (e) { URL.revokeObjectURL(url); throw new Error('This photo could not be read. Try a JPEG or PNG.'); }
    Object.defineProperties(img, { width: { value: img.naturalWidth }, height: { value: img.naturalHeight } });
    return img;
  }
}

// heatmap: true also returns a PNG data URL showing where the model looked.
export async function disease(file, { heatmap = false } = {}) {
  if (!file || !/^image\//.test(file.type)) throw new Error('Choose a photo (JPEG or PNG)');
  if (file.size > 30 * 1024 * 1024) throw new Error('Photo is larger than 30 MB');
  const conf = await config();
  const cfg = conf.disease;
  if (!centroids) centroids = new Float32Array(await verified('models/disease_centroids.f32'));
  const bmp = await decodeImage(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const w = Math.max(1, Math.round(bmp.width * scale)), h = Math.max(1, Math.round(bmp.height * scale));
  const canvas = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : Object.assign(document.createElement('canvas'), { width: w, height: h });
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(bmp, 0, 0, w, h);
  if (bmp.close) bmp.close(); else if (bmp.src) URL.revokeObjectURL(bmp.src);
  const rgba = ctx.getImageData(0, 0, w, h).data;

  // the 224x224 pixels the model sees: used for the model, the quality check and the overlay
  const [outH, outW] = cfg.preprocess.resize;
  const small = pilResizeBilinear(rgba, w, h, outW, outH, 4);
  const quality = qc.check(qc.measure(small, outW, outH, 3), conf.disease_quality.limits);

  const x = toTensorData(small, outW, outH, cfg, 3);
  const s = await session('disease');
  const names = ['logits', 'embedding'];
  if (heatmap && s.outputNames.includes('features')) names.push('features');
  const o = await s.run({ image: new ort.Tensor('float32', x, [1, 3, outH, outW]) }, names);
  const out = decide(Array.from(o.logits.data), Array.from(o.embedding.data), centroids, cfg, quality);

  if (out.status === 'ok') {
    const entry = (conf.disease_advice.diseases || {})[out.disease];
    if (entry) {
      const byId = Object.fromEntries((conf.disease_advice.sources || []).map((src) => [src.id, src]));
      out.advice = { ...entry, sources: (entry.sources || []).map((i) => byId[i]).filter(Boolean),
        disclaimer_en: conf.disease_advice.disclaimer_en, disclaimer_hi: conf.disease_advice.disclaimer_hi };
    }
  }
  if (heatmap && o.features && out.status === 'ok') {
    if (!camWeights) camWeights = camlib.parseWeights(await verified('models/cam_weights.f32'));
    const map = camlib.cam(o.features.data, out.disease_id, camWeights);
    out.heatmap = { url: camlib.overlayDataUrl(small, outW, outH, 3, map),
                    border_share: Math.round(camlib.borderShare(map) * 1e4) / 1e4 };
  }
  return out;
}

// Weather-based risk for the three diseases. Needs the hourly forecast, no photo.
export async function diseaseRisk(hourly) {
  const { assess } = await import('./engine/risk.js');
  return assess(hourly, (await config()).disease_risk);
}

// Warm the runtime in the background so the first prediction is quick.
export async function selfCheck() {
  const m = await manifest();
  const results = [];
  for (const path of Object.keys(m)) {
    try { await verified(path); results.push([path, true]); } catch (e) { results.push([path, false, e.message]); }
  }
  return results;
}
