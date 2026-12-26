// Hosted browser regression checks for navigation, app previews, and the route-learning demo.
// Signature: OpenAI-Codex_film44_isolation_qa

const FIXED_BASE = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const FIXED_ORIGIN = new URL(FIXED_BASE).origin;
const DEFAULT_TIMEOUT_MS = 9_000;
const CONFIRM_CLEAR = "Clear all route and learning data from this page?";
const CONFIRM_IMPORT = "Replace the current route and learning data with this file?";
const failures = [];
const completedChecks = [];

function failFast(message) {
  console.error(message);
  process.exitCode = 2;
}

function record(engine, category, passed, detail = "") {
  const result = { engine, category, passed: Boolean(passed), detail: String(detail || "") };
  completedChecks.push(result);
  if (!result.passed) failures.push(result);
}

function ensure(condition, message) {
  if (!condition) throw new Error(message);
}

function safeDetail(error) {
  return String(error?.message ?? error ?? "check failed")
    .replace(/https?:\/\/[^\s"'<>]+/gi, "[url]")
    .replace(/[A-Za-z]:[\\/][^\s"'<>]+/g, "[path]")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 180) || "check failed";
}

async function stage(engine, category, operation) {
  try {
    await operation();
    record(engine, category, true);
  } catch (error) {
    record(engine, category, false, safeDetail(error));
  }
}

function homeUrl(language = "en", hash = "") {
  const url = new URL("index.html", FIXED_BASE);
  url.searchParams.set("lang", language);
  url.hash = hash;
  return url.href;
}

function appUrl(page, language = "en") {
  const url = new URL(`app-ui/${page}.html`, FIXED_BASE);
  url.searchParams.set("lang", language);
  return url.href;
}

async function waitForBoot(page) {
  // HTML language can already match before the bootstrap installs navigation.
  await page.evaluate(async (timeout) => {
    const scripts = [...document.querySelectorAll('script[type="module"][src]')]
      .filter((script) => new URL(script.src).pathname.endsWith("/assets/i18n-boot.js"));
    if (scripts.length !== 1) throw new Error("Expected one locale bootstrap module.");
    const src = new URL(scripts[0].src);
    if (src.origin !== location.origin) throw new Error("Locale bootstrap is not same-origin.");
    let timer;
    try {
      await Promise.race([
        import(src.href),
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("Locale bootstrap did not complete.")), timeout); })
      ]);
    } finally {
      clearTimeout(timer);
    }
  }, DEFAULT_TIMEOUT_MS);
}

async function gotoReady(page, url, options) {
  const response = await page.goto(url, options);
  await waitForBoot(page);
  return response;
}
async function waitForLocale(page, language) {
  await page.waitForFunction((expected) => document.documentElement.lang === expected && window.shadowPlayerI18n?.locale === expected, language, { timeout: DEFAULT_TIMEOUT_MS });
}

async function checkNoHorizontalOverflow(page, label) {
  const state = await page.evaluate(() => ({
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
    viewport: window.innerWidth,
  }));
  ensure(state.scroll <= state.viewport + 1, `${label}: document width ${state.scroll}px exceeds viewport ${state.viewport}px.`);
}

async function checkNavigationLayout(page) {
  const result = await page.locator(".nav__bar").evaluate((bar) => {
    const visible = (el) => {
      const r = el.getBoundingClientRect(), s = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
    };
    const links = [...bar.querySelectorAll(".nav__links > .nav__item > .nav__link, .nav__actions > a")].filter(visible);
    const controls = [...bar.querySelectorAll(".nav__logo, .nav__toggle")].filter(visible);
    const items = [...links, ...controls].map((el) => el.getBoundingClientRect());
    const overlaps = items.some((a, i) => items.slice(i + 1).some((b) =>
      Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
      Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
    const nav = bar.querySelector(".nav__links"), toggle = bar.querySelector(".nav__toggle");
    return {
      brand: Boolean(bar.querySelector(".nav__logo") && visible(bar.querySelector(".nav__logo"))),
      collapsed: Boolean(toggle && visible(toggle)), links: links.length,
      clipped: Boolean(nav && visible(nav) && nav.scrollWidth > nav.clientWidth + 1),
      outside: items.some((r) => r.left < -1 || r.right > innerWidth + 1), overlaps
    };
  });
  ensure(result.brand && (result.collapsed || result.links >= 4), "Header navigation is unavailable.");
  ensure(!result.clipped && !result.outside && !result.overlaps, "Header navigation is clipped or overlapping.");
}

async function activateTouch(page, locator) {
  if (await page.evaluate(() => navigator.maxTouchPoints > 0)) await locator.tap();
  else await locator.click();
}

async function checkLocaleNarrow(page) {
  const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
  await page.setViewportSize({ width: 320, height: 760 });
  for (const locale of locales) {
    for (const target of ["home", "teach", "imitate"]) {
      await gotoReady(page, target === "home" ? homeUrl(locale) : appUrl(target, locale), { waitUntil: "domcontentloaded" });
      await waitForLocale(page, locale);
      ensure(await page.locator("html").getAttribute("dir") === (locale === "ar" ? "rtl" : "ltr"), "Unexpected locale direction.");
      const toggle = page.locator(target === "home" ? ".nav__toggle" : "[data-mobile-nav-toggle]");
      await activateTouch(page, toggle);
      await page.waitForFunction((selector) => document.querySelector(selector)?.getAttribute("aria-expanded") === "true",
        target === "home" ? ".nav__toggle" : "[data-mobile-nav-toggle]");
      await checkNoHorizontalOverflow(page, "320px " + locale + " " + target);
      const menu = page.locator(target === "home" ? ".nav__links" : "#feature-app-menu");
      ensure((await menu.innerText()).trim().length > 0, "Localized menu is empty.");
      await page.keyboard.press("Escape");
      await page.waitForFunction((selector) => document.querySelector(selector)?.getAttribute("aria-expanded") === "false",
        target === "home" ? ".nav__toggle" : "[data-mobile-nav-toggle]");
    }
  }
}

async function checkOptionalPreviewNavigation(page) {
  const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const screen of ["index", "monitor", "teach", "imitate", "ai-assist", "learning-data"]) {
      await gotoReady(page, appUrl(screen), { waitUntil: "domcontentloaded" });
      const toggle = page.locator("[data-mobile-nav-toggle]");
      const menu = page.locator(screen === "index" ? "#home-menu" : screen === "monitor" ? "#monitor-menu" : "#feature-app-menu");
      for (const locale of locales) {
        const picker = page.locator("#locale-select");
        await picker.waitFor({ state: "visible" });
        await picker.selectOption(locale);
        await waitForLocale(page, locale);
        ensure(await picker.isVisible() && await picker.inputValue() === locale, "Locale picker is unavailable or has the wrong selection.");
        ensure(await menu.locator("#locale-select").count() === 0, "Locale picker must remain outside the collapsed menu.");
        ensure(await page.locator("html").getAttribute("dir") === (locale === "ar" ? "rtl" : "ltr"), "Unexpected locale direction.");
        await toggle.waitFor({ state: "visible" });
        await activateTouch(page, toggle);
        await page.waitForFunction(() => document.querySelector("[data-mobile-nav-toggle]")?.getAttribute("aria-expanded") === "true");
        const ai = menu.locator("a:has(> .nav-optional)");
        const marker = ai.locator(".nav-optional");
        const expected = await page.evaluate(() => window.shadowPlayerI18n.t("OPTIONAL"));
        ensure(await marker.isVisible() && (await marker.textContent())?.trim() === expected
          && (await marker.innerText()).trim(), "Localized optional marker is missing.");
        const current = menu.locator('[aria-current="page"]');
        ensure(await current.count() === 1 && new URL(await current.evaluate(el => el.href)).pathname.endsWith("/app-ui/" + screen + ".html"),
          "Current page indication does not match the preview.");
        ensure(await ai.getAttribute("aria-current") === (screen === "ai-assist" ? "page" : null),
          "Optional AI current-page state differs.");
        ensure(await picker.isVisible(), "Opening the menu hid the locale picker.");
        const box = await ai.evaluate(el => {
          const a = el.getBoundingClientRect(), label = el.querySelector("span:not(.nav-optional)").getBoundingClientRect();
          const marker = el.querySelector(".nav-optional").getBoundingClientRect();
          return { left: a.left, right: a.right, height: a.height, markerLeft: marker.left, markerRight: marker.right,
            overlap: Math.min(label.right, marker.right) - Math.max(label.left, marker.left) > 1
              && Math.min(label.bottom, marker.bottom) - Math.max(label.top, marker.top) > 1 };
        });
        ensure(box.left >= -1 && box.right <= width + 1 && box.height >= 44
          && box.markerLeft >= box.left - 1 && box.markerRight <= box.right + 1 && !box.overlap,
          "Optional AI navigation is clipped or overlapping.");
        await checkNoHorizontalOverflow(page, "Optional navigation " + screen + " " + locale);
        await checkNoBrokenWords(page, "#" + await menu.getAttribute("id"), "Optional navigation " + screen + " " + locale);
        for (let i = 0; i < 4; i++) await page.keyboard.press("Tab");
        ensure(await ai.evaluate(el => el === document.activeElement) && await focusVisible(page), "Optional AI link is not visibly keyboard accessible.");
        await page.keyboard.press("Escape");
        await page.waitForFunction(() => document.querySelector("[data-mobile-nav-toggle]")?.getAttribute("aria-expanded") === "false");
        ensure(await toggle.evaluate(el => el === document.activeElement), "Menu did not return keyboard focus.");
      }
      await activateTouch(page, toggle);
      await page.waitForFunction(() => document.querySelector("[data-mobile-nav-toggle]")?.getAttribute("aria-expanded") === "true");
      // The AI page also links to itself. Wait for the new document even when the URL is unchanged.
      const [response] = await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded", timeout: 15000 }),
        activateTouch(page, menu.locator("a:has(> .nav-optional)"))
      ]);
      ensure(response && response.ok(), "Optional AI navigation did not load a successful document.");
      await page.waitForURL(url => url.pathname.endsWith("/app-ui/ai-assist.html") && url.searchParams.get("lang") === "vi");
      await waitForBoot(page);
      await waitForLocale(page, "vi");
    }
  }
}

async function checkPreviewHomeDisclosure(page, locales) {
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const locale of locales) {
      await gotoReady(page, appUrl("index", "en"), { waitUntil: "domcontentloaded" });
      await page.locator("#locale-select").selectOption(locale);
      await waitForLocale(page, locale);
      const toggle = page.locator("[data-mobile-nav-toggle]");
      const profile = page.locator(".home-brand-block > .home-profile-link");
      const menu = page.locator("#home-menu");
      await toggle.waitFor({ state: "visible" });
      await page.waitForFunction(() => document.querySelector("#home-menu")?.hidden === true);
      ensure(!await profile.isVisible(), "Collapsed preview profile still occupies a row.");
      await activateTouch(page, toggle);
      await page.waitForFunction(() => document.querySelector("#home-menu")?.hidden === false);
      ensure(await profile.isVisible(), "Expanded preview profile is unavailable.");
      const optional = menu.locator(".nav-optional");
      ensure(await optional.isVisible() && (await optional.innerText()).trim(), "Optional AI marker is missing.");
      const ai = menu.locator(".nav-item:has(> .nav-optional)");
      const aiLayout = await ai.evaluate(el => ({
        href: el.href, start: getComputedStyle(el).gridColumnStart, end: getComputedStyle(el).gridColumnEnd
      }));
      const aiUrl = new URL(aiLayout.href);
      ensure(aiUrl.pathname.endsWith("/app-ui/ai-assist.html")
        && aiUrl.searchParams.get("lang") === (locale === "en" ? null : locale)
        && aiLayout.start === "1" && aiLayout.end === "-1", "Localized AI row does not span the menu.");
      await checkNoHorizontalOverflow(page, "Preview home " + width + " " + locale);
      await checkNoBrokenWords(page, "#home-menu", "Preview home " + width + " " + locale);
      await profile.focus();
      ensure(await profile.evaluate(el => el === document.activeElement), "Profile link cannot receive focus.");
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => document.querySelector("#home-menu")?.hidden === true);
      ensure(await toggle.evaluate(el => el === document.activeElement), "Preview menu did not return focus.");
    }
  }
  await page.setViewportSize({ width: 1180, height: 844 });
  await gotoReady(page, appUrl("index", "en"), { waitUntil: "domcontentloaded" });
  const profile = page.locator(".home-brand-block > .home-profile-link");
  const toggle = page.locator("[data-mobile-nav-toggle]");
  ensure(await profile.isVisible(), "Desktop profile is unavailable.");
  await page.setViewportSize({ width: 320, height: 568 });
  await page.waitForFunction(() => document.querySelector("#home-menu")?.hidden === true);
  ensure(!await profile.isVisible(), "Narrow collapsed profile still occupies a row.");
  await activateTouch(page, toggle);
  await profile.focus();
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.querySelector("#home-menu")?.hidden === true);
  ensure(await toggle.evaluate(el => el === document.activeElement) && !await profile.isVisible(),
    "Resized preview did not close and return focus.");
}

async function checkPreviewNoScript(browser) {
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 320, height: 568 } });
  await context.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.origin === FIXED_ORIGIN && ["GET", "HEAD"].includes(route.request().method())) await route.continue();
    else await route.abort();
  });
  try {
    const page = await context.newPage();
    await page.goto(appUrl("index", "en"), { waitUntil: "domcontentloaded" });
    const profile = page.locator(".home-brand-block > .home-profile-link");
    ensure(await profile.isVisible() && await page.locator("#home-menu a").first().isVisible(),
      "Preview links are unavailable without JavaScript.");
    await profile.focus();
    ensure(await profile.evaluate(el => el === document.activeElement), "No-script profile link cannot receive focus.");
  } finally { await context.close(); }
}

async function checkFilmChapterReadability(page) {
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await gotoReady(page, homeUrl(width === 320 ? "de" : "ar", "films"), { waitUntil: "domcontentloaded" });
    await page.locator('[data-film-select="01-tour"]').click();
    const chapters = page.locator("[data-film-chapters] [data-film-chapter]");
    await chapters.first().waitFor({ state: "visible" });
    ensure(await chapters.count() > 1, "Film chapter list is incomplete.");
    for (const chapter of await chapters.all()) {
      const layout = await chapter.evaluate(el => {
        const title = el.querySelector(".film-chapter-copy strong");
        const time = el.querySelector(".film-chapter-copy time");
        const image = el.querySelector("img");
        const box = el.getBoundingClientRect();
        const inside = node => {
          if (!node) return false;
          const r = node.getBoundingClientRect();
          return r.width > 0 && r.height > 0 && r.left >= box.left - 1 && r.right <= box.right + 1
            && r.top >= box.top - 1 && r.bottom <= box.bottom + 1 && node.scrollWidth <= node.clientWidth + 1;
        };
        return { height: box.height, title: inside(title), time: inside(time), image: inside(image),
          titleSize: title ? parseFloat(getComputedStyle(title).fontSize) : 0,
          timeSize: time ? parseFloat(getComputedStyle(time).fontSize) : 0 };
      });
      ensure(layout.height >= 44 && layout.title && layout.time && layout.image
        && layout.titleSize >= 15 && layout.timeSize >= 13, "Film chapter text or control is too small or clipped.");
    }
    await checkNoHorizontalOverflow(page, "Film chapters " + width);
    const target = Number(await chapters.nth(1).getAttribute("data-film-chapter"));
    await chapters.nth(1).click();
    await page.waitForFunction(time => {
      const video = document.querySelector("[data-film-player] > video[data-film-video]");
      return video && Math.abs(video.currentTime - time) < .75 && video.querySelector("track[data-film-track]");
    }, target, { timeout: 15000 });
  }
}

async function focusVisible(page) {
  return page.evaluate(() => {
    const element = document.activeElement;
    if (!element || element === document.body) return false;
    const style = getComputedStyle(element);
    const outline = style.outlineStyle !== "none" && Number.parseFloat(style.outlineWidth) > 0;
    const shadow = style.boxShadow && style.boxShadow !== "none";
    return element.matches(":focus-visible") && Boolean(outline || shadow);
  });
}

async function keyboardNavigateHome(page) {
  const toggle = page.locator(".nav__toggle");
  await toggle.waitFor({ state: "visible" });
  let reachedToggle = false;
  for (let index = 0; index < 24; index += 1) {
    if (await toggle.evaluate((element) => element === document.activeElement)) {
      reachedToggle = true;
      break;
    }
    await page.keyboard.press("Tab");
  }
  ensure(reachedToggle, "Keyboard navigation: Tab did not reach the site menu button.");
  ensure(await focusVisible(page), "Keyboard navigation: the menu button has no visible keyboard focus indicator.");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "true");
  await page.waitForFunction(() => document.querySelector(".nav__links a[href]") === document.activeElement);
  ensure(await focusVisible(page), "Keyboard navigation: opening the menu did not leave visible focus on a link.");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "false");
  ensure(await toggle.evaluate((element) => element === document.activeElement), "Keyboard navigation: Escape did not return focus to the menu button.");
  ensure(await focusVisible(page), "Keyboard navigation: focus is not visible after closing the menu.");
}

async function touchHomeMenu(page) {
  const toggle = page.locator(".nav__toggle");
  await activateTouch(page, toggle);
  await page.waitForFunction(() => document.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "true");
  ensure(await page.locator(".nav.is-open .nav__links").isVisible(), "Touch navigation: the opened menu is not visible.");
  const start = await page.evaluate(() => ({ href: location.href, scrollY: window.scrollY }));
  const destination = new URL(start.href);
  destination.hash = "approach";
  const links = page.locator(".nav__links a[href]");
  const matches = await links.evaluateAll((anchors, expectedHref) =>
    anchors.flatMap((anchor, index) => anchor.href === expectedHref ? [index] : []), destination.href);
  ensure(matches.length === 1, "Touch navigation: expected one same-page Project link preserving the current language.");
  await activateTouch(page, links.nth(matches[0]));
  await page.waitForFunction(({ href, scrollY }) => {
    const menu = document.querySelector(".nav");
    const section = document.getElementById("approach");
    const bounds = section?.getBoundingClientRect();
    return location.href === href && menu?.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "false"
      && !menu.classList.contains("is-open") && !document.body.classList.contains("nav-locked")
      && window.scrollY > scrollY && bounds?.height > 0 && bounds.top < window.innerHeight && bounds.bottom > 0;
  }, { href: destination.href, scrollY: start.scrollY });
  ensure(!await page.locator(".nav__links").isVisible(), "Touch navigation: the menu stayed visible over Project.");
}

async function brokenWords(page, selector) {
  return page.locator(selector).evaluateAll((roots) => {
    const wordPattern = /[\p{L}\p{N}]+(?:['’_-][\p{L}\p{N}]+)*/gu;
    const broken = [];
    for (const root of roots) {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        if (!node.textContent?.trim() || node.parentElement?.closest("script, style, [aria-hidden='true']")) continue;
        const words = [...node.textContent.matchAll(wordPattern)];
        for (const match of words) {
          const range = document.createRange();
          range.setStart(node, match.index);
          range.setEnd(node, match.index + match[0].length);
          const rects = [...range.getClientRects()].filter((rect) => rect.width > 0 && rect.height > 0);
          const lineTops = [...new Set(rects.map((rect) => Math.round(rect.top)))];
          if (lineTops.length > 1) broken.push({ selector: root.className || root.tagName, word: match[0].slice(0, 60), length: match[0].length, lines: lineTops.length });
        }
      }
    }
    return broken.slice(0, 8);
  });
}

async function checkNoBrokenWords(page, selector, label) {
  const broken = await brokenWords(page, selector);
  ensure(broken.length === 0, `${label}: word fragments span multiple lines: ${JSON.stringify(broken)}`);
}

async function checkMobileLocaleLayout(page, language, expectRtl, selector, expectedVisibleText, label) {
  await page.setViewportSize({ width: 320, height: 760 });
  await gotoReady(page, language.startsWith("app:") ? appUrl(language.slice(4), expectRtl ? "ar" : "de") : homeUrl(expectRtl ? "ar" : "de"), { waitUntil: "domcontentloaded" });
  const requested = expectRtl ? "ar" : "de";
  await waitForLocale(page, requested);
  const direction = await page.locator("html").getAttribute("dir");
  ensure(direction === (expectRtl ? "rtl" : "ltr"), `${label}: expected ${requested} page direction, received ${direction || "unset"}.`);
  await checkNoHorizontalOverflow(page, label);
  if (selector.includes(".feature-sidebar")) {
    const toggle = page.locator("[data-mobile-nav-toggle]");
    await activateTouch(page, toggle);
    await page.waitForFunction(() => document.querySelector("[data-mobile-nav-toggle]")?.getAttribute("aria-expanded") === "true");
    ensure(await page.locator("#feature-app-menu").isVisible(), `${label}: preview sidebar menu did not open on touch.`);
    ensure((await page.locator("#feature-app-menu").innerText()).includes(expectedVisibleText), `${label}: expected localized sidebar text was not applied.`);
    await checkNoHorizontalOverflow(page, label);
    await checkNoBrokenWords(page, selector, label);
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.querySelector("[data-mobile-nav-toggle]")?.getAttribute("aria-expanded") === "false");
  } else {
    const toggle = page.locator(".nav__toggle");
    await activateTouch(page, toggle);
    await page.waitForFunction(() => document.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "true");
    ensure((await page.locator(".nav__links").innerText()).includes(expectedVisibleText), `${label}: expected localized navigation text was not applied.`);
    await checkNoHorizontalOverflow(page, label);
    await checkNoBrokenWords(page, selector, label);
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.querySelector(".nav__toggle")?.getAttribute("aria-expanded") === "false");
  }
}

async function checkFeatureInteractions(page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await gotoReady(page, appUrl("teach", "en"), { waitUntil: "domcontentloaded" });
  const start = page.locator("[data-teach-start]");
  await start.waitFor({ state: "visible" });
  await start.click();
  await page.locator('[data-teach-action="Move right"]').click();
  await page.locator('[data-teach-action="Jump"]').click();
  const actions = await page.locator("[data-teach-list] > li:not(.teach-empty)").allTextContents();
  ensure(actions.length === 2 && actions[0].includes("Move right") && actions[1].includes("Jump"), "Teach preview did not retain the two selected sample actions.");

  await gotoReady(page, appUrl("imitate", "en"), { waitUntil: "domcontentloaded" });
  const stage = page.locator("[data-imitate-stage]");
  await stage.waitFor({ state: "visible" });
  const before = await stage.getAttribute("data-step");
  await page.locator("[data-imitate-next]").click();
  await page.waitForFunction((previous) => document.querySelector("[data-imitate-stage]")?.getAttribute("data-step") !== previous, before);
  ensure(await stage.getAttribute("role") === "img", "Imitate preview no longer exposes its illustrative route as a labelled graphic.");
  ensure(await page.locator(".imitate-route--player, .imitate-route--model").count() >= 2, "Imitate preview is missing the two illustrative route paths.");
}

const ROUTE_KEYS = ["ArrowRight", "ArrowDown", "ArrowDown", "ArrowRight", "ArrowRight", "ArrowRight", "ArrowRight", "ArrowUp", "ArrowUp"];
const ROUTE_CELLS = [13, 19, 25, 26, 27, 28, 29, 23, 17];
const ACTION_KEY_BY_CELL = new Map([[6, "ArrowUp"], [13, "ArrowRight"], [18, "ArrowDown"]]);

async function completeRecordedRoute(page, interaction) {
  const activate = async (locator) => {
    if (interaction === "touch") await locator.tap();
    else await locator.click();
  };
  await page.setViewportSize(interaction === "touch" ? { width: 390, height: 844 } : { width: 1180, height: 900 });
  await gotoReady(page, homeUrl("en", "route-demo"), { waitUntil: "domcontentloaded" });
  const grid = page.locator("[data-route-grid]");
  await grid.waitFor({ state: "visible" });
  if (interaction === "keyboard") {
    await page.locator('[data-route-grid] [data-cell="12"]').focus();
    for (const key of ROUTE_KEYS) await page.keyboard.press(key);
  } else {
    for (const cell of ROUTE_CELLS) await page.locator(`[data-route-grid] [data-cell="${cell}"]`).tap();
  }
  await page.waitForFunction(() => /Route complete in 9 moves/i.test(document.querySelector("[data-route-status]")?.textContent || ""));
  ensure(await page.locator('[data-route-grid] [data-cell="17"]').evaluate((cell) => cell.classList.contains("is-player")), "The nine-move route did not finish on its target tile.");
  ensure(await page.locator('[data-route-learning-step="learn"]').getAttribute("aria-current") === "step", "Learning step did not follow route completion.");
  await activate(page.locator("[data-learning-train]"));
  await page.waitForFunction(() => document.querySelector("[data-learning-demo-count]")?.textContent === "9");
  ensure(await page.locator("[data-learning-select]").isVisible(), "Training did not enable test-start selection.");
  await activate(page.locator("[data-learning-select]"));
  if (interaction === "keyboard") await page.keyboard.press("Enter");
  else await page.locator('[data-route-grid] [data-cell="12"]').tap();
  await page.waitForFunction(() => document.querySelector("[data-route-grid]")?.dataset.mode === "testing");
  const suggested = await page.locator("[data-route-grid] .is-predicted").getAttribute("data-cell");
  ensure(suggested !== null, "The selected test start did not expose a suggested move.");
  const correctionCell = [18, 6, 13].find((cell) => String(cell) !== suggested);
  ensure(correctionCell !== undefined, "No different legal neighboring move was available for a correction.");
  if (interaction === "keyboard") {
    await page.locator('[data-route-grid] [data-cell="12"]').focus();
    await page.keyboard.press(ACTION_KEY_BY_CELL.get(correctionCell));
  } else {
    await page.locator(`[data-route-grid] [data-cell="${correctionCell}"]`).tap();
  }
  await page.waitForFunction(() => document.querySelector("[data-learning-correction-count]")?.textContent === "1");
  ensure(await page.locator("[data-route-comparison]").getAttribute("data-result") === "different", "The different legal move was not shown as a correction.");
  ensure((await page.locator("[data-route-original-suggestion]").innerText()).trim() &&
    (await page.locator("[data-route-my-choice]").innerText()).trim(), "Comparison labels are missing.");
  await activate(page.locator("[data-learning-retry]"));
  await page.waitForFunction((expected) => document.querySelector("[data-route-grid] .is-predicted")?.getAttribute("data-cell") === expected, String(correctionCell));
  if (interaction === "keyboard") await page.keyboard.press(ACTION_KEY_BY_CELL.get(correctionCell));
  else await page.locator(`[data-route-grid] [data-cell="${correctionCell}"]`).tap();
  await page.waitForFunction(() => document.querySelector("[data-learning-match-count]")?.textContent === "1");
  ensure(await page.locator("[data-route-comparison]").getAttribute("data-result") === "matched", "Following the saved correction was not counted as a match.");
}

async function boardState(page) {
  return page.evaluate(() => {
    const grid = document.querySelector("[data-route-grid]");
    const position = grid?.querySelector(".is-player, .is-test-position")?.getAttribute("data-cell") ?? null;
    return {
      position,
      routeTiles: grid?.querySelectorAll(".is-path").length ?? 0,
      demos: document.querySelector("[data-learning-demo-count]")?.textContent ?? "",
      corrections: document.querySelector("[data-learning-correction-count]")?.textContent ?? "",
      matches: document.querySelector("[data-learning-match-count]")?.textContent ?? "",
    };
  });
}

function sameBoardState(left, right) {
  return left.position === right.position && left.routeTiles === right.routeTiles && left.demos === right.demos && left.corrections === right.corrections && left.matches === right.matches;
}

async function readDownloadBuffer(download, maximumBytes = 128_000) {
  const stream = await download.createReadStream();
  ensure(stream, "The download did not expose an in-memory stream.");
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    size += chunk.byteLength;
    ensure(size <= maximumBytes, "The exported demo exceeded the 128 KB in-memory test limit.");
    chunks.push(Buffer.from(chunk));
  }
  return Buffer.concat(chunks, size);
}

async function expectDialog(page, trigger, expectedMessage, accept) {
  const dialogResult = page.waitForEvent("dialog", { timeout: 5_000 }).then(async (dialog) => {
    const message = dialog.message();
    if (message !== expectedMessage) {
      await dialog.dismiss();
      return { message, matched: false };
    }
    if (accept) await dialog.accept();
    else await dialog.dismiss();
    return { message, matched: true };
  }).catch(() => null);
  await trigger();
  return dialogResult;
}

async function importBuffer(page, name, buffer) {
  await page.locator("[data-route-import-file]").setInputFiles({ name, mimeType: "application/json", buffer });
}

async function importInvalidWithoutDialog(page, name, buffer, expectedStatus) {
  let dialogMessage = null;
  const handler = async (dialog) => {
    dialogMessage = dialog.message();
    await dialog.dismiss();
  };
  page.on("dialog", handler);
  try {
    await importBuffer(page, name, buffer);
    await page.waitForFunction((expected) => document.querySelector("[data-learning-status]")?.textContent.includes(expected), expectedStatus);
  } finally {
    page.off("dialog", handler);
  }
  ensure(dialogMessage === null, `${name}: an invalid file opened a replacement confirmation.`);
}

async function checkExportReloadImportAndClear(page) {
  const downloadPromise = page.waitForEvent("download", { timeout: DEFAULT_TIMEOUT_MS });
  await page.locator("[data-route-export]").click();
  const download = await downloadPromise;
  ensure(download.suggestedFilename() === "shadowplayer-route-demo.json", "The route export had an unexpected filename.");
  const exportedBytes = await readDownloadBuffer(download);
  const exported = JSON.parse(exportedBytes.toString("utf8"));
  ensure(exported.type === "shadowplayer-route-demo" && exported.schemaVersion === 1, "The downloaded file did not contain the supported route-demo schema.");
  ensure(Array.isArray(exported.route) && exported.route.length === 10 && Array.isArray(exported.examples), "The downloaded file did not retain the completed route and examples.");
  ensure(exported.examples.some((example) => example.kind === "correction") && exported.matches === 1, "The downloaded file did not retain correction and match results.");

  await page.reload({ waitUntil: "domcontentloaded" });
  await waitForBoot(page);
  await page.locator("[data-route-grid]").waitFor({ state: "visible" });
  const blank = await boardState(page);
  ensure(blank.position === "12" && blank.routeTiles === 1 && blank.demos === "0" && blank.corrections === "0" && blank.matches === "0", "Reload did not reopen the route demo in a blank in-memory state.");
  const memoryNote = await page.locator(".route-learning-note").innerText();
  ensure(/page memory/i.test(memoryNote) && /reload|leaving/i.test(memoryNote) && /discard/i.test(memoryNote), "The route demo did not explain that in-memory data may be discarded.");

  await gotoReady(page, appUrl("teach", "en"), { waitUntil: "domcontentloaded" });
  await page.goBack({ waitUntil: "domcontentloaded" });
  await waitForBoot(page);
  await page.locator("[data-route-grid]").waitFor({ state: "visible" });
  const returned = await boardState(page);
  ensure(returned.position === "12" && returned.routeTiles === 1 && returned.demos === "0", "Returning to the reloaded page did not show its blank demo state.");
  ensure(/page memory/i.test(await page.locator(".route-learning-note").innerText()), "The returning page did not show the in-memory data notice.");

  await importBuffer(page, download.suggestedFilename(), exportedBytes);
  await page.waitForFunction(() => /Demo data imported/i.test(document.querySelector("[data-learning-status]")?.textContent || ""));
  const restored = await boardState(page);
  ensure(restored.position === "17" && restored.routeTiles === 10 && restored.demos === "9" && restored.corrections === "1" && restored.matches === "1", "Importing the downloaded JSON did not restore the route and learning results.");

  await importInvalidWithoutDialog(page, "invalid-route-demo.json", Buffer.from("{ invalid json", "utf8"), "JSON file could not be read");
  await importInvalidWithoutDialog(page, "unsupported-route-demo.json", Buffer.from(JSON.stringify({ schemaVersion: 1, type: "unsupported-route-demo" }), "utf8"), "not a supported route demo");
  ensure(sameBoardState(restored, await boardState(page)), "An invalid JSON import changed the existing route or learning results.");

  const replacement = { ...exported, matches: exported.matches + 1 };
  const replacementBytes = Buffer.from(`${JSON.stringify(replacement)}\n`, "utf8");
  const cancelledImport = await expectDialog(page, () => importBuffer(page, "replacement-route-demo.json", replacementBytes), CONFIRM_IMPORT, false);
  ensure(cancelledImport?.matched, "Valid replacement did not show the fixed confirmation message before cancellation.");
  ensure(sameBoardState(restored, await boardState(page)), "Cancelling a valid replacement changed the existing route or learning results.");

  const acceptedImport = await expectDialog(page, () => importBuffer(page, "replacement-route-demo.json", replacementBytes), CONFIRM_IMPORT, true);
  ensure(acceptedImport?.matched, "Accepting a valid replacement did not show the fixed confirmation message.");
  await page.waitForFunction(() => document.querySelector("[data-learning-match-count]")?.textContent === "2");
  const replaced = await boardState(page);
  ensure(replaced.position === "17" && replaced.routeTiles === 10 && replaced.demos === "9" && replaced.corrections === "1" && replaced.matches === "2", "Accepting a valid replacement did not apply its data.");

  const cancelledClear = await expectDialog(page, () => page.locator("[data-route-clear-all]").click(), CONFIRM_CLEAR, false);
  ensure(cancelledClear?.matched, "Clear all did not show the fixed confirmation message before cancellation.");
  ensure(sameBoardState(replaced, await boardState(page)), "Cancelling Clear all changed the current route or learning results.");

  const acceptedClear = await expectDialog(page, () => page.locator("[data-route-clear-all]").click(), CONFIRM_CLEAR, true);
  ensure(acceptedClear?.matched, "Accepting Clear all did not show the fixed confirmation message.");
  await page.waitForFunction(() => document.querySelector("[data-learning-status]")?.textContent === "All demo data cleared from this page.");
  const cleared = await boardState(page);
  ensure(cleared.position === "12" && cleared.routeTiles === 1 && cleared.demos === "0" && cleared.corrections === "0" && cleared.matches === "0", "Accepting Clear all did not clear the route and learning data.");
}

async function boardStorageSnapshot(page) {
  return page.evaluate(async () => {
    const entries = (storage) => Array.from({ length: storage.length }, (_, i) => storage.key(i))
      .filter((key) => key !== null).sort().map((key) => [key, storage.getItem(key)]);
    const databases = typeof window.indexedDB?.databases === "function"
      ? (await window.indexedDB.databases()).map(({ name, version }) => [name, version]).sort() : null;
    const cacheNames = window.caches ? (await window.caches.keys()).sort() : null;
    return JSON.stringify({ local: entries(localStorage), session: entries(sessionStorage),
      databases, cacheNames, cookies: document.cookie });
  });
}

async function checkBoardCloseReopen(context, pageErrors) {
  const url = homeUrl("en", "route-demo");
  let recording;
  let reopened;
  const watchErrors = (page) => {
    page.setDefaultTimeout(DEFAULT_TIMEOUT_MS);
    page.on("pageerror", (error) => pageErrors.push(safeDetail(error)));
  };
  const checkMemoryNotice = async (page) => {
    const note = await page.locator(".route-learning-note").innerText();
    ensure(/page memory only/i.test(note) && /not saved to device storage/i.test(note)
      && /leaving|reloading/i.test(note), "The board did not explain its page-only memory.");
  };
  const checkEmpty = async (page) => {
    const state = await boardState(page);
    ensure(state.position === "12" && state.routeTiles === 1 && state.demos === "0"
      && state.corrections === "0" && state.matches === "0", "A newly opened board retained previous demo data.");
    await checkMemoryNotice(page);
  };
  try {
    recording = await context.newPage();
    watchErrors(recording);
    await recording.goto(url, { waitUntil: "domcontentloaded" });
    await waitForBoot(recording);
    await waitForLocale(recording, "en");
    await recording.locator("[data-route-grid]").waitFor({ state: "visible" });
    await checkEmpty(recording);
    const before = await boardStorageSnapshot(recording);

    await recording.locator('[data-route-grid] [data-cell="12"]').focus();
    for (const key of ROUTE_KEYS) await recording.keyboard.press(key);
    await recording.waitForFunction(() => /Route complete in 9 moves/i.test(document.querySelector("[data-route-status]")?.textContent || ""));
    ensure(await recording.locator('[data-route-grid] [data-cell="17"]').evaluate((cell) => cell.classList.contains("is-player")),
      "The recorded route did not reach the target.");
    await recording.locator("[data-learning-train]").click();
    await recording.waitForFunction(() => document.querySelector("[data-learning-demo-count]")?.textContent === "9");
    const learned = await boardState(recording);
    ensure(learned.position === "17" && learned.routeTiles === 10 && learned.demos === "9",
      "The closing-tab fixture did not contain a recorded and learned route.");
    await checkMemoryNotice(recording);
    ensure(await boardStorageSnapshot(recording) === before, "Recording or learning changed browser storage.");

    await recording.close();
    recording = undefined;
    reopened = await context.newPage();
    watchErrors(reopened);
    await reopened.goto(url, { waitUntil: "domcontentloaded" });
    await waitForBoot(reopened);
    await waitForLocale(reopened, "en");
    await reopened.locator("[data-route-grid]").waitFor({ state: "visible" });
    await checkEmpty(reopened);
    ensure(await boardStorageSnapshot(reopened) === before, "Closing and reopening the board changed browser storage.");
  } finally {
    if (recording && !recording.isClosed()) await recording.close();
    if (reopened && !reopened.isClosed()) await reopened.close();
  }
}
const JOURNEY_KEYS = [
  "Try a nine-move example",
  "The route is a sample. Training and comparisons run here in your browser. Replay follows the recorded moves.",
  "Try the full learning demo",
  "What each feature does",
  "Illustration",
  "Working prototype",
  "Verified in hosted tests",
  "Not verified on real devices",
  "The website previews use simulated actions.",
  "The route board learns from your examples and compares your next move.",
  "Real gameplay and physical input devices still need testing."
];
const JOURNEY_LOCALES = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];

async function journeyText(page, keys) {
  await page.waitForFunction(() => typeof window.shadowPlayerI18n?.t === "function");
  const values = await page.evaluate((items) => items.map((key) => window.shadowPlayerI18n.t(key)), keys);
  ensure(values.every((value) => typeof value === "string" && value.trim()), "Journey copy is missing.");
  return values;
}

async function checkJourneyCopy(page, scope, keys) {
  for (const value of await journeyText(page, keys)) {
    ensure(await scope.getByText(value, { exact: true }).first().isVisible(), "A visible journey explanation is missing.");
  }
}

async function openJourneyLink(page) {
  const [label] = await journeyText(page, [JOURNEY_KEYS[2]]);
  const link = page.getByRole("link", { name: label, exact: true }).first();
  await link.waitFor({ state: "visible" });
  const target = new URL(await link.evaluate((el) => el.href));
  ensure(target.origin === FIXED_ORIGIN && target.pathname === new URL("index.html", FIXED_BASE).pathname
    && target.hash === "#route-demo", "The learning demo link points to the wrong page.");
  await link.click();
  await page.waitForURL((url) => url.origin === FIXED_ORIGIN && url.pathname === target.pathname && url.hash === "#route-demo");
  await waitForBoot(page);
  await page.locator("[data-route-grid]").waitFor({ state: "visible" });
}

async function checkJourneyLinks(page) {
  await page.setViewportSize({ width: 1180, height: 900 });
  const guide = new URL("guide.html", FIXED_BASE);
  guide.searchParams.set("lang", "en");
  guide.hash = "feature-evidence";
  await gotoReady(page, guide.href, { waitUntil: "domcontentloaded" });
  await waitForLocale(page, "en");
  const evidence = page.locator("#feature-evidence");
  await evidence.waitFor({ state: "visible" });
  await checkJourneyCopy(page, evidence, JOURNEY_KEYS.slice(3));
  await openJourneyLink(page);
  for (const screen of ["teach", "imitate"]) {
    await gotoReady(page, appUrl(screen, "en"), { waitUntil: "domcontentloaded" });
    await waitForLocale(page, "en");
    const note = page.locator(".visit-preview-note");
    await note.waitFor({ state: "visible" });
    const explanation = await note.innerText();
    ensure(/Teach/i.test(explanation) && /separate|cannot|does not|doesn't/i.test(explanation),
      "The preview did not explain that its sample is separate from Teach.");
    await openJourneyLink(page);
  }
}

async function checkJourneyLocales(page) {
  const errors = await page.evaluate(async ({ locales, keys, base }) => {
    const checks = await Promise.all(locales.map(async (locale) => {
      const url = new URL("assets/locales/" + locale + ".json", base).href;
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 9000);
      try {
        const response = await fetch(url, { redirect: "error", cache: "no-store", signal: controller.signal });
        if (!response.ok || response.url !== url) return locale;
        const doc = await response.json();
        if (doc.locale !== locale || !doc.messages || keys.some((key) =>
          typeof doc.messages[key] !== "string" || !doc.messages[key].trim() || (locale === "en" && doc.messages[key] !== key))) return locale;
        return null;
      } catch { return locale; }
      finally { clearTimeout(timer); }
    }));
    return checks.filter(Boolean);
  }, { locales: JOURNEY_LOCALES, keys: JOURNEY_KEYS, base: FIXED_BASE });
  ensure(errors.length === 0, "Journey translations are incomplete: " + errors.join(", "));
}

async function checkJourneyExample(page) {
  await page.setViewportSize({ width: 1180, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await gotoReady(page, homeUrl("en", "route-demo"), { waitUntil: "domcontentloaded" });
  await waitForLocale(page, "en");
  const grid = page.locator("[data-route-grid]");
  const example = page.locator("[data-route-example]");
  await grid.waitFor({ state: "visible" });
  await example.waitFor({ state: "visible" });
  await checkJourneyCopy(page, page.locator("#route-demo"), JOURNEY_KEYS.slice(0, 2));
  const empty = await boardState(page);
  ensure(empty.position === "12" && empty.routeTiles === 1 && empty.demos === "0"
    && empty.corrections === "0" && empty.matches === "0" && await example.isEnabled(),
    "The example was activated before an explicit choice.");

  await grid.locator('[data-cell="13"]').click();
  const partial = await boardState(page);
  ensure(partial.position === "13" && partial.routeTiles === 2 && await example.isDisabled(),
    "The example could replace an existing route.");
  await page.locator("[data-route-reset]").click();
  ensure(await example.isEnabled(), "The example did not become available after resetting the route.");
  await example.click();
  const loaded = await boardState(page);
  ensure(loaded.position === "17" && loaded.routeTiles === 10 && loaded.demos === "0"
    && loaded.corrections === "0" && loaded.matches === "0" && await example.isDisabled(),
    "The example did not load exactly one untrained nine-move route.");

  await page.locator("[data-learning-train]").click();
  await page.waitForFunction(() => document.querySelector("[data-learning-demo-count]")?.textContent === "9");
  const progress = page.locator("[data-route-progress]");
  ensure(await progress.getAttribute("max") === "9", "The example has the wrong replay length.");
  await progress.focus();
  await page.keyboard.press("Home");
  const path = [];
  for (let step = 0; step <= ROUTE_CELLS.length; step++) {
    if (step) await page.keyboard.press("ArrowRight");
    path.push(await grid.locator(".is-shadow-position").getAttribute("data-cell"));
  }
  ensure(path.join(",") === [12, ...ROUTE_CELLS].join(","), "The example replay differs from the nine-move route.");
  await page.locator("[data-route-play]").click();
  await page.waitForFunction(() => /Recorded route replay complete/i.test(document.querySelector("[data-route-status]")?.textContent || ""));
  const replayed = await boardState(page);
  ensure(replayed.position === "17" && replayed.routeTiles === 10 && replayed.demos === "9",
    "Replay changed the recorded route or its training.");

  await page.locator("[data-learning-select]").click();
  await grid.locator('[data-cell="12"]').click();
  await page.waitForFunction(() => document.querySelector("[data-route-grid]")?.dataset.mode === "testing");
  ensure(await grid.locator(".is-predicted").getAttribute("data-cell") === "13", "The trained example did not suggest its first move.");
  await grid.locator('[data-cell="18"]').click();
  await page.waitForFunction(() => document.querySelector("[data-learning-correction-count]")?.textContent === "1");
  ensure(await page.locator("[data-route-comparison]").getAttribute("data-result") === "different",
    "The different move was not shown as a correction.");
  await page.locator("[data-learning-retry]").click();
  await page.waitForFunction(() => document.querySelector("[data-route-grid] .is-predicted")?.getAttribute("data-cell") === "18");
  await page.locator("[data-learning-follow]").click();
  await page.waitForFunction(() => document.querySelector("[data-learning-match-count]")?.textContent === "1");
  ensure(await page.locator("[data-route-comparison]").getAttribute("data-result") === "matched",
    "Following the correction did not produce a match.");
  await page.locator("[data-learning-return]").click();
  const returned = await boardState(page);
  ensure(returned.position === "17" && returned.routeTiles === 10 && returned.demos === "9"
    && returned.corrections === "1" && returned.matches === "1", "Testing changed the original recorded route.");
  const cleared = await expectDialog(page, () => page.locator("[data-route-clear-all]").click(), CONFIRM_CLEAR, true);
  ensure(cleared?.matched, "Clearing the example did not request confirmation.");
  await page.waitForFunction(() => document.querySelector("[data-learning-status]")?.textContent === "All demo data cleared from this page.");
  const blank = await boardState(page);
  ensure(blank.position === "12" && blank.routeTiles === 1 && blank.demos === "0" && blank.corrections === "0"
    && blank.matches === "0" && await example.isEnabled(), "Clearing did not restore the empty example state.");
  await example.click();
  const restarted = await boardState(page);
  ensure(restarted.position === "17" && restarted.routeTiles === 10 && restarted.demos === "0",
    "The example could not be restarted after clearing.");
}
function localImageBlockReason(request, url) {
  if (url.origin !== FIXED_ORIGIN) return "foreign or opaque origin";
  if (request.resourceType() !== "image" || request.method() !== "GET") return "unexpected type or method";
  if (url.search || url.hash || request.redirectedFrom()) return "unexpected URL or redirect";

  // A browser object URL embeds its creator origin and a browser-issued UUID.
  const objectPath = url.pathname.slice(FIXED_ORIGIN.length);
  if (!url.pathname.startsWith(FIXED_ORIGIN + "/")
      || !/^\/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(objectPath)) return "unexpected object URL";

  try {
    const frame = request.frame();
    const documentUrl = new URL(frame.url());
    if (!frame.parentFrame() && documentUrl.protocol === "https:" && documentUrl.origin === FIXED_ORIGIN
        && documentUrl.pathname.startsWith(new URL(FIXED_BASE).pathname)) return "";
  } catch { /* An image without a verifiable initiating frame stays blocked. */ }
  return "untrusted document";
}

async function runEngine(name, browserType, launchOptions) {
  let browser;
  try {
    browser = await browserType.launch(launchOptions);
  } catch (error) {
    record(name, "engine-launch", false, safeDetail(error));
    return;
  }

  const context = await browser.newContext({
    acceptDownloads: true,
    hasTouch: name !== "firefox",
    locale: "en-US",
    viewport: { width: 1180, height: 900 },
  });
  const crossOriginRequests = [];
  let localImageRequests = 0;
  const outboundRequests = [];
  const badStatuses = [];
  const pageErrors = [];
  await context.route("**/*", async (route) => {
    const request = route.request();
    let url;
    try { url = new URL(request.url()); }
    catch {
      crossOriginRequests.push("invalid request URL");
      await route.abort("blockedbyclient");
      return;
    }
    if (url.protocol === "blob:") {
      const reason = localImageBlockReason(request, url);
      if (reason) {
        crossOriginRequests.push("blob: blocked (" + reason + ")");
        await route.abort("blockedbyclient");
      } else {
        localImageRequests += 1;
        await route.continue();
      }
      return;
    }
    if (url.origin !== FIXED_ORIGIN || !["http:", "https:"].includes(url.protocol)) {
      crossOriginRequests.push((url.protocol === "http:" || url.protocol === "https:") ? url.origin + url.pathname.slice(0, 120) : url.protocol + " (" + request.resourceType() + ")");
      await route.abort("blockedbyclient");
      return;
    }
    if (!["GET", "HEAD"].includes(request.method().toUpperCase())) {
      outboundRequests.push("non-read-only request blocked");
      await route.abort("blockedbyclient");
      return;
    }
    await route.continue();
  });
  context.on("response", (response) => {
    if (response.status() < 400) return;
    try {
      const url = new URL(response.url());
      if (url.origin === FIXED_ORIGIN) badStatuses.push({ status: response.status(), path: url.pathname.replace(/^\/ShadowPlayer\//, "") });
    } catch { badStatuses.push({ status: response.status(), path: "invalid URL" }); }
  });
  const page = await context.newPage();
  page.setDefaultTimeout(DEFAULT_TIMEOUT_MS);
  page.on("pageerror", (error) => pageErrors.push(safeDetail(error)));

  try {
    await stage(name, "header-layout-1180", async () => {
      await page.setViewportSize({ width: 1180, height: 900 });
      await gotoReady(page, homeUrl("en"), { waitUntil: "domcontentloaded" });
      await page.locator(".nav__bar").waitFor({ state: "visible" });
      for (const width of [1180, 1279, 1280, 1366]) {
        for (const locale of ["en", "de", "ar"]) {
          await page.setViewportSize({ width, height: 900 });
          await gotoReady(page, homeUrl(locale), { waitUntil: "domcontentloaded" });
          await waitForLocale(page, locale);
          await checkNavigationLayout(page);
        }
      }
    });

    await stage(name, "keyboard-focus", async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await gotoReady(page, homeUrl("en"), { waitUntil: "domcontentloaded" });
      await keyboardNavigateHome(page);
    });

    await stage(name, "mobile-touch-navigation", async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      for (const locale of ["en", "de"]) {
        await gotoReady(page, homeUrl(locale), { waitUntil: "domcontentloaded" });
        await waitForLocale(page, locale);
        await touchHomeMenu(page);
        await checkNoHorizontalOverflow(page, "mobile homepage " + locale);
      }
    });

    await stage(name, "long-locale-mobile-layout", async () => {
      await checkMobileLocaleLayout(page, "home", false, ".nav__links, .nav__actions", "Dokumentation", "German mobile navigation");
    });

    await stage(name, "rtl-mobile-layout", async () => {
      await checkMobileLocaleLayout(page, "home", true, ".nav__links, .nav__actions", "الوثائق", "Arabic mobile navigation");
    });

    await stage(name, "preview-sidebar-long-locale", async () => {
      await checkMobileLocaleLayout(page, "app:teach", false, ".feature-sidebar", "Vormachen", "German Teach preview sidebar");
    });

    await stage(name, "preview-sidebar-rtl", async () => {
      await checkMobileLocaleLayout(page, "app:imitate", true, ".feature-sidebar", "قلّد", "Arabic Imitate preview sidebar");
    });

    await stage(name, "preview-home-disclosure-readability", async () => {
      const locales = name === "chromium"
        ? ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]
        : ["en", "de", "pl", "ar"];
      await checkPreviewHomeDisclosure(page, locales);
      if (name === "chromium") await checkPreviewNoScript(browser);
    });

    await stage(name, "optional-preview-navigation", async () => {
      await checkOptionalPreviewNavigation(page);
    });
    await stage(name, "film-chapter-readability", async () => {
      await checkFilmChapterReadability(page);
    });
    await stage(name, "teach-and-imitate-preview", async () => {
      await checkFeatureInteractions(page);
    });

    await stage(name, "board-touch-smoke", async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await gotoReady(page, homeUrl("en", "route-demo"), { waitUntil: "domcontentloaded" });
      await page.locator("[data-route-grid]").waitFor({ state: "visible" });
      await activateTouch(page, page.locator('[data-route-grid] [data-cell="13"]'));
      await page.waitForFunction(() => document.querySelector('[data-route-grid] [data-cell="13"]')?.classList.contains("is-player"));
      await checkNoHorizontalOverflow(page, "mobile route board");
    });

    if (name === "chromium") {
      await stage(name, "all-locales-320px-navigation", async () => {
        await checkLocaleNarrow(page);
      });
      await stage(name, "board-keyboard-learning-flow", async () => {
        await completeRecordedRoute(page, "keyboard");
      });
      await stage(name, "export-reload-import-confirm-clear", async () => {
        await checkExportReloadImportAndClear(page);
      });
      await stage(name, "board-touch-learning-flow", async () => {
        await completeRecordedRoute(page, "touch");
      });
    }
    await stage(name, "journey-evidence-links", async () => {
      await checkJourneyLinks(page);
    });
    if (name === "chromium") {
      await stage(name, "journey-locales", async () => {
        await checkJourneyLocales(page);
      });
    }
    await stage(name, "journey-example", async () => {
      await checkJourneyExample(page);
    });
    await stage(name, "board-close-reopen-memory", async () => {
      await checkBoardCloseReopen(context, pageErrors);
    });
  } finally {
    if (localImageRequests) console.log(name + ": " + localImageRequests + " same-origin in-memory image request(s) verified.");
    record(name, "same-origin-only", crossOriginRequests.length === 0, crossOriginRequests.length ? `${crossOriginRequests.length} non-same-origin request(s) were blocked: ${crossOriginRequests.slice(0, 3).join("; ")}` : "");
    record(name, "read-only-requests", outboundRequests.length === 0, outboundRequests.length ? `${outboundRequests.length} non-read-only request(s) were blocked.` : "");
    record(name, "http-status", badStatuses.length === 0, badStatuses.length ? `${badStatuses.length} same-origin HTTP error(s): ${badStatuses.slice(0, 3).map((item) => `${item.status} ${item.path}`).join(", ")}.` : "");
    record(name, "page-errors", pageErrors.length === 0, pageErrors.length ? `${pageErrors.length} uncaught page error(s): ${pageErrors.slice(0, 2).join("; ")}` : "");
    await context.close();
    await browser.close();
  }
}

async function main() {
  if (process.argv.length !== 2) {
    failFast("Usage: node .github/playwright/check-ux.mjs");
    return;
  }
  if (process.env.GITHUB_ACTIONS !== "true") {
    failFast("This check is restricted to GitHub Actions.");
    return;
  }
  const { chromium, firefox, webkit } = await import("playwright");
  const started = Date.now();
  await runEngine("chromium", chromium, { channel: "chrome", headless: true });
  await runEngine("firefox", firefox, { headless: true });
  await runEngine("webkit", webkit, { headless: true });
  const passed = completedChecks.filter((item) => item.passed).length;
  console.log(`Hosted UX checks: ${passed}/${completedChecks.length} passed in ${Math.round((Date.now() - started) / 1000)}s.`);
  for (const failure of failures) console.error(`[FAIL] ${failure.engine} ${failure.category}: ${failure.detail}`);
  if (failures.length) process.exitCode = 1;
}

await main();

// OpenAI-Codex_Website03UXQA
// Modified by: OpenAI-Codex_UXVerify03_W03
// Modified by: OpenAI-Codex_UXJourney03_W03
// Modified by: OpenAI-Codex_W03

// Modified by: OpenAI-Codex_Optional47

// Modified by: OpenAI-Codex_UXReady02_W03

// Modified by: OpenAI-Codex_UXFix04
// Modified by: OpenAI-Codex_UXFix06_W02
