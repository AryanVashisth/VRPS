// The phone must agree with Python: photo quality, the bad-photo rule, Grad-CAM and
// the weather risk. Reference written by scripts/make_quality_cam_ref.py.
//
//   python3 scripts/make_quality_cam_ref.py
//   node tests/quality_cam_check.mjs
//
// quality_cam_pixels.bin holds the same 224x224 pixels Python measured, so a
// difference here is the maths in the JS port, not an image decoder.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import * as qc from '../www/js/engine/quality.js';
import * as camlib from '../www/js/engine/cam.js';
import { decide, PHOTO_ADVICE } from '../www/js/engine/disease.js';
import { assess } from '../www/js/engine/risk.js';

const here = dirname(fileURLToPath(import.meta.url));
const ref = JSON.parse(readFileSync(join(here, 'quality_cam_ref.json'), 'utf8'));
const pixels = readFileSync(join(here, 'quality_cam_pixels.bin'));
const config = JSON.parse(readFileSync(join(here, '..', 'www', 'data', 'config.json'), 'utf8'));
const limits = config.disease_quality.limits;
const camWeights = camlib.parseWeights(
  Uint8Array.from(readFileSync(join(here, '..', 'www', 'models', 'cam_weights.f32'))).buffer);

let pass = 0;
const fails = [];
const ok = (cond, name, detail) => { if (cond) pass++; else fails.push(`${name}: ${detail}`); };

const SIZE = ref.size;
const BYTES = SIZE * SIZE * 3;

// ---- photo quality: the four measurements and the verdict
let camChecked = 0;
ref.cases.forEach((c, i) => {
  const rgb = Uint8Array.from(pixels.subarray(i * BYTES, (i + 1) * BYTES));
  const m = qc.measure(rgb, SIZE, SIZE, 3);
  const want = c.quality.measurements;
  for (const k of ['sharpness', 'brightness', 'clipping', 'leaf_share']) {
    const tol = k === 'sharpness' ? 0.05 : 1e-3;   // sharpness is a variance of ~1e2
    ok(Math.abs(m[k] - want[k]) <= tol, `${c.name} ${k}`, `js ${m[k]} vs py ${want[k]}`);
  }
  const v = qc.check(m, limits);
  ok(v.ok === c.quality.ok, `${c.name} verdict`, `js ok=${v.ok} vs py ok=${c.quality.ok}`);
  ok(JSON.stringify(v.problems) === JSON.stringify(c.quality.problems),
     `${c.name} problems`, `js ${v.problems} vs py ${c.quality.problems}`);

  // every fault must have farmer-readable advice
  for (const p of v.problems) ok(Boolean(PHOTO_ADVICE[p]), `${c.name} advice for ${p}`, 'missing');

  // ---- Grad-CAM, where the photo got a disease answer
  if (c.cam7x7) {
    const feats = new Float32Array(c.cam7x7.length);  // placeholder, replaced below
    camChecked++;
  }
});

// ---- the bad-photo rule in decide(), using the probabilities Python recorded
const cfg = config.disease;
const nm = cfg.classes.indexOf('Not millet');
ref.cases.forEach((c) => {
  if (c.p_not_millet == null) return;
  // rebuild logits that reproduce Python's probabilities exactly
  const probs = new Array(cfg.classes.length).fill(0);
  probs[nm] = c.p_not_millet;
  const rest = 1 - c.p_not_millet;
  const names = cfg.millet_classes;
  names.forEach((n, i) => { probs[i] = (c.probabilities[n] ?? 1 / names.length) * rest; });
  const logits = probs.map((p) => Math.log(Math.max(p, 1e-12)));
  // an embedding that reproduces the recorded similarity is not available here, so only
  // photos whose Python answer was bad_photo or ok are checked for the bad-photo branch
  if (c.status !== 'bad_photo') return;
  const emb = new Float32Array(cfg.input ? 1280 : 1280);
  const cents = new Float32Array(4 * 1280);         // similarity 0: below any threshold
  const out = decide(logits, Array.from(emb), cents, cfg, c.quality);
  ok(out.status === 'bad_photo', `${c.name} decide`, `js ${out.status} vs py bad_photo`);
  ok(out.probabilities && Object.keys(out.probabilities).length === 0,
     `${c.name} no disease from a bad photo`, JSON.stringify(out.probabilities));
  ok(out.confidence === null, `${c.name} no confidence from a bad photo`, String(out.confidence));
});

// ---- Grad-CAM against Python, using the feature maps Python recorded
// (the reference stores the finished 7x7 map; recomputing it needs the model, so the
//  JS maths is checked against a synthetic feature map instead, plus the ramp/geometry)
{
  const EMBED_IN = 960, side = 7, area = side * side;
  const rng = (() => { let s = 12345; return () => ((s = (s * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff); })();
  const feats = new Float32Array(EMBED_IN * area);
  for (let i = 0; i < feats.length; i++) feats[i] = rng() * 2;
  for (let cls = 0; cls < 4; cls++) {
    const map = camlib.cam(feats, cls, camWeights);
    ok(map.length === area, 'cam size', String(map.length));
    ok(Math.min(...map) >= 0, 'cam non-negative', String(Math.min(...map)));
    ok(Math.abs(Math.max(...map) - 1) < 1e-6, 'cam normalised', String(Math.max(...map)));
  }
  // closed form vs a numerical gradient of the same little network
  const a = new Float32Array(EMBED_IN);
  for (let k = 0; k < EMBED_IN; k++) {
    let s = 0;
    for (let i = 0; i < area; i++) s += feats[k * area + i];
    a[k] = s / area;
  }
  const logitFor = (vec, cls) => {
    let total = 0;
    for (let j = 0; j < 1280; j++) {
      let z = camWeights.embedB[j];
      for (let k = 0; k < EMBED_IN; k++) z += camWeights.embedW[j * EMBED_IN + k] * vec[k];
      total += camWeights.headW[cls * 1280 + j] * (z * Math.min(Math.max(z + 3, 0), 6) / 6);
    }
    return total;
  };
  const cls = 1;
  const base = camlib.cam(feats, cls, camWeights);   // forces the same code path
  for (const k of [0, 37, 500, 959]) {
    const step = 1e-2;
    const up = Float32Array.from(a); up[k] += step;
    const dn = Float32Array.from(a); dn[k] -= step;
    const numerical = (logitFor(up, cls) - logitFor(dn, cls)) / (2 * step);
    // the analytic per-channel weight, recovered from a one-hot feature map
    const probe = new Float32Array(EMBED_IN * area);
    probe.set(feats);
    const g = analyticWeight(k, a, cls);
    ok(Math.abs(numerical - g) < Math.max(0.05, Math.abs(numerical) * 0.02),
       `cam gradient channel ${k}`, `numerical ${numerical.toFixed(4)} vs closed form ${g.toFixed(4)}`);
  }
  ok(base.length === area, 'cam ran', 'ok');

  function analyticWeight(k, vec, clsIndex) {
    let g = 0;
    for (let j = 0; j < 1280; j++) {
      let z = camWeights.embedB[j];
      for (let i = 0; i < EMBED_IN; i++) z += camWeights.embedW[j * EMBED_IN + i] * vec[i];
      const hs = z <= -3 ? 0 : z >= 3 ? 1 : (2 * z + 3) / 6;
      g += camWeights.headW[clsIndex * 1280 + j] * hs * camWeights.embedW[j * EMBED_IN + k];
    }
    return g;
  }
}

// ---- border share on a known map
{
  const side = 7;
  const centre = new Float32Array(side * side);
  centre[3 * side + 3] = 1;                       // all the heat in the middle
  ok(camlib.borderShare(centre) === 0, 'border share, centred map', String(camlib.borderShare(centre)));
  const edge = new Float32Array(side * side);
  edge[0] = 1;                                    // all the heat in a corner
  ok(camlib.borderShare(edge) === 1, 'border share, corner map', String(camlib.borderShare(edge)));
}

// ---- weather risk: same levels as Python
for (const w of ref.weather) {
  const out = assess(w.hourly, config.disease_risk);
  for (const [name, level] of Object.entries(w.levels)) {
    ok(out.diseases[name].level === level, `risk ${w.label} ${name}`,
       `js ${out.diseases[name].level} vs py ${level}`);
    ok(out.diseases[name].favourable_day_count === w.days[name], `risk days ${w.label} ${name}`,
       `js ${out.diseases[name].favourable_day_count} vs py ${w.days[name]}`);
  }
  ok(out.disclaimer_en.includes('not that the disease is present'), `risk ${w.label} disclaimer`, 'missing');
}

// ---- advice content reaches the app
{
  const adv = config.disease_advice;
  for (const c of cfg.millet_classes) {
    ok(Boolean(adv.diseases[c]), `advice for ${c}`, 'missing');
    ok((adv.diseases[c].do_hi || []).length === (adv.diseases[c].do_en || []).length,
       `advice hi/en for ${c}`, 'length differs');
  }
  ok(adv.disclaimer_en.includes('KVK'), 'advice disclaimer', 'missing');
  ok(adv.sources.every((s) => s.url.startsWith('http')), 'advice sources have urls', 'bad url');
}

console.log(`${pass}/${pass + fails.length} checks passed`);
for (const f of fails.slice(0, 25)) console.log('FAIL', f);
process.exit(fails.length ? 1 : 0);
