// Module 6 v2: pearl millet leaf disease, on-device.
// Mirrors pilot/module_06_pearl_millet_disease/src/infer.py:
//   RGB -> PIL-style bilinear resize to 224x224 -> /255 -> (x - mean) / std -> CHW float32
//   -> ONNX (logits, embedding) -> softmax -> non-millet gate -> disease or "no millet" / "uncertain".

export const NO_MILLET = 'No pearl millet leaf detected';
export const UNCERTAIN = 'Uncertain (retake photo)';
export const BAD_PHOTO = 'Photo not clear enough';

// What to tell the farmer for each photo fault (same wording as quality.py::MESSAGES).
export const PHOTO_ADVICE = {
  blurred: 'The photo is blurred. Hold the phone still, tap the screen on the leaf to focus, and take it again.',
  dark: 'The photo is too dark. Take it in daylight, or move out of the shadow.',
  bright: 'The photo is too bright. Keep the sun behind you, not behind the leaf.',
  glare: 'Strong glare or reflection on the leaf. Move slightly so the sunlight does not fall straight on it.',
  far: 'The leaf is too small in the photo. Move closer so one leaf fills most of the frame.',
};

const PRECISION_BITS = 32 - 8 - 2;
const ONE = 2 ** PRECISION_BITS;

// Coefficients of PIL's ImagingResample for the BILINEAR (triangle) filter, fixed point as in Resample.c.
function coeffs(inSize, outSize) {
  const scale = inSize / outSize;
  const filterscale = Math.max(scale, 1.0);
  const support = 1.0 * filterscale;
  const ss = 1.0 / filterscale;
  const bounds = new Int32Array(outSize * 2);
  const ksize = Math.ceil(support) * 2 + 1;
  const kk = new Float64Array(outSize * ksize);
  for (let xx = 0; xx < outSize; xx++) {
    const center = (xx + 0.5) * scale;
    let xmin = Math.trunc(center - support + 0.5);
    if (xmin < 0) xmin = 0;
    let xmax = Math.trunc(center + support + 0.5);
    if (xmax > inSize) xmax = inSize;
    xmax -= xmin;
    let ww = 0;
    const k = new Float64Array(xmax);
    for (let x = 0; x < xmax; x++) {
      let t = Math.abs((x + xmin - center + 0.5) * ss);
      const w = t < 1 ? 1 - t : 0;
      k[x] = w;
      ww += w;
    }
    for (let x = 0; x < xmax; x++) {
      const v = ww !== 0 ? k[x] / ww : k[x];
      kk[xx * ksize + x] = v < 0 ? Math.trunc(-0.5 + v * ONE) : Math.trunc(0.5 + v * ONE);
    }
    bounds[xx * 2] = xmin;
    bounds[xx * 2 + 1] = xmax;
  }
  return { bounds, kk, ksize };
}

const clip8 = (ss) => {
  const v = Math.floor(ss / ONE);
  return v < 0 ? 0 : v > 255 ? 255 : v;
};

// rgb: Uint8Array/Uint8ClampedArray of h*w*3 (or *4 with stride 4). Returns Uint8Array outH*outW*3.
export function pilResizeBilinear(rgb, w, h, outW, outH, stride = 3) {
  // horizontal pass
  const H = coeffs(w, outW);
  const tmp = new Uint8Array(h * outW * 3);
  for (let y = 0; y < h; y++) {
    const row = y * w * stride;
    for (let xx = 0; xx < outW; xx++) {
      const xmin = H.bounds[xx * 2], xmax = H.bounds[xx * 2 + 1], base = xx * H.ksize;
      let r = ONE / 2, g = ONE / 2, b = ONE / 2;
      for (let x = 0; x < xmax; x++) {
        const k = H.kk[base + x], p = row + (x + xmin) * stride;
        r += rgb[p] * k; g += rgb[p + 1] * k; b += rgb[p + 2] * k;
      }
      const o = (y * outW + xx) * 3;
      tmp[o] = clip8(r); tmp[o + 1] = clip8(g); tmp[o + 2] = clip8(b);
    }
  }
  // vertical pass
  const V = coeffs(h, outH);
  const out = new Uint8Array(outH * outW * 3);
  for (let yy = 0; yy < outH; yy++) {
    const ymin = V.bounds[yy * 2], ymax = V.bounds[yy * 2 + 1], base = yy * V.ksize;
    for (let xx = 0; xx < outW; xx++) {
      let r = ONE / 2, g = ONE / 2, b = ONE / 2;
      for (let y = 0; y < ymax; y++) {
        const k = V.kk[base + y], p = ((y + ymin) * outW + xx) * 3;
        r += tmp[p] * k; g += tmp[p + 1] * k; b += tmp[p + 2] * k;
      }
      const o = (yy * outW + xx) * 3;
      out[o] = clip8(r); out[o + 1] = clip8(g); out[o + 2] = clip8(b);
    }
  }
  return out;
}

// Resize (skipped when already the right size, as PIL does) and normalise to a CHW float32 tensor.
export function toTensorData(rgb, w, h, cfg, stride = 3) {
  const [outH, outW] = cfg.preprocess.resize;
  let px = rgb, s = stride;
  if (w !== outW || h !== outH) { px = pilResizeBilinear(rgb, w, h, outW, outH, stride); s = 3; }
  const { mean, std } = cfg.preprocess;
  const n = outW * outH;
  const data = new Float32Array(3 * n);
  for (let i = 0; i < n; i++) {
    for (let c = 0; c < 3; c++) {
      data[c * n + i] = (Math.fround(px[i * s + c] / 255) - mean[c]) / std[c];
    }
  }
  return data;
}

const r4 = (x) => Math.round(x * 1e4) / 1e4;

// Same decision rule as infer.py, including the photo-quality step.
export function decide(logits, emb, centroids, cfg, quality = null) {
  const classes = cfg.classes, millet = cfg.millet_classes, gate = cfg.gate;
  const mx = Math.max(...logits);
  const ex = logits.map((z) => Math.exp(z - mx));
  const sum = ex.reduce((a, b) => a + b, 0);
  const p = ex.map((e) => e / sum);
  const nm = classes.indexOf('Not millet');
  const dim = emb.length;
  let sim = -Infinity;
  for (let c = 0; c < centroids.length / dim; c++) {
    let dot = 0;
    for (let j = 0; j < dim; j++) dot += emb[j] * centroids[c * dim + j];
    sim = Math.max(sim, dot);
  }
  const pNot = p[nm];
  const argmax = p.indexOf(Math.max(...p));
  const mpRaw = p.slice(0, nm);
  const mps = mpRaw.reduce((a, b) => a + b, 0);
  const mp = mpRaw.map((v) => v / mps);
  const base = { model_version: cfg.version, p_not_millet: r4(pNot), millet_similarity: r4(sim) };
  if (quality) base.quality = quality;
  // A bad photo is reported as a bad photo, unless the model is very sure this is not a
  // millet leaf at all and the fault is not "far" -- see the note in infer.py.
  if (quality && !quality.ok) {
    const sureNotMillet = pNot >= (gate.override_bad_photo_p_not ?? 0.9);
    if (quality.problems.includes('far') || !sureNotMillet) {
      const advice = quality.problems.map((k) => PHOTO_ADVICE[k]).filter(Boolean);
      return { ...base, disease_id: -3, disease: BAD_PHOTO, status: 'bad_photo', millet_detected: null,
        confidence: null, probabilities: {}, quality: { ...quality, advice },
        message: `This photo is not clear enough to judge. ${advice.join(' ')}` };
    }
  }

  // Fail safe: any non-finite score (corrupt model output or centroid file) means "no millet", never a disease.
  const broken = !Number.isFinite(sim) || !p.every(Number.isFinite);
  if (broken || argmax === nm || pNot >= gate.p_not_millet || sim < gate.min_similarity) {
    const why = sim >= gate.min_similarity
      ? 'the image looks like something other than a pearl millet leaf'
      : 'the image is unlike every pearl millet leaf the model was trained on';
    return { ...base, disease_id: -1, disease: NO_MILLET, status: 'no_millet', millet_detected: false,
      confidence: null, probabilities: {},
      message: `No pearl millet leaf detected: ${why}. No disease is predicted. Upload a clear close-up photo of one pearl millet leaf.` };
  }
  const best = mp.indexOf(Math.max(...mp));
  const probabilities = Object.fromEntries(millet.map((c, i) => [c, r4(mp[i])]));
  if (mp[best] < gate.min_confidence) {
    return { ...base, disease_id: -2, disease: UNCERTAIN, status: 'uncertain', millet_detected: true,
      confidence: r4(mp[best]), probabilities,
      message: 'Pearl millet leaf detected, but the model cannot tell the condition apart confidently. Retake a sharper, well-lit close-up of the affected area.' };
  }
  return { ...base, disease_id: best, disease: millet[best], status: 'ok', millet_detected: true,
    confidence: r4(mp[best]), probabilities, message: `Pearl millet leaf detected: ${millet[best]}.` };
}
