// Accessible disclosure navigation shared by the six app-preview screens.
// Signature: OpenAI-Codex
const mobileViewport = window.matchMedia("(max-width: 900px)");
const navigationPairs = [...document.querySelectorAll("[data-mobile-nav-toggle]")]
  .map((toggle) => ({ toggle, panel: document.getElementById(toggle.getAttribute("aria-controls")) }))
  .filter(({ panel }) => panel);

function setExpanded(toggle, panel, expanded) {
  toggle.setAttribute("aria-expanded", String(expanded));
  panel.hidden = !expanded;
}

function setViewportMode(isMobile) {
  for (const { toggle, panel } of navigationPairs) {
    toggle.hidden = !isMobile;
    if (isMobile) {
      if (panel.contains(document.activeElement)) toggle.focus({ preventScroll: true });
      setExpanded(toggle, panel, false);
    } else {
      toggle.setAttribute("aria-expanded", "false");
      panel.hidden = false;
    }
  }
}

for (const { toggle, panel } of navigationPairs) {
  toggle.addEventListener("click", () => {
    const expanded = toggle.getAttribute("aria-expanded") !== "true";
    setExpanded(toggle, panel, expanded);
    if (expanded) panel.querySelector("a[href]")?.focus({ preventScroll: true });
  });
}

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || dialogIsOpen()) return;
  const openSettings = document.querySelector(".app-settings[open], .home-settings[open], .feature-settings[open]");
  if (openSettings) {
    event.preventDefault();
    openSettings.open = false;
    openSettings.querySelector(":scope > summary")?.focus({ preventScroll: true });
    return;
  }
  const openNavigation = navigationPairs.find(({ toggle }) => toggle.getAttribute("aria-expanded") === "true");
  if (!openNavigation) return;
  event.preventDefault();
  setExpanded(openNavigation.toggle, openNavigation.panel, false);
  openNavigation.toggle.focus();
});

function dialogIsOpen() {
  return Boolean(document.querySelector("dialog[open]"));
}

setViewportMode(mobileViewport.matches);
mobileViewport.addEventListener?.("change", (event) => setViewportMode(event.matches));
if (!mobileViewport.addEventListener) mobileViewport.addListener((event) => setViewportMode(event.matches));
