import { chromium } from "playwright";

const PUBLIC_BASE = new URL("https://kingsleyhk0323.github.io/ShadowPlayer/");
const FILM_VIDEO_PREFIX = new URL("videos/01-tour/", PUBLIC_BASE).pathname;
const FAILURE_VIDEO_PREFIX = new URL("videos/02-website/", PUBLIC_BASE).pathname;
const checks = [];

let blockedRequests = 0;
let mediaMode = "allow";
let slowRequestCount = 0;
const failedMediaRequests = new Set();
let releaseSlowGate = null;
let slowGate = null;
let signalSlowRequest = null;
let slowRequestStarted = null;

function record(name, passed) {
  checks.push({ name, passed: Boolean(passed) });
}

function finish() {
  for (const check of checks) {
    console.log(`${check.passed ? "PASS" : "FAIL"} ${check.name}`);
  }
  const failed = checks.filter((check) => !check.passed).length;
  console.log(`${failed === 0 ? "PASS" : "FAIL"} summary ${checks.length - failed}/${checks.length}`);
  if (failed > 0) process.exitCode = 1;
}

function within(promise, timeoutMs) {
  let timer = null;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("bounded-wait-expired")), timeoutMs);
  });
  return Promise.race([promise, timeout]).finally(() => {
    if (timer !== null) clearTimeout(timer);
  });
}

async function waitFor(page, predicate, timeoutMs = 10_000) {
  try {
    await page.waitForFunction(predicate, null, { timeout: timeoutMs });
    return true;
  } catch {
    return false;
  }
}

async function waitForArgument(page, predicate, argument, timeoutMs = 10_000) {
  try {
    await page.waitForFunction(predicate, argument, { timeout: timeoutMs });
    return true;
  } catch {
    return false;
  }
}

function armSlowMedia() {
  mediaMode = "slow";
  slowRequestCount = 0;
  slowRequestStarted = new Promise((resolve) => {
    signalSlowRequest = resolve;
  });
  slowGate = new Promise((resolve) => {
    releaseSlowGate = resolve;
  });
}

function releaseSlowMedia() {
  mediaMode = "allow";
  if (releaseSlowGate) releaseSlowGate();
  releaseSlowGate = null;
  slowGate = null;
}

async function main() {
  if (process.argv.length !== 2) {
    console.error("Usage: node .github/playwright/check-film-accessibility.mjs");
    process.exitCode = 2;
    return;
  }
  if (process.env.GITHUB_ACTIONS !== "true") {
    record("github-actions-only", false);
    finish();
    return;
  }

  let browser = null;
  let context = null;
  try {
    browser = await chromium.launch({ channel: "chrome", headless: true });
    record("chrome-launch", true);
  } catch {
    record("chrome-launch", false);
    finish();
    return;
  }

  try {
    context = await browser.newContext({
      acceptDownloads: false,
      reducedMotion: "reduce",
      serviceWorkers: "block",
      viewport: { width: 1280, height: 900 },
    });
    await context.route("**/*", async (route) => {
      let url;
      try {
        url = new URL(route.request().url());
      } catch {
        blockedRequests += 1;
        await route.abort("blockedbyclient");
        return;
      }
      if (url.origin !== PUBLIC_BASE.origin || !url.pathname.startsWith(PUBLIC_BASE.pathname)) {
        blockedRequests += 1;
        await route.abort("blockedbyclient");
        return;
      }
      const isSlowFilm = url.pathname.startsWith(FILM_VIDEO_PREFIX) && url.pathname.toLowerCase().endsWith(".mp4");
      const isFailureFilm = url.pathname.startsWith(FAILURE_VIDEO_PREFIX) && /\.(mp4|webm)$/i.test(url.pathname);
      if (isSlowFilm && mediaMode === "slow") {
        slowRequestCount += 1;
        if (slowRequestCount === 1) signalSlowRequest?.();
        if (slowGate) await slowGate;
        await route.continue();
        return;
      }
      if (isFailureFilm && mediaMode === "fail") {
        failedMediaRequests.add(url.href);
        await route.fulfill({
          status: 503,
          contentType: url.pathname.toLowerCase().endsWith(".webm") ? "video/webm" : "video/mp4",
          headers: { "cache-control": "no-store" },
          body: "",
        });
        return;
      }
      await route.continue();
    });

    const page = await context.newPage();
    page.setDefaultTimeout(10_000);
    page.setDefaultNavigationTimeout(20_000);
    const entry = new URL(PUBLIC_BASE.href);
    entry.searchParams.set("lang", "en");
    entry.hash = "films";
    let pageReady = false;
    try {
      const response = await page.goto(entry.href, { waitUntil: "domcontentloaded" });
      const privacyButtons = page.locator(".sp-privacy .sp-privacy-actions button");
      if (await privacyButtons.count() >= 2 && await privacyButtons.first().isVisible()) {
        await privacyButtons.nth(1).click();
      }
      pageReady = response?.status() === 200 && await waitFor(page, () => Boolean(document.querySelector('[data-film-select="01-tour"]')));
    } catch {
      pageReady = false;
    }
    record("published-film-page-ready", pageReady);

    if (pageReady) {
      const card = page.locator('[data-film-select="01-tour"]');
      const failureCard = page.locator('[data-film-select="02-website"]');
      const video = page.locator("[data-film-player] > video[data-film-video]");
      const captionLanguage = page.locator("[data-film-caption-language]");
      const closeButton = page.locator("[data-film-close]");
      const retryButton = page.locator("[data-film-retry]");

      armSlowMedia();
      let keyboardOpened = false;
      try {
        await card.focus();
        await page.keyboard.press("Enter");
        keyboardOpened = await waitFor(page, () => {
          const player = document.querySelector("[data-film-player]");
          const node = document.querySelector("[data-film-player] > video[data-film-video]");
          return Boolean(player && !player.hidden && node && document.activeElement === node &&
            document.querySelector('[data-film-select="01-tour"]')?.getAttribute("aria-pressed") === "true");
        });
      } catch {
        keyboardOpened = false;
      }
      record("keyboard-selection-focuses-player", keyboardOpened);

      let slowRequestObserved = false;
      try {
        await within(slowRequestStarted, 15_000);
        slowRequestObserved = true;
      } catch {
        slowRequestObserved = false;
      }
      let slowControls = false;
      try {
        const state = await page.evaluate(() => {
          const player = document.querySelector("[data-film-player]");
          const node = player?.querySelector(":scope > video[data-film-video]");
          const language = document.querySelector("[data-film-caption-language]");
          const close = document.querySelector("[data-film-close]");
          return Boolean(player && !player.hidden && node?.controls && node.networkState === 2 && node.readyState < 1 &&
            language && !language.disabled && close && !close.disabled);
        });
        slowControls = slowRequestObserved && slowRequestCount > 0 && state;
      } catch {
        slowControls = false;
      }
      record("controls-remain-available-during-stalled-media", slowControls);

      let slowKeyboardControl = false;
      try {
        await captionLanguage.focus();
        await page.keyboard.press("ArrowDown");
        await page.keyboard.press("Enter");
        slowKeyboardControl = await waitFor(page, () => {
          const language = document.querySelector("[data-film-caption-language]");
          const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
          return Boolean(language?.value === "zh-Hant" && track?.srclang === "zh-Hant" && track.readyState === 2);
        }, 12_000);
      } catch {
        slowKeyboardControl = false;
      }
      record("keyboard-caption-control-works-during-stall", slowKeyboardControl);
      releaseSlowMedia();

      const slowLoadRecovered = await waitFor(page, () => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && node.readyState >= 2 && !node.error);
      }, 25_000);
      record("stalled-media-can-resume", slowLoadRecovered);

      let keyboardClose = false;
      try {
        await video.evaluate((node) => node.pause());
        await closeButton.focus();
        await page.keyboard.press("Enter");
        keyboardClose = await waitFor(page, () => document.querySelector("[data-film-player]")?.hidden === true);
      } catch {
        keyboardClose = false;
      }
      record("keyboard-close-player", keyboardClose);

      mediaMode = "fail";
      failedMediaRequests.clear();
      let failurePrompt = false;
      let failedSources = [];
      try {
        await video.evaluate((node) => {
          window.__filmFailureEvidence = [];
          node.addEventListener("error", (event) => {
            const target = event.target;
            const url = target instanceof HTMLSourceElement ? target.src
              : target === node && node.error ? node.currentSrc : "";
            if (url) window.__filmFailureEvidence.push(url);
          }, true);
        });
        await failureCard.focus();
        await page.keyboard.press("Enter");
        await page.waitForFunction((prefix) => {
          const player = document.querySelector("[data-film-player]");
          const node = player?.querySelector(":scope > video[data-film-video]");
          const status = document.querySelector("[data-film-status]");
          const retry = document.querySelector("[data-film-retry]");
          const selected = document.querySelector('[data-film-select="02-website"]');
          const sources = Array.from(node?.querySelectorAll(":scope > source") || [], (source) => source.src);
          return Boolean(player && !player.hidden && selected?.getAttribute("aria-pressed") === "true" &&
            status?.getAttribute("role") === "status" && status.textContent?.trim() && retry && !retry.hidden &&
            retry.getClientRects().length && sources.length && sources.every((url) =>
              url.startsWith(prefix) && window.__filmFailureEvidence.includes(url)));
        }, new URL("videos/02-website/", PUBLIC_BASE).href, { timeout: 15_000 });
        failedSources = await video.evaluate((node) =>
          Array.from(node.querySelectorAll(":scope > source"), (source) => source.src));
        failurePrompt = failedSources.length > 0 && failedSources.every((url) => failedMediaRequests.has(url)) &&
          await retryButton.isVisible();
      } catch (error) {
        if (error?.name !== "TimeoutError") throw error;
      }
      record("media-failure-announces-retry", failurePrompt);

      mediaMode = "allow";
      let retryRecovered = false;
      if (failurePrompt) {
        try {
          await retryButton.focus();
          await page.keyboard.press("Enter");
          await page.waitForFunction((sources) => {
            const node = document.querySelector("[data-film-player] > video[data-film-video]");
            const retry = document.querySelector("[data-film-retry]");
            const status = document.querySelector("[data-film-status]");
            return Boolean(node && document.activeElement === node && sources.includes(node.currentSrc) &&
              node.readyState >= 2 && !node.error && !node.paused && node.currentTime > 0.1 &&
              retry?.hidden && !status?.textContent?.trim());
          }, failedSources, { timeout: 25_000 });
          retryRecovered = true;
        } catch (error) {
          if (error?.name !== "TimeoutError") throw error;
        }
      }
      record("keyboard-retry-recovers-media", retryRecovered);

      let muteAndUnmute = false;
      if (retryRecovered) {
        try {
          const muteButton = page.locator("button[data-film-mute]");
          const visible = await muteButton.isVisible();
          const enabled = await muteButton.isEnabled();
          const size = await muteButton.boundingBox();
          const shortcut = await video.getAttribute("aria-keyshortcuts");
          const initial = await video.evaluate((node) => ({ muted: node.muted, volume: node.volume }));
          if (visible && enabled && size?.height >= 44 && shortcut === "M"
            && await video.getAttribute("aria-describedby") === "film-mute-shortcut"
            && await page.locator("#film-mute-shortcut").isVisible()
            && await page.getByRole("button", { name: "Mute", exact: true }).count() === 1
            && await muteButton.getAttribute("aria-pressed") === String(initial.muted)) {
            const pressAndCheck = async (key, muted, onVideo) => {
              await page.keyboard.press(key);
              return waitForArgument(page, (expected) => {
                const node = document.querySelector("[data-film-player] > video[data-film-video]");
                const button = document.querySelector("button[data-film-mute]");
                return Boolean(node && button && node.controls && document.activeElement === (expected.onVideo ? node : button)
                  && node.muted === expected.muted && node.volume === expected.volume
                  && button.getAttribute("aria-pressed") === String(expected.muted));
              }, { muted, volume: initial.volume, onVideo }, 2_500);
            };
            await video.focus();
            const shortcutToggles = await pressAndCheck("m", !initial.muted, true)
              && await pressAndCheck("m", initial.muted, true);
            if (shortcutToggles) {
              await muteButton.focus();
              const shortcutStaysOnVideo = await pressAndCheck("m", initial.muted, false);
              const buttonToggles = shortcutStaysOnVideo && await pressAndCheck("Enter", !initial.muted, false)
                && await pressAndCheck("Space", initial.muted, false);
              await video.focus();
              const quietForRemainingChecks = initial.muted || await pressAndCheck("m", true, true);
              muteAndUnmute = buttonToggles && quietForRemainingChecks;
            }
          }
        } catch {
          muteAndUnmute = false;
        }
      }
      record("native-keyboard-mute-and-unmute", muteAndUnmute);

      let captionSynchronized = false;
      let chosenCue = null;
      if (retryRecovered) {
        try {
          chosenCue = await video.evaluate((node) => {
            const track = node.querySelector(":scope > track[data-film-track]")?.track;
            const cues = track?.cues ? Array.from(track.cues) : [];
            const cue = cues
              .filter((item) => Number.isFinite(item.startTime) && Number.isFinite(item.endTime) && item.endTime - item.startTime >= 0.5)
              .sort((left, right) => (right.endTime - right.startTime) - (left.endTime - left.startTime))[0];
            return cue ? { start: cue.startTime, end: cue.endTime, mode: track.mode } : null;
          });
          if (chosenCue) {
            const target = chosenCue.start + Math.min(0.25, (chosenCue.end - chosenCue.start) / 2);
            await video.evaluate((node, time) => {
              node.pause();
              node.currentTime = time;
            }, target);
            captionSynchronized = await waitForArgument(page, (expected) => {
              const node = document.querySelector("[data-film-player] > video[data-film-video]");
              const track = node?.querySelector(":scope > track[data-film-track]")?.track;
              const current = node?.currentTime;
              const active = track?.activeCues ? Array.from(track.activeCues) : [];
              return Boolean(track?.mode === "showing" && Number.isFinite(current) && current >= expected.start - 0.05 && current < expected.end + 0.05 &&
                active.some((cue) => Math.abs(cue.startTime - expected.start) < 0.02 && Math.abs(cue.endTime - expected.end) < 0.02 && Boolean(cue.text?.trim())));
            }, chosenCue, 8_000);
          }
        } catch {
          captionSynchronized = false;
        }
      }
      record("native-caption-active-cue-matches-media-time", captionSynchronized);

      let reachedEnded = false;
      if (retryRecovered) {
        try {
          const endTarget = await video.evaluate((node) => Number.isFinite(node.duration) && node.duration > 1.5 ? node.duration - 0.75 : Number.NaN);
          if (Number.isFinite(endTarget)) {
            await video.evaluate((node, time) => {
              node.pause();
              node.currentTime = time;
            }, endTarget);
            const seeked = await waitForArgument(page, (time) => {
              const node = document.querySelector("[data-film-player] > video[data-film-video]");
              return Boolean(node && node.readyState >= 2 && Math.abs(node.currentTime - time) < 0.25);
            }, endTarget, 12_000);
            if (seeked) {
              await video.focus();
              await page.keyboard.press("Space");
              reachedEnded = await waitFor(page, () => {
                const node = document.querySelector("[data-film-player] > video[data-film-video]");
                return Boolean(node && node.ended && node.paused && node.currentTime >= node.duration - 0.25);
              }, 15_000);
            }
          }
        } catch {
          reachedEnded = false;
        }
      }
      record("real-playback-reaches-ended-near-film-end", reachedEnded);

      let replayedFromBeginning = false;
      if (reachedEnded) {
        try {
          await failureCard.focus();
          await page.keyboard.press("Enter");
          replayedFromBeginning = await waitFor(page, () => {
            const node = document.querySelector("[data-film-player] > video[data-film-video]");
            const duration = node?.duration;
            return Boolean(node && Number.isFinite(duration) && duration > 0 && !node.paused && !node.ended &&
              node.currentTime < Math.min(3, duration * 0.02));
          }, 10_000);
        } catch {
          replayedFromBeginning = false;
        }
      }
      record("keyboard-replay-starts-at-beginning", replayedFromBeginning);
    }

    if (pageReady) {
      let captionsReady = true;
      const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
      try {
        for (const id of ["01-tour", "02-website", "03-trailer", "04-tutorial"]) {
          await page.locator('[data-film-select="' + id + '"]').click();
          const select = page.locator("[data-film-caption-language]");
          await select.waitFor({ state: "visible" });
          const options = await select.locator("option").evaluateAll((items) => items.map((item) => item.value));
          if (!locales.every((locale) => options.includes(locale))) throw new Error("Missing subtitle language.");
          for (const locale of locales) {
            await select.selectOption(locale);
            const loaded = await waitForArgument(page, ({ id, locale }) => {
              const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
              const card = document.querySelector('[data-film-select="' + id + '"]');
              return card?.getAttribute("aria-pressed") === "true" && track?.srclang === locale && track.readyState === 2;
            }, { id, locale }, 12_000);
            if (!loaded) throw new Error("Subtitle track did not load.");
          }
        }
        const hero = page.locator("video[data-film-hero]");
        if (await hero.count() !== 1 || !await hero.evaluate((video) => video.muted)) throw new Error("Hero must be muted.");
      } catch {
        captionsReady = false;
      }
      record("four-films-eighteen-subtitle-languages-and-muted-hero", captionsReady);
    }
    record("same-origin-request-boundary", blockedRequests === 0);
  } catch {
    record("accessibility-scenario", false);
  } finally {
    releaseSlowMedia();
    try { await context?.close(); } catch { /* Browser context may already be closed. */ }
    try { await browser?.close(); } catch { /* Browser may already be closed. */ }
  }
  finish();
}

void main();

// OpenAI-Codex_film44_isolation_qa

// OpenAI-Codex_Website03UXQA

// OpenAI-Codex_Website03_UXFix04

// OpenAI-Codex_UXFix06_W03
