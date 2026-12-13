(() => {
  "use strict";

  const headline = document.querySelector("#hero-h[data-i18n-key]");
  if (headline) {
    const sourceKey = headline.dataset.i18nKey;
    const updateHeadline = () => {
      headline.textContent = window.shadowPlayerI18n?.t(sourceKey) ?? sourceKey;
    };
    updateHeadline();
    window.addEventListener("shadowplayer:localechange", updateHeadline);
  }

  const wordmark = document.querySelector("[data-pointer-wordmark]");
  if (!wordmark) return;

  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!finePointer.matches || reducedMotion.matches) return;

  const radius = 116;
  function reset() {
    wordmark.style.setProperty("--wordmark-x", "0px");
    wordmark.style.setProperty("--wordmark-y", "0px");
    wordmark.style.setProperty("--wordmark-glow", "0px");
    wordmark.classList.remove("is-pointer-near");
  }

  function respondToPointer(event) {
    if (event.pointerType !== "mouse") return;
    const bounds = wordmark.getBoundingClientRect();
    const dx = event.clientX - (bounds.left + bounds.width / 2);
    const dy = event.clientY - (bounds.top + bounds.height / 2);
    const distance = Math.hypot(dx, dy);
    const proximity = Math.max(0, 1 - distance / radius);
    if (proximity === 0) {
      reset();
      return;
    }
    const direction = distance === 0 ? 0 : 1 / distance;
    wordmark.style.setProperty("--wordmark-x", (dx * direction * proximity * 1.8).toFixed(2) + "px");
    wordmark.style.setProperty("--wordmark-y", (dy * direction * proximity * 1.1).toFixed(2) + "px");
    wordmark.style.setProperty("--wordmark-glow", (proximity * 2.5).toFixed(2) + "px");
    wordmark.classList.add("is-pointer-near");
  }

  window.addEventListener("pointermove", respondToPointer, { passive: true });
  document.documentElement.addEventListener("pointerleave", reset);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) reset();
  });
  finePointer.addEventListener("change", (event) => {
    if (!event.matches) reset();
  });
  reducedMotion.addEventListener("change", (event) => {
    if (event.matches) reset();
  });
})();

// Modified by: OpenAI-Codex
