// Original artwork and motion design · Kingsley · CC BY-NC-SA 4.0 · OpenAI-Codex

const chapters = [1, 9, 13, 17, 20, 24];
const layers = new WeakMap();
let serial = 0;

const clamp = n => Math.max(0, Math.min(1, n));
const smooth = n => { const v = clamp(n); return v * v * (3 - 2 * v); };
const beat = (t, start, end) => smooth((t - start) / (end - start));
const mix = (a, b, t) => a + (b - a) * t;
const pulse = (t, at, lead, tail) => beat(t, at - lead, at) * (1 - beat(t, at, at + tail));
const num = n => Number(n.toFixed(6));
const tr = (x, y, scale = 1) => `translate(${num(x)} ${num(y)}) scale(${num(scale)})`;

// All artwork is local. Coordinates are in the composition's design space.
const player = (ghost = false) => ghost ? `
  <path d="M-22-55C-22-73-13-83 0-83S22-73 22-55V-20C22-7 13 0 0 0S-22-7-22-20Z" fill="url(#__ID__ghost)" stroke="#70c8db" stroke-opacity=".8" stroke-width="2"/>
  <path d="M-14-52Q-14-71-3-76M-14-23V-17" fill="none" stroke="#a8ecf4" stroke-opacity=".65" stroke-width="2" stroke-linecap="round"/>` : `
  <ellipse cy="1" rx="30" ry="7" fill="url(#__ID__contact)"/>
  <path d="M-19-56C-19-74-11-84 0-84S19-74 19-56V-20C19-8 11-2 0-2S-19-8-19-20Z" fill="url(#__ID__player)" stroke="#a7faff" stroke-width="2"/>
  <path d="M-12-55Q-12-74 0-78Q12-76 12-56V-25Q12-10 0-8Q-12-10-12-25Z" fill="#fff" opacity=".53"/>
  <path d="M-13-54Q-13-69-6-75M-13-25V-19" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>`;

const target = `
  <ellipse cy="5" rx="61" ry="15" fill="url(#__ID__goldGlow)"/>
  <ellipse rx="38" ry="10" fill="#302c22" stroke="#a97e40" stroke-width="2"/>
  <ellipse cy="-2" rx="28" ry="7" fill="none" stroke="#f4c875" stroke-width="3"/>
  <ellipse cy="-3" rx="8" ry="3" fill="#ffe2a3"/>`;

const keycap = `
  <path d="M-48-19L-38 12Q-35 19-25 21L21 26Q30 26 36 19L49-9Z" fill="url(#__ID__side)" stroke="#315761" stroke-width="2"/>
  <path d="M-48-19Q-45-27-34-29L9-35Q19-36 29-29L47-17Q54-12 47-7L6 5Q-1 7-12 2L-44-11Q-50-14-48-19Z" fill="url(#__ID__top)" stroke="#7ddce4" stroke-width="2"/>
  <path d="M-33-20L9-28Q15-29 21-25L34-16 1-6Q-3-5-9-8Z" fill="#183b47" stroke="#3b8996" stroke-width="1.5"/>`;

function slab() {
  return `<path d="M-126-12L-77-34 118-31 137-11 112 20-105 20Z" fill="url(#__ID__side)" stroke="#244650" stroke-width="2"/>
    <path d="M-126-12L-77-34 118-31 137-11 108 0-105 0Z" fill="url(#__ID__top)" stroke="#477782" stroke-width="2"/>
    <path d="M-104 1H108L135-10" fill="none" stroke="#72eaf1" stroke-width="3" stroke-linecap="round"/>`;
}

const defs = `<defs>
  <linearGradient id="__ID__sky" x2=".15" y2="1"><stop stop-color="#03080c"/><stop offset=".57" stop-color="#081820"/><stop offset="1" stop-color="#102c36"/></linearGradient>
  <radialGradient id="__ID__air"><stop stop-color="#246273" stop-opacity=".65"/><stop offset=".55" stop-color="#153c49" stop-opacity=".28"/><stop offset="1" stop-color="#081820" stop-opacity="0"/></radialGradient>
  <linearGradient id="__ID__side" x2=".2" y2="1"><stop stop-color="#23434e"/><stop offset=".36" stop-color="#10242f"/><stop offset="1" stop-color="#060e15"/></linearGradient>
  <linearGradient id="__ID__top" x2=".8" y2="1"><stop stop-color="#153943"/><stop offset=".52" stop-color="#29616d"/><stop offset="1" stop-color="#12303c"/></linearGradient>
  <linearGradient id="__ID__player" x2=".86" y2="1"><stop stop-color="#fff"/><stop offset=".44" stop-color="#e7ffff"/><stop offset=".8" stop-color="#95dfe9"/><stop offset="1" stop-color="#459aaf"/></linearGradient>
  <linearGradient id="__ID__ghost" x2="1" y2="1"><stop stop-color="#a4f5f8" stop-opacity=".72"/><stop offset=".55" stop-color="#4a9aba" stop-opacity=".65"/><stop offset="1" stop-color="#244d6b" stop-opacity=".36"/></linearGradient>
  <radialGradient id="__ID__contact"><stop stop-color="#c1ffff" stop-opacity=".9"/><stop offset=".38" stop-color="#53dce9" stop-opacity=".5"/><stop offset="1" stop-color="#36bad4" stop-opacity="0"/></radialGradient>
  <radialGradient id="__ID__goldGlow"><stop stop-color="#ffe4a0" stop-opacity=".8"/><stop offset=".45" stop-color="#dca34c" stop-opacity=".32"/><stop offset="1" stop-color="#c68d3a" stop-opacity="0"/></radialGradient>
  <linearGradient id="__ID__gold" x2=".8" y2="1"><stop stop-color="#ffe5ac"/><stop offset=".48" stop-color="#d7a35b"/><stop offset="1" stop-color="#76522e"/></linearGradient>
  <linearGradient id="__ID__route" x2="1" y2=".3"><stop stop-color="#468ea7"/><stop offset=".5" stop-color="#93f1f7"/><stop offset="1" stop-color="#d7ffff"/></linearGradient>
</defs>`;

const monitor = `<g data-part="monitor-land">
    <path d="M-160 24L-101-7 121-7 155 19 124 68-120 68Z" fill="url(#__ID__side)" stroke="#213b47" stroke-width="3"/>
    <path d="M-160 24L-101-7 121-7 155 19 112 35-120 35Z" fill="url(#__ID__top)"/>
    <path d="M-120 35H112L155 19" fill="none" stroke="#77e8ee" stroke-width="3"/>
  </g>
  <g data-part="monitor-player">${player()}</g>
  <g data-part="monitor-mask" fill="#030a10" opacity=".64">
    <rect data-part="mask-top"/><rect data-part="mask-bottom"/><rect data-part="mask-left"/><rect data-part="mask-right"/>
  </g>
  <g data-part="focus-frame" fill="none" stroke="#93f1f7" stroke-linecap="round" stroke-linejoin="round">
    <rect data-part="focus-edge" rx="18" stroke-opacity=".42" stroke-width="2"/>
    <path data-part="focus-corners" stroke-width="5"/>
  </g>
  <g data-part="focus-contact" fill="none" stroke="#a3f6f5"><ellipse rx="32" ry="6" stroke-width="2.5"/><ellipse rx="19" ry="3" stroke-width="2"/></g>`;

const teach = `<path data-part="teach-arc" fill="none" stroke="#305f70" stroke-width="5" stroke-linecap="round"/>
  <path data-part="teach-trace" fill="none" stroke="url(#__ID__route)" stroke-width="5" stroke-linecap="round" pathLength="1" stroke-dasharray="1"/>
  ${[0,1,2].map(i => `<path data-part="key-guide-${i}" fill="none" stroke="#6094a5" stroke-width="2" stroke-dasharray="4 6"/>
  <g data-part="sample-${i}"><circle r="21" fill="url(#__ID__contact)"/><circle r="9" fill="#143b48" stroke="#93f1f7" stroke-width="3"/><circle r="3.5" fill="#e6ffff"/></g>
  <circle data-part="sample-ring-${i}" fill="none" stroke="#c2ffff" stroke-width="2"/>
  <g data-part="key-${i}">${keycap}</g>`).join('')}
  <g data-part="teach-player">${player()}</g>`;

const imitate = `<path data-part="imit-base" fill="none" stroke="#244650" stroke-width="13" stroke-linecap="round"/>
  <path data-part="imit-human" fill="none" stroke="url(#__ID__route)" stroke-width="5" stroke-linecap="round"/>
  <path data-part="imit-model" fill="none" stroke="#4c9fbd" stroke-width="5" stroke-linecap="round"/>
  <path data-part="imit-gap" fill="none" stroke="#e4b973" stroke-width="2.5" stroke-dasharray="5 6"/>
  <g data-part="imit-human-player">${player()}</g>
  <g data-part="imit-model-player">${player(true)}</g>
  <g data-part="imit-target">${target}</g>
  <ellipse data-part="imit-contact" fill="none" stroke="#ffe0a1" stroke-width="2.5"/>`;

const assist = `<g data-part="ai-source">${slab()}</g>
  <path data-part="ai-link" fill="none" stroke="#67d8e3" stroke-width="3" stroke-dasharray="8 8"/>
  <g data-part="ai-review">
    <path d="M-10-83L10-93 10 70-10 80Z" fill="url(#__ID__side)" stroke="#416675" stroke-width="2"/>
    <path d="M-10-83L-21-88-21 74-10 80Z" fill="url(#__ID__top)" stroke="#66c4d0" stroke-width="2"/>
    <path d="M-29-87L-29 74" stroke="#e5b66d" stroke-width="3" stroke-linecap="round"/>
  </g>
  <g data-part="ai-label">
    <path d="M-55-19L29-25 55-8 50 12-35 20-55 5Z" fill="url(#__ID__side)" stroke="#497781" stroke-width="2"/>
    <path d="M-55-19L29-25 55-8-35 3Z" fill="url(#__ID__top)" stroke="#83e7eb" stroke-width="2"/>
    <path d="M-29-13L-11-15 1-7-17-5Z" fill="url(#__ID__gold)"/>
    <path d="M8-17L23-19 35-12 20-10Z" fill="#77dce5"/>
  </g>`;

const data = `<g data-part="data-case">
    <path d="M-157-5L-85-39 144-32 161-8 147 81-113 84-157 52Z" fill="url(#__ID__side)" stroke="#385865" stroke-width="3"/>
    <path d="M-157-5L-85-39 144-32 161-8 99 17-113 15Z" fill="url(#__ID__top)" stroke="#598490" stroke-width="2"/>
    <path d="M-113 16L99 18 160-8" fill="none" stroke="#8beaf0" stroke-width="4"/>
    <path d="M-100 58L89 60" stroke="#23434e" stroke-width="3"/>
  </g>
  <g data-part="data-demo">
    <path d="M-110-3L-53-30 110-26 119-9 59 17-105 13Z" fill="url(#__ID__side)" stroke="#497686" stroke-width="2"/>
    <path d="M-110-3L-53-30 110-26 59-1Z" fill="url(#__ID__top)" stroke="#74dce4" stroke-width="2"/>
    <path d="M-76-8Q-30-36 38-12" fill="none" stroke="#93f1f7" stroke-width="3"/>
    <g fill="#c2ffff"><circle cx="-66" cy="-13" r="4"/><circle cx="-22" cy="-21" r="4"/><circle cx="29" cy="-15" r="4"/></g>
  </g>
  <g data-part="data-model">
    <path d="M-94-4L-41-28 96-24 104-8 49 15-89 12Z" fill="url(#__ID__side)" stroke="#396879" stroke-width="2"/>
    <path d="M-94-4L-41-28 96-24 49-1Z" fill="url(#__ID__ghost)" stroke="#7bbacf" stroke-width="2"/>
    <path d="M-54-9L-16-23 45-20 8-6Z" fill="none" stroke="#b3e8ef" stroke-width="2"/>
  </g>
  <g data-part="data-log">
    <path d="M-35-26L15-32 36-19 34 29-18 36-35 23Z" fill="url(#__ID__side)" stroke="#526671" stroke-width="2"/>
    <path d="M-35-26L-18-14 36-20 15-32Z" fill="#2c434b"/>
    <path d="M-11 0L21-4M-11 9L21 5M-11 18L11 15" stroke="#77949e" stroke-width="2" stroke-linecap="round"/>
  </g>`;

const returnScene = `<path data-part="return-arc" fill="none" stroke="#326374" stroke-width="7" stroke-linecap="round"/>
  <path data-part="return-trace" fill="none" stroke="url(#__ID__route)" stroke-width="4" stroke-linecap="round" pathLength="1" stroke-dasharray="1"/>
  <g data-part="return-case">${slab()}</g>
  <g data-part="return-model">${slab()}</g>
  <path data-part="return-link" fill="none" stroke="#f1c77d" stroke-width="3" stroke-linecap="round"/>
  <g data-part="return-target">${target}</g>
  <ellipse data-part="return-contact" fill="none" stroke="#ffe0a1" stroke-width="2.5"/>`;

const scenes = [monitor, teach, imitate, assist, data, returnScene];

// Quiet, chapter-specific scenery keeps the object in the foreground.
const scenery = [
  `<path d="M0 354L170 317 311 333 503 292 695 313 851 282 1000 300V500H0Z" fill="#142c36" opacity=".55"/><path d="M0 402L221 363 412 381 662 340 1000 360V500H0Z" fill="#0a1922" opacity=".7"/>`,
  `<path d="M0 382Q250 309 501 339T1000 313V500H0Z" fill="#12303a" opacity=".5"/><path d="M0 421Q280 355 515 383T1000 360" fill="none" stroke="#315361" stroke-opacity=".4" stroke-width="2"/>`,
  `<path d="M0 365L220 321 425 348 640 307 830 329 1000 292V500H0Z" fill="#102a35" opacity=".6"/><path d="M0 412L270 365 505 393 760 346 1000 362" fill="none" stroke="#355769" stroke-opacity=".42" stroke-width="2"/>`,
  `<path d="M0 345L200 310 390 329 620 293 820 307 1000 282V500H0Z" fill="#152d37" opacity=".5"/><path d="M0 422L230 374 410 392 700 343 1000 359V500H0Z" fill="#0a1920" opacity=".55"/>`,
  `<path d="M0 396L184 348 394 359 602 321 807 339 1000 309V500H0Z" fill="#13303b" opacity=".56"/><path d="M0 433L235 393 458 407 715 365 1000 378" fill="none" stroke="#365564" stroke-opacity=".4" stroke-width="2"/>`,
  `<path d="M0 371L192 333 366 350 574 311 786 329 1000 285V500H0Z" fill="#132c38" opacity=".56"/><path d="M0 425L234 377 459 395 705 350 1000 370V500H0Z" fill="#0a1921" opacity=".6"/>`
];

export function createCinema(doc) {
  const layer = doc.createElement('div');
  layer.className = 'tour-cinema';
  layer.setAttribute('aria-hidden', 'true');
  const id = `sp-cin-${++serial}-`;
  layer.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false" viewBox="0 0 1000 500" preserveAspectRatio="xMidYMid meet" style="display:block;width:100%;height:100%">
    ${defs}
    <rect data-part="back" width="1000" height="500" fill="url(#__ID__sky)"/>
    <ellipse data-part="air" cx="500" cy="260" rx="430" ry="225" fill="url(#__ID__air)"/>
    <g data-part="composition">${scenes.map((s, i) => `<g data-scene="${i}" display="none"><g data-part="scenery-${i}">${scenery[i]}</g>${s}</g>`).join('')}</g>
  </svg>`.replaceAll('__ID__', id);
  const svg = layer.querySelector('svg');
  const parts = new Map();
  for (const el of svg.querySelectorAll('[data-part]')) parts.set(el.getAttribute('data-part'), el);
  const groups = [...svg.querySelectorAll('[data-scene]')];
  layers.set(layer, { svg, parts, groups });
  return layer;
}

// The stage changes its layout for portrait screens. All positions are derived
// from the supplied frame, including when seeking backwards or repainting.
function stage(width, height) {
  const vw = Number.isFinite(width) && width > 0 ? Math.max(1, Math.min(100000, width)) : 1000;
  const vh = Number.isFinite(height) && height > 0 ? Math.max(1, Math.min(100000, height)) : 500;
  // Reflow into a safe column. The right rail belongs to the external controls.
  const inset = Math.min(8, vw * .03, vh * .08);
  const rail = Math.min(vw * .24, vw >= 900 ? 104 : 56);
  const safeW = Math.max(1, vw - inset - rail - 2);
  const safeH = Math.max(1, vh - inset * 2);
  const portrait = safeH > safeW * .78;
  const bw = portrait ? 600 : 1000;
  const scale = safeW / bw;
  const bh = Math.min(safeH / scale, portrait ? 1200 : 750);
  return { vw, vh, bw, bh, portrait, scale, x: inset, y: (vh - bh * scale) / 2 };
}

export function paintCinema(layer, state) {
  const cache = layers.get(layer);
  if (!cache) return;
  const { svg, parts, groups } = cache;
  const scene = chapters.indexOf(state.index);
  for (let i = 0; i < groups.length; i++) groups[i].setAttribute('display', i === scene ? 'inline' : 'none');
  if (scene < 0) return;
  const s = stage(state.width, state.height);
  const { vw, vh, bw, bh, portrait } = s;
  const put = (key, attrs) => {
    const el = parts.get(key);
    for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, typeof value === 'number' ? String(num(value)) : value);
  };
  const move = (key, x, y, scale = 1) => put(key, { transform: tr(x, y, scale) });
  svg.setAttribute('viewBox', `0 0 ${num(vw)} ${num(vh)}`);
  put('back', { width: vw, height: vh });
  put('air', { cx: vw * .5, cy: vh * .52, rx: vw * .55, ry: vh * .52 });
  put('composition', { transform: tr(s.x, s.y, s.scale) });
  // Scenery remains full-bleed while the foreground reflows independently.
  for (let i = 0; i < groups.length; i++) put(`scenery-${i}`, {
    transform: `translate(${num(-s.x / s.scale)} ${num(-s.y / s.scale)}) scale(${num(vw / (1000*s.scale))} ${num(vh / (500*s.scale))})`
  });
  const raw = state.still ? .72 : Number.isFinite(state.time) ? clamp(state.time / (state.index === 9 ? 1800 : 2550)) : clamp(Number.isFinite(state.t) ? state.t : 0);
  const t = clamp(raw / .82);
  const px = n => n * bw;
  const py = n => n * bh;
  const k = Math.min(portrait ? 1.1 : 1.15, bh / 460, bw / 550);

  if (scene === 0) {
    // A broad platform resolves into a framed view of the player.
    const f = beat(t, .02, .76);
    const x = px(.48), y = py(.68);
    const landScale = Math.min(k * (1.7 - .25 * f), (x-6)/160, (bw-x-6)/155, (bh-y-12*k-6)/68);
    move('monitor-land', x, y + 12 * k, Math.max(0, landScale));
    move('monitor-player', x, y, k * (1.12 + .12 * f));
    const fw = Math.min(bw-16, mix(bw * .84, 150 * k, f)), fh = Math.min(bh-16, mix(bh * .78, 142 * k, f));
    const fx = Math.max(8, Math.min(bw-fw-8, x-fw/2)), fy = Math.max(8, Math.min(bh-fh-8, y-fh+18*k));
    const left = Math.max(0, fx), top = Math.max(0, fy), right = Math.min(bw, fx + fw), bottom = Math.min(bh, fy + fh);
    put('mask-top', { x: 0, y: 0, width: bw, height: top });
    put('mask-bottom', { x: 0, y: bottom, width: bw, height: bh - bottom });
    put('mask-left', { x: 0, y: top, width: left, height: Math.max(0, bottom - top) });
    put('mask-right', { x: right, y: top, width: bw - right, height: Math.max(0, bottom - top) });
    put('focus-edge', { x: fx, y: fy, width: fw, height: fh });
    const c = 22 * k;
    put('focus-corners', { d: `M${num(fx)} ${num(fy+c)}V${num(fy+12)}Q${num(fx)} ${num(fy)} ${num(fx+12)} ${num(fy)}H${num(fx+c)} M${num(fx+fw-c)} ${num(fy)}H${num(fx+fw-12)}Q${num(fx+fw)} ${num(fy)} ${num(fx+fw)} ${num(fy+12)}V${num(fy+c)} M${num(fx)} ${num(fy+fh-c)}V${num(fy+fh-12)}Q${num(fx)} ${num(fy+fh)} ${num(fx+12)} ${num(fy+fh)}H${num(fx+c)} M${num(fx+fw-c)} ${num(fy+fh)}H${num(fx+fw-12)}Q${num(fx+fw)} ${num(fy+fh)} ${num(fx+fw)} ${num(fy+fh-12)}V${num(fy+fh-c)}` });
    const ripple = pulse(t, .76, .12, .23);
    put('focus-contact', { transform: tr(x, y+3*k, k*(.75+.45*f)), opacity: .22+.65*ripple });
  } else if (scene === 1) {
    // Three key presses become samples along one continuous jump.
    const x0 = px(.15), x1 = px(.85), y0 = py(.68), y1 = py(.61), cx = px(.5), cy = py(-.06);
    const arc = `M${num(x0)} ${num(y0)}Q${num(cx)} ${num(cy)} ${num(x1)} ${num(y1)}`;
    put('teach-arc', { d: arc });
    put('teach-trace', { d: arc, 'stroke-dashoffset': 1 - t });
    const at = u => ({ x: (1-u)**2*x0+2*(1-u)*u*cx+u*u*x1, y: (1-u)**2*y0+2*(1-u)*u*cy+u*u*y1 });
    [0.08, .5, .92].forEach((u, i) => {
      const p = at(u), on = beat(t, u-.045, u+.025);
      const press = pulse(t, u-.025, .10, .17);
      const keyY = p.y + (portrait ? 94 : 80)*k + 13*k*press;
      move(`sample-${i}`, p.x, p.y, k * (.72 + .28 * on));
      put(`sample-${i}`, { opacity: .34 + .66 * on });
      put(`key-guide-${i}`, { d: `M${num(p.x)} ${num(p.y+15*k)}V${num(keyY-27*k)}`, opacity: .18+.46*press });
      put(`sample-ring-${i}`, { cx: p.x, cy: p.y, r: k*(10+12*press), opacity: press*.8 });
      move(`key-${i}`, p.x, keyY, k*.84);
    });
    const p = at(t);
    move('teach-player', p.x, p.y, k * .62);
  } else if (scene === 2) {
    // The two traces share a start; the model's second arc diverges.
    const x0 = px(.13), x1 = px(.86), y0 = py(.69), y1 = py(.59), cx = px(.52), cy = py(-.05);
    const split = beat(t, .25, .82), endY = y1 + py(.22) * split;
    const human = `M${num(x0)} ${num(y0)}Q${num(cx)} ${num(cy)} ${num(x1)} ${num(y1)}`;
    const model = `M${num(x0)} ${num(y0)}Q${num(cx)} ${num(cy + py(.18)*split)} ${num(x1)} ${num(endY)}`;
    put('imit-base', { d: human, opacity: .65 });
    put('imit-human', { d: human, pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1 - t });
    put('imit-model', { d: model, pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1 - t });
    const u = t, q = (a,b,c) => (1-u)**2*a+2*(1-u)*u*b+u*u*c;
    const hx = q(x0,cx,x1), hy = q(y0,cy,y1), my = q(y0,cy+py(.18)*split,endY);
    move('imit-human-player', hx, hy, k * .78);
    move('imit-model-player', hx, my, k * .78);
    put('imit-gap', { d: `M${num(hx+25*k)} ${num(hy-10*k)}L${num(hx+25*k)} ${num(my-10*k)}`, opacity: split });
    move('imit-target', x1, y1 + 5*k, k);
    put('imit-contact', { cx: x1, cy: y1+5*k, rx: k*(38+15*split), ry: k*(8+3*split), opacity: .25+.55*split });
  } else if (scene === 3) {
    // A suggested label lifts from the example and stops at the review gate.
    const x = portrait ? px(.46) : px(.32), y = portrait ? py(.65) : py(.65);
    const gx = portrait ? px(.5) : px(.75), gy = portrait ? py(.27) : py(.48);
    const a = beat(t, .04, .76);
    move('ai-source', x, y, k * 1.15);
    move('ai-review', gx, gy, k * 1.15);
    const lx = mix(x + 18*k, gx - 65*k, a), ly = mix(y - 28*k, gy + 3*k, a) - Math.sin(a*Math.PI)*40*k;
    put('ai-link', { d: `M${num(x+15*k)} ${num(y-18*k)}Q${num(lx)} ${num(ly-30*k)} ${num(lx)} ${num(ly)}` });
    move('ai-label', lx, ly, k * .88);
  } else if (scene === 4) {
    // The example and model settle into the case; the log stays outside.
    const x = portrait ? px(.43) : px(.43), y = portrait ? py(.73) : py(.68);
    const a = beat(t, .04, .75), b = beat(t, .18, .82);
    move('data-case', x, y, k * 1.25);
    move('data-demo', x - 10*k, y - 38*k - (1-a)*100*k, k * 1.12);
    move('data-model', x - 4*k, y - 62*k - (1-b)*155*k, k * 1.06);
    move('data-log', portrait ? px(.82) : px(.81), portrait ? py(.36) : py(.51), k * .94);
  } else {
    // Pull back from stored pieces to the shared arc and destination.
    const a = beat(t, .02, .79), x0 = px(.15), x1 = px(.85), y0 = py(.7), y1 = py(.61);
    const arc = `M${num(x0)} ${num(y0)}Q${num(px(.5))} ${num(py(-.04))} ${num(x1)} ${num(y1)}`;
    put('return-arc', { d: arc });
    put('return-trace', { d: arc, 'stroke-dashoffset': 1 - a });
    const x = mix(px(.46), x0, a), y = mix(py(.52), y0, a), sc = k * mix(1.15, .68, a);
    move('return-case', x, y, sc);
    const mx = mix(px(.54), px(.55), a), my = mix(py(.4), py(.22), a);
    move('return-model', mx, my, k * mix(.95, .64, a));
    put('return-link', { d: `M${num(x+35*k)} ${num(y-20*k)}Q${num(mx-32*k)} ${num(my-28*k)} ${num(mx)} ${num(my)}`, opacity: .35 + .65*a });
    move('return-target', x1, y1 + 5*k, k);
    put('return-contact', { cx: x1, cy: y1+5*k, rx: k*(35+19*a), ry: k*(7+4*a), opacity: a*.8 });
  }
}
