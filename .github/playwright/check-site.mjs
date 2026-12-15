// OpenAI-Codex
import { appendFile } from "node:fs/promises";
import { chromium, firefox, webkit } from "playwright";

const FIXED_BASE_URL = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const BASE_URL = new URL(FIXED_BASE_URL);
const NAVIGATION_TIMEOUT_MS = 12_000;
const SUITE_TIME_LIMIT_MS = 22 * 60 * 1_000;
const startedAt = Date.now();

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
        const controls = [...(dialog?.querySelectorAll(".tour-button, .tour-select, .tour-range") || [])];
        const frame = dialog?.querySelector("iframe[data-tour-preview]");
        const focus = frame?.contentDocument?.querySelector("[data-tour-focus]")?.getBoundingClientRect();
        const visible = (r) => r && r.width > 0 && r.height > 0 &&
          r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
        return dialog?.dataset.tourPlaying === "false" && dialog.scrollWidth <= dialog.clientWidth &&
          visible(stage) && stage.height >= 110 && visible(story) &&
          (stage.right <= story.left || story.right <= stage.left) &&
          visible(caption) && caption.height >= 40 && visible(link) && link.height >= 44 &&
          controls.length >= 6 && controls.every((node) => {
            const r = node.getBoundingClientRect();
            return visible(r) && r.height >= 44;
          }) && focus && focus.bottom > 0 && focus.top < frame.contentWindow.innerHeight;
      }, null, { timeout: 4000 });
      probe(engine, route, viewport, category, true, "Landscape tour controls or preview are clipped.");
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

function attachPageDiagnostics(page, engine, route, viewport) {
  const stats = results.get(engine);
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

    stats.assetFailures += 1;
    const insecure = !firstParty && requestUrl.protocol !== "https:";
    recordFailure(engine, route, viewport, insecure ? "insecure-external-asset" : "asset-request", request.failure()?.errorText || "request failed", request.url());
  });
}

async function checkPage(context, engine, viewport, route) {
  const stats = results.get(engine);
  stats.pageRuns += 1;
  const page = await context.newPage();
  attachPageDiagnostics(page, engine, route, viewport.name);

  let response;
  try {
    response = await page.goto(asUrl(route), { waitUntil: "load", timeout: NAVIGATION_TIMEOUT_MS });
  } catch (error) {
    recordFailure(engine, route, viewport.name, "navigation", error.message);
    await page.close();
    return;
  }

  probe(engine, route, viewport.name, "http-200", response?.status() === 200, `Expected HTTP 200; received ${response?.status() ?? "no response"}.`);
  if (response?.status() !== 200) {
    await page.close();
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

  await inspectTour(page, engine, route, viewport.name);

  await scrollForLazyAssets(page);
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
  await page.close();
}

function markdownSummary(routeSource, expectedPages) {
  const rows = ENGINES.map(({ name }) => {
    const stats = results.get(name);
    const probeCell = (key) => {
      const probeStats = stats.probes[key] || { passed: 0, total: 0 };
      return `${probeStats.passed}/${probeStats.total}`;
    };
    return `| ${name} ${stats.browserVersion} | ${stats.pageRuns}/${expectedPages * VIEWPORTS.length} | ${probeCell("http-200")} | ${probeCell("page-title")} | ${probeCell("visible-content")} | ${probeCell("horizontal-overflow")} | ${stats.assetResponses}/${stats.assetFailures} | ${stats.pageErrors} | ${stats.consoleErrors} | ${probeCell("app-navigation")} | ${probeCell("guide-replay-complete")} | ${probeCell("locale-return-to-english")} | ${probeCell("tour-entry")} | ${probeCell("tour-assets")} | ${probeCell("tour-landscape")} | ${probeCell("tour-progress")} | ${probeCell("tour-chapter")} | ${probeCell("tour-return")} | ${probeCell("tour-route-coverage")} |`;
  });

  const lines = [
    "## ShadowPlayer deployed browser check",
    "",
    `Target: ${BASE_URL.href}`,
    `Route source: ${routeSource}`,
    `Route count: ${expectedPages}; viewport sizes: 1366×768 and 390×844; engines: Chromium, Firefox, WebKit.`,
    "",
    "| Engine | Page loads | HTTP 200 | Title | Visible content | No horizontal overflow | Assets checked/failed | Page errors | Console errors | App navigation | Guide replay | Locale round trip | Tour entry | Tour assets | Tour landscape | Tour playback | Tour chapter | Tour return | Tour routes |",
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
          for (const route of routePlan.routes) {
            if (Date.now() - startedAt >= SUITE_TIME_LIMIT_MS) {
              recordFailure(name, route, viewport.name, "suite-time-limit", "Stopped remaining pages because the 22-minute suite limit was reached.");
              break;
            }
            await checkPage(context, name, viewport, route);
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
