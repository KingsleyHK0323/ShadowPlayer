// Offline Web Audio contract checks. OpenAI-Codex_tour_music
import assert from 'node:assert/strict';
import { createTourMusic, TOUR_MUSIC_SCORE as score, TOUR_MUSIC_GAIN as gain } from '../assets/tour-music.mjs';

class Param {
  events = [];
  setValueAtTime(value, time) { this.events.push(['set', value, time]); }
  linearRampToValueAtTime(value, time) { this.events.push(['ramp', value, time]); }
  cancelScheduledValues(time) { this.events.push(['cancel', 0, time]); }
}
class Node {
  gain = new Param(); frequency = new Param(); disconnected = false;
  connect(target) { this.target = target; }
  disconnect() { this.disconnected = true; }
  start(time) { this.startTime = time; }
  stop(time = 0) { this.stopTime = time; }
}
class Audio {
  state = 'suspended'; currentTime = 0; destination = {}; nodes = []; oscillators = []; closes = 0;
  async resume() { this.state = 'running'; }
  async close() { this.closes++; this.state = 'closed'; }
  createGain() { const n = new Node(); this.nodes.push(n); return n; }
  createOscillator() { const n = new Node(); this.nodes.push(n); this.oscillators.push(n); return n; }
  advance(seconds) {
    this.currentTime += seconds;
    for (const n of this.oscillators) if (!n.ended && n.stopTime <= this.currentTime) {
      n.ended = true; n.onended?.();
    }
  }
}

assert.ok(Object.isFrozen(score) && score.every(Object.isFrozen));
assert.ok(score.length > 500 && gain > 0 && gain <= 0.65);
assert.equal(score[0].at, 0);
assert.ok(score.every(e => e.at >= 0 && e.duration > 0 && e.at + e.duration <= 348000 && e.level > 0));
assert.ok(score.every((e, i) => !i || score[i - 1].at <= e.at));
for (const at of [4800, 8400, 116000, 176000, 204000, 240000, 336000])
  assert.ok(score.some(e => e.at === at && e.voice === 'lead'), `missing landing at ${at}`);
assert.ok(score.some(e => e.voice === 'pad' && e.duration > 4000));
assert.ok(score.some(e => e.at >= 345000 && e.voice === 'pad'));
// The summed absolute amplitude of both sine components bounds the mix at every instant.
const bound = e => e.voice === 'keys' || e.voice === 'lead' ? 1.45 : 1.18;
const edges = score.flatMap(e => [[e.at, e.level * bound(e)], [e.at + e.duration, -e.level * bound(e)]])
  .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
let sum = 0, peak = 0;
for (const [, delta] of edges) { sum += delta; peak = Math.max(peak, sum); }
assert.ok(peak * gain <= 0.650001);

let creates = 0; const audio = new Audio(), changes = [];
const music = createTourMusic({ createContext: () => { creates++; return audio; }, onChange: (...args) => changes.push(args) });
music.sync({ position: 0, playing: true });
assert.equal(creates, 0);
assert.equal(await music.enable(), true);
assert.equal(creates, 1);
assert.deepEqual(changes, [[false, true, false], [true, false, false]]);
music.sync({ position: 0, playing: true });
assert.ok(audio.oscillators.length > 0);
assert.ok(audio.oscillators.every(n => n.type === 'sine'));
const firstCount = audio.oscillators.length;
audio.advance(0.2);
music.sync({ position: 200, playing: true });
assert.ok(audio.oscillators.length >= firstCount); // Normal low-frame-rate progress is continuous.
assert.equal(audio.nodes.filter(n => n.target === audio.destination).length, 1);
audio.advance(0.01);
music.sync({ position: 130000, playing: true });
assert.ok(audio.nodes.filter(n => n.target === audio.destination).length >= 2);
const resumed = audio.oscillators.slice(firstCount);
assert.ok(resumed.some(n => n.startTime === audio.currentTime)); // Reconstruct sustained notes at seek.
music.sync({ position: 130000, playing: false });
audio.advance(0.1);
const countPaused = audio.oscillators.length;
for (const flags of [{ visible: false }, { seeking: true }, { ready: false }, { playing: false }])
  music.sync({ position: 130100, playing: true, ...flags });
assert.equal(audio.oscillators.length, countPaused);
music.sync({ position: 130100, playing: true });
audio.advance(0.2);
music.sync({ position: 130100, playing: true });
const stalledCount = audio.oscillators.length;
audio.advance(0.3);
music.sync({ position: 130100, playing: true });
assert.equal(audio.oscillators.length, stalledCount);
music.disable();
assert.equal(music.enabled, false);
assert.equal(audio.closes, 1);
assert.ok(audio.nodes.every(n => n.disconnected));

let resolveResume;
const delayed = new Audio();
delayed.resume = () => new Promise(resolve => { resolveResume = () => { delayed.state = 'running'; resolve(); }; });
const racing = createTourMusic({ createContext: () => delayed });
const pending = racing.enable();
assert.equal(racing.pending, true);
racing.disable(); resolveResume();
assert.equal(await pending, false);
assert.equal(racing.enabled, false);
const broken = createTourMusic({ createContext: () => { throw new Error('Unavailable'); } });
assert.equal(await broken.enable(), false);
const failed = new Audio(), failure = createTourMusic({ createContext: () => failed });
await failure.enable();
failed.createOscillator = () => { throw new Error('Unavailable'); };
failure.sync({ position: 0, playing: true });
assert.equal(failure.enabled, false);
assert.equal(failed.closes, 1);
const suspended = new Audio(), interrupted = createTourMusic({ createContext: () => suspended });
await interrupted.enable(); suspended.state = 'suspended';
interrupted.sync({ position: 0, playing: true });
assert.equal(interrupted.enabled, false);
console.log(`Tour music regressions passed (${score.length} notes, conservative peak ${ (peak * gain).toFixed(3) }).`);

// Both independent controls must settle even when the browser never resolves resume().
const { createTourScore } = await import("../assets/tour-score.mjs");
function timers() {
  let id = 0;
  const tasks = new Map();
  return { tasks, setTimer(fn, ms) { assert.equal(ms, 4000); tasks.set(++id, fn); return id; },
    clearTimer(key) { tasks.delete(key); }, expire() { for (const fn of [...tasks.values()]) fn(); } };
}
function activationContext() {
  let resolve, reject;
  const ctx = { state: "suspended", closes: 0, resumes: 0,
    resume() { this.resumes++; return new Promise((a, b) => { resolve = a; reject = b; }); },
    close() { this.closes++; this.state = "closed"; return Promise.resolve(); } };
  return { ctx, succeed() { ctx.state = "running"; resolve(); }, reject() { reject(Error("Denied")); } };
}
for (const factory of [createTourMusic, createTourScore]) {
  const clock = timers(), first = activationContext(), second = activationContext(), changes = [];
  const contexts = [first.ctx, second.ctx];
  const audio = factory({ timers: clock, createContext: () => contexts.shift(), onChange: (...state) => changes.push(state) });
  const timeout = audio.enable();
  assert.equal(audio.pending, true);
  assert.equal(first.ctx.resumes, 1, "resume starts in the activation call");
  clock.expire();
  assert.equal(await timeout, false);
  assert.deepEqual(changes.at(-1), [false, false, true]);
  assert.equal(first.ctx.closes, 1);
  assert.equal(clock.tasks.size, 0);
  const retry = audio.enable();
  first.succeed(); // An obsolete browser reply cannot enable or clear the new attempt.
  await Promise.resolve();
  assert.equal(audio.pending, true);
  second.succeed();
  assert.equal(await retry, true);
  assert.deepEqual(changes.at(-1), [true, false, false]);
  audio.disable();
  assert.equal(clock.tasks.size, 0);

  const denied = activationContext(), rejected = factory({ timers: clock, createContext: () => denied.ctx });
  const attempt = rejected.enable(); denied.reject();
  assert.equal(await attempt, false);
  assert.equal(denied.ctx.closes, 1);
  const canceled = activationContext(), states = [];
  const cancel = factory({ timers: clock, createContext: () => canceled.ctx, onChange: (...v) => states.push(v) });
  const pending = cancel.enable(); cancel.disable(); canceled.succeed();
  assert.equal(await pending, false);
  assert.deepEqual(states.at(-1), [false, false, false]);
  assert.equal(clock.tasks.size, 0);
}
// A failing music attempt leaves the sound control's separate context untouched.
const musicClock = timers(), soundClock = timers(), musicContext = activationContext(), soundContext = activationContext();
const isolatedMusic = createTourMusic({ timers: musicClock, createContext: () => musicContext.ctx });
const isolatedSound = createTourScore({ timers: soundClock, createContext: () => soundContext.ctx });
const musicStart = isolatedMusic.enable(), soundStart = isolatedSound.enable();
musicClock.expire(); soundContext.succeed();
assert.equal(await musicStart, false);
assert.equal(await soundStart, true);
assert.equal(isolatedSound.enabled, true);
assert.equal(soundContext.ctx.closes, 0);
isolatedSound.disable(); isolatedMusic.disable();
