// Line pictograms drawn as SVG elements (no innerHTML). 48x48 grid, 2.6 px stroke, round caps.
// Shapes with "fill" use the current text colour so a tile can tint them.
const NS = 'http://www.w3.org/2000/svg';

const P = {
  // pearl millet: stalk, two leaves, and the cylindrical grain head
  crop: [['path', { d: 'M24 44V22' }], ['path', { d: 'M24 36c-6-1-10-6-11-12 6 1 10 4 11 9' }],
    ['path', { d: 'M24 30c5-1 9-5 10-11-5 1-9 4-10 8' }],
    ['rect', { x: 19.5, y: 3, width: 9, height: 17, rx: 4.5, fill: 'currentColor', 'fill-opacity': 0.25 }],
    ['path', { d: 'M21 8h6M20.5 12h7M21 16h6' }]],
  // leaf with spots and a magnifier
  disease: [['path', { d: 'M6 40C6 21 17 9 36 8c0 19-11 31-30 32z' }], ['path', { d: 'M6 40L27 19' }],
    ['circle', { cx: 18, cy: 21, r: 2, fill: 'currentColor' }], ['circle', { cx: 25, cy: 29, r: 1.8, fill: 'currentColor' }],
    ['circle', { cx: 34, cy: 34, r: 6 }], ['path', { d: 'M38.5 38.5L44 44' }]],
  // a fertilizer sack with its tied neck and the N P K grade band
  fertilizer: [['path', { d: 'M15 15c-4 6-7 14-7 20 0 5 5 8 16 8s16-3 16-8c0-6-3-14-7-20z' }],
    ['path', { d: 'M15 15h18' }], ['path', { d: 'M18 15l-3-8h18l-3 8' }],
    ['rect', { x: 14, y: 26, width: 20, height: 8, rx: 2, fill: 'currentColor', 'fill-opacity': 0.25 }]],
  // soil layers with a sprout on top
  soil: [['path', { d: 'M4 20h40' }], ['path', { d: 'M4 30c5-3 9 3 14 0s9-3 14 0 8 2 12 0' }],
    ['path', { d: 'M4 40c5-3 9 3 14 0s9-3 14 0 8 2 12 0' }], ['path', { d: 'M24 20V9' }],
    ['path', { d: 'M24 14c-4 0-7-2-8-6 4 0 7 2 8 6z' }], ['path', { d: 'M24 12c3-1 6-3 7-7-4 0-6 3-7 7z' }]],
  // a water drop over the ground line
  moisture: [['path', { d: 'M24 4c7 9 12 15 12 22a12 12 0 0 1-24 0c0-7 5-13 12-22z', fill: 'currentColor', 'fill-opacity': 0.2 }],
    ['path', { d: 'M18 28c2 3 6 4 9 2' }], ['path', { d: 'M6 44h36' }]],
  // a heap of grain with an upward arrow
  yield: [['path', { d: 'M5 42h38' }], ['path', { d: 'M9 42c2-10 8-15 15-15s13 5 15 15', fill: 'currentColor', 'fill-opacity': 0.2 }],
    ['path', { d: 'M24 21V5M18 11l6-6 6 6' }]],
  home: [['path', { d: 'M7 22L24 7l17 15' }], ['path', { d: 'M11 19v22h26V19' }], ['path', { d: 'M20 41V29h8v12' }]],
  history: [['circle', { cx: 24, cy: 25, r: 17 }], ['path', { d: 'M24 15v10l7 5' }]],
  settings: [['path', { d: 'M8 14h32M8 24h32M8 34h32' }], ['circle', { cx: 17, cy: 14, r: 4, fill: 'var(--card)' }],
    ['circle', { cx: 31, cy: 24, r: 4, fill: 'var(--card)' }], ['circle', { cx: 20, cy: 34, r: 4, fill: 'var(--card)' }]],
  back: [['path', { d: 'M30 10L16 24l14 14' }]],
  camera: [['path', { d: 'M5 16h9l4-6h12l4 6h9v24H5z' }], ['circle', { cx: 24, cy: 27, r: 7 }]],
  gallery: [['rect', { x: 6, y: 9, width: 36, height: 30, rx: 3 }], ['path', { d: 'M6 33l11-10 9 8 6-5 10 9' }],
    ['circle', { cx: 32, cy: 18, r: 3 }]],
  pin: [['path', { d: 'M24 44s13-13 13-24a13 13 0 0 0-26 0c0 11 13 24 13 24z' }], ['circle', { cx: 24, cy: 20, r: 5 }]],
  cart: [['path', { d: 'M4 8h6l5 22h21l5-15H13' }], ['circle', { cx: 18, cy: 38, r: 3 }], ['circle', { cx: 33, cy: 38, r: 3 }]],
  check: [['path', { d: 'M9 25l9 9 21-21' }]],
  alert: [['path', { d: 'M24 6L3 42h42z' }], ['path', { d: 'M24 19v11' }], ['circle', { cx: 24, cy: 36, r: 1.6, fill: 'currentColor' }]],
  cross: [['path', { d: 'M12 12l24 24M36 12L12 36' }]],
  chevron: [['path', { d: 'M18 10l14 14-14 14' }]],
  sun: [['circle', { cx: 24, cy: 24, r: 8 }], ['path', { d: 'M24 4v5M24 39v5M4 24h5M39 24h5M10 10l3.5 3.5M34.5 34.5L38 38M10 38l3.5-3.5M34.5 13.5L38 10' }]],
  language: [['path', { d: 'M6 10h20M16 6v4M10 10c1 7 6 12 12 14M22 10c-1 7-6 12-13 15' }], ['path', { d: 'M26 42l8-20 8 20M29 35h10' }]],
};

export function icon(name, { size = 28, label = null, cls = '' } = {}) {
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 48 48');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '2.6');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('class', `ic ${cls}`.trim());
  if (label) { svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', label); }
  else svg.setAttribute('aria-hidden', 'true');
  for (const [tag, attrs] of P[name] || []) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    svg.append(el);
  }
  return svg;
}
