import { createReadStream } from "node:fs";
import { createServer } from "node:http";
import { readFile, realpath, stat } from "node:fs/promises";
import path from "node:path";
import { chromium, firefox, webkit } from "playwright";

const REPO = "https://github.com/KingsleyHK0323/ShadowPlayer";
const LIVE = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const PREFIX = "/ShadowPlayer/";
const LOCALES = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
// Expected public metadata is independent of the page's rendering code.
const SNAPSHOT_110_LINUX = [
  { kind: "deb", name: "ShadowPlayer_1.1.0_amd64.deb", size: 36046960, sha256: "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf" },
  { kind: "tar", name: "ShadowPlayer_1.1.0_linux-x86_64.tar.gz", size: 49760598, sha256: "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f" },
  { kind: "linuxChecksums", name: "SHA256SUMS-linux-x86_64.txt", size: 200, sha256: "017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3" }
].map((asset) => ({ ...asset, url: REPO + "/releases/download/Snapshot-v1.1.0/" + asset.name }));

const SNAPSHOT_111_WINDOWS = [
  { kind: "setup", name: "ShadowPlayer_1.1.1_x64-setup.exe", size: 145560120, sha256: "1276600bfd384014e0e83ad11eb8cfbc30d1518cac69b6e185fa7ddaa3c60efb" },
  { kind: "msi", name: "ShadowPlayer_1.1.1_x64_en-US.msi", size: 145522688, sha256: "1476632b1b7020e06893c8d0d9f0f10ed75026871f2ae251db06ec50cc3a1ec7" },
  { kind: "checksums", name: "SHA256SUMS.txt", size: 198, sha256: "503f0e13acc277d07e0b9b4c8a923e93724c979bf062d4d1747754055c61cef9" }
].map((asset) => ({ ...asset, url: REPO + "/releases/download/Snapshot-v1.1.1/" + asset.name }));

const SNAPSHOT_111_LINUX = [
  { kind: "deb", name: "ShadowPlayer_1.1.1_amd64.deb", size: 65888130, sha256: "6a92bd79d5286b31653307b1829102f88f9d4b2dcb7d6a771f5a3ca302468451" },
  { kind: "tar", name: "ShadowPlayer_1.1.1_linux-x86_64.tar.gz", size: 86511512, sha256: "9ddfae1b473969205ac9904f3602f6c789f3c1379c6412133044c98075f50c93" },
  { kind: "linuxChecksums", name: "SHA256SUMS-linux-x86_64.txt", size: 200, sha256: "045f14d17c755a6a8d456915a70b400072e4f7ac03fe2118142e052cad3fad3d" }
].map((asset) => ({ ...asset, url: REPO + "/releases/download/Snapshot-v1.1.1/" + asset.name }));

function isSnapshotVersion(seed, version) {
  return seed.latest.tag === "Snapshot-v" + version && seed.latest.version === version
    && seed.latest.channel === "snapshot" && seed.latest.verified === true;
}

function expectedLinuxAssets(seed) {
  const expected = isSnapshotVersion(seed, "1.1.0") ? SNAPSHOT_110_LINUX
    : isSnapshotVersion(seed, "1.1.1") ? SNAPSHOT_111_LINUX : [];
  if (!expected.length || !Array.isArray(seed.version.linuxAssets)
    || seed.version.linuxAssets.length !== expected.length) return [];
  const seen = new Set();
  for (const asset of seed.version.linuxAssets) {
    const pin = expected.find((item) => item.kind === asset?.kind);
    if (!pin || seen.has(asset.kind) || Object.keys(asset).length !== 5
      || !Object.keys(pin).every((key) => asset[key] === pin[key])) return [];
    seen.add(asset.kind);
  }
  return seen.size === expected.length ? expected : [];
}

function verifyPublic111(seed) {
  if (seed.latest.tag !== "Snapshot-v1.1.1") return;
  check(isSnapshotVersion(seed, "1.1.1") && seed.latest.assets.length === SNAPSHOT_111_WINDOWS.length,
    "Snapshot 1.1.1 requires a verified Windows set.");
  for (const pin of SNAPSHOT_111_WINDOWS) {
    const asset = seed.latest.assets.find((item) => item.kind === pin.kind);
    check(asset && Object.keys(pin).every((key) => asset[key] === pin[key]),
      "Snapshot 1.1.1 Windows asset differs at " + pin.kind + ".");
  }
  check(expectedLinuxAssets(seed).length === SNAPSHOT_111_LINUX.length,
    "Snapshot 1.1.1 requires the complete pinned Linux set.");
}
let passed = 0;
const failures = [];

function check(value, reason) {
  if (!value) throw new Error(reason);
}

function within(root, target) {
  const relative = path.relative(root, target);
  return relative === "" || (relative !== ".." && !relative.startsWith(".." + path.sep) && !path.isAbsolute(relative));
}

function isHash(value) { return typeof value === "string" && /^[a-f0-9]{64}$/.test(value); }
function isCommit(value) { return typeof value === "string" && /^[a-f0-9]{40}$/.test(value); }
function isDate(value) { return typeof value === "string" && Number.isFinite(Date.parse(value)); }

function verifyRelease(value, top) {
  check(value && typeof value === "object" && !Array.isArray(value), "Release record must be an object.");
  check(top ? value.schemaVersion === 1 : value.schemaVersion === undefined, "Release row schema is invalid.");
  check(value.available === true && typeof value.verified === "boolean", "Release availability or verification is invalid.");
  check(value.channel === "snapshot" || value.channel === "release", "Release channel is not versioned.");
  check(typeof value.version === "string" && /^\d+\.\d+\.\d+$/.test(value.version), "Release version is invalid.");
  check(value.tag === (value.channel === "snapshot" ? "Snapshot-v" : "v") + value.version, "Release tag, channel, and version disagree.");
  check(value.url === REPO + "/releases/tag/" + encodeURIComponent(value.tag) && isDate(value.publishedAt), "Release link or date is invalid.");
  check(Array.isArray(value.assets) && value.assets.length === (value.verified ? 3 : 1),
    "Expected a verified three-file set or a checksum-only record.");
  const kinds = new Map();
  for (const asset of value.assets) {
    check(asset && ["setup", "msi", "checksums"].includes(asset.kind) && !kinds.has(asset.kind), "Asset kind is invalid or duplicated.");
    const name = asset.kind === "setup" ? "ShadowPlayer_" + value.version + "_x64-setup.exe"
      : asset.kind === "msi" ? "ShadowPlayer_" + value.version + "_x64_en-US.msi" : "SHA256SUMS.txt";
    check(asset.name === name
      && asset.url === REPO + "/releases/download/" + encodeURIComponent(value.tag) + "/" + encodeURIComponent(name)
      && isHash(asset.sha256) && Number.isSafeInteger(asset.size) && asset.size > 0,
    "Asset name, URL, size, or SHA-256 is invalid.");
    kinds.set(asset.kind, asset);
  }
  check(value.verified ? kinds.size === 3 : kinds.size === 1 && kinds.has("checksums"),
    "A required asset is missing or a partial installer was retained.");
  return kinds;
}

function verifySeed(seed) {
  const latestAssets = verifyRelease(seed.latest, true);
  const versionAssets = verifyRelease(seed.version, true);
  for (const key of ["tag", "version", "channel", "url", "publishedAt", "verified"]) {    check(seed.latest[key] === seed.version[key], "version.json differs from latest-release.json at " + key + ".");
  }
  for (const [kind, asset] of latestAssets) {
    const other = versionAssets.get(kind);
    check(other && asset.name === other.name && asset.url === other.url && asset.sha256 === other.sha256 && asset.size === other.size,
      "Version and latest data disagree at " + kind + ".");
  }
  const setup = latestAssets.get("setup");
  check(seed.latest.verified
    ? setup && seed.version.downloadUrl === setup.url && seed.version.sha256 === setup.sha256
    : seed.version.downloadUrl === null && seed.version.sha256 === null,
    "Version download URL or digest does not match the verified setup state.");

  check(seed.releases?.schemaVersion === 1 && Array.isArray(seed.releases.releases) && seed.releases.releases.length > 0,
    "Release history is missing.");
  check(seed.changes?.schemaVersion === 1 && Array.isArray(seed.changes.releases) && seed.changes.releases.length > 0,
    "Change history is missing.");
  const row = seed.releases.releases.find((item) => item.tag === seed.latest.tag);
  check(row, "Latest release is not present in release history.");
  const historyAssets = verifyRelease(row, false);
  for (const key of ["available", "tag", "version", "channel", "url", "publishedAt", "verified"]) {
    check(row[key] === seed.latest[key], "History row disagrees at " + key + ".");
  }
  for (const [kind, asset] of latestAssets) {
    const other = historyAssets.get(kind);
    check(other && asset.name === other.name && asset.url === other.url && asset.sha256 === other.sha256 && asset.size === other.size,
      "History assets disagree at " + kind + ".");
  }
  check(historyAssets.size === latestAssets.size, "History asset count disagrees.");
  const change = seed.changes.releases.find((item) => item.tag === seed.latest.tag);
  check(change && change.url === seed.latest.url && change.publishedAt === seed.latest.publishedAt && isDate(change.publishedAt)
    && typeof change.summary === "string" && change.summary.trim() && Array.isArray(change.commits),
  "Latest release has no matching readable change record.");

  check(seed.tests?.schemaVersion === 1 && seed.tests.available === true && isDate(seed.tests.completedAt)
    && isCommit(seed.tests.commit), "A completed Windows test record is missing.");
  check(["success", "failure", "cancelled", "timed_out", "action_required", "neutral", "skipped", "stale"].includes(seed.tests.conclusion),
    "Windows test conclusion is invalid.");
  for (const key of ["passed", "skipped", "failed"]) {
    check(seed.tests[key] === null || (Number.isSafeInteger(seed.tests[key]) && seed.tests[key] >= 0), "Invalid test count " + key + ".");
  }
  const run = new URL(seed.tests.runUrl);
  check(run.protocol === "https:" && run.origin === "https://github.com"
    && /^\/KingsleyHK0323\/ShadowPlayer\/actions\/runs\/\d+$/.test(run.pathname)
    && !run.username && !run.password && !run.search && !run.hash, "Windows test URL is unsafe.");

  check(seed.deployment?.schemaVersion === 1 && isCommit(seed.deployment.sourceCommit)
    && isCommit(seed.deployment.websiteCommit) && Array.isArray(seed.deployment.documents) && seed.deployment.documents.length > 0,
  "Deployment revisions or documentation list is empty.");
  for (const item of seed.deployment.documents) {
    check(typeof item === "string" && /^docs\/[A-Za-z0-9._/-]+\.md$/.test(item)
      && item.split("/").every((part) => part && part !== "." && part !== ".."), "Unsafe documentation path.");
  }
  check(typeof seed.atom === "string" && seed.atom.includes("<feed") && seed.atom.length > 40, "Atom feed is empty.");
}

async function readJson(root, relative) {
  const safeRoot = await realpath(root);  const candidate = path.resolve(safeRoot, relative);
  check(within(safeRoot, candidate), "Preview path escaped the public output root.");
  const file = await realpath(candidate);
  check(within(safeRoot, file) && (await stat(file)).isFile(), "Preview metadata file is unsafe.");
  return JSON.parse(await readFile(file, "utf8"));
}

async function previewSeed(root) {
  const seed = {
    latest: await readJson(root, "data/latest-release.json"), version: await readJson(root, "version.json"),
    releases: await readJson(root, "data/releases.json"), changes: await readJson(root, "data/changes.json"),
    deployment: await readJson(root, "data/deployment.json"), tests: await readJson(root, "data/tests.json"),
    atom: await readFile(path.join(root, "releases.atom"), "utf8")
  };
  verifySeed(seed);
  verifyPublic111(seed);
  return seed;
}

async function pageJson(page, relative) {
  return page.evaluate(async (name) => {
    const url = new URL(name, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/ShadowPlayer/")) throw new Error("Non-site data URL rejected.");
    const response = await fetch(url.href, {
      mode: "same-origin", credentials: "omit", cache: "no-cache", redirect: "error",
      signal: AbortSignal.timeout(8000)
    });
    if (!response.ok || new URL(response.url).href !== url.href) throw new Error("Fixed same-origin data is unavailable.");
    return response.json();
  }, relative);
}

async function liveSeed(page) {
  const names = ["data/latest-release.json", "version.json", "data/releases.json", "data/changes.json", "data/deployment.json", "data/tests.json"];
  const values = await Promise.all(names.map((name) => pageJson(page, name)));
  const atom = await page.evaluate(async () => {
    const response = await fetch(new URL("releases.atom", location.href), {
      mode: "same-origin", credentials: "omit", cache: "no-cache", redirect: "error",
      signal: AbortSignal.timeout(8000)
    });
    if (!response.ok) throw new Error("Same-origin Atom feed is unavailable.");
    return response.text();
  });
  const seed = { latest: values[0], version: values[1], releases: values[2], changes: values[3], deployment: values[4], tests: values[5], atom };
  verifySeed(seed);
  verifyPublic111(seed);
  return seed;
}

async function messages(page, root) {
  return root
    ? (await readJson(root, "assets/release-strings.json")).messages
    : (await pageJson(page, "assets/release-strings.json?v=snapshot111-1")).messages;
}

function copy(dictionary, locale, key) { return dictionary[locale]?.[key] || dictionary.en?.[key] || key; }

async function guard(context, base) {
  const root = new URL(base);
  await context.route("**/*", async (route) => {
    let url;
    try { url = new URL(route.request().url()); } catch { await route.abort(); return; }
    if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname) || url.username || url.password
      || /\.(?:exe|msi)$/i.test(url.pathname)) await route.abort();
    else await route.continue();
  });
}

async function previewServer(root) {
  const safeRoot = await realpath(root);
  const mime = new Map([[".html", "text/html; charset=utf-8"], [".css", "text/css; charset=utf-8"],    [".js", "text/javascript; charset=utf-8"], [".mjs", "text/javascript; charset=utf-8"],
    [".json", "application/json; charset=utf-8"], [".atom", "application/atom+xml"], [".xml", "application/xml"],
    [".svg", "image/svg+xml"], [".png", "image/png"], [".jpg", "image/jpeg"], [".jpeg", "image/jpeg"],
    [".webp", "image/webp"], [".woff", "font/woff"], [".woff2", "font/woff2"], [".vtt", "text/vtt; charset=utf-8"],
    [".txt", "text/plain; charset=utf-8"], [".md", "text/markdown; charset=utf-8"]]);
  const server = createServer(async (req, res) => {
    if (!["GET", "HEAD"].includes(req.method)) { res.writeHead(405, { allow: "GET, HEAD" }); res.end(); return; }
    let url;
    try { url = new URL(req.url || "/", "http://127.0.0.1"); } catch { res.writeHead(400); res.end(); return; }
    if (url.hostname !== "127.0.0.1" || !url.pathname.startsWith(PREFIX)) { res.writeHead(404); res.end(); return; }
    let parts;
    try {
      const suffix = url.pathname.slice(PREFIX.length);
      parts = (suffix ? suffix.split("/") : ["index.html"]).map((part) => decodeURIComponent(part));
    } catch { res.writeHead(400); res.end(); return; }
    if (parts.some((part) => !part || part === "." || part === ".." || part.includes("/") || part.includes("\\") || /[\u0000-\u001f]/.test(part))) {
      res.writeHead(403); res.end(); return;
    }
    const target = path.resolve(safeRoot, ...parts);
    if (!within(safeRoot, target) || /\.(?:exe|msi)$/i.test(target)) { res.writeHead(403); res.end(); return; }
    try {
      const file = await realpath(target);
      const info = await stat(file);
      if (!within(safeRoot, file) || !info.isFile()) throw new Error("Unsafe public file.");
      res.writeHead(200, { "content-type": mime.get(path.extname(file).toLowerCase()) || "application/octet-stream",
        "content-length": info.size, "cache-control": "no-store", "x-content-type-options": "nosniff" });
      if (req.method === "HEAD") { res.end(); return; }
      const stream = createReadStream(file);
      stream.on("error", () => res.destroy());
      stream.pipe(res);
    } catch { res.writeHead(404); res.end(); }
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => { server.removeListener("error", reject); resolve(); });
  });
  const address = server.address();
  check(address && typeof address === "object", "Loopback preview server did not bind.");
  return { server, base: "http://127.0.0.1:" + address.port + PREFIX };
}

async function assertView(page, seed, dictionary, base, label) {
  const expectsFinalStatus = seed.latest.channel === "snapshot"
    || (seed.latest.channel === "release" && seed.latest.tag === "v1.0.0" && seed.latest.version === "1.0.0");
  try {
    await page.waitForFunction(() => ["[data-release-current]", "[data-release-tests]", "[data-release-history]", "[data-release-documents]", "[data-release-feed]", "[data-release-sbom]"]
      .every((selector) => { const node = document.querySelector(selector); return node && !node.hidden; }), null, { timeout: 18000 });
  } catch (error) {
    const state = await page.evaluate(() => ({
      nodes: Object.fromEntries(["current", "tests", "history", "documents", "feed", "sbom"].map((key) => {
        const node = document.querySelector("[data-release-" + key + "]");
        return [key, node ? (node.hidden ? "hidden" : "shown") : "missing"];
      })),
      status: document.querySelector("[data-release-status]")?.textContent.trim() || ""
    })).catch(() => null);
    throw new Error(label + ": release readiness wait failed; " + JSON.stringify(state) + "; " + String(error));
  }
  const view = await page.evaluate(() => {
    const current = document.querySelector("[data-release-current]");
    const tests = document.querySelector("[data-release-tests]");
    const finalStatus = current.querySelector("[data-release-final-status]");
    const docs = document.querySelector("[data-release-documents]");
    const counts = {};    for (const node of tests.querySelectorAll("[data-release-test-count]")) counts[node.dataset.releaseTestCount] = {
      text: node.textContent.trim(), hidden: node.closest("div").hidden
    };
    return {
      locale: document.documentElement.lang,
      status: document.querySelector("[data-release-status]").textContent.trim(),
      tag: current.querySelector("[data-release-tag]").textContent.trim(),
      version: current.querySelector("[data-release-version]").textContent.trim(),
      versionHidden: current.querySelector("[data-release-version]").hidden,
      snapshotTitle: [...(current.querySelector("[data-release-assets]")?.children || [])]
        .filter((node) => node.tagName === "H4" && node.getClientRects().length)
        .map((node) => node.textContent.trim()).join(" "),
      assetNoticeVisible: Boolean(document.querySelector("[data-release-assets-unavailable]")?.getClientRects().length),
      assetNoticeText: document.querySelector("[data-release-assets-unavailable]")?.textContent.trim() || "",
      assetAreaVisible: Boolean(document.querySelector("[data-release-assets]")?.getClientRects().length),
      finalStatusVisible: Boolean(finalStatus && !finalStatus.hidden && finalStatus.getClientRects().length),
      finalStatusText: finalStatus?.textContent.trim() || "",
      freshVisible: Boolean(current.querySelector("[data-release-fresh-only]")?.getClientRects().length),
      freshText: current.querySelector("[data-release-fresh-only]")?.textContent.trim() || "",
      upgradeVisible: Boolean(current.querySelector("[data-release-upgrade-backup]")?.getClientRects().length),
      upgradeText: current.querySelector("[data-release-upgrade-backup]")?.textContent.trim() || "",
      linuxVisible: Boolean(current.querySelector("[data-release-linux]")?.getClientRects().length),
      linuxHeading: current.querySelector('[data-release-linux] [data-release-copy="linuxDownloads"]')?.textContent.trim() || "",
      linuxAssets: [...current.querySelectorAll("[data-release-linux-asset]")].map((a) => ({
        kind: a.dataset.kind, href: a.href, name: a.getAttribute("download"),
        displayName: a.querySelector(".release-asset-name")?.textContent.trim() || "",
        dir: a.querySelector(".release-asset-name")?.dir || "",
        sha: a.closest("li")?.querySelector("[data-release-linux-sha256]")?.textContent.trim() || "",
        checksumLabel: a.querySelector('[data-release-copy="linuxChecksums"]')?.textContent.trim() || ""
      })),
      channel: current.querySelector("[data-release-channel]").textContent.trim(),
      releaseUrl: current.querySelector("[data-release-url]").href,
      assets: [...document.querySelectorAll("[data-release-asset]")].map((a) => {
        const filename = a.querySelector(".release-asset-name");
        return {
          kind: a.dataset.kind, href: a.href, name: a.getAttribute("download"),
          displayName: filename?.textContent.trim() || "", displayNameDir: filename?.dir || "",
          displayNameVisible: Boolean(filename && filename.getClientRects().length),
          displayNameFont: filename ? getComputedStyle(filename).fontFamily.toLowerCase() : "",
          displayNameSelectable: filename ? getComputedStyle(filename).userSelect === "text" : false,
          displayNameOverflow: filename ? filename.scrollWidth > filename.clientWidth : true,
          sha: a.closest("li")?.querySelector(".release-digest code")?.textContent.trim() || ""
        };
      }),
      testsUnavailable: tests.querySelector("[data-release-tests-unavailable]").hidden,
      conclusion: tests.querySelector("[data-release-test-conclusion]").textContent.trim(),
      conclusionHidden: tests.querySelector("[data-release-test-outcome]").hidden,
      conclusionLabel: tests.querySelector('[data-release-test-outcome] [data-release-copy="ciConclusion"]').textContent.trim(),
      pythonLabel: tests.querySelector("[data-release-python-heading]").textContent.trim(),
      pythonHidden: tests.querySelector("[data-release-python-heading]").hidden,
      testCommit: tests.querySelector("[data-release-test-commit]").textContent.trim(),
      testCommitHidden: tests.querySelector("[data-release-test-revision]").hidden,
      runUrl: tests.querySelector("[data-release-test-run]").href,
      runHidden: tests.querySelector("[data-release-test-run]").hidden,
      completed: tests.querySelector("[data-release-tests-completed]").dateTime,
      counts,
      history: [...document.querySelectorAll("[data-release-history-items] .release-history-item h3 a")].map((a) => a.textContent.trim()),
      docCount: docs.querySelectorAll("[data-release-document-list] a").length, docHrefs: [...docs.querySelectorAll("[data-release-document-list] a")].map((a) => a.href),
      source: docs.querySelector("[data-release-source-commit]").textContent.trim(),
      website: docs.querySelector("[data-release-website-commit]").textContent.trim(),
      sbom: docs.querySelector("[data-release-sbom]").href,
      feed: document.querySelector("[data-release-feed]").href,
      alternate: document.querySelector('link[rel="alternate"][type="application/atom+xml"]')?.href || "",
      fallback: document.querySelector("[data-release-fallback]").href,
      legacy: document.querySelector("[data-release-legacy]").href
    };
  });
  const locale = LOCALES.includes(view.locale) ? view.locale : "en";
  check(view.status === "" && view.tag === seed.latest.tag && view.version === seed.latest.version && !view.versionHidden,
    label + ": visible release status/tag/version is missing or mismatched.");
  const channel = "channel" + seed.latest.channel[0].toUpperCase() + seed.latest.channel.slice(1);
  check(view.channel === copy(dictionary, locale, channel) && view.releaseUrl === seed.latest.url, label + ": channel or release URL differs.");
  check(view.assets.length === (seed.latest.verified ? 3 : 0)
    && view.assetAreaVisible === seed.latest.verified && view.assetNoticeVisible === !seed.latest.verified
    && (seed.latest.verified || view.assetNoticeText === copy(dictionary, locale, "assetsUnavailable")),
    label + ": download visibility or checksum-only notice differs.");
  check(view.finalStatusVisible === expectsFinalStatus && (!expectsFinalStatus || view.finalStatusText.trim()),
    label + ": prototype status does not match the snapshot or known v1.0.0 release.");
  for (const item of view.assets) {
    const expected = seed.latest.assets.find((asset) => asset.kind === item.kind);
    check(expected && item.href === expected.url && item.name === expected.name && item.displayName === expected.name
      && item.displayNameDir === "ltr" && item.displayNameVisible && item.displayNameFont.includes("monospace")
      && item.displayNameSelectable && !item.displayNameOverflow && item.sha === expected.sha256,
      label + ": visible asset name, URL, or digest differs from metadata.");
  }
  const linux = expectedLinuxAssets(seed);
  const fresh = isSnapshotVersion(seed, "1.1.0");
  check(view.snapshotTitle === (isSnapshotVersion(seed, "1.1.1") ? "Snapshot Version 1.1.1" : ""),
    label + ": snapshot download title differs.");
  const upgrade = isSnapshotVersion(seed, "1.1.1");
  check(view.freshVisible === fresh && view.freshText === (fresh ? copy(dictionary, locale, "freshOnly") : ""),
    label + ": Windows fresh-install notice differs.");
  check(view.upgradeVisible === upgrade && view.upgradeText === (upgrade ? copy(dictionary, locale, "upgradeBackup") : ""),
    label + ": Windows upgrade backup notice differs.");
  check(view.linuxVisible === (linux.length > 0) && view.linuxAssets.length === linux.length
    && view.linuxHeading === (linux.length ? copy(dictionary, locale, "linuxDownloads") : ""),
    label + ": Linux download group visibility or heading differs.");
  for (const expected of linux) {
    const item = view.linuxAssets.find((asset) => asset.kind === expected.kind);
    check(item && item.href === expected.url && item.name === expected.name && item.displayName === expected.name
      && item.dir === "ltr" && item.sha === expected.sha256
      && item.checksumLabel === (expected.kind === "linuxChecksums" ? copy(dictionary, locale, "linuxChecksums") : ""),
      label + ": Linux asset, digest, or label differs for " + expected.kind + ".");
  }
  const conclusionKeys = new Map([["success", "ciSuccess"], ["failure", "ciFailure"], ["cancelled", "ciCancelled"],
    ["timed_out", "ciTimedOut"], ["action_required", "ciActionRequired"], ["neutral", "ciNeutral"],
    ["skipped", "ciSkipped"], ["stale", "ciStale"]]);
  const conclusionKey = conclusionKeys.get(seed.tests.conclusion);
  const result = conclusionKey ? copy(dictionary, locale, conclusionKey) : "";
  check(view.conclusionLabel === copy(dictionary, locale, "ciConclusion") && view.pythonLabel === copy(dictionary, locale, "pythonCounts"),
    label + ": Windows CI and Python labels differ.");
  check(view.testsUnavailable && view.conclusion === result && view.conclusionHidden === !conclusionKey
    && !view.testCommitHidden && view.testCommit === seed.tests.commit && !view.runHidden
    && view.pythonHidden === ["passed", "skipped", "failed"].every((key) => seed.tests[key] === null)
    && view.runUrl === seed.tests.runUrl && view.completed === seed.tests.completedAt, label + ": Windows test record is empty or mismatched.");
  const expectedCounts = await page.evaluate(({ counts, locale }) => Object.fromEntries(
    ["passed", "skipped", "failed"].map((key) => {
      const value = counts[key];
      return [key, { hidden: value === null, text: value === null ? "" : new Intl.NumberFormat(locale).format(value) }];
    })
  ), { counts: { passed: seed.tests.passed, skipped: seed.tests.skipped, failed: seed.tests.failed }, locale });
  for (const key of ["passed", "skipped", "failed"]) {
    const expected = expectedCounts[key];
    check(view.counts[key] && view.counts[key].hidden === expected.hidden
      && view.counts[key].text === expected.text, label + ": test count " + key + " is mismatched.");
  }
  const history = seed.releases.releases.filter((release) => seed.changes.releases.some((item) => item.tag === release.tag))
    .sort((a, b) => Date.parse(b.publishedAt) - Date.parse(a.publishedAt)).slice(0, 5).map((release) => release.tag);
  check(history.length > 0 && JSON.stringify(view.history) === JSON.stringify(history), label + ": rendered history differs from JSON.");
  check(view.docCount > 0 && view.docHrefs.length === view.docCount && view.docHrefs.every((href) => seed.deployment.documents.some((item) => new URL(item, base).href === href)) && view.source === seed.deployment.sourceCommit && view.website === seed.deployment.websiteCommit
    && view.sbom === new URL("docs/sbom.cdx.json", base).href, label + ": documentation or SBOM is missing.");
  check(view.feed === new URL("releases.atom", base).href && view.alternate === view.feed, label + ": Atom link is missing.");
  check(view.fallback === REPO + "/releases/latest" && view.legacy === REPO + "/releases/tag/v1.0.0", label + ": safe fallback changed.");
}

async function assertSbomDocumentLink(page, base, label) {
  const expected = new URL("docs/sbom.cdx.json", base).href;
  const link = page.locator("[data-release-sbom]");
  check(await link.count() === 1 && await link.getAttribute("href") === expected,
    label + ": SBOM link is not a site-local file.");
  const responsePromise = page.waitForResponse((response) => response.url() === expected, { timeout: 15000 });
  await link.click();
  const response = await responsePromise;
  check(response.status() === 200 && response.url() === expected && response.request().redirectedFrom() === null,
    label + ": SBOM did not return a direct HTTP 200.");
  const contentType = (response.headers()["content-type"] || "").toLowerCase();
  check(contentType.includes("application/json"), label + ": SBOM response is not JSON.");
  let sbom;
  try { sbom = await response.json(); } catch { throw new Error(label + ": SBOM response is not valid JSON."); }
  check(sbom && sbom.bomFormat === "CycloneDX" && sbom.specVersion === "1.6" && Array.isArray(sbom.components),
    label + ": clicked SBOM link did not return a CycloneDX 1.6 document.");
}

async function layoutLocaleAndKeys(page, seed, dictionary, base, label) {
  const expectsFinalStatus = seed.latest.channel === "snapshot"
    || (seed.latest.channel === "release" && seed.latest.tag === "v1.0.0" && seed.latest.version === "1.0.0");
  for (const size of [{ width: 320, height: 568 }, { width: 390, height: 844 }, { width: 568, height: 320 }, { width: 1280, height: 800 }]) {
    await page.setViewportSize(size);
    const heroLink = page.locator(".release-hero-link");
    const mobile = size.width <= 639;
    check(await heroLink.isVisible() === mobile, label + ": release shortcut visibility differs.");
    if (mobile) {
      const box = await heroLink.boundingBox();
      const target = await heroLink.evaluate((link) => {
        const url = new URL(link.href);
        return url.origin === location.origin && url.pathname === location.pathname && url.hash === "#releases";
      });
      check(box && box.height >= 44 && target,
        label + ": mobile release shortcut is not usable.");
    }
    await page.locator("#releases").scrollIntoViewIfNeeded();
    const width = await page.evaluate(() => [document.documentElement.clientWidth, document.documentElement.scrollWidth]);
    check(width[0] > 0 && width[1] <= width[0], label + ": horizontal overflow at " + size.width + "px.");
    await assertView(page, seed, dictionary, base, label + " " + size.width + "px");
  }
  const picker = page.locator("#locale-select");
  check(await picker.count() === 1, label + ": language picker is missing.");
  await picker.selectOption("ar");
  await page.waitForFunction(() => document.documentElement.lang === "ar" && document.documentElement.dir === "rtl", null, { timeout: 8000 });
  await assertView(page, seed, dictionary, base, label + " Arabic");
  const rtlFiles = await page.locator("[data-release-asset] .release-asset-name").evaluateAll((nodes) => nodes.map((node) => ({
    text: node.textContent.trim(), dir: node.dir, visible: Boolean(node.getClientRects().length)
  })));
  const rtlLinux = await page.locator("[data-release-linux-asset] .release-asset-name").evaluateAll((nodes) => nodes.map((node) => ({
    text: node.textContent.trim(), dir: node.dir, visible: Boolean(node.getClientRects().length)
  })));
  const expectedLinux = expectedLinuxAssets(seed);
  check(rtlLinux.length === expectedLinux.length && rtlLinux.every((file) => file.dir === "ltr" && file.visible
    && expectedLinux.some((asset) => asset.name === file.text)), label + ": Arabic Linux filenames are wrong.");
  check((await page.locator("#release-heading").textContent())?.trim() === copy(dictionary, "ar", "sectionHeading")
    && (await page.locator("[data-release-tag]").textContent())?.trim() === seed.latest.tag
    && await page.locator("[data-release-asset]").count() === (seed.latest.verified ? 3 : 0)
    && (await page.locator("[data-release-final-status]").isVisible()) === expectsFinalStatus
    && rtlFiles.length === (seed.latest.verified ? 3 : 0) && rtlFiles.every((file) => file.dir === "ltr" && file.visible
      && seed.latest.assets.some((asset) => asset.name === file.text)), label + ": Arabic UI, filenames, or release values are wrong.");
  await page.setViewportSize({ width: 320, height: 568 });
  const rtlHero = page.locator(".release-hero-link");
  check(await rtlHero.isVisible() && (await rtlHero.textContent()).trim() === copy(dictionary, "ar", "sectionHeading"),
    label + ": Arabic release shortcut is missing.");
  await rtlHero.focus();
  await page.keyboard.press("Enter");
  check(await page.evaluate(() => location.hash === "#releases"), label + ": release shortcut did not navigate.");
  await page.setViewportSize({ width: 1280, height: 800 });
  await picker.selectOption("en");
  await page.waitForFunction(() => document.documentElement.lang === "en" && document.documentElement.dir !== "rtl", null, { timeout: 8000 });
  await page.locator("[data-release-fallback]").focus();
  await page.keyboard.press("Tab");
  const focus = await page.evaluate(() => ({
    within: Boolean(document.activeElement?.closest("#releases")),    visible: Boolean(document.activeElement?.getClientRects().length),
    ring: Boolean(document.activeElement?.matches(":focus-visible"))
  }));
  check(focus.within && focus.visible && focus.ring, label + ": keyboard focus is not visibly usable in releases.");
}

async function failureCase(browser, base, name, overrides, expectCurrent, baseline = {}) {
  const context = await browser.newContext({ acceptDownloads: false });
  try {
    await guard(context, base);
    const page = await context.newPage();
    const responses = { ...baseline, ...overrides };
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      const root = new URL(base);
      const key = url.pathname.slice(root.pathname.length);
      if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname) || route.request().method() !== "GET"
        || !Object.prototype.hasOwnProperty.call(responses, key)) { await route.fallback(); return; }
      const value = responses[key];
      await route.fulfill(value === null ? { status: 404, contentType: "application/json", body: "{}" }
        : { status: 200, contentType: "application/json; charset=utf-8", body: JSON.stringify(value) });
    });
    await page.goto(base, { waitUntil: "domcontentloaded", timeout: 20000 });
    await page.waitForFunction((showCurrent) => {
      const current = document.querySelector("[data-release-current]");
      const status = document.querySelector("[data-release-status]");
      const notice = document.querySelector("[data-release-assets-unavailable]");
      return showCurrent ? Boolean(current && !current.hidden && notice && !notice.hidden)
        : Boolean(status && status.textContent.trim());
    }, expectCurrent, { timeout: 10000 });
    check(await page.locator("[data-release-asset]").count() === 0, name + ": unsafe download links remained visible.");
    check(await page.locator("[data-release-fallback]").isVisible()
      && await page.locator("[data-release-fallback]").getAttribute("href") === REPO + "/releases/latest",
    name + ": safe fallback is missing.");
    passed += 1;
    console.log("PASS " + name);
  } catch (error) {
    failures.push(name + ": " + (error instanceof Error ? error.message : String(error)));
  } finally { await context.close(); }
}

async function conclusionCases(browser, base, seed, dictionary) {
  const cases = [
    { name: "failed CI with passing Python counts", conclusion: "failure", passed: 2996, skipped: 39, failed: 0 },
    { name: "unavailable conclusion and counts", conclusion: null, passed: null, skipped: null, failed: null }
  ];
  for (const { name, ...values } of cases) {
    const context = await browser.newContext({ acceptDownloads: false });
    try {
      await guard(context, base);
      const page = await context.newPage();
      const tests = { ...seed.tests, ...values, commit: seed.tests.commit === "a".repeat(40) ? "b".repeat(40) : "a".repeat(40) };
      await page.route("**/data/tests.json", (route) => route.fulfill({
        status: 200, contentType: "application/json; charset=utf-8", body: JSON.stringify(tests)
      }));
      await page.goto(base, { waitUntil: "domcontentloaded", timeout: 20000 });
      await assertView(page, { ...seed, tests }, dictionary, base, name);
      await layoutLocaleAndKeys(page, { ...seed, tests }, dictionary, base, name);
    } finally { await context.close(); }
  }
}

function previewReleaseState(seed, complete) {
  const result = structuredClone(seed);
  const latest = result.latest;
  const sums = latest.assets.find((asset) => asset.kind === "checksums");
  check(sums, "Preview requires a verified checksum record.");
  const installer = (kind, name, hash) => ({
    kind, name, size: 1234, sha256: hash.repeat(64),
    url: REPO + "/releases/download/" + encodeURIComponent(latest.tag) + "/" + encodeURIComponent(name)
  });
  // Synthetic installer metadata is confined to the loopback preview. No files are downloaded.
  const pinned = latest.tag === "Snapshot-v1.1.1" && latest.version === "1.1.1" && latest.channel === "snapshot";
  const assets = complete ? (pinned ? structuredClone(SNAPSHOT_111_WINDOWS) : [
    installer("setup", "ShadowPlayer_" + latest.version + "_x64-setup.exe", "a"),
    installer("msi", "ShadowPlayer_" + latest.version + "_x64_en-US.msi", "b"), sums
  ]) : [sums];
  latest.verified = complete;
  latest.assets = assets;
  Object.assign(result.version, { verified: complete, assets, downloadUrl: complete ? assets[0].url : null,
    sha256: complete ? assets[0].sha256 : null });
  const row = result.releases.releases.find((item) => item.tag === latest.tag);
  check(row, "Preview history row is missing.");
  Object.assign(row, { verified: complete, assets });
  verifySeed(result);
  if (complete && pinned) verifyPublic111(result);
  return result;
}

// Build isolated metadata fixtures without requesting or downloading release assets.
function previewSnapshotState(seed, version = "1.1.0") {
  const result = previewReleaseState(seed, true);
  const latest = result.latest;
  const oldTag = latest.tag;
  const row = result.releases.releases.find((item) => item.tag === oldTag);
  const change = result.changes.releases.find((item) => item.tag === oldTag);
  check(row && change, "Snapshot preview requires matching history and changes.");
  const tag = "Snapshot-v" + version;
  const assets = version === "1.1.1" ? structuredClone(SNAPSHOT_111_WINDOWS) : latest.assets.map((asset) => {
    const name = asset.kind === "setup" ? "ShadowPlayer_" + version + "_x64-setup.exe"
      : asset.kind === "msi" ? "ShadowPlayer_" + version + "_x64_en-US.msi" : "SHA256SUMS.txt";
    const hash = asset.kind === "setup" ? "a" : asset.kind === "msi" ? "b" : "c";
    return { ...asset, name, size: 1234, sha256: hash.repeat(64), url: REPO + "/releases/download/" + tag + "/" + name };
  });
  Object.assign(latest, { tag, version, channel: "snapshot", url: REPO + "/releases/tag/" + tag, assets });
  const { schemaVersion, ...historyFields } = latest;
  Object.assign(row, historyFields);
  Object.assign(change, { tag, url: latest.url, publishedAt: latest.publishedAt });
  result.releases.releases = result.releases.releases.filter((item) => item === row || item.tag !== tag);
  result.changes.releases = result.changes.releases.filter((item) => item === change || item.tag !== tag);
  const setup = assets.find((asset) => asset.kind === "setup");
  Object.assign(result.version, historyFields, {
    schemaVersion, downloadUrl: setup.url, sha256: setup.sha256,
    linuxAssets: structuredClone(version === "1.1.1" ? SNAPSHOT_111_LINUX : SNAPSHOT_110_LINUX)
  });
  verifySeed(result);
  if (version === "1.1.1") verifyPublic111(result);
  return result;
}

async function snapshotPlatformCases(browser, base, seed, dictionary) {
  const historical = previewSnapshotState(seed, "1.1.0");
  const full = previewSnapshotState(seed, "1.1.1");
  await previewStateCase(browser, base, historical, dictionary, "preview snapshot 1.1.0 fresh install");
  await previewStateCase(browser, base, full, dictionary, "preview snapshot 1.1.1 upgrade backup");
  const cases = [
    ["preview linux missing", (value) => { delete value.version.linuxAssets; }],
    ["preview linux partial", (value) => { value.version.linuxAssets.pop(); }],
    ["preview linux digest", (value) => { value.version.linuxAssets[0].sha256 = "f".repeat(64); }],
    ["preview linux URL", (value) => { value.version.linuxAssets[0].url = "https://example.invalid/ShadowPlayer.deb"; }],
    ["preview linux kind", (value) => { value.version.linuxAssets[0].kind = "tar"; }],
    ["preview linux size", (value) => { value.version.linuxAssets[1].size += 1; }],
    ["preview linux extra field", (value) => { value.version.linuxAssets[0].unexpected = true; }],
    ["preview linux old version", (value) => { value.version.linuxAssets = structuredClone(SNAPSHOT_110_LINUX); }]
  ];
  for (const [name, mutate] of cases) {
    const invalid = structuredClone(full);
    mutate(invalid);
    await previewStateCase(browser, base, invalid, dictionary, name);
  }
  await previewStateCase(browser, base, previewSnapshotState(seed, "1.1.2"), dictionary, "preview other snapshot");
  await previewStateCase(browser, base, previewReleaseState(full, false), dictionary, "preview snapshot checksum only");
  for (const kind of ["setup", "msi", "checksums"]) {
    const invalid = structuredClone(full);
    const assets = structuredClone(invalid.latest.assets);
    const pin = assets.find((asset) => asset.kind === kind);
    check(pin, "Missing synthetic Windows asset.");
    pin.sha256 = pin.sha256 === "f".repeat(64) ? "e".repeat(64) : "f".repeat(64);
    invalid.latest.assets = assets;
    const row = invalid.releases.releases.find((item) => item.tag === invalid.latest.tag);
    check(row, "Missing synthetic Windows history.");
    row.assets = structuredClone(assets);
    invalid.version.assets = structuredClone(assets);
    if (kind === "setup") invalid.version.sha256 = pin.sha256;
    await failureCase(browser, base, "preview Windows " + kind + " digest", metadataOverrides(invalid), true);
  }
}
function metadataOverrides(seed) {
  return { "data/latest-release.json": seed.latest, "version.json": seed.version, "data/releases.json": seed.releases, "data/changes.json": seed.changes };
}

async function previewStateCase(browser, base, seed, dictionary, name) {
  const context = await browser.newContext({ acceptDownloads: false });
  const pageErrors = [];
  try {
    console.log("START " + name);
    await guard(context, base);
    const page = await context.newPage();
    const responses = metadataOverrides(seed);
    // Capture page failures alongside the case name if readiness fails.
    page.on("pageerror", (error) => pageErrors.push(String(error)));
    page.on("requestfailed", (request) => pageErrors.push(request.method() + " " + new URL(request.url()).pathname + ": " + (request.failure()?.errorText || "failed")));
    const root = new URL(base);
    await page.route("**/*", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const key = url.pathname.slice(root.pathname.length);
      if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname) || request.method() !== "GET"
        || !Object.prototype.hasOwnProperty.call(responses, key)) { await route.fallback(); return; }
      await route.fulfill({ status: 200, contentType: "application/json; charset=utf-8", body: JSON.stringify(responses[key]) });
    });
    await page.goto(base, { waitUntil: "domcontentloaded", timeout: 20000 });
    await assertView(page, seed, dictionary, base, name);
    await layoutLocaleAndKeys(page, seed, dictionary, base, name);
    passed += 1;
    console.log("PASS " + name);
  } catch (error) {
    throw new Error(name + ": " + String(error) + "; page errors: " + JSON.stringify(pageErrors.slice(-8)));
  } finally { await context.close(); }
}

async function failureCases(browser, base, seed) {
  const full = previewReleaseState(seed, true);
  const baseline = metadataOverrides(full);
  const run = (name, overrides, current) => failureCase(browser, base, name, overrides, current, baseline);
  await run("preview missing latest", { "data/latest-release.json": null }, false);
  await run("preview missing version", { "version.json": null }, true);
  const mismatch = structuredClone(full.version);
  mismatch.sha256 = mismatch.sha256 === "f".repeat(64) ? "e".repeat(64) : "f".repeat(64);
  await run("preview contradictory hash", { "version.json": mismatch }, true);
  const wrong = structuredClone(full.latest);
  wrong.assets[0].url = "https://example.invalid/untrusted-installer.exe";
  await run("preview wrong URL", { "data/latest-release.json": wrong }, false);
  const partial = structuredClone(full.latest);
  partial.assets = partial.assets.filter((asset) => asset.kind !== "msi");
  await run("preview incomplete verified set", { "data/latest-release.json": partial }, true);
  const unknown = { ...structuredClone(full.latest), tag: "latest", version: null, channel: "unknown",
    url: REPO + "/releases", assets: [], verified: false };
  await run("preview untrusted version",
    { "data/latest-release.json": unknown, "version.json": { ...unknown, downloadUrl: null, sha256: null } }, true);
}
async function runEngine(name, type, base, root, seed) {
  let browser;
  let dict;
  try {
    browser = await type.launch(root ? { channel: "chrome", headless: true } : { headless: true });
    const context = await browser.newContext({ acceptDownloads: false });
    try {
      await guard(context, base);
      const page = await context.newPage();
      await page.goto(base, { waitUntil: "domcontentloaded", timeout: 20000 });
      const data = root ? seed : await liveSeed(page);
      dict = root ? (await readJson(root, "assets/release-strings.json")).messages
        : (await pageJson(page, "assets/release-strings.json?v=snapshot111-1")).messages;
      check(dict && dict.en, name + ": release translations are missing.");
      await assertView(page, data, dict, base, name);
      await layoutLocaleAndKeys(page, data, dict, base, name);
      await assertSbomDocumentLink(page, base, name);
      if (root) await conclusionCases(browser, base, data, dict);
      passed += 1;
      console.log("PASS " + name + " release, downloads, tests, history, docs, Atom, responsive layout, locale, keyboard");
    } finally { await context.close(); }
    if (root) {
      await previewStateCase(browser, base, previewReleaseState(seed, true), dict, "preview complete set");
      await previewStateCase(browser, base, previewReleaseState(seed, false), dict, "preview checksum only");
      await snapshotPlatformCases(browser, base, seed, dict);
      await failureCases(browser, base, seed);
    }
  } catch (error) {
    failures.push(name + ": " + (error instanceof Error ? error.message : String(error)));
  } finally { if (browser) await browser.close(); }
}

async function main() {
  const mode = process.argv[2];
  check((mode === "preview" || mode === "published") && process.argv.length === 3,
    "Usage: node check-releases.mjs preview|published");
  let base = LIVE;
  let root = null;
  let seed = null;
  let server = null;
  if (mode === "preview") {
    root = await realpath(process.cwd());
    await readFile(path.join(root, "index.html"), "utf8");
    seed = await previewSeed(root);
    const local = await previewServer(root);
    base = local.base;
    server = local.server;
  }
  try {
    const engines = mode === "preview" ? [["Chromium", chromium]]
      : [["Chromium", chromium], ["Firefox", firefox], ["WebKit", webkit]];
    for (const [name, type] of engines) await runEngine(name, type, base, root, seed);
    if (failures.length) throw new Error(failures.join("\n"));
    console.log("PASS check-releases " + mode + ": " + passed + " checks");
  } finally {
    if (server) await new Promise((resolve) => server.close(resolve));
  }
}

try {
  await main();
} catch (error) {
  console.error("FAIL check-releases: " + (error instanceof Error ? error.message : String(error)));
  process.exitCode = 1;
}

// OpenAI-Codex_Website01QA

// Modified by: OpenAI-Codex_Dev52
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_Snap110Browser01
// Modified by: OpenAI-Codex_Snap110Browser02

// Modified by: OpenAI-Codex_snapshot110_qa
// Modified by: OpenAI-Codex_Website02
// Modified by: OpenAI-Codex_Website02_Preview02
