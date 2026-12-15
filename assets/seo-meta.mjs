// Signature: OpenAI-Codex

const websiteRoot = new URL("../", import.meta.url);
const documentRef = typeof document === "undefined" ? null : document;
const canonicalElement = documentRef?.querySelector('link[rel="canonical"]');
const defaultCanonical = new URL(canonicalElement?.href || websiteRoot.href);
defaultCanonical.search = "";
defaultCanonical.hash = "";

const sourceSchema = documentRef?.querySelector('#shadowplayer-seo[type="application/ld+json"]')?.textContent || "";
const sourceMetadata = {
  title: documentRef?.title || "",
  description: documentRef?.querySelector('meta[name="description"]')?.content || "",
  canonical: canonicalElement?.href || defaultCanonical.href,
  ogTitle: documentRef?.querySelector('meta[property="og:title"]')?.content || "",
  ogDescription: documentRef?.querySelector('meta[property="og:description"]')?.content || "",
  ogUrl: documentRef?.querySelector('meta[property="og:url"]')?.content || defaultCanonical.href,
  ogLocale: documentRef?.querySelector('meta[property="og:locale"]')?.content || "en_US",
  twitterTitle: documentRef?.querySelector('meta[name="twitter:title"]')?.content || "",
  twitterDescription: documentRef?.querySelector('meta[name="twitter:description"]')?.content || "",
  schema: sourceSchema,
};

const titlePrefixKeys = new Map([
  ["app-ui/index.html", "Home"],
  ["app-ui/monitor.html", "Game Monitor"],
  ["app-ui/teach.html", "Teach"],
  ["app-ui/imitate.html", "Imitate"],
  ["app-ui/ai-assist.html", "AI assist, optional"],
  ["app-ui/learning-data.html", "Learning data"],
]);

const openGraphLocales = {
  en: "en_US", "zh-Hant": "zh_HK", "zh-Hans": "zh_CN", ja: "ja_JP", ko: "ko_KR",
  fr: "fr_FR", de: "de_DE", es: "es_ES", "pt-BR": "pt_BR", it: "it_IT", ru: "ru_RU",
  pl: "pl_PL", tr: "tr_TR", ar: "ar_AR", hi: "hi_IN", id: "id_ID", th: "th_TH", vi: "vi_VN",
};

export function formatSeoDescription(parts, maxLength = 160) {
  const value = parts.map((part) => String(part || "").replace(/\s+/g, " ").trim()).filter(Boolean).join(" ");
  const characters = Array.from(value);
  if (characters.length <= maxLength) return value;
  const limit = Math.max(1, maxLength - 1);
  let shortened = characters.slice(0, limit).join("");
  const lastSpace = shortened.lastIndexOf(" ");
  if (lastSpace > Math.floor(limit * 0.75)) shortened = shortened.slice(0, lastSpace);
  return `${shortened.trimEnd()}…`;
}

export function localizedCanonical(defaultUrl, locale) {
  const url = new URL(defaultUrl);
  url.search = "";
  url.hash = "";
  if (locale && locale !== "en") url.searchParams.set("lang", locale);
  return url.href;
}

export function buildLocalizedMetadata({ locale, pagePath, heading, summaries = [], details = [], currentUrl, source = sourceMetadata }) {
  const code = locale?.locale || "en";
  if (code === "en") return { ...source };

  const rawPrefixKey = titlePrefixKeys.get(pagePath);
  const prefix = rawPrefixKey ? locale?.messages?.[rawPrefixKey] || rawPrefixKey : "";
  const normalizedHeading = String(heading || "ShadowPlayer").replace(/\s+/g, " ").trim();
  const normalizedPrefix = prefix.replace(/\s+/g, " ").trim();
  const hasPrefix = normalizedPrefix && !normalizedHeading.toLocaleLowerCase().startsWith(normalizedPrefix.toLocaleLowerCase());
  const hasBrand = /shadowplayer/i.test(`${normalizedPrefix} ${normalizedHeading}`);
  const title = `${hasPrefix ? `${normalizedPrefix} · ` : ""}${normalizedHeading}${hasBrand ? "" : " | ShadowPlayer"}`;
  const description = formatSeoDescription([normalizedHeading, ...summaries, ...details]) || source.description;
  const urlLocale = new URL(currentUrl || source.canonical).searchParams.get("lang");
  const canonical = urlLocale === code ? localizedCanonical(source.canonical, code) : source.canonical;
  let schema = source.schema;
  if (schema) {
    try {
      const data = JSON.parse(schema);
      const page = data["@graph"]?.find((entry) => entry["@type"] === "WebPage");
      const website = data["@graph"]?.find((entry) => entry["@type"] === "WebSite");
      if (page) {
        page["@id"] = canonical;
        page.url = canonical;
        page.name = title;
        page.description = description;
        page.inLanguage = code;
      }
      if (website) website.inLanguage = code;
      schema = JSON.stringify(data);
    } catch {
      // Keep the valid static schema if a page has malformed JSON-LD.
    }
  }
  return {
    ...source,
    title,
    description,
    canonical,
    ogTitle: title,
    ogDescription: description,
    ogUrl: canonical,
    ogLocale: openGraphLocales[code] || "en_US",
    twitterTitle: title,
    twitterDescription: description,
    schema,
  };
}

function relativePagePath() {
  const rootPath = websiteRoot.pathname;
  const path = defaultCanonical.pathname.startsWith(rootPath)
    ? defaultCanonical.pathname.slice(rootPath.length)
    : "";
  if (!path) return "index.html";
  return path.endsWith("/") ? `${path}index.html` : path;
}

function updateMeta(selector, value) {
  const element = document.querySelector(selector);
  if (element) element.setAttribute("content", value);
}

export function syncLocalizedSeo(locale) {
  if (!documentRef) return;
  const main = documentRef.querySelector("main") || documentRef.body;
  const headingNode = main.querySelector("h1");
  // Some headings are rendered by page interactions after the locale event.
  const heading = locale?.messages?.[headingNode?.dataset?.i18nKey]
    || headingNode?.textContent.replace(/\s+/g, " ").trim() || "ShadowPlayer";
  const values = Array.from(main.querySelectorAll("[data-seo-summary], [data-seo-detail]"), (element) => element.textContent);
  const summaries = Array.from(main.querySelectorAll("[data-seo-summary]"), (element) => element.textContent);
  const details = Array.from(main.querySelectorAll("[data-seo-detail]"), (element) => element.textContent);
  const metadata = buildLocalizedMetadata({
    locale,
    pagePath: relativePagePath(),
    heading,
    summaries: values.length ? summaries : [sourceMetadata.description],
    details,
    currentUrl: window.location.href,
  });

  documentRef.title = metadata.title;
  updateMeta('meta[name="description"]', metadata.description);
  updateMeta('meta[property="og:title"]', metadata.ogTitle);
  updateMeta('meta[property="og:description"]', metadata.ogDescription);
  updateMeta('meta[property="og:url"]', metadata.ogUrl);
  updateMeta('meta[property="og:locale"]', metadata.ogLocale);
  updateMeta('meta[name="twitter:title"]', metadata.twitterTitle);
  updateMeta('meta[name="twitter:description"]', metadata.twitterDescription);

  if (canonicalElement) canonicalElement.href = metadata.canonical;
  const schema = documentRef.querySelector('#shadowplayer-seo[type="application/ld+json"]');
  if (schema && metadata.schema) schema.textContent = metadata.schema;
}
