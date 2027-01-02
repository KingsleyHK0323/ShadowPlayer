/* OpenAI-Codex_Website01 */
(() => {
  "use strict";

  const links = Array.from(document.querySelectorAll("[data-preview-entry]"));
  if (!links.length) return;
  let locale = "en";

  // Preserve an explicit English selection as well as other website languages.
  function updateEntries(requested) {
    const catalog = window.shadowPlayerI18n?.locales || [];
    const supplied = window.SPPreviewCopy || {};
    locale = Object.prototype.hasOwnProperty.call(supplied, requested) ? requested : "en";
    if (catalog.length && !catalog.some(entry => entry.code === locale)) locale = "en";
    const copy = supplied[locale] || supplied.en;
    links.forEach(link => {
      const url = new URL(link.getAttribute("href"), document.baseURI);
      url.searchParams.set("lang", locale);
      link.setAttribute("href", url.href);
      if (!copy) return;
      const release = link.querySelector("[data-preview-release]");
      const design = link.querySelector("[data-preview-design]");
      if (release) release.textContent = copy.release;
      if (design) design.textContent = copy.design;
    });
  }

  const query = new URLSearchParams(location.search).get("lang");
  updateEntries(window.shadowPlayerI18n?.requestedLocale || query || document.documentElement.lang);
  window.addEventListener("shadowplayer:localechange", event => updateEntries(event.detail.requested));
  // The site's capture listener may remove the English query on navigation.
  ["click", "auxclick", "contextmenu"].forEach(type => {
    window.addEventListener(type, event => {
      const link = event.target instanceof Element && event.target.closest("[data-preview-entry]");
      if (link) updateEntries(window.shadowPlayerI18n?.requestedLocale || locale);
    });
  });
})();