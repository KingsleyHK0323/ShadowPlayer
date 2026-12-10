(() => {
  "use strict";

  const actionRoot = document.querySelector("[data-action-comparison]");
  const root = document.querySelector("[data-image-lens]");
  const fallback = document.querySelector("[data-image-lens-fallback]");
  if (!actionRoot || !root || !fallback) return;

  const scene = actionRoot.querySelector("[data-action-scene]");
  const fileInput = root.querySelector("[data-image-lens-file]");
  const resetButton = root.querySelector("[data-image-lens-reset]");
  const zoomInput = root.querySelector("[data-image-lens-zoom]");
  const zoomValue = root.querySelector("[data-image-lens-zoom-value]");
  const viewport = root.querySelector("[data-image-lens-viewport]");
  const preview = root.querySelector("[data-image-lens-preview]");
  const lens = root.querySelector("[data-image-lens-window]");
  const dropzone = root.querySelector("[data-image-lens-dropzone]");
  const positionOutput = root.querySelector("[data-image-lens-position]");
  const sourceOutput = root.querySelector("[data-image-lens-source]");
  const errorOutput = root.querySelector("[data-image-lens-error]");
  if (!scene || !fileInput || !resetButton || !zoomInput || !zoomValue || !viewport || !preview || !lens || !dropzone || !positionOutput || !sourceOutput || !errorOutput) return;

  const maxBytes = 12_000_000;
  const maxPixels = 40_000_000;
  const allowedTypes = new Set(["image/png", "image/jpeg", "image/webp"]);
  const allowedExtensions = new Set(["png", "jpg", "jpeg", "webp"]);
  let requestVersion = 0;
  let currentObjectUrl = "";
  let pendingObjectUrl = "";
  let dragDepth = 0;
  let currentDescription = "Showing the built-in Moonrail scene.";
  const lensPosition = { x: .5, y: .5 };

  function makeBuiltInSource() {
    const illustration = scene.cloneNode(true);
    illustration.setAttribute("width", "760");
    illustration.setAttribute("height", "400");
    illustration.removeAttribute("class");
    illustration.removeAttribute("data-action-scene");
    illustration.removeAttribute("data-action");
    illustration.querySelectorAll("[data-action-overlay]").forEach((overlay) => overlay.remove());
    const markup = new XMLSerializer().serializeToString(illustration);
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(markup);
  }

  const builtInSource = makeBuiltInSource();

  function revoke(url) {
    if (url && window.URL && typeof window.URL.revokeObjectURL === "function") {
      window.URL.revokeObjectURL(url);
    }
  }

  function clearPending() {
    revoke(pendingObjectUrl);
    pendingObjectUrl = "";
  }

  function showError(message) {
    errorOutput.textContent = message;
    errorOutput.hidden = false;
    sourceOutput.textContent = currentDescription + " The current preview is unchanged.";
    fileInput.value = "";
  }

  function clearError() {
    errorOutput.textContent = "";
    errorOutput.hidden = true;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function imageGeometry() {
    const imageRect = preview.getBoundingClientRect();
    const viewportRect = viewport.getBoundingClientRect();
    if (!imageRect.width || !imageRect.height || !viewportRect.width || !viewportRect.height) return null;
    return { imageRect, viewportRect };
  }

  function drawLens() {
    const geometry = imageGeometry();
    if (!geometry) return;
    const { imageRect, viewportRect } = geometry;
    const lensSize = lens.getBoundingClientRect().width || 144;
    const halfWidth = Math.min(.5, lensSize / 2 / imageRect.width);
    const halfHeight = Math.min(.5, lensSize / 2 / imageRect.height);
    lensPosition.x = clamp(lensPosition.x, halfWidth, 1 - halfWidth);
    lensPosition.y = clamp(lensPosition.y, halfHeight, 1 - halfHeight);
    const pointX = lensPosition.x * imageRect.width;
    const pointY = lensPosition.y * imageRect.height;
    const zoom = Number(zoomInput.value) || 2;
    lens.style.left = (imageRect.left - viewportRect.left + pointX) + "px";
    lens.style.top = (imageRect.top - viewportRect.top + pointY) + "px";
    lens.style.backgroundImage = "url(\"" + preview.src + "\")";
    lens.style.backgroundSize = (imageRect.width * zoom) + "px " + (imageRect.height * zoom) + "px";
    lens.style.backgroundPosition = (lensSize / 2 - pointX * zoom) + "px " + (lensSize / 2 - pointY * zoom) + "px";
    zoomValue.textContent = zoom + "×";
  }

  function announcePosition() {
    const x = Math.round(lensPosition.x * 100);
    const y = Math.round(lensPosition.y * 100);
    positionOutput.textContent = "Lens position: " + x + "% across, " + y + "% down.";
  }

  function setPosition(x, y, announce = false) {
    lensPosition.x = x;
    lensPosition.y = y;
    drawLens();
    if (announce) announcePosition();
  }

  function placeFromPointer(event, announce = false) {
    const geometry = imageGeometry();
    if (!geometry) return;
    const { imageRect } = geometry;
    if (event.clientX < imageRect.left || event.clientX > imageRect.right || event.clientY < imageRect.top || event.clientY > imageRect.bottom) return;
    setPosition((event.clientX - imageRect.left) / imageRect.width, (event.clientY - imageRect.top) / imageRect.height, announce);
  }

  function acceptImage(file) {
    requestVersion += 1;
    const request = requestVersion;
    clearPending();
    clearError();
    if (!file) return;

    const extension = file.name.split(".").pop().toLowerCase();
    const fileType = (file.type || "").toLowerCase();
    if (!allowedTypes.has(fileType) || !allowedExtensions.has(extension)) {
      showError("Choose a PNG, JPEG, or WebP image. The current preview is unchanged.");
      return;
    }
    if (!file.size || file.size > maxBytes) {
      showError("Choose an image larger than 0 bytes and no larger than 12 MB. The current preview is unchanged.");
      return;
    }
    if (!window.URL || typeof window.URL.createObjectURL !== "function" || typeof window.Image !== "function") {
      showError("This browser cannot create a temporary local image preview.");
      return;
    }

    sourceOutput.textContent = "Loading " + file.name + " locally in this tab.";
    let candidateUrl;
    try {
      candidateUrl = window.URL.createObjectURL(file);
    } catch {
      showError("The browser could not open this image. The current preview is unchanged.");
      return;
    }
    pendingObjectUrl = candidateUrl;
    let probe;
    try {
      probe = new window.Image();
    } catch {
      clearPending();
      showError("The browser could not prepare this image preview. The current preview is unchanged.");
      return;
    }
    probe.onload = () => {
      if (request !== requestVersion) {
        revoke(candidateUrl);
        return;
      }
      const width = Number(probe.naturalWidth) || 0;
      const height = Number(probe.naturalHeight) || 0;
      if (!width || !height || width > 8192 || height > 8192 || width * height > maxPixels) {
        clearPending();
        showError("This image is too large to inspect here. Use an image up to 8192 pixels per side and 40 megapixels. The current preview is unchanged.");
        return;
      }
      clearError();
      revoke(currentObjectUrl);
      currentObjectUrl = candidateUrl;
      pendingObjectUrl = "";
      preview.src = currentObjectUrl;
      preview.alt = "Local image preview: " + file.name;
      currentDescription = "Showing " + file.name + " in this tab's local preview.";
      sourceOutput.textContent = currentDescription;
      setPosition(.5, .5);
    };
    probe.onerror = () => {
      if (request !== requestVersion) {
        revoke(candidateUrl);
        return;
      }
      clearPending();
      showError("The selected file could not be decoded as an image. The current preview is unchanged.");
    };
    try {
      probe.src = candidateUrl;
    } catch {
      clearPending();
      showError("The browser could not read this image. The current preview is unchanged.");
      return;
    }
    fileInput.value = "";
  }

  function resetImage() {
    requestVersion += 1;
    clearPending();
    revoke(currentObjectUrl);
    currentObjectUrl = "";
    fileInput.value = "";
    clearError();
    currentDescription = "Showing the built-in Moonrail scene.";
    preview.src = builtInSource;
    preview.alt = "Moonrail cavern concept illustration";
    sourceOutput.textContent = currentDescription;
    zoomInput.value = "2";
    lensPosition.x = .5;
    lensPosition.y = .5;
    drawLens();
    positionOutput.textContent = "Lens is centered on the guide scene.";
  }

  fileInput.addEventListener("change", (event) => acceptImage(event.currentTarget.files && event.currentTarget.files[0]));
  resetButton.addEventListener("click", resetImage);
  zoomInput.addEventListener("input", drawLens);
  preview.addEventListener("load", drawLens);
  viewport.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "touch") placeFromPointer(event);
  });
  viewport.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "touch") placeFromPointer(event, true);
  });
  viewport.addEventListener("keydown", (event) => {
    const step = .05;
    let x = lensPosition.x;
    let y = lensPosition.y;
    if (event.key === "ArrowLeft") x -= step;
    else if (event.key === "ArrowRight") x += step;
    else if (event.key === "ArrowUp") y -= step;
    else if (event.key === "ArrowDown") y += step;
    else if (event.key === "Home") { x = .5; y = .5; }
    else return;
    event.preventDefault();
    setPosition(x, y, true);
  });

  dropzone.addEventListener("dragenter", (event) => {
    if (!event.dataTransfer || !Array.from(event.dataTransfer.types || []).includes("Files")) return;
    event.preventDefault();
    dragDepth += 1;
    dropzone.classList.add("is-dragging");
  });
  dropzone.addEventListener("dragover", (event) => {
    if (!event.dataTransfer || !Array.from(event.dataTransfer.types || []).includes("Files")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  });
  dropzone.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) dropzone.classList.remove("is-dragging");
  });
  dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dragDepth = 0;
    dropzone.classList.remove("is-dragging");
    acceptImage(event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0]);
  });

  window.addEventListener("resize", drawLens);
  window.addEventListener("pagehide", (event) => {
    if (event.persisted) return;
    clearPending();
    revoke(currentObjectUrl);
    currentObjectUrl = "";
  });

  preview.src = builtInSource;
  root.hidden = false;
  fallback.hidden = true;
  drawLens();
})();

// Modified by: OpenAI-Codex
