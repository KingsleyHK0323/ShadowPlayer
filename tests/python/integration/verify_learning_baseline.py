#!/usr/bin/env python3
"""Reproduce the fixed five-seed B6 synthetic learning comparison.

Run from the Source_Code repository root with:
    python -I -B tests/python/integration/verify_learning_baseline.py --output <brand-new-directory>

The verifier uses only the repository's public command-line entry points. It
writes a compact result for each seed and one aggregate summary beneath the
new output directory. Intermediate datasets, models, and full CLI reports are
kept in a temporary child directory and removed when the run ends.

Signature: OpenAI-Codex
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import stat
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
MOCK_APP = Path("src/python/shadowplayer_worker/mock_app.py")
TRAINER = Path("src/python/shadowplayer_worker/imitation_learning.py")

SEEDS = (1601, 1801, 2027, 31415, 27182)
LEGACY_HOLDOUTS = (
    "holdout-barrier-x2-gap-y0",
    "holdout-barrier-x6-gap-y6",
)
EVALUATION_SCENARIOS = (
    "holdout-diverse-horizontal-y3-gap-x8",
    "holdout-diverse-double-horizontal-y1-gap-x2-y5-gap-x7",
    "holdout-diverse-double-vertical-x2-gap-y6-x6-gap-y0",
    "holdout-diverse-mixed-v2-gap-y1-y6-h5-gap-x1",
)
EXPECTED_SCENARIO_STARTS = {
    EVALUATION_SCENARIOS[0]: 54,
    EVALUATION_SCENARIOS[1]: 46,
    EVALUATION_SCENARIOS[2]: 50,
    EVALUATION_SCENARIOS[3]: 50,
}
ALL_HOLDOUTS = LEGACY_HOLDOUTS + EVALUATION_SCENARIOS

DATASET_SCHEMA = "3.0.0"
EXPECTED_DATASET_SAMPLES = 5546
EXPECTED_DATASET_EPISODES = 744
EXPECTED_TRAINING_SAMPLES = 3085
EXPECTED_TRAINING_SCENARIOS = 8
EXPECTED_HOLDOUT_SCENARIOS = 6
EPOCHS = 120
PAIRED_STARTS_PER_SEED = 200
PAIRED_STARTS_TOTAL = len(SEEDS) * PAIRED_STARTS_PER_SEED
MIN_SEED_SUCCESS_RATE = 0.90
MIN_TOTAL_SUCCESS_RATE = 0.95

MAX_TOTAL_SECONDS = 1800
STAGE_TIMEOUT_SECONDS = {
    "record": 120,
    "verify": 45,
    "train_v2": 300,
    "train_v3": 300,
    "compare": 180,
}
MAX_STDOUT_BYTES = 64 * 1024 * 1024
MAX_STDERR_BYTES = 2 * 1024 * 1024
MAX_DATASET_BYTES = 16 * 1024 * 1024
MAX_MODEL_BYTES = 4 * 1024 * 1024
MAX_COMPARISON_BYTES = 48 * 1024 * 1024
MAX_ROLLOUT_STEPS = 9 * 7 * 4
ALLOWED_ACTIONS = frozenset(("up", "down", "left", "right"))
ALLOWED_FAILURE_REASONS = frozenset(
    ("blocked_by_wall", "cycle", "out_of_bounds", "step_limit")
)


class VerificationFailure(Exception):
    """A path-safe verifier failure with a stable stage and category."""

    def __init__(self, stage: str, code: str) -> None:
        super().__init__(code)
        self.stage = stage
        self.code = code


def _duplicate_rejecting_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> None:
    raise ValueError("non_finite_json_number")


def _loads_json(data: bytes) -> Any:
    return json.loads(
        data.decode("utf-8"),
        object_pairs_hook=_duplicate_rejecting_object,
        parse_constant=_reject_json_constant,
    )


def _read_json(path: Path, byte_limit: int, stage: str) -> Any:
    try:
        size = path.stat().st_size
        if size <= 0 or size > byte_limit:
            raise VerificationFailure(stage, "artifact_size_out_of_bounds")
        data = path.read_bytes()
        if len(data) > byte_limit:
            raise VerificationFailure(stage, "artifact_size_out_of_bounds")
        return _loads_json(data)
    except VerificationFailure:
        raise
    except Exception:
        raise VerificationFailure(stage, "artifact_unreadable_or_invalid") from None


def _write_json_exclusive(path: Path, document: dict[str, Any]) -> None:
    encoded = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(encoded)


def _is_reparse_point(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if is_junction is not None and is_junction():
            return True
        attributes = getattr(path.stat(follow_symlinks=False), "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attributes & reparse_flag)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _create_new_output_directory(raw_path: str) -> Path:
    requested = Path(raw_path).expanduser()
    if not requested.is_absolute():
        requested = ROOT / requested
    if requested.name in ("", ".", ".."):
        raise ValueError("invalid_output_directory")
    lexical_path = Path(os.path.abspath(requested))
    for ancestor in (lexical_path.parent, *lexical_path.parent.parents):
        if _is_reparse_point(ancestor):
            raise ValueError("output_parent_contains_reparse_point")
    try:
        parent = lexical_path.parent.resolve(strict=True)
    except OSError:
        raise ValueError("output_parent_must_exist") from None
    if not parent.is_dir():
        raise ValueError("output_parent_must_exist")
    for ancestor in (parent, *parent.parents):
        if _is_reparse_point(ancestor):
            raise ValueError("output_parent_contains_reparse_point")
    output = parent / lexical_path.name
    if output.exists() or _is_reparse_point(output):
        raise ValueError("output_directory_must_be_new")
    try:
        output.mkdir(exist_ok=False)
    except OSError:
        raise ValueError("output_directory_creation_failed") from None
    if _is_reparse_point(output):
        raise ValueError("output_directory_is_not_a_plain_directory")
    return output


def _runtime_profile() -> tuple[dict[str, Any], list[str]]:
    try:
        pillow_version = importlib.metadata.version("Pillow")
    except importlib.metadata.PackageNotFoundError:
        pillow_version = None
    profile = {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "architecture": "x64" if struct.calcsize("P") == 8 else "non_x64",
        "platform": platform.system().lower(),
        "pillow_version": pillow_version,
    }
    problems = []
    if sys.version_info[:2] != (3, 14):
        problems.append("python_3_14_required")
    if struct.calcsize("P") != 8 or platform.machine().lower() not in (
        "amd64",
        "x86_64",
    ):
        problems.append("windows_x64_required")
    if platform.system() != "Windows":
        problems.append("windows_host_required")
    if pillow_version is None:
        problems.append("pillow_required")
    return profile, problems


def _invoke_cli(
    stage: str,
    cli_path: Path,
    arguments: list[str],
    scratch: Path,
    deadline: float,
    command_counter: list[int],
) -> Any:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise VerificationFailure(stage, "overall_time_budget_exceeded")
    timeout = min(STAGE_TIMEOUT_SECONDS[stage], remaining)
    stage_dir = scratch / "cli"
    stage_dir.mkdir(exist_ok=True)
    stdout_path = stage_dir / f"{command_counter[0] + 1:02d}-{stage}.stdout"
    stderr_path = stage_dir / f"{command_counter[0] + 1:02d}-{stage}.stderr"
    command = [
        sys.executable,
        "-I",
        "-B",
        str(cli_path),
        *arguments,
    ]
    command_counter[0] += 1
    process: subprocess.Popen[bytes] | None = None
    try:
        with stdout_path.open("xb") as stdout_stream, stderr_path.open("xb") as stderr_stream:
            process = subprocess.Popen(
                command,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=stdout_stream,
                stderr=stderr_stream,
                env=os.environ.copy(),
            )
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                code = (
                    "overall_time_budget_exceeded"
                    if timeout >= remaining
                    else "command_timeout"
                )
                raise VerificationFailure(stage, code) from None
    except VerificationFailure:
        raise
    except Exception:
        if process is not None and process.poll() is None:
            try:
                process.kill()
                process.wait(timeout=3)
            except Exception:
                pass
        raise VerificationFailure(stage, "command_start_or_capture_failed") from None
    try:
        stdout_size = stdout_path.stat().st_size
        stderr_size = stderr_path.stat().st_size
        if stdout_size > MAX_STDOUT_BYTES or stderr_size > MAX_STDERR_BYTES:
            raise VerificationFailure(stage, "command_output_limit_exceeded")
        if process is None or process.returncode != 0:
            raise VerificationFailure(stage, "cli_nonzero_exit")
        return _loads_json(stdout_path.read_bytes())
    except VerificationFailure:
        raise
    except Exception:
        raise VerificationFailure(stage, "cli_output_unreadable_or_invalid") from None


def _require(condition: bool, stage: str, code: str) -> None:
    if not condition:
        raise VerificationFailure(stage, code)


def _plain_int(value: Any, stage: str, code: str) -> int:
    _require(type(value) is int, stage, code)
    return value


def _finite_number(value: Any, stage: str, code: str) -> float:
    _require(type(value) in (int, float), stage, code)
    _require(math.isfinite(value), stage, code)
    return float(value)


def _position(
    value: Any,
    width: int,
    height: int,
    stage: str,
    code: str,
    *,
    allow_one_step_outside: bool = False,
) -> dict[str, int]:
    _require(type(value) is dict, stage, code)
    x = _plain_int(value.get("x"), stage, code)
    y = _plain_int(value.get("y"), stage, code)
    if allow_one_step_outside:
        _require(-1 <= x <= width and -1 <= y <= height, stage, code)
    else:
        _require(0 <= x < width and 0 <= y < height, stage, code)
    return {"x": x, "y": y}


def _scene_for_scenario(scenario_id: str) -> dict[str, Any]:
    source_python = str(ROOT / "src" / "python")
    if source_python not in sys.path:
        sys.path.insert(0, source_python)
    try:
        from shadowplayer_worker.cli.imitation_learning import _scene_for_scenario as lookup

        scene = lookup(scenario_id)
    except Exception:
        raise VerificationFailure("compare", "scenario_definition_unavailable") from None
    if type(scene) is not dict:
        raise VerificationFailure("compare", "scenario_definition_unavailable")
    return scene


def _expected_starts(scenario_id: str) -> tuple[dict[str, int], ...]:
    scene = _scene_for_scenario(scenario_id)
    width = _plain_int(scene.get("width"), "compare", "scenario_definition_invalid")
    height = _plain_int(scene.get("height"), "compare", "scenario_definition_invalid")
    goal = _position(scene.get("goal"), width, height, "compare", "scenario_definition_invalid")
    walls_raw = scene.get("walls")
    _require(type(walls_raw) is list, "compare", "scenario_definition_invalid")
    walls = set()
    for wall in walls_raw:
        pos = _position(wall, width, height, "compare", "scenario_definition_invalid")
        walls.add((pos["x"], pos["y"]))
    return tuple(
        {"x": x, "y": y}
        for y in range(height)
        for x in range(width)
        if (x, y) not in walls and (x, y) != (goal["x"], goal["y"])
    )


def _sanitize_cycle_diagnostic(
    value: Any, width: int, height: int, stage: str
) -> dict[str, Any]:
    _require(type(value) is dict, stage, "cycle_diagnostic_invalid")
    repeated = _position(
        value.get("repeated_position"), width, height, stage, "cycle_diagnostic_invalid"
    )
    cycle_start = _plain_int(value.get("cycle_start_step"), stage, "cycle_diagnostic_invalid")
    cycle_length = _plain_int(value.get("cycle_length_steps"), stage, "cycle_diagnostic_invalid")
    escapes = _plain_int(value.get("cycle_escape_actions_used"), stage, "cycle_diagnostic_invalid")
    legal = value.get("legal_actions")
    untried = value.get("untried_legal_actions")
    _require(type(legal) is list and type(untried) is list, stage, "cycle_diagnostic_invalid")
    _require(all(type(action) is str and action in ALLOWED_ACTIONS for action in legal), stage, "cycle_diagnostic_invalid")
    _require(all(type(action) is str and action in ALLOWED_ACTIONS for action in untried), stage, "cycle_diagnostic_invalid")
    _require(len(set(legal)) == len(legal) and len(set(untried)) == len(untried), stage, "cycle_diagnostic_invalid")
    _require(set(untried).issubset(legal), stage, "cycle_diagnostic_invalid")
    _require(1 <= cycle_start <= MAX_ROLLOUT_STEPS and 1 <= cycle_length <= MAX_ROLLOUT_STEPS, stage, "cycle_diagnostic_invalid")
    _require(0 <= escapes <= 3, stage, "cycle_diagnostic_invalid")
    return {
        "repeated_position": repeated,
        "cycle_start_step": cycle_start,
        "cycle_length_steps": cycle_length,
        "legal_actions": list(legal),
        "untried_legal_actions": list(untried),
        "cycle_escape_actions_used": escapes,
    }


def _sanitize_trajectory(
    value: Any, width: int, height: int, expected_steps: int, stage: str
) -> list[dict[str, Any]]:
    _require(type(value) is list and len(value) == expected_steps, stage, "failure_trajectory_missing_or_incomplete")
    _require(len(value) <= MAX_ROLLOUT_STEPS, stage, "failure_trajectory_exceeds_limit")
    result = []
    for index, item in enumerate(value, 1):
        _require(type(item) is dict, stage, "failure_trajectory_invalid")
        step = _plain_int(item.get("step"), stage, "failure_trajectory_invalid")
        _require(step == index, stage, "failure_trajectory_order_invalid")
        start = _position(item.get("from"), width, height, stage, "failure_trajectory_invalid")
        target = _position(
            item.get("to"),
            width,
            height,
            stage,
            "failure_trajectory_invalid",
            allow_one_step_outside=True,
        )
        action = item.get("action")
        _require(type(action) is str and action in ALLOWED_ACTIONS, stage, "failure_trajectory_invalid")
        confidence = _finite_number(item.get("confidence"), stage, "failure_trajectory_invalid")
        _require(0.0 <= confidence <= 1.0, stage, "failure_trajectory_invalid")
        clean: dict[str, Any] = {
            "step": step,
            "from": start,
            "action": action,
            "confidence": confidence,
            "to": target,
        }
        if "history_before_action" in item:
            history = item["history_before_action"]
            _require(type(history) is list and len(history) <= 3, stage, "failure_trajectory_invalid")
            clean_history = []
            for entry in history:
                _require(type(entry) is dict, stage, "failure_trajectory_invalid")
                history_position = _position(
                    entry.get("position"), width, height, stage, "failure_trajectory_invalid"
                )
                history_action = entry.get("action")
                _require(type(history_action) is str and history_action in ALLOWED_ACTIONS, stage, "failure_trajectory_invalid")
                clean_history.append({"position": history_position, "action": history_action})
            reranked = item.get("history_reranked")
            _require(type(reranked) is bool, stage, "failure_trajectory_invalid")
            clean["history_before_action"] = clean_history
            clean["history_reranked"] = reranked
        if "cycle_escape" in item:
            _require(type(item["cycle_escape"]) is bool, stage, "failure_trajectory_invalid")
            clean["cycle_escape"] = item["cycle_escape"]
        delta = {
            "up": (0, -1),
            "down": (0, 1),
            "left": (-1, 0),
            "right": (1, 0),
        }[action]
        _require(
            target == {"x": start["x"] + delta[0], "y": start["y"] + delta[1]},
            stage,
            "failure_trajectory_action_mismatch",
        )
        result.append(clean)
    return result


def _rollout_summary(
    model_data: Any,
    expected_starts: tuple[dict[str, int], ...],
    width: int,
    height: int,
    goal: dict[str, int],
    stage: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    _require(type(model_data) is dict, stage, "model_rollout_invalid")
    _require(
        _plain_int(model_data.get("episode_count"), stage, "model_rollout_invalid")
        == len(expected_starts),
        stage,
        "model_episode_denominator_mismatch",
    )
    per_start = model_data.get("per_start")
    failures = model_data.get("failure_instances")
    _require(type(per_start) is list and type(failures) is list, stage, "model_rollout_invalid")
    _require(len(per_start) == len(expected_starts), stage, "model_start_rows_incomplete")

    failure_by_start: dict[tuple[int, int], dict[str, Any]] = {}
    for failure in failures:
        _require(type(failure) is dict, stage, "failure_instance_invalid")
        start = _position(failure.get("start"), width, height, stage, "failure_instance_invalid")
        key = (start["x"], start["y"])
        _require(key not in failure_by_start, stage, "duplicate_failure_instance")
        failure_by_start[key] = failure

    outcome_rows = []
    failure_reasons: dict[str, int] = {}
    successes = 0
    for index, row in enumerate(per_start):
        _require(type(row) is dict, stage, "model_start_row_invalid")
        start = _position(row.get("start"), width, height, stage, "model_start_row_invalid")
        expected = expected_starts[index]
        _require(start == expected, stage, "model_start_set_or_order_mismatch")
        key = (start["x"], start["y"])
        success = row.get("success")
        _require(type(success) is bool, stage, "model_start_row_invalid")
        status = row.get("status")
        _require(type(status) is str, stage, "model_start_row_invalid")
        steps = _plain_int(row.get("steps_taken"), stage, "model_start_row_invalid")
        _require(0 <= steps <= MAX_ROLLOUT_STEPS, stage, "model_step_count_invalid")
        final_position = _position(row.get("final_position"), width, height, stage, "model_start_row_invalid")
        reason = row.get("failure_reason")
        if success:
            _require(status == "reached_goal" and reason is None, stage, "success_row_invalid")
            _require(final_position == goal, stage, "success_goal_mismatch")
            successes += 1
            outcome: dict[str, Any] = {
                "success": True,
                "status": status,
                "steps_taken": steps,
                "final_position": final_position,
                "failure_reason": None,
            }
        else:
            _require(status == "failed", stage, "failure_row_invalid")
            _require(type(reason) is str and reason in ALLOWED_FAILURE_REASONS, stage, "failure_reason_invalid")
            _require(steps > 0, stage, "failure_step_count_invalid")
            failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
            failure = failure_by_start.pop(key, None)
            _require(type(failure) is dict, stage, "failure_trajectory_missing")
            _require(
                failure.get("failure_reason") == reason
                and failure.get("status") == status
                and failure.get("steps_taken") == steps
                and failure.get("final_position") == row.get("final_position"),
                stage,
                "failure_instance_mismatch",
            )
            trajectory = _sanitize_trajectory(
                failure.get("trajectory"), width, height, steps, stage
            )
            outcome = {
                "success": False,
                "status": status,
                "steps_taken": steps,
                "final_position": final_position,
                "failure_reason": reason,
                "trajectory": trajectory,
            }
            if "cycle_diagnostic" in row:
                diagnostic = _sanitize_cycle_diagnostic(
                    row["cycle_diagnostic"], width, height, stage
                )
                _require(
                    failure.get("cycle_diagnostic") == row.get("cycle_diagnostic"),
                    stage,
                    "cycle_diagnostic_mismatch",
                )
                outcome["cycle_diagnostic"] = diagnostic
        outcome_rows.append({"start": start, "outcome": outcome})

    _require(not failure_by_start, stage, "orphan_failure_instance")
    _require(len(failures) == len(per_start) - successes, stage, "failure_instance_count_mismatch")
    failure_count = len(per_start) - successes
    _require(
        _plain_int(model_data.get("successes"), stage, "model_rollout_invalid") == successes,
        stage,
        "success_count_mismatch",
    )
    _require(
        _plain_int(model_data.get("failures"), stage, "model_rollout_invalid") == failure_count,
        stage,
        "failure_count_mismatch",
    )
    reported_reasons = model_data.get("failure_reasons")
    _require(type(reported_reasons) is dict, stage, "failure_reason_counts_mismatch")
    for reason, count in reported_reasons.items():
        _require(
            type(reason) is str
            and reason in ALLOWED_FAILURE_REASONS
            and type(count) is int
            and count > 0,
            stage,
            "failure_reason_counts_mismatch",
        )
    _require(reported_reasons == failure_reasons, stage, "failure_reason_counts_mismatch")
    rate = _finite_number(model_data.get("success_rate"), stage, "model_rollout_invalid")
    _require(math.isclose(rate, successes / len(per_start), rel_tol=0.0, abs_tol=1e-12), stage, "success_rate_mismatch")
    mean_steps = _finite_number(model_data.get("mean_steps_to_terminal"), stage, "model_rollout_invalid")
    _require(mean_steps >= 0.0, stage, "mean_step_count_invalid")
    summary = {
        "successes": successes,
        "failures": failure_count,
        "success_rate": rate,
        "mean_steps_to_terminal": mean_steps,
        "failure_reasons": failure_reasons,
    }
    return summary, outcome_rows


def _start_keys(values: Any, stage: str, code: str, width: int, height: int) -> set[tuple[int, int]]:
    _require(type(values) is list, stage, code)
    result = set()
    for value in values:
        start = _position(value.get("start") if type(value) is dict else None, width, height, stage, code)
        key = (start["x"], start["y"])
        _require(key not in result, stage, code)
        result.add(key)
    return result


def _comparison_summary(
    report: Any,
    v2_model: dict[str, Any],
    v3_model: dict[str, Any],
    stage: str,
) -> tuple[dict[str, Any], list[str]]:
    _require(type(report) is dict, stage, "comparison_report_invalid")
    issues: list[str] = []
    if (
        report.get("signature") != "OpenAI-Codex"
        or report.get("report_version") != "2.0.0"
        or report.get("synthetic_environment") is not True
        or report.get("evaluation_uses_teacher_paths") is not False
        or report.get("evaluation_uses_teacher_actions") is not False
        or report.get("scenario_split_leakage") is not False
    ):
        issues.append("comparison_integrity_flags_mismatch")
    if report.get("scenario_ids") != list(EVALUATION_SCENARIOS):
        raise VerificationFailure(stage, "evaluation_scenario_set_mismatch")
    baseline_meta = report.get("baseline_model")
    candidate_meta = report.get("candidate_model")
    if type(baseline_meta) is not dict or type(candidate_meta) is not dict:
        raise VerificationFailure(stage, "comparison_model_metadata_missing")
    if (
        baseline_meta.get("model_version") != "2.0.0"
        or candidate_meta.get("model_version") != "3.0.0"
        or baseline_meta.get("sha256") != v2_model["sha256"]
        or candidate_meta.get("sha256") != v3_model["sha256"]
        or baseline_meta.get("training_sample_count") != EXPECTED_TRAINING_SAMPLES
        or candidate_meta.get("training_sample_count") != EXPECTED_TRAINING_SAMPLES
        or baseline_meta.get("training_scenario_ids")
        != sorted(v2_model["training"]["scenario_ids"])
        or candidate_meta.get("training_scenario_ids")
        != sorted(v3_model["training"]["scenario_ids"])
        or candidate_meta.get("excluded_scenario_ids") != sorted(ALL_HOLDOUTS)
        or baseline_meta.get("seed") != v2_model["training"]["seed"]
        or candidate_meta.get("seed") != v3_model["training"]["seed"]
        or baseline_meta.get("epochs") != EPOCHS
        or candidate_meta.get("epochs") != EPOCHS
    ):
        issues.append("comparison_model_metadata_mismatch")

    scenario_reports = report.get("scenarios")
    _require(
        type(scenario_reports) is list and len(scenario_reports) == len(EVALUATION_SCENARIOS),
        stage,
        "comparison_scenario_reports_incomplete",
    )
    clean_scenarios = []
    total_pairs = 0
    v2_successes = 0
    v3_successes = 0
    for scenario_id, scenario_report in zip(EVALUATION_SCENARIOS, scenario_reports):
        _require(type(scenario_report) is dict, stage, "scenario_report_invalid")
        _require(scenario_report.get("scenario_id") == scenario_id, stage, "scenario_report_order_mismatch")
        scene = _scene_for_scenario(scenario_id)
        width = _plain_int(scene.get("width"), stage, "scenario_definition_invalid")
        height = _plain_int(scene.get("height"), stage, "scenario_definition_invalid")
        _require(width == 9 and height == 7, stage, "scenario_geometry_not_9x7")
        goal = _position(scene.get("goal"), width, height, stage, "scenario_definition_invalid")
        walls = scene.get("walls")
        _require(type(walls) is list, stage, "scenario_definition_invalid")
        wall_count = len(walls)
        expected_starts = _expected_starts(scenario_id)
        _require(
            len(expected_starts) == EXPECTED_SCENARIO_STARTS[scenario_id],
            stage,
            "fixed_layout_start_count_mismatch",
        )
        if (
            scenario_report.get("width") != width
            or scenario_report.get("height") != height
            or scenario_report.get("wall_count") != wall_count
            or scenario_report.get("start_count") != len(expected_starts)
        ):
            raise VerificationFailure(stage, "scenario_geometry_mismatch")
        models = scenario_report.get("models")
        _require(type(models) is dict, stage, "scenario_model_results_missing")
        v2_summary, v2_rows = _rollout_summary(
            models.get("baseline"), expected_starts, width, height, goal, stage
        )
        v3_summary, v3_rows = _rollout_summary(
            models.get("candidate"), expected_starts, width, height, goal, stage
        )
        _require(len(v2_rows) == len(v3_rows), stage, "paired_start_count_mismatch")
        paired_rows = []
        both_successful = 0
        both_failed = 0
        improvements = set()
        regressions = set()
        for v2_row, v3_row in zip(v2_rows, v3_rows):
            _require(v2_row["start"] == v3_row["start"], stage, "paired_start_identity_mismatch")
            start = v2_row["start"]
            v2_outcome = v2_row["outcome"]
            v3_outcome = v3_row["outcome"]
            if v2_outcome["success"] and v3_outcome["success"]:
                both_successful += 1
            elif not v2_outcome["success"] and not v3_outcome["success"]:
                both_failed += 1
            elif v3_outcome["success"]:
                improvements.add((start["x"], start["y"]))
            else:
                regressions.add((start["x"], start["y"]))
            paired_rows.append({"start": start, "v2": v2_outcome, "v3": v3_outcome})

        paired = scenario_report.get("paired_comparison")
        _require(type(paired) is dict, stage, "paired_comparison_missing")
        expected_delta = v3_summary["successes"] - v2_summary["successes"]
        _require(
            _plain_int(paired.get("paired_start_count"), stage, "paired_comparison_invalid")
            == len(expected_starts),
            stage,
            "paired_start_denominator_mismatch",
        )
        _require(
            _plain_int(paired.get("both_successful"), stage, "paired_comparison_invalid")
            == both_successful
            and _plain_int(paired.get("both_failed"), stage, "paired_comparison_invalid")
            == both_failed
            and _plain_int(paired.get("candidate_improvements"), stage, "paired_comparison_invalid")
            == len(improvements)
            and _plain_int(paired.get("candidate_regressions"), stage, "paired_comparison_invalid")
            == len(regressions)
            and _plain_int(paired.get("candidate_success_delta"), stage, "paired_comparison_invalid")
            == expected_delta,
            stage,
            "paired_comparison_counts_mismatch",
        )
        rate_delta = _finite_number(
            paired.get("candidate_success_rate_delta"), stage, "paired_comparison_invalid"
        )
        _require(
            math.isclose(
                rate_delta,
                v3_summary["success_rate"] - v2_summary["success_rate"],
                rel_tol=0.0,
                abs_tol=1e-12,
            ),
            stage,
            "paired_comparison_rate_mismatch",
        )
        if _start_keys(
            paired.get("improved_starts"), stage, "improvement_rows_mismatch", width, height
        ) != improvements:
            raise VerificationFailure(stage, "improvement_rows_mismatch")
        if _start_keys(
            paired.get("regression_instances"), stage, "regression_rows_mismatch", width, height
        ) != regressions:
            raise VerificationFailure(stage, "regression_rows_mismatch")

        clean_scenarios.append(
            {
                "scenario_id": scenario_id,
                "width": width,
                "height": height,
                "wall_count": wall_count,
                "paired_starts": len(expected_starts),
                "v2": v2_summary,
                "v3": v3_summary,
                "paired": {
                    "both_successful": both_successful,
                    "both_failed": both_failed,
                    "candidate_improvements": len(improvements),
                    "candidate_regressions": len(regressions),
                    "candidate_success_delta": expected_delta,
                },
                "paired_rows": paired_rows,
            }
        )
        total_pairs += len(expected_starts)
        v2_successes += v2_summary["successes"]
        v3_successes += v3_summary["successes"]

    _require(total_pairs == PAIRED_STARTS_PER_SEED, stage, "fixed_seed_denominator_mismatch")
    if v2_model.get("weights") != v3_model.get("weights"):
        issues.append("v2_v3_weights_differ")
    if (
        v2_model.get("feature_spec") != v3_model.get("feature_spec")
        or v2_model.get("class_labels") != v3_model.get("class_labels")
    ):
        issues.append("v2_v3_prediction_schema_differs")
    clean = {
        "report_version": report.get("report_version"),
        "teacher_paths_used": report.get("evaluation_uses_teacher_paths"),
        "teacher_actions_used": report.get("evaluation_uses_teacher_actions"),
        "scenario_split_leakage": report.get("scenario_split_leakage"),
        "v2_model_sha256": v2_model["sha256"],
        "v3_model_sha256": v3_model["sha256"],
        "v2_v3_weights_identical": v2_model.get("weights") == v3_model.get("weights"),
        "paired_starts": total_pairs,
        "v2_successes": v2_successes,
        "v3_successes": v3_successes,
        "v2_failures": total_pairs - v2_successes,
        "v3_failures": total_pairs - v3_successes,
        "scenarios": clean_scenarios,
    }
    return clean, issues


def _training_is_valid(
    model: Any, seed: int, expected_training_scenarios: set[str]
) -> bool:
    if type(model) is not dict or model.get("synthetic_data") is not True:
        return False
    training = model.get("training")
    if type(training) is not dict:
        return False
    scenario_ids = training.get("scenario_ids")
    excluded = training.get("excluded_scenario_ids")
    return (
        training.get("sample_count") == EXPECTED_TRAINING_SAMPLES
        and training.get("epochs") == EPOCHS
        and training.get("seed") == seed
        and type(scenario_ids) is list
        and set(scenario_ids) == expected_training_scenarios
        and len(scenario_ids) == EXPECTED_TRAINING_SCENARIOS
        and type(excluded) is list
        and set(excluded) == set(ALL_HOLDOUTS)
        and len(excluded) == EXPECTED_HOLDOUT_SCENARIOS
        and not (set(scenario_ids) & set(excluded))
    )


def _run_seed(seed: int, scratch: Path, deadline: float, counter: list[int]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "seed": seed,
        "status": "unverifiable",
        "fixed_denominator": PAIRED_STARTS_PER_SEED,
        "evaluated_paired_starts": 0,
        "v2_successes": None,
        "v3_successes": None,
        "v2_success_rate": None,
        "v3_success_rate": None,
    }
    stage = "record"
    try:
        seed_dir = scratch / f"seed-{seed}"
        seed_dir.mkdir()
        dataset_path = seed_dir / "demonstration.jsonl"
        v2_path = seed_dir / "model-v2.json"
        v3_path = seed_dir / "model-v3.json"
        comparison_path = seed_dir / "comparison.json"

        recording = _invoke_cli(
            stage,
            ROOT / MOCK_APP,
            ["--record-diverse-obstacle-demonstration", str(dataset_path), "--seed", str(seed)],
            seed_dir,
            deadline,
            counter,
        )
        _require(
            type(recording) is dict
            and recording.get("saved") is True
            and recording.get("schema_version") == DATASET_SCHEMA
            and recording.get("sample_count") == EXPECTED_DATASET_SAMPLES
            and recording.get("episode_count") == EXPECTED_DATASET_EPISODES
            and recording.get("synthetic") is True
            and type(recording.get("scenario_ids")) is list
            and len(recording["scenario_ids"]) == 14
            and set(ALL_HOLDOUTS).issubset(set(recording["scenario_ids"])),
            stage,
            "recorded_dataset_protocol_mismatch",
        )
        _require(dataset_path.stat().st_size <= MAX_DATASET_BYTES, stage, "dataset_size_out_of_bounds")
        dataset_sha = hashlib.sha256(dataset_path.read_bytes()).hexdigest()

        stage = "verify"
        verification = _invoke_cli(
            stage,
            ROOT / MOCK_APP,
            ["--verify-demonstration", str(dataset_path)],
            seed_dir,
            deadline,
            counter,
        )
        _require(
            type(verification) is dict
            and verification.get("valid") is True
            and verification.get("sample_count") == EXPECTED_DATASET_SAMPLES
            and verification.get("errors") == [],
            stage,
            "demonstration_verification_failed",
        )
        scenario_ids = set(recording["scenario_ids"])
        expected_training_scenarios = scenario_ids - set(ALL_HOLDOUTS)
        _require(
            len(scenario_ids) == 14
            and len(expected_training_scenarios) == EXPECTED_TRAINING_SCENARIOS,
            stage,
            "training_holdout_split_invalid",
        )

        training_base = ["--dataset", str(dataset_path)]
        for scenario_id in ALL_HOLDOUTS:
            training_base.extend(("--holdout-scenario", scenario_id))

        stage = "train_v2"
        v2_result = _invoke_cli(
            stage,
            ROOT / TRAINER,
            training_base
            + ["--model-output", str(v2_path), "--seed", str(seed), "--epochs", str(EPOCHS)],
            seed_dir,
            deadline,
            counter,
        )
        _require(
            type(v2_result) is dict
            and v2_result.get("saved") is True
            and v2_result.get("status") == "completed"
            and v2_result.get("synthetic_data") is True,
            stage,
            "v2_training_incomplete",
        )

        stage = "train_v3"
        v3_result = _invoke_cli(
            stage,
            ROOT / TRAINER,
            training_base
            + [
                "--model-output",
                str(v3_path),
                "--seed",
                str(seed),
                "--epochs",
                str(EPOCHS),
                "--history-aware",
            ],
            seed_dir,
            deadline,
            counter,
        )
        _require(
            type(v3_result) is dict
            and v3_result.get("saved") is True
            and v3_result.get("status") == "completed"
            and v3_result.get("synthetic_data") is True,
            stage,
            "v3_training_incomplete",
        )
        _require(
            v2_path.stat().st_size <= MAX_MODEL_BYTES
            and v3_path.stat().st_size <= MAX_MODEL_BYTES,
            stage,
            "model_size_out_of_bounds",
        )
        v2_model = _read_json(v2_path, MAX_MODEL_BYTES, stage)
        v3_model = _read_json(v3_path, MAX_MODEL_BYTES, stage)
        v2_model["sha256"] = hashlib.sha256(v2_path.read_bytes()).hexdigest()
        v3_model["sha256"] = hashlib.sha256(v3_path.read_bytes()).hexdigest()
        if not _training_is_valid(v2_model, seed, expected_training_scenarios):
            result["failure"] = {"stage": stage, "code": "v2_training_metadata_mismatch"}
            return result
        if not _training_is_valid(v3_model, seed, expected_training_scenarios):
            result["failure"] = {"stage": stage, "code": "v3_training_metadata_mismatch"}
            return result
        if v2_model.get("model_version") != "2.0.0" or v3_model.get("model_version") != "3.0.0":
            result["failure"] = {"stage": stage, "code": "model_version_mismatch"}
            return result
        precomparison_issues = []
        if v2_model.get("weights") != v3_model.get("weights"):
            precomparison_issues.append("v2_v3_weights_differ")

        stage = "compare"
        compare_arguments = ["--compare-models", str(v2_path), str(v3_path)]
        for scenario_id in EVALUATION_SCENARIOS:
            compare_arguments.extend(("--scenario-id", scenario_id))
        compare_arguments.extend(("--report-output", str(comparison_path)))
        compare_result = _invoke_cli(
            stage,
            ROOT / TRAINER,
            compare_arguments,
            seed_dir,
            deadline,
            counter,
        )
        _require(
            type(compare_result) is dict
            and compare_result.get("saved") is True
            and Path(compare_result.get("report_output", "")).resolve() == comparison_path.resolve(),
            stage,
            "comparison_cli_incomplete",
        )
        report = _read_json(comparison_path, MAX_COMPARISON_BYTES, stage)
        _require(compare_result.get("report") == report, stage, "comparison_stdout_file_mismatch")
        clean_comparison, comparison_issues = _comparison_summary(
            report, v2_model, v3_model, stage
        )
        comparison_issues = precomparison_issues + comparison_issues
        _require(
            hashlib.sha256(dataset_path.read_bytes()).hexdigest() == dataset_sha,
            stage,
            "dataset_changed_during_replay",
        )
        result.update(
            {
                "status": "completed",
                "dataset": {
                    "schema_version": DATASET_SCHEMA,
                    "sha256": dataset_sha,
                    "sample_count": EXPECTED_DATASET_SAMPLES,
                    "episode_count": EXPECTED_DATASET_EPISODES,
                    "training_sample_count": EXPECTED_TRAINING_SAMPLES,
                    "training_scenario_count": EXPECTED_TRAINING_SCENARIOS,
                    "holdout_scenario_count": EXPECTED_HOLDOUT_SCENARIOS,
                },
                "evaluation": clean_comparison,
                "validation_issues": comparison_issues,
            }
        )
        result["evaluated_paired_starts"] = clean_comparison["paired_starts"]
        result["v2_successes"] = clean_comparison["v2_successes"]
        result["v3_successes"] = clean_comparison["v3_successes"]
        result["v2_success_rate"] = clean_comparison["v2_successes"] / PAIRED_STARTS_PER_SEED
        result["v3_success_rate"] = clean_comparison["v3_successes"] / PAIRED_STARTS_PER_SEED
        if comparison_issues:
            result["status"] = "unverifiable"
            result["failure"] = {"stage": stage, "code": comparison_issues[0]}
        return result
    except VerificationFailure as error:
        result["status"] = "unverifiable"
        result["failure"] = {"stage": error.stage, "code": error.code}
        return result
    except Exception:
        result["status"] = "unverifiable"
        result["failure"] = {"stage": stage, "code": "unexpected_verifier_error"}
        return result


def _not_started_seed(seed: int, code: str) -> dict[str, Any]:
    return {
        "seed": seed,
        "status": "not_started",
        "fixed_denominator": PAIRED_STARTS_PER_SEED,
        "evaluated_paired_starts": 0,
        "v2_successes": None,
        "v3_successes": None,
        "v2_success_rate": None,
        "v3_success_rate": None,
        "failure": {"stage": "run", "code": code},
    }


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reproduce the fixed five-seed B6 synthetic baseline.")
    parser.add_argument("--output", required=True, help="A new output directory with an existing parent.")
    args = parser.parse_args(argv)
    try:
        output = _create_new_output_directory(args.output)
    except ValueError as error:
        print(f"Verifier stopped with safe category {error}.", file=sys.stderr)
        return 2

    runtime, runtime_problems = _runtime_profile()
    started = time.monotonic()
    deadline = started + MAX_TOTAL_SECONDS
    command_counter = [0]
    seed_results = []
    pass_results = []
    workspace_cleanup_failed = False
    try:
        with tempfile.TemporaryDirectory(prefix=".b6-replay-", dir=output) as work_name:
            work = Path(work_name)
            for seed in SEEDS:
                if runtime_problems:
                    seed_result = _not_started_seed(seed, runtime_problems[0])
                elif time.monotonic() >= deadline:
                    seed_result = _not_started_seed(seed, "overall_time_budget_exceeded")
                else:
                    seed_result = _run_seed(seed, work, deadline, command_counter)
                seed_path = output / f"seed-{seed}.json"
                _write_json_exclusive(seed_path, seed_result)
                seed_results.append(seed_result)
                passed = (
                    seed_result.get("status") == "completed"
                    and not seed_result.get("validation_issues")
                    and seed_result.get("evaluated_paired_starts") == PAIRED_STARTS_PER_SEED
                    and seed_result.get("v3_success_rate") is not None
                    and seed_result["v3_success_rate"] >= MIN_SEED_SUCCESS_RATE
                )
                pass_results.append(passed)
    except Exception:
        workspace_cleanup_failed = True
        for seed in SEEDS[len(seed_results) :]:
            seed_result = _not_started_seed(seed, "output_or_workspace_failure")
            try:
                _write_json_exclusive(output / f"seed-{seed}.json", seed_result)
            except Exception:
                pass
            seed_results.append(seed_result)
            pass_results.append(False)

    all_seeds_completed = all(item.get("status") == "completed" for item in seed_results)
    complete = all_seeds_completed and not workspace_cleanup_failed
    v2_observed = sum(item.get("v2_successes") or 0 for item in seed_results)
    v3_observed = sum(item.get("v3_successes") or 0 for item in seed_results)
    aggregate_v2_rate = v2_observed / PAIRED_STARTS_TOTAL if complete else None
    aggregate_v3_rate = v3_observed / PAIRED_STARTS_TOTAL if complete else None
    gate_passed = (
        complete
        and not workspace_cleanup_failed
        and all(pass_results)
        and aggregate_v3_rate is not None
        and aggregate_v3_rate >= MIN_TOTAL_SUCCESS_RATE
    )
    summary = {
        "schema": "shadowplayer-b6-multiseed-replay/1",
        "signature": "OpenAI-Codex",
        "runtime": runtime,
        "protocol": {
            "seeds": list(SEEDS),
            "epochs": EPOCHS,
            "training_samples_per_seed": EXPECTED_TRAINING_SAMPLES,
            "training_scenarios_per_seed": EXPECTED_TRAINING_SCENARIOS,
            "holdout_scenarios_per_seed": EXPECTED_HOLDOUT_SCENARIOS,
            "evaluation_scenarios": list(EVALUATION_SCENARIOS),
            "paired_starts_per_seed": PAIRED_STARTS_PER_SEED,
            "paired_starts_total": PAIRED_STARTS_TOTAL,
            "v2_model_version": "2.0.0",
            "v3_model_version": "3.0.0",
            "minimum_v3_success_rate_per_seed": MIN_SEED_SUCCESS_RATE,
            "minimum_v3_success_rate_total": MIN_TOTAL_SUCCESS_RATE,
            "maximum_run_seconds": MAX_TOTAL_SECONDS,
            "maximum_commands": len(SEEDS) * 5,
        },
        "commands_started": command_counter[0],
        "completed_seeds": sum(item.get("status") == "completed" for item in seed_results),
        "score_verifiable": complete,
        "workspace_cleanup_failed": workspace_cleanup_failed,
        "aggregate": {
            "fixed_denominator": PAIRED_STARTS_TOTAL,
            "v2_observed_successes": v2_observed,
            "v3_observed_successes": v3_observed,
            "v2_success_rate": aggregate_v2_rate,
            "v3_success_rate": aggregate_v3_rate,
        },
        "seed_gates": [
            {
                "seed": item["seed"],
                "fixed_denominator": PAIRED_STARTS_PER_SEED,
                "success_rate": item.get("v3_success_rate"),
                "passed": passed,
            }
            for item, passed in zip(seed_results, pass_results)
        ],
        "overall_gate_passed": gate_passed,
        "outputs": [f"seed-{seed}.json" for seed in SEEDS],
        "limitations": [
            "This verifier covers only the fixed synthetic grid layouts and paired starts.",
            "A pass does not establish human, hardware, GUI, or real-game acceptance.",
            "A timed-out process may have completed some work before termination. The run is unverifiable and is not retried.",
        ],
    }
    try:
        _write_json_exclusive(output / "summary.json", summary)
    except Exception:
        print("Verifier could not write its summary.", file=sys.stderr)
        return 2
    print(
        "B6 replay passed." if gate_passed else "B6 replay did not pass or was unverifiable."
    )
    return 0 if gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(_main())
