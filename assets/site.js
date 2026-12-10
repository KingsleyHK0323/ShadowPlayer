(() => {
  "use strict";

  const root = document.documentElement;
  const themeKey = "shadowplayer-theme";
  const themes = new Set(["system", "light", "dark"]);
  const themePicker = document.querySelector(".theme-picker");
  const themeSelect = document.querySelector("#theme-select");
  const themeColorMeta = document.querySelector('meta[name="theme-color"]');
  const systemScheme = window.matchMedia("(prefers-color-scheme: dark)");

  function applyTheme(value) {
    const theme = themes.has(value) ? value : "system";
    root.dataset.theme = theme;
    if (themeSelect) themeSelect.value = theme;
    if (themeColorMeta) {
      const useDark = theme === "dark" || (theme === "system" && systemScheme.matches);
      themeColorMeta.content = useDark ? "#000000" : "#f4fbfb";
    }
  }

  if (themePicker && themeSelect) {
    let savedTheme = "system";
    try {
      savedTheme = localStorage.getItem(themeKey) || "system";
    } catch {
      // The current page remains usable when browser storage is blocked.
    }
    applyTheme(savedTheme);
    themePicker.hidden = false;
    themeSelect.addEventListener("change", () => {
      applyTheme(themeSelect.value);
      try {
        localStorage.setItem(themeKey, themeSelect.value);
      } catch {
        // Keep the selected theme for this page.
      }
    });
    window.addEventListener("storage", (event) => {
      if (event.key === themeKey) applyTheme(event.newValue);
    });
    systemScheme.addEventListener("change", () => {
      if (root.dataset.theme === "system") applyTheme("system");
    });
  }

  const header = document.querySelector(".site-header");
  const menuToggle = document.querySelector(".site-nav-toggle");
  const siteNav = document.querySelector("#site-nav");

  if (header && menuToggle && siteNav) {
    function setMenuOpen(open) {
      header.classList.toggle("is-open", open);
      menuToggle.setAttribute("aria-expanded", String(open));
      menuToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }

    menuToggle.addEventListener("click", () => {
      setMenuOpen(menuToggle.getAttribute("aria-expanded") !== "true");
    });
    siteNav.addEventListener("click", (event) => {
      if (event.target.closest("a")) setMenuOpen(false);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menuToggle.getAttribute("aria-expanded") === "true") {
        setMenuOpen(false);
        menuToggle.focus();
      }
    });
    window.addEventListener("resize", () => {
      if (window.innerWidth > 768) setMenuOpen(false);
    });
    root.classList.add("has-js");
  }

  const search = document.querySelector("#guide-search");
  const searchContainer = document.querySelector(".guide-search");
  const searchStatus = document.querySelector("[data-search-status]");
  const noResults = document.querySelector("[data-no-results]");
  const topics = Array.from(document.querySelectorAll("[data-guide-topic]"));

  if (search && searchContainer && searchStatus && noResults && topics.length) {
    function filterTopics() {
      const query = search.value.trim().toLowerCase();
      let count = 0;
      for (const topic of topics) {
        const matches = topic.textContent.toLowerCase().includes(query);
        topic.hidden = !matches;
        if (matches) count += 1;
      }
      noResults.hidden = count !== 0;
      searchStatus.textContent = query
        ? count + " " + (count === 1 ? "topic" : "topics") + " found."
        : "Searches the topics on this page.";
    }

    search.addEventListener("input", filterTopics);
    document.querySelectorAll(".guide-aside a").forEach((link) => {
      link.addEventListener("click", () => {
        if (!search.value) return;
        search.value = "";
        filterTopics();
      });
    });
    searchContainer.hidden = false;
  }
})();

// Modified by: OpenAI-Codex
