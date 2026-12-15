/* Help mode routes explicit preview buttons to feature guides.
 * Navigation links and form controls keep their normal behavior.
 * Signature: OpenAI-Codex
 */
const toggle = document.querySelector("[data-help-mode]");
const status = document.querySelector("[data-help-status]");

if (toggle && status) {
  const t = (key) => window.shadowPlayerI18n?.t(key) ?? key;
  const screenFiles = {
    home: "index.html",
    monitor: "monitor.html",
    teach: "teach.html",
    imitate: "imitate.html",
    "ai-assist": "ai-assist.html",
    "learning-data": "learning-data.html",
  };
  const pageMain = document.querySelector("main[id]");
  const defaultReturnAnchor = pageMain?.id || "screen-main";
  const disabledHelpTargets = new WeakMap();
  let hasChanged = false;

  function syncDisabledHelpTargets() {
    const active = toggle.checked;
    document.querySelectorAll("button[data-help-guide]").forEach((button) => {
      const previous = disabledHelpTargets.get(button);
      if (active && button.disabled) {
        if (!previous) disabledHelpTargets.set(button, { ariaDisabled: button.getAttribute("aria-disabled") });
        button.disabled = false;
        button.removeAttribute("aria-disabled");
      } else if (!active && previous) {
        button.disabled = true;
        if (previous.ariaDisabled === null) button.removeAttribute("aria-disabled");
        else button.setAttribute("aria-disabled", previous.ariaDisabled);
        disabledHelpTargets.delete(button);
      }
    });
  }

  function renderState() {
    const active = toggle.checked;
    syncDisabledHelpTargets();
    document.body.classList.toggle("help-mode-active", active);
    status.textContent = t(active
      ? "Help mode is on. Select a highlighted control to open its feature guide."
      : hasChanged
        ? "Help mode is off."
        : "Turn on Help mode to highlight controls with guides.");
  }

  function guideUrl(target) {
    const slug = target?.getAttribute("data-help-guide");
    if (!slug || !/^[a-z0-9-]+$/.test(slug)) return null;
    const url = new URL(`../features/${slug}.html`, document.baseURI);
    const anchor = target.getAttribute("data-help-anchor");
    if (anchor && /^[a-z0-9-]+$/.test(anchor)) url.hash = anchor;

    const screen = document.body.dataset.featureScreen || "";
    const file = screenFiles[screen];
    if (file) {
      const returnAnchor = target.getAttribute("data-help-return")
        || target.closest("[id]")?.id
        || defaultReturnAnchor;
      const safeAnchor = /^[a-z0-9-]+$/.test(returnAnchor) ? `#${returnAnchor}` : "";
      url.searchParams.set("from", `${file}${safeAnchor}`);
    }

    const queryLocale = new URL(window.location.href).searchParams.get("lang");
    const locale = window.shadowPlayerI18n?.requestedLocale || queryLocale || "en";
    if (locale !== "en" && /^[a-zA-Z-]{2,8}$/.test(locale)) url.searchParams.set("lang", locale);
    return url;
  }

  function openGuide(target, event) {
    if (!toggle.checked || target.matches(":disabled, [aria-disabled='true']")) return false;
    const isDisclosure = target instanceof HTMLElement && target.tagName === "SUMMARY";
    if (!(target instanceof HTMLButtonElement) && !isDisclosure && target.getAttribute("role") !== "button") return false;
    const url = guideUrl(target);
    if (!url) return false;
    event.preventDefault();
    event.stopImmediatePropagation();
    const navigation = new CustomEvent("shadowplayer:beforenavigate", {
      cancelable: true,
      detail: { url: url.href },
    });
    if (window.dispatchEvent(navigation)) window.location.assign(url.href);
    return true;
  }

  toggle.addEventListener("change", () => {
    hasChanged = true;
    renderState();
  });
  window.addEventListener("shadowplayer:localechange", renderState);
  new MutationObserver(syncDisabledHelpTargets).observe(document.body, {
    attributes: true,
    attributeFilter: ["disabled"],
    childList: true,
    subtree: true,
  });
  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const target = event.target.closest("button[data-help-guide], summary[data-help-guide], [role='button'][data-help-guide]");
    if (target) openGuide(target, event);
  }, true);
  document.addEventListener("keydown", (event) => {
    if (!toggle.checked || !["Enter", " ", "Spacebar"].includes(event.key)) return;
    if (!(event.target instanceof Element)) return;
    const target = event.target.closest("button[data-help-guide], summary[data-help-guide], [role='button'][data-help-guide]");
    if (target) openGuide(target, event);
  }, true);

  renderState();
}
