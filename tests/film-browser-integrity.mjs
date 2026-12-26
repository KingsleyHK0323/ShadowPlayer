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

test("the first keyboard film entry strictly requires one default native subtitle track before close", () => {
  const start = checker.indexOf("async function checkFilmJumpEntry(");
  const end = checker.indexOf("function voicePlaybackHref(", start);
  assert.ok(start >= 0 && end > start, "The film-jump check has a bounded source block");
  const source = checker.slice(start, end);
  assert.match(source, /film-jump-initial-caption-default/);
  assert.match(source, /initialTrack\.count === 1[\s\S]*?initialTrack\.isDefault === true/);
  assert.match(source, /window\.__shadowPlayerCaptionModeBeforeFilmJumpClose = \{ \.\.\.snapshot, evidence: "before-close" \}/);
  assert.ok(source.indexOf("initialDefaultMatches") < source.indexOf("window.__shadowPlayerCaptionModeBeforeFilmJumpClose"));
  assert.ok(source.indexOf("window.__shadowPlayerCaptionModeBeforeFilmJumpClose") < source.indexOf("await close.click"));
});

test("later film selections compare default against the observed prior native mode", () => {
  const start = checker.indexOf("async function checkFilmControls(");
  const end = checker.indexOf("async function checkCaptionLanguageLifecycle(", start);
  assert.ok(start >= 0 && end > start, "The selected-film check has a bounded source block");
  const source = checker.slice(start, end);
  const trackMatch = source.match(/const trackMatches = ([^;]+);\s*const previousModeKnown/);
  assert.match(source, /const previousTrack = await video\.evaluate\([\s\S]*?if \(activate\) await card\.click\(\)/);
  assert.match(source, /!\(previousTrack\.mode === "disabled" && \(!previousTrack\.isDefault \|\| previousTrack\.readyState === 2\)\)/);
  assert.match(source, /caption-default-follows-previous-mode-\$\{id\}/);
  assert.match(source, /previous=\$\{previousTrack \? `\$\{previousTrack\.mode\}\/\$\{previousTrack\.isDefault\}\/\$\{previousTrack\.readyState\}/);
  assert.match(source, /firstSelection \? true : null/);
  assert.doesNotMatch(source, /!previousTrack && !activate/);
  assert.ok(trackMatch, "Caption metadata checks retain a bounded track-match expression");
  assert.doesNotMatch(trackMatch[1], /isDefault/);
});

test("native subtitle disabled-state and Chrome decode checks remain present", () => {
  assert.match(checker, /"caption-switch-preserves-native-cc-disabled-" \+ id/);
  assert.match(checker, /decoded-frame-\$\{id\}/);
  assert.match(checker, /expectedPlaying \? expectedSource : null/);
  assert.match(checker, /caption-language-options-18-/);
});

// OpenAI-Codex_D15

test("film accessibility failure checks require source errors and blocked requests before keyboard playback", async () => {
  const accessibility = await readFile(new URL("../.github/playwright/check-film-accessibility.mjs", import.meta.url), "utf8");
  const player = await readFile(new URL("../assets/films.mjs", import.meta.url), "utf8");
  assert.match(accessibility, /isFailureFilm = .*FAILURE_VIDEO_PREFIX.*mp4\|webm/);
  assert.match(accessibility, /failedMediaRequests\.add\(url\.href\)/);
  assert.match(accessibility, /sources\.every\(\(url\) =>\s*url\.startsWith\(prefix\) && window\.__filmFailureEvidence\.includes\(url\)\)/);
  assert.match(accessibility, /failedSources\.every\(\(url\) => failedMediaRequests\.has\(url\)\)/);
  assert.match(accessibility, /document\.activeElement === node && sources\.includes\(node\.currentSrc\)/);
  assert.match(accessibility, /!node\.paused && node\.currentTime > 0\.1/);
  assert.match(accessibility, /await failureCard\.focus\(\)/);
  assert.match(player, /seekSeconds: position, updateUrl: false, focus: true, autoplay: true, forceReload: true/);
  assert.match(player, /source\.addEventListener\("error", \(\) => \{/);
  assert.match(player, /state\.currentSources\.every\(\(candidate\) => state\.failedSources\.has\(candidate\)\)/);
});

// OpenAI-Codex_Website03_UXFix04