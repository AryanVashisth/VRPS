// End-to-end test of the app in WebKit (iPhone engine) and Chromium (Android WebView engine).
// Serves www/ on 127.0.0.1, drives every screen like a user, compares answers with Python, checks
// that no Content-Security-Policy violation or page error occurs, and that the installed web app
// works offline. Weather is answered by a local fake so no real request leaves the machine.
// Run: node tests/e2e.mjs [screenshotDir]
import { createServer } from 'node:http';
import { readFile, mkdir } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
import { webkit, chromium, devices } from 'playwright';

const WWW = new URL('../www/', import.meta.url).pathname;
const EXP = JSON.parse(await readFile(new URL('./e2e_expected.json', import.meta.url)));
const DEMO = new URL('../../module_06_pearl_millet_disease/data/demo_images/', import.meta.url).pathname;
const CIFAR = new URL('../../module_06_pearl_millet_disease/data/external/cifar_png/airplane_1568.png', import.meta.url).pathname;
// a deliberately blurred leaf, written by scripts/make_quality_cam_ref.py
const BLURRED = new URL('./_degraded/degraded_blur.jpg', import.meta.url).pathname;
const SHOTS = process.argv[2] || null;
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.wasm': 'application/wasm', '.onnx': 'application/octet-stream', '.f32': 'application/octet-stream', '.png': 'image/png',
  '.webmanifest': 'application/manifest+json', '.ttf': 'font/ttf' };

const server = createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^\/+/, '') || 'index.html';
  if (path.includes('..')) { res.writeHead(400).end(); return; }
  try {
    const body = await readFile(join(WWW, path));
    res.writeHead(200, { 'Content-Type': TYPES[extname(path)] || 'application/octet-stream' }).end(body);
  } catch { res.writeHead(404).end('not found'); }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const BASE = `http://127.0.0.1:${server.address().port}/`;

const results = [];
const check = (engine, name, ok, detail = '') => { results.push({ engine, name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} [${engine}] ${name}${detail ? ' - ' + detail : ''}`); };

async function run(engineName, browserType, device) {
  const browser = await browserType.launch();
  // Playwright cannot intercept requests on a page controlled by a service worker in WebKit,
  // so the offline (service worker) test runs in Chromium only.
  const ctx = await browser.newContext({ ...device, serviceWorkers: engineName === 'chromium' ? 'allow' : 'block' });
  const page = await ctx.newPage();
  const problems = [];
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error' || /Content Security Policy|Refused to/i.test(m.text())) problems.push(`console: ${m.text()}`); });
  const external = [];
  await ctx.route(/open-meteo\.com/, (route) => {
    const u = new URL(route.request().url());
    external.push(u.hostname + u.pathname);
    if (u.hostname.startsWith('geocoding')) return route.fulfill({ json: { results: [{ name: 'Jaipur', latitude: 26.9124, longitude: 75.7873, admin1: 'Rajasthan', admin2: 'Jaipur' }] } });
    // hourly: 4 days inside the downy mildew window (25 C, 88% RH), so the risk panel
    // has something definite to show and the expected level is known in advance
    const hTime = [], hTemp = [], hRh = [];
    for (let d = 1; d <= 4; d++) {
      for (let k = 0; k < 24; k++) {
        hTime.push(`2026-07-0${d}T${String(k).padStart(2, '0')}:00`);
        hTemp.push(25); hRh.push(88);
      }
    }
    return route.fulfill({ json: { current: { time: '2026-12-15T10:00', temperature_2m: 27, relative_humidity_2m: 60 },
      daily: { precipitation_sum: Array(31).fill(0.5) },
      hourly: { time: hTime, temperature_2m: hTemp, relative_humidity_2m: hRh,
                precipitation: Array(hTime.length).fill(0) } } });
  });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {
    if (/open-meteo/.test(route.request().url())) return route.fallback();
    external.push(route.request().url()); return route.abort();
  });

  const shot = async (n) => { if (SHOTS) { await mkdir(SHOTS, { recursive: true }); await page.screenshot({ path: `${SHOTS}/${engineName}_${n}.png`, fullPage: true, caret: 'initial', animations: 'allow' }); } };
  
  const answer = () => page.locator('.result .answer').first().waitFor({ timeout: 60000 }).then(() => page.locator('.result .answer').first().innerText());
  const sub = () => page.locator('.result .sub').first().innerText();

  // First launch: language picker, then English for the checks below
  await page.goto(BASE);
  await page.getByRole('button', { name: /English/ }).waitFor();
  check(engineName, 'first launch asks for the language', (await page.locator('.lang-choice').count()) === 2);
  await shot('00_language');
  await page.getByRole('button', { name: /English/ }).click();
  await page.locator('.tile').first().waitFor();
  check(engineName, 'home lists 6 tools', (await page.locator('.tile').count()) === 6);
  await shot('01_home');

  // Hindi switch from the header, then back to English
  await page.locator('#lang').click();
  await page.getByText('कौन सा मिलेट बोएं?').waitFor();
  check(engineName, 'Hindi switch translates the home screen', (await page.locator('html').getAttribute('lang')) === 'hi');
  await shot('01b_home_hindi');
  await page.locator('#lang').click();
  await page.getByText('Which millet should I sow?').waitFor();

  // Settings: location search (fake geocoder) and file self-check
  await page.goto(BASE + '#/settings');
  await page.getByPlaceholder('Village, town or district').fill('Jaipur');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await page.getByRole('button', { name: /Jaipur, Jaipur, Rajasthan/ }).click();
  check(engineName, 'location saved (rounded)', /26\.91, 75\.79/.test(await page.locator('.status').first().innerText()));
  await page.getByRole('button', { name: 'Run check' }).click();
  await page.getByText(/files verified|failed/).waitFor({ timeout: 60000 });
  const chk = await page.getByText(/files verified|failed/).innerText();
  check(engineName, 'integrity self-check', /All \d+ files verified/.test(chk), chk);
  await shot('02_settings');

  // Module 3 MilletIQ + weather fill
  await page.goto(BASE + '#/crop');
  for (const k of ['N', 'P', 'K']) await page.locator(`[name=${k}]`).fill(String(EXP.crop_in[k]));
  await page.getByRole('button', { name: /Fill today/ }).click();
  await page.getByText(/Weather for/).waitFor();
  check(engineName, 'weather filled temperature', (await page.locator('[name=Temperature]').inputValue()) === '27');
  await page.getByRole('button', { name: 'Show the best millet' }).click();
  const crop = await answer();
  const cropSub = await sub();
  check(engineName, 'MilletIQ matches Python', crop === EXP.crop.name && cropSub.includes(`Match ${EXP.crop.score} out of 100`), `${crop} | ${cropSub}`);
  await shot('03_crop');

  // Module 1
  await page.goto(BASE + '#/soil');
  await page.locator('[name=N]').waitFor();
  for (const [k, v] of Object.entries(EXP.soil_in)) await page.locator(`[name=${k}]`).fill(String(v));
  await page.getByRole('button', { name: 'Check fertility' }).click();
  const soil = await answer();
  check(engineName, 'soil fertility matches Python', soil === EXP.soil, soil);
  await shot('04_soil');

  // Module 5 (district auto-fill)
  await page.goto(BASE + '#/yield');
  await page.locator('[name=District]').selectOption('Jaipur');
  const filled = await page.locator('[name=Previous_Yield_kg_ha]').inputValue();
  check(engineName, 'yield district auto-fill', Number(filled) === EXP.yield.row.Previous_Yield_kg_ha, filled);
  await page.getByRole('button', { name: 'Show expected yield' }).click();
  const yl = await answer();
  const pred = Number(yl.replace(/[^0-9.]/g, ''));
  check(engineName, 'yield matches Python', Math.abs(pred - EXP.yield.pred) <= 1, `${pred} vs ${EXP.yield.pred}`);
  await shot('05_yield');

  // Module 4 + buy links (links are checked, never opened)
  await page.goto(BASE + '#/fertilizer');
  await page.locator('[name=Temperature]').waitFor();
  for (const [k, v] of Object.entries(EXP.fert_in)) {
    if (k === 'Soil Type') await page.locator(`[name="Soil Type"][value="${v}"]`).check();
    else if (k === 'Crop Type') await page.locator('[name="Crop Type"]').selectOption(v);
    else await page.locator(`[name="${k}"]`).fill(String(v));
  }
  await page.getByRole('button', { name: 'Show fertilizer' }).click();
  const fz = await answer();
  const FERT_EN = { '28-28': 'NPK 28-28-0', '20-20': 'NPK 20-20-0', '17-17-17': 'NPK 17-17-17', '14-35-14': 'NPK 14-35-14', '10-26-26': 'NPK 10-26-26' };
  check(engineName, 'fertilizer matches Python', fz === (FERT_EN[EXP.fert] || EXP.fert), fz);
  const hrefs = await page.locator('.buy a').evaluateAll((as) => as.map((a) => a.href));
  check(engineName, 'buy links are Amazon India and Flipkart searches',
    hrefs.length === 2 && /^https:\/\/www\.amazon\.in\/s\?k=/.test(hrefs[0]) && /^https:\/\/www\.flipkart\.com\/search\?q=/.test(hrefs[1]), hrefs.join(' '));
  await shot('05b_fertilizer');

  // Module 2: only the reading now is needed; the earlier readings are filled by the model
  await page.goto(BASE + '#/moisture');
  await page.locator('[name=moisture_pct]').waitFor();
  await page.locator('[name=soil][value=silt]').check();
  await page.locator('[name=moisture_pct]').fill(String(EXP.moist_in.lag_0 * 100));
  await page.getByRole('button', { name: 'Check moisture' }).click();
  const ms = await answer();
  check(engineName, 'soil moisture shows persistence value', ms.startsWith(`about ${EXP.moist.persistence_4h * 100}%`), ms);
  check(engineName, 'moisture reading saved on the phone', (await page.locator('.reading-val').count()) === 1);
  await shot('05c_moisture');

  // Module 6: a millet leaf and an aeroplane
  await page.goto(BASE + '#/disease');
  await page.locator('#photo_gallery').setInputFiles(join(DEMO, 'healthy__PESGL_1.jpg'));
  await page.getByRole('button', { name: 'Check the leaf' }).click();
  const d1 = await answer();
  check(engineName, 'disease: PESGL healthy leaf -> Healthy (as Python)', d1 === 'Healthy', d1);

  // v2.2: the heatmap, and advice that names its source
  const heat = page.locator('img.heatmap');
  await heat.waitFor({ timeout: 60000 });
  const heatSrc = await heat.getAttribute('src');
  check(engineName, 'disease: heatmap drawn on the phone', (heatSrc || '').startsWith('data:image/png;base64,'),
        (heatSrc || '').slice(0, 24));
  const adviceTxt = await page.locator('.advice-block').innerText();
  check(engineName, 'disease: advice shown with what to do', /What to do/.test(adviceTxt));
  await shot('06_disease');

  // a diseased leaf: the advice must carry treatment steps and name where they come from
  await page.locator('#photo_gallery').setInputFiles(join(DEMO, 'sclerospora_graminicola__PESGL_SCLPGR_1.jpg'));
  await page.getByRole('button', { name: 'Check the leaf' }).click();
  const d2 = await answer();
  check(engineName, 'disease: downy mildew leaf -> Downy mildew (as Python)', d2 === 'Downy mildew', d2);
  const adv2 = await page.locator('.advice-block').innerText();
  check(engineName, 'disease: advice tells the farmer to confirm before spraying', /KVK|agriculture officer/i.test(adv2));
  await page.locator('.advice-block details summary').click();
  const srcTxt = await page.locator('.advice-block details').innerText();
  check(engineName, 'disease: advice names its source', /TNAU|ICRISAT/.test(srcTxt), srcTxt.slice(0, 60));
  await shot('06a_disease_advice');

  // v2.2: a blurred photo is refused with a specific instruction, and predicts nothing
  await page.locator('#photo_gallery').setInputFiles(BLURRED);
  await page.getByRole('button', { name: 'Check the leaf' }).click();
  const blurAns = await answer();
  check(engineName, 'disease: blurred photo asks for a retake', blurAns === 'Photo not clear enough', blurAns);
  const blurBody = await page.locator('.result-body').innerText();
  check(engineName, 'disease: retake message says what to fix', /Hold the phone still|blurred/i.test(blurBody));
  check(engineName, 'disease: blurred photo predicts no disease',
        !/Rust|Blast|Downy|Healthy/.test(blurBody), blurBody.slice(0, 80));
  await shot('06b_disease_badphoto');

  // v2.2: weather risk, no photo needed
  await page.getByRole('button', { name: 'Check disease risk' }).click();
  await page.locator('.risk-list').waitFor({ timeout: 60000 });
  const riskTxt = await page.locator('.risk-list').innerText();
  check(engineName, 'disease risk lists all three diseases',
        ['Downy mildew', 'Blast', 'Rust'].every((n) => riskTxt.includes(n)), riskTxt.replace(/\n/g, ' | '));
  const riskBody = await page.locator('.sheet:has(.risk-list)').innerText();
  check(engineName, 'disease risk does not claim the disease is present',
        /not that the disease is present|weather warning only/i.test(riskBody));
  check(engineName, 'disease risk: downy mildew weather scored high (as Python)',
        /Downy mildew[\s\S]{0,40}High/i.test(riskTxt), riskTxt.replace(/\n/g, ' | ').slice(0, 90));
  await shot('06c_disease_risk');
  await page.goto(BASE + '#/disease');
  await page.locator('#photo_gallery').setInputFiles(CIFAR);
  await page.getByRole('button', { name: 'Check the leaf' }).click();
  await page.getByText('This does not look like a bajra leaf').first().waitFor({ timeout: 60000 });
  check(engineName, 'disease: aeroplane refused', true);
  await shot('07_disease_reject');

  // invalid input is refused, not predicted
  await page.goto(BASE + '#/crop');
  for (const k of ['N', 'P', 'K']) await page.locator(`[name=${k}]`).fill('0');
  await page.locator('[name=Temperature]').fill('27');
  await page.getByRole('button', { name: 'Show the best millet' }).click();
  const inv = await answer();
  check(engineName, 'all-zero NPK rejected', /No recommendation/.test(inv));

  // empty required box is flagged, not predicted
  await page.goto(BASE + '#/soil');
  await page.getByRole('button', { name: 'Check fertility' }).click();
  check(engineName, 'empty required boxes are flagged', (await page.locator('[aria-invalid=true]').count()) >= 3);

  // History
  await page.goto(BASE + '#/history');
  check(engineName, 'history recorded', (await page.locator('.hist li').count()) >= 6);
  await shot('08_history');

  // Offline: installed web app keeps working with no network
  if (engineName === 'chromium') {
    await page.goto(BASE);
    await page.evaluate(async () => { await navigator.serviceWorker.ready; });
    // Wait until every file in integrity.json really is in the cache. A fixed sleep is
    // not enough: the bundle grows (cam_weights.f32 added 5 MB) and the install would
    // still be running when the network is cut.
    await page.waitForFunction(async () => {
      const want = Object.keys(await (await fetch('./integrity.json', { cache: 'no-store' })).json());
      for (const k of await caches.keys()) {
        const c = await caches.open(k);
        const have = new Set((await c.keys()).map((r) => new URL(r.url).pathname.replace(/^\//, '')));
        if (want.every((f) => have.has(f))) return true;
      }
      return false;
    }, null, { timeout: 120000 });
    await ctx.setOffline(true);
    await page.reload();
    await page.goto(BASE + '#/soil');
    await page.locator('[name=N]').waitFor({ timeout: 30000 });
    for (const [k, v] of Object.entries(EXP.soil_in)) await page.locator(`[name=${k}]`).fill(String(v));
    await page.getByRole('button', { name: 'Check fertility' }).click();
    const off = await answer();
    check(engineName, 'works offline after first visit', off === EXP.soil, off);
    await page.goto(BASE + '#/fertilizer');
    await page.locator('[name=Temperature]').waitFor();
    for (const [k, v] of Object.entries(EXP.fert_in)) {
      if (k === 'Soil Type') await page.locator(`[name="Soil Type"][value="${v}"]`).check();
      else if (k === 'Crop Type') await page.locator('[name="Crop Type"]').selectOption(v);
      else await page.locator(`[name="${k}"]`).fill(String(v));
    }
    await page.getByRole('button', { name: 'Show fertilizer' }).click();
    await answer();
    const dis = await page.locator('.buy a').evaluateAll((as) => as.map((a) => a.getAttribute('aria-disabled')));
    check(engineName, 'buy links disabled offline', dis.length === 2 && dis.every((d) => d === 'true'), dis.join(','));
    await ctx.setOffline(false);
  }

  const onlyWeather = external.every((u) => /^(api|geocoding-api)\.open-meteo\.com\//.test(u));
  check(engineName, 'only Open-Meteo contacted', onlyWeather, [...new Set(external)].join(', '));
  check(engineName, 'no CSP violations or page errors', problems.length === 0, problems.slice(0, 3).join(' | '));
  await browser.close();
}

try {
  await run('webkit', webkit, devices['iPhone 15']);
  await run('chromium', chromium, devices['Pixel 7']);
} finally { server.close(); }
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
