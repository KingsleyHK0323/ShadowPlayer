/* Local-only interactions for the illustrative feature screens.
 * No screen, device, game, model provider, API key, or file is accessed.
 * Signature: OpenAI-Codex
 */
(() => {
  "use strict";

  function t(key, params) {
    return window.shadowPlayerI18n?.t(key, params) ?? key;
  }

  const screen = document.body.dataset.featureScreen;

  if (screen === "teach") {
    const start = document.querySelector("[data-teach-start]");
    const stop = document.querySelector("[data-teach-stop]");
    const clear = document.querySelector("[data-teach-clear]");
    const actionButtons = Array.from(document.querySelectorAll("[data-teach-action]"));
    const list = document.querySelector("[data-teach-list]");
    const status = document.querySelector("[data-teach-status]");
    const player = document.querySelector("[data-teach-player]");
    const signal = document.querySelector("[data-teach-signal]");
    let recording = false;
    let actions = [];
    let statusKey = "No sample actions yet.";
    let statusParams = {};

    function setStatus(key, params = {}) {
      statusKey = key;
      statusParams = params;
      if (status) status.textContent = t(key, params);
    }

    function renderActions() {
      if (!list) return;
      list.replaceChildren();
      if (!actions.length) {
        const empty = document.createElement("li");
        empty.className = "teach-empty";
        empty.textContent = t("No sample actions yet.");
        list.append(empty);
      } else {
        actions.forEach((key, index) => {
          const item = document.createElement("li");
          const number = document.createElement("span");
          const label = document.createElement("span");
          number.className = "teach-step-number";
          number.textContent = String(index + 1).padStart(2, "0");
          label.textContent = t(key);
          item.append(number, label);
          list.append(item);
        });
      }
      if (player) player.style.setProperty("--teach-x", `${Math.min(78, 18 + actions.length * 11)}%`);
      if (player) player.classList.toggle("is-jumping", actions.at(-1) === "Jump");
      if (signal) signal.classList.toggle("is-interacted", actions.at(-1) === "Interact");
    }

    function renderTeachState() {
      if (start) start.disabled = recording;
      if (stop) stop.disabled = !recording;
      actionButtons.forEach((button) => { button.disabled = !recording; });
      renderActions();
      const params = { ...statusParams };
      if (statusKey === "Sample action: {action}") params.action = t(params.action);
      if (status) status.textContent = t(statusKey, params);
    }

    start?.addEventListener("click", () => {
      recording = true;
      setStatus("Demonstration started. No physical game input is recorded.");
      renderTeachState();
    });
    stop?.addEventListener("click", () => {
      recording = false;
      setStatus("Demonstration stopped.");
      renderTeachState();
    });
    clear?.addEventListener("click", () => {
      actions = [];
      setStatus("Sample sequence cleared.");
      renderTeachState();
    });
    actionButtons.forEach((button) => button.addEventListener("click", () => {
      if (!recording) return;
      const key = button.dataset.teachAction;
      actions = [...actions, key].slice(-16);
      setStatus("Sample action: {action}", { action: key });
      renderTeachState();
    }));

    window.addEventListener("shadowplayer:localechange", renderTeachState);
    renderTeachState();
  }

  if (screen === "imitate") {
    const stage = document.querySelector("[data-imitate-stage]");
    const marker = document.querySelector("[data-imitate-marker]");
    const status = document.querySelector("[data-imitate-status]");
    const range = document.querySelector("[data-imitate-range]");
    const play = document.querySelector("[data-imitate-play]");
    const pause = document.querySelector("[data-imitate-pause]");
    const previous = document.querySelector("[data-imitate-previous]");
    const next = document.querySelector("[data-imitate-next]");
    const reset = document.querySelector("[data-imitate-reset]");
    const compare = document.querySelector("[data-imitate-compare]");
    const totalSteps = 6;
    let step = 0;
    let playing = false;
    let compareEnabled = true;
    let timer = 0;
    let statusKey = "Step {current} of {total}";
    let statusParams = { current: 1, total: totalSteps };

    function setStatus(key, params = {}) {
      statusKey = key;
      statusParams = params;
      if (status) status.textContent = t(key, params);
    }

    function stopTimer() {
      if (timer) window.clearInterval(timer);
      timer = 0;
      playing = false;
    }

    function renderImitation() {
      if (!stage) return;
      stage.dataset.step = String(step);
      stage.dataset.compare = String(compareEnabled);
      const markerPoints = [[72, 278], [160, 232], [242, 202], [336, 244], [416, 190], [646, 76]];
      if (marker) {
        marker.setAttribute("cx", String(markerPoints[step][0]));
        marker.setAttribute("cy", String(markerPoints[step][1]));
      }
      if (range) {
        range.value = String(step);
        range.setAttribute("aria-valuetext", t("Step {current} of {total}", { current: step + 1, total: totalSteps }));
      }
      if (play) play.disabled = playing;
      if (pause) pause.disabled = !playing;
      if (previous) previous.disabled = step === 0;
      if (next) next.disabled = step === totalSteps - 1;
      if (compare) compare.setAttribute("aria-pressed", String(compareEnabled));
      const params = { ...statusParams };
      if (statusKey === "Showing {path}.") params.path = t(params.path);
      if (status) status.textContent = t(statusKey, params);
    }

    function setStep(nextStep) {
      step = Math.max(0, Math.min(totalSteps - 1, nextStep));
      setStatus("Step {current} of {total}", { current: step + 1, total: totalSteps });
      renderImitation();
    }

    play?.addEventListener("click", () => {
      if (playing) return;
      if (step >= totalSteps - 1) step = 0;
      playing = true;
      setStatus("Replay started.");
      renderImitation();
      timer = window.setInterval(() => {
        if (step >= totalSteps - 1) {
          stopTimer();
          setStatus("Replay completed.");
          renderImitation();
          return;
        }
        step += 1;
        renderImitation();
      }, 760);
    });
    pause?.addEventListener("click", () => {
      stopTimer();
      setStatus("Replay paused.");
      renderImitation();
    });
    reset?.addEventListener("click", () => {
      stopTimer();
      step = 0;
      setStatus("Replay reset.");
      renderImitation();
    });
    previous?.addEventListener("click", () => { stopTimer(); setStep(step - 1); });
    next?.addEventListener("click", () => { stopTimer(); setStep(step + 1); });
    range?.addEventListener("input", () => { stopTimer(); setStep(Number(range.value)); });
    compare?.addEventListener("click", () => {
      compareEnabled = !compareEnabled;
      const path = compareEnabled ? "Player example" : "Illustrative imitation";
      setStatus("Showing {path}.", { path });
      renderImitation();
    });
    window.addEventListener("shadowplayer:localechange", renderImitation);
    renderImitation();
  }

  if (screen === "ai-assist") {
    const provider = document.querySelector("[data-ai-provider]");
    const preview = document.querySelector("[data-ai-preview]");
    const accept = document.querySelector("[data-ai-accept]");
    const reject = document.querySelector("[data-ai-reject]");
    const status = document.querySelector("[data-ai-status]");
    const output = document.querySelector("[data-ai-output]");
    let resultKey = "";
    let selectedProvider = "";
    let decisionKey = "";

    function renderAI() {
      const mode = document.querySelector('input[name="ai-mode"]:checked')?.value || "text";
      if (accept) accept.disabled = !resultKey;
      if (reject) reject.disabled = !resultKey;
      if (!resultKey) { bodyDataset(mode); return; }
      const result = t(resultKey).replace(/[.。]\s*$/, "");
      const message = decisionKey
        ? t(decisionKey)
        : t("Sample result from {provider}: {result}. No request was sent.", { provider: selectedProvider, result });
      if (output) output.textContent = `${result}.`;
      if (status) status.textContent = message;
      bodyDataset(mode);
    }

    function bodyDataset(mode) {
      document.body.dataset.aiMode = mode;
    }

    function invalidateAI() {
      if (resultKey) {
        resultKey = ""; selectedProvider = ""; decisionKey = "";
        if (output) output.textContent = t("Choose a provider and mode, then preview a synthetic sample analysis.");
        if (status) status.textContent = t("Choose a provider and mode, then preview a synthetic sample analysis.");
      }
      renderAI();
    }
    provider?.addEventListener("change", invalidateAI);
    document.querySelectorAll('input[name="ai-mode"]').forEach((input) => input.addEventListener("change", invalidateAI));
    preview?.addEventListener("click", () => {
      selectedProvider = provider?.value || "DeepSeek";
      decisionKey = "";
      resultKey = document.querySelector('input[name="ai-mode"]:checked')?.value === "vision"
        ? "Vision sample: a gold signal appears near the top edge."
        : "Text sample: a bright signal is approaching the play area.";
      renderAI();
    });
    accept?.addEventListener("click", () => {
      if (!resultKey) return;
      decisionKey = "Suggestion accepted as a synthetic training label.";
      renderAI();
    });
    reject?.addEventListener("click", () => {
      if (!resultKey) return;
      decisionKey = "Suggestion rejected; no label was kept.";
      renderAI();
    });
    window.addEventListener("shadowplayer:localechange", renderAI);
    bodyDataset("text");
  }

  if (screen === "learning-data") {
    const choices = Array.from(document.querySelectorAll("[data-data-export]"));
    const selection = document.querySelector("[data-data-selection]");
    const status = document.querySelector("[data-data-status]");
    const preview = document.querySelector("[data-data-preview]");
    const previewResult = document.querySelector("[data-data-preview-result]");
    const previewCount = document.querySelector("[data-data-preview-count]");
    const previewItems = document.querySelector("[data-data-preview-items]");
    const itemLabels = { learning: "Learning data", model: "Model snapshot", log: "Operation log" };
    let lastStatusKey = "Selected items: {count}";
    let previewVisible = false;

    function renderDataPreview() {
      if (!previewVisible || !previewItems) return;
      const selected = choices.filter((input) => input.checked);
      if (previewCount) previewCount.textContent = t("Selected items: {count}", { count: selected.length });
      previewItems.replaceChildren();
      selected.forEach((input) => {
        const item = document.createElement("li");
        item.textContent = t(itemLabels[input.value] || "Learning data");
        previewItems.append(item);
      });
    }

    function updateSelection() {
      const count = choices.filter((input) => input.checked).length;
      const message = t("Selected items: {count}", { count });
      if (selection) selection.textContent = message;
      if (status && lastStatusKey === "Selected items: {count}") status.textContent = message;
      renderDataPreview();
    }

    choices.forEach((input) => input.addEventListener("change", updateSelection));
    preview?.addEventListener("click", () => {
      previewVisible = true;
      if (previewResult) previewResult.hidden = false;
      renderDataPreview();
      lastStatusKey = "This is a visual demonstration only. No file is created by this button.";
      if (status) status.textContent = t(lastStatusKey);
    });
    window.addEventListener("shadowplayer:localechange", () => {
      updateSelection();
      if (lastStatusKey !== "Selected items: {count}" && status) status.textContent = t(lastStatusKey);
    });
    updateSelection();
  }
})();
