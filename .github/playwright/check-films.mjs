// OpenAI-Codex_GitHubREPOManager01
import { createReadStream } from "node:fs";
import { appendFile, lstat, readFile, realpath, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { createHash } from "node:crypto";
import path from "node:path";
import { chromium, firefox, webkit } from "playwright";

const FIXED_PUBLISHED_BASE = "https://kingsleyhk0323.github.io/ShadowPlayer/";
const APP_PATH = "/ShadowPlayer/";
const VIDEO_IDS = ["01-tour", "02-website", "03-trailer", "04-tutorial"];
const LAYOUT_WIDTHS = [320, 390, 768, 1280, 1440];
const LOCALES = ["en", "zh-Hant", "ar", "de"];
const ALL_LOCALES = ["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"];
const FILM_COPY_KEYS = ["sectionTitle", "sectionIntro", "watchFilm", "title01", "title02", "title03", "title04", "duration", "playerLabel", "chaptersLabel", "chapterJump", "downloadMp4", "downloadCaptions", "captionLanguage", "englishAudioCaptions", "retry", "loadError", "captionsError", "manifestError", "heroPlay", "heroPause", "speedLabel", "closePlayer", "mute", "muteShortcut"];
const DELIVERY_MEDIA = [
  { id: "01-tour", field: "src", bytesField: "bytes", shaField: "sha256", relative: "01-tour/shadowplayer_01_project-tour_v1.mp4", minBytes: 1, maxBytes: 88_999_999 },
  { id: "02-website", field: "src", bytesField: "bytes", shaField: "sha256", relative: "02-website/shadowplayer_02_website-walkthrough_v1.mp4", minBytes: 1, maxBytes: 88_999_999 },
  { id: "03-trailer", field: "src", bytesField: "bytes", shaField: "sha256", relative: "03-trailer/shadowplayer_03_app-trailer_v1.mp4", minBytes: 1, maxBytes: 88_999_999 },
  { id: "04-tutorial", field: "src", bytesField: "bytes", shaField: "sha256", relative: "04-tutorial/shadowplayer_04_app-tutorial_v1.mp4", minBytes: 1, maxBytes: 88_999_999 },
  { id: "05-hero", field: "src", bytesField: "bytes", shaField: "sha256", relative: "05-hero/shadowplayer_05_hero-loop_v1.mp4", minBytes: 2_000_000, maxBytes: 5_000_000 },
  { id: "05-hero", field: "webm", bytesField: "webmBytes", shaField: "webmSha256", relative: "05-hero/shadowplayer_05_hero-loop_v1.webm", minBytes: 2_000_000, maxBytes: 5_000_000 }
];
const MEDIA_RANGE_LIMIT = 4 * 1024 * 1024;
const BASE_TIMEOUT_MS = 15_000;
const DELIVERY_TIMEOUT_MS = 90_000;
const DELIVERY_TOTAL_TIMEOUT_MS = 12 * 60 * 1000;
const DELIVERY_RETRY_DELAYS_MS = [2_000, 6_000];
const DELIVERY_MANIFEST_MAX_BYTES = 1_000_000;
const DELIVERY_ATTEMPTS = 3;
const failures = [];
const results = [];
const startedAt = Date.now();

function check(engine, category, condition, detail) {
  results.push({ engine, category, passed: Boolean(condition) });
  if (!condition) failures.push({ engine, category, detail: String(detail || "Check failed.").slice(0, 220) });
}

function safeDiagnosticTail(error) {
  const message = String(error?.message ?? error ?? "wait failed")
    .replace(/https?:\/\/[^\s"'<>]+/gi, "[url]")
    .replace(/\b(authorization)\b\s*[:=]\s*bearer\s+[^\s,;]+/gi, "$1=[redacted]")
    .replace(/\b(api[-_ ]?key|token|password|secret|authorization)\b\s*[:=]\s*[^\s,;]+/gi, "$1=[redacted]")
    .replace(/\bbearer\s+[^\s,;]+/gi, "Bearer [redacted]")
    .replace(/[A-Za-z]:[\\/][^\s"'<>]+/g, "[path]")
    .replace(/(?<![\w])\/(?:[\w.-]+\/)*[\w.-]+/g, "[path]")
    .replace(/\s+/g, " ")
    .trim();
  return message.slice(-140) || "wait failed";
}

function compactGeometry(items) {
  if (!Array.isArray(items) || !items.length) return "none";
  return items.slice(0, 2).map((item) => {
    const tag = String(item?.tag || "node").replace(/[^a-z0-9-]/gi, "").slice(0, 10);
    const id = String(item?.id || "").replace(/[^a-z0-9_-]/gi, "").slice(0, 18);
    const className = String(item?.className || "").replace(/[^a-z0-9_-]/gi, ".").replace(/\.+/g, ".").replace(/^\.|\.$/g, "").slice(0, 18);
    const rect = Array.isArray(item?.rect) ? item.rect.slice(0, 4).map((value) => Number.isFinite(value) ? Math.round(value) : "?").join(",") : "?";
    return `${tag}${id ? `#${id}` : ""}${className ? `.${className}` : ""}[${rect}]`;
  }).join(";");
}

function isInside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative === "" || (!relative.startsWith(`..${path.sep}`) && relative !== ".." && !path.isAbsolute(relative));
}

function isMediaUrl(value) {
  try { return /\.(?:mp4|webm)$/i.test(new URL(value).pathname); }
  catch { return false; }
}

function mediaId(value) {
  try {
    const match = new URL(value).pathname.match(/\/videos\/(05-hero|01-tour|02-website|03-trailer|04-tutorial)\//);
    return match?.[1] || "unknown";
  } catch { return "unknown"; }
}

function safeArtifactUrl(base, relative) {
  if (typeof relative !== "string" || !relative || relative.startsWith("/") || relative.includes("\\") || relative.includes(":") || relative.includes("?") || relative.includes("#") || relative.split("/").includes("..")) {
    throw new Error("Manifest contains an unsafe artifact path.");
  }
  const url = new URL(relative, base);
  if (url.origin !== new URL(base).origin || !url.pathname.startsWith(new URL(base).pathname)) {
    throw new Error("Manifest artifact escaped the website video directory.");
  }
  return url;
}

async function fetchWithRetry(url, label, attempts = 3) {
  let lastError;
  for (let attempt = 0; attempt < attempts; attempt++) {
    try {
      const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(BASE_TIMEOUT_MS) });
      if (response.ok) return response;
      lastError = new Error(`${label} returned HTTP ${response.status}.`);
    } catch (error) {
      lastError = error;
    }
    if (attempt + 1 < attempts) await new Promise((resolve) => setTimeout(resolve, 500 * (attempt + 1)));
  }
  throw lastError || new Error(`${label} could not be fetched.`);
}

function deliveryError(message, retryable = false) {
  const error = new Error(message);
  error.retryable = retryable;
  return error;
}

async function readBoundedResponse(response, maxBytes, collectBytes = false) {
  if (!response.body) throw deliveryError("Published response had no body.", true);
  const reader = response.body.getReader();
  const digest = createHash("sha256");
  const chunks = [];
  let byteCount = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!(value instanceof Uint8Array)) throw deliveryError("Published response stream was invalid.");
      byteCount += value.byteLength;
      if (byteCount > maxBytes) {
        try { await reader.cancel(); } catch { /* The bounded response is already rejected. */ }
        throw deliveryError("Published response exceeded its fixed byte limit.");
      }
      digest.update(value);
      if (collectBytes) chunks.push(Buffer.from(value));
    }
  } catch (error) {
    if (error?.retryable === false) throw error;
    throw deliveryError("Published response stream failed.", true);
  } finally {
    try { reader.releaseLock(); } catch { /* A cancelled stream has already released its reader. */ }
  }
  return { bytes: byteCount, sha256: digest.digest("hex"), body: collectBytes ? Buffer.concat(chunks, byteCount) : null };
}

async function fetchVerifiedBytes(url, label, { maxBytes, expectedBytes = null, expectedSha256 = null, collectBytes = false, deadlineMs = Number.POSITIVE_INFINITY }) {
  if (!(url instanceof URL) || url.search || url.hash || url.origin !== new URL(FIXED_PUBLISHED_BASE).origin) {
    throw new Error(`${label} URL is not a fixed query-free site URL.`);
  }
  let lastError = null;
  for (let attempt = 0; attempt < DELIVERY_ATTEMPTS; attempt++) {
    const remainingMs = deadlineMs - Date.now();
    if (remainingMs <= 0) {
      lastError = deliveryError(`${label} exceeded the overall delivery-check time limit.`);
      break;
    }
    let response;
    try {
      response = await fetch(url, {
        redirect: "manual",
        cache: "no-store",
        headers: { accept: "application/json, video/mp4, video/webm, application/octet-stream", "cache-control": "no-cache" },
        signal: AbortSignal.timeout(Math.max(1, Math.floor(Math.min(DELIVERY_TIMEOUT_MS, remainingMs))))
      });
    } catch {
      lastError = deliveryError(`${label} network request failed.`, true);
    }
    if (response) {
      if (response.status !== 200) {
        try { await response.body?.cancel(); } catch { /* The response is already rejected. */ }
        const temporary = response.status === 404 || response.status === 408 || response.status === 425 || response.status === 429 || response.status >= 500;
        lastError = deliveryError(`${label} returned HTTP ${response.status}; exact HTTP 200 is required.`, temporary);
      } else if (response.url && response.url !== url.href) {
        try { await response.body?.cancel(); } catch { /* The redirect response is already rejected. */ }
        lastError = deliveryError(`${label} changed URL or redirected.`, false);
      } else {
        try {
          const measured = await readBoundedResponse(response, maxBytes, collectBytes);
          if (expectedBytes !== null && measured.bytes !== expectedBytes) {
            lastError = deliveryError(`${label} byte count disagrees with the checkout manifest.`, true);
          } else if (expectedSha256 !== null && measured.sha256 !== expectedSha256) {
            lastError = deliveryError(`${label} SHA-256 disagrees with the checkout manifest.`, true);
          } else {
            return { status: response.status, url: response.url || url.href, ...measured };
          }
        } catch (error) {
          lastError = error;
        }
      }
    }
    if (lastError?.retryable !== true || attempt + 1 >= DELIVERY_ATTEMPTS) break;
    const retryDelay = Math.min(DELIVERY_RETRY_DELAYS_MS[attempt] ?? DELIVERY_RETRY_DELAYS_MS.at(-1), Math.max(0, deadlineMs - Date.now()));
    if (retryDelay <= 0) break;
    await new Promise((resolve) => setTimeout(resolve, retryDelay));
  }
  throw lastError || new Error(`${label} could not be verified.`);
}

function decodeManifestBytes(bytes, label) {
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    throw new Error(`${label} is not valid UTF-8 JSON.`);
  }
}

async function checkPublishedDelivery(base) {
  let checkoutBytes = null;
  let checkoutManifest = null;
  try {
    const videosRoot = path.resolve(process.cwd(), "videos");
    const manifestPath = path.join(videosRoot, "manifest.json");
    const rootInfo = await lstat(videosRoot);
    const manifestInfo = await lstat(manifestPath);
    if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink() || !manifestInfo.isFile() || manifestInfo.isSymbolicLink()) {
      throw new Error("Checkout manifest is not a regular file beneath the videos directory.");
    }
    checkoutBytes = await readFile(manifestPath);
    if (checkoutBytes.length < 1 || checkoutBytes.length > DELIVERY_MANIFEST_MAX_BYTES) {
      throw new Error("Checkout manifest size is outside the fixed limit.");
    }
    checkoutManifest = decodeManifestBytes(checkoutBytes, "Checkout manifest");
  } catch (error) {
    check("Published delivery", "checkout-manifest", false, safeDiagnosticTail(error));
  }

  const manifestUrl = new URL("videos/manifest.json", base);
  const deadlineMs = Date.now() + DELIVERY_TOTAL_TIMEOUT_MS;
  let publishedBytes = null;
  let publishedManifest = null;
  try {
    const measured = await fetchVerifiedBytes(manifestUrl, "Published manifest", {
      maxBytes: DELIVERY_MANIFEST_MAX_BYTES,
      expectedBytes: checkoutBytes?.length ?? null,
      expectedSha256: checkoutBytes ? sha256(checkoutBytes) : null,
      collectBytes: true,
      deadlineMs,
    });
    publishedBytes = measured.body;
    publishedManifest = decodeManifestBytes(publishedBytes, "Published manifest");
  } catch (error) {
    check("Published delivery", "manifest-fetch", false, safeDiagnosticTail(error));
  }

  const sameBytes = Boolean(checkoutBytes && publishedBytes && checkoutBytes.equals(publishedBytes));
  check("Published delivery", "manifest-raw-bytes-match-checkout", sameBytes,
    checkoutBytes && publishedBytes
      ? `checkoutBytes=${checkoutBytes.length}, publishedBytes=${publishedBytes.length}, checkoutSha256=${sha256(checkoutBytes)}, publishedSha256=${sha256(publishedBytes)}.`
      : "Checkout or published manifest bytes were unavailable.");
  const checkoutCommit = checkoutManifest?.sourceCommit;
  const publishedCommit = publishedManifest?.sourceCommit;
  const commitMatches = /^[0-9a-f]{40}$/.test(checkoutCommit || "") && publishedCommit === checkoutCommit;
  check("Published delivery", "manifest-source-commit-matches-checkout", commitMatches,
    `checkoutSourceCommit=${/^[0-9a-f]{40}$/.test(checkoutCommit || "") ? checkoutCommit : "invalid-or-unavailable"}, publishedSourceCommit=${/^[0-9a-f]{40}$/.test(publishedCommit || "") ? publishedCommit : "invalid-or-unavailable"}.`);

  const referenceManifest = checkoutManifest;
  const records = referenceManifest?.files;
  const videos = referenceManifest?.videos;
  for (const specification of DELIVERY_MEDIA) {
    try {
      if (base !== FIXED_PUBLISHED_BASE || !checkoutManifest || !Array.isArray(videos) || !records || typeof records !== "object" || Array.isArray(records)) {
        throw new Error("Checkout manifest is unavailable or has an invalid root structure.");
      }
      const matchingVideos = videos.filter((item) => item?.id === specification.id);
      if (matchingVideos.length !== 1) throw new Error(`Manifest entry count is invalid for ${specification.id}.`);
      const item = matchingVideos[0];
      const relative = specification.relative;
      if (item[specification.field] !== relative) throw new Error(`Manifest path is not the fixed path for ${specification.id}.`);
      const fileRecord = records[relative];
      if (!fileRecord || !Number.isSafeInteger(fileRecord.bytes) || fileRecord.bytes < specification.minBytes || fileRecord.bytes > specification.maxBytes || !/^[0-9a-f]{64}$/.test(fileRecord.sha256 || "")) {
        throw new Error(`Manifest file record is invalid for ${specification.id}.`);
      }
      if (item[specification.bytesField] !== fileRecord.bytes || item[specification.shaField] !== fileRecord.sha256) {
        throw new Error(`Video metadata and manifest file record disagree for ${specification.id}.`);
      }
      const url = new URL(`videos/${relative}`, base);
      const exactUrl = new URL(`videos/${relative}`, FIXED_PUBLISHED_BASE);
      if (url.href !== exactUrl.href || url.search || url.hash || exactUrl.search || exactUrl.hash) {
        throw new Error(`Media URL is not the fixed query-free site URL for ${specification.id}.`);
      }
      const measured = await fetchVerifiedBytes(url, `Published ${specification.id} ${specification.field}`, {
        maxBytes: specification.maxBytes,
        expectedBytes: fileRecord.bytes,
        expectedSha256: fileRecord.sha256,
        deadlineMs,
      });
      if (measured.status !== 200 || measured.url !== exactUrl.href || measured.bytes < specification.minBytes) {
        throw new Error(`Published response status, URL, or byte limit is invalid for ${specification.id}.`);
      }
      check("Published delivery", `media-${specification.id}-${specification.field}`, true,
        `HTTP 200, bytes=${measured.bytes}, sha256=${measured.sha256}, fixed query-free URL verified.`);
    } catch (error) {
      check("Published delivery", `media-${specification.id}-${specification.field}`, false, safeDiagnosticTail(error));
    }
  }
  return checkoutManifest ?? publishedManifest ?? {};
}

function sha256(bytes) {
  return createHash("sha256").update(bytes).digest("hex");
}

function parseVttTime(value) {
  const match = value.trim().match(/^(?:(\d{2,}):)?(\d{2}):(\d{2})\.(\d{3})$/);
  if (!match) return NaN;
  return Number(match[1] || 0) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(match[4]) / 1000;
}

function formatTime(seconds) {
  const value = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const remainder = value % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
    : `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function parseVtt(text, duration) {
  if (!/^WEBVTT(?:\s|$)/.test(text)) throw new Error("Caption file has no WEBVTT header.");
  const cues = [];
  const blocks = String(text).replace(/\r\n?/g, "\n").split(/\n{2,}/);
  for (const block of blocks) {
    const lines = block.split("\n").map((line) => line.trim());
    if (!lines.length || !lines[0] || /^WEBVTT(?:\s|$)/.test(lines[0]) || /^(?:NOTE|STYLE|REGION)(?:\s|$)/.test(lines[0])) continue;
    const timingIndex = lines.findIndex((line) => line.includes("-->"));
    if (timingIndex < 0) continue;
    const match = lines[timingIndex].match(/^((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})(?:\s+.*)?$/);
    if (!match) throw new Error("Caption cue has an invalid timecode.");
    const start = parseVttTime(match[1]);
    const end = parseVttTime(match[2]);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start || end > duration + 0.15) {
      throw new Error("Caption cue has an invalid or out-of-range timecode.");
    }
    const cueText = lines.slice(timingIndex + 1).filter(Boolean).join(" ").trim();
    if (!cueText) throw new Error("Caption cue has no visible text.");
    const identifier = timingIndex > 0 ? lines[timingIndex - 1] : "";
    cues.push({ identifier, start, end });
  }
  if (!cues.length) throw new Error("Caption file has no cues.");
  for (let index = 1; index < cues.length; index++) {
    if (cues[index].start < cues[index - 1].end - 0.001) throw new Error("Caption cues overlap.");
  }
  return cues;
}

function captionHref(base, data, id, item, locale) {
  if (!ALL_LOCALES.includes(locale)) throw new Error("Caption language is outside the fixed locale list.");
  if (locale === "en") {
    const url = new URL(artifactHref(base, data.videoBase, item.vtt));
    if (["01-tour", "02-website", "04-tutorial"].includes(id)) url.searchParams.set("v", "film44-gain12");
    return url.href;
  }
  const url = new URL("assets/film-captions/" + id + "/" + locale + ".vtt", base);
  if (url.origin !== new URL(base).origin || !url.pathname.startsWith(new URL(base).pathname) || url.search || url.hash) {
    throw new Error("Localized caption URL escaped the fixed site root.");
  }
  return url.href;
}

async function checkLocalizedCaptionAssets(base, id, item, englishCues) {
  for (const locale of ALL_LOCALES) {
    if (locale === "en") continue;
    const category = "localized-vtt-" + id + "-" + locale;
    try {
      const url = new URL("assets/film-captions/" + id + "/" + locale + ".vtt", base);
      const root = new URL(base);
      if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname) || url.search || url.hash) {
        throw new Error("Localized caption URL escaped the fixed site root.");
      }
      const response = await fetchWithRetry(url, "Localized captions " + id + " " + locale);
      const measured = await readBoundedResponse(response, 512 * 1024, true);
      if (!measured.body || measured.bytes < 1) throw new Error("Localized caption file is empty.");
      const text = new TextDecoder("utf-8", { fatal: true }).decode(measured.body);
      if (!/^NOTE(?:\s|$)/m.test(text)) throw new Error("Localized caption file lacks its required NOTE attribution.");
      const translatedCues = parseVtt(text, item.duration);
      const matches = translatedCues.length === englishCues.length && translatedCues.every((cue, index) => {
        const reference = englishCues[index];
        return cue.identifier === reference.identifier && Math.abs(cue.start - reference.start) <= 0.001 && Math.abs(cue.end - reference.end) <= 0.001;
      });
      if (!matches) throw new Error("Localized caption cue numbering or timecodes disagree with the English track.");
      check("Caption delivery", category, true, "HTTP " + response.status + ", bytes=" + measured.bytes + ", cues=" + translatedCues.length + ".");
    } catch (error) {
      check("Caption delivery", category, false, safeDiagnosticTail(error));
    }
  }
}
async function checkedAsset(base, manifest, relative) {
  const record = manifest.files?.[relative];
  if (!record || !Number.isSafeInteger(record.bytes) || record.bytes < 1 || record.bytes > 16 * 1024 * 1024 || !/^[0-9a-f]{64}$/.test(record.sha256 || "")) {
    throw new Error(`Manifest hash record is missing for ${relative}.`);
  }
  const response = await fetchWithRetry(safeArtifactUrl(base, relative), `Asset ${relative}`);
  const bytes = Buffer.from(await response.arrayBuffer());
  if (bytes.byteLength !== record.bytes || sha256(bytes) !== record.sha256) {
    throw new Error(`Asset bytes or SHA-256 disagree with the manifest for ${relative}.`);
  }
  return bytes;
}

async function loadManifest(base, suppliedManifest = null) {
  const manifestUrl = new URL("videos/manifest.json", base);
  let manifest = suppliedManifest;
  if (!manifest) {
    const response = await fetchWithRetry(manifestUrl, "Video manifest");
    manifest = await response.json();
  }
  if (manifest?.version !== 1 || manifest?.fps !== 60 || !Array.isArray(manifest.videos) || manifest.videos.length !== 5) {
    throw new Error("Video manifest version, frame rate, or video count is invalid.");
  }
  const videoBase = new URL("videos/", base);
  const byId = new Map(manifest.videos.map((item) => [item?.id, item]));
  for (const id of [...VIDEO_IDS, "05-hero"]) {
    const item = byId.get(id);
    if (!item || typeof item.title !== "string" || !Number.isFinite(item.duration) || !Number.isSafeInteger(item.frames) || item.frames <= 0 || item.fps !== 60) {
      throw new Error(`Manifest video metadata is invalid for ${id}.`);
    }
    if (Math.abs(item.duration - item.frames / 60) > 1 / 60 + 0.001) throw new Error(`Manifest duration and frame count disagree for ${id}.`);
    for (const field of ["src", "poster"]) safeArtifactUrl(videoBase, item[field]);
    if (id !== "05-hero") {
      if (typeof item.vtt !== "string") throw new Error(`English captions are missing for ${id}.`);
      safeArtifactUrl(videoBase, item.vtt);
    }
    if (id === "05-hero") {
      if (typeof item.webm !== "string") throw new Error("Hero WebM is missing from the manifest.");
      safeArtifactUrl(videoBase, item.webm);
    }
    if (id === "03-trailer" && item.chapters !== null) throw new Error("The trailer must not declare stale chapter data.");
  }
  if (byId.size !== 5) throw new Error("Manifest contains duplicate or unexpected video ids.");

  const chaptersById = new Map();
  const cuesById = new Map();
  for (const id of VIDEO_IDS) {
    const item = byId.get(id);
    const poster = await checkedAsset(videoBase, manifest, item.poster);
    if (poster.byteLength < 64) throw new Error(`Poster is empty or too small for ${id}.`);
    if (item.vtt) {
      const vtt = (await checkedAsset(videoBase, manifest, item.vtt)).toString("utf8");
      const englishCues = parseVtt(vtt, item.duration);
      cuesById.set(id, englishCues);
      await checkLocalizedCaptionAssets(base, id, item, englishCues);
    }
    const expectedChapters = ["01-tour", "02-website", "04-tutorial"].includes(id);
    if (expectedChapters !== (typeof item.chapters === "string")) throw new Error(`Chapter manifest entry is missing or unexpected for ${id}.`);
    if (item.chapters) {
      const chapterBytes = await checkedAsset(videoBase, manifest, item.chapters);
      const chapters = JSON.parse(chapterBytes.toString("utf8"));
      if (!Array.isArray(chapters) || chapters.length === 0) throw new Error(`Chapter list is empty or invalid for ${id}.`);
      const chapterUrl = safeArtifactUrl(videoBase, item.chapters);
      for (const chapter of chapters) {
        if (typeof chapter?.title !== "string" || !chapter.title.trim() || !Number.isFinite(chapter.time) || chapter.time < 0 || chapter.time >= item.duration || typeof chapter.thumbnail !== "string" || !chapter.thumbnail.toLowerCase().endsWith(".webp") || chapter.thumbnail.startsWith("/") || chapter.thumbnail.includes("\\") || chapter.thumbnail.includes("?") || chapter.thumbnail.includes("#") || chapter.thumbnail.split("/").includes("..")) {
          throw new Error(`Chapter metadata is invalid for ${id}.`);
        }
        const thumbnailUrl = new URL(chapter.thumbnail, new URL("./", chapterUrl));
        if (thumbnailUrl.origin !== chapterUrl.origin || !thumbnailUrl.pathname.startsWith(new URL("./", chapterUrl).pathname)) throw new Error(`Chapter thumbnail escaped its directory for ${id}.`);
        const relative = thumbnailUrl.pathname.slice(videoBase.pathname.length);
        const thumbnail = await checkedAsset(videoBase, manifest, relative);
        if (thumbnail.byteLength < 64) throw new Error(`Chapter thumbnail is empty or too small for ${id}.`);
      }
      chaptersById.set(id, chapters);
    } else chaptersById.set(id, []);
  }
  const hero = byId.get("05-hero");
  await checkedAsset(videoBase, manifest, hero.poster);
  return { manifest, manifestUrl, videoBase, byId, chaptersById, cuesById };
}

const MIME_TYPES = new Map([
  [".html", "text/html; charset=utf-8"], [".css", "text/css; charset=utf-8"], [".js", "text/javascript; charset=utf-8"], [".mjs", "text/javascript; charset=utf-8"],
  [".json", "application/json; charset=utf-8"], [".xml", "application/xml; charset=utf-8"], [".txt", "text/plain; charset=utf-8"], [".vtt", "text/vtt; charset=utf-8"],
  [".svg", "image/svg+xml"], [".webp", "image/webp"], [".png", "image/png"], [".jpg", "image/jpeg"], [".jpeg", "image/jpeg"], [".gif", "image/gif"],
  [".mp4", "video/mp4"], [".webm", "video/webm"], [".woff2", "font/woff2"], [".woff", "font/woff"], [".ico", "image/x-icon"],
]);

function sendText(response, status, message) {
  const body = Buffer.from(`${message}\n`, "utf8");
  response.writeHead(status, { "content-type": "text/plain; charset=utf-8", "content-length": body.length, "cache-control": "no-store", "x-content-type-options": "nosniff" });
  response.end(body);
}

async function servePreviewRequest(root, request, response) {
  if (request.method !== "GET" && request.method !== "HEAD") return sendText(response, 405, "Method not allowed");
  let url;
  try { url = new URL(request.url || "/", "http://127.0.0.1"); }
  catch { return sendText(response, 400, "Bad request"); }
  if (url.search.length > 4096 || !url.pathname.startsWith(APP_PATH)) return sendText(response, 404, "Not found");
  let relative;
  try { relative = decodeURIComponent(url.pathname.slice(APP_PATH.length)); }
  catch { return sendText(response, 400, "Bad path encoding"); }
  if (relative.includes("\0") || relative.includes("\\") || relative.split("/").includes("..")) return sendText(response, 403, "Path rejected");
  let target = path.resolve(root, relative || ".");
  if (!isInside(root, target)) return sendText(response, 403, "Path rejected");
  try {
    let resolved = await realpath(target);
    if (!isInside(root, resolved)) return sendText(response, 403, "Path rejected");
    let info = await stat(resolved);
    if (info.isDirectory()) {
      target = path.join(resolved, "index.html");
      resolved = await realpath(target);
      if (!isInside(root, resolved)) return sendText(response, 403, "Path rejected");
      info = await stat(resolved);
    }
    if (!info.isFile()) return sendText(response, 404, "Not found");
    const headers = {
      "content-type": MIME_TYPES.get(path.extname(resolved).toLowerCase()) || "application/octet-stream",
      "accept-ranges": "bytes",
      "content-length": info.size,
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      "referrer-policy": "no-referrer",
    };
    let start = 0;
    let end = Math.max(0, info.size - 1);
    const range = request.headers.range;
    if (range) {
      const match = /^bytes=(\d*)-(\d*)$/.exec(range.trim());
      if (!match || (!match[1] && !match[2]) || info.size === 0) {
        response.writeHead(416, { ...headers, "content-range": `bytes */${info.size}`, "content-length": 0 });
        return response.end();
      }
      if (!match[1]) {
        const suffix = Number(match[2]);
        if (!Number.isSafeInteger(suffix) || suffix <= 0) {
          response.writeHead(416, { ...headers, "content-range": `bytes */${info.size}`, "content-length": 0 });
          return response.end();
        }
        start = Math.max(0, info.size - suffix);
      } else start = Number(match[1]);
      if (match[1] && match[2]) end = Number(match[2]);
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start >= info.size || end < start) {
        response.writeHead(416, { ...headers, "content-range": `bytes */${info.size}`, "content-length": 0 });
        return response.end();
      }
      end = Math.min(end, info.size - 1);
      headers["content-length"] = end - start + 1;
      headers["content-range"] = `bytes ${start}-${end}/${info.size}`;
      response.writeHead(206, headers);
    } else response.writeHead(200, headers);
    if (request.method === "HEAD") return response.end();
    const stream = createReadStream(resolved, { start, end });
    stream.on("error", () => response.destroy());
    stream.pipe(response);
  } catch (error) {
    sendText(response, error?.code === "ENOENT" ? 404 : 500, error?.code === "ENOENT" ? "Not found" : "Request failed");
  }
}

async function startPreviewServer() {
  const root = await realpath(process.cwd());
  const index = path.join(root, "index.html");
  const packageFile = path.join(root, ".github", "playwright", "package.json");
  const [indexInfo, packageInfo] = await Promise.all([stat(index), stat(packageFile)]);
  if (!indexInfo.isFile() || !packageInfo.isFile()) throw new Error("Preview must run with Website as the current working directory.");
  const server = createServer((request, response) => { void servePreviewRequest(root, request, response); });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => { server.removeListener("error", reject); resolve(); });
  });
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Preview server did not obtain a TCP port.");
  return { server, root, base: `http://127.0.0.1:${address.port}${APP_PATH}` };
}

async function installNetworkGuard(context, base, mediaPolicy, requests) {
  const allowed = new URL(base);
  await context.route("**/*", async (route) => {
    const request = route.request();
    let url;
    try { url = new URL(request.url()); }
    catch { await route.abort("blockedbyclient"); return; }
    if (url.origin !== allowed.origin || !url.pathname.startsWith(allowed.pathname)) {
      await route.abort("blockedbyclient");
      return;
    }
    if (!isMediaUrl(url.href)) { await route.continue(); return; }
    requests.push({ id: mediaId(url.href), url: url.pathname });
    if (mediaPolicy === "abort") {
      await route.abort("failed");
      return;
    }
    const headers = { ...request.headers() };
    const current = headers.range;
    const match = typeof current === "string" ? current.match(/^bytes=(?:(\d+)-(\d*)|-(\d+))$/) : null;
    if (match?.[3]) {
      const suffix = Number(match[3]);
      if (!Number.isSafeInteger(suffix) || suffix <= 0) {
        await route.abort("blockedbyclient");
        return;
      }
      headers.range = `bytes=-${Math.min(suffix, MEDIA_RANGE_LIMIT)}`;
      await route.continue({ headers });
      return;
    }
    const start = match ? Number(match[1]) : 0;
    if (!Number.isSafeInteger(start) || start < 0) {
      await route.abort("blockedbyclient");
      return;
    }
    const requestedEnd = match?.[2] ? Number(match[2]) : start + MEDIA_RANGE_LIMIT - 1;
    headers.range = `bytes=${start}-${Math.min(requestedEnd, start + MEDIA_RANGE_LIMIT - 1)}`;
    await route.continue({ headers });
  });
}

async function gotoWithRetry(page, url) {
  let lastError;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const response = await page.goto(url, { waitUntil: "domcontentloaded", timeout: BASE_TIMEOUT_MS });
      if (response?.status() === 200) return response;
      lastError = new Error(`Landing page returned HTTP ${response?.status() ?? "no response"}.`);
    } catch (error) { lastError = error; }
    if (attempt < 2) await page.waitForTimeout(500 * (attempt + 1));
  }
  throw lastError || new Error("Landing page could not be opened.");
}

async function rejectOptionalStorage(page) {
  const choices = page.locator(".sp-privacy .sp-privacy-actions button");
  await choices.first().waitFor({ state: "visible", timeout: 5_000 });
  if (await choices.count() < 2) throw new Error("Privacy panel has no reject-optional action.");
  await choices.nth(1).click();
  const state = await page.evaluate(() => ({
    consent: JSON.parse(localStorage.getItem("shadowplayer-consent") || "null"),
    preferences: window.shadowPrivacy?.preferences,
  }));
  if (state.consent?.preferences !== false || state.preferences !== false) throw new Error("Synthetic reject-optional choice did not disable preference storage.");
}

async function checkLayoutAndLocales(page, engine) {
  const picker = page.locator("#locale-select");
  check(engine, "locale-selector", await picker.count() === 1, "Expected one accessible locale selector.");
  let messages = null;
  try {
    messages = await page.evaluate(async () => {
      const response = await fetch(new URL("assets/film-strings.json?v=uxfix06-1", location.href), { cache: "no-store" });
      if (!response.ok) return null;
      return (await response.json())?.messages ?? null;
    });
  } catch { /* The locale assertions below report an unavailable same-origin dictionary. */ }
  check(engine, "film-copy-dictionary", Boolean(messages?.en?.sectionTitle), "Same-origin film strings are unavailable for locale verification.");
  const availableLocales = messages && typeof messages === "object" && !Array.isArray(messages) ? Object.keys(messages) : [];
  const exactLocaleSet = [...availableLocales].sort().join("|") === [...ALL_LOCALES].sort().join("|");
  const completeCopy = exactLocaleSet && ALL_LOCALES.every((locale) => {
    const copy = messages?.[locale];
    if (!copy || typeof copy !== "object" || Array.isArray(copy)) return false;
    const keys = Object.keys(copy);
    return keys.length === FILM_COPY_KEYS.length && FILM_COPY_KEYS.every((key) => typeof copy[key] === "string" && Boolean(copy[key].trim()));
  });
  check(engine, "film-copy-18-locales-25-keys-before-open", completeCopy,
    `localeCount=${availableLocales.length}, expectedLocales=${ALL_LOCALES.length}, keyCount=${Object.keys(messages?.en || {}).length}, expectedKeys=${FILM_COPY_KEYS.length}, captionsError=${Boolean(messages?.en?.captionsError)}.`);
  const selectedBeforeOpen = await page.locator('[data-film-select][aria-pressed="true"]').count();
  check(engine, "film-copy-checked-before-open", selectedBeforeOpen === 0, `Selected film cards before translation coverage check=${selectedBeforeOpen}.`);
  for (const locale of LOCALES) {
    try {
      await picker.selectOption(locale, { timeout: 4_000 });
      await page.waitForFunction((expected) => document.documentElement.lang === expected, locale, { timeout: 5_000 });
      const expectedDirection = locale === "ar" ? "rtl" : "ltr";
      const direction = await page.locator("html").getAttribute("dir");
      check(engine, `locale-${locale}`, direction === expectedDirection, `Unexpected document direction for ${locale}.`);
      const muteCopy = messages?.[locale];
      try {
        await page.waitForFunction(({ label, shortcut }) => {
          const button = document.querySelector("[data-film-mute]");
          const description = document.getElementById("film-mute-shortcut");
          return button?.textContent.trim() === label && description?.textContent.trim() === shortcut;
        }, { label: muteCopy?.mute, shortcut: muteCopy?.muteShortcut }, { timeout: 5_000 });
        check(engine, "film-mute-copy-" + locale, Boolean(muteCopy?.mute && muteCopy.muteShortcut),
          "Expected translated mute button and shortcut.");
      } catch {
        check(engine, "film-mute-copy-" + locale, false, "Mute button or shortcut was not translated.");
      }
      const expectedTitle = messages?.[locale]?.sectionTitle;
      if (typeof expectedTitle !== "string" || !expectedTitle.trim()) {
        check(engine, `film-jump-title-${locale}`, false, `No expected film section label is available for ${locale}.`);
      } else {
        try {
          await page.waitForFunction(({ expectedLocale, title }) => {
            const normalize = (value) => String(value || "").replace(/\s+/g, " ").trim();
            const entry = document.querySelector('[data-film-jump] [data-film-copy="sectionTitle"]');
            const heading = document.querySelector("#films-title");
            return document.documentElement.lang === expectedLocale && normalize(entry?.textContent) === title && normalize(heading?.textContent) === title;
          }, { expectedLocale: locale, title: expectedTitle }, { timeout: 5_000 });
        } catch { /* The following check reports a stale or missing asynchronous translation. */ }
        const textState = await page.evaluate(() => {
          const entry = document.querySelector('[data-film-jump] [data-film-copy="sectionTitle"]');
          const heading = document.querySelector("#films-title");
          const visible = (node) => {
            if (!node || node.hidden || !node.getClientRects().length) return false;
            const style = getComputedStyle(node);
            const rect = node.getBoundingClientRect();
            return style.display !== "none" && style.visibility !== "hidden" && Number(style.opacity) > 0 && rect.width > 0 && rect.height > 0;
          };
          const normalize = (value) => String(value || "").replace(/\s+/g, " ").trim();
          return { entry: normalize(entry?.textContent), heading: normalize(heading?.textContent), entryVisible: visible(entry), headingVisible: visible(heading) };
        });
        const notEnglishFallback = locale === "en" || expectedTitle !== messages?.en?.sectionTitle;
        check(engine, `film-jump-title-${locale}`, textState.entryVisible && textState.headingVisible && textState.entry === expectedTitle && textState.heading === expectedTitle && notEnglishFallback,
          `Film section link and heading did not show the expected ${locale} label.`);
      }
      if (locale === "de") {
        const longCopy = await page.locator('[data-film-copy="sectionIntro"]').textContent();
        check(engine, "long-copy", Boolean(longCopy?.trim()), "Localized long-copy sample is empty.");
      }
      for (const width of LAYOUT_WIDTHS) {
        await page.setViewportSize({ width, height: 800 });
        await page.waitForFunction((expectedWidth) => window.innerWidth === expectedWidth && window.innerHeight === 800, width, { timeout: 3_000 });
        await page.locator("[data-film-select]").first().waitFor({ state: "visible", timeout: 3_000 });
        const geometry = await page.evaluate(() => {
          const describe = (element) => {
            const rect = element.getBoundingClientRect();
            return {
              tag: element.tagName.toLowerCase(),
              id: element.id || "",
              className: typeof element.className === "string" ? element.className : "",
              rect: [rect.left, rect.top, rect.right, rect.bottom].map((value) => Math.round(value)),
            };
          };
          const viewport = document.documentElement.clientWidth;
          const cards = [...document.querySelectorAll("[data-film-select]")];
          const overflowElements = [...document.querySelectorAll("body *")].filter((element) => {
            const style = getComputedStyle(element);
            const rect = element.getBoundingClientRect();
            return element.getClientRects().length && style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && (rect.left < -1 || rect.right > viewport + 1);
          }).slice(0, 4).map(describe);
          return {
            viewport,
            scroll: document.documentElement.scrollWidth,
            cardCount: cards.length,
            cardsInside: cards.every((node) => { const rect = node.getBoundingClientRect(); return rect.width > 0 && rect.left >= -1 && rect.right <= viewport + 1; }),
            overflowElements,
          };
        });
        check(engine, `layout-${locale}-${width}`, geometry.scroll <= geometry.viewport + 1 && geometry.cardCount === 4 && geometry.cardsInside,
          `Viewport ${width}px: scroll=${geometry.scroll}, client=${geometry.viewport}, film cards=${geometry.cardCount}, overflow=${compactGeometry(geometry.overflowElements)}.`);
      }
    } catch (error) {
      check(engine, `locale-${locale}`, false, safeDiagnosticTail(error));
    }
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  return messages;
}

async function checkExpandedPlayerLayout(page, engine) {
  const picker = page.locator("#locale-select");
  let englishReady = false;
  try {
    await picker.selectOption("en", { timeout: 4_000 });
    await page.waitForFunction(() => document.documentElement.lang === "en", null, { timeout: 5_000 });
    englishReady = true;
  } catch (error) {
    check(engine, "expanded-player-locale-en", false, safeDiagnosticTail(error));
  }
  const measure = async (locale, width, localeReady, height = 800) => {
    try {
      await page.setViewportSize({ width, height });
      await page.waitForFunction(({ expectedWidth, expectedHeight }) => window.innerWidth === expectedWidth && window.innerHeight === expectedHeight,
        { expectedWidth: width, expectedHeight: height }, { timeout: 3_000 });
      await page.locator("[data-film-player]").waitFor({ state: "visible", timeout: 5_000 });
      await page.locator("[data-film-player] > video[data-film-video]").waitFor({ state: "visible", timeout: 5_000 });
      const geometry = await page.evaluate(() => {
        const describe = (element) => {
          if (!element) return null;
          const rect = element.getBoundingClientRect();
          return {
            tag: element.tagName.toLowerCase(),
            id: element.id || "",
            className: typeof element.className === "string" ? element.className : "",
            rect: [rect.left, rect.top, rect.right, rect.bottom].map((value) => Math.round(value)),
          };
        };
        const viewport = document.documentElement.clientWidth;
        const player = document.querySelector("[data-film-player]");
        const video = player?.querySelector(":scope > video[data-film-video]");
        const next = document.querySelector("#approach");
        const playerRect = player?.getBoundingClientRect();
        const videoRect = video?.getBoundingClientRect();
        const nextRect = next?.getBoundingClientRect();
        const overflowElements = [...document.querySelectorAll("body *")].filter((element) => {
          const style = getComputedStyle(element);
          const rect = element.getBoundingClientRect();
          return element.getClientRects().length && style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && (rect.left < -1 || rect.right > viewport + 1);
        }).slice(0, 4).map(describe);
        const isVisible = (element) => Boolean(element && !element.hidden && element.getClientRects().length && getComputedStyle(element).display !== "none" && getComputedStyle(element).visibility !== "hidden");
        const interactive = [...(player?.querySelectorAll("button, a, select") || [])].filter(isVisible);
        if (isVisible(video)) interactive.unshift(video);
        const interactiveOverlaps = [];
        for (let first = 0; first < interactive.length; first++) {
          for (let second = first + 1; second < interactive.length; second++) {
            const left = interactive[first].getBoundingClientRect();
            const right = interactive[second].getBoundingClientRect();
            if (left.left < right.right - 1 && left.right > right.left + 1 && left.top < right.bottom - 1 && left.bottom > right.top + 1) {
              interactiveOverlaps.push([describe(interactive[first]), describe(interactive[second])]);
            }
          }
        }
        const videoWidth = videoRect?.width || 0;
        const videoHeight = videoRect?.height || 0;
        return {
          viewport,
          scroll: document.documentElement.scrollWidth,
          lang: document.documentElement.lang,
          playerVisible: Boolean(player && !player.hidden && playerRect?.width > 0 && getComputedStyle(player).visibility !== "hidden"),
          playerFits: Boolean(playerRect && playerRect.left >= -1 && playerRect.right <= viewport + 1),
          nextSectionExists: Boolean(nextRect),
          playerBeforeNext: Boolean(playerRect && nextRect && playerRect.bottom <= nextRect.top + 1),
          videoVisible: isVisible(video),
          videoAspectErrorPx: videoWidth > 0 && videoHeight > 0 ? Math.abs(videoWidth - videoHeight * 16 / 9) : Number.POSITIVE_INFINITY,
          videoObjectFit: video ? getComputedStyle(video).objectFit : "missing",
          interactiveOverlaps: interactiveOverlaps.slice(0, 6),
          player: describe(player),
          video: describe(video),
          next: describe(next),
          overflowElements,
        };
      });
      const passes = localeReady && geometry.lang === locale && geometry.playerVisible && geometry.playerFits && geometry.nextSectionExists && geometry.playerBeforeNext && geometry.scroll <= geometry.viewport + 1;
      check(engine, `expanded-player-${locale}-${width}x${height}`, passes,
        `Viewport ${width}x${height}: scroll=${geometry.scroll}/${geometry.viewport}, player=${compactGeometry([geometry.player])}, next=${compactGeometry([geometry.next])}, overflow=${compactGeometry(geometry.overflowElements)}.`);
      check(engine, `film-video-contain-${locale}-${width}x${height}`, geometry.videoVisible && geometry.videoObjectFit === "contain",
        `Video=${compactGeometry([geometry.video])}, objectFit=${geometry.videoObjectFit}.`);
      if (width === 320 || width === 390) {
        check(engine, `film-video-16x9-${locale}-${width}x${height}`, geometry.videoVisible && geometry.videoAspectErrorPx <= 1.5,
          `Video=${compactGeometry([geometry.video])}, aspectErrorPx=${Number.isFinite(geometry.videoAspectErrorPx) ? geometry.videoAspectErrorPx.toFixed(2) : "unavailable"}.`);
      }

      check(engine, `film-controls-unobscured-${locale}-${width}x${height}`, geometry.interactiveOverlaps.length === 0,
        `Overlapping player controls=${geometry.interactiveOverlaps.flat().map((item) => compactGeometry([item])).join(";") || "none"}.`);
    } catch (error) {
      check(engine, `expanded-player-${locale}-${width}`, false, safeDiagnosticTail(error));
    }
  };
  for (const width of LAYOUT_WIDTHS) await measure("en", width, englishReady);
  await measure("en", 320, englishReady, 568);
  await measure("en", 390, englishReady, 844);
  await measure("en", 1280, englishReady, 600);
  let germanReady = false;
  try {
    await picker.selectOption("de", { timeout: 4_000 });
    await page.waitForFunction(() => document.documentElement.lang === "de", null, { timeout: 5_000 });
    germanReady = true;
  } catch (error) {
    check(engine, "expanded-player-locale-de", false, safeDiagnosticTail(error));
  }
  await measure("de", 320, germanReady);
  await page.setViewportSize({ width: 1280, height: 800 });
  try {
    await picker.selectOption("en", { timeout: 4_000 });
    await page.waitForFunction(() => document.documentElement.lang === "en", null, { timeout: 5_000 });
  } catch (error) {
    check(engine, "expanded-player-locale-restore-en", false, safeDiagnosticTail(error));
  }
}

async function checkFilmJumpEntry(page, engine) {
  const jump = page.locator("[data-film-jump]");
  try {
    const snapshot = await jump.evaluateAll((nodes) => nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return { tag: node.tagName.toLowerCase(), width: rect.width, height: rect.height,
        titleCount: node.querySelectorAll('[data-film-copy="sectionTitle"]').length,
        label: node.getAttribute("aria-label") || node.innerText?.trim() || "" };
    }));
    const valid = snapshot.length === 1 && ["a", "button"].includes(snapshot[0].tag) && snapshot[0].width >= 44 &&
      snapshot[0].height >= 44 && snapshot[0].titleCount === 1 && Boolean(snapshot[0].label) && await jump.isVisible();
    check(engine, "film-jump-entry", valid, "Expected one visible, keyboard-capable, localized film jump target at least 44×44 CSS pixels.");
    if (!valid) return;
    await jump.focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => {
      const player = document.querySelector("[data-film-player]");
      const video = player?.querySelector(":scope > video[data-film-video]");
      const selected = document.querySelector('[data-film-select="01-tour"]');
      return Boolean(player && !player.hidden && getComputedStyle(player).display !== "none" &&
        document.querySelectorAll("[data-film-select]").length === 4 &&
        selected?.getAttribute("aria-pressed") === "true" && video?.paused === true);
    }, null, { timeout: 5_000 });
    check(engine, "keyboard-film-jump-opens-paused-01-tour", true, "Keyboard activation displayed the paused 01-tour player and four-film menu.");
    const initialTrack = await page.locator("[data-film-player] > video[data-film-video]").evaluate((node) => {
      const tracks = [...node.querySelectorAll(":scope > track[data-film-track]")];
      const track = tracks[0];
      return {
        count: tracks.length,
        src: track?.src || "",
        kind: track?.kind || "",
        lang: track?.srclang || "",
        label: track?.label || "",
        isDefault: track?.default ?? null,
        mode: track?.track?.mode || "missing",
        readyState: track?.readyState ?? -1,
      };
    });
    const initialDefaultMatches = initialTrack.count === 1 && Boolean(initialTrack.src) && initialTrack.kind === "subtitles" &&
      Boolean(initialTrack.lang) && Boolean(initialTrack.label) && initialTrack.isDefault === true;
    check(engine, "film-jump-initial-caption-default", initialDefaultMatches,
      `src=${initialTrack.src || "missing"}; kind=${initialTrack.kind || "missing"}; lang=${initialTrack.lang || "missing"}; label=${initialTrack.label || "missing"}; default=${initialTrack.isDefault}; expected=true; current=${initialTrack.mode}; previous=none (first entry).`);
    await page.evaluate((snapshot) => {
      window.__shadowPlayerCaptionModeBeforeFilmJumpClose = { ...snapshot, evidence: "before-close" };
    }, initialTrack);
    const close = page.locator("[data-film-close]");
    if (await close.count() === 1 && await close.isVisible()) await close.click({ timeout: 3_000 });
  } catch (error) {
    check(engine, "keyboard-film-jump-opens-paused-01-tour", false, safeDiagnosticTail(error));
  }
}
function voicePlaybackHref(base, data, id, item) {
  const siteBase = new URL(base);
  const manifestUrl = new URL("videos/manifest.json", siteBase);
  const videoBase = new URL("./", manifestUrl);
  if (manifestUrl.search || manifestUrl.hash || data.manifestUrl?.href !== manifestUrl.href ||
      data.manifestUrl.origin !== siteBase.origin || data.videoBase.href !== videoBase.href) {
    throw new Error("The fixed manifest URL did not pass the same-origin site check.");
  }
  const url = safeArtifactUrl(videoBase, item.src);
  if (url.origin !== manifestUrl.origin || url.search || url.hash) throw new Error("Voice film source is not a clean same-origin manifest asset URL.");
  if (!VIDEO_IDS.includes(id)) return url.href;
  url.searchParams.set("v", "film44-gain12");
  return url.href;
}
function artifactHref(base, videoBase, relative) {
  return safeArtifactUrl(videoBase, relative).href;
}

async function checkInitialMediaPolicy(page, engine, requests, reduced) {
  await page.waitForTimeout(350);
  if (reduced) {
    check(engine, "reduced-motion-no-video", requests.length === 0, `Observed ${requests.length} media request(s) with reduced motion.`);
    return;
  }
  const unexpected = requests.filter((request) => request.id !== "05-hero");
  check(engine, "initial-only-hero", unexpected.length === 0, `Initial page requested non-hero video media: ${unexpected.map((entry) => entry.id).join(", ")}.`);
}

async function checkFilmControls(page, engine, base, data, id, allowDecode, activate = true, firstSelection = false) {
  const item = data.byId.get(id);
  const card = page.locator(`[data-film-select="${id}"]`);
  const player = page.locator("[data-film-player]");
  const video = page.locator("[data-film-player] > video[data-film-video]");
  const mp4 = page.locator('[data-film-download="mp4"]');
  const vtt = page.locator('[data-film-download="vtt"]');
  const previousTrack = await video.evaluate((node, shouldActivate) => {
    const snapshotKey = "__shadowPlayerCaptionModeBeforeFilmJumpClose";
    const snapshot = window[snapshotKey];
    if (snapshot) {
      delete window[snapshotKey];
      return snapshot;
    }
    if (!shouldActivate) return null;
    const tracks = [...node.querySelectorAll(":scope > track[data-film-track]")];
    const track = tracks.length === 1 ? tracks[0] : null;
    if (!track) return null;
    return {
      count: tracks.length,
      src: track.src || "",
      kind: track.kind || "",
      lang: track.srclang || "",
      label: track.label || "",
      isDefault: track.default,
      mode: track.track?.mode || "missing",
      readyState: track.readyState ?? -1,
      evidence: "before-card-click",
    };
  }, activate);
  if (activate) await card.click();
  await page.waitForFunction((expected) => document.querySelector(`[data-film-select="${expected}"]`)?.getAttribute("aria-pressed") === "true", id, { timeout: 5_000 });
  await page.waitForFunction((expected) => {
    const params = new URLSearchParams(location.search);
    return params.get("film") === expected && Number.isFinite(Number(params.get("t"))) && location.hash === "#films";
  }, id, { timeout: 5_000 });
  check(engine, `selected-${id}`, await player.isVisible(), `Selected player was not visible for ${id}.`);
  const state = await page.evaluate(() => {
    const selector = document.querySelector("[data-film-caption-language]");
    const selectedOption = selector?.selectedOptions?.[0];
    const download = document.querySelector('[data-film-download="vtt"]');
    const videoNode = document.querySelector("[data-film-player] > video[data-film-video]");
    return {
      controls: videoNode?.controls ?? false,
      paused: videoNode?.paused ?? true,
      poster: videoNode?.poster || "",
      sources: [...(videoNode?.querySelectorAll(":scope > source") || [])].map((source) => ({ type: source.type, src: source.src })),
      track: [...(videoNode?.querySelectorAll(":scope > track[data-film-track]") || [])].map((track) => ({
        src: track.src, kind: track.kind, language: track.srclang, label: track.label, isDefault: track.default,
        readyState: track.readyState, mode: track.track?.mode || "missing",
      })),
      captionLocale: selector?.value || "",
      captionLabel: selectedOption?.textContent?.trim() || "",
      captionDownload: download?.href || "",
      captionFilename: download?.getAttribute("download")?.trim() || "",
    };
  });
  const expectedMp4 = voicePlaybackHref(base, data, id, item);
  const expectedWebm = item.webm ? artifactHref(base, data.videoBase, item.webm) : "";
  const expectedPoster = artifactHref(base, data.videoBase, item.poster);
  const expectedCaption = state.captionLocale ? captionHref(base, data, id, item, state.captionLocale) : "";
  const mp4Sources = state.sources.filter((source) => source.type === "video/mp4");
  const webmSources = state.sources.filter((source) => source.type === "video/webm");
  const actualMp4 = mp4Sources.length === 1 ? mp4Sources[0].src : "";
  const actualWebm = webmSources.length === 1 ? webmSources[0].src : "";
  const expectedSourceCount = item.webm ? 2 : 1;
  const nativeSourcesMatch = state.sources.length === expectedSourceCount && mp4Sources.length === 1 &&
    mp4Sources[0].src === expectedMp4 && webmSources.length === (item.webm ? 1 : 0) &&
    (!item.webm || webmSources[0].src === expectedWebm);
  check(engine, `native-controls-${id}`, state.controls, `Native video controls are absent for ${id}.`);
  check(engine, `native-source-types-count-and-urls-${id}`, nativeSourcesMatch,
    `Native MP4/WebM source MIME types, count, or URLs disagree with manifest for ${id}.`);
  check(engine, `src-poster-${id}`, actualMp4 === expectedMp4 && state.poster === expectedPoster,
    `Player MP4 or poster URL disagrees with manifest for ${id}.`);
  check(engine, `webm-${id}`, item.webm ? actualWebm === expectedWebm : actualWebm === "",
    `Optional WebM source disagrees with manifest for ${id}.`);
  check(engine, `card-poster-${id}`, await page.locator(`[data-film-poster="${id}"]`).evaluate((node) => node.currentSrc || node.src) === expectedPoster,
    `Card poster URL disagrees with manifest for ${id}.`);
  const trackMatches = Boolean(expectedCaption) && state.track.length === 1 && state.track[0].src === expectedCaption &&
    state.track[0].kind === "subtitles" && state.track[0].language === state.captionLocale &&
    state.track[0].label === state.captionLabel;
  const previousModeKnown = Boolean(previousTrack) && previousTrack.count === 1 && Boolean(previousTrack.src) &&
    previousTrack.kind === "subtitles" && Boolean(previousTrack.lang) && Boolean(previousTrack.label) &&
    typeof previousTrack.isDefault === "boolean" && ["disabled", "hidden", "showing"].includes(previousTrack.mode) &&
    Number.isInteger(previousTrack.readyState) && previousTrack.readyState >= 0;
  const expectedDefault = previousModeKnown
    ? !(previousTrack.mode === "disabled" && (!previousTrack.isDefault || previousTrack.readyState === 2))
    : (firstSelection ? true : null);
  const currentTrack = state.track[0] || {};
  const defaultMatches = expectedDefault !== null && state.track.length === 1 && currentTrack.isDefault === expectedDefault;
  check(engine, `caption-default-follows-previous-mode-${id}`, defaultMatches,
    `src=${currentTrack.src || "missing"}; kind=${currentTrack.kind || "missing"}; lang=${currentTrack.language || "missing"}; label=${currentTrack.label || "missing"}; default=${currentTrack.isDefault}; expected=${expectedDefault === null ? "unavailable" : expectedDefault}; current=${currentTrack.mode || "missing"}; previous=${previousTrack ? `${previousTrack.mode}/${previousTrack.isDefault}/${previousTrack.readyState} (${previousTrack.evidence || "observed"})` : "none (first entry)"}.`);
  const expectedFilename = expectedCaption ? new URL(expectedCaption).pathname.split("/").at(-1) : "";
  const filenameMatches = state.captionLocale === "en"
    ? state.captionFilename === expectedFilename
    : state.captionFilename === `${id}.${state.captionLocale}.vtt`;
  check(engine, `selected-native-caption-track-${id}`, trackMatches,
    `Track count=${state.track.length}, selected language=${state.captionLocale || "missing"}, label synchronized=${Boolean(state.track[0] && state.track[0].label === state.captionLabel)}.`);
  check(engine, `download-links-${id}`, await mp4.evaluate((node) => node.href) === expectedMp4 &&
    state.captionDownload === expectedCaption && filenameMatches,
    `MP4 or selected-language caption download URL/filename disagrees with the active ${id} track.`);

  const chapters = data.chaptersById.get(id) || [];
  const actualChapterItems = page.locator("[data-film-chapters] [data-film-chapter]");
  if (chapters.length) {
    try {
      await page.waitForFunction((expected) => document.querySelectorAll("[data-film-chapters] [data-film-chapter]").length === expected, chapters.length, { timeout: 7_000 });
    } catch { /* The count check below reports the missing asynchronous render. */ }
  }
  const actualCount = await actualChapterItems.count();
  check(engine, `chapter-count-${id}`, actualCount === chapters.length, `Expected ${chapters.length} chapters for ${id}; found ${actualCount}.`);
  if (actualCount === chapters.length) {
    for (let index = 0; index < chapters.length; index++) {
      const node = actualChapterItems.nth(index);
      const actual = await node.evaluate((element) => ({
        text: (element.textContent || "").replace(/\s+/g, " ").trim(),
        thumbs: [...element.querySelectorAll("img")].map((image) => image.src),
      }));
      const expected = chapters[index];
      const expectedThumb = new URL(expected.thumbnail, new URL("./", safeArtifactUrl(data.videoBase, item.chapters))).href;
      check(engine, `chapter-title-${id}-${index + 1}`, actual.text.includes(expected.title) && actual.text.includes(formatTime(expected.time)), `Chapter ${index + 1} title or time is missing for ${id}.`);
      check(engine, `chapter-thumbnail-${id}-${index + 1}`, actual.thumbs.includes(expectedThumb), `Chapter ${index + 1} thumbnail disagrees with manifest for ${id}.`);
    }
  }
  if (!allowDecode) {
    let statusVisible = false;
    try {
      await page.waitForFunction(() => Boolean(document.querySelector("[data-film-status]")?.textContent?.trim()), null, { timeout: 3_000 });
      statusVisible = true;
    } catch { /* Fallback anchors remain the user-visible recovery path. */ }
    check(engine, `fallback-after-media-block-${id}`, await mp4.isVisible() && await vtt.isVisible(), `Download fallback is unavailable after the synthetic media block for ${id}.`);
    check(engine, `failure-status-${id}`, statusVisible, `No status message followed the synthetic media failure for ${id}.`);
    const failedVideo = await video.evaluate((node) => ({ paused: node.paused, error: node.error?.code ?? null }));
    check(engine, `blocked-media-silent-${id}`, failedVideo.paused || failedVideo.error !== null, `The failed media request did not leave ${id} stopped.`);
  }
  if (id === "03-trailer") check(engine, "trailer-language-note", await page.locator("[data-film-language-note]").isHidden(), "Trailer retained the normal English language note.");
  return { video, item, chapters };
}
async function checkCaptionLanguageLifecycle(page, engine, base, data, id, locales, messages, injectFailure = false) {
  const item = data.byId.get(id);
  const selector = page.locator("[data-film-caption-language]");
  const video = page.locator("[data-film-player] > video[data-film-video]");
  const key = "__shadowPlayerCaptionProbe_" + id.replace(/[^a-z0-9]/gi, "_");
  if (!item) {
    check(engine, "caption-fixture-" + id, false, "Caption fixture is missing from the validated video manifest.");
    return;
  }
  try {
    const optionState = await selector.evaluateAll((nodes) => nodes.length === 1 ? [...nodes[0].options].map((option) => ({ value: option.value, label: option.textContent.trim() })) : []);
    const exactValues = optionState.map((option) => option.value).join("|") === ALL_LOCALES.join("|");
    const nativeLabels = optionState.length === ALL_LOCALES.length && optionState.every((option) => option.label && (option.value === "en" || option.label !== option.value));
    check(engine, "caption-language-options-18-" + id, exactValues && nativeLabels,
      `Caption options=${optionState.length}, exact locale order=${exactValues}, native labels=${nativeLabels}.`);
    if (!exactValues || !nativeLabels) return;

    await video.evaluate((node, probeKey) => {
      const probe = { node, loadStarts: 0, emptied: 0 };
      probe.onLoadStart = () => { probe.loadStarts++; };
      probe.onEmptied = () => { probe.emptied++; };
      node.addEventListener("loadstart", probe.onLoadStart);
      node.addEventListener("emptied", probe.onEmptied);
      window[probeKey] = probe;
    }, key);

    for (const locale of locales) {
      const expected = captionHref(base, data, id, item, locale);
      const before = await video.evaluate((node) => ({ source: node.currentSrc, time: node.currentTime, paused: node.paused, muted: node.muted, volume: node.volume }));
      await selector.selectOption(locale, { timeout: 4_000 });
      await page.waitForFunction(({ wantedLocale, wantedUrl }) => {
        const choice = document.querySelector("[data-film-caption-language]");
        const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
        return choice?.value === wantedLocale && track?.srclang === wantedLocale && track?.src === wantedUrl && (track?.readyState === 2 || track?.readyState === 3);
      }, { wantedLocale: locale, wantedUrl: expected }, { timeout: 8_000 });
      const state = await page.evaluate((probeKey) => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        const track = node?.querySelector(":scope > track[data-film-track]");
        const choice = document.querySelector("[data-film-caption-language]");
        const option = choice?.selectedOptions?.[0];
        const download = document.querySelector('[data-film-download="vtt"]');
        const probe = window[probeKey];
        return {
          trackCount: node?.querySelectorAll(":scope > track[data-film-track]").length || 0,
          locale: choice?.value || "",
          label: option?.textContent?.trim() || "",
          trackLabel: track?.label || "",
          source: track?.src || "",
          readyState: track?.readyState ?? 0,
          mode: track?.track?.mode || "",
          downloadUrl: download?.href || "",
          downloadName: download?.getAttribute("download") || "",
          video: Boolean(node),
          sameNode: Boolean(node && probe?.node === node),
          currentSrc: node?.currentSrc || "",
          currentTime: node?.currentTime ?? 0,
          paused: node?.paused ?? true,
          muted: node?.muted ?? true,
          volume: node?.volume ?? 0,
          loadStarts: probe?.loadStarts ?? -1,
          emptied: probe?.emptied ?? -1,
        };
      }, key);
      const expectedFilename = new URL(expected).pathname.split("/").at(-1);
      const filenameMatches = locale === "en"
        ? state.downloadName === expectedFilename
        : state.downloadName === `${id}.${locale}.vtt`;
      const samePlayback = state.video && state.sameNode && state.currentSrc === before.source && state.paused === before.paused &&
        state.muted === before.muted && state.volume === before.volume && state.currentTime >= before.time - 0.25 &&
        state.loadStarts === 0 && state.emptied === 0;
      const synchronized = state.trackCount === 1 && state.locale === locale && state.trackLabel === state.label &&
        state.source === expected && state.downloadUrl === expected && filenameMatches && state.readyState === 2 && state.mode === "showing";
      check(engine, `caption-track-sync-${id}-${locale}`, synchronized,
        `Track count=${state.trackCount}, locale=${state.locale}, loaded=${state.readyState === 2}, visible=${state.mode === "showing"}, download name matched=${filenameMatches}.`);
      check(engine, `caption-switch-preserves-player-${id}-${locale}`, samePlayback,
        `Source unchanged=${Boolean(state.currentSrc)}, playing=${!state.paused}, loadstart=${state.loadStarts}, emptied=${state.emptied}.`);
    }

    const previousLocale = await selector.inputValue();
    const disabledLocale = locales.find((locale) => locale !== previousLocale);
    if (disabledLocale) {
      const beforeDisabled = await video.evaluate((node, probeKey) => {
        const track = node.querySelector(":scope > track[data-film-track]");
        const probe = window[probeKey];
        if (!track?.track) throw new Error("The active native caption track is unavailable.");
        return { source: node.currentSrc, time: node.currentTime, paused: node.paused, muted: node.muted, volume: node.volume,
          mode: track.track.mode, loadStarts: probe?.loadStarts ?? -1, emptied: probe?.emptied ?? -1 };
      }, key);
      let disabledAfter;
      try {
        await video.evaluate((node) => { const track = node.querySelector(":scope > track[data-film-track]"); if (!track?.track) throw new Error("The active native caption track is unavailable."); track.track.mode = "disabled"; });
        const nativeClosed = await video.evaluate((node) => node.querySelector(":scope > track[data-film-track]")?.track?.mode === "disabled");
        await selector.selectOption(disabledLocale, { timeout: 4_000 });
        const disabledUrl = captionHref(base, data, id, item, disabledLocale);
        await page.waitForFunction(({ wantedLocale, wantedUrl }) => {
          const choice = document.querySelector("[data-film-caption-language]");
          const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
          return choice?.value === wantedLocale && track?.srclang === wantedLocale && track?.src === wantedUrl;
        }, { wantedLocale: disabledLocale, wantedUrl: disabledUrl }, { timeout: 8_000 });
        disabledAfter = await video.evaluate((node, probeKey) => {
          const track = node.querySelector(":scope > track[data-film-track]");
          const probe = window[probeKey];
          return { source: node.currentSrc, time: node.currentTime, paused: node.paused, muted: node.muted, volume: node.volume,
            mode: track?.track?.mode || "missing", loadStarts: probe?.loadStarts ?? -1, emptied: probe?.emptied ?? -1 };
        }, key);
        const preserved = nativeClosed && beforeDisabled.mode === "showing" && disabledAfter.mode === "disabled" && disabledAfter.source === beforeDisabled.source &&
          disabledAfter.paused === beforeDisabled.paused && disabledAfter.muted === beforeDisabled.muted && disabledAfter.volume === beforeDisabled.volume &&
          disabledAfter.time >= beforeDisabled.time - 0.25 && disabledAfter.loadStarts === 0 && disabledAfter.emptied === 0;
        check(engine, "caption-switch-preserves-native-cc-disabled-" + id, preserved,
          `User-disabled CC remained disabled=${disabledAfter.mode === "disabled"}, source preserved=${disabledAfter.source === beforeDisabled.source}, loadstart=${disabledAfter.loadStarts}, emptied=${disabledAfter.emptied}.`);
      } finally {
        await video.evaluate((node) => { const track = node.querySelector(":scope > track[data-film-track]"); if (track?.track) track.track.mode = "showing"; });
      }
      await page.waitForFunction(() => document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]")?.track?.mode === "showing", null, { timeout: 4_000 });
    }

    if (injectFailure) {
      const locale = "hi";
      let failedRequests = 0;
      const failedUrl = captionHref(base, data, id, item, locale);
      const original = await video.evaluate((node) => ({ source: node.currentSrc, time: node.currentTime, muted: node.muted, volume: node.volume }));
      await page.route("**/assets/film-captions/01-tour/hi.vtt", async (route) => {
        failedRequests++;
        await route.fulfill({ status: 404, contentType: "text/plain; charset=utf-8", body: "Synthetic caption failure." });
      });
      try {
        await selector.selectOption(locale, { timeout: 4_000 });
        const expectedError = messages?.[await page.locator("html").getAttribute("lang") || "en"]?.captionsError || "";
        const english = captionHref(base, data, id, item, "en");
        await page.waitForFunction(({ message, expectedUrl }) => {
          const select = document.querySelector("[data-film-caption-language]");
          const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
          const status = document.querySelector("[data-film-status]");
          const mp4 = document.querySelector('[data-film-download="mp4"]');
          return Boolean(message && select?.value === "en" && track?.srclang === "en" && track?.src === expectedUrl &&
            status?.textContent?.includes(message) && mp4?.href && !document.querySelector("[data-film-player] > video[data-film-video]")?.error);
        }, { message: expectedError, expectedUrl: english }, { timeout: 8_000 });
        await page.waitForTimeout(1_200);
        const fallback = await page.evaluate(() => {
          const node = document.querySelector("[data-film-player] > video[data-film-video]");
          const track = node?.querySelector(":scope > track[data-film-track]");
          const mp4 = document.querySelector('[data-film-download="mp4"]');
          const vtt = document.querySelector('[data-film-download="vtt"]');
          return { paused: node?.paused ?? true, time: node?.currentTime ?? 0, source: node?.currentSrc || "", muted: node?.muted ?? true,
            volume: node?.volume ?? 0, trackSource: track?.src || "", trackLanguage: track?.srclang || "", mp4: mp4?.href || "", vtt: vtt?.href || "" };
        });
        const fallbackOk = failedRequests > 0 && failedRequests <= 2 && fallback.source === original.source && fallback.trackSource === english &&
          fallback.trackLanguage === "en" && fallback.mp4 === voicePlaybackHref(base, data, id, item) && fallback.vtt === english &&
          fallback.muted === original.muted && fallback.volume === original.volume && fallback.time >= original.time - 0.25;
        check(engine, "caption-load-failure-falls-back-to-english-" + id, fallbackOk,
          `Failed requests=${failedRequests}, English fallback=${fallback.trackLanguage === "en"}, MP4 retained=${Boolean(fallback.mp4)}, source unchanged=${fallback.source === original.source}.`);
      } catch (error) {
        check(engine, "caption-load-failure-falls-back-to-english-" + id, false, safeDiagnosticTail(error));
      } finally {
        await page.unroute("**/assets/film-captions/01-tour/hi.vtt");
      }
      const manualLocale = "zh-Hant";
      await selector.selectOption(manualLocale, { timeout: 4_000 });
      await page.waitForFunction(({ wantedLocale, wantedUrl }) => {
        const select = document.querySelector("[data-film-caption-language]");
        const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
        return select?.value === wantedLocale && track?.srclang === wantedLocale && track?.src === wantedUrl && track.readyState === 2;
      }, { wantedLocale: manualLocale, wantedUrl: captionHref(base, data, id, item, manualLocale) }, { timeout: 8_000 });
    }
  } catch (error) {
    check(engine, "caption-language-lifecycle-" + id, false, safeDiagnosticTail(error));
  } finally {
    try {
      await video.evaluate((node, probeKey) => {
        const probe = window[probeKey];
        if (!probe) return;
        node.removeEventListener("loadstart", probe.onLoadStart);
        node.removeEventListener("emptied", probe.onEmptied);
        delete window[probeKey];
      }, key);
    } catch { /* A failed browser navigation already discarded the page-local probe. */ }
  }
}
async function waitForMetadata(page, minimumReadyState = 1, expectedSource = null) {
  await page.waitForFunction(({ minimum, source }) => {
    const node = document.querySelector("[data-film-player] > video[data-film-video]");
    return Boolean(node && (node.error || (node.readyState >= minimum && (!source || node.currentSrc === source))));
  }, { minimum: minimumReadyState, source: expectedSource }, { timeout: 20_000 });
  return page.locator("[data-film-player] > video[data-film-video]").evaluate((node) => ({ readyState: node.readyState, duration: node.duration, error: node.error?.code ?? null, currentSrc: node.currentSrc }));
}
async function checkDecodedFilm(page, engine, data, id, { activate = true, expectedPlaying = true, expectedTime = null, firstSelection = false } = {}) {
  const { video, item, chapters } = await checkFilmControls(page, engine, page.url(), data, id, true, activate, firstSelection);
  const expectedSource = voicePlaybackHref(page.url(), data, id, item);
  let metadata;
  try { metadata = await waitForMetadata(page, expectedPlaying ? 2 : 1, expectedPlaying ? expectedSource : null); }
  catch (error) {
    check(engine, `metadata-${id}`, false, `${id} metadata wait failed: ${safeDiagnosticTail(error)}`);
    if (expectedPlaying) check(engine, `decoded-frame-${id}`, false, `Timed out waiting for a decoded frame from ${id}.`);
    return { video, item, chapters, metadata: null };
  }
  const tolerance = Math.max(0.15, 2 / 60);
  check(engine, `metadata-${id}`, metadata.readyState >= 1 && metadata.error === null && Number.isFinite(metadata.duration) && Math.abs(metadata.duration - item.duration) <= tolerance,
    `Browser duration or decode state disagrees with manifest for ${id}.`);
  if (expectedPlaying) {
    check(engine, `decoded-frame-${id}`, metadata.readyState >= 2 && metadata.error === null && metadata.currentSrc === expectedSource,
      `Chrome did not reach decoded readyState 2 for the selected ${id} source.`);
    try {
      await page.waitForFunction(() => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && (!node.paused || node.error));
      }, null, { timeout: 8_000 });
    } catch { /* The playing-state assertion below reports a rejected or stuck start. */ }
    const playback = await video.evaluate((node) => ({ paused: node.paused, error: node.error?.code ?? null, currentSrc: node.currentSrc }));
    check(engine, `manual-selection-plays-${id}`, !playback.paused && playback.error === null, `Explicit selection did not play ${id}.`);
    check(engine, `current-source-${id}`, playback.currentSrc === voicePlaybackHref(page.url(), data, id, item), `The selected media source is not the requested ${id} clip.`);
  } else {
    if (expectedTime !== null) {
      await page.waitForFunction((target) => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && Math.abs(node.currentTime - target) < 0.3);
      }, expectedTime, { timeout: 8_000 });
    }
    const playback = await video.evaluate((node) => ({ paused: node.paused, currentTime: node.currentTime, error: node.error?.code ?? null }));
    const timeMatches = expectedTime === null || Math.abs(playback.currentTime - expectedTime) < 0.3;
    check(engine, `deep-link-paused-${id}`, playback.paused && playback.error === null && timeMatches, `Unclicked deep link did not remain paused at its requested position for ${id}.`);
  }
  return { video, item, chapters, metadata };
}

async function checkPlaybackAndCue(page, engine, decoded, data) {
  const { video, item, chapters } = decoded;
  if (!decoded.metadata || decoded.metadata.error !== null) {
    check(engine, "playback-controls", false, "Decoded media was unavailable for the real playback interaction.");
    check(engine, "seek-and-cue", false, "Decoded media was unavailable for the real caption seek.");
    check(engine, "chapter-seek", false, "Decoded media was unavailable for a real chapter click.");
    return;
  }
  const cues = data.cuesById.get("01-tour") || [];
  const cue = cues.find((entry) => entry.end - entry.start >= 0.15) || cues[0];
  const cueTime = cue ? Math.min(Math.max(cue.start + Math.min(0.15, (cue.end - cue.start) / 2), 0.05), item.duration - 0.25) : null;
  try {
    await video.evaluate((node) => { node.pause(); node.currentTime = 0; });
    await video.evaluate((node) => node.play());
    await page.waitForFunction(() => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      return Boolean(node && node.currentTime > 0.25);
    }, null, { timeout: 8_000 });
    check(engine, "playback-advances", true, "Playback time advanced.");
    await video.evaluate((node) => node.pause());
    const pausedAt = await video.evaluate((node) => ({ paused: node.paused, time: node.currentTime }));
    await page.waitForTimeout(300);
    const pausedAfter = await video.evaluate((node) => node.currentTime);
    check(engine, "pause-holds-time", pausedAt.paused && Math.abs(pausedAfter - pausedAt.time) < 0.12, "Pause did not hold the current playback time.");
  } catch (error) {
    check(engine, "playback-controls", false, safeDiagnosticTail(error));
  }

  if (!cue || cueTime === null) {
    check(engine, "cue-active", false, "No parsed English cue was available for playback verification.");
    check(engine, "seek-and-cue", false, "No parsed English cue was available for a real caption seek.");
  } else {
    try {
      await video.evaluate((node, target) => { node.currentTime = target; const track = node.querySelector("track[data-film-track]"); if (track?.track) track.track.mode = "showing"; }, cueTime);
      await page.waitForFunction((target) => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && Math.abs(node.currentTime - target) < 0.2);
      }, cueTime, { timeout: 8_000 });
      await page.waitForFunction(() => {
        const track = document.querySelector("[data-film-player] > video[data-film-video] track[data-film-track]")?.track;
        return Boolean(track && track.activeCues && track.activeCues.length > 0);
      }, null, { timeout: 6_000 });
      check(engine, "seek-and-cue", true, "Seek landed in an active English cue.");
    } catch (error) {
      check(engine, "seek-and-cue", false, safeDiagnosticTail(error));
    }
  }

  let chapterIndex = chapters.findIndex((chapter) => cueTime !== null && chapter.time > cueTime + 0.5);
  if (chapterIndex < 0 && chapters.length) chapterIndex = 0;
  if (chapterIndex < 0) {
    check(engine, "chapter-seek", false, "No manifest chapter target was available for a real click.");
    return;
  }
  const chapterTargetTime = chapters[chapterIndex].time;
  try {
    await page.locator("[data-film-chapters] [data-film-chapter]").nth(chapterIndex).click({ timeout: 5_000 });
    await page.waitForFunction((expected) => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      return Boolean(node && Math.abs(node.currentTime - expected) < 0.35);
    }, chapterTargetTime, { timeout: 8_000 });
    check(engine, "chapter-seek", true, "Chapter activation sought to the manifest time.");
  } catch (error) {
    let geometry = null;
    try {
      geometry = await page.evaluate((index) => {
        const buttons = [...document.querySelectorAll("[data-film-chapters] [data-film-chapter]")];
        const target = buttons[index];
        if (!target) return null;
        const describe = (element) => {
          if (!element) return null;
          const rect = element.getBoundingClientRect();
          return {
            tag: element.tagName.toLowerCase(),
            id: element.id || "",
            className: typeof element.className === "string" ? element.className : "",
            rect: [rect.left, rect.top, rect.right, rect.bottom].map((value) => Math.round(value)),
          };
        };
        const rect = target.getBoundingClientRect();
        const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
        return { target: describe(target), blocker: hit && !target.contains(hit) ? describe(hit) : null };
      }, chapterIndex);
    } catch { /* Keep the click failure even if the target was removed. */ }
    check(engine, "chapter-seek", false,
      `chapter=${chapterIndex},time=${chapterTargetTime.toFixed(3)}s,target=${compactGeometry([geometry?.target])},blocker=${compactGeometry([geometry?.blocker])},wait=${safeDiagnosticTail(error).slice(-70)}`);
  }
}

async function checkTutorialLateChapterVisibility(page, engine, data, decoded) {
  const id = "04-tutorial";
  const item = data.byId.get(id);
  const chapters = data.chaptersById.get(id) || [];
  const chapterIndex = chapters.length - 1;
  const chapter = chapters[chapterIndex];
  const firstChapterTime = chapters[0]?.time;
  if (!item || decoded?.item?.id !== id || decoded.metadata?.readyState < 2 || decoded.metadata?.error !== null || chapterIndex < 1 || !Number.isFinite(chapter?.time) || !Number.isFinite(firstChapterTime) || !Number.isFinite(chapters[chapterIndex - 1]?.time) || chapter.time <= firstChapterTime + 0.75 || chapter.time <= chapters[chapterIndex - 1].time) {
    check(engine, "tutorial-late-chapter-fixture", false, "The 04 tutorial lacks decoded media or a distinct final chapter target.");
    return;
  }

  const expectedSource = voicePlaybackHref(page.url(), data, id, item);
  const video = page.locator("[data-film-player] > video[data-film-video]");
  const chapterButtons = page.locator("[data-film-chapters] [data-film-chapter]");
  const targetTime = chapter.time;
  const startTime = Math.max(firstChapterTime, targetTime - 1);
  for (const [width, height] of [[320, 568], [390, 844], [1280, 800]]) {
    const label = `${width}x${height}`;
    try {
      await page.setViewportSize({ width, height });
      await page.waitForFunction(({ expectedWidth, expectedHeight }) => window.innerWidth === expectedWidth && window.innerHeight === expectedHeight,
        { expectedWidth: width, expectedHeight: height }, { timeout: 3_000 });
      await video.waitFor({ state: "visible", timeout: 5_000 });
      const metadata = await waitForMetadata(page, 2, expectedSource);
      if (metadata.readyState < 2 || metadata.error !== null || metadata.currentSrc !== expectedSource) throw new Error("Tutorial video metadata or source is not ready.");
      if (await chapterButtons.count() !== chapters.length) throw new Error("Tutorial chapter button count changed after selection.");
      await video.evaluate((node, time) => { node.pause(); node.currentTime = time; }, startTime);
      await page.waitForFunction(({ time, source }) => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && node.paused && node.error === null && node.currentSrc === source && Math.abs(node.currentTime - time) <= 0.25);
      }, { time: startTime, source: expectedSource }, { timeout: 5_000 });
      const before = await video.evaluate((node) => ({ paused: node.paused, currentTime: node.currentTime, error: node.error?.code ?? null }));
      if (!before.paused || before.error !== null || Math.abs(before.currentTime - startTime) > 0.25) throw new Error("Tutorial video was not paused at the distinct pre-chapter time.");
      const lateChapter = chapterButtons.nth(chapterIndex);
      await lateChapter.waitFor({ state: "visible", timeout: 5_000 });
      await lateChapter.click({ timeout: 5_000 });
      await page.waitForFunction(({ time, source }) => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        return Boolean(node && node.readyState >= 2 && node.error === null && node.currentSrc === source && Math.abs(node.currentTime - time) <= 0.35);
      }, { time: targetTime, source: expectedSource }, { timeout: 8_000 });
      const after = await video.evaluate((node) => ({ paused: node.paused, currentTime: node.currentTime, readyState: node.readyState, error: node.error?.code ?? null, currentSrc: node.currentSrc }));
      const seekMatches = after.readyState >= 2 && after.error === null && after.currentSrc === expectedSource && Math.abs(after.currentTime - targetTime) <= 0.35;
      check(engine, `tutorial-late-chapter-seek-${label}`, seekMatches,
        `target=${targetTime.toFixed(3)}s, actual=${Number.isFinite(after.currentTime) ? after.currentTime.toFixed(3) : "unavailable"}s, paused=${after.paused}, error=${after.error}.`);
      check(engine, `tutorial-late-chapter-remains-paused-${label}`, after.paused,
        `target=${targetTime.toFixed(3)}s, actual=${Number.isFinite(after.currentTime) ? after.currentTime.toFixed(3) : "unavailable"}s, paused=${after.paused}.`);

      let visibleStateReached = false;
      try {
        await page.waitForFunction(() => {
          const node = document.querySelector("[data-film-player] > video[data-film-video]");
          const header = document.querySelector("header.nav--home");
          if (!node || !header) return false;
          const headerStyle = getComputedStyle(header);
          const videoRect = node.getBoundingClientRect();
          const headerRect = header.getBoundingClientRect();
          const visible = (element) => {
            if (element.hidden || !element.getClientRects().length) return false;
            for (let current = element; current; current = current.parentElement) {
              const style = getComputedStyle(current);
              if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) return false;
            }
            return true;
          };
          const videoVisible = visible(node);
          const headerVisible = visible(header);
          return videoVisible && headerVisible && (headerStyle.position === "fixed" || headerStyle.position === "sticky") && videoRect.width > 0 && videoRect.height > 0 && videoRect.left >= -1 && videoRect.right <= document.documentElement.clientWidth + 1 && videoRect.top >= headerRect.bottom - 1 && videoRect.bottom <= window.innerHeight + 1;
        }, null, { timeout: 5_000 });
        visibleStateReached = true;
      } catch { /* Geometry below reports the actual final viewport state. */ }
      const geometry = await page.evaluate(() => {
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        const header = document.querySelector("header.nav--home");
        if (!node || !header) return { video: null, header: null, viewportWidth: document.documentElement.clientWidth, viewportHeight: window.innerHeight, headerPosition: "missing", videoVisible: false };
        const videoRect = node.getBoundingClientRect();
        const headerRect = header.getBoundingClientRect();
        const headerStyle = getComputedStyle(header);
        const visible = (element) => {
          if (element.hidden || !element.getClientRects().length) return false;
          for (let current = element; current; current = current.parentElement) {
            const style = getComputedStyle(current);
            if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) return false;
          }
          return true;
        };
        const videoVisible = visible(node);
        const headerVisible = visible(header);
        const fullyVisible = videoVisible && headerVisible && (headerStyle.position === "fixed" || headerStyle.position === "sticky") && videoRect.width > 0 && videoRect.height > 0 && videoRect.left >= -1 && videoRect.right <= document.documentElement.clientWidth + 1 && videoRect.top >= headerRect.bottom - 1 && videoRect.bottom <= window.innerHeight + 1;
        const describe = (element, rect) => ({ tag: element.tagName.toLowerCase(), id: element.id || "", className: typeof element.className === "string" ? element.className : "", rect: [rect.left, rect.top, rect.right, rect.bottom].map((value) => Math.round(value)) });
        return { video: describe(node, videoRect), header: describe(header, headerRect), viewportWidth: document.documentElement.clientWidth, viewportHeight: window.innerHeight, headerPosition: headerStyle.position, videoVisible, headerVisible, fullyVisible };
      });
      check(engine, `tutorial-late-chapter-video-visible-${label}`, visibleStateReached && geometry.fullyVisible,
        `video=${compactGeometry([geometry.video])}, header=${compactGeometry([geometry.header])}, viewport=${geometry.viewportWidth}x${geometry.viewportHeight}, headerPosition=${geometry.headerPosition}, videoVisible=${geometry.videoVisible}, headerVisible=${geometry.headerVisible}, fullFrameVisible=${geometry.fullyVisible}.`);
    } catch (error) {
      const detail = safeDiagnosticTail(error);
      check(engine, `tutorial-late-chapter-seek-${label}`, false, detail);
      check(engine, `tutorial-late-chapter-remains-paused-${label}`, false, "The late chapter action did not reach its paused-state check.");
      check(engine, `tutorial-late-chapter-video-visible-${label}`, false, "The late chapter action did not reach its viewport check.");
    }
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.waitForFunction(() => window.innerWidth === 1280 && window.innerHeight === 800, null, { timeout: 3_000 });
}
async function checkFilmRecoveryFocus(browser, engine, base) {
  const manifestHref = new URL("videos/manifest.json", base).href;
  const isManifest = (request) => request.method() === "GET" && request.url() === manifestHref;
  const cardSelector = '[data-film-select="01-tour"]';
  const otherSelector = '[data-film-select="02-website"]';
  const retrySelector = "[data-film-retry]";
  const focusVisible = async (page, selector) => page.locator(selector).evaluate((node) => {
    const rect = node.getBoundingClientRect();
    const nav = document.querySelector(".nav");
    const navRect = nav?.getBoundingClientRect();
    const position = nav ? getComputedStyle(nav).position : "";
    const top = navRect && ["fixed", "sticky"].includes(position) && navRect.top <= 0 ? navRect.bottom : 0;
    return document.activeElement === node && rect.bottom > top && rect.top < innerHeight;
  });
  for (const moveFocus of [false, true]) {
    const context = await browser.newContext({ viewport: { width: 390, height: 800 }, serviceWorkers: "block" });
    let release = () => {};
    const gate = new Promise((resolve) => { release = resolve; });
    const label = moveFocus ? "preserve" : "restore";
    try {
      await installNetworkGuard(context, base, "limited", []);
      const page = await context.newPage();
      let attempts = 0;
      const responses = [];
      const errors = [];
      page.on("pageerror", (error) => errors.push(safeDiagnosticTail(error)));
      page.on("response", (response) => {
        if (isManifest(response.request())) responses.push(response.status());
      });
      await page.route(manifestHref, async (route) => {
        if (!isManifest(route.request())) { await route.fallback(); return; }
        attempts += 1;
        if (attempts === 1) {
          await route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
          return;
        }
        if (moveFocus) await gate;
        await route.fallback();
      });
      await gotoWithRetry(page, base);
      await rejectOptionalStorage(page);
      const retry = page.locator(retrySelector);
      await retry.waitFor({ state: "visible", timeout: BASE_TIMEOUT_MS });
      await retry.focus();
      if (!await retry.evaluate((node) => document.activeElement === node)) throw new Error("Retry did not receive focus.");
      if (moveFocus) {
        await Promise.all([page.waitForRequest(isManifest, { timeout: BASE_TIMEOUT_MS }), page.keyboard.press("Enter")]);
        await page.locator(otherSelector).focus();
        release();
      } else {
        await page.keyboard.press("Enter");
      }
      await retry.waitFor({ state: "hidden", timeout: BASE_TIMEOUT_MS });
      const target = moveFocus ? otherSelector : cardSelector;
      await page.waitForFunction((selector) => document.activeElement === document.querySelector(selector), target, { timeout: 3_000 });
      const valid = await focusVisible(page, target);
      check(engine, "film-manifest-retry-focus-" + label,
        valid && attempts === 2 && responses.includes(503) && responses.includes(200) && errors.length === 0,
        "Retry must use the real manifest and preserve or restore the appropriate visible focus.");
    } catch (error) {
      check(engine, "film-manifest-retry-focus-" + label, false, safeDiagnosticTail(error));
    } finally {
      release();
      await context.close();
    }
  }
  const context = await browser.newContext({ viewport: { width: 390, height: 800 }, serviceWorkers: "block" });
  try {
    await installNetworkGuard(context, base, "limited", []);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(safeDiagnosticTail(error)));
    const share = new URL(base);
    share.searchParams.set("film", "01-tour");
    share.searchParams.set("t", "12");
    share.searchParams.set("lang", "en");
    share.hash = "films";
    await gotoWithRetry(page, share.href);
    await rejectOptionalStorage(page);
    await page.waitForFunction(() => document.documentElement.lang === "en" &&
      document.querySelector('[data-film-select="01-tour"]')?.getAttribute("aria-pressed") === "true" &&
      document.querySelector("video[data-film-video]")?.paused === true, null, { timeout: BASE_TIMEOUT_MS });
    const actual = new URL(page.url());
    check(engine, "film-english-share-paused", actual.searchParams.get("film") === "01-tour" &&
      actual.searchParams.get("t") === "12" && actual.searchParams.get("lang") === "en" &&
      actual.hash === "#films" && errors.length === 0, "English film shares must retain the paused selection and time.");
    const close = page.locator("[data-film-close]");
    await close.focus();
    await page.keyboard.press("Enter");
    await page.locator("[data-film-player]").waitFor({ state: "hidden", timeout: 3_000 });
    await page.waitForFunction((selector) => document.activeElement === document.querySelector(selector), cardSelector, { timeout: 3_000 });
    check(engine, "film-close-focus-visible", await focusVisible(page, cardSelector),
      "Closing must return focus to the selected card below the fixed navigation.");
  } catch (error) {
    check(engine, "film-english-share-and-close-focus", false, safeDiagnosticTail(error));
  } finally {
    await context.close();
  }
}

async function checkActiveFilmReselection(page, engine, base, data) {
  const id = "04-tutorial";
  const item = data.byId.get(id);
  const chapterTimes = (data.chaptersById.get(id) || []).map((chapter) => chapter.time);
  const expectedSource = item ? voicePlaybackHref(base, data, id, item) : "";
  const expectedTrack = item ? captionHref(base, data, id, item, "zh-Hant") : "";
  const video = page.locator("[data-film-player] > video[data-film-video]");
  const card = page.locator(`[data-film-select="${id}"]`);
  const rate = page.locator("[data-film-rate]");
  const probeName = "__shadowPlayerD8FilmReselectionProbe";
  let fixtureChecked = false;
  let stateChecked = false;
  let visibleChecked = false;
  let probeArmed = false;

  try {
    if (!item || !Number.isFinite(item.duration) || item.duration < 8 || chapterTimes.length < 2) throw new Error("The 04 tutorial lacks a valid multi-second reselect fixture.");
    const targetTime = Math.min(157, item.duration - 5);
    if (targetTime < 3) throw new Error("The 04 tutorial reselect position is too close to its opening.");
    await page.setViewportSize({ width: 320, height: 568 });
    await page.waitForFunction(() => window.innerWidth === 320 && window.innerHeight === 568, null, { timeout: 3_000 });
    const deepUrl = new URL(base);
    deepUrl.searchParams.set("film", id);
    deepUrl.searchParams.set("lang", "zh-Hant");
    deepUrl.searchParams.set("t", String(targetTime));
    deepUrl.hash = "films";
    await gotoWithRetry(page, deepUrl.href);
    await card.waitFor({ state: "visible", timeout: 5_000 });
    await card.scrollIntoViewIfNeeded({ timeout: 5_000 });
    await page.waitForFunction(({ source, trackSource, target, chapters }) => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      const tracks = [...(node?.querySelectorAll(":scope > track[data-film-track]") || [])];
      const chapterNodes = [...document.querySelectorAll("[data-film-chapters] [data-film-chapter]")];
      const card = document.querySelector('[data-film-select="04-tutorial"]');
      const chaptersReady = chapterNodes.length === chapters.length && chapterNodes.every((chapter, index) => {
        const time = Number(chapter.dataset.filmChapter);
        return Number.isFinite(time) && Math.abs(time - chapters[index]) < 0.001;
      });
      const params = new URLSearchParams(location.search);
      return Boolean(node && card?.getAttribute("aria-pressed") === "true" && document.documentElement.lang === "zh-Hant" && params.get("film") === "04-tutorial" && params.get("lang") === "zh-Hant"
        && node.readyState >= 2 && node.error === null && node.currentSrc === source && node.paused && Math.abs(node.currentTime - target) < 0.3
        && tracks.length === 1 && tracks[0].src === trackSource && tracks[0].readyState === 2 && chaptersReady);
    }, { source: expectedSource, trackSource: expectedTrack, target: targetTime, chapters: chapterTimes }, { timeout: 20_000 });

    await rate.waitFor({ state: "visible", timeout: 5_000 });
    await rate.selectOption("1.25");
    await card.scrollIntoViewIfNeeded({ timeout: 5_000 });
    const before = await video.evaluate((node, key) => {
      const trackNodes = [...node.querySelectorAll(":scope > track[data-film-track]")];
      const textTracks = [...node.textTracks];
      const chapterNodes = [...document.querySelectorAll("[data-film-chapters] [data-film-chapter]")];
      const cardNode = document.querySelector('[data-film-select="04-tutorial"]');
      const cardRect = cardNode?.getBoundingClientRect();
      const probe = { node, trackNodes, textTracks, loadStarts: 0, emptied: 0, trackLoads: 0, trackErrors: 0 };
      probe.onLoadStart = () => { probe.loadStarts += 1; };
      probe.onEmptied = () => { probe.emptied += 1; };
      probe.onTrackLoad = () => { probe.trackLoads += 1; };
      probe.onTrackError = () => { probe.trackErrors += 1; };
      node.addEventListener("loadstart", probe.onLoadStart);
      node.addEventListener("emptied", probe.onEmptied);
      for (const track of trackNodes) {
        track.addEventListener("load", probe.onTrackLoad);
        track.addEventListener("error", probe.onTrackError);
      }
      window[key] = probe;
      return {
        paused: node.paused,
        time: node.currentTime,
        source: node.currentSrc,
        trackCount: trackNodes.length,
        trackSource: trackNodes.length === 1 ? trackNodes[0].src : "",
        rate: node.playbackRate,
        selectedRate: document.querySelector("[data-film-rate]")?.value ?? "",
        chapterTimes: chapterNodes.map((chapter) => Number(chapter.dataset.filmChapter)),
        cardVisible: Boolean(cardNode && cardRect && cardRect.width > 0 && cardRect.height > 0 && cardRect.left >= -1 && cardRect.right <= document.documentElement.clientWidth + 1 && cardRect.top >= -1 && cardRect.bottom <= window.innerHeight + 1),
      };
    }, probeName);
    probeArmed = true;
    const fixtureReady = before.paused && Math.abs(before.time - targetTime) < 0.3 && before.source === expectedSource
      && before.trackCount === 1 && before.trackSource === expectedTrack && before.selectedRate === "1.25" && before.rate === 1.25
      && before.cardVisible && before.chapterTimes.length === chapterTimes.length
      && before.chapterTimes.every((time, index) => Number.isFinite(time) && Math.abs(time - chapterTimes[index]) < 0.001);
    fixtureChecked = true;
    check(engine, "active-film-reselect-deep-link-fixture", fixtureReady,
      `paused=${before.paused}, time=${Number.isFinite(before.time) ? before.time.toFixed(2) : "unavailable"}, expected=${targetTime.toFixed(2)}, sameSource=${before.source === expectedSource}, track=${before.trackCount}/${before.trackSource === expectedTrack}, rate=${before.selectedRate}/${before.rate}, chapters=${before.chapterTimes.length}, cardVisible=${before.cardVisible}.`);
    if (!fixtureReady) throw new Error("The paused zh-Hant 04 deep link did not reach its decoded mobile fixture state.");

    await card.click({ timeout: 5_000 });
    await page.waitForFunction(({ source, startTime }) => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      const activeCard = document.querySelector('[data-film-select="04-tutorial"]');
      const params = new URLSearchParams(location.search);
      return Boolean(node && activeCard?.getAttribute("aria-pressed") === "true" && params.get("film") === "04-tutorial" && params.get("lang") === "zh-Hant" && node.readyState >= 2
        && node.error === null && node.currentSrc === source && !node.paused && node.currentTime >= startTime + 0.05 && node.currentTime <= startTime + 8);
    }, { source: expectedSource, startTime: before.time }, { timeout: 15_000 });
    const after = await video.evaluate((node, key) => {
      const probe = window[key];
      const trackNodes = [...node.querySelectorAll(":scope > track[data-film-track]")];
      const textTracks = [...node.textTracks];
      const chapterNodes = [...document.querySelectorAll("[data-film-chapters] [data-film-chapter]")];
      const params = new URLSearchParams(location.search);
      return {
        paused: node.paused,
        time: node.currentTime,
        source: node.currentSrc,
        error: node.error?.code ?? null,
        readyState: node.readyState,
        urlFilm: params.get("film"),
        urlLanguage: params.get("lang"),
        urlTime: params.get("t") === null ? Number.NaN : Number(params.get("t")),
        urlHash: location.hash,
        cardSelected: document.querySelector('[data-film-select="04-tutorial"]')?.getAttribute("aria-pressed") === "true",
        rate: node.playbackRate,
        selectedRate: document.querySelector("[data-film-rate]")?.value ?? "",
        chapterTimes: chapterNodes.map((chapter) => Number(chapter.dataset.filmChapter)),
        sameVideo: Boolean(probe && probe.node === node),
        loadStarts: probe?.loadStarts ?? -1,
        emptied: probe?.emptied ?? -1,
        trackLoads: probe?.trackLoads ?? -1,
        trackErrors: probe?.trackErrors ?? -1,
        sameTrackNodes: Boolean(probe && probe.trackNodes.length === trackNodes.length && probe.trackNodes.every((track, index) => track === trackNodes[index])),
        sameTextTracks: Boolean(probe && probe.textTracks.length === textTracks.length && probe.textTracks.every((track, index) => track === textTracks[index])),
      };
    }, probeName);
    const urlPreserved = after.urlFilm === id && after.urlLanguage === "zh-Hant" && Number.isFinite(after.urlTime)
      && after.urlTime >= before.time - 1.25 && after.urlTime <= after.time + 1.25 && after.urlHash === "#films";
    const chaptersPreserved = after.chapterTimes.length === before.chapterTimes.length
      && after.chapterTimes.every((time, index) => Number.isFinite(time) && Math.abs(time - before.chapterTimes[index]) < 0.001);
    const statePreserved = after.time >= before.time - 0.25 && after.time <= before.time + 8 && urlPreserved && !after.paused
      && after.error === null && after.readyState >= 2 && after.source === expectedSource && after.sameVideo && after.cardSelected
      && after.loadStarts === 0 && after.emptied === 0 && after.trackLoads === 0 && after.trackErrors === 0 && after.sameTrackNodes && after.sameTextTracks
      && after.selectedRate === before.selectedRate && after.rate === before.rate && chaptersPreserved;
    stateChecked = true;
    check(engine, "active-film-reselect-preserves-playback-state", statePreserved,
      `time=${before.time.toFixed(2)}→${Number.isFinite(after.time) ? after.time.toFixed(2) : "unavailable"}, url=${after.urlFilm}/${after.urlLanguage}/${Number.isFinite(after.urlTime) ? after.urlTime.toFixed(2) : "unavailable"}/${after.urlHash}, playing=${!after.paused}, selected=${after.cardSelected}, sameSource=${after.source === expectedSource}, loadstart=${after.loadStarts}, emptied=${after.emptied}, trackLoad=${after.trackLoads}, trackError=${after.trackErrors}, sameTrack=${after.sameTrackNodes}/${after.sameTextTracks}, rate=${after.selectedRate}/${after.rate}, chaptersPreserved=${chaptersPreserved}.`);

    try {
      const handle = await page.waitForFunction(() => {
        const player = document.querySelector("[data-film-player]");
        const node = document.querySelector("[data-film-player] > video[data-film-video]");
        const header = document.querySelector("header.nav--home");
        if (!player || !node || !header) return false;
        const playerRect = player.getBoundingClientRect();
        const rect = node.getBoundingClientRect();
        const headerRect = header.getBoundingClientRect();
        const visible = (element) => {
          if (element.hidden || !element.getClientRects().length) return false;
          for (let current = element; current; current = current.parentElement) {
            const style = getComputedStyle(current);
            if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) return false;
          }
          return true;
        };
        if (!visible(player) || !visible(node) || rect.width <= 0 || rect.height <= 0 || rect.left < -1 || rect.right > document.documentElement.clientWidth + 1
          || rect.top < headerRect.bottom - 1 || rect.bottom > window.innerHeight + 1) return false;
        const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
        if (playerRect.width <= 0 || playerRect.height <= 0 || (hit !== node && !node.contains(hit))) return false;
        return { videoRect: [rect.left, rect.top, rect.right, rect.bottom].map(Math.round), headerBottom: Math.round(headerRect.bottom), hitTag: hit?.tagName?.toLowerCase() || "none" };
      }, null, { timeout: 8_000 });
      const geometry = await handle.jsonValue();
      visibleChecked = true;
      check(engine, "active-film-reselect-player-visible", true, `video=${JSON.stringify(geometry.videoRect)}, headerBottom=${geometry.headerBottom}, unoccluded=${geometry.hitTag}.`);
    } catch (error) {
      visibleChecked = true;
      check(engine, "active-film-reselect-player-visible", false, safeDiagnosticTail(error));
    }
  } catch (error) {
    const detail = safeDiagnosticTail(error);
    if (!fixtureChecked) { fixtureChecked = true; check(engine, "active-film-reselect-deep-link-fixture", false, detail); }
    if (!stateChecked) { stateChecked = true; check(engine, "active-film-reselect-preserves-playback-state", false, detail); }
    if (!visibleChecked) { visibleChecked = true; check(engine, "active-film-reselect-player-visible", false, detail); }
  } finally {
    if (probeArmed) {
      try {
        await video.evaluate((node, key) => {
          const probe = window[key];
          if (!probe) return;
          node.removeEventListener("loadstart", probe.onLoadStart);
          node.removeEventListener("emptied", probe.onEmptied);
          for (const track of probe.trackNodes) {
            track.removeEventListener("load", probe.onTrackLoad);
            track.removeEventListener("error", probe.onTrackError);
          }
          delete window[key];
        }, probeName);
      } catch { /* Navigation may have discarded the page-local probe. */ }
    }
    try {
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.waitForFunction(() => window.innerWidth === 1280 && window.innerHeight === 800, null, { timeout: 3_000 });
      check(engine, "active-film-reselect-viewport-restored", true, "Viewport returned to 1280x800.");
    } catch (error) {
      check(engine, "active-film-reselect-viewport-restored", false, safeDiagnosticTail(error));
    }
  }
}
async function checkActiveFilmDownloadsAfterLocaleSwitch(page, engine, data) {
  const id = "01-tour";
  const item = data.byId.get(id);
  const picker = page.locator("#locale-select");
  const video = page.locator("[data-film-player] > video[data-film-video]");
  const mp4 = page.locator('[data-film-download="mp4"]');
  const vtt = page.locator('[data-film-download="vtt"]');
  if (!item) {
    check(engine, "active-film-download-links-locale-switch", false, "01-tour is missing from the validated manifest.");
    return;
  }
  const expectedMp4 = voicePlaybackHref(page.url(), data, id, item);
  const originalLocale = (await page.locator("html").getAttribute("lang")) || "en";
  const state = async () => page.evaluate(() => {
    const node = document.querySelector("[data-film-player] > video[data-film-video]");
    const track = node?.querySelector(":scope > track[data-film-track]");
    const selector = document.querySelector("[data-film-caption-language]");
    const vttLink = document.querySelector('[data-film-download="vtt"]');
    return {
      locale: document.documentElement.lang,
      selectedCaption: selector?.value || "",
      trackLanguage: track?.srclang || "",
      trackSource: track?.src || "",
      downloadUrl: vttLink?.href || "",
      downloadName: vttLink?.getAttribute("download") || "",
      selectedFilm: [...document.querySelectorAll('[data-film-select][aria-pressed="true"]')].map((node) => node.getAttribute("data-film-select")),
      paused: node?.paused ?? true,
      currentTime: node?.currentTime ?? 0,
      currentSrc: node?.currentSrc || "",
      muted: node?.muted ?? true,
      volume: node?.volume ?? 0,
    };
  });
  const linksMatch = (value, locale) => {
    const expectedCaption = captionHref(page.url(), data, id, item, locale);
    const expectedFilename = new URL(expectedCaption).pathname.split("/").at(-1);
    const filenameMatches = locale === "en"
      ? value.downloadName === expectedFilename
      : value.downloadName === `${id}.${locale}.vtt`;
    return value.trackSource === expectedCaption && value.downloadUrl === expectedCaption && value.trackLanguage === locale && filenameMatches;
  };
  try {
    const startTime = await video.evaluate((node) => Math.min(1, Math.max(0, node.duration - 0.5)));
    await video.evaluate((node, target) => { node.pause(); node.currentTime = target; }, startTime);
    await page.waitForFunction((target) => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      return Boolean(node && Math.abs(node.currentTime - target) < 0.2 && node.readyState >= 2);
    }, startTime, { timeout: 5_000 });
    await video.evaluate((node) => node.play());
    await page.waitForFunction((previous) => {
      const node = document.querySelector("[data-film-player] > video[data-film-video]");
      return Boolean(node && !node.paused && node.currentTime > previous + 0.05 && node.error === null);
    }, startTime, { timeout: 8_000 });
    const before = await state();
    await picker.selectOption("zh-Hant", { timeout: 4_000 });
    const localized = captionHref(page.url(), data, id, item, "zh-Hant");
    await page.waitForFunction(({ expectedLocale, expectedUrl }) => {
      const selector = document.querySelector("#locale-select");
      const track = document.querySelector("[data-film-player] > video[data-film-video] > track[data-film-track]");
      return document.documentElement.lang === expectedLocale && selector?.value === expectedLocale && track?.srclang === expectedLocale && track?.src === expectedUrl;
    }, { expectedLocale: "zh-Hant", expectedUrl: localized }, { timeout: 7_000 });
    const switched = await state();
    const noPlaybackRestart = switched.currentSrc === before.currentSrc && !switched.paused &&
      switched.currentTime >= before.currentTime - 0.25 && switched.muted === before.muted && switched.volume === before.volume;
    const switchedValid = switched.locale === "zh-Hant" && switched.selectedCaption === "zh-Hant" && switched.selectedFilm.length === 1 &&
      switched.selectedFilm[0] === id && noPlaybackRestart && linksMatch(switched, "zh-Hant");
    check(engine, "active-film-download-links-locale-switch", switchedValid,
      `Selected=${switched.selectedCaption}, playing=${!switched.paused}, source preserved=${switched.currentSrc === before.currentSrc}, localized track/download synchronized=${linksMatch(switched, "zh-Hant")}.`);
    check(engine, "caption-language-switch-preserves-current-playback", noPlaybackRestart,
      `Current time ${before.currentTime.toFixed(2)}→${switched.currentTime.toFixed(2)}, source preserved=${switched.currentSrc === before.currentSrc}, playing=${!switched.paused}.`);
    const downloadLink = page.locator('[data-film-download="vtt"]');
    const [download] = await Promise.all([page.waitForEvent("download", { timeout: 8_000 }), downloadLink.click()]);
    check(engine, "localized-caption-download-name", download.suggestedFilename() === switched.downloadName && switched.downloadName === `${id}.zh-Hant.vtt`,
      "Downloaded caption filename did not match the selected-language link.");
  } catch (error) {
    check(engine, "active-film-download-links-locale-switch", false, safeDiagnosticTail(error));
  } finally {
    try {
      await picker.selectOption(originalLocale, { timeout: 4_000 });
      await page.waitForFunction((expected) => document.documentElement.lang === expected, originalLocale, { timeout: 5_000 });
      const restored = await state();
      const restoredValid = restored.locale === originalLocale && restored.selectedCaption === originalLocale && restored.selectedFilm.length === 1 &&
        restored.selectedFilm[0] === id && restored.currentSrc === expectedMp4 && linksMatch(restored, originalLocale);
      check(engine, "active-film-download-links-locale-restored", restoredValid,
        `Locale=${restored.locale}, caption=${restored.selectedCaption}, selected=${restored.selectedFilm.join(",") || "none"}, links synchronized=${linksMatch(restored, originalLocale)}.`);
    } catch (error) {
      check(engine, "active-film-download-links-locale-restored", false, safeDiagnosticTail(error));
    }
  }
}
async function checkHeroViewportLayout(page, engine) {
  const toggle = page.locator("button[data-film-hero-toggle]");
  const cases = [[320, 568], [390, 844], [1280, 600]];
  try {
    for (const [width, height] of cases) {
      try {
        await page.setViewportSize({ width, height });
        await page.waitForFunction(({ expectedWidth, expectedHeight }) => window.innerWidth === expectedWidth && window.innerHeight === expectedHeight,
          { expectedWidth: width, expectedHeight: height }, { timeout: 3_000 });
        await page.waitForFunction(() => {
          const row = document.querySelector(".hero--film .hero-text .btn-row");
          const hero = row?.closest(".hero--film");
          if (!row || !hero) return false;
          const visible = (node) => {
            if (!node || node.hidden || !node.getClientRects().length) return false;
            for (let current = node; current; current = current.parentElement) {
              const style = getComputedStyle(current);
              const rect = current.getBoundingClientRect();
              if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0 || rect.width <= 0 || rect.height <= 0) return false;
            }
            const rect = node.getBoundingClientRect();
            return rect.right > 0 && rect.left < document.documentElement.clientWidth && rect.bottom > 0 && rect.top < window.innerHeight;
          };
          const ctas = [...row.querySelectorAll("a, button")].filter(visible);
          if (!ctas.length) return false;
          const animations = new Set(row.getAnimations({ subtree: true }));
          for (let current = row; current; current = current.parentElement) {
            for (const animation of current.getAnimations()) animations.add(animation);
          }
          return [...animations].every((animation) => animation.playState === "finished" || animation.playState === "idle");
        }, null, { timeout: 8_000 });
        await toggle.waitFor({ state: "visible", timeout: 5_000 });
        const geometry = await page.evaluate(() => {
          const hero = document.querySelector(".hero--film");
          const toggleNode = document.querySelector("button[data-film-hero-toggle]");
          const heroFilm = hero?.querySelector("video[data-film-hero]");
          const heroFilmMedia = hero?.querySelector(".film-hero-media");
          const visible = (node) => {
            if (!node || node.hidden || !node.getClientRects().length) return false;
            for (let current = node; current && current !== document.documentElement; current = current.parentElement) {
              const style = getComputedStyle(current);
              if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) <= 0) return false;
            }
            const rect = node.getBoundingClientRect();
            return rect.width > 0 && rect.height > 0;
          };
          const describe = (node) => {
            const rect = node.getBoundingClientRect();
            return {
              tag: node.tagName.toLowerCase(),
              id: node.id || "",
              className: typeof node.className === "string" ? node.className : "",
              rect: [rect.left, rect.top, rect.right, rect.bottom].map((value) => Math.round(value)),
            };
          };
          if (!hero || !toggleNode) return {
            viewport: document.documentElement.clientWidth,
            scroll: document.documentElement.scrollWidth,
            normalMotion: !matchMedia("(prefers-reduced-motion: reduce)").matches,
            toggleVisible: false,
            toggleMinTarget: false,
            toggleInside: false,
            toggleRect: null,
            overlaps: [],
            heroFilmVisible: false,
            heroFilmMediaVisible: false,
            heroFilmPositiveSize: false,
            heroFilmInsideViewport: false,
            heroFilmAspectValid: false,
            heroFilmAspectErrorPx: null,
            heroFilmFullFrame: false,
            heroFilmObjectFit: "missing",
            heroFilmBelowCtas: false,
            heroFilmNoCtaOverlap: false,
            heroFilmRect: null,
            heroFilmMediaRect: null,
            heroFilmCtas: [],
          };
          const toggleRect = toggleNode.getBoundingClientRect();
          const candidates = [...hero.querySelectorAll(".hero-text h1, .hero-text .hero__lead, .hero-text .btn-row a, .hero-text .btn-row button, .hero__facts dt, .hero__facts dd")]
            .filter(visible);
          const targets = candidates.filter((node) => !candidates.some((other) => other !== node && other.contains(node)));
          const overlaps = targets.filter((target) => {
            const rect = target.getBoundingClientRect();
            return toggleRect.left < rect.right && toggleRect.right > rect.left && toggleRect.top < rect.bottom && toggleRect.bottom > rect.top;
          }).slice(0, 6).map(describe);
          const heroRect = hero.getBoundingClientRect();
          const viewport = document.documentElement.clientWidth;
          const heroFilmRect = heroFilm?.getBoundingClientRect();
          const heroFilmMediaRect = heroFilmMedia?.getBoundingClientRect();
          const ctaNodes = [...hero.querySelectorAll(".hero-text .btn-row a, .hero-text .btn-row button")].filter(visible);
          const ctaRects = ctaNodes.map((node) => node.getBoundingClientRect());
          const filmWidth = heroFilmRect?.width || 0;
          const filmHeight = heroFilmRect?.height || 0;
          const aspectErrorPx = filmWidth > 0 && filmHeight > 0 ? Math.abs(filmWidth - filmHeight * 16 / 9) : null;
          const intrinsicWidth = heroFilm?.videoWidth || 0;
          const intrinsicHeight = heroFilm?.videoHeight || 0;
          const intrinsicAspectMatches = filmWidth > 0 && filmHeight > 0 && intrinsicWidth > 0 && intrinsicHeight > 0 && Math.abs(filmWidth / filmHeight - intrinsicWidth / intrinsicHeight) <= 0.015;
          const heroFilmStyle = heroFilm ? getComputedStyle(heroFilm) : null;
          const heroFilmNoCtaOverlap = Boolean(heroFilmMediaRect && ctaRects.length && ctaRects.every((cta) => heroFilmMediaRect.left >= cta.right || heroFilmMediaRect.right <= cta.left || heroFilmMediaRect.top >= cta.bottom || heroFilmMediaRect.bottom <= cta.top));
          return {
            viewport,
            scroll: document.documentElement.scrollWidth,
            normalMotion: !matchMedia("(prefers-reduced-motion: reduce)").matches,
            toggleVisible: visible(toggleNode),
            toggleRect: describe(toggleNode),
            toggleMinTarget: toggleRect.width >= 44 && toggleRect.height >= 44,
            toggleInside: toggleRect.left >= -1 && toggleRect.right <= viewport + 1 && toggleRect.top >= heroRect.top - 1 && toggleRect.bottom <= heroRect.bottom + 1,
            overlaps,
            heroFilmVisible: visible(heroFilm),
            heroFilmMediaVisible: visible(heroFilmMedia),
            heroFilmPositiveSize: Boolean(heroFilmRect && heroFilmRect.width > 0 && heroFilmRect.height > 0 && heroFilmMediaRect && heroFilmMediaRect.width > 0 && heroFilmMediaRect.height > 0),
            heroFilmInsideViewport: Boolean(heroFilmRect && heroFilmRect.left >= -1 && heroFilmRect.right <= viewport + 1),
            heroFilmAspectValid: aspectErrorPx !== null && aspectErrorPx <= 2,
            heroFilmAspectErrorPx: aspectErrorPx,
            heroFilmFullFrame: Boolean(heroFilmStyle && (heroFilmStyle.objectFit === "contain" || intrinsicAspectMatches)),
            heroFilmObjectFit: heroFilmStyle?.objectFit || "missing",
            heroFilmBelowCtas: Boolean(heroFilmMediaRect && ctaRects.length && heroFilmMediaRect.top >= Math.max(...ctaRects.map((rect) => rect.bottom)) - 1),
            heroFilmNoCtaOverlap,
            heroFilmRect: heroFilm ? describe(heroFilm) : null,
            heroFilmMediaRect: heroFilmMedia ? describe(heroFilmMedia) : null,
            heroFilmCtas: ctaNodes.slice(0, 6).map(describe),
          };
        });
        const noOverflow = geometry.scroll <= geometry.viewport + 1;
        const passes = geometry.normalMotion && geometry.toggleVisible && geometry.toggleMinTarget && geometry.toggleInside && noOverflow && geometry.overlaps.length === 0;
        check(engine, `hero-viewport-${width}x${height}`, passes,
          `motion=normal:${geometry.normalMotion}, visible=${geometry.toggleVisible}, target=${geometry.toggleMinTarget}, inside=${geometry.toggleInside}, scroll=${geometry.scroll}/${geometry.viewport}, toggle=${compactGeometry([geometry.toggleRect])}, overlaps=${compactGeometry(geometry.overlaps)}.`);
        if (width === 320 || width === 390) {
          const heroFilmPasses = geometry.heroFilmVisible && geometry.heroFilmMediaVisible && geometry.heroFilmPositiveSize && geometry.heroFilmInsideViewport && geometry.heroFilmAspectValid && geometry.heroFilmFullFrame && geometry.heroFilmBelowCtas && geometry.heroFilmNoCtaOverlap;
          check(engine, `hero-film-viewport-${width}x${height}`, heroFilmPasses,
            `video=${compactGeometry([geometry.heroFilmRect])}, media=${compactGeometry([geometry.heroFilmMediaRect])}, visible=${geometry.heroFilmVisible}/${geometry.heroFilmMediaVisible}, size=${geometry.heroFilmPositiveSize}, inside=${geometry.heroFilmInsideViewport}, aspectErrorPx=${Number.isFinite(geometry.heroFilmAspectErrorPx) ? geometry.heroFilmAspectErrorPx.toFixed(2) : "unavailable"}, objectFit=${geometry.heroFilmObjectFit}, fullFrame=${geometry.heroFilmFullFrame}, belowCtas=${geometry.heroFilmBelowCtas}, noCtaOverlap=${geometry.heroFilmNoCtaOverlap}, ctas=${compactGeometry(geometry.heroFilmCtas)}.`);
        }
      } catch (error) {
        const detail = safeDiagnosticTail(error);
        check(engine, `hero-viewport-${width}x${height}`, false, detail);
        if (width === 320 || width === 390) check(engine, `hero-film-viewport-${width}x${height}`, false, detail);
      }
    }
  } finally {
    try {
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.waitForFunction(() => window.innerWidth === 1280 && window.innerHeight === 800, null, { timeout: 3_000 });
    } catch (error) {
      check(engine, "hero-viewport-restore", false, safeDiagnosticTail(error));
    }
  }
}

async function checkHeroDefaults(page, engine, data) {
  const hero = page.locator("video[data-film-hero]");
  const toggle = page.locator("button[data-film-hero-toggle]");
  try { await toggle.waitFor({ state: "visible", timeout: 8_000 }); }
  catch (error) { check(engine, "hero-toggle-present", false, safeDiagnosticTail(error)); }
  const state = await hero.evaluate((node) => ({
    muted: node.muted,
    loop: node.loop,
    playsInlineAttribute: node.hasAttribute("playsinline"),
    playsInlinePropertySupported: "playsInline" in node,
    playsInlineProperty: "playsInline" in node ? node.playsInline : null,
    paused: node.paused,
    poster: node.poster,
  }));
  const posterMatches = state.poster === artifactHref(page.url(), data.videoBase, data.byId.get("05-hero").poster);
  const playsInlineValid = state.playsInlineAttribute && (!state.playsInlinePropertySupported || state.playsInlineProperty === true);
  check(engine, "hero-defaults", state.muted && state.loop && playsInlineValid && posterMatches,
    `muted=${state.muted}, loop=${state.loop}, playsInlineAttribute=${state.playsInlineAttribute}, playsInlinePropertySupported=${state.playsInlinePropertySupported}, playsInlineProperty=${state.playsInlineProperty}, posterMatches=${posterMatches}.`);
  check(engine, "hero-toggle-present", await toggle.count() === 1 && await toggle.isVisible(), "Hero playback toggle is missing or hidden.");
}

async function checkHeroInteraction(page, engine, data) {
  const hero = page.locator("video[data-film-hero]");
  const toggle = page.locator("button[data-film-hero-toggle]");
  try {
    await toggle.waitFor({ state: "visible", timeout: 5_000 });
    if (!await hero.evaluate((node) => node.paused)) {
      await toggle.click();
      await page.waitForFunction(() => document.querySelector("video[data-film-hero]")?.paused === true, null, { timeout: 5_000 });
    }
    await toggle.click();
    await page.waitForFunction(() => {
      const node = document.querySelector("video[data-film-hero]");
      return Boolean(node && (!node.paused || node.error));
    }, null, { timeout: 10_000 });
    const playing = await hero.evaluate((node) => !node.paused && !node.error);
    check(engine, "hero-toggle-play", playing, "Hero toggle did not start the hero video.");
    const heroSources = await hero.locator(":scope > source").evaluateAll((nodes) => nodes.map((node) => node.src).filter(Boolean));
    const record = data.byId.get("05-hero");
    const expectedSources = [record.webm ? artifactHref(page.url(), data.videoBase, record.webm) : "", record.src ? voicePlaybackHref(page.url(), data, "05-hero", record) : ""].filter(Boolean);
    check(engine, "hero-source", heroSources.length === expectedSources.length && expectedSources.every((source) => heroSources.includes(source)),
      "Hero did not load manifest-approved sources.");
    if (playing) {
      await toggle.click();
      await page.waitForFunction(() => document.querySelector("video[data-film-hero]")?.paused === true, null, { timeout: 5_000 });
    }
    check(engine, "hero-toggle-stop", await hero.evaluate((node) => node.paused), "Hero toggle did not pause the hero video.");
  } catch (error) { check(engine, "hero-toggle", false, safeDiagnosticTail(error)); }
}

async function checkPreviewLegacyFilmAliases(browser, localBase, engine) {
  const aliasEngine = `${engine} isolated HTTPS film alias preview`;
  const publishedRoot = new URL(FIXED_PUBLISHED_BASE);
  const localRoot = new URL(localBase);
  const blocked = { external: 0, method: 0, media: 0, unsafe: 0, localFetch: 0 };
  const localFiles = new Set();
  // Modified by: OpenAI-Codex_Website01
  const sourceGeneratedOutputs = new Set([
    "data/latest-release.json", "version.json", "data/releases.json", "data/changes.json",
    "data/deployment.json", "data/tests.json", "docs/sbom.cdx.json", "releases.atom"
  ]);
  const sourceGenerated404s = new Map();
  let context;
  try {
    context = await browser.newContext({ viewport: { width: 1280, height: 800 }, serviceWorkers: "block" });
    await context.route("**/*", async (route) => {
      const request = route.request();
      const reject = async (kind) => {
        blocked[kind]++;
        try { await route.abort("blockedbyclient"); } catch { /* The request is already closed. */ }
      };
      let url;
      try { url = new URL(request.url()); }
      catch { await reject("unsafe"); return; }
      if (url.origin !== publishedRoot.origin || url.username || url.password || !url.pathname.startsWith(publishedRoot.pathname) || url.search.length > 4096) {
        await reject("external");
        return;
      }
      if (request.method() !== "GET" && request.method() !== "HEAD") {
        await reject("method");
        return;
      }
      if (request.resourceType() === "media" || /\.(?:mp4|webm|mp3|m4a|wav|ogg|opus|aac|flac)$/i.test(url.pathname)) {
        await reject("media");
        return;
      }
      let relativePath;
      try { relativePath = decodeURIComponent(url.pathname.slice(publishedRoot.pathname.length)); }
      catch { await reject("unsafe"); return; }
      if (relativePath.startsWith("/") || relativePath.includes("\\") || relativePath.includes("\0") || relativePath.split("/").includes("..")) {
        await reject("unsafe");
        return;
      }
      const localTarget = new URL(relativePath || "./", localRoot);
      localTarget.search = url.search;
      if (localTarget.origin !== localRoot.origin || !localTarget.pathname.startsWith(localRoot.pathname)) {
        await reject("unsafe");
        return;
      }
      try {
        const response = await route.fetch({ url: localTarget.href, maxRedirects: 0, timeout: BASE_TIMEOUT_MS });
        const responseUrl = new URL(response.url());
        if (responseUrl.origin !== localRoot.origin || !responseUrl.pathname.startsWith(localRoot.pathname)) {
          blocked.localFetch++;
          try { await route.abort("blockedbyclient"); } catch { /* The request is already closed. */ }
          return;
        }
        const expectedMethod = relativePath === "docs/sbom.cdx.json" || relativePath === "releases.atom" ? "HEAD" : "GET";
        const exactGeneratedRequest = sourceGeneratedOutputs.has(relativePath)
          && request.method() === expectedMethod
          && !url.search && !url.hash
          && url.href === new URL(relativePath, publishedRoot).href
          && responseUrl.href === new URL(relativePath, localRoot).href;
        if (response.status() === 404 && exactGeneratedRequest) {
          sourceGenerated404s.set(relativePath, (sourceGenerated404s.get(relativePath) || 0) + 1);
          await route.fulfill({ response });
          return;
        }
        if (response.status() < 200 || response.status() >= 300) {
          blocked.localFetch++;
          try { await route.abort("blockedbyclient"); } catch { /* The request is already closed. */ }
          return;
        }
        localFiles.add(relativePath || "index.html");
        await route.fulfill({ response });
      } catch {
        blocked.localFetch++;
        try { await route.abort("failed"); } catch { /* The request is already closed. */ }
      }
    });
    let pageErrorCount = 0;
    const pageErrorTails = [];
    const openCase = async (query, label, expectation) => {
      const page = await context.newPage();
      page.on("pageerror", (error) => {
        pageErrorCount++;
        if (pageErrorTails.length < 2) pageErrorTails.push(safeDiagnosticTail(error));
      });
      const blockedSelectedMedia = expectation.kind === "existing-blocked-localechange"
        ? page.waitForEvent("requestfailed", {
          predicate: (request) => {
            try {
              const url = new URL(request.url());
              return url.origin === publishedRoot.origin &&
                url.pathname.startsWith(`${publishedRoot.pathname}videos/02-website/`) &&
                /\.(?:mp4|webm)$/i.test(url.pathname);
            } catch { return false; }
          },
          timeout: 8_000,
        }).then((request) => ({
          path: new URL(request.url()).pathname,
          failure: request.failure()?.errorText || "requestfailed",
        })).catch((error) => ({ path: "not-observed", failure: safeDiagnosticTail(error) }))
        : null;
      await gotoWithRetry(page, FIXED_PUBLISHED_BASE + query);
      if (expectation.kind === "valid") {
        await page.waitForFunction((expected) => {
          const params = new URLSearchParams(location.search);
          const selected = document.querySelector(`[data-film-select="${expected.film}"]`);
          return params.get("film") === expected.film && params.get("t") === "0" && params.get("lang") === "zh-Hant" &&
            !params.has("tour") && selected?.getAttribute("aria-pressed") === "true";
        }, expectation, { timeout: 6_000 });
        const state = await page.evaluate(() => ({
          url: location.href,
          paused: document.querySelector("[data-film-player] > video[data-film-video]")?.paused ?? false,
          cards: document.querySelectorAll("[data-film-select]").length,
        }));
        const url = new URL(state.url);
        const valid = url.searchParams.get("film") === expectation.film && url.searchParams.get("t") === "0" &&
          url.searchParams.get("lang") === "zh-Hant" && !url.searchParams.has("tour") && state.paused && state.cards === 4;
        check(aliasEngine, "legacy-tour-alias-" + label, valid, `Mapped film=${url.searchParams.get("film")}, t=${url.searchParams.get("t")}, lang=${url.searchParams.get("lang")}, paused=${state.paused}.`);
      } else if (expectation.kind === "rejected") {
        const state = await page.evaluate(() => ({ film: new URL(location.href).searchParams.getAll("film"), selected: [...document.querySelectorAll('[data-film-select][aria-pressed="true"]')].map((node) => node.getAttribute("data-film-select")) }));
        check(aliasEngine, "legacy-tour-alias-rejected-" + label, state.film.length === 0 && state.selected.length === 0,
          `Rejected alias created ${state.film.length} film parameters and ${state.selected.length} selected film(s).`);
      } else if (expectation.kind === "existing" || expectation.kind === "existing-blocked-localechange") {
        const fixedBase = new URL(FIXED_PUBLISHED_BASE);
        const existingExpected = {
          origin: fixedBase.origin,
          pathname: fixedBase.pathname,
          film: "02-website",
          time: "7",
          language: "zh-Hant",
        };
        let existingReady = false;
        let waitDetail = "";
        try {
          await page.waitForFunction((expected) => {
            const url = new URL(location.href);
            const params = url.searchParams;
            const selected = [...document.querySelectorAll('[data-film-select][aria-pressed="true"]')]
              .map((node) => node.getAttribute("data-film-select"));
            return url.origin === expected.origin && url.pathname === expected.pathname &&
              params.getAll("film").length === 1 && params.get("film") === expected.film &&
              params.getAll("t").length === 1 && params.get("t") === expected.time &&
              params.getAll("lang").length === 1 && params.get("lang") === expected.language &&
              selected.length === 1 && selected[0] === expected.film;
          }, existingExpected, { timeout: 6_000 });
          existingReady = true;
        } catch (error) {
          waitDetail = safeDiagnosticTail(error);
        }
        let documentLocaleReady = expectation.kind !== "existing-blocked-localechange";
        let localeWaitDetail = "not requested";
        if (expectation.kind === "existing-blocked-localechange") {
          try {
            await page.waitForFunction(() => document.documentElement.lang === "zh-Hant", null, { timeout: 6_000 });
            documentLocaleReady = true;
            localeWaitDetail = "matched";
          } catch (error) {
            localeWaitDetail = safeDiagnosticTail(error);
          }
        }
        const state = await page.evaluate(() => {
          const params = new URLSearchParams(location.search);
          const selected = [...document.querySelectorAll('[data-film-select][aria-pressed="true"]')].map((node) => node.getAttribute("data-film-select"));
          return { film: params.get("film"), time: params.get("t"), lang: params.get("lang"), selected };
        });
        if (expectation.kind === "existing") {
          check(aliasEngine, "existing-film-query-not-overwritten", existingReady && state.film === "02-website" && state.time === "7" &&
            state.lang === "zh-Hant" && state.selected.length === 1 && state.selected[0] === "02-website",
            `Ready=${existingReady}; wait=${waitDetail || "matched"}; film=${state.film}, time=${state.time}, language=${state.lang}, selected=${state.selected.join(",")}.`);
        }
        if (expectation.kind === "existing-blocked-localechange") {
          const blocked = await blockedSelectedMedia;
          const readBlockedState = () => page.evaluate(() => {
            const video = document.querySelector("[data-film-player] > video[data-film-video]");
            const params = new URLSearchParams(location.search);
            const selected = [...document.querySelectorAll('[data-film-select][aria-pressed="true"]')]
              .map((node) => node.getAttribute("data-film-select"));
            return {
              url: location.href,
              film: params.get("film"),
              time: params.get("t"),
              language: params.get("lang"),
              selected,
              documentLocale: document.documentElement.lang,
              readyState: video?.readyState ?? -1,
              mediaError: video?.error?.code ?? null,
            };
          });
          const beforeEvent = await readBlockedState();
          const metadataBlocked = blocked.path !== "not-observed" && beforeEvent.readyState < 1;
          const initialQueryStillMatched = beforeEvent.film === "02-website" && beforeEvent.time === "7" &&
            beforeEvent.language === "zh-Hant" && beforeEvent.documentLocale === "zh-Hant" &&
            beforeEvent.selected.length === 1 && beforeEvent.selected[0] === "02-website";
          let timeupdateEvent = { type: "not-dispatched", currentTime: null };
          let localeEvent = { type: "not-dispatched", locale: "" };
          let afterTimeupdate = beforeEvent;
          let afterEvent = beforeEvent;
          if (metadataBlocked && documentLocaleReady && initialQueryStillMatched) {
            timeupdateEvent = await page.locator("[data-film-player] > video[data-film-video]").evaluate((video) => {
              const event = new Event("timeupdate");
              video.dispatchEvent(event);
              return { type: event.type, currentTime: video.currentTime };
            });
            await page.waitForTimeout(100);
            afterTimeupdate = await readBlockedState();
            localeEvent = await page.evaluate(() => {
              const locale = document.documentElement.lang;
              const event = new CustomEvent("shadowplayer:localechange", { detail: { locale } });
              window.dispatchEvent(event);
              return { type: event.type, locale };
            });
            await page.waitForTimeout(100);
            afterEvent = await readBlockedState();
          }
          const sameLocaleEvent = localeEvent.type === "shadowplayer:localechange" &&
            localeEvent.locale === beforeEvent.documentLocale && localeEvent.locale === "zh-Hant";
          const timeupdatePreserved = beforeEvent.url === afterTimeupdate.url && afterTimeupdate.film === "02-website" &&
            afterTimeupdate.time === "7" && afterTimeupdate.language === "zh-Hant" &&
            afterTimeupdate.selected.length === 1 && afterTimeupdate.selected[0] === "02-website";
          const localeChangePreserved = beforeEvent.url === afterEvent.url && afterEvent.film === "02-website" &&
            afterEvent.time === "7" && afterEvent.language === "zh-Hant" && afterEvent.documentLocale === "zh-Hant" &&
            afterEvent.selected.length === 1 && afterEvent.selected[0] === "02-website";
          check(aliasEngine, `metadata-blocked-localechange-preserves-t7-${label}`,
            existingReady && documentLocaleReady && metadataBlocked && initialQueryStillMatched &&
            timeupdateEvent.type === "timeupdate" && timeupdatePreserved && sameLocaleEvent && localeChangePreserved,
            `Ready=${existingReady}; documentLocale=${beforeEvent.documentLocale} (${localeWaitDetail}); media=${blocked.path} (${blocked.failure}); readyState=${beforeEvent.readyState}, error=${beforeEvent.mediaError}; events=${timeupdateEvent.type}@${timeupdateEvent.currentTime}/${localeEvent.type}@${localeEvent.locale}; before=${beforeEvent.film}/${beforeEvent.time}/${beforeEvent.language}; afterTimeupdate=${afterTimeupdate.film}/${afterTimeupdate.time}/${afterTimeupdate.language}; afterLocalechange=${afterEvent.film}/${afterEvent.time}/${afterEvent.language}; URL unchanged=${beforeEvent.url === afterTimeupdate.url && beforeEvent.url === afterEvent.url}.`);
        }
      }
      await page.close();
    };
    await openCase("?tour=full&t=12500&lang=zh-Hant", "full", { kind: "valid", film: "01-tour" });
    await openCase("?tour=full&t=12.5&lang=zh-Hant", "fractional-time", { kind: "rejected" });
    await openCase("?tour=teaser&t=73&lang=zh-Hant", "teaser", { kind: "valid", film: "03-trailer" });
    await openCase("?tour=trailer&t=101&lang=zh-Hant", "trailer", { kind: "valid", film: "03-trailer" });
    await openCase("?tour=unknown&t=1&lang=zh-Hant", "unknown", { kind: "rejected" });
    await openCase("?tour=full&tour=trailer&t=1&lang=zh-Hant", "duplicate", { kind: "rejected" });
    await openCase("?tour=full&film=02-website&t=7&lang=zh-Hant", "existing-film", { kind: "existing" });
    await openCase("?film=02-website&t=7&lang=zh-Hant", "existing-metadata-blocked", { kind: "existing-blocked-localechange" });
    const required = ["index.html", "assets/films.mjs", "assets/film-strings.json", "videos/manifest.json"];
    const localSourceServed = required.every((relative) => localFiles.has(relative));
    const noMediaServed = [...localFiles].every((relative) => !/\.(?:mp4|webm|mp3|m4a|wav|ogg|opus|aac|flac)$/i.test(relative));
    const noLegacyTourAssets = !localFiles.has("assets/tour.js") && !localFiles.has("assets/tour.css");
    const sourceGenerated404Summary = [...sourceGenerated404s.entries()]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([relative, count]) => `${relative}=404x${count}`)
      .join(", ") || "none";
    console.log(`${aliasEngine}: source-generated HTTP 404 summary=${sourceGenerated404Summary}.`);
    const requestBoundary = localSourceServed && noMediaServed && noLegacyTourAssets && blocked.localFetch === 0 && blocked.external === 0 && blocked.method === 0 && blocked.unsafe === 0;
    check(aliasEngine, "fixed-root-loopback-only", requestBoundary,
      `Local files=${localFiles.size}; source-generated 404s=${sourceGenerated404Summary}; required sources=${localSourceServed}, legacy tour assets=${noLegacyTourAssets}, blocked external=${blocked.external}, method=${blocked.method}, media=${blocked.media}, unsafe=${blocked.unsafe}, unexpected local failures=${blocked.localFetch}.`);
    check(aliasEngine, "film-alias-page-errors", pageErrorCount === 0,
      pageErrorCount ? `Page errors=${pageErrorCount}; ${pageErrorTails.join(" | ")}` : "No uncaught page errors.");
  } catch (error) {
    check(aliasEngine, "preview-alias-run", false, safeDiagnosticTail(error));
  } finally {
    if (context) await context.close();
  }
}
async function checkEngine(name, launcher, channel, mode, base, data) {
  let browser;
  try { browser = await launcher.launch({ headless: true, ...(channel ? { channel } : {}) }); }
  catch (error) {
    check(name, "browser-launch", false, safeDiagnosticTail(error));
    return;
  }
  try {
    const reducedRequests = [];
    const reducedContext = await browser.newContext({ viewport: { width: 390, height: 800 }, reducedMotion: "reduce", serviceWorkers: "block" });
    await installNetworkGuard(reducedContext, base, "abort", reducedRequests);
    try {
      const reducedPage = await reducedContext.newPage();
      await gotoWithRetry(reducedPage, base);
      await rejectOptionalStorage(reducedPage);
      await checkInitialMediaPolicy(reducedPage, name, reducedRequests, true);
    } catch (error) { check(name, "reduced-motion-setup", false, safeDiagnosticTail(error)); }
    finally { await reducedContext.close(); }

    const mediaRequests = [];
    const mediaPolicy = channel === "chrome" ? "limited" : "abort";
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, serviceWorkers: "block" });
    await installNetworkGuard(context, base, mediaPolicy, mediaRequests);
    try {
      const page = await context.newPage();
      const pageErrors = [];
      page.on("pageerror", (error) => pageErrors.push(safeDiagnosticTail(error)));
      await gotoWithRetry(page, base);
      await rejectOptionalStorage(page);
      const filmControlsCount = await page.locator("[data-film-player] > video[data-film-video]").count();
      check(name, "single-player", filmControlsCount === 1, `Found ${filmControlsCount} direct film player videos.`);
      check(name, "film-controls-present", await page.locator("#films").count() === 1 && await page.locator("[data-film-status]").count() === 1 && await page.locator("[data-film-chapters]").count() === 1,
        "Film section, status, or chapter container is missing.");
      check(name, "film-cards-present", await page.locator("[data-film-select]").count() === 4, "Expected four film selection buttons.");
      await checkHeroDefaults(page, name, data);
      await checkInitialMediaPolicy(page, name, mediaRequests, false);
      if (channel === "chrome") await checkHeroInteraction(page, name, data);
      await checkHeroViewportLayout(page, name);
      await checkFilmJumpEntry(page, name);
      await checkFilmRecoveryFocus(browser, name, base);
      const messages = await checkLayoutAndLocales(page, name);

      if (channel === "chrome") {
        await checkActiveFilmReselection(page, name, base, data);
        const firstCue = data.cuesById.get("01-tour")?.[0];
        const deepTime = firstCue ? Math.max(0.1, firstCue.start + Math.min(0.2, (firstCue.end - firstCue.start) / 2)) : 1.25;
        const deepUrl = new URL(base);
        deepUrl.searchParams.set("film", "01-tour");
        deepUrl.searchParams.set("t", String(Math.min(deepTime, data.byId.get("01-tour").duration - 1)));
        deepUrl.hash = "films";
        await gotoWithRetry(page, deepUrl.href);
        await page.waitForFunction(() => document.querySelector('[data-film-select="01-tour"]')?.getAttribute("aria-pressed") === "true", null, { timeout: 8_000 });
        const expectedDeepTime = Number(deepUrl.searchParams.get("t"));
        await checkDecodedFilm(page, name, data, "01-tour", { activate: false, expectedPlaying: false, expectedTime: expectedDeepTime, firstSelection: true });
        check(name, "finite-time-deep-link", new URL(page.url()).searchParams.get("film") === "01-tour" && Number.isFinite(Number(new URL(page.url()).searchParams.get("t"))) && new URL(page.url()).hash === "#films",
          "Film deep-link parameters were not preserved as finite values.");
        const keyboardCard = page.locator('[data-film-select="01-tour"]');
        await keyboardCard.focus();
        await page.locator("[data-film-player] > video[data-film-video]").evaluate((node) => {
          const tracks = [...node.querySelectorAll(":scope > track[data-film-track]")];
          const track = tracks.length === 1 ? tracks[0] : null;
          window.__shadowPlayerCaptionModeBeforeFilmJumpClose = track ? {
            count: tracks.length,
            src: track.src || "",
            kind: track.kind || "",
            lang: track.srclang || "",
            label: track.label || "",
            isDefault: track.default,
            mode: track.track?.mode || "missing",
            readyState: track.readyState ?? -1,
            evidence: "before-keyboard-selection",
          } : null;
        });
        await page.keyboard.press("Enter");
        check(name, "keyboard-selection", await keyboardCard.getAttribute("aria-pressed") === "true", "Enter did not activate a focused film selection button.");
        const first = await checkDecodedFilm(page, name, data, "01-tour", { activate: false, expectedPlaying: true });
        await checkPlaybackAndCue(page, name, first, data);
        await checkExpandedPlayerLayout(page, name);
        await checkActiveFilmDownloadsAfterLocaleSwitch(page, name, data);
        await checkCaptionLanguageLifecycle(page, name, base, data, "01-tour", ALL_LOCALES, messages, true);
        const playbackRate = page.locator("[data-film-rate]");
        await playbackRate.selectOption("1.25");
        const firstRate = await playbackRate.evaluate((node) => ({ selected: node.value, playbackRate: document.querySelector("[data-film-player] > video[data-film-video]").playbackRate }));
        check(name, "playback-rate-select-1.25", first.metadata?.readyState >= 2 && first.metadata.error === null && firstRate.selected === "1.25" && firstRate.playbackRate === 1.25,
          "Selecting 1.25× did not update the decoded first film and playback rate.");
        for (const id of ["02-website", "03-trailer", "04-tutorial"]) {
          const selected = await checkDecodedFilm(page, name, data, id);
          await checkCaptionLanguageLifecycle(page, name, base, data, id, ["zh-Hant", "de", "en", "zh-Hant"], messages);
          if (id === "02-website") {
            const nextRate = await playbackRate.evaluate((node) => ({ selected: node.value, playbackRate: document.querySelector("[data-film-player] > video[data-film-video]").playbackRate }));
            check(name, "playback-rate-persists-on-next-decoded-film", selected.metadata?.readyState >= 2 && selected.metadata.error === null && nextRate.selected === "1.25" && nextRate.playbackRate === 1.25,
              "The 1.25× selection or media playback rate did not persist on the next decoded film.");
            await playbackRate.selectOption("1");
            const restoredRate = await playbackRate.evaluate((node) => ({ selected: node.value, playbackRate: document.querySelector("[data-film-player] > video[data-film-video]").playbackRate }));
            check(name, "playback-rate-restored-1.0", restoredRate.selected === "1" && restoredRate.playbackRate === 1,
              "The playback speed did not return to 1× after the persistence check.");
          }
          if (selected.metadata) await selected.video.evaluate((node) => node.pause());
          if (id === "04-tutorial") await checkTutorialLateChapterVisibility(page, name, data, selected);
        }
        const heroPausedBeforeSwitch = await page.locator("video[data-film-hero]").evaluate((node) => node.paused);
        check(name, "film-switch-keeps-hero-paused", heroPausedBeforeSwitch, "Selecting a film restarted the paused hero video.");
      } else {
        const keyboardCard = page.locator('[data-film-select="01-tour"]');
        await keyboardCard.focus();
        await page.keyboard.press("Enter");
        check(name, "keyboard-selection", await keyboardCard.getAttribute("aria-pressed") === "true", "Enter did not activate a focused film selection button.");
        await checkFilmControls(page, name, base, data, "01-tour", false, false);
        for (const id of VIDEO_IDS.slice(1)) await checkFilmControls(page, name, base, data, id, false);
        const deepUrl = new URL(base);
        deepUrl.searchParams.set("film", "02-website");
        deepUrl.searchParams.set("t", "3.25");
        deepUrl.hash = "films";
        await gotoWithRetry(page, deepUrl.href);
        await page.waitForFunction(() => document.querySelector('[data-film-select="02-website"]')?.getAttribute("aria-pressed") === "true", null, { timeout: 8_000 });
        const opened = new URL(page.url());
        check(name, "finite-time-deep-link", opened.searchParams.get("film") === "02-website" && Number.isFinite(Number(opened.searchParams.get("t"))) && opened.hash === "#films",
          "Film deep-link selection or finite time was not applied.");
        const deepPlayback = await page.locator("[data-film-player] > video[data-film-video]").evaluate((node) => ({ paused: node.paused, error: node.error?.code ?? null }));
        check(name, "deep-link-paused-02-website", deepPlayback.paused || deepPlayback.error !== null, "Unclicked deep link unexpectedly kept a film playing.");
        await checkExpandedPlayerLayout(page, name);
      }

      for (const id of ["01-tour", "02-website", "04-tutorial", "03-trailer"]) {
        await page.locator(`[data-film-select="${id}"]`).click();
      }
      const finalSelection = await page.evaluate(() => [...document.querySelectorAll("[data-film-select]")].filter((node) => node.getAttribute("aria-pressed") === "true").map((node) => node.getAttribute("data-film-select")));
      check(name, "rapid-switch-final-state", finalSelection.length === 1 && finalSelection[0] === "03-trailer", "Rapid film switching left a stale or mismatched selection.");
      check(name, "trailer-no-stale-chapters", await page.locator("[data-film-chapters] [data-film-chapter]").count() === 0,
        "Trailer selection retained chapter buttons from an earlier film.");
      const storageState = await page.evaluate(() => ({
        keys: Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index)).filter(Boolean),
        preferences: window.shadowPrivacy?.preferences,
      }));
      check(name, "storage-choice-respected", storageState.keys.every((key) => key === "shadowplayer-consent") && storageState.preferences === false,
        "Film interaction wrote optional preferences after the synthetic reject choice.");
      await page.locator("[data-film-close]").click();
      check(name, "close-clears-player", await page.locator("[data-film-player]").isHidden() && await page.locator("[data-film-select][aria-pressed='true']").count() === 0,
        "Closing the player left it visible or retained a selected card.");
      check(name, "page-script-errors", pageErrors.length === 0,
        pageErrors.length ? `Page raised ${pageErrors.length} uncaught script error(s): ${pageErrors.slice(0, 2).join(" | ")}` : "No uncaught page errors.");
      const summary = results.filter((entry) => entry.engine === name);
      console.log(`${name}: ${summary.filter((entry) => entry.passed).length}/${summary.length} checks; ${mediaRequests.length} video request(s) observed.`);
    } catch (error) { check(name, "engine-run", false, safeDiagnosticTail(error)); }
    finally { await context.close(); }
    if (mode === "preview" && channel === "chrome") await checkPreviewLegacyFilmAliases(browser, base, name);
  } finally { await browser.close(); }
}

function markdownSummary(mode, base) {
  const lines = [
    "## Film player browser QA",
    "",
    `Mode: ${mode}. Origin: ${new URL(base).origin}. Video responses are capped to ${MEDIA_RANGE_LIMIT} bytes per request in the Chrome decode run; non-Chrome media requests are intentionally blocked to verify graceful fallback.`,
    "",
    "| Engine | Passed | Failed |",
    "| --- | ---: | ---: |",
  ];
  const engines = [...new Set(results.map((entry) => entry.engine))];
  for (const engine of engines) {
    const selected = results.filter((entry) => entry.engine === engine);
    lines.push(`| ${engine} | ${selected.filter((entry) => entry.passed).length} | ${selected.filter((entry) => !entry.passed).length} |`);
  }
  lines.push("", `Overall: ${failures.length ? `FAIL (${failures.length} issue(s))` : "PASS"}. Elapsed: ${Math.round((Date.now() - startedAt) / 1000)} seconds.`, "");
  if (failures.length) {
    lines.push("### Failures", "", "| Engine | Check | Detail |", "| --- | --- | --- |");
    for (const failure of failures.slice(0, 60)) lines.push(`| ${failure.engine} | ${failure.category} | ${failure.detail.replace(/\|/g, "\\|")} |`);
    if (failures.length > 60) lines.push("", `${failures.length - 60} additional failures omitted.`);
  }
  return `${lines.join("\n")}\n`;
}

async function main() {
  const mode = process.argv[2];
  if ((mode !== "preview" && mode !== "published") || process.argv.length !== 3) {
    console.error("Usage: node check-films.mjs preview|published");
    process.exitCode = 2;
    return;
  }
  let server;
  let base = FIXED_PUBLISHED_BASE;
  try {
    if (mode === "preview") {
      const local = await startPreviewServer();
      server = local.server;
      base = local.base;
    }
    let suppliedManifest = null;
    if (mode === "published") {
      try { suppliedManifest = await checkPublishedDelivery(base); }
      catch (error) {
        check("Published delivery", "preflight", false, safeDiagnosticTail(error));
        suppliedManifest = {};
      }
    }
    const data = await loadManifest(base, suppliedManifest);
    const engines = mode === "preview"
      ? [{ name: "Google Chrome", launcher: chromium, channel: "chrome" }]
      : [
        { name: "Chromium", launcher: chromium, channel: null },
        { name: "Firefox", launcher: firefox, channel: null },
        { name: "WebKit", launcher: webkit, channel: null },
        { name: "Google Chrome", launcher: chromium, channel: "chrome" },
      ];
    for (const engine of engines) await checkEngine(engine.name, engine.launcher, engine.channel, mode, base, data);
  } catch (error) {
    check("setup", "manifest-or-server", false, safeDiagnosticTail(error));
  } finally {
    if (server) {
      await new Promise((resolve) => {
        server.close(resolve);
        if (typeof server.closeAllConnections === "function") server.closeAllConnections();
      });
    }
  }
  const summary = markdownSummary(mode, base);
  console.log(summary);
  if (process.env.GITHUB_STEP_SUMMARY) await appendFile(process.env.GITHUB_STEP_SUMMARY, summary, "utf8");
  if (failures.length) process.exitCode = 1;
}

await main();
// Modified by: OpenAI-Codex_Website03
// Modified by: OpenAI-Codex_D14
// Modified by: OpenAI-Codex_D15
// Modified by: OpenAI-Codex_AliasD16

// OpenAI-Codex_UXFix06_W03

// Modified by: OpenAI-Codex_Website01_Dev52
