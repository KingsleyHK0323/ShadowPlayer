// Deterministic film timing and original route artwork. OpenAI-Codex.
import { scenes, sceneDuration, sceneAt } from "./tour-scenes.mjs?v=20261215-1";

export const filmVersion = "20261215-1";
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
  const marks = beats[kind] || beats.default;
  let shot = marks.length - 1;
  while (shot > 0 && local < marks[shot]) shot--;
  const stop = marks[shot + 1] ?? sceneDuration;
  const fraction = clamp((local - marks[shot]) / (stop - marks[shot]), 0, 1);
  const cue = Math.min(2, shot);
  return {
    index, kind, shot, cue, time: local, fraction, still: reduced, motion: reduced ? 1 : ease(fraction),
    key: "s" + String(index + 1).padStart(2, "0") + "abc"[cue],
    art: (index === 0 && shot < 2) || (index === scenes.length - 1 && shot === 2)
  };
}
// The first Teach shot introduces the workspace before the scene and sequence.
export function filmFocus(state) {
  if (state.index === 9) return ["#teach-title", ".teach-scene", "[data-teach-list]"][state.shot];
  return null;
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
  const progress = state.kind === "hero" ? ease(clamp((state.time - 160) / 3140, 0, 1)) :
    state.index === scenes.length - 1 ? 1 : clamp((state.shot + state.motion) / 3, 0, 1);
  const shadowProgress = state.kind === "hero" ? ease(clamp((state.time - 810) / 3140, 0, 1)) :
    state.index === scenes.length - 1 ? 1 : Math.max(0, progress - .14);
  const depth = { home: .045, boundary: .08, teach: .04, imitate: .025, ai: .055, data: .035, docs: .015, rule: .05, safety: .025 };
  const stillProgress = state.kind === "hero" && state.shot === 0 ? .35 : 1;
  const p = state.still ? stillProgress : progress;
  const s = state.still ? (state.index === scenes.length - 1 ? 1 : Math.max(0, p - .14)) : shadowProgress;
  return { progress: p, shadowProgress: s, player: filmPoint(p), shadow: filmPoint(s),
    zoom: state.still ? 1 : 1 + (depth[state.kind] || 0) * Math.sin(Math.PI * state.time / sceneDuration) ** 2,
    matte: state.still ? 0 : Math.max(0, .52 * (1 - state.fraction / .075)) };
}
export { identityArtwork as filmArtwork } from "./tour-identity.mjs?v=20261215-1";

// Frame the moving pair without distorting the original artwork on portrait screens.
export function filmViewport(width, height, pose) {
  if (!(width > 0 && height > 0)) return { width: 1000, left: 0 };
  const viewWidth = clamp(500 * width / height, 360, 1000);
  const center = (pose.player.x + pose.shadow.x) / 2;
  return { width: viewWidth, left: clamp(center - viewWidth / 2, 0, 1000 - viewWidth) };
}

export function paintFilm(art, state) {
  const pose = filmPose(state);
  if (!state.art) return pose;
  const viewport = filmViewport(art.clientWidth, art.clientHeight, pose);
  art.querySelector("svg").setAttribute("viewBox", viewport.left + " 0 " + viewport.width + " 500");
  const line = art.querySelector("[data-film-line]"), trail = art.querySelector("[data-film-trail]");
  const segment = filmSegment(pose.progress);
  for (const node of [line, trail]) {
    node.setAttribute("d", segment);
    node.removeAttribute("stroke-dasharray");
    node.removeAttribute("stroke-dashoffset");
  }
  const actor = (selector, progress, delay) => {
    const point = filmPoint(progress);
    // Contact deformation starts at touchdown and settles within 220 ms.
    const launch = state.kind === "hero" ? Math.max(0, 1 - Math.abs(state.time - delay - 80) / 80) : 0;
    const touchdown = delay ? 3950 : 3300;
    const elapsed = state.time - touchdown;
    const contact = state.kind === "hero" && elapsed >= 0 && elapsed < 220
      ? Math.sin(Math.PI * elapsed / 220) * Math.exp(-elapsed / 180) : 0;
    const squash = state.still ? 0 : .12 * Math.max(launch, contact);
    art.querySelector(selector).setAttribute("transform", "translate(" + point.x + " " + point.y +
      ") scale(" + (1 + squash) + " " + (1 - squash) + ")");
  };
  actor("[data-film-player]", pose.progress, 0);
  actor("[data-film-shadow]", pose.shadowProgress, 900);
  const shadow = art.querySelector("[data-film-shadow]");
  shadow.setAttribute("opacity", String(state.kind === "hero" && !state.still ? ease(clamp((state.time - 600) / 200, 0, 1)) : 1));
  const brand = art.querySelector("[data-film-brand]");
  brand.setAttribute("transform", "translate(" + viewport.left + " 0)");
  brand.setAttribute("opacity", String(state.kind === "hero" && !state.still ? ease(clamp(state.time / 500, 0, 1)) : 1));
  art.querySelector("[data-film-landing]")?.setAttribute("opacity", String(Math.max(0, (pose.shadowProgress - .88) / .12)));
  art.querySelector("[data-film-depth]")?.setAttribute("transform", "translate(" + (state.still ? 0 : -8 * pose.progress) + " 0)");
  return pose;
}
