import { createServer } from "node:http";
import { createReadStream } from "node:fs";
import { lstat, readFile, realpath, writeFile } from "node:fs/promises";
import path from "node:path";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const CAPTURE_FILE = path.join(REPO_ROOT, "videos", "02-website", "captures.json");
const SITE_COMMIT = "7828e07249f6f5c2af13ba535e77f29628c969c0";
const VIEWPORT = Object.freeze({ width: 1440, height: 810 });
const DEVICE_SCALE_FACTOR = 1.5;

function fail(message) {
  throw new Error(`film capture failed: ${message}`);
}

function isInside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative === "" || (!relative.startsWith(`..${path.sep}`) && relative !== ".." && !path.isAbsolute(relative));
}

function mimeType(file) {
  const extension = path.extname(file).toLowerCase();
  return new Map([
    [".html", "text/html; charset=utf-8"],
    [".css", "text/css; charset=utf-8"],
    [".js", "text/javascript; charset=utf-8"],
    [".mjs", "text/javascript; charset=utf-8"],
    [".json", "application/json; charset=utf-8"],
    [".svg", "image/svg+xml"],
    [".png", "image/png"],
    [".jpg", "image/jpeg"],
    [".jpeg", "image/jpeg"],
    [".webp", "image/webp"],
    [".ico", "image/x-icon"],
    [".woff2", "font/woff2"],
    [".woff", "font/woff"],
    [".ttf", "font/ttf"],
  ]).get(extension) ?? "application/octet-stream";
}

function createStaticServer(siteRoot) {
  return createServer(async (request, response) => {
    if (request.method !== "GET" && request.method !== "HEAD") {
      response.writeHead(405, { Allow: "GET, HEAD" }).end();
      return;
    }

    let filePath;
    try {
      const requestUrl = new URL(request.url ?? "/", "http://127.0.0.1");
      const decodedPath = decodeURIComponent(requestUrl.pathname);
      if (decodedPath.includes("\\") || decodedPath.includes("\0")) throw new Error("invalid path");
      const relative = decodedPath.replace(/^\/+/, "") || "index.html";
      const segments = relative.split("/");
      if (segments.some((segment) => segment === ".." || segment === ".")) throw new Error("invalid path");
      filePath = path.resolve(siteRoot, relative);
      if (!isInside(siteRoot, filePath)) throw new Error("outside snapshot");
      const info = await lstat(filePath);
      if (!info.isFile() || info.isSymbolicLink()) throw new Error("not a regular file");
      const resolved = await realpath(filePath);
      if (!isInside(siteRoot, resolved)) throw new Error("outside snapshot");
      filePath = resolved;
    } catch (error) {
      if (request.url === "/favicon.ico") {
        response.writeHead(204).end();
        return;
      }
      response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" }).end("Not found");
      return;
    }

    response.writeHead(200, {
      "Cache-Control": "no-store",
      "Content-Type": mimeType(filePath),
      "X-Content-Type-Options": "nosniff",
    });
    if (request.method === "HEAD") response.end();
    else createReadStream(filePath).pipe(response);
  });
}

async function waitForAssets(page) {
  await page.evaluate(async () => {
    await Promise.race([
      document.fonts.ready,
      new Promise((_, reject) => setTimeout(() => reject(new Error("font-timeout")), 8_000)),
    ]);
    const deadline = Date.now() + 20_000;
    const step = Math.max(240, Math.floor(window.innerHeight * 0.75));
    let previousHeight = -1;
    for (let pass = 0; pass < 4; pass += 1) {
      const maximum = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      for (let top = 0; top <= maximum; top += step) {
        if (Date.now() >= deadline) throw new Error("asset-scroll-timeout");
        window.scrollTo(0, top);
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      }
      const currentHeight = document.documentElement.scrollHeight;
      if (currentHeight === previousHeight) break;
      previousHeight = currentHeight;
    }
    window.scrollTo(0, 0);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const images = Array.from(document.images);
    await Promise.race([Promise.all(images.map(async (image) => {
      if (!image.complete) await new Promise((resolve) => {
        image.addEventListener("load", resolve, { once: true });
        image.addEventListener("error", resolve, { once: true });
      });
      if (image.complete && image.naturalWidth > 0 && typeof image.decode === "function") {
        await image.decode().catch(() => undefined);
      }
    })), new Promise((resolve) => setTimeout(resolve, 8_000))]);
    if (images.some((image) => !image.complete || image.naturalWidth <= 0)) throw new Error("image-load-failed");
  });
}

async function clearFocusedSkipLink(page, captureId) {
  const outcome = await page.evaluate(async () => {
    const focused = document.activeElement;
    if (!(focused instanceof HTMLElement) || !focused.matches(".skip-link")) {
      return { cleared: false, safe: true };
    }
    focused.blur();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const style = getComputedStyle(focused);
    const rect = focused.getBoundingClientRect();
    const stillFocused = document.activeElement === focused || focused.matches(":focus");
    const focusVisible = focused.matches(":focus-visible");
    const visuallyNonObstructive = style.display === "none" || style.visibility === "hidden" ||
      Number(style.opacity) === 0 || (rect.width <= 1 && rect.height <= 1 && style.clipPath !== "none");
    return { cleared: true, safe: !stillFocused && !focusVisible && visuallyNonObstructive };
  });
  if (!outcome.safe) fail(`capture ${captureId} retained a focused or obstructive skip link`);
  if (outcome.cleared) console.log(`FILM_CAPTURE_FOCUS_CLEAR id=${captureId} target=skip-link status=clear`);
}

async function positionCapture(page, capture) {
  let locator;
  try {
    locator = page.locator(capture.selector);
    if (await locator.count() !== 1) fail(`capture ${capture.id} selector must match exactly one element`);
    if (!(await locator.isVisible())) fail(`capture ${capture.id} selector is not visible`);
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("film capture failed:")) throw error;
    fail(`capture ${capture.id} selector is invalid or unavailable`);
  }

  await locator.scrollIntoViewIfNeeded();
  const documentTop = await locator.evaluate((element) => element.getBoundingClientRect().top + window.scrollY);
  const captureFromTop = capture.id === "home-hero" || capture.id === "site-navigation";
  const minimumTopOffset = captureFromTop ? 0 : Math.min(capture.offset, -100);
  const scrollTop = await page.evaluate((value) => {
    const maximum = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    const requested = value.fromTop ? 0 : value.top + value.offset;
    const next = Math.min(maximum, Math.max(0, requested));
    window.scrollTo(0, next);
    return next;
  }, { top: documentTop, offset: minimumTopOffset, fromTop: captureFromTop });
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));

  const rectangle = await locator.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height };
  });
  const visible = {
    left: Math.max(0, rectangle.left),
    top: Math.max(0, rectangle.top),
    right: Math.min(VIEWPORT.width, rectangle.right),
    bottom: Math.min(VIEWPORT.height, rectangle.bottom),
  };
  if (rectangle.width <= 0 || rectangle.height <= 0 || visible.right <= visible.left || visible.bottom <= visible.top) {
    fail(`capture ${capture.id} selector has no visible area in its final viewport`);
  }
  const target = {
    x: (visible.left + visible.right) / (2 * VIEWPORT.width),
    y: (visible.top + visible.bottom) / (2 * VIEWPORT.height),
  };
  if (!Object.values(target).every((value) => Number.isFinite(value) && value >= 0 && value <= 1)) {
    fail(`capture ${capture.id} target is outside the final viewport`);
  }
  return { target, scrollTop };
}

async function main() {
  const outputRoot = process.env.SITE_SNAPSHOT_DIR;
  if (!outputRoot || !path.isAbsolute(outputRoot)) fail("SITE_SNAPSHOT_DIR must be an absolute path");
  const snapshotRoot = await realpath(outputRoot);
  const siteEntry = path.join(snapshotRoot, "site");
  const siteInfo = await lstat(siteEntry).catch(() => null);
  if (!siteInfo?.isDirectory() || siteInfo.isSymbolicLink()) fail("site archive is missing or is not a regular directory");
  const siteRoot = await realpath(siteEntry);
  if (!isInside(snapshotRoot, siteRoot)) fail("site archive resolves outside the output directory");

  const document = JSON.parse(await readFile(CAPTURE_FILE, "utf8"));
  if (!document || document.modifiedBy !== "OpenAI-Codex" || !Array.isArray(document.captures) || document.captures.length === 0) {
    fail("captures.json is missing its signature or capture list");
  }
  const ids = new Set();
  for (const capture of document.captures) {
    if (!capture || typeof capture !== "object" || Array.isArray(capture)
      || typeof capture.id !== "string" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(capture.id)
      || ids.has(capture.id) || typeof capture.path !== "string" || !capture.path
      || path.isAbsolute(capture.path) || /[?#\\\0]/u.test(capture.path)
      || capture.path.split("/").some((part) => part === ".." || part === ".")
      || !capture.path.toLowerCase().endsWith(".html")
      || typeof capture.selector !== "string" || !capture.selector.trim()
      || !Number.isFinite(capture.offset)) {
      fail("captures.json contains an unsafe or invalid capture entry");
    }
    ids.add(capture.id);
    const htmlPath = path.resolve(siteRoot, capture.path);
    if (!isInside(siteRoot, htmlPath)) fail(`capture ${capture.id} is outside the archived site`);
    const info = await lstat(htmlPath).catch(() => null);
    if (!info?.isFile() || info.isSymbolicLink()) fail(`capture ${capture.id} source is not a regular archived HTML file`);
    for (const suffix of [".png"]) {
      const existing = await lstat(path.join(snapshotRoot, `${capture.id}${suffix}`)).catch(() => null);
      if (existing) fail(`capture output already exists for ${capture.id}`);
    }
  }
  if (ids.size !== document.captures.length) fail("capture IDs are not unique");
  if (await lstat(path.join(snapshotRoot, "targets.json")).catch(() => null)) fail("targets.json already exists");

  const server = createStaticServer(siteRoot);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const address = server.address();
  if (!address || typeof address === "string") fail("local snapshot server did not bind a TCP port");
  const origin = `http://127.0.0.1:${address.port}`;
  let browser;
  const targets = {};
  let blockedExternalRequests = 0;
  try {
    browser = await chromium.launch({ headless: true });
    for (const capture of document.captures) {
      const context = await browser.newContext({
        viewport: VIEWPORT,
        deviceScaleFactor: DEVICE_SCALE_FACTOR,
        locale: "en-US",
        reducedMotion: "reduce",
        serviceWorkers: "block",
      });
      try {
        context.routeWebSocket("**/*", (webSocket) => webSocket.close());
        await context.route("**/*", async (route) => {
          const requested = new URL(route.request().url());
          if (requested.origin !== origin) {
            blockedExternalRequests += 1;
            await route.abort("blockedbyclient");
            return;
          }
          await route.continue();
        });
        const page = await context.newPage();
        let pageError = false;
        let localResponseFailure = false;
        let externalResponseObserved = false;
        page.on("pageerror", () => { pageError = true; });
        page.on("response", (received) => {
          try {
            const responseUrl = new URL(received.url());
            if ((responseUrl.protocol === "http:" || responseUrl.protocol === "https:") && responseUrl.origin !== origin) {
              externalResponseObserved = true;
            } else if (responseUrl.origin === origin && received.status() >= 400) {
              localResponseFailure = true;
            }
          } catch {
            localResponseFailure = true;
          }
        });
        page.on("requestfailed", (request) => {
          try {
            if (new URL(request.url()).origin === origin) localResponseFailure = true;
          } catch {
            localResponseFailure = true;
          }
        });
        const response = await page.goto(`${origin}/${capture.path}`, { waitUntil: "load", timeout: 30_000 });
        if (!response || response.status() !== 200) fail(`capture ${capture.id} page did not load from the archived site`);
        const privacyScriptPresent = await page.evaluate(() => Array.from(document.scripts).some((script) => {
          if (!script.src) return false;
          try {
            const source = new URL(script.src, location.href);
            return source.origin === location.origin && source.pathname.endsWith("/assets/privacy.js");
          } catch {
            return false;
          }
        }));
        const privacyPanel = page.locator(".sp-privacy");
        if (privacyScriptPresent) {
          await privacyPanel.waitFor({ state: "attached", timeout: 10_000 });
          if (await privacyPanel.count() !== 1 || !(await privacyPanel.isVisible())) {
            fail(`capture ${capture.id} did not begin with one visible privacy panel in a fresh context`);
          }
          await page.getByRole("button", { name: "Reject optional", exact: true }).click({ timeout: 5_000 });
          await privacyPanel.waitFor({ state: "hidden", timeout: 5_000 });
          const rejectedChoice = await page.evaluate(() => {
            try { return JSON.parse(localStorage.getItem("shadowplayer-consent") ?? "null"); }
            catch { return null; }
          });
          if (!rejectedChoice || rejectedChoice.version !== 1 || rejectedChoice.preferences !== false || rejectedChoice.fonts !== false) {
            fail(`capture ${capture.id} did not record the existing reject-optional action`);
          }
        } else {
          const emptyChoice = await page.evaluate(() => {
            try {
              return {
                storageAvailable: true,
                storedConsent: localStorage.getItem("shadowplayer-consent"),
                preferencesAllowed: window.shadowPrivacy?.preferences === true,
              };
            } catch {
              return { storageAvailable: false, storedConsent: null, preferencesAllowed: false };
            }
          });
          if (await privacyPanel.count() !== 0 || !emptyChoice.storageAvailable || emptyChoice.storedConsent !== null || emptyChoice.preferencesAllowed) {
            fail(`capture ${capture.id} without the privacy component exposed a panel or optional preference`);
          }
        }
        await waitForAssets(page);
        if (privacyScriptPresent) await clearFocusedSkipLink(page, capture.id);
        const { target, scrollTop } = await positionCapture(page, capture);
        if (pageError || localResponseFailure || externalResponseObserved) fail(`capture ${capture.id} has a page or resource error`);
        const imagePath = path.join(snapshotRoot, `${capture.id}.png`);
        await writeFile(imagePath, await page.screenshot({ type: "png", fullPage: false, animations: "disabled", caret: "hide", scale: "device" }), { flag: "wx" });
        targets[capture.id] = target;
        console.log(`FILM_CAPTURE_OK id=${capture.id} privacy=${privacyScriptPresent ? "rejected" : "absent"} scroll=${Math.round(scrollTop)} target=${target.x.toFixed(4)},${target.y.toFixed(4)}`);
      } finally {
        await context.close();
      }
    }
  } finally {
    if (browser) await browser.close();
    await new Promise((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
  }

  const targetJson = `${JSON.stringify({ version: 1, targets }, null, 2)}\n`;
  await writeFile(path.join(snapshotRoot, "targets.json"), targetJson, { flag: "wx" });
  console.log(`FILM_CAPTURE_COMPLETE commit=${SITE_COMMIT} captures=${Object.keys(targets).length} blockedExternalRequests=${blockedExternalRequests}`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : "film capture failed");
  process.exitCode = 1;
});

// OpenAI-Codex
