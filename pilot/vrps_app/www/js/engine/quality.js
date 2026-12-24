// Photo quality check, on-device. Port of
// pilot/module_06_pearl_millet_disease/src/quality.py -- same four measurements,
// computed on the same 224x224 pixels the model sees, so the app and the Python
// module give the same verdict for the same photo (tests/quality_check.mjs).
//
// Limits come from artifacts/quality.json, shipped as models/quality.json.

export const PROBLEMS = ['blurred', 'dark', 'bright', 'glare', 'far'];

// rgb: Uint8ClampedArray/Uint8Array of the RESIZED 224x224 image, stride 3 or 4.
export function measure(rgb, w, h, stride = 3) {
  const n = w * h;
  const grey = new Float32Array(n);
  let sum = 0, clipped = 0, plant = 0;
  for (let i = 0; i < n; i++) {
    const r = rgb[i * stride], g = rgb[i * stride + 1], b = rgb[i * stride + 2];
    const y = 0.299 * r + 0.587 * g + 0.114 * b;
    grey[i] = y;
    sum += y;
    if (r >= 250 || g >= 250 || b >= 250) clipped++;

    // same hue / value / saturation test as quality.py::_leaf_share.
    // NumPy keeps every one of these in float32, so Math.fround is applied at each
    // step: without it a few pixels per photo land on the other side of a threshold.
    const f = Math.fround;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    const v = f(mx / 255);
    const s = mx > 0 ? f(f(mx - mn) / Math.max(mx, f(1e-6))) : 0;
    const d = Math.max(f(mx - mn), f(1e-6));
    let hue;
    if (mx === r) hue = mod6(f(f(g - b) / d));
    else if (mx === g) hue = f(f(f(b - r) / d) + 2);
    else hue = f(f(f(r - g) / d) + 4);
    hue = f(hue * 60);
    if (hue >= 20 && hue <= 180 && v > 0.15 && s > 0.12) plant++;
  }

  // variance of the 4-neighbour Laplacian over the interior, as in quality.py
  let lsum = 0, lsq = 0, count = 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      const lap = -4 * grey[i] + grey[i - w] + grey[i + w] + grey[i - 1] + grey[i + 1];
      lsum += lap;
      lsq += lap * lap;
      count++;
    }
  }
  const mean = lsum / count;
  return {
    sharpness: round2(lsq / count - mean * mean),
    brightness: round2(sum / n),
    clipping: round4(clipped / n),
    leaf_share: round4(plant / n),
  };
}

// Python's % on floats: the result takes the sign of the divisor (always 0..6 here).
function mod6(x) {
  const r = Math.fround(x % 6);
  return r < 0 ? Math.fround(r + 6) : r;
}

const round2 = (x) => Math.round(x * 100) / 100;
const round4 = (x) => Math.round(x * 1e4) / 1e4;

export function check(m, limits) {
  const problems = [];
  if (m.sharpness < limits.min_sharpness) problems.push('blurred');
  if (m.brightness < limits.min_brightness) problems.push('dark');
  else if (m.brightness > limits.max_brightness) problems.push('bright');
  if (m.clipping > limits.max_clipping) problems.push('glare');
  if (m.leaf_share < limits.min_leaf_share) problems.push('far');
  return { ok: problems.length === 0, problems, measurements: m, limits };
}
