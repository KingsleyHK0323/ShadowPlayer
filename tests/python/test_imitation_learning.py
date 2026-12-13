"""CLI tests for the dependency-free synthetic imitation-learning baseline."""

from __future__ import annotations

import json
import errno
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SRC_PYTHON = ROOT / "src" / "python"
MOCK_APP_PATH = ROOT / "src" / "python" / "shadowplayer_worker" / "mock_app.py"
TRAINER_PATH = ROOT / "src" / "python" / "shadowplayer_worker" / "imitation_learning.py"
WORKER_DIR = ROOT / "src" / "python" / "shadowplayer_worker"
HOLDOUT_SCENARIO = "holdout-northwest-6x6"

sys.path.insert(0, str(SRC_PYTHON))
sys.path.insert(0, str(WORKER_DIR))
import imitation_learning
from shadowplayer_worker import imitation_learning as package_imitation_learning
from shadowplayer_worker import verified_storage
from imitation_learning import (
    ACTION_LABELS,
    OBSTACLE_FEATURE_SPEC,
    _run_rollout,
    _write_training_checkpoint,
)


class TestImitationLearning(unittest.TestCase):
    """Exercise normal CLI training, scenario isolation, and failure reporting."""

    def _create_dataset(self, output_path: Path, legacy: bool = False) -> None:
        command = "--record-demonstration" if legacy else "--record-grid-demonstration"
        result = subprocess.run(
            [sys.executable, str(MOCK_APP_PATH), command, str(output_path), "--seed", "31"]
            if not legacy
            else [sys.executable, str(MOCK_APP_PATH), command, str(output_path)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def _predict(
        self,
        model_path: Path,
        x: int,
        y: int,
        scenario: str = HOLDOUT_SCENARIO,
        max_steps: int | None = None,
    ):
        command = [
                sys.executable,
                str(TRAINER_PATH),
                "--model-input",
                str(model_path),
                "--scenario-id",
                scenario,
                "--start-x",
                str(x),
                "--start-y",
                str(y),
            ]
        if max_steps is not None:
            command.extend(["--max-steps", str(max_steps)])
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
        )

    def test_cli_trains_and_evaluates_a_scenario_level_holdout(self):
        """Training must exclude the held-out scenario and report true rollouts."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "grid-demonstration.jsonl"
            model_path = folder / "baseline.json"
            self._create_dataset(dataset_path)
            original_dataset = dataset_path.read_bytes()

            result = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(dataset_path),
                    "--holdout-scenario",
                    HOLDOUT_SCENARIO,
                    "--model-output",
                    str(model_path),
                    "--seed",
                    "31",
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            response = json.loads(result.stdout)
            model = json.loads(model_path.read_text(encoding="utf-8"))
            training = model["training"]
            evaluation = model["evaluation"]
            rollouts = evaluation["rollouts"]

            self.assertTrue(response["saved"])
            self.assertEqual(model["algorithm"], "multiclass-softmax-regression-sgd")
            self.assertTrue(model["synthetic_data"])
            self.assertNotIn(HOLDOUT_SCENARIO, training["scenario_ids"])
            self.assertEqual(len(training["scenario_ids"]), 4)
            self.assertGreater(training["sample_count"], 0)
            self.assertGreater(evaluation["holdout_sample_count"], 0)
            self.assertGreaterEqual(evaluation["holdout_action_accuracy"], 0.0)
            self.assertLessEqual(evaluation["holdout_action_accuracy"], 1.0)
            self.assertEqual(rollouts["episode_count"], 35)
            self.assertEqual(rollouts["successes"] + rollouts["failures"], 35)
            self.assertAlmostEqual(
                rollouts["success_rate"], rollouts["successes"] / 35
            )
            self.assertEqual(
                sum(rollouts["failure_reasons"].values()), rollouts["failures"]
            )
            self.assertTrue(evaluation["predictions_use_only_learned_weights"])
            self.assertEqual(dataset_path.read_bytes(), original_dataset)

            original_model = model_path.read_bytes()
            prediction = self._predict(model_path, 5, 5)
            self.assertEqual(prediction.returncode, 0, msg=prediction.stderr)
            prediction_report = json.loads(prediction.stdout)
            self.assertFalse(prediction_report["training_performed"])
            self.assertTrue(prediction_report["success"])
            self.assertEqual(prediction_report["status"], "reached_goal")
            self.assertEqual(prediction_report["final_position"], {"x": 0, "y": 0})
            self.assertGreater(len(prediction_report["trajectory"]), 0)
            self.assertEqual(
                [step["step"] for step in prediction_report["trajectory"]],
                list(range(1, prediction_report["steps_taken"] + 1)),
            )

            already_at_goal = self._predict(model_path, 0, 0)
            self.assertEqual(already_at_goal.returncode, 0, msg=already_at_goal.stderr)
            self.assertEqual(json.loads(already_at_goal.stdout)["status"], "already_at_goal")
            self.assertEqual(json.loads(already_at_goal.stdout)["trajectory"], [])

            step_limited = self._predict(model_path, 5, 5, max_steps=1)
            self.assertEqual(step_limited.returncode, 0, msg=step_limited.stderr)
            step_limited_report = json.loads(step_limited.stdout)
            self.assertFalse(step_limited_report["success"])
            self.assertEqual(step_limited_report["failure_reason"], "step_limit")
            self.assertEqual(step_limited_report["steps_taken"], 1)

            out_of_bounds = self._predict(model_path, 6, 0)
            self.assertEqual(out_of_bounds.returncode, 1)
            self.assertIn("outside", json.loads(out_of_bounds.stderr)["error"])

            failing_model = dict(model)
            failing_model["weights"] = [
                [0.0, 0.0, 10.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ]
            failing_model_path = folder / "always-up.json"
            failing_model_path.write_text(json.dumps(failing_model), encoding="utf-8")
            failure = self._predict(failing_model_path, 5, 0)
            self.assertEqual(failure.returncode, 0, msg=failure.stderr)
            failure_report = json.loads(failure.stdout)
            self.assertFalse(failure_report["success"])
            self.assertEqual(failure_report["failure_reason"], "out_of_bounds")
            self.assertEqual(failure_report["trajectory"][0]["action"], "up")
            self.assertEqual(failure_report["trajectory"][0]["to"], {"x": 5, "y": -1})

            cycle_model = dict(model)
            cycle_model["weights"] = [
                [0.0, -10.0, 0.0],
                [0.0, 0.0, 1.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ]
            cycle_model_path = folder / "cycle.json"
            cycle_model_path.write_text(json.dumps(cycle_model), encoding="utf-8")
            cycle = self._predict(cycle_model_path, 3, 3, scenario="train-center-6x6")
            self.assertEqual(cycle.returncode, 0, msg=cycle.stderr)
            cycle_report = json.loads(cycle.stdout)
            self.assertFalse(cycle_report["success"])
            self.assertEqual(cycle_report["failure_reason"], "cycle")
            self.assertEqual(cycle_report["steps_taken"], 2)
            self.assertEqual(model_path.read_bytes(), original_model)

    def test_legacy_jsonl_is_verifiable_but_not_trainable(self):
        """The old export format must remain readable and fail clearly for training."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "legacy.jsonl"
            model_path = folder / "model.json"
            self._create_dataset(dataset_path, legacy=True)
            result = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(dataset_path),
                    "--holdout-scenario",
                    HOLDOUT_SCENARIO,
                    "--model-output",
                    str(model_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            error = json.loads(result.stderr)["error"]
            self.assertIn("Legacy schema 1.0.0", error)
            self.assertFalse(model_path.exists())

    def test_rollout_metrics_count_failures_and_reasons(self):
        """The evaluator should account for failures, not only successful paths."""
        sys.path.insert(0, str(TRAINER_PATH.parent))
        try:
            from imitation_learning import _evaluate_rollouts
        finally:
            sys.path.pop(0)

        always_up_weights = [
            [0.0, 0.0, 10.0],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
        ]
        metrics = _evaluate_rollouts(
            always_up_weights,
            {"width": 6, "height": 6, "goal": {"x": 0, "y": 0}},
        )

        self.assertEqual(metrics["episode_count"], 35)
        self.assertEqual(metrics["successes"], 5)
        self.assertEqual(metrics["failures"], 30)
        self.assertEqual(metrics["failure_reasons"], {"out_of_bounds": 30})
        self.assertAlmostEqual(metrics["success_rate"], 5 / 35)

    def test_cycle_escape_uses_model_ranked_untried_legal_action(self):
        """V4 should escape a two-cell revisit without teacher route data."""
        scene = {
            "width": 3,
            "height": 3,
            "goal": {"x": 1, "y": 2},
            "walls": [
                {"x": 0, "y": 0},
                {"x": 0, "y": 2},
                {"x": 1, "y": 0},
                {"x": 2, "y": 0},
                {"x": 2, "y": 2},
            ],
        }
        weights = [[0.0 for _ in OBSTACLE_FEATURE_SPEC] for _ in ACTION_LABELS]
        bias_index = OBSTACLE_FEATURE_SPEC.index("bias")
        weights[ACTION_LABELS.index("right")][bias_index] = 3.0
        weights[ACTION_LABELS.index("down")][bias_index] = 2.0
        weights[ACTION_LABELS.index("left")][bias_index] = 1.0

        v3 = _run_rollout(
            weights,
            scene,
            {"x": 0, "y": 1},
            20,
            OBSTACLE_FEATURE_SPEC,
            history_policy=True,
        )
        v4 = _run_rollout(
            weights,
            scene,
            {"x": 0, "y": 1},
            20,
            OBSTACLE_FEATURE_SPEC,
            history_policy=True,
            cycle_escape_policy=True,
        )

        self.assertFalse(v3["success"])
        self.assertEqual(v3["failure_reason"], "cycle")
        self.assertEqual(len(v3["trajectory"]), 3)
        self.assertTrue(v4["success"])
        self.assertEqual(v4["final_position"], scene["goal"])
        self.assertEqual(len(v4["trajectory"]), 4)
        self.assertEqual(v4["trajectory"][-1]["action"], "down")
        self.assertTrue(v4["trajectory"][-1]["cycle_escape"])

    def test_model_output_does_not_overwrite_existing_file(self):
        """An existing model path should remain byte-for-byte unchanged."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "grid-demonstration.jsonl"
            model_path = folder / "baseline.json"
            self._create_dataset(dataset_path)
            original = b"preserve this model\n"
            model_path.write_bytes(original)

            result = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(dataset_path),
                    "--holdout-scenario",
                    HOLDOUT_SCENARIO,
                    "--model-output",
                    str(model_path),
                    "--epochs",
                    "1",
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("File exists", json.loads(result.stderr)["error"])
            self.assertEqual(model_path.read_bytes(), original)

    def test_prediction_rejects_incompatible_model_json(self):
        """Malformed persisted model metadata should return a readable error."""
        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "invalid-model.json"
            model_path.write_text('{"model_version":"1.0.0"}', encoding="utf-8")
            original = model_path.read_bytes()
            result = self._predict(model_path, 1, 1)

            self.assertEqual(result.returncode, 1)
            self.assertIn("algorithm", json.loads(result.stderr)["error"])
            self.assertEqual(model_path.read_bytes(), original)

            incompatible_weights = {
                "model_version": "1.0.0",
                "algorithm": "multiclass-softmax-regression-sgd",
                "feature_spec": [
                    "relative_goal_x_normalized",
                    "relative_goal_y_normalized",
                    "bias",
                ],
                "class_labels": ["up", "down", "left", "right"],
                "synthetic_data": True,
                "training": {},
                "evaluation": {},
                "weights": [],
            }
            model_path.write_text(json.dumps(incompatible_weights), encoding="utf-8")
            weights_original = model_path.read_bytes()
            result = self._predict(model_path, 1, 1)

            self.assertEqual(result.returncode, 1)
            self.assertIn("weights must contain", json.loads(result.stderr)["error"])
            self.assertEqual(model_path.read_bytes(), weights_original)

    def test_cross_scene_comparison_retains_failures_and_prevents_leakage(self):
        """Compare old and obstacle-aware models on identical starts in two unseen layouts."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            old_dataset = folder / "grid-v2.jsonl"
            old_model = folder / "baseline-v1.json"
            obstacle_dataset = folder / "obstacles-v3.jsonl"
            new_model = folder / "obstacle-v2.json"
            report_path = folder / "phase16-comparison.json"

            old_data = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-grid-demonstration",
                    str(old_dataset),
                    "--seed",
                    "31",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(old_data.returncode, 0, msg=old_data.stderr)
            old_training = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(old_dataset),
                    "--holdout-scenario",
                    HOLDOUT_SCENARIO,
                    "--model-output",
                    str(old_model),
                    "--seed",
                    "31",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(old_training.returncode, 0, msg=old_training.stderr)

            obstacle_data = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(obstacle_dataset),
                    "--seed",
                    "1601",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(obstacle_data.returncode, 0, msg=obstacle_data.stderr)
            holdouts = ["holdout-barrier-x2-gap-y0", "holdout-barrier-x6-gap-y6"]
            candidate_training = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(obstacle_dataset),
                    "--holdout-scenario",
                    holdouts[0],
                    "--holdout-scenario",
                    holdouts[1],
                    "--model-output",
                    str(new_model),
                    "--seed",
                    "1601",
                    "--epochs",
                    "120",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(candidate_training.returncode, 0, msg=candidate_training.stderr)
            candidate = json.loads(candidate_training.stdout)
            candidate_model_document = json.loads(new_model.read_text(encoding="utf-8"))
            self.assertEqual(candidate["training"]["sample_count"], 1500)
            self.assertEqual(set(candidate["training"]["excluded_scenario_ids"]), set(holdouts))
            self.assertTrue(set(holdouts).isdisjoint(candidate["training"]["scenario_ids"]))
            self.assertTrue(candidate["evaluation"]["predictions_use_only_model_features"])
            self.assertEqual(candidate_model_document["model_version"], "2.0.0")
            self.assertIn("blocked_right", candidate_model_document["feature_spec"])
            self.assertIn("visible_wall_density", candidate_model_document["feature_spec"])
            original_candidate_model = new_model.read_bytes()
            candidate_output_reuse = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(obstacle_dataset),
                    "--holdout-scenario",
                    holdouts[0],
                    "--holdout-scenario",
                    holdouts[1],
                    "--model-output",
                    str(new_model),
                    "--seed",
                    "1601",
                    "--epochs",
                    "1",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(candidate_output_reuse.returncode, 1)
            self.assertIn("File exists", json.loads(candidate_output_reuse.stderr)["error"])
            self.assertEqual(new_model.read_bytes(), original_candidate_model)

            old_model_bytes = old_model.read_bytes()
            new_model_bytes = new_model.read_bytes()
            comparison = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--compare-models",
                    str(old_model),
                    str(new_model),
                    "--scenario-id",
                    holdouts[0],
                    "--scenario-id",
                    holdouts[1],
                    "--report-output",
                    str(report_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comparison.returncode, 0, msg=comparison.stderr)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["signature"], "OpenAI-Codex")
            self.assertFalse(report["scenario_split_leakage"])
            self.assertEqual(report["scenario_ids"], holdouts)
            self.assertEqual(len(report["scenarios"]), 2)
            baseline_successes = 0
            candidate_successes = 0
            for scenario in report["scenarios"]:
                self.assertEqual(scenario["start_count"], 56)
                baseline_metrics = scenario["models"]["baseline"]
                candidate_metrics = scenario["models"]["candidate"]
                self.assertEqual(baseline_metrics["episode_count"], 56)
                self.assertEqual(candidate_metrics["episode_count"], 56)
                self.assertEqual(
                    [item["start"] for item in baseline_metrics["per_start"]],
                    [item["start"] for item in candidate_metrics["per_start"]],
                )
                self.assertEqual(
                    len(baseline_metrics["failure_instances"]), baseline_metrics["failures"]
                )
                self.assertEqual(
                    len(candidate_metrics["failure_instances"]), candidate_metrics["failures"]
                )
                for failure in candidate_metrics["failure_instances"]:
                    self.assertTrue(failure["failure_reason"])
                    self.assertTrue(failure["trajectory"])
                baseline_successes += baseline_metrics["successes"]
                candidate_successes += candidate_metrics["successes"]
            self.assertGreater(candidate_successes, baseline_successes)
            self.assertEqual(old_model.read_bytes(), old_model_bytes)
            self.assertEqual(new_model.read_bytes(), new_model_bytes)

            original_report = report_path.read_bytes()
            repeat = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--compare-models",
                    str(old_model),
                    str(new_model),
                    "--scenario-id",
                    holdouts[0],
                    "--scenario-id",
                    holdouts[1],
                    "--report-output",
                    str(report_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(repeat.returncode, 1)
            self.assertIn("File exists", json.loads(repeat.stderr)["error"])
            self.assertEqual(report_path.read_bytes(), original_report)

    def test_history_policy_reranks_recent_revisits_and_records_action_history(self):
        """The policy should rerank a recent reversal using its own observed trajectory."""
        sys.path.insert(0, str(TRAINER_PATH.parent))
        try:
            from imitation_learning import (
                ACTION_LABELS,
                _select_history_action,
            )
        finally:
            sys.path.pop(0)

        scene = {
            "scenario_id": "history-test",
            "width": 3,
            "height": 3,
            "goal": {"x": 2, "y": 2},
            "walls": [],
        }
        selected, reranked = _select_history_action(
            [0.15, 0.55, 0.25, 0.05],
            {"x": 1, "y": 1},
            scene,
            [{"position": {"x": 1, "y": 2}, "action": "up"}],
        )
        self.assertEqual(ACTION_LABELS[selected], "left")
        self.assertTrue(reranked)

        selected, reranked = _select_history_action(
            [0.15, 0.55, 0.25, 0.05],
            {"x": 1, "y": 1},
            scene,
            [],
            {(1, 2)},
        )
        self.assertEqual(ACTION_LABELS[selected], "left")
        self.assertTrue(reranked)

    def test_history_v3_compares_v2_on_same_starts_without_leakage(self):
        """The history candidate must expose paired outcomes and preserve model failures."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset = folder / "obstacles.jsonl"
            v2_model = folder / "obstacle-v2.json"
            v3_model = folder / "history-v3.json"
            report_path = folder / "history-comparison.json"
            holdouts = ["holdout-barrier-x2-gap-y0", "holdout-barrier-x6-gap-y6"]

            generated = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(dataset),
                    "--seed",
                    "1601",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(generated.returncode, 0, msg=generated.stderr)

            for model_path, extra_args in (
                (v2_model, []),
                (v3_model, ["--history-aware"]),
            ):
                trained = subprocess.run(
                    [
                        sys.executable,
                        str(TRAINER_PATH),
                        "--dataset",
                        str(dataset),
                        "--holdout-scenario",
                        holdouts[0],
                        "--holdout-scenario",
                        holdouts[1],
                        "--model-output",
                        str(model_path),
                        "--seed",
                        "1601",
                        "--epochs",
                        "120",
                        *extra_args,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(trained.returncode, 0, msg=trained.stderr)

            v2_original = v2_model.read_bytes()
            v3_original = v3_model.read_bytes()
            v3 = json.loads(v3_original)
            self.assertEqual(v3["model_version"], "3.0.0")
            self.assertEqual(set(v3["training"]["excluded_scenario_ids"]), set(holdouts))
            self.assertTrue(set(holdouts).isdisjoint(v3["training"]["scenario_ids"]))
            self.assertEqual(v3["weights"], json.loads(v2_original)["weights"])
            self.assertEqual(v3["inference_policy"]["history_window"], 3)
            self.assertTrue(v3["evaluation"]["predictions_use_model_features_and_observed_history"])
            self.assertTrue(v3["evaluation"]["action_accuracy_uses_only_model_features"])
            self.assertFalse(v3["evaluation"]["rollout_uses_teacher_actions"])

            comparison = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--compare-models",
                    str(v2_model),
                    str(v3_model),
                    "--scenario-id",
                    holdouts[0],
                    "--scenario-id",
                    holdouts[1],
                    "--report-output",
                    str(report_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(comparison.returncode, 0, msg=comparison.stderr)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["report_version"], "2.0.0")
            self.assertFalse(report["evaluation_uses_teacher_paths"])
            self.assertFalse(report["evaluation_uses_teacher_actions"])
            self.assertFalse(report["scenario_split_leakage"])
            self.assertEqual(report["scenario_ids"], holdouts)
            self.assertEqual(len(report["scenarios"]), 2)
            for scenario in report["scenarios"]:
                self.assertEqual(scenario["start_count"], 56)
                baseline = scenario["models"]["baseline"]
                candidate = scenario["models"]["candidate"]
                self.assertEqual(baseline["model_version"], "2.0.0")
                self.assertEqual(candidate["model_version"], "3.0.0")
                self.assertEqual(
                    [item["start"] for item in baseline["per_start"]],
                    [item["start"] for item in candidate["per_start"]],
                )
                self.assertEqual(len(baseline["failure_instances"]), baseline["failures"])
                self.assertEqual(len(candidate["failure_instances"]), candidate["failures"])
                paired = scenario["paired_comparison"]
                self.assertEqual(paired["paired_start_count"], 56)
                self.assertEqual(
                    paired["candidate_success_delta"],
                    candidate["successes"] - baseline["successes"],
                )
                self.assertEqual(
                    paired["candidate_regressions"], len(paired["regression_instances"])
                )
                self.assertEqual(
                    paired["candidate_improvements"], len(paired["improved_starts"])
                )
                expected_baseline = 44 if scenario["scenario_id"] == holdouts[0] else 56
                self.assertEqual(baseline["successes"], expected_baseline)
                self.assertEqual(candidate["successes"], 56)
                self.assertEqual(paired["candidate_regressions"], 0)
                self.assertEqual(
                    paired["candidate_improvements"], 12 if scenario["scenario_id"] == holdouts[0] else 0
                )
                for failure in candidate["failure_instances"]:
                    self.assertTrue(failure["failure_reason"])
                    self.assertTrue(failure["trajectory"])

            predicted = self._predict(v3_model, 0, 1, scenario=holdouts[0])
            self.assertEqual(predicted.returncode, 0, msg=predicted.stderr)
            prediction = json.loads(predicted.stdout)
            self.assertFalse(prediction["training_performed"])
            self.assertTrue(
                all("history_before_action" in item for item in prediction["trajectory"])
            )
            diverse_prediction = self._predict(
                v2_model,
                0,
                0,
                scenario="holdout-diverse-horizontal-y3-gap-x8",
            )
            self.assertEqual(diverse_prediction.returncode, 0, msg=diverse_prediction.stderr)
            self.assertEqual(
                json.loads(diverse_prediction.stdout)["scenario_id"],
                "holdout-diverse-horizontal-y3-gap-x8",
            )
            self.assertEqual(v2_model.read_bytes(), v2_original)
            self.assertEqual(v3_model.read_bytes(), v3_original)

    def test_checkpoint_resume_matches_uninterrupted_training(self):
        """Epoch-boundary checkpoints must resume to the exact same model artifact."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "grid-demonstration.jsonl"
            full_model = folder / "full-model.json"
            resumed_model = folder / "resumed-model.json"
            checkpoint_one = folder / "checkpoint-one.json"
            checkpoint_two = folder / "checkpoint-two.json"
            final_checkpoint = folder / "checkpoint-final.json"
            self._create_dataset(dataset_path)
            dataset_bytes = dataset_path.read_bytes()
            common = [
                sys.executable,
                str(TRAINER_PATH),
                "--dataset",
                str(dataset_path),
                "--holdout-scenario",
                HOLDOUT_SCENARIO,
                "--epochs",
                "35",
                "--seed",
                "47",
            ]

            complete = subprocess.run(
                common + ["--model-output", str(full_model)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(complete.returncode, 0, msg=complete.stderr)

            first_pause = subprocess.run(
                common
                + [
                    "--model-output",
                    str(resumed_model),
                    "--checkpoint-output",
                    str(checkpoint_one),
                    "--max-epochs-this-run",
                    "11",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(first_pause.returncode, 0, msg=first_pause.stderr)
            first_response = json.loads(first_pause.stdout)
            self.assertEqual(first_response["status"], "paused")
            self.assertEqual(first_response["training_progress"], {"completed_epochs": 11, "total_epochs": 35})
            self.assertFalse(resumed_model.exists())
            first_checkpoint_bytes = checkpoint_one.read_bytes()
            self.assertEqual(json.loads(first_checkpoint_bytes)["state"]["completed_epochs"], 11)

            second_pause = subprocess.run(
                common
                + [
                    "--model-output",
                    str(resumed_model),
                    "--checkpoint-output",
                    str(checkpoint_two),
                    "--resume-from",
                    str(checkpoint_one),
                    "--max-epochs-this-run",
                    "13",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(second_pause.returncode, 0, msg=second_pause.stderr)
            second_response = json.loads(second_pause.stdout)
            self.assertEqual(second_response["status"], "paused")
            self.assertEqual(second_response["training_progress"]["completed_epochs"], 24)
            self.assertEqual(checkpoint_one.read_bytes(), first_checkpoint_bytes)
            checkpoint_two_bytes = checkpoint_two.read_bytes()
            self.assertEqual(json.loads(checkpoint_two_bytes)["state"]["completed_epochs"], 24)

            resumed = subprocess.run(
                common
                + [
                    "--model-output",
                    str(resumed_model),
                    "--checkpoint-output",
                    str(final_checkpoint),
                    "--resume-from",
                    str(checkpoint_two),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(resumed.returncode, 0, msg=resumed.stderr)
            self.assertEqual(json.loads(resumed.stdout)["status"], "completed")
            self.assertEqual(full_model.read_bytes(), resumed_model.read_bytes())
            self.assertEqual(checkpoint_one.read_bytes(), first_checkpoint_bytes)
            self.assertEqual(checkpoint_two.read_bytes(), checkpoint_two_bytes)
            self.assertEqual(dataset_path.read_bytes(), dataset_bytes)
            self.assertEqual(json.loads(final_checkpoint.read_text(encoding="utf-8"))["state"]["completed_epochs"], 35)

            mismatch_output = folder / "must-not-be-created.json"
            mismatch = subprocess.run(
                common
                + [
                    "--seed",
                    "48",
                    "--model-output",
                    str(folder / "mismatch-model.json"),
                    "--checkpoint-output",
                    str(mismatch_output),
                    "--resume-from",
                    str(checkpoint_one),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(mismatch.returncode, 1)
            self.assertIn("configuration does not match", json.loads(mismatch.stderr)["error"])
            self.assertFalse(mismatch_output.exists())
            self.assertEqual(checkpoint_one.read_bytes(), first_checkpoint_bytes)

            malformed_checkpoint = folder / "malformed-checkpoint.json"
            malformed_checkpoint_bytes = b"not a checkpoint json\n"
            malformed_checkpoint.write_bytes(malformed_checkpoint_bytes)
            malformed_output = folder / "malformed-resume-output.json"
            malformed = subprocess.run(
                common
                + [
                    "--model-output",
                    str(folder / "malformed-model.json"),
                    "--checkpoint-output",
                    str(malformed_output),
                    "--resume-from",
                    str(malformed_checkpoint),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(malformed.returncode, 1)
            self.assertIn("Checkpoint JSON is invalid", json.loads(malformed.stderr)["error"])
            self.assertFalse(malformed_output.exists())
            self.assertEqual(malformed_checkpoint.read_bytes(), malformed_checkpoint_bytes)

            existing_checkpoint = folder / "existing-checkpoint.json"
            existing_bytes = b"preserve existing checkpoint\n"
            existing_checkpoint.write_bytes(existing_bytes)
            collision = subprocess.run(
                common
                + [
                    "--model-output",
                    str(folder / "collision-model.json"),
                    "--checkpoint-output",
                    str(existing_checkpoint),
                    "--max-epochs-this-run",
                    "1",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(collision.returncode, 1)
            self.assertEqual(existing_checkpoint.read_bytes(), existing_bytes)

    def test_checkpoint_flush_failure_preserves_source_and_current_output(self):
        """An injected checkpoint flush error must preserve prior files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            configuration = {"seed": 47, "epochs": 8}
            source_checkpoint = folder / "resume-source.json"
            current_output = folder / "current-output.json"
            source_state = {"completed_epochs": 4, "weights": [[0.25]]}
            current_state = {"completed_epochs": 6, "weights": [[0.5]]}
            next_state = {"completed_epochs": 7, "weights": [[0.75]]}

            _write_training_checkpoint(
                source_checkpoint, configuration, source_state, previous_sha256=None
            )
            current_digest = _write_training_checkpoint(
                current_output, configuration, current_state, previous_sha256=None
            )
            source_bytes = source_checkpoint.read_bytes()
            current_bytes = current_output.read_bytes()

            with patch(
                "imitation_learning.os.fsync",
                side_effect=OSError("simulated checkpoint flush failure"),
            ):
                with self.assertRaisesRegex(OSError, "simulated checkpoint flush failure"):
                    _write_training_checkpoint(
                        current_output,
                        configuration,
                        next_state,
                        previous_sha256=current_digest,
                    )

            self.assertEqual(source_checkpoint.read_bytes(), source_bytes)
            self.assertEqual(current_output.read_bytes(), current_bytes)
            self.assertEqual(list(folder.glob(f".{current_output.name}.*.tmp")), [])

    def test_verified_checkpoint_and_json_text_bytes_are_exact(self):
        """Checkpoint LF and JSON text-mode newline bytes stay stable through helpers."""
        self.assertTrue(callable(package_imitation_learning._write_training_checkpoint))
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            checkpoint = folder / "training-checkpoint.json"
            configuration = {"seed": 17, "epochs": 3}
            first_state = {"completed_epochs": 1, "weights": [[0.25]]}
            expected_first = (
                json.dumps(
                    {
                        "schema_version": imitation_learning.TRAINING_CHECKPOINT_SCHEMA_VERSION,
                        "training_configuration": configuration,
                        "state": first_state,
                    },
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n"
            ).encode("utf-8")
            digest = _write_training_checkpoint(checkpoint, configuration, first_state, None)
            self.assertEqual(checkpoint.read_bytes(), expected_first)
            self.assertNotIn(b"\r", checkpoint.read_bytes())

            next_state = {"completed_epochs": 2, "weights": [[0.5]]}
            expected_next = (
                json.dumps(
                    {
                        "schema_version": imitation_learning.TRAINING_CHECKPOINT_SCHEMA_VERSION,
                        "training_configuration": configuration,
                        "state": next_state,
                    },
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n"
            ).encode("utf-8")
            _write_training_checkpoint(checkpoint, configuration, next_state, digest)
            self.assertEqual(checkpoint.read_bytes(), expected_next)
            self.assertNotIn(b"\r", checkpoint.read_bytes())

            document = {"message": "synthetic\nvalue", "count": 3}
            output = folder / "model-or-report.json"
            imitation_learning._write_json_text_file(output, document)
            expected_text = (json.dumps(document, separators=(",", ":")) + "\n")
            expected_bytes = expected_text.replace("\n", os.linesep).encode("utf-8")
            self.assertEqual(output.read_bytes(), expected_bytes)
            before = output.read_bytes()
            with self.assertRaises(FileExistsError) as raised:
                imitation_learning._write_json_text_file(output, {"count": 4})
            self.assertEqual(raised.exception.errno, errno.EEXIST)
            self.assertIn("File exists", str(raised.exception))
            self.assertEqual(raised.exception.filename, str(output))
            self.assertEqual(output.read_bytes(), before)

    def test_checkpoint_initial_fsync_competitor_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            checkpoint = folder / "initial.json"
            competing = b"competitor-created-during-fsync"
            real_fsync = os.fsync

            def create_competitor_after_fsync(descriptor):
                result = real_fsync(descriptor)
                checkpoint.write_bytes(competing)
                return result

            with patch.object(
                imitation_learning.os, "fsync", side_effect=create_competitor_after_fsync
            ):
                with self.assertRaises(FileExistsError):
                    _write_training_checkpoint(
                        checkpoint,
                        {"seed": 29},
                        {"completed_epochs": 1, "weights": [[1.0]]},
                        None,
                    )

            self.assertEqual(checkpoint.read_bytes(), competing)
            self.assertEqual({path.name for path in folder.iterdir()}, {checkpoint.name})

    def test_checkpoint_update_fsync_and_final_digest_races_preserve_competitor(self):
        for race_point in ("fsync", "final-digest"):
            with self.subTest(race_point=race_point), tempfile.TemporaryDirectory() as tmpdir:
                folder = Path(tmpdir)
                checkpoint = folder / "current.json"
                configuration = {"seed": 37, "epochs": 4}
                source_state = {"completed_epochs": 1, "weights": [[0.25]]}
                previous_digest = _write_training_checkpoint(
                    checkpoint, configuration, source_state, None
                )
                competing = b"concurrent checkpoint update"

                if race_point == "fsync":
                    real_fsync = os.fsync

                    def update_after_fsync(descriptor):
                        result = real_fsync(descriptor)
                        checkpoint.write_bytes(competing)
                        return result

                    context = patch.object(
                        imitation_learning.os, "fsync", side_effect=update_after_fsync
                    )
                else:
                    original_read_bytes = Path.read_bytes
                    checkpoint_reads = 0

                    def update_before_final_digest(path):
                        nonlocal checkpoint_reads
                        if path == checkpoint:
                            checkpoint_reads += 1
                            if checkpoint_reads == 2:
                                checkpoint.write_bytes(competing)
                        return original_read_bytes(path)

                    context = patch.object(
                        Path, "read_bytes", autospec=True,
                        side_effect=lambda path: update_before_final_digest(path),
                    )

                with context:
                    with self.assertRaisesRegex(ValueError, "changed during training"):
                        _write_training_checkpoint(
                            checkpoint,
                            configuration,
                            {"completed_epochs": 2, "weights": [[0.75]]},
                            previous_digest,
                        )

                self.assertEqual(checkpoint.read_bytes(), competing)
                self.assertEqual(list(folder.glob(f".{checkpoint.name}.*.tmp")), [])

    def test_checkpoint_update_preserves_replaced_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            checkpoint = folder / "current.json"
            configuration = {"seed": 39}
            previous_digest = _write_training_checkpoint(
                checkpoint,
                configuration,
                {"completed_epochs": 1, "weights": [[0.25]]},
                None,
            )
            original_checkpoint = checkpoint.read_bytes()
            competitor = b"replacement temporary bytes"
            original_read_bytes = Path.read_bytes
            replacement_paths = []

            def replace_before_temporary_read(path):
                if path.parent == folder and path.name.endswith(".tmp"):
                    replacement = path.with_name(path.name + ".replacement")
                    replacement.write_bytes(competitor)
                    os.replace(replacement, path)
                    replacement_paths.append(path)
                return original_read_bytes(path)

            with patch.object(
                Path,
                "read_bytes",
                autospec=True,
                side_effect=lambda path: replace_before_temporary_read(path),
            ):
                with self.assertRaisesRegex(ValueError, "Temporary checkpoint changed"):
                    _write_training_checkpoint(
                        checkpoint,
                        configuration,
                        {"completed_epochs": 2, "weights": [[0.75]]},
                        previous_digest,
                    )

            self.assertEqual(checkpoint.read_bytes(), original_checkpoint)
            self.assertEqual(len(replacement_paths), 1)
            self.assertEqual(replacement_paths[0].read_bytes(), competitor)
            self.assertEqual(
                {path.name for path in folder.iterdir()},
                {checkpoint.name, replacement_paths[0].name},
            )

    def test_checkpoint_disk_full_and_temporary_name_collision_preserve_files(self):
        original_factory = verified_storage.tempfile.NamedTemporaryFile

        class DiskFullWriter:
            def __init__(self, wrapped):
                self._wrapped = wrapped

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def write(self, data):
                self._wrapped.write(data[: max(1, len(data) // 2)])
                raise OSError(28, "simulated disk full")

        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            checkpoint = folder / "disk-full.json"
            with patch.object(
                verified_storage.tempfile,
                "NamedTemporaryFile",
                side_effect=lambda *args, **kwargs: DiskFullWriter(
                    original_factory(*args, **kwargs)
                ),
            ):
                with self.assertRaisesRegex(OSError, "disk full"):
                    _write_training_checkpoint(
                        checkpoint,
                        {"seed": 41},
                        {"completed_epochs": 1, "weights": [[0.5]]},
                        None,
                    )
            self.assertFalse(checkpoint.exists())
            self.assertEqual(list(folder.iterdir()), [])

        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            checkpoint = folder / "collision.json"
            configuration = {"seed": 43}
            original = b"preserve this checkpoint"
            checkpoint.write_bytes(original)
            previous_digest = __import__("hashlib").sha256(original).hexdigest()
            competing_stage = folder / f".{checkpoint.name}.collision.tmp"
            competing_stage.write_bytes(b"keep this collided path")

            class CollisionId:
                hex = "collision"

            with patch.object(imitation_learning.uuid, "uuid4", return_value=CollisionId()):
                with self.assertRaises(FileExistsError):
                    _write_training_checkpoint(
                        checkpoint,
                        configuration,
                        {"completed_epochs": 2, "weights": [[0.75]]},
                        previous_digest,
                    )

            self.assertEqual(checkpoint.read_bytes(), original)
            self.assertEqual(competing_stage.read_bytes(), b"keep this collided path")
            self.assertEqual(
                {path.name for path in folder.iterdir()},
                {checkpoint.name, competing_stage.name},
            )

    def test_checkpoint_options_require_safe_output_paths(self):
        """Pause and resume flags must reject missing checkpoint destinations."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "grid-demonstration.jsonl"
            self._create_dataset(dataset_path)
            result = subprocess.run(
                [
                    sys.executable,
                    str(TRAINER_PATH),
                    "--dataset",
                    str(dataset_path),
                    "--holdout-scenario",
                    HOLDOUT_SCENARIO,
                    "--model-output",
                    str(folder / "model.json"),
                    "--max-epochs-this-run",
                    "1",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("requires --checkpoint-output", result.stderr)

    def test_history_aware_obstacle_training_can_resume(self):
        """The obstacle-history v3 trainer must use the same resumable state contract."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "obstacle-demonstration.jsonl"
            full_model = folder / "full-v3.json"
            resumed_model = folder / "resumed-v3.json"
            checkpoint = folder / "v3-checkpoint.json"
            final_checkpoint = folder / "v3-checkpoint-final.json"
            holdouts = ["holdout-barrier-x2-gap-y0", "holdout-barrier-x6-gap-y6"]
            generated = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(dataset_path),
                    "--seed",
                    "1601",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(generated.returncode, 0, msg=generated.stderr)
            common = [
                sys.executable,
                str(TRAINER_PATH),
                "--dataset",
                str(dataset_path),
                "--holdout-scenario",
                holdouts[0],
                "--holdout-scenario",
                holdouts[1],
                "--epochs",
                "6",
                "--seed",
                "1601",
                "--history-aware",
            ]

            complete = subprocess.run(
                common + ["--model-output", str(full_model)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(complete.returncode, 0, msg=complete.stderr)
            first_pause = subprocess.run(
                common
                + [
                    "--model-output",
                    str(resumed_model),
                    "--checkpoint-output",
                    str(checkpoint),
                    "--max-epochs-this-run",
                    "3",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(first_pause.returncode, 0, msg=first_pause.stderr)
            self.assertEqual(json.loads(first_pause.stdout)["training_progress"]["completed_epochs"], 3)
            checkpoint_bytes = checkpoint.read_bytes()

            resumed = subprocess.run(
                common
                + [
                    "--model-output",
                    str(resumed_model),
                    "--checkpoint-output",
                    str(final_checkpoint),
                    "--resume-from",
                    str(checkpoint),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(resumed.returncode, 0, msg=resumed.stderr)
            self.assertEqual(full_model.read_bytes(), resumed_model.read_bytes())
            self.assertEqual(checkpoint.read_bytes(), checkpoint_bytes)
            model = json.loads(resumed_model.read_text(encoding="utf-8"))
            self.assertEqual(model["model_version"], "3.0.0")
            self.assertEqual(model["training"]["epochs"], 6)
            self.assertEqual(json.loads(final_checkpoint.read_text(encoding="utf-8"))["state"]["completed_epochs"], 6)


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_beta_package


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex
