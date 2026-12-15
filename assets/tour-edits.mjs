// Fixed edits of the original film clock. OpenAI-Codex.
import { scenes, sceneDuration } from "./tour-scenes.mjs?v=20261215-1";

const cuts = Object.freeze({
  full: [[0, 348000]],
  teaser: [[0, 12000], [108000, 112000], [156000, 160000], [240000, 244000], [343000, 348000]],
  trailer: [[0, 12000], [24000, 30000], [108000, 120000], [156000, 168000],
    [204000, 216000], [240000, 252000], [300000, 306000], [336000, 348000]]
});
export const tourFormats = Object.freeze(["full", "teaser", "trailer"]);
export function validFormat(value) { return tourFormats.includes(value) ? value : "full"; }
export function editDuration(format) {
  return cuts[validFormat(format)].reduce((sum, [a, b]) => sum + b - a, 0);
}
export function editToSource(time, format) {
  const ranges = cuts[validFormat(format)];
  let remaining = Math.max(0, Math.min(editDuration(format), Number.isFinite(time) ? time : 0));
  for (const [a, b] of ranges) {
    if (remaining < b - a) return a + remaining;
    remaining -= b - a;
  }
  return ranges.at(-1)[1];
}
export function sourceToEdit(time, format) {
  let elapsed = 0;
  for (const [a, b] of cuts[validFormat(format)]) {
    if (time < a) return elapsed;
    if (time < b) return elapsed + time - a;
    elapsed += b - a;
  }
  return elapsed;
}
export function editChapters(format) {
  const result = [];
  for (const [a, b] of cuts[validFormat(format)]) {
    for (let i = Math.floor(a / sceneDuration); i < scenes.length && i * sceneDuration < b; i++) {
      const source = Math.max(a, i * sceneDuration), chapter = scenes[i].chapter;
      if (!result.some(item => item.chapter === chapter)) result.push({ chapter, source, time: sourceToEdit(source, format) });
    }
  }
  return result;
}
export function editSteps(format) {
  const result = [];
  for (const [a, b] of cuts[validFormat(format)]) {
    for (let t = a; t < b; t = (Math.floor(t / sceneDuration) + 1) * sceneDuration) result.push(t);
  }
  return result;
}
export function advanceEdit(source, delta, format) {
  return editToSource(sourceToEdit(source, format) + Math.max(0, Math.min(200, delta || 0)), format);
}
export function captionCues(format, copy, reduced = false) {
  const cues = [];
  // The source film has three caption beats per scene, with a four-beat opening.
  for (const [a, b] of cuts[validFormat(format)]) {
    for (let i = Math.floor(a / sceneDuration); i < scenes.length && i * sceneDuration < b; i++) {
      const start = i * sceneDuration;
      const marks = i === 0 ? [0, 2000, 5000, 9000, 12000] :
        i === 2 || (i >= 3 && i <= 6) ? [0, 3000, 7000, 10000, 12000] :
        i === 9 ? [0, 2000, 9000, 12000] : [0, 4000, 8000, 12000];
      for (let j = 0; j < marks.length - 1; j++) {
        const from = Math.max(a, start + marks[j]), to = Math.min(b, start + marks[j + 1]);
        const key = "s" + String(i + 1).padStart(2, "0") + "abc"[Math.min(2, j)];
        if (to > from && copy[key]) cues.push({ start: sourceToEdit(from, format), end: sourceToEdit(to, format), text: copy[key] });
      }
    }
  }
  return cues;
}
export function webVtt(cues) {
  const stamp = ms => {
    const n = Math.max(0, Math.floor(ms)), h = Math.floor(n / 3600000), m = Math.floor(n / 60000) % 60;
    return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":" +
      String(Math.floor(n / 1000) % 60).padStart(2, "0") + "." + String(n % 1000).padStart(3, "0");
  };
  return "WEBVTT\n\n" + cues.map((cue, i) => (i + 1) + "\n" + stamp(cue.start) + " --> " +
    stamp(cue.end) + "\n" + cue.text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replace(/[\r\n]+/g, " ") + "\n").join("\n");
}

// Share only the selected edit and its bounded clock, never page state. OpenAI-Codex.
export function tourMomentUrl(base, format, elapsed, locale = "en") {
  const url = new URL("index.html", base);
  const cut = validFormat(format);
  url.searchParams.set("tour", cut);
  url.searchParams.set("t", String(Math.round(Math.max(0, Math.min(editDuration(cut), Number(elapsed) || 0)))));
  if (/^[A-Za-z]+(?:-[A-Za-z]+)*$/.test(locale)) url.searchParams.set("lang", locale);
  return url.href;
}
export function readTourMoment(search) {
  const params = new URLSearchParams(search), format = params.get("tour");
  if (!tourFormats.includes(format)) return null;
  const raw = params.get("t") || "0", time = /^\d{1,9}$/.test(raw) ? Number(raw) : 0;
  return { format, source: editToSource(Math.min(time, editDuration(format)), format) };
}

// This optional record contains only the selected edit and its bounded clock.
export const tourPositionKey = "shadowplayer-tour-position";
export function readSavedTour(storage) {
  try {
    const record = JSON.parse(storage.getItem(tourPositionKey));
    if (!record || !tourFormats.includes(record.format) || !Number.isInteger(record.time) ||
        record.time < 0 || record.time > editDuration(record.format)) return null;
    return { format: record.format, time: record.time };
  } catch { return null; }
}
export function writeSavedTour(storage, format, time) {
  try {
    if (!tourFormats.includes(format) || !Number.isFinite(time)) return false;
    const record = { format, time: Math.round(Math.max(0, Math.min(editDuration(format), time))) };
    storage.setItem(tourPositionKey, JSON.stringify(record)); return true;
  } catch { return false; }
}
export function clearSavedTour(storage) {
  try { storage.removeItem(tourPositionKey); return true; } catch { return false; }
}
