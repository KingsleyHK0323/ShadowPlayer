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
    return state;
  }

  return { profiles, createState, formatFallbackMessage, init };
});
