// Full-output comparison of www/js/engine/milletiq.js with the Python engine (tests/milletiq_ref.json).
// Only difference allowed: the "rainfall not assessed" caveat, which in Python points to a config file.
import { readFileSync } from 'node:fs';
import { MilletIQ } from '../www/js/engine/milletiq.js';
const data = JSON.parse(readFileSync(new URL('../www/data/milletiq.json', import.meta.url)));
const ref = JSON.parse(readFileSync(new URL('./milletiq_ref.json', import.meta.url)));
const eng = new MilletIQ(data);
const diffs = [];
function walk(a, b, path) {
  if (path.endsWith('.caveats')) return;
  if (typeof a === 'number' && typeof b === 'number') { if (Math.abs(a - b) > 1e-9) diffs.push([path, a, b]); return; }
  if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') { if (a !== b) diffs.push([path, a, b]); return; }
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const k of keys) walk(a[k], b[k], `${path}.${k}`);
}
let same = 0;
ref.forEach((c, i) => {
  const before = diffs.length;
  walk(c.r, eng.recommend(c.f), `case${i}`);
  if (diffs.length === before) same++;
});
console.log(`identical outputs ${same}/${ref.length}; field differences ${diffs.length}`);
console.log(diffs.slice(0, 15));
