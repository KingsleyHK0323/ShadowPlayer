"""Train and evaluate a small imitation-learning baseline on mock JSONL data.

Usage:
    python imitation_learning.py --dataset <grid-demo.jsonl> \
        --holdout-scenario holdout-northwest-6x6 --model-output <model.json>
    python imitation_learning.py --model-input <model.json> \
        --scenario-id holdout-northwest-6x6 --start-x 5 --start-y 5

Only synthetic grid observations and actions from mock_app.py are supported.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from pathlib import Path

from mock_app import (
    GRID_ACTION_DELTAS,
    GRID_DEMONSTRATION_SCHEMA_VERSION,
    GRID_SCENARIOS,
    OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
    OBSTACLE_SCENARIOS,
    verify_demonstration,
)

ACTION_LABELS = ("up", "down", "left", "right")
MODEL_VERSION = "1.0.0"
FEATURE_SPEC = ("relative_goal_x_normalized", "relative_goal_y_normalized", "bias")
OBSTACLE_MODEL_VERSION = "2.0.0"
OBSTACLE_ALGORITHM = "multiclass-softmax-regression-sgd-obstacle-features"
OBSTACLE_LOCAL_OFFSETS = tuple(
    (dx, dy)
    for dy in range(-2, 3)
    for dx in range(-2, 3)
    if (dx, dy) != (0, 0)
)
OBSTACLE_FEATURE_SPEC = (
    "relative_goal_x_normalized",
    "relative_goal_y_normalized",
    "player_x_normalized",
    "player_y_normalized",
    "bias",
    "blocked_up",
    "blocked_down",
    "blocked_left",
    "blocked_right",
    "vertical_barrier_ahead",
    "horizontal_barrier_ahead",
    "nearest_vertical_gap_delta_normalized",
    "nearest_horizontal_gap_delta_normalized",
    "visible_wall_density",
) + tuple(f"local_wall_dx_{dx}_dy_{dy}" for dx, dy in OBSTACLE_LOCAL_OFFSETS)
MAX_ABS_MODEL_WEIGHT = 1_000_000.0


def _features(record: dict) -> list[float]:
    scene = record["scene"]
    position = record["observation"]["position"]
    goal = scene["goal"]
    return [
        (goal["x"] - position["x"]) / (scene["width"] - 1),
        (goal["y"] - position["y"]) / (scene["height"] - 1),
        1.0,
    ]


def _nearest_gap_delta(
    walls: set[tuple[int, int]],
    position: dict,
    goal: dict,
    width: int,
    height: int,
    axis: str,
) -> tuple[float, float]:
    """Describe the closest opening in the first visible wall blocking the goal axis."""
    x, y = position["x"], position["y"]
    if axis == "horizontal":
        destination = goal["x"]
        coordinates = range(x + 1, destination + 1) if destination > x else range(x - 1, destination - 1, -1)
        blocking = [candidate for candidate in coordinates if (candidate, y) in walls]
        if not blocking:
            return 0.0, 0.0
        barrier_x = blocking[0]
        openings = [candidate_y for candidate_y in range(height) if (barrier_x, candidate_y) not in walls]
        closest = min(openings, key=lambda candidate_y: (abs(candidate_y - y), abs(candidate_y - goal["y"])))
        return 1.0, (closest - y) / max(1, height - 1)

    destination = goal["y"]
    coordinates = range(y + 1, destination + 1) if destination > y else range(y - 1, destination - 1, -1)
    blocking = [candidate for candidate in coordinates if (x, candidate) in walls]
    if not blocking:
        return 0.0, 0.0
    barrier_y = blocking[0]
    openings = [candidate_x for candidate_x in range(width) if (candidate_x, barrier_y) not in walls]
    closest = min(openings, key=lambda candidate_x: (abs(candidate_x - x), abs(candidate_x - goal["x"])))
    return 1.0, (closest - x) / max(1, width - 1)


def _obstacle_features(record: dict) -> list[float]:
    """Extract goal, position, and visible-wall features without teacher labels."""
    scene = record["scene"]
    observation = record["observation"]
    position = observation["position"]
    goal = scene["goal"]
    width, height = scene["width"], scene["height"]
    visible_walls = observation.get("visible_walls", scene.get("walls", []))
    walls = {(wall["x"], wall["y"]) for wall in visible_walls}
    x, y = position["x"], position["y"]

    def blocked(dx: int, dy: int) -> float:
        neighbor = (x + dx, y + dy)
        return float(
            not (0 <= neighbor[0] < width and 0 <= neighbor[1] < height)
            or neighbor in walls
        )

    vertical_barrier, vertical_gap_delta = _nearest_gap_delta(
        walls, position, goal, width, height, "horizontal"
    )
    horizontal_barrier, horizontal_gap_delta = _nearest_gap_delta(
        walls, position, goal, width, height, "vertical"
    )
    features = [
        (goal["x"] - x) / max(1, width - 1),
        (goal["y"] - y) / max(1, height - 1),
        x / max(1, width - 1),
        y / max(1, height - 1),
        1.0,
        blocked(0, -1),
        blocked(0, 1),
        blocked(-1, 0),
        blocked(1, 0),
        vertical_barrier,
        horizontal_barrier,
        vertical_gap_delta,
        horizontal_gap_delta,
        len(walls) / (width * height),
    ]
    for dx, dy in OBSTACLE_LOCAL_OFFSETS:
        neighbor = (x + dx, y + dy)
        features.append(
            float(
                not (0 <= neighbor[0] < width and 0 <= neighbor[1] < height)
                or neighbor in walls
            )
        )
    return features


def _features_for_spec(record: dict, feature_spec: tuple[str, ...]) -> list[float]:
    if feature_spec == FEATURE_SPEC:
        return _features(record)
    if feature_spec == OBSTACLE_FEATURE_SPEC:
        return _obstacle_features(record)
    raise ValueError("Unsupported model feature specification.")


def _softmax(scores: list[float]) -> list[float]:
    peak = max(scores)
    exponentials = [math.exp(score - peak) for score in scores]
    total = sum(exponentials)
    return [value / total for value in exponentials]


def _scores(weights: list[list[float]], features: list[float]) -> list[float]:
    return [sum(weight * value for weight, value in zip(row, features)) for row in weights]


def _predict(weights: list[list[float]], features: list[float]) -> str:
    scores = _scores(weights, features)
    return ACTION_LABELS[max(range(len(scores)), key=scores.__getitem__)]


def _train_weights(
    records: list[dict],
    epochs: int,
    seed: int,
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
) -> list[list[float]]:
    weights = [[0.0 for _ in feature_spec] for _ in ACTION_LABELS]
    rng = random.Random(seed)
    learning_rate = 0.12
    l2 = 0.0001
    ordered = list(records)

    for _ in range(epochs):
        rng.shuffle(ordered)
        for record in ordered:
            features = _features_for_spec(record, feature_spec)
            probabilities = _softmax(
                [sum(weight * value for weight, value in zip(row, features)) for row in weights]
            )
            expected = record["action"]["input_event"]
            for class_index, row in enumerate(weights):
                gradient_scale = probabilities[class_index] - (1.0 if ACTION_LABELS[class_index] == expected else 0.0)
                for feature_index, feature_value in enumerate(features):
                    regularization = l2 * row[feature_index] if feature_index < 2 else 0.0
                    row[feature_index] -= learning_rate * (
                        gradient_scale * feature_value + regularization
                    )

    return weights


def _evaluate_action_accuracy(
    weights: list[list[float]],
    records: list[dict],
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
) -> float:
    correct = sum(
        _predict(weights, _features_for_spec(record, feature_spec)) == record["action"]["input_event"]
        for record in records
    )
    return correct / len(records)


def _run_rollout(
    weights: list[list[float]],
    scene: dict,
    start: dict,
    max_steps: int,
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
) -> dict:
    """Run one prediction-only episode and keep every attempted action."""
    width, height = scene["width"], scene["height"]
    goal = scene["goal"]
    position = {"x": start["x"], "y": start["y"]}
    trajectory = []
    visited = set()

    if position == goal:
        return {
            "success": True,
            "status": "already_at_goal",
            "failure_reason": None,
            "final_position": position,
            "trajectory": trajectory,
        }

    for step_number in range(1, max_steps + 1):
        current = (position["x"], position["y"])
        if current in visited:
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "cycle",
                "final_position": position,
                "trajectory": trajectory,
            }
        visited.add(current)

        observation = {"position": position}
        if "walls" in scene:
            observation["visible_walls"] = scene["walls"]
        record = {"scene": scene, "observation": observation}
        features = _features_for_spec(record, feature_spec)
        probabilities = _softmax(_scores(weights, features))
        action_index = max(range(len(probabilities)), key=probabilities.__getitem__)
        action = ACTION_LABELS[action_index]
        dx, dy = GRID_ACTION_DELTAS[action]
        next_position = {"x": position["x"] + dx, "y": position["y"] + dy}
        trajectory.append(
            {
                "step": step_number,
                "from": dict(position),
                "action": action,
                "confidence": probabilities[action_index],
                "to": dict(next_position),
            }
        )

        if not (0 <= next_position["x"] < width and 0 <= next_position["y"] < height):
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "out_of_bounds",
                "final_position": position,
                "trajectory": trajectory,
            }
        walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}
        if (next_position["x"], next_position["y"]) in walls:
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "blocked_by_wall",
                "final_position": position,
                "trajectory": trajectory,
            }
        position = next_position
        if position == goal:
            return {
                "success": True,
                "status": "reached_goal",
                "failure_reason": None,
                "final_position": position,
                "trajectory": trajectory,
            }

    return {
        "success": False,
        "status": "failed",
        "failure_reason": "step_limit",
        "final_position": position,
        "trajectory": trajectory,
    }


def _evaluate_rollouts(
    weights: list[list[float]],
    scene: dict,
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
) -> dict:
    width, height = scene["width"], scene["height"]
    goal = scene["goal"]
    episodes = 0
    successes = 0
    total_steps = 0
    failure_reasons: dict[str, int] = {}
    max_steps = width * height * 4
    walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}

    for start_y in range(height):
        for start_x in range(width):
            start = {"x": start_x, "y": start_y}
            if start == goal or (start_x, start_y) in walls:
                continue
            episodes += 1
            rollout = _run_rollout(weights, scene, start, max_steps, feature_spec)
            total_steps += len(rollout["trajectory"])
            if rollout["success"]:
                successes += 1
            else:
                reason = rollout["failure_reason"] or "unknown"
                failure_reasons[reason] = failure_reasons.get(reason, 0) + 1

    failures = episodes - successes
    return {
        "episode_count": episodes,
        "successes": successes,
        "failures": failures,
        "success_rate": successes / episodes if episodes else 0.0,
        "mean_steps_to_terminal": total_steps / episodes if episodes else 0.0,
        "failure_reasons": failure_reasons,
    }


def _load_model_weights(model_path: Path) -> tuple[dict, list[list[float]], tuple[str, ...]]:
    """Load a supported persisted model contract without modifying its file."""
    with model_path.open("r", encoding="utf-8") as model_file:
        model = json.load(model_file)
    if not isinstance(model, dict):
        raise ValueError("Model file must contain a JSON object.")
    model_version = model.get("model_version")
    if model_version == MODEL_VERSION:
        expected_algorithm = "multiclass-softmax-regression-sgd"
        expected_features = FEATURE_SPEC
    elif model_version == OBSTACLE_MODEL_VERSION:
        expected_algorithm = OBSTACLE_ALGORITHM
        expected_features = OBSTACLE_FEATURE_SPEC
    else:
        raise ValueError(
            f"model_version must be {MODEL_VERSION!r} or {OBSTACLE_MODEL_VERSION!r}."
        )
    if model.get("algorithm") != expected_algorithm:
        raise ValueError("Model algorithm is not supported.")
    if model.get("feature_spec") != list(expected_features):
        raise ValueError("Model feature_spec does not match this predictor.")
    if model.get("class_labels") != list(ACTION_LABELS):
        raise ValueError("Model class_labels do not match this predictor.")
    if model.get("synthetic_data") is not True:
        raise ValueError("Only models marked synthetic_data=true are supported.")
    if not isinstance(model.get("training"), dict) or not isinstance(model.get("evaluation"), dict):
        raise ValueError("Model must include training and evaluation metadata.")

    weights = model.get("weights")
    if not isinstance(weights, list) or len(weights) != len(ACTION_LABELS):
        raise ValueError(f"weights must contain {len(ACTION_LABELS)} class rows.")
    validated_weights = []
    for class_index, row in enumerate(weights):
        if not isinstance(row, list) or len(row) != len(expected_features):
            raise ValueError(
                f"weights[{class_index}] must contain {len(expected_features)} values."
            )
        validated_row = []
        for feature_index, value in enumerate(row):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"weights[{class_index}][{feature_index}] must be numeric.")
            if not math.isfinite(value) or abs(value) > MAX_ABS_MODEL_WEIGHT:
                raise ValueError(
                    f"weights[{class_index}][{feature_index}] must be finite and within "
                    f"+/-{MAX_ABS_MODEL_WEIGHT:g}."
                )
            validated_row.append(float(value))
        validated_weights.append(validated_row)
    return model, validated_weights, expected_features


def _scene_for_scenario(scenario_id: str) -> dict | None:
    """Return a built-in synthetic scene without any teacher trajectory data."""
    for scenario in GRID_SCENARIOS:
        if scenario["scenario_id"] == scenario_id:
            return scenario
    for scenario in OBSTACLE_SCENARIOS:
        if scenario["scenario_id"] == scenario_id:
            return {
                "scenario_id": scenario["scenario_id"],
                "width": scenario["width"],
                "height": scenario["height"],
                "goal": dict(scenario["goal"]),
                "walls": [
                    {"x": scenario["wall_x"], "y": y}
                    for y in range(scenario["height"])
                    if y != scenario["gap_y"]
                ],
            }
    return None


def predict_from_model(
    model_path: Path,
    scenario_id: str,
    start_x: int,
    start_y: int,
    max_steps: int | None = None,
) -> dict:
    """Load a saved model and run one chosen start in a built-in grid scene."""
    model, weights, feature_spec = _load_model_weights(model_path)
    scene = _scene_for_scenario(scenario_id)
    if scene is None:
        valid_scenarios = ", ".join(
            scenario["scenario_id"] for scenario in GRID_SCENARIOS + OBSTACLE_SCENARIOS
        )
        raise ValueError(f"Unknown scenario_id {scenario_id!r}. Choose one of: {valid_scenarios}.")
    if not (0 <= start_x < scene["width"] and 0 <= start_y < scene["height"]):
        raise ValueError(
            f"Start ({start_x}, {start_y}) is outside {scene['width']}x{scene['height']} scenario."
        )
    walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}
    if (start_x, start_y) in walls:
        raise ValueError(f"Start ({start_x}, {start_y}) is inside a wall.")
    if max_steps is None:
        max_steps = scene["width"] * scene["height"] * 4
    if max_steps < 1:
        raise ValueError("max_steps must be at least 1.")

    rollout = _run_rollout(
        weights,
        scene,
        {"x": start_x, "y": start_y},
        max_steps,
        feature_spec,
    )
    return {
        "model_input": str(model_path),
        "model_version": model["model_version"],
        "training_performed": False,
        "synthetic_environment": True,
        "scenario_id": scenario_id,
        "start": {"x": start_x, "y": start_y},
        "goal": dict(scene["goal"]),
        **rollout,
        "steps_taken": len(rollout["trajectory"]),
    }


def compare_obstacle_models(
    baseline_path: Path,
    candidate_path: Path,
    scenario_ids: list[str],
    report_output_path: Path,
) -> dict:
    """Run both models from every free start and preserve failed trajectories."""
    if len(scenario_ids) < 2 or len(set(scenario_ids)) != len(scenario_ids):
        raise ValueError("Comparison requires at least two unique held-out obstacle scenarios.")
    baseline, baseline_weights, baseline_features = _load_model_weights(baseline_path)
    candidate, candidate_weights, candidate_features = _load_model_weights(candidate_path)
    if baseline["model_version"] != MODEL_VERSION:
        raise ValueError("The baseline model must use the earlier model version 1.0.0.")
    if candidate["model_version"] != OBSTACLE_MODEL_VERSION:
        raise ValueError("The candidate model must use obstacle-aware model version 2.0.0.")

    candidate_training_scenarios = set(candidate["training"].get("scenario_ids", []))
    candidate_excluded_scenarios = set(candidate["training"].get("excluded_scenario_ids", []))
    baseline_training_scenarios = set(baseline["training"].get("scenario_ids", []))
    if set(scenario_ids) & candidate_training_scenarios:
        raise ValueError("Candidate training data contains a requested evaluation scenario.")
    if not set(scenario_ids).issubset(candidate_excluded_scenarios):
        raise ValueError("Each evaluation scenario must be listed as excluded from candidate training.")
    if set(scenario_ids) & baseline_training_scenarios:
        raise ValueError("Baseline training data contains a requested evaluation scenario.")

    scenario_reports = []
    for scenario_id in scenario_ids:
        scene = _scene_for_scenario(scenario_id)
        if scene is None or not scene.get("walls"):
            raise ValueError(f"Scenario {scenario_id!r} is not a built-in obstacle layout.")
        if scenario_id in candidate_training_scenarios or scenario_id in baseline_training_scenarios:
            raise ValueError(f"Scenario {scenario_id!r} leaked into a training split.")

        wall_set = {(wall["x"], wall["y"]) for wall in scene["walls"]}
        goal = scene["goal"]
        starts = [
            {"x": x, "y": y}
            for y in range(scene["height"])
            for x in range(scene["width"])
            if (x, y) not in wall_set and (x, y) != (goal["x"], goal["y"])
        ]
        model_rollouts = {}
        for model_name, model_doc, weights, features in (
            ("baseline", baseline, baseline_weights, baseline_features),
            ("candidate", candidate, candidate_weights, candidate_features),
        ):
            per_start = []
            failure_instances = []
            failure_reasons: dict[str, int] = {}
            successes = 0
            total_steps = 0
            for start in starts:
                rollout = _run_rollout(
                    weights,
                    scene,
                    start,
                    scene["width"] * scene["height"] * 4,
                    features,
                )
                steps_taken = len(rollout["trajectory"])
                total_steps += steps_taken
                result = {
                    "start": dict(start),
                    "success": rollout["success"],
                    "status": rollout["status"],
                    "steps_taken": steps_taken,
                    "final_position": rollout["final_position"],
                    "failure_reason": rollout["failure_reason"],
                }
                per_start.append(result)
                if rollout["success"]:
                    successes += 1
                else:
                    reason = rollout["failure_reason"] or "unknown"
                    failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
                    failure_instances.append(
                        {
                            **result,
                            "trajectory": rollout["trajectory"],
                        }
                    )
            model_rollouts[model_name] = {
                "model_version": model_doc["model_version"],
                "episode_count": len(starts),
                "successes": successes,
                "failures": len(starts) - successes,
                "success_rate": successes / len(starts) if starts else 0.0,
                "mean_steps_to_terminal": total_steps / len(starts) if starts else 0.0,
                "failure_reasons": failure_reasons,
                "per_start": per_start,
                "failure_instances": failure_instances,
            }
        scenario_reports.append(
            {
                "scenario_id": scenario_id,
                "width": scene["width"],
                "height": scene["height"],
                "wall_count": len(wall_set),
                "start_count": len(starts),
                "models": model_rollouts,
            }
        )

    report = {
        "report_version": "1.0.0",
        "signature": "OpenAI-Codex",
        "synthetic_environment": True,
        "evaluation_uses_teacher_paths": False,
        "scenario_split_leakage": False,
        "baseline_model": {
            "artifact_name": baseline_path.name,
            "sha256": hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
            "model_version": baseline["model_version"],
            "training_sample_count": baseline["training"].get("sample_count"),
            "training_scenario_ids": sorted(baseline_training_scenarios),
            "seed": baseline["training"].get("seed"),
            "epochs": baseline["training"].get("epochs"),
        },
        "candidate_model": {
            "artifact_name": candidate_path.name,
            "sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
            "model_version": candidate["model_version"],
            "training_sample_count": candidate["training"].get("sample_count"),
            "training_scenario_ids": sorted(candidate_training_scenarios),
            "excluded_scenario_ids": sorted(candidate_excluded_scenarios),
            "seed": candidate["training"].get("seed"),
            "epochs": candidate["training"].get("epochs"),
        },
        "scenario_ids": list(scenario_ids),
        "scenarios": scenario_reports,
    }
    report_output_path.parent.mkdir(parents=True, exist_ok=True)
    with report_output_path.open("x", encoding="utf-8") as report_file:
        json.dump(report, report_file, separators=(",", ":"))
        report_file.write("\n")
    return {"saved": True, "report_output": str(report_output_path), "report": report}


def train_and_evaluate(
    dataset_path: Path,
    model_output_path: Path,
    holdout_scenario: str | list[str],
    epochs: int = 400,
    seed: int = 2026,
) -> dict:
    """Train on all but one scenario and save metrics plus learned weights."""
    holdout_scenarios = [holdout_scenario] if isinstance(holdout_scenario, str) else list(holdout_scenario)
    if not holdout_scenarios or len(set(holdout_scenarios)) != len(holdout_scenarios):
        raise ValueError("At least one unique holdout scenario is required.")
    verification = verify_demonstration(dataset_path)
    if not verification["valid"]:
        raise ValueError(f"Dataset failed demonstration validation: {verification['errors']}")

    records = []
    schema_versions = set()
    with dataset_path.open("r", encoding="utf-8") as input_file:
        for line in input_file:
            record = json.loads(line)
            schema_version = record.get("schema_version")
            if schema_version in (
                GRID_DEMONSTRATION_SCHEMA_VERSION,
                OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
            ):
                records.append(record)
                schema_versions.add(schema_version)

    if not records:
        raise ValueError(
            "No trainable grid samples found. Legacy schema 1.0.0 records remain verifiable "
            "but do not contain grid states for model training."
        )
    if len(schema_versions) != 1:
        raise ValueError("Do not mix grid schema 2.0.0 and obstacle schema 3.0.0 in one training file.")
    if OBSTACLE_DEMONSTRATION_SCHEMA_VERSION in schema_versions:
        return _train_obstacle_model(
            records,
            model_output_path,
            holdout_scenarios,
            epochs,
            seed,
        )

    scenario_ids = {record["scenario_id"] for record in records}
    if len(holdout_scenarios) != 1:
        raise ValueError("Grid schema 2.0.0 training accepts exactly one holdout scenario.")
    holdout_id = holdout_scenarios[0]
    if holdout_id not in scenario_ids:
        raise ValueError(f"Holdout scenario {holdout_id!r} is not present in the dataset.")
    training_records = [record for record in records if record["scenario_id"] != holdout_id]
    holdout_records = [record for record in records if record["scenario_id"] == holdout_id]
    if not training_records or not holdout_records:
        raise ValueError("Training and held-out scenarios must both contain samples.")
    if epochs < 1:
        raise ValueError("epochs must be at least 1.")

    weights = _train_weights(training_records, epochs, seed)
    scene = holdout_records[0]["scene"]
    action_accuracy = _evaluate_action_accuracy(weights, holdout_records)
    rollouts = _evaluate_rollouts(weights, scene)
    train_scenario_ids = sorted({record["scenario_id"] for record in training_records})
    if holdout_id in train_scenario_ids:
        raise RuntimeError("Scenario-level holdout isolation failed.")

    report = {
        "model_version": MODEL_VERSION,
        "algorithm": "multiclass-softmax-regression-sgd",
        "feature_spec": list(FEATURE_SPEC),
        "class_labels": list(ACTION_LABELS),
        "weights": weights,
        "synthetic_data": True,
        "training": {
            "sample_count": len(training_records),
            "scenario_ids": train_scenario_ids,
            "epochs": epochs,
            "seed": seed,
        },
        "evaluation": {
            "holdout_scenario_id": holdout_id,
            "holdout_sample_count": len(holdout_records),
            "holdout_action_accuracy": action_accuracy,
            "rollouts": rollouts,
            "predictions_use_only_learned_weights": True,
        },
    }
    model_output_path.parent.mkdir(parents=True, exist_ok=True)
    with model_output_path.open("x", encoding="utf-8") as output_file:
        json.dump(report, output_file, separators=(",", ":"))
        output_file.write("\n")

    return {
        "saved": True,
        "model_output": str(model_output_path),
        "training": report["training"],
        "evaluation": report["evaluation"],
        "synthetic_data": True,
    }


def _train_obstacle_model(
    records: list[dict],
    model_output_path: Path,
    holdout_scenarios: list[str],
    epochs: int,
    seed: int,
) -> dict:
    """Fit on obstacle layouts while excluding complete held-out scenes."""
    if epochs < 1:
        raise ValueError("epochs must be at least 1.")
    scenario_ids = {record["scenario_id"] for record in records}
    missing = sorted(set(holdout_scenarios) - scenario_ids)
    if missing:
        raise ValueError(f"Holdout scenarios are not present in the dataset: {missing}.")
    training_records = [
        record for record in records if record["scenario_id"] not in holdout_scenarios
    ]
    if not training_records:
        raise ValueError("At least one non-held-out obstacle scenario is required for training.")
    training_scenarios = sorted({record["scenario_id"] for record in training_records})
    if set(training_scenarios) & set(holdout_scenarios):
        raise RuntimeError("Obstacle scenario-level holdout isolation failed.")

    weights = _train_weights(records=training_records, epochs=epochs, seed=seed, feature_spec=OBSTACLE_FEATURE_SPEC)
    per_scenario = {}
    for scenario_id in holdout_scenarios:
        holdout_records = [record for record in records if record["scenario_id"] == scenario_id]
        scenes = {json.dumps(record["scene"], sort_keys=True) for record in holdout_records}
        if len(scenes) != 1:
            raise ValueError(f"Scenario {scenario_id!r} has inconsistent scene metadata.")
        scene = holdout_records[0]["scene"]
        per_scenario[scenario_id] = {
            "sample_count": len(holdout_records),
            "action_accuracy": _evaluate_action_accuracy(
                weights, holdout_records, OBSTACLE_FEATURE_SPEC
            ),
            "rollouts": _evaluate_rollouts(weights, scene, OBSTACLE_FEATURE_SPEC),
        }

    report = {
        "model_version": OBSTACLE_MODEL_VERSION,
        "algorithm": OBSTACLE_ALGORITHM,
        "feature_spec": list(OBSTACLE_FEATURE_SPEC),
        "class_labels": list(ACTION_LABELS),
        "weights": weights,
        "synthetic_data": True,
        "training": {
            "sample_count": len(training_records),
            "scenario_ids": training_scenarios,
            "excluded_scenario_ids": list(holdout_scenarios),
            "epochs": epochs,
            "seed": seed,
        },
        "evaluation": {
            "holdout_scenario_ids": list(holdout_scenarios),
            "per_scenario": per_scenario,
            "predictions_use_only_model_features": True,
        },
    }
    model_output_path.parent.mkdir(parents=True, exist_ok=True)
    with model_output_path.open("x", encoding="utf-8") as output_file:
        json.dump(report, output_file, separators=(",", ":"))
        output_file.write("\n")
    return {
        "saved": True,
        "model_output": str(model_output_path),
        "training": report["training"],
        "evaluation": report["evaluation"],
        "synthetic_data": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="imitation_learning.py",
        description="Train, evaluate, or reuse a classifier on synthetic grid scenes.",
    )
    parser.add_argument("--dataset", metavar="INPUT_PATH", help="Validated grid demonstration JSONL used for training.")
    parser.add_argument("--holdout-scenario", action="append", metavar="SCENARIO_ID", help="Exclude this full scenario from training and evaluate on it. Repeat for multiple held-out layouts.")
    parser.add_argument("--model-output", metavar="OUTPUT_PATH", help="New JSON path for trained weights and evaluation.")
    parser.add_argument("--model-input", metavar="MODEL_PATH", help="Read an existing model JSON without retraining or modifying it.")
    parser.add_argument("--scenario-id", action="append", metavar="SCENARIO_ID", help="Built-in synthetic grid scenario for prediction or comparison. Repeat for multiple scenarios.")
    parser.add_argument("--start-x", type=int, help="Chosen start cell x coordinate for prediction.")
    parser.add_argument("--start-y", type=int, help="Chosen start cell y coordinate for prediction.")
    parser.add_argument("--max-steps", type=int, help="Prediction step limit (default: four times the grid area).")
    parser.add_argument("--compare-models", nargs=2, metavar=("BASELINE_MODEL", "CANDIDATE_MODEL"), help="Compare the v1 baseline and v2 obstacle-aware model on held-out obstacle layouts.")
    parser.add_argument("--report-output", metavar="OUTPUT_PATH", help="New JSON path for cross-scenario paired results and retained failures.")
    parser.add_argument("--epochs", type=int, default=400, help="SGD passes over training records (default: 400).")
    parser.add_argument("--seed", type=int, default=2026, help="Shuffle seed (default: 2026).")
    args = parser.parse_args(argv)

    prediction_args = (args.scenario_id, args.start_x, args.start_y, args.max_steps)
    training_args = (args.dataset, args.holdout_scenario, args.model_output)
    if args.compare_models is not None:
        if args.model_input is not None or any(value is not None for value in training_args):
            parser.error("--compare-models cannot be combined with prediction or training options.")
        if args.start_x is not None or args.start_y is not None or args.max_steps is not None:
            parser.error("--compare-models uses every free start; do not pass start coordinates or --max-steps.")
        if args.scenario_id is None or len(args.scenario_id) < 2:
            parser.error("--compare-models requires at least two repeated --scenario-id values.")
        if args.report_output is None:
            parser.error("--compare-models requires --report-output.")
        try:
            result = compare_obstacle_models(
                Path(args.compare_models[0]),
                Path(args.compare_models[1]),
                args.scenario_id,
                Path(args.report_output),
            )
        except (OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.model_input is not None:
        if any(value is not None for value in training_args) or args.report_output is not None:
            parser.error("--model-input prediction cannot be combined with training options.")
        if args.scenario_id is None or len(args.scenario_id) != 1 or args.start_x is None or args.start_y is None:
            parser.error("--model-input requires --scenario-id, --start-x, and --start-y.")
        try:
            result = predict_from_model(
                Path(args.model_input),
                args.scenario_id[0],
                args.start_x,
                args.start_y,
                args.max_steps,
            )
        except (OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if any(value is not None for value in prediction_args) or args.report_output is not None:
        parser.error("Prediction and comparison options require --model-input or --compare-models.")
    if any(value is None for value in training_args):
        parser.error("Training requires --dataset, --holdout-scenario, and --model-output.")

    try:
        result = train_and_evaluate(
            Path(args.dataset),
            Path(args.model_output),
            args.holdout_scenario,
            args.epochs,
            args.seed,
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
        return 1

    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Signature: OpenAI-Codex
