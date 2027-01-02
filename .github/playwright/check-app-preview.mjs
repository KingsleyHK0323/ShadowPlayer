// OpenAI-Codex_main_catalog
// Same-repository PRs only. These are fictional web examples, never a native app run.
import assert from "node:assert/strict";
import { lstat, readFile, realpath } from "node:fs/promises";
import { extname, resolve } from "node:path";
import { chromium } from "playwright";

const base = "https://shadowplayer.invalid/app-ui/preview/";
const types = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
};
const files = [
  "index.html", "preview.css", "copy.js", "preview.js",
  "release/index.html", "release/release.css", "release/release.js",
  "design/index.html", "design/style.css", "design/sources.css", "design/shell.js",
  "design/player.js", "design/settings.js", "design/data.js", "design/studio.js",
  "design/lessons.js", "design/options.js", "design/safety.js",
];

// Resolve only fixed checkout paths before launch. A request never becomes a filename.
async function loadAssets() {
  const assets = new Map();
  for (const name of files) {
    const path = resolve("app-ui/preview", name);
    const info = await lstat(path);
    assert(info.isFile() && info.size > 0 && info.size <= 1024 * 1024);
    assert.equal(await realpath(path), path);
    const body = await readFile(path);
    if (name.endsWith(".html")) assert(body.toString("utf8").trimStart().startsWith("<!doctype html>"));
    assets.set(base + name, {
      contentType: types[extname(name)],
      body,
      headers: {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Permissions-Policy": "camera=(), microphone=(), display-capture=(), geolocation=(), gamepad=(), usb=(), serial=(), midi=()",
      },
    });
  }
  return assets;
}

let checkpoint = "hosted runner and static inputs";
let operation = "";
async function exercise(browser, assets, viewport, sourcesOnly = false) {
  const size = viewport.width + "x" + viewport.height;
  const context = await browser.newContext({
    viewport, locale: "zh-HK", reducedMotion: "reduce", offline: true,
    acceptDownloads: false, serviceWorkers: "block", permissions: [], bypassCSP: false,
  });
  context.setDefaultTimeout(7000);
  context.setDefaultNavigationTimeout(15000);
  const served = new Set();
  let violation = "";
  const forbid = kind => { violation ||= kind; };
  let sequence = 0;
  const step = name => { checkpoint = size + " / " + name; sequence = 0; operation = ""; };
  const mark = label => { operation = " / " + (++sequence) + " " + label; };
  function passed() {
    if (violation) {
      step(violation);
      throw new Error();
    }
    console.log("Chrome preview passed - " + checkpoint);
  }
  try {
    step("isolated browser context");
    await context.route("**/*", async route => {
      const request = route.request();
      const url = request.url();
      // Chrome may ask for its implicit site icon. Never read a file for this request.
      if (url === "https://shadowplayer.invalid/favicon.ico" && request.method() === "GET" &&
          !request.isNavigationRequest() && ["image", "other"].includes(request.resourceType())) {
        await route.fulfill({ status: 204 });
        return;
      }
      const asset = assets.get(url === base ? base + "index.html" : url);
      if (!asset || request.method() !== "GET" || request.redirectedFrom()) {
        forbid("unexpected request");
        await route.abort("blockedbyclient");
        return;
      }
      await route.fulfill(asset);
      served.add(asset);
    });
    await context.routeWebSocket("**/*", async socket => {
      forbid("unexpected socket");
      await socket.close();
    });
    const page = await context.newPage();
    context.on("page", popup => {
      forbid("unexpected new page");
      void popup.close().catch(() => {});
    });
    page.on("console", message => { if (message.type() === "error") forbid("browser console error"); });
    page.on("pageerror", () => forbid("uncaught page error"));
    page.on("filechooser", () => forbid("unexpected file chooser"));
    page.on("download", download => {
      forbid("unexpected download");
      void download.cancel().catch(() => {});
    });

    const host = page.locator('#frame-host[aria-hidden="false"]:not([inert]) iframe[sandbox="allow-scripts"]');
    const app = page.frameLocator("#frame-host iframe");
    const at = selector => app.locator(selector);
    const visible = selector => {
      mark("wait for visible control");
      return at(selector).waitFor({ state: "visible" });
    };
    const enter = async selector => {
      await visible(selector + ":enabled");
      mark("press Enter");
      await at(selector).press("Enter");
    };
    const textIs = async (selector, value) => {
      mark("assert label");
      assert.equal((await at(selector).textContent()).trim(), value);
    };
    const stop = "#stopButton";
    const shortcut = '[data-pref-value="shortcutEmergency"]';
    async function onScreen(selector) {
      mark("assert viewport bounds");
      const box = await at(selector).boundingBox();
      assert(box && box.width > 0 && box.height > 0);
      assert(box.x >= 0 && box.y >= 0 && box.x + box.width <= viewport.width && box.y + box.height <= viewport.height);
    }
    async function version(mode, key) {
      const tab = "#tab-" + mode;
      if (key) {
        mark("switch tab by keyboard");
        await page.locator('[role="tab"][aria-selected="true"]').press(key);
        mark("wait for tab focus");
        await page.locator(tab + ":focus").waitFor();
      }
      mark("wait for active tab and sandbox");
      await page.locator(tab + '[aria-selected="true"][tabindex="0"]').waitFor();
      await host.waitFor();
      mark("assert frame identity");
      assert.equal(await host.getAttribute("src"), "./" + mode + "/index.html");
      assert.equal(await page.locator("iframe").count(), 1);
      mark("scroll frame into view");
      await host.scrollIntoViewIfNeeded();
      await visible(mode === "release" ? "#accept" : "#mainNav");
      mark("assert frame metadata");
      assert.equal(await at('meta[name="robots"]').getAttribute("content"), "noindex");
      const policy = await at('meta[http-equiv="Content-Security-Policy"]').getAttribute("content");
      assert(policy.includes("connect-src 'none'") && policy.includes("form-action 'none'"));
    }
    async function navigate(route) {
      const nav = ["settings", "ai"].includes(route) ? "#toolNav" : "#mainNav";
      const target = nav + ' [data-go="' + route + '"]';
      await enter(target);
      await visible(target + '[aria-current="page"]');
      await visible("#content:focus");
    }
    async function group(name) {
      if (viewport.width === 624) {
        await visible("[data-pref-group]");
        await at("[data-pref-group]").selectOption(name);
      } else {
        await enter('[data-pref-action="group"][data-pref-key="' + name + '"]');
      }
      await textIs(".set3-main > h2", name);
    }

    async function releaseGate() {
      await textIs(".version", "Snapshot 1.1.1");
      assert(!await at("#accept").isChecked());
      assert(!await at("#remember").isChecked());
      await visible('[data-action="continue"]:disabled');
      await visible("#stop:disabled");
    }
    async function releaseLesson() {
      await at("#accept").press("Space");
      await enter('[data-action="continue"]');
      await enter('#nav [data-action="go-2"]');
      await visible('#nav [data-action="go-2"][aria-current="page"]');
      await app.getByText("樣本 0 / 至少 12 筆", { exact: true }).waitFor();
      await enter('[data-action="teach"]');
      await enter('[data-action="left"]');
      await enter('[data-action="right"]');
      await app.getByText("樣本 2 / 至少 12 筆", { exact: true }).waitFor();
      await visible("#stop:enabled");
      await page.keyboard.press("Escape");
      await visible("#stop:disabled");
      await visible('[data-action="teach"]:enabled');
      await textIs("#status", "已停止或取消示例操作。");
    }
    async function designHome() {
      await visible('#mainNav [data-go="home"][aria-current="page"]');
      await textIs("#gameStatus", "暮嶺遠征 · 34 / 50");
      await textIs("#phaseStatus", "示範待續");
      await visible('#stopButton[data-sp="emergency"]:enabled');
      assert.equal(await at("#dialog[open]").count(), 0);
    }

    async function verifyIsolation() {
      mark("assert complete static asset set");
      assert.equal(served.size, assets.size);
      mark("assert empty ephemeral storage");
      const state = await context.storageState({ indexedDB: true });
      assert(!state.cookies.length && !state.origins.length);
    }
    step(sourcesOnly ? "W079 universal sources from a clean release gate" :
      "Snapshot 1.1.1 consent, keyboard lesson and Escape stop");
    mark("load wrapper");
    await page.goto(viewport.width === 624 ? base : base + "index.html");
    mark("assert wrapper policy");
    const wrapperPolicy = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute("content");
    assert(wrapperPolicy.includes("connect-src 'none'") && wrapperPolicy.includes("form-action 'none'"));
    await version("release");
    await releaseGate();
    if (sourcesOnly) {
      await version("design", "End");
      await designHome();
      await checkGameSources({ app, at, enter, visible, textIs, navigate, mark, step, passed, page, host, onScreen });
      await version("release", "Home");
      await releaseGate();
      await verifyIsolation();
      passed();
      return;
    }
    await enter('[data-action="cancel-notice"]');
    await enter('[data-action="notice"]');
    await releaseGate();
    await at("#remember").check();
    await releaseLesson();
    passed();

    step("End opens V3.3, read-only view can close and reopen");
    await version("design", "End");
    await designHome();
    await navigate("learn");
    await enter('[data-sp="player-observe"]');
    const observe = 'form[data-player-form="observe"]';
    await at(observe + ' input[name="scope"]').check();
    await enter(observe + " [data-preview-confirm]");
    await visible('#mainNav [data-go="monitor"][aria-current="page"]');
    const preview = '[data-studio="preview"]';
    const pause = '[data-studio="previewPause"]';
    await textIs(preview, "顯示預覽");
    await enter(preview);
    await enter(pause);
    await visible(".st3-vision");
    await textIs(pause, "暫停預覽");
    await enter(preview);
    assert.equal(await at(".st3-vision").count(), 0);
    await enter(preview);
    await visible(".st3-vision");
    await visible('[data-studio="layer"][data-studio-key="鍵盤"]:disabled');
    passed();

    step("visible global stop and manual release never resume the monitor");
    await onScreen(stop);
    await at(stop).click();
    await visible('#stopButton[data-sp="unlock"]');
    await textIs("#phaseStatus", "緊急停止");
    await visible(preview + ":disabled");
    await onScreen(stop);
    await at(stop).click();
    await textIs("#phaseStatus", "已停止");
    await visible(preview + ":disabled");
    await visible(pause + ":disabled");
    assert.equal(await at(".st3-vision").count(), 0);
    await navigate("learn");
    await textIs(".gs-source-summary strong", "遊戲來源 · 待確認");
    await app.getByText("擷取範圍 · 待確認", { exact: true }).waitFor();
    await app.getByText("控制 · 尚未授權", { exact: true }).waitFor();
    await visible('[data-sp="player-observe"]:disabled');
    passed();

    step("custom Alt+Shift+T stops while locked, ESC and unrelated keys cannot unlock");
    await navigate("settings");
    await group("快捷鍵");
    assert.equal(await at(shortcut).inputValue(), "未設定");
    await at(shortcut).selectOption("Alt+Shift+T");
    assert.equal(await at(shortcut).inputValue(), "Alt+Shift+T");
    await enter('[data-safety="open-settings"]');
    await enter('[data-safety="lock-confirm"]');
    await enter('[data-safety="lock"]');
    const locked = '#dialog[open] [data-safety="unlock"]';
    await visible(locked + ":focus");
    await textIs("#dialogTitle", "App 已鎖定");
    await onScreen('.dialog-safety [data-sp="emergency"]');
    await page.keyboard.press("Escape");
    await page.keyboard.press("Alt+Shift+KeyE");
    await visible(locked + ":focus");
    await visible('#stopButton[data-sp="emergency"]');
    await page.keyboard.press("Alt+Shift+KeyT");
    await visible('#stopButton[data-sp="unlock"]');
    await visible(locked);
    await textIs("#dialogTitle", "App 已鎖定");
    await enter(locked);
    await visible('#stopButton[data-sp="unlock"]');
    await textIs("#phaseStatus", "緊急停止");
    passed();

    step("model acquisition and evaluation stay disabled until manual release");
    await navigate("ai");
    for (const stopped of [true, false]) {
      await enter('[data-safety="open-ai"]');
      await enter('[data-safety="ai-page-0"]');
      await at("#dialogBody").getByText("示例套件 · 未取得", { exact: true }).waitFor();
      for (const action of ["model-acquire", "model-eval"]) {
        await visible('[data-safety="' + action + '"]' + (stopped ? ":disabled" : ":enabled"));
      }
      await enter('#dialog .dialog-header [data-sp="close"]');
      if (stopped) await enter('#stopButton[data-sp="unlock"]');
      await textIs("#phaseStatus", "已停止");
    }
    passed();

    step("emergency blocks local inference until a new manual request");
    await navigate("ai");
    const run = '[data-studio="aiRun"]';
    const result = app.getByText("已完成 本機 模擬推理。結果僅供預覽，未操作遊戲。", { exact: true });
    await enter('[data-studio="aiChoice"][data-studio-key="本機"]');
    await enter('[data-studio="aiToggle"]');
    await visible(run + ":enabled");
    await onScreen(stop);
    await at(stop).click();
    await visible(run + ":disabled");
    await visible('#stopButton[data-sp="unlock"]');
    mark("wait for paused inference preference");
    await app.getByText("選項 · 本機 · 已啟用偏好 · 急停中，推理已暫停", { exact: true }).waitFor();
    await at(stop).click();
    await visible(run + ":enabled");
    await textIs("#phaseStatus", "已停止");
    mark("assert no inferred result on release");
    assert.equal(await result.count(), 0);
    await enter(run);
    mark("wait for manually requested inference");
    await result.waitFor();
    passed();

    step("resetting the second game's sync rule preserves the first game's denial");
    const policy = async denied => {
      const expected = denied ? "拒絕；有效限制 · 禁止" : "每次詢問／繼承；有效限制 · 每次詢問";
      await app.getByText("此範圍 · " + expected, { exact: true }).waitFor();
    };
    async function syncPolicy() {
      await navigate("settings");
      await group("私隱與安全");
      await at('[data-policy="action"]').selectOption("sync");
      await at('[data-policy="scope"]').selectOption("game");
    }
    async function switchGame(index) {
      await navigate("library");
      if (index === 0) await enter('[data-sp="player-back"]');
      await enter('[data-sp="player-detail-' + index + '"]');
      await enter('[data-sp="player-select-' + index + '"]');
      await enter('[data-sp="player-source-confirm"]');
      await textIs("#gameStatus", index === 1 ? "星港航線 · 0 / 50" : "暮嶺遠征 · 34 / 50");
    }
    await syncPolicy();
    await policy(false);
    await enter('[data-pref-action="policyDeny"]');
    await policy(true);
    await switchGame(1);
    await syncPolicy();
    await policy(false);
    await enter('[data-pref-action="policyDeny"]');
    await policy(true);
    await enter('[data-pref-action="policyReset"]');
    await policy(false);
    await switchGame(0);
    await syncPolicy();
    await policy(true);
    passed();

    step("Home, arrows and re-entry discard consent, samples, shortcuts and rules");
    await version("release", "Home");
    await releaseGate();
    await releaseLesson();
    await version("design", "ArrowRight");
    await designHome();
    await navigate("settings");
    await group("快捷鍵");
    assert.equal(await at(shortcut).inputValue(), "未設定");
    await syncPolicy();
    await policy(false);
    await version("release", "ArrowLeft");
    await releaseGate();
    passed();

    step("only the 18 fixed assets were served, no cookies or persistent origin data");
    await verifyIsolation();
    passed();
  } finally {
    await context.close();
  }
}

// Use only the rendered fictional picker. Neither example links nor target IDs are navigated.
async function checkGameSources({ app, at, enter, visible, textIs, navigate, mark, step, passed, page, host, onScreen }) {
  const field = name => at('#dialogBody [data-gs-field="' + name + '"]');
  const chooseSource = '.gs-source-summary [data-sp="player-add"]';
  const use = '#dialogBody [data-sp^="player-source-use-"]';
  const confirm = '#dialogBody [data-sp="player-source-confirm"]';
  const rows = at("#dialogBody .gs-source-row");
  const kinds = ["installed", "window", "link", "custom"];
  const firstGame = "暮嶺遠征 · 34 / 50";
  const secondGame = "星港航線 · 0 / 50";
  const summary = "#dialogBody .gs-summary";
  const label = value => app.getByText(value, { exact: true }).waitFor();
  async function fit() {
    mark("assert whole-page widths and frame bounds");
    const fits = node => node.scrollWidth <= node.clientWidth;
    assert(await page.locator("html").evaluate(fits));
    assert(await at("html").evaluate(fits));
    assert(await at("#app").evaluate(fits));
    await host.scrollIntoViewIfNeeded();
  }
  async function close() {
    await enter('#dialog .dialog-header [data-sp="close"]');
    await at("#dialog[open]").waitFor({ state: "hidden" });
  }
  async function libraryReturned(path) {
    mark(path + " / compatibility dialog stayed closed");
    assert.equal(await at("#dialog[open]").count(), 0);
    mark(path + " / detail returned to the four-game catalog");
    assert(await at('#mainNav [data-go="library"][aria-current="page"]').isVisible());
    assert.equal(await at("#content .player-detail").count(), 0);
    assert.equal(await at("#content .player-catalog .player-game").count(), 4);
    mark(path + " / add game is available");
    assert(await at('#content [data-sp="player-add"]:enabled').isVisible());
  }
  async function compatibilityFocus() {
    mark("W079 reopen compatibility from the unlisted game");
    await at('#content [data-sp="player-detail-3"]').press("Enter");
    await at('#content [data-sp="player-compat-3"]').press("Enter");
    assert(await at("#dialog[open] .player-compat-table").isVisible());
    await textIs("#dialogTitle", "遊戲相容性表");
    mark("W079 observe native focus and close in the design frame");
    const frame = await (await host.elementHandle()).contentFrame();
    assert(frame);
    await at('#dialog .dialog-header [data-sp="close"]').focus();
    const trace = await frame.evaluateHandle(() => {
      const dialog = document.querySelector("#dialog[open]");
      const launcher = document.querySelector('#content [data-sp="player-compat-3"]');
      const back = document.querySelector('#content [data-sp="player-back"]');
      const state = { returned: false, moved: false, before: false, after: false, closed: false };
      const listeners = new AbortController();
      const signal = listeners.signal;
      // Resolve on the native event. The deadline only fails a missing event.
      const done = new Promise(resolve => {
        signal.addEventListener("abort", () => resolve(state), { once: true });
      });
      const deadline = setTimeout(() => listeners.abort(), 7000);
      let closing = false;
      // Record only native focus transitions, before moving to the next control.
      document.addEventListener("focusin", event => {
        if (!event.isTrusted || dialog.open) return;
        if (!state.moved && event.target === launcher) state.returned = true;
        if (event.target === back) state.moved = true;
      }, { capture: true, signal });
      // The real Enter click closes the dialog synchronously. Take the next focus
      // in the same event turn, before Chrome dispatches the queued close event.
      window.addEventListener("click", event => {
        if (event.isTrusted && !dialog.open && event.target.closest('#dialog [data-sp="close"]')) {
          closing = true;
          back.focus({ preventScroll: true });
        }
      }, { once: true, signal });
      // A queued close from the immediate Back check can arrive while this
      // table is open. It must not consume either observer for the new close.
      dialog.addEventListener("close", event => {
        if (!closing || dialog.open) return;
        state.before = event.isTrusted && document.activeElement === back;
      }, { capture: true, signal });
      // Registered after the shell's own non-capturing listener.
      dialog.addEventListener("close", event => {
        if (!closing || dialog.open) return;
        state.after = event.isTrusted && document.activeElement === back;
        state.closed = true;
        clearTimeout(deadline);
        listeners.abort();
      }, { signal });
      return { done };
    });
    try {
      mark("W079 wait for the native close event after Enter");
      await page.keyboard.press("Enter");
      const result = await trace.evaluate(observer => observer.done);
      assert(result.closed);
      mark("W079 browser restored the compatibility trigger");
      assert(result.returned);
      mark("W079 Back received focus before the close handler");
      assert(result.moved && result.before);
      mark("W079 delayed close preserved Back focus");
      assert(result.after);
      assert.equal(await at('#content [data-sp="player-back"]:focus').count(), 1);
      // Locator.press would restore focus and conceal a regression here.
      mark("W079 activate the currently focused Back button");
      await page.keyboard.press("Enter");
      await libraryReturned("W079 focused Back");
    } finally {
      await trace.dispose();
    }
  }
  async function tab(kind) {
    const target = '#dialogBody [data-sp="player-source-kind-' + kind + '"]';
    await enter(target);
    await visible(target + '[aria-pressed="true"]');
    await visible('#dialogBody [data-gs-field="index"]');
  }
  async function pick(kind, index) {
    await enter('#content [data-sp="player-add"]');
    await textIs("#dialogTitle", "新增遊戲來源");
    await tab(kind);
    mark("choose fictional fixture");
    await field("index").selectOption(index);
    assert.equal(await field("index").inputValue(), index);
  }
  async function identity(game, locator) {
    await textIs(summary + " strong", game);
    await textIs(summary + " code", locator);
    assert.equal(await at("#dialogBody a[href]").count(), 0);
  }
  async function save(game, locator, duplicate = false) {
    await textIs("#gsPreview code", locator);
    await enter('form[data-player-form="source"] [data-preview-confirm]');
    await textIs("#dialogTitle", duplicate ? "來源已存在" : "來源已加入");
    await identity(game, locator);
    await label("擷取未測試 · 學習未測試 · 控制未測試");
  }
  async function select(game, locator) {
    await enter(use);
    await textIs("#dialogTitle", "重新確認遊戲目標");
    await identity(game, locator);
    await enter(confirm);
    await at("#dialog[open]").waitFor({ state: "hidden" });
  }
  async function noScope(confirmed) {
    await textIs(".gs-source-summary strong", confirmed ? "遊戲來源 · 已確認" : "遊戲來源 · 待確認");
    await label("擷取範圍 · 待確認");
    await label("控制 · 尚未授權");
    await visible('[data-sp="player-observe"]' + (confirmed ? ":enabled" : ":disabled"));
  }

  step("W079 cancel all four paths, add an unlisted game and a custom region, W081 three untested capabilities");
  await navigate("library");
  await fit();
  await onScreen("#stopButton");
  for (const kind of kinds) {
    await pick(kind, "0");
    await fit();
    await onScreen('.dialog-safety [data-sp="emergency"]');
    await close();
    assert.equal(await at(".player-catalog .player-game").count(), 3);
    await textIs("#gameStatus", firstGame);
  }
  await pick("installed", "2");
  assert.equal(await field("existing").inputValue(), "");
  await save("未收錄遊戲", "本機項目 C");
  await close();
  assert.equal(await at(".player-catalog .player-game").count(), 4);
  await enter('[data-sp="player-detail-3"]');
  await textIs(".player-detail h1", "未收錄遊戲");
  await label("未知平台 · 相容性未驗證");
  await enter('[data-sp="player-compat-3"]');
  await textIs("#dialogTitle", "遊戲相容性表");
  await fit();
  const table = at("#dialogBody .player-compat-table");
  assert.deepEqual(await table.locator("thead th").allTextContents(), ["來源", "擷取", "學習", "控制"]);
  assert.match(await table.locator("tbody th").textContent(), /未知平台.*本機項目 C/);
  assert.deepEqual(await table.locator("tbody td").allTextContents(), ["未測試", "未測試", "未測試"]);
  await close();
  await enter('[data-sp="player-back"]');
  await libraryReturned("W079 immediate Back");
  await compatibilityFocus();
  await pick("custom", "0");
  await field("range").selectOption("region");
  await field("region").fill("範圍甲");
  await save("琉光庭園", "自訂區域 R1");
  await label("區域 · 範圍甲");
  await close();
  await textIs("#gameStatus", firstGame);
  passed();

  step("W080 two inert links share one game, W1 changes games and revokes the previous scope");
  const links = ["https://play.example.invalid/dusk", "demo-game://dusk/start"];
  for (const [index, locator] of links.entries()) {
    await pick("link", String(index));
    await save("暮嶺遠征", locator);
    await select("暮嶺遠征", locator);
    await textIs("#gameStatus", firstGame);
  }
  await enter('[data-sp="player-detail-0"]');
  await enter('[data-sp="player-source-manage-0"]');
  assert.deepEqual(await rows.locator(".gs-summary code").allTextContents(), ["示例項目 暮嶺遠征", ...links]);
  assert.equal(await rows.filter({ hasText: links[1] }).locator(".gs-status").textContent(), "目前來源");
  await close();
  await enter('[data-sp="player-back"]');
  await pick("window", "0");
  await save("暮嶺遠征", "W1");
  await select("暮嶺遠征", "W1");
  await navigate("learn");
  await enter('[data-sp="player-scope"]');
  await identity("暮嶺遠征", "W1");
  await at('form[data-player-form="scope"] input[value="遊戲畫面"]').press("Space");
  await enter('form[data-player-form="scope"] [data-preview-confirm]');
  await label("擷取範圍 · 遊戲畫面");
  await navigate("library");
  await enter('[data-sp="player-detail-1"]');
  const manage = '[data-sp="player-source-manage-1"]';
  async function secondPicker() {
    await enter(manage);
    await textIs("#dialogTitle", "管理來源 · 星港航線");
    await enter('#dialogBody [data-sp="player-add"][data-source-game="game-2"]');
    assert.equal(await field("index").inputValue(), "1");
    assert.equal(await field("existing").inputValue(), "game-2");
  }
  await secondPicker();
  for (const kind of ["link", "custom", "installed", "window"]) {
    await tab(kind);
    assert.equal(await field("existing").inputValue(), "game-2");
    assert.equal(await field("game").inputValue(), "星港航線");
  }
  assert.equal(await field("index").inputValue(), "1");
  await field("index").selectOption("0");
  assert.equal(await field("existing").inputValue(), "game-2");
  await save("星港航線", "W1");
  await textIs("#gameStatus", firstGame);
  await enter(use);
  await identity("星港航線", "W1");
  await close();
  await enter(manage);
  const w1 = rows.filter({ hasText: "W1" });
  assert.equal(await w1.locator(".gs-status").textContent(), "待確認");
  await w1.locator('[data-sp^="player-source-use-"]').press("Enter");
  await enter(confirm);
  await textIs("#gameStatus", secondGame);
  await navigate("learn");
  await noScope(true);
  passed();

  step("W080 keep W1 on distinct platforms, deduplicate exact repeats, revoke the nested W2 target");
  await navigate("library");
  for (const duplicate of [false, true]) {
    await secondPicker();
    await tab("window");
    await field("platform").fill("示例平台乙");
    await save("星港航線", "W1", duplicate);
    await label("運行中視窗 · 示例平台乙");
    await close();
  }
  await enter(manage);
  assert.equal(await rows.count(), 3);
  assert.deepEqual(await w1.locator(".gs-summary code").allTextContents(), ["W1", "W1"]);
  assert.equal(await w1.filter({ hasText: "示例模擬器" }).locator(".gs-status").textContent(), "目前來源");
  assert.equal(await w1.filter({ hasText: "示例平台乙" }).count(), 1);
  await close();
  await enter('[data-sp="player-back"]');
  await pick("window", "2");
  await save("琉光庭園", "W2");
  await label("巢狀層級 · 瀏覽器／遊戲頁面");
  await select("琉光庭園", "W2");
  await navigate("learn");
  await noScope(true);
  await enter('[data-sp="player-observe"]');
  await identity("琉光庭園", "W2");
  await at('form[data-player-form="observe"] input[name="scope"]').press("Space");
  await enter('form[data-player-form="observe"] [data-preview-confirm]');
  await enter('[data-studio="preview"]');
  await enter('[data-studio="previewPause"]');
  await visible(".st3-vision");
  await enter('[data-safety="open-monitor"]');
  await enter('[data-safety="monitor-page-1"]');
  await enter('[data-safety="event-target"]');
  await label("已模擬目標變更；請重新確認目標及權限，不會自動恢復");
  await close();
  await visible('[data-studio="preview"]:disabled');
  assert.equal(await at(".st3-vision").count(), 0);
  await navigate("library");
  await enter('[data-sp="player-detail-2"]');
  await enter('[data-sp="player-source-manage-2"]');
  assert.equal(await rows.filter({ hasText: "W2" }).locator(".gs-status").textContent(), "待確認");
  await close();
  await navigate("learn");
  await noScope(false);
  await enter('.gs-source-summary [data-sp="player-source-reconfirm"]');
  await identity("琉光庭園", "W2");
  await enter(confirm);
  await noScope(true);
  passed();

  step("W081 unidentified target stops access, emergency stays reachable and release stays isolated");
  await enter(chooseSource);
  await enter('[data-sp="player-source-unknown"]');
  await textIs("#dialogTitle", "無法辨識目標");
  await label("擷取及控制已停止");
  await close();
  await noScope(false);
  await enter(chooseSource);
  await fit();
  const emergency = '.dialog-safety [data-sp="emergency"]';
  await onScreen(emergency);
  await at(emergency).click();
  await visible('#stopButton[data-sp="unlock"]');
  await onScreen("#stopButton");
  await at("#stopButton").click();
  await textIs("#phaseStatus", "已停止");
  await noScope(false);
}

async function main() {
  assert.equal(process.env.GITHUB_ACTIONS, "true");
  assert.equal(process.env.RUNNER_ENVIRONMENT, "github-hosted");
  assert.equal(process.env.GITHUB_EVENT_NAME, "pull_request");
  assert.equal(process.env.GITHUB_REPOSITORY, "KingsleyHK0323/ShadowPlayer");
  assert.equal(process.env.PREVIEW_PR_REPO, process.env.GITHUB_REPOSITORY);
  assert.match(process.env.GITHUB_SHA, /^[0-9a-f]{40}$/);
  assert.match(process.env.PREVIEW_PR_HEAD, /^[0-9a-f]{40}$/);
  console.log("Chrome preview PR head " + process.env.PREVIEW_PR_HEAD + " / checkout " + process.env.GITHUB_SHA);
  const assets = await loadAssets();
  checkpoint = "hosted Chrome launch";
  const browser = await chromium.launch({
    channel: "chrome", headless: true, chromiumSandbox: true, timeout: 20000,
    args: ["--disable-background-networking", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND"],
  });
  try {
    for (const viewport of [{ width: 624, height: 320 }, { width: 1440, height: 1200 }]) {
      await exercise(browser, assets, viewport);
    }
    for (const viewport of [{ width: 320, height: 800 }, { width: 768, height: 1024 }, { width: 1440, height: 1200 }]) {
      await exercise(browser, assets, viewport, true);
    }
  } finally {
    await browser.close();
  }
}

// Never print browser messages, stack traces, page strings or filesystem paths.
main().catch(error => {
  const kind = error?.code === "ERR_ASSERTION" ? "assertion" : error?.name === "TimeoutError" ? "timeout" : "error";
  const lines = [...String(error?.stack || "").matchAll(/check-app-preview\.mjs:(\d{1,5}):\d+/g)]
    .slice(0, 3).map(match => match[1]).join("/");
  console.error("Chrome preview failed - " + checkpoint + operation + " / " + kind + (lines ? " / lines " + lines : ""));
  process.exitCode = 1;
});
