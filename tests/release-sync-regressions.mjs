import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const [html, releaseScript, browserScript, css, stringsText, ownSource] = await Promise.all([
  readFile(path.join(root, "index.html"), "utf8"),
  readFile(path.join(root, "assets", "releases.mjs"), "utf8"),
  readFile(path.join(root, ".github", "playwright", "check-releases.mjs"), "utf8"),
  readFile(path.join(root, "assets", "releases.css"), "utf8"),
  readFile(path.join(root, "assets", "release-strings.json"), "utf8"),
  readFile(fileURLToPath(import.meta.url), "utf8")
]);
const payload = JSON.parse(stringsText);
const messages = payload.messages;
const locales = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const keys = ["sectionHeading", "sectionIntro", "latestRelease", "published", "channelRelease", "channelSnapshot",
  "channelLegacy", "channelUnknown", "downloads", "setupAsset", "msiAsset", "checksumsAsset", "sha256",
  "assetsUnavailable", "testsHeading", "testsUnavailable", "passed", "skipped", "failed", "viewTestRun",
  "updatesHeading", "atomFeed", "docsHeading", "openRelease", "releaseUnavailable", "sourceRevision",
  "websiteRevision", "sbomNotice", "notFinalRelease",
  "ciConclusion", "pythonCounts", "ciSuccess", "ciFailure", "ciCancelled", "ciTimedOut", "ciActionRequired", "ciNeutral", "ciSkipped", "ciStale",
  "freshOnly", "upgradeBackup", "linuxDownloads", "linuxChecksums"];
let passed = 0;

function test(name, action) {
  action();
  passed += 1;
  console.log("PASS " + name);
}

test("one release section and useful no-JavaScript fallbacks", () => {
  assert.equal((html.match(/data-release-library(?:\s|>)/g) || []).length, 1);
  assert.match(html, /id="releases"[^>]*data-release-library/);
  for (const value of [
    'data-release-fallback href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest"',
    'data-release-legacy href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0"',
    'data-release-feed href="#releases" hidden',
    'data-release-sbom href="#releases" hidden'
  ]) assert.ok(html.includes(value), "Missing static link: " + value);
  for (const marker of ["data-release-status", "data-release-current", "data-release-assets", "data-release-asset-list",
    "data-release-tests", "data-release-test-run", "data-release-history", "data-release-history-items",
    "data-release-documents", "data-release-document-list"]) assert.ok(html.includes(marker), "Missing UI marker " + marker);
});

test("site-local feed and SBOM links stay hidden until HEAD verifies them", () => {
  for (const value of ['const sbomLink = page.querySelector("[data-release-sbom]")', 'const sbomUrl = localUrl("docs/sbom.cdx.json")', 'sbomUrl ? request(sbomUrl, "HEAD", 4500)', 'sbomAvailable === true', 'sbomLink.href = sbomUrl.href', 'sbomLink.hidden = false', 'await request(feedUrl, "HEAD", 4500) === true', 'feedLink.href = feedUrl.href']) {
    assert.ok(releaseScript.includes(value), "Missing verified local link rule " + value);
  }
});

test("release JavaScript and CSS share a cache revision", () => {
  const js = html.match(/src="assets\/releases\.mjs\?v=([^"]+)"/);
  const style = html.match(/href="assets\/releases\.css\?v=([^"]+)"/);
  assert.ok(js && style);
  assert.equal(js[1], style[1]);
  assert.ok(css.includes(".release-library"));
});

test("download names and release qualification have English fallbacks", () => {
  assert.ok(html.includes('data-release-copy="sectionIntro">Downloads are checked against SHA-256. This does not verify a publisher signature.'));
  assert.ok(releaseScript.includes('sectionIntro: "Downloads are checked against SHA-256. This does not verify a publisher signature."'));
  assert.ok(html.includes('data-release-final-status hidden data-release-copy="notFinalRelease">Prototype builds for testing. Game and device compatibility still needs verification.'));
  assert.ok(releaseScript.includes('notFinalRelease: "Prototype builds for testing. Game and device compatibility still needs verification."'));
  assert.ok(releaseScript.includes('release.channel === "snapshot"'));
  assert.ok(releaseScript.includes('release.tag === "v1.0.0" && release.version === "1.0.0"'));
  for (const value of ["release-asset-name", "filename.dir = \"ltr\"", "filename.textContent = asset.name", "link.append(label, filename)"]) {
    assert.ok(releaseScript.includes(value), "Missing visible filename or release notice rule " + value);
  }
  for (const value of [".release-asset-name", "direction: ltr", "font-family: var(--font-mono, ui-monospace, monospace)", "overflow-wrap: anywhere", "user-select: text"]) {
    assert.ok(css.includes(value), "Missing filename presentation rule " + value);
  }
});

test("18 locale dictionaries have exactly 43 nonempty keys", () => {
  assert.equal(payload.version, 1);
  assert.deepEqual(Object.keys(messages).sort(), [...locales].sort());
  assert.deepEqual(Object.keys(messages.en).sort(), [...keys].sort());
  for (const locale of locales) {
    assert.deepEqual(Object.keys(messages[locale]).sort(), [...keys].sort(), locale + " keys differ.");
    for (const key of keys) assert.ok(typeof messages[locale][key] === "string" && messages[locale][key].trim(),
      locale + "." + key + " is empty or missing.");
  }
  assert.equal(messages.en.channelRelease, "Versioned release");
  assert.equal(messages.en.sbomNotice, "The dependency list covers the source build. Installer contents may differ.");
  assert.equal(messages.en.sectionIntro, "Downloads are checked against SHA-256. This does not verify a publisher signature.");
  assert.equal(messages.en.notFinalRelease, "Prototype builds for testing. Game and device compatibility still needs verification.");
  assert.equal(messages.en.freshOnly, "Windows: New installations only. If ShadowPlayer is already installed, keep it and wait for an upgrade package.");
  assert.ok(messages.en.upgradeBackup.trim());
  assert.notEqual(messages.en.upgradeBackup, messages.en.freshOnly);
  assert.equal(messages.en.linuxDownloads, "Linux x86-64 (tested on Ubuntu 24.04)");
  assert.equal(messages.en.linuxChecksums, "Linux checksums");
});

test("snapshot platform downloads and version-specific Windows notices have independent checks", () => {
  for (const value of ["data-release-fresh-only", "data-release-linux", "data-release-linux-asset",
    "data-release-linux-sha256", "linuxAssets", "freshOnly", "linuxDownloads", "linuxChecksums",
    "Snapshot-v1.1.0", "ShadowPlayer_1.1.0_amd64.deb", "ShadowPlayer_1.1.0_linux-x86_64.tar.gz",
    "Snapshot-v1.1.1", "ShadowPlayer_1.1.1_amd64.deb", "ShadowPlayer_1.1.1_linux-x86_64.tar.gz",
    "data-release-upgrade-backup", "upgradeBackup", "SHA256SUMS-linux-x86_64.txt"]) {
    assert.ok(releaseScript.includes(value), "Missing snapshot platform rule " + value);
  }
  for (const value of ["data-release-fresh-only", "data-release-upgrade-backup", "data-release-linux-asset", "data-release-linux-sha256",
    "preview snapshot 1.1.0 fresh install", "preview snapshot 1.1.1 upgrade backup", "preview linux missing",
    "preview linux digest", "preview linux URL", "preview linux kind", "preview linux old version"]) {
    assert.ok(browserScript.includes(value), "Missing snapshot browser coverage " + value);
  }
  assert.ok(releaseScript.includes("release-strings.json?v=snapshot111-1"));
  for (const value of ["Snapshot Version 1.1.1", "preview Windows ", "snapshotTitle", "verifyPublic111"]) {
    assert.ok(browserScript.includes(value), "Missing snapshot title or integrity coverage " + value);
  }
  for (const value of ["ShadowPlayer_1.1.1_x64-setup.exe", "ShadowPlayer_1.1.1_x64_en-US.msi",
    "ShadowPlayer_1.1.1_amd64.deb", "ShadowPlayer_1.1.1_linux-x86_64.tar.gz",
    "045f14d17c755a6a8d456915a70b400072e4f7ac03fe2118142e052cad3fad3d",
    "1276600bfd384014e0e83ad11eb8cfbc30d1518cac69b6e185fa7ddaa3c60efb",
    "1476632b1b7020e06893c8d0d9f0f10ed75026871f2ae251db06ec50cc3a1ec7"]) {
    assert.ok(browserScript.includes(value), "Missing published asset pin " + value);
  }
});

test("release data requests and links are fixed and same-origin checked", () => {
  for (const value of ['credentials: "omit"', 'mode: "same-origin"', 'redirect: "error"', "url.origin === siteRoot.origin",
    'fetchJson("data/latest-release.json")', 'fetchJson("version.json")', 'fetchJson("data/releases.json")',
    'fetchJson("data/changes.json")', 'fetchJson("data/deployment.json")', 'fetchJson("data/tests.json")',
    "function localUrl(path)", "function safeRunUrl(value)"]) assert.ok(releaseScript.includes(value), "Missing safe-data rule " + value);
  assert.doesNotMatch(releaseScript, /\binnerHTML\s*=/);
});

test("verified installers and history rows fail closed", () => {
  for (const value of ["function sameReleaseSnapshot(left, right)", "function approvedVersionedInstallers(release)",
    "version.downloadUrl === setup.url.href", "version.sha256 === setup.sha256", "SHA256SUMS.txt",
    "_x64-setup.exe", "_x64_en-US.msi", "validateRelease(raw, false)",
    "releasePayload.releases.length > 50", "changePayload.releases.length > 50"]) {
    assert.ok(releaseScript.includes(value), "Missing validation rule " + value);
  }
});

test("hosted browser check modes and negative fixtures are present", () => {
  for (const value of ["https://kingsleyhk0323.github.io/ShadowPlayer/", 'server.listen(0, "127.0.0.1"', 'channel: "chrome"',
    "preview|published", "https://example.invalid/untrusted-installer.exe", "preview missing latest",
    "preview missing version", "preview contradictory hash", "preview wrong URL", "preview untrusted version"]) {
    assert.ok(browserScript.includes(value), "Missing browser check " + value);
  }
  assert.ok(browserScript.includes('await page.locator("[data-release-asset]").count() === 0'));
  assert.ok(browserScript.includes("view.docHrefs.every"));
});

test("browser coverage includes records, documents, RTL, keyboard, and compact widths", () => {
  for (const value of ["data-release-test-run", "data-release-history-items", "data-release-document-list",
    "data-release-sbom", "releases.atom", "assertSbomDocumentLink", "new URL(\"docs/sbom.cdx.json\", base).href", "getAttribute(\"href\") === expected", "[data-release-sbom]", "displayName === expected.name", "displayNameDir === \"ltr\"", "displayNameSelectable", "displayNameOverflow", "finalStatusVisible", "expectsFinalStatus", "seed.latest.tag === \"v1.0.0\"", "response.status() === 200", "response.url() === expected", "response.request().redirectedFrom() === null", "contentType.includes(\"application/json\")", "response.json()", "bomFormat === \"CycloneDX\"", "specVersion === \"1.6\"", "Array.isArray(sbom.components)", "await link.click()", 'picker.selectOption("ar")', 'document.documentElement.dir === "rtl"',
    ":focus-visible", "width: 320, height: 568", "width: 390, height: 844", "width: 568, height: 320"]) {
    assert.ok(browserScript.includes(value), "Missing live browser assertion " + value);
  }
});

test("Windows CI outcomes and Python counts are separate and mobile releases stay reachable", () => {
  assert.match(html, /class="release-hero-link" href="#releases"><span data-release-copy="sectionHeading"/);
  for (const marker of ["data-release-test-outcome", "data-release-python-heading", "data-release-test-commit"]) {
    assert.ok(html.includes(marker) && releaseScript.includes("[" + marker + "]"), "Missing test record marker " + marker);
  }
  assert.ok(releaseScript.includes("commit.textContent = payload.commit"));
  assert.ok(releaseScript.includes("validCommit(payload.commit)"));
  assert.ok(releaseScript.includes("new Intl.NumberFormat(locale).format(value)"));
  assert.ok(css.includes("min-block-size: 44px") && css.includes(".release-hero-link"));
  for (const value of ["conclusion: \"failure\"", "passed: 2996", "skipped: 39", "failed: 0",
    "testCommit === seed.tests.commit", "Intl.NumberFormat(locale).format(value)"]) {
    assert.ok(browserScript.includes(value), "Missing CI outcome coverage " + value);
  }
});

test("static suite does not launch Playwright or depend on generated release data", () => {
  assert.doesNotMatch(ownSource, /from ["']playwright["']/);
  assert.doesNotMatch(ownSource, /readFile\(path\.join\(root,\s*["']data["']/);
  assert.ok(browserScript.includes("path.resolve(safeRoot, ...parts)"));
  assert.ok(browserScript.includes("within(safeRoot, file)"));
  assert.ok(browserScript.includes("/\\.(?:exe|msi)$/i.test(target)"));
});

console.log("PASS release-sync-regressions: " + passed + " checks");
// OpenAI-Codex_Website01QA
// Modified by: OpenAI-Codex_Dev52

// Modified by: OpenAI-Codex_snapshot110_qa
// Modified by: OpenAI-Codex_Website02
