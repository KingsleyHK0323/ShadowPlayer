// OpenAI-Codex_localization_architect
// Modified by: OpenAI-Codex_film44_isolation_qa
// Modified by: OpenAI-Codex_GitHubREPOManager01
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const SITE_URL = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const LOCALES = Object.freeze(["en", "zh-Hant", "ar"]);
const LOCALE_VALUES = Object.freeze([
  "en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR",
  "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi",
]);
const TAB_LIMIT = 140;
const failures = [];
let browserVersion = "unavailable";
let blockedOtherOrigin = false;

class ReaderCheckError extends Error {
  constructor(code, locale) {
    super("Reader QA check failed.");
    this.code = code;
    this.locale = locale;
  }
}

function recordFailure(code, locale = "none") {
  failures.push(code);
  process.stdout.write("READERQA|FAIL|code=" + code + "|locale=" + locale + "\n");
}

function requireCheck(condition, code, locale) {
  if (!condition) throw new ReaderCheckError(code, locale);
}

function normalize(value) {
  return String(value ?? "").replace(/\s+/g, " ").trim();
}

function axRole(node) {
  return normalize(node?.role?.value);
}

function axName(node) {
  return normalize(node?.name?.value);
}

function axProperty(node, propertyName) {
  const property = Array.isArray(node?.properties)
    ? node.properties.find((item) => item?.name === propertyName)
    : null;
  return property?.value?.value ?? property?.value ?? null;
}

function findAxNode(nodes, role, name) {
  const expected = normalize(name);
  return nodes.find((node) => node?.ignored !== true &&
    axRole(node) === role && axName(node) === expected) ?? null;
}

function selectedAxOption(nodes, label) {
  const expected = normalize(label);
  return nodes.some((node) => node?.ignored !== true &&
    axRole(node) === "option" && axName(node) === expected &&
    (axProperty(node, "selected") === true || String(axProperty(node, "selected")) === "true"));
}

async function tabTo(page, selector, key = "Tab", limit = TAB_LIMIT) {
  for (let step = 0; step <= limit; step += 1) {
    const focused = await page.evaluate((target) => {
      const active = document.activeElement;
      return Boolean(active && active.matches(target));
    }, selector);
    if (focused) return step;
    await page.keyboard.press(key);
  }
  return -1;
}

async function chooseSelectByKeyboard(page, selector, wanted, locale) {
  const reached = await tabTo(page, selector);
  requireCheck(reached >= 0, "KEYBOARD_SELECT_FOCUS", locale);
  const optionIndex = await page.locator(selector).evaluate((node, value) =>
    [...node.options].findIndex((option) => option.value === value), wanted);
  requireCheck(optionIndex >= 0 && optionIndex < LOCALE_VALUES.length, "SELECT_OPTION_MISSING", locale);
  await page.keyboard.press("Home");
  for (let index = 0; index < optionIndex; index += 1) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.waitForFunction(({ target, value }) => {
    const select = document.querySelector(target);
    return select?.value === value && document.activeElement === select;
  }, { target: selector, value: wanted }, { timeout: 8_000 });
}

async function readCopy(page, locale) {
  const dictionaries = await page.evaluate(async (requestedLocale) => {
    const filmUrl = new URL("assets/film-strings.json?v=uxfix06-1", location.href);
    const localeUrl = new URL("assets/locales/" + requestedLocale + ".json?v=ux47-reader", location.href);
    const [filmResponse, localeResponse] = await Promise.all([
      fetch(filmUrl, { cache: "no-store" }),
      fetch(localeUrl, { cache: "no-store" }),
    ]);
    if (!filmResponse.ok || !localeResponse.ok) return null;
    return {
      film: (await filmResponse.json())?.messages ?? null,
      locale: await localeResponse.json(),
    };
  }, locale);
  const copy = dictionaries?.film?.[locale];
  requireCheck(copy && typeof copy === "object", "FILM_COPY_MISSING", locale);
  for (const key of ["title01", "playerLabel", "closePlayer", "speedLabel", "captionLanguage"]) {
    requireCheck(typeof copy[key] === "string" && copy[key].trim(), "FILM_COPY_KEY_MISSING", locale);
  }
  copy.localeLabel = dictionaries?.locale?.messages?.["Choose language"];
  requireCheck(typeof copy.localeLabel === "string" && copy.localeLabel.trim(),
    "LOCALE_COPY_KEY_MISSING", locale);
  return copy;
}

async function readAccessibilityTree(context, page, locale) {
  let session;
  try {
    session = await context.newCDPSession(page);
    await session.send("Accessibility.enable");
    const response = await session.send("Accessibility.getFullAXTree");
    requireCheck(Array.isArray(response.nodes), "AX_TREE_UNAVAILABLE", locale);
    return response.nodes;
  } catch (error) {
    if (error instanceof ReaderCheckError) throw error;
    throw new ReaderCheckError("AX_TREE_UNAVAILABLE", locale);
  } finally {
    if (session) {
      try { await session.detach(); } catch { /* Keep diagnostics fixed and private. */ }
    }
  }
}

async function assertAccessibleControls(context, page, locale, copy) {
  const nodes = await readAccessibilityTree(context, page, locale);
  const localePicker = findAxNode(nodes, "combobox", copy.localeLabel);
  requireCheck(localePicker, "AX_LOCALE_NAME", locale);
  const localeState = await page.evaluate(() => {
    const select = document.querySelector("#locale-select");
    return {
      value: select?.value ?? "",
      label: select?.selectedOptions?.[0]?.textContent?.trim() ?? "",
      accessibleName: select?.getAttribute("aria-label") ?? "",
    };
  });
  requireCheck(localeState.value === locale && localeState.accessibleName === copy.localeLabel,
    "LOCALE_SELECTOR_STATE", locale);
  const selectedFilmState = await page.evaluate(() => {
    const heading = document.querySelector("[data-film-player-title]");
    const video = document.querySelector("[data-film-player] > video[data-film-video]");
    const card = document.querySelector('[data-film-select="01-tour"]');
    return {
      heading: heading?.textContent?.trim() ?? "",
      videoLabel: video?.getAttribute("aria-label") ?? "",
      cardPressed: card?.getAttribute("aria-pressed") ?? "",
    };
  });
  requireCheck(selectedFilmState.heading === copy.title01, "PLAYER_HEADING_COPY", locale);
  requireCheck(selectedFilmState.videoLabel === copy.title01, "VIDEO_ARIA_LABEL_COPY", locale);
  requireCheck(selectedFilmState.cardPressed === "true", "FILM_CARD_PRESSED", locale);
  requireCheck(selectedAxOption(nodes, localeState.label), "AX_LOCALE_SELECTED", locale);
  requireCheck(findAxNode(nodes, "heading", copy.title01), "AX_PLAYER_HEADING", locale);
  requireCheck(nodes.some((node) => node?.ignored !== true && axRole(node).toLowerCase() === "video" &&
    axName(node) === normalize(copy.title01)), "AX_VIDEO_NAME", locale);
  requireCheck(findAxNode(nodes, "button", copy.closePlayer), "AX_CLOSE_NAME", locale);
  requireCheck(findAxNode(nodes, "combobox", copy.speedLabel), "AX_SPEED_NAME", locale);
  const caption = findAxNode(nodes, "combobox", copy.captionLanguage);
  requireCheck(caption, "AX_CAPTION_NAME", locale);

  const selectedCard = nodes.find((node) => node?.ignored !== true &&
    axRole(node) === "button" && axName(node).includes(normalize(copy.title01)));
  requireCheck(selectedCard, "AX_FILM_CARD", locale);
  const pressed = axProperty(selectedCard, "pressed");
  requireCheck(pressed === true || String(pressed) === "true", "AX_FILM_CARD_STATE", locale);

  const state = await page.evaluate(() => {
    const select = document.querySelector("[data-film-caption-language]");
    const option = select?.selectedOptions?.[0];
    const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
    return {
      value: select?.value ?? "",
      label: option?.textContent?.trim() ?? "",
      optionLanguage: option?.lang ?? "",
      trackLanguage: track?.srclang ?? "",
      trackReadyState: track?.readyState ?? 0,
      trackMode: track?.track?.mode ?? "",
    };
  });
  const axValue = normalize(caption.value?.value ?? axProperty(caption, "value"));
  const axOptionSelected = selectedAxOption(nodes, state.label);
  requireCheck(axValue === locale || axValue === normalize(state.label) || axOptionSelected,
    "AX_CAPTION_VALUE", locale);
  requireCheck(state.value === locale && state.optionLanguage === locale &&
    state.trackLanguage === locale && state.trackReadyState === 2,
    "CAPTION_TRACK_STATE", locale);
  requireCheck(state.trackMode === "showing", "CAPTION_TRACK_NOT_SHOWING", locale);
}

async function runLocale(browser, locale) {
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    serviceWorkers: "block",
  });
  let externalRequestCount = 0;
  try {
    await context.route("**/*", async (route) => {
      let url;
      try { url = new URL(route.request().url()); } catch {
        externalRequestCount += 1;
        await route.abort();
        return;
      }
      const allowed = url.protocol === "https:" &&
        url.origin === new URL(SITE_URL).origin &&
        url.pathname.startsWith(new URL(SITE_URL).pathname);
      if (!allowed) {
        externalRequestCount += 1;
        await route.abort();
        return;
      }
      await route.continue();
    });

    const page = await context.newPage();
    page.setDefaultTimeout(12_000);
    let pageErrorCount = 0;
    page.on("pageerror", () => { pageErrorCount += 1; });
    await page.goto(SITE_URL, { waitUntil: "domcontentloaded", timeout: 20_000 });
    await page.locator("#locale-select").waitFor({ state: "visible" });

    await page.keyboard.press("Tab");
    requireCheck(await page.evaluate(() => document.activeElement?.matches(".skip-link")),
      "KEYBOARD_SKIP_LINK", locale);
    await chooseSelectByKeyboard(page, "#locale-select", locale, locale);
    await page.waitForFunction((expected) =>
      document.documentElement.lang === expected &&
      document.documentElement.dir === (expected === "ar" ? "rtl" : "ltr"),
    locale, { timeout: 8_000 });

    const direction = await page.evaluate(() => ({
      document: document.documentElement.dir,
      caption: getComputedStyle(document.querySelector("[data-film-caption-language]") ?? document.body).direction,
    }));
    requireCheck(direction.document === (locale === "ar" ? "rtl" : "ltr") &&
      direction.caption === (locale === "ar" ? "rtl" : "ltr"), "RTL_DIRECTION", locale);

    const copy = await readCopy(page, locale);
    const jumpSteps = await tabTo(page, "[data-film-jump]");
    requireCheck(jumpSteps >= 0, "KEYBOARD_FILM_ENTRY", locale);
    const localeAfterTab = await page.evaluate((expected) => ({
      value: document.querySelector("#locale-select")?.value ?? "",
      language: document.documentElement.lang,
      direction: document.documentElement.dir,
    }), locale);
    requireCheck(localeAfterTab.value === locale && localeAfterTab.language === locale &&
      localeAfterTab.direction === (locale === "ar" ? "rtl" : "ltr"), "KEYBOARD_LOCALE_TAB_STABILITY", locale);
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => {
      const player = document.querySelector("[data-film-player]");
      const card = document.querySelector('[data-film-select="01-tour"]');
      return Boolean(player && !player.hidden && card?.getAttribute("aria-pressed") === "true");
    }, null, { timeout: 10_000 });
    if (locale === "en") {
      await page.evaluate(() => {
        const video = document.querySelector("[data-film-player] > video[data-film-video]");
        if (video) {
          video.pause();
          video.muted = true;
        }
      });
    }

    const captionFocused = await tabTo(page, "[data-film-caption-language]");
    requireCheck(captionFocused >= 0, "KEYBOARD_CAPTION_FOCUS", locale);
    await chooseSelectByKeyboard(page, "[data-film-caption-language]", locale, locale);
    await page.waitForFunction((expected) => {
      const select = document.querySelector("[data-film-caption-language]");
      const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
      return select?.value === expected && track?.srclang === expected &&
        (track.readyState === 2 || track.readyState === 3) && track.track?.mode === "showing";
    }, locale, { timeout: 15_000 });
    await assertAccessibleControls(context, page, locale, copy);

    const closeFocused = await tabTo(page, "[data-film-close]", "Shift+Tab", TAB_LIMIT);
    requireCheck(closeFocused >= 0, "KEYBOARD_CLOSE_FOCUS", locale);
    const captionAfterTab = await page.evaluate(() => {
      const select = document.querySelector("[data-film-caption-language]");
      const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
      return { value: select?.value ?? "", language: track?.srclang ?? "", mode: track?.track?.mode ?? "" };
    });
    requireCheck(captionAfterTab.value === locale && captionAfterTab.language === locale &&
      captionAfterTab.mode === "showing", "KEYBOARD_CAPTION_TAB_STABILITY", locale);
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => {
      const player = document.querySelector("[data-film-player]");
      const card = document.querySelector('[data-film-select="01-tour"]');
      return Boolean(player?.hidden && card?.getAttribute("aria-pressed") === "false");
    }, null, { timeout: 8_000 });

    requireCheck(externalRequestCount === 0, "NON_SITE_REQUEST_BLOCKED", locale);
    requireCheck(pageErrorCount === 0, "PAGE_ERROR", locale);
    process.stdout.write("READERQA|LOCALE_PASS|locale=" + locale + "|checks=ax,keyboard,rtl,captions\n");
  } catch (error) {
    const code = error instanceof ReaderCheckError ? error.code : "FLOW_ERROR";
    recordFailure(code, locale);
  } finally {
    try { await context.close(); } catch { /* Do not print page or browser diagnostics. */ }
  }
}

async function readSpeechOutputEvents(path, offset, requiredPhrases) {
  let events = [];
  for (let attempt = 0; attempt < 40; attempt += 1) {
    const log = await readFile(path);
    requireCheck(log.length >= offset, "ORCA_DEBUG_LOG_TRUNCATED", "en");
    events = log.subarray(offset).toString("utf8").split(/\r?\n/)
      .flatMap((line) => {
        const match = /\bSPEECH OUTPUT\s*:\s*(.+)/i.exec(line);
        return match ? [normalize(match[1]).toLowerCase()] : [];
      });
    if (requiredPhrases.every(([, phrase]) =>
      events.some((event) => event.includes(phrase.toLowerCase())))) {
      break;
    }
    if (attempt < 39) await new Promise((resolve) => setTimeout(resolve, 200));
  }
  return events;
}

async function main() {
  if (process.env.GITHUB_ACTIONS !== "true" || process.env.RUNNER_OS !== "Linux" ||
      process.env.RUNNER_ENVIRONMENT !== "github-hosted" || !process.env.RUNNER_TEMP) {
    recordFailure("HOSTED_RUNNER_REQUIRED");
    process.exitCode = 1;
    return;
  }

  const debugPath = process.env.READER_ORCA_DEBUG_FILE;
  if (!debugPath || !process.env.SPEECHD_ADDRESS?.startsWith("unix_socket:")) {
    recordFailure("PRIVATE_ORCA_SESSION_REQUIRED");
    process.exitCode = 1;
    return;
  }
  const speechOffset = (await readFile(debugPath)).length;

  let browser;
  try {
    browser = await chromium.launch({
      channel: "chrome",
      headless: false,
      args: ["--force-renderer-accessibility", "--mute-audio"],
    });
    browserVersion = browser.version();
    process.stdout.write("READERQA|BROWSER|engine=google-chrome|version=" + browserVersion + "\n");
    for (const locale of LOCALES) await runLocale(browser, locale);
  } catch {
    recordFailure("BROWSER_START_OR_AX_FAILURE");
  } finally {
    if (browser) {
      try { await browser.close(); } catch { /* Fixed diagnostics only. */ }
    }
  }

  const requiredPhrases = [
    ["SPEECH_SKIP_LINK", "Skip to content"],
    ["SPEECH_LOCALE_CONTROL", "Choose language"],
    ["SPEECH_LOCALE_OPTION", "English"],
    ["SPEECH_FILM_ENTRY", "Watch films"],
    ["SPEECH_FILM_TITLE", "Project tour"],
    ["SPEECH_SPEED_CONTROL", "Playback speed"],
    ["SPEECH_CAPTION_CONTROL", "Subtitle language"],
    ["SPEECH_CLOSE_CONTROL", "Close player"],
  ];
  const speechEvents = await readSpeechOutputEvents(debugPath, speechOffset, requiredPhrases);
  if (!speechEvents.length) {
    recordFailure("ORCA_SPEECH_OUTPUT_NOT_CONFIRMED", "en");
  } else {
    const missingPhrases = requiredPhrases.filter(([, phrase]) =>
      !speechEvents.some((event) => event.includes(phrase.toLowerCase())));
    for (const [code] of missingPhrases) recordFailure(code, "en");
    if (!missingPhrases.length) {
      process.stdout.write("READERQA|ORCA_SPEECH_PASS|source=orca-speech-output-markers|phrases=8\n");
    }
  }

  if (failures.length) {
    process.stdout.write("READERQA|SUMMARY|status=fail|failureCodes=" + [...new Set(failures)].length + "\n");
    process.exitCode = 1;
  } else {
    process.stdout.write("READERQA|SUMMARY|status=pass|locales=3|engine=google-chrome|orca=confirmed\n");
  }
}

main().catch(() => {
  recordFailure("UNHANDLED_FAILURE");
  process.exitCode = 1;
});

// OpenAI-Codex_Website03UXQA
