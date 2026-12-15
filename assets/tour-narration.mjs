// Optional local-only narration. OpenAI-Codex.
export function localTourVoice(voices, language) {
  const parse = tag => { try { return new Intl.Locale(String(tag)); } catch { return null; } };
  const requested = parse(language);
  if (!requested) return null;
  const chineseScript = locale => {
    if (!locale || locale.language !== 'zh') return null;
    if (locale.script) return ['Hant', 'Hans'].includes(locale.script) ? locale.script : null;
    if (['TW', 'HK', 'MO'].includes(locale.region)) return 'Hant';
    if (['CN', 'SG', 'MY'].includes(locale.region)) return 'Hans';
    return null;
  };
  const targetScript = chineseScript(requested);
  const local = (voices || []).filter(voice => {
    if (voice.localService !== true) return false;
    const tag = parse(voice.lang);
    if (!tag || tag.language !== requested.language) return false;
    return requested.language !== 'zh' || Boolean(targetScript && chineseScript(tag) === targetScript);
  });
  return local.find(voice => voice.lang.toLowerCase() === String(language).toLowerCase()) || local[0] || null;
}
export function createTourNarration({ synthesis = globalThis.speechSynthesis,
  Utterance = globalThis.SpeechSynthesisUtterance, onChange = () => {} } = {}) {
  let enabled = false, language = "", voice = null, last = "", active = 0, volume = 1, current = null;
  function silence() {
    last = "";
    active++;
    const owned = current; current = null;
    if (owned && synthesis) { try { synthesis.cancel(); } catch {} }
    if (owned) onChange(enabled, false, false);
  }
  function disable(unavailable = false) {
    silence(); enabled = false; voice = null; language = "";
    onChange(false, unavailable, false);
  }
  function enable(locale) {
    if (!synthesis || !Utterance) { disable(true); return false; }
    try {
      const found = localTourVoice(synthesis.getVoices(), locale);
      if (!found) { disable(true); return false; }
      voice = found; language = locale; enabled = true;
      onChange(true, false, false);
      return true;
    } catch { disable(true); return false; }
  }
  function sync({ text, key, locale, playing, visible = true, seeking = false, ready = true, rate = 1 }) {
    if (!enabled || volume === 0) return;
    if (!playing || !visible || seeking || !ready || !text || locale !== language) { silence(); return; }
    if (last === key) return;
    silence();
    last = key;
    const token = active;
    try {
      const utterance = new Utterance(text);
      utterance.voice = voice; utterance.lang = voice.lang;
      utterance.rate = Math.max(.75, Math.min(2, rate)); utterance.volume = volume;
      utterance.onstart = () => { if (token === active) onChange(true, false, true); };
      utterance.onend = () => { if (token === active) { current = null; active++; onChange(true, false, false); } };
      utterance.onerror = () => { if (token === active) { current = null; disable(true); } };
      current = utterance;
      try { synthesis.speak(utterance); } catch (error) { current = null; throw error; }
    } catch { disable(true); }
  }
  return { enable, disable, silence, sync, setVolume(value) {
    volume = Math.max(0, Math.min(1, Number(value) || 0));
    if (volume === 0 && current) silence();
  },
    get enabled() { return enabled; } };
}
