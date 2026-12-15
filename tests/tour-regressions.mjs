// Offline, read-only tour regression checks. Updated by OpenAI-Codex.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { scenes, sceneDuration, cameraTargets, chapterStarts, sceneAt, cameraAt, advancePosition, policyParts, createTourRequests, isLocalGuideJump } from "../assets/tour-scenes.mjs";
import { filmAt, filmPoint, filmSegment, filmPose, filmArtwork, filmViewport, filmFocus, framingPlan, paintFilm } from "../assets/tour-film.mjs";
import { createWorkspace } from "../app-ui/learning-data-model.mjs";
import { previewRoot, previewResourceAllowed, previewCsp, preparePreview, tourPageLink, resumeAfterScrub, healthFlowPosition, framePreview } from "../assets/tour.js";

const root = new URL("../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");
const json = async (path) => JSON.parse(await read(path));
const decode = (text) => text.replace(/&amp;/g, "&").replace(/&#39;|&apos;/g, "'")
  .replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&#(\d+);/g, (_, value) => String.fromCodePoint(Number(value)));
const normalize = (text) => decode(text.replace(/<[^>]*>/g, "")).replace(/\s+/g, " ").trim();
const hasToken = (html, token) => {
  if (token.startsWith("#")) return [...html.matchAll(/\bid=["']([^"']+)["']/g)].some((m) => m[1] === token.slice(1));
  if (token.startsWith(".")) return [...html.matchAll(/\bclass=["']([^"']+)["']/g)].some((m) => m[1].split(/\s+/).includes(token.slice(1)));
  if (token.startsWith("[")) return html.includes(token.slice(1, -1));
  return new RegExp("<" + token + "(?:\\s|>)", "i").test(html);
};

// The published project is the only CSP source, including in sandboxed srcdoc.
const moduleUrl = "https://kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js?v=20261215-3";
const trustedRoot = previewRoot(moduleUrl);
assert.equal(trustedRoot?.href, "https://kingsleyhk0323.github.io/ShadowPlayer/");
for (const url of [
  "https://evil.test/ShadowPlayer/assets/tour.js",
  "https://user@kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js",
  "http://kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js",
  "https://kingsleyhk0323.github.io/other/assets/tour.js",
  moduleUrl + "#fragment", "not a URL"
]) assert.equal(previewRoot(url), null, url);
for (const path of ["assets/system.css?v=1", "assets/brand/shadowplayer-banner-1600.jpg", "assets/font.woff2"]) {
  assert.equal(previewResourceAllowed(new URL(path, trustedRoot), trustedRoot), true, path);
}
for (const url of [
  "https://evil.test/ShadowPlayer/assets/system.css",
  "https://user:pass@kingsleyhk0323.github.io/ShadowPlayer/assets/system.css",
  "https://kingsleyhk0323.github.io/other/system.css",
  "https://kingsleyhk0323.github.io/ShadowPlayer/%2foutside",
  "https://kingsleyhk0323.github.io/ShadowPlayer/../outside",
  "javascript:alert(1)", "data:image/png;base64,AA", "not a URL"
]) assert.equal(previewResourceAllowed(url, trustedRoot), false, url);
assert.equal(previewResourceAllowed(moduleUrl, new URL("https://evil.test/ShadowPlayer/")), false);
assert.throws(() => previewCsp(new URL("https://evil.test/ShadowPlayer/")), /Untrusted/);
assert.throws(() => preparePreview("", new URL("https://evil.test/"), {}, {}, "en"), /Untrusted/);
const csp = previewCsp(trustedRoot);
const sourceUrl = trustedRoot.href;
assert.equal(csp, "default-src 'none'; style-src " + sourceUrl + " 'unsafe-inline'; img-src " + sourceUrl +
  " data:; font-src " + sourceUrl + "; base-uri " + sourceUrl + "; form-action 'none'");
assert.doesNotMatch(csp, /\*|'self'|script-src|https:\s/);

assert.equal(scenes.length, 29);
assert.equal(new Set(scenes.map((scene) => scene.path)).size, 29);
assert.deepEqual(chapterStarts().map((index) => scenes[index].chapter), [1, 2, 3, 4, 5, 6, 7]);
assert.equal(sceneAt(-1), 0);
assert.equal(sceneAt(sceneDuration), 1);
assert.equal(sceneAt(29 * sceneDuration), 28);
assert.deepEqual([0, sceneDuration / 3, 2 * sceneDuration / 3, 29 * sceneDuration].map(cameraAt), [0, 1, 2, 2]);
assert.equal(advancePosition(500, 1000, true, true, false), 600);
assert.equal(advancePosition(500, 50, false, true, false), 500);
assert.equal(advancePosition(500, 50, true, false, false), 500);
assert.equal(advancePosition(500, 50, true, true, true), 500);
assert.equal(advancePosition(29 * sceneDuration - 1, 100, true, true, false), 29 * sceneDuration);
const guide = "https://example.test/ShadowPlayer/features/nav-observe.html?lang=zh-Hant";
assert.equal(isLocalGuideJump(guide, "#control-details"), true);
assert.equal(isLocalGuideJump(guide, "?lang=en#control-details"), false);
assert.equal(isLocalGuideJump(guide, "?lang=zh-Hant&view=other#control-details"), false);
assert.equal(isLocalGuideJump(guide, guide + "#control-details", { ctrlKey: true }), false);
assert.equal(isLocalGuideJump(guide, guide + "#control-details", { button: 1 }), false);
assert.equal(isLocalGuideJump(guide, "https://other.test/ShadowPlayer/features/nav-observe.html#control-details"), false);
assert.equal(isLocalGuideJump(guide, "nav-teach.html#control-details"), false);
assert.equal(isLocalGuideJump(guide, "#%E0%A4%A"), false);
assert.deepEqual(policyParts("Before [2]B[/2] and [1]A[/1].", 2), [
  { text: "Before " }, { index: 1, text: "B" }, { text: " and " }, { index: 0, text: "A" }, { text: "." }
]);
for (const invalid of ["[1]A[/1]", "[1]A[/1][1]B[/1]", "[3]C[/3]", "[1]A[/2]"]) {
  assert.equal(policyParts(invalid, 2), null);
}
let calls = [];
const pending = [];
const pool = createTourRequests((url, options) => {
  calls.push({ url, signal: options.signal });
  return new Promise((resolve) => pending.push(resolve));
}, 1000);
const first = pool.get("page-a", "pages");
assert.equal(pool.get("page-a", "pages"), first, "Pending requests must be deduplicated");
await Promise.resolve();
pool.cancel("pages");
await assert.rejects(first, /aborted/);
assert.equal(calls[0].signal.aborted, true);
pending[0]({ ok: true, text: async () => "stale" });
const second = pool.get("page-a", "pages");
await Promise.resolve();
pending[1]({ ok: true, text: async () => "fresh" });
assert.equal(await second, "fresh");
assert.equal(await pool.get("page-a", "pages"), "fresh");
assert.equal(calls.length, 2, "A stale response must not replace the fresh result");
const busy = Array.from({ length: 5 }, (_, index) => pool.get("pending-" + index, "other"));
const settled = Promise.allSettled(busy);
await assert.rejects(pool.get("extra", "other"), /limit/);
pool.cancel("other");
assert.ok((await settled).every((item) => item.status === "rejected"));
const timeoutPool = createTourRequests(() => new Promise(() => {}), 15);
await assert.rejects(timeoutPool.get("slow", "pages"), /aborted/);
const workspace = createWorkspace();
assert.deepEqual(JSON.parse(workspace.items.find((item) => item.id === "file-signal-manifest").content),
  { schema: "shadowplayer.learning.v1", game: "Signal Catch", examples: 2 });

const sitemap = await read("sitemap.xml");
const routes = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => {
  const path = new URL(match[1]).pathname.replace(/^\/ShadowPlayer\//, "");
  return !path || path.endsWith("/") ? path + "index.html" : path;
});
assert.deepEqual([...routes].sort(), scenes.map((scene) => scene.path).sort());
const strings = await json("assets/tour-strings.json");
const locales = Object.keys(strings.messages);
assert.equal(locales.length, 18);
assert.equal(strings.signature, "OpenAI-Codex");
const keys = Object.keys(strings.messages.en).sort();
const controlKeys = ["Overview", "Game Monitor", "Teach", "Imitate", "AI assist, optional", "Learning data", "Architecture",
  "Play replay", "Pause replay", "Previous step", "Next step", "Reset replay", "Replay"];
const captions = [];
const svgLabels = [];
for (const scene of scenes) {
  assert.match(scene.path, /^(?:[a-z-]+\/)?[a-z-]+\.html$/);
  const html = await read(scene.path);
  assert.equal((html.match(/assets\/tour\.js\?v=20261215-4/g) || []).length, 1, scene.path);
  assert.equal((html.match(/assets\/tour\.css\?v=20261215-4/g) || []).length, 1, scene.path);
  for (const selector of cameraTargets(scene)) {
    for (const token of selector.split(/\s+/)) assert.ok(hasToken(html, token), scene.path + " missing " + token);
  }
  const match = html.match(/<p\b[^>]*\bdata-seo-summary\b[^>]*>([\s\S]*?)<\/p>/i);
  assert.ok(match, scene.path + " missing summary");
  captions.push(scene.captionKey || normalize(match[1]));
  if (scene.path.startsWith("features/")) {
    for (const label of html.matchAll(/<text\b[^>]*>([^<]+)<\/text>/gi)) svgLabels.push(normalize(label[1]));
  }
}
assert.equal(new Set(captions).size, 29, "Each scene needs a distinct useful caption");
for (const locale of locales) {
  assert.deepEqual(Object.keys(strings.messages[locale]).sort(), keys, locale);
  for (const key of ["story1", "story2"]) assert.doesNotMatch(strings.messages[locale][key], /[;:]/, locale);
  for (const value of Object.values(strings.messages[locale])) {
    assert.ok(typeof value === "string" && value.trim() && !/\{\w+\}/.test(value), locale);
  }
  const catalog = await json("assets/locales/" + locale + ".json");
  const policy = await json("assets/policies/" + locale + ".json");
  assert.ok(policyParts(policy.messages.p5, 2), locale + ": policy links");
  for (const key of controlKeys) assert.ok(catalog.messages[key], locale + ": " + key);
  for (const key of svgLabels) assert.ok(catalog.messages[key], locale + ": SVG " + key);
  for (let i = 0; i < scenes.length; i++) {
    const key = captions[i];
    assert.ok(scenes[i].path === "legal.html" ? policy.messages.p2 : catalog.messages[key], locale + ": " + scenes[i].path + ": " + key);
  }
}
const home = await read("index.html");
assert.match(home, /<button[^>]*data-tour-start[^>]*hidden[^>]*>Watch tour<\/button>/);
const source = await read("assets/tour.js");
assert.match(source, /sandbox", "allow-same-origin"/);
assert.doesNotMatch(source, /localStorage|sessionStorage|document\.cookie|sendBeacon|\.submit\(/);
assert.match(source, /visibilitychange/);
assert.match(source, /requests\.cancel\("pages"\)/);
assert.match(source, /requests\.cancel\("locale"\)/);
assert.match(source, /dialog !== instance/);
assert.match(source, /opener\?\.isConnected\) opener\.focus\(\)/);
assert.match(source, /prefers-reduced-motion/);
assert.match(source, /function showFailure\(token\)[\s\S]*?pause\(\)[\s\S]*?dataset\.tourFailure/);
assert.match(source, /token !== generation \|\| !dialog\?\.open/);
assert.match(source, /localeLoading\) \{ sceneIndex = index; return; \}/);
assert.match(source, /if \(changed\) requests\.cancel\("locale"\)/);
assert.match(source, /framePreview\(doc, plan\)/);
assert.doesNotMatch(source, /reticle\.style\.(left|top|width|height)/);
assert.match(source, /pendingFrame !== nextFrame/);
assert.match(source, /frame\?\.remove\(\);[\s\S]*?frame = nextFrame/);
assert.match(source, /data-tour-imitator|tourImitator/);
assert.match(source, /data-tour-model|tourModel/);
assert.match(source, /data-tour-example|tourExample/);
assert.match(source, /data-teach-list/);
assert.match(source, /data-ai-accept/);
assert.match(source, /data-ai-reject/);
assert.match(source, /data-sample-view/);
assert.match(source, /Learning ZIP \(samples \+ KNN model\)/);
assert.match(source, /Operation log JSON \(separate\)/);
const css = await read("assets/tour.css");
assert.match(css, /min-block-size: 44px/);
assert.match(css, /prefers-reduced-motion: reduce/);
assert.match(css, /max-height: 500px\) and \(min-width: 520px/);
assert.match(css, /grid-template-columns: minmax\(0, 1\.35fr\) minmax\(0, 1fr\)/);
assert.match(css, /\.tour-frame--pending \{ visibility: hidden/);
assert.match(css, /\.tour-story[\s\S]*?overflow: auto/);
assert.match(source, /sceneTitle\.parentElement\.scrollTop = 0/);
assert.match(source, /caption\.scrollTop = 0/);
assert.match(source, /openLink\.scrollTop = 0/);

const copy = await json("assets/tour-film-copy.json");
const cueKeys = Array.from({ length: 29 }, (_, i) => ["a", "b", "c"].map((cue) => "s" + String(i + 1).padStart(2, "0") + cue)).flat();
assert.equal(copy.signature, "OpenAI-Codex");
assert.deepEqual(Object.keys(copy.messages).sort(), [...locales].sort());
for (const locale of locales) {
  assert.deepEqual(Object.keys(copy.messages[locale]).sort(), [...cueKeys].sort(), locale);
  for (const key of cueKeys) {
    const line = copy.messages[locale][key];
    assert.ok(typeof line === "string" && line.trim() && !/\{\w+\}/.test(line), locale + ": " + key);
  }
}
for (let i = 0; i < scenes.length; i++) {
  for (const time of [0, 1999, 2000, 3999, 4000, 5000, 7000, 8000, 9000, 11999]) {
    const state = filmAt(i * sceneDuration + time);
    assert.equal(state.index, i);
    assert.ok(cueKeys.includes(state.key));
    assert.ok(state.fraction >= 0 && state.fraction <= 1);
    const still = filmAt(i * sceneDuration + time, true);
    assert.equal(still.motion, 1);
    assert.equal(filmPose(still).zoom, 1);
  }
}
assert.deepEqual(filmPoint(0), { x: 179, y: 354 });
assert.deepEqual(filmPoint(1), { x: 821, y: 314 });
assert.equal(filmSegment(1), "M179 354 Q500 -46 821 314");
const launch = filmPose(filmAt(0)), landed = filmPose(filmAt(8500));
assert.equal(launch.progress, 0);
assert.equal(landed.progress, 1);
assert.equal(landed.shadowProgress, 1);
assert.ok(filmPose(filmAt(1800)).progress > filmPose(filmAt(1800)).shadowProgress);
assert.equal(filmAt(4999).art, true);
assert.equal(filmAt(5000).art, true);
assert.equal(filmAt(11999).art, true);
assert.equal(filmAt(12000).art, false);
assert.equal(filmPose(filmAt(29 * sceneDuration, true)).shadowProgress, 1);
for (const selector of ["data-film-player", "data-film-shadow", "data-film-line", "data-film-trail", "data-film-brand", "data-film-landing", "data-film-depth"]) {
  assert.ok(filmArtwork.includes(selector), selector);
}
assert.doesNotMatch(filmArtwork, /<script|https?:\/\/(?!www\.w3\.org)/i);
// Teach opens on its real title, then the scene, then the recorded sequence.
for (const [time, selector] of [[0, "#teach-title"], [1999, "#teach-title"],
  [2000, ".teach-scene"], [8999, ".teach-scene"], [9000, "[data-teach-list]"]]) {
  assert.equal(filmFocus(filmAt(9 * sceneDuration + time)), selector);
  const html = await read("app-ui/teach.html");
  assert.ok(hasToken(html, selector), selector);
}
assert.match(source, /setTimeout\(\(\) => \{[\s\S]*?status\.hidden = false;[\s\S]*?\}, 350\)/);
assert.match(source, /if \(activeIndex < 0\) \{[\s\S]*?caption\.textContent = ""/);
assert.match(source, /if \(!opening && \(!ready \|\| !frame\?\.contentDocument \|\| state\.index !== activeIndex\)\) return;[\s\S]*?paintFilm/);
assert.match(source, /function showFailure[\s\S]*?"is-failed"[\s\S]*?caption\.textContent = ""/);
assert.match(css, /\.tour-stage\.is-failed \.tour-screen[\s\S]*?visibility: hidden/);
// Preserve the mobile geometry, focus and locale-request contracts.
assert.match(css, /\.tour-feedback \{[\s\S]*?z-index: 4;[\s\S]*?overflow: auto/);
assert.match(css, /\.tour-retry \{[\s\S]*?min-block-size: 44px/);
assert.match(source, /feedback\.tabIndex = 0/);
assert.match(source, /feedback\.append\(status, retry\)/);
assert.match(css, /grid-template-rows: minmax\(36px, \.8fr\) minmax\(44px, 1\.7fr\) minmax\(44px, \.65fr\)/);
assert.match(css, /repeat\(4, 44px\)/);
assert.match(source, /sceneTitle\.scrollTop = 0/);
assert.match(source, /updateCamera\(true, true\)/);
assert.match(source, /for \(const node of \[sceneTitle, caption\]\)[\s\S]*?node\.tabIndex = 0/);
assert.match(source, /tour-strings\.json[\s\S]*?"strings"/);
assert.match(source, /tour-film-copy\.json[\s\S]*?"film"/);
assert.match(source, /\(activeIndex \+ 1\) \+ "\/" \+ scenes\.length/);
assert.match(source, /\(index \+ 1\) \+ "\/" \+ scenes\.length/);
for (const [time, part, left] of [[0, 0, 95], [2000, 0, 95], [3999, 0, 95],
  [4000, 1, 0], [6000, 1, 0], [8000, 2, 0], [11999, 2, 0]]) {
  assert.deepEqual(healthFlowPosition(time, true), { part, left });
}
assert.equal(healthFlowPosition(2000).left, 47.5);
assert.equal(healthFlowPosition(6000).left, 47.5);
assert.match(css, /\.tour-stage-toggle \{[\s\S]*?z-index: 3/);
// The portrait camera keeps both actors in frame without stretching the artwork.
for (const [width, height] of [[320, 240], [390, 300], [568, 160], [1366, 600]]) {
  for (let time = 0; time <= 11999; time += 50) {
    const pose = filmPose(filmAt(time));
    const view = filmViewport(width, height, pose);
    assert.ok(view.width >= 360 && view.width <= 1000 && view.left >= 0);
    for (const actor of [pose.player, pose.shadow]) {
      assert.ok(actor.x >= view.left && actor.x <= view.left + view.width, "Actor remains in frame");
    }
  }
}
const nodes = new Map();
const artwork = {
  clientWidth: 320, clientHeight: 240,
  querySelector(selector) {
    if (!nodes.has(selector)) nodes.set(selector, {
      attrs: {}, setAttribute(name, value) { this.attrs[name] = value; },
      removeAttribute(name) { delete this.attrs[name]; }
    });
    return nodes.get(selector);
  }
};
for (const time of [4700, 4800, 4880, 5020, 8400, 8480, 8620, 9000]) paintFilm(artwork, filmAt(time));
assert.equal(nodes.get("[data-film-line]").attrs.d, nodes.get("[data-film-trail]").attrs.d);
assert.match(nodes.get("[data-film-player]").attrs.transform, /scale\(1 1\)/);
assert.match(nodes.get("[data-film-shadow]").attrs.transform, /scale\(1 1\)/);
paintFilm(artwork, filmAt(4880));
assert.doesNotMatch(nodes.get("[data-film-player]").attrs.transform, /scale\(1 1\)/);
assert.match(nodes.get("[data-film-shadow]").attrs.transform, /scale\(1 1\)/);
paintFilm(artwork, filmAt(8480));
assert.doesNotMatch(nodes.get("[data-film-shadow]").attrs.transform, /scale\(1 1\)/);
assert.doesNotMatch(nodes.get("[data-film-landing]").attrs.transform, /scale\(1\)/);
paintFilm(artwork, filmAt(9000));
assert.match(nodes.get("[data-film-landing]").attrs.transform, /scale\(1\)/);
const seenCues = new Set();
for (let i = 0; i < scenes.length; i++) {
  for (const offset of [0, 2000, 4000, 5000, 8000, 9000]) seenCues.add(filmAt(i * sceneDuration + offset).key);
}
assert.equal(seenCues.size, 87);
assert.equal(new Set(Object.values(copy.messages.en)).size, 87);
// Scrubbing must never resume after cancellation, failure, a hidden tab or the end.
const publicRoot = new URL("https://kingsleyhk0323.github.io/ShadowPlayer/");
assert.equal(tourPageLink("features/nav-teach.html", "zh-Hant", publicRoot),
  publicRoot.href + "features/nav-teach.html?lang=zh-Hant#control-details");
assert.equal(tourPageLink("index.html", "en", publicRoot), publicRoot.href + "index.html");
assert.equal(tourPageLink("../private.html", "en", publicRoot), null);
assert.equal(tourPageLink("index.html", "en", new URL("https://evil.test/ShadowPlayer/")), null);
const englishGuide = publicRoot.href + "features/nav-teach.html?lang=en";
const englishLink = tourPageLink("features/nav-teach.html", "en", publicRoot, englishGuide);
assert.equal(englishLink, englishGuide + "#control-details");
assert.equal(isLocalGuideJump(englishGuide, englishLink), true);
assert.equal(tourPageLink("features/nav-teach.html", "en", publicRoot, englishGuide + "&other=1"),
  publicRoot.href + "features/nav-teach.html#control-details");
assert.equal(tourPageLink("features/nav-teach.html", "en", publicRoot, "https://evil.test/features/nav-teach.html?lang=en"),
  publicRoot.href + "features/nav-teach.html#control-details");
assert.equal(isLocalGuideJump(englishGuide, englishLink, { ctrlKey: true }), false);
for (const locale of locales) {
  const catalog = await json("assets/locales/" + locale + ".json");
  for (const key of ["Retry this start", "Replay"]) {
    assert.ok(typeof catalog.messages[key] === "string" && catalog.messages[key].trim(), locale + ": " + key);
  }
}
assert.match(source, /locale === "ru" \? "Replay" : "Retry this start"/);
assert.match(source, /retry = button[\s\S]*?position = sceneIndex \* sceneDuration/);
const scrubState = { open: true, failed: false, hidden: false, localeLoading: false, position: 100, total: 200 };
assert.equal(resumeAfterScrub({ resume: true }, scrubState), true);
assert.equal(resumeAfterScrub({ resume: false }, scrubState), false);
for (const change of [{ open: false }, { failed: true }, { hidden: true }, { localeLoading: true }, { position: 200 }]) {
  assert.equal(resumeAfterScrub({ resume: true }, { ...scrubState, ...change }), false);
}
assert.match(source, /range\.addEventListener\("pointerdown"[\s\S]*?pause\(false\)/);
assert.match(source, /"pointercancel"[\s\S]*?finishScrub\(event, true\)/);
assert.match(source, /"blur"[\s\S]*?if \(scrub\) pause\(\)/);
assert.match(source, /stage\.append\(screen, art, reticle, watermark, stageToggle, feedback\)/);
assert.match(source, /openLink\.href = tourPageLink\(scenes\[index\]\.path, locale, root, location\.href\)/);
assert.match(css, /\.tour-stage-toggle \{[\s\S]*?inset: 0/);
assert.match(css, /\.tour-chapter-mark/);

// Every composed frame refers to actual source content, including its context.
for (let index = 1; index < scenes.length; index++) {
  const html = await read(scenes[index].path);
  for (let shot = 0; shot < 3; shot++) {
    for (const selector of framingPlan(index, shot)) {
      const tokens = selector.replace(/:not\([^)]*\)/g, "").split(/\s*>\s*|\s+/);
      for (const token of tokens) assert.ok(hasToken(html, token), scenes[index].path + ": " + selector);
    }
  }
}
function node(parent = null) {
  const attrs = new Set();
  return {
    parentElement: parent, attrs,
    setAttribute(key) { attrs.add(key); },
    removeAttribute(key) { attrs.delete(key); },
    contains(child) { for (let p = child.parentElement; p; p = p.parentElement) if (p === this) return true; return false; }
  };
}
const body = node(), main = node(body), heading = node(main), scene = node(main), list = node(main);
const lookup = { heading, scene, list };
const fakeDoc = {
  body, querySelector: (selector) => lookup[selector],
  querySelectorAll: () => [body, main, heading, scene, list].filter((item) => item.attrs.size)
};
assert.equal(framePreview(fakeDoc, ["heading", "list"]), heading);
assert.ok(heading.attrs.has("data-tour-focus") && list.attrs.has("data-tour-keep"));
assert.ok(body.attrs.has("data-tour-branch") && main.attrs.has("data-tour-branch"));
assert.equal(framePreview(fakeDoc, ["scene"]), scene);
assert.equal(heading.attrs.size, 0);
assert.equal(list.attrs.size, 0);
assert.ok(scene.attrs.has("data-tour-focus"));
assert.equal(framePreview(fakeDoc, ["missing"]), null);
assert.equal(body.attrs.size, 0);

// No stale or external watermark layer can cover controls or capture input.
const watermark = await readFile(new URL("assets/brand/kingsley-watermark.webp", root));
assert.equal(watermark.length, 42428);
assert.equal(watermark.toString("ascii", 0, 4), "RIFF");
assert.equal(watermark.toString("ascii", 8, 12), "WEBP");
assert.equal(watermark.toString("ascii", 12, 16), "VP8X");
assert.equal(watermark.readUIntLE(24, 3) + 1, 2000);
assert.equal(watermark.readUIntLE(27, 3) + 1, 2000);
assert.equal(createHash("sha256").update(watermark).digest("hex").toUpperCase(),
  "CE500D2A996045B6E1352C9C53DE15A53F5A7669FE1F2EB89A48494141D3BCAF");
assert.equal((source.match(/new URL\("\.\/brand\/kingsley-watermark\.webp", import\.meta\.url\)/g) || []).length, 1);
assert.match(source, /watermark\.alt = ""[\s\S]*?watermark\.setAttribute\("aria-hidden", "true"\)[\s\S]*?watermark\.draggable = false/);
assert.match(css, /\.tour-stage \{[\s\S]*?isolation: isolate/);
assert.match(css, /\.tour-watermark \{[\s\S]*?right: \.5rem;[\s\S]*?bottom: \.5rem;[\s\S]*?mix-blend-mode: screen;[\s\S]*?pointer-events: none/);
const layerZ = (selector) => Number(css.match(selector)[0].match(/z-index: (\d+)/)[1]);
assert.ok(layerZ(/\.tour-screen, \.tour-artwork \{[^}]+\}/) < layerZ(/\.tour-watermark \{[^}]+\}/));
assert.ok(layerZ(/\.tour-watermark \{[^}]+\}/) < layerZ(/\.tour-dialog \.tour-stage-toggle \{[^}]+\}/));
assert.ok(layerZ(/\.tour-stage-toggle \{[^}]+\}/) < layerZ(/\.tour-feedback \{[^}]+\}/));
assert.doesNotMatch(css.match(/\.tour-watermark \{[^}]+\}/)[0], /inline-start|inline-end|transform/);
assert.match(css, /\.tour-caption \{ min-block-size: 40px; max-block-size: none/);
assert.match(css, /\.tour-open \{ display: flex; align-items: center; min-block-size: 44px/);
assert.match(css, /html:has\(\.tour-dialog\[open\]\), body:has\(\.tour-dialog\[open\]\) \{ overflow: hidden/);
assert.match(source, /!ready && sceneIndex === 0 && position >= 9000[\s\S]*?pause\(\)/);
assert.equal(filmPose(filmAt(9000, true)).shadowProgress, 1);
let previousPlayer = 0, previousShadow = 0;
for (let time = 0; time < sceneDuration; time += 25) {
  const pose = filmPose(filmAt(time));
  assert.ok(pose.progress >= previousPlayer && pose.shadowProgress >= previousShadow);
  assert.ok(pose.shadowProgress <= pose.progress);
  previousPlayer = pose.progress; previousShadow = pose.shadowProgress;
}
assert.equal(previousPlayer, 1);
assert.equal(previousShadow, 1);
console.log("Tour offline checks passed: 29 routes, 7 chapters, 18 locales, 87 cues, deterministic poses and safety guards.");
