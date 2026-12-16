// MILLETIQ (milletiq-up-1.0.0) on-device: a line-by-line port of
// pilot/module_03_crop_recommendation/src/milletiq.py and the parts of src/millet.py it uses.
// Data (built by scripts/build_assets.py): www/data/milletiq.json = { reference, varieties }.
// Checked against the Python engine by tests/milletiq_check.mjs.

export const VERSION = 'milletiq-up-1.0.0';
const NUTRIENTS = ['N', 'P', 'K'];
const NAMES = { N: 'Nitrogen', P: 'Phosphorus', K: 'Potassium' };
const BANDS = [[80, 'highly suitable'], [50, 'suitable'], [20, 'marginal'], [0, 'not suitable']];
const PH_CLASSES = [[3.5, 'ultra acid'], [4.5, 'extremely acid'], [5.1, 'very strongly acid'], [5.6, 'strongly acid'],
  [6.1, 'moderately acid'], [6.6, 'slightly acid'], [7.4, 'neutral'], [7.9, 'slightly alkaline'],
  [8.5, 'moderately alkaline'], [9.1, 'strongly alkaline'], [99, 'very strongly alkaline']];
const LIMITS = { N: [0, 1999], P: [0, 1999], K: [0, 1999], pH: [3.0, 10.0], Temperature: [-20.0, 60.0],
  Humidity: [0.0, 100.0], Seasonal_Rainfall: [0.0, 20000.0] };

// ---- Python-compatible helpers ---------------------------------------------------------------
// round(x, n) exactly as Python does it: decide on the exact decimal value of the double,
// ties (exact halves) to even. toFixed(100) gives that exact expansion for the magnitudes used here.
export function pyRound(x, n = 0) {
  if (!Number.isFinite(x)) return x;
  const neg = x < 0;
  const [ip, fp] = Math.abs(x).toFixed(100).split('.');
  const keep = fp.slice(0, n), rest = fp.slice(n);
  let digits = BigInt(ip + keep);
  const lastOdd = digits % 2n === 1n;
  if (rest[0] > '5' || (rest[0] === '5' && (/[1-9]/.test(rest.slice(1)) || lastOdd))) digits += 1n;
  let str = digits.toString().padStart(n + 1, '0');
  if (n > 0) str = str.slice(0, str.length - n) + '.' + str.slice(str.length - n);
  const v = Number(str);
  return neg ? -v : v;
}
const g = (x) => { // Python format spec ":g"
  if (x === null || x === undefined) return 'None';
  const s = Number(Number(x).toPrecision(6));
  return Object.is(s, -0) ? '-0' : String(s);
};
const repr = (x) => (Number.isInteger(x) ? `${x}.0` : String(x)); // Python float repr
const pct0 = (x) => `${Math.round(x * 100)}%`;

function num(v) {
  if (v === null || v === undefined || (typeof v === 'string' && !v.trim())) return null;
  if (typeof v === 'boolean') return v ? 1 : 0;
  const x = typeof v === 'number' ? v : Number(String(v).trim());
  return Number.isNaN(x) ? null : x;
}

function flag(v) {
  if (v === null || v === undefined || (typeof v === 'string' && !v.trim())) return null;
  if (typeof v === 'boolean') return v;
  const s = String(v).trim().toLowerCase();
  if (['1', 'true', 'yes', 'irrigated'].includes(s)) return true;
  if (['0', 'false', 'no', 'rainfed'].includes(s)) return false;
  return null;
}

export const band = (score) => BANDS.find(([lo]) => score >= lo)[1];
const phClass = (ph) => PH_CLASSES.find(([hi]) => ph < hi)[1];

function factorScore(value, absMin, optMin, optMax, absMax) {
  if (optMin <= value && value <= optMax) return 1.0;
  if (value < optMin) return (value <= absMin || optMin === absMin) ? 0.0 : (value - absMin) / (optMin - absMin);
  return (value >= absMax || absMax === optMax) ? 0.0 : (absMax - value) / (absMax - optMax);
}

function factor(label, value, v, key, unit) {
  const amin = v[`${key}_abs_min`], omin = v[`${key}_opt_min`], omax = v[`${key}_opt_max`], amax = v[`${key}_abs_max`];
  const s = factorScore(value, amin, omin, omax, amax);
  const rng = `${g(omin)}-${g(omax)}${unit}`;
  let status, text;
  if (s === 1) { status = 'optimal'; text = `${label} ${g(value)}${unit} is within the optimum ${rng}`; }
  else if (s === 0) { status = 'outside limits'; text = `${label} ${g(value)}${unit} is outside the tolerable range ${g(amin)}-${g(amax)}${unit}`; }
  else {
    const side = value < omin ? 'below' : 'above';
    status = `${side} optimum`; text = `${label} ${g(value)}${unit} is ${side} the optimum ${rng} (${pyRound(100 * s)}%)`;
  }
  return { label, value, score: pyRound(s, 3), status, text, optimum: [omin, omax], absolute: [amin, amax],
    source: v[`${key}_source`] };
}

function validate(f) {
  const vals = {};
  for (const k of Object.keys(LIMITS)) vals[k] = num(f[k]);
  const problems = [];
  for (const k of ['N', 'P', 'K', 'pH', 'Temperature']) if (vals[k] === null) problems.push(`${k} is missing or not a number`);
  for (const [k, [lo, hi]] of Object.entries(LIMITS)) {
    const v = vals[k];
    if (v !== null && !(lo <= v && v <= hi)) problems.push(`${k}=${g(v)} is outside the physical range ${g(lo)}-${g(hi)}`);
  }
  if (['N', 'P', 'K'].every((k) => vals[k] === 0)) {
    problems.push('N, P and K are all 0: the probe is not reading soil (not a valid soil observation)');
  }
  return [vals, problems];
}

function soilAnalysis(vals, soilType) {
  const ph = vals.pH, notes = [];
  if (ph < 5.5) notes.push('Acidic soil: pearl millet and foxtail millet are sensitive to acidity (IIMR). Liming may be needed.');
  else if (ph > 7.8) notes.push('Alkaline soil: finger, proso and little millet tolerate some alkalinity (IIMR).');
  return { ph, ph_class: phClass(ph), soil_type: soilType || null, notes };
}

const similarity = (d, tol) => (d <= tol ? 1.0 - 0.5 * d / tol : 0.5 * tol / d);

// ---- engine ------------------------------------------------------------------------------------
export class MilletIQ {
  constructor(data) {
    this.ref = data.reference;
    this.varieties = Object.fromEntries(data.varieties.map((v) => [v.variety, v]));
    const u = this.ref.units;
    this.fArea = u.kg_ha_per_mg_kg; this.fP = u.p2o5_to_p; this.fK = u.k2o_to_k;
    this.mode = this.ref.matching.comparison_mode || 'direct';
    if (!['direct', 'converted'].includes(this.mode)) throw new Error(`bad comparison_mode ${this.mode}`);
    this.profiles = this.ref.profiles.filter((p) => p.verification === 'verified').map((p) => this.prepare(p));
    this.unverified = this.ref.not_verified.filter((x) => x.variety);
  }

  prepare(p) {
    const dose = { N: p.N, P: p.P2O5, K: p.K2O };
    const target = {};
    if (this.mode === 'direct') for (const n of NUTRIENTS) target[n] = dose[n] ? Number(dose[n]) : null;
    else {
      const conv = { N: 1.0, P: this.fP, K: this.fK };
      for (const n of NUTRIENTS) target[n] = dose[n] ? pyRound(dose[n] * conv[n] / this.fArea, 2) : null;
    }
    return { ...p, dose, target_mg_kg: target };
  }

  category(d) {
    const m = this.ref.matching, tol = m.tolerance;
    for (const c of m.categories) if (d <= c.max_difference * tol / 10) return c.label;
    return m.beyond_tolerance_label;
  }

  matchProfile(reading, prof) {
    const tol = this.ref.matching.tolerance, w = this.ref.weights;
    const per = {}; let numr = 0, den = 0;
    for (const n of NUTRIENTS) {
      const t = prof.target_mg_kg[n];
      if (t === null) {
        per[n] = { compared: false, reading: reading[n], reference_kg_ha: 0,
          note: `no target: this Uttar Pradesh schedule prescribes 0 kg/ha ${n === 'K' ? 'K2O' : (n === 'P' ? 'P2O5' : 'N')}; not a soil requirement, so the reading is not penalised` };
        continue;
      }
      const d = Math.abs(reading[n] - t), s = similarity(d, tol);
      per[n] = { compared: true, reading: reading[n], reference_mg_kg: t, reference_kg_ha: prof.dose[n],
        interval: [pyRound(Math.max(0, t - tol), 2), pyRound(t + tol, 2)], difference: pyRound(d, 2),
        similarity: pyRound(s, 3), category: this.category(d) };
      numr += w[n] * s; den += w[n];
    }
    const npk = den ? numr / den : 0;
    return { npk_similarity: pyRound(100 * npk, 1), nutrients: per, compared: NUTRIENTS.filter((n) => per[n].compared) };
  }

  environment(vals, v, rain, irrigated) {
    const f = { temperature: factor('Temperature', vals.Temperature, v, 'temp', ' °C'),
      ph: factor('Soil pH', vals.pH, v, 'ph', '') };
    if (rain !== null) {
      const r = factor('Seasonal rainfall', rain, v, 'rain', ' mm');
      if (irrigated && rain < v.rain_opt_min) {
        Object.assign(r, { score: 1.0, status: 'met by irrigation',
          text: `Seasonal rainfall ${g(rain)} mm is below the optimum ${g(v.rain_opt_min)}-${g(v.rain_opt_max)} mm, met by irrigation` });
      }
      f.rainfall = r;
    }
    const fs = Object.values(f);
    const minScore = Math.min(...fs.map((x) => x.score));
    const score = pyRound(100 * minScore);
    const limiting = fs.reduce((a, b) => (b.score < a.score ? b : a));
    return { cultivation_suitability: score, band: band(score), factors: f, limiting: score < 100 ? limiting.label : null };
  }

  static optimumOffset(vals, v, rain) {
    const parts = [['temp', vals.Temperature], ['ph', vals.pH]].concat(rain !== null ? [['rain', rain]] : []);
    const out = parts.map(([key, x]) => {
      const lo = v[`${key}_opt_min`], hi = v[`${key}_opt_max`];
      const half = (hi - lo) / 2 || 1.0;
      return Math.abs(x - (lo + hi) / 2) / half;
    });
    return pyRound(out.reduce((a, b) => a + b, 0) / out.length, 3);
  }

  recommend(features, opts = {}) {
    const feats = { ...features };
    let seasonalRainfall = opts.seasonal_rainfall ?? null;
    if (seasonalRainfall === null) seasonalRainfall = num(feats.Seasonal_Rainfall);
    feats.Seasonal_Rainfall = seasonalRainfall;
    let irrigated = opts.irrigated ?? null;
    if (irrigated === null) irrigated = flag(feats.Irrigated);
    const soilType = opts.soil_type
      || (feats.Soil_Type !== null && feats.Soil_Type !== undefined && feats.Soil_Type !== '' ? String(feats.Soil_Type).trim() : null)
      || null;

    const [vals, problems] = validate(feats);
    if (problems.length) {
      return { ok: false, version: VERSION, status: 'invalid_input', problems,
        message: 'No millet recommendation: ' + problems.join('; ') };
    }
    const reading = { N: vals.N, P: vals.P, K: vals.K };
    const rain = vals.Seasonal_Rainfall;
    const w = this.ref.weights, wNpk = w.N + w.P + w.K, wEnv = w.environment;

    const cands = [];
    for (const prof of this.profiles) {
      if (irrigated === true && prof.condition === 'rainfed') continue;
      if (irrigated === false && prof.condition === 'irrigated') continue;
      const v = this.varieties[prof.variety];
      const m = this.matchProfile(reading, prof);
      const env = this.environment(vals, v, rain, irrigated);
      env.optimum_offset = MilletIQ.optimumOffset(vals, v, rain);
      const score = (wNpk * m.npk_similarity + wEnv * env.cultivation_suitability) / (wNpk + wEnv);
      cands.push({ variety: prof.variety, name: prof.name, profile: prof.id, condition: prof.condition,
        match_score: pyRound(score, 1), npk_similarity: m.npk_similarity, nutrients: m.nutrients, compared: m.compared,
        cultivation_suitability: env.cultivation_suitability, cultivation_band: env.band, environment: env,
        reference: this.refView(prof) });
    }
    const cmp = (...keys) => (a, b) => { for (const k of keys) { const x = k(a), y = k(b); if (x < y) return -1; if (x > y) return 1; } return 0; };
    const best = new Map();
    for (const c of [...cands].sort(cmp((c) => -c.match_score, (c) => -c.compared.length, (c) => -c.npk_similarity, (c) => c.profile))) {
      if (!best.has(c.variety)) best.set(c.variety, { ...c, other_profiles: [] });
      const b = best.get(c.variety);
      if (b.profile !== c.profile) b.other_profiles.push({ profile: c.profile, condition: c.condition, match_score: c.match_score });
    }
    const ranked = [...best.values()].sort(cmp((c) => -c.match_score, (c) => -c.npk_similarity,
      (c) => -c.cultivation_suitability, (c) => c.environment.optimum_offset,
      (c) => (c.reference.conflict_note ? 1 : 0), (c) => c.variety));
    const tol = this.ref.matching.tolerance;
    for (let r = 0; r < ranked.length; r++) {
      for (let i = 0; i < ranked.length - 1; i++) {
        const a = ranked[i], b = ranked[i + 1];
        if (this.moreEvidence(b, a, tol)) {
          ranked[i] = b; ranked[i + 1] = a;
          const extra = b.compared.filter((n) => !a.compared.includes(n));
          b.tie_break = `ranked above ${a.name}: equally close on ${a.compared.join(', ')}, and its ${extra.map((n) => NAMES[n]).join(', ')} target is also met within ±${g(tol)}`;
        }
      }
    }
    ranked.forEach((c, i) => { c.rank = i + 1; });

    const unverified = this.unverified.map((info) => {
      const v = this.varieties[info.variety];
      const env = v ? this.environment(vals, v, rain, irrigated) : null;
      return { variety: info.variety, name: info.name, status: info.verification, finding: info.finding,
        cultivation_suitability: env ? env.cultivation_suitability : null, cultivation_band: env ? env.band : null };
    });

    const top = ranked[0] || null;
    const weak = top === null || top.match_score < this.ref.matching.weak_match_below;
    const caveats = [this.ref.units.status_note];
    if (rain === null) {
      caveats.push('Rainfall not assessed: no seasonal rainfall given. Enter the season\'s expected rainfall (mm) to include it.');
    }
    caveats.push('Humidity is recorded but not scored: the IIMR/UP sources give no numeric humidity requirement for the verified varieties.');
    if (top && top.cultivation_suitability < 20) {
      caveats.push(`Current conditions are not suitable for growing ${top.name} (${top.environment.limiting} limits it), even though its NPK reference matches.`);
    }
    let message = top ? `Closest Uttar Pradesh NPK reference: ${top.name} (${top.condition})` : 'No verified Uttar Pradesh reference available';
    if (weak && top) message += ' - weak match: the reading is far from every verified reference';

    const short = (c) => ({ variety: c.variety, name: c.name, condition: c.condition, match_score: c.match_score,
      npk_similarity: c.npk_similarity, cultivation_suitability: c.cultivation_suitability, reference: c.reference.dose_kg_ha });
    return {
      ok: true, version: VERSION, region: this.ref.region, status: weak ? 'weak_match' : 'recommended', message,
      recommended: top ? top.variety : null, recommended_name: top ? top.name : null,
      match_score: top ? top.match_score : null, npk_similarity: top ? top.npk_similarity : null,
      cultivation_suitability: top ? top.cultivation_suitability : null,
      top3: ranked.slice(0, 3).map((c, i) => ({ ...short(c),
        equal_npk_to_best: Boolean(i && top && Math.abs(c.npk_similarity - top.npk_similarity) < 0.05) })),
      ranking: ranked, unverified,
      sensor: { ...reading, unit: this.ref.units.sensor, p_form: this.ref.units.sensor_p_form, k_form: this.ref.units.sensor_k_form },
      tolerance: { value: this.ref.matching.tolerance, unit: this.ref.matching.tolerance_unit,
        categories: this.ref.matching.categories },
      weights: w,
      units: { compatible: this.ref.units.compatible, status: this.ref.units.status, mode: this.mode,
        conversion: this.mode === 'direct' ? 'none: reference numbers compared as mg/kg, as written'
          : `kg/ha converted to mg/kg: N = N / ${g(this.fArea)}; P = P2O5 x ${g(this.fP)} / ${g(this.fArea)}; K = K2O x ${g(this.fK)} / ${g(this.fArea)}`,
        note: this.ref.units.status_note },
      inputs: { N: reading.N, P: reading.P, K: reading.K, pH: vals.pH, Temperature: vals.Temperature, Humidity: vals.Humidity,
        Seasonal_Rainfall: rain, Soil_Type: soilType, Irrigated: irrigated },
      factors_assessed: ['temperature', 'soil pH'].concat(rain !== null ? ['seasonal rainfall'] : []),
      soil_analysis: soilAnalysis(vals, soilType),
      explanation: top ? this.explain(top, ranked) : [],
      caveats,
      sources: this.ref.sources,
      method: `MILLETIQ reference matching: NPK similarity to verified Uttar Pradesh fertilizer doses (N ${pct0(w.N)}, P ${pct0(w.P)}, K ${pct0(w.K)}) + environment ${pct0(wEnv)} (FAO EcoCrop)`,
    };
  }

  moreEvidence(b, a, tol) {
    const shared = a.compared, extra = b.compared.filter((n) => !a.compared.includes(n));
    if (!extra.length || !shared.every((n) => b.compared.includes(n))) return false;
    const w = this.ref.weights;
    const sim = (c) => shared.reduce((s, n) => s + w[n] * c.nutrients[n].similarity, 0) / shared.reduce((s, n) => s + w[n], 0);
    return sim(b) >= sim(a) - 1e-9 && extra.every((n) => b.nutrients[n].difference <= tol);
  }

  refView(prof) {
    const src = this.ref.sources[prof.source];
    const i = src.indexOf('. http');
    return { dose_kg_ha: `${prof.N}:${prof.P2O5}:${prof.K2O}`, unit: 'N:P2O5:K2O kg/ha',
      dose_equivalent_mg_kg: prof.target_mg_kg, condition: prof.condition,
      source: i >= 0 ? src.slice(0, i) : src, source_key: prof.source, url: i >= 0 ? 'http' + src.slice(i + 6) : null,
      location: prof.location_in_source, verification: prof.verification, conflict_note: prof.conflict_note ?? null };
  }

  explain(top, ranked) {
    const lines = [`${top.name} has the closest verified Uttar Pradesh NPK reference (${top.reference.dose_kg_ha} N:P2O5:K2O${this.mode === 'direct' ? ', compared as mg/kg' : ' kg/ha'}, ${top.condition}; ${top.reference.source_key}). Match score ${repr(top.match_score)} = 90% NPK similarity (${repr(top.npk_similarity)}) + 10% environment (${top.cultivation_suitability}).`];
    for (const n of NUTRIENTS) {
      const x = top.nutrients[n];
      if (x.compared) {
        const how = this.mode === 'direct' ? 'published value, compared as mg/kg' : `${x.reference_kg_ha} kg/ha converted to mg/kg`;
        lines.push(`${NAMES[n]}: reading ${g(x.reading)} mg/kg vs reference ${g(x.reference_mg_kg)} mg/kg (${how}); difference ${g(x.difference)} -> ${x.category}.`);
      } else lines.push(`${NAMES[n]}: reading ${g(x.reading)} mg/kg; ${x.note}.`);
    }
    if (top.tie_break) lines.push('Tie-break: ' + top.tie_break + '.');
    const same = ranked.slice(1).filter((c) => c.npk_similarity === top.npk_similarity);
    if (same.length) {
      lines.push(`Same NPK similarity as ${same.map((c) => c.name).join(', ')} (identical Uttar Pradesh doses); the environmental part decided the order.`);
      const tied = same.filter((c) => c.cultivation_suitability === top.cultivation_suitability);
      if (tied.length) {
        lines.push(`Equally suitable as ${tied.map((c) => c.name).join(', ')}; ${top.name} ranks first because the current temperature and pH are nearer the middle of its optimum ranges (offset ${g(top.environment.optimum_offset)} vs ${tied.map((c) => g(c.environment.optimum_offset)).join(', ')}; 0 = centre).`);
      }
    }
    const env = top.environment;
    lines.push(`Environment: cultivation suitability ${env.cultivation_suitability}% (${env.band})` + (env.limiting ? `, limited by ${env.limiting}.` : '.'));
    return lines;
  }
}
