// Fixed public routes and camera targets. Updated by OpenAI-Codex.
export const sceneDuration = 12000;
export const scenes = [
  { path: "index.html", chapter: 1, targets: ["#hero-h", "#status", "[data-route-grid]"] },
  { path: "app-ui/index.html", chapter: 2, targets: ["#home-title", ".home-tabs", ".home-global-actions"] },
  { path: "app-ui/monitor.html", chapter: 2, captionKey: "Choose a built-in view, then allow it before starting.", targets: ["#session-controls", "#observation", "#demonstration"] },
  { path: "features/nav-observe.html", chapter: 2 },
  { path: "features/scope-select.html", chapter: 2 },
  { path: "features/scope-boundaries.html", chapter: 2 },
  { path: "features/mode-manual.html", chapter: 2 },
  { path: "features/mode-visual-rule.html", chapter: 2 },
  { path: "features/keyboard-safety.html", chapter: 2 },
  { path: "app-ui/teach.html", chapter: 3, targets: ["#teach-title", ".teach-scene", ".teach-action-buttons"] },
  { path: "features/nav-teach.html", chapter: 3 },
  { path: "features/mode-teach.html", chapter: 3 },
  { path: "features/record-demonstration.html", chapter: 3 },
  { path: "app-ui/imitate.html", chapter: 4, targets: ["#imitate-title", ".imitate-stage svg", "#imitate-range"] },
  { path: "features/nav-imitate.html", chapter: 4 },
  { path: "features/mode-imitate.html", chapter: 4 },
  { path: "features/imitation-preview.html", chapter: 4 },
  { path: "app-ui/ai-assist.html", chapter: 5, targets: ["#ai-title", "#ai-provider", "#ai-output-title"] },
  { path: "features/nav-ai.html", chapter: 5 },
  { path: "features/configure-ai.html", chapter: 5 },
  { path: "app-ui/learning-data.html", chapter: 6, captionKey: "Inspect synthetic sample records and preview a selection for export.", targets: ["#ld-tree-heading", "#ld-editor-heading", "#ld-export-heading"] },
  { path: "features/nav-data.html", chapter: 6 },
  { path: "features/load-learning-package.html", chapter: 6 },
  { path: "features/export-learning-package.html", chapter: 6 },
  { path: "guide.html", chapter: 7, targets: ["#current-status", "#compatibility", "#licenses"] },
  { path: "usage-guide.html", chapter: 7, targets: ["#overview", "#python-worker", "#action-comparison"] },
  { path: "architecture.html", chapter: 7, targets: ["#overview", "#process-architecture", "#game-adapter-framework"] },
  { path: "api-docs.html", chapter: 7, targets: ["#worker-cli", "#export-cli", "#game-adapter-api"] },
  { path: "legal.html", chapter: 7, targets: ["#app-terms", "#app-privacy", "#app-accessibility"] },
];

export function cameraTargets(scene) {
  return scene.targets || [".simulation-heading", "[data-feature-sim] [data-sim-visual]", "[data-feature-sim] .sim-controls"];
}

export function chapterStarts() {
  return scenes.flatMap((scene, index) =>
    index === 0 || scene.chapter !== scenes[index - 1].chapter ? [index] : []);
}

export function sceneAt(milliseconds) {
  return Math.max(0, Math.min(scenes.length - 1, Math.floor(milliseconds / sceneDuration) || 0));
}

export function cameraAt(milliseconds) {
  const bounded = Math.max(0, Math.min(scenes.length * sceneDuration - 1, milliseconds || 0));
  return Math.min(2, Math.floor((bounded % sceneDuration) / (sceneDuration / 3)));
}

export function advancePosition(position, elapsed, ready, playing, hidden) {
  const end = scenes.length * sceneDuration;
  if (!ready || !playing || hidden) return Math.min(end, Math.max(0, position));
  return Math.min(end, Math.max(0, position + Math.min(100, Math.max(0, elapsed))));
}

export function isLocalGuideJump(currentHref, targetHref, event = {}) {
  if (event.defaultPrevented || (event.button ?? 0) !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
  try {
    const current = new URL(currentHref), target = new URL(targetHref, current);
    return current.origin === target.origin && current.pathname === target.pathname &&
      current.search === target.search && target.hash === "#control-details";
  } catch { return false; }
}

// Parse numbered policy placeholders without interpreting translated HTML.
export function policyParts(message, childCount) {
  if (typeof message !== "string" || !message.trim()) return null;
  const parts = [], used = new Set();
  let start = 0;
  for (const match of message.matchAll(/\[(\d+)\]([^\[\]]+)\[\/\1\]/g)) {
    const index = Number(match[1]) - 1;
    if (index < 0 || index >= childCount || used.has(index)) return null;
    used.add(index);
    parts.push({ text: message.slice(start, match.index) }, { index, text: match[2] });
    start = match.index + match[0].length;
  }
  if (used.size !== childCount) return null;
  const tail = message.slice(start);
  if ([tail, ...parts.filter((part) => part.index === undefined).map((part) => part.text)].some((text) => /\[\/?\d+\]/.test(text))) return null;
  parts.push({ text: tail });
  return parts;
}

// A small, cancellable pool for the current/next page and locale resources.
export function createTourRequests(fetcher = (...args) => fetch(...args), timeoutMs = 8000) {
  const active = new Map(), completed = new Map();
  function retain(group, urls = []) {
    const keep = new Set(urls.map(String));
    for (const [key, item] of active) {
      if (item.group === group && !keep.has(item.url)) {
        active.delete(key);
        item.controller.abort();
      }
    }
    for (const [key, item] of completed) {
      if (item.group === group && !keep.has(item.url)) completed.delete(key);
    }
  }
  function get(url, group) {
    url = String(url);
    const key = group + ":" + url;
    if (completed.has(key)) return Promise.resolve(completed.get(key).text);
    if (active.has(key)) return active.get(key).promise;
    if (active.size >= 5) return Promise.reject(new Error("Request limit reached"));
    const controller = new AbortController();
    const item = { group, url, controller, promise: null };
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    let onAbort;
    const aborted = new Promise((_, reject) => {
      onAbort = () => reject(new Error("Request aborted"));
      controller.signal.addEventListener("abort", onAbort, { once: true });
    });
    const work = Promise.resolve().then(() => fetcher(url, { credentials: "omit", signal: controller.signal }))
      .then((response) => {
        if (!response.ok) throw new Error("Resource unavailable");
        return response.text();
      });
    item.promise = Promise.race([work, aborted])
      .then((text) => {
        if (active.get(key) === item && !controller.signal.aborted) {
          completed.set(key, { group, url, text });
          while (completed.size > 8) completed.delete(completed.keys().next().value);
        }
        return text;
      })
      .finally(() => {
        clearTimeout(timeout);
        controller.signal.removeEventListener("abort", onAbort);
        if (active.get(key) === item) active.delete(key);
      });
    active.set(key, item);
    return item.promise;
  }
  return { get, retain, cancel: (group) => retain(group) };
}
