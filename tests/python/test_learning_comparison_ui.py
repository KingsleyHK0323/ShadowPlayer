"""Offline tests for user-facing learning-comparison preparation. OpenAI-Codex."""

import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.learning_comparison_ui import (
    build_comparison_dataset, comparison_holdout_error,
    format_comparison_package_preview, format_comparison_report,
    summarize_comparison_dataset,
)
from shadowplayer_worker.learning_review import ReviewedExample
from shadowplayer_worker.learning_comparison import (
    ComparisonDataset, ComparisonRow, compare_learning_data,
)


def reviewed(example_id, row, source, *, ai_mode=None, completed=None):
    return ReviewedExample(
        example_id, row, source, None, None, completed, ai_mode,
    )


class LearningComparisonUiTests(unittest.TestCase):
    def test_builder_separates_human_holdout_and_attributes_only_ai_mode(self):
        examples = [
            reviewed(
                f"sample-{index:04d}",
                (index / 30, 30 + index, 40 + index % 3, -1 if index < 6 else 1),
                "manual_keyboard",
            )
            for index in range(1, 13)
        ]
        examples.extend((
            reviewed("sample-0013", (0.5, 200, 22, 1), "reviewed_ai_annotation", ai_mode="local"),
            reviewed("sample-0014", (0.6, 300, 23, -1), "reviewed_ai_annotation", ai_mode="cloud"),
            reviewed("sample-0015", (0.7, 400, 24, 1), "reviewed_ai_annotation"),
            reviewed("sample-0016", (0.8, 500, 25, 1), "mixed"),
            reviewed("sample-0017", (0.9, 600, 26, -1), "unknown"),
            reviewed("sample-0018", (1.0, 700, 27, 1), "built_in_practice"),
            reviewed("sample-0019", (1.1, 800, 28, 1), "manual_pointer", completed=False),
        ))

        dataset, summary = build_comparison_dataset(examples, ("sample-0001",))

        self.assertEqual(len(dataset.training_rows), 11)
        self.assertEqual(len(dataset.human_holdout_rows), 1)
        self.assertEqual(dataset.human_holdout_rows[0].sample_id, "sample-0001")
        self.assertNotIn("sample-0001", {row.sample_id for row in dataset.training_rows})
        self.assertEqual(
            [row.ai_mode for row in dataset.reviewed_ai_rows],
            ["local", "cloud", "unknown"],
        )
        self.assertEqual(summary.local_ai_count, 1)
        self.assertEqual(summary.cloud_ai_count, 1)
        self.assertEqual(summary.unknown_ai_count, 1)
        self.assertEqual(summary.incomplete_count, 1)
        self.assertEqual(summary.excluded_counts, (("built_in_practice", 1), ("mixed", 1), ("unknown", 1)))

    def test_holdout_rejects_ai_unknown_mixed_incomplete_and_stale_rows(self):
        examples = (
            reviewed("manual", (0.0, 20, 30, -1), "manual_keyboard"),
            reviewed("ai", (0.1, 40, 30, 1), "reviewed_ai_annotation", ai_mode="local"),
            reviewed("mixed", (0.2, 60, 30, 1), "mixed"),
            reviewed("partial", (0.3, 80, 30, 1), "manual_pointer", completed=False),
        )
        self.assertIsNone(comparison_holdout_error(examples, ("manual",)))
        self.assertIn("human-labeled", comparison_holdout_error(examples, ("ai",)))
        self.assertIn("human-labeled", comparison_holdout_error(examples, ("mixed",)))
        self.assertIn("Interrupted Teach", comparison_holdout_error(examples, ("partial",)))
        self.assertIn("changed", comparison_holdout_error(examples, ("removed",)))
        self.assertIn("Select one or more", comparison_holdout_error(examples, ()))
        with self.assertRaisesRegex(ValueError, "human-labeled"):
            build_comparison_dataset(examples, ("ai",))

    def test_builder_rejects_exact_state_overlap_across_holdout_and_ai_training(self):
        examples = [
            reviewed(
                f"sample-{index:04d}",
                (index / 30, 10 + index, 25 + index, -1 if index < 6 else 1),
                "manual_keyboard",
            )
            for index in range(1, 13)
        ]
        examples[0] = reviewed("sample-0001", (0.0, 10, 25, 1), "manual_keyboard")
        examples.append(reviewed(
            "sample-0013", (0.5, 10, 25, -1), "reviewed_ai_annotation", ai_mode="cloud",
        ))
        with self.assertRaisesRegex(ValueError, "(?i)(overlap|same|state|duplicate)"):
            build_comparison_dataset(examples, ("sample-0001",))

    def test_report_uses_shared_denominator_and_separates_no_ai_from_baseline(self):
        available = SimpleNamespace(
            mode="local", status="available", base_training_count=12,
            ai_training_count=1, holdout_count=3, support_count=2,
            correct_count=1, incorrect_count=0, unknown_count=2,
            coverage=2 / 3, direction_accuracy=0.5,
            exact_action_match_count=1, magnitude_error_count=1,
            magnitude_mae=0.125, changed_count=2, direction_changed_count=1,
            improved_count=1, tied_count=1, regressed_count=1,
        )
        no_cloud = SimpleNamespace(mode="cloud", status="no_ai_samples")
        report = SimpleNamespace(
            status="available", unavailable_reason=None, holdout_count=3,
            groups=(available, no_cloud),
        )
        summary = SimpleNamespace(
            training_count=12, holdout_count=3, local_ai_count=1,
            cloud_ai_count=0, unknown_ai_count=0, excluded_counts=(),
            incomplete_count=0,
        )

        text = format_comparison_report(report, summary, dataset_label="current review rows")

        self.assertIn("not a pre-hidden test set", text)
        self.assertIn("correct 1 · incorrect 0 · unknown 2 / 3", text)
        self.assertIn("Coverage: 66.7%", text)
        self.assertIn("direction accuracy among answered rows: 50.0% (1/2)", text)
        self.assertIn("continuous magnitude MAE: 0.125", text)
        self.assertIn("improved 1 · tied 1 · regressed 1", text)
        self.assertIn("No score is reported and the baseline is not substituted", text)

    def test_insufficient_report_explains_how_to_collect_comparable_data(self):
        report = SimpleNamespace(
            status="insufficient_data", unavailable_reason="The baseline needs more varied rows.",
            holdout_count=1, groups=(),
        )
        summary = SimpleNamespace(
            training_count=5, holdout_count=1, local_ai_count=0,
            cloud_ai_count=0, unknown_ai_count=0, excluded_counts=(),
            incomplete_count=0,
        )
        text = format_comparison_report(report, summary, dataset_label="saved comparison set")
        self.assertIn("The baseline needs more varied rows", text)
        self.assertIn("at least 12 training rows and two action labels", text)
        self.assertIn("exact dx/dy state is absent", text)

    def test_report_lists_affected_sample_ids_and_does_not_score_missing_ai_modes(self):
        baseline = SimpleNamespace(
            mode="baseline", status="available", base_training_count=12,
            ai_training_count=0, holdout_count=3, support_count=2,
            correct_count=2, incorrect_count=0, unknown_count=1,
            coverage=2 / 3, direction_accuracy=1.0,
            exact_action_match_count=2, magnitude_error_count=0,
            magnitude_mae=None, predictions=(
                SimpleNamespace(sample_id="sample-0013", prediction=1,
                                expected_direction=1, predicted_direction=1, outcome="correct"),
                SimpleNamespace(sample_id="sample-0014", prediction=-1,
                                expected_direction=-1, predicted_direction=-1, outcome="correct"),
                SimpleNamespace(sample_id="sample-0015", prediction=None,
                                expected_direction=1, predicted_direction=None, outcome="unknown"),
            ),
            changed_count=None, direction_changed_count=None,
            improved_count=None, tied_count=None, regressed_count=None,
        )
        local = SimpleNamespace(
            mode="local", status="available", base_training_count=12,
            ai_training_count=1, holdout_count=3, support_count=2,
            correct_count=1, incorrect_count=1, unknown_count=1,
            coverage=2 / 3, direction_accuracy=0.5,
            exact_action_match_count=1, magnitude_error_count=0,
            magnitude_mae=None, predictions=(
                SimpleNamespace(sample_id="sample-0013", prediction=-1,
                                expected_direction=1, predicted_direction=-1, outcome="incorrect"),
                SimpleNamespace(sample_id="sample-0014", prediction=None,
                                expected_direction=-1, predicted_direction=None, outcome="unknown"),
                SimpleNamespace(sample_id="sample-0015", prediction=1,
                                expected_direction=1, predicted_direction=1, outcome="correct"),
            ),
            changed_count=3, direction_changed_count=2,
            improved_count=1, tied_count=0, regressed_count=2,
        )
        no_cloud = SimpleNamespace(mode="cloud", status="no_ai_samples")
        no_unknown = SimpleNamespace(mode="unknown", status="no_ai_samples")
        report = SimpleNamespace(
            status="available", unavailable_reason=None, holdout_count=3,
            groups=(baseline, local, no_cloud, no_unknown),
        )
        summary = SimpleNamespace(
            training_count=12, holdout_count=3, local_ai_count=1,
            cloud_ai_count=0, unknown_ai_count=0, excluded_counts=(),
            incomplete_count=0,
        )

        text = format_comparison_report(report, summary, dataset_label="current examples")

        self.assertIn("sample-0013 · human right", text)
        self.assertIn("With accepted local AI rows: left (-1) — incorrect", text)
        self.assertIn("sample-0014 · human left", text)
        self.assertIn("unknown/refused (no action) — unknown", text)
        self.assertIn("With accepted cloud AI rows: no AI rows (no score)", text)
        self.assertIn("With AI rows whose mode is unknown: no AI rows (no score)", text)
        self.assertNotIn("With accepted cloud AI rows: right", text)

    def test_real_reports_handle_baseline_and_truncated_all_refusal_details(self):
        training = tuple(
            ComparisonRow(
                f"sample-{index:04d}",
                (index / 30, 20 + index, 30 + index % 3, -1 if index < 6 else 1),
                "manual_keyboard",
            )
            for index in range(1, 13)
        )
        summary = SimpleNamespace(
            training_count=12, holdout_count=0, local_ai_count=0,
            cloud_ai_count=0, unknown_ai_count=0, excluded_counts=(),
            incomplete_count=0,
        )
        for holdout_count in (201, 410, 2035):
            holdout = tuple(
                ComparisonRow(
                    f"sample-{index:04d}",
                    (1.0 + index / 30, 10_000 + index, 80, 1 if index % 2 else -1),
                    "manual_pointer",
                )
                for index in range(13, 13 + holdout_count)
            )
            dataset = ComparisonDataset(training, (), holdout)
            report = compare_learning_data(dataset)
            current_summary = SimpleNamespace(
                training_count=len(training), holdout_count=holdout_count,
                local_ai_count=0, cloud_ai_count=0, unknown_ai_count=0,
                excluded_counts=(), incomplete_count=0,
            )
            text = format_comparison_report(
                report, current_summary, dataset_label="synthetic refusal boundary",
            )
            self.assertNotIn("changed predictions None", text)
            self.assertIn(
                f"Per-row differences, incorrect predictions, and refusals: showing 200 of {holdout_count} affected row(s).",
                text,
            )
            self.assertIn(
                f"{holdout_count - 200} affected row(s) are not listed", text,
            )
            self.assertIn(
                f"full {holdout_count}-row holdout", text,
            )
            self.assertNotIn(
                "Rows not listed were supported, direction-correct, and unchanged", text,
            )

    def test_comparison_file_preview_names_exact_digest_and_data_boundary(self):
        preview = SimpleNamespace(
            size_bytes=1234, sha256="a" * 64,
            content_preview="schema: shadowplayer-learning-comparison/1",
        )
        dataset = SimpleNamespace(
            training_rows=(1, 2, 3), human_holdout_rows=(1,),
            reviewed_ai_rows=(SimpleNamespace(ai_mode="local"), SimpleNamespace(ai_mode="unknown")),
        )
        summary = summarize_comparison_dataset(dataset)
        text = format_comparison_package_preview(preview, summary)
        self.assertIn("Exact file size: 1,234 bytes", text)
        self.assertIn("File SHA-256: " + "a" * 64, text)
        self.assertIn("No provider or model name, URL, API key, review reason", text)
        self.assertIn("separate from v1–v6 learning ZIPs", text)


if __name__ == "__main__":
    unittest.main()
