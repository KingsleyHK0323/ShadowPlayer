import { waitForTourAudio } from "./tour-score.mjs?v=20261215-3";
// Original, clock-addressable tour music. OpenAI-Codex_tour_music
// Four 4/4 bars at 80 BPM occupy each 12-second scene.
const chords = {
  Dm: [38, 57, 60, 64, 65], Bb: [34, 57, 62, 65, 69],
  F: [41, 57, 60, 64, 67], C: [36, 55, 60, 62, 64],
  Gm: [31, 55, 58, 62, 65], Am: [33, 55, 60, 64, 67],
  A: [33, 55, 61, 64, 69], F6: [41, 57, 60, 62, 65],
  Eb: [39, 55, 58, 62, 65], D: [38, 54, 57, 61, 64]
};
const scenes = [
  'Dm Bb F C', 'Dm Gm Bb A', 'F C Dm Bb', 'Gm Dm Bb A',
  'Dm Bb Gm C', 'F Am Bb C', 'Dm Gm Eb A', 'Bb F C Dm',
  'Gm Bb F C', 'Dm Bb F Am', 'Gm Dm Bb C', 'F C Gm A',
  'Dm Bb F C', 'Gm Bb Dm A', 'F Am Gm C', 'Dm Gm Bb A',
  'Bb F Dm C', 'Dm Eb Gm A', 'Gm Bb F C', 'Dm Gm Bb A',
  'Dm Bb F C', 'Gm Dm Bb C', 'F Am Bb C', 'Dm Gm Eb A',
  'Bb F Gm C', 'Dm Bb F Am', 'Gm Bb C A', 'Dm Gm A Dm',
  'Bb C A Dm'
];
const beat = 750;
const events = [];
function note(at, duration, midi, level, voice) {
  if (at >= 348000) return;
  const event = { at, duration: Math.min(duration, 348000 - at), midi, level, voice };
  events.push(event);
  return event;
}
const held = new Map();
// The answer changes register and leaves space at the end of each phrase.
const answers = [
  [[0.5, 2, 1.1], [2, 3, 0.8]], [[0.75, 3, 1], [2.5, 1, 0.8]],
  [[0, 2, 1.25], [1.75, 1, 0.75], [3, 0, 0.7]], [[0.5, 1, 1.3], [2.25, 2, 0.9]]
];
scenes.forEach((scene, sceneIndex) => {
  scene.split(' ').forEach((name, bar) => {
    const [bass, ...upper] = chords[name];
    const start = sceneIndex * 12000 + bar * 3000;
    const quiet = sceneIndex >= 17 && sceneIndex < 20;
    const finalBar = sceneIndex === 28 && bar === 3;
    note(start, finalBar ? 2800 : 2750 + ((sceneIndex + bar) % 3) * 160, bass, 0.042, 'bass');
    upper.forEach((pitch, index) => {
      const at = start + index * 35;
      const duration = finalBar ? 2650 - index * 35 : 3410 + (index % 2) * 100;
      const previous = held.get(pitch);
      // Carry shared chord tones across bar lines without striking them again.
      if (!finalBar && previous && previous.at + previous.duration >= at && at + duration - previous.at < 6800) {
        previous.duration = Math.min(348000, at + duration) - previous.at;
      } else {
        held.set(pitch, note(at, duration, pitch, quiet ? 0.024 : 0.031, 'pad'));
      }
    });
    if (!finalBar) {
      const patterns = [[0.75, 2.25], [1.5, 2.25], [0.5, 1.5], [1.25, 2.5]];
      const plucks = patterns[(bar + sceneIndex) % patterns.length];
      plucks.forEach((b, i) => note(start + b * beat, 650, upper[(i + bar) % 4], 0.033, 'keys'));
    }
    if (sceneIndex === 9 || sceneIndex === 13) {
      if (bar === 0) {
        [[0, 65], [1125, 64], [2250, 62]].forEach(([offset, pitch]) => note(start + offset, 950, pitch, 0.061, 'lead'));
      }
      if (bar === 2) note(start + 750, 1100, sceneIndex === 13 ? 74 : 69, 0.038, 'keys');
    } else if (sceneIndex === 0) {
      const opening = [
        [[0, 65, 950], [1.5, 64, 950], [3, 62, 700]],
        [[2.4, 65, 850]], [[3.2, 64, 550]], [[0.5, 62, 850]]
      ];
      opening[bar].forEach(([b, pitch, duration]) => note(start + b * beat, duration, pitch, 0.065, 'lead'));
    } else if (!finalBar && (bar === 0 || bar === 2 || (sceneIndex + bar) % 4 === 0)) {
      const phrase = answers[(sceneIndex + bar) % answers.length];
      phrase.forEach(([b, index, duration]) => note(start + b * beat, duration * beat,
        upper[index] + (index === 3 && upper[index] < 64 ? 12 : 0), quiet ? 0.045 : 0.061, 'lead'));
    }
  });
});
// Visual landing points receive a soft melodic answer across scene boundaries.
for (const [at, pitch, duration] of [
  [116000, 65, 850], [176000, 64, 850], [204000, 57, 1100],
  [240000, 65, 1050], [336000, 62, 1200]
]) note(at, duration, pitch, 0.052, 'lead');
events.sort((a, b) => a.at - b.at);
events.forEach(Object.freeze);
export const TOUR_MUSIC_SCORE = Object.freeze(events);

// Sweep starts and ends for a conservative bound including the second harmonic.
const harmonicBound = voice => voice === 'keys' || voice === 'lead' ? 1.45 : 1.18;
const edges = events.flatMap(e => [[e.at, e.level * harmonicBound(e.voice)], [e.at + e.duration, -e.level * harmonicBound(e.voice)]]);
edges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
let peakBound = 0, activeLevel = 0;
for (const [, delta] of edges) { activeLevel += delta; peakBound = Math.max(peakBound, activeLevel); }
export const TOUR_MUSIC_GAIN = Math.min(0.65, 0.65 / peakBound);

function envelope(event) {
  const duration = event.duration / 1000;
  if (event.voice === 'keys' || event.voice === 'lead') {
    const attack = Math.min(0.014, duration * 0.08);
    return [[0, 0], [attack, event.level], [duration * 0.23, event.level * 0.48],
      [duration * 0.68, event.level * 0.19], [duration, 0]];
  }
  const attack = Math.min(duration * 0.2, event.voice === 'pad' ? 0.24 : 0.045);
  const decay = Math.min(duration * 0.42, event.voice === 'pad' ? 0.6 : 0.24);
  const release = Math.min(duration * 0.3, event.voice === 'pad' ? 0.55 : 0.24);
  return [[0, 0], [attack, event.level], [attack + decay, event.level * 0.55],
    [duration - release, event.level * 0.19], [duration, 0]];
}
function valueAt(points, time) {
  for (let i = 1; i < points.length; i++) {
    const [end, value] = points[i], [start, previous] = points[i - 1];
    if (time <= end) return previous + (value - previous) * (time - start) / (end - start);
  }
  return 0;
}

export function createTourMusic({ createContext = () => new globalThis.AudioContext(), onChange = () => {}, timers = {} } = {}) {
  let context = null, enabled = false, pending = false, unavailable = false, generation = 0, run = null, stalled = null, activation = null;
  let volume = 1, duck = 1;
  const mixGain = () => TOUR_MUSIC_GAIN * volume * duck;
  const owners = new Set();
  const notify = () => onChange(enabled, pending, unavailable);
  function releaseBus(owner) {
    try { owner.bus.disconnect(); } catch {}
    owners.delete(owner);
  }
  function discard(owner) {
    for (const voice of [...owner.voices]) {
      for (const osc of voice.oscs) { try { osc.stop(); } catch {} }
      voice.cleanup();
    }
    releaseBus(owner);
  }
  function retire() {
    const old = run;
    run = null;
    if (!old) return;
    // Rapid seeks must not accumulate overlapping fading generations.
    for (const owner of [...owners]) if (owner !== old) discard(owner);
    const now = context.currentTime;
    try {
      old.bus.gain.cancelScheduledValues(now);
      old.bus.gain.setValueAtTime(mixGain() * Math.min(1, (now - old.started) / 0.045), now);
      old.bus.gain.linearRampToValueAtTime(0, now + 0.035);
    } catch {}
    for (const voice of [...old.voices]) {
      for (const osc of voice.oscs) { try { osc.stop(now + 0.04); } catch {} }
    }
    if (!old.voices.size) releaseBus(old);
  }
  function silence() { stalled = null; retire(); }
  function disable(failed = false) {
    generation++;
    activation?.cancel();
    activation = null;
    unavailable = failed;
    enabled = false;
    pending = false;
    retire();
    for (const owner of [...owners]) discard(owner);
    const old = context;
    context = null;
    if (old) { try { Promise.resolve(old.close()).catch(() => {}); } catch {} }
    notify();
  }
  async function enable() {
    if (enabled || pending) return enabled;
    const token = ++generation;
    pending = true;
    unavailable = false;
    notify();
    try {
      const ctx = createContext();
      context = ctx;
      activation = waitForTourAudio(ctx, timers);
      const running = await activation.promise;
      if (token !== generation) return false;
      activation = null;
      if (!running) throw new Error('Audio unavailable');
      enabled = true;
      pending = false;
      notify();
      return true;
    } catch {
      if (token === generation) disable(true);
      return false;
    }
  }
  function schedule(owner, event, start, elapsed) {
    const ctx = context, points = envelope(event), gain = ctx.createGain();
    const electric = event.voice === 'keys' || event.voice === 'lead';
    const partials = Array.from({ length: electric ? 2 : 1 }, () => ctx.createGain());
    const oscs = Array.from({ length: partials.length + 1 }, () => ctx.createOscillator());
    const voice = { oscs, cleanup: null };
    owner.voices.add(voice);
    const cleanup = () => {
      owner.voices.delete(voice);
      for (const node of [...oscs, ...partials, gain]) { try { node.disconnect(); } catch {} }
      if (run !== owner && !owner.voices.size) releaseBus(owner);
    };
    voice.cleanup = cleanup;
    oscs[0].onended = cleanup;
    const frequency = 440 * 2 ** ((event.midi - 69) / 12);
    try {
      oscs.forEach((osc, index) => {
        osc.type = 'sine';
        osc.frequency.setValueAtTime(frequency * (index + 1), start);
      });
      oscs[0].connect(gain);
      partials.forEach((partial, i) => {
        const peak = electric ? [0.36, 0.09][i] : 0.18;
        const decay = electric ? [0.24, 0.085][i] : points.at(-1)[0];
        const brightness = electric ? peak * (1 - 0.9 * Math.min(1, elapsed / decay)) : peak;
        partial.gain.setValueAtTime(brightness, start);
        if (electric && elapsed < decay)
          partial.gain.linearRampToValueAtTime(peak * 0.1, start + decay - elapsed);
        oscs[i + 1].connect(partial);
        partial.connect(gain);
      });
      gain.connect(owner.bus);
      // Resume an existing envelope with a short attack after a seek.
      gain.gain.setValueAtTime(0, start);
      if (elapsed > 0) gain.gain.linearRampToValueAtTime(valueAt(points, elapsed), start + 0.015);
      for (const [time, value] of points.slice(1)) {
        if (time > elapsed) gain.gain.linearRampToValueAtTime(value, start + Math.max(0.016, time - elapsed));
      }
      const end = start + points.at(-1)[0] - elapsed;
      oscs.forEach(osc => { osc.start(start); osc.stop(end + 0.005); });
    } catch (error) {
      for (const osc of oscs) { try { osc.stop(); } catch {} }
      cleanup();
      throw error;
    }
  }
  function sync({ position, playing, visible = true, seeking = false, ready = true, rate = 1 }) {
    if (!enabled) return;
    if (context?.state !== 'running') { disable(true); return; }
    if (!playing || !visible || seeking || !ready || !Number.isFinite(position) || position < 0 || position >= 348000) {
      silence();
      return;
    }
    try {
      rate = Math.max(.75, Math.min(2, Number(rate) || 1));
      const now = context.currentTime, time = position / 1000;
      if (stalled === position) return;
      stalled = null;
      if (run && position === run.position && now - run.lastProgress > 0.15) {
        retire();
        stalled = position;
        return;
      }
      if (run && (position < run.position ||
          run.rate !== rate || Math.abs((now - run.anchor) * rate - time) > 0.12 * rate)) retire();
      if (!run) {
        const bus = context.createGain();
        bus.gain.setValueAtTime(0, now);
        bus.gain.linearRampToValueAtTime(mixGain(), now + 0.045);
        bus.connect(context.destination);
        let next = 0;
        while (next < events.length && events[next].at + events[next].duration <= position) next++;
        run = { bus, voices: new Set(), anchor: now - time / rate, rate, started: now, lastProgress: now, position, next };
        owners.add(run);
      }
      if (position > run.position) run.lastProgress = now;
      run.position = position;
      // Schedule only the next 200 ms. Scene boundaries do not reset the clock.
      while (run.next < events.length && events[run.next].at / 1000 < time + 0.2 * rate) {
        const event = events[run.next++];
        const at = event.at / 1000 / rate, end = (event.at + event.duration) / 1000 / rate;
        const start = Math.max(now, run.anchor + at);
        const elapsed = Math.max(0, start - (run.anchor + at));
        if (start < run.anchor + end) schedule(run, { ...event, duration: event.duration / rate }, start, elapsed);
      }
    } catch { disable(true); }
  }
  function setMix(level = 1, narration = false) {
    volume = Math.max(0, Math.min(1, Number(level) || 0));
    duck = narration ? .28 : 1;
    if (run && context) {
      const now = context.currentTime;
      try {
        run.bus.gain.cancelScheduledValues(now);
        run.bus.gain.setTargetAtTime(mixGain(), now, .045);
      } catch {}
    }
  }
  return { enable, disable, silence, sync, setMix, get enabled() { return enabled; }, get pending() { return pending; } };
}
