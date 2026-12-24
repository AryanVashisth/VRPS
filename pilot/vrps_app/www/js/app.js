// VRPS Field: farmer screens and navigation. All text is inserted with textContent (never innerHTML),
// so no input, file name or API reply can inject markup or script. All words come from i18n.js.
import * as rt from './runtime.js';
import * as wx from './weather.js';
import { t, label, lang, setLang, chosen, locale } from './i18n.js';
import { icon } from './icons.js';

const VERSION = '1.1.0';
const $view = document.getElementById('view');
const $bar = document.getElementById('bar');
const $title = document.getElementById('title');
const $sub = document.getElementById('subtitle');
const $back = document.getElementById('back');
const $net = document.getElementById('net');
const $lang = document.getElementById('lang');
const $tabs = document.getElementById('tabs');
const reduceMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

// ---- tiny DOM helpers ----------------------------------------------------------------------
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid !== null && kid !== undefined && kid !== false) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const fmt = (x, d = 1) => (x === null || x === undefined || Number.isNaN(Number(x)) ? '-'
  : Number(x).toLocaleString('en-IN', { maximumFractionDigits: d }));
const pct = (x) => (x === null || x === undefined ? '-' : `${Math.round(x * 100)}%`);
const disc = (name, size = 34) => h('span', { class: 'disc' }, icon(name, { size }));
const lines = (arr) => h('ul', { class: 'lines' }, (arr || []).map((s) => h('li', { text: s })));
const kv = (pairs) => h('dl', { class: 'kv' }, pairs.filter(Boolean).flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { text: v })]));

function bars(entries, { scale = 1, asPct = true, sort = true } = {}) {
  const list = sort ? [...entries].sort((a, b) => b[1] - a[1]) : [...entries];
  return h('ul', { class: 'bars' }, list.map(([name, v]) => {
    const fill = h('div', { class: 'fill' });
    fill.style.width = `${Math.max(0, Math.min(100, (v / scale) * 100))}%`;
    return h('li', {}, h('span', { text: name }), h('span', { class: 'val', text: asPct ? `${Math.round((v / scale) * 100)}%` : fmt(v, 0) }),
      h('div', { class: 'track' }, fill));
  }));
}
function more(title, ...kids) {
  return h('details', { class: 'more' }, h('summary', {}, h('span', { text: title }), icon('chevron', { size: 22 })), ...kids);
}
function resultCard({ tone = '', pic, kicker, answer, sub, body = [] }) {
  return h('section', { class: `result ${tone}`, 'aria-live': 'polite' },
    h('div', { class: 'verdict' }, disc(pic, 34),
      h('div', {}, h('p', { class: 'kicker', text: kicker }), h('p', { class: 'answer', text: answer }), sub ? h('p', { class: 'sub', text: sub }) : null)),
    h('div', { class: 'result-body' }, body));
}
function errorCard(err) {
  return resultCard({ tone: 'bad', pic: 'alert', kicker: t('error_title'), answer: err.message || String(err) });
}

// ---- history (on this phone only) ------------------------------------------------------------
const HKEY = 'vrps.history';
function history() { try { return JSON.parse(localStorage.getItem(HKEY) || '[]'); } catch { return []; } }
function remember(module, main, detail = '') {
  const list = [{ t: new Date().toISOString(), module, main, detail }, ...history()].slice(0, 100);
  localStorage.setItem(HKEY, JSON.stringify(list));
}
const OLD_NAMES = { 'Millet recommendation': 'crop', 'Leaf disease': 'disease', 'Soil fertility': 'soil', 'Bajra yield': 'yield',
  Fertilizer: 'fertilizer', 'Soil moisture': 'moisture' };

// ---- form parts ------------------------------------------------------------------------------
function numField({ name, text, unit, required = false, min, max, value, wide = false, step = 'any' }) {
  const input = h('input', { name, type: 'number', inputmode: 'decimal', step, min, max, required, autocomplete: 'off',
    'aria-label': text });
  if (value !== undefined && value !== null) input.value = String(value);
  return h('label', { class: `field${wide ? ' wide' : ''}` },
    h('span', {}, text, unit ? h('small', { text: ` (${unit})` }) : null, required ? null : h('small', { text: ` · ${t('optional')}` })), input);
}
function selectField({ name, text, options, placeholder, required = false, wide = true }) {
  const sel = h('select', { name, required, 'aria-label': text },
    placeholder ? h('option', { value: '', text: placeholder }) : null,
    options.map((o) => h('option', { value: o.value, text: o.text })));
  return h('label', { class: `field${wide ? ' wide' : ''}` }, h('span', { text }), sel);
}
function chipsField({ name, text, options, value = '' }) {
  return h('fieldset', { class: 'field wide choice' },
    h('legend', { text }),
    h('div', { class: 'chips' }, options.map((o) => h('label', { class: 'chip' },
      h('input', { type: 'radio', name, value: o.value, checked: o.value === value }), h('span', { text: o.text })))));
}
function weatherRow(form, map) {
  const status = h('p', { class: 'status' });
  const b = h('button', { class: 'btn ghost small block', type: 'button' }, icon('sun', { size: 24 }), h('span', { text: t('weather_btn') }));
  b.addEventListener('click', async () => {
    b.disabled = true; status.className = 'status'; status.textContent = t('loading');
    try {
      const w = await wx.current();
      for (const [field, key] of Object.entries(map)) if (w[key] !== null && form.elements[field]) form.elements[field].value = String(w[key]);
      status.textContent = t('weather_from', { place: w.location || '', at: w.observed_at ? w.observed_at.replace('T', ' ') : '' });
    } catch (e) {
      status.className = 'status err';
      status.textContent = /farm location/i.test(e.message) ? t('weather_need_location') : e.message;
    } finally { b.disabled = false; }
  });
  return h('div', { class: 'wide' }, b, status);
}
function validate(form) {
  let first = null;
  for (const el of form.querySelectorAll('input[required], select[required]')) {
    const empty = String(el.value).trim() === '';
    el.setAttribute('aria-invalid', empty ? 'true' : 'false');
    if (empty && !first) first = el;
  }
  if (first) first.focus();
  return !first;
}
// A tool screen: intro, a form sheet with one main button, and the result below it.
function tool({ pic, intro, fields, submit, onSubmit, after = [] }) {
  const out = h('div');
  const btn = h('button', { class: 'btn block', type: 'submit', text: submit });
  const msg = h('p', { class: 'status err', hidden: true, role: 'alert' });
  const form = h('form', { novalidate: true, class: 'sheet' }, h('div', { class: 'fields' }, fields), h('div', { class: 'actions' }, btn), msg);
  form.addEventListener('input', (e) => { if (e.target.getAttribute('aria-invalid') === 'true' && e.target.value !== '') e.target.setAttribute('aria-invalid', 'false'); });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    msg.hidden = true;
    if (!validate(form)) { msg.textContent = t('fill_required'); msg.hidden = false; return; }
    btn.disabled = true; btn.textContent = t('working');
    out.replaceChildren(h('p', { class: 'status', text: t('running') }));
    try { out.replaceChildren(await onSubmit(Object.fromEntries(new FormData(form).entries()), form)); }
    catch (err) { out.replaceChildren(errorCard(err)); }
    finally {
      btn.disabled = false; btn.textContent = submit;
      out.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth', block: 'start' });
    }
  });
  return { nodes: [h('div', { class: 'intro' }, disc(pic, 30), h('p', { text: intro })), form, out, ...after], form, out };
}

// ---- screens ---------------------------------------------------------------------------------
const MODULES = ['crop', 'disease', 'fertilizer', 'soil', 'moisture', 'yield'];

function langPicker() {
  const pick = (l) => { setLang(l); location.hash = '#/'; route(); };
  return [h('p', { class: 'lead', text: 'अपनी भाषा चुनें / Choose your language' }),
    h('div', { class: 'lang-pick' },
      h('button', { class: 'lang-choice', type: 'button', lang: 'hi', onclick: () => pick('hi') }, 'हिन्दी', h('small', { text: 'Hindi' })),
      h('button', { class: 'lang-choice', type: 'button', lang: 'en', onclick: () => pick('en') }, 'English', h('small', { text: 'अंग्रेज़ी' })))];
}

function home() {
  const w = wx.cached();
  return [
    w ? h('p', { class: 'wx-chip' }, icon('sun', { size: 24 }), t('cached_weather', { temp: fmt(w.temperature_c, 0), hum: fmt(w.humidity_pct, 0), place: w.location || '' })) : null,
    h('p', { class: 'lead', text: t('home_lead') }),
    h('div', { class: 'tiles' }, MODULES.map((m) => h('a', { class: 'tile', href: `#/${m}` },
      disc(m, 36), h('h2', { text: t(`t_${m}`) }), h('p', { text: t(`d_${m}`) })))),
  ];
}

// Module 3: MilletIQ
function cropView() {
  const v = tool({ pic: 'crop', intro: t('crop_lead'), submit: t('crop_submit'), fields: [
    numField({ name: 'N', text: t('f_N'), unit: t('u_mgkg'), required: true, min: 0, max: 1999 }),
    numField({ name: 'P', text: t('f_P'), unit: t('u_mgkg'), required: true, min: 0, max: 1999 }),
    numField({ name: 'K', text: t('f_K'), unit: t('u_mgkg'), required: true, min: 0, max: 1999 }),
    numField({ name: 'pH', text: t('f_pH'), required: true, min: 3, max: 10, value: 6.5 }),
    numField({ name: 'Temperature', text: t('f_temp'), unit: t('u_c'), required: true, min: -20, max: 60 }),
    numField({ name: 'Humidity', text: t('f_hum'), unit: t('u_pct'), min: 0, max: 100 }),
    null, // weather row is inserted here
    chipsField({ name: 'Irrigated', text: t('f_irrigated'), options: [
      { value: '', text: t('irrig_unknown') }, { value: 'true', text: t('irrig_yes') }, { value: 'false', text: t('irrig_no') }] }),
    numField({ name: 'Seasonal_Rainfall', text: t('f_rain'), unit: t('u_mm'), min: 0, max: 20000, wide: true }),
  ], onSubmit: async (vals) => {
    const r = await rt.milletiq(vals);
    if (!r.ok) return resultCard({ tone: 'bad', pic: 'alert', kicker: t('crop_none'), answer: t('crop_none'), body: [lines(r.problems)] });
    const weak = r.status === 'weak_match';
    remember('crop', r.recommended, `N ${vals.N}, P ${vals.P}, K ${vals.K}`);
    const name = (c) => `${label(c.variety)}${c.condition && c.condition !== 'not specified' ? ` (${label(c.condition)})` : ''}`;
    const top = r.top3[0];
    return resultCard({ tone: weak ? 'warn' : 'good', pic: 'crop', kicker: weak ? t('crop_weak') : t('crop_best'),
      answer: label(r.recommended), sub: `${top && top.condition !== 'not specified' ? `${label(top.condition)} · ` : ''}${t('crop_score', { score: fmt(r.match_score, 1) })}`,
      body: [
        weak ? h('p', { class: 'advice', text: t('crop_weak_note') }) : null,
        r.top3.length > 1 ? h('h3', { text: t('crop_others') }) : null,
        r.top3.length > 1 ? bars(r.top3.slice(1).map((c) => [name(c), c.match_score]), { scale: 100, sort: false }) : null,
        r.top3.slice(1).some((c) => c.equal_npk_to_best) ? h('p', { class: 'fine', text: t('crop_equal') }) : null,
        more(t('more_details'),
          kv([[t('crop_suit'), `${r.cultivation_suitability}%`], ['NPK', `${fmt(r.npk_similarity, 1)} / 100`],
            ['Model', `${r.version} (${r.region})`]]),
          h('h3', { text: t('crop_why') }), lines(r.explanation),
          h('h3', { text: t('crop_notes') }), lines(r.caveats),
          h('h3', { text: t('crop_unverified') }), lines(r.unverified.map((u) => label(u.variety)))),
      ] });
  } });
  v.form.querySelector('.fields').insertBefore(weatherRow(v.form, { Temperature: 'temperature_c', Humidity: 'humidity_pct' }),
    v.form.querySelector('fieldset'));
  return v.nodes;
}

// Module 6: leaf disease
function diseaseView() {
  let file = null, url = null;
  const preview = h('img', { class: 'preview', alt: '', hidden: true });
  const onPick = (e) => {
    const f = e.target.files[0];
    if (!f) return;
    file = f;
    if (url) URL.revokeObjectURL(url);
    url = URL.createObjectURL(f); preview.src = url; preview.hidden = false;
  };
  const cam = h('input', { id: 'photo_camera', type: 'file', accept: 'image/*', capture: 'environment', 'aria-label': t('disease_camera'), onchange: onPick });
  const gal = h('input', { id: 'photo_gallery', type: 'file', accept: 'image/*', 'aria-label': t('disease_gallery'), onchange: onPick });
  const out = h('div');
  const msg = h('p', { class: 'status err', hidden: true, role: 'alert' });
  const btn = h('button', { class: 'btn block', type: 'button', text: t('disease_submit') });
  btn.addEventListener('click', async () => {
    msg.hidden = true;
    if (!file) { msg.textContent = t('disease_no_photo'); msg.hidden = false; return; }
    btn.disabled = true; btn.textContent = t('working');
    out.replaceChildren(h('p', { class: 'status', text: t('running') }));
    try {
      const r = await rt.disease(file, { heatmap: true });
      if (r.status === 'bad_photo') {
        // the photo cannot be judged: say exactly what to fix, and predict nothing
        remember('disease', 'retake photo', r.quality.problems.join(', '));
        out.replaceChildren(resultCard({ tone: 'warn', pic: 'alert', kicker: t('t_disease'),
          answer: t('photo_bad'), sub: t('photo_bad_sub'),
          body: [lines(r.quality.problems.map((k) => t(QUALITY_TIP[k]))), qualityTable(r.quality)] }));
      } else if (r.status === 'ok') {
        remember('disease', r.disease, pct(r.confidence));
        out.replaceChildren(resultCard({ tone: r.disease === 'Healthy' ? 'good' : 'bad', pic: r.disease === 'Healthy' ? 'check' : 'disease',
          kicker: t('t_disease'), answer: label(r.disease), sub: t('disease_conf', { pct: pct(r.confidence) }),
          body: [h('p', { class: 'advice', text: t(`advice_${r.disease}`) }),
            heatmapBlock(r.heatmap), adviceBlock(r.advice),
            more(t('more_details'), h('h3', { text: t('disease_scores') }),
              bars(Object.entries(r.probabilities).map(([k, p]) => [label(k), p])),
              kv([['Model', r.model_version]]), h('p', { class: 'fine', text: t('disease_note') }),
              r.quality ? qualityTable(r.quality) : null)] }));
      } else {
        const none = r.status === 'no_millet';
        remember('disease', none ? 'Not millet' : 'uncertain', '');
        out.replaceChildren(resultCard({ tone: 'warn', pic: 'alert', kicker: t('t_disease'),
          answer: none ? t('disease_no_millet') : t('disease_uncertain'),
          body: [h('p', { class: 'advice', text: none ? t('disease_no_millet_tip') : t('disease_uncertain_tip') }),
            more(t('more_details'), h('p', { class: 'fine', text: r.message }))] }));
      }
    } catch (err) { out.replaceChildren(errorCard(err)); }
    finally {
      btn.disabled = false; btn.textContent = t('disease_submit');
      out.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth', block: 'start' });
    }
  });
  return [h('div', { class: 'intro' }, disc('disease', 30), h('p', { text: t('disease_lead') })),
    h('div', { class: 'sheet' },
      h('div', { class: 'photo-pick' },
        h('label', { class: 'photo-btn' }, icon('camera', { size: 40 }), h('span', { text: t('disease_camera') }), cam),
        h('label', { class: 'photo-btn' }, icon('gallery', { size: 40 }), h('span', { text: t('disease_gallery') }), gal)),
      preview, h('div', { class: 'actions' }, btn), msg),
    out, riskPanel()];
}

const QUALITY_TIP = { blurred: 'q_blurred', dark: 'q_dark', bright: 'q_bright', glare: 'q_glare_tip', far: 'q_far' };

// The four measurements behind a photo verdict, folded away.
function qualityTable(q) {
  const m = q.measurements, l = q.limits;
  const rows = [['q_sharpness', m.sharpness, `${l.min_sharpness}+`],
    ['q_brightness', m.brightness, `${l.min_brightness}-${l.max_brightness}`],
    ['q_glare', m.clipping, `${l.max_clipping} max`],
    ['q_leaf', m.leaf_share, `${l.min_leaf_share}+`]];
  return more(t('photo_measures'), h('table', { class: 'mini' },
    h('thead', {}, h('tr', {}, h('th', {}), h('th', { text: t('q_this') }), h('th', { text: t('q_needed') }))),
    h('tbody', {}, rows.map(([k, v, lim]) => h('tr', {},
      h('td', { text: t(k) }), h('td', { class: 'mono', text: String(v) }), h('td', { class: 'mono', text: lim }))))));
}

// Grad-CAM overlay: the part of the leaf that decided the answer.
function heatmapBlock(hm) {
  if (!hm || !hm.url) return null;
  return h('div', { class: 'heat' },
    h('h3', { text: t('heat_title') }),
    h('img', { class: 'heatmap', src: hm.url, alt: t('heat_title') }),
    h('p', { class: 'fine', text: t('heat_note') }));
}

// What the disease is and what to do, from TNAU / ICRISAT (artifacts/disease_advice.json).
function adviceBlock(a) {
  if (!a) return null;
  const L = lang() === 'hi' ? 'hi' : 'en';
  return h('div', { class: 'advice-block' },
    h('h3', { text: t('adv_what') }),
    h('p', { text: a[`what_${L}`] }),
    a[`favours_${L}`] ? h('p', { class: 'fine', text: `${t('adv_favours')}: ${a[`favours_${L}`]}` }) : null,
    h('h3', { text: t('adv_do') }),
    lines(a[`do_${L}`] || []),
    h('p', { class: 'fine warn-text', text: a[`disclaimer_${L}`] || '' }),
    (a.sources || []).length ? more(t('adv_sources'),
      h('ul', { class: 'lines' }, a.sources.map((src) => h('li', { text: src.title })))) : null);
}

// Weather-based risk for the three diseases: no photo needed.
function riskPanel() {
  const out = h('div');
  const btn = h('button', { class: 'btn ghost block', type: 'button', text: t('risk_check') });
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    out.replaceChildren(h('p', { class: 'status', text: t('running') }));
    try {
      const hourly = await wx.hourly();
      if (!hourly) { out.replaceChildren(h('p', { class: 'status err', text: t('risk_need_location') })); return; }
      const r = await rt.diseaseRisk(hourly);
      out.replaceChildren(riskCard(r));
    } catch (err) { out.replaceChildren(errorCard(err)); }
    finally { btn.disabled = false; }
  });
  return h('div', { class: 'sheet' }, h('h2', { class: 'sheet-title', text: t('risk_title') }),
    h('p', { class: 'fine', text: t('risk_sub') }), h('div', { class: 'actions' }, btn), out);
}

function riskCard(r) {
  if (!r || !r.available) return h('p', { class: 'status err', text: t('risk_need_location') });
  const L = lang() === 'hi' ? 'hi' : 'en';
  const order = { high: 0, moderate: 1, low: 2 };
  const list = Object.entries(r.diseases).sort((a, b) => order[a[1].level] - order[b[1].level]);
  const any = list.some(([, d]) => d.level !== 'low');
  return h('section', { class: 'result', 'aria-live': 'polite' },
    h('div', { class: 'result-body' },
      any ? null : h('p', { class: 'advice', text: t('risk_none') }),
      h('ul', { class: 'risk-list' }, list.map(([name, d]) => h('li', { class: `risk-${d.level}` },
        h('span', { class: 'risk-name', text: d[`name_${L}`] || name }),
        h('span', { class: `risk-pill risk-${d.level}`, text: t(`risk_${d.level}`) }),
        h('span', { class: 'fine', text: t('risk_days', { n: d.favourable_day_count, total: r.days_in_forecast }) }),
        h('span', { class: 'fine', text: d[`condition_${L}`] + (d.estimated ? ` (${t('risk_estimated')})` : '') }))))
      ,
      any ? h('p', { class: 'advice', text: t('risk_walk') }) : null,
      h('p', { class: 'fine warn-text', text: r[`disclaimer_${L}`] || '' }),
      more(t('risk_how'), h('p', { class: 'fine', text: r.rule[`explanation_${L}`] }),
        h('p', { class: 'fine', text: r.rule[`caveat_${L}`] }))));
}

// Module 4: fertilizer + where to buy it
function buyBox(cfg, fertilizer) {
  const shop = cfg.buy_links;
  const p = shop.products[fertilizer];
  if (!p) return null;
  const online = navigator.onLine !== false;
  const links = Object.entries(shop.platforms).map(([platform, base]) =>
    h('a', { class: 'btn ghost small', href: base + encodeURIComponent(p.search).replace(/%20/g, '+'), target: '_blank',
      rel: 'noopener noreferrer', 'aria-disabled': online ? null : 'true' }, icon('cart', { size: 24 }), h('span', { text: t('fert_buy_on', { platform }) })));
  return h('div', { class: 'buy' }, h('h3', { text: `${t('fert_buy')}: ${label(fertilizer)} (${p.grade})` }),
    online ? null : h('p', { class: 'status err', text: t('fert_offline') }),
    h('div', { class: 'actions' }, links),
    h('p', { class: 'fine', text: t('fert_price') }),
    ['Urea', 'DAP'].includes(fertilizer) ? h('p', { class: 'fine', text: t('fert_subsidy') }) : null);
}

async function fertilizerView() {
  const cfg = await rt.config();
  const spec = Object.fromEntries(cfg.fertilizer.inputs.map((s) => [s.name, s]));
  const v = tool({ pic: 'fertilizer', intro: t('fert_lead'), submit: t('fert_submit'), fields: [
    numField({ name: 'Nitrogen', text: t('f_N'), required: true, min: 0, max: 1000 }),
    numField({ name: 'Phosphorous', text: t('f_P'), required: true, min: 0, max: 1000 }),
    numField({ name: 'Potassium', text: t('f_K'), required: true, min: 0, max: 1000 }),
    numField({ name: 'Moisture', text: t('f_moisture'), unit: t('u_pct'), required: true, min: 0, max: 100 }),
    numField({ name: 'Temperature', text: t('f_temp'), unit: t('u_c'), required: true, min: 0, max: 60 }),
    numField({ name: 'Humidity', text: t('f_hum'), unit: t('u_pct'), required: true, min: 0, max: 100 }),
    null,
    chipsField({ name: 'Soil Type', text: t('fert_soil'), value: spec['Soil Type'].allowed[0],
      options: spec['Soil Type'].allowed.map((s) => ({ value: s, text: label(s) })) }),
    selectField({ name: 'Crop Type', text: t('fert_crop'), placeholder: t('fert_pick_crop'), required: true,
      options: spec['Crop Type'].allowed.map((c) => ({ value: c, text: label(c) })) }),
  ], onSubmit: async (vals) => {
    const r = await rt.fertilizer(vals);
    remember('fertilizer', r.fertilizer, pct(r.confidence));
    const p = cfg.buy_links.products[r.fertilizer];
    return resultCard({ pic: 'fertilizer', kicker: t('fert_result'), answer: label(r.fertilizer), sub: p ? `N-P-K ${p.grade}` : null,
      body: [buyBox(cfg, r.fertilizer),
        more(t('more_details'), h('h3', { text: t('fert_other') }),
          bars(Object.entries(r.probabilities).map(([k, x]) => [label(k), x])),
          kv([['Model', r.model_version]]), h('p', { class: 'fine', text: t('fert_note') }))] });
  } });
  v.form.querySelector('.fields').insertBefore(weatherRow(v.form, { Temperature: 'temperature_c', Humidity: 'humidity_pct' }),
    v.form.querySelector('fieldset'));
  return v.nodes;
}

// Module 1: soil fertility
async function soilView() {
  const cfg = (await rt.config()).soil_fertility;
  const main = ['N', 'P', 'K', 'ph'];
  const rest = cfg.feature_order.filter((k) => !main.includes(k));
  const v = tool({ pic: 'soil', intro: t('soil_lead'), submit: t('soil_submit'), fields: [
    ...main.map((k) => numField({ name: k, text: label(k), required: true, min: 0, max: k === 'ph' ? 14 : 5000, value: k === 'ph' ? 6.5 : null })),
    h('div', { class: 'wide' }, more(t('soil_more'), h('div', { class: 'fields' },
      rest.map((k) => numField({ name: k, text: label(k), min: 0, max: 5000 }))))),
  ], onSubmit: async (vals) => {
    const r = await rt.soilFertility(vals);
    remember('soil', r.fertility, pct(r.confidence));
    const tone = r.fertility === 'Less Fertile' ? 'warn' : 'good';
    const advice = { 'Less Fertile': 'advice_less', Fertile: 'advice_fertile', 'Highly Fertile': 'advice_high' }[r.fertility];
    return resultCard({ tone, pic: 'soil', kicker: t('soil_result'), answer: label(r.fertility), sub: t('disease_conf', { pct: pct(r.confidence) }),
      body: [advice ? h('p', { class: 'advice', text: t(advice) }) : null,
        more(t('more_details'), bars(Object.entries(r.probabilities).map(([k, x]) => [label(k), x])),
          kv([[t('soil_filled'), r.imputed.length ? r.imputed.map(label).join(', ') : '-'], ['Model', r.model_version],
            ['Macro F1', String(cfg.metrics.macro_f1)]]))] });
  } });
  return v.nodes;
}

// Module 2: soil moisture with readings saved on the phone
const MKEY = 'vrps.moisture.readings';
const SKEY = 'vrps.moisture.soil';
function readings() { try { return JSON.parse(localStorage.getItem(MKEY) || '[]'); } catch { return []; } }
function nearest(list, now, hoursAgo, tolMin) {
  const target = now - hoursAgo * 3600e3;
  let best = null;
  for (const r of list) {
    const d = Math.abs(new Date(r.t).getTime() - target);
    if (d <= tolMin * 60e3 && (!best || d < best.d)) best = { ...r, d };
  }
  return best;
}
function moistureStatus(value, soils, soil) {
  const lim = soils.presets[soil];
  if (!lim) return null;
  const depletion = (lim.fc - value) / (lim.fc - lim.wp);
  const level = value >= lim.fc ? 'High' : depletion >= soils.p_millet ? 'Low' : 'Moderate';
  return { level, mm: Math.max(0, Math.round(((lim.fc - value) / 100) * soils.layer_m * 1000)) };
}
function readingsList(list) {
  if (!list.length) return h('p', { class: 'fine', text: t('moist_none') });
  const when = (iso) => new Date(iso).toLocaleString(locale(), { weekday: 'short', hour: 'numeric', minute: '2-digit' });
  return h('ul', { class: 'list' }, list.slice(0, 6).map((r) => h('li', {},
    h('span', { class: 'reading-val', text: `${fmt(r.v, 1)}%` }), h('div', { class: 'what' }, h('time', { text: when(r.t) })))));
}
async function moistureView() {
  const cfg = await rt.config();
  const soils = cfg.moisture_soils;
  const band = cfg.moisture_backtest_4h.p90_abs_error;
  const recent = h('div');
  const showRecent = () => recent.replaceChildren(h('h3', { class: 'section-title', text: t('moist_recent') }), readingsList(readings()),
    readings().length ? h('div', { class: 'actions' }, h('button', { class: 'btn danger small', type: 'button', text: t('moist_clear'),
      onclick: () => { if (confirm(t('hist_confirm'))) { localStorage.removeItem(MKEY); showRecent(); } } })) : null);
  showRecent();
  const v = tool({ pic: 'moisture', intro: t('moist_lead'), submit: t('moist_submit'), fields: [
    chipsField({ name: 'soil', text: t('moist_soil'), value: localStorage.getItem(SKEY) || '',
      options: [...Object.keys(soils.presets).map((k) => ({ value: k, text: label(k) })), { value: '', text: t('moist_soil_unknown') }] }),
    numField({ name: 'moisture_pct', text: t('moist_now'), unit: t('u_pct'), required: true, min: 0, max: 100, wide: true }),
    h('label', { class: 'check-row wide' }, h('input', { type: 'checkbox', name: 'save', value: '1', checked: true }), h('span', { text: t('moist_save') })),
  ], onSubmit: async (vals) => {
    const now = Date.now();
    const value = Number(vals.moisture_pct);
    if (!(value >= 0 && value <= 100)) throw new Error(`${t('moist_now')}: 0-100%`);
    localStorage.setItem(SKEY, vals.soil || '');
    const list = readings();
    const r16 = nearest(list, now, 4, 20), r96 = nearest(list, now, 24, 60);
    const r = await rt.soilMoisture({ lag_0: value / 100, lag_16: r16 ? r16.v / 100 : '', lag_96: r96 ? r96.v / 100 : '' });
    if (vals.save) localStorage.setItem(MKEY, JSON.stringify([{ t: new Date(now).toISOString(), v: value }, ...list].slice(0, 200)));
    const st = moistureStatus(value, soils, vals.soil);
    const forecast = r.recommended * 100;
    remember('moisture', st ? st.level : '', `${fmt(value, 1)}% → ${fmt(forecast, 1)}%`);
    const tone = !st ? '' : st.level === 'Low' ? 'warn' : st.level === 'Moderate' ? 'good' : '';
    const advice = !st ? t('moist_status_unknown') : st.level === 'Low' ? t('moist_irrigate', { mm: st.mm })
      : st.level === 'Moderate' ? t('moist_wait') : t('moist_no');
    const used = [r16 ? `4 h: ${fmt(r16.v, 1)}%` : null, r96 ? `24 h: ${fmt(r96.v, 1)}%` : null].filter(Boolean);
    showRecent();
    return resultCard({ tone, pic: 'moisture', kicker: t('moist_in4h'), answer: t('moist_about', { v: fmt(forecast, 1), band }),
      sub: st ? t(`moist_status_${st.level}`) : null,
      body: [h('p', { class: 'advice', text: advice }),
        more(t('more_details'),
          kv([[t('moist_model'), `${fmt(r.water_content_4h * 100, 1)}%`], ['Model', r.model_version]]),
          h('p', { class: 'fine', text: used.length ? t('moist_used', { list: used.join(', ') }) : t('moist_used_none') }),
          h('p', { class: 'fine', text: t('moist_why') }),
          h('p', { class: 'fine', text: `${soils.source}; ${soils.p_source}.` }))] });
  }, after: [h('div', { class: 'sheet' }, recent)] });
  return v.nodes;
}

// Module 5: bajra yield
async function yieldView() {
  const cfg = (await rt.config()).yield;
  const districts = [...cfg.known_districts].sort();
  const v = tool({ pic: 'yield', intro: t('yield_lead'), submit: t('yield_submit'), fields: [
    selectField({ name: 'District', text: t('yield_district'), placeholder: t('yield_pick'), required: true,
      options: districts.map((d) => ({ value: d, text: d })) }),
    numField({ name: 'Crop_Year', text: t('yield_year'), required: true, min: 1960, max: 2100, step: 1 }),
    numField({ name: 'Area_ha', text: t('yield_area'), unit: t('u_ha'), required: true, min: 0 }),
    numField({ name: 'Previous_Yield_kg_ha', text: t('yield_prev'), unit: t('u_kgha'), required: true, min: 0, wide: true }),
  ], onSubmit: async (vals) => {
    const r = await rt.cropYield(vals);
    remember('yield', `${fmt(r.yield_pred, 0)} kg/ha`, `${vals.District} ${vals.Crop_Year}`);
    const diff = r.difference_from_last_year_kg_ha;
    return resultCard({ tone: r.warning ? 'warn' : '', pic: 'yield', kicker: `${t('yield_result')} · ${vals.District} ${vals.Crop_Year}`,
      answer: `${fmt(r.yield_pred, 0)} ${t('u_kgha')}`,
      sub: Math.abs(diff) < 1 ? t('yield_same') : t('yield_vs', { diff: fmt(Math.abs(diff), 0), up: diff > 0 }),
      body: [r.warning ? h('p', { class: 'advice', text: t('yield_unknown_district') }) : null,
        h('p', { text: t('yield_prod', { t: fmt(r.production_tonnes_estimate, 0) }) }),
        more(t('more_details'), kv([[t('yield_prev'), `${fmt(r.persistence_kg_ha, 0)} kg/ha`], ['Model', r.model_version],
          ['MAE', `${cfg.metrics.mae} kg/ha`]]), h('p', { class: 'fine', text: t('yield_note') }))] });
  } });
  v.form.elements.District.addEventListener('change', (e) => {
    const last = cfg.last_observed[e.target.value];
    if (!last) return;
    v.form.elements.Crop_Year.value = String(last.year + 1);
    v.form.elements.Area_ha.value = String(last.area_ha);
    v.form.elements.Previous_Yield_kg_ha.value = String(last.yield_kg_ha);
  });
  return v.nodes;
}

function historyView() {
  const list = history();
  if (!list.length) return [h('div', { class: 'sheet empty' }, disc('history', 30), h('p', { text: t('hist_none') }))];
  const when = (iso) => new Date(iso).toLocaleString(locale(), { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  return [h('div', { class: 'sheet' }, h('h2', { class: 'section-title', text: t('hist_title') }),
    h('ul', { class: 'list hist' }, list.map((x) => {
      const mod = MODULES.includes(x.module) ? x.module : OLD_NAMES[x.module] || 'crop';
      const main = x.main !== undefined ? [label(x.main), x.detail].filter(Boolean).join(' · ') : x.summary;
      return h('li', {}, disc(mod, 24), h('div', { class: 'what' }, h('b', { text: label(mod) }), h('span', { text: main }), h('time', { text: when(x.t) })));
    })),
    h('div', { class: 'actions' }, h('button', { class: 'btn danger', type: 'button', text: t('hist_clear'),
      onclick: () => { if (confirm(t('hist_confirm'))) { localStorage.removeItem(HKEY); route(); } } })))];
}

function settingsView() {
  const loc = wx.savedLocation();
  const status = h('p', { class: 'status', text: loc ? t('set_loc_is', { name: `${loc.name || ''} (${loc.lat}, ${loc.lon})` }) : t('set_loc_none') });
  const results = h('ul', { class: 'places' });
  const q = h('input', { type: 'search', placeholder: t('set_search_ph'), autocomplete: 'off', maxlength: 60, 'aria-label': t('set_search_ph') });
  const pick = (p) => { const l = wx.saveLocation(p.lat, p.lon, p.name); status.textContent = t('set_loc_is', { name: `${l.name} (${l.lat}, ${l.lon})` }); results.replaceChildren(); };
  const check = h('div');
  const langBtn = (l, text) => h('button', { class: `btn ${lang() === l ? '' : 'ghost'}`, type: 'button', lang: l, 'aria-pressed': String(lang() === l),
    onclick: () => { setLang(l); route(); } }, text);
  return [
    h('div', { class: 'sheet' }, h('h2', { class: 'section-title', text: t('set_lang') }),
      h('div', { class: 'actions two' }, langBtn('hi', 'हिन्दी'), langBtn('en', 'English'))),
    h('div', { class: 'sheet' }, h('h2', { class: 'section-title', text: t('set_loc') }), status, q,
      h('div', { class: 'actions two' },
        h('button', { class: 'btn ghost small', type: 'button', text: t('set_search'), onclick: async () => {
          results.replaceChildren(h('li', { class: 'status', text: t('set_searching') }));
          try {
            const found = await wx.searchPlace(q.value);
            results.replaceChildren(...(found.length ? found.map((p) => h('li', {}, h('button', { type: 'button', text: p.name, onclick: () => pick(p) })))
              : [h('li', { class: 'status', text: t('set_nothing') })]));
          } catch (e) { results.replaceChildren(h('li', { class: 'status err', text: e.message })); }
        } }),
        h('button', { class: 'btn ghost small', type: 'button', onclick: async () => {
          try { pick(await wx.deviceLocation()); } catch (e) { status.textContent = e.message; }
        } }, icon('pin', { size: 22 }), h('span', { text: t('set_myloc') }))),
      results,
      loc ? h('div', { class: 'actions' }, h('button', { class: 'btn danger small', type: 'button', text: t('set_forget'),
        onclick: () => { wx.clearLocation(); route(); } })) : null,
      h('p', { class: 'fine', text: t('set_loc_note') })),
    h('div', { class: 'sheet' }, h('h2', { class: 'section-title', text: t('set_check') }), h('p', { class: 'fine', text: t('set_check_lead') }),
      h('div', { class: 'actions' }, h('button', { class: 'btn ghost small', type: 'button', text: t('set_check_run'), onclick: async () => {
        check.replaceChildren(h('p', { class: 'status', text: t('set_checking') }));
        const res = await rt.selfCheck();
        const bad = res.filter((r) => !r[1]);
        check.replaceChildren(h('p', { class: bad.length ? 'status err' : 'status', text: bad.length
          ? t('set_check_bad', { n: bad.length, list: bad.map((b) => b[0]).join(', ') }) : t('set_check_ok', { n: res.length }) }));
      } })), check),
    h('div', { class: 'sheet' }, h('h2', { class: 'section-title', text: t('set_privacy') }), lines(t('privacy')),
      h('p', { class: 'fine', text: t('version', { v: VERSION }) })),
  ];
}

const ROUTES = {
  '': [null, home], crop: ['t_crop', cropView], disease: ['t_disease', diseaseView], fertilizer: ['t_fertilizer', fertilizerView],
  soil: ['t_soil', soilView], moisture: ['t_moisture', moistureView], yield: ['t_yield', yieldView],
  history: ['nav_history', historyView], settings: ['nav_settings', settingsView],
};

function chrome(key) {
  const isHome = key === '';
  const top = isHome || key === 'history' || key === 'settings';
  $bar.classList.toggle('home', isHome);
  $title.textContent = isHome ? t('hello') : t(ROUTES[key][0]);
  $sub.textContent = isHome ? new Date().toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }) : '';
  $back.hidden = top;
  $back.setAttribute('aria-label', t('back'));
  $lang.textContent = t('lang_switch');
  $lang.setAttribute('aria-label', t('lang_switch_label'));
  const tabs = { home: ['home', 'nav_home'], history: ['history', 'nav_history'], settings: ['settings', 'nav_settings'] };
  for (const a of $tabs.querySelectorAll('a')) {
    const [pic, word] = tabs[a.dataset.tab];
    a.replaceChildren(icon(pic, { size: 26 }), h('span', { text: t(word) }));
    a.classList.toggle('active', a.dataset.tab === (key === 'history' || key === 'settings' ? key : 'home'));
  }
  document.title = isHome ? t('app_name') : `${t(ROUTES[key][0])} - ${t('app_name')}`;
}

async function route() {
  document.documentElement.lang = lang();
  if (!chosen()) {
    $bar.classList.add('home'); $title.textContent = 'VRPS'; $sub.textContent = ''; $back.hidden = true; $lang.hidden = true; $tabs.hidden = true;
    $view.replaceChildren(...langPicker());
    return;
  }
  $lang.hidden = false; $tabs.hidden = false;
  const key = (location.hash.replace(/^#\/?/, '').split('/')[0]) || '';
  const k = key in ROUTES ? key : '';
  chrome(k);
  $view.replaceChildren(h('p', { class: 'status', text: t('loading') }));
  try { $view.replaceChildren(...[await ROUTES[k][1]()].flat().filter(Boolean)); }
  catch (e) { $view.replaceChildren(errorCard(e)); }
  $view.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function net() {
  const on = navigator.onLine !== false;
  $net.textContent = on ? '' : t('offline');
  $net.className = `net ${on ? 'on' : 'off'}`;
  for (const a of document.querySelectorAll('.buy a')) a.setAttribute('aria-disabled', on ? 'false' : 'true');
}
$back.append(icon('back', { size: 28 }));
$back.addEventListener('click', () => { if (window.history.length > 1) window.history.back(); else location.hash = '#/'; });
$lang.addEventListener('click', () => { setLang(lang() === 'hi' ? 'en' : 'hi'); route(); });
window.addEventListener('hashchange', route);
// Hide the bottom bar while the on-screen keyboard is open, so it never covers the box being typed in.
if (window.visualViewport) {
  const full = () => Math.max(window.innerHeight, document.documentElement.clientHeight);
  let tallest = full();
  window.visualViewport.addEventListener('resize', () => {
    tallest = Math.max(tallest, full());
    document.body.classList.toggle('typing', window.visualViewport.height < tallest * 0.75);
  });
}
window.addEventListener('online', net);
window.addEventListener('offline', net);
net();
route();

// Installable web app (iPhone/Android browsers): cache the app for offline use.
// Not needed inside the Android APK, where all files are already on the phone.
const native = Boolean(window.Capacitor?.isNativePlatform?.());
if (!native && 'serviceWorker' in navigator && window.isSecureContext) {
  navigator.serviceWorker.register('./sw.js').catch(() => {});
}
