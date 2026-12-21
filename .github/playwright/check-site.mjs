// OpenAI-Codex
import { createHash } from "node:crypto";
import { appendFile, readFile } from "node:fs/promises";
import { chromium, firefox, webkit } from "playwright";

const FIXED_BASE_URL = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const BASE_URL = new URL(FIXED_BASE_URL);
const HERO_WEBM_PATH = "05-hero/shadowplayer_05_hero-loop_v1.webm";
const HERO_WEBM_URL = new URL(`videos/${HERO_WEBM_PATH}`, BASE_URL).href;
const NAVIGATION_TIMEOUT_MS = 12_000;
const SUITE_TIME_LIMIT_MS = 22 * 60 * 1_000;
const startedAt = Date.now();
let heroWebmVerificationPromise;

if (BASE_URL.protocol !== "https:" || !BASE_URL.pathname.endsWith("/")) {
  throw new Error("The target must be the fixed HTTPS GitHub Pages URL with a trailing slash.");
}

const EXPECTED_ROUTES = [
  "./",
  "api-docs.html",
  "architecture.html",
  "guide.html",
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
  audioMeasurements: [],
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

async function closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport, frameState = null) {
  if (engine === "Chromium" && route === "./" && page && !page.isClosed()) {
    frameState = await readHeroFrameState(page);
  }
  try {
    if (page && !page.isClosed()) await page.close();
  } finally {
    await verifyDeferredHeroAborts(diagnostics, engine, route, viewport, frameState);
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
    await picker.waitFor({ state: "visible", timeout: 8_000 });
  } catch (error) {
    recordFailure(engine, route, viewport, "locale-picker", `Language selector is not ready: ${error.message}`);
    return;
  }
  const pickerCount = await picker.count();
  const traditionalChineseOptionCount = await picker.locator('option[value="zh-Hant"]').count();
  probe(engine, route, viewport, "locale-picker", pickerCount === 1 && traditionalChineseOptionCount === 1, `Expected one visible selector with a Traditional Chinese option; selectors=${pickerCount}, options=${traditionalChineseOptionCount}.`);
  if (pickerCount !== 1) return;

  try {
    await picker.selectOption("zh-Hant", { timeout: 4_000 });
    await page.waitForFunction(() => document.documentElement.lang === "zh-Hant" && new URL(location.href).searchParams.get("lang") === "zh-Hant", null, { timeout: 10_000 });
    probe(engine, route, viewport, "locale-to-zh-hant", true, "Language did not switch to Traditional Chinese.");

    await picker.selectOption("en", { timeout: 4_000 });
    await page.waitForFunction(() => document.documentElement.lang === "en" && !new URL(location.href).searchParams.has("lang"), null, { timeout: 10_000 });
    probe(engine, route, viewport, "locale-return-to-english", true, "Language did not return to English.");
  } catch (error) {
    recordFailure(engine, route, viewport, "locale-round-trip", error.message);
  }
}

// Track first-party requests during the tour without suppressing any diagnostics.
function trackTourRequests(page) {
  const pending = new Set();
  const listeners = new Set();
  const notify = () => { for (const listener of listeners) listener(); };
  const started = (request) => {
    const url = new URL(request.url());
    if (url.origin !== BASE_URL.origin || !url.pathname.startsWith(BASE_URL.pathname)) return;
    pending.add(request);
    notify();
  };
  const finished = (request) => { if (pending.delete(request)) notify(); };
  page.on("request", started);
  page.on("requestfinished", finished);
  page.on("requestfailed", finished);
  return {
    idle() {
      return new Promise((resolve, reject) => {
        let quiet;
        const limit = setTimeout(() => {
          clearTimeout(quiet);
          listeners.delete(check);
          reject(new Error("Tour resources did not settle within 16 seconds."));
        }, 16000);
        const check = () => {
          clearTimeout(quiet);
          if (pending.size) return;
          quiet = setTimeout(() => {
            clearTimeout(limit);
            listeners.delete(check);
            resolve();
          }, 250);
        };
        listeners.add(check);
        check();
      });
    },
    dispose() {
      page.off("request", started);
      page.off("requestfinished", finished);
      page.off("requestfailed", finished);
    }
  };
}

async function inspectTour(page, engine, route, viewport) {
  const entry = page.locator("[data-tour-start]");
  const count = await entry.count();
  const reachable = count === 1 && await entry.evaluate((node) => {
    const rect = node.getBoundingClientRect();
    const style = getComputedStyle(node);
    if (rect.width && rect.height && style.visibility !== "hidden" && style.display !== "none") return true;
    const details = node.closest("details");
    const panel = node.closest("[id]");
    return Boolean(details?.querySelector("summary") ||
      (panel && document.querySelector('[aria-controls="' + CSS.escape(panel.id) + '"]')));
  });
  probe(engine, route, viewport, "tour-entry", reachable, "Expected one reachable tour entry.");
  if (!reachable || route !== "./") return;
  const originalUrl = page.url();
  const dialog = page.locator("dialog.tour-dialog");
  const activity = trackTourRequests(page);
  let category = "tour-open";
  try {
    await entry.click({ timeout: 4000 });
    await dialog.waitFor({ state: "visible", timeout: 4000 });
    await page.waitForFunction(() => {
      const frame = document.querySelector(".tour-dialog iframe[data-tour-preview]");
      return Boolean(document.querySelector(".tour-dialog [data-tour-failure]") ||
        frame?.contentDocument?.querySelector("[data-tour-focus]"));
    }, null, { timeout: 16000 });
    if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Tour preview failed.");
    probe(engine, route, viewport, category, true, "Tour preview did not open.");
    category = "tour-assets";
    await page.waitForFunction(() => {
      if (document.querySelector(".tour-dialog [data-tour-failure]")) return true;
      const doc = document.querySelector(".tour-dialog iframe[data-tour-preview]")?.contentDocument;
      const sheet = [...(doc?.querySelectorAll('link[rel="stylesheet"]') || [])]
        .find((link) => new URL(link.href).pathname.endsWith("/assets/system.css"));
      const logo = doc?.querySelector(".nav__logo");
      const image = doc?.querySelector('img[src$="/assets/brand/shadowplayer-banner-1600.jpg"]');
      if (!sheet?.sheet || !logo || !image?.complete || !image.naturalWidth) return false;
      try {
        const style = doc.defaultView.getComputedStyle(logo);
        const imageStyle = doc.defaultView.getComputedStyle(image);
        const rect = image.getBoundingClientRect();
        return sheet.sheet.cssRules.length > 0 && ["flex", "inline-flex"].includes(style.display) &&
          doc.defaultView.getComputedStyle(doc.documentElement).boxSizing === "border-box" &&
          imageStyle.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
      } catch { return false; }
    }, null, { timeout: 16000 });
    if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Tour preview failed.");
    probe(engine, route, viewport, category, true, "Preview CSS or the visible banner did not load.");
    category = "tour-progress";
    const initial = Number(await dialog.locator("[data-tour-progress]").inputValue());
    await page.waitForFunction((value) => Number(document.querySelector(".tour-dialog [data-tour-progress]")?.value) > value,
      initial, { timeout: 4000 });
    await dialog.locator('[data-tour-action="play"]').click({ timeout: 3000 });
    await page.waitForFunction(() => document.querySelector(".tour-dialog")?.dataset.tourPlaying === "false", null, { timeout: 2000 });
    probe(engine, route, viewport, category, true, "Tour did not advance and pause.");
    await activity.idle();
    category = "tour-landscape";
    await activity.idle();
    const originalViewport = page.viewportSize();
    try {
      await page.setViewportSize({ width: 568, height: 320 });
      await page.waitForFunction(() => {
        const dialog = document.querySelector(".tour-dialog");
        const rect = (selector) => dialog?.querySelector(selector)?.getBoundingClientRect();
        const stage = rect(".tour-stage"), story = rect(".tour-story");
        const caption = rect(".tour-caption"), link = rect("[data-tour-open]");
        // OpenAI-Codex
        const controls = [...(dialog?.querySelectorAll(
          ".tour-header-actions > .tour-button, .tour-header-actions > .tour-settings > summary.tour-button, " +
          ".tour-controls .tour-button, .tour-controls .tour-select, .tour-controls .tour-range, .tour-stage > .tour-stage-toggle"
        ) || [])];
        const frame = dialog?.querySelector("iframe[data-tour-preview]");
        const focus = frame?.contentDocument?.querySelector("[data-tour-focus]")?.getBoundingClientRect();
        const visible = (r) => r && r.width > 0 && r.height > 0 &&
          r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
        return dialog?.dataset.tourPlaying === "false" && dialog.scrollWidth <= dialog.clientWidth &&
          visible(stage) && stage.height >= 110 && visible(story) &&
          (stage.right <= story.left || story.right <= stage.left) &&
          visible(caption) && caption.height >= 40 && visible(link) && link.height >= 44 &&
          controls.length === 12 && controls.every((node) => {
            const r = node.getBoundingClientRect();
            const style = getComputedStyle(node);
            return style.display !== "none" && style.visibility !== "hidden" &&
              visible(r) && r.width >= 44 && r.height >= 44;
          }) && focus && focus.bottom > 0 && focus.top < frame.contentWindow.innerHeight;
      }, null, { timeout: 4000 });
      probe(engine, route, viewport, category, true, "Landscape tour controls or preview are clipped.");
      // OpenAI-Codex
      const settings = dialog.locator(".tour-header-actions > .tour-settings");
      const summary = settings.locator(":scope > summary");
      const panel = settings.locator(".tour-settings-panel");
      await summary.click({ timeout: 3000 });
      await panel.waitFor({ state: "visible", timeout: 3000 });
      const panelLayout = await panel.evaluate((node) => {
        const r = node.getBoundingClientRect();
        const previous = node.scrollTop;
        node.scrollTop = node.scrollHeight;
        const scrolls = node.scrollTop > 0;
        node.scrollTop = previous;
        return { inView: r.width > 0 && r.height > 0 && r.left >= 0 && r.top >= 0 &&
          r.right <= innerWidth && r.bottom <= innerHeight, scrolls };
      });
      if (!panelLayout.inView || !panelLayout.scrolls) throw new Error("Landscape settings panel is clipped or cannot scroll.");
      const format = panel.locator(".tour-setting > select.tour-select").first();
      await format.scrollIntoViewIfNeeded();
      const formatReady = await format.evaluate((node) => {
        const r = node.getBoundingClientRect();
        const panelRect = node.closest(".tour-settings-panel").getBoundingClientRect();
        return r.width >= 44 && r.height >= 44 && r.top >= panelRect.top && r.bottom <= panelRect.bottom &&
          [...node.options].map((option) => option.value).join(",") === "full,teaser,trailer";
      });
      if (!formatReady) throw new Error("Landscape format selector is clipped or missing options.");
      const originalFormat = await format.inputValue();
      const alternateFormat = originalFormat === "full" ? "teaser" : "full";
      await format.selectOption(alternateFormat, { timeout: 3000 });
      if (await format.inputValue() !== alternateFormat) throw new Error("Landscape format selection did not change.");
      await format.selectOption(originalFormat, { timeout: 3000 });
      if (await format.inputValue() !== originalFormat) throw new Error("Landscape format selection did not restore.");
      await summary.click({ timeout: 3000 });
      await panel.waitFor({ state: "hidden", timeout: 3000 });
      if (await settings.evaluate((node) => node.open)) throw new Error("Landscape settings did not close.");
      await activity.idle();
    } finally {
      if (originalViewport) await page.setViewportSize(originalViewport);
    }
    category = "tour-chapter";
    await dialog.locator("[data-tour-chapter]").selectOption({ index: 2 }, { timeout: 3000 });
    await page.waitForFunction(() => {
      const link = document.querySelector(".tour-dialog [data-tour-open]");
      const frame = document.querySelector(".tour-dialog iframe[data-tour-preview]");
      return document.querySelector(".tour-dialog [data-tour-failure]") ||
        link && new URL(link.href).pathname.endsWith("/app-ui/teach.html") &&
        Boolean(frame?.contentDocument?.querySelector("#teach-title[data-tour-focus]")) &&
        Boolean(frame?.contentDocument?.querySelector("[data-tour-synthetic]")) &&
        Boolean(frame?.contentDocument?.querySelector("[data-teach-list] li")) &&
        !/[{][a-zA-Z]+[}]/.test(frame?.contentDocument?.querySelector("[data-teach-status]")?.textContent || "");
    }, null, { timeout: 16000 });
    if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Tour preview failed.");
    probe(engine, route, viewport, category, true, "The Teach chapter did not show its matching page.");
    category = "tour-route-coverage";
    if (engine === "Chromium") {
      await activity.idle();
      await dialog.locator("[data-tour-chapter]").selectOption({ index: 0 }, { timeout: 3000 });
      const seen = new Set();
      let previous = "";
      for (let index = 0; index < expectedRouteKeys.size; index++) {
        const remaining = SUITE_TIME_LIMIT_MS - (Date.now() - startedAt);
        if (remaining <= 0) throw new Error("Suite time limit reached during tour coverage.");
        await page.waitForFunction((prior) => {
          if (document.querySelector(".tour-dialog [data-tour-failure]")) return true;
          const link = document.querySelector(".tour-dialog [data-tour-open]");
          const doc = document.querySelector(".tour-dialog iframe[data-tour-preview]")?.contentDocument;
          const focus = doc?.querySelector("[data-tour-focus]");
          const rect = focus?.getBoundingClientRect();
          return Boolean(link && new URL(link.href).pathname !== prior && doc &&
            new URL(doc.baseURI).pathname === new URL(link.href).pathname &&
            new URL(link.href).origin === location.origin && doc.title.includes("ShadowPlayer") &&
            doc.querySelector("main h1")?.textContent.trim() &&
            rect?.width > 0 && rect.height > 0 && doc.body.innerText.trim().length >= 30);
        }, previous, { timeout: Math.min(16000, remaining) });
        if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Tour preview failed.");
        const href = await dialog.locator("[data-tour-open]").evaluate((link) => link.href);
        const url = new URL(href);
        const key = routeKey(url);
        if (url.origin !== BASE_URL.origin || !url.pathname.startsWith(BASE_URL.pathname) ||
          !expectedRouteKeys.has(key) || seen.has(key)) throw new Error("Unexpected tour route: " + key);
        seen.add(key);
        previous = url.pathname;
        await activity.idle();
        if (index + 1 < expectedRouteKeys.size) {
          await dialog.locator('[data-tour-action="next"]').click({ timeout: 3000 });
        }
      }
      probe(engine, route, viewport, category, seen.size === expectedRouteKeys.size,
        "Expected all public pages in the tour.");
    }
    await activity.idle();
    category = "tour-return";
    await dialog.locator("[data-tour-exit]").click({ timeout: 3000 });
    await dialog.waitFor({ state: "detached", timeout: 3000 });
    const restored = await entry.evaluate((node) => document.activeElement === node);
    probe(engine, route, viewport, category, restored && page.url() === originalUrl, "Tour did not restore focus and the original URL.");
  } catch (error) {
    probe(engine, route, viewport, category, false, error.message);
  } finally {
    activity.dispose();
  }
}

// Run only after all 29 page checks have finished, so navigation cannot cancel their requests.
// Each stage uses a fresh page. Failures remain fatal and do not prevent later stages.
async function inspectTourAudioAndEnding(context, engine, viewport) {
  const route = "./";
  const runStage = async (category, inspect, { lang, viewportSize } = {}) => {
    let page, activity, step = "open homepage", heroFrameState = null;
    let diagnostics = { deferredHeroAborts: [] };
    const mark = (value) => { step = value; };
    try {
      page = await context.newPage();
      diagnostics = attachPageDiagnostics(page, engine, route, viewport.name);
      activity = trackTourRequests(page);
      if (viewportSize) await page.setViewportSize(viewportSize);
      const url = new URL(asUrl(route));
      if (lang) url.searchParams.set("lang", lang);
      const response = await page.goto(url.href, { waitUntil: "load", timeout: NAVIGATION_TIMEOUT_MS });
      if (response?.status() !== 200) throw new Error("Tour check could not load the homepage.");
      if (engine === "Chromium") {
        heroFrameState = await waitForDecodedHeroFrame(page);
        const ready = hasDecodedHeroFrame(heroFrameState);
        probe(engine, route, viewport.name, "hero-webm-frame", ready,
          "The homepage Hero WebM did not expose a decoded native frame before tour interaction.", page.url());
        if (!ready) throw new Error("Homepage Hero WebM frame was unavailable before tour interaction.");
      }
      // The module continues importing homepage scripts after the load event.
      // Await its existing module evaluation before interacting or closing the page.
      await page.evaluate(async (expectedLang) => {
        const boot = document.querySelector('script[type="module"][src*="i18n-boot.js"]');
        if (!boot?.src) throw new Error("Homepage initialization module is missing.");
        let timer;
        try {
          await Promise.race([import(boot.src), new Promise((_, reject) => {
            timer = setTimeout(() => reject(new Error("Homepage initialization timed out.")), 16000);
          })]);
        } finally { clearTimeout(timer); }
        if (expectedLang && document.documentElement.lang !== expectedLang) {
          throw new Error("Homepage locale did not initialize: " + expectedLang);
        }
      }, lang);
      await activity.idle();
      await inspect({ page, activity, mark });
      await activity.idle();
      probe(engine, route, viewport.name, category, true, "");
    } catch (error) {
      let buttons = null;
      let settleError = null;
      if (page && !page.isClosed()) {
        try { await activity?.idle(); } catch (idleError) { settleError = idleError.message; }
        try {
          buttons = await page.evaluate(() => ({ audioProbe: globalThis.__shadowPlayerAudioProbe || null, controls: Object.fromEntries(["music", "sound"].map((name) => {
            const node = document.querySelector(".tour-dialog [data-tour-" + name + "]");
            return [name, node ? { pressed: node.getAttribute("aria-pressed"), busy: node.getAttribute("aria-busy"), label: node.getAttribute("aria-label") } : null];
          })) }));
        } catch (snapshotError) {
          buttons = { snapshotError: snapshotError.message };
        }
      }
      const detail = "Step: " + step + "; buttons: " + JSON.stringify(buttons) +
        (settleError ? "; resource settling: " + settleError : "") + "; " + error.message;
      console.error("Tour check failed for", engine, viewport.name, category, detail, error);
      probe(engine, route, viewport.name, category, false, detail);
    } finally {
      activity?.dispose();
      await closePageWithHeroAbortProof(page, diagnostics, engine, route, viewport.name, heroFrameState);
    }
  };

  await runStage("tour-audio-clock", async ({ page, mark }) => {
    mark("real AudioContext user activation");
    await page.evaluate(() => {
      const button = document.createElement("button");
      button.id = "shadowplayer-ci-audio-probe";
      button.textContent = "Check audio output";
      button.style.cssText = "position:fixed;top:12px;left:12px;z-index:2147483647";
      const result = globalThis.__shadowPlayerAudioProbe = { done: false };
      button.addEventListener("click", async () => {
        let ctx, oscillator, timer;
        try {
          ctx = new AudioContext();
          result.initialState = ctx.state;
          await Promise.race([ctx.resume(), new Promise((_, reject) => {
            timer = setTimeout(() => reject(new Error("AudioContext resume timed out")), 3500);
          })]);
          clearTimeout(timer);
          result.runningState = ctx.state;
          const gain = ctx.createGain();
          gain.gain.value = 0.01;
          oscillator = ctx.createOscillator();
          oscillator.connect(gain);
          gain.connect(ctx.destination);
          oscillator.start();
          result.startTime = ctx.currentTime;
          const observedAt = performance.now();
          await new Promise((resolve) => setTimeout(resolve, 300));
          // Some hosted WebKit audio outputs start their clock after resume resolves.
          // Observe the same context for a bounded period without another activation.
          while ((performance.now() - observedAt < 300 || ctx.currentTime <= result.startTime) &&
              ctx.state === "running" && performance.now() - observedAt < 2200) {
            await new Promise((resolve) => setTimeout(resolve, 50));
          }
          result.endTime = ctx.currentTime;
          result.observationMs = performance.now() - observedAt;
          result.finalState = ctx.state;
        } catch (error) {
          result.error = error.name + ": " + error.message;
        } finally {
          clearTimeout(timer);
          if (oscillator) { try { oscillator.stop(); } catch {} }
          if (ctx) {
            try { await ctx.close(); result.closedState = ctx.state; } catch (error) { result.closeError = error.message; }
          }
          result.done = true;
        }
      }, { once: true });
      document.body.append(button);
    });
    await page.locator("#shadowplayer-ci-audio-probe").click({ timeout: 4000 });
    await page.waitForFunction(() => globalThis.__shadowPlayerAudioProbe?.done, null, { timeout: 10000 });
    const result = await page.evaluate(() => globalThis.__shadowPlayerAudioProbe);
    console.log("Real audio clock", engine, viewport.name, JSON.stringify(result));
    if (result.error || result.closeError || result.runningState !== "running" ||
        result.finalState !== "running" || result.closedState !== "closed" ||
        !(result.observationMs >= 300 && result.observationMs < 3000) || !(result.endTime > result.startTime)) {
      throw new Error("Real AudioContext did not advance: " + JSON.stringify(result));
    }
  });

  const tourTools = ({ page, activity, mark }) => {
    const entry = page.locator("[data-tour-start]");
    const dialog = page.locator("dialog.tour-dialog");
    const music = dialog.locator("[data-tour-music]");
    const sound = dialog.locator("[data-tour-sound]");
    const play = dialog.locator('[data-tour-action="play"]');
    const progress = dialog.locator("[data-tour-progress]");
    const next = dialog.locator('[data-tour-action="next"]');
    const waitPressed = async (selector, value) => {
      mark("wait " + selector + " pressed=" + value);
      await page.waitForFunction(({ selector, value }) => {
        const node = document.querySelector(".tour-dialog " + selector);
        return node?.getAttribute("aria-pressed") === String(value) &&
          node.getAttribute("aria-busy") !== "true";
      }, { selector, value }, { timeout: 5000 });
    };
    const open = async () => {
      mark("open tour and pause");
      await entry.click({ timeout: 4000 });
      await dialog.waitFor({ state: "visible", timeout: 4000 });
      await page.waitForFunction(() => Boolean(document.querySelector(".tour-dialog [data-tour-failure]") ||
        document.querySelector(".tour-dialog iframe[data-tour-preview]")?.contentDocument?.querySelector("[data-tour-focus]")),
        null, { timeout: 16000 });
      if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Tour preview failed.");
      if (await dialog.getAttribute("data-tour-playing") === "true") await play.click({ timeout: 3000 });
      await page.waitForFunction(() => document.querySelector(".tour-dialog")?.dataset.tourPlaying === "false",
        null, { timeout: 3000 });
      await activity.idle();
    };
    const controlsOff = async () => {
      await waitPressed("[data-tour-music]", false);
      await waitPressed("[data-tour-sound]", false);
    };
    return { entry, dialog, music, sound, play, progress, next, waitPressed, open, controlsOff };
  };

  // Open and seek through the real player after the route crawl has settled.
  // The first direct SVG group contains the hero, including its nested SVG.
  if (viewport.name === "desktop") await runStage("tour-cinema-visibility", async (stage) => {
    const { page, activity, mark } = stage;
    const { open, progress } = tourTools(stage);
    await open();
    for (const [position, heroVisible, insetVisible] of [[0, true, false], [40000, false, false],
      [59000, false, false], [162000, false, true]]) {
      mark("inspect cinema layers at " + position + "ms");
      await progress.evaluate((node, value) => {
        node.value = String(value);
        node.dispatchEvent(new Event("input", { bubbles: true }));
      }, position);
      await page.waitForFunction((value) => {
        const dialog = document.querySelector(".tour-dialog");
        return Number(dialog?.querySelector("[data-tour-progress]")?.value) === value &&
          dialog?.querySelector(".tour-stage")?.getAttribute("aria-busy") === "false";
      }, position, { timeout: 16000 });
      await activity.idle();
      const layers = await page.evaluate(() => {
        const root = document.querySelector(".tour-dialog .tour-cinema-shots > svg");
        const hero = root?.querySelector(":scope > g");
        const heroGraphic = hero?.querySelector("svg");
        const inset = root?.querySelector(":scope > svg");
        const painted = (node) => {
          if (!node) return null;
          for (let el = node; el; el = el.parentElement) {
            const style = getComputedStyle(el);
            if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
          }
          const r = node.getBoundingClientRect();
          return r.width > 0 && r.height > 0;
        };
        return { hero: painted(hero), heroGraphic: painted(heroGraphic), inset: painted(inset), nestedHero: Boolean(heroGraphic) };
      });
      if (!layers.nestedHero || layers.hero !== heroVisible || layers.heroGraphic !== heroVisible || layers.inset !== insetVisible) {
        throw new Error("Unexpected computed cinema visibility at " + position + "ms: " + JSON.stringify(layers));
      }
    }
  });

  // Check the visible source text against the actual SVG paint after the page crawl.
  for (const [lang, category] of [["en", "tour-document-art-overlap"], ["zh-Hant", "tour-document-art-overlap"],
    ["fr", "tour-source-art-overlap"]]) if (viewport.name === (lang === "fr" ? "mobile" : "desktop"))
    await runStage(category, async (stage) => {
    const { page, activity, mark } = stage;
    const { open, progress } = tourTools(stage);
    const profiles = [
      { width: 1366, height: 768, lang: "en" }, { width: 768, height: 1024, lang: "en" },
      { width: 390, height: 844, lang: "zh-Hant" }, { width: 568, height: 320, lang: "zh-Hant" },
      { width: 390, height: 844, lang: "fr" }
    ];
    const sourceCases = [
      [25300, "app-ui/monitor.html"], [123100, "features/nav-teach.html"],
      [159100, "app-ui/imitate.html"], [171100, "features/nav-imitate.html"],
      [207100, "app-ui/ai-assist.html"], [243100, "app-ui/learning-data.html"],
      [281900, "features/export-learning-package.html"]
    ];
    await open();
    for (const profile of profiles.filter((item) => item.lang === lang)) {
      await page.setViewportSize({ width: profile.width, height: profile.height });
      let paintedSourceScenes = 0;
      for (const [position, sourcePath] of lang === "fr" ? sourceCases : [[300500], [338900], [342800]]) {
        const label = `${profile.width}x${profile.height} ${profile.lang} ${position}ms`;
        mark("inspect document artwork " + label);
        await progress.evaluate((node, value) => {
          node.value = String(value);
          node.dispatchEvent(new Event("input", { bubbles: true }));
        }, position);
        await page.waitForFunction(({ value, sourcePath }) => {
          const dialog = document.querySelector(".tour-dialog");
          const doc = dialog?.querySelector(".tour-screen iframe[data-tour-preview]")?.contentDocument;
          return Number(dialog?.querySelector("[data-tour-progress]")?.value) === value &&
            dialog?.querySelector(".tour-stage")?.getAttribute("aria-busy") === "false" &&
            Boolean(doc?.querySelector("[data-tour-focus]")) &&
            (!sourcePath || new URL(doc.baseURI).pathname.endsWith("/" + sourcePath));
        }, { value: position, sourcePath }, { timeout: 16000 });
        await activity.idle();
        const result = await page.evaluate(async (protectSource) => {
          const stage = document.querySelector(".tour-dialog .tour-stage");
          const screen = stage?.querySelector(".tour-screen");
          const frame = screen?.querySelector("iframe[data-tour-preview]");
          const doc = frame?.contentDocument;
          if (!stage || !screen || !frame || !doc?.defaultView || !frame.clientWidth || !frame.clientHeight) {
            throw new Error("Document preview geometry is unavailable.");
          }
          const intersect = (a, b) => {
            const r = { left: Math.max(a.left, b.left), top: Math.max(a.top, b.top),
              right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom) };
            return r.right > r.left && r.bottom > r.top ? r : null;
          };
          const visible = (node, win) => {
            let opacity = 1;
            for (let el = node; el; el = el.parentElement) {
              const s = win.getComputedStyle(el);
              if (s.display === "none" || s.visibility === "hidden") return 0;
              opacity *= Number(s.opacity);
            }
            return opacity;
          };
          const stageRect = stage.getBoundingClientRect(), screenRect = screen.getBoundingClientRect();
          const frameRect = frame.getBoundingClientRect(), sx = frameRect.width / frame.clientWidth;
          const sy = frameRect.height / frame.clientHeight;
          const textRects = [], seen = new Set();
          const addRect = (r) => {
            const local = intersect(r, { left: 0, top: 0, right: frame.clientWidth, bottom: frame.clientHeight });
            if (!local) return false;
            const mapped = { left: frameRect.left + local.left * sx, right: frameRect.left + local.right * sx,
              top: frameRect.top + local.top * sy, bottom: frameRect.top + local.bottom * sy };
            const clipped = intersect(mapped, screenRect);
            const inStage = clipped && intersect(clipped, stageRect);
            if (inStage) textRects.push(inStage);
            return Boolean(inStage);
          };
          if (protectSource) {
            // A board or SVG can have no text. Protect the selected source
            // rectangles and their visible controls as well as their labels.
            const targets = [...doc.querySelectorAll("[data-tour-focus], [data-tour-keep]")];
            const controls = targets.flatMap((node) => [...node.querySelectorAll(
              "button, select, input, [data-tour-example] .is-current")]);
            for (const node of new Set([...targets, ...controls])) {
              if (visible(node, doc.defaultView)) addRect(node.getBoundingClientRect());
            }
            if (new URL(doc.baseURI).pathname.endsWith("/app-ui/ai-assist.html")) {
              for (const selector of ["[data-ai-provider]", "[data-ai-preview]"]) {
                const node = doc.querySelector(selector);
                if (!node || !visible(node, doc.defaultView) || !addRect(node.getBoundingClientRect())) {
                  throw new Error("AI source control is not visible: " + selector);
                }
              }
            }
          } else for (const target of doc.querySelectorAll("[data-tour-focus], [data-tour-keep]")) {
            const walker = doc.createTreeWalker(target, NodeFilter.SHOW_TEXT);
            for (let node; (node = walker.nextNode());) {
              const parent = node.parentElement;
              if (seen.has(node) || !node.textContent.trim() || !parent || parent.closest("script, style, title, desc") ||
                  !visible(parent, doc.defaultView)) continue;
              seen.add(node);
              const range = doc.createRange(); range.selectNodeContents(node);
              for (const r of range.getClientRects()) addRect(r);
            }
          }
          if (!textRects.length) throw new Error("No visible focused source content to inspect.");
          const layers = [
            ["legacy", stage.querySelector(".tour-illustration > svg"), false],
            ["cinema", stage.querySelector(".tour-cinema-shots > svg"), true]
          ];
          const results = [];
          for (const [name, root, insetOnly] of layers) {
            if (!root || (insetOnly && !root.querySelector(":scope > svg"))) throw new Error("Missing " + name + " SVG.");
            const opacity = visible(root, window), bounds = root.getBoundingClientRect();
            const band = protectSource && insetOnly ? stage.dataset.cinemaArtReserved || "" : "";
            let paintBounds = bounds;
            if (band) {
              if (!["right", "bottom"].includes(band) || !opacity || !bounds.width || !bounds.height) {
                throw new Error("Reserved cinema artwork is unavailable: " + band);
              }
              // The wrapper clips the SVG after it is painted. Account for its
              // computed inset when comparing pixels with the source viewport.
              const wrapper = root.parentElement, rect = wrapper.getBoundingClientRect();
              const clip = getComputedStyle(wrapper).clipPath.match(/^inset\(([^)]+)\)$/);
              if (!clip) throw new Error("Missing cinema inset clip: " + band);
              const values = clip[1].trim().split(/\s+/);
              if (values.length < 1 || values.length > 4 ||
                  values.some((v) => !/^(?:\d*\.)?\d+(?:px|%)?$/.test(v))) {
                throw new Error("Unsupported cinema inset: " + clip[1]);
              }
              const [top, right = top, bottom = top, left = right] = values;
              const length = (value, size) => parseFloat(value) * (value.endsWith("%") ? size / 100 : 1);
              paintBounds = intersect(bounds, {
                left: rect.left + length(left, rect.width), right: rect.right - length(right, rect.width),
                top: rect.top + length(top, rect.height), bottom: rect.bottom - length(bottom, rect.height)
              });
              if (!paintBounds) throw new Error("Empty cinema inset: " + band);
            }
            const overlaps = opacity && bounds.width > 0 && bounds.height > 0
              ? textRects.map((r) => intersect(r, paintBounds)).filter(Boolean) : [];
            if (!overlaps.length && !(protectSource && insetOnly && opacity && bounds.width && bounds.height)) {
              results.push({ name, state: opacity ? "outside source" : "hidden" }); continue;
            }
            // Inline computed paint styles so SVG presentation attributes and site CSS agree.
            const clone = root.cloneNode(true), originals = [root, ...root.querySelectorAll("*")];
            const copies = [clone, ...clone.querySelectorAll("*")];
            const paintStyles = ["display", "visibility", "opacity", "fill", "fill-opacity", "fill-rule", "stroke",
              "stroke-opacity", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
              "stroke-dashoffset", "stop-color", "stop-opacity", "color", "clip-path"];
            for (let i = 0; i < originals.length; i++) {
              const style = getComputedStyle(originals[i]);
              for (const prop of paintStyles) {
                const value = style.getPropertyValue(prop).replace(/url\([^)]*#([^)'"\s]+)['"]?\)/g, "url(#$1)");
                if (value) copies[i].style.setProperty(prop, value, "important");
              }
            }
            if (insetOnly) for (const child of clone.children) {
              if (child.localName !== "defs" && child.localName !== "svg") child.style.setProperty("display", "none", "important");
            }
            clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
            clone.setAttribute("width", String(bounds.width)); clone.setAttribute("height", String(bounds.height));
            clone.style.setProperty("width", bounds.width + "px", "important");
            clone.style.setProperty("height", bounds.height + "px", "important");
            const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: "image/svg+xml" }));
            try {
              const image = new Image();
              await new Promise((resolve, reject) => {
                image.onload = resolve; image.onerror = () => reject(new Error("Cannot rasterize " + name + " SVG.")); image.src = url;
              });
              const canvas = document.createElement("canvas");
              canvas.width = Math.ceil(bounds.width); canvas.height = Math.ceil(bounds.height);
              const ctx = canvas.getContext("2d", { willReadFrequently: true });
              if (!ctx) throw new Error("Canvas is unavailable for SVG paint inspection.");
              ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
              const hasPaint = (r) => {
                const x = Math.max(0, Math.floor((r.left - bounds.left) * canvas.width / bounds.width));
                const y = Math.max(0, Math.floor((r.top - bounds.top) * canvas.height / bounds.height));
                const right = Math.min(canvas.width, Math.ceil((r.right - bounds.left) * canvas.width / bounds.width));
                const bottom = Math.min(canvas.height, Math.ceil((r.bottom - bounds.top) * canvas.height / bounds.height));
                if (right <= x || bottom <= y) return false;
                const pixels = ctx.getImageData(x, y, right - x, bottom - y).data;
                for (let i = 3; i < pixels.length; i += 4) {
                  if (pixels[i] > 0) return true;
                }
                return false;
              };
              if (protectSource && insetOnly) {
                const painted = hasPaint(paintBounds);
                if (band && !painted) throw new Error("Reserved cinema inset has no visible paint: " + band);
                if (!band && painted) throw new Error("Cinema inset painted without a reserved band.");
              }
              for (const r of overlaps) {
                if (hasPaint(r)) return { overlap: name, results };
              }
              results.push({ name, state: band ? "painted in reserved band" : "transparent over source" });
            } finally { URL.revokeObjectURL(url); }
          }
          return { overlap: null, results };
        }, lang === "fr");
        console.log("Source artwork", label, JSON.stringify(result));
        if (result.overlap) throw new Error("Painted " + result.overlap + " overlaps focused source content at " + label);
        if (result.results.some((item) => item.state === "painted in reserved band")) paintedSourceScenes++;
      }
      if (lang === "fr" && !paintedSourceScenes) throw new Error("No reserved cinema artwork was painted in the source cases.");
    }
  }, { lang });

  if (viewport.name === "desktop") await runStage("tour-narrow-settings", async (stage) => {
    const { mark } = stage;
    const { open, dialog } = tourTools(stage);
    mark("select long-label locale on narrow viewport");
    await open();
    const settings = dialog.locator(".tour-header-actions > .tour-settings");
    const summary = settings.locator(":scope > summary");
    const panel = settings.locator(".tour-settings-panel");
    mark("check narrow stage and settings activation point");
    const geometry = await summary.evaluate((node) => {
      const r = node.getBoundingClientRect();
      const stage = node.closest(".tour-dialog").querySelector(".tour-stage").getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { stageHeight: stage.height, width: r.width, height: r.height,
        centerReachable: Boolean(hit && node.contains(hit)) };
    });
    if (geometry.stageHeight < 110 || geometry.width < 44 || geometry.height < 44 || !geometry.centerReachable) {
      throw new Error("Narrow stage or settings summary is clipped: " + JSON.stringify(geometry));
    }
    await summary.click({ timeout: 3000 });
    await panel.waitFor({ state: "visible", timeout: 3000 });
    const layout = await panel.evaluate((node) => {
      const r = node.getBoundingClientRect(), previous = node.scrollTop;
      node.scrollTop = node.scrollHeight;
      const scrolls = node.scrollTop > 0;
      node.scrollTop = previous;
      return { inView: r.width > 0 && r.height > 0 && r.left >= 0 && r.top >= 0 &&
        r.right <= innerWidth && r.bottom <= innerHeight, scrolls, needsScroll: node.scrollHeight > node.clientHeight };
    });
    if (!layout.inView || (layout.needsScroll && !layout.scrolls)) throw new Error("Narrow settings panel is clipped or cannot scroll.");
    const format = panel.locator(".tour-setting > select.tour-select").first();
    await format.scrollIntoViewIfNeeded();
    const usable = await format.evaluate((node) => {
      const r = node.getBoundingClientRect(), p = node.closest(".tour-settings-panel").getBoundingClientRect();
      return r.width >= 44 && r.height >= 44 && r.left >= p.left && r.right <= p.right && r.top >= p.top && r.bottom <= p.bottom;
    });
    if (!usable) throw new Error("Narrow format control is clipped.");
    const original = await format.inputValue();
    const alternate = original === "teaser" ? "full" : "teaser";
    await format.selectOption(alternate, { timeout: 3000 });
    if (await format.inputValue() !== alternate) throw new Error("Narrow format did not change.");
    await format.selectOption(original, { timeout: 3000 });
    if (await format.inputValue() !== original) throw new Error("Narrow format did not restore.");
    await summary.click({ timeout: 3000 });
    await panel.waitFor({ state: "hidden", timeout: 3000 });
    if (await settings.evaluate((node) => node.open)) throw new Error("Narrow settings did not close.");
  }, { lang: "pl", viewportSize: { width: 320, height: 568 } });

  if (viewport.name === "desktop") await runStage("tour-fullscreen", async (stage) => {
    const { page, mark } = stage;
    const { open, dialog } = tourTools(stage);
    await open();
    const supported = await page.evaluate(() => Boolean(document.fullscreenEnabled &&
      document.querySelector(".tour-dialog > .tour-shell")?.requestFullscreen));
    const button = dialog.locator("[data-tour-fullscreen]");
    mark("click fullscreen control");
    await button.click({ timeout: 4000 });
    await page.waitForFunction(() => Boolean(document.fullscreenElement ||
      document.querySelector(".tour-dialog .tour-audio-status:not([hidden])")?.textContent.trim()), null, { timeout: 5000 });
    const outcome = await page.evaluate(() => ({ entered: document.fullscreenElement === document.querySelector(".tour-dialog > .tour-shell"),
      active: Boolean(document.fullscreenElement), notice: document.querySelector(".tour-dialog .tour-audio-status:not([hidden])")?.textContent.trim() || "" }));
    if (!supported) {
      if (outcome.active || outcome.notice !== "Full screen is unavailable.") throw new Error("Missing unsupported fullscreen notice: " + JSON.stringify(outcome));
      console.log("Fullscreen API unavailable in this engine/platform", engine, JSON.stringify(outcome));
      return;
    }
    if (!outcome.entered) throw new Error("Fullscreen API was enabled but the player did not enter: " + JSON.stringify(outcome));
    mark("exit fullscreen through player control");
    await button.click({ timeout: 4000 });
    await page.waitForFunction(() => !document.fullscreenElement &&
      document.activeElement === document.querySelector(".tour-dialog [data-tour-fullscreen]"), null, { timeout: 5000 });
    await dialog.locator("[data-tour-exit]").click({ timeout: 3000 });
    await dialog.waitFor({ state: "detached", timeout: 3000 });
    if (!await page.locator("[data-tour-start]").evaluate((entry) => document.activeElement === entry)) {
      throw new Error("Tour focus did not return to its opener after fullscreen exit.");
    }
  });

  if (viewport.name === "desktop") await runStage("tour-arabic-vtt", async (stage) => {
    const { page, mark } = stage;
    const { open, dialog } = tourTools(stage);
    await open();
    const settings = dialog.locator(".tour-header-actions > .tour-settings");
    await settings.locator(":scope > summary").click({ timeout: 3000 });
    const panel = settings.locator(".tour-settings-panel");
    const selects = panel.locator(".tour-setting > select.tour-select");
    mark("select teaser and Arabic captions");
    await selects.nth(0).selectOption("teaser", { timeout: 3000 });
    await selects.nth(2).selectOption("ar", { timeout: 3000 });
    await page.waitForFunction(() => {
      const caption = document.querySelector(".tour-dialog .tour-caption");
      return caption?.lang === "ar" && caption.dir === "rtl" && /[\u0600-\u06ff]/.test(caption.textContent);
    }, null, { timeout: 10000 });
    mark("download and inspect Arabic teaser WebVTT");
    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 5000 }),
      panel.getByRole("button", { name: "Download captions", exact: true }).click({ timeout: 3000 })
    ]);
    if (download.suggestedFilename() !== "shadowplayer-teaser-ar.vtt") throw new Error("Unexpected caption filename.");
    // Read the hosted browser's temporary download as a stream without saving or transmitting it.
    const stream = await download.createReadStream();
    if (!stream) throw new Error("Caption download stream is unavailable.");
    const chunks = [];
    let bytes = 0;
    for await (const chunk of stream) {
      bytes += chunk.length;
      if (bytes > 1024 * 1024) throw new Error("Caption download exceeds the expected size.");
      chunks.push(chunk);
    }
    const vtt = Buffer.concat(chunks).toString("utf8");
    const stamps = [...vtt.matchAll(/(\d{2}):(\d{2}):(\d{2})\.(\d{3}) --> (\d{2}):(\d{2}):(\d{2})\.(\d{3})/g)];
    const milliseconds = (parts) => Number(parts[0]) * 3600000 + Number(parts[1]) * 60000 + Number(parts[2]) * 1000 + Number(parts[3]);
    let previousEnd = 0;
    const validTimes = stamps.every((match) => {
      const start = milliseconds(match.slice(1, 5)), end = milliseconds(match.slice(5, 9));
      if (start < previousEnd || end <= start || end > 29000) return false;
      previousEnd = end;
      return true;
    });
    if (!vtt.startsWith("WEBVTT\n\n") || !/[\u0600-\u06ff]/.test(vtt) || stamps.length < 2 ||
        !validTimes || previousEnd !== 29000) throw new Error("Invalid Arabic teaser WebVTT or timing.");
  });

  await runStage("tour-audio-controls", async (stage) => {
    const { page, activity, mark } = stage;
    const { dialog, music, sound, play, waitPressed, open, controlsOff } = tourTools(stage);
    await open();
    await controlsOff();
    const sizes = await Promise.all([music, sound].map(async (control) => {
      if (await control.count() !== 1) throw new Error("Expected exactly one music and sound control.");
      return control.evaluate((node) => {
        const r = node.getBoundingClientRect();
        const style = getComputedStyle(node);
        return r.width >= 44 && r.height >= 44 && style.visibility !== "hidden" && style.display !== "none";
      });
    }));
    if (!sizes.every(Boolean)) throw new Error("Music and sound controls must be visible and at least 44×44px.");
    mark("click music on");
    await music.click({ timeout: 4000 });
    await waitPressed("[data-tour-music]", true);
    await waitPressed("[data-tour-sound]", false);
    mark("click sound on");
    await sound.click({ timeout: 4000 });
    await waitPressed("[data-tour-sound]", true);
    await waitPressed("[data-tour-music]", true);
    mark("click music off");
    await music.click({ timeout: 4000 });
    await waitPressed("[data-tour-music]", false);
    await waitPressed("[data-tour-sound]", true);
    mark("play");
    await play.click({ timeout: 3000 });
    await page.waitForFunction(() => document.querySelector(".tour-dialog")?.dataset.tourPlaying === "true",
      null, { timeout: 3000 });
    mark("pause");
    await play.click({ timeout: 3000 });
    await page.waitForFunction(() => document.querySelector(".tour-dialog")?.dataset.tourPlaying === "false",
      null, { timeout: 3000 });
    await waitPressed("[data-tour-sound]", true);
    mark("click music on before exit");
    await music.click({ timeout: 4000 });
    await waitPressed("[data-tour-music]", true);
    await activity.idle();
    mark("exit and reopen");
    await dialog.locator("[data-tour-exit]").click({ timeout: 3000 });
    await dialog.waitFor({ state: "detached", timeout: 3000 });
    await open();
    await controlsOff();
  });

  await runStage("tour-ending", async (stage) => {
    const { page, activity, mark } = stage;
    const { dialog, play, progress, next, open } = tourTools(stage);
    await open();
    if (await dialog.getAttribute("data-tour-playing") !== "false") throw new Error("Tour must be paused before seeking.");
    // Use the range's input handler to seek without waiting six minutes.
    const seek = async (milliseconds) => {
      mark("seek " + milliseconds);
      await progress.evaluate((node, value) => {
        node.value = String(value);
        node.dispatchEvent(new Event("input", { bubbles: true }));
      }, milliseconds);
      await activity.idle();
    };
    const end = Number(await progress.getAttribute("max"));
    if (end !== 348000) throw new Error("Unexpected tour duration: " + end);
    const nearEnd = 345000;
    await seek(nearEnd);
    const before = Number(await progress.inputValue());
    if (before !== nearEnd) throw new Error("Near-end seek did not reach the requested position.");
    if (await next.getAttribute("aria-disabled") !== "true") throw new Error("Next should be unavailable in the final scene.");
    await next.focus();
    await page.keyboard.press("Enter");
    if (Number(await progress.inputValue()) < before) throw new Error("Next step rewound the near-end position.");
    await seek(end);
    await page.waitForFunction(() => {
      const dialog = document.querySelector(".tour-dialog");
      if (dialog?.querySelector("[data-tour-failure]")) return true;
      const link = dialog?.querySelector("[data-tour-open]");
      const doc = dialog?.querySelector("iframe[data-tour-preview]")?.contentDocument;
      return dialog?.dataset.tourPlaying === "false" && link && doc &&
        new URL(link.href).pathname.endsWith("/legal.html") &&
        new URL(doc.baseURI).pathname === new URL(link.href).pathname &&
        Boolean(doc.querySelector("[data-tour-focus]"));
    }, null, { timeout: 16000 });
    if (await dialog.locator("[data-tour-failure]").count()) throw new Error("Final tour preview failed.");
    await activity.idle();
    await next.focus();
    await page.keyboard.press("Enter");
    if (Number(await progress.inputValue()) !== end) throw new Error("Next step moved away from the end.");
    const replay = await play.getAttribute("aria-label");
    if (replay !== "Replay") throw new Error("Expected the English Replay control at the end; got " + replay);
    const legalLink = dialog.locator("[data-tour-open]");
    await legalLink.waitFor({ state: "visible", timeout: 4000 });
    const legalDestination = await legalLink.evaluate((a) => {
      const url = new URL(a.href), rect = a.getBoundingClientRect();
      return url.origin === location.origin && url.pathname.endsWith("/legal.html") &&
        rect.width > 0 && rect.height > 0 && getComputedStyle(a).visibility !== "hidden";
    });
    if (!legalDestination) throw new Error("The final scene must offer a visible legal-page link.");
    const links = await page.evaluate(() => ({
      route: [...document.querySelectorAll(".tour-dialog a")].some((a) =>
        !a.hidden && new URL(a.href).origin === location.origin && new URL(a.href).hash === "#route-demo" &&
        Boolean(document.getElementById("route-demo"))),
      legal: ["terms", "privacy"].every((id) => [...document.querySelectorAll("a[href]")].some((a) => {
        const url = new URL(a.href);
        return url.origin === location.origin && url.pathname.endsWith("/legal.html") && url.hash === "#" + id;
      }))
    }));
    if (!links.route || !links.legal) throw new Error("Missing route-demo or legal terms/privacy links.");
    mark("replay from end");
    await play.click({ timeout: 3000 });
    await page.waitForFunction(() => Number(document.querySelector(".tour-dialog [data-tour-progress]")?.value) < 3000 &&
      document.querySelector(".tour-dialog")?.dataset.tourPlaying === "true", null, { timeout: 3000 });
    await play.click({ timeout: 3000 });
    await activity.idle();
  });

  await runStage("tour-music-offline", async ({ page, mark }) => {
    mark("render production music");
    const measurement = await page.evaluate(async () => {
      // Render the production graph using an offline clock for its look-ahead scheduler.
      // No microphone, system audio, live output device, or replacement synthesis is used.
      const Offline = globalThis.OfflineAudioContext || globalThis.webkitOfflineAudioContext;
      if (!Offline) throw new Error("OfflineAudioContext is unavailable.");
      const expected = new URL("assets/tour-music.mjs", location.href);
      const urls = [...new Set(performance.getEntriesByType("resource").map((entry) => entry.name)
        .filter((name) => {
          const url = new URL(name);
          return url.origin === expected.origin && url.pathname === expected.pathname;
        }))];
      if (urls.length !== 1) throw new Error("Expected one loaded production music module URL: " + JSON.stringify(urls));
      const { createTourMusic } = await import(urls[0]);
      const rate = 44100, seconds = 1.5;
      const offline = new Offline(2, Math.ceil(rate * seconds), rate);
      let clock = 0;
      const adapter = {
        state: "running", destination: offline.destination,
        get currentTime() { return clock; },
        createGain: () => offline.createGain(),
        createOscillator: () => offline.createOscillator(),
        resume: async () => {}, close: async () => {}
      };
      const music = createTourMusic({ createContext: () => adapter });
      if (!await music.enable()) throw new Error("Production music scheduler could not be enabled.");
      for (let ms = 0; ms < seconds * 1000; ms += 50) {
        clock = ms / 1000;
        music.sync({ position: ms, playing: true, visible: true, ready: true });
        if (!music.enabled) throw new Error("Production music scheduler stopped at " + ms + "ms.");
      }
      let timer;
      try {
        const buffer = await Promise.race([offline.startRendering(), new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error("Offline music rendering timed out.")), 8000);
        })]);
        let peak = 0, sum = 0, samples = 0, nonfinite = 0, clipped = 0;
        for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
          for (const value of buffer.getChannelData(channel)) {
            samples++;
            if (!Number.isFinite(value)) { nonfinite++; continue; }
            const magnitude = Math.abs(value);
            peak = Math.max(peak, magnitude);
            sum += value * value;
            if (magnitude >= 1) clipped++;
          }
        }
        return { peak, rms: Math.sqrt(sum / samples), samples, nonfinite, clipped };
      } finally {
        clearTimeout(timer);
        music.disable();
      }
    });
    results.get(engine).audioMeasurements.push({ viewport: viewport.name, ...measurement });
    if (!(measurement.samples > 0 && measurement.nonfinite === 0 && measurement.clipped === 0 &&
      measurement.rms > 0.00001 && measurement.peak < 1)) {
      throw new Error("Offline production music was silent, nonfinite, or clipped: " + JSON.stringify(measurement));
    }
  });
}

function attachPageDiagnostics(page, engine, route, viewport) {
  const stats = results.get(engine);
  const deferredHeroAborts = [];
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
    const requestUrl = new URL(request.url());
    const resourceType = request.resourceType();
    const firstParty = requestUrl.origin === BASE_URL.origin && requestUrl.pathname.startsWith(BASE_URL.pathname);
    const externalAsset = ["image", "font"].includes(resourceType);
    if (resourceType === "document" || (!firstParty && !externalAsset)) return;

    const scopedHeroAbort = engine === "Chromium" && route === "./" &&
      (viewport === "desktop" || viewport === "mobile") && request.method() === "GET" &&
      resourceType === "media" && requestUrl.href === HERO_WEBM_URL &&
      request.failure()?.errorText === "net::ERR_ABORTED";
    if (scopedHeroAbort) {
      deferredHeroAborts.push(Date.now());
      return;
    }

    stats.assetFailures += 1;
    const insecure = !firstParty && requestUrl.protocol !== "https:";
    recordFailure(engine, route, viewport, insecure ? "insecure-external-asset" : "asset-request", request.failure()?.errorText || "request failed", request.url());
  });
  return { deferredHeroAborts };
}

async function checkPage(context, engine, viewport, route) {
  const stats = results.get(engine);
  stats.pageRuns += 1;
  const page = await context.newPage();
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

  let mayInspectTour = true;
  if (engine === "Chromium" && route === "./") {
    heroFrameState = await waitForDecodedHeroFrame(page);
    mayInspectTour = hasDecodedHeroFrame(heroFrameState);
    probe(engine, route, viewport.name, "hero-webm-frame", mayInspectTour,
      "The homepage Hero WebM did not expose a decoded native frame before tour interaction.", page.url());
  }
  if (mayInspectTour) await inspectTour(page, engine, route, viewport.name);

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
  if (viewport.name === "mobile" && FEATURE_ROUTES.includes(route)) {
    await replayFeatureGuide(page, engine, route);
  }
  if (viewport.name === "mobile" && route === "app-ui/index.html") {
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
    return `| ${name} ${stats.browserVersion} | ${stats.pageRuns}/${expectedPages * VIEWPORTS.length} | ${probeCell("http-200")} | ${probeCell("page-title")} | ${probeCell("visible-content")} | ${probeCell("horizontal-overflow")} | ${probeCell("hero-webm-frame")} | ${probeCell("hero-webm-abort-proof")} | ${stats.assetResponses}/${stats.assetFailures} | ${stats.pageErrors} | ${stats.consoleErrors} | ${probeCell("app-navigation")} | ${probeCell("guide-replay-complete")} | ${probeCell("locale-return-to-english")} | ${probeCell("tour-entry")} | ${probeCell("tour-assets")} | ${probeCell("tour-landscape")} | ${probeCell("tour-progress")} | ${probeCell("tour-chapter")} | ${probeCell("tour-return")} | ${probeCell("tour-route-coverage")} | ${probeCell("home-film-posters")} |`;
  });

  const lines = [
    "## ShadowPlayer deployed browser check",
    "",
    `Target: ${BASE_URL.href}`,
    `Route source: ${routeSource}`,
    `Route count: ${expectedPages}; viewport sizes: 1366×768 and 390×844; engines: Chromium, Firefox, WebKit.`,
    "",
    "| Engine | Page loads | HTTP 200 | Title | Visible content | No horizontal overflow | Hero WebM frame | Hero WebM abort proof | Assets checked/failed | Page errors | Console errors | App navigation | Guide replay | Locale round trip | Tour entry | Tour assets | Tour landscape | Tour playback | Tour chapter | Tour return | Tour routes | Home film posters |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ...rows,
    "",
    `Result: ${failures.length === 0 ? "PASS" : `FAIL (${failures.length} issue(s))`}.`,
    `Elapsed: ${Math.round((Date.now() - startedAt) / 1_000)} seconds.`,
    "",
  ];

  for (const { name } of ENGINES) {
    const stats = results.get(name);
    const checks = ["tour-audio-clock", "tour-audio-controls", "tour-ending", "tour-music-offline",
      "tour-cinema-visibility", "tour-document-art-overlap", "tour-source-art-overlap", "tour-narrow-settings", "tour-fullscreen", "tour-arabic-vtt"].map((key) => {
      const value = stats.probes[key] || { passed: 0, total: 0 };
      return key + " " + value.passed + "/" + value.total;
    });
    lines.push(name + ": " + checks.join("; ") + ".");
    for (const m of stats.audioMeasurements) {
      lines.push("Offline music " + m.viewport + ": peak=" + m.peak.toFixed(6) +
        ", RMS=" + m.rms.toFixed(6) + ", samples=" + m.samples +
        ", nonfinite=" + m.nonfinite + ", clipped=" + m.clipped + ".");
    }
  }
  lines.push("");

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

  if (routePlan.routes.length !== 29) {
    recordFailure("setup", "./", "n/a", "route-count", `Expected 29 routes; received ${routePlan.routes.length}.`, BASE_URL.href);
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
          if (checkedPages === routePlan.routes.length && Date.now() - startedAt < SUITE_TIME_LIMIT_MS) {
            await inspectTourAudioAndEnding(context, name, viewport);
          } else if (checkedPages === routePlan.routes.length) {
            recordFailure(name, "./", viewport.name, "suite-time-limit", "Stopped before the tour audio and ending checks at the 22-minute suite limit.");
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
