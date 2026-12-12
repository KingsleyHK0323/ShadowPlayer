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

  document.querySelectorAll("[data-feature='scope-select']").forEach((button) => {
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

  window.addEventListener("shadowplayer:localechange", () => {
    setMode(body.dataset.mode || "manual", false);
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
