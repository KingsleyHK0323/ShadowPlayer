/* Offline regressions for the Windows app policy disclosure on the Website.
 * This test reads repository files only; it does not start a server or browser.
 * Signature: OpenAI-Codex; OpenAI-Codex_Cache47
 */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => fs.readFileSync(path.join(root, relative), "utf8");
const readJson = (relative) => JSON.parse(read(relative));
const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const policyKeys = Array.from({ length: 96 }, (_, index) => `p${index}`);
const sortedPolicyKeys = [...policyKeys].sort();
const appPolicyKeys = Array.from({ length: 40 }, (_, index) => `p${index + 56}`);
const retainedWebsitePolicyHashes = {
  en: "331f7a166330b52dd46e0ef08ad8722a2923ca4f15c21e8efb1db61c79b5ede9",
  "zh-Hant": "dcd1256d1acdad37149deb9f432330cd3aaf6d814d21a19e5256746d64ae3353",
  "zh-Hans": "b044ada0ca3c34d096b838fd0761db684faf8f7f8a5583ab3e3bee8b56b56f7b",
  ja: "3d60eb329e9b7bdc5264fe65e18c6f3c79c7fefa7010179fa46b3dfd82ebac65",
  ko: "7be54dda3841db22f9875670a8a9fba625d484d240ef4e9dda4c71a5bcea0b39",
  fr: "a09bf5de74bd54238be55f34be7057062cb94265abbd8c84e3160a74d2101016",
  de: "fb6aa9fd0706a42dd8ad4d0af171c3937d7a1e58b3ff3681b5da15a2142f40ee",
  es: "4f63f1e4c065783bf62e3f2862a5b31df7a8c8a3e349e59177b892e10ab62706",
  "pt-BR": "fa480f0c03081a2945771c64fbe7e6b631665800aae0269943c6eb96561ae8ef",
  it: "3661f1a01e73470fc5f48109dca9ab099d67d0587e5f926e1d333c634dc036f4",
  ru: "df44524123ef815f6b1bebe288e73919c91c320ce106a832dd4e985b5a8b132b",
  pl: "84c549c8f19ff48dc2f53ffbbb324700ce359a8423070e9ca8f76e133ef9bdc0",
  tr: "396157d0416873adbdbc5d1f7801ebf9977121d3b0c19df8fa351f19dccc977e",
  ar: "81b04b6b4a856959786ad6041789adf92a8edb75a38e7da8448a55a732b1214b",
  hi: "493a5e94aadfb4033821d17aa2a32f26aa50c3ea1991c1b51fd40b900fd5b95a",
  id: "7c47a368d00387fbe009f666a6db06dcc17bcce9f37bad96f740128f0c95c2af",
  th: "b8c7ff98b982e813e67d2b0ff042588dc4470519581cb43596a100332bd939fd",
  vi: "7b21f072b6ef9bb5262d87f4d081a1e19ee1e821b4557e04712588286de8cd8a",
};
const appUiFiles = ["index.html", "monitor.html", "teach.html", "imitate.html", "ai-assist.html", "learning-data.html"];
const appAnchors = ["app-terms", "app-privacy", "app-ip", "app-accessibility"];
const uiKeys = [
  "Windows app information",
  "Windows app policies",
  "Windows app terms",
  "Windows app privacy",
  "Windows app copyright and intellectual property",
  "Windows app accessibility",
  "This website preview is informational only. It does not show or accept the Windows app consent notice, change Windows settings, capture a game, read device files, or send an AI request.",
  "Website cookie policy",
];
const markerSequence = (value) => [...String(value).matchAll(/\[(\d+)\]|\[\/(\d+)\]/g)].map((match) => match[1] || `/${match[2]}`).join("|");

const sourcePolicy = readJson("assets/policies/en.json");
const sourceLocale = readJson("assets/locales/en.json").messages;
assert.deepEqual(Object.keys(sourcePolicy.messages).sort(), sortedPolicyKeys, "English policy catalog contains the original 56 and 40 added keys.");
assert.ok(sourcePolicy.modifiedBy?.includes("OpenAI-Codex"), "English policy catalog is signed.");
assert.deepEqual(uiKeys.filter((key) => !(key in sourceLocale)), [], "English locale source contains every new Settings label.");
assert.equal(Object.keys(sourceLocale).length, 1441, "The English locale count includes eight Windows app policy labels, 66 UX47 labels, 12 status labels, 11 journey labels and the separate capture and guide labels.");

// Preserve the original Website policy wording with per-locale hashes that work
// from a source archive and do not depend on the current Git HEAD.
for (const locale of locales) {
  const current = readJson(`assets/policies/${locale}.json`);
  assert.equal(current.locale, locale, `${locale} policy file declares the matching locale.`);
  assert.ok(current.modifiedBy?.includes("OpenAI-Codex"), `${locale} policy file is signed.`);
  assert.deepEqual(Object.keys(current.messages).sort(), sortedPolicyKeys, `${locale} policy catalog has all 96 keys.`);
  const preservedWebsiteText = Object.fromEntries(Array.from({ length: 53 }, (_, index) => `p${index + 3}`)
    .filter((key) => key !== "p23").map((key) => [key, key === "p27" ? current.messages[key].split("\n")[0] : current.messages[key]]));
  assert.match(current.messages.p27, /shadowplayer-home-panel/);
  assert.match(current.messages.p27, /shadowplayer-tour-position/);
  assert.equal(crypto.createHash("sha256").update(JSON.stringify(preservedWebsiteText)).digest("hex"),
    retainedWebsitePolicyHashes[locale], `${locale} preserves the original 52 Website policy paragraphs.`);
  for (const key of policyKeys) {
    assert.ok(current.messages[key]?.trim(), `${locale} has a non-empty policy ${key}.`);
    assert.equal(markerSequence(current.messages[key]), markerSequence(sourcePolicy.messages[key]), `${locale} preserves numbered links and emphasis in ${key}.`);
  }
  for (const key of appPolicyKeys) {
    assert.ok(current.messages[key]?.trim(), `${locale} translates Windows app policy ${key}.`);
    if (locale !== "en") assert.notEqual(current.messages[key], sourcePolicy.messages[key], `${locale} does not silently fall back to English for ${key}.`);
  }

  const localeFile = readJson(`assets/locales/${locale}.json`);
  assert.ok(localeFile.modifiedBy?.includes("OpenAI-Codex"), `${locale} locale file is signed.`);
  const messages = localeFile.messages;
  assert.deepEqual(Object.keys(messages).sort(), Object.keys(sourceLocale).sort(), `${locale} keeps exact English source-key parity.`);
  for (const key of uiKeys) {
    assert.ok(messages[key]?.trim(), `${locale} translates ${key}.`);
    if (locale !== "en") assert.notEqual(messages[key], sourceLocale[key], `${locale} does not silently fall back to English for ${key}.`);
    assert.equal(markerSequence(messages[key]), markerSequence(sourceLocale[key]), `${locale} preserves any interpolation markers in ${key}.`);
  }
}

const html = read("legal.html");
const sections = [...html.matchAll(/<section\b([^>]*)>([\s\S]*?)<\/section>/gi)];
const sectionIds = sections.map(([, attributes]) => /\bid="([^"]+)"/i.exec(attributes)?.[1]);
const expectedSections = ["terms", "privacy", "cookies", "disclaimer", "copyright", "community", "affiliate", "accessibility", ...appAnchors];
assert.deepEqual(sectionIds, expectedSections, "The eight Website policy sections remain, followed by four Windows app sections.");
const indexHtml = html.match(/<nav\b[^>]*class="policy-index"[^>]*>[\s\S]*?<\/nav>/i)?.[0] || "";
const indexTargets = [...indexHtml.matchAll(/href="#([^"]+)"/g)].map((match) => match[1]);
assert.deepEqual(indexTargets, expectedSections, "The visible policy index links directly to all 12 sections.");
assert.equal(new Set(indexTargets).size, 12, "Every policy index target is unique.");
for (const [index, [, attributes, content]] of sections.entries()) {
  const id = sectionIds[index];
  const labelledBy = /\baria-labelledby="([^"]+)"/i.exec(attributes)?.[1];
  assert.ok(labelledBy && new RegExp(`<h2\\b[^>]*\\bid="${labelledBy}"`, "i").test(content), `${id} has a valid labelled section heading.`);
}
const policyElements = [...html.matchAll(/\bdata-policy="(p\d+)"/g)].map((match) => match[1]);
assert.deepEqual([...new Set(policyElements)].sort((left, right) => Number(left.slice(1)) - Number(right.slice(1))), policyKeys, "Static HTML contains exactly one source node for each policy key.");
assert.equal(policyElements.length, policyKeys.length, "Policy keys are not duplicated in the HTML template.");
assert.match(html, /This section covers only this website and its browser features, not the Windows application\./);
assert.match(html, /<script\s+type="module"\s+src="assets\/legal\.js\?v=uxfix04-1"/);
assert.ok(read("assets/i18n.js").includes("encodeURIComponent(code)}.json?v=capturelocale52-1"), "Locale catalog requests use the current cache revision.");
assert.match(read("assets/legal.js"), /i18n\.js\?v=uxjourney03-1/, "Legal pages import the current locale module.");
assert.match(read("assets/legal.js"), /\.policy-index a, \.policy-footer nav a/);
assert.doesNotMatch(read("assets/legal.js"), /\.policy-footer nav[^\n]*setAttribute\(["']aria-label/);
assert.match(read("assets/i18n.js"), /const names = \["aria-label", "aria-valuetext", "alt", "placeholder", "title"\]/, "Settings navigation labels are localized through the shared attribute flow.");

const p82 = html.match(/<p\b[^>]*data-policy="p82"[^>]*>([\s\S]*?)<\/p>/i)?.[1] || "";
const p82Links = [...p82.matchAll(/<a\b[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi)].map((match) => ({ href: match[1], text: match[2].replace(/<[^>]*>/g, "").trim() }));
assert.equal(p82Links.length, 7, "Provider terms and privacy paragraph retains seven separate links.");
assert.equal(p82Links.find((link) => link.text === "DeepSeek Open Platform terms")?.href,
  "https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html",
  "DeepSeek terms resolve to the dedicated official Open Platform terms page.");
assert.ok(!html.includes("deepseek-terms-of-service.html"), "The generic DeepSeek terms URL is no longer referenced.");
assert.ok(p82Links.every((link) => link.href.startsWith("https://")), "Provider policy links use HTTPS.");

const p88 = html.match(/<p\b[^>]*data-policy="p88"[^>]*>([\s\S]*?)<\/p>/i)?.[1] || "";
assert.match(p88, /href="https:\/\/github\.com\/KingsleyHK0323\/ShadowPlayer\/blob\/Source_Code\/LICENSE"/);
assert.equal((p88.match(/href="https:\/\/polyformproject\.org\/licenses\/noncommercial\/1\.0\.0"/g) || []).length, 2, "The official PolyForm license URL and current license text are linked without a trailing slash.");

const appCss = read("app-ui/app.css");
assert.match(appCss, /\.settings-policy-links a\s*\{[^}]*min-height:\s*44px/s, "Windows policy links have touch-sized targets.");
const homeCss = read("app-ui/home.css");
const homeIndex = read("app-ui/index.html");
const appSettingsAnchorRule = appCss.match(/^\s*\.app-settings\s*>\s*a\s*\{([^}]*)\}/m)?.[1] || "";
const broadHomeAnchorRule = homeCss.match(/^\s*\.home-settings\s*>\s*a\s*\{([^}]*)\}/m)?.[1] || "";
const cookieAnchorRule = homeCss.match(/^\s*\.home-settings\s*>\s*a\.home-cookie-policy-link\s*\{([^}]*)\}/m)?.[1] || "";
const declaration = (rule, property) => new RegExp(`(?:^|;)\\s*${property}\\s*:\\s*([^;]+)`, "i").exec(rule)?.[1]?.trim();
assert.equal(declaration(appSettingsAnchorRule, "min-height"), "44px");
assert.equal(declaration(broadHomeAnchorRule, "min-height"), "32px", "The regression fixture retains the broad home.css override that caused the defect.");
assert.equal(declaration(cookieAnchorRule, "min-height"), "44px", "The cookie-specific selector wins over the broad 32px rule.");
assert.equal(declaration(cookieAnchorRule, "display"), "flex");
assert.equal(declaration(cookieAnchorRule, "align-items"), "center");
assert.equal(declaration(cookieAnchorRule, "font-size"), "12px");
assert.equal(declaration(cookieAnchorRule, "overflow-wrap"), "anywhere");
assert.ok((cookieAnchorRule.match(/\./g) || []).length > (broadHomeAnchorRule.match(/\./g) || []).length, "The cookie-specific selector has greater class specificity than the overriding selector.");
assert.match(homeIndex, /<a\s+class="home-cookie-policy-link"\s+href="\.\.\/legal\.html#cookies">Website cookie policy<\/a>/);
assert.match(homeIndex, /home\.css\?v=ux47-1/, "The homepage reloads the updated cascade after deployment.");
for (const file of appUiFiles) {
  const appHtml = read(`app-ui/${file}`);
  assert.match(appHtml, /<details\b(?=[^>]*\bclass="[^"]*\bapp-settings\b[^"]*")[^>]*>[\s\S]*?Windows app information[\s\S]*?<\/details>/i, `${file} exposes the information in Settings.`);
  assert.ok(appHtml.includes(uiKeys[6]), `${file} states that the browser preview does not collect Windows consent or perform app actions.`);
  const links = [...appHtml.matchAll(/<a\b[^>]*href="\.\.\/legal\.html#(app-[^"]+)"[^>]*>/gi)].map((match) => match[1]);
  assert.deepEqual(links, appAnchors, `${file} links to all four real policy sections in order.`);
  for (const anchor of appAnchors) {
    const resolved = new URL(`../legal.html#${anchor}`, `https://example.test/ShadowPlayer/app-ui/${file}`);
    assert.equal(resolved.pathname, "/ShadowPlayer/legal.html", `${file} resolves ${anchor} within the deployed project subpath.`);
    assert.equal(resolved.hash, `#${anchor}`);
  }
  assert.match(appHtml, /href="\.\.\/legal\.html#cookies">Website cookie policy<\/a>/, `${file} scopes its cookie link to Website policies.`);
  assert.match(appHtml, /app\.css\?v=20261213-app-policies-1/, `${file} loads the current policy-link styles.`);
  assert.match(appHtml, /<!-- Modified by: OpenAI-Codex -->/);
  assert.doesNotMatch(appHtml, /notice-acceptance\.json|data-windows-consent/i, `${file} does not collect Windows consent in the browser preview.`);
}

// Check the fixed journey keys without requiring translated text to differ from English.
const journeyKeys = ["Try a nine-move example","The route is a sample. Training and comparisons run here in your browser. Replay follows the recorded moves.","Try the full learning demo","What each feature does","Illustration","Working prototype","Verified in hosted tests","Not verified on real devices","The website previews use simulated actions.","The route board learns from your examples and compares your next move.","Real gameplay and physical input devices still need testing."];
for (const key of journeyKeys) {
  assert.equal(sourceLocale[key], key, "English journey source matches " + key);
  for (const locale of locales) {
    const messages = readJson("assets/locales/" + locale + ".json").messages;
    assert.ok(typeof messages[key] === "string" && messages[key].trim(), locale + " translates " + key);
  }
}

console.log(`App policy regressions passed: ${locales.length} locale catalogs, ${policyKeys.length} policy keys, 12 indexed sections, seven provider links and six Settings entry points.`);
// Modified by: OpenAI-Codex_UXWeb

// Modified by: OpenAI-Codex_GuideSync47

// Modified by: OpenAI-Codex_PolicyW02
// Modified by: OpenAI-Codex_UXJourney03

// OpenAI-Codex_Website03Cache
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_GuideLocale
// Modified by: OpenAI-Codex_DictionaryRev
