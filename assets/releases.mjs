// OpenAI-Codex_Website01

const page = document.querySelector("[data-release-library]");
const siteRoot = new URL("../", import.meta.url);
const copyUrl = new URL("./release-strings.json?v=snapshot111-1", import.meta.url);
const repository = "https://github.com/KingsleyHK0323/ShadowPlayer";
const publicLinuxManifest = [
  {
    "kind": "deb",
    "name": "ShadowPlayer_1.1.0_amd64.deb",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/ShadowPlayer_1.1.0_amd64.deb",
    "sha256": "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf",
    "size": 36046960
  },
  {
    "kind": "tar",
    "name": "ShadowPlayer_1.1.0_linux-x86_64.tar.gz",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/ShadowPlayer_1.1.0_linux-x86_64.tar.gz",
    "sha256": "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f",
    "size": 49760598
  },
  {
    "kind": "linuxChecksums",
    "name": "SHA256SUMS-linux-x86_64.txt",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/SHA256SUMS-linux-x86_64.txt",
    "sha256": "017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3",
    "size": 200
  }
];
const publicWindowsManifest111 = [
  {
    "kind": "setup",
    "name": "ShadowPlayer_1.1.1_x64-setup.exe",
    "size": 145560120,
    "sha256": "1276600bfd384014e0e83ad11eb8cfbc30d1518cac69b6e185fa7ddaa3c60efb",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64-setup.exe"
  },
  {
    "kind": "msi",
    "name": "ShadowPlayer_1.1.1_x64_en-US.msi",
    "size": 145522688,
    "sha256": "1476632b1b7020e06893c8d0d9f0f10ed75026871f2ae251db06ec50cc3a1ec7",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64_en-US.msi"
  },
  {
    "kind": "checksums",
    "name": "SHA256SUMS.txt",
    "size": 198,
    "sha256": "503f0e13acc277d07e0b9b4c8a923e93724c979bf062d4d1747754055c61cef9",
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS.txt"
  }
];
const publicLinuxManifest111 = [
  {
    "kind": "deb",
    "name": "ShadowPlayer_1.1.1_amd64.deb",
    "sha256": "6a92bd79d5286b31653307b1829102f88f9d4b2dcb7d6a771f5a3ca302468451",
    "size": 65888130,
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_amd64.deb"
  },
  {
    "kind": "tar",
    "name": "ShadowPlayer_1.1.1_linux-x86_64.tar.gz",
    "sha256": "9ddfae1b473969205ac9904f3602f6c789f3c1379c6412133044c98075f50c93",
    "size": 86511512,
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_linux-x86_64.tar.gz"
  },
  {
    "kind": "linuxChecksums",
    "name": "SHA256SUMS-linux-x86_64.txt",
    "sha256": "045f14d17c755a6a8d456915a70b400072e4f7ac03fe2118142e052cad3fad3d",
    "size": 200,
    "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS-linux-x86_64.txt"
  }
];
const localeCodes = new Set(["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]);
const english = Object.freeze({
  sectionHeading: "Releases and downloads",
  sectionIntro: "Downloads are checked against SHA-256. This does not verify a publisher signature.",
  notFinalRelease: "Prototype builds for testing. Game and device compatibility still needs verification.",
  latestRelease: "Latest release",
  published: "Published",
  channelRelease: "Versioned release",
  channelSnapshot: "Snapshot",
  channelLegacy: "Legacy release",
  channelUnknown: "Unclassified release",
  downloads: "Downloads",
  setupAsset: "Windows setup",
  msiAsset: "Windows MSI",
  checksumsAsset: "Checksum file",
  sha256: "SHA-256",
  assetsUnavailable: "Installer links are hidden until both installers and their checksum file are verified.",
  testsHeading: "Windows CI test record",
  ciConclusion: "Windows CI conclusion",
  pythonCounts: "Python test counts",
  ciSuccess: "Success",
  ciFailure: "Failure",
  ciCancelled: "Cancelled",
  ciTimedOut: "Timed out",
  ciActionRequired: "Action required",
  ciNeutral: "Neutral",
  ciSkipped: "Skipped",
  ciStale: "Stale",
  testsUnavailable: "No completed Windows test record is available.",
  passed: "Passed",
  skipped: "Skipped",
  failed: "Failed",
  viewTestRun: "View test run",
  updatesHeading: "Recent updates",
  atomFeed: "Atom feed",
  docsHeading: "Documentation and dependency data",
  openRelease: "View release information",
  releaseUnavailable: "Release data is unavailable. Check GitHub Releases directly.",
  sourceRevision: "Source revision",
  websiteRevision: "Website revision",
  freshOnly: "Windows: New installations only. If ShadowPlayer is already installed, keep it and wait for an upgrade package.",
  upgradeBackup: "Windows: Snapshot 1.1.1 can detect an existing installation for upgrade. Back up your learning files before upgrading.",
  linuxDownloads: "Linux x86-64 (tested on Ubuntu 24.04)",
  linuxChecksums: "Linux checksums",
  sbomNotice: "The dependency list covers the source build. Installer contents may differ."
});

if (page) {
  const status = page.querySelector("[data-release-status]");
  const current = page.querySelector("[data-release-current]");
  const assetArea = page.querySelector("[data-release-assets]");
  const assetList = page.querySelector("[data-release-asset-list]");
  const assetNotice = page.querySelector("[data-release-assets-unavailable]");
  const finalStatusNotice = page.querySelector("[data-release-final-status]");
  const testsPanel = page.querySelector("[data-release-tests]");
  const historyPanel = page.querySelector("[data-release-history]");
  const historyItems = page.querySelector("[data-release-history-items]");
  const documentsPanel = page.querySelector("[data-release-documents]");
  const documentList = page.querySelector("[data-release-document-list]");
  const feedLink = page.querySelector("[data-release-feed]");
  const sbomLink = page.querySelector("[data-release-sbom]");
  let locale = localeCodes.has(window.shadowPlayerI18n?.locale)
    ? window.shadowPlayerI18n.locale
    : localeCodes.has(document.documentElement.lang) ? document.documentElement.lang : "en";
  let localized = new Map([["en", english]]);
  let testPayload = null;
  let testsLoaded = false;

  function copy(key) {
    return localized.get(locale)?.[key] ?? english[key] ?? key;
  }

  function applyCopy() {
    for (const node of document.querySelectorAll("[data-release-copy]")) {
      const key = node.dataset.releaseCopy;
      if (typeof (localized.get(locale)?.[key] ?? english[key]) === "string") {
        node.textContent = localized.get(locale)?.[key] ?? english[key];
      }
    }
    for (const node of document.querySelectorAll("[data-release-date-kind]")) {
      const value = node.dateTime;
      if (value) node.textContent = formatDate(value);
    }
    if (status?.dataset.releaseStatusKey) status.textContent = copy(status.dataset.releaseStatusKey);
    if (testsLoaded) renderTests(testPayload);
  }

  function withinSite(url) {
    return url instanceof URL && url.origin === siteRoot.origin && url.pathname.startsWith(siteRoot.pathname);
  }

  function localUrl(path) {
    if (typeof path !== "string" || !path || path.length > 240 || path.startsWith("/") || path.includes("\\") || /[?#\u0000-\u001f]/.test(path)) return null;
    const parts = path.split("/");
    if (parts.some((part) => !part || part === "." || part === "..")) return null;
    try {
      const url = new URL(path, siteRoot);
      return withinSite(url) ? url : null;
    } catch {
      return null;
    }
  }

  async function request(url, method = "GET", timeoutMs = 6500) {
    if (!withinSite(url)) return null;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url.href, {
        method,
        mode: "same-origin",
        credentials: "omit",
        cache: "no-cache",
        redirect: "error",
        signal: controller.signal
      });
      if (!response.ok || response.type === "opaque" || new URL(response.url).href !== url.href) return null;
      return method === "HEAD" ? true : await response.json();
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  function fetchJson(path) {
    const url = localUrl(path);
    return url ? request(url) : Promise.resolve(null);
  }

  async function loadCopy() {
    const payload = await request(copyUrl);
    if (!payload || payload.version !== 1 || !payload.messages || typeof payload.messages !== "object") return;
    const next = new Map([["en", english]]);
    for (const code of localeCodes) {
      const source = payload.messages[code];
      if (!source || typeof source !== "object" || Array.isArray(source)) continue;
      const messages = {};
      for (const key of Object.keys(english)) {
        if (typeof source[key] === "string" && source[key].trim() && source[key].length <= 1000) messages[key] = source[key];
      }
      next.set(code, messages);
    }
    localized = next;
    applyCopy();
  }

  function validTag(tag) {
    return typeof tag === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(tag);
  }

  function validVersion(version) {
    return version === null || (typeof version === "string" && /^\d+\.\d+\.\d+$/.test(version));
  }

  function validDate(value) {
    return typeof value === "string"
      && /^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2}))?$/.test(value)
      && Number.isFinite(Date.parse(value));
  }

  function formatDate(value) {
    try {
      return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
    } catch {
      return value.slice(0, 10);
    }
  }

  function releasePageUrl(value, tag, version) {
    if (!validTag(tag) || !validVersion(version) || typeof value !== "string") return null;
    const expected = version === null ? `${repository}/releases` : `${repository}/releases/tag/${encodeURIComponent(tag)}`;
    try {
      const url = new URL(value);
      return url.href === expected && url.protocol === "https:" ? url : null;
    } catch {
      return null;
    }
  }

  function assetUrl(value, tag, name) {
    if (typeof name !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,119}$/.test(name) || typeof value !== "string") return null;
    const expected = `${repository}/releases/download/${encodeURIComponent(tag)}/${encodeURIComponent(name)}`;
    try {
      const url = new URL(value);
      return url.href === expected && url.protocol === "https:" ? url : null;
    } catch {
      return null;
    }
  }

  function validateRelease(value, requireSchemaVersion = true) {
    const schemaMatches = requireSchemaVersion ? value?.schemaVersion === 1 : value?.schemaVersion === undefined || value.schemaVersion === 1;
    if (!value || typeof value !== "object" || !schemaMatches || typeof value.available !== "boolean") return null;
    if (!value.available) return { available: false };
    if (!validTag(value.tag) || !validVersion(value.version) || !["snapshot", "release", "legacy", "unknown"].includes(value.channel)) return null;
    const url = releasePageUrl(value.url, value.tag, value.version);
    if (!url || !validDate(value.publishedAt) || !Array.isArray(value.assets) || value.assets.length > 12 || typeof value.verified !== "boolean") return null;
    const names = new Set();
    const kinds = new Set();
    const assets = [];
    for (const item of value.assets) {
      if (!item || typeof item !== "object" || !["setup", "msi", "checksums"].includes(item.kind)) return null;
      if (names.has(item.name) || kinds.has(item.kind)) return null;
      if (!Number.isSafeInteger(item.size) || item.size <= 0) return null;
      const href = assetUrl(item.url, value.tag, item.name);
      const hash = item.sha256 === null ? null : typeof item.sha256 === "string" && /^[a-f0-9]{64}$/.test(item.sha256) ? item.sha256 : undefined;
      if (!href || hash === undefined) return null;
      names.add(item.name);
      kinds.add(item.kind);
      assets.push({ kind: item.kind, name: item.name, size: item.size, sha256: hash, url: href });
    }
    const byKind = new Map(assets.map((item) => [item.kind, item]));
    const hasVerifiedSet = Boolean(byKind.get("setup")?.sha256 && byKind.get("msi")?.sha256 && byKind.get("checksums")?.sha256);
    return {
      available: true,
      tag: value.tag,
      version: value.version,
      channel: value.channel,
      publishedAt: value.publishedAt,
      url,
      assets,
      byKind,
      verified: value.verified && hasVerifiedSet
    };
  }

  function setTime(node, value) {
    if (!node || !validDate(value)) return false;
    node.dateTime = value;
    node.textContent = formatDate(value);
    node.dataset.releaseDateKind = "date";
    node.hidden = false;
    return true;
  }

  function safeRunUrl(value) {
    if (typeof value !== "string") return null;
    try {
      const url = new URL(value);
      return url.protocol === "https:" && url.origin === "https://github.com" && !url.username && !url.password
        && /^\/KingsleyHK0323\/ShadowPlayer\/actions\/runs\/\d+$/.test(url.pathname) && !url.search && !url.hash ? url : null;
    } catch {
      return null;
    }
  }

  function renderTests(payload) {
    if (!testsPanel) return;
    testsPanel.hidden = false;
    const unavailable = testsPanel.querySelector("[data-release-tests-unavailable]");
    const conclusion = testsPanel.querySelector("[data-release-test-conclusion]");
    const outcome = testsPanel.querySelector("[data-release-test-outcome]");
    const pythonHeading = testsPanel.querySelector("[data-release-python-heading]");
    const revision = testsPanel.querySelector("[data-release-test-revision]");
    const commit = testsPanel.querySelector("[data-release-test-commit]");
    const completed = testsPanel.querySelector("[data-release-tests-completed]");
    const runLink = testsPanel.querySelector("[data-release-test-run]");
    const countNodes = [...testsPanel.querySelectorAll("[data-release-test-count]")];
    const validCounts = payload && ["passed", "skipped", "failed"].every((name) =>
      payload[name] === null || (Number.isSafeInteger(payload[name]) && payload[name] >= 0));
    if (!payload || payload.schemaVersion !== 1 || typeof payload.available !== "boolean" || !payload.available
      || !validDate(payload.completedAt) || !validCommit(payload.commit) || !validCounts) {
      if (unavailable) unavailable.hidden = false;
      if (outcome) outcome.hidden = true;
      if (conclusion) {
        conclusion.textContent = "";
        conclusion.removeAttribute("data-release-copy");
      }
      if (pythonHeading) pythonHeading.hidden = true;
      if (revision) revision.hidden = true;
      if (commit) commit.textContent = "";
      if (completed) {
        completed.hidden = true;
        completed.textContent = "";
        completed.removeAttribute("datetime");
        completed.removeAttribute("data-release-date-kind");
      }
      if (runLink) {
        runLink.hidden = true;
        runLink.removeAttribute("href");
      }
      for (const node of countNodes) {
        node.textContent = "";
        node.closest("div").hidden = true;
      }
      return;
    }
    if (unavailable) unavailable.hidden = true;
    const conclusionKeys = new Map([
      ["success", "ciSuccess"], ["failure", "ciFailure"], ["cancelled", "ciCancelled"],
      ["timed_out", "ciTimedOut"], ["action_required", "ciActionRequired"], ["neutral", "ciNeutral"],
      ["skipped", "ciSkipped"], ["stale", "ciStale"]
    ]);
    const conclusionKey = conclusionKeys.get(payload.conclusion);
    if (outcome) outcome.hidden = !conclusionKey;
    if (conclusion) {
      if (conclusionKey) {
        conclusion.dataset.releaseCopy = conclusionKey;
        conclusion.textContent = copy(conclusionKey);
      } else {
        conclusion.textContent = "";
        conclusion.removeAttribute("data-release-copy");
      }
    }
    if (pythonHeading) pythonHeading.hidden = !countNodes.some((node) => payload[node.dataset.releaseTestCount] !== null);
    for (const node of countNodes) {
      const value = payload[node.dataset.releaseTestCount];
      const row = node.closest("div");
      row.hidden = value === null;
      node.textContent = value === null ? "" : new Intl.NumberFormat(locale).format(value);
    }
    if (revision) revision.hidden = false;
    if (commit) commit.textContent = payload.commit;
    setTime(completed, payload.completedAt);
    const run = safeRunUrl(payload.runUrl);
    if (run && runLink) {
      runLink.href = run.href;
      runLink.hidden = false;
    } else if (runLink) {
      runLink.hidden = true;
      runLink.removeAttribute("href");
    }
  }

  function isPublicSnapshot(release) {
    return release?.tag === "Snapshot-v1.1.0" && release.version === "1.1.0" && release.channel === "snapshot";
  }

  function isUpgradeSnapshot(release) {
    return release?.tag === "Snapshot-v1.1.1" && release.version === "1.1.1" && release.channel === "snapshot";
  }

  function verifiedLinuxAssets(release, version) {
    const manifest = isPublicSnapshot(release) ? publicLinuxManifest : isUpgradeSnapshot(release) ? publicLinuxManifest111 : null;
    if (!manifest || !Array.isArray(version?.linuxAssets) || version.linuxAssets.length !== manifest.length) return null;
    const seen = new Set();
    for (const asset of version.linuxAssets) {
      if (!asset || typeof asset !== "object" || Array.isArray(asset) || Object.keys(asset).length !== 5) return null;
      const expected = manifest.find((item) => item.kind === asset.kind);
      if (!expected || seen.has(asset.kind) || !Object.keys(expected).every((key) => asset[key] === expected[key])) return null;
      seen.add(asset.kind);
    }
    return seen.size === manifest.length ? manifest : null;
  }

  function releaseCopyNode(tag, key, className) {
    const node = document.createElement(tag);
    node.className = className;
    node.dataset.releaseCopy = key;
    node.textContent = copy(key);
    return node;
  }

  function appendPublicLinux(release, version) {
    if ((!isPublicSnapshot(release) && !isUpgradeSnapshot(release)) || !assetArea || !assetList) return;
    if (isUpgradeSnapshot(release)) {
      const title = document.createElement("h4");
      title.textContent = "Snapshot Version 1.1.1";
      assetArea.insertBefore(title, assetList);
    }
    const upgrade = isUpgradeSnapshot(release);
    const notice = releaseCopyNode("p", upgrade ? "upgradeBackup" : "freshOnly", "release-notice release-fresh-only");
    notice.setAttribute(upgrade ? "data-release-upgrade-backup" : "data-release-fresh-only", "");
    assetArea.insertBefore(notice, assetList);
    const assets = verifiedLinuxAssets(release, version);
    if (!assets) return;
    const group = document.createElement("section");
    group.className = "release-linux";
    group.setAttribute("data-release-linux", "");
    group.append(releaseCopyNode("h4", "linuxDownloads", "release-linux-heading"));
    const list = document.createElement("ul");
    for (const asset of assets) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.className = "release-download-link";
      link.href = asset.url;
      link.download = asset.name;
      link.setAttribute("data-release-linux-asset", "");
      link.dataset.kind = asset.kind;
      if (asset.kind === "linuxChecksums") link.append(releaseCopyNode("span", "linuxChecksums", ""));
      const filename = document.createElement("code");
      filename.className = "release-asset-name";
      filename.dir = "ltr";
      filename.textContent = asset.name;
      link.append(filename);
      const digestRow = document.createElement("p");
      digestRow.className = "release-digest";
      const digest = document.createElement("code");
      digest.dir = "ltr";
      digest.setAttribute("data-release-linux-sha256", "");
      digest.textContent = asset.sha256;
      digestRow.append(releaseCopyNode("span", "sha256", ""), document.createTextNode(": "), digest);
      item.append(link, digestRow);
      list.append(item);
    }
    group.append(list);
    assetArea.append(group);
  }

  function renderCurrent(release, version) {
    if (!release?.available || !current) {
      if (status) {
        status.dataset.releaseStatusKey = "releaseUnavailable";
        status.textContent = copy("releaseUnavailable");
      }
      return;
    }
    current.hidden = false;
    const prototypeBuild = release.channel === "snapshot"
      || (release.channel === "release" && release.tag === "v1.0.0" && release.version === "1.0.0");
    if (finalStatusNotice) finalStatusNotice.hidden = !prototypeBuild;
    if (status) {
      delete status.dataset.releaseStatusKey;
      status.textContent = "";
    }
    const channel = current.querySelector("[data-release-channel]");
    channel.dataset.releaseCopy = `channel${release.channel[0].toUpperCase()}${release.channel.slice(1)}`;
    channel.textContent = copy(channel.dataset.releaseCopy);
    current.querySelector("[data-release-tag]").textContent = release.tag;
    const versionNode = current.querySelector("[data-release-version]");
    versionNode.hidden = release.version === null;
    versionNode.textContent = release.version === null ? "" : release.version;
    setTime(current.querySelector("[data-release-published]"), release.publishedAt);
    const releaseLink = current.querySelector("[data-release-url]");
    releaseLink.href = release.url.href;
    releaseLink.hidden = false;

    const setup = release.byKind.get("setup");
    const versionMatches = Boolean(setup && sameReleaseSnapshot(release, version)
      && version.downloadUrl === setup.url.href && version.sha256 === setup.sha256);
    const downloadsVerified = release.verified && versionMatches && approvedVersionedInstallers(release);
    if (!downloadsVerified) {
      if (assetNotice) assetNotice.hidden = false;
      return;
    }
    if (!assetArea || !assetList) return;
    assetList.replaceChildren();
    const labels = { setup: "setupAsset", msi: "msiAsset", checksums: "checksumsAsset" };
    for (const asset of release.assets) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.className = "release-download-link";
      link.href = asset.url.href;
      link.download = asset.name;
      link.dataset.releaseAsset = "";
      link.dataset.kind = asset.kind;
      const label = document.createElement("span");
      label.dataset.releaseCopy = labels[asset.kind];
      label.textContent = copy(labels[asset.kind]);
      const filename = document.createElement("code");
      filename.className = "release-asset-name";
      filename.dir = "ltr";
      filename.textContent = asset.name;
      item.append(link);
      link.append(label, filename);
      if (asset.sha256) {
        const digestRow = document.createElement("p");
        digestRow.className = "release-digest";
        const digestLabel = document.createElement("span");
        digestLabel.dataset.releaseCopy = "sha256";
        digestLabel.textContent = copy("sha256");
        const digest = document.createElement("code");
        digest.textContent = asset.sha256;
        digestRow.append(digestLabel, document.createTextNode(": "), digest);
        item.append(digestRow);
      }
      assetList.append(item);
    }
    appendPublicLinux(release, version);
    assetArea.hidden = false;
  }

  function validCommit(value) {
    return typeof value === "string" && /^[a-f0-9]{40}$/.test(value);
  }

  function sameReleaseSnapshot(left, right) {
    if (!left?.available || !right?.available || left.tag !== right.tag || left.version !== right.version
      || left.channel !== right.channel || left.publishedAt !== right.publishedAt || left.url.href !== right.url.href
      || left.verified !== right.verified || left.assets.length !== right.assets.length) return false;
    return left.assets.every((asset) => {
      const match = right.byKind.get(asset.kind);
      return match && asset.name === match.name && asset.size === match.size && asset.sha256 === match.sha256 && asset.url.href === match.url.href;
    });
  }

  function approvedVersionedInstallers(release) {
    const snapshot = /^Snapshot-v(\d+\.\d+\.\d+)$/.exec(release.tag);
    const versionedRelease = /^v(\d+\.\d+\.\d+)$/.exec(release.tag);
    const version = snapshot?.[1] ?? versionedRelease?.[1];
    const channel = snapshot ? "snapshot" : versionedRelease ? "release" : null;
    if (!version || release.channel !== channel || release.version !== version || release.assets.length !== 3) return false;
    const expected = {
      setup: `ShadowPlayer_${version}_x64-setup.exe`,
      msi: `ShadowPlayer_${version}_x64_en-US.msi`,
      checksums: "SHA256SUMS.txt"
    };
    return Object.entries(expected).every(([kind, name]) => {
      const asset = release.byKind.get(kind);
      if (!asset || asset.name !== name || !asset.sha256) return false;
      if (!isUpgradeSnapshot(release)) return true;
      const pinned = publicWindowsManifest111.find((item) => item.kind === kind);
      return pinned && asset.name === pinned.name && asset.size === pinned.size && asset.sha256 === pinned.sha256 && asset.url.href === pinned.url;
    });
  }

  function renderHistory(releasePayload, changePayload, latest) {
    if (!historyPanel || !historyItems || !releasePayload || !changePayload) return;
    if (releasePayload.schemaVersion !== 1 || !Array.isArray(releasePayload.releases) || releasePayload.releases.length > 50
      || changePayload.schemaVersion !== 1 || !Array.isArray(changePayload.releases) || changePayload.releases.length > 50) return;
    const releases = new Map();
    for (const raw of releasePayload.releases) {
      const item = validateRelease(raw, false);
      if (!item?.available || releases.has(item.tag)) return;
      releases.set(item.tag, item);
    }
    if (latest?.available) {
      const matching = releases.get(latest.tag);
      if (!matching || !sameReleaseSnapshot(latest, matching)) return;
    }
    const changes = new Map();
    for (const raw of changePayload.releases) {
      if (!raw || !validTag(raw.tag) || changes.has(raw.tag) || !releases.has(raw.tag)
        || !validDate(raw.publishedAt) || typeof raw.url !== "string" || typeof raw.summary !== "string"
        || !raw.summary.trim() || raw.summary.length > 3000 || !Array.isArray(raw.commits)) return;
      const release = releases.get(raw.tag);
      const url = releasePageUrl(raw.url, raw.tag, release.version);
      if (!url || url.href !== release.url.href || raw.publishedAt !== release.publishedAt) return;
      const commits = [];
      const hashes = new Set();
      for (const commit of raw.commits.slice(0, 100)) {
        if (!commit || typeof commit.sha !== "string" || !/^[a-f0-9]{7,40}$/.test(commit.sha) || hashes.has(commit.sha)
          || typeof commit.category !== "string" || !/^[A-Za-z][A-Za-z0-9_-]{0,39}$/.test(commit.category)) return;
        hashes.add(commit.sha);
        commits.push({ sha: commit.sha, category: commit.category });
      }
      changes.set(raw.tag, { summary: raw.summary, commits });
    }
    const entries = [...releases.values()]
      .filter((release) => changes.has(release.tag))
      .sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt))
      .slice(0, 5);
    if (!entries.length) return;
    historyItems.replaceChildren();
    for (const release of entries) {
      const change = changes.get(release.tag);
      const article = document.createElement("article");
      article.className = "release-history-item";
      const heading = document.createElement("h3");
      const link = document.createElement("a");
      link.href = release.url.href;
      link.textContent = release.tag;
      heading.append(link);
      const date = document.createElement("time");
      date.dateTime = release.publishedAt;
      date.textContent = formatDate(release.publishedAt);
      date.dataset.releaseDateKind = "date";
      const summary = document.createElement("p");
      summary.textContent = change.summary;
      summary.lang = "en";
      article.append(heading, date, summary);
      if (change.commits.length) {
        const commitList = document.createElement("ul");
        commitList.className = "release-commit-list";
        for (const commit of change.commits.slice(0, 12)) {
          const item = document.createElement("li");
          const sha = document.createElement("code");
          sha.textContent = commit.sha;
          const category = document.createElement("span");
          category.textContent = commit.category;
          category.lang = "en";
          item.append(sha, category);
          commitList.append(item);
        }
        article.append(commitList);
      }
      historyItems.append(article);
    }
    historyPanel.hidden = false;
  }

  async function renderDocuments(payload) {
    if (!documentsPanel || !documentList || !payload || payload.schemaVersion !== 1 || !validCommit(payload.sourceCommit) || !validCommit(payload.websiteCommit)
      || !Array.isArray(payload.documents) || payload.documents.length > 20) return;
    const paths = [...new Set(payload.documents)];
    if (paths.length !== payload.documents.length) return;
    const candidates = paths.map((path) => {
      if (typeof path !== "string" || !/^docs\/[A-Za-z0-9._/-]+\.md$/.test(path) || path.split("/").some((part) => part === ".." || part === "." || !part)) return null;
      return localUrl(path);
    });
    if (candidates.some((url) => !url)) return;
    const sbomUrl = localUrl("docs/sbom.cdx.json");
    const [available, sbomAvailable] = await Promise.all([
      Promise.all(candidates.map((url) => request(url, "HEAD", 4500))),
      sbomUrl ? request(sbomUrl, "HEAD", 4500) : Promise.resolve(null)
    ]);
    documentList.replaceChildren();
    for (let index = 0; index < candidates.length; index += 1) {
      if (available[index] !== true) continue;
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = candidates[index].href;
      link.textContent = paths[index].slice("docs/".length);
      item.append(link);
      documentList.append(item);
    }
    if (sbomLink) {
      if (sbomUrl && sbomAvailable === true) {
        sbomLink.href = sbomUrl.href;
        sbomLink.hidden = false;
      } else {
        sbomLink.href = "#releases";
        sbomLink.hidden = true;
      }
    }
    const source = documentsPanel.querySelector("[data-release-source-commit]");
    const website = documentsPanel.querySelector("[data-release-website-commit]");
    if (source) source.textContent = payload.sourceCommit;
    if (website) website.textContent = payload.websiteCommit;
    documentsPanel.hidden = false;
  }

  async function init() {
    if (status) {
      status.removeAttribute("data-release-copy");
      status.dataset.releaseStatusKey = "releaseUnavailable";
    }
    applyCopy();
    window.addEventListener("shadowplayer:localechange", (event) => {
      const requested = event.detail?.locale;
      if (!localeCodes.has(requested)) return;
      locale = requested;
      applyCopy();
    });
    const copyTask = loadCopy();
    const [latestRaw, versionRaw, releasesRaw, changesRaw, deploymentRaw, testsRaw] = await Promise.all([
      fetchJson("data/latest-release.json"),
      fetchJson("version.json"),
      fetchJson("data/releases.json"),
      fetchJson("data/changes.json"),
      fetchJson("data/deployment.json"),
      fetchJson("data/tests.json")
    ]);
    const latest = validateRelease(latestRaw);
    const version = validateRelease(versionRaw);
    renderCurrent(latest, versionRaw && version ? { ...version, downloadUrl: versionRaw.downloadUrl, sha256: versionRaw.sha256, linuxAssets: versionRaw.linuxAssets } : null);
    testPayload = testsRaw;
    testsLoaded = true;
    renderTests(testPayload);
    renderHistory(releasesRaw, changesRaw, latest);
    await renderDocuments(deploymentRaw);
    const feedUrl = localUrl("releases.atom");
    if (feedUrl && feedLink && await request(feedUrl, "HEAD", 4500) === true) {
      feedLink.href = feedUrl.href;
      feedLink.hidden = false;
      if (!document.head.querySelector('link[rel="alternate"][type="application/atom+xml"]')) {
        const alternate = document.createElement("link");
        alternate.rel = "alternate";
        alternate.type = "application/atom+xml";
        alternate.title = copy("atomFeed");
        alternate.dataset.releaseCopy = "atomFeed";
        alternate.href = feedUrl.href;
        document.head.append(alternate);
      }
    }
    await copyTask;
    applyCopy();
  }

  void init();
}

// Modified by: OpenAI-Codex_Dev52
// Modified by: OpenAI-Codex_Snapshot110_Web01
// Modified by: OpenAI-Codex_Sync111_Web01
