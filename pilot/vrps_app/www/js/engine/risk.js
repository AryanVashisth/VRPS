// Weather-based disease risk, on the phone. Port of
// pilot/module_06_pearl_millet_disease/src/risk.py, same thresholds file
// (artifacts/disease_risk.json, shipped as data/disease_risk.json).
//
// Needs no photo and no model: just the hourly forecast already fetched for the
// farm location. It never says a disease is present, only that the weather suits it.

export function assess(hourly, cfg) {
  const times = hourly.time || [];
  const temp = hourly.temperature_2m || [];
  const rh = hourly.relative_humidity_2m || [];
  const rain = hourly.precipitation || [];
  const n = Math.min(times.length, temp.length, rh.length);
  if (!n) return { available: false, reason: 'no hourly forecast', diseases: {} };

  const names = Object.keys(cfg.diseases);
  const days = new Map();
  for (let i = 0; i < n; i++) {
    const c = temp[i], h = rh[i];
    if (c == null || h == null) continue;
    const t = String(times[i]);
    const day = t.slice(0, 10);
    const hour = t.length >= 13 ? parseInt(t.slice(11, 13), 10) : 12;
    let d = days.get(day);
    if (!d) { d = { rain: 0 }; for (const k of names) d[k] = 0; days.set(day, d); }
    d.rain += rain[i] || 0;
    for (const name of names) {
      const w = cfg.diseases[name].window;
      let ok = h >= w.rh_min && h <= (w.rh_max ?? 100) && c >= w.temp_min && c <= w.temp_max;
      if (ok && w.night_only) ok = hour >= w.night_from_hour || hour <= w.night_to_hour;
      if (ok) d[name] += 1;
    }
  }

  const rule = cfg.rule;
  const diseases = {};
  for (const name of names) {
    const spec = cfg.diseases[name];
    const fav = [...days.entries()]
      .filter(([, d]) => d[name] >= rule.favourable_hours_per_day)
      .map(([day]) => day)
      .sort();
    const level = fav.length >= rule.high_days ? 'high' : fav.length ? 'moderate' : 'low';
    diseases[name] = {
      level,
      favourable_days: fav,
      favourable_day_count: fav.length,
      name_en: spec.name_en,
      name_hi: spec.name_hi,
      condition_en: spec.condition_en,
      condition_hi: spec.condition_hi,
      estimated: Boolean(spec.window.estimated_proxy),
    };
  }
  return {
    available: true,
    days_in_forecast: days.size,
    diseases,
    rule,
    disclaimer_en: cfg.disclaimer_en,
    disclaimer_hi: cfg.disclaimer_hi,
  };
}
