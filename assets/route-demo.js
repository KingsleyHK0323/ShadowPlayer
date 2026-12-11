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
  const trainButton = root.querySelector("[data-learning-train]");
  const selectButton = root.querySelector("[data-learning-select]");
  const followButton = root.querySelector("[data-learning-follow]");
  const retryButton = root.querySelector("[data-learning-retry]");
  const anotherButton = root.querySelector("[data-learning-another]");
  const returnButton = root.querySelector("[data-learning-return]");
  const clearButton = root.querySelector("[data-learning-clear]");
  const learningStatus = root.querySelector("[data-learning-status]");
  const demoCount = root.querySelector("[data-learning-demo-count]");
  const correctionCount = root.querySelector("[data-learning-correction-count]");
  const matchCount = root.querySelector("[data-learning-match-count]");
  const required = [grid, help, fallback, controls, status, resetButton, previousButton, playButton, nextButton, progress, progressValue, trainButton, selectButton, followButton, retryButton, anotherButton, returnButton, clearButton, learningStatus, demoCount, correctionCount, matchCount];
  if (required.some((element) => !element)) return;

  const rows = 5;
  const columns = 6;
  const start = 2 * columns;
  const goal = 2 * columns + columns - 1;
  const walls = new Set([1 * columns + 2, 2 * columns + 2, 3 * columns + 2]);
  const model = window.RouteLearningModel || null;
  const modelConfig = { rows, columns, start, goal, walls: [...walls] };
  const cells = [];
  const route = [start];
  const learnedExamples = [];
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const movement = { ArrowUp: "up", ArrowRight: "right", ArrowDown: "down", ArrowLeft: "left" };
  const deltas = { up: [-1, 0], right: [0, 1], down: [1, 0], left: [0, -1] };
  let player = start;
  let complete = false;
  let playing = false;
  let playhead = 0;
  let playbackTimer = 0;
  let mode = "route";
  let focusCursor = start;
  let testStart = null;
  let testPosition = null;
  let prediction = null;
  let matches = 0;

  function isOpen(index) {
    return Number.isInteger(index) && index >= 0 && index < rows * columns && !walls.has(index);
  }

  function neighbor(index, action) {
    if (!isOpen(index) || !deltas[action]) return null;
    const [rowDelta, columnDelta] = deltas[action];
    const row = Math.floor(index / columns) + rowDelta;
    const column = index % columns + columnDelta;
    if (row < 0 || row >= rows || column < 0 || column >= columns) return null;
    const next = row * columns + column;
    return isOpen(next) ? next : null;
  }

  function actionBetween(from, to) {
    const rowDelta = Math.floor(to / columns) - Math.floor(from / columns);
    const columnDelta = (to % columns) - (from % columns);
    return Object.keys(deltas).find((action) => deltas[action][0] === rowDelta && deltas[action][1] === columnDelta) || null;
  }

  function coordinates(index) {
    return "row " + (Math.floor(index / columns) + 1) + ", column " + (index % columns + 1);
  }

  function handleCellClick(index) {
    if (mode === "select") {
      selectTestStart(index);
      return;
    }
    if (mode === "testing") {
      testMoveTo(index, true);
      return;
    }
    moveTo(index, true);
  }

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
      cell.addEventListener("click", () => handleCellClick(index));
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
    const available = complete && mode === "route";
    const max = complete ? route.length - 1 : 0;
    progress.max = String(max);
    progress.value = String(playhead);
    progress.disabled = !available;
    progress.setAttribute("aria-valuetext", available
      ? "Move " + playhead + " of " + max
      : complete ? "Return to route mode to use recorded-path playback" : "Record a route to enable playback");
    progressValue.textContent = complete
      ? "Move " + playhead + " of " + max
      : "Record a route to enable step-by-step playback.";
    previousButton.disabled = !available || playhead <= 0;
    nextButton.disabled = !available || playhead >= max;
    playButton.disabled = !available;
    resetButton.disabled = mode !== "route";
    playButton.textContent = playing
      ? "Pause shadow trail"
      : playhead >= max && complete
        ? "Replay shadow trail"
        : "Play shadow trail";
  }

  function updateLearningStats() {
    demoCount.textContent = String(learnedExamples.filter((example) => example.kind === "demonstration").length);
    correctionCount.textContent = String(learnedExamples.filter((example) => example.kind === "correction").length);
    matchCount.textContent = String(matches);
  }

  function updateLearningControls() {
    const hasExamples = Boolean(model && learnedExamples.length > 0);
    trainButton.disabled = !model || !complete || mode !== "route";
    selectButton.hidden = !hasExamples || mode !== "route";
    followButton.hidden = mode !== "testing" || !prediction || prediction.next === null;
    retryButton.hidden = mode !== "testing";
    anotherButton.hidden = mode !== "testing";
    returnButton.hidden = mode === "route";
    clearButton.disabled = learnedExamples.length === 0 && matches === 0;
    grid.dataset.mode = mode;
    grid.setAttribute("aria-label", mode === "select"
      ? "Choose a test start. Use arrow keys to move among open tiles, then press Enter or Space."
      : mode === "testing"
        ? "Test board. Use arrow keys or select a neighboring open tile to compare the learner's suggestion."
        : "Recorded route board, five rows by six columns. Use arrow keys or choose a neighboring tile.");
    if (mode === "select") {
      help.textContent = "Choose any open tile for a new test start. Use arrow keys to move focus, then Enter or Space, or tap a tile.";
    } else if (mode === "testing") {
      help.textContent = "The dashed cyan tile is the learner's suggestion. Follow it or choose another neighboring open tile to compare and correct.";
    } else {
      help.textContent = "Use the arrow keys to move one tile at a time. Mouse and touch can select any neighboring open tile.";
    }
    updateLearningStats();
  }

  function render() {
    const visited = new Set(route);
    const current = mode === "select" ? focusCursor : mode === "testing" ? testPosition : player;
    cells.forEach((cell, index) => {
      const isTestPosition = mode === "testing" && index === testPosition;
      const isSuggested = mode === "testing" && prediction && prediction.next === index;
      cell.classList.toggle("is-start", index === start);
      cell.classList.toggle("is-goal", index === goal);
      cell.classList.toggle("is-path", visited.has(index));
      cell.classList.toggle("is-player", mode === "route" && index === player);
      cell.classList.toggle("is-test-position", isTestPosition);
      cell.classList.toggle("is-test-start", mode === "testing" && index === testStart);
      cell.classList.toggle("is-predicted", Boolean(isSuggested));
      cell.tabIndex = index === current ? 0 : -1;
      if (index === current) cell.setAttribute("aria-current", "step");
      else cell.removeAttribute("aria-current");
      if (!walls.has(index)) {
        const row = Math.floor(index / columns) + 1;
        const column = index % columns + 1;
        const roles = [];
        if (index === start) roles.push("Recorded route start");
        if (index === goal) roles.push("Target");
        if (mode === "route" && index === player) roles.push("Recorded route position");
        if (mode === "testing" && index === testStart) roles.push("Test start");
        if (isTestPosition) roles.push("Current test position");
        if (isSuggested) roles.push("Suggested next move");
        if (roles.length === 0) roles.push("Open tile");
        cell.setAttribute("aria-label", roles.join(", ") + ", row " + row + ", column " + column);
        cell.textContent = index === start ? "S" : index === goal ? "T" : isTestPosition ? "•" : "";
      }
    });
    updatePlaybackControls();
    updateLearningControls();
  }

  function pausePlayback() {
    if (playbackTimer) window.clearTimeout(playbackTimer);
    playbackTimer = 0;
    playing = false;
    updatePlaybackControls();
  }

  function moveTo(next, focus = false) {
    if (playing || complete || mode !== "route") return;
    const rowDelta = Math.abs(Math.floor(next / columns) - Math.floor(player / columns));
    const columnDelta = Math.abs((next % columns) - (player % columns));
    if (rowDelta + columnDelta !== 1) {
      status.textContent = "Move one neighboring tile at a time.";
      return;
    }
    if (!isOpen(next)) {
      status.textContent = "That tile is blocked. Choose an open neighbor.";
      return;
    }

    clearShadowTrail();
    player = next;
    route.push(next);
    complete = next === goal;
    playhead = 0;
    render();
    if (complete) {
      renderShadowTrail();
      status.textContent = "Route complete in " + (route.length - 1) + " moves. Scrub, step, or replay your recorded path; the local learner is separate.";
      learningStatus.textContent = model
        ? "Route recorded in this page. Learn from it to train a small local move predictor."
        : "Route recorded. Local learning is unavailable because its model script did not load; path replay still works.";
    } else {
      status.textContent = "Move " + (route.length - 1) + ". Continue to the target at row 3, column 6.";
    }
    if (focus) cells[next].focus();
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
    if (!complete || mode !== "route") return;
    pausePlayback();
    setPlayhead(playhead + amount);
  }

  function finishPlayback() {
    playbackTimer = 0;
    playing = false;
    updatePlaybackControls();
    status.textContent = "Recorded route replay complete: " + (route.length - 1) + " moves. This is the path you entered.";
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
    if (!complete || mode !== "route") return;
    if (playing) {
      pausePlayback();
      status.textContent = "Replay paused at move " + playhead + " of " + (route.length - 1) + ".";
      return;
    }
    if (motion.matches) {
      setPlayhead(route.length - 1, false);
      status.textContent = "The complete recorded path is shown without animation because reduced motion is enabled.";
      return;
    }
    if (playhead >= route.length - 1) setPlayhead(0, false);
    playing = true;
    updatePlaybackControls();
    status.textContent = "Replaying your recorded path across " + (route.length - 1) + " moves.";
    playbackTimer = window.setTimeout(advancePlayback, 340);
  }

  function trainFromRecordedRoute() {
    if (!model || !complete || mode !== "route") return;
    const result = model.trainFromRoute(route, modelConfig);
    let added = 0;
    result.examples.forEach((example) => {
      const duplicate = learnedExamples.some((stored) => stored.kind === "demonstration" && stored.state === example.state && stored.action === example.action);
      if (!duplicate) {
        learnedExamples.push(example);
        added += 1;
      }
    });
    render();
    learningStatus.textContent = added > 0
      ? "Learned " + added + " move examples from your route. The examples stay in this page's memory. Choose a new start to test a guess."
      : result.examples.length > 0
        ? "This route's move examples are already in the local model. Choose a new start to test a guess."
        : "This route contained no valid neighboring moves to learn.";
    selectButton.focus();
  }

  function beginTestSelection() {
    if (!model || learnedExamples.length === 0) return;
    pausePlayback();
    mode = "select";
    focusCursor = start;
    testStart = null;
    testPosition = null;
    prediction = null;
    render();
    cells[focusCursor].focus();
    learningStatus.textContent = "Choose any open tile as a new start. Arrow keys move focus; press Enter or Space to select it.";
  }

  function describePrediction(result) {
    if (!result) return "No prediction is available.";
    if (result.reason === "at-target") return "This test start is already at the target. Choose another open tile to try a move.";
    if (result.reason === "no-examples") return "The local model has no valid examples yet. Record and learn a route first.";
    if (result.reason === "invalid-position") return "This tile cannot be used as a test start.";
    if (result.reason === "no-nearby-examples") return "The learner has no nearby example for this start. Choose a legal move to teach it, or try another start.";
    if (result.reason === "ambiguous") return "The nearest examples disagree (top vote " + Math.round(result.confidence * 100) + "%). No confident move is suggested; choose a neighbor to teach it.";
    if (result.reason === "blocked") return "The learner's top vote points at a wall or board edge. No safe move is suggested; choose a legal neighbor to correct it.";
    const corrected = result.reason === "corrected-example";
    const label = corrected ? "After your correction, the learner recalls this exact state: " : "The learner suggests ";
    const confidence = corrected ? " (saved exact-state correction)." : " (" + Math.round(result.confidence * 100) + "% vote confidence).";
    return label + "move " + result.action + " to " + coordinates(result.next) + confidence + " Follow it or choose a different neighbor to compare.";
  }

  function selectTestStart(index) {
    if (mode !== "select" || !isOpen(index)) return;
    mode = "testing";
    testStart = index;
    testPosition = index;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    render();
    cells[index].focus();
    learningStatus.textContent = describePrediction(prediction);
  }

  function testMoveTo(next, focus = false) {
    if (mode !== "testing" || !isOpen(next)) return;
    if (testPosition === goal) {
      learningStatus.textContent = "This test start is already at the target. Choose another open tile to try a move.";
      return;
    }
    const actualAction = actionBetween(testPosition, next);
    if (!actualAction) {
      learningStatus.textContent = "Move one neighboring open tile at a time.";
      return;
    }

    const previousPosition = testPosition;
    const previousPrediction = prediction;
    const matched = Boolean(previousPrediction && previousPrediction.next === next && previousPrediction.action === actualAction);
    if (matched) {
      matches += 1;
    } else {
      learnedExamples.push({ state: previousPosition, action: actualAction, kind: "correction" });
    }
    testPosition = next;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    render();
    if (focus) cells[next].focus();

    if (matched) {
      learningStatus.textContent = "Match: the move you chose agrees with the learner's suggestion. " + describePrediction(prediction);
    } else if (previousPrediction && previousPrediction.action) {
      learningStatus.textContent = "Correction saved: it suggested " + previousPrediction.action + ", and you chose " + actualAction + ". Retry this start to see the corrected move. " + describePrediction(prediction);
    } else {
      learningStatus.textContent = "Teaching example saved: the learner had no safe guess, and you chose " + actualAction + ". Retry this start to test it. " + describePrediction(prediction);
    }
  }

  function retryTestStart() {
    if (mode !== "testing" || testStart === null) return;
    testPosition = testStart;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    render();
    cells[testPosition].focus();
    learningStatus.textContent = describePrediction(prediction);
  }

  function chooseAnotherTestStart() {
    if (mode !== "testing") return;
    mode = "select";
    focusCursor = testPosition;
    testPosition = null;
    prediction = null;
    render();
    cells[focusCursor].focus();
    learningStatus.textContent = "Choose another open tile to test. Your route, examples, corrections, and match count remain in page memory.";
  }

  function returnToRoute() {
    if (mode === "route") return;
    pausePlayback();
    mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    render();
    cells[player].focus();
    learningStatus.textContent = "Back to the recorded route. Its playback controls are available; the local model remains trained.";
  }

  function clearLocalLearning() {
    learnedExamples.splice(0, learnedExamples.length);
    matches = 0;
    if (mode !== "route") mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    focusCursor = player;
    render();
    learningStatus.textContent = "Local examples and comparison counts cleared. Your recorded route and replay remain available.";
    trainButton.focus();
  }

  function reset() {
    pausePlayback();
    route.splice(0, route.length, start);
    player = start;
    complete = false;
    playhead = 0;
    testStart = null;
    testPosition = null;
    prediction = null;
    mode = "route";
    focusCursor = start;
    clearShadowTrail();
    render();
    cells[start].focus();
    status.textContent = "Route reset. Your local learning examples remain until you clear them.";
    learningStatus.textContent = learnedExamples.length > 0
      ? "The board is ready for another route. Previously learned examples stay in page memory."
      : model
        ? "Starting at the left edge. Reach the target, then teach the learner from your recorded moves."
        : "Local learning is unavailable because its model script did not load. Route recording and replay remain available.";
  }

  function moveTestFocus(action) {
    const next = neighbor(focusCursor, action);
    if (next === null) return;
    focusCursor = next;
    render();
    cells[focusCursor].focus();
  }

  function handleGridKeydown(event) {
    const action = movement[event.key];
    if (!action) return;
    event.preventDefault();
    if (mode === "select") {
      moveTestFocus(action);
      return;
    }
    if (mode === "testing") {
      const next = neighbor(testPosition, action);
      if (next === null) {
        learningStatus.textContent = "That direction is blocked or outside the board. Choose another neighboring tile.";
        return;
      }
      testMoveTo(next, true);
      return;
    }
    const next = neighbor(player, action);
    if (next === null) {
      status.textContent = "That direction is blocked by a wall or the board edge. Choose an open neighbor.";
      return;
    }
    moveTo(next, true);
  }

  function setPlayheadFromInput() {
    const requestedStep = Number(progress.value);
    pausePlayback();
    setPlayhead(requestedStep, false);
  }

  function onMotionPreferenceChange(event) {
    if (event.matches && playing) {
      pausePlayback();
      setPlayhead(route.length - 1, false);
      status.textContent = "The complete recorded path is shown without animation because reduced motion is enabled.";
    }
  }

  for (let index = 0; index < rows * columns; index += 1) makeCell(index);
  grid.addEventListener("keydown", handleGridKeydown);
  progress.addEventListener("input", setPlayheadFromInput);
  progress.addEventListener("change", () => {
    if (complete) status.textContent = "Showing the recorded route through move " + playhead + " of " + (route.length - 1) + ".";
  });
  previousButton.addEventListener("click", () => stepPlayback(-1));
  nextButton.addEventListener("click", () => stepPlayback(1));
  playButton.addEventListener("click", playPlayback);
  resetButton.addEventListener("click", reset);
  trainButton.addEventListener("click", trainFromRecordedRoute);
  selectButton.addEventListener("click", beginTestSelection);
  followButton.addEventListener("click", () => {
    if (prediction && prediction.next !== null) testMoveTo(prediction.next, true);
  });
  retryButton.addEventListener("click", retryTestStart);
  anotherButton.addEventListener("click", chooseAnotherTestStart);
  returnButton.addEventListener("click", returnToRoute);
  clearButton.addEventListener("click", clearLocalLearning);
  motion.addEventListener("change", onMotionPreferenceChange);

  render();
  if (!model) learningStatus.textContent = "Local learning is unavailable because its model script did not load. Route recording and replay remain available.";
  grid.hidden = false;
  help.hidden = false;
  fallback.hidden = true;
  controls.hidden = false;
})();

// Modified by: OpenAI-Codex
