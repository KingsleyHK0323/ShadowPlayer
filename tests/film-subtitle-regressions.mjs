// Static subtitle, film-entry, and legacy-link contract checks for the published Website.
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_CaptionD15
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";

const root = new URL("../", import.meta.url);
const siteOrigin = "https://kingsleyhk0323.github.io";
const sitePath = "/ShadowPlayer/";
const localeCodes = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const captionedFilmIds = ["01-tour", "02-website", "03-trailer", "04-tutorial"];
const expectedRoutes = [
  "index.html", "guide.html", "usage-guide.html", "architecture.html", "api-docs.html", "legal.html", "installed-files.html",
  "app-ui/index.html", "app-ui/monitor.html", "app-ui/teach.html", "app-ui/imitate.html",
  "app-ui/ai-assist.html", "app-ui/learning-data.html",
  "features/nav-observe.html", "features/scope-select.html", "features/scope-boundaries.html",
  "features/mode-manual.html", "features/mode-visual-rule.html", "features/keyboard-safety.html",
  "features/nav-teach.html", "features/mode-teach.html", "features/record-demonstration.html",
  "features/nav-imitate.html", "features/mode-imitate.html", "features/imitation-preview.html",
  "features/nav-ai.html", "features/configure-ai.html", "features/nav-data.html",
  "features/load-learning-package.html", "features/export-learning-package.html"
];
const filmCopyKeys = [
  "sectionTitle", "sectionIntro", "watchFilm", "title01", "title02", "title03", "title04",
  "duration", "playerLabel", "chaptersLabel", "chapterJump", "downloadMp4", "downloadCaptions",
  "englishAudioCaptions", "retry", "loadError", "captionsError", "manifestError", "heroPlay",
  "heroPause", "speedLabel", "closePlayer", "mute", "muteShortcut", "captionLanguage"
];

function localUrl(relativePath, label = relativePath) {
  assert.equal(typeof relativePath, "string", label + " path is text");
  assert.doesNotMatch(relativePath, /^[a-z][a-z0-9+.-]*:/i, label + " is not an external URL");
  assert.doesNotMatch(relativePath, /^[\\/]|[?#\\\u0000-\u001f]/, label + " is a plain relative file path");
  for (const rawSegment of relativePath.split("/")) {
    let segment;
    try {
      segment = decodeURIComponent(rawSegment);
    } catch {
      assert.fail(label + " has valid URL encoding");
    }
    assert.ok(segment !== "." && segment !== "..", label + " has no traversal segment");
    assert.doesNotMatch(segment, /[\\/\u0000-\u001f]/, label + " has no encoded separator or control");
  }
  const url = new URL(relativePath, root);
  assert.equal(url.protocol, "file:", label + " resolves locally");
  assert.ok(url.pathname.startsWith(root.pathname), label + " stays below the Website root");
  return url;
}

async function readBytes(relativePath, label = relativePath) {
  return readFile(localUrl(relativePath, label));
}

async function readText(relativePath, label = relativePath) {
  const bytes = await readBytes(relativePath, label);
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    assert.fail(label + " is valid UTF-8");
  }
  assert.ok(Buffer.from(text, "utf8").equals(bytes), label + " round-trips as UTF-8");
  return text;
}

async function readJson(relativePath) {
  return JSON.parse(await readText(relativePath));
}

function attribute(tag, name) {
  const pattern = new RegExp("(?:^|\\s)" + name + "\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s>]+))", "i");
  const match = tag.match(pattern);
  if (!match) return null;
  return (match[1] ?? match[2] ?? match[3])
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, "\"")
    .replace(/&#39;|&apos;/g, "'");
}

function hasAttribute(tag, name) {
  return new RegExp("(?:^|\\s)" + name + "(?:\\s|=|/?>)", "i").test(tag);
}

function tagsWith(html, name, requiredAttribute) {
  const expression = new RegExp("<" + name + "\\b[^>]*>", "gi");
  return [...html.matchAll(expression)]
    .filter((match) => hasAttribute(match[0], requiredAttribute))
    .map((match) => {
      const closing = html.toLowerCase().indexOf("</" + name.toLowerCase() + ">", match.index);
      return { tag: match[0], outer: closing < 0 ? match[0] : html.slice(match.index, closing + name.length + 3) };
    });
}

async function listJavaScript(relativeDirectory) {
  const entries = await readdir(localUrl(relativeDirectory), { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const relativePath = relativeDirectory + "/" + entry.name;
    if (entry.isSymbolicLink()) assert.fail(relativePath + " is not a linked asset directory entry");
    else if (entry.isDirectory()) files.push(...await listJavaScript(relativePath));
    else if (entry.isFile() && /\.(?:js|mjs)$/i.test(entry.name)) files.push(relativePath);
  }
  return files;
}

function timestampMilliseconds(value, label) {
  const fields = value.split(":");
  assert.ok(fields.length === 2 || fields.length === 3, label + " timestamp has minutes and seconds");
  const secondsAndMillis = fields.pop().split(".");
  assert.equal(secondsAndMillis.length, 2, label + " timestamp has milliseconds");
  const seconds = Number(secondsAndMillis[0]);
  const milliseconds = Number(secondsAndMillis[1]);
  const minutes = Number(fields.pop());
  const hours = fields.length ? Number(fields.pop()) : 0;
  assert.ok([hours, minutes, seconds, milliseconds].every(Number.isFinite), label + " timestamp is finite");
  assert.ok(minutes < 60 && seconds < 60 && milliseconds < 1000, label + " timestamp fields are in range");
  return ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds;
}

function parseVtt(text, label, { requireOpenAiSignature = true } = {}) {
  assert.doesNotMatch(text, /\r(?!\n)/, label + " uses LF or CRLF line endings");
  const blocks = text.replace(/\r\n/g, "\n").split(/\n[ \t]*\n/).map((block) => block.trim()).filter(Boolean);
  assert.ok(blocks.length > 1, label + " has a header and content");
  assert.match(blocks[0], /^WEBVTT(?:[ \t].*)?$/, label + " has a WebVTT header");
  if (requireOpenAiSignature) {
    const notes = blocks.filter((block) => /^NOTE(?:[ \t]|$)/.test(block));
    assert.ok(notes.some((block) => /^NOTE(?:[ \t]|$)[^\n]*OpenAI-Codex/im.test(block)), label + " has an OpenAI-Codex NOTE signature");
  }
  const cueBlocks = blocks.filter((block) => block.split("\n").some((line) => line.includes("-->")));
  assert.ok(cueBlocks.length > 0, label + " has cue blocks");
  const cues = cueBlocks.map((block) => {
    const lines = block.split("\n");
    const timingLines = lines.filter((line) => line.includes("-->"));
    assert.equal(timingLines.length, 1, label + " has one time range per cue");
    const timingIndex = lines.indexOf(timingLines[0]);
    assert.equal(timingIndex, 1, label + " keeps a numeric cue identifier");
    const id = lines[0].trim();
    assert.match(id, /^\d+$/, label + " cue id is numeric");
    const timing = timingLines[0].trim();
    const range = timing.match(/^((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})(?:[ \t]+.*)?$/);
    assert.ok(range, label + " has millisecond-precision WebVTT timestamps");
    assert.ok(timestampMilliseconds(range[1], label) < timestampMilliseconds(range[2], label), label + " cue has positive duration");
    assert.ok(lines.slice(timingIndex + 1).join(" ").trim(), label + " cue text is present");
    return { id, timing };
  });
  assert.equal(new Set(cues.map((cue) => cue.id)).size, cues.length, label + " cue identifiers are unique");
  for (let index = 1; index < cues.length; index += 1) {
    const previousEnd = cues[index - 1].timing.split(/\s+-->\s+/)[1].split(/[ \t]/)[0];
    const currentStart = cues[index].timing.split(/\s+-->\s+/)[0];
    assert.ok(timestampMilliseconds(previousEnd, label) <= timestampMilliseconds(currentStart, label), label + " cues do not overlap");
  }
  return cues;
}

function cacheReferences(source) {
  return [...source.matchAll(/(?:\.\/)?film-strings\.json(?:\?[^\s"'`)]+)?/g)].map((match) => match[0].replace(/^\.\//, ""));
}

const manifest = await readJson("videos/manifest.json");
assert.equal(manifest.modifiedBy, "OpenAI-Codex", "Manifest records its producer");
assert.match(String(manifest.verifiedBy ?? ""), /^OpenAI-Codex(?:_[A-Za-z0-9][A-Za-z0-9-]*)+$/, "Manifest records a reviewer signature");
assert.match(String(manifest.sourceCommit ?? ""), /^[0-9a-f]{40}$/, "Manifest records a full source commit");
assert.ok(manifest.files && typeof manifest.files === "object", "Manifest provides per-file integrity metadata");
const filmStrings = await readJson("assets/film-strings.json");
assert.ok(filmStrings.messages && typeof filmStrings.messages === "object", "Film copy has locale messages");
assert.deepEqual(Object.keys(filmStrings.messages).sort(), [...localeCodes].sort(), "Film copy has the exact 18 supported locales");
const expectedKeys = [...filmCopyKeys].sort();
for (const locale of localeCodes) {
  const messages = filmStrings.messages[locale];
  assert.ok(messages && typeof messages === "object", locale + " film copy exists");
  assert.deepEqual(Object.keys(messages).sort(), expectedKeys, locale + " has the exact keys for the film player, including the mute control");
  for (const key of filmCopyKeys) {
    assert.equal(typeof messages[key], "string", locale + " has translated " + key);
    assert.ok(messages[key].trim(), locale + " has non-empty " + key);
  }
}
assert.equal(filmStrings.messages.en.captionLanguage, "Subtitle language");
assert.equal(filmStrings.messages.en.downloadCaptions, "Download subtitles");
assert.equal(filmStrings.messages.en.englishAudioCaptions, "English audio. Subtitles in 18 languages.");
assert.equal(filmStrings.messages.en.captionsError, "Subtitles could not load. Try English or download a subtitle file.");
const installedFilesHtml = await readText("installed-files.html");
const installedFilesModule = await readText("assets/installed-files.mjs");
const installedFilesStrings = await readJson("assets/installed-files-strings.json");
assert.match(installedFilesHtml, /data-film-entry="02-website"/, "Installed-files page opens the website walkthrough");
assert.match(installedFilesHtml, /assets\/installed-files\.css\?v=installed46-1/, "Installed-files page loads its scoped stylesheet");
assert.match(installedFilesHtml, /assets\/installed-files\.mjs\?v=installed46-2/, "Installed-files page loads its scoped module");
assert.match(installedFilesModule, /installed-files-strings\.json\?v=installed46-1/, "Installed-files module loads the coordinated locale catalog");
assert.equal(installedFilesStrings.version, 1, "Installed-files copy uses the supported schema version");
assert.deepEqual(Object.keys(installedFilesStrings.messages).sort(), [...localeCodes].sort(), "Installed-files copy has the exact 18 locales");
const installedFilesKeys = Object.keys(installedFilesStrings.messages.en || {}).sort();
assert.equal(installedFilesKeys.length, 65, "Installed-files copy keeps its 65-key English contract");
for (const locale of localeCodes) {
  const messages = installedFilesStrings.messages[locale];
  assert.ok(messages && typeof messages === "object", locale + " installed-files copy exists");
  assert.deepEqual(Object.keys(messages).sort(), installedFilesKeys, locale + " installed-files keys match English");
  for (const key of installedFilesKeys) {
    assert.equal(typeof messages[key], "string", locale + " has installed-files " + key);
    assert.ok(messages[key].trim(), locale + " has non-empty installed-files " + key);
  }
}

const records = manifest.videos;
assert.ok(Array.isArray(records), "Manifest video list exists");
assert.equal(records.length, 5, "Manifest still contains four captioned films and Hero");
const films = records.slice(0, 4);
assert.deepEqual(films.map((record) => record.id), captionedFilmIds, "Captioned film IDs and order stay fixed");
assert.equal(records[4].id, "05-hero", "Hero remains the fifth film");
assert.equal(records[4].vtt, null, "Hero remains without a subtitle track");
for (const record of films) {
  assert.equal(typeof record.vtt, "string", record.id + " declares its English master VTT");
  assert.doesNotMatch(record.vtt, /[?#\\]/, record.id + " manifest VTT path is not versioned");
  const masterLabel = record.id + " English VTT";
  const masterBytes = await readBytes("videos/" + record.vtt, masterLabel);
  let masterText;
  try {
    masterText = new TextDecoder("utf-8", { fatal: true }).decode(masterBytes);
  } catch {
    assert.fail(masterLabel + " is valid UTF-8");
  }
  assert.ok(Buffer.from(masterText, "utf8").equals(masterBytes), masterLabel + " round-trips as UTF-8");
  const masterMetadata = manifest.files[record.vtt];
  assert.ok(masterMetadata && typeof masterMetadata === "object", masterLabel + " has manifest integrity metadata");
  assert.equal(masterMetadata.bytes, masterBytes.byteLength, masterLabel + " byte count matches the manifest");
  assert.match(String(masterMetadata.sha256 ?? ""), /^[0-9a-f]{64}$/, masterLabel + " has a lowercase SHA-256");
  assert.equal(createHash("sha256").update(masterBytes).digest("hex"), masterMetadata.sha256, masterLabel + " bytes match the manifest SHA-256");
  const master = parseVtt(masterText, masterLabel, { requireOpenAiSignature: false });
  for (const locale of localeCodes) {
    const path = locale === "en" ? "videos/" + record.vtt : "assets/film-captions/" + record.id + "/" + locale + ".vtt";
    const translated = locale === "en"
      ? master
      : parseVtt(await readText(path, record.id + " " + locale + " VTT"), record.id + " " + locale + " VTT");
    assert.deepEqual(translated, master, record.id + " " + locale + " retains cue IDs and exact timecodes");
  }
}
assert.equal(films.length * localeCodes.length, 72, "Four films provide 18 subtitle files each");

const sitemap = await readText("sitemap.xml");
const routes = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/gi)].map((match) => {
  const url = new URL(match[1]);
  assert.equal(url.origin, siteOrigin, "Sitemap entry stays on the official origin");
  assert.ok(url.pathname.startsWith(sitePath), "Sitemap entry stays under the Website project path");
  const relative = url.pathname.slice(sitePath.length);
  return !relative || relative.endsWith("/") ? relative + "index.html" : relative;
});
assert.deepEqual([...routes].sort(), [...expectedRoutes].sort(), "Sitemap covers the fixed 30 published pages");
assert.equal(new Set(routes).size, 30, "Sitemap routes are unique");

const localeSet = new Set(localeCodes);
function assertSafeFilmLink(route, entry, expectedFilm) {
  const tag = entry.tag;
  const href = attribute(tag, "href");
  assert.ok(href, route + " film entry has an href");
  assert.doesNotMatch(href, /^[a-z][a-z0-9+.-]*:/i, route + " film entry is not external");
  assert.doesNotMatch(href, /^[\\/]|[\\\u0000-\u001f]/, route + " film entry is relative and clean");
  const depth = route.includes("/") ? route.split("/").length - 1 : 0;
  const homePath = "../".repeat(depth) + "index.html";
  assert.equal(href.split(/[?#]/, 1)[0], homePath, route + " uses the direct relative path to the home page");
  assert.equal(attribute(tag, "data-film-entry-home"), homePath, route + " declares the validated home route");
  assert.equal(attribute(tag, "data-film-entry"), expectedFilm, route + " declares its expected film");
  const resolved = new URL(href, new URL(sitePath + route, siteOrigin));
  assert.equal(resolved.origin, siteOrigin, route + " film entry stays same-origin");
  assert.ok(resolved.pathname === sitePath || resolved.pathname === sitePath + "index.html", route + " film entry reaches the home page");
  assert.equal(resolved.hash, "#films", route + " film entry targets the film library");
  assert.deepEqual(resolved.searchParams.getAll("film"), [expectedFilm], route + " selects one expected film");
  assert.deepEqual(resolved.searchParams.getAll("t"), ["0"], route + " opens the selected film at zero");
  const languages = resolved.searchParams.getAll("lang");
  assert.deepEqual(languages, ["en"], route + " keeps a supported English no-script fallback locale");
  assert.deepEqual([...resolved.searchParams.keys()].sort(), ["film", "lang", "t"], route + " has only film, time, and locale values");
  const labelMatch = entry.outer.match(/<span\b[^>]*\bdata-film-entry-label\b[^>]*>([\s\S]*?)<\/span>/i);
  assert.ok(labelMatch, route + " has a translated label span");
  assert.ok(labelMatch[1].replace(/<[^>]*>/g, "").trim(), route + " has readable replacement link text");
  const labelTag = labelMatch[0].slice(0, labelMatch[0].indexOf(">") + 1);
  assert.doesNotMatch(labelTag, /\bhidden\b|aria-hidden\s*=\s*["']true/i, route + " exposes its translated label");
  assert.equal(hasAttribute(tag, "hidden"), false, route + " entry is not hidden");
  assert.notEqual(attribute(tag, "aria-hidden"), "true", route + " entry is exposed to assistive technology");
  assert.doesNotMatch(tag, /style\s*=\s*["'][^"']*display\s*:\s*none/i, route + " entry is not hidden inline");
}

for (const route of expectedRoutes) {
  const html = await readText(route);
  const assetTags = [...html.matchAll(/<(?:script|link)\b[^>]*>/gi)].map((match) => match[0]);
  const expectedModulePath = route === "index.html"
    ? "assets/films.mjs"
    : (route.includes("/") ? "../assets/film-links.mjs" : "assets/film-links.mjs");
  const filmModuleTags = [...html.matchAll(/<script\b[^>]*>/gi)].map((match) => match[0])
    .filter((tag) => attribute(tag, "src")?.startsWith(expectedModulePath));
  assert.equal(filmModuleTags.length, 1, route + " loads its one film module");
  assert.equal(attribute(filmModuleTags[0], "type"), "module", route + " loads the film module as an ES module");
  const expectedModuleVersion = route === "index.html" ? "dev52-film-1" : "film44-gain12";
  assert.equal(attribute(filmModuleTags[0], "src"), expectedModulePath + "?v=" + expectedModuleVersion,
    route + " loads the current version of its film module");
  for (const tag of assetTags) {
    assert.doesNotMatch(tag, /assets\/tour\.(?:js|css)(?:[?#"'\s>])/i, route + " no longer loads the old tour assets");
  }
  assert.doesNotMatch(html, /\bdata-tour-start\b|\bdata-tour-dialog\b/, route + " has no old tour entry or dialog");
  if (route === "index.html") {
    const jumps = tagsWith(html, "a", "data-film-jump");
    assert.equal(jumps.length, 1, "Homepage has one film-library CTA");
    assert.equal(attribute(jumps[0].tag, "href"), "#films", "Homepage CTA jumps directly to the film library");
    const homepageFilmHashLinks = tagsWith(html, "a", "href")
      .filter((item) => attribute(item.tag, "href") === "#films");
    assert.equal(homepageFilmHashLinks.length, 1, "Homepage has one unique fragment link to the film library");
    const homepageIds = [...html.matchAll(/<[^>]+\bid\s*=\s*["']([^"']+)["'][^>]*>/gi)].map((match) => match[1]);
    assert.equal(new Set(homepageIds).size, homepageIds.length, "Homepage element IDs are unique");
    const filmTargets = tagsWith(html, "section", "id")
      .filter((item) => attribute(item.tag, "id") === "films");
    assert.equal(filmTargets.length, 1, "Film-library fragment target exists exactly once");
    const jumpLabels = tagsWith(jumps[0].outer, "span", "data-film-copy");
    assert.equal(jumpLabels.length, 1, "Homepage CTA has one translated title span");
    assert.equal(attribute(jumpLabels[0].tag, "data-film-copy"), "sectionTitle",
      "Homepage CTA child span uses the shared translated title key");
    const jumpInner = jumps[0].outer.replace(/^<a\b[^>]*>/i, "").replace(/<\/a>\s*$/i, "").trim();
    assert.equal(jumpLabels[0].outer.trim(), jumpInner, "Translated title is the CTA's direct and only child");
    const jumpLabelText = jumpLabels[0].outer.replace(/<[^>]*>/g, "").trim();
    assert.ok(jumpLabelText, "Homepage CTA translated title is non-empty");
    assert.equal(jumpLabelText, filmStrings.messages.en.sectionTitle, "Homepage CTA starts with the English master title");
    assert.doesNotMatch(jumpLabels[0].tag, /\bhidden\b|aria-hidden\s*=\s*["']true/i,
      "Homepage CTA title span is visible and exposed");
    assert.doesNotMatch(jumpLabels[0].tag, /style\s*=\s*["'][^"']*display\s*:\s*none/i,
      "Homepage CTA title span is not hidden inline");
    assert.equal(hasAttribute(jumps[0].tag, "hidden"), false, "Homepage CTA is not hidden");
    assert.notEqual(attribute(jumps[0].tag, "aria-hidden"), "true", "Homepage CTA is exposed to assistive technology");
    assert.equal(tagsWith(html, "a", "data-film-entry").length, 0, "Homepage does not duplicate its entry");
  } else {
    const entries = tagsWith(html, "a", "data-film-entry");
    assert.equal(entries.length, 1, route + " has one visible replacement film entry");
    const expectedFilm = route === "usage-guide.html" || route.startsWith("app-ui/") || route.startsWith("features/")
      ? "04-tutorial"
      : "02-website";
    assertSafeFilmLink(route, entries[0], expectedFilm);
  }
}

const indexHtml = await readText("index.html");
const playerModule = await readText("assets/films.mjs");
const filmLinksModule = await readText("assets/film-links.mjs");
assert.match(indexHtml, /<select\b[^>]*data-film-caption-language\b[^>]*>[\s\S]*?<\/select>/i, "Player provides a subtitle-language select");
const selectorMatch = indexHtml.match(/<select\b[^>]*data-film-caption-language\b[^>]*>([\s\S]*?)<\/select>/i);
assert.ok(selectorMatch);
const selectorValues = [...selectorMatch[1].matchAll(/<option\b[^>]*\bvalue\s*=\s*["']([^"']+)["'][^>]*>/gi)].map((match) => match[1]);
assert.deepEqual(selectorValues, localeCodes, "Subtitle selector lists all 18 locales in stable order");
assert.equal([...indexHtml.matchAll(/<track\b[^>]*data-film-track\b/gi)].length, 1, "Player keeps one native subtitle track");
assert.match(indexHtml, /<track\b[^>]*data-film-track\b[^>]*\bsrclang\s*=\s*["']en["']/i, "Native track starts with English captions");
const vttDownloads = tagsWith(indexHtml, "a", "data-film-download").filter((item) => attribute(item.tag, "data-film-download") === "vtt");
assert.equal(vttDownloads.length, 1, "Player has one subtitle download link");
assert.ok(hasAttribute(vttDownloads[0].tag, "download"), "Subtitle download uses the native download attribute");

const muteControls = tagsWith(indexHtml, "button", "data-film-mute");
assert.equal(muteControls.length, 1, "Player has one mute toggle");
assert.equal(attribute(muteControls[0].tag, "data-film-copy"), "mute", "Mute uses translated button text");
assert.equal(attribute(muteControls[0].tag, "aria-pressed"), "false", "Mute begins with an unpressed toggle");
assert.match(indexHtml, /<video\b[^>]*\bdata-film-video\b[^>]*\baria-keyshortcuts="M"[^>]*\baria-describedby="film-mute-shortcut"/,
  "The video exposes its focused shortcut and description");
assert.match(indexHtml, /<p\b[^>]*\bid="film-mute-shortcut"[^>]*\bdata-film-copy="muteShortcut"/,
  "The shortcut description is visible and localizable");

const javascriptFiles = await listJavaScript("assets");
const filmCopyReferences = [];
for (const path of javascriptFiles) {
  const source = await readText(path);
  for (const reference of cacheReferences(source)) filmCopyReferences.push({ path, reference });
}
assert.equal(filmCopyReferences.length, 2, "Exactly two JavaScript modules reference the shared film-copy JSON");
assert.ok(filmCopyReferences.some((item) => item.path === "assets/films.mjs"), "Film player is one film-copy consumer");
for (const item of filmCopyReferences) {
  const revision = item.path === "assets/films.mjs" ? "uxfix06-1" : "film44-gain12";
  assert.equal(item.reference, "film-strings.json?v=" + revision, item.path + " uses its exact copy revision");
}

const cacheSetDeclarations = [...playerModule.matchAll(/(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*new Set\(\[([^\]]*)\]\)/g)].map((match) => ({
  name: match[1],
  ids: [...match[2].matchAll(/["']([^"']+)["']/g)].map((item) => item[1]).sort()
}));
const expectedAudioIds = ["01-tour", "02-website", "03-trailer", "04-tutorial"].sort();
const audioCacheSet = cacheSetDeclarations.find((set) => set.ids.join("|") === expectedAudioIds.join("|"));
assert.ok(audioCacheSet, "MP4 cache scope contains exactly the four audio film IDs");
const safeAssetStart = playerModule.indexOf("function safeAsset(value, baseUrl)");
const safeAssetEnd = playerModule.indexOf("\n  function normalizeVideo", safeAssetStart);
assert.ok(safeAssetStart >= 0 && safeAssetEnd > safeAssetStart, "Safe asset validation has a bounded source block");
const safeAssetSource = playerModule.slice(safeAssetStart, safeAssetEnd);
assert.match(safeAssetSource, /url\.origin\s*!==\s*location\.origin/, "Runtime film assets reject cross-origin URLs");
assert.match(safeAssetSource, /url\.username\s*\|\|\s*url\.password\s*\|\|\s*url\.search\s*\|\|\s*url\.hash/,
  "Runtime film assets reject credentials, preexisting query values, and fragments");
assert.match(safeAssetSource, /url\.pathname\.startsWith\(siteRoot\.pathname\)/, "Runtime film assets stay under the project path");
const normalizeStart = playerModule.indexOf("function normalizeVideo(record)");
const normalizeEnd = playerModule.indexOf("\n  async function readJson", normalizeStart);
assert.ok(normalizeStart >= 0 && normalizeEnd > normalizeStart, "Manifest normalization has a bounded source block");
const normalizeSource = playerModule.slice(normalizeStart, normalizeEnd);
const captionStart = playerModule.indexOf("function captionUrl(record, language = selectedCaptionLocale())");
const captionEnd = playerModule.indexOf("\n  function syncCaptionLanguageControl", captionStart);
assert.ok(captionStart >= 0 && captionEnd > captionStart, "Caption URL selection has a bounded source block");
const captionSource = playerModule.slice(captionStart, captionEnd);
const versionMutations = [...playerModule.matchAll(/searchParams\.set\(\s*["']v["']/g)];
assert.equal(versionMutations.length, 2, "Exactly two runtime cache-version mutations exist for MP4 and approved English VTT URLs");
assert.match(normalizeSource, /safeAsset\(record\.src,\s*manifestUrl\)/, "MP4 source is same-origin validated before caching");
assert.match(normalizeSource, /safeAsset\(record\.vtt,\s*manifestUrl\)/, "English master VTT is same-origin validated during manifest normalization");
assert.match(normalizeSource, /if\s*\(src\s*&&\s*[A-Za-z_$][\w$]*\.has\(record\.id\)\)\s*src\.searchParams\.set\(\s*["']v["']\s*,\s*["']film44-gain12["']\s*\)/,
  "Only the four-ID audio allowlist versions an already validated MP4 source");
assert.ok(normalizeSource.includes(audioCacheSet.name + ".has(record.id)"),
  "The exact four-audio-film allowlist gates MP4 cache versioning");
assert.ok(normalizeSource.indexOf("safeAsset(record.src, manifestUrl)") < normalizeSource.indexOf("src.searchParams.set"),
  "MP4 cache version is applied only after safeAsset validation");
assert.match(captionSource, /language\s*===\s*["']en["']/, "English caption cache behavior is isolated from translations");
assert.match(captionSource, /\[["']01-tour["']\s*,\s*["']02-website["']\s*,\s*["']04-tutorial["']\]\s*\.includes\(record\.id\)/,
  "Only English VTTs for 01, 02, and 04 receive a cache version");
assert.match(captionSource, /new URL\(record\.vtt\.href\)/, "Versioned English VTT is derived from the validated manifest URL");
assert.match(captionSource, /versioned\.searchParams\.set\(\s*["']v["']\s*,\s*["']film44-gain12["']\s*\)/,
  "Only the cloned English VTT URL receives the cache query");
assert.match(captionSource, /return record\.vtt/, "03 trailer English VTT remains the validated unversioned manifest URL");
assert.match(captionSource, /return new URL\(`film-captions\/\$\{record\.id\}\/\$\{language\}\.vtt`,\s*new URL\(["']\.\/["'],\s*import\.meta\.url\)\)/,
  "Translated VTT URLs use the fixed same-origin locale path without a cache query");
const englishCaptionBranch = captionSource.indexOf('if (language === "en")');
const englishAllowlistBranch = captionSource.indexOf('["01-tour", "02-website", "04-tutorial"]', englishCaptionBranch);
const englishVersionMutation = captionSource.indexOf('versioned.searchParams.set("v", "film44-gain12")');
const unversionedEnglishReturn = captionSource.indexOf("return record.vtt", englishAllowlistBranch);
const localizedCaptionReturn = captionSource.indexOf("return new URL(`film-captions/", unversionedEnglishReturn);
assert.ok(englishCaptionBranch >= 0 && englishAllowlistBranch > englishCaptionBranch &&
  englishVersionMutation > englishAllowlistBranch && unversionedEnglishReturn > englishVersionMutation &&
  localizedCaptionReturn > unversionedEnglishReturn,
  "English cache versioning and translated VTT paths remain in separate branches");
assert.ok(versionMutations.some((match) => match.index >= normalizeStart && match.index < normalizeEnd),
  "The MP4 cache mutation is inside normalized same-origin source handling");
assert.ok(versionMutations.some((match) => match.index >= captionStart && match.index < captionEnd),
  "The English VTT cache mutation is inside caption URL selection");
assert.match(playerModule, /film44-gain12/, "Runtime asset URLs use the coordinated cache version");
assert.match(playerModule, /safeAsset\(record\.poster,\s*manifestUrl\)/, "Poster URL remains independently validated");
assert.match(playerModule, /safeAsset\(record\.chapters,\s*manifestUrl\)/, "Chapter URL remains independently validated");
assert.doesNotMatch(JSON.stringify(manifest), /film44-gain12/, "Manifest URLs and metadata remain unchanged");
assert.ok(records.every((record) => !/[?#]/.test(record.src)), "Manifest MP4 source URLs remain unversioned");
assert.ok(records.every((record) => !/[?#]/.test(record.poster || "")), "Poster URLs remain unversioned");
assert.ok(records.slice(0, 4).every((record) => !/[?#]/.test(record.vtt || "")), "English master VTT paths remain unversioned in the manifest");
assert.ok(records.every((record) => !/[?#]/.test(record.chapters || "")), "Chapter URLs remain unversioned");
assert.ok(!records[4].webm || !/[?#]/.test(records[4].webm), "Hero WebM URL remains unchanged");

assert.match(indexHtml, /captionLanguage/, "The selector uses the shared translated language label");
assert.match(playerModule, /englishFallback/, "Player has a local English fallback catalog");
for (const fallbackText of [
  "Subtitle language",
  "Download subtitles",
  "English audio. Subtitles in 18 languages.",
  "Subtitles could not load. Try English or download a subtitle file."
]) assert.ok(playerModule.includes(fallbackText), "English fallback contains: " + fallbackText);
assert.match(playerModule, /record\.vtt/, "Selected film subtitle URLs come from the validated manifest record");
assert.match(playerModule, /srclang/, "Selected native track language is updated");
assert.match(playerModule, /\.label\s*=|label\s*:/, "Selected native track label is updated");
assert.match(playerModule, /data-film-download/, "Subtitle download control stays synchronized with the selected film");
assert.match(playerModule, /\.download\s*=|setAttribute\(\s*["'']download["'']/, "Subtitle download filename follows the selected VTT");
assert.match(playerModule, /(?:\$\{(?:record\.)?id\}\.\$\{(?:locale|language)\}\.vtt)|(?:(?:record\.)?id\s*\+\s*["'']\.["'']\s*\+\s*(?:locale|language)\s*\+\s*["'']\.vtt["''])/, "Localized subtitle filename uses id.locale.vtt");
assert.match(playerModule, /basename|\.pathname|\.split\(\s*["'']\/["'']\s*\)/i, "English subtitle filename stays the master basename");
assert.match(playerModule, /(?:ui\.)?track\.src\s*=/, "Selected VTT is assigned to the native track");
assert.match(playerModule, /download/, "Subtitle download uses a native downloadable asset");
assert.match(playerModule, /film-captions/, "Translated VTT files use the local caption directory");
assert.match(playerModule, /textTracks|\.mode\b/, "Caption switching reads native track state");
const activeTrackStart = playerModule.indexOf("function activeCaptionTrack()");
const activeTrackEnd = playerModule.indexOf("\n  function rememberCaptionMode()", activeTrackStart);
assert.ok(activeTrackStart >= 0 && activeTrackEnd > activeTrackStart,
  "Caption mode capture has a bounded active-track ownership check");
const activeTrackSource = playerModule.slice(activeTrackStart, activeTrackEnd);
assert.match(activeTrackSource, /!state\.selectedId/, "No pre-selection placeholder track can become a caption preference");
assert.match(activeTrackSource, /state\.selectedRecord\?\.id\s*!==\s*state\.selectedId/,
  "Only the currently selected film may own the native track");
assert.match(activeTrackSource, /track\.hasAttribute\(["']data-film-track["']\)/,
  "The recorded node must be the player's film track");
assert.match(activeTrackSource, /ui\.video\.contains\(track\)/, "The selected video must own the track node");
assert.match(activeTrackSource, /!track\.hasAttribute\(["']src["']\)\s*\|\|\s*!track\.src/,
  "A missing subtitle source cannot be recorded as a preference");
assert.match(activeTrackSource, /captionUrl\(state\.selectedRecord,\s*track\.srclang\)/,
  "Track language must resolve through the current film's safe caption URL");
assert.match(activeTrackSource, /source\?\.href\s*===\s*track\.src/,
  "Only the exact validated source assigned to this track is accepted");
const rememberStart = playerModule.indexOf("function rememberCaptionMode()");
const rememberEnd = playerModule.indexOf("\n  function captionUrl(", rememberStart);
assert.ok(rememberStart >= 0 && rememberEnd > rememberStart, "Native caption mode recording remains bounded");
const rememberSource = playerModule.slice(rememberStart, rememberEnd);
assert.match(rememberSource, /activeCaptionTrack\(\)/, "Mode capture uses the validated active owner");
assert.match(rememberSource, /["']disabled["']\s*,\s*["']hidden["']\s*,\s*["']showing["']/,
  "Only the three native subtitle modes are retained");
assert.match(rememberSource, /mode\s*===\s*["']disabled["']\s*&&\s*track\.default\s*&&\s*track\.readyState\s*!==\s*2/,
  "A transient disabled default before the track loads does not replace the default preference");
assert.ok(rememberSource.indexOf("track.readyState !== 2") < rememberSource.indexOf("state.captionMode = mode"),
  "The initial default guard runs before storing native mode");
assert.match(playerModule, /captionMode:\s*null/, "A first-open placeholder does not initialize a disabled preference");
const replaceStart = playerModule.indexOf("function replaceTrack(");
const replaceEnd = playerModule.indexOf("\n  function tryPlaySelected(", replaceStart);
assert.ok(replaceStart >= 0 && replaceEnd > replaceStart, "Native track replacement remains bounded");
const replaceSource = playerModule.slice(replaceStart, replaceEnd);
assert.match(replaceSource, /state\.selectedId\s*===\s*record\.id\)\s*rememberCaptionMode\(\)/,
  "Same-film language replacement records its current user mode first");
assert.match(replaceSource, /const previousMode\s*=\s*\[["']disabled["']\s*,\s*["']hidden["']\s*,\s*["']showing["']\]\s*\.includes\(state\.captionMode\)/,
  "Replacement uses the validated remembered mode, not an unrelated old track");
assert.match(replaceSource, /track\.default\s*=\s*previousMode\s*!==\s*["']disabled["']/,
  "An explicitly disabled native CC choice stays disabled on the replacement track");
assert.match(replaceSource, /track\.track\.mode\s*=\s*previousMode/,
  "Replacement restores hidden or showing native caption mode");
const switchStart = playerModule.indexOf("async function selectFilm(");
const switchEnd = playerModule.indexOf("\n  function closePlayer(", switchStart);
assert.ok(switchStart >= 0 && switchEnd > switchStart, "Film switching mode capture remains bounded");
const switchSource = playerModule.slice(switchStart, switchEnd);
const switchCapture = switchSource.indexOf("rememberCaptionMode()");
const switchSelection = switchSource.indexOf("state.selectedId = id");
assert.ok(switchCapture >= 0 && switchSelection > switchCapture,
  "The old active track is captured before the selected film owner changes");
const closeStart = playerModule.indexOf("function closePlayer(");
const closeEnd = playerModule.indexOf("\n  async function loadManifest(", closeStart);
assert.ok(closeStart >= 0 && closeEnd > closeStart, "Player close mode capture remains bounded");
const closeSource = playerModule.slice(closeStart, closeEnd);
const closeCapture = closeSource.indexOf("rememberCaptionMode()");
const closeOwnerClear = closeSource.indexOf("state.selectedId = null");
const closeSourceRemoval = closeSource.indexOf('ui.track.removeAttribute("src")');
const closeLoad = closeSource.indexOf("ui.video.load()");
assert.ok(closeCapture >= 0 && closeOwnerClear > closeCapture && closeSourceRemoval > closeOwnerClear && closeLoad > closeSourceRemoval,
  "Close captures the real mode before owner/source removal and video.load()");
assert.match(playerModule, /captionsError/, "Subtitle failures retain a translated recovery message");

assert.match(playerModule, /URLSearchParams/, "Legacy links are parsed with URL parameters");
const migrationStart = playerModule.indexOf("function migrateLegacyTourUrl()");
const migrationEnd = playerModule.indexOf("\n  ui.cards.forEach", migrationStart);
assert.ok(migrationStart >= 0 && migrationEnd > migrationStart, "Legacy URL migration has a bounded source block");
const migrationSource = playerModule.slice(migrationStart, migrationEnd);
assert.match(migrationSource, /\.getAll\(\s*["']tour["']\s*\)/, "Legacy mode is checked for duplicate values");
assert.match(migrationSource, /\.getAll\(\s*["']t["']\s*\)/, "Legacy time is checked for duplicate values");
assert.match(migrationSource, /\.getAll\(\s*["']lang["']\s*\)/, "Legacy locale is checked for duplicate values");
assert.match(migrationSource, /params\.has\(\s*["']film["']\s*\)/, "An existing new-film URL takes precedence over legacy migration");
assert.ok(migrationSource.indexOf('params.has("film")') < migrationSource.indexOf('params.getAll("tour")'),
  "A selected new film returns before legacy URL validation");
assert.match(migrationSource, /\.set\(\s*["']film["']\s*,/, "Migration selects the mapped film");
assert.match(migrationSource, /\.set\(\s*["']t["']\s*,\s*["']0["']\s*\)/, "Migration opens the selected film paused at zero");
assert.match(migrationSource, /next\.searchParams\.set\(\s*["']lang["']\s*,\s*language\s*\)/,
  "Legacy migration preserves the explicit supported language");
assert.match(migrationSource, /history\.replaceState/, "Legacy links migrate without adding a history entry");
assert.match(filmLinksModule, /supportedLocales/, "Film links use the fixed 18-language allowlist");
assert.match(filmLinksModule, /new URL\(homeRel,\s*document\.baseURI\)/, "Translated film links resolve against the current route");
assert.match(filmLinksModule, /target\.origin\s*!==\s*location\.origin/, "Translated film links reject a different origin");
assert.match(filmLinksModule, /target\.pathname\s*!==\s*expected\.pathname/, "Translated film links validate the exact home path");
assert.match(filmLinksModule, /data-film-entry-label/, "Inner-page labels use the dedicated translated span");
assert.match(filmLinksModule, /label\.textContent\s*=\s*title/, "Inner-page translation updates only the label span");
assert.match(filmLinksModule, /entry\.setAttribute\(\s*["']href["']\s*,\s*`\$\{homeRel\}\?film=\$\{film\}&t=0&lang=\$\{encodeURIComponent\(locale\)\}#films`\)/,
  "Translated inner-page links keep the safe home route, selected film, zero seek, and explicit locale");
assert.match(playerModule, /data-film-entry|data-film-jump/, "Player code synchronizes replacement film entries");
assert.doesNotMatch(playerModule, /createGain\s*\(|new\s+GainNode\s*\(/, "The website player adds no second fixed audio attenuation stage");
for (const value of ["tour", "full", "teaser", "trailer", "01-tour", "03-trailer", "film", "t", "lang"]) {
  assert.ok(playerModule.includes("\"" + value + "\""), "Legacy migration covers " + value);
}

console.log("Static film subtitle, provenance, safe-link, and migration contracts: four hash-verified English masters, 68 NOTE-signed translations, 72 VTTs, 30 routes.");
// Modified by: OpenAI-Codex_Film30D15
// Modified by: OpenAI-Codex_Website01

// OpenAI-Codex_Website03

// OpenAI-Codex_UXFix06_W03

const focusHelperStart = playerModule.indexOf("function focusInView(element)");
const focusHelperEnd = playerModule.indexOf("\n  function setPlayerSources(", focusHelperStart);
assert.ok(focusHelperStart >= 0 && focusHelperEnd > focusHelperStart, "The shared focus helper remains bounded");
const focusHelper = playerModule.slice(focusHelperStart, focusHelperEnd);
assert.match(focusHelper, /navPosition === "fixed" \|\| navPosition === "sticky"/, "Focus accounts for the navigation bar");
assert.match(focusHelper, /visibleTop[\s\S]*visibleBottom[\s\S]*window\.scrollTo/, "Focus scrolls only within the usable viewport");
assert.match(focusHelper, /element\.focus\(\{ preventScroll: true \}\)/, "The browser cannot undo the explicit scroll");
assert.match(closeSource, /if \(restoreFocus\) focusInView\(ui\.cards\.find\(/, "Closing returns focus to the selected card in view");
const manifestStart = playerModule.indexOf("async function loadManifest(");
const manifestEnd = playerModule.indexOf("\n  async function loadMessages(", manifestStart);
assert.ok(manifestStart >= 0 && manifestEnd > manifestStart, "Manifest recovery remains bounded");
const manifestSource = playerModule.slice(manifestStart, manifestEnd);
assert.match(manifestSource, /const restoreRetryFocus = ui\.retry && document\.activeElement === ui\.retry && document\.visibilityState === "visible"/,
  "Recovery only restores focus while the visible retry still owns it");
assert.match(manifestSource, /if \(restoreRetryFocus\) \{[\s\S]*?focusInView\(card \|\| ui\.cards\[0\]\)/,
  "Successful recovery returns to the linked or first film card");
const filmCss = await readFile(new URL("../assets/films.css", import.meta.url), "utf8");
assert.match(filmCss, /\.film-card \{[^}]*scroll-margin-block-start: calc\(var\(--nav, 0px\) \+ 16px\)/,
  "Native card navigation leaves space for the fixed header");
assert.match(filmCss, /\.film-card \{[^}]*scroll-margin-block-end: 16px/, "Card focus retains a lower margin");

// OpenAI-Codex_Website01_Dev52
// OpenAI-Codex_Website03
// English film shares must survive locale initialization and link localization.
const shareI18n = await readText("assets/i18n.js");
for (const fragment of [
  'const shareFilmIds = new Set(["01-tour", "02-website", "03-trailer", "04-tutorial"])',
  'url.origin === websiteRoot.origin',
  'url.pathname === websiteRoot.pathname || url.pathname === new URL("index.html", websiteRoot).pathname',
  'home && shareFilmIds.has(url.searchParams.get("film"))',
  'if (code === "en" && hasFilmShare(currentUrl)) currentUrl.searchParams.set(localeQueryKey, "en");',
  'else if (code === "en") currentUrl.searchParams.delete(localeQueryKey);',
  'preserveEnglishFilmHref(localizedHref, currentRequestedLocale)',
  'preserveEnglishFilmHref(localizedHref, code)',
  'if (!hasFilmShare(url)) return href;',
  'url.searchParams.set(localeQueryKey, "en");',
]) assert.ok(shareI18n.includes(fragment), "English film share contract: " + fragment);

assert.match(indexHtml, /assets\/films\.css\?v=dev52-film-1["']/, "Homepage film stylesheet uses the coordinated revision");
// Modified by: OpenAI-Codex_Website01_Dev52
