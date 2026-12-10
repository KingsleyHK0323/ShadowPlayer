(() => {
  "use strict";

  const root = document.querySelector("[data-route-demo]");
  if (!root) return;

  const grid = root.querySelector("[data-route-grid]");
  const help = root.querySelector("[data-route-help]");
  const fallback = root.querySelector("[data-route-fallback]");
  const controls = root.querySelector("[data-route-controls]");
  const status = root.querySelector("[data-route-status]");
  const resetButton = root.querySelector("[data-route-reset]");
  const previousButton = root.querySelector("[data-route-previous]");
  const playButton = root.querySelector("[data-route-play]");
  const nextButton = root.querySelector("[data-route-next]");
  const progress = root.querySelector("[data-route-progress]");
  const progressValue = root.querySelector("[data-route-progress-value]");
  if (!grid || !help || !fallback || !controls || !status || !resetButton || !previousButton || !playButton || !nextButton || !progress || !progressValue) return;

  const rows = 5;
  const columns = 6;
  const start = 2 * columns;
  const goal = 2 * columns + columns - 1;
  const walls = new Set([1 * columns + 2, 2 * columns + 2, 3 * columns + 2]);
  const cells = [];
  const route = [start];
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let player = start;
  let complete = false;
  let playing = false;
  let playhead = 0;
  let playbackTimer = 0;

  function makeCell(index) {
    const row = Math.floor(index / columns);
    const column = index % columns;
    const cell = document.createElement("button");
    cell.type = "button";
    cell.className = "route-cell";
    cell.dataset.cell = String(index);
    cell.tabIndex = index === start ? 0 : -1;
    if (walls.has(index)) {
      cell.disabled = true;
      cell.classList.add("is-wall");
      cell.textContent = "×";
      cell.setAttribute("aria-label", "Blocked tile, row " + (row + 1) + ", column " + (column + 1));
    } else {
      cell.setAttribute("aria-label", "Open tile, row " + (row + 1) + ", column " + (column + 1));
      cell.addEventListener("click", () => moveTo(index, true));
    }
    grid.append(cell);
    cells.push(cell);
  }

  function clearShadowTrail() {
    cells.forEach((cell) => cell.classList.remove("is-shadow", "is-shadow-position"));
  }

  function renderShadowTrail() {
    clearShadowTrail();
    if (!complete) return;
    for (let step = 0; step <= playhead; step += 1) {
      cells[route[step]].classList.add("is-shadow");
    }
    cells[route[playhead]].classList.add("is-shadow-position");
  }

  function updatePlaybackControls() {
    const max = complete ? route.length - 1 : 0;
    progress.max = String(max);
    progress.value = String(playhead);
    progress.disabled = !complete;
    progress.setAttribute("aria-valuetext", complete
      ? "Move " + playhead + " of " + max
      : "Record a route to enable playback");
    progressValue.textContent = complete
      ? "Move " + playhead + " of " + max
      : "Record a route to enable step-by-step playback.";
    previousButton.disabled = !complete || playhead <= 0;
    nextButton.disabled = !complete || playhead >= max;
    playButton.disabled = !complete;
    playButton.textContent = playing
      ? "Pause shadow trail"
      : playhead >= max && complete
        ? "Replay shadow trail"
        : "Play shadow trail";
  }

  function render() {
    const visited = new Set(route);
    cells.forEach((cell, index) => {
      cell.classList.toggle("is-start", index === start);
      cell.classList.toggle("is-goal", index === goal);
      cell.classList.toggle("is-path", visited.has(index));
      cell.classList.toggle("is-player", index === player);
      cell.tabIndex = index === player ? 0 : -1;
      if (index === player) cell.setAttribute("aria-current", "step");
      else cell.removeAttribute("aria-current");
      if (!walls.has(index)) {
        const row = Math.floor(index / columns) + 1;
        const column = (index % columns) + 1;
        const role = index === player ? "Current position" : index === start ? "Start" : index === goal ? "Target" : "Open tile";
        cell.setAttribute("aria-label", role + ", row " + row + ", column " + column);
        cell.textContent = index === start ? "S" : index === goal ? "T" : "";
      }
    });
    updatePlaybackControls();
  }

  function pausePlayback() {
    if (playbackTimer) window.clearTimeout(playbackTimer);
    playbackTimer = 0;
    playing = false;
    updatePlaybackControls();
  }

  function moveTo(next, focus = false) {
    if (playing || complete) return;
    const rowDelta = Math.abs(Math.floor(next / columns) - Math.floor(player / columns));
    const columnDelta = Math.abs((next % columns) - (player % columns));
    if (rowDelta + columnDelta !== 1) {
      status.textContent = "Move one neighboring tile at a time.";
      return;
    }
    if (walls.has(next)) {
      status.textContent = "That tile is blocked. Choose an open neighbor.";
      return;
    }

    clearShadowTrail();
    player = next;
    route.push(next);
    complete = next === goal;
    playhead = 0;
    render();
    if (complete) renderShadowTrail();
    if (focus) cells[next].focus();
    status.textContent = complete
      ? "Route complete in " + (route.length - 1) + " moves. Scrub, step, or play the recorded path."
      : "Move " + (route.length - 1) + ". Continue to the target at row 3, column 6.";
  }

  function setPlayhead(value, announce = true) {
    const max = Math.max(0, route.length - 1);
    const numeric = Number(value);
    playhead = Math.max(0, Math.min(max, Math.round(Number.isFinite(numeric) ? numeric : 0)));
    renderShadowTrail();
    updatePlaybackControls();
    if (announce) status.textContent = "Showing the recorded route through move " + playhead + " of " + max + ".";
  }

  function stepPlayback(amount) {
    if (!complete) return;
    pausePlayback();
    setPlayhead(playhead + amount);
  }

  function finishPlayback() {
    playbackTimer = 0;
    playing = false;
    updatePlaybackControls();
    status.textContent = "Shadow trail complete: " + (route.length - 1) + " recorded moves. No model ran.";
  }

  function advancePlayback() {
    if (!playing) return;
    const max = route.length - 1;
    if (playhead >= max) {
      finishPlayback();
      return;
    }
    playhead += 1;
    renderShadowTrail();
    updatePlaybackControls();
    if (playhead >= max) {
      finishPlayback();
      return;
    }
    status.textContent = "Replaying recorded move " + playhead + " of " + max + ".";
    playbackTimer = window.setTimeout(advancePlayback, 340);
  }

  function playPlayback() {
    if (!complete) return;
    if (playing) {
      pausePlayback();
      status.textContent = "Replay paused at move " + playhead + " of " + (route.length - 1) + ".";
      return;
    }
    if (motion.matches) {
      setPlayhead(route.length - 1, false);
      status.textContent = "The complete shadow trail is shown without animation because reduced motion is enabled.";
      return;
    }
    if (playhead >= route.length - 1) setPlayhead(0, false);
    playing = true;
    updatePlaybackControls();
    status.textContent = "Replaying the recorded path across " + (route.length - 1) + " moves.";
    playbackTimer = window.setTimeout(advancePlayback, 340);
  }

  function reset() {
    pausePlayback();
    route.splice(0, route.length, start);
    player = start;
    complete = false;
    playhead = 0;
    clearShadowTrail();
    render();
    cells[start].focus();
    status.textContent = "Starting at the left edge. Reach the target to enable step-by-step playback.";
  }

  for (let index = 0; index < rows * columns; index += 1) makeCell(index);
  grid.addEventListener("keydown", (event) => {
    const movements = {
      ArrowUp: -columns,
      ArrowDown: columns,
      ArrowLeft: -1,
      ArrowRight: 1,
    };
    const delta = movements[event.key];
    if (delta === undefined) return;
    event.preventDefault();
    const next = player + delta;
    if (next < 0 || next >= rows * columns) return;
    if ((event.key === "ArrowLeft" || event.key === "ArrowRight") && Math.floor(next / columns) !== Math.floor(player / columns)) return;
    moveTo(next, true);
  });
  progress.addEventListener("input", () => {
    const requestedStep = Number(progress.value);
    pausePlayback();
    setPlayhead(requestedStep, false);
  });
  progress.addEventListener("change", () => {
    if (complete) status.textContent = "Showing the recorded route through move " + playhead + " of " + (route.length - 1) + ".";
  });
  previousButton.addEventListener("click", () => stepPlayback(-1));
  nextButton.addEventListener("click", () => stepPlayback(1));
  playButton.addEventListener("click", playPlayback);
  resetButton.addEventListener("click", reset);
  motion.addEventListener("change", (event) => {
    if (event.matches && playing) {
      pausePlayback();
      setPlayhead(route.length - 1, false);
      status.textContent = "The complete shadow trail is shown without animation because reduced motion is enabled.";
    }
  });

  render();
  grid.hidden = false;
  help.hidden = false;
  fallback.hidden = true;
  controls.hidden = false;
})();

// Modified by: OpenAI-Codex
