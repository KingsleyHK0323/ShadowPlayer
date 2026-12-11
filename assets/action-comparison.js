(() => {
  "use strict";

  const t = (key, params = {}) => window.shadowPlayerI18n?.t(key, params) ?? key.replace(/\{([a-zA-Z][\w]*)\}/g, (_, name) => String(params[name] ?? `{${name}}`));

  const root = document.querySelector("[data-action-comparison]");
  if (!root) return;

  const scene = root.querySelector("[data-action-scene]");
  const pixelTransition = root.querySelector("[data-action-pixel-transition]");
  const choices = root.querySelector("[data-action-choices]");
  const choiceHelp = root.querySelector("[data-action-choice-help]");
  const fallback = root.querySelector("[data-action-fallback]");
  const actionName = root.querySelector("[data-action-name]");
  const actionKey = root.querySelector("[data-action-key]");
  const actionDirection = root.querySelector("[data-action-direction]");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const buttons = Array.from(root.querySelectorAll("[data-action-choice]"));
  if (!scene || !pixelTransition || !choices || !choiceHelp || !fallback || !actionName || !actionKey || !actionDirection || buttons.length === 0) return;

  const examples = {
    "move-left": { name: "Move left", key: "A / ←", direction: "Left" },
    "move-right": { name: "Move right", key: "D / →", direction: "Right" },
    jump: { name: "Jump", key: "Space", direction: "Upward" },
    interact: { name: "Interact", key: "E", direction: "Toward beacon" },
  };

  function playPixelTransition() {
    if (reducedMotion.matches) return;
    pixelTransition.classList.remove("is-active");
    void pixelTransition.offsetWidth;
    pixelTransition.classList.add("is-active");
  }

  function selectAction(button, moveFocus = false) {
    const action = examples[button.dataset.actionChoice];
    if (!action) return;
    const changed = scene.dataset.action !== button.dataset.actionChoice;
    scene.dataset.action = button.dataset.actionChoice;
    actionName.textContent = t(action.name);
    actionKey.textContent = action.key;
    actionDirection.textContent = t(action.direction);
    buttons.forEach((item) => {
      const selected = item === button;
      item.setAttribute("aria-pressed", String(selected));
      item.tabIndex = selected ? 0 : -1;
    });
    if (moveFocus) button.focus();
    if (changed) playPixelTransition();
  }

  buttons.forEach((button) => {
    button.addEventListener("click", () => selectAction(button));
  });
  choices.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const currentButton = event.target.closest("[data-action-choice]");
    if (!currentButton) return;
    event.preventDefault();
    const currentIndex = buttons.indexOf(currentButton);
    let nextIndex = currentIndex;
    if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + buttons.length) % buttons.length;
    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % buttons.length;
    if (event.key === "Home") nextIndex = 0;
    if (event.key === "End") nextIndex = buttons.length - 1;
    selectAction(buttons[nextIndex], true);
  });
  pixelTransition.addEventListener("animationend", () => pixelTransition.classList.remove("is-active"));
  pixelTransition.addEventListener("animationcancel", () => pixelTransition.classList.remove("is-active"));
  window.addEventListener("shadowplayer:localechange", () => {
    const selected = buttons.find((button) => button.getAttribute("aria-pressed") === "true");
    if (selected) selectAction(selected);
  });

  choices.hidden = false;
  choiceHelp.hidden = false;
  fallback.hidden = true;
})();

// Modified by: OpenAI-Codex
