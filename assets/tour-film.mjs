// Deterministic film timing and original route artwork. OpenAI-Codex.
import { scenes, sceneDuration, sceneAt } from "./tour-scenes.mjs?v=20261215-1";

export const filmVersion = "20261215-8";
const clamp = (n, a, b) => Math.min(b, Math.max(a, n));
const ease = (n) => n * n * (3 - 2 * n);
const beats = {
  hero: [0, 2000, 5000, 9000],
  teach: [0, 2000, 9000],
  boundary: [0, 3000, 7000, 10000],
  default: [0, 4000, 8000]
};
const kinds = [
  "hero", "home", "boundary", "boundary", "boundary", "boundary", "boundary", "rule", "safety",
  "teach", "teach", "teach", "teach", "imitate", "imitate", "imitate", "imitate",
  "ai", "ai", "ai", "data", "data", "data", "data", "docs", "docs", "docs", "docs", "docs"
];
export function filmAt(position, reduced = false) {
  const end = scenes.length * sceneDuration;
  const time = clamp(Number.isFinite(position) ? position : 0, 0, end);
  const index = sceneAt(time);
  const local = time >= end ? sceneDuration : time - index * sceneDuration;
  const kind = kinds[index];
  const marks = index >= 10 && index <= 12 ? beats.default : beats[kind] || beats.default;
  let shot = marks.length - 1;
  while (shot > 0 && local < marks[shot]) shot--;
  const stop = marks[shot + 1] ?? sceneDuration;
  const fraction = clamp((local - marks[shot]) / (stop - marks[shot]), 0, 1);
  const cue = Math.min(2, shot);
  return {
    index, kind, shot, cue, time: local, fraction, still: reduced, motion: reduced ? 1 : ease(fraction),
    key: "s" + String(index + 1).padStart(2, "0") + "abc"[cue],
    art: index === 0 || (index === scenes.length - 1 && local >= 7000)
  };
}

// A visual bridge uses the same clock as the captions and controls.
const cinemaScenes = new Map([[1, 2550], [9, 1800], [13, 2550], [17, 2550], [20, 2550], [24, 2550]]);
export function cinemaCue(state) {
  const duration = cinemaScenes.get(state.index);
  if (!duration) return { visible: false, t: .72, opacity: 0 };
  const t = state.still ? .72 : clamp(state.time / duration, 0, 1);
  const opacity = state.still ? Number(state.time < duration) : 1 - ease(clamp((t - .82) / .18, 0, 1));
  return { visible: state.time < duration, t, opacity };
}

// Reserve room for the real source before adding a visual composition.
export function illustrationLayout(state, width, height) {
  const active = [1, 17, 24, 25, 27].includes(state.index) ||
    (state.index === 9 && [0, 2].includes(state.shot)) ||
    (state.index === 26 && state.shot === 2) ||
    (state.index === 28 && state.shot < 2);
  // Keep the final source composition underneath the one-second art dissolve.
  const covered = state.art && !(state.index === 28 && state.time < 8000);
  if (!active || covered || !(width > 0 && height > 0)) return "text";
  const usable = width - (width >= 520 && height <= 350 ? 60 : Math.min(96, Math.max(48, width * .07)) + 16);
  if (usable >= 680 && height >= 250) return "split";
  if (usable >= 220 && height >= 320) return "stack";
  return "text";
}

// Each subject has its own shot rhythm. The hold leaves time to read the source.
const lenses = {
  home: [1.025, 1.045, 1.015], boundary: [1.015, 1.06, 1.025],
  teach: [1.02, 1.07, 1.025], imitate: [1.015, 1.045, 1.015],
  ai: [1.02, 1.045, 1.02], data: [1.015, 1.035, 1.02],
  docs: [1.01, 1.025, 1.01], rule: [1.02, 1.05, 1.02], safety: [1.01, 1.035, 1.01]
};
export function cameraMotion(state) {
  if (state.still || state.kind === "hero") return 1;
  const lens = lenses[state.kind] || lenses.docs;
  const shot = Math.min(2, state.shot);
  const from = shot === 0 ? 1 : lens[shot - 1];
  const to = lens[shot];
  const travel = ease(clamp((state.fraction - .08) / .66, 0, 1));
  return from + (to - from) * travel;
}

// Keep selected source content visible and prevent exposed iframe edges.
export function cameraTransform(width, height, box, requested, inset = 4) {
  const neutral = { scale: 1, x: 0, y: 0 };
  if (!box || ![width, height, requested, inset, box.left, box.right, box.top, box.bottom].every(Number.isFinite) ||
      !(width > 0 && height > 0 && requested >= 1 && inset >= 0) ||
      box.left < inset || box.top < inset || box.right > width - inset || box.bottom > height - inset ||
      box.right < box.left || box.bottom < box.top) return neutral;
  // Limit the lens to the largest scale that can contain the complete focus
  // rectangle. The source is already inside the inset at scale 1, so every
  // smaller scale remains feasible without exposing an iframe edge.
  const limit = (size, span) => span > 0 ? (size - 2 * inset) / span : Infinity;
  const scale = Math.min(requested, limit(width, box.right - box.left), limit(height, box.bottom - box.top));
  if (!(scale >= 1)) return neutral;
  const place = (size, start, end, scale) => {
    const low = Math.max(size * (1 - scale), inset - start * scale);
    const high = Math.min(0, size - inset - end * scale);
    // At the limit, rounding can make the bounds differ by a few ulps.
    return low <= high + 1e-8 ? clamp(size / 2 - (start + end) * scale / 2, low, Math.max(low, high)) : null;
  };
  const x = place(width, box.left, box.right, scale);
  const y = place(height, box.top, box.bottom, scale);
  return x === null || y === null ? neutral : { scale, x, y };
}

export function closingOpacity(state) {
  if (state.index === 0) return 1;
  if (state.index !== scenes.length - 1) return 0;
  return state.still ? Number(state.time >= 8000) : ease(clamp((state.time - 7000) / 1000, 0, 1));
}

// Move first, jump second, then interact after the nine-second cut.
export function teachMotion(time, still = false) {
  const step = time < 5500 ? 0 : time < 9000 ? 1 : 2;
  if (still) return { step, travel: [0, .72, 1][step], jump: 0 };
  const right = ease(clamp((time - 2000) / 3500, 0, 1));
  const jump = clamp((time - 5500) / 2500, 0, 1);
  return { step, travel: .55 * right + .45 * ease(jump), jump: Math.sin(Math.PI * jump) };
}
// Guide shots use distinct action beats while sharing the same illustrated route.
export function teachGuideMotion(index, time, still = false) {
  const step = time < 4000 ? 0 : time < 8000 ? 1 : 2;
  const ramp = (a, b) => ease(clamp((time - a) / (b - a), 0, 1));
  if (still) return { step, travel: index === 10 ? [0, .78, 1][step] : [.55, .78, 1][step], jump: 0 };
  const start = index === 10 ? 4000 : index === 11 ? 200 : 500;
  const turn = index === 10 ? 5700 : 4000;
  const land = index === 10 ? 7800 : 7600;
  const jump = clamp((time - turn) / (land - turn), 0, 1);
  return { step, travel: .55 * ramp(start, turn) + .45 * ease(jump), jump: Math.sin(Math.PI * jump) };
}

// Each comparison has its own emphasis. Both traces always share the origin.
const comparisonKeys = {
  14: [[0, 0, 0], [4000, .78, 0], [8000, 1, .65], [10000, 1, 1]],
  15: [[0, 0, 0], [3500, .28, .28], [7800, .55, .39], [12000, .55, .39]],
  16: [[0, 0, 0], [4000, .8, 0], [8000, 1, .65], [10500, 1, 1]]
};
export function comparisonMotion(index, time, still = false) {
  const keys = comparisonKeys[index];
  if (!keys) return null;
  const t = clamp(time, 0, 12000);
  if (still) {
    const key = keys.filter(([at]) => at <= (t < 4000 ? 0 : t < 8000 ? 4000 : 11000)).at(-1);
    return { player: key[1], model: key[2], split: key[1] - key[2] > .08 };
  }
  let a = keys[0], b = keys.at(-1);
  for (let i = 1; i < keys.length; i++) {
    if (t <= keys[i][0]) { a = keys[i - 1]; b = keys[i]; break; }
    a = keys[i];
  }
  const f = ease(clamp((t - a[0]) / Math.max(1, b[0] - a[0]), 0, 1));
  const player = a[1] + (b[1] - a[1]) * f;
  const model = a[2] + (b[2] - a[2]) * f;
  return { player, model, split: player - model > .08 };
}

// The package illustration has overlapping source coordinates. Show one result
// at a time so a checkmark or archive never covers a filename.
export function packageFrame(index, step) {
  if (index === 21) return { files: true, zip: false, validation: false, arrow: false, log: false };
  if (index === 22) return { files: step === 0, zip: step === 1, validation: step === 2, arrow: false, log: false };
  if (index === 23) return { files: step === 0, zip: step === 1, validation: false, arrow: false, log: step === 2 };
  return null;
}

// The first Teach shot introduces the workspace before the scene and sequence.
export function filmFocus(state) {
  if (state.index === 9) return ["#teach-title", ".teach-scene", "[data-teach-list]"][state.shot];
  return null;
}

// Each frame uses real source nodes. Additional nodes provide context without
// exposing the surrounding navigation or compressing an entire page.
export function framingPlan(index, shot, compact = false) {
  const docs = (id) => ["#" + id + " > h2", "#" + id + " > p:not(.topic-label)"];
  if (compact && index === 20 && shot === 2) return ["[data-export-result]", "#ld-export-heading"];
  if (compact && index === 26 && shot === 1) return ["[data-flow-step=\"2\"]", "#process-architecture > h2"];
  const plans = {
    1: [["#home-title", ".home-tabs"], [".home-overview-copy > h2", ".home-overview-copy > p:not(.eyebrow):not(.home-boundary-note)"],
      [".home-open-monitor", "#home-title"]],
    2: [["#session-controls-title", ".sample-view-field", "[data-view-allow]"],
      ["#observation-title", "[data-scene-frame]"], ["[data-session-stop]", "[data-scene-frame]"]],
    9: [["#teach-title", "[data-teach-list]"], [".teach-scene", "[data-teach-list]"],
      ["[data-teach-list]", "#teach-title"]],
    13: [[".imitate-stage svg", "#imitate-title", ".imitate-legend"], [".imitate-stage svg", ".imitate-legend"],
      [".imitate-stage svg", "#imitate-title", ".imitate-legend"]],
    17: [["#ai-title", "[data-ai-provider]", "[data-ai-preview]"], ["[data-ai-output]", ".ai-review-actions"],
      ["[data-ai-output]", ".ai-review-actions"]],
    20: [["#ld-tree-heading", "[data-tree]"], ["#ld-editor-heading", "[data-editor-content]"],
      ["#ld-export-heading", ".ld-export-options", "[data-export-result]"]],
    24: [docs("current-status"), docs("compatibility"), docs("licenses")],
    25: [docs("overview"), docs("python-worker"), docs("action-comparison")],
    26: [[".health-flow-lanes", "#process-architecture > h2"],
      [".health-flow-lanes", ".health-flow-response", "#process-architecture > h2"], docs("game-adapter-framework")],
    27: [docs("worker-cli"), docs("export-cli"), docs("game-adapter-api")],
    28: [docs("app-terms"), docs("app-privacy"), docs("app-accessibility")]
  };
  return plans[index]?.[Math.min(2, shot)] ||
    ["[data-sim-visual]", ".feature-summary"];
}

// Reserve space for readable source text before fitting the illustration.
export function visualBudget(height, contextHeights, inset = 24) {
  const context = contextHeights.reduce((sum, value) => sum + Math.max(0, value || 0), 0);
  return Math.max(48, Math.floor(height - context - inset));
}

// Quadratic route shared by the stroke and both actors.
export function filmPoint(progress) {
  const t = clamp(progress, 0, 1), u = 1 - t;
  return { x: u*u*179 + 2*u*t*500 + t*t*821, y: u*u*354 + 2*u*t*(-46) + t*t*314 };
}
export function filmSegment(progress) {
  const t = clamp(progress, 0, 1);
  const control = { x: 179 + 321*t, y: 354 - 400*t };
  const end = filmPoint(t);
  return "M179 354 Q" + control.x + " " + control.y + " " + end.x + " " + end.y;
}
export function filmPose(state) {
  const progress = state.kind === "hero" ? ease(clamp((state.time - 850) / 3950, 0, 1)) :
    state.index === scenes.length - 1 ? 1 : clamp((state.shot + state.motion) / 3, 0, 1);
  const shadowProgress = state.kind === "hero" ? ease(clamp((state.time - 2400) / 6000, 0, 1)) :
    state.index === scenes.length - 1 ? 1 : Math.max(0, progress - .14);
  const stillProgress = state.kind === "hero" ? [.35, .8, 1, 1][state.shot] : 1;
  const p = state.still ? stillProgress : progress;
  const s = state.still ? (state.kind === "hero" ? [0, .45, 1, 1][state.shot] :
    state.index === scenes.length - 1 ? 1 : Math.max(0, p - .14)) : shadowProgress;
  const ramp = (a, b) => ease(clamp((state.time - a) / (b - a), 0, 1));
  const camera = state.still ? { wide: 1, push: 0 } : state.kind === "hero" ? {
    wide: Math.max(1 - ramp(850, 2000), ramp(9600, 12000)),
    push: ramp(3800, 5500) * (1 - ramp(9000, 11200))
  } : { wide: ramp(8200, 11800), push: 1 - ramp(8200, 11800) };
  return { progress: p, shadowProgress: s, player: filmPoint(p), shadow: filmPoint(s),
    camera,
    zoom: 1 + .22 * camera.push,
    matte: 0 };
}
export { identityArtwork as filmArtwork } from "./tour-identity.mjs?v=20261215-2";

// Frame the moving pair without distorting the original artwork on portrait screens.
export function filmViewport(width, height, pose) {
  if (!(width > 0 && height > 0)) return { width: 1000, height: 500, left: 0, top: 0 };
  const wide = pose.camera?.wide || 0, push = pose.camera?.push || 0;
  const base = clamp(500 * width / height, 360, 1000);
  // The landing target is part of every composition. Hard inclusion thresholds
  // would move the camera abruptly as the two actors converge.
  const minX = Math.min(pose.player.x - 32, pose.shadow.x - 32, 770) - 8;
  const maxX = Math.max(pose.player.x + 32, pose.shadow.x + 32, 872) + 8;
  const minY = Math.min(pose.player.y - 92, pose.shadow.y - 92, 302);
  const maxY = Math.max(pose.player.y + 8, pose.shadow.y + 8, 334);
  const viewWidth = clamp(Math.max(maxX - minX, (base / (1 + .22 * push)) * (1 - wide) + 940 * wide), 360, 1000);
  // The top band belongs to the wordmark. Keep the actors below it at all times.
  const viewHeight = clamp(Math.max((maxY - minY + 8) / .86, viewWidth * height / width),
    180, Math.min(500, minY / .14));
  const center = ((pose.player.x + pose.shadow.x) / 2) * (1 - wide) + 500 * wide;
  const left = clamp(center - viewWidth / 2, Math.max(0, maxX - viewWidth), Math.min(1000 - viewWidth, minX));
  const top = clamp((pose.player.y + pose.shadow.y) / 2 - viewHeight * .68,
    Math.max(0, maxY - viewHeight), Math.max(0, Math.min(500 - viewHeight, minY - .14 * viewHeight)));
  return { width: viewWidth, height: viewHeight, left, top };
}

export function filmBrand(view) {
  const pad = Math.min(view.width, view.height) * .025;
  const scale = Math.min(1, view.width * .42 / 316, view.height * .08 / 48);
  return { x: view.left + pad - 50 * scale, y: view.top + pad - 44 * scale, scale,
    left: view.left + pad, top: view.top + pad, right: view.left + pad + 316 * scale,
    bottom: view.top + pad + 48 * scale };
}

// Extend the world around the safe composition without changing its scale.
export function fullBleedViewport(view, usableWidth, height, fullWidth) {
  if (!view || ![view.left, view.top, view.width, view.height, usableWidth, height, fullWidth].every(Number.isFinite) ||
      !(view.width > 0 && view.height > 0 && usableWidth > 0 && height > 0 && fullWidth >= usableWidth)) return view;
  const scale = Math.min(usableWidth / view.width, height / view.height);
  return {
    left: view.left - (usableWidth / scale - view.width) / 2,
    top: view.top - (height / scale - view.height) / 2,
    width: fullWidth / scale,
    height: height / scale
  };
}

export function paintFilm(art, state, size = null) {
  const pose = filmPose(state);
  if (!state.art) return pose;
  const width = size?.width ?? art.clientWidth, height = size?.height ?? art.clientHeight;
  const viewport = filmViewport(width, height, pose);
  const bleed = fullBleedViewport(viewport, width, height, size?.fullWidth ?? width);
  art.querySelector("svg").setAttribute("viewBox", bleed.left + " " + bleed.top + " " + bleed.width + " " + bleed.height);
  const line = art.querySelector("[data-film-line]"), trail = art.querySelector("[data-film-trail]");
  const segment = filmSegment(pose.progress);
  for (const node of [line, trail]) {
    node.setAttribute("d", segment);
    node.removeAttribute("stroke-dasharray");
    node.removeAttribute("stroke-dashoffset");
  }
  const actor = (selector, progress, timing) => {
    const point = filmPoint(progress);
    // Contact deformation starts at touchdown and settles within 220 ms.
    const launch = state.kind === "hero" ? Math.max(0, 1 - Math.abs(state.time - (timing.takeoff - 80)) / 80) : 0;
    const elapsed = state.time - timing.touchdown;
    const contact = state.kind === "hero" && elapsed >= 0 && elapsed < 220
      ? Math.sin(Math.PI * elapsed / 220) * Math.exp(-elapsed / 180) : 0;
    const squash = state.still ? 0 : .12 * Math.max(launch, contact);
    art.querySelector(selector).setAttribute("transform", "translate(" + point.x + " " + point.y +
      ") scale(" + (1 + squash) + " " + (1 - squash) + ")");
  };
  actor("[data-film-player]", pose.progress, { takeoff: 850, touchdown: 4800 });
  actor("[data-film-shadow]", pose.shadowProgress, { takeoff: 2400, touchdown: 8400 });
  const shadow = art.querySelector("[data-film-shadow]");
  shadow.setAttribute("opacity", String(state.kind === "hero" && !state.still ? ease(clamp((state.time - 1900) / 340, 0, 1)) : 1));
  const brand = art.querySelector("[data-film-brand]");
  const mark = filmBrand(viewport);
  brand.setAttribute("transform", "translate(" + mark.x + " " + mark.y + ") scale(" + mark.scale + ")");
  brand.setAttribute("opacity", String(state.kind === "hero" && !state.still ? ease(clamp(state.time / 500, 0, 1)) : 1));
  const landing = art.querySelector("[data-film-landing]");
  if (landing) {
    const elapsed = state.time - 8400;
    const ripple = state.kind === "hero" && !state.still && elapsed >= 0 && elapsed < 500
      ? Math.sin(Math.PI * elapsed / 500) : 0;
    landing.setAttribute("opacity", String(Math.max(0, (pose.shadowProgress - .88) / .12)));
    landing.setAttribute("transform", "translate(821 314) scale(" + (1 + .18 * ripple) + ")");
  }
  art.querySelector("[data-film-depth]")?.setAttribute("transform", "translate(" + (state.still ? 0 : -8 * pose.progress) + " 0)");
  return pose;
}
