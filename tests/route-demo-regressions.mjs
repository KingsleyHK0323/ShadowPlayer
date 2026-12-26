import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const model = require("../assets/route-learning-model.js");
const routeSource = await readFile(new URL("../assets/route-demo.js", import.meta.url), "utf8");
const cssSource = await readFile(new URL("../assets/route-demo.css", import.meta.url), "utf8");
const modelSource = await readFile(new URL("../assets/route-learning-model.js", import.meta.url), "utf8");
const homeSource = await readFile(new URL("../index.html", import.meta.url), "utf8");
const teachSource = await readFile(new URL("../app-ui/teach.html", import.meta.url), "utf8");
const imitateSource = await readFile(new URL("../app-ui/imitate.html", import.meta.url), "utf8");
const localeCodes = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const journeyKeys = [
  "Try a nine-move example",
  "The route is a sample. Training and comparisons run here in your browser. Replay follows the recorded moves.",
  "Try the full learning demo",
  "What each feature does",
  "Illustration",
  "Working prototype",
  "Verified in hosted tests",
  "Not verified on real devices",
  "The website previews use simulated actions.",
  "The route board learns from your examples and compares your next move.",
  "Real gameplay and physical input devices still need testing.",
];
const translationKeys = [
  "Learning steps",
  "Record a route",
  "Compare and correct",
  "Record moves to the target on the board.",
  "Train the local learner from your recorded route.",
  "Choose a start tile for a local prediction.",
  "Follow the suggestion or choose a different legal move.",
  "Observed route",
  "Reference examples used",
  "Current suggestion",
  "Your latest choice",
  "Move comparison",
  "Original suggestion",
  "My choice",
  "No safe suggestion",
  "Matches count only moves that agree with the prediction shown before your choice.",
  "Export demo JSON",
  "Import demo JSON",
  "Clear all demo data",
  "This demo stays in page memory only. It is not saved to device storage, and leaving or reloading may discard it. Export JSON if you want a copy.",
  "Only the JSON file you choose is read. Demo data is not sent to a server.",
  "A JSON download was requested. The in-page demo is unchanged.",
  "Choose a file no larger than 128 KB. Nothing was changed.",
  "This file is not a supported route demo. Nothing was changed.",
  "The JSON file could not be read. Nothing was changed.",
  "The board changed while the file was loading. No data was imported. Choose the file again.",
  "Demo data imported into this page. No device storage was changed.",
  "All demo data cleared from this page.",
  "The local model is unavailable, so demo JSON cannot be imported right now.",
  "This demo is too large or invalid to export. Nothing was changed.",
  "Reference sample",
  "Your correction",
  "Clear all route and learning data from this page?",
  "Replace the current route and learning data with this file?",
  "Import cancelled. The current route and learning data were kept.",
  "Clear local learning examples and comparison counts from this page?",
  "Clear cancelled. Your learning examples and match count were kept.",
  "Clear cancelled. The current route and learning data were kept.",
  "The recorded route reached its 256-step limit. Export or reset it before adding more moves.",
  "The local learning limit is 256 examples. Export or clear data before adding more.",
  "The match counter reached its export limit. Export this demo before continuing.",
];

const config = { rows: 5, columns: 6, start: 12, goal: 17, walls: [8, 14, 20] };
const recordedRoute = [12, 13, 19, 25, 26, 27, 28, 29, 23, 17];
const trained = model.trainFromRoute(recordedRoute, config);
const suggestion = model.predict(12, trained.examples, config);

assert.equal(suggestion.action, "right");
assert.equal(suggestion.next, 13);
assert.ok(suggestion.sampleStates.includes(12));
assert.deepEqual(model.predict(17, trained.examples, config).sampleStates, []);

const snapshot = model.createDemoSnapshot(recordedRoute, trained.examples, 2, config);
assert.ok(snapshot);
assert.equal(snapshot.type, "shadowplayer-route-demo");
assert.deepEqual(model.validateDemoSnapshot(snapshot, config), {
  route: recordedRoute,
  examples: trained.examples,
  matches: 2,
});
assert.deepEqual(Object.keys(snapshot).sort(), ["board", "examples", "matches", "route", "schemaVersion", "type"]);
assert.ok(!JSON.stringify(snapshot).includes("email"));

const invalidSnapshots = [
  { ...snapshot, type: "other" },
  { ...snapshot, extra: "ignored fields are not accepted" },
  { ...snapshot, route: [12, 17] },
  { ...snapshot, route: [12, 14] },
  { ...snapshot, board: { ...snapshot.board, walls: [8, 14] } },
  { ...snapshot, matches: -1 },
  { ...snapshot, matches: 1000001 },
  { ...snapshot, examples: [{ state: 12, action: "left", kind: "correction" }] },
  { ...snapshot, examples: [{ state: 12, action: ["right"], kind: "demonstration" }] },
  { ...snapshot, examples: [{ state: config.goal, action: "left", kind: "correction" }] },
  { ...snapshot, examples: [{ state: 14, action: "right", kind: "demonstration" }] },
  { ...snapshot, examples: new Array(257).fill({ state: 12, action: "right", kind: "demonstration" }) },
  { ...snapshot, route: new Array(257).fill(12) },
];
for (const invalid of invalidSnapshots) assert.equal(model.validateDemoSnapshot(invalid, config), null);
assert.equal(model.applyAction(12, ["right"], config), null, "actions must be scalar strings");
assert.equal(model.predict(12, [{ state: 12, action: ["right"], kind: "demonstration" }], config).reason, "no-examples");
assert.equal(model.MAX_ROUTE_STEPS, 256);
assert.equal(model.MAX_EXAMPLES, 256);
assert.equal(model.MAX_MATCHES, 1000000);
const routeAfterTarget = model.trainFromRoute([...recordedRoute, 16], config);
assert.equal(routeAfterTarget.examples.some((example) => example.state === config.goal), false, "the target cannot be a training source");
assert.deepEqual(snapshot.route, recordedRoute, "validation must not mutate an exported route");
assert.equal(snapshot.matches, 2, "validation must not mutate counters");

const correction = model.predict(12, [...trained.examples, { state: 12, action: "down", kind: "correction" }], config);
assert.equal(correction.reason, "corrected-example");
assert.deepEqual(correction.sampleStates, [12]);

const datasetContracts = [
  ["routeLearningJourney", "data-route-learning-journey"],
  ["routeLearningStep", "data-route-learning-step"],
  ["routeLearningNext", "data-route-learning-next"],
  ["routeComparison", "data-route-comparison"],
  ["routeOriginalSuggestion", "data-route-original-suggestion"],
  ["routeMyChoice", "data-route-my-choice"],
  ["routeExport", "data-route-export"],
  ["routeImport", "data-route-import"],
  ["routeClearAll", "data-route-clear-all"],
  ["routeImportFile", "data-route-import-file"],
  ["routeBoardLegend", "data-route-board-legend"],
];
for (const [property, attribute] of datasetContracts) {
  assert.ok(routeSource.includes(`dataset.${property}`), `missing dataset property: ${property}`);
  assert.equal(`data-${property.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`, attribute, `dataset maps to ${attribute}`);
}
function routeSection(start, end) {
  const first = routeSource.indexOf(start);
  assert.ok(first >= 0 && routeSource.indexOf(start, first + start.length) === -1, "unique section start: " + start);
  const last = routeSource.indexOf(end, first + start.length);
  assert.ok(last > first && routeSource.indexOf(end, last + end.length) === -1, "unique section end: " + end);
  return routeSource.slice(first, last);
}

function assertSequence(source, ...needles) {
  let previous = -1;
  for (const needle of needles) {
    const position = source.indexOf(needle);
    assert.ok(position >= 0, "missing source: " + needle);
    assert.equal(source.indexOf(needle, position + needle.length), -1, "duplicate source: " + needle);
    assert.ok(position > previous, "out of order: " + needle);
    previous = position;
  }
}

const exampleSource = routeSection("  function canLoadExample()", "  function setPlayhead(value, announce = true)");
const exampleGuard = routeSection("  function canLoadExample()", "  function loadExampleRoute()");
assert.match(exampleGuard, /Boolean\(model\) && !hasDemoData\(\) && lastComparison === null/);
assert.match(exampleGuard, /mode === "route" && !playing && !importPending && route\.length === 1 && player === start/);
const exampleMatch = routeSource.match(/const exampleRoute = Object\.freeze\((\[[^\]]+\])\);/);
assert.ok(exampleMatch, "example route must be a literal");
assert.deepEqual(JSON.parse(exampleMatch[1]), recordedRoute);
assertSequence(exampleSource,
  "if (!canLoadExample() || exampleRoute[0] !== start",
  "const action = actionBetween(from, to);",
  "if (!action || neighbor(from, action) !== to",
  "for (const next of exampleRoute.slice(1)) moveTo(next);",
  "if (complete && !trainButton.disabled) trainButton.focus();"
);
assert.doesNotMatch(exampleSource, /trainFromRecordedRoute\(|beginTestSelection\(|selectTestStart\(/);
assert.match(routeSource, /exampleButton\.addEventListener\("click", loadExampleRoute\)/);
assert.match(routeSource, /exampleButton\.disabled = !canLoadExample\(\)/);
assert.match(homeSource, /data-route-example[^>]*>Try a nine-move example<\/button>/);
for (const source of [teachSource, imitateSource]) {
  assert.match(source, /href="\.\.\/index\.html#route-demo"[^>]*>Try the full learning demo<\/a>/);
}
for (const key of journeyKeys) assert.ok(homeSource.includes(">" + key + "<") || teachSource.includes(">" + key + "<") || imitateSource.includes(">" + key + "<"), "missing visible text: " + key);
assert.match(cssSource, /\.route-example \.btn \{[\s\S]*?min-height: 44px;/);
assert.match(cssSource, /\.route-feature-guide :focus-visible/);

const importSource = routeSection("async function importDemoData()", "function clearAllDemoData()");
assertSequence(importSource,
  "if (!Number.isFinite(file.size) || file.size > 128000) {",
  "const revisionAtStart = stateRevision;",
  "const text = await readSelectedFile(file);",
  "if (!root.isConnected) return;",
  "if (stateRevision !== revisionAtStart) {",
  "parsed = JSON.parse(text);",
  "const snapshot = model.validateDemoSnapshot(parsed, modelConfig);",
  "if (!snapshot) {",
  'if (hasDemoData() && !window.confirm(t("Replace the current route and learning data with this file?"))) {',
  "applyDemoSnapshot(snapshot);"
);
assert.match(importSource, /if \(!Number\.isFinite\(file\.size\) \|\| file\.size > 128000\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);
assert.match(importSource, /if \(stateRevision !== revisionAtStart\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);
assert.match(importSource, /try \{\s*parsed = JSON\.parse\(text\);\s*\} catch \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);
assert.match(importSource, /if \(!snapshot\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);
assert.match(importSource, /if \(hasDemoData\(\) && !window\.confirm\(t\("[^"]+"\)\)\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);

const clearAllSource = routeSection("function clearAllDemoData()", "function reset()");
assertSequence(clearAllSource,
  "if (!hasDemoData()) return;",
  'if (!window.confirm(t("Clear all route and learning data from this page?"))) {',
  "stateRevision += 1;",
  "route.splice(0, route.length, start);",
  "learnedExamples.splice(0, learnedExamples.length);"
);
assert.match(clearAllSource, /if \(!window\.confirm\(t\("[^"]+"\)\)\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);

const clearLearningSource = routeSection("function clearLocalLearning()", "function exportDemoData()");
assertSequence(clearLearningSource,
  'if (!window.confirm(t("Clear local learning examples and comparison counts from this page?"))) {',
  "stateRevision += 1;",
  "learnedExamples.splice(0, learnedExamples.length);"
);
assert.match(clearLearningSource, /if \(!window\.confirm\(t\("[^"]+"\)\)\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);

const trainingSource = routeSection("function trainFromRecordedRoute()", "function beginTestSelection()");
assertSequence(trainingSource, "if (learnedExamples.length + additions.length > maxExamples) {", "learnedExamples.push(...additions);");
assert.match(trainingSource, /if \(learnedExamples\.length \+ additions\.length > maxExamples\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);

const testMoveSource = routeSection("function testMoveTo(", "function retryTestStart()");
assertSequence(testMoveSource, "if (!matched && learnedExamples.length >= maxExamples) {", "testPosition = next;");
assert.match(testMoveSource, /if \(!matched && learnedExamples\.length >= maxExamples\) \{\s*setLearningStatus\([^\r\n]*\);\s*return;\s*\}/);
// Modified by: OpenAI-Codex_Website01
assert.match(routeSource, /previousPrediction\.next === next && previousPrediction\.action === actualAction/);
assert.match(routeSource, /if \(matched\) \{\s*matches \+= 1;/);
assert.match(routeSource, /Matches count only moves that agree with the prediction shown before your choice\./);
assert.match(routeSource, /window\.addEventListener\("shadowplayer:localechange"/);
assert.doesNotMatch(routeSource, /\b(?:localStorage|sessionStorage|beforeunload)\b/);
assert.match(modelSource, /sampleStates/);
assert.match(modelSource, /typeof example\.action !== "string"/);
assert.match(modelSource, /example\.state === config\.goal/);
assert.match(cssSource, /min-height:\s*44px/);
assert.match(cssSource, /grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\)/);

assert.equal(new Set(translationKeys).size, translationKeys.length, "translation key list must be unique");
for (const key of translationKeys) assert.ok(routeSource.includes(JSON.stringify(key)), `missing source use for translated key: ${key}`);
assert.equal(localeCodes.length, 18, "all supported locales stay in the contract");
const placeholders = (value) => [...(value.matchAll(/\{([a-zA-Z][\w]*)\}/g))].map((match) => match[1]).sort();
for (const localeCode of localeCodes) {
  const locale = JSON.parse(await readFile(new URL(`../assets/locales/${localeCode}.json`, import.meta.url), "utf8"));
  assert.equal(locale.locale, localeCode, `locale identity mismatch: ${localeCode}`);
  for (const key of [...translationKeys, ...journeyKeys]) {
    assert.equal(typeof locale.messages?.[key], "string", `missing ${localeCode} translation: ${key}`);
    assert.ok(locale.messages[key].trim(), `empty ${localeCode} translation: ${key}`);
    assert.deepEqual(placeholders(locale.messages[key]), placeholders(key), `placeholder mismatch in ${localeCode}: ${key}`);
  }
}
console.log(`route demo regressions passed (${translationKeys.length} keys across ${localeCodes.length} locales)`);

// Modified by: OpenAI-Codex_Board47
// Modified by: OpenAI-Codex_UXWeb
// Modified by: OpenAI-Codex_UXJourney03
