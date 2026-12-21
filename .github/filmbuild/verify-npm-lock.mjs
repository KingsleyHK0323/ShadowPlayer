import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import path from "node:path";

const EXPECTED = {
  videos: {
    "@fontsource/inter": "5.2.5",
    "@remotion/bundler": "4.0.409",
    "@remotion/renderer": "4.0.409",
    gsap: "3.13.0",
    react: "18.3.1",
    "react-dom": "18.3.1",
    remotion: "4.0.409",
  },
  playwright: {
    playwright: "1.66.0",
  },
};

function fail(code) {
  throw new Error(`npm lock verification failed: ${code}`);
}

function equalEntries(actual, expected) {
  const actualNames = Object.keys(actual ?? {}).sort();
  const expectedNames = Object.keys(expected).sort();
  return actualNames.length === expectedNames.length &&
    actualNames.every((name, index) => name === expectedNames[index] && actual[name] === expected[name]);
}

function packageNameFromLocation(location) {
  const marker = "node_modules/";
  const index = location.lastIndexOf(marker);
  return index < 0 ? "" : location.slice(index + marker.length);
}

async function main() {
  const project = process.argv[2];
  if (!project || process.argv.length !== 3) fail("arguments");

  const root = path.resolve(project);
  const manifest = JSON.parse(await readFile(path.join(root, "package.json"), "utf8"));
  const lockPath = path.join(root, "package-lock.json");
  const lockBytes = await readFile(lockPath);
  const lock = JSON.parse(lockBytes.toString("utf8"));
  const label = root.split(/[\\/]/).at(-1) === "videos" ? "videos" : "playwright";
  const expected = EXPECTED[label];
  if (!expected) fail("project");

  const manifestDependencies = { ...(manifest.dependencies ?? {}), ...(manifest.devDependencies ?? {}) };
  const lockRoot = lock.packages?.[""];
  const lockDependencies = { ...(lockRoot?.dependencies ?? {}), ...(lockRoot?.devDependencies ?? {}) };
  if (lock.lockfileVersion !== 3) fail("lockfile-version");
  if (!equalEntries(manifestDependencies, expected)) fail("manifest-versions");
  if (!equalEntries(lockDependencies, expected)) fail("locked-root-versions");

  let packageCount = 0;
  for (const [location, entry] of Object.entries(lock.packages ?? {})) {
    if (location === "") continue;
    if (!entry || entry.link === true || typeof entry.version !== "string") fail("package-entry");
    packageCount += 1;

    const packageName = packageNameFromLocation(location);
    if (packageName === "remotion" || packageName.startsWith("@remotion/")) {
      if (entry.version !== "4.0.409") fail("remotion-version-drift");
    }

    if (entry.resolved !== undefined) {
      let resolved;
      try {
        resolved = new URL(entry.resolved);
      } catch {
        fail("package-source");
      }
      if (resolved.protocol !== "https:" || resolved.hostname !== "registry.npmjs.org") fail("package-source");
      if (typeof entry.integrity !== "string" || !/^(sha512|sha384|sha256)-[A-Za-z0-9+/]+=*$/.test(entry.integrity)) {
        fail("package-integrity");
      }
    }
  }
  if (packageCount < Object.keys(expected).length) fail("empty-lock");

  const digest = createHash("sha256").update(lockBytes).digest("hex");
  console.log(`NPM_LOCK_OK project=${label} packages=${packageCount} sha256=${digest}`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : "npm lock verification failed");
  process.exitCode = 1;
});

// OpenAI-Codex
