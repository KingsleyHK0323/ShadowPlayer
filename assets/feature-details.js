/* Modified by: OpenAI-Codex */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.ShadowPlayerFeatureSim = api;
  if (root && root.document) api.init(root.document);
})(typeof globalThis === "undefined" ? null : globalThis, function () {
  const profiles = {
    "nav-observe": ["A view is selected.", "Its outline is visible.", "No screen was read."],
    "nav-teach": ["The canvas is represented.", "A prewritten trace is shown.", "No input was recorded."],
    "nav-imitate": ["Examples are represented.", "A decorative route is revealed.", "No model inference ran."],
    "nav-ai": ["Optional setup is displayed.", "Text stays the default; vision is opt-in.", "No request was sent."],
    "nav-data": ["The manifest entry is visible.", "Sample fields are represented.", "Raw screenshots remain excluded; no ZIP was written."],
    "keyboard-safety": ["Escape is represented as a stop action.", "The explicit Stop control is shown.", "Focus loss is represented; this page does not monitor other apps."],
    "mode-manual": ["Mode choices are displayed.", "Manual mode is selected and learned overlays stay hidden.", "No game input was sent."],
    "mode-teach": ["Teach mode is selected in the illustration.", "A preset trace is shown.", "No samples were captured."],
    "mode-imitate": ["Imitate mode is selected in the illustration.", "A cyan example route is visible.", "No model is running."],
    "mode-visual-rule": ["The separate baseline is selected.", "A blue-grey comparison path is shown.", "The baseline is not a trained model."],
    "scope-select": ["A candidate view is represented.", "Its one-shot bounds are outlined.", "No desktop capture occurred."],
    "record-demonstration": ["Only the page state changed.", "The prewritten trace is visible.", "No input sample or file was created."],
    "scope-boundaries": ["A base window is represented.", "An overlap falls inside the example region.", "The crop is outlined without capture."],
    "imitation-preview": ["The example route starts here.", "The marker follows a preset path.", "The path is illustrative, not model output."],
    "configure-ai": ["A provider-neutral setup is shown.", "Text is default and vision remains opt-in.", "The confirmation boundary stopped the demo; nothing was sent."],
    "export-learning-package": ["The manifest entry is shown.", "The sample entry is shown.", "No ZIP or download was created."],
    "load-learning-package": ["A manifest check is represented.", "A sample-structure check is represented.", "No file was opened or replaced."]
  };
  const visualCaptions = {
    "nav-observe": ["Choose a view", "BOUNDED REGION SELECTED", "ONE-SHOT PREVIEW · NO CAPTURE"],
    "nav-teach": ["PADDLE READY", "DEMONSTRATION PATH ILLUSTRATED", "TRACE ENDED · NO KEYS RECORDED"],
    "nav-imitate": ["EXAMPLE POSITION", "CANDIDATE ROUTE REVEALED", "ILLUSTRATIVE PREDICTION · NO MODEL"],
    "nav-ai": ["OPTIONAL AI SETUP", "TEXT DEFAULT · VISION OPT-IN", "CONFIRMATION SHOWN · NOT SENT"],
    "nav-data": ["PACKAGE CONTENTS", "OBSERVATIONS AND ACTIONS", "RAW SCREENSHOTS EXCLUDED"],
    "keyboard-safety": ["ESCAPE CAN STOP THE PREVIEW", "STOP CONTROL IS EXPLICIT", "FOCUS LOST · PREVIEW STOPPED"],
    "mode-manual": ["MODE CHOICES · OVERLAY VISIBLE", "MANUAL MODE · OVERLAY HIDDEN", "GAME INPUT DISABLED IN THIS DEMO"],
    "mode-teach": ["TEACH MODE SELECTED", "EXAMPLE TRACE VISIBLE", "EMPTY TRACE · NOTHING RECORDED"],
    "mode-imitate": ["IMITATION MODE SELECTED", "CYAN CANDIDATE PATH", "MODEL INACTIVE · DEMO ONLY"],
    "mode-visual-rule": ["BASELINE MODE SELECTED", "BLUE-GREY RULE PATH", "RULE BASELINE ≠ LEARNED PATH"],
    "scope-select": ["CANDIDATE VIEW", "SELECTION BOUNDS MOVED INTO VIEW", "NO DESKTOP FRAME READ"],
    "record-demonstration": ["PREVIEW STATE STARTED", "PREWRITTEN TRACE MOVED", "STOPPED · NO INPUT SAMPLE"],
    "scope-boundaries": ["WINDOW A VISIBLE", "OVERLAPPING WINDOW ADDED", "CROP OUTLINE · NO CAPTURE"],
    "imitation-preview": ["ROUTE START", "MARKER FOLLOWED THE ROUTE", "PATH IS NOT MODEL OUTPUT"],
    "configure-ai": ["PROVIDER-NEUTRAL SETUP", "VISION OPTED IN FOR THIS ILLUSTRATION", "CONFIRMATION BOUNDARY · NOT SENT"],
    "export-learning-package": ["SOURCE FILES LISTED", "ZIP CONTAINER ILLUSTRATED", "NO DOWNLOAD OR FILE CREATED"],
    "load-learning-package": ["ZIP CONTAINER SELECTED IN THE DEMO", "SAMPLE STRUCTURE VALIDATED", "STOPPED BEFORE FILE REPLACEMENT"]
  };
  const operationNotes = {
    "nav-observe": "Select a built-in sample view and allow it before starting the preview. Pause/Resume changes only this page's preview state; Stop and revoke clears the selection. This is not a desktop picker or an external game-learning session.",
    "nav-teach": "Open the Teach screen. Start enables the fixed sample-action buttons; each action adds a prewritten step, Stop ends the preview, and Clear empties it. No physical keys, game input, training sample, or model is captured.",
    "nav-imitate": "Open the Imitate screen. Play, Pause, Reset, Previous, Next, the range, and Compare control six fixed SVG frames; Previous and Next disable at the ends. No live model is queried.",
    "nav-ai": "AI assist is optional. Choose a provider label and Text/Vision sample mode, review the synthetic suggestion, then accept or reject a label. No credential, screenshot, prompt, request, or provider response is sent.",
    "nav-data": "Choose a built-in sample root, search names and paths, filter by root or file type, and sort. Tree edits and tabs are fictional objects held in this page's memory.",
    "keyboard-safety": "Input-source checkboxes only change the local illustration. Use the visible preview Pause or Stop control; Escape closes the open dialog or Settings disclosure. No device or other-app input is captured.",
    "mode-manual": "Monitor mode cards are guide links, not state switches. Start preview requires a selected and allowed built-in view; Pause/Resume changes preview state and Stop revokes the view. External game learning is disabled.",
    "mode-teach": "The Monitor Teach card opens this walkthrough only. The Teach screen's separate Start/Stop/Clear sequence is a fixed browser illustration, not input recording.",
    "mode-imitate": "The Monitor Imitate card is a guide link. The Imitate screen separately moves a marker through a fixed route; it does not run an imitation model.",
    "mode-visual-rule": "This walkthrough shows the separate visual-rule baseline. It is not a trained model or a Monitor mode switch.",
    "scope-select": "Choose a built-in sample view and change the drawn scope outline. The website cannot open a desktop picker, read a window, or capture a game.",
    "scope-boundaries": "The overlap and crop diagram explains an illustrative boundary only. No screen or game view is read, analyzed, or retained.",
    "record-demonstration": "Start enables fixed sample-action buttons; each adds a prewritten action. Stop ends the sequence and Clear empties it. Initially disabled Stop/actions become available only after Start. No input is captured or saved.",
    "imitation-preview": "Play advances six fixed marker positions; Pause stops playback; Reset returns to frame one; Previous/Next disable at the route ends; the range selects a frame; Compare toggles the second route.",
    "configure-ai": "Provider and Text/Vision controls select sample labels. Preview displays a synthetic suggestion; Accept/Reject changes only an in-memory example label. No provider, endpoint, API key, or player data is used.",
    "export-learning-package": "Export preview lists one Learning ZIP containing samples and the KNN model, plus the operation log as a separate JSON file. It creates no archive or download.",
    "load-learning-package": "Load uses a built-in sample ZIP fixture, validates it, and replaces only the current sample root after confirmation. Save/Discard/Cancel protects dirty tabs; no visitor file is opened."
  };
  const dataOperationNotes = [
    ["data-drag-drop", "Move", "Drag a fictional tree row onto a folder in the same sample root to move it. The visible Move dialog is the keyboard/touch alternative; external files are ignored."],
    ["data-batch", "Batch actions", "Select rows with checkboxes, then choose Move or Delete. Only checked rows are included, and batch actions stay within one sample game root."],
    ["data-statistics", "Workspace statistics", "The counts describe built-in sample text only. Model status stays Not trained; the page calculates no quality score or inference result."],
    ["data-integrity", "Verify sample data", "The integrity preview checks built-in JSON/JSONL parsing and manifest shape. It does not calculate a file checksum or inspect a visitor's computer."],
    ["data-diff", "Compare with saved sample", "Compare shows line changes between the open draft and saved in-memory text. It does not compare a disk version."],
    ["data-history", "Undo", "Undo and Redo replay text edits and completed workspace actions held in this page's memory. Reloading or leaving clears the history."],
    ["data-recycle", "Recycle bin", "Recycle bin lists soft-deleted examples. Use the Restore button on a specific row; no real file is deleted or recovered."],
    ["data-unsaved", "Leave this preview?", "When a link would leave with dirty tabs, Save applies drafts to sample memory, Discard leaves without them, and Keep editing cancels navigation."]
  ];

  const appReturnRoutes = ["index.html", "monitor.html", "teach.html", "imitate.html", "ai-assist.html", "learning-data.html"];
  const supportedLocales = new Set(["en", "zh-Hant", "zh-Hans", "ja", "ko", "fr", "de", "es", "pt-BR", "it", "ru", "pl", "tr", "ar", "hi", "id", "th", "vi"]);

  function safeReturnRoute(requested) {
    const match = String(requested || "").match(/^(index|monitor|teach|imitate|ai-assist|learning-data)\.html(?:#([a-z0-9][a-z0-9-]*))?$/i);
    if (!match) return null;
    return { file: `${match[1].toLowerCase()}.html`, hash: match[2] || "" };
  }

  function buildReturnHref(href, { baseURI, currentHref, from = "", locale = "en" } = {}) {
    let current;
    let existing;
    let appPrefix;
    try {
      current = new URL(currentHref);
      existing = new URL(href, baseURI);
      appPrefix = new URL("../app-ui/", baseURI);
    } catch {
      return null;
    }
    if (existing.origin !== current.origin) return null;
    const appRoot = appPrefix.pathname.replace(/\/$/, "");
    const allowedPaths = new Set(appReturnRoutes.map((file) => new URL(file, appPrefix).pathname));
    const isAppRoot = existing.pathname === appPrefix.pathname || existing.pathname === appRoot;
    if (!isAppRoot && !allowedPaths.has(existing.pathname)) return null;

    const route = safeReturnRoute(from);
    if (route) {
      existing.pathname = new URL(route.file, appPrefix).pathname;
      existing.hash = route.hash ? `#${route.hash}` : "";
    } else if (isAppRoot) {
      existing.pathname = new URL("index.html", appPrefix).pathname;
    }

    existing.searchParams.delete("lang");
    if (locale !== "en" && supportedLocales.has(locale)) existing.searchParams.set("lang", locale);
    return existing.href;
  }

  function localeCode() {
    const fromUrl = new URL(window.location.href).searchParams.get("lang");
    return window.shadowPlayerI18n?.requestedLocale || fromUrl || "en";
  }

  function updateReturnLinks(document) {
    const from = new URL(window.location.href).searchParams.get("from") || "";
    const locale = localeCode();
    document.querySelectorAll("a[data-app-return]").forEach((link) => {
      const href = buildReturnHref(link.getAttribute("href"), {
        baseURI: document.baseURI,
        currentHref: window.location.href,
        from,
        locale,
      });
      if (href) link.href = href;
    });
  }

  function renderControlDetails(document) {
    const main = document.querySelector("[data-feature-page]");
    const article = main?.querySelector(".explanation-card");
    const simulation = main?.querySelector("[data-feature-sim]");
    const kind = simulation?.dataset.simKind || main?.dataset.featurePage;
    if (!article || !kind || !operationNotes[kind]) return;
    const panel = article.querySelector("[data-guide-control-details]");
    const heading = panel?.querySelector("#control-details");
    if (!panel || !heading) return;
    panel.setAttribute("aria-labelledby", heading.id);
    heading.tabIndex = -1;
  }

  function focusRequestedAnchor(document) {
    let requested = window.location.hash.slice(1);
    try { requested = decodeURIComponent(requested); } catch { requested = ""; }
    if (!requested) return;
    const target = document.getElementById(requested);
    if (!target) return;
    target.tabIndex = -1;
    window.requestAnimationFrame(() => {
      target.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      target.focus({ preventScroll: true });
    });
  }

  function formatFallbackMessage(template, params = {}) {
    return String(template).replace(/\{([^{}]+)\}/g, (placeholder, name) =>
      Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : placeholder);
  }

  function t(key, params = {}) {
    const translated = window.shadowPlayerI18n?.t(key, params);
    if (typeof translated === "string" && translated !== key) return translated;
    return formatFallbackMessage(key, params);
  }

  function createState(kind, count = 3) {
    if (!Object.prototype.hasOwnProperty.call(profiles, kind)) throw new Error(`Unknown feature simulation: ${kind}`);
    if (!Number.isInteger(count) || count < 1) throw new RangeError("Simulation step count must be a positive integer.");
    let index = 0;
    return {
      get index() { return index; },
      get count() { return count; },
      next() { index = Math.min(count - 1, index + 1); return index; },
      previous() { index = Math.max(0, index - 1); return index; },
      reset() { index = 0; return index; },
      message() { return profiles[kind][Math.min(index, profiles[kind].length - 1)]; }
    };
  }

  function init(document) {
    const simulation = document.querySelector("[data-feature-sim]");
    if (!simulation) return null;
    updateReturnLinks(document);
    renderControlDetails(document);
    const kind = simulation.dataset.simKind;
    if (!Object.prototype.hasOwnProperty.call(profiles, kind)) return null;
    const stageItems = Array.from(simulation.querySelectorAll("[data-sim-step]"));
    const nodes = Array.from(simulation.querySelectorAll("[data-sim-node]"));
    const scene = simulation.querySelector("[data-sim-scene]");
    const visual = simulation.querySelector("[data-sim-visual]");
    const status = simulation.querySelector("[data-sim-status]");
    const previousButton = simulation.querySelector("[data-sim-previous]");
    const nextButton = simulation.querySelector("[data-sim-next]");
    const replayButton = simulation.querySelector("[data-sim-replay]");
    const resetButton = simulation.querySelector("[data-sim-reset]");
    if (!stageItems.length || stageItems.length !== nodes.length || !scene || !status || !previousButton || !nextButton || !replayButton || !resetButton) return null;

    const state = createState(kind, stageItems.length);
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let replayTimer = 0;

    function stopReplay() {
      if (replayTimer) window.clearTimeout(replayTimer);
      replayTimer = 0;
    }

    function setVisible(selector, visible) {
      const element = visual?.querySelector(selector);
      if (element) element.classList.toggle("is-visible", visible);
      return element;
    }

    function updateVisual(index) {
      if (!visual) return;
      visual.dataset.step = String(index);
      const caption = visual.querySelector("[data-sim-caption]");
      if (caption) caption.textContent = t(visualCaptions[kind][index]);
      const artStatus = visual.querySelector("[data-art-status]");
      if (artStatus) artStatus.textContent = t(visualCaptions[kind][index]);

      switch (visual.dataset.sceneKind) {
        case "scope":
          setVisible("[data-art-options]", index === 0);
          setVisible("[data-art-scope]", index >= 1);
          setVisible("[data-art-content]", index >= 2);
          break;
        case "teach": {
          const ball = visual.querySelector("[data-art-ball]");
          const paddle = visual.querySelector("[data-art-paddle]");
          const positions = [{ x: 80, y: 132, paddle: 62 }, { x: 238, y: 104, paddle: 205 }, { x: 390, y: 128, paddle: 354 }];
          if (ball) { ball.setAttribute("cx", positions[index].x); ball.setAttribute("cy", positions[index].y); }
          if (paddle) paddle.setAttribute("x", positions[index].paddle);
          setVisible("[data-art-trace]", index >= 1);
          break;
        }
        case "path": {
          const marker = visual.querySelector("[data-art-marker]");
          const positions = [{ x: 86, y: 133 }, { x: 230, y: 106 }, { x: 368, y: 77 }];
          if (marker) { marker.setAttribute("cx", positions[index].x); marker.setAttribute("cy", positions[index].y); }
          setVisible("[data-art-route]", index >= 1);
          break;
        }
        case "ai": {
          const textCard = visual.querySelector("[data-art-text-card]");
          const visionCard = visual.querySelector("[data-art-vision-card]");
          const textCheck = visual.querySelector("[data-art-text-check]");
          const visionCheck = visual.querySelector("[data-art-vision-check]");
          const visionSelected = kind === "configure-ai" && index >= 1;
          textCard?.classList.toggle("is-selected", !visionSelected);
          visionCard?.classList.toggle("is-selected", visionSelected);
          textCheck?.classList.toggle("is-visible", !visionSelected);
          visionCheck?.classList.toggle("is-visible", visionSelected);
          visionCheck?.classList.toggle("is-hidden", visionSelected);
          setVisible("[data-art-confirm]", index >= 2);
          break;
        }
        case "package": {
          const files = visual.querySelector("[data-art-files]");
          const zip = visual.querySelector("[data-art-zip]");
          const validation = visual.querySelector("[data-art-validation]");
          const arrow = visual.querySelector("[data-art-arrow]");
          const packageStatus = visual.querySelector("[data-art-status]");
          const fileCards = Array.from(visual.querySelectorAll("[data-art-file]"));
          if (kind === "nav-data") {
            files?.classList.add("is-visible");
            zip?.classList.remove("is-visible");
            validation?.classList.remove("is-visible");
            arrow?.classList.remove("is-visible");
            fileCards.forEach((card, cardIndex) => card.classList.toggle("is-current", cardIndex === Math.min(index, 1)));
            if (packageStatus) packageStatus.textContent = index === 2
              ? `${t("RAW SCREENSHOTS EXCLUDED")} · ${t("No ZIP or download was created.")}`
              : t("PACKAGE CONTENTS · NO FILE OPERATION");
          } else if (kind === "export-learning-package") {
            files?.classList.add("is-visible");
            zip?.classList.toggle("is-visible", index >= 1);
            validation?.classList.remove("is-visible");
            arrow?.classList.toggle("is-visible", index >= 1);
            fileCards.forEach((card) => card.classList.remove("is-current"));
            if (packageStatus) packageStatus.textContent = index === 2
              ? t("NO DOWNLOAD OR FILE CREATED")
              : `${t("PORTABLE LEARNING DATA")} · ${t("INTERACTIVE EXAMPLE · LOCAL ONLY")}`;
          } else {
            files?.classList.toggle("is-visible", index >= 1);
            zip?.classList.toggle("is-visible", index === 0);
            validation?.classList.toggle("is-visible", index >= 1);
            arrow?.classList.remove("is-visible");
            fileCards.forEach((card) => card.classList.toggle("is-current", index === 1));
            if (packageStatus) packageStatus.textContent = t(index === 2 ? "STOPPED BEFORE FILE REPLACEMENT" : "VALIDATE BEFORE REPLACE");
            const validationLabel = visual.querySelector("[data-art-validation] .art-muted");
            if (validationLabel) validationLabel.textContent = t(index === 2 ? "STOPPED BEFORE FILE REPLACEMENT" : "VALIDATE BEFORE REPLACE");
          }
          break;
        }
        case "safety": {
          const cards = ["[data-art-key-card]", "[data-art-stop-card]", "[data-art-focus-card]"];
          cards.forEach((selector, cardIndex) => visual.querySelector(selector)?.classList.toggle("is-current", cardIndex === index));
          const banner = visual.querySelector("[data-art-stopped]");
          banner?.classList.toggle("is-visible", index >= 1);
          break;
        }
        case "manual": {
          visual.querySelectorAll("[data-art-mode]").forEach((mode) => mode.classList.toggle("is-current", index >= 1 && mode.dataset.artMode === "manual"));
          setVisible("[data-art-overlay]", index === 0);
          visual.querySelector("[data-art-input]")?.classList.toggle("is-blocked", index >= 2);
          break;
        }
        case "rule":
          setVisible("[data-art-rule]", index >= 1);
          setVisible("[data-art-learned]", index >= 2);
          break;
        case "boundary":
          setVisible("[data-art-overlap]", index >= 1);
          setVisible("[data-art-mask]", index >= 2);
          setVisible("[data-art-crop]", index >= 2);
          visual.querySelectorAll(".art-handle").forEach((handle) => handle.classList.toggle("is-visible", index >= 2));
          break;
      }
    }

    function render() {
      renderControlDetails(document);
      updateReturnLinks(document);
      const index = state.index;
      simulation.dataset.step = String(index);
      scene.dataset.step = String(index);
      scene.style.setProperty("--sim-progress", `${state.count < 2 ? 100 : (index / (state.count - 1)) * 100}%`);
      updateVisual(index);
      stageItems.forEach((item, itemIndex) => {
        item.classList.toggle("is-current", itemIndex === index);
        item.classList.toggle("is-complete", itemIndex < index);
        if (itemIndex === index) item.setAttribute("aria-current", "step");
        else item.removeAttribute("aria-current");
      });
      nodes.forEach((node, nodeIndex) => {
        node.classList.toggle("is-current", nodeIndex === index);
        node.classList.toggle("is-complete", nodeIndex < index);
      });
      const currentLabel = stageItems[index].querySelector("strong")?.textContent.trim() || t("Stage {number}", { number: index + 1 });
      status.textContent = t("Step {step} of {count}: {label}. {message}", {
        step: index + 1,
        count: state.count,
        label: currentLabel,
        message: t(state.message()),
      });
      previousButton.disabled = index === 0;
      nextButton.disabled = index >= state.count - 1;
    }

    previousButton.addEventListener("click", () => { stopReplay(); state.previous(); render(); });
    nextButton.addEventListener("click", () => { stopReplay(); state.next(); render(); });
    resetButton.addEventListener("click", () => { stopReplay(); state.reset(); render(); });
    replayButton.addEventListener("click", () => {
      stopReplay();
      state.reset();
      render();
      if (reduceMotion.matches) {
        while (state.index < state.count - 1) state.next();
        render();
        return;
      }
      const advance = () => {
        if (state.index >= state.count - 1) { replayTimer = 0; return; }
        state.next();
        render();
        replayTimer = window.setTimeout(advance, 620);
      };
      replayTimer = window.setTimeout(advance, 620);
    });
    simulation.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.target.closest("button, a, input, select, textarea")) return;
      if (event.key === "ArrowRight") { event.preventDefault(); stopReplay(); state.next(); render(); }
      else if (event.key === "ArrowLeft") { event.preventDefault(); stopReplay(); state.previous(); render(); }
      else if (event.key === "Home") { event.preventDefault(); stopReplay(); state.reset(); render(); }
      else if (event.key === " " || event.code === "Space") { event.preventDefault(); replayButton.click(); }
    });
    window.addEventListener("shadowplayer:localechange", render);
    render();
    focusRequestedAnchor(document);
    return state;
  }

  return { profiles, operationNotes, dataOperationNotes, appReturnRoutes, supportedLocales, buildReturnHref, createState, formatFallbackMessage, init };
});
