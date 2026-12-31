/* Static Website regression checks for navigation, localization, and local assets.
 * This script does not start an application, browser, server, runner, or workflow.
 * Signature: OpenAI-Codex
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import { localizedInternalHref } from "../assets/locale-navigation.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => fs.readFileSync(path.join(root, relative), "utf8");
const publicPages = ["index.html", "guide.html", "usage-guide.html", "architecture.html", "api-docs.html", "installed-files.html", "legal.html"];
const appScreens = ["index", "monitor", "teach", "imitate", "ai-assist", "learning-data"]
  .map((name) => `app-ui/${name}.html`);
const guidePages = fs.readdirSync(path.join(root, "features"))
  .filter((name) => name.endsWith(".html"))
  .map((name) => `features/${name}`)
  .sort();
const pages = [...publicPages, ...appScreens, ...guidePages];

function localPath(from, href) {
  if (!href || /^(?:[a-z][a-z0-9+.-]*:|\/\/|#)/i.test(href)) return null;
  const clean = decodeURIComponent(href.split(/[?#]/, 1)[0]);
  if (!path.extname(clean)) return null;
  return path.resolve(path.dirname(path.join(root, from)), clean);
}

function anchors(source) {
  return [...source.matchAll(/<a\b([\s\S]*?)\bhref="([^"]+)"([\s\S]*?)>([\s\S]*?)<\/a>/gi)]
    .map((match) => ({ attributes: `${match[1]} ${match[3]}`, href: match[2], text: match[4] }));
}

function assertNamedLinks(source, file) {
  for (const link of anchors(source)) {
    const name = link.attributes.match(/\baria-label="([^"]+)"|\baria-labelledby="([^"]+)"/i)?.[1]
      || link.attributes.match(/\baria-labelledby="([^"]+)"/i)?.[1]
      || link.text.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").trim();
    assert.ok(name, `${file} contains a link without an accessible name.`);
  }
}

assert.equal(appScreens.length, 6, "The six app-preview screens remain present.");
assert.equal(guidePages.length, 17, "All 17 feature walkthrough pages remain present.");
assert.equal(publicPages.length + appScreens.length + guidePages.length, 30, "All 30 public, app-preview, and feature-guide pages are included.");

const appTargets = new Set(appScreens.map((file) => path.resolve(root, file)));
const incomingGuides = new Set();
for (const file of appScreens) {
  const html = read(file);
  assert.match(html, /<body\b[^>]*\bdata-locale-flow\b/i, `${file} must preserve locale flow.`);
  assert.match(html, /i18n-boot\.js/i, `${file} must load the language picker.`);
  assert.match(html, /mobile-nav\.mjs\?v=20261213-task7-8-fixes-1/, `${file} must load the responsive menu behavior.`);
  assert.match(html, /app\.css\?v=20261213-app-policies-1/, `${file} must load the current app-shell styles.`);
  if (file === "app-ui/monitor.html") {
    assert.match(html, /prototype\.js\?v=20261213-task7-8-fixes-1/, `${file} must load the current monitor behavior.`);
  }
  if (["app-ui/teach.html", "app-ui/imitate.html", "app-ui/ai-assist.html"].includes(file)) {
    assert.match(html, /feature-pages\.js\?v=20261215-qa-1/, `${file} must load the current feature-page behavior.`);
  }
  assert.match(html, /mobile-nav\.css\?v=uxfix04-1/, `${file} must load the current responsive menu layout.`);
  assert.match(html, /class="mobile-nav-toggle"[^>]*data-mobile-nav-toggle[^>]*aria-controls="([^"]+)"[^>]*aria-expanded="false"[^>]*aria-label="Menu"/,
    `${file} must provide an accessible collapsed navigation control.`);
  assertNamedLinks(html, file);
  for (const nav of html.matchAll(/<nav\b([^>]*)>/gi)) {
    assert.match(nav[1], /\baria-label="[^"]+"/i, `${file} has an unnamed navigation landmark.`);
  }
  const screenLinks = new Set(anchors(html)
    .map((link) => localPath(file, link.href))
    .filter((target) => target && appTargets.has(target)));
  assert.equal(screenLinks.size, appScreens.length, `${file} must link to all six app screens.`);
  if (["app-ui/teach.html", "app-ui/imitate.html", "app-ui/ai-assist.html", "app-ui/learning-data.html"].includes(file)) {
    assert.match(html, /<a class="nav-ai-optional" href="ai-assist\.html"[^>]*aria-label="AI assist, optional"[^>]*><span>AI assist<\/span><span class="nav-optional">OPTIONAL<\/span><\/a>/,
      file + " must expose the optional AI marker and accessible name.");
  }
  const menuControl = html.match(/class="mobile-nav-toggle"[^>]*aria-controls="([^"]+)"/);
  assert.ok(menuControl, `${file} is missing its mobile menu control.`);
  const panelTag = new RegExp(`<[^>]+id="${menuControl[1]}"[^>]*>`, "i").exec(html)?.[0] || "";
  assert.match(panelTag, /class="[^"]*mobile-nav-panel/, `${file} menu control must point to its navigation panel.`);
  for (const match of html.matchAll(/\bdata-feature="([^"]+)"/g)) incomingGuides.add(match[1]);
  for (const link of anchors(html)) {
    if (!/\bdata-feature\b/i.test(link.attributes)) continue;
    const name = link.attributes.match(/\baria-label="([^"]+)"/i)?.[1]
      || link.text.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").trim();
    assert.ok(name, `${file} contains a feature link without an accessible name.`);
  }
}

const learningDataScreen = read("app-ui/learning-data.html");
assert.match(learningDataScreen, /learning-data\.css\?v=20261213-touch-targets-1/, "Learning data must load its current touch-target rules.");
assert.match(learningDataScreen, /class="ld-tree-quick-entry" href="#ld-tree-heading" data-i18n="Folder tree"/, "Learning data must expose its translated quick link to the tree.");
assert.match(learningDataScreen, /id="ld-tree-heading" tabindex="-1"/, "The tree quick link target must accept focus.");

const guideSlugs = guidePages.map((file) => path.basename(file, ".html"));
assert.deepEqual([...incomingGuides].sort(), [...guideSlugs].sort(), "Each of the 17 guides needs an app-screen entry link.");
for (const file of guidePages) {
  const html = read(file);
  assert.match(html, /<body\b[^>]*\bdata-locale-flow\b/i, `${file} must preserve locale flow.`);
  assert.match(html, /i18n-boot\.js/i, `${file} must load the language picker.`);
  assert.match(html, /<main\b/i, `${file} must have a main landmark.`);
  assert.match(html, /<h1\b/i, `${file} must have a page heading.`);
  for (const nav of html.matchAll(/<nav\b([^>]*)>/gi)) {
    assert.match(nav[1], /\baria-label="[^"]+"/i, `${file} has an unnamed navigation landmark.`);
  }
  assertNamedLinks(html, file);
  assert.ok(anchors(html).some((link) => {
    const target = localPath(file, link.href);
    return target && appTargets.has(target);
  }), `${file} must link back to an app-preview screen.`);
}

const home = read("index.html");
const homeInteractions = read("assets/home-interactions.js");
const system = read("assets/system.js");
const systemCss = read("assets/system.css");
const monitor = read("app-ui/monitor.html");
const appCss = read("app-ui/app.css");
assert.match(home, /<body\b[^>]*\bdata-locale-flow\b/i, "Homepage locale changes must update internal links and the URL.");
assert.match(home, /id="hero-h"\s+data-i18n-key="AI gameplay assistant for gamers"/);
assert.match(homeInteractions, /shadowplayer:localechange[\s\S]*?updateHeadline|addEventListener\("shadowplayer:localechange", updateHeadline\)/);
assert.match(homeInteractions, /shadowPlayerI18n\?\.t\(sourceKey\)/);
assert.match(home, /system\.css\?v=uxfix04-1/, "The mobile homepage must load the refreshed natural-height rules.");
assert.match(systemCss, /@media\s*\(max-width:\s*639px\)[\s\S]*?height:\s*auto;\s*min-height:\s*0;/,
  "Homepage sections use natural content height on phones.");
assert.match(system, /requestAnimationFrame\([\s\S]*?\.nav__links a\[href\][\s\S]*?\.focus\(\{\s*preventScroll:\s*true\s*\}\)/);
assert.match(system, /aria-expanded/);
assert.match(monitor, /<a class="nav-item nav-item--home"[^>]*aria-label="Home"/);
assert.match(monitor, /<span class="home-mark" aria-hidden="true">/);
assert.match(appCss, /\.sidebar-heading,\s*\.sidebar-brand span,\s*\.sidebar \.nav-item > span:not\(\.home-mark\),[\s\S]*?\{\s*display:\s*none;/);
assert.match(appCss, /\.sidebar-group\s*\{[^}]*grid-template-columns:\s*repeat\(3,\s*minmax\(0,\s*1fr\)\)/s);
assert.match(appCss, /@media\s*\(max-width:\s*360px\)[\s\S]*?\.sidebar-group\s*\{\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/);

const localeCodes = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const installedPage = read("installed-files.html");
assert.match(installedPage, /<body\b[^>]*\bdata-locale-flow\b/i, "The installed-files page participates in locale navigation.");
assert.match(installedPage, /i18n-boot\.js/i, "The installed-files page loads the shared language picker.");
assert.match(installedPage, /data-film-entry="02-website"/, "The installed-files page enters the website walkthrough.");
assert.match(installedPage, /assets\/installed-files\.mjs\?v=installed46-2/, "The installed-files page loads its current data and copy module.");
assert.match(installedPage, /data-mobile-nav-toggle/, "The installed-files page exposes the shared accessible mobile navigation toggle.");
assert.match(installedPage, /mobile-nav\.mjs/i, "The installed-files page loads the shared mobile navigation behavior.");
const installedStrings = JSON.parse(read("assets/installed-files-strings.json"));
assert.equal(installedStrings.version, 1);
assert.equal(installedStrings.modifiedBy, "OpenAI-Codex_Website03");
assert.deepEqual(Object.keys(installedStrings.messages), localeCodes, "The installed-files dictionary follows the 18 locale order.");
const installedKeys = Object.keys(installedStrings.messages.en);
assert.equal(installedKeys.length, 65, "The installed-files dictionary has 65 source keys.");
for (const code of localeCodes) {
  assert.deepEqual(Object.keys(installedStrings.messages[code]), installedKeys, code + " preserves the installed-files key order.");
  for (const match of installedPage.matchAll(/\bdata-installed-copy(?:-(?:aria|placeholder))?="([^"]+)"/g)) {
    assert.equal(typeof installedStrings.messages[code][match[1]], "string", code + " translates " + match[1] + ".");
  }
}
const catalogs = localeCodes.map((code) => JSON.parse(read(`assets/locales/${code}.json`)));
const sourceKeys = Object.keys(catalogs[0].messages).sort();
for (const catalog of catalogs) {
  assert.deepEqual(Object.keys(catalog.messages).sort(), sourceKeys, `${catalog.locale} has a different message set.`);
  assert.equal(typeof catalog.messages["AI gameplay assistant for gamers"], "string", `${catalog.locale} is missing the homepage title key.`);
  assert.equal(catalog.status, catalog.locale === "en" ? "source-complete" : "translated");
}
assert.equal(catalogs[0].messages["AI gameplay assistant for gamers"], "AI gameplay assistant for gamers");
assert.notEqual(catalogs.find((catalog) => catalog.locale === "zh-Hant").messages["AI gameplay assistant for gamers"], catalogs[0].messages["AI gameplay assistant for gamers"]);
assert.equal(sourceKeys.length, 1451, "The locale source dictionary includes the separate capture and guide sentences.");
for (const catalog of catalogs) {
  for (const key of ["Menu", "Open navigation", "Close navigation"]) {
    assert.ok(catalog.messages[key], `${catalog.locale} is missing ${key}.`);
  }
}

const localeBase = "https://example.test/ShadowPlayer/app-ui/learning-data.html?tab=tree&lang=zh-Hant#files";
const localeRoot = "https://example.test/ShadowPlayer/";
assert.equal(
  localizedInternalHref("monitor.html?panel=log#recent", { base: localeBase, root: localeRoot, locale: "zh-Hant" }),
  "/ShadowPlayer/app-ui/monitor.html?panel=log&lang=zh-Hant#recent",
  "Internal cross-page links retain locale, unrelated query values, and fragments."
);
assert.equal(
  localizedInternalHref("../features/nav-data.html?lang=fr#details", { base: localeBase, root: localeRoot, locale: "en" }),
  "/ShadowPlayer/features/nav-data.html#details",
  "Switching to English removes only the locale query and preserves the fragment."
);
assert.equal(
  localizedInternalHref("https://external.test/ShadowPlayer/monitor.html", { base: localeBase, root: localeRoot, locale: "zh-Hant" }),
  null,
  "External links remain unchanged."
);
const i18n = read("assets/i18n.js");
assert.match(i18n, /document\.addEventListener\("click", preserveLocaleOnNavigation, true\)/);
assert.match(i18n, /currentRequestedLocale = requestedEntry\.code;\s*syncLocaleFlow\(currentRequestedLocale\);/,
  "Locale links update as soon as a selection starts, without optional storage consent.");
assert.match(read("app-ui/mobile-nav.mjs"), /event\.key !== "Escape"[\s\S]*?openNavigation\.toggle\.focus\(\)/,
  "Escape closes the mobile menu and restores focus to its control.");
const mobileCss = read("app-ui/mobile-nav.css");
assert.ok(/@media \(max-width: 900px\)/.test(mobileCss), "The app menu collapses at the phone and tablet breakpoint.");
assert.ok(/grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(mobileCss), "The narrow menu uses a two-column layout.");
assert.ok(/\.ld-tab-close,\s*\.dialog-close\s*\{\s*width:\s*44px;\s*min-width:\s*44px;/.test(mobileCss), "Small close controls receive a 44px target.");
assert.doesNotMatch(mobileCss, /overflow-x:\s*auto/i, "App navigation must not require horizontal swiping.");
assert.ok(/min-height:\s*56px/.test(mobileCss), "The responsive app header keeps a 56px minimum height.");
assert.ok(/min-height:\s*44px/.test(mobileCss), "Responsive locales and touch controls keep 44px targets.");
assert.ok(/@media\s*\(orientation:\s*landscape\)[\s\S]*?max-height:\s*480px/.test(mobileCss), "Short landscape screens receive a compact layout.");
for (const code of localeCodes) {
  const href = localizedInternalHref("monitor.html?tab=scene#view", {
    base: localeBase,
    root: localeRoot,
    locale: code,
  });
  const rootHref = localizedInternalHref("app-ui/monitor.html?tab=scene#view", {
    base: localeRoot, root: localeRoot, locale: code,
  });
  assert.ok(href, code + " resolves the nested page link.");
  assert.equal(href, rootHref, code + " resolves root and nested links to the same page.");
  assert.equal(localizedInternalHref("app-ui/monitor.html?tab=scene#view", {
    base: localeBase, root: localeRoot, locale: code,
  }), null, code + " rejects a duplicated app-ui path.");
  const url = new URL(href, localeRoot);
  assert.equal(url.pathname, "/ShadowPlayer/app-ui/monitor.html", code + " keeps the intended page path.");
  if (code === "en") assert.equal(url.searchParams.has("lang"), false, "English uses the default URL without a language query.");
  else assert.equal(url.searchParams.get("lang"), code, `${code} is preserved in cross-page links.`);
  assert.equal(url.searchParams.get("tab"), "scene");
  assert.equal(url.hash, "#view");
}

for (const file of publicPages) {
  const html = read(file);
  assert.match(html, /<main\b/i, `${file} must have a main landmark.`);
  assert.match(html, /<h1\b/i, `${file} must have a page heading.`);
}
for (const file of pages.filter((page) => page !== "legal.html")) {
  assert.match(read(file), new RegExp("i18n-boot\\.js\\?v=" + "uxjourney03-1"), `${file} must load the fresh shared locale flow.`);
}

const mediaChangeHandlers = [];
const mobileMedia = {
  matches: true,
  addEventListener(type, handler) { if (type === "change") mediaChangeHandlers.push(handler); },
};
const buttonHandlers = new Map();
const buttonAttributes = new Map([["aria-controls", "mock-menu"], ["aria-expanded", "false"]]);
let restoredFocus = 0;
let firstLinkFocus = 0;
const mockToggle = {
  hidden: false,
  addEventListener(type, handler) { buttonHandlers.set(type, handler); },
  getAttribute(name) { return buttonAttributes.get(name) ?? null; },
  setAttribute(name, value) { buttonAttributes.set(name, value); },
  focus() { restoredFocus++; },
};
const firstMenuLink = { focus() { firstLinkFocus++; } };
const mockPanel = {
  hidden: false,
  contains() { return false; },
  querySelector(selector) { assert.equal(selector, "a[href]"); return firstMenuLink; },
};
let documentKeydown;
const mockDocument = {
  querySelector() { return null; },
  querySelectorAll(selector) { assert.equal(selector, "[data-mobile-nav-toggle]"); return [mockToggle]; },
  getElementById(id) { assert.equal(id, "mock-menu"); return mockPanel; },
  addEventListener(type, handler) { if (type === "keydown") documentKeydown = handler; },
};
vm.runInNewContext(read("app-ui/mobile-nav.mjs"), {
  window: { matchMedia: () => mobileMedia },
  document: mockDocument,
});
assert.equal(mockToggle.hidden, false);
assert.equal(mockPanel.hidden, true, "Phone navigation starts collapsed.");
assert.equal(buttonAttributes.get("aria-expanded"), "false");
buttonHandlers.get("click")();
assert.equal(mockPanel.hidden, false, "Activating Menu opens its controlled panel.");
assert.equal(buttonAttributes.get("aria-expanded"), "true");
assert.equal(firstLinkFocus, 1, "Opening Menu moves focus into the first screen destination, ahead of profile links outside the panel.");
let escapePrevented = false;
documentKeydown({ key: "Escape", preventDefault() { escapePrevented = true; } });
assert.equal(escapePrevented, true);
assert.equal(mockPanel.hidden, true, "Escape closes the controlled panel.");
assert.equal(restoredFocus, 1, "Escape returns focus to Menu.");
mobileMedia.matches = false;
mediaChangeHandlers[0]({ matches: false });
assert.equal(mockToggle.hidden, true, "Desktop does not display the mobile menu button.");
assert.equal(mockPanel.hidden, false, "Desktop navigation stays visible.");
mobileMedia.matches = true;
mediaChangeHandlers[0]({ matches: true });
assert.equal(mockToggle.hidden, false);
assert.equal(mockPanel.hidden, true, "Returning to phone width resets navigation to collapsed.");

const resources = new Set();
for (const page of pages) {
  const html = read(page);
  for (const match of html.matchAll(/\b(?:href|src|poster)="([^"]+)"/gi)) {
    const target = localPath(page, match[1]);
    if (!target) continue;
    assert.ok(fs.existsSync(target), `${page} references missing local asset ${match[1]}.`);
    resources.add(target);
  }
}
for (const code of localeCodes) resources.add(path.join(root, "assets", "locales", `${code}.json`));
const pending = [...resources];
for (let index = 0; index < pending.length; index++) {
  const asset = pending[index];
  const extension = path.extname(asset).toLowerCase();
  const source = [".css", ".js", ".mjs"].includes(extension) ? fs.readFileSync(asset, "utf8") : "";
  const dependencies = [];
  if ([".js", ".mjs"].includes(extension)) {
    const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    for (const match of code.matchAll(/\bimport\s+(?:[^"'()]*?\s+from\s+)?["']([^"']+)["']|\bexport\s+[^"'()]*?\s+from\s+["']([^"']+)["']|\bimport\(\s*["']([^"']+)["']\s*\)/g)) {
      dependencies.push(match[1] || match[2] || match[3]);
    }
  }
  if (extension === ".css") {
    const css = source.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of css.matchAll(/url\(\s*["']?([^"')]+)["']?\s*\)/gi)) dependencies.push(match[1].trim());
  }
  for (const dependency of dependencies) {
    const target = localPath(path.relative(root, asset), dependency);
    if (!target) continue;
    assert.ok(fs.existsSync(target), `${path.relative(root, asset)} imports missing local resource ${dependency}.`);
    if (!resources.has(target)) {
      resources.add(target);
      pending.push(target);
    }
  }
}
let assetBytes = 0;
let largestScript = 0;
for (const asset of resources) {
  const size = fs.statSync(asset).size;
  assetBytes += size;
  if (/\.(?:m?js)$/i.test(asset)) largestScript = Math.max(largestScript, size);
}
assert.ok(assetBytes < 12 * 1024 * 1024, `Static local resource graph is unexpectedly large: ${assetBytes} bytes.`);
assert.ok(largestScript < 512 * 1024, `A local JavaScript resource exceeds the static size budget: ${largestScript} bytes.`);

console.log(`PASS: ${publicPages.length + appScreens.length + guidePages.length} pages (${appScreens.length} app screens, ${guidePages.length} guides), ${localeCodes.length} locales with ${sourceKeys.length} matching keys, locale-link and menu regressions, all checked local references; ${resources.size} unique local resources in the static graph (${assetBytes} bytes), largest script ${largestScript} bytes.`);

// Modified by: OpenAI-Codex
// Modified by: OpenAI-Codex_Website03Routes
// Modified by: OpenAI-Codex_Website01

assert.match(home, /href="installed-files\.html">Installed file details<\/a>/, "Release information links to the installation records.");
assert.match(home, /href="#status">Read the project status<\/a>/, "The overview links to current status.");
for (const id of ["01-tour", "02-website", "03-trailer", "04-tutorial"]) {
  assert.ok(home.includes("?film=" + id + "#films"), "The overview links to " + id + ".");
}
assert.match(systemCss, /max-width:\s*1279px/, "Compact navigation protects the 1180px layout.");
assert.match(read("app-ui/home.css"), /\.home-brand\s*>\s*span\s*\{[^}]*white-space:\s*nowrap/, "The brand stays on one line.");
// Modified by: OpenAI-Codex_UXWeb

// Resource and download URLs must remain byte-for-byte authored.
for (const resource of [
  "docs/sbom.cdx.json", "../releases.atom", "data/latest-release.json?version=1#data",
  "assets/captions/en.vtt", "docs/guide.md", "files/package.zip", "assets/help.html"
]) {
  assert.equal(localizedInternalHref(resource, { base: localeBase, root: localeRoot, locale: "ar" }), null,
    "Non-page resource must not be localized: " + resource);
}
assert.equal(localizedInternalHref("../", { base: localeBase, root: localeRoot, locale: "ar" }),
  "/ShadowPlayer/?lang=ar", "The site root retains the selected language.");
assert.ok(i18n.includes('if (!anchor || anchor.hasAttribute("download")) return;'),
  "Click and auxiliary navigation preserve download links.");
assert.ok(i18n.includes('if (anchor.hasAttribute("download")) return;'),
  "Bulk locale changes preserve download links.");
assert.match(i18n, /locale-navigation\.mjs\?v=ux47-1/, "The locale helper uses the current cache revision.");
assert.match(read("assets/i18n-boot.js"), /i18n\.js\?v=uxjourney03-1&rev=snapshot110"/, "The bootstrap loads the current locale module.");
assert.match(read("assets/i18n-boot.js"), /import\("\.\/route-demo\.js\?v=uxjourney03-1"\)/, "The homepage route demo uses the current cache revision.");
assert.match(read("assets/legal.js"), /i18n\.js\?v=uxjourney03-1/, "Legal pages use the same locale revision.");
assert.match(read("legal.html"), /legal\.js\?v=uxfix04-1/, "Legal pages load the current bootstrap.");
for (const page of pages) {
  for (const code of localeCodes) {
    const href = localizedInternalHref(page + "?view=1#section", { base: localeRoot, root: localeRoot, locale: code });
    assert.ok(href, "Published page must be localizable: " + page);
    const url = new URL(href, localeRoot);
    assert.equal(url.pathname, new URL(page, localeRoot).pathname);
    assert.equal(url.searchParams.get("view"), "1");
    assert.equal(url.searchParams.get("lang"), code === "en" ? null : code);
    assert.equal(url.hash, "#section");
  }
}
// Modified by: OpenAI-Codex_WebDelivery

// Verify scoped status copy and its locale/cache chain.
for (const page of ["index.html", "guide.html", "usage-guide.html", "installed-files.html"]) {
  assert.ok(read(page).includes("i18n-boot.js?v=" + "uxjourney03-1"), page + " loads the current locale bootstrap.");
}
for (const page of ["guide.html", "installed-files.html"]) {
  const html = read(page);
  assert.ok(html.includes("https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0"), "Official fixed release link.");
  assert.ok(html.includes("ShadowPlayer_1.0.0_x64_en-US.msi"), "Original MSI is identified.");
}
assert.match(read("assets/i18n.js"), /\.json\?v=snapshot110-1/, "Locale files use the current revision.");
for (const catalog of catalogs) {
  for (const key of [
    "Snapshot v1.0.1 is an unsigned Windows x64 test build for preparing and reopening synthetic learning files. It is not a complete game-playing application.",
    "OpenRouter received a limited synthetic numerical check in v1.0.0. This does not verify other providers or general model behavior.",
    "Linux is a current target. Check the published download list for verified availability. Real devices, games and broad model compatibility remain unverified.",
    "Do not delete the Windows Installer cache. The original MSI may help, but it does not guarantee the upgrade will succeed."
  ]) assert.ok(catalog.messages[key], catalog.locale + " is missing scoped status copy.");
}
for (const page of ["index.html", "guide.html"]) {
  const bootstrap = read(page).match(/<script\b[^>]*\bsrc="(assets\/i18n-boot\.js\?[^"]+)"/i);
  assert.ok(bootstrap, page + " loads the locale bootstrap.");
  assert.equal(bootstrap[1], "assets/i18n-boot.js?v=uxjourney03-1&amp;rev=snapshot110", page + " uses the current locale revision.");
}
// The status paragraphs are translated independently, using their actual HTML text as keys.
const statusSection = read("index.html").match(/<section\b[^>]*\bid="status"[^>]*>([\s\S]*?)<\/section>/i);
assert.ok(statusSection, "The homepage exposes the status section.");
const statusParagraphs = [...statusSection[1].matchAll(/<p\b[^>]*>([^<]+)<\/p>/gi)].map((match) => match[1].trim());
const capturePositions = statusParagraphs.flatMap((text, index) => text.startsWith("Screen capture and input registration") ? [index] : []);
assert.equal(capturePositions.length, 1, "The status section has one capture and input paragraph.");
const statusCopy = statusParagraphs.slice(capturePositions[0], capturePositions[0] + 2);
assert.equal(statusCopy.length, 2, "The capture paragraph is followed by the verification limits.");
assert.match(statusCopy[1], /^Real input, games, devices and broad AI behavior/, "The next status paragraph describes verification limits.");
const guideModel = read("guide.html").match(/<article\b[^>]*\bid="model-connections"[^>]*>([\s\S]*?)<\/article>/i);
assert.ok(guideModel, "The guide exposes the model connections topic.");
const guideCopy = [...guideModel[1].matchAll(/<p\b[^>]*>([^<]+)<\/p>/gi)]
  .map((match) => match[1].trim()).filter((text) => text.startsWith("Text is the default request mode;"));
assert.deepEqual(guideCopy, ["Text is the default request mode; image-based vision requires an explicit opt-in. Each request needs confirmation."],
  "The guide contains the independent request-mode paragraph.");
for (const key of [...statusCopy, ...guideCopy]) {
  assert.equal(catalogs[0].messages[key], key, "The English catalog contains the exact status paragraph.");
  for (const catalog of catalogs) {
    const translation = catalog.messages[key];
    assert.ok(typeof translation === "string" && translation.trim(), catalog.locale + " is missing a status paragraph.");
    if (catalog.locale !== "en") assert.notEqual(translation, key, catalog.locale + " retains an untranslated status paragraph.");
  }
}
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_GuideSync47

// Modified by: OpenAI-Codex_W02

const mobileNavCss = read("app-ui/mobile-nav.css");
assert.match(mobileNavCss, /\.feature-app-menu \.nav-ai-optional\s*\{[^}]*flex-wrap:\s*wrap/s);
assert.match(mobileNavCss, /\.feature-app-menu \.nav-ai-optional \.nav-optional\s*\{[^}]*display:\s*inline-flex/s);
assert.match(mobileNavCss, /\.feature-app-menu \.nav-ai-optional\s*\{\s*grid-column:\s*1 \/ -1;/);
// Modified by: OpenAI-Codex_Optional47
// Modified by: OpenAI-Codex_UXFix02
// Modified by: OpenAI-Codex_UXReady02

const evidenceGuide = read("guide.html");
const evidenceSection = evidenceGuide.match(/<section\b[^>]*id="feature-evidence"[^>]*>[\s\S]*?<\/section>/)?.[0];
assert.ok(evidenceSection, "Feature evidence has a stable anchor.");
assert.ok(evidenceGuide.includes('href="#feature-evidence"'), "The status section links to feature evidence.");
for (const label of ["What each feature does", "Illustration", "Working prototype", "Verified in hosted tests", "Not verified on real devices"]) {
  assert.ok(evidenceSection.includes(label), "Feature evidence includes " + label);
}
assert.ok(evidenceSection.includes("The cited GitHub Actions run 50966585734 at commit 4033c715 covers saving and reopening a synthetic learning file, plus EXE/MSI install, upgrade, removal, and first-screen checks."), "Hosted evidence retains its exact scope.");
assert.ok(evidenceSection.includes("Real gameplay and physical input devices still need testing."), "Real-device limits remain explicit.");
// Modified by: OpenAI-Codex_UXJourney03

for (const file of ["guide.html", "usage-guide.html", "architecture.html", "api-docs.html", "installed-files.html", "legal.html"]) {
  assert.match(read(file), /site\.css\?v=uxfix04-1/, file + " loads the current documentation styles.");
}
for (const file of [...appScreens, "installed-files.html"]) {
  assert.match(read(file), /mobile-nav\.css\?v=uxfix04-1/, file + " loads the current responsive navigation styles.");
}
// OpenAI-Codex_Website03Cache
// OpenAI-Codex_Dev52
// Modified by: OpenAI-Codex_GuideLocale
// Modified by: OpenAI-Codex_DictionaryRev

// Verify the published snapshot descriptions and independently translated copy.
const snapshotCopy = {
  "home": "Download ShadowPlayer Snapshot 1.1.1 for Windows x64 or Linux x86-64. Teach a local model with Signal Catch and review your learning files.",
  "guide": "Choose a ShadowPlayer Snapshot 1.1.1 package for Windows x64 or Linux x86-64, check its SHA-256 and review installation and compatibility limits.",
  "usage": "Use ShadowPlayer Snapshot 1.1.1 on Windows x64 or Linux x86-64 to teach a local model, review learning files and explore the browser demos.",
  "status": "Snapshot 1.1.1 supports local learning on Windows x64 and Linux x86-64. Local and cloud AI connections are coming soon.",
  "coming": "Coming soon",
  "alt": "Local learning is available. Local and cloud AI connections are coming soon.",
  "install": "Choose one unsigned package and verify its SHA-256. Back up your learning files before upgrading. Windows can upgrade recognized installations.",
  "linux": "Linux packages were tested on Ubuntu 24.04 x86-64. On Wayland, capture is limited to eligible XWayland windows.",
  "model": "AI assist is unavailable in Snapshot 1.1.1. The provider details below describe an earlier prototype.",
  "old": "Cancel the upgrade if Windows asks for a missing MSI. Snapshot 1.1.0 cannot upgrade an older version of ShadowPlayer."
};
for (const catalog of catalogs) {
  for (const key of Object.values(snapshotCopy)) {
    assert.ok(typeof catalog.messages[key] === "string" && catalog.messages[key].trim(), catalog.locale + " is missing snapshot copy.");
    if (catalog.locale !== "en") assert.notEqual(catalog.messages[key], key, catalog.locale + " retains English snapshot copy.");
  }
}
for (const [page, key] of [["index.html", "home"], ["guide.html", "guide"], ["usage-guide.html", "usage"]]) {
  const html = read(page);
  const expected = snapshotCopy[key];
  for (const pattern of [/<meta\b[^>]*name="description"[^>]*content="([^"]+)"/i, /<meta\b[^>]*property="og:description"[^>]*content="([^"]+)"/i, /<meta\b[^>]*name="twitter:description"[^>]*content="([^"]+)"/i, /<p\b[^>]*data-seo-summary[^>]*>([^<]+)<\/p>/i]) {
    assert.equal(html.match(pattern)?.[1], expected, page + " has consistent public descriptions.");
  }
  const ld = html.match(/<script\b[^>]*id="shadowplayer-seo"[^>]*>([\s\S]*?)<\/script>/i);
  assert.ok(ld, page + " has structured metadata.");
  assert.equal(JSON.parse(ld[1])["@graph"].find((item) => item["@type"] === "WebPage")?.description, expected);
}
for (const [page, key] of [["index.html", "status"], ["guide.html", "status"], ["usage-guide.html", "status"], ["guide.html", "install"], ["guide.html", "old"], ["guide.html", "model"], ["guide.html", "linux"], ["app-ui/index.html", "linux"]]) {
  assert.ok(read(page).includes(snapshotCopy[key]), page + " includes " + key + " copy.");
}
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_Sync111_Web01
