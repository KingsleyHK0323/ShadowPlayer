import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const checker = await readFile(new URL("../.github/playwright/check-films.mjs", import.meta.url), "utf8");

test("metadata readiness helper is declared and used by both film checks", () => {
  assert.equal((checker.match(/async function waitForMetadata\(/g) || []).length, 1);
  assert.equal((checker.match(/await waitForMetadata\(/g) || []).length, 2);
  assert.match(checker, /node\.error \|\| \(node\.readyState >= minimum && \(!source \|\| node\.currentSrc === source\)\)/);
  assert.match(checker, /\{ timeout: 20_000 \}/);
});

test("metadata checks retain exact versioned media-source and readyState requirements", () => {
  assert.match(checker, /expectedPlaying \? expectedSource : null/);
  assert.match(checker, /await waitForMetadata\(page, 2, expectedSource\)/);
  assert.match(checker, /url\.searchParams\.set\("v", "film44-gain12"\)/);
  assert.match(checker, /node\.currentSrc === source/);
});

test("metadata failures report the actual error instead of masking every error as a timeout", () => {
  assert.match(checker, /metadata wait failed: \$\{safeDiagnosticTail\(error\)\}/);
  assert.doesNotMatch(checker, /Timed out waiting for \$\{id\} metadata/);
});

test("Hindi caption failure still requires the versioned English track and download fallback", () => {
  assert.match(checker, /if \(\["01-tour", "02-website", "04-tutorial"\]\.includes\(id\)\) url\.searchParams\.set\("v", "film44-gain12"\)/);
  assert.match(checker, /fallback\.trackSource === english &&\s*fallback\.trackLanguage === "en" &&\s*fallback\.mp4 === voicePlaybackHref\(base, data, id, item\) &&\s*fallback\.vtt === english/);
});

// OpenAI-Codex_D14