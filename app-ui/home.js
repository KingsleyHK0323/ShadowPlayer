/* Local interactions for the illustrative desktop-shell home screen.
 * This page does not inspect devices, check releases remotely, or access Windows app data.
 * Signature: OpenAI-Codex
 */
(() => {
  "use strict";

  const tabs = Array.from(document.querySelectorAll("[data-home-tab]"));
  const tabPanels = Array.from(document.querySelectorAll("[data-home-panel-content]"));
  const tabStatus = document.querySelector("[data-home-tab-status]");
  const panelRadios = Array.from(document.querySelectorAll('input[name="home-panel"]'));
  const rightPanel = document.querySelector("#home-right-panel");
  const rightTitle = document.querySelector("#home-right-title");
  const rightContents = Array.from(document.querySelectorAll("[data-home-right-content]"));
  const storageConsentKey = "shadowplayer-consent";
  const panelPreferenceKey = "shadowplayer-home-panel";
  let activeRightPanel = "quick";
  let lastTabAnnouncement = "";
  let announceRightPanel = false;

  function t(key, params) {
    return window.shadowPlayerI18n?.t(key, params) ?? key;
  }

  function hasPreferenceConsent() {
    try {
      const consent = JSON.parse(localStorage.getItem(storageConsentKey));
      const allowed = consent?.version === 1 && consent.preferences === true;
      if (!allowed) localStorage.removeItem(panelPreferenceKey);
      return allowed;
    } catch {
      return false;
    }
  }

  function readSavedRightPanel() {
    if (!hasPreferenceConsent()) return "quick";
    try {
      return localStorage.getItem(panelPreferenceKey) === "recent" ? "recent" : "quick";
    } catch {
      return "quick";
    }
  }

  function setHomeTab(name, focusTab = false) {
    const tab = tabs.find((item) => item.dataset.homeTab === name);
    if (!tab) return;
    tabs.forEach((item) => {
      const selected = item === tab;
      item.setAttribute("aria-selected", String(selected));
      item.tabIndex = selected ? 0 : -1;
    });
    tabPanels.forEach((panel) => { panel.hidden = panel.dataset.homePanelContent !== name; });
    if (focusTab) tab.focus();
  }

  function setRightPanel(name, announceChange = false) {
    activeRightPanel = name === "recent" ? "recent" : "quick";
    if (rightPanel) rightPanel.dataset.activePanel = activeRightPanel;
    rightContents.forEach((panel) => { panel.hidden = panel.dataset.homeRightContent !== activeRightPanel; });
    panelRadios.forEach((radio) => { radio.checked = radio.value === activeRightPanel; });
    if (rightTitle) rightTitle.textContent = t(activeRightPanel === "recent" ? "Recent learning projects" : "Quick links");
    if (announceChange) {
      announceRightPanel = true;
      announceRightPanelStatus();
    }
  }

  function announceRightPanelStatus() {
    if (!announceRightPanel || !tabStatus) return;
    const label = t(activeRightPanel === "recent" ? "Recent learning projects" : "Quick links");
    tabStatus.textContent = t("Showing {panel}.", { panel: label });
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => setHomeTab(tab.dataset.homeTab));
    tab.addEventListener("keydown", (event) => {
      const currentIndex = tabs.indexOf(tab);
      let nextIndex = currentIndex;
      const rtl = document.documentElement.dir === "rtl";
      if (event.key === "ArrowRight") nextIndex += rtl ? -1 : 1;
      else if (event.key === "ArrowLeft") nextIndex += rtl ? 1 : -1;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = tabs.length - 1;
      else return;
      event.preventDefault();
      nextIndex = (nextIndex + tabs.length) % tabs.length;
      setHomeTab(tabs[nextIndex].dataset.homeTab, true);
    });
  });

  panelRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      if (!radio.checked) return;
      setRightPanel(radio.value, true);
      if (hasPreferenceConsent()) {
        try { localStorage.setItem(panelPreferenceKey, activeRightPanel); } catch { /* Keep the choice in page memory. */ }
      }
    });
  });

  window.addEventListener("shadowplayer:localechange", () => {
    if (announceRightPanel) announceRightPanelStatus();
    setRightPanel(activeRightPanel, false);
  });

  window.addEventListener("storage", (event) => {
    if (event.key !== storageConsentKey && event.key !== panelPreferenceKey && event.key !== null) return;
    setRightPanel(readSavedRightPanel(), false);
  });
  window.addEventListener("shadowplayer:preferenceschange", () => {
    setRightPanel(readSavedRightPanel(), false);
  });

  setHomeTab("overview");
  setRightPanel(readSavedRightPanel());
})();
