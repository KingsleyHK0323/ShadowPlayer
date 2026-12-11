"""CLI tests for the dependency-free synthetic imitation-learning baseline."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOCK_APP_PATH = ROOT / "src" / "python" / "shadowplayer_worker" / "mock_app.py"
TRAINER_PATH = ROOT / "src" / "python" / "shadowplayer_worker" / "imitation_learning.py"
HOLDOUT_SCENARIO = "holdout-northwest-6x6"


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


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex
