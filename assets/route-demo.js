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
  const replayButton = root.querySelector("[data-route-replay]");
  if (!grid || !help || !fallback || !controls || !status || !resetButton || !replayButton) return;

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
  let replaying = false;
  let replayTimer = 0;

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
      cell.setAttribute("aria-label", `Blocked tile, row ${row + 1}, column ${column + 1}`);
    } else {
      cell.setAttribute("aria-label", `Open tile, row ${row + 1}, column ${column + 1}`);
      cell.addEventListener("click", () => moveTo(index, true));
    }
    grid.append(cell);
    cells.push(cell);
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
        cell.setAttribute("aria-label", `${role}, row ${row}, column ${column}`);
        cell.textContent = index === start ? "S" : index === goal ? "T" : "";
      }
    });
    replayButton.disabled = !complete || replaying;
  }

  function cancelReplay(clearTrail = true) {
    if (replayTimer) window.clearTimeout(replayTimer);
    replayTimer = 0;
    replaying = false;
    if (clearTrail) cells.forEach((cell) => cell.classList.remove("is-shadow"));
    replayButton.disabled = !complete;
  }

  function finishReplay(reducedMotion = false) {
    cancelReplay(false);
    route.forEach((index) => cells[index].classList.add("is-shadow"));
    status.textContent = reducedMotion
      ? `Shadow trail shown instantly across ${route.length - 1} moves because reduced motion is enabled. No model ran.`
      : `Shadow trail replayed across ${route.length - 1} moves. This repeats your route; no model ran.`;
  }

  function moveTo(next, focus = false) {
    if (replaying || complete) return;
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

    cells.forEach((cell) => cell.classList.remove("is-shadow"));
    player = next;
    route.push(next);
    complete = next === goal;
    render();
    if (focus) cells[next].focus();
    status.textContent = complete
      ? `Route complete in ${route.length - 1} moves. Replay the same path as a cyan shadow trail.`
      : `Move ${route.length - 1}. Continue to the target at row 3, column 6.`;
  }

  function replay() {
    if (!complete || replaying) return;
    cells.forEach((cell) => cell.classList.remove("is-shadow"));
    if (motion.matches) {
      finishReplay(true);
      return;
    }
    replaying = true;
    replayButton.disabled = true;
    status.textContent = `Replaying the recorded path across ${route.length - 1} moves.`;
    let step = 0;
    const showNext = () => {
      if (step >= route.length) {
        finishReplay(false);
        return;
      }
      cells[route[step]].classList.add("is-shadow");
      step += 1;
      replayTimer = window.setTimeout(showNext, 280);
    };
    showNext();
  }

  function reset() {
    cancelReplay();
    route.splice(0, route.length, start);
    player = start;
    complete = false;
    render();
    cells[start].focus();
    status.textContent = "Starting at the left edge. Reach the target to enable replay.";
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
  replayButton.addEventListener("click", replay);
  resetButton.addEventListener("click", reset);
  motion.addEventListener("change", (event) => {
    if (event.matches && replaying) finishReplay(true);
  });

  render();
  grid.hidden = false;
  help.hidden = false;
  fallback.hidden = true;
  controls.hidden = false;
})();

// Modified by: OpenAI-Codex
