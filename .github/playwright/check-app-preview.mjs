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
async function exercise(browser, assets, viewport) {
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

    step("Snapshot 1.1.1 consent, keyboard lesson and Escape stop");
    mark("load wrapper");
    await page.goto(viewport.width === 624 ? base : base + "index.html");
    mark("assert wrapper policy");
    const wrapperPolicy = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute("content");
    assert(wrapperPolicy.includes("connect-src 'none'") && wrapperPolicy.includes("form-action 'none'"));
    await version("release");
    await releaseGate();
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
    mark("assert complete static asset set");
    assert.equal(served.size, assets.size);
    mark("assert empty ephemeral storage");
    const state = await context.storageState({ indexedDB: true });
    assert(!state.cookies.length && !state.origins.length);
    passed();
  } finally {
    await context.close();
  }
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
