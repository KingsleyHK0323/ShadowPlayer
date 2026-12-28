const EXPECTED_CASES = Object.freeze([
  ["v1.0.0", "setup"],
  ["v1.0.0", "msi"],
  ["Snapshot-v1.0.1", "setup"],
  ["Snapshot-v1.0.1", "msi"],
]);
const REPOSITORY = "https://github.com/KingsleyHK0323/ShadowPlayer";
const PAGE_SIZE = 50;
const DATA_LIMIT = 8 * 1024 * 1024;
const ACTION_TIMEOUT_MS = 3_000;

export async function openLocalePicker(page) {
  const picker = page.locator("#locale-select");
  await picker.waitFor({ state: "attached", timeout: 8000 });
  if (await picker.count() !== 1) throw new Error("Expected exactly one language selector.");
  if (await picker.isVisible()) return async () => {};

  const toggle = page.locator("[data-mobile-nav-toggle]");
  await toggle.waitFor({ state: "visible", timeout: 6000 });
  if (await toggle.count() !== 1) throw new Error("Expected one mobile navigation toggle.");
  const id = await toggle.getAttribute("aria-controls");
  if (!id || !/^[A-Za-z][A-Za-z0-9_-]*$/.test(id)) throw new Error("Invalid mobile navigation target.");
  const panel = page.locator('[id="' + id + '"]');
  if (await panel.count() !== 1) throw new Error("Mobile navigation target is missing.");
  const opened = await toggle.getAttribute("aria-expanded") !== "true";
  if (opened) await toggle.click({ timeout: 4000 });
  await page.waitForFunction((target) => {
    const button = document.querySelector("[data-mobile-nav-toggle]");
    const menu = document.getElementById(target);
    return button?.getAttribute("aria-expanded") === "true" && menu?.hidden === false;
  }, id, { timeout: 3000 });
  await panel.waitFor({ state: "visible", timeout: 3000 });
  await picker.waitFor({ state: "visible", timeout: 8000 });

  return async () => {
    if (!opened) return;
    await page.keyboard.press("Escape");
    await page.waitForFunction((target) => {
      const button = document.querySelector("[data-mobile-nav-toggle]");
      const menu = document.getElementById(target);
      return button?.getAttribute("aria-expanded") === "false" && menu?.hidden === true
        && document.activeElement === button;
    }, id, { timeout: 3000 });
    await panel.waitFor({ state: "hidden", timeout: 3000 });
  };
}
export async function checkInstalledFiles(page, { engine, viewport } = {}) {
  const runLabel = `${String(engine || "unknown")}/${String(viewport?.name || "unknown")}`;
  const fail = (code) => { throw new Error(`installed-files ${runLabel}: ${code}`); };
  try {
  if (!page || typeof page.evaluate !== "function" || typeof page.waitForFunction !== "function") {
    fail("invalid-page");
  }

  const source = await page.evaluate(async (limit) => {
    const fixedOrigin = "https://kingsleyhk0323.github.io";
    const base = new URL("./", location.href);
    const dataUrl = new URL("data/installed-files.json?v=installed46-1", base);
    const stringsUrl = new URL("assets/installed-files-strings.json?v=installed46-1", base);
    if (location.origin !== fixedOrigin || !location.pathname.endsWith("/ShadowPlayer/installed-files.html") ||
        dataUrl.origin !== fixedOrigin || stringsUrl.origin !== fixedOrigin ||
        !dataUrl.pathname.startsWith(base.pathname) || !stringsUrl.pathname.startsWith(base.pathname)) {
      return { ok: false, code: "unexpected-page" };
    }

    async function readJson(url) {
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 8_000);
      try {
        const response = await fetch(url, {
          credentials: "omit",
          mode: "same-origin",
          redirect: "error",
          cache: "force-cache",
          referrerPolicy: "no-referrer",
          signal: controller.signal,
        });
        if (response.status !== 200 || new URL(response.url).origin !== fixedOrigin) return null;
        const length = Number(response.headers.get("content-length"));
        if (Number.isFinite(length) && length > limit) return null;
        const bytes = await response.arrayBuffer();
        if (bytes.byteLength < 2 || bytes.byteLength > limit) return null;
        return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      } catch {
        return null;
      } finally {
        window.clearTimeout(timer);
      }
    }

    const [inventory, dictionary] = await Promise.all([readJson(dataUrl), readJson(stringsUrl)]);
    if (!inventory || inventory.schemaVersion !== 1 || typeof inventory.modifiedBy !== "string" ||
        !Array.isArray(inventory.builds) || !dictionary || dictionary.version !== 1 ||
        !dictionary.messages || typeof dictionary.messages !== "object") {
      return { ok: false, code: "published-data-unavailable" };
    }
    const english = dictionary.messages.en;
    const requiredStrings = [
      "resultCount", "pageCount", "emptyResults", "kindFile", "kindDirectory", "kindShortcut",
      "hiddenYes", "stageInstalled", "stageFirstRun", "removalRemoved", "removalRetained",
      "removalChanged", "removalUnknown",
    ];
    if (!english || requiredStrings.some((key) => typeof english[key] !== "string" || !english[key].trim())) {
      return { ok: false, code: "published-labels-unavailable" };
    }
    return { ok: true, inventory, english };
  }, DATA_LIMIT);
  if (!source?.ok) fail(source?.code || "published-data-unavailable");

  const exactKeys = (value, expected) => value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).sort().join("\u0000") === expected.slice().sort().join("\u0000");
  if (!exactKeys(source.inventory, ["schemaVersion", "modifiedBy", "builds"]) ||
      source.inventory.modifiedBy !== "OpenAI-Codex_SourceCode02") fail("inventory-schema-mismatch");
  const records = new Map();
  if (source.inventory.builds.length !== EXPECTED_CASES.length) fail("expected-four-installers");
  for (const [tag, kind] of EXPECTED_CASES) {
    const record = source.inventory.builds.find((item) => item?.tag === tag && item?.kind === kind);
    if (!exactKeys(record, ["tag", "kind", "sha256", "runId", "commit", "entries"]) ||
        typeof record.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(record.sha256) ||
        !Number.isSafeInteger(record.runId) || record.runId < 1 ||
        typeof record.commit !== "string" || !/^[a-f0-9]{40}$/.test(record.commit) ||
        !Array.isArray(record.entries) || !record.entries.length || record.entries.length > 25_000) {
      fail("invalid-installer-record");
    }
    const seen = new Set();
    for (const entry of record.entries) {
      if (!exactKeys(entry, ["path", "kind", "hidden", "system", "stage", "afterRemoval"]) ||
          typeof entry.path !== "string" || !entry.path || entry.path.length > 512 || entry.path.includes("/") ||
          typeof entry.hidden !== "boolean" || typeof entry.system !== "boolean" ||
          !["file", "directory", "shortcut"].includes(entry.kind) ||
          !["installed", "firstRun"].includes(entry.stage) ||
          !["removed", "retained", "changed", "unknown"].includes(entry.afterRemoval)) {
        fail("invalid-installer-entry");
      }
      const pathKey = entry.path.toLowerCase();
      if (seen.has(pathKey)) fail("duplicate-installer-path");
      seen.add(pathKey);
    }
    records.set(`${tag}\u0000${kind}`, record);
  }

  const runIds = new Set([...records.values()].map((record) => record.runId));
  const commits = new Set([...records.values()].map((record) => record.commit));
  if (runIds.size !== 1 || commits.size !== 1) fail("installer-evidence-mismatch");
  for (const tag of ["v1.0.0", "Snapshot-v1.0.1"]) {
    const payload = (kind) => records.get(`${tag}\u0000${kind}`).entries
      .filter((entry) => entry.stage === "installed")
      .map((entry) => JSON.stringify([entry.path.toLowerCase(), entry.kind, entry.hidden, entry.system]))
      .sort();
    if (JSON.stringify(payload("setup")) !== JSON.stringify(payload("msi"))) fail("installer-payload-mismatch");
  }

  const ready = await page.waitForFunction(() => {
    const root = document.querySelector("[data-installed-files-root]");
    const build = root?.querySelector("[data-installed-build]");
    const kind = root?.querySelector("[data-installed-kind]");
    const state = root?.querySelector("[data-installed-state]");
    const verification = root?.querySelector("[data-installed-verification]");
    return Boolean(root && build && kind && !build.disabled && !kind.disabled &&
      state?.hidden === true && verification?.hidden === false);
  }, null, { timeout: 12_000 }).then(() => true).catch(() => false);
  if (!ready) fail("page-did-not-load-inventory");

  const english = source.english;
  const root = page.locator("[data-installed-files-root]");
  const buildSelect = root.locator("[data-installed-build]");
  const kindSelect = root.locator("[data-installed-kind]");
  const search = root.locator("[data-installed-search]");
  const hiddenOnly = root.locator("[data-installed-hidden-only]");
  const list = root.locator("[data-installed-list]");
  const empty = root.locator("[data-installed-empty]");
  const pageCount = root.locator("[data-installed-page-count]");
  const resultCount = root.locator("[data-installed-result-count]");
  const pagination = root.locator("[data-installed-pagination]");
  const next = root.locator("[data-installed-next]");
  const previous = root.locator("[data-installed-previous]");

  const format = (template, values) => template.replace(/\{([a-zA-Z][\w]*)\}/g,
    (_match, key) => String(values[key]));
  const assertText = async (locator, expected, code) => {
    const actual = (await locator.textContent())?.trim();
    if (actual !== expected) fail(code);
  };
  const assertSelectedRecord = async (tag, kind, record) => {
    if (await buildSelect.inputValue() !== tag || await kindSelect.inputValue() !== kind) fail("selection-mismatch");
    const version = root.locator("[data-installed-version] a");
    if (await version.textContent() !== tag || await version.getAttribute("href") !== `${REPOSITORY}/releases/tag/${encodeURIComponent(tag)}`) {
      fail("build-tag-mismatch");
    }
    if (await root.locator("[data-installed-run-link]").getAttribute("href") !== `${REPOSITORY}/actions/runs/${record.runId}` ||
        await root.locator("[data-installed-commit-link]").textContent() !== record.commit ||
        await root.locator("[data-installed-commit-link]").getAttribute("href") !== `${REPOSITORY}/commit/${record.commit}`) {
      fail("verification-links-mismatch");
    }
    await assertText(root.locator("[data-installed-sha]"), record.sha256, "installer-hash-mismatch");
  };
  const choose = async (tag, kind) => {
    await buildSelect.selectOption(tag, { timeout: ACTION_TIMEOUT_MS });
    await kindSelect.selectOption(kind, { timeout: ACTION_TIMEOUT_MS });
    await assertSelectedRecord(tag, kind, records.get(`${tag}\u0000${kind}`));
  };
  const currentPaths = async () => list.locator(".installed-entry").evaluateAll((nodes) =>
    nodes.map((node) => node.querySelector(".installed-full-path")?.textContent || ""));
  const assertPage = async (pageNumber, pages) => {
    await assertText(pageCount, format(english.pageCount, { page: pageNumber, pages }), "page-count-mismatch");
  };
  const assertResultCount = async (phase, matching, total) => {
    // The label counts all matches. The list renders only the current page.
    const expectedLabel = format(english.resultCount, { shown: matching, total });
    const expectedRows = Math.min(matching, PAGE_SIZE);
    const actual = await root.evaluate((node) => ({
      label: node.querySelector("[data-installed-result-count]")?.textContent?.trim() || "",
      rows: node.querySelectorAll("[data-installed-list] .installed-entry").length,
      searching: Boolean(node.querySelector("[data-installed-search]")?.value.trim()),
      hiddenOnly: Boolean(node.querySelector("[data-installed-hidden-only]")?.checked),
    }));
    if (actual.label !== expectedLabel || actual.rows !== expectedRows) {
      const tag = await buildSelect.inputValue();
      const kind = await kindSelect.inputValue();
      const build = EXPECTED_CASES.some(([version, installer]) => version === tag && installer === kind)
        ? tag + "/" + kind : "unknown";
      const observedCounts = actual.label.match(/[0-9]{1,6}/g)?.slice(0, 2).join("/") || "unavailable";
      const code = actual.label === expectedLabel ? "rendered-row-count-mismatch" : "result-count-mismatch";
      fail(code + " phase=" + phase + " build=" + build + " pageSize=" + PAGE_SIZE
        + " expectedMatches=" + matching + "/" + total + " observedCounts=" + observedCounts
        + " rows=" + actual.rows + "/" + expectedRows + " searchActive=" + actual.searching
        + " hiddenOnly=" + actual.hiddenOnly);
    }
  };

  const initialRecord = records.get("Snapshot-v1.0.1\u0000setup");
  await assertSelectedRecord("Snapshot-v1.0.1", "setup", initialRecord);
  await assertPage(1, Math.max(1, Math.ceil(initialRecord.entries.length / PAGE_SIZE)));
  await assertResultCount("initial-snapshot", initialRecord.entries.length, initialRecord.entries.length);
  const initialLocale = await page.evaluate(() => ({
    language: document.documentElement.lang,
    direction: document.documentElement.dir,
  }));
  if (initialLocale.language !== "en" || initialLocale.direction !== "ltr") fail("unexpected-initial-locale");

  for (const [tag, kind] of EXPECTED_CASES) {
    const record = records.get(`${tag}\u0000${kind}`);
    await choose(tag, kind);
    if (await search.inputValue() !== "" || await hiddenOnly.isChecked()) fail("controls-not-reset-before-case");

    const expectedPages = Math.max(1, Math.ceil(record.entries.length / PAGE_SIZE));
    await assertPage(1, expectedPages);
    await assertResultCount("initial", record.entries.length, record.entries.length);
    if (expectedPages === 1) {
      if (await pagination.isVisible()) fail("unexpected-pagination");
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(record.entries.map((entry) => entry.path))) {
        fail("entry-paths-mismatch");
      }
    } else {
      if (!(await pagination.isVisible()) || !(await next.isEnabled())) fail("pagination-not-available");
      const firstPage = record.entries.slice(0, PAGE_SIZE).map((entry) => entry.path);
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(firstPage)) fail("first-page-paths-mismatch");
      await next.click({ timeout: ACTION_TIMEOUT_MS });
      await assertPage(2, expectedPages);
      const secondPage = record.entries.slice(PAGE_SIZE, PAGE_SIZE * 2).map((entry) => entry.path);
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(secondPage)) fail("next-page-paths-mismatch");
      await previous.click({ timeout: ACTION_TIMEOUT_MS });
      await assertPage(1, expectedPages);
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(firstPage)) fail("previous-page-paths-mismatch");
      const secondPageEntry = record.entries[PAGE_SIZE];
      await search.fill(secondPageEntry.path, { timeout: ACTION_TIMEOUT_MS });
      const needle = secondPageEntry.path.toLowerCase();
      const matches = record.entries.filter((entry) => entry.path.toLowerCase().includes(needle) ||
        entry.path.split("\\").at(-1).toLowerCase().includes(needle));
      await assertPage(1, Math.max(1, Math.ceil(matches.length / PAGE_SIZE)));
      await assertResultCount("search-after-pagination", matches.length, record.entries.length);
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(matches.slice(0, PAGE_SIZE).map((entry) => entry.path))) {
        fail("search-did-not-reset-page");
      }
      await search.fill("", { timeout: ACTION_TIMEOUT_MS });
    }

    const categorySamples = new Map();
    for (const entry of record.entries) {
      for (const [category, value] of [["kind", entry.kind], ["stage", entry.stage], ["removal", entry.afterRemoval]]) {
        const key = `${category}\u0000${value}`;
        if (!categorySamples.has(key)) categorySamples.set(key, entry);
      }
      if (categorySamples.size === 9) break;
    }
    for (const entry of categorySamples.values()) {
      await search.fill(entry.path, { timeout: ACTION_TIMEOUT_MS });
      const needle = entry.path.toLowerCase();
      const matches = record.entries.filter((item) => item.path.toLowerCase().includes(needle) ||
        item.path.split("\\").at(-1).toLowerCase().includes(needle));
      await assertResultCount("exact-path-search", matches.length, record.entries.length);
      const renderedMatches = matches.slice(0, PAGE_SIZE).map((item) => item.path);
      if (JSON.stringify(await currentPaths()) !== JSON.stringify(renderedMatches)) fail("exact-path-search-mismatch");
      const rowIndex = renderedMatches.indexOf(entry.path);
      if (rowIndex < 0) fail("exact-path-not-visible");
      const row = list.locator(".installed-entry").nth(rowIndex);
      await row.locator("details > summary").click({ timeout: ACTION_TIMEOUT_MS });
      const pathNode = row.locator(".installed-full-path");
      await pathNode.waitFor({ state: "visible", timeout: ACTION_TIMEOUT_MS });
      await assertText(pathNode, entry.path, "full-path-mismatch");
      const kindKey = entry.kind === "file" ? "kindFile" : entry.kind === "directory" ? "kindDirectory" : "kindShortcut";
      const stageKey = entry.stage === "installed" ? "stageInstalled" : "stageFirstRun";
      const removalKey = entry.afterRemoval === "removed" ? "removalRemoved" : entry.afterRemoval === "retained" ? "removalRetained" : entry.afterRemoval === "changed" ? "removalChanged" : "removalUnknown";
      await assertText(row.locator(".installed-entry-head .installed-badge").first(), english[kindKey], "entry-kind-mismatch");
      const metadata = (await row.locator(".installed-entry-meta dd").allTextContents()).map((value) => value.trim());
      if (metadata.length !== 2 || metadata[0] !== english[stageKey] || metadata[1] !== english[removalKey]) {
        fail("entry-observation-mismatch");
      }
    }

    await search.fill("", { timeout: ACTION_TIMEOUT_MS });
    const hiddenEntries = record.entries.filter((entry) => entry.hidden);
    await hiddenOnly.check({ timeout: ACTION_TIMEOUT_MS });
    await assertResultCount("hidden-only", hiddenEntries.length, record.entries.length);
    const visibleHiddenRows = await list.locator(".installed-entry").evaluateAll((nodes) => nodes.map((node) => ({
      path: node.querySelector(".installed-full-path")?.textContent || "",
      hasHiddenBadge: Boolean(node.querySelector(".installed-badge--signal")),
    })));
    const expectedHiddenPaths = hiddenEntries.slice(0, PAGE_SIZE).map((entry) => entry.path);
    if (JSON.stringify(visibleHiddenRows.map((item) => item.path)) !== JSON.stringify(expectedHiddenPaths) ||
        visibleHiddenRows.some((item) => !item.hasHiddenBadge)) fail("hidden-filter-mismatch");
    if (!hiddenEntries.length && !(await empty.isVisible())) fail("empty-filter-state-missing");
    await hiddenOnly.uncheck({ timeout: ACTION_TIMEOUT_MS });

    let noMatch = "__installed-files-no-match__";
    while (record.entries.some((entry) => entry.path.toLowerCase().includes(noMatch.toLowerCase()))) noMatch += "_x";
    await search.fill(noMatch, { timeout: ACTION_TIMEOUT_MS });
    await assertResultCount("no-match", 0, record.entries.length);
    if (await list.locator(".installed-entry").count() !== 0 || !(await empty.isVisible())) fail("empty-search-state-mismatch");
    await search.fill("", { timeout: ACTION_TIMEOUT_MS });
    await assertPage(1, expectedPages);
    await assertResultCount("cleared-search", record.entries.length, record.entries.length);
  }

  if (engine === "Chromium" && viewport?.name === "mobile") {
    await choose("v1.0.0", "setup");
    const closePicker = await openLocalePicker(page);
    try {
      const picker = page.locator("#locale-select");
      await picker.waitFor({ state: "visible", timeout: 8_000 }).catch(() => fail("language-picker-unavailable"));
      if (await picker.locator('option[value="ar"]').count() !== 1) fail("arabic-option-unavailable");
      await picker.selectOption("ar", { timeout: ACTION_TIMEOUT_MS });
      const arabicReady = await page.waitForFunction(() => document.documentElement.lang === "ar" &&
        document.documentElement.dir === "rtl" && new URL(location.href).searchParams.get("lang") === "ar", null,
      { timeout: 10_000 }).then(() => true).catch(() => false);
      if (!arabicReady) fail("rtl-switch-failed");
      await assertSelectedRecord("v1.0.0", "setup", records.get("v1.0.0\u0000setup"));
      const rtlPath = await page.locator("[data-installed-list] .installed-full-path").first().evaluate((node) => ({
        value: node.textContent,
        direction: node.dir,
      }));
      if (rtlPath.direction !== "ltr" || !records.get("v1.0.0\u0000setup").entries.some((entry) => entry.path === rtlPath.value)) {
        fail("rtl-path-direction-mismatch");
      }
      await picker.selectOption("en", { timeout: ACTION_TIMEOUT_MS });
      const englishReady = await page.waitForFunction(() => document.documentElement.lang === "en" &&
        document.documentElement.dir === "ltr" && !new URL(location.href).searchParams.has("lang"), null,
      { timeout: 10_000 }).then(() => true).catch(() => false);
      if (!englishReady) fail("locale-reset-failed");
      await assertSelectedRecord("v1.0.0", "setup", records.get("v1.0.0\u0000setup"));
    } finally {
      await closePicker();
    }
  }

  await search.fill("", { timeout: ACTION_TIMEOUT_MS });
  if (await hiddenOnly.isChecked()) await hiddenOnly.uncheck({ timeout: ACTION_TIMEOUT_MS });
  await choose("Snapshot-v1.0.1", "setup");
  const defaultRecord = records.get("Snapshot-v1.0.1\u0000setup");
  await assertPage(1, Math.max(1, Math.ceil(defaultRecord.entries.length / PAGE_SIZE)));
  await assertResultCount("restored-default", defaultRecord.entries.length, defaultRecord.entries.length);
  if ((await search.inputValue()) !== "" || await hiddenOnly.isChecked() ||
      (await pagination.isVisible()) !== (defaultRecord.entries.length > PAGE_SIZE)) {
    fail("default-controls-not-restored");
  }
  } catch (error) {
    if (error instanceof Error && error.message.startsWith(`installed-files ${runLabel}:`)) throw error;
    fail("interaction-failed");
  }
}

// Modified by: OpenAI-Codex_verify_pages45
// Modified by: OpenAI-Codex_Website01

// Modified by: OpenAI-Codex_UXFix04
// Modified by: OpenAI-Codex_UXFix06_W02
// Modified by: OpenAI-Codex_Dev52
