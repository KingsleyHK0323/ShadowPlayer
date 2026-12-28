import { syncLocalizedSeo } from "./seo-meta.mjs?v=20261215-qa-1";
const REPOSITORY = "https://github.com/KingsleyHK0323/ShadowPlayer";
const ENGLISH = Object.freeze({
  pageTitle: "ShadowPlayer Windows installation files",
  pageDescription: "Browse verified file and folder records for the ShadowPlayer Windows installers. This page does not scan your computer.",
  eyebrow: "Windows installation records",
  heading: "What an installer places on Windows",
  intro: "Choose a published build to inspect its verified installation records. No local files are scanned.",
  inventoryHeading: "Published inventory",
  noDataTitle: "No verified installer-file data is available",
  noDataBody: "This page only displays records published after a build has been checked. It does not inspect this device or invent paths.",
  dataError: "The published inventory could not be verified. No file records are shown.",
  buildLabel: "Release or snapshot",
  setupLabel: "Installer format",
  setupOption: "Setup (.exe)",
  msiOption: "Windows Installer (.msi)",
  searchLabel: "Find a file or full path",
  searchPlaceholder: "Search names and paths",
  hiddenOnlyLabel: "Show hidden entries only",
  resultCount: "{shown} of {total} entries",
  pageCount: "Page {page} of {pages}",
  emptyResults: "No entries match these filters.",
  entriesHeading: "Recorded entries",
  pathLabel: "Full path",
  copyPath: "Copy full path",
  pathCopied: "Path copied",
  copyUnavailable: "Path copy is unavailable in this browser.",
  kindFile: "File",
  kindDirectory: "Folder",
  kindShortcut: "Shortcut",
  hiddenYes: "Hidden",
  hiddenNo: "Not hidden",
  systemYes: "System entry",
  systemNo: "Not marked as a system entry",
  stageLabel: "Observed at",
  stageInstalled: "Installation",
  stageFirstRun: "First run",
  removalLabel: "After removal",
  removalRemoved: "Removed",
  removalRetained: "Retained",
  removalChanged: "Changed",
  removalUnknown: "Not verified",
  verificationHeading: "Build verification",
  versionLabel: "Build tag",
  runLabel: "Verification run",
  commitLabel: "Inventory verification commit",
  shaLabel: "Installer SHA-256",
  runLink: "Open the GitHub Actions run",
  tagLink: "View this build tag",
  pathNotesHeading: "Paths that depend on Windows or your choices",
  windowsPathTitle: "Windows-managed paths",
  windowsPathBody: "Windows may create or change system-managed files during installation, first run, updates or removal. Their exact locations depend on the device and settings, so this page does not present them as fixed paths unless a verified record confirms them.",
  userPathTitle: "Destinations chosen in the app",
  userPathBody: "When an app feature offers a save or export destination, the path depends on the folder you choose. Those conditional paths are not installer records and are not claimed as fixed locations.",
  dataScopeNote: "Records describe only the selected installer and verification run. They do not report every file that Windows or an app may later create.",
  pagePrevious: "Previous page",
  pageNext: "Next page",
  pageNavigation: "Record pages",
  filmEntry: "Watch the website walkthrough",
  optionalHeading: "Files created by choices in the app",
  savedPreferences: "Saved only when you enable preference storage.",
  savedNotice: "Saved only when you ask the app to remember the notice decision.",
  workspaceRecovery: "Edits and deletions can create recovery folders in your chosen workspace.",
  setupHeading: "Setup logs and temporary files",
  setupLog: "Setup can keep a private installation log. The name includes the UTC date, time and a random identifier.",
  setupTemp: "Setup extracts the MSI to a temporary folder and normally removes it when finished. The random identifier changes each time.",
  pathVariables: "Windows expands the names between percent signs for your account. An identifier in angle brackets is a placeholder.",
  knownPrograms: "%PROGRAMS% means your Windows Start menu Programs folder. It is not an environment variable."
});
const ALLOWED_TAGS = new Set(["v1.0.0", "Snapshot-v1.0.1"]);
const ALLOWED_KINDS = new Set(["setup", "msi"]);
const ALLOWED_ENTRY_KINDS = new Set(["file", "directory", "shortcut"]);
const ALLOWED_STAGES = new Set(["installed", "firstRun"]);
const ALLOWED_REMOVAL = new Set(["removed", "retained", "changed", "unknown"]);
const PATH_PREFIXES = ["%LOCALAPPDATA%\\", "%APPDATA%\\", "%PROGRAMDATA%\\", "%USERPROFILE%\\", "%TEMP%\\", "%WINDIR%\\", "%PROGRAMS%\\"];
const MAX_JSON_BYTES = 8 * 1024 * 1024;
const MAX_ENTRIES_PER_BUILD = 25000;
const PAGE_SIZE = 50;
const STRINGS_URL = new URL("./installed-files-strings.json?v=installed46-1", import.meta.url);
const DATA_URL = new URL("../data/installed-files.json?v=installed46-1", import.meta.url);

function localUrl(url) {
  return url instanceof URL && url.origin === location.origin && (url.protocol === "https:" || url.hostname === "localhost" || url.hostname === "127.0.0.1");
}

async function getJson(url, limit = MAX_JSON_BYTES) {
  if (!localUrl(url)) throw new Error("unsafe-url");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(url, {
      credentials: "omit",
      mode: "same-origin",
      redirect: "error",
      cache: "force-cache",
      referrerPolicy: "no-referrer",
      signal: controller.signal
    });
    if (response.status === 404) return { missing: true };
    if (!response.ok || new URL(response.url).origin !== location.origin) throw new Error("unavailable");
    const contentLength = Number(response.headers.get("content-length"));
    if (Number.isFinite(contentLength) && contentLength > limit) throw new Error("too-large");
    const reader = response.body?.getReader();
    if (!reader) {
      const text = await response.text();
      if (new TextEncoder().encode(text).byteLength > limit) throw new Error("too-large");
      return { value: JSON.parse(text) };
    }
    const chunks = [];
    let size = 0;
    try {
      while (true) {
        const result = await reader.read();
        if (result.done) break;
        size += result.value.byteLength;
        if (size > limit) {
          await reader.cancel();
          throw new Error("too-large");
        }
        chunks.push(result.value);
      }
    } finally {
      reader.releaseLock();
    }
    const bytes = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    return { value: JSON.parse(text) };
  } finally {
    window.clearTimeout(timeout);
  }
}

function validInstallPath(path) {
  if (typeof path !== "string" || path.length < 4 || path.length > 512 || path.includes("/") || /[\u0000-\u001f]/.test(path)) return false;
  const prefix = PATH_PREFIXES.find((item) => path.toLowerCase().startsWith(item.toLowerCase()));
  if (!prefix) return false;
  const relative = path.slice(prefix.length);
  if (!relative) return false;
  const segments = relative.split("\\");
  if (segments.some((segment) => !segment || segment === "." || segment === ".." || /[<>:"|?*]/.test(segment) || /[. ]$/.test(segment))) return false;
  if (segments.some((segment) => /@/.test(segment) || /%[A-Za-z][A-Za-z0-9_]*%/.test(segment) || /^(?:\.ssh|\.aws|\.azure|\.gnupg)$/i.test(segment) || /(?:^|[._ -])(?:password|secret|credentials?|username|private[-_ ]?key|access[-_ ]?token|api[-_]?key)(?:$|[._ -])/i.test(segment))) return false;
  if (segments.some((segment) => /^(?:runner(?:admin)?|actions-runner|github-actions|buildagent|ci-agent|codex|openai-codex)(?:[-_]\d+)?$/i.test(segment))) return false;
  return true;
}

function validateInventory(value) {
  if (!value || value.schemaVersion !== 1 || typeof value.modifiedBy !== "string" || !value.modifiedBy.trim() || !Array.isArray(value.builds) || value.builds.length < 1 || value.builds.length > 4) return null;
  const seenBuilds = new Set();
  const builds = [];
  let totalEntries = 0;
  for (const build of value.builds) {
    if (!build || !ALLOWED_TAGS.has(build.tag) || !ALLOWED_KINDS.has(build.kind) || !/^[a-f0-9]{64}$/.test(build.sha256) || !Number.isSafeInteger(build.runId) || build.runId <= 0 || !/^[a-f0-9]{40}$/.test(build.commit) || !Array.isArray(build.entries) || build.entries.length > MAX_ENTRIES_PER_BUILD) return null;
    const key = build.tag + "\u0000" + build.kind;
    if (seenBuilds.has(key)) return null;
    seenBuilds.add(key);
    const paths = new Set();
    const entries = [];
    for (const entry of build.entries) {
      if (!entry || !validInstallPath(entry.path) || !ALLOWED_ENTRY_KINDS.has(entry.kind) || typeof entry.hidden !== "boolean" || typeof entry.system !== "boolean" || !ALLOWED_STAGES.has(entry.stage) || !ALLOWED_REMOVAL.has(entry.afterRemoval)) return null;
      const pathKey = entry.path.toLowerCase();
      if (paths.has(pathKey)) return null;
      paths.add(pathKey);
      entries.push({
        path: entry.path,
        kind: entry.kind,
        hidden: entry.hidden,
        system: entry.system,
        stage: entry.stage,
        afterRemoval: entry.afterRemoval
      });
    }
    totalEntries += entries.length;
    if (totalEntries > MAX_ENTRIES_PER_BUILD * 4) return null;
    builds.push({
      tag: build.tag,
      kind: build.kind,
      sha256: build.sha256,
      runId: build.runId,
      commit: build.commit,
      entries
    });
  }
  return { builds };
}

const root = document.querySelector("[data-installed-files-root]");
if (root) {
  const buildSelect = root.querySelector("[data-installed-build]");
  const kindSelect = root.querySelector("[data-installed-kind]");
  const searchInput = root.querySelector("[data-installed-search]");
  const hiddenOnly = root.querySelector("[data-installed-hidden-only]");
  const list = root.querySelector("[data-installed-list]");
  const empty = root.querySelector("[data-installed-empty]");
  const stateBox = root.querySelector("[data-installed-state]");
  const programsNote = root.querySelector("[data-installed-programs-note]");
  const verification = root.querySelector("[data-installed-verification]");
  const resultCount = root.querySelector("[data-installed-result-count]");
  const pageCount = root.querySelector("[data-installed-page-count]");
  const pagination = root.querySelector("[data-installed-pagination]");
  const previous = root.querySelector("[data-installed-previous]");
  const next = root.querySelector("[data-installed-next]");
  let inventory = null;
  let dictionary = { en: ENGLISH };
  let locale = "en";
  let state = "missing";
  let page = 0;

  function currentLocale() {
    const requested = window.shadowPlayerI18n?.locale;
    const supported = new Set((window.shadowPlayerI18n?.locales || []).map((item) => item.code));
    return supported.has(requested) ? requested : "en";
  }

  function say(key, params = {}) {
    const text = dictionary[locale]?.[key] || ENGLISH[key] || key;
    return text.replace(/\{([a-zA-Z][\w]*)\}/g, (_, name) => String(params[name] ?? ("{" + name + "}")));
  }

  function applyLocale() {
    locale = currentLocale();
    root.querySelectorAll("[data-installed-copy]").forEach((node) => {
      if (node.matches("[data-film-entry-label]")) return;
      node.textContent = say(node.dataset.installedCopy);
    });
    root.querySelectorAll("[data-installed-copy-placeholder]").forEach((node) => {
      node.setAttribute("placeholder", say(node.dataset.installedCopyPlaceholder));
    });
    root.querySelectorAll("[data-installed-copy-aria]").forEach((node) => {
      node.setAttribute("aria-label", say(node.dataset.installedCopyAria));
    });
    document.querySelectorAll("[data-installed-meta]").forEach((node) => {
      node.setAttribute("content", say(node.dataset.installedMeta));
    });
    document.title = say("pageTitle");
    for (const option of kindSelect?.options || []) option.textContent = say(option.value === "setup" ? "setupOption" : "msiOption");
    renderState();
    if (inventory) renderInventory();
    syncLocalizedSeo({ locale, messages: dictionary[locale] || ENGLISH });
  }

  function renderState() {
    if (!stateBox) return;
    if (programsNote) programsNote.hidden = true;
    stateBox.hidden = state === "ready";
    const heading = stateBox.querySelector("h3");
    const body = stateBox.querySelector("p");
    if (state === "error") {
      heading.textContent = say("dataError");
      body.hidden = true;
    } else {
      heading.textContent = say("noDataTitle");
      body.textContent = say("noDataBody");
      body.hidden = false;
    }
    if (resultCount) resultCount.textContent = say("resultCount", { shown: 0, total: 0 });
    if (pageCount) pageCount.textContent = say("pageCount", { page: 0, pages: 0 });
  }

  function setLink(node, href, label, ariaLabel) {
    node.href = href;
    node.textContent = label;
    node.setAttribute("aria-label", ariaLabel);
  }

  function selectedBuild() {
    return inventory?.builds.find((record) => record.tag === buildSelect.value && record.kind === kindSelect.value) || null;
  }

  function renderEntry(entry) {
    const article = document.createElement("article");
    article.className = "installed-entry";
    const head = document.createElement("div");
    head.className = "installed-entry-head";
    const title = document.createElement("h3");
    title.textContent = entry.path.split("\\").at(-1);
    head.append(title);

    const badges = document.createElement("div");
    badges.className = "installed-badges";
    const badge = (text, signal = false) => {
      const item = document.createElement("span");
      item.className = signal ? "installed-badge installed-badge--signal" : "installed-badge";
      item.textContent = text;
      badges.append(item);
    };
    const kindKey = entry.kind === "file" ? "kindFile" : entry.kind === "directory" ? "kindDirectory" : "kindShortcut";
    badge(say(kindKey));
    if (entry.hidden) badge(say("hiddenYes"), true);
    if (entry.system) badge(say("systemYes"));
    head.append(badges);
    article.append(head);

    const meta = document.createElement("dl");
    meta.className = "installed-entry-meta";
    const addMeta = (labelKey, valueKey) => {
      const group = document.createElement("div");
      const label = document.createElement("dt");
      label.textContent = say(labelKey);
      const value = document.createElement("dd");
      value.textContent = say(valueKey);
      group.append(label, value);
      meta.append(group);
    };
    addMeta("stageLabel", entry.stage === "installed" ? "stageInstalled" : "stageFirstRun");
    addMeta("removalLabel", entry.afterRemoval === "removed" ? "removalRemoved" : entry.afterRemoval === "retained" ? "removalRetained" : entry.afterRemoval === "changed" ? "removalChanged" : "removalUnknown");
    article.append(meta);

    const details = document.createElement("details");
    details.className = "installed-path-details";
    const summary = document.createElement("summary");
    summary.textContent = say("pathLabel");
    const code = document.createElement("code");
    code.className = "installed-full-path";
    code.dir = "ltr";
    code.textContent = entry.path;
    const copy = document.createElement("button");
    copy.className = "installed-copy";
    copy.type = "button";
    copy.textContent = say("copyPath");
    const status = document.createElement("p");
    status.className = "installed-copy-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    copy.addEventListener("click", async () => {
      if (!window.isSecureContext || !navigator.clipboard?.writeText) {
        status.textContent = say("copyUnavailable");
        return;
      }
      try {
        await navigator.clipboard.writeText(entry.path);
        status.textContent = say("pathCopied");
      } catch {
        status.textContent = say("copyUnavailable");
      }
    });
    details.append(summary, code, copy, status);
    article.append(details);
    return article;
  }

  function renderInventory() {
    if (!inventory || !buildSelect || !kindSelect) return;
    const record = selectedBuild();
    if (!record) {
      if (programsNote) programsNote.hidden = true;
      list.replaceChildren();
      verification.hidden = true;
      return;
    }
    if (programsNote) {
      const usesKnownPrograms = record.entries.some((entry) => entry.path.toLowerCase().startsWith("%programs%\\"));
      programsNote.hidden = !usesKnownPrograms;
      if (usesKnownPrograms) programsNote.textContent = say("knownPrograms");
    }
    const query = searchInput.value.trim().toLowerCase();
    const filtered = record.entries.filter((entry) => {
      if (hiddenOnly.checked && !entry.hidden) return false;
      return !query || entry.path.toLowerCase().includes(query) || entry.path.split("\\").at(-1).toLowerCase().includes(query);
    });
    const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    page = Math.min(page, pages - 1);
    const start = page * PAGE_SIZE;
    const pageEntries = filtered.slice(start, start + PAGE_SIZE);
    list.replaceChildren(...pageEntries.map(renderEntry));
    empty.hidden = filtered.length !== 0;
    resultCount.textContent = say("resultCount", { shown: filtered.length, total: record.entries.length });
    pageCount.textContent = say("pageCount", { page: page + 1, pages });
    pagination.hidden = pages <= 1;
    previous.disabled = page <= 0;
    next.disabled = page >= pages - 1;

    verification.hidden = false;
    const version = root.querySelector("[data-installed-version]");
    version.replaceChildren();
    const tagLink = document.createElement("a");
    tagLink.target = "_blank";
    tagLink.rel = "noopener noreferrer";
    setLink(tagLink, REPOSITORY + "/releases/tag/" + encodeURIComponent(record.tag), record.tag, say("tagLink") + ": " + record.tag);
    version.append(tagLink);
    setLink(root.querySelector("[data-installed-run-link]"), REPOSITORY + "/actions/runs/" + record.runId, say("runLink"), say("runLink"));
    const commitLink = root.querySelector("[data-installed-commit-link]");
    commitLink.href = REPOSITORY + "/commit/" + record.commit;
    commitLink.textContent = record.commit;
    commitLink.setAttribute("aria-label", say("commitLabel") + ": " + record.commit);
    root.querySelector("[data-installed-sha]").textContent = record.sha256;
  }

  function setControls() {
    if (!inventory || !inventory.builds.length) return;
    const tags = [...new Set(inventory.builds.map((record) => record.tag))];
    const hasSnapshotSetup = inventory.builds.some((record) =>
      record.tag === "Snapshot-v1.0.1" && record.kind === "setup" && record.entries.length > 0);
    const preferredTag = hasSnapshotSetup ? "Snapshot-v1.0.1" : tags.includes("v1.0.0") ? "v1.0.0" : tags[0];
    buildSelect.replaceChildren(...tags.map((tag) => {
      const option = document.createElement("option");
      option.value = tag;
      option.textContent = tag;
      return option;
    }));
    buildSelect.value = preferredTag;
    buildSelect.disabled = false;
    const kinds = inventory.builds.filter((record) => record.tag === preferredTag).map((record) => record.kind);
    const preferredKind = kinds.includes("setup") ? "setup" : kinds[0];
    kindSelect.replaceChildren(...kinds.map((kind) => {
      const option = document.createElement("option");
      option.value = kind;
      option.textContent = say(kind === "setup" ? "setupOption" : "msiOption");
      return option;
    }));
    kindSelect.value = preferredKind;
    kindSelect.disabled = false;
    searchInput.disabled = false;
    hiddenOnly.disabled = false;
    state = "ready";
    renderState();
    renderInventory();
  }

  function updateKindOptions() {
    const kinds = inventory.builds.filter((record) => record.tag === buildSelect.value).map((record) => record.kind);
    const previousKind = kindSelect.value;
    kindSelect.replaceChildren(...kinds.map((kind) => {
      const option = document.createElement("option");
      option.value = kind;
      option.textContent = say(kind === "setup" ? "setupOption" : "msiOption");
      return option;
    }));
    kindSelect.value = kinds.includes(previousKind) ? previousKind : kinds[0];
    page = 0;
    renderInventory();
  }

  buildSelect.addEventListener("change", updateKindOptions);
  kindSelect.addEventListener("change", () => { page = 0; renderInventory(); });
  searchInput.addEventListener("input", () => { page = 0; renderInventory(); });
  hiddenOnly.addEventListener("change", () => { page = 0; renderInventory(); });
  previous.addEventListener("click", () => { page = Math.max(0, page - 1); renderInventory(); });
  next.addEventListener("click", () => { page += 1; renderInventory(); });
  window.addEventListener("shadowplayer:localechange", applyLocale);

  async function loadStrings() {
    try {
      const result = await getJson(STRINGS_URL, 1024 * 1024);
      if (result.missing || !result.value || result.value.version !== 1 || typeof result.value.modifiedBy !== "string" || !result.value.messages || typeof result.value.messages !== "object") return;
      const supported = new Set((window.shadowPlayerI18n?.locales || []).map((item) => item.code));
      const next = { en: ENGLISH };
      for (const [code, values] of Object.entries(result.value.messages)) {
        if (code !== "en" && !supported.has(code)) continue;
        if (!values || typeof values !== "object" || Array.isArray(values)) continue;
        const merged = { ...ENGLISH };
        for (const key of Object.keys(ENGLISH)) {
          if (typeof values[key] === "string" && values[key].trim()) merged[key] = values[key];
        }
        next[code] = merged;
      }
      dictionary = next;
      applyLocale();
    } catch {
      applyLocale();
    }
  }

  async function loadInventory() {
    try {
      const result = await getJson(DATA_URL);
      if (result.missing) {
        state = "missing";
        renderState();
        return;
      }
      const verified = validateInventory(result.value);
      if (!verified) {
        state = "error";
        renderState();
        return;
      }
      inventory = verified;
      setControls();
    } catch {
      state = "error";
      renderState();
    }
  }

  applyLocale();
  void loadStrings();
  void loadInventory();
}
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_Website01
// Modified by: OpenAI-Codex_Dev52
