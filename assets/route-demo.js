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
  const exampleButton = root.querySelector("[data-route-example]");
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
  const routeDemoNote = root.querySelector(".route-demo-note");
  const routeLearningNote = root.querySelector(".route-learning-note");
  const learning = root.querySelector(".route-learning");
  const learningActions = root.querySelector(".route-learning-actions");
  const boardPanel = root.querySelector(".route-board-panel");
  const required = [grid, help, fallback, controls, status, resetButton, exampleButton, previousButton, playButton, nextButton, progress, progressValue, trainButton, selectButton, followButton, retryButton, anotherButton, returnButton, clearButton, learningStatus, demoCount, correctionCount, matchCount, routeDemoNote, routeLearningNote, learning, learningActions, boardPanel];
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
  const maxRouteSteps = model?.MAX_ROUTE_STEPS ?? 256;
  const maxExamples = model?.MAX_EXAMPLES ?? 256;
  const maxMatches = model?.MAX_MATCHES ?? 1000000;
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
  let lastComparison = null;
  let stateRevision = 0;
  let importPending = false;
  const exampleRoute = Object.freeze([12, 13, 19, 25, 26, 27, 28, 29, 23, 17]);

  const journeySteps = [
    { id: "record", label: "Record a route", hint: "Record moves to the target on the board." },
    { id: "learn", label: "Learn from this route", hint: "Train the local learner from your recorded route." },
    { id: "select", label: "Choose a test start", hint: "Choose a start tile for a local prediction." },
    { id: "compare", label: "Compare and correct", hint: "Follow the suggestion or choose a different legal move." },
  ];

  function createElement(tag, className, text = "") {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  }

  const journey = createElement("ol", "route-learning-journey");
  journey.dataset.routeLearningJourney = "";
  journey.setAttribute("aria-label", t("Learning steps"));
  const journeyItems = journeySteps.map((step) => {
    const item = createElement("li", "route-learning-step", t(step.label));
    item.dataset.routeLearningStep = step.id;
    journey.append(item);
    return item;
  });
  const journeyHint = createElement("p", "route-learning-next");
  journeyHint.dataset.routeLearningNext = "";
  const stats = learning.querySelector(".route-learning-stats");
  learning.insertBefore(journey, stats);
  learning.insertBefore(journeyHint, stats);
  const matchesNote = createElement("p", "route-learning-match-note", t("Matches count only moves that agree with the prediction shown before your choice."));
  learning.insertBefore(matchesNote, learningActions);

  const boardLegend = createElement("ul", "route-board-legend");
  boardLegend.dataset.routeBoardLegend = "";
  const boardLegendLabels = [];
  [
    ["route", "Observed route"],
    ["sample", "Reference examples used"],
    ["suggestion", "Current suggestion"],
    ["choice", "Your latest choice"],
  ].forEach(([kind, label]) => {
    const item = createElement("li", "route-board-legend-item");
    const marker = createElement("span", `route-board-key route-board-key--${kind}`);
    marker.setAttribute("aria-hidden", "true");
    const text = createElement("span", "", t(label));
    boardLegendLabels.push({ text, label });
    item.append(marker, text);
    boardLegend.append(item);
  });
  boardPanel.insertBefore(boardLegend, help);

  const comparison = createElement("div", "route-comparison");
  comparison.dataset.routeComparison = "";
  comparison.hidden = true;
  comparison.setAttribute("role", "group");
  comparison.setAttribute("aria-label", t("Move comparison"));
  const comparisonHeading = createElement("h4", "route-comparison-heading", t("Move comparison"));
  const suggestionLine = createElement("p", "route-comparison-line");
  const suggestionLabel = createElement("span", "route-comparison-label", t("Original suggestion"));
  const suggestionValue = createElement("strong", "route-comparison-value");
  suggestionValue.dataset.routeOriginalSuggestion = "";
  suggestionLine.append(suggestionLabel, suggestionValue);
  const choiceLine = createElement("p", "route-comparison-line");
  const choiceLabel = createElement("span", "route-comparison-label", t("My choice"));
  const choiceValue = createElement("strong", "route-comparison-value");
  choiceValue.dataset.routeMyChoice = "";
  choiceLine.append(choiceLabel, choiceValue);
  comparison.append(comparisonHeading, suggestionLine, choiceLine);
  learning.insertBefore(comparison, learningStatus);

  const dataTools = createElement("div", "route-data-tools");
  dataTools.dataset.routeDataTools = "";
  const exportButton = createElement("button", "btn btn--secondary route-data-button", t("Export demo JSON"));
  exportButton.type = "button";
  exportButton.dataset.routeExport = "";
  const importButton = createElement("button", "btn btn--secondary route-data-button", t("Import demo JSON"));
  importButton.type = "button";
  importButton.dataset.routeImport = "";
  const clearAllButton = createElement("button", "btn btn--secondary route-data-button", t("Clear all demo data"));
  clearAllButton.type = "button";
  clearAllButton.dataset.routeClearAll = "";
  const importFile = document.createElement("input");
  importFile.type = "file";
  importFile.accept = ".json,application/json";
  importFile.hidden = true;
  importFile.dataset.routeImportFile = "";
  importFile.id = "route-demo-import-file";
  importButton.setAttribute("aria-controls", importFile.id);
  const privacyNote = createElement("p", "route-data-note", t("Only the JSON file you choose is read. Demo data is not sent to a server."));
  privacyNote.id = "route-demo-data-note";
  exportButton.setAttribute("aria-describedby", privacyNote.id);
  importButton.setAttribute("aria-describedby", privacyNote.id);
  dataTools.append(exportButton, importButton, clearAllButton, importFile, privacyNote);
  learningActions.insertAdjacentElement("afterend", dataTools);
  routeLearningNote.textContent = t("This demo stays in page memory only. It is not saved to device storage, and leaving or reloading may discard it. Export JSON if you want a copy.");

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

  function currentJourneyIndex() {
    if (mode === "testing") return 3;
    if (learnedExamples.length > 0) return 2;
    if (complete) return 1;
    return 0;
  }

  function updateLearningJourney() {
    const activeIndex = currentJourneyIndex();
    journeyItems.forEach((item, index) => {
      item.dataset.state = index < activeIndex ? "complete" : index === activeIndex ? "current" : "upcoming";
      if (index === activeIndex) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
      item.textContent = t(journeySteps[index].label);
    });
    journeyHint.textContent = t(journeySteps[activeIndex].hint);
    [grid, trainButton, selectButton, followButton, journeyHint].forEach((element) => {
      element.classList.remove("is-next-step");
      delete element.dataset.nextAction;
    });
    const nextTarget = activeIndex === 0
      ? grid
      : activeIndex === 1
        ? trainButton
        : activeIndex === 2
          ? selectButton
          : prediction && prediction.next !== null
            ? followButton
            : grid;
    const availableTarget = nextTarget.disabled || nextTarget.hidden ? journeyHint : nextTarget;
    availableTarget.classList.add("is-next-step");
    availableTarget.dataset.nextAction = journeySteps[activeIndex].id;
  }

  function updateComparison() {
    comparison.hidden = !lastComparison;
    if (!lastComparison) return;
    suggestionValue.textContent = lastComparison.suggested ? actionLabel(lastComparison.suggested) : t("No safe suggestion");
    choiceValue.textContent = actionLabel(lastComparison.chosen);
    comparison.dataset.result = lastComparison.matched ? "matched" : "different";
  }

  function updateDataTools() {
    const hasData = hasDemoData();
    exportButton.disabled = !hasData || !model || typeof model.createDemoSnapshot !== "function";
    clearAllButton.disabled = !hasData;
    exampleButton.disabled = !canLoadExample();
    importButton.disabled = importPending || !model || typeof model.validateDemoSnapshot !== "function";
    importButton.setAttribute("aria-busy", String(importPending));
  }

  function hasDemoData() {
    return route.length > 1 || learnedExamples.length > 0 || matches > 0;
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
    journey.setAttribute("aria-label", t("Learning steps"));
    comparison.setAttribute("aria-label", t("Move comparison"));
    exportButton.textContent = t("Export demo JSON");
    importButton.textContent = t("Import demo JSON");
    clearAllButton.textContent = t("Clear all demo data");
    boardLegendLabels.forEach(({ text, label }) => { text.textContent = t(label); });
    comparisonHeading.textContent = t("Move comparison");
    suggestionLabel.textContent = t("Original suggestion");
    choiceLabel.textContent = t("My choice");
    privacyNote.textContent = t("Only the JSON file you choose is read. Demo data is not sent to a server.");
    routeLearningNote.textContent = t("This demo stays in page memory only. It is not saved to device storage, and leaving or reloading may discard it. Export JSON if you want a copy.");
    matchesNote.textContent = t("Matches count only moves that agree with the prediction shown before your choice.");
    updateLearningStats();
    updateLearningJourney();
    updateComparison();
    updateDataTools();
  }

  function render() {
    const visited = new Set(route);
    const current = mode === "select" ? focusCursor : mode === "testing" ? testPosition : player;
    const referenceSamples = new Set(mode === "testing" && Array.isArray(prediction?.sampleStates) ? prediction.sampleStates : []);
    cells.forEach((cell, index) => {
      if (walls.has(index)) {
        const row = Math.floor(index / columns) + 1;
        const column = index % columns + 1;
        cell.setAttribute("aria-label", t("Blocked tile, row {row}, column {column}", { row, column }));
        return;
      }
      const isTestPosition = mode === "testing" && index === testPosition;
      const isSuggested = mode === "testing" && prediction && prediction.next === index;
      const isReferenceSample = mode === "testing" && referenceSamples.has(index);
      const isCorrectionChoice = mode === "testing" && lastComparison && lastComparison.chosenIndex === index;
      cell.classList.toggle("is-start", index === start);
      cell.classList.toggle("is-goal", index === goal);
      cell.classList.toggle("is-path", visited.has(index));
      cell.classList.toggle("is-player", mode === "route" && index === player);
      cell.classList.toggle("is-test-position", isTestPosition);
      cell.classList.toggle("is-test-start", mode === "testing" && index === testStart);
      cell.classList.toggle("is-predicted", Boolean(isSuggested));
      cell.classList.toggle("is-reference-sample", isReferenceSample);
      cell.classList.toggle("is-correction-choice", Boolean(isCorrectionChoice));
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
        if (isReferenceSample) roles.push(t("Reference sample"));
        if (isCorrectionChoice) roles.push(t("Your correction"));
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
    if (route.length >= maxRouteSteps) {
      setRouteStatus("The recorded route reached its 256-step limit. Export or reset it before adding more moves.");
      return;
    }

    clearShadowTrail();
    stateRevision += 1;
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

  function canLoadExample() {
    return Boolean(model) && !hasDemoData() && lastComparison === null &&
      mode === "route" && !playing && !importPending && route.length === 1 && player === start;
  }

  function loadExampleRoute() {
    if (!canLoadExample() || exampleRoute[0] !== start ||
        exampleRoute[exampleRoute.length - 1] !== goal || exampleRoute.length > maxRouteSteps) return;
    for (let i = 1; i < exampleRoute.length; i += 1) {
      const from = exampleRoute[i - 1];
      const to = exampleRoute[i];
      const action = actionBetween(from, to);
      if (!action || neighbor(from, action) !== to || (to === goal && i !== exampleRoute.length - 1)) return;
    }
    for (const next of exampleRoute.slice(1)) moveTo(next);
    if (complete && !trainButton.disabled) trainButton.focus();
  }

  function setPlayhead(value, announce = true) {
    stateRevision += 1;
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
    stateRevision += 1;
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
    stateRevision += 1;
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
    const additions = result.examples.filter((example) => {
      const duplicate = learnedExamples.some((stored) => stored.kind === "demonstration" && stored.state === example.state && stored.action === example.action);
      return !duplicate;
    });
    if (learnedExamples.length + additions.length > maxExamples) {
      setLearningStatus("The local learning limit is 256 examples. Export or clear data before adding more.");
      return;
    }
    stateRevision += 1;
    learnedExamples.push(...additions);
    const added = additions.length;
    render();
    if (added > 0) setLearningStatus("Learned {count} move examples from your route. The examples stay in this page's memory. Choose a new start to test a guess.", { count: added });
    else if (result.examples.length > 0) setLearningStatus("This route's move examples are already in the local model. Choose a new start to test a guess.");
    else setLearningStatus("This route contained no valid neighboring moves to learn.");
    selectButton.focus();
  }

  function beginTestSelection() {
    if (!model || learnedExamples.length === 0) return;
    stateRevision += 1;
    pausePlayback();
    mode = "select";
    focusCursor = start;
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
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
    stateRevision += 1;
    mode = "testing";
    testStart = index;
    testPosition = index;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    lastComparison = null;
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
    if (matched && matches >= maxMatches) {
      setLearningStatus("The match counter reached its export limit. Export this demo before continuing.");
      return;
    }
    if (!matched && learnedExamples.length >= maxExamples) {
      setLearningStatus("The local learning limit is 256 examples. Export or clear data before adding more.");
      return;
    }
    stateRevision += 1;
    if (matched) {
      matches += 1;
    } else {
      learnedExamples.push({ state: previousPosition, action: actualAction, kind: "correction" });
    }
    testPosition = next;
    lastComparison = {
      suggested: previousPrediction?.action || null,
      chosen: actualAction,
      chosenIndex: next,
      matched,
    };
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
    stateRevision += 1;
    testPosition = testStart;
    prediction = model.predict(testPosition, learnedExamples, modelConfig);
    lastComparison = null;
    render();
    cells[testPosition].focus();
    setPredictionStatus();
  }

  function chooseAnotherTestStart() {
    if (mode !== "testing") return;
    stateRevision += 1;
    mode = "select";
    focusCursor = testPosition;
    testPosition = null;
    prediction = null;
    lastComparison = null;
    render();
    cells[focusCursor].focus();
    setLearningStatus("Choose another open tile to test. Your route, examples, corrections, and match count remain in page memory.");
  }

  function returnToRoute() {
    if (mode === "route") return;
    stateRevision += 1;
    pausePlayback();
    mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
    render();
    cells[player].focus();
    setLearningStatus("Back to the recorded route. Its playback controls are available; the local model remains trained.");
  }

  function clearLocalLearning() {
    if (learnedExamples.length === 0 && matches === 0) return;
    if (!window.confirm(t("Clear local learning examples and comparison counts from this page?"))) {
      setLearningStatus("Clear cancelled. Your learning examples and match count were kept.");
      return;
    }
    stateRevision += 1;
    learnedExamples.splice(0, learnedExamples.length);
    matches = 0;
    if (mode !== "route") mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
    focusCursor = player;
    render();
    setLearningStatus("Local examples and comparison counts cleared. Your recorded route and replay remain available.");
    trainButton.focus();
  }

  function exportDemoData() {
    if (!model || typeof model.createDemoSnapshot !== "function") {
      setLearningStatus("Local learning is unavailable because its model script did not load. Route recording and replay remain available.");
      return;
    }
    const snapshot = model.createDemoSnapshot(route, learnedExamples, matches, modelConfig);
    if (!snapshot) {
      setLearningStatus("This demo is too large or invalid to export. Nothing was changed.");
      return;
    }
    const blob = new Blob([JSON.stringify(snapshot, null, 2) + "\n"], { type: "application/json" });
    const objectUrl = URL.createObjectURL(blob);
    const download = document.createElement("a");
    download.href = objectUrl;
    download.download = "shadowplayer-route-demo.json";
    download.hidden = true;
    root.append(download);
    download.click();
    download.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    setLearningStatus("A JSON download was requested. The in-page demo is unchanged.");
  }

  function readSelectedFile(file) {
    if (typeof file.text === "function") return file.text();
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.addEventListener("load", () => resolve(String(reader.result || "")), { once: true });
      reader.addEventListener("error", () => reject(reader.error || new Error("File read failed")), { once: true });
      reader.readAsText(file, "UTF-8");
    });
  }

  function applyDemoSnapshot(snapshot) {
    pausePlayback();
    clearShadowTrail();
    route.splice(0, route.length, ...snapshot.route);
    player = route[route.length - 1];
    complete = player === goal;
    playhead = 0;
    learnedExamples.splice(0, learnedExamples.length, ...snapshot.examples);
    matches = snapshot.matches;
    mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
    focusCursor = player;
    stateRevision += 1;
    render();
    if (complete) renderShadowTrail();
    setRouteStatus(complete
      ? "Route complete in {moves} moves. Scrub, step, or replay your recorded path; the local learner is separate."
      : "Move {moves}. Continue to the target at row 3, column 6.", { moves: route.length - 1 });
    setLearningStatus("Demo data imported into this page. No device storage was changed.");
  }

  async function importDemoData() {
    const file = importFile.files?.[0];
    importFile.value = "";
    if (!file) return;
    if (!model || typeof model.validateDemoSnapshot !== "function") {
      setLearningStatus("The local model is unavailable, so demo JSON cannot be imported right now.");
      return;
    }
    if (!Number.isFinite(file.size) || file.size > 128000) {
      setLearningStatus("Choose a file no larger than 128 KB. Nothing was changed.");
      return;
    }

    const revisionAtStart = stateRevision;
    importPending = true;
    updateDataTools();
    try {
      const text = await readSelectedFile(file);
      if (!root.isConnected) return;
      if (stateRevision !== revisionAtStart) {
        setLearningStatus("The board changed while the file was loading. No data was imported. Choose the file again.");
        return;
      }
      let parsed;
      try {
        parsed = JSON.parse(text);
      } catch {
        setLearningStatus("The JSON file could not be read. Nothing was changed.");
        return;
      }
      const snapshot = model.validateDemoSnapshot(parsed, modelConfig);
      if (!snapshot) {
        setLearningStatus("This file is not a supported route demo. Nothing was changed.");
        return;
      }
      if (hasDemoData() && !window.confirm(t("Replace the current route and learning data with this file?"))) {
        setLearningStatus("Import cancelled. The current route and learning data were kept.");
        return;
      }
      applyDemoSnapshot(snapshot);
    } catch {
      if (root.isConnected) setLearningStatus("The JSON file could not be read. Nothing was changed.");
    } finally {
      importPending = false;
      if (root.isConnected) updateDataTools();
    }
  }

  function clearAllDemoData() {
    if (!hasDemoData()) return;
    if (!window.confirm(t("Clear all route and learning data from this page?"))) {
      setLearningStatus("Clear cancelled. The current route and learning data were kept.");
      return;
    }
    stateRevision += 1;
    pausePlayback();
    clearShadowTrail();
    route.splice(0, route.length, start);
    player = start;
    complete = false;
    playhead = 0;
    learnedExamples.splice(0, learnedExamples.length);
    matches = 0;
    mode = "route";
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
    focusCursor = start;
    render();
    setRouteStatus("Starting at the left edge. Reach the target to enable replay.");
    setLearningStatus("All demo data cleared from this page.");
  }

  function reset() {
    stateRevision += 1;
    pausePlayback();
    route.splice(0, route.length, start);
    player = start;
    complete = false;
    playhead = 0;
    testStart = null;
    testPosition = null;
    prediction = null;
    lastComparison = null;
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
  exampleButton.addEventListener("click", loadExampleRoute);
  trainButton.addEventListener("click", trainFromRecordedRoute);
  selectButton.addEventListener("click", beginTestSelection);
  followButton.addEventListener("click", () => {
    if (prediction && prediction.next !== null) testMoveTo(prediction.next, true);
  });
  retryButton.addEventListener("click", retryTestStart);
  anotherButton.addEventListener("click", chooseAnotherTestStart);
  returnButton.addEventListener("click", returnToRoute);
  clearButton.addEventListener("click", clearLocalLearning);
  exportButton.addEventListener("click", exportDemoData);
  importButton.addEventListener("click", () => {
    if (!importButton.disabled) importFile.click();
  });
  importFile.addEventListener("change", importDemoData);
  clearAllButton.addEventListener("click", clearAllDemoData);
  motion.addEventListener("change", onMotionPreferenceChange);
  window.addEventListener("shadowplayer:localechange", () => {
    exampleButton.textContent = t("Try a nine-move example");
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
// Updated by: OpenAI-Codex_Board47
// Modified by: OpenAI-Codex_UXWeb
// Modified by: OpenAI-Codex_UXJourney03
