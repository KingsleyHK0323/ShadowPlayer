// Read-only product tour. Updated by OpenAI-Codex.
import { scenes, sceneDuration, cameraTargets, chapterStarts, sceneAt, advancePosition, policyParts, createTourRequests, isLocalGuideJump } from "./tour-scenes.mjs?v=20261215-1";
import { filmAt, filmArtwork, framingPlan, visualBudget, paintFilm, cinemaCue, illustrationLayout, cameraMotion, cameraTransform, closingOpacity, teachMotion, teachGuideMotion, comparisonMotion, packageFrame } from "./tour-film.mjs?v=20261215-8";
import { createCinema, paintCinema } from "./tour-cinema.mjs?v=20261215-1";
import { createIllustration, paintIllustration } from "./tour-illustration.mjs?v=20261215-1";
import { createTourScore } from "./tour-score.mjs?v=20261215-2";
import { createTourMusic } from "./tour-music.mjs?v=20261215-2";
import { paintScopeArt } from "./tour-scope-art.mjs?v=20261215-1";
import { paintCompactSymbols } from "./tour-symbols.mjs?v=20261215-1";

// Only the published project may supply preview resources or CSP sources.
const projectUrl = "https://kingsleyhk0323.github.io/ShadowPlayer/";
export function previewRoot(moduleHref) {
  try {
    const url = new URL(moduleHref);
    if (url.username || url.password || url.hash || url.origin !== new URL(projectUrl).origin ||
        url.protocol !== "https:" || url.pathname !== "/ShadowPlayer/assets/tour.js") return null;
    return new URL("../", url);
  } catch { return null; }
}
export function previewResourceAllowed(value, base) {
  try {
    if (!(base instanceof URL) || base.href !== projectUrl) return false;
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password &&
      url.origin === base.origin && url.pathname.startsWith(base.pathname) &&
      /^\/ShadowPlayer\/(?:[A-Za-z0-9._~-]+\/)*[A-Za-z0-9._~-]*$/.test(url.pathname);
  } catch { return false; }
}
export function previewCsp(base) {
  if (!(base instanceof URL) || base.href !== projectUrl) throw new Error("Untrusted preview root");
  // A path-qualified HTTPS source also matches resources in sandboxed srcdoc.
  const source = base.href;
  return "default-src 'none'; style-src " + source + " 'unsafe-inline'; img-src " + source +
    " data:; font-src " + source + "; base-uri " + source + "; form-action 'none'";
}
export function tourPageLink(path, locale, base, currentHref = "") {
  if (!scenes.some((scene) => scene.path === path) || !previewResourceAllowed(base, base)) return null;
  const url = new URL(path, base);
  if (!previewResourceAllowed(url, base)) return null;
  if (locale !== "en" && /^[A-Za-z]+(?:-[A-Za-z]+)*$/.test(locale || "")) url.searchParams.set("lang", locale);
  if (locale === "en" && path.startsWith("features/")) {
    try {
      const current = new URL(currentHref);
      if (current.origin === url.origin && current.pathname === url.pathname && current.search === "?lang=en") {
        url.searchParams.set("lang", "en");
      }
    } catch { /* An absent or invalid source URL is never copied. */ }
  }
  if (path.startsWith("features/")) url.hash = "control-details";
  return url.href;
}
export function healthFlowPosition(time, still = false) {
  const part = Math.min(2, Math.max(0, Math.floor(time / 4000)));
  const fraction = Math.max(0, Math.min(1, (time - part * 4000) / 4000));
  const left = still ? [95, 0, 0][part] : part === 0 ? fraction * 95 : part === 1 ? 95 - fraction * 95 : 0;
  return { part, left };
}
export function tourMoveTarget(index, delta, count = scenes.length, duration = sceneDuration) {
  const next = index + delta;
  return Number.isInteger(index) && Number.isInteger(delta) && index >= 0 && index < count && next >= 0 && next < count ? next * duration : null;
}
export function useWideBoard(index, layout, width, height) {
  return (index === 9 || index === 13) && layout === "text" && width > 0 && width <= 600 && height >= 340;
}
export function resumeAfterScrub(scrub, state) {
  return Boolean(scrub?.resume && state.open && !state.failed && !state.hidden &&
    !state.localeLoading && state.position < state.total);
}
const root = previewRoot(import.meta.url);
const version = "20261215-4";
const chapterKeys = ["Overview", "Game Monitor", "Teach", "Imitate", "AI assist, optional", "Learning data", "Architecture"];
const fallbackOpening = ["Can a shadow learn your jump?", "Watch how it lands.", "An illustrated preview of ShadowPlayer."];
const controlKeys = ["Play replay", "Pause replay", "Previous step", "Next step", "Reset replay"];
const normalize = (value) => (value || "").replace(/\s+/g, " ").trim();
const format = (text, values) => text.replace(/\{([a-zA-Z]+)\}/g, (match, key) => String(values[key] ?? match));
const localUrl = (path) => new URL(path, root);
const allowed = (url) => previewResourceAllowed(url, root);
const tourLocales = new Set(["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]);
const getLocale = () => {
  const query = new URLSearchParams(window.location.search).get("lang");
  if (tourLocales.has(query)) return query;
  const requested = window.shadowPlayerI18n?.requestedLocale;
  return tourLocales.has(requested) ? requested : "en";
};
const fallback = {
  watch: "Watch tour", title: "ShadowPlayer tour", open: "Open this page",
  loading: "Loading preview", unavailable: "Preview unavailable. Open the page to explore it.",
  chapter: "Chapter", progress: "Tour progress", exit: "Exit tour", filmSound: "Action sounds", backgroundMusic: "Background music", audioUnavailable: "Audio unavailable. Try again.",
  story1: "Want to reuse your own play? Demonstrate it once, review the actions step by step, and choose what to keep. AI is optional and you decide what to observe.",
  story2: "Start at Home to choose a workspace or try a preview. In Game Monitor, you decide what to observe and when to stop.",
  story3: "Teach breaks a demonstration into actions that can be inspected before reuse.",
  story4: "Imitate lets you compare the player example with a separate, illustrative route.",
  story5: "Optional AI review can suggest labels. A person accepts or rejects them; no takeover is demonstrated.",
  story6: "Learning data can be inspected and organized. The learning ZIP pairs samples with the model; logs are separate.",
  story7: "Use the guides to check the current boundaries. The website is a simulation, the development app is a prototype, and 0.0.1 is UI only."
};

// Mark only the selected source nodes and their ancestor paths. The preview
// stylesheet removes unrelated siblings from layout without changing the page.
export function framePreview(doc, selectors) {
  doc.body.removeAttribute("data-tour-feature-compact");
  doc.body.removeAttribute("data-tour-scene-compact");
  doc.querySelectorAll("[data-tour-focus], [data-tour-keep], [data-tour-branch]").forEach((node) => {
    for (const attr of ["data-tour-focus", "data-tour-keep", "data-tour-branch"]) node.removeAttribute(attr);
  });
  const nodes = [...new Set(selectors.map((selector) => doc.querySelector(selector)).filter(Boolean))];
  const selected = nodes.filter((node) => !nodes.some((other) => other !== node && other.contains(node)));
  if (!selected.length) return null;
  selected.forEach((node, index) => {
    node.setAttribute(index === 0 ? "data-tour-focus" : "data-tour-keep", "");
    for (let parent = node.parentElement; parent; parent = parent.parentElement) {
      parent.setAttribute("data-tour-branch", "");
      if (parent === doc.body) break;
    }
  });
  return selected[0];
}

// Check nested text overflow as well as the selected source rectangles.
export function previewSourceClipped(doc) {
  const root = doc.documentElement;
  const { clientWidth: width, clientHeight: height } = root;
  if ((Number.isFinite(root.scrollHeight) && root.scrollHeight > height) ||
      (Number.isFinite(root.scrollWidth) && root.scrollWidth > width) ||
      (Number.isFinite(doc.body?.scrollHeight) && doc.body.scrollHeight > height) ||
      (Number.isFinite(doc.body?.scrollWidth) && doc.body.scrollWidth > width)) return true;
  return [...doc.querySelectorAll("[data-tour-focus], [data-tour-keep]")].some((node) => {
    const box = node.getBoundingClientRect();
    if (box.top < 0 || box.bottom > height || box.left < 0 || box.right > width) return true;
    return [node, ...node.querySelectorAll("pre,code")].some((text) =>
      text.clientWidth > 0 && text.scrollWidth > text.clientWidth + 1);
  });
}

// Size the illustration after source text has wrapped at the actual iframe width.
// Keep the game image and the stop action in short or narrow monitor shots.
export function monitorPreviewPlan(shot, width, height) {
  if (width >= 520 && height >= 260) return null;
  return [
    [".sample-view-field", "[data-view-allow]"],
    ["[data-scene-frame]"],
    ["[data-session-stop]", "[data-scene-frame]"]
  ][Math.min(2, Math.max(0, shot))];
}

// Limit shared-column styling to the selected source shots.
export function previewCompositionGroup(index, shot) {
  if (index === 2 && shot === 0) return "session";
  if (index === 9 && shot === 1) return "teach";
  if (index === 20 && shot === 1) return "editor";
  if (index === 20 && shot === 2) return "export";
  return null;
}

// Document shots retain the source page identity and the current topic.
export function previewFramingPlan(index, shot, compact = false) {
  const topics = {
    24: ["current-status", "compatibility", "licenses"],
    25: ["overview", "python-worker", "action-comparison"],
    27: ["worker-cli", "export-cli", "game-adapter-api"],
    28: ["app-terms", "app-privacy", "app-accessibility"]
  }[index];
  if (!topics) return framingPlan(index, shot, compact);
  const id = topics[Math.min(2, Math.max(0, shot))];
  return ["#" + id + " > h2", "main h1", ...(compact ? [] : ["#" + id + " > .topic-label"])];
}

export function fitDocumentContext(doc, index, shot) {
  if (![24, 25, 27, 28].includes(index)) return;
  if (previewSourceClipped(doc)) {
    framePreview(doc, previewFramingPlan(index, shot, true));
  }
}

// Replace only the isolated scene artwork, keeping the source heading and backdrop.
export function paintTourScope(svg, state) {
  if (!svg || ![3, 4, 5].includes(state.index)) return;
  if (!svg.hasAttribute("data-tour-scope-ready")) {
    for (const child of svg.children) {
      if (child.localName !== "defs" && !child.matches(".art-background, [data-art-status]")) {
        child.style.setProperty("display", "none", "important");
      }
    }
    svg.setAttribute("data-tour-scope-ready", "");
  }
  paintScopeArt(svg, state);
}

// Bounds are in the source illustration's 480 × 220 coordinate system.
// Reserve space for adjacent icons, card edges and file symbols.
const labelRegions = {
  ai: { "60,73": [52,210], "60,104": [54,182], "278,73": [270,428], "278,104": [272,399], "105,186": [93,387] },
  safety: { "87,97": [72,122], "60,121": [49,145], "214,121": [192,288], "355,121": [335,431], "176,180": [98,382] },
  manual: { "78,79": [66,154], "195,79": [182,270], "309,79": [298,410], "64,139": [92,388] },
  rule: { "69,74": [62,166], "316,74": [308,418] },
  package: { "80,89": [78,186], "54,132": [46,186], "254,89": [252,360], "228,132": [220,360],
    "204,137": [176,304], "162,164": [120,360] },
  scope: { "96,76": [86,394], "96,120": [86,394], "92,187": [44,436] },
  boundary: { "64,74": [56,284], "232,103": [224,420] },
  teach: { "52,61": [44,346], "365,61": [354,432] },
  path: { "52,61": [44,348] }
};
// Move the rule chips together, leaving the route and landing marker clear.
export function positionRuleChips(svg) {
  if (!svg || svg.hasAttribute("data-tour-rule-chips")) return;
  const chips = svg.querySelectorAll('rect.art-label-chip,rect.art-cyan-chip,text[x="69"][y="74"],text[x="316"][y="74"]');
  if (chips.length !== 4) return;
  for (const chip of chips) chip.setAttribute("transform", "translate(0 -48)");
  svg.setAttribute("data-tour-rule-chips", "");
}
export function svgLabelRegion(kind, x, y, status = false) {
  return labelRegions[kind]?.[x + "," + y] || (status ? [32,448] : [44,436]);
}

// Measure whole strings in the actual SVG font. Prefer a modest size change,
// then two lines. Glyph compression is reserved for the remaining long line.
export function svgLabelFit(text, width, size, measure) {
  const min = Math.max(8, size * .84);
  const length = (line, font) => measure(line, font);
  if (length(text, size) <= width) return { lines: [text], size, widths: [null] };
  const ratio = width / Math.max(1, length(text, size));
  if (size * ratio >= min) return { lines: [text], size: size * ratio, widths: [null] };
  const words = text.match(/\s+|[^\s]+/gu) || [text];
  const segments = words.length > 1 ? words : (typeof Intl.Segmenter === "function"
    ? [...new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text)].map((part) => part.segment)
    : Array.from(text));
  let split = Math.max(1, Math.floor(segments.length / 2));
  if (words.length > 1) {
    const breaks = segments.map((part, i) => /\s/u.test(part) ? i : -1).filter((i) => i > 0);
    if (breaks.length) split = breaks.reduce((a, b) => Math.abs(a - segments.length / 2) <= Math.abs(b - segments.length / 2) ? a : b);
  }
  const lines = [segments.slice(0, split).join("").trim(), segments.slice(split).join("").trim()].filter(Boolean);
  const widest = Math.max(...lines.map((line) => length(line, min)));
  const font = Math.max(min, Math.min(size, size * width / Math.max(1, widest) * min / size));
  return { lines, size: font, widths: lines.map((line) => length(line, font) > width ? width : null) };
}

const tourLabelState = new WeakMap();
export function fitTourSvgLabels(doc) {
  const visual = doc.querySelector("[data-sim-visual]");
  const svg = visual?.querySelector("svg.sim-illustration");
  if (!svg || doc.documentElement.clientWidth <= 600) return;
  const key = [doc.documentElement.clientWidth, doc.documentElement.clientHeight, doc.documentElement.dir].join(":");
  for (const label of svg.querySelectorAll("text")) {
    if (label.closest("[data-scope-art]") || (svg.hasAttribute("data-tour-scope-ready") && !label.hasAttribute("data-art-status"))) continue;
    let saved = tourLabelState.get(label);
    if (!saved) {
      const size = parseFloat(doc.defaultView.getComputedStyle(label).fontSize) || 11;
      saved = { text: label.textContent, x: Number(label.getAttribute("x")), y: Number(label.getAttribute("y")), size };
      tourLabelState.set(label, saved);
    }
    if (saved.key === key) continue;
    const [left, right] = svgLabelRegion(visual.dataset.sceneKind, saved.x, saved.y, label.hasAttribute("data-art-status"));
    const width = right - left - 4;
    label.removeAttribute("textLength"); label.removeAttribute("lengthAdjust");
    label.setAttribute("x", (left + right) / 2);
    label.setAttribute("text-anchor", "middle");
    label.style.setProperty("direction", doc.documentElement.dir === "rtl" ? "rtl" : "ltr", "important");
    const measure = (text, size) => {
      label.style.setProperty("font-size", size + "px", "important");
      label.textContent = text;
      return label.getComputedTextLength();
    };
    const fit = svgLabelFit(saved.text, width, saved.size, measure);
    label.style.setProperty("font-size", fit.size + "px", "important");
    label.textContent = "";
    const ns = "http://www.w3.org/2000/svg";
    fit.lines.forEach((line, i) => {
      const part = doc.createElementNS(ns, "tspan");
      part.setAttribute("x", (left + right) / 2);
      part.setAttribute("y", saved.y + (fit.lines.length === 2 ? (i ? 6 : -6) : 0));
      if (fit.widths[i]) { part.setAttribute("textLength", fit.widths[i]); part.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
      part.textContent = line;
      label.append(part);
    });
    saved.key = key;
  }
}

export function measuredPreviewBudget(height, padding, blocks, graphicHeight, optical = 5) {
  const visible = blocks.filter((box) => Number.isFinite(box.height) && box.height > 0 &&
    Number.isFinite(box.top) && Number.isFinite(box.bottom));
  const sum = visible.reduce((total, box) => total + box.height, 0);
  const span = visible.length ? Math.max(...visible.map((box) => box.bottom)) - Math.min(...visible.map((box) => box.top)) : 0;
  const gaps = Math.max(0, span - sum);
  const figure = visible[0];
  const extra = figure && Number.isFinite(graphicHeight) ? Math.max(0, figure.height - graphicHeight) : 0;
  const context = Math.max(0, sum - (figure?.height || 0));
  return Math.max(0, Math.floor(height - Math.max(0, padding.top || 0) - Math.max(0, padding.bottom || 0) -
    context - gaps - extra - 2 * optical));
}

// Size the illustration after the source text has wrapped at the actual iframe width.
export function fitPreview(doc) {
  const root = doc.documentElement;
  root.removeAttribute("data-tour-visual-budget");
  root.style.removeProperty("--tour-visual-height");
  root.style.removeProperty("--tour-legend-height");
  const visual = doc.querySelector(
    ".sim-visual[data-tour-focus], .imitate-stage svg[data-tour-focus], " +
    "[data-scene-frame][data-tour-focus], [data-scene-frame][data-tour-keep], .teach-scene[data-tour-focus]"
  );
  if (!visual) return;
  if (visual.matches?.("[data-scene-frame]") && (root.clientWidth < 520 || root.clientHeight < 260)) {
    doc.body.setAttribute("data-tour-scene-compact", "");
  }
  const context = [...doc.querySelectorAll("[data-tour-focus], [data-tour-keep]")]
    .filter((node) => node !== visual && !node.contains(visual) && !visual.contains(node));
  const boxes = context.map((node) => node.getBoundingClientRect());
  const figure = visual.getBoundingClientRect?.();
  const graphic = visual.matches?.(".sim-visual") ? visual.querySelector(":scope > svg") : null;
  const graphicHeight = graphic?.getBoundingClientRect?.().height;
  const computed = doc.defaultView?.getComputedStyle(doc.body);
  const px = (key) => parseFloat(computed?.[key]) || 0;
  const padding = { top: px("paddingTop") + px("borderTopWidth"), bottom: px("paddingBottom") + px("borderBottomWidth") };
  let budget;
  if (figure && Number.isFinite(figure.top) && Number.isFinite(figure.bottom)) {
    budget = measuredPreviewBudget(root.clientHeight, padding, [figure, ...boxes], graphicHeight);
  } else {
    // Layout-free documents still reserve the annotation and caption.
    const annotation = visual.querySelector("[data-tour-example]");
    const caption = visual.querySelector("[data-sim-caption]");
    const heights = [...boxes.map((box) => box.height), annotation?.getBoundingClientRect().height || 0,
      caption?.getBoundingClientRect().height || 0];
    budget = visualBudget(root.clientHeight, heights);
  }
  root.style.setProperty("--tour-visual-height", budget + "px");
  root.setAttribute("data-tour-visual-budget", "");
  const legend = visual.querySelector(".scene-legend");
  if (legend) {
    // The translated legend can wrap after the scene width is constrained.
    let reserved = 48;
    for (let pass = 0; pass < 3; pass++) {
      reserved = Math.max(reserved, Math.ceil(legend.getBoundingClientRect().height + 8));
      root.style.setProperty("--tour-legend-height", reserved + "px");
    }
  }
}

// Keep the full summary whenever the measured composition fits. On short
// feature previews, give the illustration and its complete example priority.
export function fitFeaturePreview(doc) {
  const visual = doc.querySelector(".sim-visual[data-tour-focus]");
  const summary = doc.querySelector(".feature-summary[data-tour-keep]");
  if (!visual || !summary) return false;
  const a = visual.getBoundingClientRect(), b = summary.getBoundingClientRect();
  const height = doc.documentElement.clientHeight;
  const padding = doc.defaultView?.getComputedStyle(doc.body);
  const inset = (parseFloat(padding?.paddingTop) || 0) + (parseFloat(padding?.paddingBottom) || 0);
  const occupied = Math.max(a.bottom, b.bottom) - Math.min(a.top, b.top);
  if (!previewSourceClipped(doc) && occupied <= height - inset) return false;
  framePreview(doc, [".sim-visual"]);
  doc.body.setAttribute("data-tour-feature-compact", "");
  fitPreview(doc);
  return true;
}

const framingStyles = `
/* Wide, tall shots share one reading column; short frames retain the compact layout. */
@media (min-width:480px) and (min-height:260px){
  body[data-tour-composition-group] :is(.session-commandbar,.ld-editor-pane,.ld-export)[data-tour-branch]{display:flex!important;flex-direction:column!important;gap:12px!important}
  body[data-tour-composition-group=session] .session-actions[data-tour-branch]{display:flex!important;flex-direction:column!important;align-items:start!important;gap:8px!important;width:min(100%,42rem)!important;margin-inline:auto!important}
  body[data-tour-composition-group=session] :is(#session-controls-title,.sample-view-field):is([data-tour-focus],[data-tour-keep]),
  body[data-tour-composition-group=editor] :is(#ld-editor-heading,[data-editor-content]):is([data-tour-focus],[data-tour-keep]),
  body[data-tour-composition-group=export] :is(#ld-export-heading,.ld-export-options,[data-export-result]):is([data-tour-focus],[data-tour-keep]){box-sizing:border-box!important;width:min(100%,42rem)!important;max-width:100%!important;min-inline-size:0!important;margin-inline:auto!important}
  body[data-tour-composition-group] :is(#session-controls-title,#ld-editor-heading,#ld-export-heading)[data-tour-focus]{font-size:clamp(20px,2.4vw,28px)!important;line-height:1.25!important;text-align:start!important}
  body[data-tour-composition-group=editor] [data-editor-content][data-tour-keep] .ld-editor-text{font-size:16px!important;line-height:1.5!important}
  body[data-tour-composition-group=export] .ld-export-options[data-tour-keep]{gap:6px!important;padding:8px!important}
  body[data-tour-composition-group=export] .ld-export-options legend,
  body[data-tour-composition-group=export] [data-export-result] p{font-size:16px!important;line-height:1.4!important;overflow-wrap:anywhere!important}
  body[data-tour-composition-group=teach] .teach-layout[data-tour-branch]{display:flex!important;flex-direction:column!important;align-items:center!important;gap:12px!important}
  body[data-tour-composition-group=teach] .teach-scene[data-tour-focus],
  body[data-tour-composition-group=teach] .teach-action-panel[data-tour-branch]{box-sizing:border-box!important;width:min(100%,calc((100vh - 90px) * 16 / 9),46rem)!important;margin-inline:auto!important}
  html[data-tour-visual-budget] body[data-tour-composition-group=teach] :is(.teach-scene[data-tour-focus],.teach-action-panel[data-tour-branch]){width:min(100%,calc(var(--tour-visual-height) * 16 / 9),46rem)!important}
  body[data-tour-composition-group=teach] [data-teach-list][data-tour-keep]{display:flex!important;flex-wrap:wrap!important;justify-content:center!important;gap:8px 12px!important;padding:4px!important;margin:0!important}
  body[data-tour-composition-group=teach] [data-teach-list][data-tour-keep] li{font-size:16px!important;line-height:1.4!important;overflow-wrap:anywhere!important;text-align:center!important}
}
/* Keep the page identity and current section in one readable composition. */
body[data-tour-document-context][data-tour-branch]{gap:12px!important}
body[data-tour-document-context] :is(.guide-heading,.policy-intro,article,section)[data-tour-branch]{display:flex!important;flex-direction:column!important;align-items:stretch!important;gap:5px!important}
body[data-tour-document-context] :is(h1,h2,.topic-label):is([data-tour-focus],[data-tour-keep]){box-sizing:border-box!important;width:100%!important;max-width:42rem!important;margin:0 auto!important;text-align:start!important;overflow-wrap:anywhere!important;hyphens:none!important}
body[data-tour-document-context] h1[data-tour-keep]{font-size:clamp(16px,3vw,22px)!important;line-height:1.3!important;font-weight:550!important}
body[data-tour-document-context] h2[data-tour-focus]{font-size:clamp(18px,4vw,30px)!important;line-height:1.25!important}
body[data-tour-document-context] .topic-label[data-tour-keep]{font-size:clamp(14px,2.4vw,17px)!important;line-height:1.3!important}
html,body{box-sizing:border-box!important;width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;overflow:visible!important;scrollbar-width:auto!important;color-scheme:dark!important;background:transparent!important;hyphens:none!important;word-break:normal!important;overflow-wrap:break-word!important}
body[data-tour-branch]{display:flex!important;flex-direction:column!important;justify-content:center!important;align-items:stretch!important;margin:0!important;padding:clamp(8px,2vw,24px)!important}
[data-tour-branch][data-tour-branch]:not(body){display:block!important;position:static!important;inset:auto!important;box-sizing:border-box!important;width:100%!important;max-width:none!important;min-width:0!important;height:auto!important;min-height:0!important;max-height:none!important;margin:0!important;padding:0!important;overflow:visible!important;transform:none!important;border:0!important;background:transparent!important;box-shadow:none!important}
[data-tour-branch]:not(body)::before,[data-tour-branch]:not(body)::after{content:none!important;display:none!important}
[data-tour-branch]>:not([data-tour-branch]):not([data-tour-focus]):not([data-tour-keep]){display:none!important}
[data-tour-focus],[data-tour-keep]{box-sizing:border-box!important;min-width:0!important;max-width:100%!important;margin:0!important;overflow-wrap:anywhere}
[data-tour-focus]:is(h1,h2,h3,p),[data-tour-keep]:is(h1,h2,h3,p){width:100%!important;max-width:42rem!important;align-self:center!important}
[data-tour-focus]{outline:1px solid #50e3e688!important;outline-offset:2px!important}
[data-tour-focus] h2,[data-tour-keep] h2,[data-tour-focus] h3,[data-tour-keep] h3{margin:0 0 .35em!important}
[data-tour-focus] svg,[data-tour-keep] svg{display:block;max-width:100%!important;max-height:calc(100vh - 32px)!important}
.sim-visual[data-tour-focus]{display:block!important;padding:0!important;border:0!important;background:transparent!important;height:auto!important;max-height:none!important;overflow:visible!important}
.sim-visual[data-tour-focus]>figcaption,body[data-tour-feature-compact] .sim-visual[data-tour-focus]>figcaption{display:none!important}
.sim-visual[data-tour-focus]>svg,.imitate-stage svg{width:100%!important;height:auto!important;max-height:calc(100vh - 32px)!important}
.sim-visual[data-tour-focus]:has([data-tour-example])>svg{max-height:calc(100vh - 108px)!important}
.sim-visual[data-tour-focus]>[data-tour-example]{display:flex!important;flex-wrap:wrap;gap:4px;padding:4px!important}
.sim-visual[data-tour-focus]>[data-tour-example]>div{padding:3px 6px!important;font-size:14px!important}
.scene-frame[data-tour-focus],.scene-frame[data-tour-keep]{width:min(100%,calc((100vh - 32px) * 16 / 9))!important;aspect-ratio:16/9!important;max-height:calc(100vh - 32px)!important;align-self:center!important}
.teach-scene[data-tour-focus]{width:min(100%,calc((100vh - 90px) * 16 / 9))!important;min-height:0!important;max-height:calc(100vh - 90px)!important;aspect-ratio:16/9!important;align-self:center!important}
.imitate-stage[data-tour-focus]{width:min(100%,calc((100vh - 40px) * 2))!important;align-self:center!important}
.imitate-stage[data-tour-focus] svg{max-height:calc(100vh - 62px)!important}
.imitate-legend[data-tour-keep]{position:static!important;display:flex!important;flex-wrap:wrap!important;font-size:14px!important;padding:3px 6px!important}
.feature-controls[data-tour-keep],.teach-action-buttons[data-tour-keep],.ai-review-actions[data-tour-keep],.imitate-controls[data-tour-keep]{display:flex!important;flex-wrap:wrap!important;gap:6px!important}
.ai-config-controls[data-tour-focus],.ld-export-options[data-tour-keep],.sample-view-field[data-tour-keep]{display:grid!important;gap:4px!important;min-width:0!important}
.tour-example-choice{outline:2px solid #50e3e6!important;opacity:1!important}
[data-tour-focus] :is(button,select,input),[data-tour-keep]:is(button,select,input){max-width:100%!important;white-space:normal!important}
[data-tour-focus]:is(h1,h2,h3),[data-tour-keep]:is(h1,h2,h3,p){font-size:clamp(14px,2.4vw,26px)!important;line-height:1.2!important}
[data-tour-keep]:is(p){font-size:clamp(13px,1.7vw,18px)!important}
.home-brand-banner[data-tour-keep] img{display:block!important;width:100%!important;height:35vh!important;object-fit:contain!important}
.nav__logo[data-tour-keep]{display:flex!important;align-items:center!important}
.ld-tree[data-tour-keep]>:nth-child(n+5){display:none!important}
[data-teach-list][data-tour-keep]{display:flex!important;flex-wrap:wrap!important;gap:4px 12px!important;padding:4px 16px!important;font-size:14px!important}
.sim-visual[data-tour-focus]>svg{max-height:calc(100vh - 90px)!important}
.sim-visual[data-tour-focus]:has([data-tour-example])>svg{max-height:calc(100vh - 126px)!important}
[data-editor-content][data-tour-keep] pre{margin:0!important;padding:4px!important;font-size:13px!important;line-height:1.3!important}
.health-flow-lanes[data-tour-focus]{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(24px,.25fr) minmax(0,1fr)!important;gap:6px!important;align-items:center!important}
.health-flow-lanes[data-tour-focus] :is(h3,p){font-size:clamp(13px,1.8vw,18px)!important;margin:0!important}
.health-flow-lanes[data-tour-focus] .health-flow-node{padding:6px!important}
.health-flow-lanes[data-tour-focus] .health-flow-node p{display:none!important}
.health-flow-response:is([data-tour-focus],[data-tour-keep]){white-space:pre-wrap!important;overflow-wrap:anywhere!important;font-size:13px!important}
[data-tour-visual-budget] .sim-visual[data-tour-focus]>svg,
[data-tour-visual-budget] .imitate-stage>svg{max-height:var(--tour-visual-height)!important}
.feature-summary[data-tour-keep],.home-overview-copy p[data-tour-keep]{display:block!important;font-size:16px!important;line-height:1.4!important}
.sim-visual[data-tour-focus]>[data-tour-example]{display:block!important}
.sim-visual[data-tour-focus]>[data-tour-example]>:not(.is-current){display:none!important}
.sim-visual[data-tour-focus]>[data-tour-example]>div{overflow-wrap:anywhere!important}
[data-editor-content][data-tour-keep]{display:block!important;min-width:0!important;min-height:0!important;height:auto!important;overflow:visible!important}
[data-editor-content][data-tour-keep] .ld-line-numbers{display:none!important}
[data-editor-content][data-tour-keep] .ld-editor-text{display:block!important;width:100%!important;min-width:0!important;min-height:0!important;height:auto!important;max-height:none!important;box-sizing:border-box!important;white-space:pre-wrap!important;overflow-wrap:anywhere!important;overflow:visible!important;font-size:15px!important;line-height:1.4!important}
.health-flow-response:is([data-tour-focus],[data-tour-keep]) :is(pre,code){display:block!important;box-sizing:border-box!important;width:100%!important;max-width:100%!important;min-width:0!important;white-space:pre-wrap!important;overflow-wrap:anywhere!important;word-break:break-word!important;overflow:visible!important;font-size:14px!important}
.imitate-stage[data-tour-branch]{overflow:visible!important}
.imitate-stage .imitate-legend[data-tour-keep]{position:static!important;inset:auto!important;display:flex!important;flex-wrap:wrap!important;max-width:100%!important;font-size:15px!important;line-height:1.35!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]){width:min(100%,calc(var(--tour-visual-height, 120px) * 16 / 9))!important;max-height:var(--tour-visual-height, 120px)!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-legend{font-size:14px!important;flex-wrap:wrap!important;gap:4px!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]){width:min(100%,max(48px,calc((var(--tour-visual-height, 120px) - var(--tour-legend-height, 48px)) * 16 / 9)))!important;aspect-ratio:auto!important;max-height:none!important;overflow:visible!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-art{display:block!important;width:100%!important;height:auto!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-legend{position:static!important;display:flex!important;max-width:100%!important;margin:4px 0 0!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-trails{height:auto!important;aspect-ratio:16/9!important}
.home-tabs[data-tour-keep],.home-tabs[data-tour-focus]{display:flex!important;flex-wrap:wrap!important;overflow:visible!important}
.home-tabs[data-tour-keep],.home-tabs[data-tour-focus]{gap:8px!important;align-items:stretch!important}
.home-tabs[data-tour-keep] [role=tab],.home-tabs[data-tour-focus] [role=tab]{box-sizing:border-box!important;flex:1 1 6rem!important;min-inline-size:0!important;max-inline-size:100%!important;min-height:44px!important;height:auto!important;max-height:none!important;padding-block:8px!important;font-size:16px!important;line-height:1.35!important;white-space:normal!important;overflow-wrap:anywhere!important;word-break:normal!important}
.home-page-heading[data-tour-branch]{display:flex!important;flex-direction:column!important;align-items:start!important;gap:12px!important}
.home-open-monitor:is([data-tour-focus],[data-tour-keep]){box-sizing:border-box!important;min-height:44px!important;white-space:normal!important;overflow-wrap:anywhere!important;margin-block-start:4px!important}
body[data-tour-scene-compact] .scene-frame:is([data-tour-focus],[data-tour-keep]){width:min(100%,calc(var(--tour-visual-height, 120px) * 16 / 9))!important;aspect-ratio:16/9!important;max-height:none!important;overflow:visible!important;margin-inline:auto!important}
body[data-tour-scene-compact] .scene-frame .scene-art{width:100%!important;height:100%!important;object-fit:contain!important}
body[data-tour-scene-compact] .scene-frame :is(.scene-top-label,.scene-legend,.scope-label){display:none!important}
/* Center the game frame even inside a block branch. Keep adjacent actions clear. */
.scene-frame:is([data-tour-focus],[data-tour-keep]){margin-inline:auto!important;align-self:center!important}
body:has(.scene-frame:is([data-tour-focus],[data-tour-keep])) :is(#observation-title,[data-session-stop]):is([data-tour-focus],[data-tour-keep]){margin-inline:auto!important;margin-block-end:6px!important;text-align:center!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-legend{justify-content:center!important;min-width:0!important;overflow-wrap:anywhere!important}
.scene-frame:is([data-tour-focus],[data-tour-keep]) .scene-legend > *{min-width:0!important;max-width:100%!important;white-space:normal!important;overflow-wrap:anywhere!important}
.sim-visual[data-tour-status-panel] :is([data-art-status],[data-art-stopped]){visibility:hidden!important}
.sim-illustration > [data-scope-art]{pointer-events:none!important}
.sim-illustration[data-tour-scope-ready] > [data-art-status]{display:block!important}
.sim-illustration > [data-scope-art] svg{display:inline!important;max-width:none!important;max-height:none!important}
.sim-illustration > [data-tour-symbols]{display:none!important;pointer-events:none!important}
@media (max-width:600px){.sim-illustration > [data-tour-symbols]{display:inline!important}}
[data-tour-visual-budget] .teach-scene[data-tour-focus]{width:min(100%,calc(var(--tour-visual-height) * 16 / 9))!important;max-height:var(--tour-visual-height)!important}
[data-session-stop][data-tour-focus]{display:block!important;min-height:44px!important;white-space:normal!important}
.ld-export-options[data-tour-keep]{display:flex!important;flex-direction:column!important;align-items:start!important;gap:4px!important;padding:4px!important}
.ld-export-options[data-tour-keep] label{min-height:0!important;font-size:16px!important;line-height:1.35!important;white-space:normal!important}
/* Center bounded source blocks even when their ancestors are block containers. */
[data-tour-focus]:is(h1,h2,h3,p,.teach-scene),[data-tour-keep]:is(h1,h2,h3,p,.teach-scene){margin-inline:auto!important}
body[data-tour-composition=split] :is([data-tour-focus],[data-tour-keep]):is(h1,h2,h3,p){width:100%!important;max-width:36rem!important;margin-inline:0!important;text-align:start!important;hyphens:none!important;overflow-wrap:break-word!important}
body[data-tour-composition=split] :is([data-tour-focus],[data-tour-keep]):is(h1,h2,h3){font-size:clamp(26px,5.5vw,36px)!important;line-height:1.18!important}
body[data-tour-composition=split] :is([data-tour-focus],[data-tour-keep]):is(p){font-size:clamp(17px,3.2vw,20px)!important;line-height:1.5!important}
body[data-tour-composition=split] :is([data-tour-focus],[data-tour-keep]):is(h1,h2,h3)+[data-tour-keep]{margin-block-start:.65rem!important}
body[data-tour-composition=split]{text-align:start!important}
body[data-tour-composition=split] [data-tour-focus]:is(h1,h2,h3,p){outline:none!important}
@media (max-width:600px) and (min-height:235px){
  body[data-tour-board] :is(.teach-scene,.imitate-stage)[data-tour-focus],
  body[data-tour-board] .imitate-stage[data-tour-branch]{box-sizing:border-box!important;width:min(100%,calc(var(--tour-visual-height, 180px) * 2))!important;max-width:100%!important;margin-inline:auto!important;align-self:center!important}
  body[data-tour-board] .imitate-stage[data-tour-branch]>svg{display:block!important;width:100%!important;height:auto!important;margin-inline:auto!important}
}
body[data-tour-composition=stack] :is([data-tour-focus],[data-tour-keep]):is(h1,h2,h3){font-size:clamp(18px,5vw,26px)!important;line-height:1.2!important}
body[data-tour-composition=stack] :is([data-tour-focus],[data-tour-keep]):is(p){font-size:16px!important;line-height:1.4!important}
`;

function seedPreview(doc, messages) {
  const t = (key) => messages?.[key] || key;
  const tree = doc.querySelector("[data-tree]");
  if (tree) {
    // Match the fixed Signal Catch workspace example. No file handles are opened.
    const rows = [
      ["Signal Catch", 0], ["Learning", 1], ["manifest.json", 2],
      ["Sessions", 2], ["samples.jsonl", 3], ["session-01.json", 3],
      ["Logs", 1], ["operation-log.json", 2], ["learning-package.zip", 1]
    ];
    tree.replaceChildren(...rows.map(([name, depth]) => {
      const row = doc.createElement("div");
      row.className = depth ? "ld-tree-item" : "ld-root-button";
      row.style.paddingInlineStart = (depth * .65 + .4) + "rem";
      row.textContent = name;
      return row;
    }));
    tree.children[2].setAttribute("aria-current", "true");
    const tabs = doc.querySelector("[data-tabs]");
    if (tabs) {
      const tab = doc.createElement("span");
      tab.className = "ld-tab";
      tab.dataset.active = "true";
      tab.textContent = "manifest.json";
      tabs.replaceChildren(tab);
    }
    const editor = doc.querySelector("[data-editor-content]");
    if (editor) {
      const code = doc.createElement("pre");
      code.className = "ld-editor-text";
      code.textContent = JSON.stringify({ schema: "shadowplayer.learning.v1", game: "Signal Catch", examples: 2 }, null, 2);
      editor.replaceChildren(code);
    }
    const count = doc.querySelector("[data-tab-count]");
    if (count) count.textContent = format(t("Open tabs: {count}"), { count: 1 });
    const stats = doc.querySelector("[data-statistics]");
    if (stats) stats.textContent = format(t("Example sample records: {count}"), { count: 2 }) + " · " + t("Model status: Not trained · example only");
  }
  const main = doc.querySelector("main.feature-main");
  if (main) {
    const note = doc.createElement("p");
    note.className = "feature-boundary-note";
    note.dataset.tourSynthetic = "";
    note.textContent = t("Demo only · no game input or model request");
    main.prepend(note);
  }
}

// Preview documents have no executable scripts, live forms, navigation or external resources.
export function preparePreview(html, pageUrl, messages, policies, locale) {
  if (!allowed(pageUrl)) throw new Error("Untrusted preview page");
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("script, noscript, iframe, frame, object, embed, audio, video, base, meta, dialog").forEach((node) => node.remove());
  doc.querySelectorAll("form").forEach((node) => {
    const replacement = doc.createElement("div");
    replacement.append(...node.childNodes);
    node.replaceWith(replacement);
  });
  doc.querySelectorAll("link").forEach((node) => {
    const href = node.getAttribute("href");
    let url;
    try { url = new URL(href || "", pageUrl); } catch { node.remove(); return; }
    if (node.rel !== "stylesheet" || !href || !allowed(url)) node.remove();
    else node.href = url.href;
  });
  doc.querySelectorAll("*").forEach((node) => {
    for (const attr of [...node.attributes]) {
      const name = attr.name.toLowerCase();
      if (name.startsWith("on") || ["srcset", "action", "formaction", "srcdoc", "ping", "target", "autofocus"].includes(name)) node.removeAttribute(attr.name);
      else if (name === "href" || name === "xlink:href") {
        if (node.tagName.toLowerCase() === "use" && !attr.value.startsWith("#")) {
          try {
            const url = new URL(attr.value, pageUrl);
            if (allowed(url)) node.setAttribute(attr.name, url.href);
            else node.removeAttribute(attr.name);
          } catch { node.removeAttribute(attr.name); }
        } else if (node.tagName.toLowerCase() !== "link" && !attr.value.startsWith("#")) node.removeAttribute(attr.name);
        if (node.tagName.toLowerCase() === "a") node.removeAttribute(attr.name);
      } else if (name === "src") {
        try {
          const url = new URL(attr.value, pageUrl);
          if (node.tagName.toLowerCase() === "img" && allowed(url)) node.setAttribute(attr.name, url.href);
          else node.removeAttribute(attr.name);
        } catch { node.removeAttribute(attr.name); }
      }
    }
  });
  const translations = new Map(Object.entries(messages || {}).map(([key, value]) => [normalize(key), value]));
  doc.querySelectorAll("[data-policy]").forEach((node) => {
    const parts = policyParts(policies?.[node.dataset.policy], node.children.length);
    if (!parts) return;
    const children = [...node.children];
    node.replaceChildren(...parts.map((part) => {
      if (part.index === undefined) return doc.createTextNode(part.text);
      const original = children[part.index];
      const copy = original.cloneNode(false);
      copy.textContent = original.matches("code") ? original.textContent : part.text;
      return copy;
    }));
  });
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
  let text;
  while ((text = walker.nextNode())) {
    if (text.parentElement?.closest("style, code, pre, [data-policy]")) continue;
    const translated = translations.get(normalize(text.textContent));
    if (translated) {
      const filled = translated.replace(/\{(current|total|count)\}/g, (_, key) => key === "total" ? "6" : "1");
      text.textContent = text.textContent.replace(text.textContent.trim(), filled);
    }
  }
  seedPreview(doc, messages);
  doc.documentElement.lang = locale;
  doc.documentElement.dir = locale === "ar" ? "rtl" : "ltr";
  const csp = doc.createElement("meta");
  csp.httpEquiv = "Content-Security-Policy";
  csp.content = previewCsp(root);
  const base = doc.createElement("base");
  base.href = pageUrl.href;
  const style = doc.createElement("style");
  style.textContent = "html,body{scroll-behavior:auto!important}header{position:static!important}[data-enter]{opacity:1!important;transform:none!important}[data-tour-focus]{outline:3px solid #50e3e6!important;outline-offset:4px!important;scroll-margin:24px!important}*{animation:none!important;transition:none!important}.route-grid{grid-template-columns:repeat(6,minmax(0,1fr))!important}.route-cell{min-width:0!important;min-height:clamp(20px,4vw,38px)!important}";
  const grid = doc.querySelector("[data-route-grid]");
  if (grid) {
    // Match the fixed board geometry in route-demo.js without executing its input handlers.
    grid.hidden = false;
    doc.querySelector("[data-route-fallback]")?.setAttribute("hidden", "");
    for (let index = 0; index < 30; index++) {
      const cell = doc.createElement("span");
      cell.className = "route-cell";
      if ([8, 14, 20].includes(index)) cell.classList.add("is-wall");
      if (index === 12) cell.classList.add("is-start", "is-player");
      if (index === 17) cell.classList.add("is-goal");
      cell.textContent = [8, 14, 20].includes(index) ? "×" : index === 12 ? "●" : index === 17 ? "◎" : "·";
      cell.removeAttribute("tabindex");
      grid.append(cell);
    }
  }
  doc.head.prepend(csp, base);
  style.textContent += "[data-tour-example]{display:grid;gap:4px;padding:8px;border:1px solid #40656c;border-radius:8px;background:#102326;color:#e8f1f2;font:600 14px/1.4 system-ui;overflow-wrap:anywhere}[data-tour-example] div{padding:5px 8px;border-inline-start:3px solid #47636a}[data-tour-example] .is-current,.tour-example-choice{border-color:#69edf1!important;color:#baf8f8!important;background:#173c44!important}[data-tour-example] [hidden]{display:none!important}";
  style.textContent += "body>header.nav,body>header.detail-header,.window-bar,.feature-sidebar,.app-statusbar,.detail-footer,body>footer{display:none!important}.app-window,.feature-window{display:block!important;min-height:100vh!important;height:auto!important}.feature-main{width:100%!important;max-width:none!important;overflow:visible!important}[data-tour-focus]{outline:1px solid #50e3e655!important;outline-offset:2px!important}";
  style.textContent += framingStyles;
  doc.head.append(style);
  return doc;
}

function installTour() {
  let strings = { en: fallback };
  let locale = getLocale();
  let localeResolved = !window.shadowPrivacy?.preferences || Boolean(new URLSearchParams(location.search).get("lang")) ||
    Boolean(document.querySelector("[data-locale-picker]")) || locale !== "en";
  let dictionary = {};
  let policies = {};
  let dialog, opener, frame, stage, screen, art, cinema, illustration, reticle, retry;
  let caption, sceneTitle, chapterSelect, range, timeLabel, playButton, openLink, routeLink, status;
  let stageToggle, feedback, scrub = null, pendingNoticeTimer = 0;
  let score, soundButton, music, musicButton, audioStatus, audioErrors, waitingForIntro = false;
  let activeIndex = -1, filmCopy = {};
  let cameraBox = null, stageSize = { width: 0, height: 0 }, screenSize = { width: 0, height: 0 };
  let illustrationSize = { width: 0, height: 0 };
  let artworkSize = { width: 0, height: 0, fullWidth: 0 };
  let compositionFallback = "";
  let warm = null, promoting = null, stageObserver = null;
  let position = 0, sceneIndex = -1, playing = false, ready = false, lastTick = 0, raf = 0, generation = 0;
  const requests = createTourRequests();
  let lastTarget = -1, localeRequest = 0, localeIncomplete = false, localeLoading = false, failed = false, lastSummary = "", lastTitle = "";
  const t = (key) => strings[locale]?.[key] || fallback[key] || dictionary[key] || key;
  const total = scenes.length * sceneDuration;
  const retryKey = () => locale === "ru" ? "Replay" : "Retry this start";
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const entry = document.querySelector("[data-tour-start]") || document.createElement("button");
  if (!entry.isConnected) {
    entry.type = "button";
    entry.className = "tour-entry tour-entry--page";
    entry.dataset.tourStart = "";
    const heading = document.querySelector("main h1");
    if (heading) heading.insertAdjacentElement("afterend", entry);
    else return;
  }
  entry.hidden = false;
  entry.textContent = t("watch");

  function updateEntry() { entry.textContent = t("watch"); }
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }
  function button(label, action) {
    const node = element("button", "tour-button", label);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }
  const icons = {
    play: "M8 5l12 7-12 7z", pause: "M8 5v14M16 5v14",
    previous: "M6 5v14M19 5L8 12l11 7z", next: "M18 5v14M5 5l11 7-11 7z",
    reset: "M4 11a8 8 0 1 1 2 6M4 4v7h7", exit: "M6 6l12 12M18 6L6 18",
    musicOff: "M9 17V5l11-2v12M9 8l11-2M5 21l16-16M5 17a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    musicOn: "M9 17V5l11-2v12M9 8l11-2M5 17a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM16 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    muted: "M4 9h4l5-4v14l-5-4H4zM17 9l5 6m0-6l-5 6",
    sound: "M4 9h4l5-4v14l-5-4H4zM16 9a4 4 0 0 1 0 6m2-9a8 8 0 0 1 0 12"
  };
  function labelControl(node, label, icon) {
    if (node.dataset.controlLabel === label && node.dataset.controlIcon === icon) return;
    node.dataset.controlLabel = label;
    node.dataset.controlIcon = icon;
    node.replaceChildren();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", icons[icon]);
    svg.append(path);
    node.append(svg, element("span", "tour-control-label", label));
    node.setAttribute("aria-label", label);
    node.title = label;
  }
  function control(label, icon, action) {
    const node = button("", action);
    node.classList.add("tour-control");
    labelControl(node, label, icon);
    return node;
  }
  function clock(ms) {
    const seconds = Math.floor(ms / 1000);
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }
  function updateControls() {
    if (!dialog) return;
    dialog.dataset.tourPlaying = String(playing);
    const playLabel = position >= total ? t("Replay") : playing ? t("Pause replay") : t("Play replay");
    const playIcon = playing ? "pause" : "play";
    labelControl(playButton, playLabel, playIcon);
    if (stageToggle) labelControl(stageToggle, playLabel, playIcon);
    const previous = dialog.querySelector("[data-tour-previous]");
    const next = dialog.querySelector("[data-tour-action=next]");
    previous?.setAttribute("aria-disabled", String(sceneIndex <= 0));
    next?.setAttribute("aria-disabled", String(sceneIndex >= scenes.length - 1));
    if (routeLink) routeLink.hidden = position < total - 5000;
    range.value = String(Math.floor(position));
    range.style.setProperty("--tour-progress", (100 * position / total) + "%");
    range.setAttribute("aria-valuetext", clock(position) + " / " + clock(total));
    const time = clock(position) + " / " + clock(total);
    if (timeLabel.textContent !== time) timeLabel.textContent = time;
    chapterSelect.value = String(chapterStarts().filter((start) => start <= sceneIndex).at(-1) ?? 0);
    chapterSelect.title = chapterSelect.selectedOptions[0]?.textContent || "";
  }
  function cancelAudioStarts() {
    if (score?.pending) score.disable();
    if (music?.pending) music.disable();
  }
  function updateAudioStatus() {
    if (!audioStatus) return;
    const names = [audioErrors?.music && t("backgroundMusic"), audioErrors?.score && t("filmSound")].filter(Boolean);
    audioStatus.textContent = names.length ? names.join(" · ") + " — " + t("audioUnavailable") : "";
    audioStatus.hidden = !names.length;
  }
  function pause(cancelScrub = true) {
    cancelAudioStarts();
    if (cancelScrub) scrub = null;
    waitingForIntro = false;
    playing = false;
    lastTick = 0;
    cancelAnimationFrame(raf);
    score?.silence();
    music?.silence();
    updateControls();
  }
  function play() {
    if (scrub) return;
    if (!ready && sceneIndex === 0 && position >= 9000) return;
    if (failed) void renderScene();
    if (position >= total) {
      position = 0;
      renderScene();
      if (localeIncomplete) void refreshLocale(true);
    }
    playing = true;
    lastTick = 0;
    updateControls();
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(tick);
  }
  function tick(now) {
    if (!playing || !dialog?.open) return;
    if (document.hidden) { pause(); return; }
    const canAdvance = ready || (sceneIndex === 0 && !failed && position < 9000);
    if (lastTick && canAdvance) {
      position = advancePosition(position, now - lastTick, true, playing, document.hidden);
      if (!ready && sceneIndex === 0 && position >= 9000) {
        position = 9000;
        updateCamera();
        pause();
        waitingForIntro = true;
        status.hidden = false;
        return;
      }
    }
    lastTick = canAdvance ? now : 0;
    const index = sceneAt(position);
    if (openLink) openLink.href = tourPageLink(scenes[index].path, locale, root, location.href);
    if (index !== sceneIndex) renderScene();
    else updateCamera();
    music?.sync({ position, playing, visible: !document.hidden, seeking: Boolean(scrub),
      ready: ready || Boolean(promoting?.loaded && promoting.index === index) });
    score?.sync({ position, playing, visible: !document.hidden, seeking: Boolean(scrub),
      ready: ready || (sceneIndex === 0 && !failed) });
    updateControls();
    if (position >= total) { pause(); return; }
    raf = requestAnimationFrame(tick);
  }
  function seek(value) {
    cancelAudioStarts();
    waitingForIntro = false;
    music?.silence();
    score?.silence();
    position = Math.max(0, Math.min(total, value));
    lastTick = 0;
    const index = sceneAt(position);
    if (openLink) openLink.href = tourPageLink(scenes[index].path, locale, root, location.href);
    if (index !== sceneIndex) renderScene();
    else updateCamera(true);
    updateControls();
  }
  function move(delta) {
    const target = tourMoveTarget(sceneIndex, delta);
    if (target !== null) seek(target);
  }
  // Only the inert copy is changed. These states mirror the existing guide illustrations.
  function updateArt(doc, step, state) {
    const art = doc.querySelector("[data-sim-visual]");
    if (!art) return;
    art.dataset.step = String(step);
    if (state.index === 6 || state.index === 8) art.setAttribute("data-tour-status-panel", "");
    const stepLabel = doc.querySelector('[data-sim-step="' + step + '"] strong')?.textContent;
    const status = doc.querySelector("[data-sim-status]");
    if (status && stepLabel) {
      status.textContent = format(dictionary["Step {current} of {total}"] || "Step {current} of {total}", { current: step + 1, total: 3 }) + " · " + stepLabel;
    }
    const one = (selector) => art.querySelector(selector);
    const visible = (selector, value) => one(selector)?.classList.toggle("is-visible", value);
    switch (art.dataset.sceneKind) {
      case "scope":
        visible("[data-art-options]", step === 0);
        visible("[data-art-scope]", step >= 1);
        visible("[data-art-content]", step >= 2);
        break;
      case "teach": {
        const point = [{ x: 80, y: 132, paddle: 62 }, { x: 238, y: 104, paddle: 205 }, { x: 390, y: 128, paddle: 354 }][step];
        const ball = one("[data-art-ball]");
        ball?.setAttribute("cx", point.x); ball?.setAttribute("cy", point.y);
        one("[data-art-paddle]")?.setAttribute("x", point.paddle);
        visible("[data-art-trace]", step >= 1);
        break;
      }
      case "path": {
        const point = [{ x: 86, y: 133 }, { x: 230, y: 106 }, { x: 368, y: 77 }][step];
        one("[data-art-marker]")?.setAttribute("cx", point.x);
        one("[data-art-marker]")?.setAttribute("cy", point.y);
        visible("[data-art-route]", step >= 1);
        break;
      }
      case "ai":
        // Text is the example default. Reviewing a suggestion never opts into vision.
        one("[data-art-text-card]")?.classList.toggle("is-selected", true);
        one("[data-art-vision-card]")?.classList.toggle("is-selected", false);
        one("[data-art-text-check]")?.classList.toggle("is-visible", true);
        one("[data-art-vision-check]")?.classList.toggle("is-visible", false);
        one("[data-art-vision-check]")?.classList.toggle("is-hidden", true);
        visible("[data-art-confirm]", step >= 2);
        break;
      case "package":
        visible("[data-art-files]", step >= 1 || art.dataset.simKind !== "load-learning-package");
        visible("[data-art-zip]", art.dataset.simKind === "export-learning-package" ? step >= 1 : step === 0);
        visible("[data-art-validation]", art.dataset.simKind === "load-learning-package" && step >= 1);
        visible("[data-art-arrow]", art.dataset.simKind === "export-learning-package" && step >= 1);
        art.querySelectorAll("[data-art-file]").forEach((node, i) => node.classList.toggle("is-current", i === Math.min(step, 1)));
        {
          const frame = packageFrame(state.index, step);
          if (!frame) break;
          // These source groups overlap in the SVG. Switch them without cross-fading.
          for (const [selector, show] of [["[data-art-files]", frame.files], ["[data-art-zip]", frame.zip],
            ["[data-art-validation]", frame.validation], ["[data-art-arrow]", frame.arrow]]) {
            const node = one(selector);
            if (node) {
              node.style.transition = "none";
              node.style.visibility = show ? "visible" : "hidden";
              node.classList.toggle("is-visible", show);
            }
          }
          let log = art.querySelector("[data-tour-log]");
          if (!log && frame.log) {
            const ns = "http://www.w3.org/2000/svg";
            log = doc.createElementNS(ns, "g");
            log.dataset.tourLog = "";
            const box = doc.createElementNS(ns, "rect");
            for (const [key, value] of Object.entries({ x: 153, y: 68, width: 174, height: 86, rx: 8, class: "art-panel" })) box.setAttribute(key, value);
            const label = doc.createElementNS(ns, "text");
            label.setAttribute("x", "211"); label.setAttribute("y", "117"); label.setAttribute("class", "art-text");
            label.textContent = "JSON";
            log.append(box, label);
            art.querySelector("svg")?.append(log);
          }
          if (log) log.style.visibility = frame.log ? "visible" : "hidden";
        }
        break;
      case "safety":
        ["[data-art-key-card]", "[data-art-stop-card]", "[data-art-focus-card]"].forEach((selector, i) =>
          one(selector)?.classList.toggle("is-current", i === step));
        visible("[data-art-stopped]", step >= 1);
        break;
      case "manual":
        art.querySelectorAll("[data-art-mode]").forEach((node) =>
          node.classList.toggle("is-current", node.dataset.artMode === "manual"));
        visible("[data-art-overlay]", false);
        one("[data-art-overlay]")?.style.setProperty("visibility", "hidden");
        one("[data-art-input]")?.style.setProperty("visibility", "hidden");
        break;
      case "rule":
        positionRuleChips(one("svg.sim-illustration"));
        visible("[data-art-rule]", step >= 1); visible("[data-art-learned]", step >= 2);
        break;
      case "boundary":
        visible("[data-art-overlap]", step >= 1);
        visible("[data-art-mask]", step >= 2); visible("[data-art-crop]", step >= 2);
        art.querySelectorAll(".art-handle").forEach((node) => node.classList.toggle("is-visible", step >= 2));
        break;
    }
    paintCompactSymbols(one("svg.sim-illustration"), art.dataset.sceneKind);
  }
  function updatePageArt(doc, step) {
    const player = doc.querySelector("[data-teach-player]");
    if (player) {
      player.style.setProperty("--teach-x", [18, 40, 62][step] + "%");
      player.classList.toggle("is-jumping", step === 1);
      const list = doc.querySelector("[data-teach-list]");
      const actions = [...doc.querySelectorAll("[data-teach-action]")];
      if (list && actions.length) {
        list.replaceChildren(...actions.slice(0, step + 1).map((action) => {
          const item = doc.createElement("li");
          item.textContent = action.textContent;
          return item;
        }));
      }
      const status = doc.querySelector("[data-teach-status]");
      doc.querySelector("[data-teach-signal]")?.classList.toggle("is-interacted", step === 2);
      const action = actions[step];
      if (status && action) status.textContent = format(dictionary["Sample action: {action}"] || "Sample action: {action}", { action: action.textContent });
    }
    const marker = doc.querySelector("[data-imitate-marker]");
    const route = doc.querySelector(".imitate-route--player");
    if (marker && route?.getTotalLength) {
      try {
        const point = route.getPointAtLength(route.getTotalLength() * [0, .5, 1][step]);
        marker.setAttribute("cx", point.x);
        marker.setAttribute("cy", point.y);
      } catch { /* Keep the initial marker if SVG geometry is unavailable. */ }
      const status = doc.querySelector("[data-imitate-status]");
      if (status) status.textContent = format(dictionary["Step {current} of {total}"] || "Step {current} of {total}", { current: [1, 3, 6][step], total: 6 });
    }
    const monitor = doc.querySelector("[data-scene-frame]");
    if (monitor) {
      monitor.classList.add("has-preview-cursor");
      monitor.style.setProperty("--preview-x", [30, 46, 58][step] + "%");
      monitor.style.setProperty("--preview-y", [68, 55, 40][step] + "%");
      doc.querySelector(".scope-overlay")?.classList.toggle("is-visible", step === 1);
    }
    const grid = doc.querySelector("[data-route-grid]");
    if (grid) {
      const path = [12, 6, 0, 1, 2, 3, 4, 5, 11, 17];
      [...grid.children].forEach((cell, index) => {
        cell.classList.toggle("is-path", path.slice(0, [1, 5, 10][step]).includes(index));
      });
    }
    const workspace = doc.querySelector(".ld-split-workspace");
    if (workspace) {
      workspace.dataset.activePane = step === 1 ? "editor" : "tree";
      const tree = doc.querySelector("[data-tree]");
      if (tree) [...tree.children].forEach((node, index) => {
        if (index === 2) node.setAttribute("aria-current", "true");
        else node.removeAttribute("aria-current");
      });
    }
  }
  // Film-only annotations are synthetic and never activate source controls.
  function examplePanel(doc, anchor, labels) {
    let panel = doc.querySelector("[data-tour-example]");
    if (!panel) {
      panel = doc.createElement("div");
      panel.dataset.tourExample = "";
      panel.setAttribute("aria-hidden", "true");
      for (const label of labels) {
        const row = doc.createElement("div");
        row.textContent = label;
        panel.append(row);
      }
      anchor.append(panel);
    }
    return panel;
  }
  function annotateExample(doc, state, step) {
    const tr = (key) => dictionary[key] || key;
    const visual = doc.querySelector("[data-sim-visual]");
    if (state.kind === "teach") {
      const list = doc.querySelector("[data-teach-list]");
      if (visual) {
        const labels = (state.index >= 10 && state.index <= 12 ? ["Move right", "Jump"] : ["Move right", "Jump", "Interact"]).map((key, i) =>
          ["00.0", "00.4", "00.8"][i] + "s · " + tr(key));
        const panel = examplePanel(doc, visual, labels);
        [...panel.children].forEach((row, i) => {
          row.hidden = i > Math.min(step, labels.length - 1);
          row.classList.toggle("is-current", i === Math.min(step, labels.length - 1));
        });
      }
      if (list) list.dataset.tourSequence = String(step + 1);
    }
    if (state.index === 2) {
      const view = doc.querySelector("[data-sample-view]");
      if (view) view.value = step < 2 ? "signal-catch" : "";
      const status = doc.querySelector("[data-session-status]");
      if (status) status.textContent = tr(step === 1 ? "Preview running" : "Preview stopped");
      for (const selector of ["[data-view-allow]", "[data-session-start]", "[data-session-stop]"]) {
        const node = doc.querySelector(selector);
        const current = selector === ["[data-view-allow]", "[data-session-start]", "[data-session-stop]"][step];
        if (node) {
          node.classList.toggle("tour-example-choice", current);
          node.disabled = !current;
        }
      }
    }
    if (state.kind === "ai") {
      const anchor = visual || doc.querySelector(".ai-sample-output");
      if (anchor) {
        const panel = examplePanel(doc, anchor, [
          tr("Review sample suggestion"), tr("Sample suggestion: move toward the gold signal."),
          tr("Accept as training label") + " / " + tr("Reject suggestion")
        ]);
        [...panel.children].forEach((row, i) => {
          row.hidden = i > step;
          row.classList.toggle("is-current", i === step);
        });
      }
      const output = doc.querySelector("[data-ai-output]");
      if (output) output.textContent = tr(step > 0 ? "Sample suggestion: move toward the gold signal."
        : "Choose a provider and mode, then preview a synthetic sample analysis.");
      // The film shows the pending choice without making it for the viewer.
      for (const [selector, current] of [["[data-ai-accept]", false], ["[data-ai-reject]", false]]) {
        const node = doc.querySelector(selector);
        if (node) {
          node.disabled = step === 0;
          node.classList.toggle("tour-example-choice", current);
        }
      }
    }
    if ((state.index === 6 || state.index === 8) && visual) {
      const labels = state.index === 6
        ? ["Manual mode", "Manual mode is selected and learned overlays stay hidden.", "No game input was sent."]
        : ["ESCAPE CAN STOP THE PREVIEW", "STOP CONTROL IS EXPLICIT", "FOCUS LOST · PREVIEW STOPPED"];
      const panel = examplePanel(doc, visual, labels.map(tr));
      [...panel.children].forEach((row, i) => {
        row.hidden = i !== step;
        row.classList.toggle("is-current", i === step);
      });
    }
    if (state.index >= 21 && state.index <= 23 && visual) {
      const labels = state.index === 21 ? ["manifest.json", "samples.json", "Learning ZIP (samples + KNN model)"] :
        state.index === 22 ? ["samples.json", "Learning ZIP (samples + KNN model)", "Validate sample structure"] :
        ["samples.json", "Learning ZIP (samples + KNN model)", "Operation log JSON (separate)"];
      const panel = examplePanel(doc, visual, labels.map(tr));
      [...panel.children].forEach((row, i) => {
        const current = step;
        row.hidden = i !== current;
        row.classList.toggle("is-current", !row.hidden);
      });
    } else if (state.kind === "data") {
      const anchor = visual || doc.querySelector("[data-export-result]") || doc.querySelector(".ld-export");
      if (anchor) {
        const panel = examplePanel(doc, anchor, [
          tr("Learning ZIP (samples + KNN model)"), tr("Operation log JSON (separate)")
        ]);
        [...panel.children].forEach((row, i) => {
          row.hidden = i > (step === 0 ? 0 : 1);
          row.classList.toggle("is-current", i === Math.min(step, 1));
        });
      }
    }
  }
  // Synthetic examples follow the same playhead as the film, including when paused.
  function animateExample(doc, state, step) {
    if ([3, 4, 5].includes(state.index)) {
      paintTourScope(doc.querySelector("[data-sim-visual] > svg.sim-illustration"), state);
    }
    const clampUnit = (n) => Math.max(0, Math.min(1, n));
    const teaching = state.index >= 10 && state.index <= 12
      ? teachGuideMotion(state.index, state.time, state.still) : teachMotion(state.time, state.still);
    const progress = state.kind === "teach" ? teaching.travel :
      state.still ? (step / 2) : clampUnit((state.time - 2000) / 7000);
    if (state.index === 26) {
      const connector = doc.querySelector("[data-flow-connector]");
      const pulse = connector?.querySelector(".health-flow-pulse");
      const { part, left } = healthFlowPosition(state.time, state.still);
      for (const node of doc.querySelectorAll("[data-flow-node]")) {
        node.dataset.flowActive = String(node.dataset.flowNode === (part === 1 ? "worker" : "host"));
      }
      for (const node of doc.querySelectorAll("[data-flow-step]")) node.dataset.flowActive = String(Number(node.dataset.flowStep) === part);
      if (pulse) {
        pulse.style.opacity = "1";
        pulse.style.left = left + "%";
      }
    }
    if (state.kind === "teach") {
      const player = doc.querySelector("[data-teach-player]");
      if (player) {
        player.style.setProperty("--teach-x", (18 + 44 * progress) + "%");
        player.style.bottom = (13 + 18 * teaching.jump) + "%";
        player.classList.toggle("is-jumping", teaching.jump > 0);
      }
    }
    if (state.kind === "teach") {
      const visual = doc.querySelector('[data-sim-visual][data-scene-kind="teach"]');
      const trace = visual?.querySelector("[data-art-trace]");
      const ball = visual?.querySelector("[data-art-ball]");
      if (trace && ball) {
        try {
          const length = trace.getTotalLength(), point = trace.getPointAtLength(length * progress);
          trace.style.strokeDasharray = String(length);
          trace.style.strokeDashoffset = String(length * (1 - progress));
          trace.style.opacity = progress > 0 ? "1" : "0";
          const paddle = visual.querySelector("[data-art-paddle]");
          paddle?.setAttribute("x", Math.max(40, Math.min(370, point.x - 31)));
          ball.setAttribute("cx", point.x);
          ball.setAttribute("cy", point.y);
        } catch { /* Keep the original illustration if geometry is unavailable. */ }
      }
    }
    if (state.kind === "imitate") {
      const comparison = comparisonMotion(state.index, state.time, state.still);
      const playerProgress = comparison?.player ?? progress;
      const modelProgress = comparison?.model ?? clampUnit((progress - .10) / .90);
      const draw = (route, dot, p, square = false) => {
        try {
          const length = route.getTotalLength(), point = route.getPointAtLength(length * p);
          route.style.strokeDasharray = String(length);
          route.style.strokeDashoffset = String(length * (1 - p));
          route.style.opacity = p > 0 ? "1" : "0";
          route.style.transition = "none";
          route.style.visibility = p > 0 ? "visible" : "hidden";
          dot.style.visibility = !square || (p > 0 && Math.abs(playerProgress - modelProgress) > .025) ? "visible" : "hidden";
          dot.setAttribute(square ? "x" : "cx", square ? point.x - 6 : point.x);
          dot.setAttribute(square ? "y" : "cy", square ? point.y - 6 : point.y);
        } catch { /* Keep the static route if SVG geometry is unavailable. */ }
      };
      const visual = doc.querySelector('[data-sim-visual][data-scene-kind="path"]');
      const trace = visual?.querySelector("[data-art-route]");
      const ball = visual?.querySelector("[data-art-marker]");
      if (trace && ball) {
        const ns = "http://www.w3.org/2000/svg", svg = visual.querySelector("svg");
        let model = visual.querySelector("[data-tour-model]");
        let follower = visual.querySelector("[data-tour-follower]");
        if (!model) {
          model = doc.createElementNS(ns, "path");
          model.dataset.tourModel = "";
          // Follow the player's first curve before taking a different line.
          model.setAttribute("d", "M86 135 Q106.7 95.85 138.52 86.04 Q176.1 146 230 119 T368 78");
          model.setAttribute("fill", "none");
          model.setAttribute("stroke", "#ffc77d");
          model.setAttribute("stroke-width", "4");
          svg.append(model);
          follower = doc.createElementNS(ns, "rect");
          follower.dataset.tourFollower = "";
          follower.setAttribute("width", "12"); follower.setAttribute("height", "12");
          follower.setAttribute("rx", "2"); follower.setAttribute("fill", "#ffc77d");
          svg.append(follower);
        }
        draw(trace, ball, playerProgress);
        draw(model, follower, modelProgress, true);
        let gap = visual.querySelector("[data-tour-gap]");
        if (comparison && !gap) {
          gap = doc.createElementNS(ns, "line");
          gap.dataset.tourGap = "";
          gap.setAttribute("stroke", "#e8e9cc"); gap.setAttribute("stroke-width", "2");
          gap.setAttribute("stroke-dasharray", "3 4"); svg.append(gap);
        }
        if (gap) {
          gap.style.visibility = "hidden";
          if (comparison?.split && state.index !== 14 && modelProgress > .25) {
            try {
              const at = Math.min(modelProgress, .55);
              const a = trace.getPointAtLength(trace.getTotalLength() * at);
              const b = model.getPointAtLength(model.getTotalLength() * at);
              for (const [key, value] of Object.entries({ x1: a.x, y1: a.y, x2: b.x, y2: b.y })) gap.setAttribute(key, value);
              gap.style.visibility = "visible";
            } catch { /* Leave the guide hidden without SVG geometry. */ }
          }
        }
      }
      const svg = doc.querySelector(".imitate-stage svg");
      const player = svg?.querySelector(".imitate-route--player");
      const shadow = svg?.querySelector(".imitate-route--model");
      const marker = svg?.querySelector("[data-imitate-marker]");
      if (!player || !shadow || !marker) return;
      let follower = svg.querySelector("[data-tour-imitator]");
      if (!follower) {
        follower = doc.createElementNS("http://www.w3.org/2000/svg", "rect");
        follower.dataset.tourImitator = "";
        follower.setAttribute("width", "14"); follower.setAttribute("height", "14");
        follower.setAttribute("rx", "2"); follower.setAttribute("fill", "#ffc77d");
        shadow.style.stroke = "#ffc77d"; svg.append(follower);
      }
      draw(player, marker, playerProgress);
      draw(shadow, follower, modelProgress, true);
    }
  }
  function updateCamera(force = false, immediate = false) {
    const state = filmAt(position, reduced.matches);
    if (failed) return;
    const opening = state.index === 0 && state.art;
    if (!opening && (!ready || !frame?.contentDocument || state.index !== activeIndex)) return;
    const step = state.index >= 10 && state.index <= 12 ? teachGuideMotion(state.index, state.time, state.still).step :
      state.kind === "teach" ? teachMotion(state.time, state.still).step : Math.min(2, state.shot);
    const targetKey = state.shot * 10 + step;
    const openingLine = opening ? strings[locale]?.[["openingA", "openingB", "openingC"][state.cue]] : "";
    const line = filmCopy[locale]?.[state.key] || openingLine ||
      (locale === "en" ? filmCopy.en?.[state.key] || (opening ? fallbackOpening[state.cue] : lastSummary) : "");
    const visibleLine = localeResolved ? line : "";
    const captionChanged = caption.textContent !== visibleLine;
    if (captionChanged) { caption.textContent = visibleLine; resetStoryScroll(); }

    // Content changes can resize the stage even when the window does not.
    // Measure after text is applied, and only at a layout or shot boundary.
    let changed = force || captionChanged || lastTarget !== targetKey;
    if (changed) {
      stageSize = { width: stage.clientWidth, height: stage.clientHeight };
    }
    const layoutKey = [state.index, state.shot, locale, stageSize.width, stageSize.height].join(":");
    let layout = compositionFallback === layoutKey ? "text" : illustrationLayout(state, stageSize.width, stageSize.height);
    if (stage.dataset.composition !== layout) {
      stage.dataset.composition = layout;
      illustration.hidden = layout === "text";
      changed = true;
    }
    const boardWide = useWideBoard(state.index, layout, stageSize.width, stageSize.height);
    if (stage.hasAttribute("data-board-wide") !== boardWide) {
      stage.toggleAttribute("data-board-wide", boardWide);
      changed = true;
    }
    if (changed) {
      screenSize = { width: screen.clientWidth, height: screen.clientHeight };
      const artworkSvg = art.firstElementChild;
      const safe = art.querySelector(".tour-art-safe");
      artworkSize = { width: safe.clientWidth, height: safe.clientHeight, fullWidth: artworkSvg.clientWidth };
      if (layout !== "text") illustrationSize = { width: illustration.clientWidth, height: illustration.clientHeight };
    }
    paintFilm(art, state, artworkSize);
    stage.style.setProperty("--film-art-opacity", String(closingOpacity(state)));
    stage.classList.toggle("is-art", state.art);
    const bridge = cinemaCue(state);
    cinema.hidden = !bridge.visible;
    cinema.style.opacity = String(bridge.opacity);
    if (bridge.visible) paintCinema(cinema, {
      index: state.index, chapter: scenes[state.index].chapter, time: state.time,
      t: bridge.t, still: state.still, width: stageSize.width, height: stageSize.height
    });
    if (layout !== "text") paintIllustration(illustration, { ...state, ...illustrationSize });
    // The source nodes carry their own focus outline, so it follows reflow.
    reticle.hidden = true;
    if (!ready || !frame?.contentDocument || state.index !== activeIndex) return;
    const doc = frame.contentDocument;
    if (changed) {
      lastTarget = targetKey;
      doc.body.dataset.tourComposition = layout;
      doc.body.toggleAttribute("data-tour-board", state.index === 9 || state.index === 13);
      doc.body.toggleAttribute("data-tour-document-context", [24, 25, 27, 28].includes(state.index));
      updateArt(doc, step, state);
      updatePageArt(doc, step);
      annotateExample(doc, state, step);
      if (state.index === 0) {
        framePreview(doc, ["#hero-h", ".nav__logo", ".home-brand-banner"]);
      } else {
        const shot = state.index === 9 ? state.shot : step;
        const group = previewCompositionGroup(state.index, shot);
        if (group) doc.body.dataset.tourCompositionGroup = group;
        else delete doc.body.dataset.tourCompositionGroup;
        const monitorPlan = state.index === 2
          ? monitorPreviewPlan(shot, doc.documentElement.clientWidth, doc.documentElement.clientHeight) : null;
        let focus = framePreview(doc, monitorPlan || previewFramingPlan(state.index, shot, screenSize.height < 235));
        fitPreview(doc);
        if (layout !== "text") {
          if (previewSourceClipped(doc)) {
            // Long translations take priority over the illustration. Remember this
            // layout only for the current shot and size to avoid repeated reflow.
            compositionFallback = layoutKey;
            layout = "text";
            stage.dataset.composition = layout;
            illustration.hidden = true;
            doc.body.dataset.tourComposition = layout;
            screenSize = { width: screen.clientWidth, height: screen.clientHeight };
            focus = framePreview(doc, monitorPlan || previewFramingPlan(state.index, shot, true));
            fitPreview(doc);
          }
        }
        if (scenes[state.index].path.startsWith("features/")) {
          fitFeaturePreview(doc);
        }
        const shortResult = (state.index === 20 && shot === 2) || (state.index === 26 && shot === 1);
        const sourceClipped = () => previewSourceClipped(doc);
        if (shortResult && sourceClipped()) {
          focus = framePreview(doc, framingPlan(state.index, shot, true));
          fitPreview(doc);
          if (sourceClipped()) {
            focus = framePreview(doc, [state.index === 20 ? "[data-export-result]" : '[data-flow-step="2"]']);
          }
        }
        fitDocumentContext(doc, state.index, shot);
        if (state.index >= 24 && ![24, 25, 27, 28].includes(state.index) && focus) {
          const clipped = previewSourceClipped(doc);
          if (clipped && !shortResult && focus.parentElement?.id) {
            const id = focus.parentElement.id;
            framePreview(doc, ["#" + id + " > h2", "#" + id + " > .topic-label", "main h1"]);
          }
        }
      }
    }
    animateExample(doc, state, step);
    if (changed) {
      fitTourSvgLabels(doc);
      const boxes = [...doc.querySelectorAll("[data-tour-focus], [data-tour-keep]")]
        .map((node) => node.getBoundingClientRect()).filter((box) => box.width && box.height);
      cameraBox = boxes.length ? {
        left: Math.min(...boxes.map((box) => box.left)), right: Math.max(...boxes.map((box) => box.right)),
        top: Math.min(...boxes.map((box) => box.top)), bottom: Math.max(...boxes.map((box) => box.bottom))
      } : null;
    }
    // Apply the current shot's transform after measuring its current content.
    const lens = cameraTransform(screenSize.width, screenSize.height, cameraBox, cameraMotion(state));
    frame.style.transform = "translate(" + lens.x + "px," + lens.y + "px) scale(" + lens.scale + ")";
  }
  function pageText(path) {
    const url = localUrl(path);
    if (!allowed(url) || !scenes.some((scene) => scene.path === path)) return Promise.reject(new Error("Invalid route"));
    return requests.get(url.href, "pages");
  }
  function beginPending(index) {
    clearTimeout(pendingNoticeTimer);
    const chapter = scenes[index].chapter;
    openLink.href = tourPageLink(scenes[index].path, locale, root, location.href);
    openLink.textContent = t("open");
    if (activeIndex < 0) {
      sceneTitle.textContent = t("chapter") + " " + chapter + " · " + t(chapterKeys[chapter - 1]) +
        " · " + (index + 1) + "/" + scenes.length;
      caption.textContent = "";
    }
    status.textContent = t("loading");
    feedback.classList.remove("is-failed");
    feedback.removeAttribute("tabindex");
    feedback.removeAttribute("aria-labelledby");
    status.hidden = true;
    retry.remove();
    delete status.dataset.tourFailure;
    status.removeAttribute("role");
    const wasHidden = stage.classList.contains("is-failed") || stage.classList.contains("is-delayed");
    stage.classList.remove("is-failed", "is-delayed");
    if (wasHidden) stage.classList.add("is-delayed");
    stage.classList.add("is-pending");
    stage.setAttribute("aria-busy", "true");
    const token = generation;
    pendingNoticeTimer = setTimeout(() => {
      if (token !== generation || !dialog?.open) return;
      if (index === 0) return;
      status.hidden = false;
      // Keep the previous complete frame and its caption while loading.
      // The status identifies the pending transition without exposing the page.
    }, 350);
    resetStoryScroll();
  }
  function discardPending() {
    clearTimeout(pendingNoticeTimer);
    promoting?.cancel();
    promoting = null;
  }

  // Prepare at most one additional sandboxed frame while the current one
  // remains visible. A canceled job cannot replace the active frame.
  function prepareFrame(index) {
    const scene = scenes[index], currentLocale = locale;
    let settle, timer = 0;
    const job = {
      index, locale: currentLocale, frame: null, cancelled: false, loaded: false,
      promise: new Promise((resolve) => { settle = resolve; }),
      cancel() {
        this.cancelled = true;
        clearTimeout(timer);
        this.frame?.remove();
        settle(null);
      }
    };
    void (async () => {
      try {
        const html = await pageText(scene.path);
        if (job.cancelled || !dialog?.open || locale !== currentLocale) { job.cancel(); return; }
        const page = preparePreview(html, localUrl(scene.path), dictionary, policies, currentLocale);
        job.title = normalize(page.querySelector("main h1")?.textContent);
        const summaryNode = page.querySelector("[data-seo-summary]");
        job.summary = scene.captionKey ? dictionary[scene.captionKey] || scene.captionKey :
          normalize(summaryNode?.dataset.policy ? policies[summaryNode.dataset.policy] : summaryNode?.textContent);
        const nextFrame = element("iframe", "tour-frame tour-frame--pending");
        job.frame = nextFrame;
        nextFrame.title = job.title || t("title");
        nextFrame.dataset.tourPreload = "";
        nextFrame.setAttribute("sandbox", "allow-same-origin");
        nextFrame.setAttribute("tabindex", "-1");
        nextFrame.setAttribute("aria-hidden", "true");
        nextFrame.inert = true;
        timer = setTimeout(() => job.cancel(), 6000);
        nextFrame.addEventListener("load", () => {
          clearTimeout(timer);
          if (!job.cancelled && nextFrame.isConnected) { job.loaded = true; settle(job); }
          else job.cancel();
        }, { once: true });
        nextFrame.srcdoc = "<!doctype html>" + page.documentElement.outerHTML;
        screen.append(nextFrame);
      } catch { job.cancel(); }
    })();
    return job;
  }
  function discardWarm() {
    warm?.cancel();
    warm = null;
  }
  function warmNext(index) {
    discardWarm();
    if (index < scenes.length && dialog?.open) warm = prepareFrame(index);
  }
  function showFailure(token) {
    if (token !== generation || !dialog?.open) return;
    discardPending();
    failed = true;
    stage.classList.add("is-pending", "is-failed");
    stage.setAttribute("aria-busy", "false");
    caption.textContent = "";
    pause();
    ready = true;
    status.textContent = t("unavailable");
    status.dataset.tourFailure = "";
    feedback.classList.add("is-failed");
    feedback.tabIndex = 0;
    feedback.setAttribute("aria-labelledby", status.id);
    status.setAttribute("role", "status");
    feedback.append(retry);
    status.hidden = false;
  }
  function resetStoryScroll() {
    if (!sceneTitle || !caption || !openLink) return;
    sceneTitle.parentElement.scrollTop = 0;
    sceneTitle.scrollTop = 0;
    caption.scrollTop = 0;
    openLink.scrollTop = 0;
  }
  function updateSceneTitle() {
    const chapter = scenes[activeIndex]?.chapter;
    if (!chapter || !sceneTitle) return;
    const name = t(chapterKeys[chapter - 1]);
    const meta = [t("chapter") + " " + chapter, (activeIndex + 1) + "/" + scenes.length];
    sceneTitle.setAttribute("aria-label", [...meta, name, lastTitle].filter(Boolean).join(" · "));
    sceneTitle.replaceChildren(
      element("span", "tour-chapter-meta", meta.join(" · ")),
      ...(normalize(name).toLocaleLowerCase() !== normalize(lastTitle).toLocaleLowerCase()
        ? [element("span", "tour-chapter-name", name)] : []),
      element("span", "tour-scene-name", lastTitle)
    );
  }
  async function renderScene() {
    const index = sceneAt(position);
    if (localeLoading) { sceneIndex = index; return; }
    sceneIndex = index;
    const scene = scenes[index];
    const token = ++generation;
    score?.silence();
    discardPending();
    if (warm && (warm.index !== index || warm.locale !== locale)) discardWarm();
    beginPending(index);
    if (index === 0) updateCamera(true, true);
    requests.retain("pages", [scene, scenes[index + 1]].filter(Boolean).map((item) => localUrl(item.path).href));
    ready = false;
    failed = false;
    lastTick = 0;

    delete status.dataset.tourFailure;
    status.removeAttribute("role");
    status.textContent = t("loading");
    updateControls();
    try {
        const candidate = warm || prepareFrame(index);
        warm = null;
        promoting = candidate;
        const prepared = await candidate.promise;
        if (token !== generation || !dialog?.open || promoting !== candidate) { candidate.cancel(); return; }
        promoting = null;
        if (!prepared || !candidate.frame?.isConnected) { showFailure(token); return; }
        clearTimeout(pendingNoticeTimer);
        frame?.remove();
        frame = candidate.frame;
        frame.classList.remove("tour-frame--pending");
        delete frame.dataset.tourPreload;
        frame.dataset.tourPreview = "";
        activeIndex = index;
        lastTitle = candidate.title;
        lastSummary = candidate.summary;
        cameraBox = null;
        lastTarget = -1;
        ready = true;
        status.hidden = true;
        retry.remove();
        stage.classList.remove("is-pending", "is-delayed", "is-failed");
        stage.setAttribute("aria-busy", "false");
        updateSceneTitle();
        openLink.textContent = t("open");
        updateCamera(true, true);
        const currentFrame = frame;
        currentFrame.contentDocument?.fonts?.ready.then(() => {
          if (dialog?.open && frame === currentFrame) alignViewport();
        });
        resetStoryScroll();
        warmNext(index + 1);
        if (waitingForIntro && index === 0 && !document.hidden && !failed && !scrub) {
          waitingForIntro = false;
          play();
        }
    } catch {
      if (token === generation && dialog?.open) showFailure(token);
    }
  }
  function finish(instance) {
    if (dialog !== instance) return;
    stageObserver?.disconnect();
    stageObserver = null;
    cancelAnimationFrame(resizeFrame);
    pause();
    score?.disable();
    score = null;
    music?.disable();
    music = null;
    generation++;
    localeRequest++;
    localeLoading = false;
    discardPending();
    discardWarm();
    requests.cancel("pages");
    requests.cancel("locale");
    requests.cancel("film");
    frame = null;
    activeIndex = -1;
    dialog = null;
    instance.remove();
    if (opener?.isConnected) opener.focus();
  }
  function close(instance = dialog) {
    if (!instance || instance !== dialog) return;
    if (instance.open) instance.close();
    finish(instance);
  }
  function buildDialog() {
    dialog = element("dialog", "tour-dialog");
    dialog.setAttribute("aria-labelledby", "tour-title");
    const shell = element("div", "tour-shell");
    const header = element("header", "tour-header");
    const title = element("h2", "tour-title", t("title"));
    title.id = "tour-title";
    const exit = control(t("exit"), "exit", () => close());
    exit.dataset.tourExit = "";
    const headerActions = element("div", "tour-header-actions");
    const soundInstance = dialog;
    audioErrors = { score: false, music: false };
    audioStatus = element("p", "tour-audio-status");
    audioStatus.setAttribute("role", "status");
    audioStatus.setAttribute("aria-live", "polite");
    audioStatus.hidden = true;
    soundButton = control(t("filmSound"), "muted", () => {
      if (score?.enabled || score?.pending) score.disable();
      else if (score) void score.enable();
    });
    soundButton.dataset.tourSound = "";
    soundButton.setAttribute("aria-pressed", "false");
    const soundControl = soundButton;
    score = createTourScore({ onChange(enabled, pending, unavailable) {
      if (dialog !== soundInstance) return;
      labelControl(soundControl, t("filmSound"), enabled ? "sound" : "muted");
      soundControl.setAttribute("aria-pressed", String(enabled));
      soundControl.setAttribute("aria-busy", String(pending));
      audioErrors.score = unavailable;
      updateAudioStatus();
    } });
    musicButton = control(t("backgroundMusic"), "musicOff", () => {
      if (music?.enabled || music?.pending) music.disable();
      else if (music) void music.enable();
    });
    musicButton.dataset.tourMusic = "";
    musicButton.setAttribute("aria-pressed", "false");
    const musicControl = musicButton;
    music = createTourMusic({ onChange(enabled, pending, unavailable) {
      if (dialog !== soundInstance) return;
      labelControl(musicControl, t("backgroundMusic"), enabled ? "musicOn" : "musicOff");
      musicControl.setAttribute("aria-pressed", String(enabled));
      musicControl.setAttribute("aria-busy", String(pending));
      audioErrors.music = unavailable;
      updateAudioStatus();
    } });
    headerActions.append(musicButton, soundButton, exit);
    header.append(title, headerActions, audioStatus);
    const body = element("div", "tour-body");
    stage = element("div", "tour-stage is-art");
    screen = element("div", "tour-screen");
    art = element("div", "tour-artwork");
    art.innerHTML = filmArtwork;
    const artSafe = element("div", "tour-art-safe");
    artSafe.setAttribute("aria-hidden", "true");
    art.append(artSafe);
    cinema = createCinema(document);
    cinema.hidden = true;
    illustration = createIllustration(document);
    illustration.hidden = true;
    const watermark = element("img", "tour-watermark");
    watermark.src = new URL("./brand/kingsley-watermark.webp", import.meta.url).href;
    watermark.alt = "";
    watermark.setAttribute("aria-hidden", "true");
    watermark.draggable = false;
    reticle = element("div", "tour-reticle");
    reticle.setAttribute("aria-hidden", "true");
    stageToggle = control(t("Play replay"), "play", () => playing ? pause() : play());
    stageToggle.classList.add("tour-stage-toggle");
    stageToggle.dataset.tourStageToggle = "";
    status = element("p", "tour-stage-status");
    status.id = "tour-feedback-status";

    retry = button(t(retryKey()), () => {
      playButton.focus();
      position = sceneIndex * sceneDuration;
      lastTick = 0;
      if (localeIncomplete) void refreshLocale(true, true);
      else void renderScene();
    });
    retry.classList.add("tour-retry");
    feedback = element("div", "tour-feedback");
    feedback.append(status);
    stage.append(screen, art, illustration, cinema, reticle, watermark, stageToggle, feedback);
    // The artwork is painted after the dialog is attached.
    const story = element("section", "tour-story");
    sceneTitle = element("h3", "tour-chapter");
    caption = element("p", "tour-caption");
    caption.setAttribute("aria-live", "polite");
    caption.setAttribute("aria-atomic", "true");
    openLink = element("a", "tour-open", t("open"));
    openLink.dataset.tourOpen = "";
    openLink.href = tourPageLink(scenes[sceneAt(position)].path, locale, root, location.href);
    openLink.addEventListener("click", (event) => {
      const target = document.getElementById("control-details");
      if (!target || !isLocalGuideJump(location.href, openLink.href, event)) return;
      event.preventDefault();
      close();
      location.hash = "control-details";
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start", behavior: reduced.matches ? "auto" : "smooth" });
    });
    routeLink = element("a", "tour-open tour-route-link", t("Train your shadow"));
    const routeUrl = new URL(tourPageLink("index.html", locale, root, location.href));
    routeUrl.hash = "route-demo";
    routeLink.href = routeUrl.href;
    routeLink.hidden = true;
    routeLink.addEventListener("click", (event) => {
      const current = new URL(location.href), destination = new URL(routeLink.href);
      const homePaths = [root.pathname, new URL("index.html", root).pathname];
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
          current.origin !== destination.origin || !homePaths.includes(current.pathname) || current.search !== destination.search) return;
      const target = document.getElementById("route-demo");
      if (!target) return;
      event.preventDefault();
      close();
      location.hash = "route-demo";
      const heading = document.getElementById("route-demo-h") || target;
      heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
      target.scrollIntoView({ behavior: reduced.matches ? "auto" : "smooth" });
    });
    const links = element("div", "tour-links");
    links.append(openLink, routeLink);
    story.append(sceneTitle, caption, links);
    body.append(stage, story);
    const controls = element("footer", "tour-controls");
    chapterSelect = element("select", "tour-select");
    chapterSelect.dataset.tourChapter = "";
    chapterSelect.setAttribute("aria-label", t("chapter"));
    for (const start of chapterStarts()) {
      const option = element("option", "", t("chapter") + " " + scenes[start].chapter + " · " + t(chapterKeys[scenes[start].chapter - 1]));
      option.value = String(start);
      chapterSelect.append(option);
    }
    chapterSelect.addEventListener("change", () => {
      if (scrub) pause();
      seek(Number(chapterSelect.value) * sceneDuration);
    });
    range = element("input", "tour-range");
    range.dataset.tourProgress = "";
    range.type = "range";
    range.min = "0"; range.max = String(total); range.step = "100";
    range.setAttribute("aria-label", t("progress"));
    range.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || !event.isPrimary || scrub) return;
      scrub = { id: event.pointerId, resume: playing, instance: dialog };
      pause(false);
      try { range.setPointerCapture(event.pointerId); } catch { /* Window listeners cover uncaptured pointers. */ }
    });
    range.addEventListener("blur", () => { if (scrub) pause(); });
    range.addEventListener("lostpointercapture", (event) => {
      if (scrub?.id === event.pointerId) pause();
    });
    range.addEventListener("input", () => seek(Number(range.value)));
    timeLabel = element("span", "tour-time");
    const timeline = element("div", "tour-timeline");
    const scrubber = element("div", "tour-scrubber");
    const marks = element("div", "tour-chapter-marks");
    marks.setAttribute("aria-hidden", "true");
    for (const start of chapterStarts()) {
      const mark = element("span", "tour-chapter-mark");
      mark.style.insetInlineStart = (100 * start * sceneDuration / total) + "%";
      marks.append(mark);
    }
    scrubber.append(range, marks);
    timeline.append(scrubber, timeLabel);
    const actions = element("div", "tour-actions");
    playButton = control(t("Play replay"), "play", () => playing ? pause() : play());
    playButton.dataset.tourAction = "play";
    const next = control(t("Next step"), "next", () => move(1));
    next.dataset.tourAction = "next";
    const previous = control(t("Previous step"), "previous", () => move(-1));
    previous.dataset.tourPrevious = "";
    actions.append(previous, playButton,
      next, control(t("Reset replay"), "reset", () => {
        seek(0);
        if (localeIncomplete) void refreshLocale(true);
      }));
    controls.append(chapterSelect, timeline, actions);
    shell.append(header, body, controls);
    dialog.append(shell);
    document.body.append(dialog);
    const instance = dialog;
    instance.addEventListener("close", () => finish(instance), { once: true });
    instance.addEventListener("cancel", (event) => {
      event.preventDefault();
      close(instance);
    }, { once: true });
    dialog.addEventListener("keydown", (event) => {
      if (event.target.matches("input, select, button, a")) return;
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        event.preventDefault();
        move((event.key === "ArrowRight") !== (locale === "ar") ? 1 : -1);
      }
    });
  }
  function refreshLocaleView() {
    updateEntry();
    if (dialog?.open) {
      dialog.querySelector("#tour-title").textContent = t("title");
      labelControl(dialog.querySelector("[data-tour-exit]"), t("exit"), "exit");
      labelControl(soundButton, t("filmSound"), score?.enabled ? "sound" : "muted");
      labelControl(musicButton, t("backgroundMusic"), music?.enabled ? "musicOn" : "musicOff");
      updateAudioStatus();
      routeLink.textContent = t("Train your shadow");
      const routeUrl = new URL(tourPageLink("index.html", locale, root, location.href));
      routeUrl.hash = "route-demo";
      routeLink.href = routeUrl.href;
      chapterSelect.setAttribute("aria-label", t("chapter"));
      retry.textContent = t(retryKey());
      openLink.textContent = t("open");
      range.setAttribute("aria-label", t("progress"));
      for (const option of chapterSelect.options) {
        const chapter = scenes[Number(option.value)].chapter;
        option.textContent = t("chapter") + " " + chapter + " · " + t(chapterKeys[chapter - 1]);
      }
      const buttons = dialog.querySelectorAll(".tour-actions button");
      [buttons[0], buttons[2], buttons[3]].forEach((node, i) =>
        labelControl(node, t([controlKeys[2], controlKeys[3], controlKeys[4]][i]), ["previous", "next", "reset"][i]));
      updateControls();
      if (!stage.classList.contains("is-pending")) updateSceneTitle();
      const chapter = scenes[sceneIndex]?.chapter;
      const startsChapter = sceneIndex === 0 || scenes[sceneIndex - 1]?.chapter !== chapter;
      if (ready || sceneIndex === 0) updateCamera(true, true);
    }
  }
  async function refreshLocale(loadContent = false, startPreview = false) {
    const requested = getLocale();
    const next = tourLocales.has(requested) ? requested : "en";
    const changed = next !== locale;
    if (changed) {
      cancelAudioStarts();
      if (audioErrors) { audioErrors.score = false; audioErrors.music = false; updateAudioStatus(); }
      dictionary = {}; policies = {};
    }
    locale = next;
    const current = locale;
    const request = ++localeRequest;
    localeIncomplete = false;
    if (changed) requests.cancel("locale");
    if (changed && scrub) pause();
    if (dialog?.open && openLink) openLink.href = tourPageLink(scenes[sceneAt(position)].path, locale, root, location.href);
    updateEntry();
    const pendingPreview = Boolean(dialog?.open && (changed || startPreview || localeLoading));
    if (pendingPreview) {
      music?.silence();
      localeLoading = true;
      generation++;
      ready = false;
      discardPending();
      discardWarm();
      beginPending(sceneAt(position));
    }
    const resources = [
      ["assets/tour-strings.json?v=" + version, (value) => { strings = value; }, "strings"]
    ];
    if (loadContent) resources.push(
      ["assets/tour-film-copy.json?v=20261215-2", (value) => { filmCopy = value; }, "film"],
      ["assets/locales/" + current + ".json", (value) => { dictionary = value; }],
      ["assets/policies/" + current + ".json", (value) => { policies = value; }]
    );
    await Promise.allSettled(resources.map(async ([path, apply, group = "locale"]) => {
      try {
        const data = JSON.parse(await requests.get(localUrl(path).href, group));
        if (!data?.messages) throw new Error("Invalid locale resource");
        if (request !== localeRequest) return;
        apply(data.messages);
        refreshLocaleView();
      } catch {
        if (request === localeRequest) localeIncomplete = true;
      }
    }));
    if (request === localeRequest && pendingPreview && dialog?.open) {
      localeLoading = false;
      void renderScene();
    }
  }
  entry.addEventListener("click", () => {
    if (dialog?.open || typeof HTMLDialogElement === "undefined") return;
    opener = entry;
    position = 0; sceneIndex = 0; activeIndex = -1; ready = false; failed = false;
    buildDialog();
    dialog.showModal();
    if (typeof ResizeObserver === "function") {
      stageObserver = new ResizeObserver(alignViewport);
      stageObserver.observe(stage);
    }
    updateCamera(true, true);
    alignViewport();
    playButton.focus();
    status.textContent = t("loading");
    status.hidden = true;
    play();
    void refreshLocale(true, true);
  });
  let resizeFrame = 0;
  const shortLandscape = window.matchMedia("(max-height: 500px) and (min-width: 520px)");
  function alignViewport() {
    if (!dialog?.open) return;
    for (const node of [sceneTitle, caption]) {
      if (shortLandscape.matches) node.tabIndex = 0;
      else node.removeAttribute("tabindex");
    }
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(() => {
      if (dialog?.open) updateCamera(true, true);
    });
  }
  function finishScrub(event, cancelled = false) {
    if (!scrub || scrub.id !== event.pointerId) return;
    const current = scrub;
    scrub = null;
    if (!cancelled && current.instance === dialog && resumeAfterScrub(current, {
      open: Boolean(dialog?.open), failed, hidden: document.hidden, localeLoading, position, total
    })) play();
  }
  window.addEventListener("pointerup", (event) => finishScrub(event));
  window.addEventListener("pointercancel", (event) => finishScrub(event, true));
  window.addEventListener("blur", () => { if (scrub) pause(); });
  window.addEventListener("resize", alignViewport);
  document.addEventListener("visibilitychange", () => { if (document.hidden && dialog?.open) pause(); });
  reduced.addEventListener?.("change", () => { if (dialog?.open) updateCamera(true); });
  window.addEventListener("shadowplayer:localechange", () => { localeResolved = true; void refreshLocale(Boolean(dialog?.open)); });
  void refreshLocale();
}

if (root && typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", installTour, { once: true });
  else installTour();
}
