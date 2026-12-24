// Grad-CAM on the phone: which part of the leaf decided the answer.
// Port of pilot/module_06_pearl_millet_disease/src/heatmap.py.
//
// The network global-average-pools before the head, so the gradient of a logit with
// respect to the feature map is the same at every spatial position and can be written
// in closed form (see heatmap.py for the derivation). No autograd on the phone:
//
//   g_k  = sum_j head.W[c, j] * hardswish'(z_j) * embed.W[j, k]
//   CAM  = relu( sum_k g_k * F[k, :, :] )
//
// embed.W (1280x960), embed.b (1280) and head.W (5x1280) are shipped as one little
// float32 file, models/cam_weights.f32, written by scripts/build_assets.py.

const EMBED_IN = 960, EMBED_OUT = 1280, CLASSES = 5;

export function parseWeights(buf) {
  const f = new Float32Array(buf);
  let o = 0;
  const embedW = f.subarray(o, o += EMBED_OUT * EMBED_IN);
  const embedB = f.subarray(o, o += EMBED_OUT);
  const headW = f.subarray(o, o += CLASSES * EMBED_OUT);
  if (o !== f.length) throw new Error('cam_weights.f32 has an unexpected size');
  return { embedW, embedB, headW };
}

const hardswishGrad = (z) => (z <= -3 ? 0 : z >= 3 ? 1 : (2 * z + 3) / 6);

// features: Float32Array (960*7*7), channel-major. Returns a 7x7 map in 0..1.
export function cam(features, classIndex, w, side = 7) {
  const area = side * side;
  const a = new Float32Array(EMBED_IN);
  for (let k = 0; k < EMBED_IN; k++) {
    let s = 0;
    for (let i = 0; i < area; i++) s += features[k * area + i];
    a[k] = s / area;
  }
  // z = embedW @ a + embedB, then the hardswish derivative, scaled by the head row
  const scale = new Float32Array(EMBED_OUT);
  for (let j = 0; j < EMBED_OUT; j++) {
    let z = w.embedB[j];
    const row = j * EMBED_IN;
    for (let k = 0; k < EMBED_IN; k++) z += w.embedW[row + k] * a[k];
    scale[j] = w.headW[classIndex * EMBED_OUT + j] * hardswishGrad(z);
  }
  // g = scale @ embedW
  const g = new Float32Array(EMBED_IN);
  for (let j = 0; j < EMBED_OUT; j++) {
    const s = scale[j];
    if (s === 0) continue;
    const row = j * EMBED_IN;
    for (let k = 0; k < EMBED_IN; k++) g[k] += s * w.embedW[row + k];
  }
  const map = new Float32Array(area);
  for (let k = 0; k < EMBED_IN; k++) {
    const gk = g[k];
    if (gk === 0) continue;
    const base = k * area;
    for (let i = 0; i < area; i++) map[i] += gk * features[base + i];
  }
  let hi = 0;
  for (let i = 0; i < area; i++) {
    if (map[i] < 0) map[i] = 0;
    if (map[i] > hi) hi = map[i];
  }
  if (hi > 0) for (let i = 0; i < area; i++) map[i] /= hi;
  return map;
}

// Share of the heat in the outer ring (the outer eighth on each side).
export function borderShare(map, side = 7) {
  const b = Math.max(1, Math.floor(side / 8));
  let total = 0, edge = 0;
  for (let y = 0; y < side; y++) {
    for (let x = 0; x < side; x++) {
      const v = map[y * side + x];
      total += v;
      if (y < b || y >= side - b || x < b || x >= side - b) edge += v;
    }
  }
  return total > 0 ? edge / total : 0;
}

// Draw the photo with the heatmap over it, into a canvas. Returns a data URL.
// bilinear upsample + the same colour ramp as heatmap.py::colourise.
export function overlayDataUrl(rgb, w, h, stride, map, side = 7, out = 448) {
  const canvas = document.createElement('canvas');
  canvas.width = out;
  canvas.height = out;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(out, out);
  const stops = [[0, 0, 140], [0, 160, 190], [240, 220, 60], [220, 40, 20]];
  for (let y = 0; y < out; y++) {
    for (let x = 0; x < out; x++) {
      const m = sample(map, side, (x + 0.5) * side / out - 0.5, (y + 0.5) * side / out - 0.5);
      const [hr, hg, hb] = ramp(stops, m);
      // nearest pixel of the source photo
      const sx = Math.min(w - 1, Math.floor(x * w / out));
      const sy = Math.min(h - 1, Math.floor(y * h / out));
      const si = (sy * w + sx) * stride;
      const a = 0.45 * m;
      const di = (y * out + x) * 4;
      img.data[di] = rgb[si] * (1 - a) + hr * a;
      img.data[di + 1] = rgb[si + 1] * (1 - a) + hg * a;
      img.data[di + 2] = rgb[si + 2] * (1 - a) + hb * a;
      img.data[di + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL('image/png');
}

function sample(map, side, fx, fy) {
  const x0 = Math.floor(fx), y0 = Math.floor(fy);
  const tx = fx - x0, ty = fy - y0;
  const at = (x, y) => map[Math.min(side - 1, Math.max(0, y)) * side + Math.min(side - 1, Math.max(0, x))];
  const a = at(x0, y0) * (1 - tx) + at(x0 + 1, y0) * tx;
  const b = at(x0, y0 + 1) * (1 - tx) + at(x0 + 1, y0 + 1) * tx;
  return a * (1 - ty) + b * ty;
}

function ramp(stops, t) {
  const n = stops.length - 1;
  const pos = Math.min(n - 1e-9, Math.max(0, t) * n);
  const i = Math.floor(pos);
  const f = pos - i;
  return [0, 1, 2].map((c) => stops[i][c] + (stops[i + 1][c] - stops[i][c]) * f);
}
