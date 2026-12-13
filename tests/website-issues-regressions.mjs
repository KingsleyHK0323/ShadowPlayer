/* Static regressions for Website task 7 and 8 fixes. Signature: OpenAI-Codex. */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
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

console.log("Website issue regressions passed: " + assertions + " checks; model, locale, Help-route, and static safety coverage only.");
