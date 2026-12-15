// Optional, locally synthesized film score. OpenAI-Codex.
// The film clock is the only source of cues. No audio is created at import.
const tones = [220, 261.63, 329.63, 392];
// Each voice is [pitch, offset, duration, peak, attack, waveform].
const voice = (pitch, offset, duration, peak, attack, wave = "sine") =>
  [pitch, offset, duration, peak, attack, wave];
const motifs = [
  { at: 850, notes: [voice(0, 0, .22, .024, .055), voice(2, .09, .3, .018, .065)] },
  { at: 4800, notes: [voice(0, 0, .23, .03, .025), voice(1, 0, .2, .015, .03)] },
  { at: 8400, notes: [voice(1, 0, .4, .016, .07), voice(2, .055, .38, .012, .08)] },
  { at: 12000 + 300, notes: [voice(1, 0, .34, .021, .08), voice(2, .08, .3, .015, .07)] },
  { at: 9 * 12000 + 2000, notes: [voice(0, 0, .19, .021, .035)] },
  { at: 9 * 12000 + 5500, notes: [voice(2, 0, .24, .018, .045)] },
  { at: 9 * 12000 + 9000, notes: [voice(1, 0, .3, .017, .06), voice(2, .04, .25, .011, .06)] },
  { at: 13 * 12000 + 300, notes: [voice(1, 0, .42, .018, .09), voice(3, .06, .37, .014, .1)] },
  { at: 17 * 12000 + 300, notes: [voice(2, 0, .38, .018, .08), voice(1, .1, .31, .014, .08)] },
  { at: 20 * 12000 + 300, notes: [voice(0, 0, .3, .019, .05), voice(1, .04, .34, .013, .06), voice(2, .1, .3, .01, .07)] },
  { at: 24 * 12000 + 300, notes: [voice(1, 0, .4, .018, .09), voice(2, .08, .36, .012, .1)] },
  { at: 28 * 12000 + 8400, notes: [voice(0, 0, .8, .023, .1), voice(1, .025, .72, .014, .12), voice(2, .07, .7, .011, .13)] }
];

// A browser may leave resume() pending while audio is blocked. Cancel each attempt independently.
export function waitForTourAudio(ctx, { setTimer = (fn, ms) => globalThis.setTimeout(fn, ms), clearTimer = (id) => globalThis.clearTimeout(id) } = {}) {
  let finish;
  const promise = new Promise((resolve) => {
    let done = false, timer;
    finish = (running) => {
      if (done) return;
      done = true;
      clearTimer(timer);
      resolve(running);
    };
    timer = setTimer(() => finish(false), 4000);
    try {
      Promise.resolve(ctx.resume()).then(() => finish(ctx.state === "running"), () => finish(false));
    } catch { finish(false); }
  });
  return { promise, cancel: () => finish(false) };
}

export function createTourScore({ createContext = () => new globalThis.AudioContext(), onChange = () => {}, timers = {} } = {}) {
  let context = null, enabled = false, pending = false, unavailable = false, generation = 0, previous = null, activation = null;
  let volume = 1;
  const voices = new Set();
  const notify = () => onChange(enabled, pending, unavailable);
  function release(voice) {
    voices.delete(voice);
    try { voice.osc.disconnect(); } catch {}
    try { voice.gain.disconnect(); } catch {}
  }
  function silence() {
    previous = null;
    for (const voice of [...voices]) {
      try { voice.osc.stop(); } catch {}
      release(voice);
    }
  }
  function closeContext(ctx) {
    if (!ctx) return;
    try { Promise.resolve(ctx.close()).catch(() => {}); } catch {}
  }
  function disable(failed = false) {
    generation++;
    activation?.cancel();
    activation = null;
    unavailable = failed;
    enabled = false;
    pending = false;
    silence();
    const old = context;
    context = null;
    closeContext(old);
    notify();
  }
  async function enable() {
    if (enabled || pending) return enabled;
    const token = ++generation;
    pending = true;
    unavailable = false;
    notify();
    try {
      // Called only from the explicit sound-toggle activation.
      const ctx = createContext();
      context = ctx;
      activation = waitForTourAudio(ctx, timers);
      const running = await activation.promise;
      if (token !== generation) return false;
      activation = null;
      if (!running) throw new Error("Audio unavailable");
      enabled = true;
      pending = false;
      previous = null;
      notify();
      return true;
    } catch {
      if (token === generation) disable(true);
      return false;
    }
  }
  function chord(notes) {
    const ctx = context;
    if (!ctx || ctx.state !== "running" || volume === 0) return;
    const now = ctx.currentTime;
    notes.forEach(([note, offset, duration, peak, attack, wave]) => {
      const osc = ctx.createOscillator(), gain = ctx.createGain();
      const voice = { osc, gain };
      voices.add(voice);
      const start = now + offset, end = start + duration;
      osc.type = wave;
      osc.frequency.setValueAtTime(tones[note], start);
      gain.gain.setValueAtTime(0, start);
      gain.gain.linearRampToValueAtTime(peak * volume, start + attack);
      gain.gain.exponentialRampToValueAtTime(.0001, end);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.onended = () => release(voice);
      osc.start(start);
      osc.stop(end + .01);
    });
  }
  function sync({ position, playing, visible = true, seeking = false, ready = true, rate = 1 }) {
    if (!enabled || !playing || !visible || seeking || !ready || !Number.isFinite(position)) {
      silence();
      return;
    }
    if (context?.state !== "running") { disable(true); return; }
    const last = previous;
    previous = position;
    // A seek, stalled frame or resume never plays missed cues.
    rate = Math.max(.75, Math.min(2, Number(rate) || 1));
    if (last === null || position <= last || position - last > 150 * rate) return;
    const cue = motifs.find(({ at }) => at > last && at <= position);
    if (!cue) return;
    try { chord(cue.notes); } catch { disable(true); }
  }
  return { enable, disable, silence, sync, setVolume(value) { volume = Math.max(0, Math.min(1, Number(value) || 0)); if (volume === 0) silence(); }, get enabled() { return enabled; }, get pending() { return pending; } };
}
