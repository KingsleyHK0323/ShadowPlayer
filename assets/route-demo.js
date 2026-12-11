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

  const t = (key, params = {}) => window.shadowPlayerI18n?.t(key, params) ?? key.replace(/\{([a-zA-Z][\w]*)\}/g, (_, name) => String(params[name] ?? `{${name}}`));
  let lastRouteStatus = null;
  let lastLearningStatus = null;
  function setRouteStatus(key, params = {}) {
    lastRouteStatus = { key, params };
    status.textContent = t(key, params);
  }
  function setLearningStatus(key, params = {}) {
    lastLearningStatus = { key, params };
    learningStatus.textContent = t(key, params);
  }
  function setPredictionStatus() {
    lastLearningStatus = { prediction: true };
    learningStatus.textContent = describePrediction(prediction);
  }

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
    return t("row {row}, column {column}", { row: Math.floor(index / columns) + 1, column: index % columns + 1 });
  }

  function actionLabel(action) {
    const keys = { up: "Upward", right: "Right", down: "Down", left: "Left" };
    return t(keys[action] || action);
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
      cell.setAttribute("aria-label", t("Blocked tile, row {row}, column {column}", { row: row + 1, column: column + 1 }));
    } else {
      cell.setAttribute("aria-label", t("Open tile, row {row}, column {column}", { row: row + 1, column: column + 1 }));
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
      ? t("Move {move} of {max}", { move: playhead, max })
      : complete ? t("Return to route mode to use recorded-path playback") : t("Record a route to enable playback"));
    progressValue.textContent = complete
      ? t("Move {move} of {max}", { move: playhead, max })
      : t("Record a route to enable step-by-step playback.");
    previousButton.disabled = !available || playhead <= 0;
    nextButton.disabled = !available || playhead >= max;
    playButton.disabled = !available;
    resetButton.disabled = mode !== "route";
    playButton.textContent = playing
      ? t("Pause shadow trail")
      : playhead >= max && complete
        ? t("Replay shadow trail")
        : t("Play shadow trail");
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
      ? t("Choose a test start. Use arrow keys to move among open tiles, then press Enter or Space.")
      : mode === "testing"
        ? t("Test board. Use arrow keys or select a neighboring open tile to compare the learner's suggestion.")
        : t("Recorded route board, five rows by six columns. Use arrow keys or choose a neighboring tile."));
    if (mode === "select") {
      help.textContent = t("Choose any open tile for a new test start. Use arrow keys to move focus, then Enter or Space, or tap a tile.");
    } else if (mode === "testing") {
      help.textContent = t("The dashed cyan tile is the learner's suggestion. Follow it or choose another neighboring open tile to compare and correct.");
    } else {
      help.textContent = t("Use the arrow keys to move one tile at a time. Mouse and touch can select any neighboring open tile.");
    }
    updateLearningStats();
  }

  function render() {
    const visited = new Set(route);
    const current = mode === "select" ? focusCursor : mode === "testing" ? testPosition : player;
    cells.forEach((cell, index) => {
      if (walls.has(index)) {
        const row = Math.floor(index / columns) + 1;
        const column = index % columns + 1;
        cell.setAttribute("aria-label", t("Blocked tile, row {row}, column {column}", { row, column }));
        return;
      }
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
        if (index === start) roles.push(t("Recorded route start"));
        if (index === goal) roles.push(t("Target"));
        if (mode === "route" && index === player) roles.push(t("Recorded route position"));
        if (mode === "testing" && index === testStart) roles.push(t("Test start"));
        if (isTestPosition) roles.push(t("Current test position"));
        if (isSuggested) roles.push(t("Suggested next move"));
        if (roles.length === 0) roles.push(t("Open tile"));
        cell.setAttribute("aria-label", roles.join(", ") + ", " + t("row {row}, column {column}", { row, column }));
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
      setRouteStatus("Move one neighboring tile at a time.");
      return;
    }
    if (!isOpen(next)) {
      setRouteStatus("That tile is blocked. Choose an open neighbor.");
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
      setRouteStatus("Route complete in {moves} moves. Scrub, step, or replay your recorded path; the local learner is separate.", { moves: route.length - 1 });
      setLearningStatus(model
        ? "Route recorded in this page. Learn from it to train a small local move predictor."
        : "Route recorded. Local learning is unavailable because its model script did not load; path replay still works.");
    } else {
      setRouteStatus("Move {moves}. Continue to the target at row 3, column 6.", { moves: route.length - 1 });
    }
    if (focus) cells[next].focus();
  }

  function setPlayhead(value, announce = true) {
    const max = Math.max(0, route.length - 1);
    const numeric = Number(value);
    playhead = Math.max(0, Math.min(max, Math.round(Number.isFinite(numeric) ? numeric : 0)));
    renderShadowTrail();
    updatePlaybackControls();
    if (announce) setRouteStatus("Showing the recorded route through move {move} of {max}.", { move: playhead, max });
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
    setRouteStatus("Recorded route replay complete: {moves} moves. This is the path you entered.", { moves: route.length - 1 });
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
    setRouteStatus("Replaying recorded move {move} of {max}.", { move: playhead, max });
    playbackTimer = window.setTimeout(advancePlayback, 340);
  }

  function playPlayback() {
    if (!complete || mode !== "route") return;
    if (playing) {
      pausePlayback();
      setRouteStatus("Replay paused at move {move} of {max}.", { move: playhead, max: route.length - 1 });
      return;
    }
    if (motion.matches) {
      setPlayhead(route.length - 1, false);
      setRouteStatus("The complete recorded path is shown without animation because reduced motion is enabled.");
      return;
    }
    if (playhead >= route.length - 1) setPlayhead(0, false);
    playing = true;
    updatePlaybackControls();
    setRouteStatus("Replaying your recorded path across {moves} moves.", { moves: route.length - 1 });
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
    if (added > 0) setLearningStatus("Learned {count} move examples from your route. The examples stay in this page's memory. Choose a new start to test a guess.", { count: added });
    else if (result.examples.length > 0) setLearningStatus("This route's move examples are already in the local model. Choose a new start to test a guess.");
    else setLearningStatus("This route contained no valid neighboring moves to learn.");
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
    setLearningStatus("Choose any open tile as a new start. Arrow keys move focus; press Enter or Space to select it.");
  }

  function describePrediction(result) {
    if (!result) return t("No prediction is available.");
    if (result.reason === "at-target") return t("This test start is already at the target. Choose another open tile to try a move.");
    if (result.reason === "no-examples") return t("The local model has no valid examples yet. Record and learn a route first.");
    if (result.reason === "invalid-position") return t("This tile cannot be used as a test start.");
    if (result.reason === "no-nearby-examples") return t("The learner has no nearby example for this start. Choose a legal move to teach it, or try another start.");
    if (result.reason === "ambiguous") return t("The nearest examples disagree (top vote {confidence}%). No confident move is suggested; choose a neighbor to teach it.", { confidence: Math.round(result.confidence * 100) });
    if (result.reason === "blocked") return t("The learner's top vote points at a wall or board edge. No safe move is suggested; choose a legal neighbor.");
    const corrected = result.reason === "corrected-example";
    if (corrected) return t("After your correction, the learner recalls this exact state: move {action} to {coordinates} (saved exact-state correction). Follow it or choose a different neighbor to compare.", { action: actionLabel(result.action), coordinates: coordinates(result.next) });
    return t("The learner suggests move {action} to {coordinates} ({confidence}% vote confidence). Follow it or choose a different neighbor to compare.", { action: actionLabel(result.action), coordinates: coordinates(result.next), confidence: Math.round(result.confidence * 100) });
  }

  function selectTestStart(index) {
    if (mode !== "select" || !isOpen(index)) return;
    mode = "testing";
    testStart = index;
    testPosition = index;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    render();
    cells[index].focus();
    setPredictionStatus();
  }

  function testMoveTo(next, focus = false) {
    if (mode !== "testing" || !isOpen(next)) return;
    if (testPosition === goal) {
      setLearningStatus("This test start is already at the target. Choose another open tile to try a move.");
      return;
    }
    const actualAction = actionBetween(testPosition, next);
    if (!actualAction) {
      setLearningStatus("Move one neighboring tile at a time.");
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
      setLearningStatus("Match: the move you chose agrees with the learner's suggestion. {prediction}", { prediction: describePrediction(prediction) });
    } else if (previousPrediction && previousPrediction.action) {
      setLearningStatus("Correction saved: it suggested {suggested}, and you chose {chosen}. Retry this start to see the corrected move. {prediction}", { suggested: actionLabel(previousPrediction.action), chosen: actionLabel(actualAction), prediction: describePrediction(prediction) });
    } else {
      setLearningStatus("Teaching example saved: the learner had no safe guess, and you chose {chosen}. Retry this start to test it. {prediction}", { chosen: actionLabel(actualAction), prediction: describePrediction(prediction) });
    }
  }

  function retryTestStart() {
    if (mode !== "testing" || testStart === null) return;
    testPosition = testStart;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    render();
    cells[testPosition].focus();
    setPredictionStatus();
  }

  function chooseAnotherTestStart() {
    if (mode !== "testing") return;
    mode = "select";
    focusCursor = testPosition;
    testPosition = null;
    prediction = null;
    render();
    cells[focusCursor].focus();
    setLearningStatus("Choose another open tile to test. Your route, examples, corrections, and match count remain in page memory.");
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
    setLearningStatus("Back to the recorded route. Its playback controls are available; the local model remains trained.");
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
    setLearningStatus("Local examples and comparison counts cleared. Your recorded route and replay remain available.");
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
    setRouteStatus("Route reset. Your local learning examples remain until you clear them.");
    setLearningStatus(learnedExamples.length > 0
      ? "The board is ready for another route. Previously learned examples stay in page memory."
      : model
        ? "Starting at the left edge. Reach the target, then teach the learner from your recorded moves."
        : "Local learning is unavailable because its model script did not load. Route recording and replay remain available.");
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
        setLearningStatus("That direction is blocked or outside the board. Choose another neighboring tile.");
        return;
      }
      testMoveTo(next, true);
      return;
    }
    const next = neighbor(player, action);
    if (next === null) {
      setRouteStatus("That direction is blocked by a wall or the board edge. Choose an open neighbor.");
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
      setRouteStatus("The complete recorded path is shown without animation because reduced motion is enabled.");
    }
  }

  for (let index = 0; index < rows * columns; index += 1) makeCell(index);
  grid.addEventListener("keydown", handleGridKeydown);
  progress.addEventListener("input", setPlayheadFromInput);
  progress.addEventListener("change", () => {
    if (complete) setRouteStatus("Showing the recorded route through move {move} of {max}.", { move: playhead, max: route.length - 1 });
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
  window.addEventListener("shadowplayer:localechange", () => {
    render();
    if (lastRouteStatus) status.textContent = t(lastRouteStatus.key, lastRouteStatus.params);
    if (lastLearningStatus?.prediction) learningStatus.textContent = describePrediction(prediction);
    else if (lastLearningStatus) learningStatus.textContent = t(lastLearningStatus.key, lastLearningStatus.params);
  });

  render();
  if (!model) setLearningStatus("Local learning is unavailable because its model script did not load. Route recording and replay remain available.");
  grid.hidden = false;
  help.hidden = false;
  fallback.hidden = true;
  controls.hidden = false;
})();

// Modified by: OpenAI-Codex
