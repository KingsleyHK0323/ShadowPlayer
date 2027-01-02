/* Contract checks for the dual preview. Signature: OpenAI-Codex_Website03, OpenAI-Codex_Website01.
 * OpenAI-Codex_main_preview_qa. Isolated handlers and queued dialog events run without a browser, server or network.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import { localizedInternalHref } from "../assets/locale-navigation.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (name) => fs.readFileSync(path.join(root, name), "utf8");
const base = "https://example.invalid/ShadowPlayer/";
const langs = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR",
  "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const keys = ["title", "intro", "release", "design", "releaseInfo", "designInfo", "reset",
  "resetDone", "privacy", "back", "skip", "language", "loading", "frameTitle", "open",
  "close", "failure", "retry", "theme", "light", "dark", "system"];
const context = { window: {} };
vm.runInNewContext(read("app-ui/preview/copy.js"), context, { timeout: 1000 });
const copy = context.window.SPPreviewCopy;
const siteI18n = read("assets/i18n.js");
const catalog = siteI18n.match(/const localeCatalog = \[([\s\S]*?)\n\];/)?.[1];
assert.ok(catalog, "Website locale catalog is available.");
const siteLangs = [...catalog.matchAll(/code:\s*"([^"]+)"/g)].map((match) => match[1]);
assert.deepEqual(siteLangs, langs, "Preview languages follow the website catalog.");
assert.deepEqual(Object.keys(copy).sort(), [...langs].sort());
for (const lang of langs) {
  assert.deepEqual(Object.keys(copy[lang]).sort(), [...keys].sort(), lang);
  for (const key of keys) assert.ok(typeof copy[lang][key] === "string" && copy[lang][key].trim(), lang + ":" + key);
  assert.equal(localizedInternalHref("app-ui/preview/", { base, root: base, locale: lang }),
    "/ShadowPlayer/app-ui/preview/?lang=" + lang);
  assert.equal(localizedInternalHref("app-ui/preview/index.html#design", { base, root: base, locale: lang }),
    "/ShadowPlayer/app-ui/preview/index.html?lang=" + lang + "#design");
}
const sitemap = read("sitemap.xml");
assert.doesNotMatch(sitemap, /<loc>[^<]*\/app-ui\/preview\//i, "Interactive fixtures are not in the sitemap.");
const entry = read("app-ui/preview-entry.js");
assert.match(entry, /SPPreviewCopy/, "Entry labels use the preview translation catalog.");
assert.match(entry, /shadowplayer:localechange/, "Entry follows website language changes.");
assert.match(entry, /event\.detail\.requested/, "Entry uses the requested website locale.");
assert.match(entry, /searchParams\.set\(["']lang["'],\s*locale\)/, "Entry carries the language query.");
for (const file of ["index.html", "app-ui/index.html"]) {
  const html = read(file);
  assert.match(html, /data-preview-entry/, file + " exposes the preview entry.");
  assert.match(html, /preview\/copy\.js/, file + " loads preview translations.");
  assert.match(html, /preview-entry\.js/, file + " loads entry language handling.");
}

const shell = read("app-ui/preview/index.html");
const behavior = read("app-ui/preview/preview.js");
for (const file of ["index.html", "release/index.html", "design/index.html"]) {
  const html = read("app-ui/preview/" + file);
  assert.match(html, /<meta\s+name=["']robots["']\s+content=["']noindex["']/i,
    file + " must opt out of indexing.");
  const policy = html.match(/<meta\b[^>]*http-equiv=["']Content-Security-Policy["'][^>]*content="([^"]+)"/i)?.[1];
  assert.ok(policy, file + " declares a CSP.");
  assert.match(policy, /(?:^|;)\s*default-src\s+'none'(?:\s*;|$)/i);
  assert.match(policy, /(?:^|;)\s*connect-src\s+'none'(?:\s*;|$)/i);
  assert.match(policy, /(?:^|;)\s*script-src\s+'self'(?:\s*;|$)/i);
  assert.match(policy, /(?:^|;)\s*script-src-attr\s+'none'(?:\s*;|$)/i);
}
assert.match(behavior, /document\.documentElement\.dir\s*=\s*lang\s*===\s*["']ar["']\s*\?\s*["']rtl["']\s*:\s*["']ltr["']/);
assert.match(behavior, /URLSearchParams\(location\.search\)\.get\(["']lang["']\)/);
assert.match(behavior, /supportedLanguage\(requested\s*\|\|\s*navigator\.language\)/);
assert.match(behavior, /setAttribute\(["']sandbox["'],\s*["']allow-scripts["']\)/);
assert.doesNotMatch(shell + behavior, /allow-same-origin/i);
assert.ok(shell.indexOf("copy.js") >= 0 && shell.indexOf("copy.js") < shell.indexOf("preview.js"));
for (const token of ["SPPreviewCopy", "SP_PREVIEW_DOCS", "srcdoc", "release", "design"]) {
  assert.ok(behavior.includes(token), "Missing shell contract: " + token);
}
assert.doesNotMatch(behavior, /\b(?:localStorage|sessionStorage|fetch|postMessage)\b/);
for (const mode of ["release", "design"]) {
  const dir = "app-ui/preview/" + mode + "/";
  const html = read(dir + "index.html");
  assert.match(html, /Content-Security-Policy/i, mode);
  assert.match(html, /default-src\s+'none'/i, mode);
  assert.doesNotMatch(html, /\son\w+\s*=|type=["']module["']|type=["']file["']/i, mode);
  for (const match of html.matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["']/gi)) {
    assert.match(match[1], /^(?:\.\/)?[\w-]+\.js$/, mode + " script must be local");
    const js = read(dir + match[1].replace(/^\.\//, ""));
    const ready = /(?:window\.)?parent\.postMessage\(\s*["']sp-preview:ready:(release|design)["']\s*,\s*["']\*["']\s*\)/g;
    const notices = [...js.matchAll(ready)];
    for (const notice of notices) {
      assert.equal(notice[1], mode);
      assert.equal(path.basename(match[1]), mode === "release" ? "release.js" : "shell.js");
    }
    const restricted = js.replace(ready, "").replace(/(?:window\.)?parent\s*!==?\s*window/g, "");
    assert.doesNotMatch(restricted, /\b(?:fetch|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|postMessage|showOpenFilePicker|showSaveFilePicker)\b/, mode);
    assert.doesNotMatch(restricted, /\b(?:parent|top|opener)\s*\./, mode);
    assert.doesNotMatch(restricted, /addEventListener\(\s*["']message["']|\.onmessage\s*=/, mode + " must not accept parent commands");
    if (path.basename(match[1]) === (mode === "release" ? "release.js" : "shell.js")) {
      assert.equal(notices.length, 1, mode + " sends one fixed readiness notice");
      assert.match(js, /(?:window\.)?parent\s*!==?\s*window/, mode + " must not notify at top level");
    }
    assert.doesNotMatch(js, /\b(?:eval|Function)\s*\(/, mode);
  }
  for (const match of html.matchAll(/<link\b[^>]*\bhref=["']([^"']+)["']/gi)) {
    assert.match(match[1], /^(?:\.\/)?[\w-]+\.css$/, mode + " stylesheet must be local");
    assert.doesNotMatch(read(dir + match[1].replace(/^\.\//, "")), /@import|url\(\s*["']?https?:/i);
  }
  assert.match(html, /<button\b/i, mode + " should expose keyboard-operable controls");
  assert.match(html, mode === "release" ? /1\.1\.1/ : /V3\.3/, mode + " version label");
  assert.match(html, /lang=["']zh-Hant-HK["']/i, mode + " declares the example language");
}
assert.match(behavior, /replaceChildren\(next\)/, "Switch and reset replace the isolated frame");
assert.match(behavior, /event\.source\s*!==?\s*frame\.contentWindow|event\.source\s*===?\s*frame\.contentWindow/,
  "Readiness must come from the current frame");
assert.match(behavior, /event\.origin\s*!==?\s*["']null["']|event\.origin\s*===?\s*["']null["']/,
  "Readiness must come from the opaque sandbox origin");
assert.match(behavior, /sp-preview:ready:/, "Readiness uses the fixed version notice");
assert.match(behavior, /pending/, "Readiness is accepted only while pending");
assert.match(behavior, /event\.data\s*!==\s*expected/, "Reject nonmatching readiness data");
assert.match(behavior, /["']sp-preview:ready:design["']/, "Design has a fixed notice");
assert.match(behavior, /["']sp-preview:ready:release["']/, "Release has a fixed notice");
assert.match(behavior, /addEventListener\(["']click["'],\s*\(\)\s*=>\s*\{\s*loadFrame\(\)/,
  "Reset recreates the current frame");
for (const state of ["normal", "loading", "empty", "error"]) {
  assert.ok(behavior.includes('"' + state + '"'), "Missing container state: " + state);
}
// A sandbox without allow-forms cannot rely on native submission to dispatch submit.
// Check source structure only; actual pointer/keyboard behavior requires browser acceptance.
for (const file of ["index.html", "release/index.html", "design/index.html"]) {
  const policy = read("app-ui/preview/" + file)
    .match(/<meta\b[^>]*http-equiv=["']Content-Security-Policy["'][^>]*content="([^"]+)"/i)?.[1];
  assert.match(policy || "", /(?:^|;)\s*form-action\s+'none'(?:\s*;|$)/i,
    file + " must prohibit form navigation");
}
const formSources = Object.fromEntries(["shell", "player", "studio"].map(name =>
  [name, read("app-ui/preview/design/" + name + ".js")]));
const formText = Object.values(formSources).join("\n");
for (const name of ["shell", "player"]) {
  const forms = [...formSources[name].matchAll(/<form\b[\s\S]*?<\/form>/gi)]
    .map(match => match[0]).filter(form => new RegExp("data-" + name + "-form=").test(form));
  assert.equal(forms.length, name === "shell" ? 2 : 8, name + " confirmation template count");
  const flowNames = name === "shell" ? ["checkpoint-save", "checkpoint-restore"] :
    ["source", "cover", "organize", "create", "scope", "observe", "task-start", "authorize", "hardware"];
  for (const flow of flowNames) {
    assert.ok(forms.some(form => form.includes('"' + flow + '"') || form.includes("'" + flow + "'")),
      name + " confirmation template missing: " + flow);
  }
  for (const form of forms) {
    assert.doesNotMatch(form, /type=["']submit["']/i, name + " cannot depend on native submission");
    const confirm = form.match(/<button\b[^>]*\bdata-preview-confirm\b[^>]*>/i)?.[0];
    assert.ok(confirm, name + " needs a scripted confirmation button");
    assert.match(confirm, /type=["']button["']/i, name + " confirmation is non-submitting");
    for (const button of form.matchAll(/<button\b[^>]*>/gi)) {
      assert.match(button[0], /type=["']button["']/i, name + " form buttons must not submit");
    }
  }
}
assert.doesNotMatch(formText, /\b(?:requestSubmit|submit)\s*\(/,
  "Preview actions must not invoke native form submission");
assert.match(formText, /data-preview-confirm/, "Scripted confirmation is wired");
assert.match(formText, /addEventListener\(["']click["']/, "Confirmation supports pointer activation");
assert.match(formText, /addEventListener\(["']keydown["']/, "Confirmation supports keyboard activation");
assert.match(formText, /["']Enter["']/, "Enter is handled without native submission");
assert.match(formText, /(?:reportValidity|checkValidity)\s*\(/, "Required fields are validated");
// Keep the dispatcher allowlist aligned with every supported confirmation flow.
for (const [kind, names] of [
  ["shell", ["checkpoint-save", "checkpoint-restore"]],
  ["player", ["source", "cover", "organize", "create", "scope", "observe", "task-start", "authorize", "hardware"]]
]) {
  const list = formSources.shell.match(new RegExp("const\\s+" + kind + "Forms\\s*=\\s*new Set\\(\\[([^\\]]*)\\]\\)"))?.[1];
  assert.ok(list, kind + " confirmation allowlist exists");
  const allowed = [...list.matchAll(/["']([^"']+)["']/g)].map(match => match[1]);
  for (const name of names) assert.ok(allowed.includes(name), "Missing confirmation flow: " + name);
}
assert.match(formSources.shell, /previewContexts[\s\S]*?reportValidity\(\)[\s\S]*?dispatchEvent\(new CustomEvent\(["']preview-confirm["']/,
  "Validate the current context and required fields before dispatching confirmation");
for (const name of ["shell", "player"]) {
  assert.match(formSources[name], /addEventListener\(["']preview-confirm["']/,
    name + " handles the scripted confirmation");
}

assert.match(formSources.studio, /invalidateLocalContext/, "Studio retains context invalidation");
const studioConfirm = formSources.studio.match(
  /document\.addEventListener\(["']preview-confirm["'],\s*e\s*=>\s*\{([\s\S]*?)\}\s*,\s*true\s*\)/)?.[1];
assert.ok(studioConfirm, "Studio uses a capturing confirmation listener");
assert.match(studioConfirm,
  /e\.target\.dataset\.playerForm===["']scope["']\s*\|\|\s*e\.target\.dataset\.playerForm===["']source["']\s*\)\s*invalidateLocalContext\(\)/,
  "The same capture listener invalidates both scope and source changes");

const release = read("app-ui/preview/release/release.js");
const design = read("app-ui/preview/design/shell.js");
assert.match(release, /停止/);
assert.match(release, /授權/);
assert.match(release, /480c014071d300a2af8c08b9b39ba3de62262803/);
assert.match(release, /7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd/);
for (const action of ["continue", "cancel-notice", "teach", "train", "imitate", "review-source",
  "deny", "frame", "live", "load", "recover-package", "confirm-load", "confirm-export", "revoke"]) {
  assert.ok(release.includes('"' + action + '"'), "Missing release example: " + action);
}
for (const action of ["emergency", "unlock", "takeover", "return", "stop"]) {
  assert.ok(design.includes('"' + action + '"'), "Missing design example: " + action);
}
assert.match(release, /function fresh\(/, "Release state has a reset initializer");
assert.match(release, /s\s*=\s*fresh\(/, "Release reset replaces its state");
assert.match(design, /const s\s*=\s*\{/, "Design maintains its own state");
assert.match(design, /緊急停止/);
assert.match(design, /玩家已接管/);
// The three supplements register independently and load after the shared views.
const designDir = "app-ui/preview/design/";
const designHtml = read(designDir + "index.html");
let previousScript = designHtml.indexOf('src="studio.js"');
assert.ok(previousScript >= 0, "Studio loads before supplements");
for (const name of ["lessons", "options", "safety"]) {
  const position = designHtml.indexOf('src="' + name + '.js"');
  assert.ok(position > previousScript, name + " must follow the preceding script");
  previousScript = position;
  const source = read(designDir + name + ".js");
  assert.match(source, new RegExp("supplements\\." + name + "\\s*=\\s*\\{\\s*entry\\s*,\\s*halt\\s*\\}"),
    name + " registers its entry and halt hooks");
  assert.match(source, /\(\s*\(\s*\)\s*=>\s*\{/, name + " is isolated in an IIFE");
}
assert.match(design, /Object\.values\(supplements\).*?\.entry\(s\.page\)/s,
  "Supplement entries are rendered with the current page");
assert.match(design, /module\.halt\?\.\(\)/, "Global stop calls each supplement");
assert.match(design, /\["lessons","options","safety"\]\.every/, "Readiness requires all supplements");
const safety = read(designDir + "safety.js");
for (const page of ["settings", "monitor", "ai"]) {
  assert.match(safety, new RegExp("\\b" + page + ":\\["), "Safety entry for " + page);
}
for (const label of ["全域", "遊戲", "功能", "擴充", "單次", "手動遮罩", "清除示例活動",
  "自願 App 鎖", "緊急停止", "按住說話", "喚醒詞", "持續辨識", "未知", "無麥克風",
  "自動", "視窗", "螢幕", "區域", "多區域", "未實測", "模擬目標變更", "模擬失焦",
  "模擬未回應", "比較同條件排行", "模擬下載", "雲端", "備援"]) {
  assert.ok(safety.includes(label), "Missing safety example: " + label);
}
assert.match(safety, /sp\.gameKey\(\).*?sp\.sourceKey\?\.\(\)/s, "Examples bind to game and source");
// Check the current cloud callback as a unit. A permission granted to an older
// epoch, source context or role configuration must never consume the budget.
const cloudStart = safety.indexOf("function runCloud(");
const cloudEnd = safety.indexOf("function handleScenario(", cloudStart);
assert.ok(cloudStart >= 0 && cloudEnd > cloudStart, "Cloud example is available");
const cloud = safety.slice(cloudStart, cloudEnd);
assert.match(cloud, /token=epoch,\s*key=context\(\)/, "Capture the epoch and context");
assert.match(cloud, /signature=roleIndex===null\?["']{2}:JSON\.stringify\(roles\[roleIndex\]\)/,
  "Capture the role configuration");
assert.match(cloud, /same=\(\)=>token===epoch&&key===context\(\)&&\s*\(roleIndex===null\|\|signature===JSON\.stringify\(roles\[roleIndex\]\)\)/,
  "Recheck epoch, context and role configuration");
assert.match(cloud, /allowed=\(\)=>!locked&&s\.phase!==["']emergency["']&&sp\.isSourceReady\?\.\(\)&&\s*!networkBlocked\(\)&&p\.cloud&&sp\.permissionDecision\?\.\(["']cloud["']\)===["']ask["']&&\(!budgetEnabled\|\|spent\+2<=budget\)/,
  "Recheck current permission, privacy and budget limits");
assert.match(cloud, /sp\.requestPermission\(["']cloud["'],\(\)=>\{\s*if\(!same\(\)\|\|!allowed\(\)\)return;\s*spent\+=2;/,
  "Reject stale or disallowed callbacks before spending");
assert.match(safety, /sp\.revokeSourceOnEmergency\?\.\(\)/, "Target events invalidate source confirmation");
assert.match(safety, /sp\.control\("emergency"\)/, "Player takeover can still be stopped");
assert.match(safety, /spent\+2>budget/, "Cloud examples enforce the simulated budget");
// Locking and focus-loss examples use the shared stop controller and revoke the source.
assert.match(safety, /function stopForSafety\(\)[\s\S]*?sp\.control\("stop"\)[\s\S]*?sp\.revokeSourceOnEmergency\?\.\(\)/,
  "Safety stop revokes the source after stopping shared work");
assert.match(safety, /if\(s\.phase==="taken"\)sp\.control\("emergency"\)[\s\S]*?s\.phase!=="emergency"/,
  "Safety stop preserves an existing emergency");
assert.doesNotMatch(safety, /sp\.control\("unlock"\)/, "App unlock cannot clear emergency");
assert.match(safety, /if\(a==="lock"\)\s*\{stopForSafety\(\);locked=true;/,
  "Lock stops shared work before entering the locked state");
assert.match(safety, /closeButton\.hidden=true;closeButton\.disabled=true/,
  "The locked dialog cannot be dismissed with its close button");
assert.match(safety, /dialogTitle[\s\S]*?\.focus\(\)/, "Event dialogs restore keyboard focus");
// These source checks cover example labels and isolation structure only.
// Exercise success, failure, recovery, reset and mode changes in a separate
// authorized acceptance session after integration.
// Exercise the actual data-center handlers with an in-memory document and permission queue.
// This fixture does not establish browser, sandbox or platform acceptance.
{
  const listeners = new Map();
  const dialog = {open: false, addEventListener() {}};
  let anchor = null, dialogVersion = 0;
  const body = {contains: node => node === anchor};
  const document = {
    head: {appendChild() {}},
    createElement: () => ({}),
    getElementById: id => id === "dialog" ? dialog : id === "dialogBody" ? body : null,
    querySelector: () => anchor,
    addEventListener(name, fn) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(fn);
    }
  };
  const state = {phase: "stopped", game: "暮嶺遠征", prefs: {syncDirections: {lan: "雙向"}}};
  const permissions = [];
  const sp = {
    state, views: {}, supplements: {}, esc: String, gameKey: () => "game-1", getGamePref: () => false,
    permissionDecision: () => "ask", render() {}, toast() {},
    requestPermission: (action, callback) => permissions.push({action, callback}),
    dialog(_title, html) {
      dialogVersion++;
      if (anchor) anchor.isConnected = false;
      anchor = html.includes('data-file="both"') ? {isConnected: true} : null;
      dialog.open = true;
    },
    close() {
      dialog.open = false;
      if (anchor) anchor.isConnected = false;
    }
  };
  vm.runInNewContext(read("app-ui/preview/design/data.js"), {
    window: {SP: sp}, document
  }, {timeout: 1000});
  const emit = (name, event) => (listeners.get(name) || []).forEach(fn => fn(event));
  const click = (action, id = "") => {
    const button = {dataset: {file: action, fileId: String(id)}};
    // A decision must belong to the current dialog.
    if (["local", "remote", "both"].includes(action) && anchor) {
      Object.assign(anchor, button);
      emit("click", {target: {closest: () => anchor}});
    } else emit("click", {target: {closest: () => button}});
  };
  const usage = () => Number(sp.views.data().match(/<strong>(\d+) MB<\/strong>/)?.[1]);
  assert.equal(usage(), 1398);
  emit("change", {target: {dataset: {filePackage: "route"}, value: "lan"}});
  click("syncRun");
  assert.equal(permissions.length, 1);
  assert.equal(permissions[0].action, "sync");
  click("syncRun");
  assert.equal(permissions.length, 2);
  const delayed = permissions.pop();
  assert.equal(delayed.action, "sync");
  state.phase = "emergency";
  sp.supplements.dataGuard.halt();
  sp.close();
  const stoppedDialogVersion = dialogVersion;
  permissions.shift().callback();
  click("syncRun");
  assert.equal(permissions.length, 0, "Stopped sync must not request permission");
  click("both", 8);
  assert.equal(usage(), 1398, "Stopped callbacks and decisions cannot add copies");
  state.phase = "stopped";
  delayed.callback();
  assert.equal(dialog.open, false, "A delayed callback cannot reopen a dialog");
  assert.equal(dialogVersion, stoppedDialogVersion, "No dialog content was replaced");
  assert.equal(usage(), 1398, "A delayed callback cannot revive after unlock");
  click("both", 8);
  assert.equal(usage(), 1398, "Unlock cannot revive an old decision");
  click("syncRun");
  assert.equal(permissions.length, 1, "Unlock requires a fresh permission");
  permissions.shift().callback();
  assert.equal(dialog.open, true);
  state.phase = "emergency";
  sp.supplements.dataGuard.halt();
  click("both", 8);
  assert.equal(usage(), 1398, "Stop invalidates an already open conflict");
  state.phase = "stopped";
  click("syncRun");
  assert.equal(permissions.length, 1);
  permissions.shift().callback();
  click("both", 8);
  assert.equal(usage(), 1401, "Fresh authorization and decision may retain both copies");
  click("both", 8);
  assert.equal(usage(), 1401, "A consumed decision cannot be replayed");
}

// Load the actual controllers in page order. Only DOM plumbing is simulated.
// Capture listeners must run before bubble listeners even when registered later.
function designFixture() {
  const nodes = new Map(), listeners = new Map();
  class Element {
    constructor(dataset = {}) {
      this.dataset = dataset;
      this.classList = {toggle() {}};
      this.style = {setProperty() {}};
    }
    closest(selector) {
      const d = this.dataset;
      if (selector === "[data-safety]" && d.safety) return this;
      if (selector === "[data-studio]" && d.studio) return this;
      if (selector === "[data-pref-action]" && d.prefAction) return this;
      if (selector === "[data-sp]" && d.sp) return this;
      if (selector === '[data-sp^="player-"]' && d.sp?.startsWith("player-")) return this;
      if (selector === '[data-sp="emergency"]' && d.sp === "emergency") return this;
      return null;
    }
    matches() { return false; }
    hasAttribute() { return false; }
    setAttribute() {}
    addEventListener() {}
    querySelectorAll() { return []; }
    contains() { return false; }
    focus() {}
    showModal() { this.open = true; }
    close() { this.open = false; }
  }
  // The shared form guard checks every change, including selects outside forms.
  class HTMLFormElement extends Element {}
  class HTMLInputElement extends Element {}
  class HTMLSelectElement extends Element {}
  // Source confirmations read the in-memory draft, without any file inputs.
  class FormData {
    constructor(form) {
      assert.ok(form instanceof HTMLFormElement);
      assert.equal(form.dataset.playerForm, "source");
    }
  }
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  }
  const document = {
    documentElement: node("html"), head: {appendChild() {}}, activeElement: null,
    getElementById: node, querySelector: node, querySelectorAll: () => [], createElement: () => new Element(),
    addEventListener(name, fn, capture = false) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push({fn, capture});
    }
  };
  const window = {matchMedia: () => ({matches: false})};
  const sandbox = vm.createContext({
    document, window, Element, HTMLFormElement, HTMLInputElement, HTMLSelectElement, FormData, URL,
    location: {href: "about:srcdoc"},
    clearTimeout() {}, setTimeout() {}
  });
  for (const name of ["shell", "player", "settings", "studio", "options", "safety"]) {
    vm.runInContext(read(designDir + name + ".js"), sandbox, {timeout: 1000, filename: name + ".js"});
  }
  const sp = window.SP;
  sp.go("learn");
  function emit(name, dataset, properties = {}) {
    const event = {
      target: new Element(dataset), ...properties,
      preventDefault() { this.defaultPrevented = true; },
      stopImmediatePropagation() { this.stopped = true; }
    };
    for (const capture of [true, false]) {
      for (const listener of listeners.get(name) || []) {
        if (listener.capture === capture) listener.fn(event);
        if (event.stopped) return;
      }
    }
  }
  const click = action => emit("click", {sp: action});
  const safetyClick = safety => emit("click", {safety});
  const studioClick = (studio, studioKey = "") => emit("click", {studio, studioKey});
  const pref = (prefAction, prefKey) => emit("click", {prefAction, prefKey});
  const change = (dataset, value) => emit("change", dataset, {target: Object.assign(new HTMLSelectElement(dataset), {value})});
  const sourceInput = (gsField, value) => emit("input", {}, {target: Object.assign(new HTMLInputElement({gsField}), {value})});
  function addFromManager(expectedId) {
    const button = node("dialogBody").innerHTML.match(/<button\b[^>]*data-sp="player-add"[^>]*>/)?.[0];
    const sourceGame = button?.match(/data-source-game="([^"]+)"/)?.[1];
    assert.equal(sourceGame, expectedId);
    emit("click", {sp: "player-add", sourceGame});
  }
  function confirmSourceDraft() {
    assert.ok(node("dialog").open);
    assert.match(node("dialogBody").innerHTML, /<form\b[^>]*data-player-form="source"/);
    emit("preview-confirm", {}, {target: new HTMLFormElement({playerForm: "source"})});
    return node("dialogTitle").textContent;
  }
  const key = (key, extra = {}) => emit("keydown", {safety: "unlock"}, {altKey: true, shiftKey: true, key, ...extra});
  const rule = (scope, action, operation) => {
    change({policy: "scope"}, scope);
    change({policy: "action"}, action);
    pref(operation);
  };
  const game = index => {
    click("player-select-" + index);
    click("player-source-confirm");
    assert.equal(sp.gameKey(), "game-" + (index + 1));
    assert.ok(sp.isSourceReady());
  };
  // Close removes the open flag immediately. Deliver the native event separately,
  // so the next keyboard action can take focus before the callback runs.
  function trackFocus() {
    const dlg = node("dialog"), content = node("content"), title = node("dialogTitle");
    const controls = new Map(), pending = [], handlers = [];
    const focusable = el => Object.assign(el, {
      isConnected: true,
      focus() { if (this.isConnected && !this.disabled) document.activeElement = this; }
    });
    document.body = focusable(node("body"));
    document.body.focus();
    focusable(content);
    focusable(title);
    dlg.contains = el => el === title;
    content.contains = el => controls.get(el.dataset.sp) === el;
    content.querySelectorAll = selector => selector === "[data-focus]" ? [...controls.values()] : [];
    dlg.addEventListener = (name, fn) => { if (name === "close") handlers.push(fn); };
    dlg.close = () => {
      assert.ok(dlg.open);
      dlg.open = false;
      document.body.focus();
      pending.push(() => handlers.forEach(fn => fn({target: dlg})));
    };
    window.addEventListener = () => {};
    window.matchMedia = () => ({matches: false, addEventListener() {}});
    sandbox.location.hash = "";
    emit("DOMContentLoaded", {});
    assert.ok(handlers.length, "The shell registered its close handler");
    const deliver = () => {
      assert.ok(pending.length, "A native close event must be pending");
      pending.shift()();
    };
    function button(action) {
      assert.ok(content.innerHTML.includes('data-sp="' + action + '" data-focus="' + action + '"'), "Missing control " + action);
      const el = focusable(new Element({sp: action}));
      el.hasAttribute = key => key === "data-focus" || key === "data-sp";
      el.getAttribute = key => el.hasAttribute(key) ? action : null;
      if (controls.has(action)) controls.get(action).isConnected = false;
      controls.set(action, el);
      return el;
    }
    return {button, deliver, title, content, body: document.body, active: () => document.activeElement};
  }
  return {sp, click, safetyClick, studioClick, pref, change, key, rule, game,
    sourceInput, addFromManager, confirmSourceDraft, trackFocus,
    body: () => node("dialogBody").innerHTML, content: () => node("content").innerHTML};
}

// W079: a late compatibility dialog close must not redirect Enter from Back.
{
  const {sp, click, change, confirmSourceDraft, trackFocus} = designFixture();
  const {button, deliver, title, content, body, active} = trackFocus();
  const open = control => {
    control.focus();
    click(control.dataset.sp);
    assert.equal(active(), title);
    assert.equal(title.textContent, "遊戲相容性表");
  };
  sp.go("library");
  click("player-add");
  change({gsField: "index"}, "2");
  assert.equal(confirmSourceDraft(), "來源已加入");
  click("close");
  deliver();
  click("player-detail-3");
  assert.match(content.innerHTML, /未收錄遊戲/);
  open(button("player-compat-3"));
  click("close");
  const back = button("player-back");
  back.focus();
  deliver();
  assert.equal(active(), back, "A user-selected control takes precedence over the old opener");
  click(active().dataset.sp);
  assert.match(content.innerHTML, /data-sp="player-add"/);

  click("player-detail-3");
  const original = button("player-compat-3");
  open(original);
  click("close");
  deliver();
  assert.equal(active(), original, "Restore the opener if the browser left no focus");
  open(original);
  sp.render();
  const replacement = button("player-compat-3");
  click("close");
  deliver();
  assert.equal(active(), replacement, "Resolve the same control after a render");

  open(replacement);
  click("close");
  open(replacement);
  deliver();
  assert.equal(active(), title, "An earlier close cannot move focus out of a new dialog");
  click("close");
  open(replacement);
  click("close");
  deliver();
  assert.equal(active(), body, "A superseded close must not consume the latest fallback");
  deliver();
  assert.equal(active(), replacement);
  open(replacement);
  click("close");
  sp.go("learn");
  sp.go("library");
  body.focus();
  deliver();
  assert.equal(active(), body, "Returning to the same route does not revive the old opener");
  const disabled = button("player-compat-3");
  open(disabled);
  disabled.disabled = true;
  click("close");
  deliver();
  assert.equal(active(), content, "Fall back to the workspace if the opener is disabled");
}

// Two platforms can expose the same window ID. Only an exact repeat is a duplicate.
{
  const {sp, click, change, sourceInput, addFromManager, confirmSourceDraft, body} = designFixture();
  sp.go("library");
  click("player-detail-1");
  for (const [platform, status] of [["平台甲", "來源已加入"], ["平台乙", "來源已加入"], ["平台甲", "來源已存在"]]) {
    click("player-source-manage-1");
    addFromManager("game-2");
    assert.match(body(), /<option value="game-2" selected>/);
    click("player-source-kind-window");
    assert.match(body(), /<option value="1" selected>星港航線 · 同一視窗 W1/);
    change({gsField: "index"}, "0");
    assert.match(body(), /<option value="game-2" selected>/, "A sample cannot change the destination");
    sourceInput("platform", platform);
    assert.equal(confirmSourceDraft(), status);
    assert.match(body(), /<strong>星港航線<\/strong>/);
    assert.ok(body().includes("運行中視窗 · " + platform));
    assert.equal(sp.gameKey(), "game-1");
    assert.equal(sp.state.authorized, false);
    click("close");
  }
  click("player-source-manage-1");
  assert.equal(body().match(/class="gs-source-row"/g)?.length, 3);
  assert.equal(body().match(/<code>W1<\/code>/g)?.length, 2);
  assert.ok(body().includes("平台甲") && body().includes("平台乙"));
  addFromManager("game-2");
  change({gsField: "existing"}, "game-1");
  click("player-source-kind-custom");
  assert.match(body(), /<option value="game-1" selected>/);
  assert.equal(confirmSourceDraft(), "來源已加入");
  assert.match(body(), /<strong>暮嶺遠征<\/strong>/);
  click("close");
  click("player-source-manage-1");
  assert.equal(body().match(/class="gs-source-row"/g)?.length, 3);
  click("close");
  click("player-back");
  click("player-add");
  change({gsField: "index"}, "2");
  assert.equal(confirmSourceDraft(), "來源已加入");
  assert.match(body(), /<strong>未收錄遊戲<\/strong>/);
  assert.match(body(), /擷取未測試 · 學習未測試 · 控制未測試/);
}

// The source manager must not claim a pending or revoked nested target is current.
{
  const {sp, click, safetyClick, body} = designFixture();
  const verifySource = confirmed => {
    click("player-source-manage-2");
    assert.match(body(), /<code>W2<\/code>/);
    assert.equal(body().match(/class="gs-status">([^<]+)/)?.[1], confirmed ? "目前來源" : "待確認");
    assert.equal(sp.isSourceReady(), confirmed);
    assert.equal(sp.state.authorized, false);
    assert.equal(sp.state.scope.length, 0);
    click("close");
  };
  click("player-add");
  click("player-source-demo-nested");
  click("player-source-demo-use-0");
  click("close");
  verifySource(false);
  click("player-source-reconfirm");
  click("player-source-confirm");
  verifySource(true);
  for (const action of ["open-monitor", "monitor-page-1", "event-target"]) safetyClick(action);
  click("close");
  verifySource(false);
  click("player-source-reconfirm");
  click("player-source-confirm");
  verifySource(true);
}

// Reconfirming a source after an interruption does not implicitly load old data.
for (const interruption of ["emergency", "lock", "focus", "cancel", "none"]) {
  const {sp, click, safetyClick, game, body} = designFixture();
  const s = sp.state;
  assert.equal(s.samples, 34);
  click("player-save-project");
  s.scope = ["遊戲畫面", "鍵盤操作"];
  click("player-record");
  click("player-finish-record");
  assert.equal(s.samples, 42);
  game(1);
  click("player-load-project");
  click("player-load-0");
  assert.equal(sp.gameKey(), "game-1");
  assert.equal(s.samples, 42);
  assert.equal(sp.isSourceReady(), false);
  assert.match(body(), /將載入 34 筆示例，取代目前的 42 筆示例/);
  assert.match(body(), /確認目標並載入 34 筆示例/);
  if (interruption === "emergency") {
    click("emergency");
    click("unlock");
  } else if (interruption === "lock") {
    click("close");
    for (const action of ["open-settings", "lock-confirm", "lock", "unlock"]) safetyClick(action);
  } else if (interruption === "focus") {
    click("close");
    for (const action of ["open-monitor", "monitor-page-1", "event-focus"]) safetyClick(action);
    click("close");
  } else if (interruption === "cancel") {
    click("close");
    click("player-source-confirm");
    assert.equal(sp.isSourceReady(), false, "A closed dialog cannot apply a stale confirmation");
    assert.equal(s.samples, 42);
  }
  if (interruption !== "none") {
    click("player-source-reconfirm");
    assert.match(body(), /確認此目標/);
    assert.doesNotMatch(body(), /載入 34 筆示例/);
  }
  click("player-source-confirm");
  assert.ok(sp.isSourceReady());
  assert.equal(s.samples, interruption === "none" ? 34 : 42, interruption);
  assert.equal(s.scope.length, 0);
  assert.equal(s.authorized, false);
  assert.equal(s.result, null);
  click("player-load-project");
  click("player-load-0");
  assert.equal(s.samples, 34, "An explicit new load still works");
}

// The lock honors reassignment, unbinding and the shortcut master switch.
for (const binding of ["Alt+Shift+T", "未設定", "disabled"]) {
  const {sp, change, pref, key, safetyClick, click} = designFixture();
  change({prefValue: "shortcutEmergency"}, "Alt+Shift+T");
  if (binding === "未設定") change({prefValue: "shortcutEmergency"}, binding);
  if (binding === "disabled") pref("toggle", "keys");
  for (const action of ["open-settings", "lock-confirm", "lock"]) safetyClick(action);
  key("E");
  key("T", {repeat: true});
  key("T", {ctrlKey: true});
  assert.equal(sp.state.phase, "stopped");
  key("t");
  assert.equal(sp.state.phase, binding === "Alt+Shift+T" ? "emergency" : "stopped");
  if (binding !== "Alt+Shift+T") click("emergency");
  assert.equal(sp.state.phase, "emergency", "The emergency button remains available");
  click("unlock");
  assert.equal(sp.state.phase, "emergency", "Emergency unlock is blocked while the app is locked");
  safetyClick("unlock");
  assert.equal(sp.state.phase, "emergency", "App unlock cannot clear emergency");
  click("unlock");
  assert.equal(sp.state.phase, "stopped");
}

// Check both the visible controls and a stale event that reaches their handler.
{
  const {sp, click, safetyClick, body} = designFixture();
  click("emergency");
  safetyClick("open-ai");
  assert.match(body(), /data-safety="model-acquire"[^>]*\bdisabled/);
  assert.match(body(), /data-safety="model-eval"[^>]*\bdisabled/);
  safetyClick("model-acquire");
  assert.match(body(), /示例套件 · 未取得/);
  click("unlock");
  safetyClick("open-ai");
  assert.match(body(), /示例套件 · 未取得/);
  safetyClick("model-acquire");
  assert.match(body(), /示例套件 · 已取得/);
  click("emergency");
  safetyClick("open-ai");
  safetyClick("model-eval");
  assert.doesNotMatch(body(), /本機示例評估完成/);
  assert.equal(sp.state.phase, "emergency");
  click("unlock");
  safetyClick("open-ai");
  assert.doesNotMatch(body(), /本機示例評估完成/);
  safetyClick("model-eval");
  assert.match(body(), /本機示例評估完成/);
}

// The model preference survives an emergency. Inference requests do not.
for (const model of ["本機", "雲端"]) {
  const {sp, click, studioClick, pref, content} = designFixture();
  sp.go("ai");
  if (model === "雲端") pref("toggle", "cloud");
  studioClick("aiChoice", model);
  studioClick("aiToggle");
  const completed = new RegExp("已完成 " + model + " 模擬推理");
  const disabled = /data-studio="aiRun"[^>]*\bdisabled/;
  const request = sp.requestPermission;
  let delayed;
  sp.requestPermission = (action, complete) => {
    assert.equal(action, "cloud");
    delayed = complete;
    request(action, complete);
  };
  studioClick("aiRun");
  if (model === "雲端") assert.equal(typeof delayed, "function");
  else assert.match(content(), completed);
  click("emergency");
  assert.equal(sp.state.prefs.ai, true);
  assert.match(content(), /已啟用偏好 · 急停中，推理已暫停/);
  assert.match(content(), disabled);
  sp.requestPermission = () => assert.fail("No new cloud request during emergency");
  studioClick("aiRun");
  delayed?.();
  assert.doesNotMatch(content(), completed);
  click("unlock");
  assert.doesNotMatch(content(), disabled);
  assert.doesNotMatch(content(), completed);
  if (delayed) {
    pref("permissionAllow");
    delayed();
    assert.doesNotMatch(content(), completed, "An old callback remains invalid after unlock");
  }
  sp.requestPermission = request;
  studioClick("aiRun");
  if (model === "雲端") {
    assert.doesNotMatch(content(), completed);
    pref("permissionAllow");
  }
  assert.match(content(), completed, "A fresh explicit request works after unlock");
}

// Denials at one game stay local. Broader rules still win and cannot restore grants.
{
  const {sp, change, pref, game, rule} = designFixture();
  pref("toggle", "cloud");
  const enableModel = () => {
    change({gameAi: "model"}, "雲端示例");
    pref("gameAIToggle");
    assert.ok(sp.getGameAIConfig().enabled);
  };
  enableModel();
  rule("game", "sync", "policyDeny");
  game(1);
  enableModel();
  rule("game", "sync", "policyDeny");
  rule("game", "cloud", "policyDeny");
  assert.equal(sp.getGameAIConfig().enabled, false);
  assert.equal(sp.getGameAIConfig("game-1").enabled, true);
  rule("game", "cloud", "policyReset");
  assert.equal(sp.permissionDecision("sync"), "ask");
  assert.equal(sp.permissionDecision("cloud"), "ask");
  assert.equal(sp.getGameAIConfig().enabled, false);
  game(0);
  assert.equal(sp.permissionDecision("sync"), "deny");
  assert.equal(sp.getGameAIConfig().enabled, true);
  game(1);
  enableModel();
  for (const level of ["global", "feature", "extension"]) {
    rule(level, "cloud", "policyDeny");
    rule("game", "cloud", "policyAsk");
    assert.equal(sp.permissionDecision("cloud"), "deny");
    assert.equal(sp.getGameAIConfig("game-1").enabled, false);
    assert.equal(sp.getGameAIConfig("game-2").enabled, false);
    rule(level, "cloud", "policyAsk");
    assert.equal(sp.permissionDecision("cloud"), "ask");
    assert.equal(sp.getGameAIConfig().enabled, false);
    enableModel();
  }
}
{
  const {sp, click, pref, rule, safetyClick, body} = designFixture();
  pref("toggle", "cloud");
  for (const action of ["open-settings", "privacy-page-1", "import-extra", "rules-apply",
    "grant-choice-2", "grant-review", "grant-confirm"]) safetyClick(action);
  assert.match(body(), /本次示例許可 · 雲端/);
  click("close");
  rule("game", "cloud", "policyDeny");
  rule("game", "cloud", "policyAsk");
  safetyClick("open-settings");
  assert.match(body(), /沒有單次示例許可/);
  safetyClick("grant-use");
  assert.match(body(), /許可已失效/);
  click("close");
  // options.js must not displace the settings stop hook.
  let grants = 0;
  sp.requestPermission("sync", () => grants++);
  click("emergency");
  click("unlock");
  pref("permissionAllow");
  assert.equal(grants, 0, "A stale approval cannot consume an interrupted request");
  sp.requestPermission("sync", () => grants++);
  pref("permissionAllow");
  assert.equal(grants, 1, "Only a fresh approval may run");
}

console.log("Preview contracts checked.");
