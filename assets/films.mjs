/* OpenAI-Codex_website01 */
/* Modified by: OpenAI-Codex_FallbackD14 */
const allowedFilmIds = new Set(["01-tour", "02-website", "03-trailer", "04-tutorial"]);
const supportedLocales = new Set(["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]);
const captionNames = Object.freeze({
  en: "English", "zh-Hant": "繁體中文", "zh-Hans": "简体中文", ja: "日本語", ko: "한국어",
  fr: "Français", de: "Deutsch", es: "Español", "pt-BR": "Português (Brasil)", it: "Italiano",
  ru: "Русский", pl: "Polski", tr: "Türkçe", ar: "العربية", hi: "हिन्दी", id: "Bahasa Indonesia",
  th: "ไทย", vi: "Tiếng Việt"
});
const manifestUrl = new URL("../videos/manifest.json", import.meta.url);
const stringsUrl = new URL("./film-strings.json?v=uxfix06-1", import.meta.url);
const siteRoot = new URL("../", import.meta.url);

const englishFallback = Object.freeze({
  chapterJump: "Go to {title} at {time}",
  chaptersLabel: "Chapters",
  closePlayer: "Close player",
  captionLanguage: "Subtitle language",
  downloadCaptions: "Download subtitles",
  downloadMp4: "Download MP4",
  duration: "Runtime {time}",
  englishAudioCaptions: "English audio. Subtitles in 18 languages.",
  heroPause: "Pause hero film",
  heroPlay: "Play hero film",
  loadError: "This film could not be loaded. Try again or use the downloads.",
  captionsError: "Subtitles could not load. Try English or download a subtitle file.",
  manifestError: "Film details are unavailable. Try again later.",
  mute: "Mute",
  muteShortcut: "Focus the video and press M to mute or unmute.",
  playerLabel: "Film player",
  retry: "Retry",
  sectionIntro: "Four films. One shared player.",
  sectionTitle: "Watch films",
  speedLabel: "Playback speed",
  title01: "Project tour",
  title02: "Website walkthrough",
  title03: "Windows Beta trailer",
  title04: "App tutorial",
  watchFilm: "Watch {title}"
});

const page = document.querySelector("[data-film-library]");
const hero = document.querySelector(".hero--film");
if (page && hero) {
  const ui = {
    cards: [...page.querySelectorAll("[data-film-select]")],
    chapterArea: page.querySelector("[data-film-chapter-area]"),
    chapters: page.querySelector("[data-film-chapters]"),
    captionLanguage: page.querySelector("[data-film-caption-language]"),
    close: page.querySelector("[data-film-close]"),
    downloadArea: page.querySelector("[data-film-downloads]"),
    downloads: [...page.querySelectorAll("[data-film-download]")],
    mute: page.querySelector("[data-film-mute]"),
    languageNote: page.querySelector("[data-film-language-note]"),
    player: page.querySelector("[data-film-player]"),
    playerTitle: page.querySelector("[data-film-player-title]"),
    rate: page.querySelector("[data-film-rate]"),
    retry: page.querySelector("[data-film-retry]"),
    status: page.querySelector("[data-film-status]"),
    track: page.querySelector("[data-film-track]"),
    video: page.querySelector("video[data-film-video]")
  };
  const heroVideo = hero.querySelector("video[data-film-hero]");
  const heroToggle = hero.querySelector("[data-film-hero-toggle]");
  const heroToggleText = heroToggle?.querySelector("[data-film-copy]");
  const motionPreference = window.matchMedia?.("(prefers-reduced-motion: reduce)") || null;
  const connection = navigator.connection || navigator.mozConnection || navigator.webkitConnection || null;
  const state = {
    chapterController: null,
    chapterFile: null,
    chapters: [],
    heroRecord: null,
    heroRequestToken: 0,
    heroStartingToken: 0,
    heroStarting: null,
    intentToken: 0,
    focusIntentToken: 0,
    heroSourcesSet: false,
    heroUserChoice: null,
    heroVisible: !window.IntersectionObserver,
    manifest: null,
    manifestController: null,
    manifestPromise: null,
    manifestToken: 0,
    messages: { en: englishFallback },
    captionLocale: null,
    captionManual: false,
    captionMode: null,
    captionFallback: false,
    selectedId: null,
    selectedRecord: null,
    selectionToken: 0,
    pendingSeek: null,
    currentSources: [],
    failedSources: new Set(),
    playbackRate: 1,
    lastSharedSecond: -1,
    statusKind: ""
  };

  function locale() {
    const requested = new URLSearchParams(location.search).get("lang");
    if (supportedLocales.has(requested)) return requested;
    const runtimeLocale = window.shadowPlayerI18n?.locale;
    return supportedLocales.has(runtimeLocale) ? runtimeLocale : document.documentElement.lang || "en";
  }

  function selectedCaptionLocale() {
    if (state.captionFallback) return "en";
    return state.captionManual && supportedLocales.has(state.captionLocale) ? state.captionLocale : locale();
  }

  // Modified by: OpenAI-Codex_CaptionD15
  function activeCaptionTrack() {
    const track = ui.track;
    if (!state.selectedId || state.selectedRecord?.id !== state.selectedId || !ui.video || !track) return null;
    if (!track.hasAttribute("data-film-track") || !ui.video.contains(track) || !track.hasAttribute("src") || !track.src) return null;
    const source = captionUrl(state.selectedRecord, track.srclang);
    return source?.href === track.src ? track : null;
  }

  function rememberCaptionMode() {
    const track = activeCaptionTrack();
    const mode = track?.track?.mode;
    if (!["disabled", "hidden", "showing"].includes(mode)) return;
    // A default track can briefly report disabled before its first successful load.
    if (mode === "disabled" && track.default && track.readyState !== 2) return;
    state.captionMode = mode;
  }

  function captionUrl(record, language = selectedCaptionLocale()) {
    if (!record || !allowedFilmIds.has(record.id) || !supportedLocales.has(language)) return null;
    if (language === "en") {
      if (["01-tour", "02-website", "04-tutorial"].includes(record.id) && record.vtt) {
        const versioned = new URL(record.vtt.href);
        versioned.searchParams.set("v", "film44-gain12");
        return versioned;
      }
      return record.vtt;
    }
    return new URL(`film-captions/${record.id}/${language}.vtt`, new URL("./", import.meta.url));
  }

  function syncCaptionLanguageControl() {
    if (!ui.captionLanguage) return;
    const language = selectedCaptionLocale();
    ui.captionLanguage.setAttribute("aria-label", copy("captionLanguage"));
    ui.captionLanguage.value = language;
  }

  function copy(key) {
    const current = state.messages[locale()];
    return current?.[key] ?? state.messages.en?.[key] ?? englishFallback[key] ?? key;
  }

  function interpolate(value, replacements = {}) {
    return String(value).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) =>
      Object.hasOwn(replacements, key) ? String(replacements[key]) : match
    );
  }

  function formatTime(value) {
    const seconds = Math.max(0, Math.floor(Number(value) || 0));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const remainder = seconds % 60;
    return hours
      ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`
      : `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
  }

  function applyCopy() {
    const focusedChapter = document.activeElement?.dataset?.filmChapter;
    page.querySelectorAll("[data-film-copy]").forEach((element) => {
      element.textContent = copy(element.dataset.filmCopy);
    });
    const filmJumpLabel = hero.querySelector('[data-film-jump] [data-film-copy="sectionTitle"]');
    if (filmJumpLabel) filmJumpLabel.textContent = copy("sectionTitle");
    ui.cards.forEach((button) => {
      const suffix = button.dataset.filmSelect.slice(0, 2);
      button.setAttribute("aria-label", interpolate(copy("watchFilm"), { title: copy(`title${suffix}`) }));
    });
    if (ui.playerTitle) {
      ui.playerTitle.textContent = state.selectedId
        ? copy(`title${state.selectedId.slice(0, 2)}`)
        : copy("playerLabel");
    }
    if (ui.video) {
      ui.video.setAttribute("aria-label", state.selectedId
        ? copy(`title${state.selectedId.slice(0, 2)}`)
        : copy("playerLabel"));
    }
    if (ui.close) ui.close.setAttribute("aria-label", copy("closePlayer"));
    if (ui.rate) ui.rate.setAttribute("aria-label", copy("speedLabel"));
    syncCaptionLanguageControl();
    if (heroToggle) updateHeroToggle();
    renderChapters();
    if (focusedChapter !== undefined) {
      const chapter = [...(ui.chapters?.querySelectorAll("[data-film-chapter]") || [])]
        .find((button) => button.dataset.filmChapter === focusedChapter);
      chapter?.focus({ preventScroll: true });
      keepFocusedChapterVisible(chapter);
    }
  }

  function keepFocusedChapterVisible(chapter = document.activeElement) {
    if (!chapter || !ui.chapters?.contains(chapter) || ui.chapterArea?.hidden) return;
    chapter.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
  }

  function safeAsset(value, baseUrl) {
    if (typeof value !== "string" || !value || value !== value.trim()) return null;
    if (/^(?:[a-z][a-z\d+.-]*:|\/|\\)/i.test(value) || /[?#\\\u0000-\u001f]/.test(value)) return null;
    for (const segment of value.split("/")) {
      let decoded;
      try { decoded = decodeURIComponent(segment); } catch { return null; }
      if (decoded === "." || decoded === ".." || /[\\/\u0000-\u001f]/.test(decoded)) return null;
    }
    try {
      const url = new URL(value, baseUrl);
      if (url.origin !== location.origin || url.username || url.password || url.search || url.hash) return null;
      if (!url.pathname.startsWith(siteRoot.pathname)) return null;
      return url;
    } catch {
      return null;
    }
  }

  function normalizeVideo(record) {
    if (!record || typeof record !== "object") return null;
    if (![...allowedFilmIds, "05-hero"].includes(record.id)) return null;
    const duration = Number(record.duration);
    if (!Number.isFinite(duration) || duration <= 0) return null;
    const src = safeAsset(record.src, manifestUrl);
    const poster = safeAsset(record.poster, manifestUrl);
    const vtt = record.vtt == null ? null : safeAsset(record.vtt, manifestUrl);
    const chapters = record.chapters == null ? null : safeAsset(record.chapters, manifestUrl);
    const webm = record.webm == null ? null : safeAsset(record.webm, manifestUrl);
    if (!poster || (record.id === "05-hero" ? (!webm && !src) : (!src || !vtt))) return null;
    if (src && allowedFilmIds.has(record.id)) src.searchParams.set("v", "film44-gain12");
    return { id: record.id, duration, src, poster, vtt, chapters, webm };
  }

  async function readJson(url, timeoutMs, parentSignal = null, cacheMode = "force-cache") {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);
    const abortParent = () => controller.abort();
    if (parentSignal) {
      if (parentSignal.aborted) controller.abort();
      else parentSignal.addEventListener("abort", abortParent, { once: true });
    }
    try {
      const response = await fetch(url, {
        credentials: "omit",
        mode: "same-origin",
        redirect: "error",
        cache: cacheMode,
        signal: controller.signal
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally {
      window.clearTimeout(timeoutId);
      parentSignal?.removeEventListener("abort", abortParent);
    }
  }

  function setStatus(message, retryVisible = false, kind = "") {
    state.statusKind = message ? kind : "";
    if (ui.status) ui.status.textContent = message || "";
    if (ui.retry) {
      const retryLabel = ui.retry.querySelector('[data-film-copy="retry"]');
      if (retryLabel) retryLabel.textContent = copy("retry");
      else ui.retry.textContent = copy("retry");
      ui.retry.hidden = !retryVisible;
    }
  }

  function renderCatalog() {
    if (!state.manifest) return;
    for (const id of allowedFilmIds) {
      const record = state.manifest.get(id);
      const poster = page.querySelector(`[data-film-poster="${id}"]`);
      const duration = page.querySelector(`[data-film-duration="${id}"]`);
      if (poster && record) {
        const posterUrl = record.poster.href;
        if (poster.dataset.filmPosterErrorBound !== "true") {
          poster.dataset.filmPosterErrorBound = "true";
          poster.addEventListener("error", () => {
            if (!poster.complete || poster.naturalWidth !== 0) return;
            poster.dataset.filmPosterFailedUrl = poster.src;
            poster.hidden = true;
          });
        }
        if (poster.src !== posterUrl) {
          delete poster.dataset.filmPosterFailedUrl;
          poster.src = posterUrl;
          poster.hidden = false;
        } else if (poster.complete && poster.naturalWidth === 0) {
          poster.dataset.filmPosterFailedUrl = posterUrl;
          poster.hidden = true;
        } else if (poster.dataset.filmPosterFailedUrl === posterUrl) {
          poster.hidden = true;
        } else if (poster.complete && poster.naturalWidth > 0) {
          poster.hidden = false;
        }
      }
      if (duration && record) {
        duration.textContent = interpolate(copy("duration"), { time: formatTime(record.duration) });
        duration.hidden = false;
      }
    }
  }

  function setHeroPoster(url) {
    if (!heroVideo || !url) return;
    heroVideo.poster = url.href;
  }

  function clearHeroSources() {
    if (!heroVideo) return;
    heroVideo.pause();
    heroVideo.querySelectorAll("source").forEach((source) => source.remove());
    heroVideo.removeAttribute("src");
    state.heroSourcesSet = false;
    heroVideo.load();
  }

  function setHeroSources() {
    if (!heroVideo || state.heroSourcesSet || !state.heroRecord) return;
    clearHeroSources();
    const sources = [];
    if (state.heroRecord.webm) sources.push({ url: state.heroRecord.webm, type: "video/webm" });
    if (state.heroRecord.src && state.heroRecord.src.href !== state.heroRecord.webm?.href) {
      sources.push({ url: state.heroRecord.src, type: "video/mp4" });
    }
    for (const item of sources) {
      const source = document.createElement("source");
      source.src = item.url.href;
      source.type = item.type;
      heroVideo.append(source);
    }
    state.heroSourcesSet = sources.length > 0;
    if (state.heroSourcesSet) heroVideo.load();
  }

  function heroMayPlay() {
    if (!heroVideo || !state.heroRecord || document.hidden || !state.heroVisible || state.selectedId) return false;
    if (state.heroUserChoice === false) return false;
    if (state.heroUserChoice === true) return true;
    return !motionPreference?.matches && !connection?.saveData;
  }

  function updateHeroToggle() {
    if (!heroToggle || !heroVideo) return;
    const playing = (!heroVideo.paused && !heroVideo.ended) || Boolean(state.heroStarting);
    const label = playing ? copy("heroPause") : copy("heroPlay");
    if (heroToggleText) heroToggleText.textContent = label;
    heroToggle.setAttribute("aria-label", label);
    heroToggle.setAttribute("aria-pressed", String(playing));
    heroToggle.setAttribute("aria-busy", String(Boolean(state.heroStarting)));
    heroToggle.hidden = !state.heroRecord;
  }

  async function startHero(manual = false) {
    if (!heroVideo || !state.heroRecord) return false;
    if (manual) state.heroUserChoice = true;
    if (!heroMayPlay()) { updateHeroToggle(); return false; }
    if (state.heroStarting) return state.heroStarting;
    const token = ++state.heroRequestToken;
    setHeroSources();
    state.heroStartingToken = token;
    state.heroStarting = (async () => {
      try {
        await heroVideo.play();
        if (token !== state.heroRequestToken && !heroMayPlay()) heroVideo.pause();
        updateHeroToggle();
        return token === state.heroRequestToken && heroMayPlay();
      } catch {
        updateHeroToggle();
        return false;
      } finally {
        if (state.heroStartingToken === token) {
          state.heroStarting = null;
          state.heroStartingToken = 0;
          updateHeroToggle();
        }
      }
    })();
    return state.heroStarting;
  }

  function updateHeroPlayback() {
    if (!heroVideo) return;
    if (heroMayPlay()) {
      if (heroVideo.paused && !state.heroStarting) void startHero(false);
    } else if (!heroVideo.paused) {
      state.heroRequestToken += 1;
      state.heroStarting = null;
      heroVideo.pause();
    } else if (state.heroStarting) {
      state.heroRequestToken += 1;
      state.heroStarting = null;
      heroVideo.pause();
    }
    updateHeroToggle();
  }

  // Modified by: OpenAI-Codex_SeekD16
  const shareTimeEpsilon = 0.05;

  function shareSecond(seconds) {
    const numeric = Number(seconds);
    return Math.floor((Number.isFinite(numeric) ? Math.max(0, numeric) : 0) + shareTimeEpsilon);
  }

  function writeShareUrl(id, seconds = 0, { setAnchor = false } = {}) {
    const url = new URL(location.href);
    const params = new URLSearchParams(url.search);
    if (id) {
      params.set("film", id);
      params.delete("tour");
      params.set("lang", locale());
      const pending = state.pendingSeek;
      const pendingSeconds = pending && pending.id === id && pending.token === state.selectionToken
        ? pending.seconds : seconds;
      const upperBound = state.selectedRecord?.duration ?? Math.max(0, Number(pendingSeconds) || 0);
      const boundedTime = Math.min(upperBound, Math.max(0, Number(pendingSeconds) || 0));
      const finalSecond = Number.isFinite(upperBound) ? Math.max(0, Math.floor(upperBound)) : shareSecond(boundedTime);
      params.set("t", String(Math.min(shareSecond(boundedTime), finalSecond)));
      if (setAnchor) url.hash = "films";
    } else {
      params.delete("film");
      params.delete("t");
      params.delete("tour");
      if (url.hash === "#films") url.hash = "";
    }
    url.search = params.toString();
    history.replaceState(history.state, "", url.href);
  }

  function hideChapters() {
    state.chapterController?.abort();
    state.chapterController = null;
    state.chapterFile = null;
    state.chapters = [];
    if (ui.chapters) ui.chapters.replaceChildren();
    if (ui.chapterArea) ui.chapterArea.hidden = true;
  }

  function renderChapters() {
    if (!ui.chapters || !ui.chapterArea) return;
    ui.chapters.replaceChildren();
    if (!state.selectedRecord?.chapters || !state.chapters.length) {
      ui.chapterArea.hidden = true;
      return;
    }
    const chapterBase = state.chapterFile ? new URL(".", state.chapterFile) : manifestUrl;
    for (const chapter of state.chapters) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "film-chapter";
      button.dataset.filmChapter = String(chapter.time);
      button.setAttribute("aria-label", interpolate(copy("chapterJump"), {
        title: chapter.title,
        time: formatTime(chapter.time)
      }));
      if (chapter.thumbnail) {
        const thumbnailUrl = safeAsset(chapter.thumbnail, chapterBase);
        if (thumbnailUrl) {
          const image = document.createElement("img");
          image.src = thumbnailUrl.href;
          image.alt = "";
          image.loading = "lazy";
          image.decoding = "async";
          button.append(image);
        }
      }
      const copyBlock = document.createElement("span");
      copyBlock.className = "film-chapter-copy";
      const title = document.createElement("strong");
      title.textContent = chapter.title;
      const time = document.createElement("time");
      time.textContent = formatTime(chapter.time);
      time.dateTime = `PT${chapter.time}S`;
      copyBlock.append(title, time);
      button.append(copyBlock);
      ui.chapters.append(button);
    }
    ui.chapterArea.hidden = !ui.chapters.childElementCount;
  }

  function sourceMatchesActive() {
    if (!ui.video || !state.selectedRecord || !state.currentSources.length) return false;
    const current = ui.video.currentSrc;
    return current
      ? state.currentSources.some((source) => source.src === current)
      : Boolean(ui.video.error && state.currentSources.every((source) => state.failedSources.has(source)));
  }

  function setPlaybackRate(rate) {
    const value = Number(rate);
    if (!Number.isFinite(value) || value < .5 || value > 2) return false;
    state.playbackRate = value;
    if (ui.rate) ui.rate.value = String(value);
    if (ui.video) {
      ui.video.defaultPlaybackRate = value;
      ui.video.playbackRate = value;
    }
    return true;
  }

  function syncPlaybackRateFromMedia() {
    if (!state.selectedId || !sourceMatchesActive()) return;
    const current = Number(ui.video.playbackRate);
    if (!Number.isFinite(current)) return;
    const option = Array.from(ui.rate?.options ?? []).find((item) => Math.abs(Number(item.value) - current) < .001);
    if (!option) return;
    const value = Number(option.value);
    state.playbackRate = value;
    if (ui.rate.value !== option.value) ui.rate.value = option.value;
    if (Math.abs(ui.video.defaultPlaybackRate - value) >= .001) ui.video.defaultPlaybackRate = value;
  }

  async function loadChapters(record, token) {
    hideChapters();
    if (!record.chapters) return;
    const controller = new AbortController();
    state.chapterController = controller;
    try {
      const raw = await readJson(record.chapters, 7000, controller.signal, "no-cache");
      if (token !== state.selectionToken || state.selectedId !== record.id || controller.signal.aborted) return;
      if (!Array.isArray(raw)) return;
      state.chapterFile = record.chapters;
      state.chapters = raw.filter((item) => item && typeof item.title === "string" && item.title.trim() &&
        Number.isFinite(Number(item.time)) && Number(item.time) >= 0 && Number(item.time) <= record.duration)
        .map((item) => ({ title: item.title.trim(), time: Number(item.time), thumbnail: item.thumbnail ?? null }));
      renderChapters();
    } catch {
      if (token === state.selectionToken && state.selectedId === record.id && !controller.signal.aborted) {
        setStatus(copy("manifestError"), true, "details");
      }
    } finally {
      if (state.chapterController === controller) state.chapterController = null;
    }
  }

  function downloadFilename(link, record, url, language = selectedCaptionLocale()) {
    if (link.dataset.filmDownload === "vtt" && allowedFilmIds.has(record?.id) &&
      supportedLocales.has(language) && language !== "en") {
      return `${record.id}.${language}.vtt`;
    }
    return decodeURIComponent(url.pathname.split("/").pop() || "");
  }

  function restoreDownloadLink(link) {
    const record = state.selectedRecord;
    if (!record || !link) return;
    const url = link.dataset.filmDownload === "vtt" ? captionUrl(record) : record.src;
    if (url) {
      link.href = url.href;
      link.download = downloadFilename(link, record, url);
    }
  }

  function setDownload(link, url, record = state.selectedRecord, language = selectedCaptionLocale()) {
    if (!link) return;
    if (!url) {
      link.hidden = true;
      link.removeAttribute("href");
      link.removeAttribute("download");
      return;
    }
    link.href = url.href;
    link.download = downloadFilename(link, record, url, language);
    link.hidden = false;
  }

  function setPendingSeek(seconds, token) {
    const numeric = Number(seconds);
    if (!Number.isFinite(numeric) || numeric < 0 || !state.selectedId || !state.selectedRecord || token !== state.selectionToken) return false;
    state.pendingSeek = {
      id: state.selectedId,
      seconds: Math.min(numeric, state.selectedRecord.duration),
      token,
      target: null,
      applied: false
    };
    if (ui.video?.readyState >= 1) applyPendingSeek(token);
    return true;
  }

  function finishPendingSeek(pending) {
    if (!pending || pending !== state.pendingSeek || pending.id !== state.selectedId ||
        pending.token !== state.selectionToken || !pending.applied || !ui.video || ui.video.seeking ||
        !sourceMatchesActive() || !Number.isFinite(ui.video.currentTime) || !Number.isFinite(pending.target)) return false;
    if (Math.abs(ui.video.currentTime - pending.target) > .2) return false;
    state.pendingSeek = null;
    state.lastSharedSecond = shareSecond(pending.seconds);
    writeShareUrl(pending.id, pending.seconds);
    return true;
  }

  function applyPendingSeek(token) {
    const pending = state.pendingSeek;
    if (!pending || pending.token !== token || pending.token !== state.selectionToken ||
        pending.id !== state.selectedId || !ui.video || ui.video.readyState < 1 ||
        ui.video.error || !sourceMatchesActive()) return false;
    if (pending.applied) return finishPendingSeek(pending);
    const mediaDuration = Number.isFinite(ui.video.duration) && ui.video.duration > 0
      ? ui.video.duration : state.selectedRecord?.duration;
    if (!Number.isFinite(mediaDuration) || mediaDuration <= 0) return false;
    pending.target = Math.min(pending.seconds, Math.max(0, mediaDuration - .05));
    pending.applied = true;
    try { ui.video.currentTime = pending.target; }
    catch {
      pending.applied = false;
      pending.target = null;
      return false;
    }
    return finishPendingSeek(pending);
  }

  function focusInView(element) {
    if (!element) return;
    const rect = element.getBoundingClientRect();
    const nav = document.querySelector(".nav");
    const navRect = nav?.getBoundingClientRect();
    const navPosition = nav ? window.getComputedStyle(nav).position : "";
    const navBottom = navRect && (navPosition === "fixed" || navPosition === "sticky") && navRect.top <= 0 && navRect.bottom > 0
      ? navRect.bottom : 0;
    const visibleTop = Math.min(window.innerHeight, Math.max(0, navBottom) + 16);
    const visibleBottom = Math.max(visibleTop, window.innerHeight - 16);
    const visibleHeight = visibleBottom - visibleTop;
    let scrollDelta = 0;
    if (rect.height > visibleHeight) scrollDelta = rect.bottom - visibleBottom;
    else if (rect.top < visibleTop) scrollDelta = rect.top - visibleTop;
    else if (rect.bottom > visibleBottom) scrollDelta = rect.bottom - visibleBottom;
    if (Math.abs(scrollDelta) >= 1) {
      window.scrollTo({ top: Math.max(0, window.scrollY + scrollDelta), behavior: "instant" });
    }
    element.focus({ preventScroll: true });
  }

  function focusPlayer() {
    if (!ui.player || ui.player.hidden || !ui.video || !state.selectedId) return;
    focusInView(ui.video);
  }

  function setPlayerSources(record, token) {
    ui.video.querySelectorAll("source").forEach((source) => source.remove());
    state.currentSources = [];
    state.failedSources = new Set();
    const sourceData = [];
    if (record.webm) sourceData.push({ url: record.webm, type: "video/webm" });
    if (record.src) sourceData.push({ url: record.src, type: "video/mp4" });
    for (const item of sourceData) {
      const source = document.createElement("source");
      source.src = item.url.href;
      source.type = item.type;
      source.addEventListener("error", () => {
        if (token !== state.selectionToken || !state.currentSources.includes(source)) return;
        state.failedSources.add(source);
        if (state.currentSources.length && state.currentSources.every((candidate) => state.failedSources.has(candidate))) {
          ui.video.pause();
          setStatus(copy("loadError"), true, "media");
        }
      });
      state.currentSources.push(source);
      ui.video.insertBefore(source, ui.track);
    }
  }

  function replaceTrack(record, token, language = selectedCaptionLocale(), { preserveCaptionError = false } = {}) {
    const selectedLanguage = supportedLocales.has(language) ? language : "en";
    const source = captionUrl(record, selectedLanguage);
    if (state.selectedId === record.id) rememberCaptionMode();
    const previousMode = ["disabled", "hidden", "showing"].includes(state.captionMode)
      ? state.captionMode
      : null;
    const track = document.createElement("track");
    track.dataset.filmTrack = "";
    track.kind = "subtitles";
    track.srclang = selectedLanguage;
    track.label = captionNames[selectedLanguage];
    track.default = previousMode !== "disabled";
    if (source) {
      track.src = source.href;
      track.addEventListener("error", () => {
        if (token !== state.selectionToken || ui.track !== track || !state.selectedId) return;
        if (selectedLanguage !== "en" && captionUrl(record, "en")) {
          state.captionFallback = true;
          replaceTrack(record, token, "en", { preserveCaptionError: true });
        }
        setStatus(copy("captionsError"), false, "captions");
      });
      track.addEventListener("load", () => {
        if (token === state.selectionToken && ui.track === track && state.statusKind === "captions" && !preserveCaptionError) {
          setStatus("", false);
        }
      });
    }
    ui.track.replaceWith(track);
    ui.track = track;
    if (previousMode && track.track) {
      try { track.track.mode = previousMode; } catch {}
    }
    if (ui.captionLanguage) ui.captionLanguage.value = selectedLanguage;
    setDownload(page.querySelector('[data-film-download="vtt"]'), source, record, selectedLanguage);
    if (state.statusKind === "captions" && !preserveCaptionError) setStatus("", false);
  }

  function tryPlaySelected(token) {
    if (token !== state.selectionToken || !state.selectedId) return;
    try {
      const operation = ui.video.play();
      if (operation && typeof operation.catch === "function") operation.catch(() => {
        if (token === state.selectionToken && state.selectedId) ui.video.focus({ preventScroll: true });
      });
    } catch {
      if (token === state.selectionToken && state.selectedId) ui.video.focus({ preventScroll: true });
    }
  }

  function reuseActiveFilm(id, { focus = true, focusIntentToken = null, cardActivation = false } = {}) {
    if (state.selectedId !== id || !state.selectedRecord || ui.player.hidden) return false;
    if (focus && (focusIntentToken === null || focusIntentToken === state.focusIntentToken) && document.visibilityState === "visible") focusPlayer();
    const hasUsableSource = state.currentSources.some((source) => !state.failedSources.has(source));
    if (cardActivation && (ui.video.paused || ui.video.ended) && !ui.video.error && state.statusKind !== "media" && hasUsableSource) tryPlaySelected(state.selectionToken);
    return true;
  }

  async function selectFilm(id, { seekSeconds = 0, updateUrl = true, focus = true, autoplay = false, intentToken = null, focusIntentToken = null, cardActivation = false, forceReload = false } = {}) {
    if (!allowedFilmIds.has(id)) return;
    if (intentToken !== null && intentToken !== state.intentToken) return;
    if (!forceReload && reuseActiveFilm(id, { focus, focusIntentToken, cardActivation })) return;

    const records = state.manifest || await loadManifest();
    if (intentToken !== null && intentToken !== state.intentToken) return;
    if (!forceReload && reuseActiveFilm(id, { focus, focusIntentToken, cardActivation })) return;
    const record = records?.get(id);
    if (!record) { setStatus(copy("manifestError"), true, "details"); return; }
    if (state.selectedId && state.selectedRecord) rememberCaptionMode();
    state.selectionToken += 1;
    const token = state.selectionToken;
    state.chapterController?.abort();
    state.selectedId = id;
    state.selectedRecord = record;
    state.captionFallback = false;
    state.pendingSeek = null;
    state.lastSharedSecond = Math.floor(Number(seekSeconds) || 0);
    ui.player.hidden = false;
    ui.cards.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.filmSelect === id)));
    ui.playerTitle.textContent = copy(`title${id.slice(0, 2)}`);
    ui.video.setAttribute("aria-label", copy(`title${id.slice(0, 2)}`));
    if (ui.languageNote) ui.languageNote.hidden = id === "03-trailer";
    ui.video.pause();
    setPlayerSources(record, token);
    replaceTrack(record, token);
    ui.video.poster = record.poster.href;
    ui.video.preload = "metadata";
    setPlaybackRate(state.playbackRate);
    setDownload(page.querySelector('[data-film-download="mp4"]'), record.src);
    setDownload(page.querySelector('[data-film-download="vtt"]'), captionUrl(record));
    if (ui.downloadArea) ui.downloadArea.hidden = !ui.downloads.some((link) => !link.hidden);
    setStatus("", false);
    hideChapters();
    ui.video.load();
    if (updateUrl) writeShareUrl(id, seekSeconds, { setAnchor: true });
    if (Number(seekSeconds) > 0) setPendingSeek(seekSeconds, token);
    void loadChapters(record, token);
    updateHeroPlayback();
    applyCopy();
    if (focus && (focusIntentToken === null || focusIntentToken === state.focusIntentToken) && document.visibilityState === "visible") focusPlayer();
    if (autoplay) tryPlaySelected(token);
  }

  function closePlayer({ restoreFocus = true, updateUrl = true } = {}) {
    state.intentToken += 1;
    if (!state.selectedId) return;
    const selectedId = state.selectedId;
    const token = ++state.selectionToken;
    rememberCaptionMode();
    state.selectedId = null;
    state.selectedRecord = null;
    state.captionFallback = false;
    state.pendingSeek = null;
    state.chapterController?.abort();
    state.chapterController = null;
    state.chapters = [];
    state.chapterFile = null;
    ui.video.pause();
    state.currentSources.forEach((source) => source.remove());
    state.currentSources = [];
    state.failedSources = new Set();
    ui.track.removeAttribute("src");
    ui.video.removeAttribute("poster");
    ui.video.load();
    ui.player.hidden = true;
    ui.cards.forEach((button) => button.setAttribute("aria-pressed", "false"));
    ui.chapterArea.hidden = true;
    ui.chapters.replaceChildren();
    setStatus("", false);
    if (updateUrl) writeShareUrl(null);
    updateHeroPlayback();
    if (restoreFocus) focusInView(ui.cards.find((button) => button.dataset.filmSelect === selectedId));
    return token;
  }

  async function loadManifest(force = false) {
    if (state.manifest && !force) return state.manifest;
    if (state.manifestPromise && !force) return state.manifestPromise;
    state.manifestController?.abort();
    const controller = new AbortController();
    state.manifestController = controller;
    const token = ++state.manifestToken;
    const request = (async () => {
      try {
        const raw = await readJson(manifestUrl, 8000, controller.signal, "no-cache");
        if (token !== state.manifestToken || controller.signal.aborted) return null;
        if (!raw || raw.version !== 1 || !Array.isArray(raw.videos)) throw new Error("Invalid manifest");
        const records = new Map();
        for (const item of raw.videos) {
          const normalized = normalizeVideo(item);
          if (normalized && !records.has(normalized.id)) records.set(normalized.id, normalized);
        }
        if (!records.size) throw new Error("No usable film records");
        state.manifest = records;
        renderCatalog();
        state.heroRecord = records.get("05-hero") || null;
        if (state.heroRecord) setHeroPoster(state.heroRecord.poster);
        updateHeroToggle();
        updateHeroPlayback();
        const params = new URLSearchParams(location.search);
        const deepLinkId = params.get("film");
        const deepLinkTime = params.get("t");
        if (!state.selectedId) {
          const restoreRetryFocus = ui.retry && document.activeElement === ui.retry && document.visibilityState === "visible";
          setStatus("", false);
          if (restoreRetryFocus) {
            const card = ui.cards.find((button) => button.dataset.filmSelect === deepLinkId);
            focusInView(card || ui.cards[0]);
          }
        }
        if (allowedFilmIds.has(deepLinkId)) {
          const value = deepLinkTime === null ? 0 : Number(deepLinkTime);
          await selectFilm(deepLinkId, {
            seekSeconds: Number.isFinite(value) && value >= 0 ? value : 0,
            updateUrl: false,
            focus: false
          });
        }
        return records;
      } catch {
        if (token === state.manifestToken && !controller.signal.aborted) setStatus(copy("manifestError"), true, "details");
        return null;
      } finally {
        if (token === state.manifestToken) {
          state.manifestController = null;
          state.manifestPromise = null;
        }
      }
    })();
    state.manifestPromise = request;
    return request;
  }

  async function loadMessages() {
    try {
      const raw = await readJson(stringsUrl, 5000);
      if (!raw || raw.version !== 1 || !raw.messages || typeof raw.messages !== "object") return;
      const normalized = { en: { ...englishFallback } };
      for (const [code, dictionary] of Object.entries(raw.messages)) {
        if (!dictionary || typeof dictionary !== "object" || Array.isArray(dictionary)) continue;
        normalized[code] = {
          ...englishFallback,
          ...Object.fromEntries(Object.entries(dictionary)
            .filter(([key, value]) => Object.hasOwn(englishFallback, key) && typeof value === "string"))
        };
      }
      state.messages = normalized;
      applyCopy();
      renderCatalog();
    } catch {
      applyCopy();
    }
  }

  function currentDeepLink() {
    const params = new URLSearchParams(location.search);
    const id = params.get("film");
    if (!allowedFilmIds.has(id)) {
      state.intentToken += 1;
      if (state.selectedId) closePlayer({ restoreFocus: false, updateUrl: false });
      return;
    }
    const intentToken = ++state.intentToken;
    const time = Number(params.get("t") || 0);
    if (state.selectedId === id && state.selectedRecord) {
      setPendingSeek(Number.isFinite(time) && time >= 0 ? time : 0, state.selectionToken);
      return;
    }
    void selectFilm(id, {
      seekSeconds: Number.isFinite(time) && time >= 0 ? time : 0,
      updateUrl: false,
      focus: false,
      intentToken
    });
  }

  function migrateLegacyTourUrl() {
    const url = new URL(location.href);
    const homePaths = [siteRoot.pathname, new URL("index.html", siteRoot).pathname];
    if (window.top !== window.self || !homePaths.includes(url.pathname) || url.hash && url.hash !== "#films") return;
    const params = new URLSearchParams(url.search);
    if (params.has("film")) return;
    const keys = [...params.keys()];
    if ((keys.length !== 2 && keys.length !== 3) || keys.some((key) => !["tour", "t", "lang"].includes(key))) return;
    const tours = params.getAll("tour"), times = params.getAll("t"), languages = params.getAll("lang");
    if (tours.length !== 1 || times.length !== 1 || languages.length > 1) return;
    const format = tours[0];
    const target = format === "full" ? "01-tour" : ["teaser", "trailer"].includes(format) ? "03-trailer" : null;
    const duration = { full: 348000, teaser: 29000, trailer: 84000 }[format];
    if (!target || !/^\d{1,9}$/.test(times[0]) || Number(times[0]) > duration) return;
    const language = languages[0];
    if (language !== undefined && !supportedLocales.has(language)) return;
    const next = new URL(url.href);
    next.search = "";
    next.searchParams.set("film", target);
    next.searchParams.set("t", "0");
    if (language !== undefined) next.searchParams.set("lang", language);
    next.hash = "films";
    history.replaceState(history.state, "", next.href);
  }

  ui.cards.forEach((button) => button.addEventListener("click", (event) => {
    const intentToken = ++state.intentToken;
    const focusIntentToken = ++state.focusIntentToken;
    void selectFilm(button.dataset.filmSelect, { autoplay: event.isTrusted, intentToken, focusIntentToken, cardActivation: event.isTrusted });
  }));
  ui.downloads.forEach((link) => {
    link.addEventListener("click", () => restoreDownloadLink(link));
    link.addEventListener("auxclick", () => restoreDownloadLink(link));
  });
  ui.close?.addEventListener("click", () => closePlayer());
  ui.retry?.addEventListener("click", () => {
    if (state.selectedId) {
      const id = state.selectedId;
      const pending = state.pendingSeek;
      const position = pending && pending.id === id && pending.token === state.selectionToken
        ? pending.seconds : Number.isFinite(ui.video.currentTime) ? ui.video.currentTime : 0;
      void selectFilm(id, { seekSeconds: position, updateUrl: false, focus: true, autoplay: true, forceReload: true });
    } else {
      void loadManifest(true);
    }
  });
  ui.rate?.addEventListener("change", () => {
    setPlaybackRate(ui.rate.value);
  });
  ui.captionLanguage?.addEventListener("change", () => {
    const language = ui.captionLanguage.value;
    if (!supportedLocales.has(language)) { syncCaptionLanguageControl(); return; }
    state.captionManual = true;
    state.captionLocale = language;
    state.captionFallback = false;
    syncCaptionLanguageControl();
    if (state.selectedRecord && state.selectedId) replaceTrack(state.selectedRecord, state.selectionToken, language);
  });
  ui.chapters?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-film-chapter]");
    if (!button || !state.selectedRecord || !ui.chapters.contains(button)) return;
    const seconds = Number(button.dataset.filmChapter);
    const token = state.selectionToken;
    const selectedId = state.selectedId;
    if (!Number.isFinite(seconds) || seconds < 0 || seconds > state.selectedRecord.duration) return;
    setPendingSeek(seconds, token);
    if (state.pendingSeek) applyPendingSeek(token);
    if (event.isTrusted && token === state.selectionToken && selectedId === state.selectedId && ui.chapters.contains(button)) focusPlayer();
  });
  if (ui.mute && ui.video) {
    const syncMuteButton = () => {
      const muted = ui.video.muted;
      ui.mute.setAttribute("aria-pressed", String(muted));
      ui.mute.classList.toggle("btn--primary", muted);
      ui.mute.classList.toggle("btn--secondary", !muted);
    };
    const toggleMute = () => {
      ui.video.muted = !ui.video.muted;
      syncMuteButton();
    };
    const onMuteKey = (event) => {
      if (!event.isTrusted || event.defaultPrevented || event.isComposing || event.key.toLowerCase() !== "m"
        || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || !state.selectedId
        || ui.player.hidden || document.activeElement !== event.currentTarget) return;
      // Suppress any browser-specific mute shortcut for this key.
      event.preventDefault();
      if (!event.repeat) toggleMute();
    };

    ui.mute.addEventListener("click", (event) => {
      if (event.isTrusted && state.selectedId && !ui.player.hidden) toggleMute();
    });
    ui.video.addEventListener("keydown", onMuteKey);
    ui.video.addEventListener("volumechange", syncMuteButton);
    syncMuteButton();
  }

  ui.video?.addEventListener("loadedmetadata", () => applyPendingSeek(state.selectionToken));
  ui.video?.addEventListener("seeked", () => {
    const pending = state.pendingSeek;
    if (pending) finishPendingSeek(pending);
  });
  ui.video?.addEventListener("ratechange", syncPlaybackRateFromMedia);
  ui.video?.addEventListener("canplay", () => {
    if (state.pendingSeek) applyPendingSeek(state.selectionToken);
    if (state.selectedId && sourceMatchesActive() && state.statusKind === "media") setStatus("", false);
  });
  ui.video?.addEventListener("error", () => {
    if (state.selectedId && ui.video.error && sourceMatchesActive()) {
      ui.video.pause();
      setStatus(copy("loadError"), true, "media");
    }
  });
  ui.video?.textTracks?.addEventListener("change", rememberCaptionMode);
  ui.video?.addEventListener("timeupdate", () => {
    if (!state.selectedId || !sourceMatchesActive() || !Number.isFinite(ui.video.currentTime)) return;
    const pending = state.pendingSeek;
    if (pending && pending.id === state.selectedId && pending.token === state.selectionToken) {
      if (pending.applied) finishPendingSeek(pending);
      else applyPendingSeek(state.selectionToken);
      return;
    }
    const second = shareSecond(ui.video.currentTime);
    if (second === state.lastSharedSecond) return;
    state.lastSharedSecond = second;
    writeShareUrl(state.selectedId, ui.video.currentTime);
  });
  window.addEventListener("popstate", currentDeepLink);
  window.addEventListener("resize", () => keepFocusedChapterVisible(), { passive: true });
  window.addEventListener("shadowplayer:localechange", () => {
    state.focusIntentToken += 1;
    applyCopy();
    renderCatalog();
    if (state.selectedRecord && !state.captionManual) {
      state.captionFallback = false;
      replaceTrack(state.selectedRecord, state.selectionToken, locale());
    }
    const statusKey = state.statusKind === "media" ? "loadError" : state.statusKind === "details" ? "manifestError" : state.statusKind === "captions" ? "captionsError" : "";
    if (statusKey) setStatus(copy(statusKey), Boolean(ui.retry && !ui.retry.hidden), state.statusKind);
    if (state.selectedRecord) ui.downloads.forEach(restoreDownloadLink);
    if (state.selectedId && Number.isFinite(ui.video.currentTime)) writeShareUrl(state.selectedId, ui.video.currentTime);
  });

  heroToggle?.addEventListener("click", () => {
    if (!state.heroStarting && (heroVideo.paused || heroVideo.ended)) void startHero(true);
    else {
      state.heroUserChoice = false;
      state.heroRequestToken += 1;
      state.heroStarting = null;
      heroVideo.pause();
      updateHeroToggle();
    }
  });
  heroVideo?.addEventListener("play", updateHeroToggle);
  heroVideo?.addEventListener("pause", updateHeroToggle);
  heroVideo?.addEventListener("ended", updateHeroToggle);
  hero.querySelector("[data-film-jump]")?.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || state.selectedId) return;
    event.preventDefault();
    const intentToken = ++state.intentToken;
    const focusIntentToken = ++state.focusIntentToken;
    void selectFilm("01-tour", { seekSeconds: 0, updateUrl: true, focus: true, autoplay: false, intentToken, focusIntentToken });
  });
  document.addEventListener("visibilitychange", updateHeroPlayback);
  motionPreference?.addEventListener?.("change", () => {
    if (motionPreference.matches && state.heroUserChoice === true) state.heroUserChoice = null;
    updateHeroPlayback();
  });
  connection?.addEventListener?.("change", () => {
    if (connection.saveData && state.heroUserChoice === true) state.heroUserChoice = null;
    updateHeroPlayback();
  });

  if (window.IntersectionObserver && heroVideo) {
    const heroObserver = new IntersectionObserver((entries) => {
      state.heroVisible = Boolean(entries[0]?.isIntersecting);
      updateHeroPlayback();
    }, { threshold: 0.05 });
    heroObserver.observe(hero);
  } else {
    const checkHeroVisibility = () => {
      const bounds = hero.getBoundingClientRect();
      state.heroVisible = bounds.bottom > 0 && bounds.top < window.innerHeight;
      updateHeroPlayback();
    };
    window.addEventListener("scroll", checkHeroVisibility, { passive: true });
    window.addEventListener("resize", checkHeroVisibility, { passive: true });
    checkHeroVisibility();
  }

  migrateLegacyTourUrl();
  applyCopy();
  void loadMessages();
  void loadManifest();
}

// OpenAI-Codex_Website03_UXFix04

// OpenAI-Codex_UXFix06_W03
// Modified by: OpenAI-Codex_Website01_Dev52
