// Offline, read-only tour regression checks. Updated by OpenAI-Codex.
// Modified by: OpenAI-Codex_Website02
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { scenes, sceneDuration, cameraTargets, chapterStarts, sceneAt, cameraAt, advancePosition, policyParts, createTourRequests, isLocalGuideJump } from "../assets/tour-scenes.mjs";
import { filmAt, filmPoint, filmSegment, filmPose, filmArtwork, filmViewport, fullBleedViewport, filmBrand, filmFocus, framingPlan, visualBudget, paintFilm, cinemaCue, illustrationLayout, cameraMotion, cameraTransform, closingOpacity, teachMotion, teachGuideMotion, comparisonMotion, packageFrame } from "../assets/tour-film.mjs";
import { createCinema, paintCinema } from "../assets/tour-cinema.mjs";
import { createIllustration, paintIllustration } from "../assets/tour-illustration.mjs";
import { createTourScore } from "../assets/tour-score.mjs";
import { paintCompactSymbols } from "../assets/tour-symbols.mjs";
import { createWorkspace } from "../app-ui/learning-data-model.mjs";
import { previewRoot, previewResourceAllowed, previewCsp, preparePreview, tourPageLink, resumeAfterScrub, healthFlowPosition, framePreview, fitPreview, fitFeaturePreview, previewSourceClipped, measuredPreviewBudget, monitorPreviewPlan, documentArtBand, cinemaArtBand, paintTourScope, previewFramingPlan, fitDocumentContext, previewCompositionGroup, svgLabelRegion, svgLabelFit, fitTourSvgLabels, positionRuleChips, tourMoveTarget, useWideBoard } from "../assets/tour.js";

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
const moduleUrl = "https://kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js?v=20261215-18";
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
const legacyTourRoutes = scenes.map((scene) => scene.path);
const expectedSitemapRoutes = [...legacyTourRoutes, "installed-files.html"];
assert.equal(new Set(legacyTourRoutes).size, 29, "The existing film remains limited to 29 scene routes.");
assert.equal(new Set(routes).size, 30, "The sitemap has 29 legacy scene routes plus one independent document route.");
assert.deepEqual([...routes].sort(), expectedSitemapRoutes.sort(), "The sitemap is exactly the old 29 tour routes plus installed-files.html.");
const installedFilesHtml = await read("installed-files.html");
assert.match(installedFilesHtml, /data-film-entry="02-website"/, "The new document page enters the 02-website film.");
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
  assert.doesNotMatch(html, /<(?:script|link)\b[^>]*assets\/tour\.(?:js|css)(?:[?#"' ][^>]*|["'])/i, scene.path);
  assert.doesNotMatch(html, /\bdata-tour-start\b|\bdata-tour-dialog\b/, scene.path);
  const entryAttribute = scene.path === "index.html" ? "data-film-jump" : "data-film-entry";
  assert.match(html, new RegExp("\\b" + entryAttribute + "(?:\\s|=|>)"), scene.path);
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
  assert.ok(catalog.messages["Illustrative visual state"], locale + ": compact illustration caption");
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
assert.doesNotMatch(home, /\bdata-tour-start\b|\bdata-tour-dialog\b/);
assert.match(home, /<a\b(?=[^>]*\bdata-film-jump\b)(?=[^>]*\bhref=["']#films["'])[^>]*>/i);
const source = await read("assets/tour.js");
const illustrationSource = await read("assets/tour-illustration.mjs");
assert.doesNotMatch(illustrationSource, /\b(?:fetch|setTimeout|setInterval|requestAnimationFrame)\s*\(|\b(?:window|document)\./);
assert.match(source, /sandbox", "allow-same-origin"/);
// Only the explicitly opted-in tour position may use local storage. OpenAI-Codex.
assert.doesNotMatch(source, /sessionStorage|document\.cookie|sendBeacon|\.submit\(/);
assert.equal((source.match(/window\.localStorage/g) || []).length, 3);
assert.match(source, /if \(!rememberPosition \|\| \(!explicit && !positionTracking\)\) return false/);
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
assert.match(source, /framePreview\(doc, monitorPlan \|\| previewFramingPlan\(state\.index, shot, screenSize\.height < 235\)\)/);
assert.doesNotMatch(source, /reticle\.style\.(left|top|width|height)/);
assert.match(source, /promoting !== candidate[\s\S]*?candidate\.cancel\(\)/);
assert.match(source, /frame\?\.remove\(\);[\s\S]*?frame = candidate\.frame/);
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
assert.match(css, /main > \.hero--statement:has\(\.tour-entry\)\s*\{[^}]*height: auto;[^}]*min-height: 100svh;/);
assert.match(css, /main > \.hero--statement:has\(\.tour-entry\) > \.wrap\s*\{[^}]*flex: 1 0 auto;[^}]*height: auto;/);
assert.doesNotMatch(css.match(/main > \.hero--statement:has\(\.tour-entry\)[\s\S]*?\.tour-entry \{/)[0], /pointer-events|z-index/);
assert.match(source, /\.sim-illustration > \[data-scope-art\] svg\{[^}]*max-height:none!important/);
assert.match(source, /\.sim-illustration\[data-tour-scope-ready\] > \[data-art-status\]\{display:block!important/);
assert.match(source, /paintTourScope\(doc\.querySelector\("\[data-sim-visual\] > svg\.sim-illustration"\), state\)/);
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
assert.match(source, /feedback\.append\(status\)/);
assert.match(source, /function showFailure\(token\)[\s\S]*?feedback\.append\(retry\)/);
assert.equal((source.match(/feedback\.append\(retry\)/g) || []).length, 1);
assert.match(source, /function beginPending\(index\)[\s\S]*?retry\.remove\(\)/);
assert.match(source, /status\.hidden = true;\s*retry\.remove\(\)/);
assert.match(source, /retry = button[\s\S]*?playButton\.focus\(\)[\s\S]*?renderScene/);
assert.doesNotMatch(source, /retry\.hidden|append\(status, retry\)/);
assert.match(css, /grid-template-rows: auto minmax\(40px, 1fr\) auto/);
// In short landscape, chapter metadata and the page title share line boxes.
assert.match(css, /\.tour-chapter \{ display: block; font-size: 1rem; line-height: max\(24px, 1\.5em\); \}/);
assert.match(css, /\.tour-chapter-meta \{ display: inline; margin-inline-end: \.4rem; \}/);
assert.match(css, /\.tour-scene-name \{ display: inline; line-height: inherit; \}/);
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
      assert.ok(actor.x - 32 >= view.left && actor.x + 32 <= view.left + view.width);
      assert.ok(actor.y - 92 >= view.top - 1e-6 && actor.y + 8 <= view.top + view.height + 1e-6);
    }
    assert.ok(view.left <= 770 && view.left + view.width >= 872, "Landing ring stays in frame");
    assert.ok(view.top >= 0 && view.top + view.height <= 500);
  }
}
// Compare adjacent projected frames, including the former 1425 ms threshold and
// the closing sequence. The physical control rail is outside the artwork area.
for (const [stageWidth, height] of [[300, 245], [355, 418], [390, 530], [768, 750],
  [1040, 330], [288, 165], [1366, 600]]) {
  const rail = stageWidth >= 520 && height <= 350 ? 60 : Math.min(96, Math.max(48, stageWidth * .07)) + 16;
  const width = stageWidth - rail;
  function projection(time) {
    const pose = filmPose(filmAt(time)), view = filmViewport(width, height, pose), brand = filmBrand(view);
    const scale = Math.min(width / view.width, height / view.height);
    const ox = (width - view.width * scale) / 2, oy = (height - view.height * scale) / 2;
    const point = (x, y) => [ox + (x - view.left) * scale, oy + (y - view.top) * scale];
    for (const [left, top, right, bottom] of [
      [pose.player.x - 32, pose.player.y - 92, pose.player.x + 32, pose.player.y + 8],
      [pose.shadow.x - 32, pose.shadow.y - 92, pose.shadow.x + 32, pose.shadow.y + 8],
      [770, 302, 872, 334], [brand.left, brand.top, brand.right, brand.bottom]
    ]) {
      const [x1, y1] = point(left, top), [x2, y2] = point(right, bottom);
      assert.ok(x1 >= -1e-6 && y1 >= -1e-6 && x2 <= width + 1e-6 && y2 <= height + 1e-6,
        `Safe projection at ${stageWidth}×${height}, ${time} ms`);
    }
    assert.ok(brand.bottom < Math.min(pose.player.y, pose.shadow.y) - 92, "Brand stays above actors");
    return [...point(pose.player.x, pose.player.y), ...point(pose.shadow.x, pose.shadow.y),
      ...point(821, 314), ...point(brand.left, brand.top), ...point(brand.right, brand.bottom)];
  }
  for (const [start, end] of [[0, 11999], [343000, 348000]]) {
    let previous = projection(start);
    for (let time = start + 1; time <= end; time++) {
      const current = projection(time);
      assert.ok(current.every((value, i) => Math.abs(value - previous[i]) < 2),
        `Continuous camera at ${stageWidth}×${height}, ${time} ms`);
      previous = current;
    }
  }
  assert.deepEqual(projection(1425), projection(1425), "Repeated seeks use the same projection");
}
// The full-stage SVG preserves the safe composition's scale and extends the world.
for (const [fullWidth, height, rail] of [[320, 209, 64], [390, 420, 64], [568, 160, 60],
  [844, 240, 60], [1280, 480, 106], [1366, 600, 112]]) {
  const usable = fullWidth - rail;
  for (let time = 0; time < 12000; time += 25) {
    const pose = filmPose(filmAt(time)), view = filmViewport(usable, height, pose);
    const bleed = fullBleedViewport(view, usable, height, fullWidth);
    const scale = fullWidth / bleed.width;
    assert.ok(Math.abs(scale - height / bleed.height) < 1e-9, "No stretching");
    assert.ok(Math.abs(scale - Math.min(usable / view.width, height / view.height)) < 1e-9);
    assert.ok(bleed.left >= -5000 && bleed.left + bleed.width <= 6000 &&
      bleed.top >= -7000 && bleed.top + bleed.height <= 7500, "Within the extended artwork");
    for (const x of [pose.player.x - 32, pose.player.x + 32, pose.shadow.x - 32, pose.shadow.x + 32, 872]) {
      const projected = (x - bleed.left) * scale;
      assert.ok(projected >= -1e-6 && projected <= usable + 1e-6, "Reserved rail stays clear");
    }
  }
}
assert.equal(fullBleedViewport(null, 0, 0, 0), null);
assert.match(source, /color-scheme:dark!important;background:transparent!important/);
assert.match(source, /\[data-tour-branch\]\[data-tour-branch\]:not\(body\)[^\n]*background:transparent!important;box-shadow:none!important/);
assert.match(source, /text-align:start!important;hyphens:none!important/);
assert.match(source, /word-break:break-word!important;overflow:visible!important/);
assert.doesNotMatch(source, /\[data-export-result\][^\n]*>p\{display:none/);
assert.deepEqual(framingPlan(26, 1, true), ['[data-flow-step="2"]', "#process-architecture > h2"]);
// A contained PRE can still overflow through a nested CODE element.
const clippedPreview = (codeWidth, right = 200) => ({
  documentElement: { clientWidth: 240, clientHeight: 209 },
  querySelectorAll: () => [{
    getBoundingClientRect: () => ({ left: 8, right, top: 8, bottom: 100 }),
    querySelectorAll: () => [{ clientWidth: 180, scrollWidth: codeWidth }]
  }]
});
assert.equal(previewSourceClipped(clippedPreview(180)), false);
assert.equal(previewSourceClipped(clippedPreview(406)), true);
assert.equal(previewSourceClipped(clippedPreview(180, 241)), true);
assert.match(css, /grid-template-rows: auto minmax\(40px, 1fr\) auto/);
const healthSource = await read("architecture.html");
assert.match(healthSource, /<li data-flow-step="2">The host checks protocol version, worker identity, and availability\.<\/li>/);
const exportSource = await read("app-ui/learning-data.html");
assert.match(exportSource, /This is a visual demonstration only\. No file is created by this button\./);

// A seek must frame and measure the current source after applying its caption.
const cameraUpdate = source.slice(source.indexOf("function updateCamera("), source.indexOf("function pageText("));
assert.ok(cameraUpdate.indexOf("caption.textContent = line") < cameraUpdate.indexOf("stage.clientWidth"));
assert.ok(cameraUpdate.includes("framePreview(doc, monitorPlan || previewFramingPlan("));
assert.ok(cameraUpdate.indexOf("framePreview(doc, monitorPlan || previewFramingPlan(") < cameraUpdate.indexOf("getBoundingClientRect()).filter"));
assert.ok(cameraUpdate.indexOf("getBoundingClientRect()).filter") < cameraUpdate.indexOf("cameraTransform(screenSize.width"));
assert.match(source, /artworkSize = \{ width: safe\.clientWidth, height: safe\.clientHeight, fullWidth: artworkSvg\.clientWidth \}/);
assert.match(source, /paintFilm\(art, state, artworkSize\)/);
assert.match(source, /paintIllustration\(illustration, \{ \.\.\.state, \.\.\.illustrationSize \}\)/);
assert.match(source, /shortResult && sourceClipped\(\)[\s\S]*?framingPlan\(state.index, shot, true\)/);
assert.match(source, /state.index === 20 && shot === 2[\s\S]*?state.index === 26 && shot === 1/);
assert.match(css, /\.tour-artwork \{[\s\S]*?right: 0;[\s\S]*?z-index: 1;/);
assert.match(css, /\.tour-artwork svg \{[\s\S]*?inline-size: 100%;[\s\S]*?block-size: 100%;/);
assert.doesNotMatch(css, /mask-image:/);
assert.match(css, /\.tour-art-safe \{[\s\S]*?inset: 0 var\(--tour-safe-rail\) 0 0/);
assert.match(css, /\.tour-stage\[data-composition="split"\] \.tour-illustration \{[\s\S]*?width: [^;]+ !important/);
assert.match(css, /\.tour-stage\[data-composition="stack"\] \.tour-illustration \{[\s\S]*?height: [^;]+ !important/);
for (let index = 0; index < 29; index++) {
  for (const time of [0, 1999, 2000, 3999, 4000, 6999, 7000, 7999, 8000, 9000, 11999]) {
    const state = filmAt(index * sceneDuration + time);
    const intended = [1, 17, 24, 25, 27].includes(index) || (index === 9 && [0, 2].includes(state.shot)) ||
      (index === 26 && state.shot === 2) || (index === 28 && time < 8000 && state.shot < 2);
    assert.equal(illustrationLayout(state, 1000, 500), intended ? "split" : "text", `${index}:${time}`);
    assert.equal(illustrationLayout(state, 390, 500), intended ? "stack" : "text", `${index}:${time}`);
    assert.equal(illustrationLayout(state, 568, 150), "text", "Short landscape prioritizes source text");
  }
}
assert.deepEqual(framingPlan(20, 2, true), ["[data-export-result]", "#ld-export-heading"]);
assert.deepEqual(framingPlan(26, 1, true), ['[data-flow-step="2"]', "#process-architecture > h2"]);
assert.equal(illustrationLayout(filmAt(343000), 1000, 500), "split");
assert.equal(illustrationLayout(filmAt(343999), 390, 500), "stack");
assert.equal(illustrationLayout(filmAt(344000), 1000, 500), "text");
for (const still of [false, true]) {
  for (const [local, expected] of [[6999, "split"], [7000, "split"], [7999, "split"], [8000, "text"]]) {
    const state = filmAt(28 * sceneDuration + local, still);
    assert.equal(illustrationLayout(state, 1000, 500), expected, `Closing layout ${local}, still=${still}`);
    assert.equal(illustrationLayout(state, 390, 500), expected === "split" ? "stack" : "text");
    assert.equal(illustrationLayout(state, 568, 150), "text", "Short viewport remains text-first");
    if (still) assert.equal(closingOpacity(state), Number(local >= 8000));
    else if (local <= 7000) assert.equal(closingOpacity(state), 0);
    else if (local === 7999) assert.ok(closingOpacity(state) > .999 && closingOpacity(state) < 1);
    else assert.equal(closingOpacity(state), 1);
  }
}
assert.match(css, /@media \(prefers-reduced-motion: reduce\) \{[\s\S]*?\.tour-illustration svg \{ opacity: 1; \}/);

// Exercise the handed-off illustration against a minimal SVG document.
function illustrationDocument() {
  const node = () => ({ attrs: {}, setAttribute(key, value) { this.attrs[key] = String(value); } });
  let groups = [], svg = node();
  svg.querySelectorAll = () => groups;
  const layer = { ...node(), querySelector: () => svg };
  Object.defineProperty(layer, "innerHTML", { set(html) {
    groups = html.split(/<g data-cue="/).slice(1).map((part) => {
      const el = node(), route = node(), trace = node(), ripple = node();
      const objects = [...part.matchAll(/<g data-object=/g)].map(node);
      el.parts = { route, trace, ripple, objects };
      el.querySelector = (selector) => ({ "[data-route]": route, "[data-trace]": trace, "[data-ripple]": ripple })[selector];
      el.querySelectorAll = () => objects;
      return el;
    });
  } });
  return { createElement: () => layer, snapshot: () => JSON.stringify([svg.attrs, groups]) , groups: () => groups, svg };
}
const illustrationDoc = illustrationDocument(), illustrationLayer = createIllustration(illustrationDoc);

// Scope art is added to the isolated SVG only. Keep its heading and backdrop,
// hide the superseded scene, and reuse the same layer across seeks.
function scopeDocument() {
  const doc = { createElementNS: (_, name) => make(name) };
  function make(localName, selector = "") {
    return { localName, ownerDocument: doc, children: [], attrs: {}, styles: {},
      setAttribute(key, value) { this.attrs[key] = String(value); },
      hasAttribute(key) { return Object.hasOwn(this.attrs, key); },
      matches(query) { return selector && query.includes(selector); },
      appendChild(child) { this.children.push(child); return child; },
      get style() { return { setProperty: (key, value, priority) => { this.styles[key] = [value, priority]; } }; }
    };
  }
  const svg = make("svg");
  const defs = make("defs"), background = make("rect", ".art-background"), title = make("text", "[data-art-status]"), scene = make("g");
  svg.children.push(defs, background, title, scene);
  const snapshot = (node) => [node.localName, node.attrs, node.styles, node.children.map(snapshot)];
  return { svg, defs, background, title, scene, snapshot: () => JSON.stringify(snapshot(svg)) };
}
const scopeSource = await read("assets/tour-scope-art.mjs");
assert.doesNotMatch(scopeSource, /\b(?:fetch|setTimeout|setInterval|requestAnimationFrame)\s*\(|\b(?:window|document)\./);
for (const index of [3, 4, 5]) {
  const scope = scopeDocument();
  for (const still of [false, true]) for (const shot of [0, 1, 2, 3]) {
    const state = { index, shot, fraction: .35, time: shot * 3000, still };
    paintTourScope(scope.svg, state);
    const first = scope.snapshot();
    paintTourScope(scope.svg, { ...state, fraction: .9 });
    paintTourScope(scope.svg, state);
    assert.equal(scope.snapshot(), first, "Scope art seeks are deterministic");
    assert.doesNotMatch(first, /NaN|Infinity/);
    assert.equal(scope.svg.children.filter((child) => child.hasAttribute("data-scope-art")).length, 1);
    assert.deepEqual(scope.scene.styles.display, ["none", "important"]);
    for (const node of [scope.defs, scope.background, scope.title]) assert.equal(node.styles.display, undefined);
  }
}
const untouchedScope = scopeDocument();
paintTourScope(untouchedScope.svg, { index: 6, shot: 0 });
assert.equal(untouchedScope.svg.children.length, 4);

// Check all source labels against card and icon reservations in every locale.
const measureLabel = (value, size) => [...value].reduce((sum, char) =>
  sum + (/[^\u0000-\u00ff]/u.test(char) ? 1 : .62) * size, 0);
const labelCatalogs = new Map(await Promise.all(locales.map(async (locale) => [locale, await json("assets/locales/" + locale + ".json")])));
for (const scene of scenes.filter((item) => item.path.startsWith("features/"))) {
  const html = await read(scene.path);
  const kind = html.match(/data-sim-visual\s+data-scene-kind="([^"]+)"/)?.[1];
  assert.ok(kind, scene.path);
  for (const match of html.matchAll(/<text\b([^>]*)>([^<]+)<\/text>/g)) {
    const x = Number(match[1].match(/\bx="([\d.]+)"/)?.[1]);
    const y = Number(match[1].match(/\by="([\d.]+)"/)?.[1]);
    const [left, right] = svgLabelRegion(kind, x, y, match[1].includes("data-art-status"));
    assert.ok(left >= 0 && right <= 480 && right > left, scene.path);
    for (const locale of locales) {
      const catalog = labelCatalogs.get(locale);
      const text = catalog.messages[normalize(match[2])] || normalize(match[2]);
      const width = right - left - 4;
      const fit = svgLabelFit(text, width, 11, measureLabel);
      assert.ok(fit.size >= 8 && fit.size <= 11 && fit.lines.length <= 2, locale + ": " + text);
      for (const [i, line] of fit.lines.entries()) {
        assert.ok(fit.widths[i] === width || measureLabel(line, fit.size) <= width + .001, locale + ": " + line);
      }
      assert.equal(fit.lines.join("").replace(/\s/gu, ""), text.replace(/\s/gu, ""));
    }
  }
}
assert.deepEqual(svgLabelRegion("ai", 60, 104), [54, 182]);
assert.deepEqual(svgLabelRegion("ai", 278, 104), [272, 399]);
assert.deepEqual(svgLabelRegion("safety", 355, 121), [335, 431]);
assert.match(source, /if \(saved\.key === key\) continue/);
assert.match(source, /if \(changed\) \{\s*fitTourSvgLabels\(doc\)/);
assert.match(source, /@media \(max-width:600px\)\{\.sim-illustration > \[data-tour-symbols\]\{display:inline!important/);
assert.match(source, /\.scene-frame:is\(\[data-tour-focus\],\[data-tour-keep\]\)\{margin-inline:auto!important;align-self:center!important/);
assert.match(source, /#observation-title,\[data-session-stop\][^\n]*margin-block-end:6px!important/);
assert.match(source, /\.scene-legend > \*\{[^}]*white-space:normal!important;overflow-wrap:anywhere!important/);

// Refit only after a layout or direction change, including a narrow/wide re-entry.
{
  let measurements = 0, value = "Доступ до зображення · необов’язково";
  const attrs = { x: "278", y: "104" }, styles = {}, parts = [];
  const label = {
    closest: () => null, hasAttribute: (key) => key in attrs,
    getAttribute: (key) => attrs[key], setAttribute: (key, v) => { attrs[key] = String(v); },
    removeAttribute: (key) => { delete attrs[key]; },
    style: { setProperty: (key, v) => { styles[key] = v; } },
    get textContent() { return value + parts.map((part) => part.textContent).join(""); },
    set textContent(v) { value = v; parts.length = 0; },
    append: (part) => parts.push(part),
    getComputedTextLength() { measurements++; return measureLabel(this.textContent, parseFloat(styles["font-size"])); }
  };
  const svg = { hasAttribute: () => false, querySelectorAll: () => [label] };
  const doc = { documentElement: { clientWidth: 800, clientHeight: 480, dir: "ltr" },
    defaultView: { getComputedStyle: () => ({ fontSize: "11px" }) },
    querySelector: () => ({ dataset: { sceneKind: "ai" }, querySelector: () => svg }),
    createElementNS: () => ({ attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } }) };
  fitTourSvgLabels(doc);
  const first = measurements, original = label.textContent.replace(/\s/gu, "");
  assert.ok(first > 0);
  fitTourSvgLabels(doc);
  assert.equal(measurements, first);
  doc.documentElement.clientWidth = 500;
  fitTourSvgLabels(doc);
  assert.equal(measurements, first);
  doc.documentElement.clientWidth = 900;
  doc.documentElement.dir = "rtl";
  fitTourSvgLabels(doc);
  assert.ok(measurements > first);
  assert.equal(styles.direction, "rtl");
  assert.equal(label.textContent.replace(/\s/gu, ""), original);
}

// Rule chips move as a unit, including fitted text, without changing source HTML.
assert.deepEqual(svgLabelRegion("teach", 52, 61, true), [44, 346]);
assert.deepEqual(svgLabelRegion("path", 52, 61, true), [44, 348]);
assert.ok(svgLabelRegion("teach", 52, 61, true)[1] < 395 - 12);
assert.ok(svgLabelRegion("path", 52, 61, true)[1] < 368 - 12);
{
  const chips = Array.from({ length: 4 }, () => ({ attrs: {}, writes: 0, setAttribute(k, v) { this.attrs[k] = v; this.writes++; } }));
  const attrs = {};
  const svg = { hasAttribute: k => k in attrs, setAttribute: (k, v) => { attrs[k] = v; },
    querySelectorAll: selector => { assert.match(selector, /art-label-chip/); assert.match(selector, /art-cyan-chip/); return chips; } };
  positionRuleChips(svg); positionRuleChips(svg);
  for (const chip of chips) { assert.equal(chip.attrs.transform, "translate(0 -48)"); assert.equal(chip.writes, 1); }
  assert.ok(58 - 48 >= 0 && 82 - 48 < 72 - 10);
  assert.ok(74 - 6 - 48 >= 10 && 74 + 6 - 48 <= 34);
}

// Compact artwork mirrors the source state and remains deterministic on reverse seeks.
{
  const doc = { createElementNS: (_, name) => make(name) };
  function make(name) {
    return { localName: name, ownerDocument: doc, attrs: {}, children: [], style: {},
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return this.attrs[k] ?? null; },
      appendChild(child) {
        const i = this.children.indexOf(child);
        if (i !== -1) this.children.splice(i, 1);
        this.children.push(child); return child;
      },
      get lastElementChild() { return this.children.at(-1); },
      querySelectorAll(selector) {
        const all = this.children.flatMap(c => [c, ...c.querySelectorAll(selector)]);
        return selector === "[data-symbol-part]" ? all.filter(c => c.attrs["data-symbol-part"]) : all;
      },
      querySelector(selector) {
        if (selector === ":scope > [data-tour-symbols]") return this.children.find(c => "data-tour-symbols" in c.attrs);
        if (selector === "[data-tour-log]") return log;
        return sourceNodes[selector] || null;
      },
      closest() { return figure; }
    };
  }
  const svg = make("svg"), figure = { dataset: { step: "0", simKind: "" } };
  const sourceNodes = {};
  for (const key of ["files", "zip", "validation"]) sourceNodes["[data-art-" + key + "]"] = make("g");
  const log = make("g");
  function part(name) { return svg.querySelectorAll("[data-symbol-part]").find(n => n.attrs["data-symbol-part"] === name); }
  for (const kind of ["manual", "ai", "rule", "safety", "package"]) {
    figure.dataset.step = "0";
    paintCompactSymbols(svg, kind);
    assert.equal(part("kind-" + kind).attrs.display, "inline");
    assert.equal(svg.children.filter(c => "data-tour-symbols" in c.attrs).length, 1);
  }
  for (const variant of ["nav-data", "load-learning-package", "export-learning-package"]) {
    figure.dataset.simKind = variant;
    for (const step of [0, 1, 2, 1, 0]) {
      figure.dataset.step = String(step);
      const view = packageFrame(variant === "nav-data" ? 21 : variant === "load-learning-package" ? 22 : 23, step);
      for (const key of ["files", "zip", "validation"])
        sourceNodes["[data-art-" + key + "]"].style.visibility = view[key] ? "visible" : "hidden";
      log.style.visibility = view.log ? "visible" : "hidden";
      paintCompactSymbols(svg, "package");
      for (const [name, expected] of [["folder", view.files], ["manifest", view.files], ["samples", view.files],
        ["zip", view.zip], ["validate", view.validation], ["log", view.log]]) {
        assert.equal(part("pkg-" + name).attrs.visibility, expected ? "visible" : "hidden", variant + " " + step);
      }
    }
  }
  const layer = svg.lastElementChild;
  paintCompactSymbols(svg, "unknown");
  assert.equal(layer.attrs.opacity, "0");
  paintCompactSymbols(svg, "rule");
  assert.equal(layer.attrs.opacity, "1");
  assert.equal(svg.lastElementChild, layer);
}
assert.match(source, /paintCompactSymbols\(one\("svg\.sim-illustration"\), art\.dataset\.sceneKind\)/);

const policyCatalogs = new Map(await Promise.all(locales.map(async locale => [locale, await json("assets/policies/" + locale + ".json")])));
// Shared columns are limited to the intended film shots.
for (let index = 0; index < 29; index++) for (let shot = 0; shot < 3; shot++) {
  const expected = index === 2 && shot === 0 ? "session" : index === 9 && shot === 1 ? "teach" :
    index === 20 && shot === 1 ? "editor" : index === 20 && shot === 2 ? "export" : null;
  assert.equal(previewCompositionGroup(index, shot), expected);
}
assert.match(source, /@media \(min-width:480px\) and \(min-height:260px\)/);
assert.match(source, /session-actions\[data-tour-branch\][^}]*width:min\(100%,42rem\)!important/);
assert.match(source, /#ld-editor-heading,\[data-editor-content\][^}]*width:min\(100%,42rem\)!important/);
assert.match(source, /#ld-export-heading,\.ld-export-options,\[data-export-result\]/);
assert.match(source, /html\[data-tour-visual-budget\] body\[data-tour-composition-group=teach\][^}]*var\(--tour-visual-height\)/);
assert.match(source, /\[data-teach-list\]\[data-tour-keep\]\{[^}]*justify-content:center!important/);
assert.match(source, /if \(group\) doc\.body\.dataset\.tourCompositionGroup = group;\s*else delete doc\.body\.dataset\.tourCompositionGroup/);

// Document frames keep a visible page identity alongside the real section heading.
// The compact fallback removes only the optional topic label.
for (const [index, path, topics] of [
  [24, "guide.html", ["current-status", "compatibility", "licenses"]],
  [25, "usage-guide.html", ["overview", "python-worker", "action-comparison"]],
  [27, "api-docs.html", ["worker-cli", "export-cli", "game-adapter-api"]],
  [28, "legal.html", ["app-terms", "app-privacy", "app-accessibility"]]
]) {
  const html = await read(path);
  const pageTitle = normalize(html.match(/<main\b[\s\S]*?<h1\b[^>]*>([\s\S]*?)<\/h1>/i)?.[1] || "");
  assert.ok(pageTitle, path + ": page heading");
  for (const [shot, id] of topics.entries()) {
    const plan = previewFramingPlan(index, shot);
    assert.deepEqual(plan, ["#" + id + " > h2", "main h1", "#" + id + " > .topic-label"]);
    assert.deepEqual(previewFramingPlan(index, shot, true), ["#" + id + " > h2", "main h1"]);
    const section = html.match(new RegExp('(?:<article|<section)\\b[^>]*\\bid="' + id + '"[^>]*>([\\s\\S]*?)</(?:article|section)>'));
    const heading = normalize(section?.[1].match(/<h2\b[^>]*>([\s\S]*?)<\/h2>/i)?.[1] || "");
    assert.ok(heading, path + "#" + id);
    assert.ok((pageTitle + " " + heading).length >= 30, path + "#" + id + ": readable context");
    assert.doesNotMatch(plan.join(" "), /:not|paragraph/);
    if (index !== 28) assert.match(section[1], /class="topic-label"/);
    const policyHeading = section[1].match(/<h2\b[^>]*data-policy="([^"]+)"/)?.[1];
    for (const locale of locales) {
      const messages = (index === 28 ? policyCatalogs : labelCatalogs).get(locale).messages;
      const titleKey = index === 28 ? "p1" : pageTitle;
      const headingKey = index === 28 ? policyHeading : heading;
      for (const key of [titleKey, headingKey]) {
        assert.ok(typeof messages[key] === "string" && messages[key].trim(), locale + ": " + path + " " + key);
        assert.doesNotMatch(messages[key], /\{[a-zA-Z]+\}/);
      }
    }
  }
}
for (const scene of scenes) {
  const html = await read(scene.path);
  assert.match(html, /<title>[^<]*ShadowPlayer[^<]*<\/title>/i, scene.path);
  assert.ok(normalize(html.match(/<main\b[\s\S]*?<h1\b[^>]*>([\s\S]*?)<\/h1>/i)?.[1] || ""), scene.path + ": main h1");
}
assert.deepEqual(previewFramingPlan(26, 1, true), framingPlan(26, 1, true));
assert.match(source, /fitDocumentContext\(doc, state\.index, shot\)/);
assert.match(source, /body\[data-tour-document-context\][\s\S]*?h2\[data-tour-focus\]/);

for (const [width, height] of [[250, 145], [300, 190], [520, 380], [640, 520], [816, 280]]) {
  for (const [index, shot] of [[1, 0], [1, 1], [1, 2], [9, 0], [9, 2], [17, 1], [24, 2],
    [25, 0], [26, 2], [27, 1], [28, 1]]) {
    const state = { index, shot, cue: shot, time: 5000, fraction: .4, still: false, width, height };
    paintIllustration(illustrationLayer, state);
    const first = illustrationDoc.snapshot();
    paintIllustration(illustrationLayer, { ...state, fraction: .9 });
    paintIllustration(illustrationLayer, state);
    assert.equal(illustrationDoc.snapshot(), first, "Illustration seeks are reversible");
    assert.doesNotMatch(first, /NaN|Infinity/);
    assert.equal(illustrationDoc.groups().filter((group) => group.attrs.display === "inline").length, 1);
    paintIllustration(illustrationLayer, { ...state, still: true });
    assert.doesNotMatch(illustrationDoc.snapshot(), /NaN|Infinity/);
  }
}
assert.match(source, /new ResizeObserver\(alignViewport\)[\s\S]*?stageObserver\.observe\(stage\)/);
assert.match(source, /stageObserver\?\.disconnect\(\)/);
assert.match(source, /function alignViewport\(\)[\s\S]*?updateCamera\(true, true\)/);
const lensBox = { left: 20, top: 20, right: 180, bottom: 100 };
assert.notDeepEqual(cameraTransform(320, 200, lensBox, 1.04),
  cameraTransform(320, 200, { ...lensBox, top: 130, bottom: 190 }, 1.04));
assert.deepEqual(cameraTransform(320, 200, lensBox, 1.04), cameraTransform(320, 200, lensBox, 1.04));
assert.ok(filmPose(filmAt(6000)).camera.push > filmPose(filmAt(1000)).camera.push);
assert.ok(filmPose(filmAt(11999)).camera.wide > .99);
assert.equal(filmPose(filmAt(6000, true)).camera.push, 0);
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
assert.match(source, /stage\.append\(screen, art, illustration, cinema, cinemaStage, reticle, watermark, stageToggle, feedback\)/);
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

// When a localized topic label does not fit, retain both real headings.
{
  const heading = node(), title = node(), topic = node(), body = node();
  const all = [body, heading, title, topic];
  const selectors = { "#current-status > h2": heading, "main h1": title, "#current-status > .topic-label": topic };
  for (const item of all) {
    item.getBoundingClientRect = () => ({ top: 10, bottom: 30, left: 10, right: 100, width: 90, height: 20 });
    item.querySelectorAll = () => [];
  }
  const doc = { body, documentElement: { clientWidth: 240, clientHeight: 180, scrollWidth: 240, scrollHeight: 180 },
    querySelector: s => selectors[s], querySelectorAll: () => all.filter(n => n.attrs.size) };
  framePreview(doc, previewFramingPlan(24, 0));
  fitDocumentContext(doc, 24, 0);
  assert.ok(topic.attrs.has("data-tour-keep"));
  doc.documentElement.scrollHeight = 181;
  fitDocumentContext(doc, 24, 0);
  assert.ok(heading.attrs.has("data-tour-focus") && title.attrs.has("data-tour-keep"));
  assert.equal(topic.attrs.size, 0);
}

// Reported frames retain the relevant source subtree and readable context.
for (const [ms, expected] of [
  [18000, ".home-overview-copy > h2"], [32600, "[data-session-stop]"],
  [158100, ".imitate-stage svg"], [166300, ".imitate-legend"],
  [226300, ".feature-summary"], [238300, ".feature-summary"],
  [246000, "[data-editor-content]"], [250300, ".ld-export-options"],
  [318000, ".health-flow-response"], [342000, "#app-privacy > h2"]
]) {
  const state = filmAt(ms);
  assert.ok(framingPlan(state.index, Math.min(2, state.shot)).includes(expected), ms + ": " + expected);
}
for (const scene of scenes.filter((item) => item.path.startsWith("features/"))) {
  const html = await read(scene.path);
  const summary = html.match(/<p\b(?=[^>]*\bfeature-summary\b)(?=[^>]*\bdata-seo-summary\b)[^>]*>([\s\S]*?)<\/p>/i);
  assert.ok(summary && normalize(summary[1]).length >= 30, scene.path + ": source summary");
  for (const shot of [0, 1, 2]) assert.ok(framingPlan(scenes.indexOf(scene), shot).includes(".feature-summary"));
}
assert.equal(visualBudget(180, [48, 24]), 84);
assert.equal(visualBudget(240, [32, 42]), 142);
assert.equal(visualBudget(80, [70]), 48);
const budgetStyle = new Map(), budgetAttrs = new Set();
const budgetRoot = {
  clientHeight: 200,
  style: { removeProperty: (key) => budgetStyle.delete(key), setProperty: (key, value) => budgetStyle.set(key, value) },
  removeAttribute: (key) => budgetAttrs.delete(key), setAttribute: (key) => budgetAttrs.add(key)
};
const budgetVisual = { contains: () => false, querySelector: (selector) =>
  selector === "[data-tour-example]" ? { getBoundingClientRect: () => ({ height: 24 }) } : null };
const budgetText = { contains: () => false, getBoundingClientRect: () => ({ height: 52 }) };
fitPreview({ documentElement: budgetRoot, querySelector: () => budgetVisual, querySelectorAll: () => [budgetVisual, budgetText] });
assert.equal(budgetStyle.get("--tour-visual-height"), "100px");
assert.ok(budgetAttrs.has("data-tour-visual-budget"));
// Both padding edges, text gaps and the actual caption/annotation consume space.
assert.equal(measuredPreviewBudget(528, { top: 24, bottom: 24 }, [
  { top: 24, bottom: 524, height: 500 }, { top: 532, bottom: 562, height: 30 }
], 470), 402);
assert.equal(measuredPreviewBudget(188, { top: 8, bottom: 8 }, [
  { top: 8, bottom: 144, height: 136 }, { top: 152, bottom: 196, height: 44 }
], 136), 110);
assert.equal(measuredPreviewBudget(50, { top: 24, bottom: 24 }, [], 0), 0);
for (const [width, height] of [[240, 188], [400, 150], [480, 280]]) {
  assert.deepEqual(monitorPreviewPlan(0, width, height), [".sample-view-field", "[data-view-allow]"]);
  assert.deepEqual(monitorPreviewPlan(1, width, height), ["[data-scene-frame]"]);
  assert.deepEqual(monitorPreviewPlan(2, width, height), ["[data-session-stop]", "[data-scene-frame]"]);
}
assert.equal(monitorPreviewPlan(2, 900, 400), null);
assert.match(source, /min-inline-size:0!important;max-inline-size:100%!important;min-height:44px!important;height:auto!important/);
assert.match(source, /white-space:normal!important;overflow-wrap:anywhere!important;word-break:normal!important/);
assert.match(source, /body\[data-tour-scene-compact\] .scene-frame :is\(\.scene-top-label,\.scene-legend,\.scope-label\)/);
assert.match(source, /body\[data-tour-feature-compact\] .sim-visual\[data-tour-focus\]>figcaption\{display:none!important\}/);
assert.match(source, /FOCUS LOST · PREVIEW STOPPED/);
// Exercise the measured fallback and its reversal without a browser.
function featureFitFixture(summaryBottom) {
  const styles = new Map(), attrs = () => {
    const values = new Set();
    return { values, hasAttribute: (k) => values.has(k), setAttribute: (k) => values.add(k), removeAttribute: (k) => values.delete(k) };
  };
  const body = attrs();
  const visual = { ...attrs(), parentElement: body, contains: () => false, matches: (selector) => selector === ".sim-visual",
    getBoundingClientRect: () => ({ top: 8, bottom: 131, height: 123, left: 8, right: 232 }),
    querySelectorAll: () => [],
    querySelector: (selector) => selector === ":scope > svg" ? { getBoundingClientRect: () => ({ height: 28 }) } :
      selector === "[data-tour-example]" ? { getBoundingClientRect: () => ({ height: 75 }) } :
      selector === "[data-sim-caption]" ? { getBoundingClientRect: () => ({ height: body.values.has("data-tour-feature-compact") ? 20 : 0 }) } : null };
  const summary = { ...attrs(), parentElement: body, contains: () => false, querySelectorAll: () => [],
    getBoundingClientRect: () => ({ top: 131, bottom: summaryBottom, height: summaryBottom - 131, left: 8, right: 232 }) };
  const nodes = [visual, summary, body];
  const doc = { body, documentElement: { clientWidth: 240, clientHeight: 170,
    style: { setProperty: (k, v) => styles.set(k, v), removeProperty: (k) => styles.delete(k) },
    setAttribute() {}, removeAttribute() {} },
    defaultView: { getComputedStyle: () => ({ paddingTop: "8px", paddingBottom: "8px" }) },
    querySelectorAll: (selector) => nodes.filter(n => selector.includes("[data-tour-branch]") ? n.values.size :
      n.values.has("data-tour-focus") || n.values.has("data-tour-keep")),
    querySelector: (selector) => selector === ".sim-visual" ? visual : selector === ".feature-summary" ? summary :
      selector === ".feature-summary[data-tour-keep]" ? (summary.values.has("data-tour-keep") ? summary : null) :
      selector.startsWith(".sim-visual[data-tour-focus]") && visual.values.has("data-tour-focus") ? visual : null };
  framePreview(doc, [".sim-visual", ".feature-summary"]);
  return { doc, body, summary, visual, styles };
}
const shortFeature = featureFitFixture(243);
assert.equal(fitFeaturePreview(shortFeature.doc), true);
assert.ok(shortFeature.body.values.has("data-tour-feature-compact"));
assert.ok(!shortFeature.summary.values.has("data-tour-keep"));
assert.equal(shortFeature.styles.get("--tour-visual-height"), "49px", "Reserve both insets, optical space and figure context");
framePreview(shortFeature.doc, [".sim-visual", ".feature-summary"]);
assert.ok(!shortFeature.body.values.has("data-tour-feature-compact"), "Re-evaluate after resize or locale change");
const fittingFeature = featureFitFixture(150);
assert.equal(fitFeaturePreview(fittingFeature.doc), false);
assert.ok(fittingFeature.summary.values.has("data-tour-keep"), "Keep the full summary when it fits");
assert.match(source, /scenes\[state.index\]\.path\.startsWith\("features\/"\)[\s\S]*?fitFeaturePreview\(doc\)/);
assert.match(css, /body\[data-tour-feature-compact\] \.sim-visual\[data-tour-focus\] > figcaption/);
assert.match(source, /white-space:pre-wrap!important;overflow-wrap:anywhere!important;overflow:visible!important/);
assert.match(source, /\.ld-line-numbers\{display:none!important/);
assert.match(source, /\.health-flow-response:is\(\[data-tour-focus\],\[data-tour-keep\]\) :is\(pre,code\)\{[^}]*white-space:pre-wrap!important;overflow-wrap:anywhere!important/);
assert.match(source, /\.imitate-stage \.imitate-legend\[data-tour-keep\]\{position:static!important/);
assert.match(source, /\.ld-export-options\[data-tour-keep\]\{display:flex!important;flex-direction:column/);
assert.match(css, /\.tour-screen \{ opacity: 1; right: var\(--tour-safe-rail\)/);
assert.doesNotMatch(css, /\.tour-screen \{ inset: 0 0 64px/);
assert.match(css, /\.tour-dialog \.tour-stage-toggle svg \{\s*position: absolute;\s*top: \.5rem;\s*right: \.5rem/);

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
assert.match(css, /\.tour-open\s*\{[^}]*display: flex; align-items: center;[^}]*min-block-size: 44px/);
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

// The six bridges and the source lens share the same reversible film clock.
const bridges = new Map([[1, 2550], [9, 1800], [13, 2550], [17, 2550], [20, 2550], [24, 2550]]);
for (let index = 0; index < 29; index++) {
  const duration = bridges.get(index);
  for (const time of [0, 300, 1799, 1800, 2091, 2549, 2550, 11999]) {
    const state = filmAt(index * sceneDuration + time);
    const cue = cinemaCue(state);
    assert.equal(cue.visible, Boolean(duration && time < duration));
    assert.ok(cue.opacity >= 0 && cue.opacity <= 1);
    assert.deepEqual(cinemaCue(state), cue, "Reverse and repeated seeks are deterministic");
    const still = cinemaCue(filmAt(index * sceneDuration + time, true));
    if (duration) assert.equal(still.t, .72);
    assert.equal(cameraMotion(filmAt(index * sceneDuration + time, true)), 1);
    assert.equal(closingOpacity(filmAt(index * sceneDuration + time, true)),
      index === 0 || (index === 28 && time >= 8000) ? 1 : 0);
  }
  if (duration) {
    assert.equal(cinemaCue(filmAt(index * sceneDuration)).opacity, 1);
    assert.equal(cinemaCue(filmAt(index * sceneDuration + duration)).opacity, 0);
  }
}
for (const time of [0, 2000, 5500, 6750, 8000, 8999, 9000, 11999]) {
  const pose = teachMotion(time);
  assert.equal(pose.step, time < 5500 ? 0 : time < 9000 ? 1 : 2);
  assert.ok(pose.travel >= 0 && pose.travel <= 1 && pose.jump >= 0 && pose.jump <= 1);
  assert.equal(teachMotion(time, true).jump, 0);
}
assert.equal(teachMotion(5500).travel, .55);
assert.ok(teachMotion(6750).jump > .99);
assert.equal(teachMotion(8000).travel, 1);
assert.equal(teachMotion(9000).step, 2);
for (const [w, h] of [[320, 200], [568, 150], [844, 320], [1366, 600]]) {
  const box = { left: 12, top: 12, right: w - 12, bottom: h - 12 };
  const lens = cameraTransform(w, h, box, 1.025);
  assert.ok(lens.x <= 0 && lens.x >= w * (1 - lens.scale));
  assert.ok(lens.y <= 0 && lens.y >= h * (1 - lens.scale));
  assert.ok(box.left * lens.scale + lens.x >= 4 && box.right * lens.scale + lens.x <= w - 4);
  assert.ok(box.top * lens.scale + lens.y >= 4 && box.bottom * lens.scale + lens.y <= h - 4);
}
assert.deepEqual(cameraTransform(0, 100, null, 1.1), { scale: 1, x: 0, y: 0 });
assert.deepEqual(cameraTransform(100, 100, { left: 0, top: 0, right: 100, bottom: 100 }, 1.1),
  { scale: 1, x: 0, y: 0 });

// A nearly full-width or full-height focus must hold at its feasible limit,
// never snap back to the neutral lens when the requested scale exceeds it.
for (const box of [
  { left: 20, right: 980, top: 60, bottom: 540 },
  { left: 120, right: 800, top: 20, bottom: 580 },
  { left: 170, right: 970, top: 35, bottom: 550 }
]) {
  const limit = Math.min(992 / (box.right - box.left), 592 / (box.bottom - box.top));
  let previous = cameraTransform(1000, 600, box, 1);
  for (let i = 1; i <= 14000; i++) {
    const requested = 1 + (i <= 7000 ? i : 14000 - i) / 100000;
    const lens = cameraTransform(1000, 600, box, requested);
    assert.ok(Math.abs(lens.scale - Math.min(requested, limit)) < 1e-9);
    assert.ok(lens.x <= 1e-8 && lens.x >= 1000 * (1 - lens.scale) - 1e-8);
    assert.ok(lens.y <= 1e-8 && lens.y >= 600 * (1 - lens.scale) - 1e-8);
    assert.ok(box.left * lens.scale + lens.x >= 4 - 1e-8 && box.right * lens.scale + lens.x <= 996 + 1e-8);
    assert.ok(box.top * lens.scale + lens.y >= 4 - 1e-8 && box.bottom * lens.scale + lens.y <= 596 + 1e-8);
    assert.ok(Math.abs(lens.x - previous.x) < .03 && Math.abs(lens.y - previous.y) < .03 &&
      Math.abs(lens.scale - previous.scale) < .00002, "Continuous lens through the safe limit");
    previous = lens;
  }
}
const fullWidth = { left: 20, right: 980, top: 60, bottom: 540 };
assert.ok(Math.abs(cameraTransform(1000, 600, fullWidth, 1.07).scale - 992 / 960) < 1e-9);
let previousTeach = null;
for (let time = 0; time < 12000; time++) {
  const state = filmAt(9 * sceneDuration + time);
  const lens = cameraTransform(1000, 600, fullWidth, cameraMotion(state));
  if (previousTeach) assert.ok(Math.abs(lens.x - previousTeach.x) < .1 &&
    Math.abs(lens.y - previousTeach.y) < .1, "Teach lens remains continuous");
  previousTeach = lens;
  assert.deepEqual(cameraTransform(1000, 600, fullWidth, cameraMotion(filmAt(9 * sceneDuration + time, true))),
    { scale: 1, x: 0, y: 0 });
}
for (const invalid of [null, { ...fullWidth, left: NaN }, { ...fullWidth, right: 1001 },
  { ...fullWidth, top: 550 }, { ...fullWidth, left: 0 }]) {
  assert.deepEqual(cameraTransform(1000, 600, invalid, 1.07), { scale: 1, x: 0, y: 0 });
}
assert.deepEqual(cameraTransform(1000, 600, fullWidth, Infinity), { scale: 1, x: 0, y: 0 });

// Exercise the artwork against a minimal SVG document without a browser.
function artDocument() {
  const make = () => ({ attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); } });
  const layer = make(), svg = make();
  let parts, groups;
  Object.defineProperty(layer, "innerHTML", { set(html) {
    parts = [...html.matchAll(/data-part="([^"]+)"/g)].map((m) => ({ ...make(), getAttribute: () => m[1] }));
    groups = [...html.matchAll(/data-scene="([^"]+)"/g)].map(make);
  } });
  svg.querySelectorAll = (selector) => selector === "[data-part]" ? parts : groups;
  layer.querySelector = () => svg;
  return { createElement: () => layer, snapshot: () => JSON.stringify([svg.attrs, parts, groups]) };
}
const artDoc = artDocument(), layer = createCinema(artDoc);
for (const [width, height] of [[320, 200], [568, 150], [1280, 600]]) {
  for (const index of bridges.keys()) {
    const state = { index, chapter: scenes[index].chapter, time: 1000, t: .4, still: false, width, height };
    paintCinema(layer, state);
    const first = artDoc.snapshot();
    paintCinema(layer, { ...state, t: .9 });
    paintCinema(layer, state);
    assert.equal(artDoc.snapshot(), first, "Cinema is reversible without rebuilding");
  }
}

// Fake Web Audio only. No context is constructed until explicit enable.
function fakeAudio(resume = async () => {}) {
  const log = { starts: [], stops: 0, closes: 0, gains: [], peaks: [], releases: [] };
  const ctx = {
    state: "running", currentTime: 2, destination: {},
    async resume() { await resume(); },
    async close() { log.closes++; this.state = "closed"; },
    createOscillator() { return {
      frequency: { setValueAtTime: (v) => log.gains.push(v) }, connect() {}, disconnect() {},
      start: (t) => log.starts.push(t), stop: () => log.stops++
    }; },
    createGain() { return { gain: { setValueAtTime() {},
      linearRampToValueAtTime: (v) => log.peaks.push(v),
      exponentialRampToValueAtTime: (_, t) => log.releases.push(t) },
      connect() {}, disconnect() {} }; }
  };
  return { ctx, log };
}
let created = 0;
const audio = fakeAudio();
const score = createTourScore({ createContext: () => { created++; return audio.ctx; } });
score.sync({ position: 850, playing: true });
assert.equal(created, 0);
assert.equal(await score.enable(), true);
assert.equal(created, 1);
assert.equal(audio.log.starts.length, 0, "Enabling sound never starts playback");
score.sync({ position: 800, playing: true });
score.sync({ position: 850, playing: true });
assert.equal(audio.log.starts.length, 2);
assert.ok(audio.log.starts[1] > audio.log.starts[0], "The opening rises in two phrases");
assert.ok(audio.log.peaks.every((peak) => peak <= .03));
assert.ok(audio.log.peaks.reduce((sum, peak) => sum + peak, 0) <= .075);
score.sync({ position: 850, playing: true });
assert.equal(audio.log.starts.length, 2, "Repeated timestamps do not retrigger");
score.silence();
assert.ok(audio.log.stops >= 4, "Active voices are stopped on seek or pause");
score.sync({ position: 4700, playing: true });
score.sync({ position: 4800, playing: true, seeking: true });
score.sync({ position: 4900, playing: true });
assert.equal(audio.log.starts.length, 2, "Seeking does not catch up missed cues");
score.sync({ position: 8300, playing: true, visible: false });
score.sync({ position: 8400, playing: true });
assert.equal(audio.log.starts.length, 2);
score.disable();
assert.equal(audio.log.closes, 1);
assert.equal(score.enabled, false);
const broken = createTourScore({ createContext: () => { throw new Error("Unsupported"); } });
assert.equal(await broken.enable(), false);
assert.equal(broken.enabled, false);
let finishResume;
const delayed = fakeAudio(() => new Promise((resolve) => { finishResume = resolve; }));
const racing = createTourScore({ createContext: () => delayed.ctx });
const enabling = racing.enable();
racing.disable();
finishResume();
assert.equal(await enabling, false);
assert.equal(racing.enabled, false);
assert.equal(delayed.log.closes, 1);
const fullAudio = fakeAudio(), fullScore = createTourScore({ createContext: () => fullAudio.ctx });
await fullScore.enable();
for (let time = 0; time <= 348000; time += 100) fullScore.sync({ position: time, playing: true });
assert.equal(fullAudio.log.starts.length, 24, "Only the authored beats sound");
assert.ok(fullAudio.log.peaks.every((peak) => peak > 0 && peak <= .03));
assert.ok(Math.max(...fullAudio.log.releases) - fullAudio.ctx.currentTime >= .7, "Closing chord has a tail");
fullScore.disable();
assert.match(source, /soundButton\.setAttribute\("aria-pressed", "false"\)/);
assert.match(source, /score\?\.sync\(\{ position, playing/);
assert.match(source, /function warmNext\(index\)/);
assert.match(source, /sandbox", "allow-same-origin"/);
for (const locale of locales) {
  const tourStrings = strings.messages[locale];
  assert.ok(tourStrings.filmSound?.trim(), locale + ": film sound");
  assert.deepEqual(Object.keys(tourStrings).sort(), Object.keys(strings.messages.en).sort());
}
assert.equal(copy.messages.en.s01a, "Can a shadow learn your jump?");
assert.equal(copy.messages.en.s10b, "Move right, then jump.");
assert.equal(copy.messages.en.s10c, "Interact. Now review all three steps.");
// Shot-specific continuity and source semantics survive seeking in either direction.
for (const index of [10, 11, 12]) {
  let last = -1;
  for (let time = 0; time <= 12000; time += 25) {
    const pose = teachGuideMotion(index, time);
    assert.ok(pose.travel >= last - 1e-9 && pose.travel <= 1 && pose.jump >= -1e-9);
    assert.deepEqual(teachGuideMotion(index, time), pose);
    assert.equal(teachGuideMotion(index, time, true).jump, 0);
    last = pose.travel;
  }
  assert.equal(teachGuideMotion(index, 9000).travel, 1);
}
assert.equal(teachGuideMotion(10, 4000).travel, 0);
assert.ok(teachGuideMotion(10, 5100).travel > 0 && teachGuideMotion(10, 5100).jump === 0);
assert.ok(teachGuideMotion(11, 5800).jump > .9);
assert.ok(teachGuideMotion(12, 5800).jump > .9);
for (const index of [14, 15, 16]) {
  let player = 0, model = 0;
  for (let time = 0; time <= 12000; time += 25) {
    const pose = comparisonMotion(index, time);
    assert.ok(pose.player >= player - 1e-9 && pose.model >= model - 1e-9);
    assert.ok(pose.model <= pose.player + 1e-9 && pose.player <= 1);
    assert.deepEqual(comparisonMotion(index, time), pose);
    const still = comparisonMotion(index, time, true);
    assert.ok(still.model <= still.player && still.player <= 1);
    player = pose.player; model = pose.model;
  }
}
assert.equal(comparisonMotion(15, 0).split, false);
assert.equal(comparisonMotion(15, 10000).split, true);
assert.deepEqual(comparisonMotion(16, 11000), { player: 1, model: 1, split: false });
for (const index of [21, 22, 23]) for (const step of [0, 1, 2]) {
  const frame = packageFrame(index, step);
  assert.equal(Number(frame.files) + Number(frame.zip) + Number(frame.validation) + Number(frame.log), 1);
}
assert.equal(packageFrame(23, 2).log, true);
assert.equal(packageFrame(22, 2).validation, true);
assert.deepEqual([0, 2000, 4000, 8000, 9000].map(t => filmAt(10 * sceneDuration + t).key),
  ["s11a", "s11a", "s11b", "s11c", "s11c"]);
assert.deepEqual([0, 2000, 4000, 8000, 9000].map(t => filmAt(9 * sceneDuration + t).key),
  ["s10a", "s10b", "s10b", "s10b", "s10c"]);
for (const index of [22, 23]) {
  const frames = [0, 1, 2].map(step => packageFrame(index, step));
  assert.equal(frames[0].files, true);
  assert.equal(frames[1].zip, true);
  assert.equal(index === 22 ? frames[2].validation : frames[2].log, true);
}
assert.match(source, /dot\.style\.visibility = !square/);
assert.equal(packageFrame(21, 2).log, false);
for (const locale of Object.keys(copy.messages)) {
  const catalog = await json("assets/locales/" + locale + ".json");
  for (const key of ["manifest.json", "samples.json", "Learning ZIP (samples + KNN model)",
    "Validate sample structure", "Operation log JSON (separate)", "Accept as training label", "Reject suggestion"]) {
    assert.ok(catalog.messages[key], locale + ": " + key);
  }
}
assert.ok(teachGuideMotion(11, 4000, true).travel > teachGuideMotion(11, 0, true).travel);
assert.ok(framingPlan(1, 2).includes(".home-open-monitor"));
assert.ok(!framingPlan(1, 2).includes(".home-global-actions > a"));
assert.match(source, /\"Accept as training label\"[\s\S]*\"Reject suggestion\"/);
assert.ok(!source.includes('tr("Suggestion accepted as a synthetic training label.")'));
console.log("Tour offline checks passed: 29 legacy scenes + 1 independent document route (30 sitemap routes), 7 chapters, 18 locales, 87 cues, cinematic geometry, preloading and fake audio.");

// Boundary navigation never rewinds the final page or moves before the first.
assert.equal(tourMoveTarget(28, 1), null);
assert.equal(tourMoveTarget(0, -1), null);
for (let i = 0; i < 29; i++) {
  if (i < 28) assert.equal(tourMoveTarget(i, 1), (i + 1) * sceneDuration);
  if (i > 0) assert.equal(tourMoveTarget(i, -1), (i - 1) * sceneDuration);
}
assert.equal(useWideBoard(9, "text", 390, 340), true);
assert.equal(useWideBoard(13, "text", 320, 339), false);
assert.equal(useWideBoard(9, "stack", 390, 500), false);
assert.equal(useWideBoard(2, "text", 390, 500), false);
for (const locale of Object.keys(copy.messages)) {
  const m = strings.messages[locale];
  assert.ok(m.backgroundMusic?.trim());
  for (const [i, key] of ["openingA", "openingB", "openingC"].entries())
    assert.equal(m[key], copy.messages[locale]["s01" + "abc"[i]]);
}
assert.match(source, /waitingForIntro && index === 0 && !document\.hidden/);
assert.match(source, /music\?\.sync\(\{ position, playing/);
assert.match(source, /routeUrl\.hash = "route-demo"/);
assert.match(css, /data-board-wide.*tour-screen/);

// Short landscape lets both closing links wrap without a fixed-height grid row.
const landscapeRules = css.slice(css.indexOf("@media (max-height: 500px) and (min-width: 520px)"));
assert.match(landscapeRules, /grid-template-rows: auto minmax\(40px, 1fr\) auto/);
assert.match(landscapeRules, /:has\(\.tour-route-link:not\(\[hidden\]\)\)\s*\{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
assert.match(landscapeRules, /\.tour-open\s*\{[^}]*min-inline-size: 0;[^}]*min-block-size: 44px;[^}]*overflow-wrap: anywhere;/);
assert.equal(scenes.at(-1).path, "legal.html");
assert.match(source, /if \(routeLink\) routeLink\.hidden = position < total - 5000/);
const pendingSource = source.slice(source.indexOf("function beginPending("), source.indexOf("function showFailure("));
const failureSource = source.slice(source.indexOf("function showFailure("), source.indexOf("function resetStoryScroll("));
assert.match(pendingSource, /openLink\.href = tourPageLink\(scenes\[index\]\.path/);
assert.ok(!/openLink\.(hidden|remove|href)/.test(failureSource));

// Audio failures are localized, announced outside the stage, and canceled on user navigation.
for (const locale of locales) assert.ok(strings.messages[locale].audioUnavailable?.trim(), locale);
assert.match(source, /function cancelAudioStarts\(\)[\s\S]*?score\?\.pending[\s\S]*?music\?\.pending/);
assert.match(source, /function pause\(cancelScrub = true\) \{\s*resumeAfterSearch = false;\s*cancelAudioStarts\(\)/);
assert.match(source, /function seek\(value\) \{\s*cancelAudioStarts\(\)/);
assert.match(source, /if \(changed\) \{\s*cancelAudioStarts\(\)/);
assert.match(source, /audioStatus\.setAttribute\("role", "status"\)/);
assert.match(css, /\.tour-audio-status \{[^}]*overflow-wrap: anywhere/);

// Document art and source text occupy separate bands, including the closing fade.
for (const reduced of [false, true]) {
  for (const ms of [300500, 338900, 342800, 343000, 343999]) {
    const state = filmAt(ms, reduced);
    assert.equal(documentArtBand(state, 1000, 500), "right", String(ms));
    assert.equal(documentArtBand(state, 390, 600), "bottom", String(ms));
    for (const [w, h] of [[320, 220], [240, 209], [568, 210]])
      assert.equal(documentArtBand(state, w, h), "", String(ms));
  }
  for (const ms of [162000, 288000, 336000 + 8000, 348000]) {
    const state = filmAt(ms, reduced);
    assert.equal(documentArtBand(state, 1000, 500), "", String(ms));
  }
}
// The source ends before the artwork region in both orientations.
for (const [w,h] of [[760,310],[1000,500],[1366,720],[340,460],[390,600]]) {
  const band = documentArtBand(filmAt(300500),w,h);
  if (band === "right") assert.ok(w*.6 < w*.62);
  else if (band === "bottom") assert.ok(h*.6 < Math.max(52,h*.64));
  else assert.fail("Expected a reserved band");
}
assert.match(css, /data-document-art-reserved="right"\] \.tour-screen \{ inset: 0 40% 0 0;/);
assert.match(css, /data-document-art-reserved="bottom"\] \.tour-screen \{ inset: 0 0 40% 0;/);
assert.match(css, /data-document-art-reserved\] > \.tour-illustration \{ display: none !important;/);
assert.match(source, /illustration\.hidden = Boolean\(documentArt \|\| cinemaArt\) \|\| layout === "text"/);
assert.match(source, /if \(\(documentArt \|\| cinemaArt\) && previewSourceClipped\(doc\)\)[\s\S]*?delete cinemaStage\.dataset\.documentArtReserved;[\s\S]*?delete stage\.dataset\.cinemaArtReserved;[\s\S]*?fitPreview\(doc\)/);

// Every inset uses the same physical band as the source frame.
for (const still of [false, true]) {
  for (let index = 0; index < 29; index++) {
    const state = filmAt(index * 12000 + 3000, still);
    const supported = index === 2 || (index >= 9 && index <= 23);
    assert.equal(cinemaArtBand(state, 1000, 500), supported ? "right" : "", String(index));
    assert.equal(cinemaArtBand(state, 310, 475), supported ? "bottom" : "", String(index));
    assert.equal(cinemaArtBand(state, 240, 209), "");
    assert.equal(cinemaArtBand(state, 500, 150), "");
  }
  assert.equal(cinemaArtBand(filmAt(207100, still), 310, 475), "bottom");
  assert.equal(cinemaArtBand(filmAt(108000, still), 1000, 500), "");
}
assert.ok(.56 < .57 && .57 < .58); // right source, clip, artwork
assert.ok(.57 < .58 && .58 < .59); // lower source, clip, artwork
assert.match(css, /data-cinema-art-reserved="right"\] \.tour-screen \{ inset: 0 44% 0 0;/);
assert.match(css, /data-cinema-art-reserved="bottom"\] \.tour-screen \{ inset: 0 0 43% 0;/);
assert.match(css, /data-cinema-art-reserved="right"\] \.tour-cinema-shots \{ clip-path: inset\(0 0 0 57%\)/);
assert.match(css, /data-cinema-art-reserved="bottom"\] \.tour-cinema-shots \{ clip-path: inset\(58% 0 0\)/);
assert.match(source, /cinemaStage\.hidden = !\(cinemaArt \|\| documentArt/);
assert.match(source, /if \(cinemaArt\) cinemaArtFallback = layoutKey/);
assert.match(source, /delete stage\.dataset\.cinemaArtReserved/);

// QA sample positions keep the source and animated inset on opposite sides.
for (const ms of [25300, 29300, 32500, 123100, 135100, 147100, 154100, 171100, 183100, 195100, 207100, 219100, 231100, 243100, 255100, 267100, 279100, 286100]) {
  for (const still of [false, true]) {
    const state = filmAt(ms, still);
    assert.equal(cinemaArtBand(state, 310, 475), "bottom", String(ms));
    assert.equal(cinemaArtBand(state, 1100, 500), "right", String(ms));
    assert.equal(cinemaArtBand(state, 240, 209), "", String(ms));
  }
}
// The opening bridge owns its cut and the final brand scene stays full frame.
assert.equal(cinemaArtBand(filmAt(204000), 1100, 500), "");
assert.equal(cinemaArtBand(filmAt(348000), 1100, 500), "");

// Lower-band artwork must not place the duplicate play icon over source text.
assert.match(css, /\.tour-stage:is\(\[data-cinema-art-reserved="bottom"\], \[data-document-art-reserved="bottom"\]\) \.tour-stage-toggle svg \{\s*visibility: hidden;/);
assert.match(css, /\.tour-dialog \.tour-stage-toggle:focus-visible \{ outline-offset: -4px; \}/);
assert.match(source, /stageToggle = control\(t\("Play replay"\), "play", \(\) => playing \? pause\(\) : play\(\)\)/);
// Modified by: OpenAI-Codex_Website03Routes
// Modified by: OpenAI-Codex_Website01
