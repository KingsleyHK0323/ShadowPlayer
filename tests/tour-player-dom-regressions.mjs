// Execute the production player lifecycle against a bounded DOM fixture. OpenAI-Codex.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { resolveTourCaption } from "../assets/tour.js";

assert.deepEqual(resolveTourCaption({ copy: { en: { s01: "English" } }, locale: "ar", key: "s01" }),
  { text: "English", locale: "en" }, "missing Arabic copy uses explicitly English captions");
assert.deepEqual(resolveTourCaption({ copy: { ar: { s01: "Arabic" } }, locale: "ar", key: "s01" }),
  { text: "Arabic", locale: "ar" });
assert.deepEqual(resolveTourCaption({ copy: {}, locale: "fr", key: "s01", summary: "Resume", summaryLocale: "fr" }),
  { text: "Resume", locale: "fr" }, "source summaries retain their language");

const base = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, base), "utf8");
const camel = (key) => key.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
const attribute = (key) => key.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());

class FixtureNode {
  constructor(tag, doc, namespaceURI = "") {
    this.tag = tag.toLowerCase(); this.ownerDocument = doc; this.namespaceURI = namespaceURI;
    this.children = []; this.dataset = {}; this.attrs = new Map(); this.listeners = new Map();
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.className = ""; this.value = ""; this.textContent = ""; this.open = false;
    const classes = () => new Set(this.className.split(/\s+/).filter(Boolean));
    const set = (values) => { this.className = [...values].join(" "); };
    this.classList = {
      add: (...names) => { const c = classes(); names.forEach(n => c.add(n)); set(c); },
      remove: (...names) => { const c = classes(); names.forEach(n => c.delete(n)); set(c); },
      contains: (name) => classes().has(name),
      toggle: (name, force) => { const c = classes(), on = force ?? !c.has(name); if (on) c.add(name); else c.delete(name); set(c); return on; }
    };
    if (this.tag === "iframe") this.contentDocument = {};
  }
  get isConnected() { return this === this.ownerDocument.body || Boolean(this.parentElement?.isConnected); }
  get firstElementChild() { return this.children[0] || null; }
  get options() { return this.children; }
  get selectedOptions() { return this.children.filter(n => n.value === this.value); }
  set innerHTML(value) { this.replaceChildren(); this.html = value; }
  setAttribute(name, value) {
    assert.notEqual(value, undefined, "undefined attribute " + name);
    this.attrs.set(name, String(value));
    if (name.startsWith("data-")) this.dataset[attribute(name)] = String(value);
    if (name === "id") this.id = String(value);
  }
  getAttribute(name) { return name.startsWith("data-") ? this.dataset[attribute(name)] ?? null : this.attrs.get(name) ?? null; }
  hasAttribute(name) { return this.getAttribute(name) !== null; }
  removeAttribute(name) { this.attrs.delete(name); if (name.startsWith("data-")) delete this.dataset[attribute(name)]; }
  append(...nodes) {
    for (const node of nodes) {
      assert.ok(node instanceof FixtureNode, "append expects an element");
      node.remove(); node.parentElement = this; this.children.push(node);
      if (node.tag === "iframe" && this.isConnected) queueMicrotask(() => {
        if (node.isConnected) node.emit("load");
      });
    }
  }
  replaceChildren(...nodes) { for (const n of this.children) n.parentElement = null; this.children = []; this.append(...nodes); }
  remove() {
    if (!this.parentElement) return;
    const p = this.parentElement; p.children = p.children.filter(n => n !== this); this.parentElement = null;
  }
  addEventListener(name, fn, options = {}) {
    const list = this.listeners.get(name) || []; list.push({ fn, once: options?.once }); this.listeners.set(name, list);
  }
  emit(name, extra = {}) {
    const event = { target: this, button: 0, preventDefault() {}, ...extra };
    for (const listener of [...(this.listeners.get(name) || [])]) {
      if (listener.once) this.listeners.set(name, this.listeners.get(name).filter(x => x !== listener));
      listener.fn(event);
    }
  }
  click() { this.emit("click"); }
  focus() { this.ownerDocument.activeElement = this; }
  showModal() { this.open = true; }
  close() { this.open = false; this.emit("close"); }
  contains(n) { return n === this || this.children.some(c => c.contains(n)); }
  matches(selector) {
    return selector.split(",").some(part => {
      const s = part.trim();
      if (s.startsWith(".")) return this.classList.contains(s.slice(1));
      if (s.startsWith("#")) return this.id === s.slice(1);
      const attr = s.match(/^\[([^=\]]+)(?:=["']?([^"'\]]+)["']?)?\]$/);
      if (attr) return this.hasAttribute(attr[1]) && (attr[2] === undefined || this.getAttribute(attr[1]) === attr[2]);
      return this.tag === s;
    });
  }
  querySelectorAll(selector) {
    const result = [];
    const parts = selector.split(/\s+(?:>\s*)?/);
    const match = (n) => {
      if (!n.matches(parts.at(-1))) return false;
      let p = n.parentElement;
      for (let i = parts.length - 2; i >= 0; i--) {
        while (p && !p.matches(parts[i])) p = p.parentElement;
        if (!p) return false;
        p = p.parentElement;
      }
      return true;
    };
    const visit = n => { for (const c of n.children) { if (match(c)) result.push(c); visit(c); } };
    visit(this); return result;
  }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
}

const document = new FixtureNode("document", null);
document.ownerDocument = document;
document.body = new FixtureNode("body", document); document.append(document.body);
document.createElement = tag => new FixtureNode(tag, document);
document.createElementNS = (ns, tag) => new FixtureNode(tag, document, ns);
document.getElementById = id => document.querySelector("#" + id);
document.readyState = "complete"; document.hidden = false;
const entry = document.createElement("button"); entry.dataset.tourStart = ""; document.body.append(entry);
FixtureNode.prototype.requestFullscreen = function () {
  document.fullscreenElement = this;
  document.emit("fullscreenchange");
  return Promise.resolve();
};
document.exitFullscreen = () => {
  document.fullscreenElement = null;
  document.emit("fullscreenchange");
  return Promise.resolve();
};
const events = new FixtureNode("window", document);
const location = new URL("https://kingsleyhk0323.github.io/ShadowPlayer/index.html");
const window = {
  location, self: {}, shadowPrivacy: { preferences: false }, shadowPlayerI18n: { requestedLocale: "en" },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  addEventListener: (...args) => events.addEventListener(...args)
};
window.top = window;
let nextTimer = 0;
const sandbox = { document, window, location, URL, URLSearchParams, Intl, AbortController, Blob,
  HTMLDialogElement: FixtureNode, queueMicrotask, console,
  setTimeout: () => ++nextTimer, clearTimeout() {},
  requestAnimationFrame: () => ++nextTimer, cancelAnimationFrame() {},
  fixturePreview(url) {
    return { querySelector: s => s === "main h1" ? { textContent: "Preview " + url.pathname } :
      s === "[data-seo-summary]" ? { dataset: {}, textContent: "A synthetic preview." } : null,
      documentElement: { outerHTML: "<html><body>Fixture preview</body></html>" } };
  }
};

// Load the real module dependencies locally. Replace only network, layout and artwork
// with deterministic fixtures; the production dialog, event handlers and navigation run.
let source = read("assets/tour.js");
const imports = [...source.matchAll(/^import \{ (.*?) \} from "([^"]+)";\r?$/gm)];
assert.ok(imports.length > 5);
for (const [line, names, path] of imports) {
  const module = await import(new URL("assets/" + path.replace(/^\.\//, ""), base));
  for (const name of names.split(", ")) { assert.ok(name in module, name); sandbox[name] = module[name]; }
  source = source.replace(line, "");
}
const replaceOnce = (from, to) => {
  assert.equal(source.split(from).length, 2, "expected one occurrence: " + from);
  source = source.replace(from, to);
};
replaceOnce("preparePreview(html, localUrl(scene.path), dictionary, policies, currentLocale)", "fixturePreview(localUrl(scene.path))");
const cameraStart = source.indexOf("  function updateCamera(force = false, immediate = false) {");
const cameraEnd = source.indexOf("  function pageText(path) {", cameraStart);
assert.ok(cameraStart >= 0 && cameraEnd > cameraStart);
source = source.slice(0, cameraStart) + "  function updateCamera() {}\n" + source.slice(cameraEnd);
source = source.replace(/^export /gm, "").replaceAll("import.meta.url",
  JSON.stringify("https://kingsleyhk0323.github.io/ShadowPlayer/assets/tour.js"));
sandbox.createTourRequests = () => ({
  async get(url, group) {
    if (group === "pages") return "fixture";
    const path = new URL(url).pathname.replace(/^\/ShadowPlayer\//, "");
    return read(path);
  },
  retain() {}, cancel() {}
});
sandbox.createCinema = sandbox.createIllustration = () => document.createElement("div");
sandbox.createTourCinema = () => ({ render() {}, destroy() {} });
runInNewContext('"use strict";\n' + source, sandbox, { filename: "assets/tour.js" });
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(resolve => setImmediate(resolve)); };
await flush();
entry.click(); await flush();
let dialog = document.querySelector("dialog");
assert.ok(dialog?.open, "player opens");
const fullscreen = dialog.querySelector("[data-tour-fullscreen]");
fullscreen.click();
assert.equal(document.fullscreenElement?.className, "tour-shell", "a valid non-dialog element enters full screen");
fullscreen.click();
assert.equal(document.fullscreenElement, null, "full screen exits");
assert.equal(document.activeElement, fullscreen, "focus returns to the full screen control");
assert.equal(dialog.querySelectorAll(".tour-chapter-mark").length, 7, "chapter markers initialized");
assert.equal(dialog.querySelectorAll(".tour-preview").length, 7, "chapter previews initialized");
assert.ok(dialog.querySelector("[data-tour-preview]"), "first preview loads");
const previews = dialog.querySelectorAll(".tour-preview");
for (const preview of previews) {
  preview.click(); await flush();
  assert.ok(dialog.querySelector("[data-tour-preview]"), "chapter preview loads");
  assert.equal(dialog.querySelector(".tour-stage-status").hidden, true, "no load failure");
  assert.ok(dialog.querySelector("[data-tour-open]").href.includes("/ShadowPlayer/"), "safe page link");
}
const progress = dialog.querySelector("[data-tour-progress]");
for (const [index, scene] of sandbox.scenes.entries()) {
  progress.value = String(index * sandbox.sceneDuration);
  progress.emit("input"); await flush();
  const frame = dialog.querySelector("[data-tour-preview]");
  assert.ok(frame, "preview loaded for " + scene.path);
  assert.equal(frame.title, "Preview /ShadowPlayer/" + scene.path, "correct preview");
  assert.equal(new URL(dialog.querySelector("[data-tour-open]").href).pathname,
    "/ShadowPlayer/" + scene.path, "correct source link");
}
const format = dialog.querySelectorAll(".tour-select").find(node =>
  node.options.some(option => option.value === "teaser"));
assert.ok(format, "format selector exists");
for (const cut of ["teaser", "trailer", "full"]) {
  format.value = cut; format.emit("change"); await flush();
  assert.ok(dialog.querySelector("[data-tour-preview]"), cut + " preview loads");
}
window.shadowPlayerI18n.requestedLocale = "zh-Hant";
events.emit("shadowplayer:localechange"); await flush();
assert.equal(dialog.lang, "zh-Hant", "locale updates in an open player");
assert.equal(new URL(dialog.querySelector("[data-tour-open]").href).searchParams.get("lang"), "zh-Hant");
dialog.emit("keydown", { key: "ArrowLeft" }); await flush();
assert.ok(dialog.querySelector("[data-tour-preview]"), "keyboard navigation keeps a preview");
dialog.querySelector("[data-tour-exit]").click();
assert.equal(document.querySelector("dialog"), null, "exit removes player");
assert.equal(document.activeElement, entry, "focus returns to entry");
entry.click(); await flush(); dialog = document.querySelector("dialog");
assert.ok(dialog?.open && dialog.querySelector("[data-tour-preview]"), "player reopens");
dialog.querySelector("[data-tour-exit]").click();
console.log("Player DOM lifecycle: open, 7 chapters, 29 previews, formats, locale, keyboard, exit and reopen passed.");
