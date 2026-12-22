// OpenAI-Codex_GitHubREPOManager01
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
const DOCUMENT_FILM_ROUTE = new Set(["api-docs.html", "architecture.html", "guide.html", "legal.html"]);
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

function expectedFilmForRoute(route) {
  if (DOCUMENT_FILM_ROUTE.has(route)) return "02-website";
  return route === "./" ? null : "04-tutorial";
}

async function inspectFilmNavigation(page, engine, route, viewport, legacyTourAssetRequests) {
  const snapshot = await page.evaluate(() => {
    const visible = (node) => {
      if (!node || node.hidden || !node.getClientRects().length) return false;
      for (let current = node; current; current = current.parentElement) {
        const style = getComputedStyle(current);
        if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) return false;
      }
      const rect = node.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const legacyNodes = document.querySelectorAll(
      '[data-tour-start], [data-tour-open], [data-tour-preview], [data-tour-failure], [data-tour-progress], dialog.tour-dialog, iframe[data-tour-preview]'
    );
    const legacyResources = performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => {
      try { return /\/assets\/tour\.(?:js|css)(?:$|[?#])/i.test(new URL(name).pathname + new URL(name).search + new URL(name).hash); }
      catch { return false; }
    });
    const filmStringsResources = performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => {
      try {
        const url = new URL(name, location.href);
        return url.origin === location.origin && url.pathname.endsWith("/assets/film-strings.json");
      } catch { return false; }
    });
    const jump = [...document.querySelectorAll("[data-film-jump]")];
    const entries = [...document.querySelectorAll("a[data-film-entry]")];
    return {
      legacyNodeCount: legacyNodes.length,
      legacyResources,
      filmStringsResources,
      storageAccess: Array.isArray(window.__legacyTourStorageAccess) ? [...window.__legacyTourStorageAccess] : [],
      jumpCount: jump.length,
      jumpTag: jump[0]?.tagName?.toLowerCase() || "",
      jumpVisible: visible(jump[0]),
      jumpSize: jump[0] ? [jump[0].getBoundingClientRect().width, jump[0].getBoundingClientRect().height] : [0, 0],
      jumpTitleCount: jump[0]?.querySelectorAll('[data-film-copy="sectionTitle"]').length || 0,
      jumpLabel: jump[0]?.getAttribute("aria-label") || jump[0]?.innerText?.trim() || "",
      entryCount: entries.length,
      entry: entries[0] ? {
        href: entries[0].href,
        inheritedLang: entries[0].closest("[lang]")?.getAttribute("lang") || "",
        pageLang: document.documentElement.lang || "",
        visible: visible(entries[0]),
        size: [entries[0].getBoundingClientRect().width, entries[0].getBoundingClientRect().height],
      } : null,
    };
  });
  const legacyFree = snapshot.legacyNodeCount === 0 && snapshot.legacyResources.length === 0 &&
    legacyTourAssetRequests.length === 0 && snapshot.storageAccess.length === 0;
  probe(engine, route, viewport, "legacy-tour-removed", legacyFree,
    `Legacy DOM=${snapshot.legacyNodeCount}, resources=${snapshot.legacyResources.length + legacyTourAssetRequests.length}, storage accesses=${snapshot.storageAccess.length}.`);
  const filmStringsVersionMatches = snapshot.filmStringsResources.length > 0 && snapshot.filmStringsResources.every((name) => {
    try { const url = new URL(name); return url.search === "?v=film44-gain12" && !url.hash; }
    catch { return false; }
  });
  probe(engine, route, viewport, "film-strings-cache-version", filmStringsVersionMatches,
    `Dictionary requests=${snapshot.filmStringsResources.length}, all use the exact film44-gain12 cache key=${filmStringsVersionMatches}.`);

  if (route === "./") {
    const jumpValid = snapshot.jumpCount === 1 && ["a", "button"].includes(snapshot.jumpTag) && snapshot.jumpVisible &&
      snapshot.jumpSize[0] >= 44 && snapshot.jumpSize[1] >= 44 && snapshot.jumpTitleCount === 1 && Boolean(snapshot.jumpLabel);
    probe(engine, route, viewport, "film-jump-control", jumpValid,
      `Count=${snapshot.jumpCount}, tag=${snapshot.jumpTag || "missing"}, size=${snapshot.jumpSize.map(Math.round).join("x")}, title copies=${snapshot.jumpTitleCount}.`);
    if (!jumpValid) return;
    try {
      const jump = page.locator("[data-film-jump]");
      await jump.focus();
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => {
        const player = document.querySelector("[data-film-player]");
        const video = player?.querySelector(":scope > video[data-film-video]");
        const selected = document.querySelector('[data-film-select="01-tour"]');
        const cards = document.querySelectorAll("[data-film-select]");
        const visible = Boolean(player && !player.hidden && getComputedStyle(player).display !== "none");
        return visible && cards.length === 4 && selected?.getAttribute("aria-pressed") === "true" && video?.paused === true;
      }, null, { timeout: 5_000 });
      probe(engine, route, viewport, "keyboard-film-jump-opens-paused-tour", true,
        "Keyboard activation selected the paused 01-tour player and exposed all four film choices.");
      const close = page.locator("[data-film-close]");
      if (await close.count() === 1 && await close.isVisible()) await close.click({ timeout: 3_000 });
    } catch (error) {
      probe(engine, route, viewport, "keyboard-film-jump-opens-paused-tour", false, error.message);
    }
    return;
  }

  const expectedFilm = expectedFilmForRoute(route);
  const entry = snapshot.entry;
  let mappingValid = false;
  try {
    const target = entry ? new URL(entry.href, page.url()) : null;
    const expectedHome = new URL("index.html", BASE_URL);
    mappingValid = snapshot.entryCount === 1 && entry?.visible && entry.size[0] >= 44 && entry.size[1] >= 44 &&
      entry.inheritedLang === entry.pageLang && Boolean(entry.pageLang) && target.origin === new URL(page.url()).origin &&
      target.pathname === expectedHome.pathname && target.searchParams.get("film") === expectedFilm &&
      target.searchParams.get("lang") === entry.pageLang && target.searchParams.get("t") === "0" &&
      target.hash === "#films" && !target.searchParams.has("tour");
  } catch { mappingValid = false; }
  probe(engine, route, viewport, "film-entry-route-and-target", mappingValid,
    `Entry count=${snapshot.entryCount}, expected film=${expectedFilm}, page language=${entry?.pageLang || "missing"}.`);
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
  await inspectFilmNavigation(page, engine, route, viewport.name, legacyTourAssetRequests);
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
    return `| ${name} ${stats.browserVersion} | ${stats.pageRuns}/${expectedPages * VIEWPORTS.length} | ${probeCell("http-200")} | ${probeCell("page-title")} | ${probeCell("visible-content")} | ${probeCell("horizontal-overflow")} | ${probeCell("hero-webm-frame")} | ${probeCell("hero-webm-abort-proof")} | ${stats.assetResponses}/${stats.assetFailures} | ${stats.pageErrors} | ${stats.consoleErrors} | ${probeCell("app-navigation")} | ${probeCell("guide-replay-complete")} | ${probeCell("locale-return-to-english")} | ${probeCell("film-jump-control")} | ${probeCell("keyboard-film-jump-opens-paused-tour")} | ${probeCell("film-entry-route-and-target")} | ${probeCell("legacy-tour-removed")} | ${probeCell("home-film-posters")} |`;
  });

  const lines = [
    "## ShadowPlayer deployed browser check",
    "",
    `Target: ${BASE_URL.href}`,
    `Route source: ${routeSource}`,
    `Route count: ${expectedPages}; viewport sizes: 1366×768 and 390×844; engines: Chromium, Firefox, WebKit.`,
    "",
    "| Engine | Page loads | HTTP 200 | Title | Visible content | No horizontal overflow | Hero WebM frame | Hero WebM abort proof | Assets checked/failed | Page errors | Console errors | App navigation | Guide replay | Locale round trip | Film jump | Keyboard film open | Inner film entry | Legacy tour absent | Home film posters |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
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
