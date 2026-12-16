// Runs the tabular ONNX models with onnxruntime-web (WASM, as in the app) and compares with Python ONNX Runtime.
import * as ort from 'onnxruntime-web';
import { readFileSync } from 'node:fs';
const P = new URL('../../', import.meta.url).pathname;
ort.env.wasm.numThreads = 1;
const ref = JSON.parse(readFileSync(new URL('./ref_tabular.json', import.meta.url)));
const sess = async p => ort.InferenceSession.create(readFileSync(P + p));
const f32 = v => new ort.Tensor('float32', Float32Array.from([v]), [1, 1]);
const str = v => new ort.Tensor('string', [v], [1, 1]);
let worst = 0, bad = 0;
const cmp = (a, b) => { for (let i = 0; i < a.length; i++) worst = Math.max(worst, Math.abs(a[i] - b[i])); };
const m1 = await sess('module_01_soil_fertility/artifacts/soil_fertility_v1.onnx');
for (const r of ref.m1.rows) {
  const x = Float32Array.from(r.x.map(v => v === null ? NaN : v));
  const o = await m1.run({ input: new ort.Tensor('float32', x, [1, 12]) });
  if (Number(o.label.data[0]) !== r.label[0]) bad++; cmp(Array.from(o.probabilities.data), r.probs);
}
console.log('M1 ok, worst diff', worst.toExponential(2), 'label mismatches', bad); worst = 0; bad = 0;
const m2 = await sess('module_02_soil_moisture/artifacts/soil_moisture_4h_v1.onnx');
for (const r of ref.m2.rows) { const o = await m2.run({ input: new ort.Tensor('float32', Float32Array.from(r.x), [1, 9]) }); cmp([o.variable.data[0]], r.y); }
console.log('M2 ok, worst diff', worst.toExponential(2)); worst = 0;
const m4 = await sess('module_04_fertilizer_recommendation/artifacts/model.onnx');
for (const r of ref.m4.rows) {
  const feeds = {}; for (const [k, v] of Object.entries(r.f)) feeds[k] = typeof v === 'string' ? str(v) : f32(v);
  const o = await m4.run(feeds); if (Number(o.label.data[0]) !== r.label[0]) bad++; cmp(Array.from(o.probabilities.data), r.probs);
}
console.log('M4 ok, worst diff', worst.toExponential(2), 'label mismatches', bad); worst = 0; bad = 0;
const m5 = await sess('module_05_crop_yield/artifacts/yield_v2.onnx');
for (const r of ref.m5.rows) {
  const o = await m5.run({ District: str(r.f.District), Crop_Year: f32(r.f.Crop_Year), Area_ha: f32(r.f.Area_ha), Previous_Yield_kg_ha: f32(r.f.Previous_Yield_kg_ha) });
  cmp([o.variable.data[0]], r.y);
}
console.log('M5 ok, worst diff (kg/ha)', worst.toExponential(2));
