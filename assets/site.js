(() => {
  "use strict";

  const t = (key, params = {}) => window.shadowPlayerI18n?.t(key, params) ?? key.replace(/\{([a-zA-Z][\w]*)\}/g, (_, name) => String(params[name] ?? `{${name}}`));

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
      if (window.shadowPrivacy?.preferences) savedTheme = localStorage.getItem(themeKey) || "system";
    } catch {
      // The current page remains usable when browser storage is blocked.
    }
    applyTheme(savedTheme);
    themePicker.hidden = false;
    themeSelect.addEventListener("change", () => {
      applyTheme(themeSelect.value);
      try {
        if (window.shadowPrivacy?.preferences) localStorage.setItem(themeKey, themeSelect.value);
      } catch {
        // Keep the selected theme for this page.
      }
    });
    window.addEventListener("storage", (event) => {
      if (window.shadowPrivacy?.preferences && event.key === themeKey) applyTheme(event.newValue);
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
      menuToggle.setAttribute("aria-label", t(open ? "Close navigation" : "Open navigation"));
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
    window.addEventListener("shadowplayer:localechange", () => {
      setMenuOpen(menuToggle.getAttribute("aria-expanded") === "true");
    });
    root.classList.add("has-js");
  }

  const search = document.querySelector("#guide-search");
  const searchContainer = document.querySelector(".guide-search");
  const searchStatus = document.querySelector("[data-search-status]");
  const noResults = document.querySelector("[data-no-results]");
  const topics = Array.from(document.querySelectorAll("[data-guide-topic]"));
  let refilterTopics = null;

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
        ? t(count === 1 ? "{count} topic found." : "{count} topics found.", { count })
        : t("Searches the topics on this page.");
    }

    refilterTopics = filterTopics;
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

  const searchTriggers = Array.from(document.querySelectorAll("[data-doc-search-open]"));
  const searchTopics = Array.from(document.querySelectorAll("main [data-guide-topic]"));
  const nativeDialogSupported = typeof window.HTMLDialogElement !== "undefined"
    && typeof window.HTMLDialogElement.prototype.showModal === "function";
  if (searchTriggers.length && searchTopics.length && nativeDialogSupported) {
    const searchDialog = document.createElement("dialog");
    searchDialog.id = "doc-search-dialog";
    searchDialog.className = "doc-search-dialog";
    searchDialog.setAttribute("aria-labelledby", "doc-search-title");

    const shell = document.createElement("div");
    shell.className = "doc-search-shell";
    const headingRow = document.createElement("div");
    headingRow.className = "doc-search-heading";
    const headingTitle = document.createElement("h2");
    headingTitle.id = "doc-search-title";
    headingTitle.textContent = t("Search documentation");
    const closeButton = document.createElement("button");
    closeButton.className = "doc-search-close";
    closeButton.type = "button";
    closeButton.setAttribute("aria-label", t("Close documentation search"));
    closeButton.textContent = "×";
    headingRow.append(headingTitle, closeButton);

    const field = document.createElement("label");
    field.className = "doc-search-field";
    const searchIcon = document.createElement("span");
    searchIcon.setAttribute("aria-hidden", "true");
    searchIcon.textContent = "⌕";
    const searchInput = document.createElement("input");
    searchInput.className = "doc-search-input";
    searchInput.type = "search";
    searchInput.placeholder = t("Find a topic or command");
    searchInput.autocomplete = "off";
    searchInput.setAttribute("aria-label", t("Search sections on this page"));
    field.append(searchIcon, searchInput);

    const results = document.createElement("ul");
    results.className = "doc-search-results";
    results.setAttribute("aria-label", t("Matching sections"));
    const hint = document.createElement("p");
    hint.className = "doc-search-hint";
    hint.textContent = t("Searches this page only. Press Escape to close. Shortcut: Ctrl/Cmd+K.");
    shell.append(headingRow, field, results, hint);
    searchDialog.append(shell);

    const searchItems = [];
    searchTopics.forEach((topic) => {
        const topicTitle = topic.querySelector("h2");
        const topicLabel = topic.querySelector(".topic-label");
      const headings = Array.from(topic.querySelectorAll("h2, h3"));
      headings.forEach((target, index) => {
        if (!target.id) {
          const topicId = topic.id || "topic";
          const baseId = "doc-" + topicId + "-heading-" + (index + 1);
          let uniqueId = baseId;
          let suffix = 2;
          while (document.getElementById(uniqueId)) {
            uniqueId = baseId + "-" + suffix;
            suffix += 1;
          }
          target.id = uniqueId;
        }
        target.tabIndex = -1;

        let sectionText = target.textContent;
        if (target.tagName === "H2") {
          sectionText += " " + topic.textContent;
        } else {
          let sibling = target.nextElementSibling;
          while (sibling && !/^H[23]$/.test(sibling.tagName)) {
            sectionText += " " + sibling.textContent;
            sibling = sibling.nextElementSibling;
          }
        }
        searchItems.push({
          topic,
          heading: target,
          title: target.textContent.trim(),
          context: target.tagName === "H2"
            ? (topicLabel ? topicLabel.textContent.trim() : "Section")
            : (topicTitle ? topicTitle.textContent.trim() : "Documentation"),
          text: sectionText.toLowerCase(),
        });
      });
    });

    function refreshSearchItems() {
      searchItems.forEach((item) => {
        const topicTitle = item.topic.querySelector("h2");
        const topicLabel = item.topic.querySelector(".topic-label");
        let sectionText = item.heading.textContent;
        if (item.heading.tagName === "H2") {
          sectionText += " " + item.topic.textContent;
        } else {
          let sibling = item.heading.nextElementSibling;
          while (sibling && !/^H[23]$/.test(sibling.tagName)) {
            sectionText += " " + sibling.textContent;
            sibling = sibling.nextElementSibling;
          }
        }
        item.title = item.heading.textContent.trim();
        item.context = item.heading.tagName === "H2"
          ? (topicLabel ? topicLabel.textContent.trim() : t("Overview"))
          : (topicTitle ? topicTitle.textContent.trim() : t("Documentation"));
        item.text = sectionText.toLowerCase();
      });
    }

    function navigateToResult(item) {
      if (search) {
        search.value = "";
        search.dispatchEvent(new Event("input", { bubbles: true }));
      }
      window.dispatchEvent(new CustomEvent("shadowplayer:searchstate", { detail: { open: false, navigating: true } }));
      searchDialog.close("navigate");
      window.history.pushState(null, "", "#" + encodeURIComponent(item.heading.id));
      item.heading.scrollIntoView({
        block: "start",
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      });
      item.heading.focus({ preventScroll: true });
    }

    function renderSearchResults() {
      const query = searchInput.value.trim().toLowerCase();
      results.replaceChildren();
      const matches = searchItems.filter((item) => !query || item.text.includes(query));
      if (!matches.length) {
        const empty = document.createElement("li");
        empty.className = "doc-search-empty";
        empty.textContent = t("No matching sections. Try another term.");
        results.append(empty);
        return;
      }
      matches.slice(0, 16).forEach((item) => {
        const row = document.createElement("li");
        const link = document.createElement("a");
        link.className = "doc-search-result-link";
        link.href = "#" + encodeURIComponent(item.heading.id);
        const resultTitle = document.createElement("span");
        resultTitle.textContent = item.title;
        const resultContext = document.createElement("small");
        resultContext.textContent = item.context;
        link.append(resultTitle, resultContext);
        link.addEventListener("click", (event) => {
          event.preventDefault();
          navigateToResult(item);
        });
        row.append(link);
        results.append(row);
      });
    }

    let restoreFocusTo = null;
    function openSearch(invoker) {
      // Search may pause the tour, but must not cover an unrelated modal.
      if (searchDialog.open || document.querySelector("dialog[open]:not(.tour-dialog)") || typeof searchDialog.showModal !== "function") return;
      restoreFocusTo = invoker && invoker !== document.body
        ? invoker
        : document.activeElement === document.body ? searchTriggers[0] : document.activeElement;
      searchInput.value = "";
      renderSearchResults();
      searchDialog.returnValue = "";
      searchDialog.showModal();
      window.dispatchEvent(new CustomEvent("shadowplayer:searchstate", { detail: { open: true } }));
      searchTriggers.forEach((trigger) => trigger.setAttribute("aria-expanded", "true"));
      searchInput.focus();
    }

    searchInput.addEventListener("input", renderSearchResults);
    searchInput.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") {
        const firstResult = results.querySelector("a");
        if (firstResult) {
          event.preventDefault();
          firstResult.focus();
        }
      } else if (event.key === "Enter") {
        const firstResult = results.querySelector("a");
        if (firstResult) {
          event.preventDefault();
          firstResult.click();
        }
      }
    });
    closeButton.addEventListener("click", () => searchDialog.close("close"));
    searchDialog.addEventListener("click", (event) => {
      if (event.target === searchDialog) searchDialog.close("close");
    });
    window.addEventListener("shadowplayer:localechange", () => {
      headingTitle.textContent = t("Search documentation");
      closeButton.setAttribute("aria-label", t("Close documentation search"));
      searchInput.placeholder = t("Find a topic or command");
      searchInput.setAttribute("aria-label", t("Search sections on this page"));
      results.setAttribute("aria-label", t("Matching sections"));
      hint.textContent = t("Searches this page only. Press Escape to close. Shortcut: Ctrl/Cmd+K.");
      refreshSearchItems();
      if (search && refilterTopics) refilterTopics();
      renderSearchResults();
    });
    searchDialog.addEventListener("close", () => {
      searchTriggers.forEach((trigger) => trigger.setAttribute("aria-expanded", "false"));
      if (searchDialog.returnValue !== "navigate" && restoreFocusTo && restoreFocusTo.isConnected) {
        restoreFocusTo.focus({ preventScroll: true });
      }
      restoreFocusTo = null;
      window.dispatchEvent(new CustomEvent("shadowplayer:searchstate", {
        detail: { open: false, navigating: searchDialog.returnValue === "navigate" }
      }));
    });
    searchTriggers.forEach((trigger) => {
      trigger.hidden = false;
      trigger.setAttribute("aria-expanded", "false");
      trigger.addEventListener("click", () => openSearch(trigger));
    });
    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" &&
          !document.querySelector("dialog[open]:not(.tour-dialog)")) {
        event.preventDefault();
        openSearch(document.activeElement);
      }
    });
    document.body.append(searchDialog);
  }

  const healthFlow = document.querySelector("[data-health-flow]");
  if (healthFlow) {
    const flowControls = healthFlow.querySelector("[data-flow-controls]");
    const flowButton = healthFlow.querySelector("[data-flow-play]");
    const flowStatus = healthFlow.querySelector("[data-flow-status]");
    const connector = healthFlow.querySelector("[data-flow-connector]");
    const flowSteps = Array.from(healthFlow.querySelectorAll("[data-flow-step]"));
    const flowMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const hostNode = healthFlow.querySelector('[data-flow-node="host"]');
    const workerNode = healthFlow.querySelector('[data-flow-node="worker"]');
    if (flowControls && flowButton && flowStatus && connector && flowSteps.length === 3 && hostNode && workerNode) {
      let activeStep = -1;
      let flowTimer = 0;
      let flowPlaying = false;
      let flowDisplayState = "ready";

      function setFlowStep(index) {
        activeStep = index;
        healthFlow.removeAttribute("data-flow-paused");
        flowSteps.forEach((step, stepIndex) => {
          const active = stepIndex === index;
          if (active) {
            step.setAttribute("data-flow-active", "true");
            step.setAttribute("aria-current", "step");
          }
          else step.removeAttribute("aria-current");
          if (!active) step.removeAttribute("data-flow-active");
        });
        if (index === 0 || index === 2) hostNode.setAttribute("data-flow-active", "true");
        else hostNode.removeAttribute("data-flow-active");
        if (index === 1) workerNode.setAttribute("data-flow-active", "true");
        else workerNode.removeAttribute("data-flow-active");
        connector.removeAttribute("data-flow-direction");
        if (index === 0) connector.setAttribute("data-flow-direction", "forward");
        if (index === 1) connector.setAttribute("data-flow-direction", "reverse");
      }

      function advanceFlow() {
        if (!flowPlaying) return;
        const nextStep = activeStep + 1;
        if (nextStep >= flowSteps.length) {
          flowPlaying = false;
          flowDisplayState = "complete";
          flowTimer = 0;
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = t("Sequence complete. The diagram does not launch either process.");
          return;
        }
        setFlowStep(nextStep);
        flowDisplayState = nextStep === flowSteps.length - 1 ? "complete" : "playing";
        flowStatus.textContent = flowSteps[nextStep].textContent.trim();
        if (nextStep === flowSteps.length - 1) {
          flowPlaying = false;
          flowDisplayState = "complete";
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = t("{step} Sequence complete. No process was launched.", { step: flowSteps[nextStep].textContent.trim() });
          flowTimer = 0;
          return;
        }
        flowTimer = window.setTimeout(advanceFlow, 1050);
      }

      flowButton.addEventListener("click", () => {
        if (flowPlaying) {
          window.clearTimeout(flowTimer);
          flowTimer = 0;
          flowPlaying = false;
          flowDisplayState = "paused";
          healthFlow.setAttribute("data-flow-paused", "true");
          flowButton.textContent = t("Continue health-check flow");
          flowStatus.textContent = t("Flow paused. Continue to show the next documented step.");
          return;
        }
        if (flowMotion.matches) {
          setFlowStep(flowSteps.length - 1);
          flowDisplayState = "reduced";
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = t("Reduced motion is enabled; the health-check sequence is shown without an animated connection. No process was launched.");
          return;
        }
        if (activeStep >= flowSteps.length - 1) {
          setFlowStep(-1);
        }
        flowPlaying = true;
        flowDisplayState = "playing";
        flowButton.textContent = t("Pause flow");
        advanceFlow();
      });
      flowMotion.addEventListener("change", (event) => {
        if (!event.matches || !flowPlaying) return;
        window.clearTimeout(flowTimer);
        flowTimer = 0;
        flowPlaying = false;
        setFlowStep(flowSteps.length - 1);
        flowDisplayState = "reduced";
        flowButton.textContent = t("Replay health-check flow");
        flowStatus.textContent = t("Reduced motion is enabled; the health-check sequence is shown without an animated connection. No process was launched.");
      });
      window.addEventListener("shadowplayer:localechange", () => {
        if (flowDisplayState === "playing" && flowPlaying) {
          flowButton.textContent = t("Pause flow");
          flowStatus.textContent = flowSteps[Math.max(0, activeStep)]?.textContent.trim() || t("Ready to explain the health-check sequence.");
        } else if (flowDisplayState === "paused") {
          flowButton.textContent = t("Continue health-check flow");
          flowStatus.textContent = t("Flow paused. Continue to show the next documented step.");
        } else if (flowDisplayState === "reduced") {
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = t("Reduced motion is enabled; the health-check sequence is shown without an animated connection. No process was launched.");
        } else if (flowDisplayState === "complete") {
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = t("Sequence complete. The diagram does not launch either process.");
        } else if (activeStep >= 0) {
          flowButton.textContent = t("Replay health-check flow");
          flowStatus.textContent = flowSteps[activeStep].textContent.trim();
        } else {
          flowButton.textContent = t("Play health-check flow");
          flowStatus.textContent = t("Ready to explain the health-check sequence.");
        }
      });
      flowControls.hidden = false;
    }
  }
})();

// Modified by: OpenAI-Codex
