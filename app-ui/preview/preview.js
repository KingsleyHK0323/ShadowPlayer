/* OpenAI-Codex_Website01 */
(() => {
  "use strict";

  const byId = id => document.getElementById(id);
  const codes = [
    ["en", "English"], ["zh-Hant", "繁體中文"], ["zh-Hans", "简体中文"],
    ["ja", "日本語"], ["ko", "한국어"], ["fr", "Français"], ["de", "Deutsch"],
    ["es", "Español"], ["pt-BR", "Português (Brasil)"], ["it", "Italiano"],
    ["ru", "Русский"], ["pl", "Polski"], ["tr", "Türkçe"], ["ar", "العربية"],
    ["hi", "हिन्दी"], ["id", "Bahasa Indonesia"], ["th", "ไทย"], ["vi", "Tiếng Việt"]
  ];
  const english = {
    title: "App Preview", intro: "Explore the released interface and the proposed design.",
    release: "Release Preview", design: "Design Preview",
    releaseInfo: "Selected parts of Snapshot 1.1.1 are illustrated. Other functions remain unverified.",
    designInfo: "V3.3 is a design review example. Planned functions are not released features.",
    reset: "Reset example", resetDone: "Example reset. Previous progress was cleared.",
    privacy: "Interactive examples only. No real files, devices, training or network access.",
    back: "Back to website", skip: "Skip to preview", language: "Language",
    loading: "Loading", frameTitle: "ShadowPlayer interactive preview",
    open: "Open", close: "Close", failure: "Preview could not be loaded.",
    retry: "Retry", theme: "Theme", light: "Light", dark: "Dark", system: "System"
  };
  // These labels describe the parent container only.
  const stateLabels = {
    en: ["Container states", "Normal", "Loading", "Empty", "Failure", "Recovered"],
    "zh-Hant": ["容器狀態", "正常", "載入中", "空白", "失敗", "已復原"],
    "zh-Hans": ["容器状态", "正常", "加载中", "空白", "失败", "已恢复"],
    ja: ["表示状態", "正常", "読み込み中", "空白", "失敗", "復旧済み"],
    ko: ["화면 상태", "정상", "불러오는 중", "비어 있음", "실패", "복구됨"],
    fr: ["États du conteneur", "Normal", "Chargement", "Vide", "Échec", "Rétabli"],
    de: ["Containerzustände", "Normal", "Laden", "Leer", "Fehler", "Wiederhergestellt"],
    es: ["Estados del contenedor", "Normal", "Cargando", "Vacío", "Error", "Recuperado"],
    "pt-BR": ["Estados do contêiner", "Normal", "Carregando", "Vazio", "Falha", "Recuperado"],
    it: ["Stati del contenitore", "Normale", "Caricamento", "Vuoto", "Errore", "Ripristinato"],
    ru: ["Состояния контейнера", "Норма", "Загрузка", "Пусто", "Ошибка", "Восстановлено"],
    pl: ["Stany kontenera", "Normalny", "Ładowanie", "Pusty", "Błąd", "Przywrócono"],
    tr: ["Kapsayıcı durumları", "Normal", "Yükleniyor", "Boş", "Hata", "Kurtarıldı"],
    ar: ["حالات العرض", "عادي", "جار التحميل", "فارغ", "فشل", "تم الاسترداد"],
    hi: ["कंटेनर की स्थितियाँ", "सामान्य", "लोड हो रहा है", "खाली", "विफल", "बहाल"],
    id: ["Status wadah", "Normal", "Memuat", "Kosong", "Gagal", "Pulih"],
    th: ["สถานะการแสดงผล", "ปกติ", "กำลังโหลด", "ว่าง", "ล้มเหลว", "กู้คืนแล้ว"],
    vi: ["Trạng thái khung", "Bình thường", "Đang tải", "Trống", "Thất bại", "Đã khôi phục"]
  };
  // The shell language does not change the language of either embedded version.
  const contentLanguageLabels = {
    en: "Preview content language", "zh-Hant": "內層預覽語言", "zh-Hans": "内层预览语言",
    ja: "プレビューの表示言語", ko: "미리보기 표시 언어", fr: "Langue du contenu",
    de: "Sprache der Vorschau", es: "Idioma del contenido", "pt-BR": "Idioma do conteúdo",
    it: "Lingua del contenuto", ru: "Язык содержимого", pl: "Język podglądu",
    tr: "Önizleme dili", ar: "لغة محتوى المعاينة", hi: "पूर्वावलोकन की भाषा",
    id: "Bahasa konten pratinjau", th: "ภาษาของเนื้อหาตัวอย่าง", vi: "Ngôn ngữ nội dung xem trước"
  };
  const paths = { release: "./release/index.html", design: "./design/index.html" };
  const modes = ["release", "design"];
  const tabs = modes.map(mode => byId("tab-" + mode));
  const host = byId("frame-host");
  const panel = byId("preview-panel");
  const placeholder = byId("placeholder");
  const notice = byId("notice");
  const language = byId("language");
  let mode = null;
  let lang = "en";
  let state = "normal";
  let pending = false;
  let failed = false;
  let recovering = false;
  let timeout = 0;
  let frame = null;

  function copy(key) {
    const entries = window.SPPreviewCopy;
    const localized = entries && entries[lang];
    return localized && typeof localized[key] === "string" ? localized[key] :
      entries && entries.en && typeof entries.en[key] === "string" ? entries.en[key] : english[key] || key;
  }

  function supportedLanguage(value) {
    const exact = codes.find(entry => entry[0].toLowerCase() === String(value || "").toLowerCase());
    if (exact) return exact[0];
    const lower = String(value || "").toLowerCase();
    if (lower.startsWith("zh")) return /hant|tw|hk|mo/.test(lower) ? "zh-Hant" : "zh-Hans";
    const base = lower.split("-")[0];
    return codes.some(entry => entry[0] === base) ? base : "en";
  }

  function renderCopy() {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.querySelectorAll("[data-copy]").forEach(element => {
      element.textContent = copy(element.dataset.copy);
    });
    byId("mode-info").textContent = copy(mode === "design" ? "designInfo" : "releaseInfo");
    byId("content-language").textContent = contentLanguageLabels[lang] + " · 繁體中文（香港）";
    if (frame) frame.title = copy("frameTitle") + " · " + (mode === "design" ? "V3.3" : "1.1.1");
    const labels = stateLabels[lang] || stateLabels.en;
    byId("states-label").textContent = labels[0];
    const buttons = byId("state-buttons");
    buttons.replaceChildren();
    ["normal", "loading", "empty", "error"].forEach((name, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = labels[index + 1];
      button.setAttribute("aria-pressed", String(state === name));
      button.addEventListener("click", () => {
        state = name;
        updateState();
        buttons.querySelectorAll("button").forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      });
      buttons.append(button);
    });
    updateState();
    const back = document.querySelector(".back");
    if (window.SP_PREVIEW_DOCS) {
      back.hidden = true;
    } else {
      back.href = "../../index.html?lang=" + encodeURIComponent(lang) + "#docs";
    }
  }

  function updateState() {
    const effective = state !== "normal" ? state : failed ? "error" : pending ? "loading" : "normal";
    const labels = stateLabels[lang] || stateLabels.en;
    host.classList.toggle("concealed", effective !== "normal");
    host.inert = effective !== "normal";
    host.setAttribute("aria-hidden", String(effective !== "normal"));
    placeholder.hidden = effective === "normal";
    byId("state-title").textContent = effective === "loading" ? copy("loading") :
      effective === "empty" ? labels[3] : copy("failure");
    byId("retry").hidden = effective === "loading";
  }

  function loadFrame(isRecovery = false) {
    window.clearTimeout(timeout);
    state = "normal";
    failed = false;
    pending = true;
    recovering = isRecovery;
    const next = document.createElement("iframe");
    next.setAttribute("sandbox", "allow-scripts");
    next.title = copy("frameTitle") + " · " + (mode === "design" ? "V3.3" : "1.1.1");
    // An iframe load event also fires for documents whose scripts failed.
    next.addEventListener("error", () => {
      if (frame !== next || !pending) return;
      window.clearTimeout(timeout);
      pending = false;
      failed = true;
      updateState();
    });
    const builtIn = window.SP_PREVIEW_DOCS;
    if (builtIn && typeof builtIn[mode] === "string") next.srcdoc = builtIn[mode];
    else next.src = paths[mode];
    frame = next;
    host.replaceChildren(next);
    timeout = window.setTimeout(() => {
      if (frame !== next || !pending) return;
      pending = false;
      failed = true;
      updateState();
    }, 15000);
    renderCopy();
  }

  function selectMode(nextMode) {
    if (!modes.includes(nextMode) || mode === nextMode) return;
    mode = nextMode;
    tabs.forEach((tab, index) => {
      const active = modes[index] === mode;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", "tab-" + mode);
    loadFrame();
  }

  function readHash() {
    selectMode(location.hash === "#design" ? "design" : "release");
  }

  function activate(index) {
    const hash = "#" + modes[index];
    if (location.hash !== hash) location.hash = hash;
    selectMode(modes[index]);
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activate(index));
    tab.addEventListener("keydown", event => {
      let target;
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") target = 1 - index;
      else if (event.key === "Home") target = 0;
      else if (event.key === "End") target = 1;
      else return;
      event.preventDefault();
      activate(target);
      tabs[target].focus();
    });
  });
  // Skipping to the panel must not change the version hash or reload the frame.
  document.querySelector(".skip").addEventListener("click", event => {
    event.preventDefault();
    panel.focus();
    panel.scrollIntoView();
  });
  byId("reset").addEventListener("click", () => {
    loadFrame();
    notice.textContent = copy("resetDone");
  });
  byId("retry").addEventListener("click", () => {
    if (failed || pending) {
      loadFrame(true);
      panel.focus();
      return;
    } else {
      state = "normal";
      renderCopy();
    }
    const labels = stateLabels[lang] || stateLabels.en;
    notice.textContent = labels[5];
    panel.focus();
  });
  // Sandboxed frames have an opaque origin. Accept only the current frame's
  // exact version-specific readiness signal while that frame is pending.
  window.addEventListener("message", event => {
    if (!pending || !frame || event.source !== frame.contentWindow || event.origin !== "null") return;
    const expected = mode === "design" ? "sp-preview:ready:design" : "sp-preview:ready:release";
    if (event.data !== expected) return;
    window.clearTimeout(timeout);
    pending = false;
    failed = false;
    updateState();
    if (recovering) {
      const labels = stateLabels[lang] || stateLabels.en;
      notice.textContent = labels[5];
      recovering = false;
    }
  });
  codes.forEach(([code, name]) => {
    const option = document.createElement("option");
    option.value = code;
    option.textContent = name;
    language.append(option);
  });
  const requested = new URLSearchParams(location.search).get("lang");
  lang = supportedLanguage(requested || navigator.language);
  language.value = lang;
  language.addEventListener("change", () => {
    lang = supportedLanguage(language.value);
    notice.textContent = "";
    try {
      const url = new URL(location.href);
      url.searchParams.set("lang", lang);
      history.replaceState(null, "", url.href);
    } catch (_) { /* The selection remains available in memory. */ }
    renderCopy();
  });
  byId("theme").addEventListener("change", event => {
    document.documentElement.dataset.theme = event.target.value;
  });
  window.addEventListener("hashchange", () => {
    notice.textContent = "";
    readHash();
  });
  readHash();
})();
