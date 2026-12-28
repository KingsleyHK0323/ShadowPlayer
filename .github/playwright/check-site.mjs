// OpenAI-Codex_NavD17
// OpenAI-Codex_NavD18
// OpenAI-Codex_CheckSite46c
import { createHash } from "node:crypto";
import { appendFile, readFile } from "node:fs/promises";
import { chromium, firefox, webkit } from "playwright";
import { checkInstalledFiles, openLocalePicker } from "./check-installed-files.mjs";

const FIXED_BASE_URL = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const BASE_URL = new URL(FIXED_BASE_URL);
const FILM_ASSET_PATHS = {
  strings: new URL("assets/film-strings.json", BASE_URL).pathname,
  home: new URL("assets/films.mjs", BASE_URL).pathname,
  entry: new URL("assets/film-links.mjs", BASE_URL).pathname,
};
const HOME_FILM_REVISION = "dev52-film-1";
const HOME_FILM_STRINGS_REVISION = "uxfix06-1";
const ENTRY_FILM_REVISION = "film44-gain12";
const HERO_WEBM_PATH = "05-hero/shadowplayer_05_hero-loop_v1.webm";
const HERO_WEBM_URL = new URL(`videos/${HERO_WEBM_PATH}`, BASE_URL).href;
const TOUR_MP4_PATH = "01-tour/shadowplayer_01_project-tour_v1.mp4";
const TOUR_MP4_URL = new URL(`videos/${TOUR_MP4_PATH}?v=film44-gain12`, BASE_URL).href;
// The source MP4 declares AVC High@4.2 and AAC LC.
const TOUR_MP4_MIME = 'video/mp4; codecs="avc1.64002A, mp4a.40.2"';
const NAVIGATION_TIMEOUT_MS = 12_000;
const NAVIGATION_READY_TIMEOUT_MS = 4_000;
const TOUR_MP4_READY_TIMEOUT_MS = 12_000;
const NAVIGATION_PAINT_TIMEOUT_MS = 1_500;
const SUITE_TIME_LIMIT_MS = 22 * 60 * 1_000;
const startedAt = Date.now();
let heroWebmVerificationPromise;
let tourMp4VerificationPromise;
let filmStringsDocumentPromise;

if (BASE_URL.protocol !== "https:" || !BASE_URL.pathname.endsWith("/")) {
  throw new Error("The target must be the fixed HTTPS GitHub Pages URL with a trailing slash.");
}

const EXPECTED_ROUTES = [
  "./",
  "api-docs.html",
  "architecture.html",
  "guide.html",
  "installed-files.html",
  "legal.html",
  "usage-guide.html",
  "app-ui/index.html",
  "app-ui/teach.html",
  "app-ui/imitate.html",
  "app-ui/ai-assist.html",
  "app-ui/learning-data.html",
  "app-ui/monitor.html",
  "features/configure-ai.html",
  "features/export-learning-package.html",
  "features/imitation-preview.html",
  "features/keyboard-safety.html",
  "features/load-learning-package.html",
  "features/mode-imitate.html",
  "features/mode-manual.html",
  "features/mode-teach.html",
  "features/mode-visual-rule.html",
  "features/nav-ai.html",
  "features/nav-data.html",
  "features/nav-imitate.html",
  "features/nav-observe.html",
  "features/nav-teach.html",
  "features/record-demonstration.html",
  "features/scope-boundaries.html",
  "features/scope-select.html",
];

const APP_ROUTES = [
  "app-ui/index.html",
  "app-ui/teach.html",
  "app-ui/imitate.html",
  "app-ui/ai-assist.html",
  "app-ui/learning-data.html",
  "app-ui/monitor.html",
];

const FEATURE_ROUTES = EXPECTED_ROUTES.filter((route) => route.startsWith("features/"));
const DOCUMENT_FILM_ROUTE = new Set(["api-docs.html", "architecture.html", "guide.html", "installed-files.html", "legal.html"]);
const VIEWPORTS = [
  { name: "desktop", width: 1366, height: 768 },
  { name: "mobile", width: 390, height: 844 },
];

const ENGINES = [
  { name: "Chromium", launcher: chromium },
  { name: "Firefox", launcher: firefox },
  { name: "WebKit", launcher: webkit },
];

const expectedRouteKeys = new Set(EXPECTED_ROUTES.map((route) => routeKey(new URL(route, BASE_URL))));
const expectedAppPaths = new Set(APP_ROUTES.map((route) => new URL(route, BASE_URL).pathname));
let sitemapRouteUrls = new Map();
const failures = [];
const results = new Map(ENGINES.map(({ name }) => [name, {
  browserVersion: "unknown",
  pageRuns: 0,
  assetResponses: 0,
  assetFailures: 0,
  pageErrors: 0,
  consoleErrors: 0,
  probes: Object.create(null),
}]));

function routeKey(url) {
  const relative = url.pathname.slice(BASE_URL.pathname.length);
  if (!relative || relative === "index.html") return "./";
  return relative.endsWith("/") ? `${relative}index.html` : relative;
}

function displayText(value, limit = 320) {
  const collapsed = String(value ?? "").replace(/\s+/g, " ").trim();
  return collapsed.length > limit ? `${collapsed.slice(0, limit - 1)}…` : collapsed;
}

function asUrl(route) {
  return sitemapRouteUrls.get(route) || new URL(route, BASE_URL).href;
}

function recordFailure(engine, route, viewport, category, message, url = asUrl(route)) {
  failures.push({ engine, route, viewport, category, message: displayText(message), url });
}

function probe(engine, route, viewport, category, condition, message, url = asUrl(route)) {
  const stats = results.get(engine);
  const value = stats.probes[category] || (stats.probes[category] = { passed: 0, total: 0 });
  value.total += 1;
  if (condition) value.passed += 1;
  else recordFailure(engine, route, viewport, category, message, url);
}

async function verifyPublishedHeroWebm() {
  if (!heroWebmVerificationPromise) {
    heroWebmVerificationPromise = (async () => {
      const manifest = JSON.parse(await readFile(new URL("../../videos/manifest.json", import.meta.url), "utf8"));
      const hero = Array.isArray(manifest?.videos) ? manifest.videos.find((video) => video?.id === "05-hero") : null;
      const record = manifest?.files?.[HERO_WEBM_PATH];
      if (manifest?.version !== 1 || hero?.webm !== HERO_WEBM_PATH ||
          !Number.isSafeInteger(record?.bytes) || record.bytes < 1 || record.bytes > 5_000_000 ||
          typeof record.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(record.sha256) ||
          hero.webmBytes !== record.bytes || hero.webmSha256 !== record.sha256) {
        throw new Error("The checked-out Hero WebM manifest record is invalid.");
      }

      const response = await fetch(HERO_WEBM_URL, {
        redirect: "error",
        signal: AbortSignal.timeout(NAVIGATION_TIMEOUT_MS),
      });
      if (response.status !== 200 || response.url !== HERO_WEBM_URL || !response.body) {
        throw new Error("The fixed Hero WebM did not return the expected HTTP response.");
      }
      const chunks = [];
      let bytes = 0;
      for await (const chunk of response.body) {
        bytes += chunk.byteLength;
        if (bytes > record.bytes || bytes > 5_000_000) {
          throw new Error("The fixed Hero WebM response exceeded its manifest size.");
        }
        chunks.push(Buffer.from(chunk));
      }
      const body = Buffer.concat(chunks, bytes);
      const digest = createHash("sha256").update(body).digest("hex");
      if (bytes !== record.bytes || digest !== record.sha256) {
        throw new Error("The fixed Hero WebM differs from the checked-out manifest.");
      }
    })();
  }
  return heroWebmVerificationPromise;
}

async function verifyPublishedTourMp4() {
  if (!tourMp4VerificationPromise) {
    tourMp4VerificationPromise = (async () => {
      const manifest = JSON.parse(await readFile(new URL("../../videos/manifest.json", import.meta.url), "utf8"));
      const film = Array.isArray(manifest?.videos) ? manifest.videos.find((video) => video?.id === "01-tour") : null;
      const record = manifest?.files?.[TOUR_MP4_PATH];
      if (manifest?.version !== 1 || film?.src !== TOUR_MP4_PATH ||
          !Number.isSafeInteger(record?.bytes) || record.bytes < 1 || record.bytes > 89_000_000 ||
          typeof record.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(record.sha256) ||
          film.bytes !== record.bytes || film.sha256 !== record.sha256 ||
          !Number.isFinite(film.duration) || film.duration < 1 || film.duration > 600) {
        throw new Error("The checked-out Tour MP4 manifest record is invalid.");
      }

      const response = await fetch(TOUR_MP4_URL, {
        redirect: "error",
        signal: AbortSignal.timeout(NAVIGATION_TIMEOUT_MS),
      });
      const contentType = (response.headers.get("content-type") || "").split(";", 1)[0].trim().toLowerCase();
      if (response.status !== 200 || response.url !== TOUR_MP4_URL || contentType !== "video/mp4" || !response.body) {
        throw new Error("The fixed Tour MP4 did not return the expected complete HTTP response.");
      }
      const chunks = [];
      let bytes = 0;
      for await (const chunk of response.body) {
        bytes += chunk.byteLength;
        if (bytes > record.bytes || bytes > 89_000_000) {
          throw new Error("The fixed Tour MP4 response exceeded its manifest size.");
        }
        chunks.push(Buffer.from(chunk));
      }
      const body = Buffer.concat(chunks, bytes);
      const digest = createHash("sha256").update(body).digest("hex");
      if (bytes !== record.bytes || digest !== record.sha256) {
        throw new Error("The fixed Tour MP4 differs from the checked-out manifest.");
      }
      return { bytes, sha256: digest, duration: film.duration };
    })();
  }
  return tourMp4VerificationPromise;
}

async function expectedFilmSectionTitle(locale) {
  try {
    filmStringsDocumentPromise ??= readFile(new URL("../../assets/film-strings.json", import.meta.url), "utf8")
      .then((content) => JSON.parse(content));
    const document = await filmStringsDocumentPromise;
    const value = document?.messages?.[locale]?.sectionTitle ?? document?.messages?.en?.sectionTitle;
    return typeof value === "string" && value.trim() ? value.trim() : null;
  } catch {
    return null;
  }
}

async function expectedTourFilmTitle(locale) {
  try {
    filmStringsDocumentPromise ??= readFile(new URL("../../assets/film-strings.json", import.meta.url), "utf8")
      .then((content) => JSON.parse(content));
    const document = await filmStringsDocumentPromise;
    const value = document?.messages?.[locale]?.title01 ?? document?.messages?.en?.title01;
    return typeof value === "string" && value.trim() ? value.trim() : null;
  } catch {
    return null;
  }
}

async function readHeroFrameState(page) {
  try {
    return await page.evaluate((expectedUrl) => {
      const video = document.querySelector("video[data-film-hero]");
      return {
        currentSourceMatches: video?.currentSrc === expectedUrl,
        readyState: video?.readyState ?? 0,
        width: video?.videoWidth ?? 0,
        height: video?.videoHeight ?? 0,
        hasError: !video || video.error !== null,
      };
    }, HERO_WEBM_URL);
  } catch {
    return null;
  }
}

function hasDecodedHeroFrame(state) {
  return Boolean(state?.currentSourceMatches && state.readyState >= 2 &&
    state.width === 1920 && state.height === 1080 && !state.hasError);
}

async function waitForDecodedHeroFrame(page) {
  try {
    await page.waitForFunction((expectedUrl) => {
      const video = document.querySelector("video[data-film-hero]");
      return Boolean(video && video.currentSrc === expectedUrl && video.readyState >= 2 &&
        video.videoWidth === 1920 && video.videoHeight === 1080 && video.error === null);
    }, HERO_WEBM_URL, { timeout: NAVIGATION_TIMEOUT_MS });
  } catch {
    // Callers report a fixed failure based on the native element state.
  }
  return readHeroFrameState(page);
}

async function verifyDeferredHeroAborts(diagnostics, engine, route, viewport, frameState) {
  const count = diagnostics.deferredHeroAborts.length;
  if (!count) return;

  let hostedAssetMatchesManifest = false;
  try {
    await verifyPublishedHeroWebm();
    hostedAssetMatchesManifest = true;
  } catch {
    // Report only the fixed validation outcome, never a network or filesystem exception.
  }
  const decoded = hasDecodedHeroFrame(frameState);
  const passed = decoded && hostedAssetMatchesManifest;
  if (!passed) results.get(engine).assetFailures += count;
  probe(engine, route, viewport, "hero-webm-abort-proof", passed,
    "A scoped Hero WebM abort lacked both a manifest-matched HTTP 200 body and a decoded native frame.");
  console.log(`Hero WebM abort proof ${passed ? "passed" : "failed"} (${viewport}; matching aborts=${count}; decoded frame=${decoded ? "yes" : "no"}; manifest hash=${hostedAssetMatchesManifest ? "matched" : "unverified"}).`);
}

function knownTourMp4AbortCodes(engine) {
  if (engine === "Chromium") return new Set(["net::ERR_ABORTED"]);
  if (engine === "Firefox") return new Set(["NS_BINDING_ABORTED", "NS_ERROR_PARSED_DATA_CACHED"]);
  return new Set();
}

function hasValidTourMp4Response(requestRecord) {
  const response = requestRecord?.response;
  const range = /^bytes (\d+)-(\d+)\/(\d+|\*)$/i.exec(response?.contentRange || "");
  const rangeStart = Number(range?.[1]);
  const rangeEnd = Number(range?.[2]);
  const rangeTotal = range?.[3] === "*" ? null : Number(range?.[3]);
  const validPartialResponse = response?.status === 206 && Boolean(range) &&
    Number.isSafeInteger(rangeStart) && Number.isSafeInteger(rangeEnd) && rangeStart >= 0 && rangeEnd >= rangeStart &&
    (rangeTotal === null || (Number.isSafeInteger(rangeTotal) && rangeTotal > rangeEnd));
  return Boolean(response && response.request === requestRecord.request &&
    requestRecord.url === TOUR_MP4_URL && requestRecord.method === "GET" && requestRecord.resourceType === "media" &&
    response.url === TOUR_MP4_URL && response.method === "GET" && response.resourceType === "media" &&
    (response.status === 200 || validPartialResponse) &&
    response.contentType.split(";", 1)[0].trim().toLowerCase() === "video/mp4");
}

function hasValidTourMp4PlaybackResponse(requestRecord, manifestProof) {
  const response = requestRecord?.response;
  const resourceType = requestRecord?.resourceType;
  const completeAssetProof = Number.isSafeInteger(manifestProof?.bytes) && manifestProof.bytes > 0 &&
    typeof manifestProof.sha256 === "string" && /^[a-f0-9]{64}$/.test(manifestProof.sha256) &&
    Number.isFinite(manifestProof.duration) && manifestProof.duration >= 1 && manifestProof.duration <= 600;
  if (!response || !completeAssetProof || response.request !== requestRecord.request ||
      requestRecord.url !== TOUR_MP4_URL || requestRecord.method !== "GET" ||
      !["media", "other"].includes(resourceType) || response.resourceType !== resourceType ||
      response.url !== TOUR_MP4_URL || response.method !== "GET" ||
      response.contentType.split(";", 1)[0].trim().toLowerCase() !== "video/mp4") return false;

  const contentLength = response.contentLength ? Number(response.contentLength) : null;
  if (response.contentLength && (!Number.isSafeInteger(contentLength) || contentLength < 1)) return false;
  if (response.status === 200) return contentLength === null || contentLength === manifestProof.bytes;
  if (response.status !== 206) return false;
  if (!response.contentRange) return true;

  const range = /^bytes (\d+)-(\d+)\/(\d+|\*)$/i.exec(response.contentRange);
  if (!range) return false;
  const rangeStart = Number(range[1]);
  const rangeEnd = Number(range[2]);
  const rangeTotal = range[3] === "*" ? null : Number(range[3]);
  return Number.isSafeInteger(rangeStart) && Number.isSafeInteger(rangeEnd) && rangeStart >= 0 && rangeEnd >= rangeStart &&
    (rangeTotal === null || (Number.isSafeInteger(rangeTotal) && rangeTotal > rangeEnd && rangeTotal === manifestProof.bytes)) &&
    (contentLength === null || contentLength === rangeEnd - rangeStart + 1);
}

async function verifyDeferredTourMp4Aborts(diagnostics, engine, route, viewport) {
  const aborts = diagnostics.deferredTourMp4Aborts;
  const unscoped = diagnostics.tourMp4UnscopedFailures;
  const closeWindow = diagnostics.tourMp4CloseWindow;
  const proof = closeWindow.proof;
  const allowedCodes = knownTourMp4AbortCodes(engine);
  const terminalAt = diagnostics.pageTerminal.closedAt;
  const routeAndViewportValid = route === "./" && (viewport === "desktop" || viewport === "mobile");
  const lifecycleValid = aborts.every((abort) => {
    const request = abort.requestRecord;
    return request?.request === abort.request && request.url === TOUR_MP4_URL &&
      request.method === "GET" && request.resourceType === "media" &&
      closeWindow.selectionStartedAt !== null && request.startedAt >= closeWindow.selectionStartedAt &&
      closeWindow.closeActionStartedAt !== null && request.startedAt <= closeWindow.closeActionStartedAt &&
      abort.failedAt >= request.startedAt && abort.beforePageTerminal && terminalAt !== null && abort.failedAt <= terminalAt &&
      abort.failureEvidence && allowedCodes.has(abort.errorText) &&
      (abort.phase === "preload" ? abort.failedAt < closeWindow.closeActionStartedAt : abort.failedAt >= closeWindow.closeActionStartedAt);
  });
  const responseValid = aborts.every((abort) => {
    if (hasValidTourMp4Response(abort.requestRecord)) return true;
    const unboundKnownFailure = allowedCodes.has(abort.errorText) && abort.failureEvidence && !abort.requestRecord?.response;
    return unboundKnownFailure && diagnostics.tourMp4RequestRecords.some((request) =>
      request !== abort.requestRecord && request.startedAt >= closeWindow.selectionStartedAt &&
      request.startedAt <= closeWindow.closeActionStartedAt && hasValidTourMp4Response(request));
  });
  const responseEvidence = aborts.map((abort) => {
    const bound = abort.requestRecord?.response;
    if (bound) return `same-request status=${bound.status} type=${bound.contentType} range=${bound.contentRange || "none"}`;
    const sameSelection = diagnostics.tourMp4RequestRecords.find((request) =>
      request !== abort.requestRecord && closeWindow.selectionStartedAt !== null &&
      request.startedAt >= closeWindow.selectionStartedAt && request.startedAt <= closeWindow.closeActionStartedAt &&
      hasValidTourMp4Response(request));
    return sameSelection
      ? `same-selection response started=${sameSelection.startedAt} status=${sameSelection.response.status} type=${sameSelection.response.contentType} range=${sameSelection.response.contentRange || "none"}`
      : "unbound response missing";
  });
  let manifestProof = null;
  if (aborts.length > 0 && routeAndViewportValid && lifecycleValid && responseValid && unscoped.length === 0) {
    try {
      manifestProof = await verifyPublishedTourMp4();
    } catch {
      // Keep the report limited to fixed proof outcomes; never hide unrelated request failures.
    }
  }
  const metadataValid = Boolean(proof?.sourceMatches && proof?.loadedMetadata && !proof?.hasMediaError && proof?.paused &&
    Number.isFinite(proof?.videoWidth) && proof.videoWidth > 0 &&
    Number.isFinite(proof?.videoHeight) && proof.videoHeight > 0 &&
    Number.isFinite(proof?.durationSeconds) && proof.durationSeconds >= 1 && proof.durationSeconds <= 600 &&
    manifestProof && Math.abs(proof.durationSeconds - manifestProof.duration) <= 1);
  const closeValid = Boolean(proof?.closeConfirmed && closeWindow.metadataAt !== null &&
    closeWindow.selectionStartedAt !== null && closeWindow.metadataAt >= closeWindow.selectionStartedAt &&
    closeWindow.closeActionStartedAt !== null && closeWindow.metadataAt <= closeWindow.closeActionStartedAt &&
    closeWindow.playerClosedAt !== null && closeWindow.playerClosedAt >= closeWindow.closeActionStartedAt &&
    terminalAt !== null && terminalAt >= closeWindow.playerClosedAt);
  const passed = unscoped.length === 0 && (aborts.length === 0 || Boolean(routeAndViewportValid &&
    proof?.selectedId === "01-tour" && proof?.selectedTitleMatches && metadataValid && closeValid &&
    responseValid && lifecycleValid && manifestProof));
  if (aborts.length > 0 && !passed) results.get(engine).assetFailures += aborts.length;
  probe(engine, route, viewport, "film-jump-mp4-close-abort-proof", passed,
    `Aborted requests=${aborts.length}, unscoped failures=${unscoped.length}, allowed codes=${[...allowedCodes].join(",") || "none"}, same-request start/failure evidence=${lifecycleValid}, phases=${aborts.map((abort) => abort.phase).join(",") || "none"}, exact URL/GET/media=${aborts.every((abort) => abort.requestRecord?.url === TOUR_MP4_URL && abort.requestRecord?.method === "GET" && abort.requestRecord?.resourceType === "media")}, valid HTTP 200/206 video/mp4 response=${responseValid} (${responseEvidence.join("; ") || "none"}), selected=01-tour, title=${Boolean(proof?.selectedTitleMatches)}, metadata=${Boolean(proof?.loadedMetadata)} at=${closeWindow.metadataAt ?? "missing"}, native size=${proof?.videoWidth || 0}x${proof?.videoHeight || 0}, duration=${proof?.durationSeconds ?? "unknown"}, paused=${Boolean(proof?.paused)}, player close=${closeValid}, page terminal=${terminalAt ?? "missing"}, full HTTP 200 bytes/SHA manifest proof=${manifestProof ? `${manifestProof.bytes}/${manifestProof.sha256}` : "not verified"}.`);
  if (aborts.length > 0) {
    const evidence = aborts.map((abort) => `phase=${abort.phase} GET ${abort.requestRecord.url} ${abort.requestRecord.resourceType} started=${abort.requestRecord.startedAt} failed=${abort.failedAt} response=${abort.requestRecord.response?.status ?? "none"} error=${abort.errorText} failure-evidence=${abort.failureEvidence}`).join("; ");
    console.log(`Tour MP4 scoped close-abort evidence ${engine}/${viewport}: selection=${closeWindow.selectionStartedAt}; close-action=${closeWindow.closeActionStartedAt}; player-hidden=${closeWindow.playerClosedAt}; page-terminal=${terminalAt}; ${evidence}`);
  }
}

async function closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport, frameState = null) {
  if (engine === "Chromium" && route === "./" && page && !page.isClosed()) {
    frameState = await readHeroFrameState(page);
  }
  try {
    if (page && !page.isClosed()) {
      diagnostics.pageTerminal.closeStartedAt ??= Date.now();
      await page.close();
    }
    diagnostics.pageTerminal.closedAt ??= Date.now();
  } finally {
    await verifyDeferredHeroAborts(diagnostics, engine, route, viewport, frameState);
    await verifyDeferredTourMp4Aborts(diagnostics, engine, route, viewport);
  }
}

function unescapeXml(value) {
  return value
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'");
}

function sitemapLocations(xml) {
  return [...xml.matchAll(/<loc>\s*([\s\S]*?)\s*<\/loc>/gi)].map((match) => unescapeXml(match[1].trim()));
}

async function fetchXml(url) {
  const response = await fetch(url, { redirect: "follow", signal: AbortSignal.timeout(10_000) });
  if (!response.ok) throw new Error(`Sitemap request returned HTTP ${response.status}: ${url}`);
  const xml = await response.text();
  if (!/<(?:urlset|sitemapindex)\b/i.test(xml)) throw new Error(`Sitemap response is not a sitemap XML document: ${url}`);
  return xml;
}

async function resolveRoutes() {
  const landingResponse = await fetch(BASE_URL, { redirect: "follow", signal: AbortSignal.timeout(12_000) });
  if (landingResponse.status !== 200) {
    throw new Error(`Published landing page returned HTTP ${landingResponse.status}: ${BASE_URL.href}`);
  }

  const sitemapUrl = new URL("sitemap.xml", BASE_URL);
  const response = await fetch(sitemapUrl, { redirect: "follow", signal: AbortSignal.timeout(10_000) });
  if (response.status === 404) throw new Error(`Published sitemap is missing (HTTP 404): ${sitemapUrl.href}`);
  if (!response.ok) throw new Error(`Published sitemap returned HTTP ${response.status}: ${sitemapUrl.href}`);

  const xml = await response.text();
  if (!/<(?:urlset|sitemapindex)\b/i.test(xml)) throw new Error(`Published sitemap is not valid sitemap XML: ${sitemapUrl.href}`);
  let locations = sitemapLocations(xml);
  if (/<sitemapindex\b/i.test(xml)) {
    if (locations.length === 0 || locations.length > 8) throw new Error("Sitemap index has an unexpected number of child sitemaps.");
    const childXml = [];
    for (const location of locations) {
      const childUrl = new URL(location, sitemapUrl);
      if (childUrl.origin !== BASE_URL.origin || !childUrl.pathname.startsWith(BASE_URL.pathname)) {
        throw new Error(`Sitemap index points outside the published project path: ${childUrl.href}`);
      }
      childXml.push(await fetchXml(childUrl));
    }
    locations = childXml.flatMap(sitemapLocations);
  }

  const discovered = new Map();
  const unexpected = [];
  for (const location of locations) {
    const pageUrl = new URL(location, sitemapUrl);
    if (pageUrl.origin !== BASE_URL.origin || !pageUrl.pathname.startsWith(BASE_URL.pathname)) continue;
    if (pageUrl.pathname !== BASE_URL.pathname && !pageUrl.pathname.endsWith("/") && !pageUrl.pathname.endsWith(".html")) continue;
    if (pageUrl.search || pageUrl.hash) {
      unexpected.push(pageUrl.href);
      continue;
    }
    const key = routeKey(pageUrl);
    if (expectedRouteKeys.has(key) && !discovered.has(key)) discovered.set(key, pageUrl.href);
    else if (expectedRouteKeys.has(key)) unexpected.push(`duplicate ${pageUrl.href}`);
    else unexpected.push(pageUrl.href);
  }

  const missing = [...expectedRouteKeys].filter((route) => !discovered.has(route));
  if (missing.length || unexpected.length || discovered.size !== EXPECTED_ROUTES.length || locations.length !== EXPECTED_ROUTES.length) {
    throw new Error(`Sitemap route coverage mismatch; missing=${missing.join(", ") || "none"}; unexpected=${unexpected.join(", ") || "none"}; unique=${discovered.size}.`);
  }
  sitemapRouteUrls = discovered;
  return { routes: EXPECTED_ROUTES, source: `Published sitemap.xml (${discovered.size} verified pages)` };
}

async function scrollForLazyAssets(page) {
  await page.evaluate(async () => {
    const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    const step = Math.max(420, Math.floor(window.innerHeight * 0.75));
    const cappedMaxY = Math.min(maxY, step * 32);
    for (let y = 0; y < cappedMaxY; y += step) {
      window.scrollTo(0, y);
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }
    window.scrollTo(0, cappedMaxY);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(250);
}

// Verify the four lazy-loaded homepage film posters before the browser page is closed.
async function verifyHomeFilmPosters(page, engine, viewport) {
  // OpenAI-Codex_website02
  const ids = ["01-tour", "02-website", "03-trailer", "04-tutorial"];
  const category = "home-film-posters";
  try {
    const structureValid = await page.evaluate((expectedIds) => {
      const images = [...document.querySelectorAll("img[data-film-poster]")];
      return images.length === expectedIds.length && expectedIds.every((id) =>
        images.filter((image) => image.dataset.filmPoster === id).length === 1);
    }, ids);
    if (!structureValid) throw new Error("Expected exactly one poster for each of the four films.");

    await page.waitForFunction((expectedIds) => expectedIds.every((id) => {
      const image = document.querySelector(`img[data-film-poster="${id}"]`);
      return image instanceof HTMLImageElement && image.complete;
    }), ids, { timeout: 10000 });

    const posterStates = await page.evaluate(async (expectedIds) => {
      const images = expectedIds.map((id) => document.querySelector(`img[data-film-poster="${id}"]`));
      let timeoutId;
      const decoded = await Promise.race([
        Promise.all(images.map(async (image) => {
          if (!(image instanceof HTMLImageElement) || !image.complete ||
              image.naturalWidth <= 0 || image.naturalHeight <= 0 || typeof image.decode !== "function") return false;
          try {
            await image.decode();
            return true;
          } catch {
            return false;
          }
        })),
        new Promise((resolve) => {
          timeoutId = window.setTimeout(() => resolve(null), 3000);
        }),
      ]);
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
      return expectedIds.map((id, index) => ({
        id,
        complete: images[index]?.complete === true,
        width: images[index]?.naturalWidth || 0,
        height: images[index]?.naturalHeight || 0,
        decodable: Array.isArray(decoded) && decoded[index] === true,
      }));
    }, ids);

    const invalid = posterStates.filter((poster) =>
      !poster.complete || poster.width <= 0 || poster.height <= 0 || !poster.decodable);
    if (invalid.length) {
      throw new Error("Posters were missing, zero-sized or undecodable: " +
        invalid.map(({ id, width, height }) => `${id} (${width}x${height})`).join(", "));
    }
    probe(engine, "./", viewport, category, true, "All four homepage film posters loaded and decoded.");
  } catch (error) {
    probe(engine, "./", viewport, category, false,
      `Homepage film posters did not load and decode within the bound: ${error.message}`);
  }
}
async function inspectAppNavigation(page, engine, route) {
  const viewport = "mobile";
  const toggle = page.locator("[data-mobile-nav-toggle]");
  try {
    await toggle.waitFor({ state: "visible", timeout: 6_000 });
  } catch (error) {
    recordFailure(engine, route, viewport, "app-menu-toggle", `Mobile menu is not ready: ${error.message}`);
    return;
  }
  const toggleCount = await toggle.count();
  probe(engine, route, viewport, "app-menu-toggle", toggleCount === 1, `Expected one mobile navigation toggle; found ${toggleCount}.`);
  if (toggleCount !== 1) return;

  const controlId = await toggle.getAttribute("aria-controls");
  const panel = controlId ? page.locator(`#${controlId}`) : null;
  const panelCount = panel ? await panel.count() : 0;
  probe(engine, route, viewport, "app-menu-panel", Boolean(controlId) && panelCount === 1, "Mobile navigation toggle must name an existing panel.");
  if (!panel || panelCount !== 1) return;

  const links = await panel.locator("a[href]").evaluateAll((anchors) => anchors.map((anchor) => new URL(anchor.href).pathname));
  const missingPaths = [...expectedAppPaths].filter((path) => !links.includes(path));
  probe(engine, route, viewport, "app-navigation", missingPaths.length === 0, `App navigation is missing destinations: ${missingPaths.join(", ") || "none"}.`);

  try {
    await toggle.click({ timeout: 4_000 });
    await page.waitForFunction((id) => {
      const button = document.querySelector("[data-mobile-nav-toggle]");
      const menu = document.getElementById(id);
      return button?.getAttribute("aria-expanded") === "true" && menu?.hidden === false;
    }, controlId, { timeout: 3_000 });
    probe(engine, route, viewport, "app-menu-open", await panel.isVisible(), "Mobile menu did not become visible after opening.");

    await page.keyboard.press("Escape");
    await page.waitForFunction((id) => {
      const button = document.querySelector("[data-mobile-nav-toggle]");
      const menu = document.getElementById(id);
      return button?.getAttribute("aria-expanded") === "false" && menu?.hidden === true && document.activeElement === button;
    }, controlId, { timeout: 3_000 });
    probe(engine, route, viewport, "app-menu-close", await panel.isHidden(), "Escape did not close the mobile menu and restore focus.");
  } catch (error) {
    recordFailure(engine, route, viewport, "app-menu-interaction", error.message);
  }
}

async function inspectDocumentNavigation(page, engine, route) {
  const viewport = "mobile";
  const toggle = page.locator("[data-mobile-nav-toggle]");
  try {
    await toggle.waitFor({ state: "visible", timeout: 6_000 });
  } catch (error) {
    recordFailure(engine, route, viewport, "document-menu-toggle", "Mobile menu is not ready: " + error.message);
    return;
  }
  const toggleCount = await toggle.count();
  probe(engine, route, viewport, "document-menu-toggle", toggleCount === 1, "Expected one mobile document navigation toggle.");
  if (toggleCount !== 1) return;
  const controlId = await toggle.getAttribute("aria-controls");
  const panel = controlId ? page.locator("#" + controlId) : null;
  const panelCount = panel ? await panel.count() : 0;
  probe(engine, route, viewport, "document-menu-panel", Boolean(controlId) && panelCount === 1, "The document menu must name one existing panel.");
  if (!panel || panelCount !== 1) return;
  try {
    await toggle.click({ timeout: 4_000 });
    await page.waitForFunction((id) => {
      const button = document.querySelector("[data-mobile-nav-toggle]");
      const menu = document.getElementById(id);
      return button?.getAttribute("aria-expanded") === "true" && menu?.hidden === false;
    }, controlId, { timeout: 3_000 });
    probe(engine, route, viewport, "document-menu-open", await panel.isVisible(), "Mobile document navigation did not open.");
    await page.keyboard.press("Escape");
    await page.waitForFunction((id) => {
      const button = document.querySelector("[data-mobile-nav-toggle]");
      const menu = document.getElementById(id);
      return button?.getAttribute("aria-expanded") === "false" && menu?.hidden === true && document.activeElement === button;
    }, controlId, { timeout: 3_000 });
    probe(engine, route, viewport, "document-menu-close", await panel.isHidden(), "Escape did not close the document menu and restore focus.");
  } catch (error) {
    recordFailure(engine, route, viewport, "document-menu-interaction", error.message);
  }
}

async function replayFeatureGuide(page, engine, route) {
  const viewport = "mobile";
  const replay = page.locator("[data-sim-replay]");
  const replayCount = await replay.count();
  probe(engine, route, viewport, "guide-replay-control", replayCount === 1, `Expected one replay control; found ${replayCount}.`);
  if (replayCount !== 1) return;

  try {
    const initialStep = await page.locator("[data-feature-sim]").getAttribute("data-step");
    probe(engine, route, viewport, "guide-replay-initial", initialStep === "0", `Replay did not start from step 0 (found ${initialStep}).`);
    await replay.click({ timeout: 4_000 });
    await page.waitForFunction(() => document.querySelector("[data-feature-sim]")?.dataset.step === "2", null, { timeout: 6_000 });
    const status = (await page.locator("[data-sim-status]").innerText()).trim();
    probe(engine, route, viewport, "guide-replay-complete", /^Step 3 of 3:/.test(status), `Replay did not reach its final state: ${status}`);

    await page.locator("[data-sim-reset]").click({ timeout: 4_000 });
    await page.waitForFunction(() => document.querySelector("[data-feature-sim]")?.dataset.step === "0", null, { timeout: 3_000 });
    probe(engine, route, viewport, "guide-replay-reset", true, "Replay reset did not return to its initial state.");
  } catch (error) {
    recordFailure(engine, route, viewport, "guide-replay-interaction", error.message);
  }
}

async function switchLocaleAndReturn(page, engine, route) {
  const viewport = "mobile";
  const picker = page.locator("#locale-select");
  try {
    const closePicker = await openLocalePicker(page);
    try {
      const pickerCount = await picker.count();
      const traditionalChineseOptionCount = await picker.locator('option[value="zh-Hant"]').count();
      probe(engine, route, viewport, "locale-picker", pickerCount === 1 && traditionalChineseOptionCount === 1, "Expected one visible selector with a Traditional Chinese option; selectors=" + pickerCount + ", options=" + traditionalChineseOptionCount + ".");
      if (pickerCount !== 1 || traditionalChineseOptionCount !== 1) return;
      await picker.selectOption("zh-Hant", { timeout: 4000 });
      await page.waitForFunction(() => document.documentElement.lang === "zh-Hant" && new URL(location.href).searchParams.get("lang") === "zh-Hant", null, { timeout: 10000 });
      probe(engine, route, viewport, "locale-to-zh-hant", true, "Language did not switch to Traditional Chinese.");
      if (route === "./") {
        const status = page.locator("#status");
        const capture = status.getByText("畫面擷取與輸入註冊使用模擬或測試應用程式。", { exact: true });
        const limits = status.getByText("真實輸入、遊戲、裝置及廣泛的 AI 行為尚未全面驗證。瀏覽器預覽不會控制遊戲。", { exact: true });
        await capture.waitFor({ state: "visible", timeout: 10000 });
        await limits.waitFor({ state: "visible", timeout: 10000 });
        const english = status.locator("p").filter({ hasText: "Screen capture and input registration use a mock or test application." });
        probe(engine, route, viewport, "home-status-zh-hant", await capture.isVisible() && await limits.isVisible() && await english.count() === 0,
          "The homepage status paragraphs must be translated without the English capture sentence.");
      }
      await picker.selectOption("en", { timeout: 4000 });
      await page.waitForFunction(() => document.documentElement.lang === "en" && !new URL(location.href).searchParams.has("lang"), null, { timeout: 10000 });
      probe(engine, route, viewport, "locale-return-to-english", true, "Language did not return to English.");
    } finally {
      await closePicker();
    }
  } catch (error) {
    recordFailure(engine, route, viewport, "locale-round-trip", error.message);
  }
}
function expectedFilmForRoute(route) {
  if (DOCUMENT_FILM_ROUTE.has(route)) return "02-website";
  return route === "./" ? null : "04-tutorial";
}

function expectedFilmAssets(route) {
  const isHome = route === "./";
  const revision = isHome ? HOME_FILM_REVISION : ENTRY_FILM_REVISION;
  const modulePath = isHome ? FILM_ASSET_PATHS.home : FILM_ASSET_PATHS.entry;
  const stringsRevision = isHome ? HOME_FILM_STRINGS_REVISION : ENTRY_FILM_REVISION;
  return {
    revision: stringsRevision,
    strings: new URL(FILM_ASSET_PATHS.strings + "?v=" + stringsRevision, BASE_URL),
    module: new URL(modulePath + "?v=" + revision, BASE_URL),
  };
}

async function waitForFilmNavigationTarget(page, route, expectedTitle, dictionaryState, stringsUrl) {
  const isHome = route === "./";
  const selector = isHome ? "[data-film-jump]" : "a[data-film-entry]";
  const locator = page.locator(selector).first();
  try {
    await locator.waitFor({ state: "attached", timeout: NAVIGATION_READY_TIMEOUT_MS });
    await locator.scrollIntoViewIfNeeded({ timeout: NAVIGATION_READY_TIMEOUT_MS });
  } catch {
    // The following probes retain the exact missing, hidden, or obstructed target details.
  }

  let ready = false;
  const deadline = Date.now() + NAVIGATION_READY_TIMEOUT_MS;
  while (!dictionaryState.settled && Date.now() < deadline) await page.waitForTimeout(50);
  if (dictionaryState.requested && dictionaryState.status === 200 && expectedTitle) {
    try {
      await page.waitForFunction(({ targetSelector, title, stringsUrl, home }) => {
        const nodes = [...document.querySelectorAll(targetSelector)];
        if (nodes.length !== 1) return false;
        const node = nodes[0];
        const label = home
          ? node.querySelector('[data-film-copy="sectionTitle"]')
          : node.querySelector("[data-film-entry-label]");
        if (!label || label.textContent.trim() !== title) return false;
        if (!stringsUrl.startsWith(location.origin + "/")) return false;
        for (let current = node; current; current = current.parentElement) {
          const style = getComputedStyle(current);
          if (current.hidden || current.inert || current.getAttribute("aria-hidden") === "true" ||
              style.display === "none" || ["hidden", "collapse"].includes(style.visibility) ||
              style.contentVisibility === "hidden" || Number(style.opacity) < 0.98 || style.pointerEvents === "none") return false;
        }
        const rect = node.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.bottom > 0 &&
          rect.left < window.innerWidth && rect.top < window.innerHeight;
      }, { targetSelector: selector, title: expectedTitle, stringsUrl, home: isHome },
      { timeout: NAVIGATION_PAINT_TIMEOUT_MS });
      ready = true;
    } catch {
      // Snapshot data below distinguishes translation, visibility, and geometry failures.
    }
  }

  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  let first = null;
  let second = null;
  let stable = false;
  for (let attempt = 0; attempt < 4 && !stable; attempt += 1) {
    first = await locator.boundingBox().catch(() => null);
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    second = await locator.boundingBox().catch(() => null);
    stable = Boolean(first && second && ["x", "y", "width", "height"].every((key) =>
      Math.abs(first[key] - second[key]) <= 0.75));
  }
  return { selector, ready, stable, first, second };
}

// Snapshot the same conditions during readiness polling and timeout diagnosis.
function readTourJumpState({ expectedUrl, expectedTitle, expectedMime, waitForReady }) {
  const player = document.querySelector("[data-film-player]");
  const video = player?.querySelector(":scope > video[data-film-video]");
  const selected = document.querySelector('[data-film-select="01-tour"]');
  const title = player?.querySelector("[data-film-player-title]");
  const mp4Sources = [...(video?.querySelectorAll('source[type="video/mp4"]') || [])];
  const mp4SourceMatches = mp4Sources.length === 1 && mp4Sources[0].src === expectedUrl;
  const nativeSupport = video?.canPlayType(expectedMime) || "";
  const download = player?.querySelector('a[data-film-download="mp4"]');
  const expectedFilename = new URL(expectedUrl).pathname.split("/").pop();
  const downloadAvailable = Boolean(download && !download.hidden && download.href === expectedUrl &&
    download.download === expectedFilename && download.getClientRects().length > 0);
  const visible = Boolean(player && !player.hidden && getComputedStyle(player).display !== "none");
  const selectedTitleMatches = title?.tagName === "H3" && title.textContent.trim() === expectedTitle;
  const cardCount = document.querySelectorAll("[data-film-select]").length;
  const pressed = selected?.getAttribute("aria-pressed") === "true";
  const paused = video?.paused === true;
  const sourceMatches = video?.currentSrc === expectedUrl;
  const loadedMetadata = Boolean(video && video.readyState >= 1 && video.error === null);
  const videoWidth = video?.videoWidth ?? 0;
  const videoHeight = video?.videoHeight ?? 0;
  const durationSeconds = video?.duration ?? NaN;
  const ready = visible && cardCount === 4 && pressed && selectedTitleMatches && paused && mp4SourceMatches &&
    (nativeSupport ? sourceMatches && loadedMetadata && Number.isFinite(videoWidth) && videoWidth > 0 &&
      Number.isFinite(videoHeight) && videoHeight > 0 && Number.isFinite(durationSeconds) &&
      durationSeconds >= 1 && durationSeconds <= 600 : downloadAvailable);
  if (waitForReady && !ready) return false;

  const active = document.activeElement;
  const focus = active === video ? "video" : active?.matches("[data-film-jump]") ? "jump"
    : player?.contains(active) ? "player-control" : active === document.body ? "body" : "elsewhere";
  return {
    selectedId: selected?.dataset.filmSelect || "",
    selected: pressed,
    selectedTitleMatches,
    visible,
    cardCount,
    nativeSupport,
    mp4SourceCount: mp4Sources.length,
    mp4SourceMatches,
    downloadAvailable,
    sourceMatches,
    loadedMetadata,
    hasMediaError: !video || video.error !== null,
    mediaErrorCode: video?.error?.code ?? null,
    paused,
    videoWidth,
    videoHeight,
    durationSeconds,
    readyState: video?.readyState ?? null,
    networkState: video?.networkState ?? null,
    focus,
  };
}

function describeTourJumpWait(state, diagnostics) {
  const requests = diagnostics.tourMp4RequestRecords;
  const statuses = [...new Set(requests.flatMap((record) => record.response ? [record.response.status] : []))];
  const failures = diagnostics.deferredTourMp4Aborts.length + diagnostics.tourMp4UnscopedFailures.length;
  let stage;
  if (!state.visible || !state.selected || !state.selectedTitleMatches || state.cardCount !== 4) stage = "selection";
  else if (!state.paused) stage = "unexpected-playback";
  else if (!state.mp4SourceMatches) stage = "source-element";
  else if (!state.nativeSupport) stage = "download-fallback";
  else if (state.mediaErrorCode !== null) stage = state.mediaErrorCode === 3 ? "media-decode" : "media-error";
  else if (!requests.length) stage = "no-mp4-request";
  else if (!statuses.length) stage = "no-mp4-http-response";
  else if (!state.sourceMatches) stage = "current-source";
  else if (!state.loadedMetadata || !state.videoWidth || !state.videoHeight ||
    !Number.isFinite(state.durationSeconds) || state.durationSeconds < 1 || state.durationSeconds > 600) stage = "native-metadata";
  else stage = "ready-after-deadline";
  return `Stage=${stage}, focus=${state.focus}, requests=${requests.length}, HTTP=${statuses.join("/") || "none"}, requestFailures=${failures}, readyState=${state.readyState}, networkState=${state.networkState}, mediaError=${state.mediaErrorCode ?? "none"}, paused=${state.paused}, size=${state.videoWidth}x${state.videoHeight}.`;
}

async function inspectFilmNavigation(page, engine, route, viewport, legacyTourAssetRequests, diagnostics) {
  const pageLang = await page.locator("html").getAttribute("lang").catch(() => "") || "";
  const expectedTitle = await expectedFilmSectionTitle(pageLang);
  const expectedTourTitle = route === "./" ? await expectedTourFilmTitle(pageLang) : null;
  const { filmAssets } = diagnostics;
  const navigation = await waitForFilmNavigationTarget(page, route, expectedTitle, diagnostics.filmStringsState, filmAssets.strings.href);
  let entryFocusReached = false;
  let entryPointerActionable = false;
  if (route !== "./") {
    try {
      const entryLocator = page.locator("a[data-film-entry]");
      if (await entryLocator.count() === 1) {
        await entryLocator.click({ trial: true, timeout: 1_500 });
        entryPointerActionable = true;
      }
    } catch {
      entryPointerActionable = false;
    }
    try {
      const entryLocator = page.locator("a[data-film-entry]");
      if (await entryLocator.count() === 1) {
        await entryLocator.focus({ timeout: 1_500 });
        entryFocusReached = await entryLocator.evaluate((node) => document.activeElement === node);
        await entryLocator.evaluate((node) => { if (document.activeElement === node) node.blur(); });
      }
    } catch {
      entryFocusReached = false;
    }
  }

  const snapshot = await page.evaluate(({ entryFocusReached: focusReached, entryPointerActionable: pointerActionable, assetPaths }) => {
    const inspectVisibility = (node) => {
      if (!node) return { visible: false, inViewport: false, reason: "missing", rect: null };
      const reasons = [];
      for (let current = node; current; current = current.parentElement) {
        const style = getComputedStyle(current);
        if (current.hidden) reasons.push("hidden");
        if (current.inert) reasons.push("inert");
        if (current.getAttribute("aria-hidden") === "true") reasons.push("aria-hidden");
        if (style.display === "none") reasons.push("display-none");
        if (["hidden", "collapse"].includes(style.visibility)) reasons.push("visibility-hidden");
        if (style.contentVisibility === "hidden") reasons.push("content-visibility-hidden");
        if (Number(style.opacity) <= 0) reasons.push("opacity-zero");
        if (style.pointerEvents === "none") reasons.push("pointer-events-none");
      }
      const rect = node.getBoundingClientRect();
      const inViewport = rect.right > 0 && rect.bottom > 0 && rect.left < window.innerWidth && rect.top < window.innerHeight;
      if (rect.width <= 0 || rect.height <= 0) reasons.push("zero-size");
      if (!inViewport) reasons.push("outside-viewport");
      return {
        visible: reasons.length === 0,
        inViewport,
        reason: reasons.length ? [...new Set(reasons)].join(",") : "clear",
        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
      };
    };
    const nativeActionable = (node) => Boolean(node &&
      ((node.tagName === "A" && node.hasAttribute("href")) || node.tagName === "BUTTON") &&
      node.tabIndex >= 0 && !node.matches(":disabled") && node.getAttribute("aria-disabled") !== "true");
    const legacyNodes = document.querySelectorAll(
      '[data-tour-start], [data-tour-open], [data-tour-preview], [data-tour-failure], [data-tour-progress], dialog.tour-dialog, iframe[data-tour-preview]'
    );
    const legacyResources = performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => {
      try { return /\/assets\/tour\.(?:js|css)(?:$|[?#])/i.test(new URL(name).pathname + new URL(name).search + new URL(name).hash); }
      catch { return false; }
    });
    const resourceNames = performance.getEntriesByType("resource").map((entry) => entry.name);
    const filmResources = (paths) => resourceNames.filter((name) => {
      try {
        const url = new URL(name);
        return url.origin === location.origin && paths.includes(url.pathname);
      } catch { return false; }
    });
    const filmStringsResources = filmResources([assetPaths.strings]);
    const filmModuleResources = filmResources([assetPaths.home, assetPaths.entry]);
    const jump = [...document.querySelectorAll("[data-film-jump]")];
    const entries = [...document.querySelectorAll("a[data-film-entry]")];
    const jumpVisibility = inspectVisibility(jump[0]);
    const jumpRect = jumpVisibility.rect;
    const entryVisibility = inspectVisibility(entries[0]);
    const entryRect = entryVisibility.rect;
    return {
      legacyNodeCount: legacyNodes.length,
      legacyResources,
      filmStringsResources,
      filmModuleResources,
      storageAccess: Array.isArray(window.__legacyTourStorageAccess) ? [...window.__legacyTourStorageAccess] : [],
      jumpCount: jump.length,
      jumpTag: jump[0]?.tagName?.toLowerCase() || "",
      jumpVisible: jumpVisibility.visible,
      jumpVisibleReason: jumpVisibility.reason,
      jumpInViewport: jumpVisibility.inViewport,
      jumpSize: jumpRect ? [jumpRect.width, jumpRect.height] : [0, 0],
      jumpTitleCount: jump[0]?.querySelectorAll('[data-film-copy="sectionTitle"]').length || 0,
      jumpLabel: jump[0]?.querySelector('[data-film-copy="sectionTitle"]')?.textContent?.trim() || "",
      jumpNativeActionable: nativeActionable(jump[0]),
      entryCount: entries.length,
      entry: entries[0] ? {
        tag: entries[0].tagName.toLowerCase(),
        film: entries[0].dataset.filmEntry || "",
        href: entries[0].href,
        hrefAttribute: entries[0].getAttribute("href") || "",
        inheritedLang: entries[0].closest("[lang]")?.getAttribute("lang") || "",
        pageLang: document.documentElement.lang || "",
        visible: entryVisibility.visible,
        visibleReason: entryVisibility.reason,
        inViewport: entryVisibility.inViewport,
        size: entryRect ? [entryRect.width, entryRect.height] : [0, 0],
        nativeActionable: nativeActionable(entries[0]),
        focusReached,
        pointerActionable,
      } : null,
    };
  }, { entryFocusReached, entryPointerActionable, assetPaths: FILM_ASSET_PATHS });
  const legacyFree = snapshot.legacyNodeCount === 0 && snapshot.legacyResources.length === 0 &&
    legacyTourAssetRequests.length === 0 && snapshot.storageAccess.length === 0;
  probe(engine, route, viewport, "legacy-tour-removed", legacyFree,
    `Legacy DOM=${snapshot.legacyNodeCount}, resources=${snapshot.legacyResources.length + legacyTourAssetRequests.length}, storage accesses=${snapshot.storageAccess.length}.`);
  const filmStringsVersionMatches = diagnostics.filmStringsRequests.length > 0 &&
    diagnostics.filmStringsRequests.every((request) => request.method === "GET" && request.url === filmAssets.strings.href) &&
    snapshot.filmStringsResources.every((name) => name === filmAssets.strings.href);
  probe(engine, route, viewport, "film-strings-cache-version", filmStringsVersionMatches,
    "Expected " + filmAssets.strings.pathname + filmAssets.strings.search +
    ". Dictionary requests=" + diagnostics.filmStringsRequests.length + ", performance entries=" +
    snapshot.filmStringsResources.length + ", exact URL match=" + filmStringsVersionMatches + ".");
  const filmStringsResponseValid = diagnostics.filmStringsState.settled && diagnostics.filmStringsState.status === 200;
  probe(engine, route, viewport, "film-strings-http-200", filmStringsResponseValid,
    "Dictionary revision=" + filmAssets.revision + ", completed=" + diagnostics.filmStringsState.settled +
    ", HTTP=" + (diagnostics.filmStringsState.status ?? "missing") + ".");

  const moduleRequests = [...diagnostics.filmModuleRequests.values()];
  const moduleVersionMatches = moduleRequests.length > 0 &&
    moduleRequests.every((request) => request.method === "GET" && request.url === filmAssets.module.href) &&
    snapshot.filmModuleResources.every((name) => name === filmAssets.module.href);
  const moduleResponseValid = moduleRequests.some((request) =>
    request.method === "GET" && request.url === filmAssets.module.href && request.status === 200);
  probe(engine, route, viewport, "film-module-cache-and-http", moduleVersionMatches && moduleResponseValid,
    "Expected " + filmAssets.module.pathname + filmAssets.module.search +
    ". Module requests=" + moduleRequests.length + ", performance entries=" + snapshot.filmModuleResources.length +
    ", exact URL match=" + moduleVersionMatches + ", HTTP 200=" + moduleResponseValid + ".");

  if (route === "./") {
    const jumpValid = snapshot.jumpCount === 1 && ["a", "button"].includes(snapshot.jumpTag) && snapshot.jumpVisible &&
      snapshot.jumpInViewport && snapshot.jumpNativeActionable && snapshot.jumpSize[0] >= 44 && snapshot.jumpSize[1] >= 44 &&
      snapshot.jumpTitleCount === 1 && snapshot.jumpLabel === expectedTitle && navigation.ready && navigation.stable && filmStringsResponseValid;
    probe(engine, route, viewport, "film-jump-control", jumpValid,
      `Count=${snapshot.jumpCount}, tag=${snapshot.jumpTag || "missing"}, width=${snapshot.jumpSize[0].toFixed(2)}, height=${snapshot.jumpSize[1].toFixed(2)}, lang=${pageLang || "missing"}, labelMatch=${snapshot.jumpLabel === expectedTitle}, visible=${snapshot.jumpVisible} (${snapshot.jumpVisibleReason}), inViewport=${snapshot.jumpInViewport}, stable=${navigation.stable}, dictionaryHTTP=${diagnostics.filmStringsState.status ?? "missing"}, title copies=${snapshot.jumpTitleCount}.`);
    if (!jumpValid) return;
    let selectionProbeReported = false;
    let stage = "focus-jump";
    try {
      const jump = page.locator("[data-film-jump]");
      await jump.focus({ timeout: 3_000 });
      if (!await jump.evaluate((node) => document.activeElement === node)) {
        throw new Error("The film jump did not receive keyboard focus.");
      }
      const nativeSupportBeforeSelection = await page.evaluate((expectedMime) => {
        const video = document.querySelector("[data-film-player] video[data-film-video]");
        return video?.canPlayType(expectedMime) || "";
      }, TOUR_MP4_MIME);
      const fullAssetProofPromise = nativeSupportBeforeSelection
        ? verifyPublishedTourMp4().catch(() => null)
        : Promise.resolve(null);
      if (viewport === "desktop" || viewport === "mobile") {
        diagnostics.tourMp4CloseWindow.selectionStartedAt = Date.now();
      }
      stage = "press-enter";
      await page.keyboard.press("Enter");
      stage = "wait-for-player";
      const expected = { expectedUrl: TOUR_MP4_URL, expectedTitle: expectedTourTitle, expectedMime: TOUR_MP4_MIME };
      let selectionInTime = true;
      let handle;
      try {
        handle = await page.waitForFunction(readTourJumpState, { ...expected, waitForReady: true },
          { polling: 100, timeout: TOUR_MP4_READY_TIMEOUT_MS });
      } catch (error) {
        if (error?.name !== "TimeoutError") throw error;
        selectionInTime = false;
        stage = "snapshot-after-deadline";
        // Diagnostic only: a state observed after the readiness deadline cannot pass.
        handle = await page.waitForFunction(readTourJumpState, { ...expected, waitForReady: false },
          { polling: 100, timeout: NAVIGATION_PAINT_TIMEOUT_MS });
      }
      stage = "read-player-state";
      let playbackState;
      try {
        playbackState = await handle.jsonValue();
      } finally {
        await handle.dispose();
      }
      const timeoutEvidence = selectionInTime ? "" : describeTourJumpWait(playbackState, diagnostics);
      if (timeoutEvidence) console.log(`Film jump readiness timeout ${engine}/${viewport}: ${timeoutEvidence}`);
      stage = "verify-mp4-response";
      const nativeAvailable = playbackState.nativeSupport.length > 0;
      const manifestProof = nativeAvailable ? await fullAssetProofPromise : null;
      const playbackResponseRecord = diagnostics.tourMp4RequestRecords.find((requestRecord) =>
        hasValidTourMp4PlaybackResponse(requestRecord, manifestProof)) ||
        diagnostics.tourMp4RequestRecords.find((requestRecord) => requestRecord.response);
      const playbackResponse = playbackResponseRecord?.response;
      const mediaResponseValid = Boolean(playbackResponseRecord && hasValidTourMp4PlaybackResponse(playbackResponseRecord, manifestProof));
      const commonStateValid = selectionInTime && playbackState.selectedId === "01-tour" && playbackState.selected &&
        playbackState.visible && playbackState.cardCount === 4 && playbackState.selectedTitleMatches &&
        playbackState.mp4SourceMatches && playbackState.paused;
      const manifestDurationMatches = Boolean(manifestProof && Number.isFinite(playbackState.durationSeconds) &&
        Math.abs(playbackState.durationSeconds - manifestProof.duration) <= 1);
      const nativePlaybackValid = nativeAvailable && commonStateValid && playbackState.sourceMatches &&
        playbackState.loadedMetadata && !playbackState.hasMediaError && playbackState.videoWidth > 0 &&
        playbackState.videoHeight > 0 && Number.isFinite(playbackState.durationSeconds) &&
        playbackState.durationSeconds >= 1 && playbackState.durationSeconds <= 600 && mediaResponseValid && manifestDurationMatches;
      let downloadPointerActionable = false;
      if (!nativeAvailable) {
        try {
          await page.locator('[data-film-player] a[data-film-download="mp4"]').click({ trial: true, timeout: 1_500 });
          downloadPointerActionable = true;
        } catch {
          downloadPointerActionable = false;
        }
      }
      const fallbackValid = !nativeAvailable && commonStateValid && playbackState.downloadAvailable && downloadPointerActionable;
      const selectionStateValid = commonStateValid && (nativePlaybackValid || fallbackValid);
      const bytesProof = manifestProof ? `${manifestProof.bytes}/${manifestProof.sha256}` : "missing";
      console.log(`Tour MP4 native evidence ${engine}/${viewport}: validResponse=${mediaResponseValid}; status=${playbackResponse?.status ?? "missing"}; headers=${playbackResponse?.contentType || "missing"},range=${playbackResponse?.contentRange || "not-exposed"},length=${playbackResponse?.contentLength || "not-exposed"}; resourceType=${playbackResponse?.resourceType || "missing"}; size=${playbackState.videoWidth}x${playbackState.videoHeight}; duration=${playbackState.durationSeconds}; manifest=${manifestProof?.duration ?? "missing"}; bytesProof=${bytesProof}.`);
      console.log(`Film jump MP4 ${engine}/${viewport}: native=${playbackState.nativeSupport || "native-unavailable"}; playback-verified=${nativePlaybackValid}; exact-download-fallback-verified=${fallbackValid}${nativeAvailable ? "" : "; playback not claimed"}.`);
      probe(engine, route, viewport, "keyboard-film-jump-native-or-download-fallback", selectionStateValid,
        timeoutEvidence || `Selected=${playbackState.selectedId}, pressed=${playbackState.selected}, title01 H3=${playbackState.selectedTitleMatches}, visible=${playbackState.visible}, MP4 source element count=${playbackState.mp4SourceCount}, exact source element=${playbackState.mp4SourceMatches}, canPlayType=${playbackState.nativeSupport || "native-unavailable"}, native currentSrc=${playbackState.sourceMatches}, loadedmetadata=${playbackState.loadedMetadata}, media error=${playbackState.hasMediaError}, paused=${playbackState.paused}, valid HTTP MP4 response=${mediaResponseValid}, full-file proof=${Boolean(manifestProof)}, manifest duration match=${manifestDurationMatches}, exact visible download fallback=${playbackState.downloadAvailable}, download pointer actionable=${downloadPointerActionable}${nativeAvailable ? "" : " (native-unavailable; not counted as playback)"}.`);
      selectionProbeReported = true;
      stage = "close-player";
      const close = page.locator("[data-film-close]");
      let closeConfirmed = false;
      if (await close.count() === 1 && await close.isVisible()) {
        let closePlaybackState = playbackState;
        if (nativePlaybackValid) {
          closePlaybackState = await page.evaluate(({ expectedUrl, expectedTitle }) => {
            const player = document.querySelector("[data-film-player]");
            const video = player?.querySelector(":scope > video[data-film-video]");
            const selected = document.querySelector('[data-film-select="01-tour"]');
            const title = player?.querySelector("[data-film-player-title]");
            return {
              selectedId: selected?.dataset.filmSelect || "",
              selectedTitleMatches: title?.tagName === "H3" && title.textContent.trim() === expectedTitle,
              sourceMatches: video?.currentSrc === expectedUrl,
              loadedMetadata: Boolean(video && video.readyState >= 1 && video.error === null),
              hasMediaError: !video || video.error !== null,
              paused: video?.paused === true,
              videoWidth: video?.videoWidth ?? 0,
              videoHeight: video?.videoHeight ?? 0,
              durationSeconds: video?.duration ?? NaN,
            };
          }, { expectedUrl: TOUR_MP4_URL, expectedTitle: expectedTourTitle });
          diagnostics.tourMp4CloseWindow.metadataAt = Date.now();
          diagnostics.tourMp4CloseWindow.closeActionStartedAt = Date.now();
        }
        try {
          await close.click({ timeout: 3_000 });
          await page.waitForFunction(() => {
            const player = document.querySelector("[data-film-player]");
            return Boolean(player && (player.hidden || getComputedStyle(player).display === "none"));
          }, null, { timeout: 3_000 });
          closeConfirmed = true;
          if (nativePlaybackValid) diagnostics.tourMp4CloseWindow.playerClosedAt = Date.now();
        } catch {
          closeConfirmed = false;
        }
        if (nativePlaybackValid) {
          await page.waitForTimeout(500);
          diagnostics.tourMp4CloseWindow.proof = { ...closePlaybackState, closeConfirmed };
        }
      }
      probe(engine, route, viewport, "film-jump-mp4-close", selectionStateValid && closeConfirmed,
        `Selected=${playbackState.selectedId}, native=${nativeAvailable ? "available" : "unavailable"}, exact fallback=${playbackState.downloadAvailable}, paused=${playbackState.paused}, close control confirmed=${closeConfirmed}.`);
    } catch (error) {
      const detail = `Stage=${stage}: ${error.message}`;
      if (!selectionProbeReported) {
        probe(engine, route, viewport, "keyboard-film-jump-native-or-download-fallback", false, detail);
      }
      probe(engine, route, viewport, "film-jump-mp4-close", false, detail);
    }
    return;
  }

  const expectedFilm = expectedFilmForRoute(route);
  const entry = snapshot.entry;
  let mappingValid = false;
  try {
    const target = entry ? new URL(entry.href, page.url()) : null;
    const expectedHome = new URL("index.html", BASE_URL);
    mappingValid = snapshot.entryCount === 1 && entry?.tag === "a" && entry.nativeActionable && entry.focusReached &&
      entry.visible && entry.inViewport && entry.pointerActionable && entry.size[0] >= 44 && entry.size[1] >= 44 && navigation.ready && navigation.stable &&
      filmStringsResponseValid && entry.film === expectedFilm && entry.inheritedLang === entry.pageLang &&
      Boolean(entry.pageLang) && filmStringsVersionMatches && entry.hrefAttribute.length > 0 &&
      target.origin === new URL(page.url()).origin &&
      target.pathname === expectedHome.pathname && target.searchParams.get("film") === expectedFilm &&
      target.searchParams.get("lang") === entry.pageLang && target.searchParams.get("t") === "0" &&
      target.hash === "#films" && !target.searchParams.has("tour");
  } catch { mappingValid = false; }
  probe(engine, route, viewport, "film-entry-route-and-target", mappingValid,
    `Count=${snapshot.entryCount}, tag=${entry?.tag || "missing"}, film=${entry?.film || "missing"}/${expectedFilm}, width=${entry?.size?.[0]?.toFixed(2) ?? "0.00"}, height=${entry?.size?.[1]?.toFixed(2) ?? "0.00"}, lang=${entry?.pageLang || "missing"}, inheritedLang=${entry?.inheritedLang || "missing"}, href=${entry?.hrefAttribute || "missing"}, visible=${Boolean(entry?.visible)} (${entry?.visibleReason || "missing"}), inViewport=${Boolean(entry?.inViewport)}, pointerActionable=${Boolean(entry?.pointerActionable)}, focusReached=${Boolean(entry?.focusReached)}, stable=${navigation.stable}, dictionaryHTTP=${diagnostics.filmStringsState.status ?? "missing"}.`);
}
function attachPageDiagnostics(page, engine, route, viewport) {
  const stats = results.get(engine);
  const deferredHeroAborts = [];
  const deferredTourMp4Aborts = [];
  const tourMp4UnscopedFailures = [];
  const tourMp4RequestRecords = [];
  const tourMp4RequestsByObject = new WeakMap();
  const filmAssets = expectedFilmAssets(route);
  const filmModuleRequests = new Map();
  const filmStringsRequests = [];
  const filmStringsState = {
    requested: false,
    settled: false,
    status: null,
    requestAt: null,
    completedAt: null,
    errorText: null,
  };
  const tourMp4CloseWindow = {
    selectionStartedAt: null,
    metadataAt: null,
    closeActionStartedAt: null,
    playerClosedAt: null,
    proof: null,
  };
  const pageTerminal = { closeStartedAt: null, closed: false, closedAt: null };

  page.on("close", () => {
    pageTerminal.closed = true;
    pageTerminal.closedAt ??= Date.now();
  });

  const firstPartyRequestPath = (value) => {
    try {
      const url = new URL(value);
      return url.origin === BASE_URL.origin ? url.pathname : "";
    } catch {
      return "";
    }
  };
  const isExpectedFilmStringsRequest = (request) => request.method() === "GET" && request.url() === filmAssets.strings.href;

  page.on("request", (request) => {
    if (request.url() === TOUR_MP4_URL) {
      const requestRecord = {
        request,
        url: request.url(),
        method: request.method(),
        resourceType: request.resourceType(),
        startedAt: Date.now(),
        response: null,
      };
      tourMp4RequestRecords.push(requestRecord);
      tourMp4RequestsByObject.set(request, requestRecord);
    }
    const pathname = firstPartyRequestPath(request.url());
    if (pathname === FILM_ASSET_PATHS.home || pathname === FILM_ASSET_PATHS.entry) {
      filmModuleRequests.set(request, { url: request.url(), method: request.method(), status: null });
    }
    if (pathname !== filmAssets.strings.pathname) return;
    filmStringsRequests.push({ url: request.url(), method: request.method() });
    if (isExpectedFilmStringsRequest(request)) {
      filmStringsState.requested = true;
      filmStringsState.requestAt ??= Date.now();
    }
  });
  page.on("requestfinished", (request) => {
    if (!isExpectedFilmStringsRequest(request)) return;
    filmStringsState.settled = true;
    filmStringsState.completedAt = Date.now();
  });
  page.on("pageerror", (error) => {
    stats.pageErrors += 1;
    recordFailure(engine, route, viewport, "page-error", error.message);
  });
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    stats.consoleErrors += 1;
    const location = message.location();
    recordFailure(engine, route, viewport, "console-error", message.text(), location.url || asUrl(route));
  });
  page.on("response", (response) => {
    const request = response.request();
    const requestUrl = new URL(response.url());
    const resourceType = request.resourceType();
    const tourMp4RequestRecord = tourMp4RequestsByObject.get(request);
    if (tourMp4RequestRecord) {
      tourMp4RequestRecord.response = {
        request,
        url: response.url(),
        method: request.method(),
        resourceType,
        status: response.status(),
        contentType: response.headers()["content-type"] || "",
        contentLength: response.headers()["content-length"] || "",
        contentRange: response.headers()["content-range"] || "",
      };
    }
    const filmModule = filmModuleRequests.get(request);
    if (filmModule && response.url() === filmAssets.module.href) filmModule.status = response.status();
    if (isExpectedFilmStringsRequest(request) && response.url() === filmAssets.strings.href) {
      filmStringsState.status = response.status();
    }
    const firstParty = requestUrl.origin === BASE_URL.origin && requestUrl.pathname.startsWith(BASE_URL.pathname);
    const externalHttpsImageOrFont = ["image", "font"].includes(resourceType) && requestUrl.protocol === "https:";
    if (resourceType === "document" || (!firstParty && !externalHttpsImageOrFont)) return;

    stats.assetResponses += 1;
    if (response.status() >= 400) {
      stats.assetFailures += 1;
      recordFailure(engine, route, viewport, "asset-http", `${resourceType} returned HTTP ${response.status()}`, response.url());
    }
  });
  page.on("requestfailed", (request) => {
    let requestUrl;
    try {
      requestUrl = new URL(request.url());
    } catch {
      stats.assetFailures += 1;
      recordFailure(engine, route, viewport, "asset-request", request.failure()?.errorText || "request failed", asUrl(route));
      return;
    }
    const resourceType = request.resourceType();
    const firstParty = requestUrl.origin === BASE_URL.origin && requestUrl.pathname.startsWith(BASE_URL.pathname);
    const externalAsset = ["image", "font"].includes(resourceType);
    if (resourceType === "document" || (!firstParty && !externalAsset)) return;

    if (isExpectedFilmStringsRequest(request)) {
      filmStringsState.settled = true;
      filmStringsState.completedAt = Date.now();
      filmStringsState.errorText = request.failure()?.errorText || "request failed";
    }

    const scopedHeroAbort = engine === "Chromium" && route === "./" &&
      (viewport === "desktop" || viewport === "mobile") && request.method() === "GET" &&
      resourceType === "media" && requestUrl.href === HERO_WEBM_URL &&
      request.failure()?.errorText === "net::ERR_ABORTED";
    if (scopedHeroAbort) {
      deferredHeroAborts.push(Date.now());
      return;
    }

    if (requestUrl.href === TOUR_MP4_URL && request.method() === "GET" && resourceType === "media") {
      const failedAt = Date.now();
      const requestFailure = request.failure();
      const errorText = typeof requestFailure?.errorText === "string" && requestFailure.errorText
        ? requestFailure.errorText
        : "request failed";
      const requestRecord = tourMp4RequestsByObject.get(request);
      const selectionStartedAt = tourMp4CloseWindow.selectionStartedAt;
      const closeActionStartedAt = tourMp4CloseWindow.closeActionStartedAt;
      const allowedCodes = knownTourMp4AbortCodes(engine);
      const requestStartedDuringSelection = Boolean(requestRecord?.request === request &&
        requestRecord.url === TOUR_MP4_URL && requestRecord.method === "GET" && requestRecord.resourceType === "media" &&
        selectionStartedAt !== null && requestRecord.startedAt >= selectionStartedAt &&
        failedAt >= requestRecord.startedAt &&
        (closeActionStartedAt === null || requestRecord.startedAt <= closeActionStartedAt));
      const beforePageTerminal = !pageTerminal.closed &&
        (pageTerminal.closedAt === null || failedAt <= pageTerminal.closedAt);
      const phase = closeActionStartedAt !== null && failedAt >= closeActionStartedAt ? "close" : "preload";
      const failureInSelectionWindow = beforePageTerminal &&
        (closeActionStartedAt === null || failedAt <= closeActionStartedAt || phase === "close");
      const scopedCloseAbort = route === "./" && (viewport === "desktop" || viewport === "mobile") &&
        allowedCodes.has(errorText) && Boolean(requestFailure) && requestStartedDuringSelection && failureInSelectionWindow;
      if (scopedCloseAbort) {
        deferredTourMp4Aborts.push({ request, requestRecord, url: requestUrl.href, errorText, failedAt, phase,
          beforePageTerminal, failureEvidence: typeof requestFailure.errorText === "string" && requestFailure.errorText === errorText });
        return;
      }
      tourMp4UnscopedFailures.push({ requestRecord, url: requestUrl.href, errorText, failedAt });
    }

    stats.assetFailures += 1;
    const insecure = !firstParty && requestUrl.protocol !== "https:";
    recordFailure(engine, route, viewport, insecure ? "insecure-external-asset" : "asset-request", request.failure()?.errorText || "request failed", request.url());
  });
  return {
    deferredHeroAborts,
    deferredTourMp4Aborts,
    tourMp4UnscopedFailures,
    tourMp4RequestRecords,
    tourMp4CloseWindow,
    pageTerminal,
    filmAssets,
    filmModuleRequests,
    filmStringsRequests,
    filmStringsState,
  };
}

async function checkPage(context, engine, viewport, route) {
  const stats = results.get(engine);
  stats.pageRuns += 1;
  const page = await context.newPage();
  const legacyTourAssetRequests = [];
  page.on("request", (request) => {
    try {
      const pathname = new URL(request.url()).pathname.toLowerCase();
      if (pathname.endsWith("/assets/tour.js") || pathname.endsWith("/assets/tour.css")) legacyTourAssetRequests.push(pathname);
    } catch { /* Malformed request URLs are reported by the existing network boundary. */ }
  });
  await page.addInitScript(() => {
    const accesses = [];
    Object.defineProperty(window, "__legacyTourStorageAccess", { value: accesses, configurable: false });
    for (const method of ["getItem", "setItem", "removeItem"]) {
      const original = Storage.prototype[method];
      Object.defineProperty(Storage.prototype, method, {
        configurable: true,
        writable: true,
        value: function (key) {
          const name = String(key ?? "");
          if (name.toLowerCase().includes("tour")) accesses.push(method + ":" + name.slice(0, 80));
          return original.apply(this, arguments);
        },
      });
    }
    const originalClear = Storage.prototype.clear;
    Object.defineProperty(Storage.prototype, "clear", {
      configurable: true,
      writable: true,
      value: function () {
        try {
          for (let index = 0; index < this.length; index++) {
            const key = this.key(index);
            if (String(key || "").toLowerCase().includes("tour")) accesses.push("clear:" + String(key).slice(0, 80));
          }
        } catch { accesses.push("clear:uninspectable"); }
        return originalClear.apply(this, arguments);
      },
    });
  });
  const diagnostics = attachPageDiagnostics(page, engine, route, viewport.name);
  let heroFrameState = null;

  let response;
  try {
    response = await page.goto(asUrl(route), { waitUntil: "load", timeout: NAVIGATION_TIMEOUT_MS });
  } catch (error) {
    recordFailure(engine, route, viewport.name, "navigation", error.message);
    await closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport.name, heroFrameState);
    return;
  }

  probe(engine, route, viewport.name, "http-200", response?.status() === 200, `Expected HTTP 200; received ${response?.status() ?? "no response"}.`);
  if (response?.status() !== 200) {
    await closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport.name, heroFrameState);
    return;
  }

  const expectedPath = new URL(asUrl(route)).pathname;
  const initialContent = await page.evaluate(() => {
    const isVisible = (element) => {
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
    };
    const heading = [...document.querySelectorAll("h1")].find(isVisible);
    return {
      title: document.title.trim(),
      heading: heading?.innerText.trim() || "",
      bodyTextLength: document.body?.innerText.trim().length || 0,
      locationPath: location.pathname,
    };
  });
  probe(engine, route, viewport.name, "route-path", initialContent.locationPath === expectedPath, `Expected path ${expectedPath}; received ${initialContent.locationPath}.`, page.url());
  probe(engine, route, viewport.name, "page-title", initialContent.title.length > 0, "Document title is empty.", page.url());
  probe(engine, route, viewport.name, "visible-content", initialContent.heading.length > 0 && initialContent.bodyTextLength >= 30, "Expected a visible H1 and at least 30 characters of page text.", page.url());

  if (engine === "Chromium" && route === "./") {
    heroFrameState = await waitForDecodedHeroFrame(page);
    const decoded = hasDecodedHeroFrame(heroFrameState);
    probe(engine, route, viewport.name, "hero-webm-frame", decoded,
      "The homepage Hero WebM did not expose a decoded native frame.", page.url());
  }
  await inspectFilmNavigation(page, engine, route, viewport.name, legacyTourAssetRequests, diagnostics);
  await scrollForLazyAssets(page);
  if (route === './') await verifyHomeFilmPosters(page, engine, viewport.name);
  const layout = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    documentWidth: document.documentElement.scrollWidth,
    bodyWidth: document.body?.scrollWidth || 0,
  }));
  const widest = Math.max(layout.documentWidth, layout.bodyWidth);
  probe(engine, route, viewport.name, "horizontal-overflow", widest <= layout.clientWidth + 1, `Horizontal overflow: content ${widest}px, viewport ${layout.clientWidth}px.`, page.url());

  if (viewport.name === "mobile" && APP_ROUTES.includes(route)) {
    await inspectAppNavigation(page, engine, route);
  }
  if (viewport.name === "mobile" && route === "installed-files.html") {
    await inspectDocumentNavigation(page, engine, route);
  }
  if (engine === "Chromium" && viewport.name === "mobile" && route === "installed-files.html") {
    try {
      await checkInstalledFiles(page, { engine, viewport });
      probe(engine, route, viewport.name, "installed-files-evidence", true, "Installed-files evidence interaction passed.", page.url());
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error);
      probe(engine, route, viewport.name, "installed-files-evidence", false, `Installed-files evidence interaction failed: ${detail}`, page.url());
    }
  }
  if (viewport.name === "mobile" && FEATURE_ROUTES.includes(route)) {
    await replayFeatureGuide(page, engine, route);
  }
  if (viewport.name === "mobile" && (route === "./" || route === "app-ui/index.html" || route === "installed-files.html")) {
    await switchLocaleAndReturn(page, engine, route);
  }

  await page.waitForTimeout(100);
  await closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport.name, heroFrameState);
}

function markdownSummary(routeSource, expectedPages) {
  const rows = ENGINES.map(({ name }) => {
    const stats = results.get(name);
    const probeCell = (key) => {
      const probeStats = stats.probes[key] || { passed: 0, total: 0 };
      return `${probeStats.passed}/${probeStats.total}`;
    };
    return `| ${name} ${stats.browserVersion} | ${stats.pageRuns}/${expectedPages * VIEWPORTS.length} | ${probeCell("http-200")} | ${probeCell("page-title")} | ${probeCell("visible-content")} | ${probeCell("horizontal-overflow")} | ${probeCell("installed-files-evidence")} | ${probeCell("hero-webm-frame")} | ${probeCell("hero-webm-abort-proof")} | ${stats.assetResponses}/${stats.assetFailures} | ${stats.pageErrors} | ${stats.consoleErrors} | ${probeCell("app-navigation")} | ${probeCell("guide-replay-complete")} | ${probeCell("locale-return-to-english")} | ${probeCell("film-strings-cache-version")} | ${probeCell("film-strings-http-200")} | ${probeCell("film-module-cache-and-http")} | ${probeCell("film-jump-control")} | ${probeCell("keyboard-film-jump-native-or-download-fallback")} | ${probeCell("film-jump-mp4-close")} | ${probeCell("film-jump-mp4-close-abort-proof")} | ${probeCell("film-entry-route-and-target")} | ${probeCell("legacy-tour-removed")} | ${probeCell("home-film-posters")} |`;
  });

  const lines = [
    "## ShadowPlayer deployed browser check",
    "",
    `Target: ${BASE_URL.href}`,
    `Route source: ${routeSource}`,
    `Route count: ${expectedPages}; viewport sizes: 1366×768 and 390×844; engines: Chromium, Firefox, WebKit.`,
    "",
    "| Engine | Page loads | HTTP 200 | Title | Visible content | No horizontal overflow | Installed files evidence | Hero WebM frame | Hero WebM abort proof | Assets checked/failed | Page errors | Console errors | App navigation | Guide replay | Locale round trip | Film strings cache version | Film strings HTTP 200 | Film module cache and HTTP | Film jump | Keyboard film or fallback | Film player close | Film MP4 close abort proof | Inner film entry | Legacy tour absent | Home film posters |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ...rows,
    "",
    `Result: ${failures.length === 0 ? "PASS" : `FAIL (${failures.length} issue(s))`}.`,
    `Elapsed: ${Math.round((Date.now() - startedAt) / 1_000)} seconds.`,
    "",
  ];

  if (failures.length) {
    lines.push("### Failures", "", "| Engine | Viewport | Check | URL | Details |", "| --- | --- | --- | --- | --- |");
    for (const failure of failures.slice(0, 160)) {
      const detail = displayText(failure.message, 220).replace(/\|/g, "\\|");
      lines.push(`| ${failure.engine} | ${failure.viewport} | ${failure.category} | [${failure.url}](${failure.url}) | ${detail} |`);
    }
    if (failures.length > 160) lines.push("", `${failures.length - 160} additional failures omitted from this summary.`);
    lines.push("");
  }
  return `${lines.join("\n")}\n`;
}
async function writeSummary(routeSource, expectedPages) {
  const summary = markdownSummary(routeSource, expectedPages);
  console.log(summary);
  const summaryPath = process.env.GITHUB_STEP_SUMMARY;
  if (summaryPath) await appendFile(summaryPath, summary, "utf8");
}

async function main() {
  let routePlan;
  try {
    routePlan = await resolveRoutes();
  } catch (error) {
    recordFailure("setup", "./", "n/a", "preflight", error.message, BASE_URL.href);
    await writeSummary("unavailable", EXPECTED_ROUTES.length);
    process.exitCode = 1;
    return;
  }

  if (routePlan.routes.length !== 30) {
    recordFailure("setup", "./", "n/a", "route-count", `Expected 30 routes; received ${routePlan.routes.length}.`, BASE_URL.href);
    await writeSummary(routePlan.source, routePlan.routes.length);
    process.exitCode = 1;
    return;
  }

  for (const { name, launcher } of ENGINES) {
    if (Date.now() - startedAt >= SUITE_TIME_LIMIT_MS) {
      recordFailure(name, "./", "n/a", "suite-time-limit", "Stopped before this browser engine because the 22-minute suite limit was reached.");
      break;
    }

    let browser;
    try {
      browser = await launcher.launch({ headless: true });
      results.get(name).browserVersion = browser.version();
    } catch (error) {
      recordFailure(name, "./", "n/a", "browser-launch", error.message);
      continue;
    }

    try {
      for (const viewport of VIEWPORTS) {
        const context = await browser.newContext({ viewport: { width: viewport.width, height: viewport.height } });
        try {
          let checkedPages = 0;
          for (const route of routePlan.routes) {
            if (Date.now() - startedAt >= SUITE_TIME_LIMIT_MS) {
              recordFailure(name, route, viewport.name, "suite-time-limit", "Stopped remaining pages because the 22-minute suite limit was reached.");
              break;
            }
            await checkPage(context, name, viewport, route);
            checkedPages++;
          }

        } finally {
          await context.close();
        }
        if (Date.now() - startedAt >= SUITE_TIME_LIMIT_MS) break;
      }
    } finally {
      await browser.close();
    }
  }

  await writeSummary(routePlan.source, routePlan.routes.length);
  if (failures.length) process.exitCode = 1;
}

await main();

// OpenAI-Codex_NavD19
// Modified by: OpenAI-Codex_CheckSite46c
// Modified by: OpenAI-Codex_Website01

// Modified by: OpenAI-Codex_UXFix04
// Modified by: OpenAI-Codex_UXFix06_W02b
// Modified by: OpenAI-Codex_UXFix08_W01

// Modified by: OpenAI-Codex_Website01_Dev52
// Modified by: OpenAI-Codex_Website02
