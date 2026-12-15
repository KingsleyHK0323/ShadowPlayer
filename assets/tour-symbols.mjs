// Original compact tour symbols © Kingsley · CC BY-NC-SA 4.0
// Code: PolyForm Noncommercial License · OpenAI-Codex_VS_Designer

const ns = 'http://www.w3.org/2000/svg';
const cache = new WeakMap();
const cyan = '#9af2f5', dim = '#528b9a', gold = '#f1c578';
const ink = '#102630', face = '#1d414d', pale = '#e0ffff';
const kinds = ['manual', 'ai', 'package', 'rule', 'safety'];

function element(doc, parent, tag, attrs) {
  const el = doc.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
  parent.appendChild(el);
  return el;
}
function shape(doc, parent, tag, attrs) { return element(doc, parent, tag, attrs); }
function path(doc, parent, d, fill = 'none', stroke = 'none', width = 2) {
  return shape(doc, parent, 'path', { d, fill, stroke, 'stroke-width': width,
    'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
}
function box(doc, parent, x, y, width, height, fill, stroke = 'none', radius = 5) {
  return shape(doc, parent, 'rect', { x, y, width, height, rx: radius, fill,
    stroke, 'stroke-width': 2.5 });
}
function circle(doc, parent, x, y, r, fill, stroke = 'none', width = 2) {
  return shape(doc, parent, 'circle', { cx: x, cy: y, r, fill, stroke, 'stroke-width': width });
}
function part(doc, parent, parts, key, x = 0, y = 0) {
  const el = element(doc, parent, 'g', {
    'data-symbol-part': key, transform: 'translate(' + x + ' ' + y + ')'
  });
  parts.set(key, el);
  return el;
}
function visible(el, on) { el.setAttribute('visibility', on ? 'visible' : 'hidden'); }
function strength(el, value) { el.setAttribute('opacity', String(value)); }

// All symbols use the same 76 by 66 local area, centred on their parent.
function keyboard(doc, g) {
  box(doc, g, -36, -23, 72, 46, ink, cyan, 7);
  for (const y of [-14, -3]) for (const x of [-26, -13, 0, 13, 26])
    box(doc, g, x - 4, y, 8, 6, face, dim, 2);
  box(doc, g, -17, 10, 34, 6, cyan, 'none', 3);
}
function samples(doc, g) {
  path(doc, g, 'M-35 19Q-4 -36 35 8', 'none', cyan, 3.5);
  for (const [x, y] of [[-32, 15], [-2, -8], [32, 5]]) {
    circle(doc, g, x, y, 5, ink, cyan, 2.5);
    circle(doc, g, x, y, 1.7, pale);
  }
}
function imitation(doc, g) {
  path(doc, g, 'M-35 15Q-5 -33 35 -12', 'none', cyan, 3.5);
  path(doc, g, 'M-35 15Q-2 -22 35 14', 'none', dim, 3.5);
  circle(doc, g, -33, 15, 4, pale);
  circle(doc, g, 34, -12, 4, cyan);
  circle(doc, g, 34, 14, 4, gold);
}
function bubble(doc, g) {
  path(doc, g, 'M-34 -24H28Q35 -24 35 -17V12Q35 19 28 19H-9L-25 31V19H-34Q-38 19 -38 12V-17Q-38 -24 -34 -24Z', face, cyan, 3);
  path(doc, g, 'M-25 -10H22M-25 0H15M-25 10H1', 'none', pale, 3);
}
function photo(doc, g) {
  box(doc, g, -35, -25, 70, 50, ink, cyan, 5);
  circle(doc, g, 16, -12, 5, gold);
  path(doc, g, 'M-29 17L-12 -5 0 8 11 -1 29 17Z', face, cyan, 2.5);
}
function documentIcon(doc, g) {
  path(doc, g, 'M-23 -30H9L24 -15V29H-23Z', face, cyan, 2.5);
  path(doc, g, 'M9 -30V-15H24M-12 -4H12M-12 5H12M-12 14H5', 'none', pale, 2.5);
  path(doc, g, 'M-12 -16L-17 -12 -12 -8M10 -16L15 -12 10 -8', 'none', gold, 2.5);
}
function folder(doc, g) {
  path(doc, g, 'M-35 -19H-9L-3 -26H15L22 -19H34V22H-35Z', face, cyan, 2.5);
  path(doc, g, 'M-35 -8H35L28 24H-30Z', ink, cyan, 3);
  path(doc, g, 'M-23 2H18', 'none', dim, 2.5);
}
function archive(doc, g) {
  box(doc, g, -25, -29, 50, 58, face, cyan, 6);
  path(doc, g, 'M0 -23V15M-5 -18H5M-5 -10H5M-5 -2H5M-5 6H5', 'none', gold, 2.5);
  box(doc, g, -5, 13, 10, 9, ink, gold, 3);
}
function key(doc, g) {
  path(doc, g, 'M-29 4L-23 19 18 24 29 10 29 -2Z', face, dim, 2.5);
  path(doc, g, 'M-29 4L-19 -13 22 -12 29 -2 18 9 -23 8Z', ink, cyan, 3);
  path(doc, g, 'M-13 -3H13', 'none', pale, 3);
}
function stop(doc, g) {
  path(doc, g, 'M-14 -27H14L27 -14V14L14 27H-14L-27 14V-14Z', ink, gold, 3);
  box(doc, g, -11, -11, 22, 22, gold, 'none', 3);
}
function focus(doc, g) {
  path(doc, g, 'M-31 -8V-24H-15M15 -24H31V-8M-31 8V24H-15M15 24H31V8', 'none', cyan, 3);
  path(doc, g, 'M-9 -9L9 9M9 -9L-9 9', 'none', gold, 3);
}
function tile(doc, g, selected = false) {
  box(doc, g, -51, -47, 102, 94, ink, selected ? cyan : dim, 9);
  path(doc, g, 'M-39 38H39', 'none', selected ? gold : dim, 2);
}

function build(svg) {
  const doc = svg.ownerDocument;
  const parts = new Map();
  const root = element(doc, svg, 'g', { 'data-tour-symbols': '', 'aria-hidden': 'true',
    'pointer-events': 'none', opacity: '0' });
  box(doc, root, 0, 0, 480, 220, '#07151d', 'none', 9);
  path(doc, root, 'M8 158Q117 137 239 153T472 145V208H8Z', '#0d222d');
  path(doc, root, 'M18 201H104M376 201H462', 'none', '#25414d', 1.5);
  const scenes = new Map();
  for (const kind of kinds) {
    const g = part(doc, root, parts, 'kind-' + kind);
    scenes.set(kind, g);
    g.setAttribute('display', 'none');
  }
  {
    const g = scenes.get('manual');
    for (const [i, x, icon] of [[0, 106, keyboard], [1, 240, samples], [2, 374, imitation]]) {
      const p = part(doc, g, parts, 'manual-' + i, x, 108);
      tile(doc, p, i === 0); icon(doc, p);
    }
    const p = part(doc, g, parts, 'manual-no-input', 240, 181);
    path(doc, p, 'M-21 0H18M10 -7L18 0 10 7M-12 11L11 -12', 'none', gold, 3);
  }
  {
    const g = scenes.get('ai');
    const a = part(doc, g, parts, 'ai-text', 145, 100);
    tile(doc, a, true); bubble(doc, a);
    const b = part(doc, g, parts, 'ai-vision', 335, 100);
    tile(doc, b); photo(doc, b);
    const c = part(doc, g, parts, 'ai-confirm', 240, 180);
    path(doc, c, 'M-74 0H-19M19 0H74M-8 8V-8H8V8Z', 'none', gold, 3);
  }
  {
    const g = scenes.get('package');
    const a = part(doc, g, parts, 'pkg-folder', 113, 105); folder(doc, a);
    const b = part(doc, g, parts, 'pkg-manifest', 235, 105); documentIcon(doc, b);
    const c = part(doc, g, parts, 'pkg-samples', 357, 105); documentIcon(doc, c);
    const z = part(doc, g, parts, 'pkg-zip', 240, 105);
    z.setAttribute('transform', 'translate(240 105) scale(1.8)'); archive(doc, z);
    const v = part(doc, g, parts, 'pkg-validate', 240, 105);
    v.setAttribute('transform', 'translate(240 105) scale(1.65)');
    path(doc, v, 'M-25 -32H8L25 -15V32H-25Z M8 -32V-15H25', face, cyan, 2.5);
    path(doc, v, 'M-14 6L-4 16 15 -6', 'none', gold, 3.5);
    const l = part(doc, g, parts, 'pkg-log', 240, 105);
    l.setAttribute('transform', 'translate(240 105) scale(1.65)');
    path(doc, l, 'M-24 -27H-30L-34 -18V-7L-40 0 -34 7V18L-30 27H-24M24 -27H30L34 -18V-7L40 0 34 7V18L30 27H24', 'none', cyan, 2.5);
    path(doc, l, 'M-17 -15H13M-17 -5H9M-17 5H0M-17 15H-2', 'none', pale, 2.5);
    circle(doc, l, 12, 12, 9, ink, gold, 2.5);
    path(doc, l, 'M12 6V12L17 15', 'none', gold, 2);
  }
  {
    const g = scenes.get('rule');
    const p = part(doc, g, parts, 'rule-base', 0, 0);
    path(doc, p, 'M48 151H128V110H228V151H328V86H431', 'none', '#7195a7', 4);
    for (const [x, y] of [[48, 151], [128, 110], [228, 151], [328, 86], [431, 86]])
      circle(doc, p, x, y, 4, ink, '#7195a7', 2);
    const a = part(doc, g, parts, 'rule-path', 0, 0);
    path(doc, a, 'M48 151H128V110H228V151H328V86H431', 'none', '#9bb8c8', 4);
    const b = part(doc, g, parts, 'rule-learned', 0, 0);
    path(doc, b, 'M48 151Q88 73 128 110T228 151T328 86Q381 48 431 67', 'none', cyan, 4);
    circle(doc, b, 431, 67, 5, gold);
  }
  {
    const g = scenes.get('safety');
    for (const [i, x, icon] of [[0, 106, key], [1, 240, stop], [2, 374, focus]]) {
      const p = part(doc, g, parts, 'safe-' + i, x, 105);
      tile(doc, p); icon(doc, p);
    }
    const p = part(doc, g, parts, 'safe-stopped', 240, 181);
    path(doc, p, 'M-55 0H55M-8 -7V7M8 -7V7', 'none', gold, 3);
  }
  return { root, scenes, parts, last: '' };
}

function recover(root) {
  const parts = new Map();
  for (const el of root.querySelectorAll('[data-symbol-part]'))
    parts.set(el.getAttribute('data-symbol-part'), el);
  const scenes = new Map(kinds.map(kind => [kind, parts.get('kind-' + kind)]));
  return { root, parts, scenes, last: '' };
}

export function paintCompactSymbols(svg, kind) {
  if (!svg || !svg.ownerDocument || !kinds.includes(kind)) {
    const old = svg && cache.get(svg);
    if (old) strength(old.root, 0);
    return;
  }
  let art = cache.get(svg);
  if (!art) {
    const existing = svg.querySelector(':scope > [data-tour-symbols]');
    art = existing ? recover(existing) : build(svg);
    cache.set(svg, art);
  }
  const figure = svg.closest('[data-sim-visual]');
  const step = Math.max(0, Math.min(2, Number(figure?.dataset.step) || 0));
  const variant = figure?.dataset.simKind || '';
  const log = svg.querySelector('[data-tour-log]');
  const hasLog = log?.style?.visibility === 'visible';
  const shown = selector => svg.querySelector(selector)?.style?.visibility === 'visible';
  const packageView = kind === 'package'
    ? [shown('[data-art-files]'), shown('[data-art-zip]'), shown('[data-art-validation]')]
    : [];
  // Mirror the source controls' visual state when those groups are present.
  const marked = (selector, name, fallback) => {
    const source = svg.querySelector(selector);
    return source ? (source.getAttribute('class') || '').split(/\s+/).includes(name) : fallback;
  };
  const manual = kind === 'manual' ? ['manual', 'teach', 'imitate'].map(name =>
    marked('[data-art-mode="' + name + '"]', 'is-current', name === 'manual')) : [];
  const safety = kind === 'safety' ? ['key', 'stop', 'focus'].map((name, i) =>
    marked('[data-art-' + name + '-card]', 'is-current', i === step)) : [];
  const ai = kind === 'ai' ? ['text', 'vision'].map((name, i) =>
    marked('[data-art-' + name + '-card]', 'is-selected', i === 0)) : [];
  const keyState = [kind, step, variant, hasLog, ...packageView, ...manual, ...safety, ...ai].join('|');
  strength(art.root, 1);
  // updateArt may append the source log after this layer on a later seek.
  if (svg.lastElementChild !== art.root) svg.appendChild(art.root);
  if (art.last === keyState) return;
  art.last = keyState;
  const p = key => art.parts.get(key);
  const on = (key, value) => visible(p(key), value);
  for (const [name, el] of art.scenes) el.setAttribute('display', name === kind ? 'inline' : 'none');
  if (kind === 'manual') {
    for (let i = 0; i < 3; i++) strength(p('manual-' + i), manual[i] ? 1 : .6);
    on('manual-no-input', step >= 2);
  } else if (kind === 'ai') {
    strength(p('ai-text'), ai[0] ? 1 : .65);
    strength(p('ai-vision'), ai[1] ? 1 : .65);
    on('ai-confirm', step >= 2);
  } else if (kind === 'package') {
    // updateArt applies packageFrame's visibility to the source groups.
    const [files, zip, validation] = packageView;
    on('pkg-folder', files);
    on('pkg-manifest', files);
    on('pkg-samples', files);
    on('pkg-zip', zip);
    on('pkg-validate', validation);
    on('pkg-log', hasLog);
    strength(p('pkg-manifest'), step === 0 ? 1 : .85);
    strength(p('pkg-samples'), step >= 1 ? 1 : .8);
  } else if (kind === 'rule') {
    on('rule-path', step >= 1);
    on('rule-learned', step >= 2);
  } else if (kind === 'safety') {
    for (let i = 0; i < 3; i++) strength(p('safe-' + i), safety[i] ? 1 : .58);
    on('safe-stopped', step >= 1);
  }
}
