// Weather from Open-Meteo (public, no API key), same fields as the dashboard's weather.py:
// current air temperature and humidity, and rainfall over the last 30 days.
// Only the two Open-Meteo hosts are reachable (Content-Security-Policy in index.html).
// Coordinates are rounded to 2 decimals (about 1 km) before they leave the phone.
const FORECAST = 'https://api.open-meteo.com/v1/forecast';
const GEOCODE = 'https://geocoding-api.open-meteo.com/v1/search';
const RAIN_DAYS = 30;
const KEY = 'vrps.location';
const CACHE_KEY = 'vrps.weather';
const FRESH_MS = 15 * 60 * 1000;

const round2 = (x) => Math.round(x * 100) / 100;

async function getJSON(url) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 10000);
  try {
    const r = await fetch(url, { signal: ctl.signal, credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store' });
    if (!r.ok) throw new Error(`weather service replied ${r.status}`);
    return await r.json();
  } catch (e) {
    throw new Error(e.name === 'AbortError' ? 'weather service did not reply in 10 s' : `no weather: ${e.message}`);
  } finally { clearTimeout(t); }
}

export function savedLocation() {
  try {
    const l = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (l && Number.isFinite(l.lat) && Number.isFinite(l.lon)) return l;
  } catch { /* ignore */ }
  return null;
}

export function saveLocation(lat, lon, name) {
  if (!(lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180)) throw new Error('Invalid coordinates');
  const loc = { lat: round2(lat), lon: round2(lon), name: String(name || '').slice(0, 80) };
  localStorage.setItem(KEY, JSON.stringify(loc));
  localStorage.removeItem(CACHE_KEY);
  return loc;
}

export function clearLocation() {
  localStorage.removeItem(KEY);
  localStorage.removeItem(CACHE_KEY);
  localStorage.removeItem('vrps.weather.hourly');
}

export async function searchPlace(q) {
  const name = String(q || '').trim().slice(0, 60);
  if (name.length < 2) throw new Error('Type at least 2 letters');
  const url = `${GEOCODE}?${new URLSearchParams({ name, count: '8', language: 'en', format: 'json', countryCode: 'IN' })}`;
  const r = await getJSON(url);
  return (r.results || []).map((x) => ({ lat: x.latitude, lon: x.longitude,
    name: [x.name, x.admin2, x.admin1].filter(Boolean).join(', ') }));
}

export function deviceLocation() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new Error('Location is not available on this device')); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, name: 'My location' }),
      (e) => reject(new Error(e.code === 1 ? 'Location permission was refused' : 'Could not get the location')),
      { enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 });
  });
}

// Last weather fetched (no network call), if it is less than 6 hours old.
export function cached() {
  try {
    const c = JSON.parse(localStorage.getItem(CACHE_KEY) || 'null');
    if (c && Date.now() - c.at < 6 * 3600e3) return c.data;
  } catch { /* ignore */ }
  return null;
}

export async function current({ force = false } = {}) {
  const loc = savedLocation();
  if (!loc) throw new Error('Set the farm location first (Settings)');
  if (!force) {
    try {
      const c = JSON.parse(localStorage.getItem(CACHE_KEY) || 'null');
      if (c && Date.now() - c.at < FRESH_MS && c.lat === loc.lat && c.lon === loc.lon) return c.data;
    } catch { /* ignore */ }
  }
  const url = `${FORECAST}?${new URLSearchParams({ latitude: String(loc.lat), longitude: String(loc.lon),
    current: 'temperature_2m,relative_humidity_2m', daily: 'precipitation_sum', past_days: String(RAIN_DAYS),
    forecast_days: '1', timezone: 'auto' })}`;
  const raw = await getJSON(url);
  const cur = raw.current || {};
  const temp = cur.temperature_2m, hum = cur.relative_humidity_2m;
  if (!Number.isFinite(temp) || !Number.isFinite(hum)) throw new Error('weather reply had no temperature or humidity');
  const past = ((raw.daily || {}).precipitation_sum || []).slice(0, RAIN_DAYS);
  const rain = past.length === RAIN_DAYS && past.every(Number.isFinite) ? Math.round(past.reduce((a, b) => a + b, 0) * 10) / 10 : null;
  const data = { temperature_c: temp, humidity_pct: hum, rainfall_mm: rain, observed_at: cur.time || null,
    location: loc.name, rainfall_note: `total of the last ${RAIN_DAYS} days` };
  localStorage.setItem(CACHE_KEY, JSON.stringify({ at: Date.now(), lat: loc.lat, lon: loc.lon, data }));
  return data;
}

// Hourly forecast for the disease risk check. Returns null when no farm location is set.
// Cached for the same 15 minutes as current(), under its own key.
const HOURLY_KEY = 'vrps.weather.hourly';
export async function hourly({ days = 7, force = false } = {}) {
  const loc = savedLocation();
  if (!loc) return null;
  if (!force) {
    try {
      const c = JSON.parse(localStorage.getItem(HOURLY_KEY) || 'null');
      if (c && Date.now() - c.at < FRESH_MS && c.lat === loc.lat && c.lon === loc.lon && c.days === days) return c.data;
    } catch { /* ignore */ }
  }
  const url = `${FORECAST}?${new URLSearchParams({ latitude: String(loc.lat), longitude: String(loc.lon),
    hourly: 'temperature_2m,relative_humidity_2m,precipitation', forecast_days: String(days), timezone: 'auto' })}`;
  const data = (await getJSON(url)).hourly || null;
  if (data) localStorage.setItem(HOURLY_KEY, JSON.stringify({ at: Date.now(), lat: loc.lat, lon: loc.lon, days, data }));
  return data;
}
