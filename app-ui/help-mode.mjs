/* Help mode routes selected preview controls to their existing feature walkthroughs.
 * It remains off by default and never changes the normal preview interaction path.
 * Signature: OpenAI-Codex
 */
const toggle = document.querySelector("[data-help-mode]");
const status = document.querySelector("[data-help-status]");

if (toggle && status) {
  const t = (key) => window.shadowPlayerI18n?.t(key) ?? key;

  document.querySelectorAll("[data-feature]").forEach((link) => {
    if (!link.hasAttribute("data-help-guide")) link.dataset.helpGuide = link.dataset.feature;
  });

  let hasChanged = false;
  function renderState() {
    const active = toggle.checked;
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
    const locale = window.shadowPlayerI18n?.requestedLocale
      || new URL(window.location.href).searchParams.get("lang")
      || "en";
    if (locale !== "en") url.searchParams.set("lang", locale);
    return url;
  }

  function openGuide(target, event) {
    if (!toggle.checked || target.matches(":disabled")) return false;
    const url = guideUrl(target);
    if (!url) return false;
    event.preventDefault();
    event.stopImmediatePropagation();
    window.location.assign(url.href);
    return true;
  }

  toggle.addEventListener("change", () => {
    hasChanged = true;
    renderState();
  });
  window.addEventListener("shadowplayer:localechange", renderState);
  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const target = event.target.closest("[data-help-guide]");
    if (target) openGuide(target, event);
  }, true);
  document.addEventListener("keydown", (event) => {
    if (!toggle.checked || !["Enter", " ", "Spacebar"].includes(event.key)) return;
    if (!(event.target instanceof Element)) return;
    const target = event.target.closest("[data-help-guide]");
    if (target) openGuide(target, event);
  }, true);

  renderState();
}
