/* Offline SEO and accessibility regressions for the static Website.
 * This test reads tracked files only and does not start a server, browser, runner, or workflow.
 * Signature: OpenAI-Codex
 * Updated by: OpenAI-Codex_Website03
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import { buildLocalizedMetadata, formatSeoDescription } from "../assets/seo-meta.mjs?v=20261213-seo-1";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => fs.readFileSync(path.join(root, relative), "utf8");
const trackedHtml = execFileSync("git", ["-C", root, "ls-files", "--", "*.html"], { encoding: "utf8" })
  .trim().split(/\r?\n/).filter(Boolean);
const excludedHtmlPages = new Set(["google7518537f8c97b72c.html", "404.html"]);
// Interactive fixtures are reachable from the site but are not production SEO pages.
const previewFixtures = new Set([
  "app-ui/preview/index.html",
  "app-ui/preview/release/index.html",
  "app-ui/preview/design/index.html",
]);
const publicPages = (files) => files.filter((file) => !excludedHtmlPages.has(file) && !previewFixtures.has(file)).sort();
const pages = publicPages(trackedHtml);
const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const siteRoot = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const socialImage = `${siteRoot}assets/brand/shadowplayer-social-preview.png`;

function tagAttribute(tag, name) {
  return new RegExp(`\\b${name}=["']([^"']*)["']`, "i").exec(tag)?.[1] ?? null;
}

function decodeHtml(value) {
  return value.replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#39;|&#x27;/g, "'")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">");
}

function canonicalFor(file) {
  if (file === "index.html") return siteRoot;
  if (file === "app-ui/index.html") return `${siteRoot}app-ui/`;
  return `${siteRoot}${file}`;
}

function stripMarkup(value) {
  return decodeHtml(value.replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();
}

assert.equal(pages.length, 30, "The sitemap scope is the 30 tracked production content pages, excluding ownership-verification HTML and the custom 404.");
assert.deepEqual(publicPages([...new Set([...trackedHtml, "404.html"])]), pages, "A tracked custom 404 remains outside the 30-page production sitemap set.");
assert.ok(trackedHtml.includes("google7518537f8c97b72c.html"), "The ownership-verification file remains tracked and is excluded deliberately.");
assert.ok(fs.existsSync(path.join(root, "BingSiteAuth.xml")), "The Bing ownership-verification file remains present.");
assert.equal(read("google7518537f8c97b72c.html"), execFileSync("git", ["-C", root, "show", "HEAD:google7518537f8c97b72c.html"], { encoding: "utf8" }), "The Google verification file remains byte-for-byte unchanged.");
assert.equal(read("BingSiteAuth.xml"), execFileSync("git", ["-C", root, "show", "HEAD:BingSiteAuth.xml"], { encoding: "utf8" }), "The Bing verification file remains byte-for-byte unchanged.");

const titles = [];
const descriptions = [];
const expectedUrls = [];
for (const file of pages) {
  const html = read(file);
  assert.match(html, /<body\b[^>]*\bdata-locale-flow\b/i, `${file} synchronizes language changes to its URL and internal links.`);
  if (file === "legal.html") assert.match(html, /<body\b(?=[^>]*\bid="top")(?=[^>]*\bdata-locale-flow\b)/i, "The legal-page top anchor remains available with locale synchronization.");
  const title = decodeHtml(html.match(/<title\b[^>]*>([\s\S]*?)<\/title>/i)?.[1] || "");
  const descriptionTag = html.match(/<meta\b(?=[^>]*\bname="description")[^>]*>/i)?.[0] || "";
  const description = decodeHtml(tagAttribute(descriptionTag, "content") || "");
  titles.push(title);
  descriptions.push(description);
  assert.ok(title, `${file} has a static title for no-JavaScript crawlers.`);
  assert.ok(title.length <= 65, `${file} title stays near the recommended length.`);
  assert.ok(description.length >= 120 && description.length <= 160, `${file} description has 120–160 characters.`);
  assert.match(html, /<html\b[^>]*\blang="en"/i, `${file} declares the source language.`);
  assert.equal((html.match(/<h1\b/gi) || []).length, 1, `${file} has one primary heading.`);

  const main = html.match(/<main\b[\s\S]*?<\/main>/i)?.[0] || "";
  assert.ok(stripMarkup(main).length > 100, `${file} contains readable core HTML without requiring JavaScript.`);
  assert.match(html, /<a\b[^>]*\bhref=/i, `${file} exposes standard navigation links in its initial HTML.`);
  const headingLevels = [...main.matchAll(/<h([1-6])\b/gi)].map((match) => Number(match[1]));
  for (let index = 1; index < headingLevels.length; index++) {
    assert.ok(headingLevels[index] <= headingLevels[index - 1] + 1, `${file} does not skip a heading level.`);
  }

  const canonicalTag = html.match(/<link\b(?=[^>]*\brel="canonical")[^>]*>/i)?.[0];
  const canonical = canonicalTag && tagAttribute(canonicalTag, "href");
  assert.equal(canonical, canonicalFor(file), `${file} has the absolute default-language canonical URL.`);
  expectedUrls.push(canonical);

  const alternates = [...html.matchAll(/<link\b(?=[^>]*\brel="alternate")(?=[^>]*\bhreflang=)[^>]*>/gi)].map((match) => match[0]);
  assert.equal(alternates.length, 19, `${file} includes 18 language alternates and x-default.`);
  const alternateByLanguage = new Map(alternates.map((tag) => [tagAttribute(tag, "hreflang"), tagAttribute(tag, "href")]));
  assert.equal(alternateByLanguage.size, 19, `${file} has no duplicate hreflang labels.`);
  for (const locale of locales) {
    assert.equal(alternateByLanguage.get(locale), locale === "en" ? canonical : `${canonical}?lang=${locale}`, `${file} maps ${locale} to its stable locale URL.`);
  }
  assert.equal(alternateByLanguage.get("x-default"), canonical, `${file} uses its default URL as x-default.`);

  for (const field of ["og:title", "og:description", "og:url", "og:image", "og:image:alt", "twitter:card", "twitter:title", "twitter:description", "twitter:image", "twitter:image:alt"]) {
    assert.match(html, new RegExp(`(?:property|name)="${field.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"`), `${file} includes ${field}.`);
  }
  assert.match(html, new RegExp(`property="og:image" content="${socialImage.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"`), `${file} uses the absolute shared preview image.`);
  const socialImageFile = path.join(root, "assets/brand/shadowplayer-social-preview.png");
  const imageBytes = fs.readFileSync(socialImageFile);
  assert.equal(imageBytes.readUInt32BE(16), 1734);
  assert.equal(imageBytes.readUInt32BE(20), 907);

  const schemaText = html.match(/<script\s+type="application\/ld\+json"\s+id="shadowplayer-seo">([\s\S]*?)<\/script>/i)?.[1];
  assert.ok(schemaText, `${file} has static JSON-LD in its initial HTML.`);
  const schema = JSON.parse(schemaText);
  assert.ok(schema["@graph"].some((node) => node["@type"] === "WebSite"));
  const pageNode = schema["@graph"].find((node) => node["@type"] === "WebPage");
  assert.ok(pageNode);
  assert.equal(pageNode.url, canonical);
  assert.equal(pageNode.name, title);
  assert.equal(pageNode.description, description);
  assert.ok(!schema["@graph"].some((node) => node["@type"] === "SoftwareApplication"), "UI-only previews are not marked as functioning software.");

  const imageTags = [...html.matchAll(/<img\b[^>]*>/gi)].map((match) => match[0]);
  for (const image of imageTags) {
    assert.notEqual(tagAttribute(image, "alt"), null, `${file} gives every image an alt attribute.`);
    const width = Number(tagAttribute(image, "width"));
    const height = Number(tagAttribute(image, "height"));
    assert.ok(width > 0 && height > 0, `${file} declares positive image dimensions.`);
  }

  for (const script of html.matchAll(/<script\b([^>]*\bsrc="[^"]+"[^>]*)>/gi)) {
    assert.ok(/\btype="module"|\bdefer\b|\basync\b/i.test(script[1]), `${file} defers or modules each external script.`);
  }
  for (const match of html.matchAll(/\b(?:href|src)="(https?:\/\/[^"']+)"/gi)) {
    assert.ok(match[1].startsWith("https://"), `${file} does not reference an insecure HTTP resource.`);
  }
}
assert.equal(new Set(titles).size, pages.length, "All production titles are unique.");
assert.equal(new Set(descriptions).size, pages.length, "All production descriptions are unique.");

const sitemap = read("sitemap.xml");
const sitemapUrls = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1]);
for (const file of previewFixtures) {
  const html = read(file);
  const robotsTag = [...html.matchAll(/<meta\b[^>]*>/gi)].map((match) => match[0])
    .find((tag) => tagAttribute(tag, "name")?.toLowerCase() === "robots");
  assert.ok(robotsTag, file + " declares robots metadata.");
  assert.match(tagAttribute(robotsTag, "content") || "", /(?:^|[,\s])noindex(?:$|[,\s])/i,
    file + " is an interactive fixture and must not be indexed.");
  const fileUrl = siteRoot + file;
  const directoryUrl = fileUrl.replace(/index\.html$/, "");
  assert.ok(!sitemapUrls.includes(fileUrl) && !sitemapUrls.includes(directoryUrl),
    file + " must remain outside the production sitemap.");
}
assert.deepEqual(sitemapUrls, expectedUrls, "The sitemap contains each canonical production page exactly once.");
assert.equal(new Set(sitemapUrls).size, pages.length);
const sitemapEntries = [...sitemap.matchAll(/<url>\s*<loc>([^<]+)<\/loc>\s*<lastmod>([^<]+)<\/lastmod>\s*<\/url>/gi)];
assert.equal(sitemapEntries.length, pages.length, "Every production page has one dated sitemap entry.");
const sitemapDates = new Map(sitemapEntries.map((entry) => [entry[1], entry[2]]));
for (const file of pages) {
  const expectedLastmod = file === "installed-files.html" ? "2026-12-22" : "2026-12-13";
  assert.equal(sitemapDates.get(canonicalFor(file)), expectedLastmod, file + " has its route-specific last-modified date.");
}
assert.doesNotMatch(sitemap, /google7518537f8c97b72c\.html|BingSiteAuth\.xml|404\.html|\?lang=/i, "Verification files, error pages, and locale duplicates stay out of the sitemap.");
assert.match(sitemap, /<!-- Modified by: OpenAI-Codex -->/);

const robots = read("robots.txt");
assert.match(robots, /^# Modified by: OpenAI-Codex\n/m);
assert.match(robots, /User-agent: Googlebot\s+Allow: \//);
assert.match(robots, /User-agent: Bingbot\s+Allow: \//);
assert.match(robots, /User-agent: \*\s+Allow: \//);
assert.match(robots, new RegExp(`Sitemap: ${siteRoot.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}sitemap\\.xml`));
assert.doesNotMatch(robots, /^Disallow:/im, "Robots rules do not block CSS, JavaScript, or crawlers.");

const notFound = read("404.html");
assert.match(notFound, /<meta\s+name="robots"\s+content="noindex"/i);
assert.match(notFound, /<!-- Modified by: OpenAI-Codex -->/);
assert.equal((notFound.match(/<h1\b/gi) || []).length, 1);
for (const match of notFound.matchAll(/\b(?:href|src)="([^"]+)"/gi)) {
  assert.ok(match[1].startsWith(siteRoot), `404.html uses an absolute resource or recovery URL: ${match[1]}`);
}
assert.match(notFound, /\*,\s*\*::before,\s*\*::after\s*\{\s*box-sizing:\s*border-box/);
assert.match(notFound, /main\s*\{[^}]*min-width:\s*0/s);

const sourceMetadata = {
  title: "ShadowPlayer Learning Data Preview: Sample Workspace",
  description: "Browse sample learning roots, edit in-memory JSON and JSONL, preview validation and recovery, and review export contents without reading or creating files.",
  canonical: `${siteRoot}app-ui/learning-data.html`,
  ogTitle: "ShadowPlayer Learning Data Preview: Sample Workspace",
  ogDescription: "Browse sample learning roots, edit in-memory JSON and JSONL, preview validation and recovery, and review export contents without reading or creating files.",
  ogUrl: `${siteRoot}app-ui/learning-data.html`,
  ogLocale: "en_US",
  twitterTitle: "ShadowPlayer Learning Data Preview: Sample Workspace",
  twitterDescription: "Browse sample learning roots, edit in-memory JSON and JSONL, preview validation and recovery, and review export contents without reading or creating files.",
  schema: JSON.stringify({ "@context": "https://schema.org", "@graph": [
    { "@type": "WebSite", "@id": `${siteRoot}#website`, name: "ShadowPlayer", url: siteRoot, inLanguage: "en" },
    { "@type": "WebPage", "@id": `${siteRoot}app-ui/learning-data.html`, url: `${siteRoot}app-ui/learning-data.html`, name: "ShadowPlayer Learning Data Preview: Sample Workspace", description: "Static source description.", inLanguage: "en", isPartOf: { "@id": `${siteRoot}#website` } },
  ] }),
};
const english = buildLocalizedMetadata({
  locale: { locale: "en", messages: {} }, pagePath: "app-ui/learning-data.html", heading: "Learning data",
  summaries: ["Learning workspace"], details: ["No device files are read or written."], source: sourceMetadata,
});
assert.deepEqual(english, sourceMetadata, "Initial English and return-to-English restore the authored source metadata exactly.");
const traditionalChinese = buildLocalizedMetadata({
  locale: { locale: "zh-Hant", messages: { "Learning data": "學習資料" } },
  pagePath: "app-ui/learning-data.html", heading: "學習資料", summaries: ["學習工作區"],
  details: ["不會讀取或寫入裝置檔案。"], currentUrl: `${sourceMetadata.canonical}?lang=zh-Hant`, source: sourceMetadata,
});
assert.equal(traditionalChinese.title, "學習資料 | ShadowPlayer", "A prefix equal to the translated heading is not repeated.");
assert.equal(traditionalChinese.canonical, `${sourceMetadata.canonical}?lang=zh-Hant`);
assert.equal(traditionalChinese.ogUrl, traditionalChinese.canonical);
assert.equal(traditionalChinese.ogTitle, traditionalChinese.title);
assert.equal(traditionalChinese.twitterTitle, traditionalChinese.title);
assert.equal(traditionalChinese.ogDescription, traditionalChinese.description);
assert.equal(traditionalChinese.twitterDescription, traditionalChinese.description);
const localizedPage = JSON.parse(traditionalChinese.schema)["@graph"].find((node) => node["@type"] === "WebPage");
assert.equal(localizedPage.url, traditionalChinese.canonical);
assert.equal(localizedPage.inLanguage, "zh-Hant");
const restoredEnglish = buildLocalizedMetadata({
  locale: { locale: "en", messages: {} }, pagePath: "app-ui/learning-data.html", heading: "Learning data",
  summaries: ["Learning workspace"], details: ["No device files are read or written."], currentUrl: sourceMetadata.canonical, source: sourceMetadata,
});
assert.deepEqual(restoredEnglish, sourceMetadata, "Switching zh-Hant → en restores title, description, OG/Twitter fields, and canonical.");
const unsyncedTranslation = buildLocalizedMetadata({
  locale: { locale: "zh-Hant", messages: { "AI assist, optional": "AI 輔助（選用）" } },
  pagePath: "app-ui/ai-assist.html", heading: "AI 輔助（選用）", summaries: ["選擇供應商並預覽合成分析。"],
  currentUrl: `${siteRoot}app-ui/ai-assist.html`, source: { ...sourceMetadata, canonical: `${siteRoot}app-ui/ai-assist.html` },
});
assert.equal(unsyncedTranslation.canonical, `${siteRoot}app-ui/ai-assist.html`, "A translated preview without a matching ?lang URL keeps the default canonical.");
assert.doesNotMatch(unsyncedTranslation.title, /AI 輔助（選用）.*AI 輔助（選用）/, "A prefix already contained in the heading is not repeated.");
assert.equal(Array.from(formatSeoDescription(["界".repeat(220)], 160)).length, 160, "SEO descriptions truncate by Unicode code point.");

const require = createRequire(import.meta.url);
const featureDetails = require("../assets/feature-details.js");
assert.equal(
  featureDetails.formatFallbackMessage("Step {step} of {count}: {label}. {message}", { step: 1, count: 3, label: "Choose a view", message: "A view is selected." }),
  "Step 1 of 3: Choose a view. A view is selected.",
  "Feature walkthrough status strings get English placeholders before an async translation loads.",
);

const placeholderSource = read("assets/system.js").match(/const PLACEHOLDER = (\/[^\n]+\/i);/)?.[1];
assert.ok(placeholderSource, "The shared placeholder guard is present.");
const slash = placeholderSource.lastIndexOf("/");
const placeholderGuard = new RegExp(placeholderSource.slice(1, slash), placeholderSource.slice(slash + 1));
assert.equal(placeholderGuard.test("Explore the ShadowPlayer interface and 17 feature walkthroughs. Every interaction is illustrative."), false, "Valid illustrative copy is not reported as a placeholder.");
assert.equal(placeholderGuard.test("This label is a placeholder."), true, "Actual placeholder text remains detectable.");

const appCss = read("app-ui/app.css");
assert.match(appCss, /\.status-pill\s*>\s*span\[aria-hidden="true"\]/, "The status dot selector is restricted to decorative icons.");
assert.doesNotMatch(appCss, /\.status-pill\s*>\s*span\s*,/, "Visible status text cannot inherit the 7px dot styling.");
assert.match(appCss, /\.status-pill\s*>\s*span:not\(\[aria-hidden="true"\]\)\s*\{[^}]*overflow-wrap:\s*anywhere/s);

const learningHtml = read("app-ui/learning-data.html");
const learningJs = read("app-ui/learning-data.mjs");
const learningCss = read("app-ui/learning-data.css");
assert.match(learningHtml, /<details\b[^>]*data-mobile-search\b[^>]*>[\s\S]*?<summary[^>]*data-help-guide="nav-data"[^>]*>Search files and folders<\/summary>[\s\S]*?class="ld-search-disclosure__content"/);
assert.match(learningJs, /matchMedia\?\.\("\(max-width: 760px\)"\)[\s\S]*?syncSearchDisclosure\(searchDisclosureMedia\.matches\)/);
assert.match(learningJs, /searchDisclosureContent\?\.contains\(document\.activeElement\)[\s\S]*?summary\?\.focus/);
assert.match(learningCss, /@media\s*\(max-width:\s*760px\)[\s\S]*?ld-search-disclosure\s*>\s*summary[^}]*min-height:\s*44px/s);
assert.match(learningCss, /ld-search-disclosure:not\(\[open\]\)[^}]*display:\s*none/);

const appHome = read("app-ui/index.html");
assert.ok(appHome.indexOf('class="home-profile-link"') < appHome.indexOf('id="home-menu"'), "The GitHub profile link is outside the six-screen menu panel.");
const homeMenu = appHome.match(/<nav\b[^>]*id="home-menu"[^>]*>([\s\S]*?)<\/nav>/i)?.[1] || "";
assert.match(homeMenu, /<a\b[^>]*href="index\.html"/, "The first app-menu destination is the Home screen.");
assert.doesNotMatch(homeMenu, /KingsleyHK0323|github\.com/i);

const mediaHandlers = [];
const mobileMedia = { matches: true, addEventListener(type, handler) { if (type === "change") mediaHandlers.push(handler); } };
const listeners = new Map();
const attrs = new Map([["aria-controls", "app-menu"], ["aria-expanded", "false"]]);
let toggleFocus = 0;
let destinationFocus = 0;
const firstDestination = { focus() { destinationFocus++; } };
const toggle = {
  hidden: false,
  addEventListener(type, handler) { listeners.set(type, handler); },
  getAttribute(name) { return attrs.get(name) ?? null; },
  setAttribute(name, value) { attrs.set(name, value); },
  focus() { toggleFocus++; },
};
const panel = { hidden: false, contains() { return false; }, querySelector(selector) { assert.equal(selector, "a[href]"); return firstDestination; } };
let documentKeydown;
const documentMock = {
  activeElement: null,
  querySelector() { return null; },
  querySelectorAll(selector) { assert.equal(selector, "[data-mobile-nav-toggle]"); return [toggle]; },
  getElementById(id) { assert.equal(id, "app-menu"); return panel; },
  addEventListener(type, handler) { if (type === "keydown") documentKeydown = handler; },
};
vm.runInNewContext(read("app-ui/mobile-nav.mjs"), { window: { matchMedia: () => mobileMedia }, document: documentMock });
listeners.get("click")();
assert.equal(panel.hidden, false);
assert.equal(destinationFocus, 1, "Opening Menu places focus on the first screen link, not the profile link.");
let escapePrevented = false;
documentKeydown({ key: "Escape", preventDefault() { escapePrevented = true; } });
assert.equal(escapePrevented, true);
assert.equal(panel.hidden, true);
assert.equal(toggleFocus, 1, "Escape restores focus to the Menu control.");

console.log(`SEO and accessibility regressions passed for ${pages.length} production pages, ${locales.length} locales, 17 walkthroughs, sitemap, 404 handling, and localized metadata restoration.`);
// Modified by: OpenAI-Codex_Website03Routes
// Modified by: OpenAI-Codex_Website01
