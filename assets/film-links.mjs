/* OpenAI-Codex_website01 */
const supportedLocales = new Set(["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]);
const allowedFilms = new Set(["02-website", "04-tutorial"]);
const englishFallback = Object.freeze({ sectionTitle: "Watch films" });
const stringsUrl = new URL("./film-strings.json?v=film44-gain12", import.meta.url);

export function applyFilmEntries(root, messages, localeCode) {
  if (!root?.querySelectorAll) return 0;
  const locale = supportedLocales.has(localeCode) ? localeCode : "en";
  const translated = messages?.[locale]?.sectionTitle;
  const title = typeof translated === "string" && translated.trim() ? translated : englishFallback.sectionTitle;
  let updated = 0;
  root.querySelectorAll("[data-film-entry]").forEach((entry) => {
    const film = entry.dataset.filmEntry;
    const homeRel = entry.dataset.filmEntryHome;
    if (!allowedFilms.has(film) || !["index.html", "../index.html"].includes(homeRel)) return;
    const target = new URL(homeRel, document.baseURI);
    const expected = new URL("../index.html", import.meta.url);
    if (target.origin !== location.origin || target.pathname !== expected.pathname) return;
    const label = entry.querySelector("[data-film-entry-label]");
    if (!label) return;
    entry.setAttribute("href", `${homeRel}?film=${film}&t=0&lang=${encodeURIComponent(locale)}#films`);
    label.textContent = title;
    updated += 1;
  });
  return updated;
}

function currentLocale(preferred) {
  if (supportedLocales.has(preferred)) return preferred;
  const runtime = window.shadowPlayerI18n?.locale;
  if (supportedLocales.has(runtime)) return runtime;
  const query = new URLSearchParams(location.search).get("lang");
  if (supportedLocales.has(query)) return query;
  return supportedLocales.has(document.documentElement.lang) ? document.documentElement.lang : "en";
}

if (typeof document !== "undefined") {
  const root = document;
  let messages = { en: englishFallback };
  let activeLocale = currentLocale();
  const render = () => applyFilmEntries(root, messages, activeLocale);
  if (root.querySelector("[data-film-entry]")) {
    render();
    window.addEventListener("shadowplayer:localechange", (event) => {
      activeLocale = currentLocale(event.detail?.locale);
      render();
    });
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    void fetch(stringsUrl, {
      credentials: "omit",
      mode: "same-origin",
      redirect: "error",
      cache: "force-cache",
      signal: controller.signal
    }).then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    }).then((raw) => {
      if (!raw || raw.version !== 1 || !raw.messages || typeof raw.messages !== "object") return;
      const next = { en: englishFallback };
      for (const locale of supportedLocales) {
        const sectionTitle = raw.messages[locale]?.sectionTitle;
        if (typeof sectionTitle === "string" && sectionTitle.trim()) next[locale] = { sectionTitle };
      }
      messages = next;
      activeLocale = currentLocale(activeLocale);
      render();
    }).catch(() => {
      render();
    }).finally(() => window.clearTimeout(timeout));
  }
}
