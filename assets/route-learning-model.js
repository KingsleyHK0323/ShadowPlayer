(function (root, factory) {
  "use strict";
  const model = factory();
  if (typeof module === "object" && module.exports) module.exports = model;
  if (root) root.RouteLearningModel = model;
})(typeof globalThis === "object" ? globalThis : this, function () {
  "use strict";

  const ACTIONS = Object.freeze(["up", "right", "down", "left"]);
  const ACTIONS_BY_DELTA = Object.freeze({
    "-1,0": "up",
    "0,1": "right",
    "1,0": "down",
    "0,-1": "left",
  });
  const DELTAS = Object.freeze({
    up: Object.freeze([-1, 0]),
    right: Object.freeze([0, 1]),
    down: Object.freeze([1, 0]),
    left: Object.freeze([0, -1]),
  });
  const DEMO_SNAPSHOT_TYPE = "shadowplayer-route-demo";
  const MAX_ROUTE_STEPS = 256;
  const MAX_EXAMPLES = 256;
  const MAX_MATCHES = 1000000;

  function hasExactKeys(value, keys) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const actual = Object.keys(value);
    return actual.length === keys.length && keys.every((key) => Object.hasOwn(value, key));
  }

  function validConfig(config) {
    return Boolean(config && Number.isInteger(config.rows) && config.rows > 0 && Number.isInteger(config.columns) && config.columns > 0);
  }

  function validIndex(index, config) {
    return validConfig(config) && Number.isInteger(index) && index >= 0 && index < config.rows * config.columns;
  }

  function isOpen(index, config) {
    if (!validIndex(index, config)) return false;
    return !new Set(config.walls || []).has(index);
  }

  function actionBetween(from, to, config) {
    if (!isOpen(from, config) || !isOpen(to, config)) return null;
    const fromRow = Math.floor(from / config.columns);
    const fromColumn = from % config.columns;
    const toRow = Math.floor(to / config.columns);
    const toColumn = to % config.columns;
    return ACTIONS_BY_DELTA[(toRow - fromRow) + "," + (toColumn - fromColumn)] || null;
  }

  function applyAction(index, action, config) {
    if (!isOpen(index, config) || typeof action !== "string" || !Object.hasOwn(DELTAS, action)) return null;
    const [rowDelta, columnDelta] = DELTAS[action];
    const row = Math.floor(index / config.columns) + rowDelta;
    const column = index % config.columns + columnDelta;
    if (row < 0 || row >= config.rows || column < 0 || column >= config.columns) return null;
    const next = row * config.columns + column;
    return isOpen(next, config) ? next : null;
  }

  function features(index, config) {
    if (!isOpen(index, config) || !validIndex(config.goal, config)) return null;
    const row = Math.floor(index / config.columns);
    const column = index % config.columns;
    const goalRow = Math.floor(config.goal / config.columns);
    const goalColumn = config.goal % config.columns;
    return [
      row / Math.max(1, config.rows - 1),
      column / Math.max(1, config.columns - 1),
      (goalRow - row) / Math.max(1, config.rows - 1),
      (goalColumn - column) / Math.max(1, config.columns - 1),
    ];
  }

  function trainFromRoute(route, config) {
    if (!validConfig(config) || !Array.isArray(route)) return { examples: [], rejectedTransitions: Array.isArray(route) ? 0 : 1 };
    if (route.length > MAX_ROUTE_STEPS) return { examples: [], rejectedTransitions: route.length - 1 };
    const examples = [];
    let rejectedTransitions = 0;
    for (let index = 0; index + 1 < route.length; index += 1) {
      const from = route[index];
      const to = route[index + 1];
      if (from === config.goal) {
        rejectedTransitions += 1;
        continue;
      }
      const action = actionBetween(from, to, config);
      if (!action) {
        rejectedTransitions += 1;
        continue;
      }
      examples.push({ state: from, action, kind: "demonstration" });
    }
    return { examples, rejectedTransitions };
  }

  function predict(position, examples, config) {
    if (!validConfig(config) || !isOpen(position, config)) return { action: null, next: null, confidence: 0, reason: "invalid-position", neighbors: 0, sampleStates: [] };
    if (position === config.goal) return { action: null, next: null, confidence: 0, reason: "at-target", neighbors: 0, sampleStates: [] };
    if (!Array.isArray(examples) || examples.length === 0) return { action: null, next: null, confidence: 0, reason: "no-examples", neighbors: 0, sampleStates: [] };

    const query = features(position, config);
    const validExamples = examples.filter((example) => example && isOpen(example.state, config) && example.state !== config.goal && typeof example.action === "string" && Object.hasOwn(DELTAS, example.action));
    if (validExamples.length === 0) return { action: null, next: null, confidence: 0, reason: "no-examples", neighbors: 0, sampleStates: [] };

    for (let index = validExamples.length - 1; index >= 0; index -= 1) {
      const example = validExamples[index];
      if (example.kind === "correction" && distance(query, features(example.state, config)) < 0.0001) {
        const next = applyAction(position, example.action, config);
        if (next !== null) return { action: example.action, next, confidence: 1, reason: "corrected-example", neighbors: 1, sampleStates: [example.state] };
      }
    }

    const nearest = validExamples.map((example) => ({
      example,
      distance: distance(query, features(example.state, config)),
    })).sort((left, right) => left.distance - right.distance).slice(0, 3);
    if (nearest.length === 0 || nearest[0].distance > 0.9) return { action: null, next: null, confidence: 0, reason: "no-nearby-examples", neighbors: nearest.length, sampleStates: [] };

    const sampleStates = [...new Set(nearest.map(({ example }) => example.state))];

    const votes = new Map();
    nearest.forEach(({ example, distance: sampleDistance }) => {
      const weight = 1 / (sampleDistance + 0.08);
      votes.set(example.action, (votes.get(example.action) || 0) + weight);
    });
    const ranked = [...votes.entries()].sort((left, right) => right[1] - left[1]);
    const total = ranked.reduce((sum, entry) => sum + entry[1], 0);
    const [action, winningWeight] = ranked[0];
    const confidence = total > 0 ? winningWeight / total : 0;
    if (confidence < 0.58) return { action: null, next: null, confidence, reason: "ambiguous", neighbors: nearest.length, sampleStates };

    const next = applyAction(position, action, config);
    if (next === null) return { action, next: null, confidence, reason: "blocked", neighbors: nearest.length, sampleStates };
    return { action, next, confidence, reason: "predicted", neighbors: nearest.length, sampleStates };
  }

  function createDemoSnapshot(route, examples, matches, config) {
    if (!validConfig(config) || !Array.isArray(route) || !Array.isArray(examples)) return null;
    const walls = [...new Set(config.walls || [])].sort((left, right) => left - right);
    const candidate = {
      schemaVersion: 1,
      type: DEMO_SNAPSHOT_TYPE,
      board: { rows: config.rows, columns: config.columns, start: config.start, goal: config.goal, walls },
      route: [...route],
      examples: examples.map((example) => ({ state: example?.state, action: example?.action, kind: example?.kind })),
      matches,
    };
    return validateDemoSnapshot(candidate, config) ? candidate : null;
  }

  function validateDemoSnapshot(value, config) {
    if (!validConfig(config) || !hasExactKeys(value, ["schemaVersion", "type", "board", "route", "examples", "matches"])) return null;
    if (value.schemaVersion !== 1 || value.type !== DEMO_SNAPSHOT_TYPE) return null;
    if (!hasExactKeys(value.board, ["rows", "columns", "start", "goal", "walls"])) return null;
    const expectedWalls = [...new Set(config.walls || [])].sort((left, right) => left - right);
    if (value.board.rows !== config.rows || value.board.columns !== config.columns || value.board.start !== config.start || value.board.goal !== config.goal) return null;
    if (!Array.isArray(value.board.walls) || value.board.walls.length !== expectedWalls.length || value.board.walls.some((wall, index) => wall !== expectedWalls[index])) return null;
    if (!Array.isArray(value.route) || value.route.length < 1 || value.route.length > MAX_ROUTE_STEPS || value.route[0] !== config.start) return null;
    for (let index = 0; index < value.route.length; index += 1) {
      if (!isOpen(value.route[index], config)) return null;
      if (index > 0 && !actionBetween(value.route[index - 1], value.route[index], config)) return null;
      if (value.route[index] === config.goal && index < value.route.length - 1) return null;
    }
    if (!Array.isArray(value.examples) || value.examples.length > MAX_EXAMPLES) return null;
    const examples = [];
    for (const example of value.examples) {
      if (!hasExactKeys(example, ["state", "action", "kind"])) return null;
      if (!isOpen(example.state, config) || example.state === config.goal || typeof example.action !== "string" || !Object.hasOwn(DELTAS, example.action) || !["demonstration", "correction"].includes(example.kind)) return null;
      if (applyAction(example.state, example.action, config) === null) return null;
      examples.push({ state: example.state, action: example.action, kind: example.kind });
    }
    if (!Number.isInteger(value.matches) || value.matches < 0 || value.matches > MAX_MATCHES) return null;
    return { route: [...value.route], examples, matches: value.matches };
  }

  function distance(left, right) {
    if (!left || !right) return Number.POSITIVE_INFINITY;
    return Math.sqrt(left.reduce((sum, value, index) => sum + (value - right[index]) ** 2, 0));
  }

  return Object.freeze({ ACTIONS, MAX_EXAMPLES, MAX_MATCHES, MAX_ROUTE_STEPS, actionBetween, applyAction, createDemoSnapshot, features, isOpen, predict, trainFromRoute, validateDemoSnapshot });
});

// Modified by: OpenAI-Codex
// Updated by: OpenAI-Codex_Board47
// Modified by: OpenAI-Codex_UXWeb
