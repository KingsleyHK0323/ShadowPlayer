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
import errno
import hashlib
import json
import math
import os
import random
import sys
import uuid
from pathlib import Path
from typing import Callable

if __package__:
    from .mock_app import (
        GRID_ACTION_DELTAS,
        GRID_DEMONSTRATION_SCHEMA_VERSION,
        GRID_SCENARIOS,
        ALL_OBSTACLE_SCENARIOS,
        OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
        _obstacle_scene,
        verify_demonstration,
    )
    from .verified_storage import write_verified_exclusive
else:
    from mock_app import (
        GRID_ACTION_DELTAS,
        GRID_DEMONSTRATION_SCHEMA_VERSION,
        GRID_SCENARIOS,
        ALL_OBSTACLE_SCENARIOS,
        OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
        _obstacle_scene,
        verify_demonstration,
    )
    from verified_storage import write_verified_exclusive

ACTION_LABELS = ("up", "down", "left", "right")
MODEL_VERSION = "1.0.0"
FEATURE_SPEC = ("relative_goal_x_normalized", "relative_goal_y_normalized", "bias")
OBSTACLE_MODEL_VERSION = "2.0.0"
OBSTACLE_ALGORITHM = "multiclass-softmax-regression-sgd-obstacle-features"
HISTORY_MODEL_VERSION = "3.0.0"
HISTORY_ALGORITHM = "multiclass-softmax-regression-sgd-obstacle-history"
HISTORY_WINDOW = 3
CYCLE_ESCAPE_MODEL_VERSION = "4.0.0"
CYCLE_ESCAPE_ALGORITHM = "multiclass-softmax-regression-sgd-obstacle-cycle-escape"
CYCLE_ESCAPE_ACTION_BUDGET = 3
TRAINING_CHECKPOINT_SCHEMA_VERSION = "1.0.0"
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


def _json_text_file_bytes(document: dict) -> bytes:
    """Match json.dump text bytes while preparing an atomic exclusive write."""
    text = json.dumps(document, separators=(",", ":")) + "\n"
    return text.replace("\n", os.linesep).encode("utf-8")


def _write_json_text_file(output_path: Path, document: dict) -> None:
    """Write one compact JSON document using the original text-mode newline policy."""
    try:
        write_verified_exclusive(output_path, _json_text_file_bytes(document))
    except FileExistsError:
        raise FileExistsError(errno.EEXIST, "File exists", str(output_path)) from None


def _file_identity(path: Path) -> tuple[int, int]:
    """Return the stable device/inode pair used to guard temporary cleanup."""
    details = path.lstat()
    return details.st_dev, details.st_ino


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
    weights, _ = _fit_weights(records, epochs, seed, feature_spec)
    return weights


def _to_json_value(value):
    if isinstance(value, tuple):
        return [_to_json_value(item) for item in value]
    return value


def _from_json_value(value):
    if isinstance(value, list):
        return tuple(_from_json_value(item) for item in value)
    return value


def _fit_weights(
    records: list[dict],
    total_epochs: int,
    seed: int,
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
    resume_state: dict | None = None,
    max_epochs_this_run: int | None = None,
    checkpoint_callback: Callable[[dict], None] | None = None,
) -> tuple[list[list[float]], dict]:
    """Fit deterministic SGD weights and optionally persist each epoch boundary."""
    if total_epochs < 1:
        raise ValueError("epochs must be at least 1.")
    if not records:
        raise ValueError("At least one training record is required.")
    if max_epochs_this_run is not None and max_epochs_this_run < 1:
        raise ValueError("max_epochs_this_run must be at least 1.")

    rng = random.Random(seed)
    if resume_state is None:
        weights = [[0.0 for _ in feature_spec] for _ in ACTION_LABELS]
        ordered_record_indices = list(range(len(records)))
        completed_epochs = 0
    else:
        weights = [list(row) for row in resume_state["weights"]]
        ordered_record_indices = list(resume_state["ordered_record_indices"])
        completed_epochs = resume_state["completed_epochs"]
        rng.setstate(_from_json_value(resume_state["random_state"]))

    if completed_epochs > total_epochs:
        raise ValueError("Checkpoint progress exceeds the requested total epoch count.")

    def snapshot() -> dict:
        return {
            "completed_epochs": completed_epochs,
            "weights": [list(row) for row in weights],
            "ordered_record_indices": list(ordered_record_indices),
            "random_state": _to_json_value(rng.getstate()),
        }

    if checkpoint_callback is not None:
        checkpoint_callback(snapshot())

    end_epoch = total_epochs
    if max_epochs_this_run is not None:
        end_epoch = min(total_epochs, completed_epochs + max_epochs_this_run)

    learning_rate = 0.12
    l2 = 0.0001
    for _ in range(completed_epochs, end_epoch):
        rng.shuffle(ordered_record_indices)
        for record_index in ordered_record_indices:
            record = records[record_index]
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
        completed_epochs += 1
        if checkpoint_callback is not None:
            checkpoint_callback(snapshot())

    return weights, snapshot()


def _training_configuration(
    dataset_sha256: str,
    training_records: list[dict],
    holdout_scenarios: list[str],
    epochs: int,
    seed: int,
    feature_spec: tuple[str, ...],
    model_version: str,
    algorithm: str,
    history_aware: bool,
    cycle_escape: bool = False,
) -> dict:
    configuration = {
        "dataset_sha256": dataset_sha256,
        "sample_count": len(training_records),
        "scenario_ids": sorted({record["scenario_id"] for record in training_records}),
        "excluded_scenario_ids": list(holdout_scenarios),
        "epochs": epochs,
        "seed": seed,
        "feature_spec": list(feature_spec),
        "model_version": model_version,
        "algorithm": algorithm,
        "history_aware": history_aware,
    }
    if cycle_escape:
        configuration["cycle_escape"] = True
    return configuration


def _load_training_checkpoint(
    checkpoint_path: Path,
    expected_configuration: dict,
    sample_count: int,
    feature_count: int,
) -> dict:
    """Read and validate a checkpoint without modifying its source file."""
    try:
        document = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Checkpoint JSON is invalid: {error}") from error
    if not isinstance(document, dict) or document.get("schema_version") != TRAINING_CHECKPOINT_SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid training checkpoint schema.")
    if document.get("training_configuration") != expected_configuration:
        raise ValueError("Checkpoint configuration does not match the dataset or training arguments.")
    state = document.get("state")
    if not isinstance(state, dict):
        raise ValueError("Checkpoint state must be an object.")

    completed = state.get("completed_epochs")
    if not isinstance(completed, int) or isinstance(completed, bool):
        raise ValueError("Checkpoint completed_epochs must be an integer.")
    if completed < 0 or completed > expected_configuration["epochs"]:
        raise ValueError("Checkpoint completed_epochs is outside the valid range.")

    weights = state.get("weights")
    if (
        not isinstance(weights, list)
        or len(weights) != len(ACTION_LABELS)
        or any(
            not isinstance(row, list)
            or len(row) != feature_count
            or any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) for value in row)
            for row in weights
        )
    ):
        raise ValueError("Checkpoint weights do not match the model feature dimensions.")

    order = state.get("ordered_record_indices")
    if (
        not isinstance(order, list)
        or len(order) != sample_count
        or any(not isinstance(index, int) or isinstance(index, bool) for index in order)
        or sorted(order) != list(range(sample_count))
    ):
        raise ValueError("Checkpoint record order is invalid for this training dataset.")

    random_state = state.get("random_state")
    try:
        random.Random().setstate(_from_json_value(random_state))
    except (TypeError, ValueError) as error:
        raise ValueError("Checkpoint random state is invalid or incompatible with this Python runtime.") from error

    return {
        "completed_epochs": completed,
        "weights": [list(row) for row in weights],
        "ordered_record_indices": list(order),
        "random_state": random_state,
    }


def _write_training_checkpoint(
    checkpoint_path: Path,
    configuration: dict,
    state: dict,
    previous_sha256: str | None,
) -> str:
    document = {
        "schema_version": TRAINING_CHECKPOINT_SCHEMA_VERSION,
        "training_configuration": configuration,
        "state": state,
    }
    encoded = (json.dumps(document, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    if previous_sha256 is None:
        write_verified_exclusive(checkpoint_path, encoded)
        return digest

    current_digest = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
    if current_digest != previous_sha256:
        raise ValueError("Checkpoint output changed during training; refusing to replace it.")

    temporary_path = checkpoint_path.with_name(
        f".{checkpoint_path.name}.{uuid.uuid4().hex}.tmp"
    )
    temporary_created = False
    temporary_identity = None
    try:
        write_verified_exclusive(temporary_path, encoded)
        temporary_created = True
        temporary_identity = _file_identity(temporary_path)

        if _file_identity(temporary_path) != temporary_identity:
            raise ValueError("Temporary checkpoint was replaced during training; refusing to replace it.")
        temporary_digest = hashlib.sha256(temporary_path.read_bytes()).hexdigest()
        if temporary_digest != digest:
            raise ValueError("Temporary checkpoint changed during training; refusing to replace it.")
        if _file_identity(temporary_path) != temporary_identity:
            raise ValueError("Temporary checkpoint was replaced during training; refusing to replace it.")

        current_digest = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
        if current_digest != previous_sha256:
            raise ValueError("Checkpoint output changed during training; refusing to replace it.")
        os.replace(temporary_path, checkpoint_path)
        temporary_created = False
    finally:
        if temporary_created and temporary_path.exists():
            try:
                still_ours = _file_identity(temporary_path) == temporary_identity
            except OSError:
                still_ours = False
            if still_ours:
                temporary_path.unlink()
    return digest


def _fit_training_weights(
    records: list[dict],
    epochs: int,
    seed: int,
    feature_spec: tuple[str, ...],
    configuration: dict,
    checkpoint_output_path: Path | None,
    resume_from_path: Path | None,
    max_epochs_this_run: int | None,
) -> tuple[list[list[float]], dict]:
    resume_state = None
    if resume_from_path is not None:
        resume_state = _load_training_checkpoint(
            resume_from_path,
            configuration,
            len(records),
            len(feature_spec),
        )

    checkpoint_callback = None
    if checkpoint_output_path is not None:
        last_digest = None

        def checkpoint_callback(state: dict) -> None:
            nonlocal last_digest
            last_digest = _write_training_checkpoint(
                checkpoint_output_path,
                configuration,
                state,
                last_digest,
            )

    return _fit_weights(
        records,
        epochs,
        seed,
        feature_spec,
        resume_state,
        max_epochs_this_run,
        checkpoint_callback,
    )


def _evaluate_action_accuracy(
    weights: list[list[float]],
    records: list[dict],
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
) -> float:
    correct = sum(
        _predict(weights, _features_for_spec(record, feature_spec))
        == record["action"]["input_event"]
        for record in records
    )
    return correct / len(records)


def _select_history_action(
    probabilities: list[float],
    position: dict,
    scene: dict,
    history: list[dict],
    visited_positions: set[tuple[int, int]] | None = None,
) -> tuple[int, bool]:
    """Prefer a high-scoring legal move outside the recent and visited positions."""
    ranked = sorted(range(len(probabilities)), key=lambda index: (-probabilities[index], index))
    width, height = scene["width"], scene["height"]
    walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}
    recent_positions = {
        (entry["position"]["x"], entry["position"]["y"])
        for entry in history[-HISTORY_WINDOW:]
    }
    observed_positions = set(visited_positions or ()) | recent_positions
    legal = []
    for action_index in ranked:
        action = ACTION_LABELS[action_index]
        dx, dy = GRID_ACTION_DELTAS[action]
        destination = (position["x"] + dx, position["y"] + dy)
        if (
            0 <= destination[0] < width
            and 0 <= destination[1] < height
            and destination not in walls
        ):
            legal.append((action_index, destination))

    candidates = [item for item in legal if item[1] not in observed_positions]
    if candidates:
        selected = candidates[0][0]
    elif legal:
        selected = legal[0][0]
    else:
        selected = ranked[0]
    return selected, selected != ranked[0]


def _select_untried_cycle_action(
    probabilities: list[float],
    position: dict,
    scene: dict,
    attempted_actions: set[str],
) -> tuple[int | None, bool]:
    """Select the highest-scoring legal action not yet attempted from this cell."""
    ranked = sorted(range(len(probabilities)), key=lambda index: (-probabilities[index], index))
    walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}
    for action_index in ranked:
        action = ACTION_LABELS[action_index]
        if action in attempted_actions:
            continue
        dx, dy = GRID_ACTION_DELTAS[action]
        destination = (position["x"] + dx, position["y"] + dy)
        if (
            0 <= destination[0] < scene["width"]
            and 0 <= destination[1] < scene["height"]
            and destination not in walls
        ):
            return action_index, action_index != ranked[0]
    return None, False


def _run_rollout(
    weights: list[list[float]],
    scene: dict,
    start: dict,
    max_steps: int,
    feature_spec: tuple[str, ...] = FEATURE_SPEC,
    history_policy: bool = False,
    cycle_escape_policy: bool = False,
) -> dict:
    """Run one prediction-only episode and keep every attempted action."""
    width, height = scene["width"], scene["height"]
    goal = scene["goal"]
    position = {"x": start["x"], "y": start["y"]}
    trajectory = []
    visited = set()
    first_visit_index = {}
    history = []
    attempted_actions_by_position: dict[tuple[int, int], set[str]] = {}
    cycle_escape_actions = 0
    walls = {(wall["x"], wall["y"]) for wall in scene.get("walls", [])}

    def cycle_failure(current: tuple[int, int]) -> dict:
        first_index = first_visit_index.get(current, len(trajectory))
        legal_actions = []
        for action in ACTION_LABELS:
            dx, dy = GRID_ACTION_DELTAS[action]
            destination = (current[0] + dx, current[1] + dy)
            if (
                0 <= destination[0] < width
                and 0 <= destination[1] < height
                and destination not in walls
            ):
                legal_actions.append(action)
        attempted = attempted_actions_by_position.get(current, set())
        return {
            "success": False,
            "status": "failed",
            "failure_reason": "cycle",
            "final_position": {"x": current[0], "y": current[1]},
            "trajectory": trajectory,
            "cycle_diagnostic": {
                "repeated_position": {"x": current[0], "y": current[1]},
                "cycle_start_step": first_index + 1,
                "cycle_length_steps": len(trajectory) - first_index,
                "legal_actions": legal_actions,
                "untried_legal_actions": [
                    action for action in legal_actions if action not in attempted
                ],
                "cycle_escape_actions_used": cycle_escape_actions,
            },
        }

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
        revisited = current in visited
        if revisited and not cycle_escape_policy:
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "cycle",
                "final_position": position,
                "trajectory": trajectory,
            }
        if revisited and cycle_escape_actions >= CYCLE_ESCAPE_ACTION_BUDGET:
            return cycle_failure(current)
        first_visit_index.setdefault(current, len(trajectory))
        visited.add(current)

        observation = {"position": position}
        if "walls" in scene:
            observation["visible_walls"] = scene["walls"]
        record = {"scene": scene, "observation": observation}
        features = _features_for_spec(record, feature_spec)
        probabilities = _softmax(_scores(weights, features))
        cycle_escape_step = False
        if cycle_escape_policy and revisited:
            action_index, history_reranked = _select_untried_cycle_action(
                probabilities,
                position,
                scene,
                attempted_actions_by_position.get(current, set()),
            )
            if action_index is None:
                return cycle_failure(current)
            cycle_escape_actions += 1
            cycle_escape_step = True
        elif history_policy:
            action_index, history_reranked = _select_history_action(
                probabilities, position, scene, history, visited
            )
        else:
            action_index = max(range(len(probabilities)), key=probabilities.__getitem__)
            history_reranked = False
        action = ACTION_LABELS[action_index]
        dx, dy = GRID_ACTION_DELTAS[action]
        next_position = {"x": position["x"] + dx, "y": position["y"] + dy}
        trajectory_step = {
            "step": step_number,
            "from": dict(position),
            "action": action,
            "confidence": probabilities[action_index],
            "to": dict(next_position),
        }
        if history_policy:
            trajectory_step["history_before_action"] = [
                {"position": dict(entry["position"]), "action": entry["action"]}
                for entry in history[-HISTORY_WINDOW:]
            ]
            trajectory_step["history_reranked"] = history_reranked
        if cycle_escape_policy:
            trajectory_step["cycle_escape"] = cycle_escape_step
        if cycle_escape_policy:
            attempted_actions_by_position.setdefault(current, set()).add(action)
        trajectory.append(trajectory_step)

        if not (0 <= next_position["x"] < width and 0 <= next_position["y"] < height):
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "out_of_bounds",
                "final_position": position,
                "trajectory": trajectory,
            }
        if (next_position["x"], next_position["y"]) in walls:
            return {
                "success": False,
                "status": "failed",
                "failure_reason": "blocked_by_wall",
                "final_position": position,
                "trajectory": trajectory,
            }
        history.append({"position": dict(position), "action": action})
        history = history[-HISTORY_WINDOW:]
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
    history_policy: bool = False,
    cycle_escape_policy: bool = False,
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
            rollout = _run_rollout(
                weights,
                scene,
                start,
                max_steps,
                feature_spec,
                history_policy,
                cycle_escape_policy,
            )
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
    elif model_version == HISTORY_MODEL_VERSION:
        expected_algorithm = HISTORY_ALGORITHM
        expected_features = OBSTACLE_FEATURE_SPEC
    elif model_version == CYCLE_ESCAPE_MODEL_VERSION:
        expected_algorithm = CYCLE_ESCAPE_ALGORITHM
        expected_features = OBSTACLE_FEATURE_SPEC
    else:
        raise ValueError(
            f"model_version must be {MODEL_VERSION!r}, {OBSTACLE_MODEL_VERSION!r}, "
            f"{HISTORY_MODEL_VERSION!r}, or {CYCLE_ESCAPE_MODEL_VERSION!r}."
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
    for scenario in ALL_OBSTACLE_SCENARIOS:
        if scenario["scenario_id"] == scenario_id:
            return _obstacle_scene(scenario)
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
            scenario["scenario_id"] for scenario in GRID_SCENARIOS + ALL_OBSTACLE_SCENARIOS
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
        model["model_version"] in (HISTORY_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
        model["model_version"] == CYCLE_ESCAPE_MODEL_VERSION,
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
    model_pair = (baseline["model_version"], candidate["model_version"])
    supported_pairs = {
        (MODEL_VERSION, OBSTACLE_MODEL_VERSION),
        (OBSTACLE_MODEL_VERSION, OBSTACLE_MODEL_VERSION),
        (OBSTACLE_MODEL_VERSION, HISTORY_MODEL_VERSION),
        (HISTORY_MODEL_VERSION, HISTORY_MODEL_VERSION),
        (OBSTACLE_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
        (HISTORY_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
        (CYCLE_ESCAPE_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
    }
    if model_pair not in supported_pairs:
        raise ValueError(
            "Comparison supports v1-to-v2, v2-to-v2/v3/v4, v3-to-v3/v4, or v4-to-v4 model pairs."
        )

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
        for model_name, model_doc, weights, features, history_policy, cycle_escape_policy in (
            (
                "baseline",
                baseline,
                baseline_weights,
                baseline_features,
                baseline["model_version"] in (HISTORY_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
                baseline["model_version"] == CYCLE_ESCAPE_MODEL_VERSION,
            ),
            (
                "candidate",
                candidate,
                candidate_weights,
                candidate_features,
                candidate["model_version"] in (HISTORY_MODEL_VERSION, CYCLE_ESCAPE_MODEL_VERSION),
                candidate["model_version"] == CYCLE_ESCAPE_MODEL_VERSION,
            ),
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
                    history_policy,
                    cycle_escape_policy,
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
                if "cycle_diagnostic" in rollout:
                    result["cycle_diagnostic"] = rollout["cycle_diagnostic"]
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
        baseline_by_start = {
            (item["start"]["x"], item["start"]["y"]): item
            for item in model_rollouts["baseline"]["per_start"]
        }
        candidate_by_start = {
            (item["start"]["x"], item["start"]["y"]): item
            for item in model_rollouts["candidate"]["per_start"]
        }
        both_successful = 0
        both_failed = 0
        candidate_improvements = []
        candidate_regressions = []
        for start in starts:
            start_key = (start["x"], start["y"])
            baseline_result = baseline_by_start[start_key]
            candidate_result = candidate_by_start[start_key]
            if baseline_result["success"] and candidate_result["success"]:
                both_successful += 1
            elif not baseline_result["success"] and not candidate_result["success"]:
                both_failed += 1
            elif candidate_result["success"]:
                candidate_improvements.append(
                    {
                        "start": dict(start),
                        "baseline_failure_reason": baseline_result["failure_reason"],
                        "candidate_steps_taken": candidate_result["steps_taken"],
                    }
                )
            else:
                candidate_regressions.append(
                    {
                        "start": dict(start),
                        "baseline_steps_taken": baseline_result["steps_taken"],
                        "candidate_failure_reason": candidate_result["failure_reason"],
                    }
                )
        paired_comparison = {
            "paired_start_count": len(starts),
            "both_successful": both_successful,
            "both_failed": both_failed,
            "candidate_improvements": len(candidate_improvements),
            "candidate_regressions": len(candidate_regressions),
            "candidate_success_delta": (
                model_rollouts["candidate"]["successes"]
                - model_rollouts["baseline"]["successes"]
            ),
            "candidate_success_rate_delta": (
                model_rollouts["candidate"]["success_rate"]
                - model_rollouts["baseline"]["success_rate"]
            ),
            "improved_starts": candidate_improvements,
            "regression_instances": candidate_regressions,
        }
        scenario_reports.append(
            {
                "scenario_id": scenario_id,
                "width": scene["width"],
                "height": scene["height"],
                "wall_count": len(wall_set),
                "start_count": len(starts),
                "models": model_rollouts,
                "paired_comparison": paired_comparison,
            }
        )

    report = {
        "report_version": (
            "3.0.0"
            if CYCLE_ESCAPE_MODEL_VERSION in model_pair
            else "2.0.0" if HISTORY_MODEL_VERSION in model_pair else "1.0.0"
        ),
        "signature": "OpenAI-Codex",
        "synthetic_environment": True,
        "evaluation_uses_teacher_paths": False,
        "evaluation_uses_teacher_actions": False,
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
    _write_json_text_file(report_output_path, report)
    return {"saved": True, "report_output": str(report_output_path), "report": report}


def train_and_evaluate(
    dataset_path: Path,
    model_output_path: Path,
    holdout_scenario: str | list[str],
    epochs: int = 400,
    seed: int = 2026,
    history_aware: bool = False,
    checkpoint_output_path: Path | None = None,
    resume_from_path: Path | None = None,
    max_epochs_this_run: int | None = None,
    cycle_escape: bool = False,
) -> dict:
    """Train on all but one scenario and save metrics plus learned weights."""
    holdout_scenarios = [holdout_scenario] if isinstance(holdout_scenario, str) else list(holdout_scenario)
    if not holdout_scenarios or len(set(holdout_scenarios)) != len(holdout_scenarios):
        raise ValueError("At least one unique holdout scenario is required.")
    if history_aware and cycle_escape:
        raise ValueError("--cycle-escape already includes the history-aware policy; choose one option.")
    if resume_from_path is not None and checkpoint_output_path is None:
        raise ValueError("--resume-from requires a new --checkpoint-output path.")
    if max_epochs_this_run is not None and max_epochs_this_run < 1:
        raise ValueError("--max-epochs-this-run must be at least 1.")
    if max_epochs_this_run is not None and checkpoint_output_path is None:
        raise ValueError("--max-epochs-this-run requires --checkpoint-output.")
    if checkpoint_output_path is not None:
        protected_paths = [dataset_path.resolve(), model_output_path.resolve()]
        if resume_from_path is not None:
            protected_paths.append(resume_from_path.resolve())
        if checkpoint_output_path.resolve() in protected_paths:
            raise ValueError("Checkpoint output must use a new path distinct from the dataset, model, and source checkpoint.")
        if checkpoint_output_path.exists():
            raise FileExistsError(f"Checkpoint output already exists: {checkpoint_output_path}")
        if model_output_path.exists():
            raise FileExistsError(f"Model output already exists: {model_output_path}")

    verification = verify_demonstration(dataset_path)
    if not verification["valid"]:
        raise ValueError(f"Dataset failed demonstration validation: {verification['errors']}")
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()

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
            history_aware,
            dataset_sha256,
            checkpoint_output_path,
            resume_from_path,
            max_epochs_this_run,
            cycle_escape,
        )
    if history_aware or cycle_escape:
        option = "--cycle-escape" if cycle_escape else "--history-aware"
        raise ValueError(f"{option} requires obstacle demonstration schema 3.0.0.")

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

    configuration = _training_configuration(
        dataset_sha256,
        training_records,
        [holdout_id],
        epochs,
        seed,
        FEATURE_SPEC,
        MODEL_VERSION,
        "multiclass-softmax-regression-sgd",
        False,
    )
    weights, progress = _fit_training_weights(
        training_records,
        epochs,
        seed,
        FEATURE_SPEC,
        configuration,
        checkpoint_output_path,
        resume_from_path,
        max_epochs_this_run,
    )
    if progress["completed_epochs"] < epochs:
        return {
            "saved": False,
            "status": "paused",
            "checkpoint_output": str(checkpoint_output_path),
            "training_progress": {
                "completed_epochs": progress["completed_epochs"],
                "total_epochs": epochs,
            },
        }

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
    _write_json_text_file(model_output_path, report)

    result = {
        "saved": True,
        "status": "completed",
        "model_output": str(model_output_path),
        "training": report["training"],
        "evaluation": report["evaluation"],
        "synthetic_data": True,
    }
    if checkpoint_output_path is not None:
        result["checkpoint_output"] = str(checkpoint_output_path)
    return result


def _train_obstacle_model(
    records: list[dict],
    model_output_path: Path,
    holdout_scenarios: list[str],
    epochs: int,
    seed: int,
    history_aware: bool = False,
    dataset_sha256: str = "",
    checkpoint_output_path: Path | None = None,
    resume_from_path: Path | None = None,
    max_epochs_this_run: int | None = None,
    cycle_escape: bool = False,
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

    feature_spec = OBSTACLE_FEATURE_SPEC
    uses_history = history_aware or cycle_escape
    model_version = (
        CYCLE_ESCAPE_MODEL_VERSION
        if cycle_escape
        else HISTORY_MODEL_VERSION if history_aware else OBSTACLE_MODEL_VERSION
    )
    algorithm = (
        CYCLE_ESCAPE_ALGORITHM
        if cycle_escape
        else HISTORY_ALGORITHM if history_aware else OBSTACLE_ALGORITHM
    )
    configuration = _training_configuration(
        dataset_sha256,
        training_records,
        holdout_scenarios,
        epochs,
        seed,
        feature_spec,
        model_version,
        algorithm,
        history_aware,
        cycle_escape,
    )
    weights, progress = _fit_training_weights(
        records=training_records,
        epochs=epochs,
        seed=seed,
        feature_spec=feature_spec,
        configuration=configuration,
        checkpoint_output_path=checkpoint_output_path,
        resume_from_path=resume_from_path,
        max_epochs_this_run=max_epochs_this_run,
    )
    if progress["completed_epochs"] < epochs:
        return {
            "saved": False,
            "status": "paused",
            "checkpoint_output": str(checkpoint_output_path),
            "training_progress": {
                "completed_epochs": progress["completed_epochs"],
                "total_epochs": epochs,
            },
        }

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
                weights,
                holdout_records,
                feature_spec,
            ),
            "rollouts": _evaluate_rollouts(
                weights,
                scene,
                feature_spec,
                history_policy=uses_history,
                cycle_escape_policy=cycle_escape,
            ),
        }

    training_metadata = {
        "sample_count": len(training_records),
        "scenario_ids": training_scenarios,
        "excluded_scenario_ids": list(holdout_scenarios),
        "epochs": epochs,
        "seed": seed,
    }
    evaluation_metadata = {
        "holdout_scenario_ids": list(holdout_scenarios),
        "per_scenario": per_scenario,
        "predictions_use_only_model_features": True,
    }
    if history_aware:
        evaluation_metadata.update(
            {
                "predictions_use_only_model_features": False,
                "predictions_use_model_features_and_observed_history": True,
                "action_accuracy_uses_only_model_features": True,
                "rollout_uses_teacher_actions": False,
                "history_window": HISTORY_WINDOW,
                "history_action_selection": (
                    f"Rank legal actions by model probability; skip episode-visited destinations and "
                    f"the last {HISTORY_WINDOW} observed positions when another legal destination "
                    "exists, then fall back to the highest-ranked legal action."
                ),
            }
        )
    elif cycle_escape:
        evaluation_metadata.update(
            {
                "predictions_use_only_model_features": False,
                "predictions_use_model_features_and_observed_history": True,
                "action_accuracy_uses_only_model_features": True,
                "rollout_uses_teacher_actions": False,
                "history_window": HISTORY_WINDOW,
                "cycle_escape_action_budget": CYCLE_ESCAPE_ACTION_BUDGET,
                "cycle_escape_action_selection": (
                    "At a repeated position, choose the highest-scoring legal action not yet "
                    f"attempted from that position; allow at most {CYCLE_ESCAPE_ACTION_BUDGET} "
                    "such actions per rollout, then report a cycle failure."
                ),
            }
        )
    report = {
        "model_version": model_version,
        "algorithm": algorithm,
        "feature_spec": list(feature_spec),
        "class_labels": list(ACTION_LABELS),
        "weights": weights,
        "synthetic_data": True,
        "training": training_metadata,
        "evaluation": evaluation_metadata,
    }
    if cycle_escape:
        report["inference_policy"] = {
            "history_window": HISTORY_WINDOW,
            "history_contents": "prior observed positions and actions from this rollout only",
            "selection": evaluation_metadata["cycle_escape_action_selection"],
            "cycle_escape_action_budget": CYCLE_ESCAPE_ACTION_BUDGET,
        }
    elif history_aware:
        report["inference_policy"] = {
            "history_window": HISTORY_WINDOW,
            "history_contents": "prior observed positions and actions from this rollout only",
            "selection": evaluation_metadata["history_action_selection"],
        }
    model_output_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json_text_file(model_output_path, report)
    result = {
        "saved": True,
        "status": "completed",
        "model_output": str(model_output_path),
        "training": report["training"],
        "evaluation": report["evaluation"],
        "synthetic_data": True,
    }
    if checkpoint_output_path is not None:
        result["checkpoint_output"] = str(checkpoint_output_path)
    return result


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
    parser.add_argument("--compare-models", nargs=2, metavar=("BASELINE_MODEL", "CANDIDATE_MODEL"), help="Compare a supported model pair on identical held-out obstacle starts.")
    parser.add_argument("--report-output", metavar="OUTPUT_PATH", help="New JSON path for cross-scenario paired results and retained failures.")
    parser.add_argument("--history-aware", action="store_true", help="Create model v3 with a three-step observed position/action history and visited-cell-aware action selection. Requires obstacle schema 3.0.0.")
    parser.add_argument("--cycle-escape", action="store_true", help="Create model v4 with history-aware, model-ranked retries from repeated cells; bounded to three escape actions per rollout. Requires obstacle schema 3.0.0.")
    parser.add_argument("--epochs", type=int, default=400, help="SGD passes over training records (default: 400).")
    parser.add_argument("--seed", type=int, default=2026, help="Shuffle seed (default: 2026).")
    parser.add_argument("--checkpoint-output", metavar="NEW_PATH", help="Create and update a new resumable training checkpoint after every epoch. Existing paths are preserved.")
    parser.add_argument("--resume-from", metavar="CHECKPOINT_PATH", help="Read a prior checkpoint and continue without modifying its source file.")
    parser.add_argument("--max-epochs-this-run", type=int, metavar="COUNT", help="Pause after this many additional epochs and save progress; requires --checkpoint-output.")
    args = parser.parse_args(argv)

    prediction_args = (args.scenario_id, args.start_x, args.start_y, args.max_steps)
    required_training_args = (args.dataset, args.holdout_scenario, args.model_output)
    training_options = (
        *required_training_args,
        args.checkpoint_output,
        args.resume_from,
        args.max_epochs_this_run,
    )
    if args.compare_models is not None:
        if (
            args.model_input is not None
            or any(value is not None for value in training_options)
            or args.history_aware
            or args.cycle_escape
        ):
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
        if (
            any(value is not None for value in training_options)
            or args.report_output is not None
            or args.history_aware
            or args.cycle_escape
        ):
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
    if any(value is None for value in required_training_args):
        parser.error("Training requires --dataset, --holdout-scenario, and --model-output.")
    if args.history_aware and args.cycle_escape:
        parser.error("Choose either --history-aware or --cycle-escape; the latter already includes history awareness.")
    if args.resume_from is not None and args.checkpoint_output is None:
        parser.error("--resume-from requires a new --checkpoint-output path.")
    if args.max_epochs_this_run is not None and args.max_epochs_this_run < 1:
        parser.error("--max-epochs-this-run must be at least 1.")
    if args.max_epochs_this_run is not None and args.checkpoint_output is None:
        parser.error("--max-epochs-this-run requires --checkpoint-output.")

    try:
        result = train_and_evaluate(
            Path(args.dataset),
            Path(args.model_output),
            args.holdout_scenario,
            args.epochs,
            args.seed,
            args.history_aware,
            Path(args.checkpoint_output) if args.checkpoint_output is not None else None,
            Path(args.resume_from) if args.resume_from is not None else None,
            args.max_epochs_this_run,
            args.cycle_escape,
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
        return 1

    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_beta_package
