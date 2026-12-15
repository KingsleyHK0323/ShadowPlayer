// Offline, read-only tour regression checks. Updated by OpenAI-Codex.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { scenes, sceneDuration, cameraTargets, chapterStarts, sceneAt, cameraAt, advancePosition, policyParts, createTourRequests, isLocalGuideJump } from "../assets/tour-scenes.mjs";
import { createWorkspace } from "../app-ui/learning-data-model.mjs";
import { previewRoot, previewResourceAllowed, previewCsp, preparePreview } from "../assets/tour.js";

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
const moduleUrl = "https://kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js?v=20261215-2";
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
  assert.equal((html.match(/assets\/tour\.js\?v=20261215-2/g) || []).length, 1, scene.path);
  assert.equal((html.match(/assets\/tour\.css\?v=20261215-2/g) || []).length, 1, scene.path);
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
assert.match(source, /"strings"\]\]/);
assert.match(source, /bounds\.height > frame\.clientHeight \* \.7/);
assert.match(source, /\(sceneIndex \+ 1\) \+ "\/" \+ scenes\.length/);
const css = await read("assets/tour.css");
assert.match(css, /min-block-size: 44px/);
assert.match(css, /prefers-reduced-motion: reduce/);
assert.match(css, /max-height: 500px\) and \(min-width: 520px/);
assert.match(css, /grid-template-columns: minmax\(0, 1\.35fr\) minmax\(0, 1fr\)/);
assert.match(css, /grid-template-rows: minmax\(36px, \.8fr\) minmax\(44px, 1\.7fr\) minmax\(44px, \.65fr\)/);
assert.match(css, /\.tour-chapter \{ min-block-size: 0; overflow: auto/);
assert.match(source, /sceneTitle\.parentElement\.scrollTop = 0/);
assert.match(source, /sceneTitle\.scrollTop = 0/);
assert.match(source, /openLink\.scrollTop = 0/);
assert.match(css, /repeat\(4, 44px\)/);
assert.match(source, /updateCamera\(true, true\)/);
assert.match(source, /target = heading/);
assert.match(source, /caption\.scrollTop = 0/);
assert.match(source, /for \(const node of \[sceneTitle, caption\]\)/);
console.log("Tour offline checks passed: 29 routes, 7 chapters, 18 locales, timeline and safety guards.");
