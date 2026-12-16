// Compares the app's disease engine (www/js/engine/disease.js + onnxruntime-web) with Python infer.py.
import * as ort from 'onnxruntime-web';
import { readFileSync } from 'node:fs';
import { toTensorData, decide } from '../www/js/engine/disease.js';
ort.env.wasm.numThreads = 1;
const P = new URL('../../module_06_pearl_millet_disease/artifacts/', import.meta.url).pathname;
const cfg = JSON.parse(readFileSync(P + 'disease_v2.json'));
const cb = readFileSync(new URL('./centroids.f32', import.meta.url));
const cent = new Float32Array(Uint8Array.from(cb).buffer);
const ref = JSON.parse(readFileSync(new URL('./disease_ref.json', import.meta.url)));
const pix = readFileSync(new URL('./disease_pixels.bin', import.meta.url));
const s = await ort.InferenceSession.create(readFileSync(P + 'disease_v2.onnx'));
console.log('inputs', s.inputNames, 'outputs', s.outputNames);
let agree = 0, statusAgree = 0, worstLogit = 0; const diffs = [];
for (const r of ref) {
  const rgb = pix.subarray(r.offset, r.offset + r.w * r.h * 3);
  const x = toTensorData(rgb, r.w, r.h, cfg);
  const o = await s.run({ image: new ort.Tensor('float32', x, [1, 3, 224, 224]) });
  const [lo, em] = s.outputNames.map((n) => Array.from(o[n].data));
  const d = decide(lo, em, cent, cfg);
  const wl = Math.max(...lo.map((v, i) => Math.abs(v - r.logits[i])));
  worstLogit = Math.max(worstLogit, wl);
  if (d.disease === r.disease) agree++; else diffs.push({ img: r.path, python: r.disease, app: d.disease, py_sim: r.sim, app_sim: d.millet_similarity, py_pnot: r.p_not, app_pnot: d.p_not_millet, logit_diff: +wl.toFixed(4) });
  if (d.status === r.status) statusAgree++;
}
console.log(`decision agreement ${agree}/${ref.length}, status agreement ${statusAgree}/${ref.length}, worst logit diff ${worstLogit.toExponential(2)}`);
if (diffs.length) console.log(diffs);
