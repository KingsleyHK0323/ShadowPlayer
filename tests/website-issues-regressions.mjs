/* Static regressions for Website task 7 and 8 fixes. Signature: OpenAI-Codex. */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import {
  batchDeleteItems,
  batchMoveItems,
  createItem,
  createWorkspace,
  filterWorkspaceItems,
  getItem,
  loadBuiltInLearningPackage,
  restoreItem,
  snapshotWorkspace,
  setDraft,
  openFile,
  closeTab,
  resolveDirtyTabs,
  saveTab,
  validateText,
  softDeleteItem,
  verifyWorkspaceIntegrity,
  workspaceStatistics,
} from "../app-ui/learning-data-model.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relativePath) => fs.readFileSync(path.join(root, relativePath), "utf8");
const featureIds = [
  "nav-observe", "nav-teach", "nav-imitate", "nav-ai", "nav-data",
  "keyboard-safety", "mode-manual", "mode-teach", "mode-imitate", "mode-visual-rule",
  "scope-select", "record-demonstration", "scope-boundaries", "imitation-preview",
  "configure-ai", "export-learning-package", "load-learning-package",
];
const appRoutes = [
  ["index.html", "home-main"],
  ["monitor.html", "activity-title"],
  ["teach.html", "screen-main"],
  ["imitate.html", "screen-main"],
  ["ai-assist.html", "screen-main"],
  ["learning-data.html", "screen-main"],
];
const localeIds = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
let assertions = 0;
function check(condition, message) {
  assertions += 1;
  assert.ok(condition, message);
}

// Type filtering must remain in force when the query matches the root name.
{
  const state = createWorkspace();
  const filtered = filterWorkspaceItems(state, { query: "Signal Catch", type: "jsonl", scope: "all" });
  assert.deepEqual([...filtered.matches], ["file-signal-samples"]);
  check(filtered.included.has("folder-signal-learning"), "filtered file keeps its visible parent");
  check(filtered.included.has("folder-signal-sessions"), "filtered file keeps its visible folder");
  check(!filtered.included.has("file-signal-manifest"), "type filter excludes JSON manifest");
  check(!filtered.included.has("file-signal-log"), "type filter excludes operation log");
}

// A parent and its descendant cannot be included in one batch operation.
{
  const state = createWorkspace();
  const before = snapshotWorkspace(state);
  const deleted = batchDeleteItems(state, ["folder-signal-sessions", "file-signal-samples"], "save");
  assert.equal(deleted.ok, false);
  assert.equal(deleted.reason, "parent-child");
  assert.equal(snapshotWorkspace(state), before);
  const moved = batchMoveItems(state, ["folder-signal-sessions", "file-signal-samples"], "root-signal");
  assert.equal(moved.ok, false);
  assert.equal(moved.reason, "parent-child");
  assert.equal(snapshotWorkspace(state), before);
}

// Root-level names collide case-insensitively and batch movement is atomic.
{
  const state = createWorkspace();
  const created = createItem(state, { rootId: "root-signal", parentId: null, name: "Manifest.json", format: "json" });
  assert.equal(created.ok, true);
  const beforeMove = snapshotWorkspace(state);
  const moved = batchMoveItems(state, ["file-signal-manifest", created.item.id], "root-signal");
  assert.equal(moved.ok, false);
  assert.equal(moved.reason, "conflict");
  assert.equal(snapshotWorkspace(state), beforeMove);
}

// Restoring a parent deletion must not revive an item deleted earlier.
{
  const state = createWorkspace();
  assert.equal(softDeleteItem(state, "file-signal-samples").ok, true);
  assert.equal(softDeleteItem(state, "folder-signal-learning").ok, true);
  assert.equal(restoreItem(state, "folder-signal-learning").ok, true);
  check(!getItem(state, "folder-signal-learning").deleted, "parent folder restored");
  check(!getItem(state, "folder-signal-sessions").deleted, "folder in parent deletion restored");
  check(getItem(state, "file-signal-samples").deleted, "independently deleted child remains in recycle bin");
  assert.equal(restoreItem(state, "file-signal-samples").ok, true);
  check(!getItem(state, "file-signal-samples").deleted, "independent child can be restored separately");
}

// Restoring a folder with a newer same-name child keeps the older recycle entry isolated.
{
  const state = createWorkspace();
  assert.equal(softDeleteItem(state, "file-signal-session").ok, true);
  const replacement = createItem(state, {
    rootId: "root-signal", parentId: "folder-signal-sessions",
    name: "session-01.json", format: "json",
  });
  assert.equal(replacement.ok, true);
  assert.equal(softDeleteItem(state, "folder-signal-sessions").ok, true);
  assert.equal(restoreItem(state, "folder-signal-sessions").ok, true);
  check(getItem(state, "file-signal-session").deleted, "previously deleted session remains isolated");
  check(!getItem(state, replacement.item.id).deleted, "session removed with folder is restored");
  assert.equal(state.items.filter((item) => item.rootId === "root-signal" && item.parentId === "folder-signal-sessions" && item.name === "session-01.json" && !item.deleted).length, 1);
}

// A wrong manifest schema is invalid exactly once; a loaded ZIP contributes samples.json records.
{
  const state = createWorkspace();
  getItem(state, "file-signal-manifest").content = "{\"schema\":\"wrong\"}";
  const integrity = verifyWorkspaceIntegrity(state, "root-signal");
  check(integrity.files.find((item) => item.itemId === "file-signal-manifest").valid === false, "wrong manifest schema is invalid");
  assert.equal(integrity.invalidCount, 2, "wrong manifest plus malformed JSONL line counted once each");
  assert.equal(integrity.checkedCount, 4);

  const loaded = createWorkspace();
  assert.equal(loadBuiltInLearningPackage(loaded, "root-signal").ok, true);
  assert.equal(workspaceStatistics(loaded, "root-signal").sampleRecords, 1);
}

// All 18 catalogs have the complete source keys and preserve interpolation tokens.
{
  const source = JSON.parse(read("assets/locales/en.json")).messages;
  const tokenList = (value) => [...String(value).matchAll(/\{[^{}]+\}/g)].map(([token]) => token).sort().join("|");
  for (const locale of localeIds) {
    const file = "assets/locales/" + locale + ".json";
    const messages = JSON.parse(read(file)).messages;
    assert.deepEqual(Object.keys(messages).sort(), Object.keys(source).sort(), locale + " key parity");
    assert.ok(messages["Folder tree"], locale + " has a translated tree quick-link label");
    for (const key of Object.keys(source)) assert.equal(tokenList(messages[key]), tokenList(source[key]), locale + " placeholder parity: " + key);
  }
  check(source["This action includes the selected folder and these contained sample items:"].endsWith(":"), "third requested source key retains its colon");
}

// Verify the six safe return targets across relative, normalized, and absolute URLs.
{
  const require = createRequire(import.meta.url);
  const api = require(path.join(root, "assets/feature-details.js"));
  assert.deepEqual(api.appReturnRoutes, appRoutes.map(([file]) => file));
  const localeCases = ["en", "zh-Hant", "ar"];
  const hrefCases = [
    "../app-ui/",
    "../app-ui/index.html?lang=fr#old-fragment",
    "https://kingsleyhk0323.github.io/ShadowPlayer/app-ui/monitor.html?lang=ko#old-fragment",
  ];
  for (const [fromFile, anchor] of appRoutes) {
    for (const locale of localeCases) {
      for (const href of hrefCases) {
        const result = api.buildReturnHref(href, {
          baseURI: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html",
          currentHref: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html?lang=zh-Hant",
          from: fromFile + "#" + anchor,
          locale,
        });
        const url = new URL(result);
        assert.equal(url.pathname, "/ShadowPlayer/app-ui/" + fromFile);
        assert.equal(url.hash, "#" + anchor);
        assert.equal(url.searchParams.get("lang"), locale === "en" ? null : locale);
      }
    }
  }
  assert.equal(api.buildReturnHref("https://evil.example/app-ui/index.html", {
    baseURI: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html",
    currentHref: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html",
    from: "monitor.html#main-content",
    locale: "en",
  }), null);
  assert.equal(api.buildReturnHref("../features/nav-data.html", {
    baseURI: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html",
    currentHref: "https://kingsleyhk0323.github.io/ShadowPlayer/features/nav-data.html",
    from: "monitor.html#main-content",
    locale: "en",
  }), null);
  check(api.formatFallbackMessage("Step {step} of {count}: {label}. {message}", { step: 1, count: 3, label: "View", message: "Ready" }) === "Step 1 of 3: View. Ready", "early English fallback interpolates instead of showing raw braces");
}

// The 17 guides expose static, focusable operation details and safe app-return links.
{
  const require = createRequire(import.meta.url);
  const api = require(path.join(root, "assets/feature-details.js"));
  assert.deepEqual(Object.keys(api.operationNotes).sort(), [...featureIds].sort());
  for (const slug of featureIds) {
    const html = read("features/" + slug + ".html");
    check(/<section class="guide-control-details"[^>]*aria-labelledby="control-details"/.test(html), slug + " has a static control-details region");
    check(/<h3 id="control-details" tabindex="-1"/.test(html), slug + " has a keyboard-focusable direct anchor");
    check((html.match(/data-app-return/g) || []).length >= 1, slug + " has an app-return link");
  }
  const dataHtml = read("features/nav-data.html");
  for (const anchor of ["data-drag-drop", "data-batch", "data-statistics", "data-integrity", "data-diff", "data-history", "data-recycle", "data-unsaved", "data-organize"]) {
    check(dataHtml.includes('id="' + anchor + '"'), "Learning data guide has #" + anchor);
  }
}

// Static Help-mode bindings resolve to existing guide files and anchors.
{
  const appFiles = ["index.html", "monitor.html", "teach.html", "imitate.html", "ai-assist.html", "learning-data.html"];
  for (const file of appFiles) {
    const html = read("app-ui/" + file);
    for (const [, slug, anchor] of html.matchAll(/<button\b[^>]*data-help-guide="([^"]+)"[^>]*(?:data-help-anchor="([^"]+)")?[^>]*>/gs)) {
      check(fs.existsSync(path.join(root, "features", slug + ".html")), file + " guide route exists: " + slug);
      if (anchor) check(read("features/" + slug + ".html").includes('id="' + anchor + '"'), file + " anchor exists: " + slug + "#" + anchor);
    }
  }
  const monitor = read("app-ui/monitor.html");
  check(/data-follow-mode="auto"[^>]*data-help-return="activity-title"/.test(monitor), "auto-follow returns to its section heading");
  check(/data-follow-mode="manual"[^>]*data-help-return="activity-title"/.test(monitor), "manual-follow returns to its section heading");
  check(/<h2 id="activity-title"/.test(monitor), "monitor return anchor exists");
  check(!/<button\b[^>]*data-dialog-close[^>]*data-help-guide/.test(monitor), "dialog close controls keep their close behavior");
  const helpSource = read("app-ui/help-mode.mjs");
  check(helpSource.includes("syncDisabledHelpTargets"), "disabled mapped buttons are reachable while Help mode is on");
  check(helpSource.includes("new MutationObserver(syncDisabledHelpTargets)"), "dynamically rendered disabled controls receive Help-mode access");
  const learning = read("app-ui/learning-data.html");
  check(/data-add-root[^>]*data-help-guide="nav-data"[^>]*data-help-anchor="data-statistics"/.test(learning), "Add sample game links to its data guide");
  check(/role="group" aria-label="JSON \/ JSONL editor"/.test(learning), "editor action group uses a localized accessible name");
}

// Regression guards for native disclosure, filtering, external drops, undo ordering, and narrow layouts.
{
  const source = read("app-ui/learning-data.mjs");
  const model = read("app-ui/learning-data-model.mjs");
  const batchAll = source.slice(source.indexOf('document.querySelector("[data-batch-all]")'), source.indexOf('document.querySelector("[data-batch-clear]")'));
  check(batchAll.includes("visibleMatchingIds()"), "Select all uses visible direct matches only");
  check(batchAll.includes("item.kind === \"file\" || emptyFolder"), "Select all excludes populated folders");
  check(source.includes('details.addEventListener("toggle"'), "folder state follows native details toggle");
  check(source.includes("pruneBatchSelection();"), "collapse and filter changes prune invisible selections");
  check(source.includes("callback();\n    pushUndoSnapshot(before);"), "dialog actions commit undo snapshots after successful callbacks");
  const moveFlow = source.slice(source.indexOf("function performBatchMove"), source.indexOf("function beginBatchDelete"));
  check(moveFlow.indexOf("batchMoveItems(previewState") < moveFlow.indexOf("resolveDirtyTabs(state"), "batch move conflict preflight precedes draft resolution");
  check(!source.includes("queueMicrotask"), "history snapshots do not race delegated click handlers");
  check(!source.includes("dataTransfer.files"), "external file drops are never read");
  check(source.includes('document.addEventListener("dragover"') && source.includes('document.addEventListener("drop"'), "external file drag/drop is intercepted");
  check(model.includes("if (!typeMatches || !queryMatches) continue;"), "root-name search cannot bypass file-type filtering");
  const clickHandler = source.slice(source.indexOf('treeHost?.addEventListener("click"'), source.indexOf('treeHost?.addEventListener("change"'));
  check(clickHandler.includes("item?.kind === \"folder\"") && !clickHandler.includes("preventDefault()"), "folder clicks allow native disclosure toggling");
  const landscape = read("app-ui/mobile-nav.css");
  check(landscape.includes(".workspace > .inspector { grid-template-columns: minmax(0, 1fr);"), "short landscape avoids nested inspector columns");
  check(landscape.includes(".app-window .session-actions .sample-view-field { grid-column: 1 / -1; min-inline-size: 0; display: grid;"), "sample-view field spans the full action row at every breakpoint");
  check(landscape.includes(".app-window .session-actions .sample-view-field select { box-sizing: border-box; inline-size: 100%; max-inline-size: 100%; min-inline-size: 0; min-block-size: 44px; }"), "sample-view select remains contained and touch-sized at every breakpoint");
  check(landscape.includes(".app-window [data-scope-toggle] { min-inline-size: 44px; min-block-size: 44px; }"), "coarse-pointer scope control has a 44px target");
  check(landscape.includes(".app-window :is(select, input[type=\"search\"]) { box-sizing: border-box; min-inline-size: 0; max-inline-size: 100%; min-block-size: 44px; }"), "narrow app selectors and search fields have contained 44px targets");
  const dataCss = read("app-ui/learning-data.css");
  check(dataCss.includes(".ld-root-button, body[data-learning-data] .ld-tree-item { width: 100%; min-width: 0; min-height: 44px"), "learning-data tree rows retain the 44px rule");
  check(dataCss.includes(".ld-recycle > summary { min-height: 44px;"), "recycle-bin disclosure reaches 44px");
  check(dataCss.includes(".ld-format-note > summary { min-height: 44px;"), "learning ZIP disclosure reaches 44px");
  check(/\.ld-search-disclosure \{ order: 2; \}[\s\S]*?\.ld-split-workspace \{ order: 4; \}[\s\S]*?\.ld-toolbar \{ order: 6; \}/.test(dataCss), "mobile layout brings search and the tree/editor ahead of the action toolbar");
  check(landscape.includes("body[data-learning-data] .feature-locale-row { flex-direction: row; flex-wrap: wrap; align-items: center; }"), "tree quick link shares the existing mobile locale row");
  check(dataCss.includes(".ld-dialog-impact:not([hidden])"), "folder deletion lists its contained items");
}

// Provider or mode changes invalidate the previous synthetic result.
{
  const nodes = new Map();
  const node = (key) => {
    if (!nodes.has(key)) nodes.set(key, {
      value: key.includes("ai-mode") ? "text" : "OpenAI", textContent: "", disabled: false,
      handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; },
      emit(type) { this.handlers[type]?.(); },
    });
    return nodes.get(key);
  };
  const mode = node('input[name="ai-mode"]:checked');
  const doc = { body: { dataset: { featureScreen: "ai-assist" } },
    querySelector: node, querySelectorAll: () => [mode] };
  runInNewContext(read("app-ui/feature-pages.js"), { document: doc, window: { addEventListener() {} } });
  node("[data-ai-preview]").emit("click");
  assert.equal(node("[data-ai-accept]").disabled, false);
  node("[data-ai-provider]").emit("change");
  assert.equal(node("[data-ai-accept]").disabled, true);
  node("[data-ai-preview]").emit("click");
  mode.value = "vision"; mode.emit("change");
  assert.equal(node("[data-ai-reject]").disabled, true);
}

// A missing English catalog must not disable the picker or the requested locale.
{
  const keys = ["window", "document", "fetch", "localStorage", "NodeFilter", "CustomEvent", "requestAnimationFrame", "URL"];
  const previous = new Map(keys.map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  const element = () => ({
    attributes: {}, children: [], handlers: {}, dataset: {}, firstChild: { nodeValue: "" },
    setAttribute(key, value) { this.attributes[key] = value; },
    getAttribute(key) { return this.attributes[key] ?? null; },
    hasAttribute(key) { return Object.hasOwn(this.attributes, key); },
    append(...children) { this.children.push(...children); },
    addEventListener(type, fn) { this.handlers[type] = fn; },
  });
  const host = element(), body = element(), anchor = element();
  anchor.attributes.href = "guide.html?section=overview#scope";
  const untouched = [
    ["docs/sbom.cdx.json?v=sync45-1#bom", false],
    ["assets/film-captions/01-tour/en.vtt?v=film39-release1", false],
    ["README.md#details", false],
    ["https://example.org/guide.html?lang=fr#external", false],
    ["guide.html?file=1#download", true],
  ].map(([href, download]) => {
    const link = element();
    link.attributes.href = href;
    if (download) link.attributes.download = "";
    return link;
  });
  // Model the published origin while keeping module loading on the local filesystem.
  const NativeURL = globalThis.URL;
  const siteRoot = "https://kingsleyhk0323.github.io/ShadowPlayer/";
  const fileRoot = new NativeURL("../", import.meta.url).href;
  globalThis.URL = class extends NativeURL {
    constructor(input, base) {
      const mapped = typeof base === "string" && base.startsWith(fileRoot)
        ? new NativeURL(base.slice(fileRoot.length), siteRoot).href : base;
      super(input, mapped);
    }
  };
  body.hasAttribute = key => key === "data-locale-flow";
  const text = { nodeValue: "Home", parentElement: { closest: () => null } };
  const main = { querySelector: () => null, querySelectorAll: () => [] };
  const location = { href: new URL("index.html?lang=zh-Hant", siteRoot).href,
    get search() { return new URL(this.href).search; }, hash: "" };
  const events = [], stored = new Map(), requests = [];
  globalThis.window = { location, scrollY: 0, scrollTo() {}, setTimeout, clearTimeout,
    shadowPrivacy: { preferences: true },
    history: { replaceState(_, __, url) { location.href = String(url); } },
    dispatchEvent(event) { events.push(event); } };
  globalThis.document = { body, documentElement: {}, baseURI: location.href, addEventListener() {},
    querySelector(selector) { return selector === "main" ? main : selector.includes("[data-locale-host]") ? host : null; },
    querySelectorAll(selector) { return selector === "a[href]" ? [anchor, ...untouched] : []; },
    createElement: element, createTreeWalker() { let done = false; return { nextNode() { if (done) return null; done = true; return text; } }; } };
  globalThis.NodeFilter = { SHOW_TEXT: 4 };
  globalThis.CustomEvent = class { constructor(type, options) { this.type = type; this.detail = options.detail; } };
  globalThis.requestAnimationFrame = fn => fn();
  globalThis.localStorage = { getItem: key => stored.get(key), setItem: (key, value) => stored.set(key, value) };
  globalThis.fetch = async url => {
    const code = decodeURIComponent(new URL(url).pathname.split("/").at(-1)).replace(".json", "");
    requests.push(code);
    if (code === "en") throw Error("English unavailable");
    return { ok: true, json: async () => ({ locale: code, dir: "ltr", status: "complete", messages: { Home: "繁體中文" } }) };
  };
  try {
    const { fetchLocaleJson, initI18n } = await import("../assets/i18n.js");
    let signal;
    await assert.rejects(fetchLocaleJson("unused", async (_, options) => {
      signal = options.signal;
      return { ok: true, json: () => new Promise(() => {}) };
    }, 5), /timed out/);
    assert.equal(signal.aborted, true);
    assert.deepEqual(await fetchLocaleJson("unused", async () => ({ ok: true, json: async () => ({ locale: "en" }) }), 1000), { locale: "en" });
    const policies = [];
    await initI18n(async code => () => policies.push(code));
    const picker = host.children[0].children[0];
    assert.equal(picker.children.length, 18);
    assert.equal(picker.value, "zh-Hant");
    assert.equal(text.nodeValue, "繁體中文");
    assert.equal(document.documentElement.lang, "zh-Hant");
    assert.equal(new URL(location.href).searchParams.get("lang"), "zh-Hant");
    assert.match(anchor.attributes.href, /lang=zh-Hant/);
    assert.equal(anchor.attributes.href, "/ShadowPlayer/guide.html?section=overview&lang=zh-Hant#scope");
    const originalResources = [
      "docs/sbom.cdx.json?v=sync45-1#bom",
      "assets/film-captions/01-tour/en.vtt?v=film39-release1",
      "README.md#details",
      "https://example.org/guide.html?lang=fr#external",
      "guide.html?file=1#download",
    ];
    assert.deepEqual(untouched.map(link => link.getAttribute("href")), originalResources);
    assert.equal(events.at(-1).detail.locale, "zh-Hant");
    assert.equal(policies.at(-1), "zh-Hant");
    picker.value = "en"; picker.handlers.change();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(text.nodeValue, "Home");
    assert.equal(document.documentElement.lang, "en");
    assert.equal(new URL(location.href).searchParams.has("lang"), false);
    assert.equal(stored.get("shadowplayer-locale"), "en");
    assert.equal(requests.filter(code => code === "en").length, 1);
    assert.equal(anchor.attributes.href, "/ShadowPlayer/guide.html?section=overview#scope");
    assert.deepEqual(untouched.map(link => link.getAttribute("href")), originalResources);
  } finally {
    for (const key of keys) {
      const descriptor = previous.get(key);
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  }
}

// Invalid drafts must remain editable and cannot partially replace saved examples.
{
  const state = createWorkspace();
  const first = openFile(state, "file-signal-samples").tab;
  const second = openFile(state, "file-signal-manifest").tab;
  const original = getItem(state, second.itemId).content;
  setDraft(state, first.id, '{"sample":"valid"}\n');
  setDraft(state, second.id, "{ invalid");
  assert.equal(saveTab(state, second.id), false);
  assert.equal(closeTab(state, second.id, "save").ok, false);
  assert.equal(resolveDirtyTabs(state, [first, second], "save"), false);
  assert.equal(getItem(state, second.itemId).content, original);
  assert.equal(state.tabs.find(tab => tab.id === second.id).draft, "{ invalid");
  assert.equal(resolveDirtyTabs(state, [first, second], "cancel"), false);
  assert.equal(resolveDirtyTabs(state, [first, second], "discard"), true);
}

// Every consent translation names the home panel and keeps Google Fonts separate.
{
  const source = read("assets/privacy.js");
  const literal = source.slice(source.indexOf("const strings = ") + "const strings = ".length, source.indexOf(";\n\n  function readChoice"));
  const strings = runInNewContext("(" + literal + ")");
  const home = { en: "home panel", "zh-Hant": "首頁面板", "zh-Hans": "首页面板", ja: "ホームのパネル",
    ko: "홈 패널", fr: "panneau d’accueil", de: "Startseiten-Panel", es: "panel de inicio",
    "pt-BR": "painel inicial", it: "pannello iniziale", ru: "панель главной страницы",
    pl: "panel strony głównej", tr: "ana sayfa panel", ar: "لوحة الصفحة الرئيسية",
    hi: "होम पैनल", id: "panel beranda", th: "แผงหน้าแรก", vi: "bảng trang chủ" };
  assert.equal(Object.keys(strings).length, 18);
  for (const code of localeIds) {
    assert.ok(strings[code][1].includes(home[code]), code + " consent explanation");
    assert.ok(strings[code][6].toLocaleLowerCase().includes(home[code].toLocaleLowerCase()), code + " preference label");
    assert.match(strings[code][7], /Google/, code + " separate fonts");
  }
  for (const file of ["index.html", "guide.html", "usage-guide.html", "architecture.html", "api-docs.html", "installed-files.html", "legal.html"]) {
    assert.match(read(file), /assets\/privacy\.js\?v=20261215-qa-2/);
  }
}

// A failed save reports the first invalid file and returns to its precise draft.
{
  const state = createWorkspace();
  const valid = openFile(state, "file-signal-manifest").tab;
  const invalid = openFile(state, "file-signal-samples").tab;
  setDraft(state, invalid.id, '{"action":"turn"}\n{ invalid');
  const message = { textContent: "", attributes: {}, setAttribute(key, value) { this.attributes[key] = value; } };
  const ui = { dialog: {} };
  let action, focus, selection, focused = false, scrolled = false, restoreFocus;
  const editor = { isConnected: true, focus() { focused = true; },
    setSelectionRange(start, end) { selection = { start, end }; }, scrollIntoView() { scrolled = true; } };
  const source = read("app-ui/learning-data.mjs");
  const functions = source.slice(source.indexOf("function explainDraftFailure"), source.indexOf("function renderFolderImpact"));
  const context = { state, ui, dialogMessage: message, dialogActions: { querySelector: () => null },
    getItem, validateText, openFile,
    t: (key, params = {}) => key.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? name)),
    addDialogAction: (_, callback) => { action = callback; return { dataset: {} }; },
    closeDialog: options => { restoreFocus = options.restoreFocus; ui.dialog = null; },
    renderAll: options => { focus = options.focusKey; selection = options.selection; },
    requestAnimationFrame: fn => fn(), focusSelector: () => editor, isSmallScreen: () => true };
  runInNewContext(functions + "; explainDraftFailure([valid, invalid]);", { ...context, valid, invalid });
  assert.match(message.textContent, /samples\.jsonl.*JSONL: 1 malformed lines\..*Line 2, column \d+/);
  assert.equal(message.attributes.role, "alert");
  assert.equal(ui.dialog.invalidDraft.tabId, invalid.id);
  action();
  assert.equal(focus, "editor");
  assert.equal(ui.pane, "editor");
  assert.equal(restoreFocus, false);
  assert.equal(focused, true);
  assert.equal(scrolled, true);
  assert.deepEqual(selection, { start: invalid.cursor.start, end: invalid.cursor.end });
  assert.equal(state.activeTabId, invalid.id);
  assert.equal(invalid.cursor.start, 20);
  assert.equal(getItem(state, invalid.itemId).content === invalid.draft, false);
  for (const name of ["performDelete", "performBatchMove", "performBatchDelete", "continueNavigation", "performPackageLoad"]) {
    const start = source.indexOf("function " + name);
    const end = source.indexOf("\nfunction ", start + 1);
    assert.ok(source.slice(start, end < 0 ? undefined : end).includes("explainDraftFailure"), name);
  }
}

console.log("Website issue regressions passed: " + assertions + " checks; model, locale, Help-route, and static safety coverage only.");
// Modified by: OpenAI-Codex_Website03Routes
// Modified by: OpenAI-Codex_Website01
// Modified by: OpenAI-Codex_UXFix02
