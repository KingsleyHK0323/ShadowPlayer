// Modified by: OpenAI-Codex; OpenAI-Codex_Website03
import { localizedInternalHref } from "./locale-navigation.mjs?v=ux47-1";
import { syncLocalizedSeo } from "./seo-meta.mjs?v=20261215-qa-1";

const localeCatalog = [
  { code: "en", label: "English", dir: "ltr" },
  { code: "zh-Hant", label: "繁體中文", dir: "ltr" },
  { code: "zh-Hans", label: "简体中文", dir: "ltr" },
  { code: "ja", label: "日本語", dir: "ltr" },
  { code: "ko", label: "한국어", dir: "ltr" },
  { code: "fr", label: "Français", dir: "ltr" },
  { code: "de", label: "Deutsch", dir: "ltr" },
  { code: "es", label: "Español", dir: "ltr" },
  { code: "pt-BR", label: "Português (Brasil)", dir: "ltr" },
  { code: "it", label: "Italiano", dir: "ltr" },
  { code: "ru", label: "Русский", dir: "ltr" },
  { code: "pl", label: "Polski", dir: "ltr" },
  { code: "tr", label: "Türkçe", dir: "ltr" },
  { code: "ar", label: "العربية", dir: "rtl" },
  { code: "hi", label: "हिन्दी", dir: "ltr" },
  { code: "id", label: "Bahasa Indonesia", dir: "ltr" },
  { code: "th", label: "ไทย", dir: "ltr" },
  { code: "vi", label: "Tiếng Việt", dir: "ltr" },
];

const localeStorageKey = "shadowplayer-locale";
const localeQueryKey = "lang";
const localeStatusDurationMs = 6000;
const textSources = new WeakMap();
const attributeSources = new WeakMap();
const diagramSources = new WeakMap();
const diagramHostSources = new WeakMap();
const localeCache = new Map();
let english = null;
let currentLocale = null;
let currentRequestedLocale = "en";
let picker = null;
let liveStatus = null;
let visibleNotice = null;
let pickerLabel = null;
let localeRequestId = 0;
let localeStatusTimer = null;
let localeStatusAnnouncementId = 0;
const websiteRoot = new URL("../", import.meta.url);
// Mirrors the playable film IDs in films.mjs. OpenAI-Codex_Website03
const shareFilmIds = new Set(["01-tour", "02-website", "03-trailer", "04-tutorial"]);

function hasFilmShare(url) {
  const home = url.origin === websiteRoot.origin &&
    (url.pathname === websiteRoot.pathname || url.pathname === new URL("index.html", websiteRoot).pathname);
  return home && shareFilmIds.has(url.searchParams.get("film"));
}

function preserveEnglishFilmHref(href, code) {
  if (href === null || code !== "en") return href;
  const url = new URL(href, websiteRoot);
  if (!hasFilmShare(url)) return href;
  url.searchParams.set(localeQueryKey, "en");
  return url.pathname + url.search + url.hash;
}
const initialLocaleQuery = new URLSearchParams(window.location.search).get(localeQueryKey);
if (localeCatalog.some((item) => item.code === initialLocaleQuery)) currentRequestedLocale = initialLocaleQuery;

function preserveLocaleOnNavigation(event) {
  if (event.button !== undefined && event.button !== 0 && event.button !== 1) return;
  const target = event.target instanceof Element ? event.target : event.target?.parentElement;
  const anchor = target?.closest("a[href]");
  if (!anchor || anchor.hasAttribute("download")) return;
  const localizedHref = localizedInternalHref(anchor.getAttribute("href"), {
    base: document.baseURI,
    root: websiteRoot,
    locale: currentRequestedLocale,
    queryKey: localeQueryKey,
  });
  if (localizedHref !== null) anchor.setAttribute("href", preserveEnglishFilmHref(localizedHref, currentRequestedLocale));
}

document.addEventListener("click", preserveLocaleOnNavigation, true);
document.addEventListener("auxclick", preserveLocaleOnNavigation, true);

function setLocaleStatus(text, { visible = false } = {}) {
  const announcementId = ++localeStatusAnnouncementId;
  if (localeStatusTimer !== null) {
    window.clearTimeout(localeStatusTimer);
    localeStatusTimer = null;
  }
  if (liveStatus) liveStatus.textContent = text;
  if (visibleNotice) {
    const showNotice = visible && Boolean(text);
    visibleNotice.textContent = showNotice ? text : "";
    visibleNotice.hidden = !showNotice;
  }
  if (!text) return;
  localeStatusTimer = window.setTimeout(() => {
    if (announcementId !== localeStatusAnnouncementId) return;
    if (liveStatus) liveStatus.textContent = "";
    if (visibleNotice) {
      visibleNotice.textContent = "";
      visibleNotice.hidden = true;
    }
    localeStatusTimer = null;
  }, localeStatusDurationMs);
}

function message(key, params = {}, locale = currentLocale) {
  const template = locale?.messages?.[key] ?? english?.messages?.[key] ?? key;
  return String(template).replace(/\{([a-zA-Z][\w]*)\}/g, (match, name) =>
    Object.hasOwn(params, name) ? String(params[name]) : match);
}

// Bound the complete response, including JSON decoding, before falling back.
// OpenAI-Codex
export async function fetchLocaleJson(url, fetcher = fetch, timeoutMs = 8000) {
  const controller = new AbortController();
  let timer;
  try {
    return await Promise.race([
      (async () => {
        const response = await fetcher(url, { cache: "no-cache", signal: controller.signal });
        if (!response.ok) throw new Error("Locale response failed");
        return await response.json();
      })(),
      new Promise((_, reject) => {
        timer = setTimeout(() => { controller.abort(); reject(new Error("Locale response timed out")); }, timeoutMs);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function fetchLocale(code) {
  if (localeCache.has(code)) return localeCache.get(code);
  const entry = localeCatalog.find((item) => item.code === code);
  if (!entry) return null;
  try {
    const data = await fetchLocaleJson(new URL(`./locales/${encodeURIComponent(code)}.json?v=snapshot110-1`, import.meta.url));
    if (data.locale !== code || !data.messages || typeof data.messages !== "object") return null;
    const resolved = { ...data, dir: data.dir === "rtl" ? "rtl" : entry.dir };
    localeCache.set(code, resolved);
    return resolved;
  } catch {
    return null;
  }
}

function replaceTextNode(node, locale) {
  if (!textSources.has(node)) textSources.set(node, node.nodeValue);
  const original = textSources.get(node);
  const match = original.match(/^(\s*)([\s\S]*?)(\s*)$/);
  if (!match || !match[2]) return;
  const translated = locale.messages[match[2]] ?? english?.messages?.[match[2]] ?? match[2];
  if (typeof translated === "string") {
    const compactCjk = locale.locale === "zh-Hant" || locale.locale === "zh-Hans";
    const leading = compactCjk ? match[1].replace(/[ \t]/g, "") : match[1];
    const trailing = compactCjk ? match[3].replace(/[ \t]/g, "") : match[3];
    node.nodeValue = leading + translated + trailing;
  }
}

function translateAttributes(locale) {
  const names = ["aria-label", "aria-valuetext", "alt", "placeholder", "title"];
  document.querySelectorAll("*").forEach((element) => {
    let sources = attributeSources.get(element);
    if (!sources) {
      sources = new Map();
      attributeSources.set(element, sources);
    }
    for (const name of names) {
      if (!element.hasAttribute(name)) continue;
      if (!sources.has(name)) sources.set(name, element.getAttribute(name));
      const source = sources.get(name);
      const translated = locale.messages[source] ?? english?.messages?.[source] ?? source;
      if (typeof translated === "string") element.setAttribute(name, translated);
    }
    if (element.tagName === "META" && ["description", "og:title", "og:description", "og:image:alt", "twitter:image:alt"].includes(element.getAttribute("name") || element.getAttribute("property"))) {
      if (!sources.has("content")) sources.set("content", element.getAttribute("content") || "");
      const source = sources.get("content");
      const translated = locale.messages[source] ?? english?.messages?.[source] ?? source;
      if (typeof translated === "string") element.setAttribute("content", translated);
    }
  });
}

function localizeDiagramJSON(source, locale) {
  try {
    const visit = (value, parentKey = "") => {
      if (Array.isArray(value)) return value.map((item) => visit(item, parentKey));
      if (!value || typeof value !== "object") {
        if (["alt", "label", "meta"].includes(parentKey) && typeof value === "string") {
          return locale.messages[value] ?? english?.messages?.[value] ?? value;
        }
        return value;
      }
      return Object.fromEntries(Object.entries(value).map(([key, child]) => [key, visit(child, key)]));
    };
    return JSON.stringify(visit(JSON.parse(source)));
  } catch {
    return source;
  }
}

function syncDiagramHost(host, source, locale) {
  const localized = localizeDiagramJSON(source, locale);
  host.dataset.diagram = localized;
  try {
    const spec = JSON.parse(localized);
    if (typeof spec.alt === "string" && spec.alt) host.setAttribute("aria-label", spec.alt);
  } catch { /* Keep the library's fallback handling for invalid diagram data. */ }
}

function translateDiagramScripts(locale) {
  document.querySelectorAll('script[type="application/json"]').forEach((script) => {
    if (!diagramSources.has(script)) diagramSources.set(script, script.textContent);
    const source = diagramSources.get(script);
    const host = script.closest("[data-diagram]");
    if (host && !diagramHostSources.has(host)) diagramHostSources.set(host, source);
    script.textContent = localizeDiagramJSON(source, locale);
    if (host) syncDiagramHost(host, source, locale);
  });

  document.querySelectorAll("[data-diagram]").forEach((host) => {
    if (host.querySelector(':scope > script[type="application/json"]')) return;
    const source = diagramHostSources.get(host);
    if (source) syncDiagramHost(host, source, locale);
  });
}

function translateDocument(locale) {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (node.parentElement?.closest("script, style, code, pre, .sp-privacy, [data-policy]")) continue;
    replaceTextNode(node, locale);
  }
  if (!textSources.has(document.querySelector("title")?.firstChild) && document.querySelector("title")?.firstChild) {
    textSources.set(document.querySelector("title").firstChild, document.querySelector("title").textContent);
  }
  const titleNode = document.querySelector("title")?.firstChild;
  if (titleNode) replaceTextNode(titleNode, locale);
  translateAttributes(locale);
  translateDiagramScripts(locale);
}

function prepareStableAnchors() {
  const used = new Set(Array.from(document.querySelectorAll("main [id]"), (element) => element.id));
  document.querySelectorAll("main [data-guide-topic] h2, main [data-guide-topic] h3").forEach((heading, index) => {
    if (heading.id) return;
    const base = heading.textContent.toLowerCase().trim()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || `section-${index + 1}`;
    let id = base;
    let suffix = 2;
    while (used.has(id)) id = `${base}-${suffix++}`;
    used.add(id);
    heading.id = id;
  });
}

function createPicker() {
  let host = document.querySelector(".locale-host[data-locale-host], .policy-language");
  if (!host) {
    const anchor = document.querySelector(".nav__actions, .theme-picker");
    if (!anchor) return;
    host = document.createElement("div");
    host.className = "locale-host";
    host.setAttribute("data-locale-host", "");
    if (anchor.matches(".theme-picker")) anchor.after(host);
    else anchor.before(host);
  }
  const wrapper = document.createElement("label");
  wrapper.className = "locale-picker";
  wrapper.setAttribute("data-locale-picker", "");
  wrapper.textContent = message("Language");
  pickerLabel = wrapper;
  picker = document.createElement("select");
  picker.id = "locale-select";
  picker.setAttribute("aria-label", message("Choose language"));
  for (const locale of localeCatalog) {
    const option = document.createElement("option");
    option.value = locale.code;
    option.textContent = locale.label;
    picker.append(option);
  }
  wrapper.append(picker);
  liveStatus = document.createElement("span");
  liveStatus.className = "locale-announcer";
  liveStatus.setAttribute("role", "status");
  liveStatus.setAttribute("aria-live", "polite");
  liveStatus.setAttribute("aria-atomic", "true");
  visibleNotice = document.createElement("div");
  visibleNotice.className = "locale-notice";
  visibleNotice.setAttribute("aria-hidden", "true");
  visibleNotice.hidden = true;
  host.append(wrapper);
  document.body.append(liveStatus, visibleNotice);
  picker.addEventListener("change", () => void selectLocale(picker.value, true));
}

async function selectLocale(requested, persist, preloaded) {
  const requestId = ++localeRequestId;
  setLocaleStatus("");
  const requestedEntry = localeCatalog.find((item) => item.code === requested) || localeCatalog[0];
  currentRequestedLocale = requestedEntry.code;
  syncLocaleFlow(currentRequestedLocale);
  let loaded = null;
  let policy = true;
  try {
    [loaded, policy] = await Promise.all([
      preloaded === undefined ? fetchLocale(requestedEntry.code) : Promise.resolve(preloaded),
      loadPolicy ? loadPolicy(requestedEntry.code) : true,
    ]);
  } catch {
    if (requestId !== localeRequestId) return;
    loaded = null;
    policy = false;
  }
  if (requestId !== localeRequestId) return;
  const isAvailable = Boolean(policy && loaded && ["complete", "source-complete", "translated"].includes(loaded.status));
  const resolved = isAvailable ? loaded : english;
  const scrollY = window.scrollY;
  const currentHash = window.location.hash;
  currentRequestedLocale = isAvailable ? requestedEntry.code : "en";
  currentLocale = resolved;
  document.documentElement.lang = resolved.locale;
  document.documentElement.dir = resolved.dir;
  translateDocument(resolved);
  syncLocaleFlow(currentRequestedLocale);
  if (loadPolicy) (isAvailable ? policy : englishPolicy)?.();
  syncLocalizedSeo(resolved);
  if (pickerLabel) pickerLabel.firstChild.nodeValue = message("Language");
  if (picker) picker.setAttribute("aria-label", message("Choose language"));
  if (picker) picker.value = currentRequestedLocale;
  if (persist && window.shadowPrivacy?.preferences) {
    try { localStorage.setItem(localeStorageKey, currentRequestedLocale); } catch { /* Keep the locale for this page. */ }
  }
  const translationUnavailable = !isAvailable && requestedEntry.code !== "en";
  setLocaleStatus(translationUnavailable
    ? message("The {language} translation is not available yet; English is shown.", { language: requestedEntry.label })
    : persist
      ? message("Language changed to {language}.", { language: requestedEntry.label })
      : "", { visible: translationUnavailable });
  window.dispatchEvent(new CustomEvent("shadowplayer:localechange", { detail: { locale: resolved.locale, requested: requestedEntry.code } }));
  requestAnimationFrame(() => {
    if (currentHash && !persist) {
      let anchor = currentHash.slice(1);
      try { anchor = decodeURIComponent(anchor); } catch { /* Keep the encoded fragment when it is malformed. */ }
      document.getElementById(anchor)?.scrollIntoView({ block: "start" });
    }
    else window.scrollTo({ top: scrollY, behavior: "auto" });
  });
}

function syncLocaleFlow(code) {
  if (!document.body?.hasAttribute("data-locale-flow")) return;
  const currentUrl = new URL(window.location.href);
  if (code === "en" && hasFilmShare(currentUrl)) currentUrl.searchParams.set(localeQueryKey, "en");
  else if (code === "en") currentUrl.searchParams.delete(localeQueryKey);
  else currentUrl.searchParams.set(localeQueryKey, code);
  window.history.replaceState(window.history.state, "", currentUrl);

  document.querySelectorAll("a[href]").forEach((anchor) => {
    if (anchor.hasAttribute("download")) return;
    const localizedHref = localizedInternalHref(anchor.getAttribute("href"), {
      base: document.baseURI,
      root: websiteRoot,
      locale: code,
      queryKey: localeQueryKey,
    });
    if (localizedHref !== null) anchor.setAttribute("href", preserveEnglishFilmHref(localizedHref, code));
  });
}

let loadPolicy, englishPolicy;
export async function initI18n(policyLoader) {
  loadPolicy = policyLoader;
  const queryLocale = new URLSearchParams(window.location.search).get(localeQueryKey);
  if (localeCatalog.some((item) => item.code === queryLocale)) currentRequestedLocale = queryLocale;
  let saved = "en";
  try { if (window.shadowPrivacy?.preferences) saved = localStorage.getItem(localeStorageKey) || "en"; } catch { /* English remains the default. */ }
  const requested = queryLocale || saved;
  const target = localeCatalog.find((item) => item.code === requested)?.code || "en";
  const englishLoad = fetchLocale("en");
  const targetLoad = target === "en" ? englishLoad : fetchLocale(target);
  const [englishResult, targetResult, policyResult] = await Promise.all([
    englishLoad, targetLoad, loadPolicy ? loadPolicy("en") : null,
  ]);
  english = englishResult;
  englishPolicy = policyResult;
  if (!english) {
    // Static English is the fallback, while other catalogs and the picker still work.
    english = { locale: "en", dir: "ltr", status: "source-complete", messages: {} };
    localeCache.set("en", english);
  }
  prepareStableAnchors();
  currentLocale = english;
  createPicker();
  await selectLocale(requested, false, target === "en" ? english : targetResult);
}

window.shadowPlayerI18n = {
  t: (key, params) => message(key, params),
  get locale() { return currentLocale?.locale || "en"; },
  get requestedLocale() { return currentRequestedLocale; },
  locales: localeCatalog,
};

// Updated by: OpenAI-Codex; OpenAI-Codex_Cache47
// Modified by: OpenAI-Codex_UXWeb

// Modified by: OpenAI-Codex_WebDelivery

// Modified by: OpenAI-Codex_GuideSync47
// Modified by: OpenAI-Codex_UXJourney03
// Modified by: OpenAI-Codex_UXFix04

// Modified by: OpenAI-Codex_Website01_Dev52
// Modified by: OpenAI-Codex_Website02
