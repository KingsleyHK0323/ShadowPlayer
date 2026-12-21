import { spawn } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { mkdtemp, mkdir, readFile, readdir, realpath, lstat, stat, copyFile, writeFile, open, unlink } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const FPS = 60;
const WIDTH = 1920;
const HEIGHT = 1080;
const AUDIO_RATE = 48_000;
const AUDIO_CHANNELS = 2;
const AAC_BITRATE = 192_000;
const LONG_VIDEO_LIMIT = 89_000_000;
const HERO_VIDEO_LIMIT = 5_000_000;
const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(SCRIPT_DIR, "..", "..");
const VIDEO_ROOT = path.join(REPO_ROOT, "videos");
const NODE_MODULES = path.join(VIDEO_ROOT, "node_modules");

const FILMS = Object.freeze({
  "01-tour": Object.freeze({ basename: "shadowplayer_01_project-tour_v1", voice: true, chapters: true, watermark: true }),
  "02-website": Object.freeze({ basename: "shadowplayer_02_website-walkthrough_v1", voice: true, chapters: true, watermark: true }),
  "03-trailer": Object.freeze({ basename: "shadowplayer_03_app-trailer_v1", voice: false, chapters: false, watermark: true }),
  "04-tutorial": Object.freeze({ basename: "shadowplayer_04_app-tutorial_v1", voice: true, chapters: true, watermark: true }),
  "05-hero": Object.freeze({ basename: "shadowplayer_05_hero-loop_v1", voice: false, chapters: false, watermark: false, hero: true }),
});
const SP44_IDENTIFIERS = Object.freeze({
  "01-tour": "SP44-01",
  "02-website": "SP44-02",
  "03-trailer": "SP44-03",
  "04-tutorial": "SP44-04",
  "05-hero": "SP44-05",
});

class RenderError extends Error {
  constructor(message, options) {
    super(message, options);
    this.name = "RenderError";
  }
}

function fail(message) {
  throw new RenderError(message);
}

function isInside(base, candidate) {
  const relative = path.relative(base, candidate);
  return relative === "" || (!relative.startsWith(`..${path.sep}`) && relative !== ".." && !path.isAbsolute(relative));
}

async function resolveThroughExistingAncestor(candidate) {
  const suffix = [];
  let cursor = path.resolve(candidate);
  while (true) {
    try {
      const resolved = await realpath(cursor);
      return path.join(resolved, ...suffix);
    } catch (error) {
      if (error?.code !== "ENOENT" && error?.code !== "ENOTDIR") throw error;
      const parent = path.dirname(cursor);
      if (parent === cursor) throw error;
      suffix.unshift(path.basename(cursor));
      cursor = parent;
    }
  }
}

function commandError(command, args, exitCode, signal, stderr) {
  const shown = [command, ...args].join(" ");
  const detail = stderr.trim().slice(-8_000);
  return new RenderError(`${shown} failed (${signal ?? exitCode ?? "unknown exit"}).${detail ? `\n${detail}` : ""}`);
}

function runCommand(command, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      cwd: options.cwd,
      env: options.env ?? process.env,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    let stderrTail = "";
    child.stdout.on("data", (chunk) => process.stdout.write(chunk));
    child.stderr.on("data", (chunk) => {
      const text = chunk.toString();
      process.stderr.write(chunk);
      stderrTail = `${stderrTail}${text}`.slice(-8_000);
    });
    child.once("error", (error) => reject(new RenderError(`Could not start ${command}: ${error.message}`, { cause: error })));
    child.once("close", (code, signal) => {
      if (code === 0) resolve();
      else reject(commandError(command, args, code, signal, stderrTail));
    });
  });
}

async function requireFile(file, label) {
  let metadata;
  try {
    metadata = await lstat(file);
  } catch (error) {
    if (error?.code === "ENOENT") fail(`${label} is missing: ${file}`);
    throw error;
  }
  if (!metadata.isFile() || metadata.isSymbolicLink()) fail(`${label} must be a regular file: ${file}`);
  return metadata;
}

async function requireDirectory(directory, label) {
  let metadata;
  try {
    metadata = await lstat(directory);
  } catch (error) {
    if (error?.code === "ENOENT") fail(`${label} is missing: ${directory}`);
    throw error;
  }
  if (!metadata.isDirectory() || metadata.isSymbolicLink()) fail(`${label} must be a regular directory: ${directory}`);
}

function parseJson(source, label) {
  try {
    return JSON.parse(source);
  } catch (error) {
    fail(`${label} is not valid JSON: ${error.message}`);
  }
}

function normalizedText(value) {
  return value.trim().replace(/\s+/gu, " ");
}

function wordCount(value) {
  return value.match(/[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)?/gu)?.length ?? 0;
}

function validateStoryboard(storyboard, slug) {
  if (!storyboard || typeof storyboard !== "object" || Array.isArray(storyboard)) fail("storyboard.json must contain an object.");
  if (storyboard.id !== slug) fail(`storyboard id must be ${slug}.`);
  if (storyboard.modifiedBy !== "OpenAI-Codex") fail("storyboard.json must retain modifiedBy: OpenAI-Codex.");
  if (typeof storyboard.title !== "string" || !storyboard.title.trim()) fail("storyboard title must be a non-empty string.");
  if (!Number.isInteger(storyboard.bpm) || storyboard.bpm <= 0) fail("storyboard bpm must be a positive integer.");
  if (!Array.isArray(storyboard.scenes) || storyboard.scenes.length === 0) fail("storyboard scenes must be a non-empty array.");

  const ids = new Set();
  for (const [index, scene] of storyboard.scenes.entries()) {
    if (!scene || typeof scene !== "object" || Array.isArray(scene)) fail(`scene ${index + 1} must be an object.`);
    if (typeof scene.id !== "string" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(scene.id)) fail(`scene ${index + 1} has an invalid id.`);
    if (ids.has(scene.id)) fail(`duplicate scene id: ${scene.id}`);
    ids.add(scene.id);
    if (typeof scene.title !== "string" || !scene.title.trim()) fail(`scene ${scene.id} needs a title.`);
    if (typeof scene.visual !== "string" || !scene.visual.trim()) fail(`scene ${scene.id} needs a visual cue.`);
    if (!Number.isInteger(scene.beats) || scene.beats <= 0) fail(`scene ${scene.id} needs a positive integer beat count.`);
    if (scene.chapter !== undefined && (typeof scene.chapter !== "string" || !scene.chapter.trim())) fail(`scene ${scene.id} has an empty chapter label.`);
    if (typeof scene.speech !== "string" || typeof scene.caption !== "string") fail(`scene ${scene.id} must define speech and caption strings.`);

    if (slug === "05-hero") {
      if (scene.speech !== "" || scene.caption !== "" || scene.chapter !== undefined) fail("05-hero must remain text-free, voice-free and chapter-free.");
    } else if (slug === "03-trailer") {
      if (scene.speech !== "" || !scene.caption.trim()) fail(`03-trailer scene ${scene.id} must have captions and no speech.`);
    } else {
      const words = wordCount(scene.speech);
      if (words < 6 || words > 18) fail(`${slug} scene ${scene.id} narration must contain 6–18 English words.`);
      if (normalizedText(scene.caption) !== normalizedText(scene.speech)) fail(`${slug} scene ${scene.id} caption must match its spoken line.`);
    }
  }

  if (slug === "05-hero") {
    if (storyboard.bpm !== 80 || storyboard.scenes.length !== 1 || storyboard.scenes[0].beats !== 16) {
      fail("05-hero must remain one 16-beat scene at 80 BPM.");
    }
  }
}

function validateTimeline(timeline, storyboard, slug) {
  if (!timeline || typeof timeline !== "object" || Array.isArray(timeline)) fail("score.py did not produce a timeline object.");
  if (timeline.id !== slug) fail(`timeline id must be ${slug}.`);
  if (timeline.fps !== FPS) fail(`timeline fps must be ${FPS}.`);
  if (!Number.isInteger(timeline.totalFrames) || timeline.totalFrames <= 0) fail("timeline totalFrames must be a positive integer.");
  if (!Array.isArray(timeline.scenes) || timeline.scenes.length !== storyboard.scenes.length) fail("timeline scene count does not match the storyboard.");

  let expectedFrom = 0;
  const scenes = timeline.scenes.map((entry, index) => {
    const original = storyboard.scenes[index];
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) fail(`timeline scene ${index + 1} must be an object.`);
    const from = entry.from;
    const durationInFrames = entry.durationInFrames;
    if (entry.id !== original.id) fail(`timeline scene order differs at ${original.id}.`);
    if (!Number.isInteger(from) || from !== expectedFrom) fail(`timeline scene ${original.id} must start at frame ${expectedFrom}.`);
    if (!Number.isInteger(durationInFrames) || durationInFrames <= 0) fail(`timeline scene ${original.id} needs a positive integer duration.`);
    expectedFrom += durationInFrames;
    return { ...original, ...entry, from, durationInFrames };
  });
  if (expectedFrom !== timeline.totalFrames) fail("timeline totalFrames does not equal the sum of scene durations.");
  if (slug === "05-hero" && timeline.totalFrames !== 12 * FPS) fail("05-hero must render exactly 12 seconds at 60 fps.");
  return scenes;
}

async function readWaveInfo(file) {
  const handle = await open(file, "r");
  try {
    const fileInfo = await handle.stat();
    const header = Buffer.alloc(12);
    const headerRead = await handle.read(header, 0, header.length, 0);
    if (headerRead.bytesRead !== header.length || header.toString("ascii", 0, 4) !== "RIFF" || header.toString("ascii", 8, 12) !== "WAVE") {
      fail("score.py mix.wav must be a RIFF/WAVE file.");
    }

    let sampleRate = null;
    let channels = null;
    let blockAlign = null;
    let dataBytes = 0;
    let position = 12;
    let chunkCount = 0;
    while (position + 8 <= fileInfo.size && chunkCount < 64) {
      const chunkHeader = Buffer.alloc(8);
      const chunkRead = await handle.read(chunkHeader, 0, 8, position);
      if (chunkRead.bytesRead !== 8) break;
      const chunkName = chunkHeader.toString("ascii", 0, 4);
      const chunkSize = chunkHeader.readUInt32LE(4);
      const chunkStart = position + 8;
      if (chunkName === "fmt ") {
        const format = Buffer.alloc(Math.min(chunkSize, 40));
        const formatRead = await handle.read(format, 0, format.length, chunkStart);
        if (formatRead.bytesRead < 16) fail("score.py mix.wav has a truncated fmt chunk.");
        channels = format.readUInt16LE(2);
        sampleRate = format.readUInt32LE(4);
        blockAlign = format.readUInt16LE(12);
      } else if (chunkName === "data") {
        dataBytes += chunkSize;
      }
      const nextPosition = chunkStart + chunkSize + (chunkSize & 1);
      if (nextPosition <= position) fail("score.py mix.wav contains an invalid chunk size.");
      position = nextPosition;
      chunkCount += 1;
    }
    if (sampleRate !== AUDIO_RATE || channels !== AUDIO_CHANNELS || !blockAlign || dataBytes % blockAlign !== 0) {
      fail(`score.py mix.wav must be ${AUDIO_RATE} Hz stereo with complete PCM sample frames.`);
    }
    return { sampleRate, channels, sampleFrames: dataBytes / blockAlign };
  } finally {
    await handle.close();
  }
}

async function validateScoreFiles(workDir, config, storyboard) {
  const timelineFile = path.join(workDir, "timeline.json");
  await requireFile(timelineFile, "score.py timeline.json");
  const timelineSource = await readFile(timelineFile, "utf8");
  const rawTimeline = parseJson(timelineSource, "score.py timeline.json");
  const scenes = validateTimeline(rawTimeline, storyboard, config.slug);
  let mixFile = null;
  let captionsFile = null;

  if (!config.hero) {
    mixFile = path.join(workDir, "mix.wav");
    captionsFile = path.join(workDir, "captions.vtt");
    await requireFile(mixFile, "score.py mix.wav");
    await requireFile(captionsFile, "score.py captions.vtt");
    const wave = await readWaveInfo(mixFile);
    const expectedSamples = rawTimeline.totalFrames * (AUDIO_RATE / FPS);
    if (wave.sampleFrames !== expectedSamples) {
      fail(`mix.wav must contain exactly ${expectedSamples} sample frames; found ${wave.sampleFrames}.`);
    }
    const vtt = (await readFile(captionsFile, "utf8")).replace(/^\uFEFF/u, "").trimStart();
    if (!vtt.startsWith("WEBVTT")) fail("score.py captions.vtt must begin with WEBVTT.");
  }
  return { timeline: rawTimeline, scenes, timelineFile, mixFile, captionsFile };
}

async function requirePinnedPackages() {
  const expected = new Map([
    ["@remotion/bundler", "4.0.409"],
    ["@remotion/renderer", "4.0.409"],
    ["remotion", "4.0.409"],
    ["react", "18.3.1"],
    ["gsap", "3.13.0"],
    ["@fontsource/inter", "5.2.5"],
  ]);
  for (const [name, version] of expected) {
    const packageFile = path.join(NODE_MODULES, ...name.split("/"), "package.json");
    await requireFile(packageFile, `${name} package manifest`);
    const data = parseJson(await readFile(packageFile, "utf8"), `${name} package.json`);
    if (data.name !== name || data.version !== version) fail(`${name} must be pinned to ${version}; found ${data.version ?? "unknown"}.`);
  }
}

async function loadInterFontSources() {
  const weights = [400, 600, 700, 800];
  const fonts = [];
  for (const weight of weights) {
    const fontFile = path.join(NODE_MODULES, "@fontsource", "inter", "files", `inter-latin-${weight}-normal.woff2`);
    const metadata = await requireFile(fontFile, `Inter ${weight} Latin WOFF2`);
    if (metadata.size < 256 || metadata.size > 512_000) fail(`Inter ${weight} Latin WOFF2 has an invalid size.`);
    const data = await readFile(fontFile);
    if (data.byteLength !== metadata.size || data.toString("ascii", 0, 4) !== "wOF2") {
      fail(`Inter ${weight} Latin WOFF2 is incomplete or has an invalid signature.`);
    }
    fonts.push({ weight, byteLength: data.byteLength, base64: data.toString("base64") });
  }
  return fonts;
}

async function copyPublicTree(source, destination) {
  let sourceEntries;
  try {
    sourceEntries = await readdir(source, { withFileTypes: true });
  } catch (error) {
    if (error?.code === "ENOENT") return;
    throw error;
  }
  sourceEntries.sort((left, right) => left.name.localeCompare(right.name, "en"));
  for (const entry of sourceEntries) {
    const sourcePath = path.join(source, entry.name);
    const destinationPath = path.join(destination, entry.name);
    const metadata = await lstat(sourcePath);
    if (metadata.isSymbolicLink()) fail(`Static film assets cannot be symlinks: ${sourcePath}`);
    if (metadata.isDirectory()) {
      await mkdir(destinationPath, { recursive: true });
      await copyPublicTree(sourcePath, destinationPath);
    } else if (metadata.isFile()) {
      await mkdir(path.dirname(destinationPath), { recursive: true });
      try {
        await lstat(destinationPath);
        fail(`Static film asset would overwrite an existing render asset: ${destinationPath}`);
      } catch (error) {
        if (error?.code !== "ENOENT") throw error;
      }
      await copyFile(sourcePath, destinationPath);
    } else {
      fail(`Unsupported static film asset: ${sourcePath}`);
    }
  }
}

function pngDimensions(buffer) {
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  if (buffer.length < 24 || !buffer.subarray(0, 8).equals(signature) || buffer.toString("ascii", 12, 16) !== "IHDR") return null;
  return { width: buffer.readUInt32BE(16), height: buffer.readUInt32BE(20) };
}

async function loadCaptures(filmDir, publicDir) {
  const capturesFile = path.join(filmDir, "captures.json");
  await requireFile(capturesFile, "02-website captures.json");
  const capturesDocument = parseJson(await readFile(capturesFile, "utf8"), "02-website captures.json");
  if (capturesDocument.modifiedBy !== "OpenAI-Codex" || !Array.isArray(capturesDocument.captures) || capturesDocument.captures.length === 0) {
    fail("02-website captures.json must retain its signature and a non-empty captures array.");
  }
  const snapshotArg = process.env.SITE_SNAPSHOT_DIR;
  if (!snapshotArg || !path.isAbsolute(snapshotArg)) fail("02-website requires an absolute SITE_SNAPSHOT_DIR from the approved capture step.");
  const snapshotDir = await realpath(snapshotArg);
  await requireDirectory(snapshotDir, "02-website site snapshot directory");
  const targetsFile = path.join(snapshotDir, "targets.json");
  await requireFile(targetsFile, "02-website target coordinates");
  const targetsDocument = parseJson(await readFile(targetsFile, "utf8"), "02-website targets.json");
  if (targetsDocument.version !== 1 || !targetsDocument.targets || typeof targetsDocument.targets !== "object" || Array.isArray(targetsDocument.targets)) {
    fail("02-website targets.json must have version 1 and a targets object.");
  }
  const captures = new Map();
  const destinationDir = path.join(publicDir, "site");
  await mkdir(destinationDir, { recursive: true });
  for (const capture of capturesDocument.captures) {
    if (!capture || typeof capture !== "object" || Array.isArray(capture)) fail("Each capture record must be an object.");
    if (typeof capture.id !== "string" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/u.test(capture.id) || captures.has(capture.id)) {
      fail("Capture ids must be unique lowercase kebab-case strings.");
    }
    if (typeof capture.path !== "string" || !capture.path.trim() || /[?#]/u.test(capture.path) || path.isAbsolute(capture.path)) {
      fail(`Capture ${capture.id} must use a relative checkout-local HTML path without query or fragment.`);
    }
    if (typeof capture.selector !== "string" || !capture.selector.trim()) fail(`Capture ${capture.id} needs a real DOM selector.`);
    if (!Number.isFinite(capture.offset)) fail(`Capture ${capture.id} offset must be a finite CSS pixel value.`);
    const htmlPath = path.resolve(REPO_ROOT, capture.path);
    if (!isInside(REPO_ROOT, htmlPath) || path.extname(htmlPath).toLowerCase() !== ".html") {
      fail(`Capture ${capture.id} must target an HTML file inside this checkout.`);
    }
    await requireFile(htmlPath, `Capture ${capture.id} source HTML`);
    const imagePath = path.join(snapshotDir, `${capture.id}.png`);
    const imageMetadata = await requireFile(imagePath, `Capture ${capture.id} PNG`);
    if (imageMetadata.size <= 24) fail(`Capture ${capture.id} PNG is empty.`);
    const pngHeader = Buffer.alloc(24);
    const imageHandle = await open(imagePath, "r");
    let dimensions;
    try {
      const result = await imageHandle.read(pngHeader, 0, pngHeader.length, 0);
      dimensions = result.bytesRead === 24 ? pngDimensions(pngHeader) : null;
    } finally {
      await imageHandle.close();
    }
    if (!dimensions || dimensions.width !== 2160 || dimensions.height !== 1215) {
      fail(`Capture ${capture.id} must be a 2160×1215 Playwright PNG.`);
    }
    const target = targetsDocument.targets[capture.id];
    if (!target || typeof target !== "object" || Array.isArray(target)
      || !Number.isFinite(target.x) || !Number.isFinite(target.y)
      || target.x < 0 || target.x > 1 || target.y < 0 || target.y > 1) {
      fail(`Capture ${capture.id} needs a visible, normalized target center in targets.json.`);
    }
    const assetPath = `site/${capture.id}.png`;
    const targetPath = path.join(publicDir, assetPath);
    try {
      await lstat(targetPath);
      fail(`Capture asset destination already exists: ${targetPath}`);
    } catch (error) {
      if (error?.code !== "ENOENT") throw error;
    }
    await copyFile(imagePath, targetPath);
    captures.set(capture.id, Object.freeze({ ...capture, asset: assetPath, target: Object.freeze({ x: target.x, y: target.y }) }));
  }
  if (Object.keys(targetsDocument.targets).length !== captures.size
    || Object.keys(targetsDocument.targets).some((id) => !captures.has(id))) {
    fail("targets.json must contain exactly one target for every capture id.");
  }
  return captures;
}

async function preparePublicDir(workDir, filmDir, config) {
  const publicDir = path.join(workDir, "public");
  await mkdir(publicDir, { recursive: true });
  const icon = path.join(REPO_ROOT, "assets", "brand", "shadowplayer-app-icon.png");
  await requireFile(icon, "ShadowPlayer app icon");
  await copyFile(icon, path.join(publicDir, "shadowplayer-app-icon.png"));
  if (config.watermark) {
    const watermark = path.join(REPO_ROOT, "assets", "brand", "kingsley-watermark.webp");
    await requireFile(watermark, "Kingsley watermark");
    await mkdir(path.join(publicDir, "brand"), { recursive: true });
    await copyFile(watermark, path.join(publicDir, "brand", "kingsley-watermark.webp"));
  }
  await copyPublicTree(path.join(filmDir, "public"), publicDir);
  return publicDir;
}

function sceneCaptureId(scene) {
  if (typeof scene.captureId === "string") return scene.captureId;
  if (typeof scene.capture === "string") return scene.capture;
  if (scene.capture && typeof scene.capture.id === "string") return scene.capture.id;
  return null;
}

function addCaptureReferences(scenes, captureMap) {
  if (!captureMap) return scenes;
  return scenes.map((scene) => {
    const id = sceneCaptureId(scene);
    if (id === null) return { ...scene, siteCapture: null };
    const capture = captureMap.get(id);
    if (!capture) fail(`Scene ${scene.id} refers to an unknown capture id: ${id}`);
    return { ...scene, siteCapture: capture, target: capture.target };
  });
}

// OpenAI-Codex: Generate the fixed SP44-v1 visual identifier once per film entry.
function createSp44PatternDataUri(slug) {
  const identifier = SP44_IDENTIFIERS[slug];
  if (!identifier) fail(`No fixed SP44 identifier is mapped for ${slug}.`);
  const white = [];
  const black = [];
  for (let index = 0; index < 30 * 16; index += 1) {
    const digest = createHash("sha256")
      .update(`ShadowPlayer/KingsleyHK0323/${identifier}/v1/${index}`, "utf8")
      .digest();
    const positive = (digest[0] & 1) === 1;
    const x = (index % 30) * 64;
    const y = Math.floor(index / 30) * 64;
    const quadrants = [
      { x, y },
      { x: x + 32, y },
      { x, y: y + 32 },
      { x: x + 32, y: y + 32 },
    ];
    for (let quadrant = 0; quadrant < quadrants.length; quadrant += 1) {
      const point = quadrants[quadrant];
      const isWhite = positive ? quadrant === 0 || quadrant === 3 : quadrant === 1 || quadrant === 2;
      (isWhite ? white : black).push(`<rect x="${point.x}" y="${point.y}" width="32" height="32"/>`);
    }
  }
  const opacity = String(2 / 255);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1024" viewBox="0 0 1920 1024" shape-rendering="crispEdges"><g fill="#000000" opacity="${opacity}">${black.join("")}</g><g fill="#ffffff" opacity="${opacity}">${white.join("")}</g></svg>`;
  return `data:image/svg+xml;base64,${Buffer.from(svg, "utf8").toString("base64")}`;
}

function entrySource({ shotPath, slug, scenes, totalFrames, watermark, diagnostics, fontSources }) {
  const props = JSON.stringify({ slug, scenes, totalFrames, fps: FPS, watermark, diagnostics });
  const sp44Pattern = JSON.stringify(createSp44PatternDataUri(slug));
  return `import React from "react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AbsoluteFill, Composition, Img, cancelRender, continueRender, delayRender, registerRoot, staticFile, useCurrentFrame } from "remotion";
import Shot from ${JSON.stringify(shotPath)};

const WIDTH = ${WIDTH};
const HEIGHT = ${HEIGHT};
const FPS = ${FPS};
const DEFAULT_PROPS = ${props};
const FONT_SOURCES = ${JSON.stringify(fontSources)};
const SP44_PATTERN = ${sp44Pattern};

let pinnedFontPromise = null;
const fontFailure = (stage, weight, status, registeredCount, matchCount, causeType) => {
  const error = new Error("Pinned Inter FontFace failure; stage=" + stage + "; weight=" + weight + "; status=" + status + "; registered=" + registeredCount + "; matches=" + matchCount + "; cause=" + causeType);
  error.name = "PinnedInterFontError";
  return error;
};

const ensurePinnedFonts = () => {
  if (pinnedFontPromise) return pinnedFontPromise;
  pinnedFontPromise = (async () => {
    if (typeof document === "undefined" || !document.fonts || typeof document.fonts.add !== "function" || typeof document.fonts.has !== "function" || typeof document.fonts.load !== "function" || typeof document.fonts.check !== "function" || typeof FontFace !== "function" || typeof atob !== "function") {
      throw fontFailure("api", "all", "unavailable", 0, 0, "UnsupportedAPI");
    }
    const expectedWeights = [400, 600, 700, 800];
    if (!Array.isArray(FONT_SOURCES) || FONT_SOURCES.length !== expectedWeights.length) {
      throw fontFailure("manifest", "all", "invalid", 0, 0, "UnexpectedFontCount");
    }
    const faces = [];
    for (let index = 0; index < expectedWeights.length; index += 1) {
      const source = FONT_SOURCES[index];
      const weight = expectedWeights[index];
      if (!source || source.weight !== weight || !Number.isSafeInteger(source.byteLength) || source.byteLength < 256 || source.byteLength > 512000 || typeof source.base64 !== "string") {
        throw fontFailure("manifest", weight, "invalid", faces.length, 0, "InvalidFontRecord");
      }
      let binary;
      try {
        binary = atob(source.base64);
      } catch (error) {
        throw fontFailure("decode", weight, "rejected", faces.length, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
      }
      if (binary.length !== source.byteLength || binary.slice(0, 4) !== "wOF2") {
        throw fontFailure("signature", weight, "invalid", faces.length, 0, "InvalidWoff2Data");
      }
      const bytes = new Uint8Array(binary.length);
      for (let byteIndex = 0; byteIndex < binary.length; byteIndex += 1) bytes[byteIndex] = binary.charCodeAt(byteIndex);
      let face;
      try {
        face = new FontFace("Inter", bytes, { style: "normal", weight: String(weight), display: "block" });
      } catch (error) {
        throw fontFailure("construct", weight, "rejected", faces.length, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
      }
      faces.push({ weight, face });
    }
    let loadedFaces;
    try {
      loadedFaces = await Promise.all(faces.map((item) => item.face.load()));
    } catch (error) {
      const failed = faces.find((item) => item.face.status !== "loaded");
      throw fontFailure("load", failed ? failed.weight : "unknown", failed ? failed.face.status : "rejected", faces.filter((item) => item.face.status === "loaded").length, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
    }
    for (let index = 0; index < faces.length; index += 1) {
      const item = faces[index];
      if (loadedFaces[index] !== item.face || item.face.status !== "loaded" || item.face.family !== "Inter" || item.face.weight !== String(item.weight) || item.face.style !== "normal") {
        throw fontFailure("loaded-reference", item.weight, item.face.status, index, 0, "FaceMismatch");
      }
      try {
        document.fonts.add(item.face);
      } catch (error) {
        throw fontFailure("register", item.weight, item.face.status, index, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
      }
      if (!document.fonts.has(item.face)) throw fontFailure("register-check", item.weight, item.face.status, index + 1, 0, "FaceNotRegistered");
    }
    try {
      await document.fonts.ready;
    } catch (error) {
      throw fontFailure("font-set-ready", "all", document.fonts.status, faces.length, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
    }
    for (const item of faces) {
      const descriptor = String(item.weight) + " 16px Inter";
      let matches;
      try {
        matches = await document.fonts.load(descriptor, "ShadowPlayer 012345");
      } catch (error) {
        throw fontFailure("weight-sample", item.weight, item.face.status, faces.length, 0, error && typeof error.name === "string" ? error.name : "UnknownError");
      }
      const exactReferenceLoaded = Array.isArray(matches) && matches.includes(item.face) && item.face.status === "loaded";
      if (!document.fonts.has(item.face) || !exactReferenceLoaded || !document.fonts.check(descriptor, "ShadowPlayer 012345")) {
        throw fontFailure("weight-sample-check", item.weight, item.face.status, faces.length, Array.isArray(matches) ? matches.length : 0, exactReferenceLoaded ? "FontSetCheckFailed" : "ExactFaceNotSelected");
      }
    }
    return faces;
  })();
  return pinnedFontPromise;
};

const resolveScene = (scenes, position) => {
  let low = 0;
  let high = scenes.length - 1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    const scene = scenes[middle];
    if (position < scene.from) high = middle - 1;
    else if (position >= scene.from + scene.durationInFrames) low = middle + 1;
    else return { scene, index: middle };
  }
  const index = Math.max(0, Math.min(scenes.length - 1, low));
  return { scene: scenes[index], index };
};

const measureLayout = (root, scene, index, localFrame) => {
  if (!root) return { id: scene.id, index, title: scene.title, frame: localFrame, measured: false, reason: "Shot wrapper was unavailable at the sampled frame." };
  const records = [];
  const issues = { outsideCanvas: [], subtitleZone: [], watermarkZone: [], clippedByAncestor: [], smallText: [], overlaps: [] };
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const add = (list, item, limit = 40) => { if (list.length < limit) list.push(item); };
  const intersects = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  const rectData = (rect) => ({
    left: Math.round(rect.left * 10) / 10,
    top: Math.round(rect.top * 10) / 10,
    right: Math.round(rect.right * 10) / 10,
    bottom: Math.round(rect.bottom * 10) / 10,
    width: Math.round(rect.width * 10) / 10,
    height: Math.round(rect.height * 10) / 10,
  });
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const text = (node.nodeValue || "").replace(/\\s+/g, " ").trim();
    if (!text) continue;
    const parent = node.parentElement;
    if (!parent) continue;
    let hidden = false;
    for (let element = parent; element; element = element.parentElement) {
      const style = window.getComputedStyle(element);
      if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) {
        hidden = true;
        break;
      }
      if (element === root.parentElement) break;
    }
    if (hidden) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = Array.from(range.getClientRects()).filter((rect) => rect.width > 0 && rect.height > 0).map(rectData);
    if (rects.length === 0) continue;
    const fontSize = Number.parseFloat(window.getComputedStyle(parent).fontSize) || 0;
    const record = { text: text.slice(0, 96), fontSize: Math.round(fontSize * 10) / 10, rects };
    records.push(record);
    if (fontSize > 0 && fontSize < 44) add(issues.smallText, { text: record.text, fontSize: record.fontSize, rect: rects[0] });
    for (const rect of rects) {
      if (rect.left < -3 || rect.top < -3 || rect.right > WIDTH + 3 || rect.bottom > HEIGHT + 3) {
        add(issues.outsideCanvas, { text: record.text, rect });
      }
      if (rect.bottom > 900 && rect.top < HEIGHT) add(issues.subtitleZone, { text: record.text, rect });
      if (intersects(rect, { left: 1690, top: 0, right: WIDTH, bottom: 145 })) {
        add(issues.watermarkZone, { text: record.text, rect });
      }
      for (let element = parent; element; element = element.parentElement) {
        const style = window.getComputedStyle(element);
        const clips = [style.overflow, style.overflowX, style.overflowY].some((value) => /^(hidden|clip|auto|scroll)$/u.test(value));
        if (clips) {
          const bounds = element.getBoundingClientRect();
          const clipBox = {
            left: bounds.left + element.clientLeft,
            top: bounds.top + element.clientTop,
            right: bounds.left + element.clientLeft + element.clientWidth,
            bottom: bounds.top + element.clientTop + element.clientHeight,
          };
          if (rect.left < clipBox.left - 3 || rect.top < clipBox.top - 3 || rect.right > clipBox.right + 3 || rect.bottom > clipBox.bottom + 3) {
            add(issues.clippedByAncestor, { text: record.text, rect, ancestor: element.tagName.toLowerCase(), className: String(element.className || "").slice(0, 96), clipBox });
          }
        }
        if (element === root.parentElement) break;
      }
    }
  }
  const overlapLimit = 40;
  for (let leftIndex = 0; leftIndex < records.length && issues.overlaps.length < overlapLimit; leftIndex += 1) {
    for (let rightIndex = leftIndex + 1; rightIndex < records.length && issues.overlaps.length < overlapLimit; rightIndex += 1) {
      for (const left of records[leftIndex].rects) {
        for (const right of records[rightIndex].rects) {
          const width = Math.min(left.right, right.right) - Math.max(left.left, right.left);
          const height = Math.min(left.bottom, right.bottom) - Math.max(left.top, right.top);
          if (width > 3 && height > 3) {
            add(issues.overlaps, { first: records[leftIndex].text, second: records[rightIndex].text, rectA: left, rectB: right }, overlapLimit);
            break;
          }
        }
      }
    }
  }
  let fontReady = null;
  try { fontReady = document.fonts.check("16px Inter"); } catch { fontReady = false; }
  return {
    id: scene.id,
    index,
    title: scene.title,
    frame: localFrame,
    measured: true,
    fontReady,
    textNodes: records.length,
    issueCounts: Object.fromEntries(Object.entries(issues).map(([key, value]) => [key, value.length])),
    issues,
  };
};

const Film = ({ slug, scenes, totalFrames, fps, watermark, diagnostics }) => {
  const [fontHandle] = useState(() => delayRender("Loading pinned Inter Latin fonts"));
  const globalFrame = useCurrentFrame();
  const shotRoot = useRef(null);
  const [fontsReady, setFontsReady] = useState(false);
  const current = resolveScene(scenes, globalFrame);
  const sceneFrame = Math.max(0, Math.min(current.scene.durationInFrames - 1, globalFrame - current.scene.from));
  useEffect(() => {
    let active = true;
    let settled = false;
    ensurePinnedFonts().then(() => {
      if (active && !settled) {
        settled = true;
        setFontsReady(true);
        continueRender(fontHandle);
      }
    }).catch((error) => {
      if (active && !settled) {
        settled = true;
        cancelRender(error);
      }
    });
    return () => {
      active = false;
      if (!settled) {
        settled = true;
        continueRender(fontHandle);
      }
    };
  }, [fontHandle]);
  useLayoutEffect(() => {
    if (!diagnostics || !fontsReady || sceneFrame !== Math.floor(current.scene.durationInFrames / 2)) return;
    const report = measureLayout(shotRoot.current, current.scene, current.index, sceneFrame);
    console.log("SHADOWPLAYER_LAYOUT_V1:" + JSON.stringify(report));
  }, [diagnostics, fontsReady, globalFrame, current.index, current.scene, sceneFrame]);
  return (
    <AbsoluteFill style={{ backgroundColor: "#061017", color: "#f1fbff", fontFamily: "Inter, Arial, sans-serif", overflow: "hidden" }}>
      <div ref={shotRoot} style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
        <Shot
          scene={current.scene}
          index={current.index}
          frame={sceneFrame}
          globalFrame={globalFrame}
          durationInFrames={current.scene.durationInFrames}
          totalFrames={totalFrames}
          fps={fps}
          scenes={scenes}
        />
      </div>
      {watermark ? (
        <Img
          src={staticFile("brand/kingsley-watermark.webp")}
          alt=""
          style={{
            position: "absolute",
            top: 22,
            right: 64,
            width: 112,
            height: 112,
            objectFit: "contain",
            opacity: 0.74,
            mixBlendMode: "screen",
            pointerEvents: "none",
            zIndex: 1000,
          }}
        />
      ) : null}
      <Img
        src={SP44_PATTERN}
        alt=""
        aria-hidden="true"
        style={{ position: "absolute", left: 0, top: 0, width: WIDTH, height: 1024, mixBlendMode: "normal", pointerEvents: "none", zIndex: 1001 }}
      />
    </AbsoluteFill>
  );
};

const Root = () => (
  <Composition
    id={${JSON.stringify("shadowplayer-" + slug)}}
    component={Film}
    width={WIDTH}
    height={HEIGHT}
    fps={FPS}
    durationInFrames={DEFAULT_PROPS.totalFrames}
    defaultProps={DEFAULT_PROPS}
  />
);

registerRoot(Root);
`;
}

async function buildComposition({ workDir, publicDir, slug, scenes, totalFrames, watermark, diagnostics, filmDir, fontSources }) {
  const entryPath = path.join(VIDEO_ROOT, `.render-entry-${slug}-${randomUUID()}.jsx`);
  const shotPath = path.join(filmDir, "index.jsx");
  const entryText = entrySource({ shotPath, slug, scenes, totalFrames, watermark, diagnostics, fontSources });
  const entryHandle = await open(entryPath, "wx");
  try {
    await entryHandle.writeFile(entryText, "utf8");
  } finally {
    await entryHandle.close();
  }
  const outDir = path.join(workDir, "bundle");
  const modulePaths = [NODE_MODULES];
  let serveUrl;
  try {
    serveUrl = await bundle({
      entryPoint: entryPath,
      rootDir: VIDEO_ROOT,
      outDir,
      publicDir,
      webpackOverride: (configuration) => {
        const current = configuration.resolve?.modules;
        const existing = Array.isArray(current) ? current : current ? [current] : [];
        return {
          ...configuration,
          resolve: {
            ...configuration.resolve,
            modules: [...modulePaths, ...existing],
          },
        };
      },
    });
  } finally {
    await unlink(entryPath);
  }
  const id = `shadowplayer-${slug}`;
  const inputProps = { slug, scenes, totalFrames, fps: FPS, watermark, diagnostics };
  const composition = await selectComposition({ serveUrl, id, inputProps });
  if (composition.width !== WIDTH || composition.height !== HEIGHT || composition.fps !== FPS || composition.durationInFrames !== totalFrames) {
    fail("Remotion selected composition does not match the fixed 1920×1080, 60 fps timeline.");
  }
  return { serveUrl, composition, inputProps };
}

async function validateOutputRoot(outputDir) {
  if (typeof outputDir !== "string" || !path.isAbsolute(outputDir)) {
    fail("OUT must be an absolute directory outside the Website checkout.");
  }
  const resolved = path.resolve(outputDir);
  const realCandidate = await resolveThroughExistingAncestor(resolved);
  if (isInside(await realpath(REPO_ROOT), realCandidate)) fail("OUT must be an absolute directory outside the Website checkout.");
  try {
    const metadata = await lstat(resolved);
    if (metadata.isSymbolicLink() || !metadata.isDirectory()) fail("OUT must be a regular directory, not a file or symlink.");
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }
  return resolved;
}

async function requireAbsent(target, label) {
  try {
    await lstat(target);
    fail(`${label} already exists; existing output will not be overwritten: ${target}`);
  } catch (error) {
    if (error?.code !== "ENOENT") throw error;
  }
}

async function encodeH264({ visualFile, audioFile, outputFile, totalFrames, maxBytes, workDir, label, copyFirst = false }) {
  const duration = totalFrames / FPS;
  if (copyFirst && audioFile) {
    await runCommand("ffmpeg", [
      "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", visualFile, "-i", audioFile,
      "-map", "0:v:0", "-map", "1:a:0",
      "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", String(AUDIO_RATE), "-ac", String(AUDIO_CHANNELS),
      "-map_metadata", "-1", "-movflags", "+faststart", outputFile,
    ]);
    const copiedBytes = (await stat(outputFile)).size;
    if (copiedBytes <= maxBytes) return { bytes: copiedBytes, bitrate: null, mode: "copy-video+aac" };
  }
  const audioReserve = audioFile ? Math.ceil((duration * AAC_BITRATE / 8) * 1.12) + 256_000 : 0;
  const safeBudget = Math.max(256_000, maxBytes - audioReserve - 250_000);
  let bitrate = Math.max(450_000, Math.floor((safeBudget * 8 / duration) * 0.96));
  const passLog = path.join(workDir, `${label}-h264-pass`);
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const firstPass = [
      "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", visualFile,
      "-map", "0:v:0", "-an", "-frames:v", String(totalFrames), "-r", String(FPS),
      "-c:v", "libx264", "-preset", "slow", "-b:v", String(bitrate), "-pix_fmt", "yuv420p",
      "-pass", "1", "-passlogfile", passLog, "-f", "null", "-",
    ];
    await runCommand("ffmpeg", firstPass);
    const secondPass = [
      "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", visualFile,
    ];
    if (audioFile) secondPass.push("-i", audioFile);
    secondPass.push("-map", "0:v:0");
    if (audioFile) secondPass.push("-map", "1:a:0");
    if (!audioFile) secondPass.push("-frames:v", String(totalFrames));
    secondPass.push(
      "-r", String(FPS),
      "-c:v", "libx264", "-preset", "slow", "-b:v", String(bitrate), "-pix_fmt", "yuv420p",
      "-pass", "2", "-passlogfile", passLog,
    );
    if (audioFile) secondPass.push("-c:a", "aac", "-b:a", "192k", "-ar", String(AUDIO_RATE), "-ac", String(AUDIO_CHANNELS));
    secondPass.push("-map_metadata", "-1", "-movflags", "+faststart", outputFile);
    await runCommand("ffmpeg", secondPass);
    const bytes = (await stat(outputFile)).size;
    if (bytes <= maxBytes) return { bytes, bitrate, mode: "two-pass-h264-fallback" };
    bitrate = Math.floor(bitrate * 0.88);
  }
  fail(`${label} could not meet its ${maxBytes}-byte size limit after four bounded encodes.`);
}

async function encodeHeroWebm({ visualFile, outputFile, totalFrames, maxBytes }) {
  const minimumBytes = 2_000_000;
  const durationSeconds = totalFrames / FPS;
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0 || maxBytes < minimumBytes) {
    fail("05-hero WebM requires a positive duration and a size range of at least 2,000,000 bytes.");
  }
  const minimumBitrate = Math.max(300_000, Math.ceil((minimumBytes * 8 / durationSeconds) * 0.55));
  const maximumBitrate = Math.max(minimumBitrate, Math.floor((maxBytes * 8 / durationSeconds) * 1.2));
  let bitrate = Math.min(maximumBitrate, Math.max(minimumBitrate, 2_450_000));
  let lastBytes = 0;
  let lastBitrate = bitrate;
  for (let attempt = 0; attempt < 5; attempt += 1) {
    lastBitrate = bitrate;
    const args = [
      "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", visualFile,
      "-map", "0:v:0", "-an", "-r", String(FPS),
      "-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "4", "-row-mt", "1", "-g", String(FPS),
      "-tile-columns", "2", "-pix_fmt", "yuv420p", "-b:v", String(bitrate),
      "-auto-alt-ref", "1", "-lag-in-frames", "25", "-map_metadata", "-1",
      "-cues_to_front", "1", "-f", "webm", outputFile,
    ];
    await runCommand("ffmpeg", args);
    const bytes = (await stat(outputFile)).size;
    lastBytes = bytes;
    if (bytes >= minimumBytes && bytes <= maxBytes) return { bytes, bitrate, attempt: attempt + 1 };
    const ratio = bytes < minimumBytes ? (minimumBytes / Math.max(bytes, 1)) * 1.1 : (maxBytes / bytes) * 0.9;
    const nextBitrate = Math.min(maximumBitrate, Math.max(minimumBitrate, Math.round(bitrate * ratio)));
    if (nextBitrate === bitrate) break;
    bitrate = nextBitrate;
  }
  fail(`05-hero WebM remained outside the ${minimumBytes}-${maxBytes}-byte target after bounded single-pass encodes (last output ${lastBytes} bytes at ${lastBitrate} bps).`);
}

async function writePoster(videoFile, outputFile, frame = 0, width = WIDTH) {
  const args = ["-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", videoFile];
  if (frame > 0) args.push("-ss", (frame / FPS).toFixed(3));
  const height = Math.round(width * HEIGHT / WIDTH);
  args.push(
    "-frames:v", "1", "-vf", `scale=${width}:${height}:flags=lanczos`, "-an",
    "-c:v", "libwebp", "-quality", "84", "-compression_level", "6", outputFile,
  );
  await runCommand("ffmpeg", args);
  await requireFile(outputFile, "generated WebP thumbnail");
}

async function makeChapters(outputDir, videoFile, scenes) {
  const starts = scenes.filter((scene) => typeof scene.chapter === "string");
  if (starts.length === 0) fail("This film requires chapter starts, but the timeline has none.");
  const thumbnailDir = path.join(outputDir, "thumbnails");
  await mkdir(thumbnailDir, { recursive: true });
  const chapters = [];
  for (const [index, scene] of starts.entries()) {
    const safeId = scene.id;
    const thumbnail = `thumbnails/${String(index + 1).padStart(2, "0")}-${safeId}.webp`;
    const representative = scene.from + Math.min(scene.durationInFrames - 1, Math.floor(scene.durationInFrames * 0.48));
    await writePoster(videoFile, path.join(outputDir, thumbnail), representative, WIDTH / 2);
    chapters.push({ title: scene.chapter, time: Number((scene.from / FPS).toFixed(3)), thumbnail });
  }
  const serialized = `${JSON.stringify(chapters, null, 2)}\n`;
  await writeFile(path.join(outputDir, "chapters.json"), serialized, "utf8");
}

async function probeFinalVideo(videoFile, expectedFrames, audioExpected, expectedCodec = "h264") {
  const { stdout } = await new Promise((resolve, reject) => {
    const child = spawn("ffprobe", [
      "-v", "error", "-count_frames", "-show_entries", "format=duration:stream=codec_type,codec_name,pix_fmt,width,height,r_frame_rate,sample_rate,channels,duration,duration_ts,time_base,nb_read_frames",
      "-of", "json", videoFile,
    ], { stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
    let out = "";
    let err = "";
    child.stdout.on("data", (chunk) => { out += chunk.toString(); });
    child.stderr.on("data", (chunk) => { err = `${err}${chunk}`.slice(-4_000); });
    child.once("error", (error) => reject(new RenderError(`Could not start ffprobe: ${error.message}`, { cause: error })));
    child.once("close", (code, signal) => {
      if (code === 0) resolve({ stdout: out });
      else reject(commandError("ffprobe", [videoFile], code, signal, err));
    });
  });
  const info = parseJson(stdout, "ffprobe output");
  const streams = Array.isArray(info.streams) ? info.streams : [];
  const video = streams.find((stream) => stream.codec_type === "video");
  const audio = streams.find((stream) => stream.codec_type === "audio");
  if (!video || video.width !== WIDTH || video.height !== HEIGHT || video.pix_fmt !== "yuv420p" || video.codec_name !== expectedCodec) {
    fail(`Encoded video does not match the required 1920×1080 ${expectedCodec} yuv420p format.`);
  }
  if (video.r_frame_rate !== "60/1") fail(`Encoded video must be 60 fps; ffprobe returned ${video.r_frame_rate}.`);
  if (Number(video.nb_read_frames) !== expectedFrames) fail(`Encoded video must contain exactly ${expectedFrames} frames.`);
  if (audioExpected) {
    if (!audio || audio.codec_name !== "aac" || audio.sample_rate !== String(AUDIO_RATE) || audio.channels !== AUDIO_CHANNELS) {
      fail("Encoded audio must be AAC, 48 kHz stereo.");
    }
  } else if (audio) {
    fail("05-hero must not contain an audio stream.");
  }
  const expectedSeconds = expectedFrames / FPS;
  const duration = Number(info.format?.duration);
  const durationTolerance = audioExpected ? (2 * 1024) / AUDIO_RATE : 1 / FPS + 0.03;
  if (!Number.isFinite(duration) || Math.abs(duration - expectedSeconds) > durationTolerance) {
    fail(`Encoded duration differs from the timeline (${duration}s vs ${expectedSeconds}s).`);
  }
  if (audioExpected) {
    const audioDuration = Number(audio.duration);
    if (!Number.isFinite(audioDuration) || Math.abs(audioDuration - expectedSeconds) > durationTolerance) {
      fail(`AAC duration differs from the timeline (${audioDuration}s vs ${expectedSeconds}s).`);
    }
  }
}

function browserLogText(entry) {
  if (typeof entry === "string") return entry;
  if (!entry || typeof entry !== "object") return "";
  for (const key of ["text", "message", "messageText"]) {
    if (typeof entry[key] === "string") return entry[key];
    if (entry[key] && typeof entry[key].text === "string") return entry[key].text;
  }
  if (Array.isArray(entry.args)) {
    return entry.args.map((argument) => {
      if (typeof argument === "string") return argument;
      if (typeof argument?.value === "string") return argument.value;
      if (typeof argument?.description === "string") return argument.description;
      return "";
    }).join(" ");
  }
  return "";
}

function collectLayoutLog(entry, reports) {
  const prefix = "SHADOWPLAYER_LAYOUT_V1:";
  const text = browserLogText(entry);
  const marker = text.indexOf(prefix);
  if (marker < 0) return false;
  try {
    const report = JSON.parse(text.slice(marker + prefix.length).trim());
    if (!report || typeof report.id !== "string" || !Number.isInteger(report.index)) return false;
    reports.set(report.id, report);
    return true;
  } catch {
    return false;
  }
}

async function writeLayoutReport(slug, reviewDir, scenes, reports, malformedCount) {
  const samples = scenes.map((scene, index) => reports.get(scene.id) ?? {
    id: scene.id,
    index,
    title: scene.title,
    measured: false,
    reason: "No valid fixed-prefix browser layout record was observed; this scene is not considered passed.",
  });
  const measuredSamples = samples.filter((sample) => sample.measured === true && Number.isInteger(sample.textNodes) && sample.textNodes >= 0);
  const missingSceneCount = samples.length - measuredSamples.length;
  const textNodeTotal = measuredSamples.reduce((sum, sample) => sum + sample.textNodes, 0);
  console.log(`${slug} layout text audit: ${textNodeTotal} visible text nodes across ${measuredSamples.length}/${samples.length} measured scenes; ${missingSceneCount} missing scenes.`);
  const report = {
    version: 1,
    modifiedBy: "OpenAI-Codex",
    width: WIDTH,
    height: HEIGHT,
    fps: FPS,
    malformedProbeRecords: malformedCount,
    textNodeTotal,
    measuredSceneCount: measuredSamples.length,
    missingSceneCount,
    scenes: samples,
  };
  await writeFile(path.join(reviewDir, "layout.json"), `${JSON.stringify(report, null, 2)}\n`, "utf8");
}

async function ensureOutputRoot(outputRoot) {
  await mkdir(outputRoot, { recursive: true });
  return outputRoot;
}

async function run(slug, outputArg) {
  const configBase = FILMS[slug];
  if (!configBase) fail(`Unknown film slug. Expected one of: ${Object.keys(FILMS).join(", ")}.`);
  const config = { ...configBase, slug };
  const outputRoot = await validateOutputRoot(outputArg);
  const outputDir = path.join(outputRoot, slug);
  const reviewDir = path.join(outputRoot, "review", slug);
  await requireAbsent(outputDir, `${slug} output directory`);
  await requireAbsent(reviewDir, `${slug} review directory`);
  const filmDir = path.join(VIDEO_ROOT, slug);
  await requireDirectory(filmDir, `${slug} source directory`);
  const storyboardFile = path.join(filmDir, "storyboard.json");
  const shotFile = path.join(filmDir, "index.jsx");
  const scriptFile = path.join(filmDir, "script.md");
  await requireFile(storyboardFile, `${slug} storyboard.json`);
  await requireFile(shotFile, `${slug} index.jsx`);
  await requireFile(scriptFile, `${slug} script.md`);
  const storyboard = parseJson(await readFile(storyboardFile, "utf8"), `${slug} storyboard.json`);
  validateStoryboard(storyboard, slug);
  await requireFile(path.join(VIDEO_ROOT, "tools", "score.py"), "shared score.py");

  const tempRootArg = process.env.RUNNER_TEMP && path.isAbsolute(process.env.RUNNER_TEMP) ? process.env.RUNNER_TEMP : os.tmpdir();
  const tempRoot = await realpath(tempRootArg);
  if (isInside(await realpath(REPO_ROOT), tempRoot)) fail("RUNNER_TEMP must be outside the Website checkout.");
  const workDir = await mkdtemp(path.join(tempRoot, `shadowplayer-video44-${slug}-`));
  console.log(`Scoring and rendering ${slug} in isolated work directory: ${workDir}`);

  // score.py owns the measured voice timeline, mixed WAV and captions. It is always the first pipeline stage.
  await runCommand("python3", [path.join(VIDEO_ROOT, "tools", "score.py"), slug, workDir], { cwd: REPO_ROOT });
  const score = await validateScoreFiles(workDir, config, storyboard);
  await requirePinnedPackages();
  const fontSources = await loadInterFontSources();

  const publicDir = await preparePublicDir(workDir, filmDir, config);
  let captureMap = null;
  if (slug === "02-website") captureMap = await loadCaptures(filmDir, publicDir);
  const scenes = addCaptureReferences(score.scenes, captureMap);
  await ensureOutputRoot(outputRoot);
  await requireAbsent(outputDir, `${slug} output directory`);
  await requireAbsent(reviewDir, `${slug} review directory`);
  await mkdir(outputDir, { recursive: true });
  await mkdir(reviewDir, { recursive: true });
  await copyFile(score.timelineFile, path.join(reviewDir, "timeline.json"));

  const bundleResult = await buildComposition({
    workDir,
    publicDir,
    slug,
    scenes,
    totalFrames: score.timeline.totalFrames,
    watermark: config.watermark,
    diagnostics: !config.hero,
    filmDir,
    fontSources,
  });
  const visualFile = path.join(workDir, `${slug}-visual-only.mp4`);
  let reportedProgress = -10;
  const layoutReports = new Map();
  let malformedLayoutReports = 0;
  await renderMedia({
    composition: bundleResult.composition,
    serveUrl: bundleResult.serveUrl,
    codec: "h264",
    outputLocation: visualFile,
    inputProps: bundleResult.inputProps,
    pixelFormat: "yuv420p",
    imageFormat: "png",
    crf: 16,
    x264Preset: "medium",
    concurrency: Math.max(1, Math.min(4, os.availableParallelism?.() ?? os.cpus().length)),
    logLevel: "error",
    onProgress: ({ progress }) => {
      if (!Number.isFinite(progress)) return;
      const mark = Math.max(0, Math.min(100, Math.floor(progress * 10) * 10));
      if (mark > reportedProgress) {
        reportedProgress = mark;
        console.log(`${slug} frame render ${mark}%`);
      }
    },
    onBrowserLog: (entry) => {
      if (!collectLayoutLog(entry, layoutReports)) {
        if (browserLogText(entry).includes("SHADOWPLAYER_LAYOUT_V1:")) malformedLayoutReports += 1;
      }
    },
  });
  await requireFile(visualFile, "Remotion visual intermediate");
  if (!config.hero) await writeLayoutReport(slug, reviewDir, scenes, layoutReports, malformedLayoutReports);

  const videoFile = path.join(outputDir, `${config.basename}.mp4`);
  const videoLimit = config.hero ? HERO_VIDEO_LIMIT : LONG_VIDEO_LIMIT;
  const encoded = await encodeH264({
    visualFile,
    audioFile: score.mixFile,
    outputFile: videoFile,
    totalFrames: score.timeline.totalFrames,
    maxBytes: videoLimit,
    workDir,
    label: slug,
    copyFirst: !config.hero,
  });
  await probeFinalVideo(videoFile, score.timeline.totalFrames, Boolean(score.mixFile));

  if (config.hero) {
    const webmFile = path.join(outputDir, `${config.basename}.webm`);
    const webm = await encodeHeroWebm({
      visualFile,
      outputFile: webmFile,
      totalFrames: score.timeline.totalFrames,
      maxBytes: HERO_VIDEO_LIMIT,
      workDir,
    });
    await probeFinalVideo(webmFile, score.timeline.totalFrames, false, "vp9");
    const poster = path.join(outputDir, "shadowplayer_05_hero-poster.webp");
    await writePoster(videoFile, poster, Math.floor(score.timeline.totalFrames * 0.52), WIDTH);
    console.log(`Hero outputs: MP4 ${encoded.bytes} bytes at ${encoded.bitrate ?? "copy"} (${encoded.mode}); WebM ${webm.bytes} bytes at ${webm.bitrate} bps.`);
  } else {
    const captionsOutput = path.join(outputDir, `${config.basename}.vtt`);
    await copyFile(score.captionsFile, captionsOutput);
    const firstScene = scenes[0];
    const posterFrame = firstScene.from + Math.min(firstScene.durationInFrames - 1, Math.floor(firstScene.durationInFrames * 0.48));
    await writePoster(videoFile, path.join(outputDir, "poster.webp"), posterFrame, WIDTH);
    if (config.chapters) await makeChapters(outputDir, videoFile, scenes);
    console.log(`${slug} MP4: ${encoded.bytes} bytes (${encoded.mode}${encoded.bitrate ? `, ${encoded.bitrate} bps` : ""}).`);
  }

  if (config.hero && (await stat(videoFile)).size > HERO_VIDEO_LIMIT) fail("05-hero MP4 exceeded 5,000,000 bytes.");
  console.log(`Completed ${slug}: ${score.timeline.totalFrames} frames at ${FPS} fps.`);
}

async function main() {
  const args = process.argv.slice(2);
  if (args.length !== 2) fail("Usage: node videos/tools/render.mjs <slug> <absolute-out-directory>");
  await run(args[0], args[1]);
}

main().catch((error) => {
  console.error(`Video render failed: ${error instanceof Error ? error.stack ?? error.message : String(error)}`);
  process.exitCode = 1;
});

// OpenAI-Codex
