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
const SPEECH = Object.freeze({
  SKIP_LINK: "Skip to content",
  LOCALE_CONTROL: "Choose language",
  LOCALE_OPTION: "English",
  FILM_ENTRY: "Watch films",
  FILM_TITLE: "Project tour",
  SPEED_CONTROL: "Playback speed",
  CAPTION_CONTROL: "Subtitle language",
  CLOSE_CONTROL: "Close player",
});
let currentStage = "STARTUP";
let currentLocale = "none";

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

async function stage(code, locale, timeout, operation) {
  currentStage = code;
  currentLocale = locale;
  process.stdout.write("READERQA|STAGE|code=" + code + "|locale=" + locale + "\n");
  let timer;
  try {
    return await Promise.race([
      Promise.resolve().then(operation),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new ReaderCheckError(code + "_TIMEOUT", locale)), timeout);
      }),
    ]);
  } catch (error) {
    if (error instanceof ReaderCheckError) throw error;
    const suffix = error?.name === "TimeoutError" ? "_TIMEOUT" : "_ERROR";
    throw new ReaderCheckError(code + suffix, locale);
  } finally {
    clearTimeout(timer);
  }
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

function selectedAxOption(nodes, combobox, label) {
  const expected = normalize(label);
  if (!combobox || !expected) return false;
  const byId = new Map(nodes.map(node => [node.nodeId, node]));
  return nodes.some(node => {
    if (node.ignored === true || axRole(node) !== "option" || axName(node) !== expected
      || String(axProperty(node, "selected")) !== "true") return false;
    let parent = node.parentId;
    for (let depth = 0; parent && depth < nodes.length; depth += 1) {
      if (parent === combobox.nodeId) return true;
      parent = byId.get(parent)?.parentId;
    }
    return false;
  });
}

async function tabTo(page, selector, key = "Tab") {
  for (let step = 0; step <= TAB_LIMIT; step += 1) {
    if (await page.evaluate(target => document.activeElement?.matches(target), selector)) return step;
    if (step < TAB_LIMIT) await page.keyboard.press(key);
  }
  return -1;
}

async function requireFocused(page, selector, code, locale) {
  const focused = await page.evaluate(target => {
    const active = document.activeElement;
    if (!active?.matches(target) || !active.matches(":focus-visible")) return false;
    const box = active.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && getComputedStyle(active).visibility === "visible";
  }, selector);
  requireCheck(focused, code, locale);
}

async function chooseSelectByKeyboard(page, selector, wanted, locale) {
  await requireFocused(page, selector, "KEYBOARD_SELECT_FOCUS", locale);
  const values = await page.locator(selector).evaluate(node => Array.from(node.options, option => option.value));
  requireCheck(values.join("|") === LOCALE_VALUES.join("|"), "SELECT_OPTIONS_ORDER", locale);
  const optionIndex = values.indexOf(wanted);
  requireCheck(optionIndex >= 0, "SELECT_OPTION_MISSING", locale);

  // Opening the native picker keeps movement through other options from committing those values.
  await page.keyboard.press("Space");
  await page.waitForFunction(target => document.activeElement?.matches(target + ":open"),
    selector, { timeout: 3_000 });
  await page.keyboard.press("Home");
  for (let index = 0; index < optionIndex; index += 1) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.waitForFunction(({ target, value }) => {
    const select = document.querySelector(target);
    return select?.value === value && document.activeElement === select && !select.matches(":open");
  }, { target: selector, value: wanted }, { timeout: 5_000 });
}

async function readCopy(page, locale) {
  const dictionaries = await page.evaluate(async (requestedLocale) => {
    const filmUrl = new URL("assets/film-strings.json?v=uxfix06-1", location.href);
    const localeUrl = new URL("assets/locales/" + requestedLocale + ".json?v=snapshot110-1", location.href);
    const signal = AbortSignal.timeout(8_000);
    const [filmResponse, localeResponse] = await Promise.all([
      fetch(filmUrl, { cache: "no-store", redirect: "error", signal }),
      fetch(localeUrl, { cache: "no-store", redirect: "error", signal }),
    ]);
    if (!filmResponse.ok || !localeResponse.ok) return null;
    return {
      film: (await filmResponse.json())?.messages ?? null,
      locale: await localeResponse.json(),
    };
  }, locale);
  const copy = dictionaries?.film?.[locale];
  requireCheck(copy && typeof copy === "object", "FILM_COPY_MISSING", locale);
  for (const key of ["title01", "watchFilm", "playerLabel", "closePlayer", "speedLabel", "captionLanguage", "mute"]) {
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
  requireCheck(selectedAxOption(nodes, localePicker, localeState.label), "AX_LOCALE_SELECTED", locale);
  requireCheck(findAxNode(nodes, "heading", copy.title01), "AX_PLAYER_HEADING", locale);
  requireCheck(nodes.some((node) => node?.ignored !== true && axRole(node).toLowerCase() === "video" &&
    axName(node) === normalize(copy.title01)), "AX_VIDEO_NAME", locale);
  requireCheck(findAxNode(nodes, "button", copy.closePlayer), "AX_CLOSE_NAME", locale);
  requireCheck(findAxNode(nodes, "combobox", copy.speedLabel), "AX_SPEED_NAME", locale);
  const mute = findAxNode(nodes, "button", copy.mute);
  requireCheck(mute && String(axProperty(mute, "pressed")) === "false", "AX_MUTE_INITIAL_STATE", locale);
  const caption = findAxNode(nodes, "combobox", copy.captionLanguage);
  requireCheck(caption, "AX_CAPTION_NAME", locale);

  const selectedCard = findAxNode(nodes, "button", copy.watchFilm.replace("{title}", copy.title01));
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
  const axOptionSelected = selectedAxOption(nodes, caption, state.label);
  requireCheck(axValue === locale || axValue === normalize(state.label) || axOptionSelected,
    "AX_CAPTION_VALUE", locale);
  requireCheck(state.value === locale && state.optionLanguage === locale &&
    state.trackLanguage === locale && state.trackReadyState === 2,
    "CAPTION_TRACK_STATE", locale);
  requireCheck(state.trackMode === "showing", "CAPTION_TRACK_NOT_SHOWING", locale);
}

async function captionSnapshot(page, trackLocale, siteLocale, playbackUrl) {
  return page.evaluate(({ trackLocale, siteLocale, playbackUrl }) => {
    const active = document.activeElement;
    const select = document.querySelector("[data-film-caption-language]");
    const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
    const value = select?.value === trackLocale && select.selectedOptions[0]?.lang === trackLocale;
    const language = track?.srclang === trackLocale;
    const mode = track?.track?.mode;
    const picker = document.querySelector("#locale-select")?.value === siteLocale;
    const documentLanguage = document.documentElement.lang === siteLocale;
    const direction = document.documentElement.dir === (siteLocale === "ar" ? "rtl" : "ltr");
    const url = location.href === playbackUrl;
    const site = picker && documentLanguage && direction && url;
    let focus = "OTHER";
    if (active === select && select) focus = "CAPTION";
    else if (active?.matches("[data-film-rate]")) focus = "SPEED";
    else if (active?.matches("[data-film-mute]")) focus = "MUTE";
    else if (active?.matches("[data-film-player] > video[data-film-video]")) focus = "VIDEO";
    else if (active?.matches("[data-film-close]")) focus = "CLOSE";
    return { focus, value, language, mode: mode === "showing" ? "SHOWING" : mode === "hidden"
      ? "HIDDEN" : mode === "disabled" ? "DISABLED" : "ABSENT", ready: track?.readyState === 2,
      site, picker, documentLanguage, direction, url };
  }, { trackLocale, siteLocale, playbackUrl });
}

function reportCaptionState(state, phase, locale) {
  const status = value => value ? "OK" : "FAIL";
  process.stdout.write("READERQA|CAPTION_STATE|phase=" + phase + "|locale=" + locale + "|focus=" + state.focus +
    "|select=" + status(state.value) + "|srclang=" + status(state.language) +
    "|mode=" + state.mode + "|ready=" + status(state.ready) + "|site=" + status(state.site) +
    "|picker=" + status(state.picker) + "|lang=" + status(state.documentLanguage) +
    "|dir=" + status(state.direction) + "|url=" + status(state.url) + "\n");
  return state.value && state.language && state.mode === "SHOWING" && state.ready && state.site;
}

async function waitForCaption(page, trackLocale, phase, siteLocale, playbackUrl) {
  await page.waitForFunction(expected => {
    const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
    return track?.readyState === 3 ||
      (track?.srclang === expected && track.readyState === 2 && track.track?.mode === "showing");
  }, trackLocale, { timeout: 15_000 });
  const state = await captionSnapshot(page, trackLocale, siteLocale, playbackUrl);
  requireCheck(reportCaptionState(state, phase, siteLocale), "CAPTION_TRACK_STATE", siteLocale);
}

async function tabFromCaptionToClose(page, locale, playbackUrl) {
  const allowed = new Set(["SPEED", "MUTE", "VIDEO", "CLOSE"]);
  const logged = new Set();
  let stable = reportCaptionState(await captionSnapshot(page, locale, locale, playbackUrl), "BEFORE_SHIFT_TAB", locale);
  for (let step = 0; step < TAB_LIMIT; step += 1) {
    await page.keyboard.press("Shift+Tab");
    const state = await captionSnapshot(page, locale, locale, playbackUrl);
    const phase = step === 0 ? "FIRST_SHIFT_TAB" : state.focus === "CLOSE" ? "CLOSE_REACHED" : "REVERSE_FOCUS";
    const signature = JSON.stringify([phase, state]);
    if (!logged.has(signature)) {
      logged.add(signature);
      stable = reportCaptionState(state, phase, locale) && stable;
    }
    requireCheck(allowed.has(state.focus), "KEYBOARD_CLOSE_FOCUS_PATH", locale);
    if (state.focus === "CLOSE") return stable;
  }
  throw new ReaderCheckError("KEYBOARD_CLOSE_FOCUS", locale);
}

async function runLocale(browser, locale, speech) {
  const site = new URL(SITE_URL);
  const picker = "#locale-select";
  const disclosure = '.nav--home .nav__toggle[aria-controls="site-nav"]';
  const captions = "[data-film-caption-language]";
  let context;
  let page;
  let externalRequestCount = 0;
  let pageErrorCount = 0;
  let openedNavigation = false;
  const observe = (...keys) => locale === "en" ? speech.observe(keys) : Promise.resolve();
  try {
    await stage("PAGE_START", locale, 25_000, async () => {
      context = await browser.newContext({ viewport: { width: 1280, height: 800 }, serviceWorkers: "block" });
      await context.route("**/*", async (route) => {
        const request = route.request();
        let url;
        try { url = new URL(request.url()); } catch {
          externalRequestCount += 1;
          await route.abort();
          return;
        }
        if (!["GET", "HEAD"].includes(request.method()) || url.origin !== site.origin ||
          url.username || url.password || !url.pathname.startsWith(site.pathname)) {
          externalRequestCount += 1;
          await route.abort();
          return;
        }
        await route.continue();
      });
      page = await context.newPage();
      page.setDefaultTimeout(8_000);
      page.on("pageerror", () => { pageErrorCount += 1; });
      const response = await page.goto(SITE_URL, { waitUntil: "domcontentloaded", timeout: 20_000 });
      requireCheck(response?.status() === 200 && new URL(page.url()).origin === site.origin,
        "PAGE_RESPONSE", locale);
      await page.locator(picker).waitFor({ state: "attached" });
      await page.bringToFront();
    });

    await stage("SKIP_LINK", locale, 6_000, async () => {
      await page.keyboard.press("Tab");
      await requireFocused(page, ".skip-link", "KEYBOARD_SKIP_LINK", locale);
      await observe("SKIP_LINK");
    });

    await stage("SITE_LOCALE_FOCUS", locale, 12_000, async () => {
      if (!await page.locator(picker).isVisible()) {
        requireCheck(await tabTo(page, disclosure) >= 0, "KEYBOARD_NAVIGATION_FOCUS", locale);
        await page.keyboard.press("Enter");
        await page.waitForFunction(selector => document.querySelector(selector)?.getAttribute("aria-expanded") === "true",
          disclosure, { timeout: 3_000 });
        openedNavigation = true;
      }
      requireCheck(await tabTo(page, picker) >= 0, "KEYBOARD_LOCALE_FOCUS", locale);
      await requireFocused(page, picker, "KEYBOARD_LOCALE_FOCUS", locale);
      await observe("LOCALE_CONTROL");
    });
    await stage("SITE_LOCALE_SELECT", locale, 12_000, async () => {
      await chooseSelectByKeyboard(page, picker, locale, locale);
      await observe("LOCALE_OPTION");
    });
    const direction = locale === "ar" ? "rtl" : "ltr";
    await stage("SITE_LOCALE_APPLIED", locale, 10_000, async () => {
      await page.waitForFunction(expected => {
        const values = new URL(location.href).searchParams.getAll("lang");
        const validQuery = expected === "en" ? values.length === 0 : values.length === 1 && values[0] === expected;
        return validQuery && document.documentElement.lang === expected &&
          document.documentElement.dir === (expected === "ar" ? "rtl" : "ltr") &&
          document.querySelector("#locale-select")?.value === expected;
      }, locale, { timeout: 8_000 });
      if (openedNavigation) {
        await page.keyboard.press("Escape");
        await page.waitForFunction(selector => document.querySelector(selector)?.getAttribute("aria-expanded") === "false" &&
          document.activeElement?.matches(selector), disclosure, { timeout: 3_000 });
      }
    });
    const copy = await stage("COPY", locale, 10_000, () => readCopy(page, locale));
    await stage("SITE_LOCALE_PLAYER_ISOLATION", locale, 5_000, async () => {
      requireCheck(await page.evaluate(() => {
        const player = document.querySelector("[data-film-player]");
        const track = player?.querySelector("video[data-film-video] > track[data-film-track]");
        return player?.hidden && track && !track.hasAttribute("src") &&
          !document.querySelector('[data-film-select][aria-pressed="true"]');
      }), "SITE_LOCALE_OPENED_PLAYER", locale);
    });

    await stage("FILM_ENTRY_FOCUS", locale, 10_000, async () => {
      requireCheck(await tabTo(page, "[data-film-jump]") >= 0, "KEYBOARD_FILM_ENTRY", locale);
      await requireFocused(page, "[data-film-jump]", "KEYBOARD_FILM_ENTRY", locale);
      const state = await page.evaluate(() => ({
        value: document.querySelector("#locale-select")?.value,
        language: document.documentElement.lang,
        direction: document.documentElement.dir,
      }));
      requireCheck(state.value === locale && state.language === locale && state.direction === direction,
        "KEYBOARD_LOCALE_TAB_STABILITY", locale);
      await observe("FILM_ENTRY");
    });
    const playbackUrl = await stage("FILM_OPEN", locale, 12_000, async () => {
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => {
        const player = document.querySelector("[data-film-player]");
        const video = player?.querySelector(":scope > video[data-film-video]");
        const card = document.querySelector('[data-film-select="01-tour"]');
        return Boolean(player && !player.hidden && video?.paused && document.activeElement === video &&
          card?.getAttribute("aria-pressed") === "true");
      }, null, { timeout: 10_000 });
      const url = new URL(page.url());
      // The site picker omits default English, but opening the player writes an explicit share language.
      const shareLanguage = url.searchParams.getAll("lang");
      const shareFilm = url.searchParams.getAll("film");
      const shareTime = url.searchParams.getAll("t");
      requireCheck(url.origin === site.origin && url.pathname === site.pathname && url.hash === "#films" &&
        shareLanguage.length === 1 && shareLanguage[0] === locale &&
        shareFilm.length === 1 && shareFilm[0] === "01-tour" &&
        shareTime.length === 1 && shareTime[0] === "0", "FILM_SHARE_URL_BASELINE", locale);
      await observe("FILM_TITLE");
      return url.href;
    });

    await stage("SPEED_FOCUS", locale, 10_000, async () => {
      requireCheck(await tabTo(page, "[data-film-rate]") >= 0, "KEYBOARD_SPEED_FOCUS", locale);
      await requireFocused(page, "[data-film-rate]", "KEYBOARD_SPEED_FOCUS", locale);
      await observe("SPEED_CONTROL");
    });
    await stage("CAPTION_FOCUS", locale, 10_000, async () => {
      requireCheck(await tabTo(page, captions) >= 0, "KEYBOARD_CAPTION_FOCUS", locale);
      await requireFocused(page, captions, "KEYBOARD_CAPTION_FOCUS", locale);
      requireCheck(await page.locator(captions).evaluate(select => getComputedStyle(select).direction) === direction,
        "RTL_DIRECTION", locale);
      await observe("CAPTION_CONTROL");
    });
    const alternate = locale === "en" ? "zh-Hant" : "en";
    await stage("CAPTION_ALTERNATE_SELECT", locale, 10_000, async () => {
      await chooseSelectByKeyboard(page, captions, alternate, locale);
      const state = await captionSnapshot(page, alternate, locale, playbackUrl);
      reportCaptionState(state, "ALTERNATE_COMMITTED", locale);
      requireCheck(state.value && state.site, "CAPTION_ALTERNATE_SELECTION", locale);
    });
    await stage("CAPTION_ALTERNATE_LOAD", locale, 16_000, () =>
      waitForCaption(page, alternate, "ALTERNATE_LOADED", locale, playbackUrl));
    await stage("CAPTION_SELECT", locale, 10_000, async () => {
      await chooseSelectByKeyboard(page, captions, locale, locale);
      const state = await captionSnapshot(page, locale, locale, playbackUrl);
      reportCaptionState(state, "TARGET_COMMITTED", locale);
      requireCheck(state.value && state.site, "CAPTION_SELECTION", locale);
    });
    await stage("CAPTION_LOAD", locale, 16_000, () => waitForCaption(page, locale, "TARGET_LOADED", locale, playbackUrl));
    await stage("ACCESSIBILITY_TREE", locale, 10_000, async () => {
      await assertAccessibleControls(context, page, locale, copy);
      process.stdout.write("READERQA|AX_EVIDENCE|code=CHROME_AX_CONTROLS_CONFIRMED|locale=" + locale + "\n");
    });

    await stage("CLOSE_FOCUS", locale, 10_000, async () => {
      const stable = await tabFromCaptionToClose(page, locale, playbackUrl);
      await requireFocused(page, "[data-film-close]", "KEYBOARD_CLOSE_FOCUS", locale);
      await observe("CLOSE_CONTROL");
      const state = await captionSnapshot(page, locale, locale, playbackUrl);
      const stableAtClose = reportCaptionState(state, "CLOSE_BEFORE_ACTIVATION", locale);
      requireCheck(stable && stableAtClose, "KEYBOARD_CAPTION_TAB_STABILITY", locale);
    });
    await stage("FILM_CLOSE", locale, 10_000, async () => {
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => {
        const player = document.querySelector("[data-film-player]");
        const card = document.querySelector('[data-film-select="01-tour"]');
        return Boolean(player?.hidden && card?.getAttribute("aria-pressed") === "false" && document.activeElement === card);
      }, null, { timeout: 8_000 });
    });

    requireCheck(externalRequestCount === 0, "NON_SITE_REQUEST_BLOCKED", locale);
    requireCheck(pageErrorCount === 0, "PAGE_ERROR", locale);
    process.stdout.write("READERQA|LOCALE_PASS|locale=" + locale + "|checks=ax,keyboard,rtl,captions\n");
  } catch (error) {
    recordFailure(error instanceof ReaderCheckError ? error.code : currentStage + "_ERROR", locale);
  } finally {
    if (context) {
      try { await stage("CONTEXT_CLOSE", locale, 5_000, () => context.close()); }
      catch (error) { recordFailure(error.code, locale); }
    }
  }
}

function speechMonitor(path, offset) {
  const found = new Set();
  const kinds = new Set();
  const chromeLinks = new Set();
  let outputSeen = false;
  return {
    async observe(keys, timeout = 1_600) {
      const until = Date.now() + timeout;
      do {
        const bytes = await readFile(path, { signal: AbortSignal.timeout(2_000) });
        requireCheck(bytes.length >= offset, "ORCA_DEBUG_LOG_TRUNCATED", "en");
        const events = bytes.subarray(offset).toString("utf8").split(/\r?\n/).flatMap(line => {
          const output = /\bSPEECH OUTPUT\s*:\s*(.*)/i.exec(line);
          const focus = /\bobject:state-changed:focused\b/i.test(line);
          const window = /\bwindow:activate\b/i.test(line);
          const script = /\b(?:active script|activat(?:e|ed|ing) script|script activat(?:ed|ion))\b/i.test(line);
          const chrome = /\b(?:google[- ]chrome|chrome|chromium)\b/i.test(line);
          if (focus) kinds.add("FOCUS_EVENT");
          if (window) kinds.add("WINDOW_EVENT");
          if (script) kinds.add("SCRIPT_EVENT");
          if (chrome && (focus || window)) chromeLinks.add("AT_SPI_EVENT");
          if (chrome && script) chromeLinks.add("ACTIVE_SCRIPT");
          if (!output) return [];
          const text = normalize(output[1]);
          kinds.add(text ? "SPEECH_OUTPUT" : "EMPTY_SPEECH_OUTPUT");
          return text ? [text.toLowerCase()] : [];
        });
        outputSeen ||= events.length > 0;
        for (const [key, phrase] of Object.entries(SPEECH)) {
          if (events.some(event => event.includes(phrase.toLowerCase()))) found.add(key);
        }
        if (keys.every(key => found.has(key)) || Date.now() >= until) return;
        await new Promise(resolve => setTimeout(resolve, Math.min(200, Math.max(0, until - Date.now()))));
      } while (Date.now() < until);
    },
    get outputSeen() { return outputSeen; },
    has: key => found.has(key),
    report() {
      process.stdout.write("READERQA|ORCA_EVIDENCE|code=MARKER_KIND_COUNT_" + kinds.size + "\n");
      process.stdout.write("READERQA|ORCA_EVIDENCE|code=EXPECTED_PHRASE_COUNT_" + found.size + "\n");
      for (const kind of [...kinds].sort()) {
        process.stdout.write("READERQA|ORCA_EVIDENCE|code=KIND_" + kind + "\n");
      }
      for (const evidence of [...chromeLinks].sort()) {
        process.stdout.write("READERQA|ORCA_EVIDENCE|code=CHROME_" + evidence + "_OBSERVED\n");
      }
      if (!chromeLinks.size) process.stdout.write("READERQA|ORCA_EVIDENCE|code=CHROME_LINK_UNCONFIRMED\n");
    },
  };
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
  const speechOffset = await stage("ORCA_LOG_START", "none", 3_000, async () =>
    (await readFile(debugPath, { signal: AbortSignal.timeout(2_000) })).length);
  const speech = speechMonitor(debugPath, speechOffset);

  let browser;
  try {
    browser = await stage("BROWSER_START", "none", 20_000, () => chromium.launch({
      channel: "chrome",
      headless: false,
      timeout: 18_000,
      args: ["--force-renderer-accessibility", "--mute-audio"],
    }));
    for (const locale of LOCALES) await runLocale(browser, locale, speech);
  } catch (error) {
    recordFailure(error instanceof ReaderCheckError ? error.code : currentStage + "_ERROR");
  } finally {
    if (browser) {
      try { await stage("BROWSER_CLOSE", "none", 6_000, () => browser.close()); }
      catch (error) { recordFailure(error.code); }
    }
  }

  const markers = Object.keys(SPEECH);
  try {
    await stage("ORCA_MARKERS", "en", 10_000, () => speech.observe(markers, 8_000));
    if (!speech.outputSeen) {
      recordFailure("ORCA_SPEECH_OUTPUT_NOT_CONFIRMED", "en");
    } else {
      const missing = markers.filter(key => !speech.has(key));
      for (const key of missing) recordFailure("SPEECH_" + key, "en");
      if (!missing.length) {
        process.stdout.write("READERQA|ORCA_SPEECH_PASS|source=orca-speech-output-markers|phrases=8\n");
      }
    }
  } catch (error) {
    recordFailure(error.code, "en");
  } finally {
    speech.report();
  }

  if (failures.length) {
    process.stdout.write("READERQA|SUMMARY|status=fail|failureCodes=" + [...new Set(failures)].length + "\n");
    process.exitCode = 1;
  } else {
    process.stdout.write("READERQA|SUMMARY|status=pass|locales=3|engine=google-chrome|orca=confirmed\n");
  }
}

const watchdog = setTimeout(() => {
  process.stderr.write("READERQA|FAIL|code=" + currentStage + "_HARD_DEADLINE|locale=" + currentLocale + "\n");
  process.exit(1);
}, 360_000);

main().catch(error => {
  recordFailure(error instanceof ReaderCheckError ? error.code : currentStage + "_ERROR",
    error instanceof ReaderCheckError ? error.locale : currentLocale);
  process.exitCode = 1;
}).finally(() => {
  // A pending Chromium connection after cleanup must not outlive the fixed deadline.
  watchdog.unref();
});

// OpenAI-Codex_Website03UXQA

// OpenAI-Codex_UXFix07_W03

// OpenAI-Codex_UXFix07_W03b

// OpenAI-Codex_UXFix08_W03
// Modified by: OpenAI-Codex_DictionaryRev
// Modified by: OpenAI-Codex_Website02
