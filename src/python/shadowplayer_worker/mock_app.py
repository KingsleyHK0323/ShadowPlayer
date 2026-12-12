"""ShadowPlayer mock/test application for general functional verification.

Simulates screen capture, input registration, and training progress saving
without targeting any specific game. Used to verify ShadowPlayer's general
functionality before game adapter integration.

Usage:
    python mock_app.py --capture <output_path>
    python mock_app.py --register <input_event>
    python mock_app.py --save-progress <progress_file> <progress_data>
    python mock_app.py --record-demonstration <output_path>
    python mock_app.py --record-grid-demonstration <output_path> [--seed <seed>]
    python mock_app.py --record-obstacle-demonstration <output_path> [--seed <seed>]
    python mock_app.py --record-diverse-obstacle-demonstration <output_path> [--seed <seed>]
    python mock_app.py --verify-demonstration <input_path>

Output:
    A JSON object printed to stdout for each command.
"""

from __future__ import annotations

import argparse
from collections import deque
import json
import math
import random
import sys
import time
from pathlib import Path

PROTOCOL_VERSION = "1.0.0"
APP_IDENTITY = "shadowplayer-mock-app"
DEMONSTRATION_SCHEMA_VERSION = "1.0.0"
GRID_DEMONSTRATION_SCHEMA_VERSION = "2.0.0"
OBSTACLE_DEMONSTRATION_SCHEMA_VERSION = "3.0.0"
DEMONSTRATION_FRAME_FORMAT = "mock-rgba"
GRID_SCENARIOS = (
    {"scenario_id": "train-southeast-5x5", "width": 5, "height": 5, "goal": {"x": 4, "y": 4}},
    {"scenario_id": "train-southwest-5x5", "width": 5, "height": 5, "goal": {"x": 0, "y": 4}},
    {"scenario_id": "train-northeast-6x5", "width": 6, "height": 5, "goal": {"x": 5, "y": 0}},
    {"scenario_id": "train-center-6x6", "width": 6, "height": 6, "goal": {"x": 2, "y": 3}},
    {"scenario_id": "holdout-northwest-6x6", "width": 6, "height": 6, "goal": {"x": 0, "y": 0}},
)
OBSTACLE_SCENARIOS = (
    {"scenario_id": "train-barrier-x3-gap-y1", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 3, "gap_y": 1},
    {"scenario_id": "train-barrier-x4-gap-y2", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 4, "gap_y": 2},
    {"scenario_id": "train-barrier-x5-gap-y4", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 5, "gap_y": 4},
    {"scenario_id": "train-barrier-x4-gap-y5", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 4, "gap_y": 5},
    {"scenario_id": "holdout-barrier-x2-gap-y0", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 2, "gap_y": 0},
    {"scenario_id": "holdout-barrier-x6-gap-y6", "width": 9, "height": 7, "goal": {"x": 8, "y": 3}, "wall_x": 6, "gap_y": 6},
)


def _vertical_barrier(x: int, gap_y: int | tuple[int, ...]) -> dict:
    gaps = list(gap_y) if isinstance(gap_y, tuple) else [gap_y]
    return {"orientation": "vertical", "coordinate": x, "gaps": gaps}


def _horizontal_barrier(y: int, gap_x: int) -> dict:
    return {"orientation": "horizontal", "coordinate": y, "gap": gap_x}


DIVERSE_OBSTACLE_SCENARIOS = (
    {
        "scenario_id": "train-diverse-horizontal-y1-gap-x1",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_horizontal_barrier(1, 1)],
    },
    {
        "scenario_id": "train-diverse-horizontal-y5-gap-x7",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_horizontal_barrier(5, 7)],
    },
    {
        "scenario_id": "train-diverse-double-vertical-x2-gap-y1-x6-gap-y5",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_vertical_barrier(2, 1), _vertical_barrier(6, 5)],
    },
    {
        "scenario_id": "train-diverse-mixed-v3-gap-y0-y6-h5-gap-x1",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_vertical_barrier(3, (0, 6)), _horizontal_barrier(5, 1)],
    },
    {
        "scenario_id": "holdout-diverse-horizontal-y3-gap-x8",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_horizontal_barrier(3, 8)],
    },
    {
        "scenario_id": "holdout-diverse-double-horizontal-y1-gap-x2-y5-gap-x7",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_horizontal_barrier(1, 2), _horizontal_barrier(5, 7)],
    },
    {
        "scenario_id": "holdout-diverse-double-vertical-x2-gap-y6-x6-gap-y0",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_vertical_barrier(2, 6), _vertical_barrier(6, 0)],
    },
    {
        "scenario_id": "holdout-diverse-mixed-v2-gap-y1-y6-h5-gap-x1",
        "width": 9,
        "height": 7,
        "goal": {"x": 8, "y": 3},
        "barriers": [_vertical_barrier(2, (1, 6)), _horizontal_barrier(5, 1)],
    },
)
ALL_OBSTACLE_SCENARIOS = OBSTACLE_SCENARIOS + DIVERSE_OBSTACLE_SCENARIOS
GRID_ACTION_DELTAS = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}


def create_placeholder_frame(frame_id: str) -> dict:
    """Return metadata for a simulated screen observation."""
    return {
        "captured_at": time.time(),
        "frame_id": frame_id,
        "width": 1920,
        "height": 1080,
        "format": DEMONSTRATION_FRAME_FORMAT,
    }


def capture_screen(output_path: Path) -> dict:
    """Simulate screen capture by writing a placeholder frame to output_path.

    No real screen capture or game interaction is performed; this is a
    general-purpose functional verification stub.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame = create_placeholder_frame(str(output_path))
    output_path.write_text(
        json.dumps(frame, separators=(",", ":")),
        encoding="utf-8",
    )
    return {
        "captured": True,
        "output": str(output_path),
        "frame": frame,
    }


def register_input(input_event: str) -> dict:
    """Simulate registering an input event.

    No real device or game input is intercepted; this is a general-purpose
    functional verification stub.
    """
    return {
        "registered": True,
        "input_event": input_event,
        "at": time.time(),
    }


def save_progress(progress_file: Path, progress_data: str) -> dict:
    """Simulate saving training progress to progress_file.

    No real training state is persisted; this is a general-purpose functional
    verification stub.
    """
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    progress_file.write_text(progress_data)
    return {
        "saved": True,
        "to": str(progress_file),
        "bytes": len(progress_data.encode("utf-8")),
    }


def record_demonstration(output_path: Path) -> dict:
    """Write paired simulated observations and input events as JSONL."""
    actions = ("move_right", "jump")
    records = []

    for index, input_event in enumerate(actions, start=1):
        observation = create_placeholder_frame(f"mock-frame-{index:04d}")
        registered_event = register_input(input_event)
        records.append(
            {
                "schema_version": DEMONSTRATION_SCHEMA_VERSION,
                "sample_id": f"mock-demonstration-{index:04d}",
                "source": APP_IDENTITY,
                "synthetic": True,
                "observation": observation,
                "action": {
                    "input_event": registered_event["input_event"],
                    "recorded_at": registered_event["at"],
                },
            }
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_records = "".join(
        json.dumps(record, separators=(",", ":")) + "\n" for record in records
    )
    with output_path.open("x", encoding="utf-8") as output_file:
        output_file.write(serialized_records)

    return {
        "saved": True,
        "output": str(output_path),
        "sample_count": len(records),
        "source": APP_IDENTITY,
        "synthetic": True,
    }


def record_grid_demonstration(output_path: Path, seed: int = 2026) -> dict:
    """Write synthetic goal-directed grid episodes with state-action pairs."""
    rng = random.Random(seed)
    records = []
    episode_count = 0

    for scenario in GRID_SCENARIOS:
        goal = scenario["goal"]
        for start_y in range(scenario["height"]):
            for start_x in range(scenario["width"]):
                if (start_x, start_y) == (goal["x"], goal["y"]):
                    continue
                episode_count += 1
                episode_id = (
                    f"{scenario['scenario_id']}-start-{start_x}-{start_y}"
                )
                x, y = start_x, start_y
                step_index = 0
                while (x, y) != (goal["x"], goal["y"]):
                    reducing_actions = []
                    if x < goal["x"]:
                        reducing_actions.append("right")
                    elif x > goal["x"]:
                        reducing_actions.append("left")
                    if y < goal["y"]:
                        reducing_actions.append("down")
                    elif y > goal["y"]:
                        reducing_actions.append("up")
                    action = rng.choice(reducing_actions)
                    records.append(
                        {
                            "schema_version": GRID_DEMONSTRATION_SCHEMA_VERSION,
                            "sample_id": f"grid-sample-{len(records) + 1:06d}",
                            "source": APP_IDENTITY,
                            "synthetic": True,
                            "scenario_id": scenario["scenario_id"],
                            "episode_id": episode_id,
                            "step_index": step_index,
                            "scene": scenario,
                            "observation": {"position": {"x": x, "y": y}},
                            "action": {"input_event": action},
                        }
                    )
                    dx, dy = GRID_ACTION_DELTAS[action]
                    x += dx
                    y += dy
                    step_index += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_records = "".join(
        json.dumps(record, separators=(",", ":")) + "\n" for record in records
    )
    with output_path.open("x", encoding="utf-8") as output_file:
        output_file.write(serialized_records)

    return {
        "saved": True,
        "output": str(output_path),
        "schema_version": GRID_DEMONSTRATION_SCHEMA_VERSION,
        "sample_count": len(records),
        "episode_count": episode_count,
        "scenario_ids": [scenario["scenario_id"] for scenario in GRID_SCENARIOS],
        "source": APP_IDENTITY,
        "synthetic": True,
    }


def _obstacle_scene(scenario: dict) -> dict:
    """Return the visible grid scene represented by an obstacle scenario."""
    if "barriers" not in scenario:
        walls = [
            {"x": scenario["wall_x"], "y": y}
            for y in range(scenario["height"])
            if y != scenario["gap_y"]
        ]
    else:
        wall_cells = set()
        for barrier in scenario["barriers"]:
            orientation = barrier["orientation"]
            coordinate = barrier["coordinate"]
            gaps = set(barrier.get("gaps", [barrier.get("gap")]))
            if orientation == "vertical":
                wall_cells.update(
                    (coordinate, y) for y in range(scenario["height"]) if y not in gaps
                )
            elif orientation == "horizontal":
                wall_cells.update(
                    (x, coordinate) for x in range(scenario["width"]) if x not in gaps
                )
            else:
                raise ValueError(f"Unknown barrier orientation: {orientation!r}.")
        walls = [
            {"x": x, "y": y}
            for x, y in sorted(wall_cells, key=lambda cell: (cell[1], cell[0]))
        ]
    return {
        "scenario_id": scenario["scenario_id"],
        "width": scenario["width"],
        "height": scenario["height"],
        "goal": dict(scenario["goal"]),
        "walls": walls,
    }


def _obstacle_teacher_path(scene: dict, start: tuple[int, int], rng: random.Random) -> list[tuple[tuple[int, int], str]]:
    """Find a shortest legal path for synthetic labels using breadth-first search."""
    walls = {(wall["x"], wall["y"]) for wall in scene["walls"]}
    goal = (scene["goal"]["x"], scene["goal"]["y"])
    queue = deque([start])
    previous: dict[tuple[int, int], tuple[tuple[int, int], str] | None] = {start: None}

    while queue:
        position = queue.popleft()
        if position == goal:
            break
        actions = list(GRID_ACTION_DELTAS.items())
        rng.shuffle(actions)
        for action, (dx, dy) in actions:
            neighbor = (position[0] + dx, position[1] + dy)
            if not (
                0 <= neighbor[0] < scene["width"]
                and 0 <= neighbor[1] < scene["height"]
            ):
                continue
            if neighbor in walls or neighbor in previous:
                continue
            previous[neighbor] = (position, action)
            queue.append(neighbor)

    if goal not in previous:
        raise ValueError(f"Scenario {scene['scenario_id']!r} has an unreachable goal.")
    path = []
    position = goal
    while position != start:
        prior, action = previous[position]
        path.append((prior, action))
        position = prior
    path.reverse()
    return path


def _record_obstacle_scenarios(
    output_path: Path,
    seed: int,
    scenarios: tuple[dict, ...],
) -> dict:
    """Write synthetic trajectories for the supplied obstacle layouts."""
    rng = random.Random(seed)
    records = []
    episode_count = 0
    temporary_manhattan_increase_count = 0

    for scenario in scenarios:
        scene = _obstacle_scene(scenario)
        walls = {(wall["x"], wall["y"]) for wall in scene["walls"]}
        goal = (scene["goal"]["x"], scene["goal"]["y"])
        for start_y in range(scene["height"]):
            for start_x in range(scene["width"]):
                start = (start_x, start_y)
                if start in walls or start == goal:
                    continue
                episode_count += 1
                episode_id = f"{scenario['scenario_id']}-start-{start_x}-{start_y}"
                path = _obstacle_teacher_path(scene, start, rng)
                for step_index, (position, action) in enumerate(path):
                    dx, dy = GRID_ACTION_DELTAS[action]
                    next_position = (position[0] + dx, position[1] + dy)
                    before_distance = abs(position[0] - goal[0]) + abs(position[1] - goal[1])
                    after_distance = abs(next_position[0] - goal[0]) + abs(next_position[1] - goal[1])
                    if after_distance > before_distance:
                        temporary_manhattan_increase_count += 1
                    records.append(
                        {
                            "schema_version": OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
                            "sample_id": f"obstacle-sample-{len(records) + 1:06d}",
                            "source": APP_IDENTITY,
                            "synthetic": True,
                            "scenario_id": scenario["scenario_id"],
                            "episode_id": episode_id,
                            "step_index": step_index,
                            "scene": scene,
                            "observation": {
                                "position": {"x": position[0], "y": position[1]},
                                "visible_walls": scene["walls"],
                            },
                            "action": {"input_event": action},
                        }
                    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_records = "".join(
        json.dumps(record, separators=(",", ":")) + "\n" for record in records
    )
    with output_path.open("x", encoding="utf-8") as output_file:
        output_file.write(serialized_records)

    return {
        "saved": True,
        "output": str(output_path),
        "schema_version": OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
        "sample_count": len(records),
        "episode_count": episode_count,
        "temporary_manhattan_increase_count": temporary_manhattan_increase_count,
        "scenario_ids": [scenario["scenario_id"] for scenario in scenarios],
        "source": APP_IDENTITY,
        "synthetic": True,
    }


def record_obstacle_demonstration(output_path: Path, seed: int = 2026) -> dict:
    """Write synthetic trajectories for the six original vertical-barrier layouts."""
    return _record_obstacle_scenarios(output_path, seed, OBSTACLE_SCENARIOS)


def record_diverse_obstacle_demonstration(output_path: Path, seed: int = 2026) -> dict:
    """Write original and diverse-orientation, multi-barrier obstacle layouts."""
    return _record_obstacle_scenarios(output_path, seed, ALL_OBSTACLE_SCENARIOS)


def _is_finite_number(value: object) -> bool:
    """Return whether value is a finite JSON number, excluding booleans."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_demonstration_record(record: object) -> str | None:
    """Return the first schema error for a demonstration record, if any."""
    if not isinstance(record, dict):
        return "Record must be a JSON object."
    if record.get("schema_version") == OBSTACLE_DEMONSTRATION_SCHEMA_VERSION:
        return validate_obstacle_demonstration_record(record)
    if record.get("schema_version") == GRID_DEMONSTRATION_SCHEMA_VERSION:
        return validate_grid_demonstration_record(record)
    if record.get("schema_version") != DEMONSTRATION_SCHEMA_VERSION:
        return f"schema_version must be {DEMONSTRATION_SCHEMA_VERSION!r}."
    sample_id = record.get("sample_id")
    if not isinstance(sample_id, str) or not sample_id.strip():
        return "sample_id must be a non-empty string."
    if record.get("source") != APP_IDENTITY:
        return f"source must be {APP_IDENTITY!r}."
    if record.get("synthetic") is not True:
        return "synthetic must be true."

    observation = record.get("observation")
    if not isinstance(observation, dict):
        return "observation must be a JSON object."
    if not _is_finite_number(observation.get("captured_at")):
        return "observation.captured_at must be a finite number."
    frame_id = observation.get("frame_id")
    if not isinstance(frame_id, str) or not frame_id.strip():
        return "observation.frame_id must be a non-empty string."
    for dimension in ("width", "height"):
        value = observation.get(dimension)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return f"observation.{dimension} must be a positive integer."
    if observation.get("format") != DEMONSTRATION_FRAME_FORMAT:
        return f"observation.format must be {DEMONSTRATION_FRAME_FORMAT!r}."

    action = record.get("action")
    if not isinstance(action, dict):
        return "action must be a JSON object."
    input_event = action.get("input_event")
    if not isinstance(input_event, str) or not input_event.strip():
        return "action.input_event must be a non-empty string."
    if not _is_finite_number(action.get("recorded_at")):
        return "action.recorded_at must be a finite number."
    return None


def validate_grid_demonstration_record(record: dict) -> str | None:
    """Validate one synthetic grid state-action sample."""
    sample_id = record.get("sample_id")
    if not isinstance(sample_id, str) or not sample_id.strip():
        return "sample_id must be a non-empty string."
    if record.get("source") != APP_IDENTITY:
        return f"source must be {APP_IDENTITY!r}."
    if record.get("synthetic") is not True:
        return "synthetic must be true."
    scenario_id = record.get("scenario_id")
    episode_id = record.get("episode_id")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        return "scenario_id must be a non-empty string."
    if not isinstance(episode_id, str) or not episode_id.strip():
        return "episode_id must be a non-empty string."
    step_index = record.get("step_index")
    if not isinstance(step_index, int) or isinstance(step_index, bool) or step_index < 0:
        return "step_index must be a non-negative integer."

    scene = record.get("scene")
    if not isinstance(scene, dict) or scene.get("scenario_id") != scenario_id:
        return "scene.scenario_id must match scenario_id."
    dimensions = {}
    for key in ("width", "height"):
        value = scene.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 2:
            return f"scene.{key} must be an integer of at least 2."
        dimensions[key] = value
    goal = scene.get("goal")
    if not isinstance(goal, dict):
        return "scene.goal must be a JSON object."
    goal_position = {}
    for axis, bound in (("x", dimensions["width"]), ("y", dimensions["height"])):
        value = goal.get(axis)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < bound:
            return f"scene.goal.{axis} must be an in-bounds integer."
        goal_position[axis] = value

    observation = record.get("observation")
    if not isinstance(observation, dict) or not isinstance(observation.get("position"), dict):
        return "observation.position must be a JSON object."
    position = observation["position"]
    current = {}
    for axis, bound in (("x", dimensions["width"]), ("y", dimensions["height"])):
        value = position.get(axis)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < bound:
            return f"observation.position.{axis} must be an in-bounds integer."
        current[axis] = value
    if current == goal_position:
        return "observation.position must be before the goal."

    action = record.get("action")
    if not isinstance(action, dict):
        return "action must be a JSON object."
    input_event = action.get("input_event")
    if not isinstance(input_event, str) or input_event not in GRID_ACTION_DELTAS:
        return "action.input_event must be up, down, left, or right."
    dx, dy = GRID_ACTION_DELTAS[input_event]
    next_x, next_y = current["x"] + dx, current["y"] + dy
    if not (0 <= next_x < dimensions["width"] and 0 <= next_y < dimensions["height"]):
        return "action.input_event moves outside the scene."
    old_distance = abs(current["x"] - goal_position["x"]) + abs(current["y"] - goal_position["y"])
    next_distance = abs(next_x - goal_position["x"]) + abs(next_y - goal_position["y"])
    if next_distance != old_distance - 1:
        return "action.input_event must move one step toward the goal."
    return None


def validate_obstacle_demonstration_record(record: dict) -> str | None:
    """Validate one obstacle-aware sample while allowing legal detours."""
    sample_id = record.get("sample_id")
    if not isinstance(sample_id, str) or not sample_id.strip():
        return "sample_id must be a non-empty string."
    if record.get("source") != APP_IDENTITY:
        return f"source must be {APP_IDENTITY!r}."
    if record.get("synthetic") is not True:
        return "synthetic must be true."
    scenario_id = record.get("scenario_id")
    episode_id = record.get("episode_id")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        return "scenario_id must be a non-empty string."
    if not isinstance(episode_id, str) or not episode_id.strip():
        return "episode_id must be a non-empty string."
    step_index = record.get("step_index")
    if not isinstance(step_index, int) or isinstance(step_index, bool) or step_index < 0:
        return "step_index must be a non-negative integer."

    scene = record.get("scene")
    if not isinstance(scene, dict) or scene.get("scenario_id") != scenario_id:
        return "scene.scenario_id must match scenario_id."
    dimensions = {}
    for key in ("width", "height"):
        value = scene.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 2:
            return f"scene.{key} must be an integer of at least 2."
        dimensions[key] = value
    goal = scene.get("goal")
    if not isinstance(goal, dict):
        return "scene.goal must be a JSON object."
    goal_position = {}
    for axis, bound in (("x", dimensions["width"]), ("y", dimensions["height"])):
        value = goal.get(axis)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < bound:
            return f"scene.goal.{axis} must be an in-bounds integer."
        goal_position[axis] = value

    def parse_wall_list(raw_walls: object, field_name: str) -> set[tuple[int, int]] | str:
        if not isinstance(raw_walls, list):
            return f"{field_name} must be a JSON array."
        parsed = set()
        for index, wall in enumerate(raw_walls):
            if not isinstance(wall, dict):
                return f"{field_name}[{index}] must be a JSON object."
            x, y = wall.get("x"), wall.get("y")
            if (
                not isinstance(x, int)
                or isinstance(x, bool)
                or not isinstance(y, int)
                or isinstance(y, bool)
                or not (0 <= x < dimensions["width"] and 0 <= y < dimensions["height"])
            ):
                return f"{field_name}[{index}] must be an in-bounds integer coordinate."
            coordinate = (x, y)
            if coordinate in parsed:
                return f"{field_name} must not contain duplicate walls."
            if coordinate == (goal_position["x"], goal_position["y"]):
                return f"{field_name} must not block the goal."
            parsed.add(coordinate)
        return parsed

    scene_walls = parse_wall_list(scene.get("walls"), "scene.walls")
    if isinstance(scene_walls, str):
        return scene_walls
    observation = record.get("observation")
    if not isinstance(observation, dict) or not isinstance(observation.get("position"), dict):
        return "observation.position must be a JSON object."
    visible_walls = parse_wall_list(observation.get("visible_walls"), "observation.visible_walls")
    if isinstance(visible_walls, str):
        return visible_walls
    if visible_walls != scene_walls:
        return "observation.visible_walls must match the full visible scene wall map."

    position = observation["position"]
    current = {}
    for axis, bound in (("x", dimensions["width"]), ("y", dimensions["height"])):
        value = position.get(axis)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < bound:
            return f"observation.position.{axis} must be an in-bounds integer."
        current[axis] = value
    current_tuple = (current["x"], current["y"])
    if current_tuple in scene_walls:
        return "observation.position must not be inside a wall."
    if current == goal_position:
        return "observation.position must be before the goal."

    action = record.get("action")
    if not isinstance(action, dict):
        return "action must be a JSON object."
    input_event = action.get("input_event")
    if not isinstance(input_event, str) or input_event not in GRID_ACTION_DELTAS:
        return "action.input_event must be up, down, left, or right."
    dx, dy = GRID_ACTION_DELTAS[input_event]
    next_position = (current["x"] + dx, current["y"] + dy)
    if not (0 <= next_position[0] < dimensions["width"] and 0 <= next_position[1] < dimensions["height"]):
        return "action.input_event moves outside the scene."
    if next_position in scene_walls:
        return "action.input_event crosses a wall."
    return None


def verify_demonstration(input_path: Path) -> dict:
    """Read and validate a JSONL demonstration file without modifying it."""
    errors = []
    sample_ids: dict[str, int] = {}
    sample_count = 0
    line_count = 0
    episodes: dict[str, dict] = {}
    closed_episodes: set[str] = set()
    last_episode_id: str | None = None
    scenario_scenes: dict[str, dict] = {}

    try:
        with input_path.open("rb") as input_file:
            for line_number, raw_line in enumerate(input_file, start=1):
                line_count = line_number
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid UTF-8 near byte {error.start} on this line.",
                        }
                    )
                    continue

                if not line.strip():
                    errors.append(
                        {
                            "line": line_number,
                            "error": "Blank lines are not valid JSONL records.",
                        }
                    )
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid JSON at column {error.colno}: {error.msg}.",
                        }
                    )
                    continue
                except (RecursionError, ValueError) as error:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"Invalid JSON: {error}",
                        }
                    )
                    continue

                schema_error = validate_demonstration_record(record)
                if schema_error is not None:
                    errors.append({"line": line_number, "error": schema_error})
                    continue

                sample_id = record["sample_id"]
                if sample_id in sample_ids:
                    errors.append(
                        {
                            "line": line_number,
                            "error": f"sample_id duplicates line {sample_ids[sample_id]}.",
                        }
                    )
                    continue

                if record["schema_version"] in (
                    GRID_DEMONSTRATION_SCHEMA_VERSION,
                    OBSTACLE_DEMONSTRATION_SCHEMA_VERSION,
                ):
                    episode_id = record["episode_id"]
                    if last_episode_id is not None and episode_id != last_episode_id:
                        closed_episodes.add(last_episode_id)
                    if episode_id in closed_episodes:
                        errors.append({"line": line_number, "error": "Episode records must be contiguous."})
                        continue
                    episode = episodes.get(episode_id)
                    scene = record["scene"]
                    known_scene = scenario_scenes.get(record["scenario_id"])
                    if known_scene is not None and known_scene != scene:
                        errors.append({"line": line_number, "error": "scenario_id has inconsistent scene metadata."})
                        continue
                    if episode is None:
                        if record["step_index"] != 0:
                            errors.append({"line": line_number, "error": "First episode step_index must be 0."})
                            continue
                        episode = {
                            "line": line_number,
                            "scenario_id": record["scenario_id"],
                            "scene": scene,
                            "next_step": 0,
                            "next_position": None,
                            "ended": False,
                        }
                        episodes[episode_id] = episode
                        scenario_scenes[record["scenario_id"]] = scene
                    if episode["ended"]:
                        errors.append({"line": line_number, "error": "Episode has records after reaching its goal."})
                        continue
                    if record["step_index"] != episode["next_step"]:
                        errors.append({"line": line_number, "error": "Episode step_index values must be consecutive from 0."})
                        continue
                    if episode["scenario_id"] != record["scenario_id"] or episode["scene"] != scene:
                        errors.append({"line": line_number, "error": "Episode scene metadata must remain constant."})
                        continue
                    position = record["observation"]["position"]
                    if episode["next_position"] is not None and position != episode["next_position"]:
                        errors.append({"line": line_number, "error": "Observation position does not match the preceding action."})
                        continue
                    dx, dy = GRID_ACTION_DELTAS[record["action"]["input_event"]]
                    next_position = {"x": position["x"] + dx, "y": position["y"] + dy}
                    episode["next_step"] += 1
                    episode["next_position"] = next_position
                    episode["ended"] = next_position == scene["goal"]
                    last_episode_id = episode_id

                sample_ids[sample_id] = line_number
                sample_count += 1
    except OSError as error:
        errors.append({"line": None, "error": f"Unable to read file: {error}"})

    if line_count == 0 and not errors:
        errors.append({"line": 1, "error": "File contains no demonstration records."})
    for episode in episodes.values():
        if not episode["ended"]:
            errors.append({"line": episode["line"], "error": "Episode does not reach its goal."})

    return {
        "valid": not errors,
        "path": str(input_path),
        "sample_count": sample_count,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    """Entry point for the mock/test application."""
    parser = argparse.ArgumentParser(
        prog="mock_app.py",
        description="ShadowPlayer mock/test app for general functional verification.",
    )
    parser.add_argument(
        "--capture",
        nargs="?",
        metavar="OUTPUT_PATH",
        help="Simulate screen capture and write a placeholder frame to OUTPUT_PATH.",
    )
    parser.add_argument(
        "--register",
        nargs="?",
        metavar="INPUT_EVENT",
        help="Simulate registering an INPUT_EVENT.",
    )
    parser.add_argument(
        "--save-progress",
        nargs=2,
        metavar=("PROGRESS_FILE", "PROGRESS_DATA"),
        help="Simulate saving PROGRESS_DATA to PROGRESS_FILE.",
    )
    parser.add_argument(
        "--record-demonstration",
        metavar="OUTPUT_PATH",
        help="Save paired mock screen observations and input events as JSONL.",
    )
    parser.add_argument(
        "--record-grid-demonstration",
        metavar="OUTPUT_PATH",
        help="Save synthetic goal-directed grid episodes as state-action JSONL.",
    )
    parser.add_argument(
        "--record-obstacle-demonstration",
        metavar="OUTPUT_PATH",
        help="Save synthetic grid episodes that navigate around visible walls.",
    )
    parser.add_argument(
        "--record-diverse-obstacle-demonstration",
        metavar="OUTPUT_PATH",
        help="Save schema 3.0.0 episodes across vertical, horizontal, and multi-barrier layouts.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=2026,
        help="Seed used for grid demonstration tie-breaking (default: 2026).",
    )
    parser.add_argument(
        "--verify-demonstration",
        metavar="INPUT_PATH",
        help="Read and validate a demonstration JSONL file.",
    )
    args = parser.parse_args(argv)

    record_outputs = (
        args.record_demonstration,
        args.record_grid_demonstration,
        args.record_obstacle_demonstration,
        args.record_diverse_obstacle_demonstration,
    )
    if sum(output is not None for output in record_outputs) > 1:
        parser.error("Select only one demonstration recording command.")

    if args.verify_demonstration is not None:
        result = verify_demonstration(Path(args.verify_demonstration))
        print(json.dumps(result, separators=(",", ":")))
        return 0 if result["valid"] else 1

    if args.record_demonstration is not None:
        try:
            result = record_demonstration(Path(args.record_demonstration))
        except FileExistsError:
            print(
                json.dumps(
                    {"error": "Output file already exists."},
                    separators=(",", ":"),
                ),
                file=sys.stderr,
            )
            return 1
        except OSError as error:
            print(
                json.dumps({"error": str(error)}, separators=(",", ":")),
                file=sys.stderr,
            )
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.record_grid_demonstration is not None:
        try:
            result = record_grid_demonstration(Path(args.record_grid_demonstration), args.seed)
        except FileExistsError:
            print(
                json.dumps({"error": "Output file already exists."}, separators=(",", ":")),
                file=sys.stderr,
            )
            return 1
        except OSError as error:
            print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.record_obstacle_demonstration is not None:
        try:
            result = record_obstacle_demonstration(Path(args.record_obstacle_demonstration), args.seed)
        except FileExistsError:
            print(
                json.dumps({"error": "Output file already exists."}, separators=(",", ":")),
                file=sys.stderr,
            )
            return 1
        except (OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.record_diverse_obstacle_demonstration is not None:
        try:
            result = record_diverse_obstacle_demonstration(
                Path(args.record_diverse_obstacle_demonstration), args.seed
            )
        except FileExistsError:
            print(
                json.dumps({"error": "Output file already exists."}, separators=(",", ":")),
                file=sys.stderr,
            )
            return 1
        except (OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}, separators=(",", ":")), file=sys.stderr)
            return 1
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.capture is not None:
        result = capture_screen(Path(args.capture))
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.register is not None:
        result = register_input(args.register)
        print(json.dumps(result, separators=(",", ":")))
        return 0

    if args.save_progress is not None:
        progress_file, progress_data = args.save_progress
        result = save_progress(Path(progress_file), progress_data)
        print(json.dumps(result, separators=(",", ":")))
        return 0

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

# Signature: OpenCode

# Signature: OpenCode

# Signature: OpenAI-Codex
