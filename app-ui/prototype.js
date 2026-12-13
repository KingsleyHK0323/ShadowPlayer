/*
 * Small, local-only interaction layer for the ShadowPlayer UI design prototype.
 * It does not capture a screen, record input, load files, run a model, or contact a provider.
 * Signature: OpenAI-Codex
 */
(() => {
  const body = document.body;
  const statusLine = document.querySelector("[data-live-status]");
  const sceneLabel = document.querySelector("[data-scene-mode]");
  const toast = document.querySelector("[data-toast]");
  const dialog = document.querySelector("#feature-dialog");
  let toastTimer = 0;
  let activeDialogKey = "";
  let lastAnnouncement = null;

  function t(key, params) {
    return window.shadowPlayerI18n?.t(key, params) ?? key;
  }

  const modeCopy = {
    manual: {
      label: "MANUAL PREVIEW",
      message: "Manual mode selected. This prototype does not send game input."
    },
    teach: {
      label: "TEACH MODE · DEMO ONLY",
      message: "Teach mode preview selected. No input events are being recorded."
    },
    imitate: {
      label: "IMITATION PATH · ILLUSTRATIVE",
      message: "Illustrative imitation path shown. No model is running."
    },
    rule: {
      label: "VISUAL RULE · ILLUSTRATIVE",
      message: "Illustrative visual-rule path shown. No game action is running."
    }
  };

  const dialogCopy = {
    scope: {
      kicker: "OBSERVATION SCOPE",
      title: "Select one view to inspect.",
      copy: "The current source preview can read a selected window or screen region once. The exact capture boundary stays visible before analysis.",
      note: "This prototype only shows a scope outline. It does not access the desktop or capture a game."
    },
    boundary: {
      kicker: "CAPTURE BOUNDARIES",
      title: "Keep the observation explicit.",
      copy: "A selected region can include anything visible inside it, including overlapping windows. A local Signal Catch preview can analyze a retained snapshot without sending a suggested action.",
      note: "Broad game compatibility and external device control are not verified in the current project."
    },
    ai: {
      kicker: "OPTIONAL AI ASSIST",
      title: "Review a selected scope.",
      copy: "Text is the default request mode and sends bounded numeric offsets only. Vision requires an explicit mode choice and a per-request confirmation. AI assistance remains separate from the machine-learning learning loop.",
      note: "No provider is connected here. The prototype sends no request, stores no API key, and does not imply that a live endpoint has been verified."
    },
    export: {
      kicker: "LOCAL LEARNING PACKAGE",
      title: "Export a portable ZIP.",
      copy: "The current Signal Catch package contains manifest.json and samples.json with observations, timing, and actions. It does not include raw screenshots.",
      note: "This is a visual demonstration only. No file is created by this button."
    },
    load: {
      kicker: "LOCAL LEARNING PACKAGE",
      title: "Validate before loading.",
      copy: "A real preview validates a learning package before it replaces the current demonstration. The package is kept local.",
      note: "This prototype does not open or replace a file."
    },
    keyboard: {
      kicker: "SESSION CONTROLS",
      title: "Stop safely and keep scope clear.",
      copy: "The current Signal Catch preview can stop with Esc, its Stop control, focus loss, or window close. Teaching records only keys delivered to that canvas.",
      note: "No global input, mouse position, or other-app keystrokes are read by the local Signal Catch preview."
    }
  };

  function announce(key, params) {
    const message = t(key, params);
    lastAnnouncement = { key, params };
    if (statusLine) statusLine.textContent = message;
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { toast.hidden = true; }, 3200);
  }

  function setMode(mode, announceChange = true) {
    const copy = modeCopy[mode];
    if (!copy) return;
    body.dataset.mode = mode;
    if (sceneLabel) sceneLabel.textContent = t(copy.label);
    document.querySelectorAll("[data-demo='mode']").forEach((button) => {
      const selected = button.dataset.mode === mode;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    if (announceChange) announce(copy.message);
  }

  function openDialog(key) {
    const copy = dialogCopy[key];
    if (!copy || !dialog) return;
    activeDialogKey = key;
    dialog.querySelector("[data-dialog-kicker]").textContent = t(copy.kicker);
    dialog.querySelector("[data-dialog-title]").textContent = t(copy.title);
    dialog.querySelector("[data-dialog-copy]").textContent = t(copy.copy);
    dialog.querySelector("[data-dialog-note]").textContent = t(copy.note);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  document.querySelectorAll("[data-demo='mode']").forEach((button) => {
    button.addEventListener("click", () => setMode(button.dataset.mode));
  });

  const featureLinkNote = document.getElementById("feature-link-note");
  if (featureLinkNote) {
    document.querySelectorAll("[data-feature]").forEach((link) => {
      const describedBy = new Set((link.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean));
      describedBy.add("feature-link-note");
      link.setAttribute("aria-describedby", [...describedBy].join(" "));
    });
  }

  function renderRecordState(button, active) {
    const label = document.querySelector("[data-record-label]");
    const status = document.querySelector("[data-trace-status]");
    if (label) label.textContent = t(active ? "End Teach preview" : "Preview Teach mode");
    if (status) status.textContent = t(active ? "Prototype state only · no keys recorded" : "No demonstration in this UI prototype");
    button.classList.toggle("button--primary", !active);
    button.classList.toggle("button--quiet", active);
  }

  document.querySelectorAll("[data-demo='record']").forEach((button) => {
    button.addEventListener("click", () => {
      const active = button.getAttribute("aria-pressed") !== "true";
      const trace = document.querySelector(".trace-card");
      button.setAttribute("aria-pressed", String(active));
      renderRecordState(button, active);
      if (trace) trace.classList.toggle("is-demo-recording", active);
      setMode(active ? "teach" : "manual", false);
      announce(active
        ? "Teach mode is shown as a visual demo only. No keys are recorded."
        : "Teach mode preview ended. No demonstration data was created.");
    });
  });

  document.querySelectorAll("[data-demo='imitate']").forEach((button) => {
    button.addEventListener("click", () => setMode("imitate"));
  });
  document.querySelectorAll("[data-demo='rule']").forEach((button) => {
    button.addEventListener("click", () => setMode("rule"));
  });

  document.querySelectorAll("[data-dialog]").forEach((button) => {
    button.addEventListener("click", () => openDialog(button.dataset.dialog));
  });

  document.querySelectorAll("[data-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => {
      if (dialog && typeof dialog.close === "function") dialog.close();
      else if (dialog) dialog.removeAttribute("open");
      activeDialogKey = "";
    });
  });
  dialog?.addEventListener("close", () => { activeDialogKey = ""; });

  document.querySelectorAll("[data-scope-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const overlay = document.querySelector(".scope-overlay");
      if (overlay) overlay.classList.toggle("is-visible");
      const active = overlay && overlay.classList.contains("is-visible");
      button.setAttribute("aria-pressed", String(Boolean(active)));
      announce(active
        ? "Illustrative scope outline shown. No capture is running."
        : "Illustrative scope outline hidden. No capture is running.");
    });
  });

  document.querySelectorAll("[data-target]").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".nav-item").forEach((item) => {
        const selected = item === button;
        item.classList.toggle("is-active", selected);
        if (selected) item.setAttribute("aria-current", "page");
        else item.removeAttribute("aria-current");
      });
      const target = document.getElementById(button.dataset.target);
      if (target) {
        const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
      }
      announce("The {section} section is selected.", { section: button.textContent.trim() });
    });
  });

  const sessionStatus = document.querySelector("[data-session-status]");
  const sessionStart = document.querySelector("[data-session-start]");
  const sessionPause = document.querySelector("[data-session-pause]");
  const sessionStop = document.querySelector("[data-session-stop]");
  const sessionTakeover = document.querySelector("[data-session-takeover]");
  const sampleView = document.querySelector("[data-sample-view]");
  const sampleViewRefresh = document.querySelector("[data-view-refresh]");
  const sampleViewAllow = document.querySelector("[data-view-allow]");
  const monitorPreview = document.querySelector("[data-monitor-preview]");
  const previewCursor = document.querySelector("[data-preview-cursor]");
  const takeoverBadge = document.querySelector("[data-ai-preview-badge]");
  const activityLog = document.querySelector("[data-activity-log]");
  const activityEmpty = document.querySelector("[data-activity-empty]");
  const activityList = document.querySelector("[data-activity-list]");
  const exportSelection = document.querySelector("[data-export-selection]");
  const exportPreview = document.querySelector("[data-export-preview]");
  let sessionState = "stopped";
  let sampleViewAllowed = false;
  let takeoverActive = false;
  let followMode = "auto";
  let activityEntries = [];
  let capturedPointerId = null;
  let previewPosition = { x: 50, y: 54 };
  const inputLabels = { keyboard: "Keyboard", mouse: "Mouse / touch", controller: "Controller" };
  const sessionStateLabels = {
    idle: "Preview stopped",
    learning: "Preview running",
    paused: "Preview paused",
    stopped: "Preview stopped",
  };

  function selectedInput(source) {
    return document.querySelector(`[data-input-source="${source}"]`)?.checked === true;
  }

  function renderSessionState() {
    const stateLabel = sessionStateLabels[sessionState] || sessionStateLabels.idle;
    if (sessionStatus) sessionStatus.textContent = t(stateLabel);
    body.dataset.sessionState = sessionState;
    body.dataset.aiTakeover = "false";
    const isActive = sessionState === "learning" || sessionState === "paused";
    if (sampleView) sampleView.disabled = isActive;
    if (sampleViewRefresh) sampleViewRefresh.disabled = isActive;
    if (sampleViewAllow) {
      sampleViewAllow.disabled = isActive || !sampleView?.value || sampleViewAllowed;
      sampleViewAllow.setAttribute("aria-pressed", String(sampleViewAllowed));
      sampleViewAllow.classList.toggle("is-selected", sampleViewAllowed);
    }
    if (sessionStart) sessionStart.disabled = !sampleView?.value || !sampleViewAllowed || isActive;
    if (sessionPause) {
      sessionPause.disabled = !isActive;
      sessionPause.textContent = t(sessionState === "paused" ? "Resume preview" : "Pause preview");
      sessionPause.setAttribute("aria-pressed", String(sessionState === "paused"));
    }
    if (sessionStop) sessionStop.disabled = !isActive;
    if (sessionTakeover) sessionTakeover.setAttribute("aria-pressed", "false");
    if (monitorPreview) {
      monitorPreview.classList.toggle("is-learning-preview", sessionState === "learning");
      monitorPreview.classList.toggle("is-paused-preview", sessionState === "paused");
      monitorPreview.classList.remove("is-ai-preview");
    }
    if (takeoverBadge) takeoverBadge.hidden = true;
  }

  function renderActivityLog() {
    if (!activityLog || !activityList) return;
    activityList.replaceChildren();
    if (activityEmpty) activityEmpty.hidden = activityEntries.length > 0;
    activityEntries.forEach((entry) => {
      const row = document.createElement("li");
      const time = document.createElement("time");
      const message = document.createElement("span");
      time.dateTime = new Date(entry.createdAt).toISOString();
      time.textContent = new Intl.DateTimeFormat(document.documentElement.lang || "en", {
        hour: "2-digit",
        minute: "2-digit",
      }).format(entry.createdAt);
      const params = { ...entry.params };
      Object.entries(entry.parameterKeys).forEach(([name, key]) => { params[name] = t(key); });
      message.textContent = t(entry.key, params);
      row.append(time, message);
      activityList.append(row);
    });
    if (followMode === "auto") activityLog.scrollTop = activityLog.scrollHeight;
  }

  function recordActivity(key, params = {}, parameterKeys = {}) {
    activityEntries.push({ key, params, parameterKeys, createdAt: Date.now() });
    activityEntries = activityEntries.slice(-12);
    renderActivityLog();
  }

  function renderExportSelection() {
    if (!exportSelection) return;
    const count = document.querySelectorAll("[data-export-item]:checked").length;
    exportSelection.textContent = t("Selected items: {count}", { count });
  }

  function setPreviewPosition(x, y) {
    previewPosition = {
      x: Math.max(5, Math.min(95, Math.round(x))),
      y: Math.max(5, Math.min(95, Math.round(y))),
    };
    if (monitorPreview) {
      monitorPreview.style.setProperty("--preview-x", `${previewPosition.x}%`);
      monitorPreview.style.setProperty("--preview-y", `${previewPosition.y}%`);
      monitorPreview.classList.add("has-preview-cursor");
    }
  }

  function reportPreviewPosition() {
    const params = { x: `${previewPosition.x}%`, y: `${previewPosition.y}%` };
    recordActivity("Preview position: {x}, {y}", params);
    announce("Preview position: {x}, {y}", params);
  }

  function movePreviewBy(dx, dy) {
    setPreviewPosition(previewPosition.x + dx, previewPosition.y + dy);
    reportPreviewPosition();
  }

  if (sessionStart) {
    sessionStart.addEventListener("click", () => {
      if (!sampleView?.value) {
        announce("Select a sample view first.");
        return;
      }
      if (!sampleViewAllowed) {
        announce("Choose a built-in view, then allow it before starting.");
        return;
      }
      sessionState = "learning";
      renderSessionState();
      recordActivity("Preview started. Built-in artwork only; no desktop view was read.");
      announce("Preview started. Built-in artwork only; no desktop view was read.");
    });
  }
  if (sessionPause) {
    sessionPause.addEventListener("click", () => {
      sessionState = sessionState === "paused" ? "learning" : "paused";
      renderSessionState();
      const action = sessionState === "paused" ? "Preview paused." : "Preview resumed.";
      recordActivity(action);
      announce(action);
    });
  }
  if (sessionStop) {
    sessionStop.addEventListener("click", () => {
      sessionState = "stopped";
      sampleViewAllowed = false;
      if (sampleView) sampleView.value = "";
      renderSessionState();
      recordActivity("Preview stopped and sample view access was revoked.");
      announce("Preview stopped and sample view access was revoked.");
    });
  }
  sampleView?.addEventListener("change", () => {
    sampleViewAllowed = false;
    sessionState = "stopped";
    renderSessionState();
    announce(sampleView.value ? "Preview stopped" : "Select a sample view first.");
  });
  sampleViewRefresh?.addEventListener("click", () => {
    sampleViewAllowed = false;
    if (sampleView) sampleView.value = "";
    sessionState = "stopped";
    renderSessionState();
    recordActivity("Refresh sample views");
    announce("Refresh sample views");
    sampleView?.focus({ preventScroll: true });
  });
  sampleViewAllow?.addEventListener("click", () => {
    if (!sampleView?.value) {
      announce("Select a sample view first.");
      return;
    }
    sampleViewAllowed = true;
    renderSessionState();
    announce("Allow selected view");
  });

  document.querySelectorAll("[data-input-source]").forEach((input) => {
    input.addEventListener("change", () => {
      const action = input.checked ? "Selected {device}" : "Removed {device}";
      recordActivity(action, {}, { device: inputLabels[input.dataset.inputSource] });
      announce(action, { device: t(inputLabels[input.dataset.inputSource]) });
    });
  });

  document.querySelectorAll("[data-follow-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      followMode = button.dataset.followMode === "manual" ? "manual" : "auto";
      document.querySelectorAll("[data-follow-mode]").forEach((option) => {
        const selected = option.dataset.followMode === followMode;
        option.classList.toggle("is-selected", selected);
        option.setAttribute("aria-pressed", String(selected));
      });
      if (followMode === "auto" && activityLog) activityLog.scrollTop = activityLog.scrollHeight;
    });
  });

  if (monitorPreview) {
    monitorPreview.addEventListener("pointerdown", (event) => {
      if (!selectedInput("mouse")) {
        announce("Input disabled for this preview.");
        return;
      }
      monitorPreview.focus({ preventScroll: true });
      capturedPointerId = event.pointerId;
      monitorPreview.setPointerCapture?.(event.pointerId);
      const rect = monitorPreview.getBoundingClientRect();
      setPreviewPosition(((event.clientX - rect.left) / rect.width) * 100, ((event.clientY - rect.top) / rect.height) * 100);
      event.preventDefault();
    });
    monitorPreview.addEventListener("pointermove", (event) => {
      if (capturedPointerId !== event.pointerId) return;
      const rect = monitorPreview.getBoundingClientRect();
      setPreviewPosition(((event.clientX - rect.left) / rect.width) * 100, ((event.clientY - rect.top) / rect.height) * 100);
    });
    const finishPointer = (event) => {
      if (capturedPointerId !== event.pointerId) return;
      capturedPointerId = null;
      reportPreviewPosition();
    };
    monitorPreview.addEventListener("pointerup", finishPointer);
    monitorPreview.addEventListener("pointercancel", (event) => {
      if (capturedPointerId === event.pointerId) capturedPointerId = null;
    });
    monitorPreview.addEventListener("keydown", (event) => {
      const directions = {
        ArrowLeft: [-5, 0],
        ArrowRight: [5, 0],
        ArrowUp: [0, -5],
        ArrowDown: [0, 5],
      };
      const direction = directions[event.key];
      if (!direction) return;
      if (!selectedInput("keyboard")) {
        announce("Input disabled for this preview.");
        return;
      }
      event.preventDefault();
      movePreviewBy(...direction);
    });
  }

  document.querySelectorAll("[data-export-item]").forEach((input) => input.addEventListener("change", renderExportSelection));
  exportPreview?.addEventListener("click", () => {
    recordActivity("Preview export selection");
    announce("This is a visual demonstration only. No file is created by this button.");
  });

  renderSessionState();
  renderExportSelection();

  window.addEventListener("shadowplayer:localechange", () => {
    setMode(body.dataset.mode || "manual", false);
    renderSessionState();
    renderActivityLog();
    renderExportSelection();
    document.querySelectorAll("[data-demo='record']").forEach((button) => {
      renderRecordState(button, button.getAttribute("aria-pressed") === "true");
    });
    if (activeDialogKey && (dialog?.open || dialog?.hasAttribute("open"))) openDialog(activeDialogKey);
    if (lastAnnouncement) {
      const message = t(lastAnnouncement.key, lastAnnouncement.params);
      if (statusLine) statusLine.textContent = message;
      if (toast && !toast.hidden) toast.textContent = message;
    }
  });
})();
