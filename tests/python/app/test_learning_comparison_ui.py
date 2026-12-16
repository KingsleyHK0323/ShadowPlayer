"""Offline tests for user-facing learning-comparison preparation. OpenAI-Codex."""

import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app.learning_comparison_ui import (
    build_comparison_dataset, comparison_holdout_error,
    format_comparison_package_preview, format_comparison_report,
    summarize_comparison_dataset,
)
from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.learning.learning_comparison import (
    ComparisonDataset, ComparisonRow, compare_learning_data,
)


def reviewed(example_id, row, source, *, ai_mode=None, completed=True):
    return ReviewedExample(
        example_id, row, source, None, None, completed, ai_mode,
    )


class LearningComparisonUiTests(unittest.TestCase):
    def test_comparison_id_map_at_capacity_and_with_gaps(self):
        from shadowplayer_worker.perception.numeric_selection import comparison_id_map
        examples = tuple(SimpleNamespace(example_id=f"teach-round-{i + 1}-sample-0001")
                         for i in range(2047)) + (SimpleNamespace(example_id="sample-2048"),)
        mapping = comparison_id_map(examples)
        self.assertEqual(len({wire for _local, wire in mapping}), 2048)
        self.assertEqual(mapping[-1], ("sample-2048", "sample-2048"))
        self.assertEqual(mapping[0][1], "sample-0001")
        self.assertEqual(comparison_id_map(examples), mapping)
        with self.assertRaises(ValueError):
            comparison_id_map(examples + (SimpleNamespace(example_id="sample-0001"),))
        with self.assertRaises(ValueError):
            comparison_id_map((examples[0], examples[0]))

    def test_supplement_ids_map_without_collisions_or_source_changes(self):
        from dataclasses import replace
        from shadowplayer_worker.perception.numeric_selection import comparison_id_map
        from shadowplayer_worker.learning.learning_review import examples_from_rows
        rows = tuple((i / 8, float(i), 10.0, -1 if i % 2 else 1) for i in range(24))
        examples = list(examples_from_rows(rows, "manual_keyboard", round_completed=True))
        examples[2] = replace(examples[2], example_id="teach-round-3-sample-0001",
                              source_category="manual_pointer")
        examples[3] = replace(examples[3], example_id="teach-round-7-sample-0001")
        examples[8] = replace(examples[8], example_id="teach-round-9-sample-0042")
        examples = tuple(examples)
        mapping = dict(comparison_id_map(examples))
        self.assertEqual(len(set(mapping.values())), 24)
        self.assertEqual(mapping["sample-0001"], "sample-0001")
        self.assertNotEqual(mapping[examples[2].example_id], mapping[examples[3].example_id])
        selected = (examples[2].example_id, examples[8].example_id)
        dataset, summary = build_comparison_dataset(examples, selected)
        self.assertEqual(tuple(row.sample_id for row in dataset.human_holdout_rows),
                         tuple(mapping[value] for value in selected))
        self.assertEqual(dataset.human_holdout_rows[0].source_category, "manual_pointer")
        from shadowplayer_worker.learning.learning_comparison_package import (
            load_comparison_bytes, prepare_comparison_preview,
        )
        self.assertEqual(load_comparison_bytes(prepare_comparison_preview(dataset).data), dataset)
        text = format_comparison_report(compare_learning_data(dataset), summary,
                                        dataset_label="current reviewed examples")
        self.assertIn(examples[2].example_id, text)
        self.assertIn(mapping[examples[2].example_id], text)
        for bad in ("teach-round-0-sample-0001", "teach-round-1-sample-0000",
                    "teach-round-1-sample-2049", "sample-0000", examples[1].example_id):
            with self.subTest(bad=bad):
                broken = (replace(examples[0], example_id=bad),) + examples[1:]
                with self.assertRaises(ValueError):
                    build_comparison_dataset(broken, (examples[2].example_id,))

    def test_mixed_coordinate_types_round_trip_comparison_bytes_and_predictions(self):
        from dataclasses import replace
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_comparison_package import (
            load_comparison_bytes, prepare_comparison_preview,
        )
        from shadowplayer_worker.learning.learning_review import (
            append_reviewed_ai_example, examples_from_rows,
        )

        for actions in ((-1, 0, 1), (-0.75, 0.0, 0.75)):
            with self.subTest(actions=actions):
                rows = tuple(
                    (i * 2 if i % 2 == 0 else i * 2 + 0.5,
                     20 + i if i % 2 == 0 else 20.5 + i,
                     40 if i % 2 == 0 else 40.25, actions[i % 3])
                    for i in range(18)
                )
                policy = package.PlayStyle()
                for row in rows:
                    policy.record(*row)
                self.assertTrue(policy.train())
                examples = examples_from_rows(rows[:16], "manual_keyboard", round_completed=True)
                examples = append_reviewed_ai_example(examples, rows[16], ai_mode="local")
                examples = append_reviewed_ai_example(examples, rows[17], ai_mode="cloud")
                selection = (examples[0].example_id,)
                dataset, summary = build_comparison_dataset(examples, selection)
                comparison = prepare_comparison_preview(dataset)
                report = compare_learning_data(dataset)
                sources = ("manual_keyboard",) * 16 + ("reviewed_ai_annotation",) * 2
                base = package.prepare_package_preview(
                    policy, source_category="mixed", consent_scope="this_local_export_only",
                    sample_sources=sources,
                )
                plan = package.prepare_review_provenance_preview(base, examples)
                loaded = package.load_learning_project_bytes(plan.data)
                restored = tuple(
                    replace(item, round_completed=field[0], ai_mode=field[1])
                    for item, field in zip(
                        examples_from_rows(loaded.trained_samples(), loaded.sample_sources),
                        loaded.review_provenance,
                    )
                )
                after, after_summary = build_comparison_dataset(restored, selection)
                self.assertEqual((after, after_summary), (dataset, summary))
                self.assertEqual(prepare_comparison_preview(after).data, comparison.data)
                self.assertEqual(load_comparison_bytes(comparison.data), dataset)
                self.assertEqual(compare_learning_data(after), report)
                for row in rows:
                    self.assertEqual(loaded.model.predict_supported(row[1], row[2]),
                                     policy.predict_supported(row[1], row[2]))
                legacy = package.load_learning_project_bytes(base.data)
                self.assertEqual(legacy.package_version, 5)
                self.assertIsNone(legacy.review_provenance)
                self.assertTrue(all(item.round_completed is None for item in
                                    examples_from_rows(legacy.trained_samples(), legacy.sample_sources)))

    def test_v8_round_trip_preserves_comparison_partitions(self):
        from dataclasses import replace
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        policy = package.PlayStyle()
        for i in range(20):
            policy.record(i / 32, -50 if i < 10 else 50, 5, -1 if i < 10 else 1)
        self.assertTrue(policy.train())
        sources = ("manual_keyboard",) * 17 + ("reviewed_ai_annotation",) * 3
        examples = list(examples_from_rows(policy.trained_samples(), sources))
        for i, completed in enumerate((True, False, None)):
            examples[i] = replace(examples[i], round_completed=completed)
        for i, mode in zip(range(17, 20), ("local", "cloud", "unknown")):
            examples[i] = replace(examples[i], ai_mode=mode)
        base = package.prepare_package_preview(
            policy, source_category="mixed", consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        plan = package.prepare_review_provenance_preview(base, examples)
        loaded = package.load_learning_project_bytes(plan.data)
        restored = tuple(
            replace(item, round_completed=fields[0], ai_mode=fields[1])
            for item, fields in zip(
                examples_from_rows(loaded.trained_samples(), loaded.sample_sources),
                loaded.review_provenance,
            )
        )
        selection = (examples[0].example_id,)
        self.assertEqual(build_comparison_dataset(restored, selection),
                         build_comparison_dataset(examples, selection))
        for index in (1, 2, 17, 18, 19):
            self.assertIsNotNone(comparison_holdout_error(restored, (examples[index].example_id,)))
        self.assertEqual(loaded.model.predict(-50, 5), policy.predict(-50, 5))

    def test_manual_completion_requires_explicit_true_for_every_source(self):
        # OpenAI-Codex
        for source in ("manual_keyboard", "manual_pointer", "manual_game_controller"):
            for completed in (True, False, None, 1, 0, 1.0, "true"):
                with self.subTest(source=source, completed=completed, kind=type(completed)):
                    examples = (
                        reviewed("sample-0001", (0.0, 10, 20, -1), source, completed=completed),
                        reviewed("sample-0002", (0.1, 20, 30, 1), source),
                    )
                    error = comparison_holdout_error(examples, ("sample-0001",))
                    if completed is True:
                        self.assertIsNone(error)
                        dataset, summary = build_comparison_dataset(examples, ("sample-0001",))
                        self.assertEqual(len(dataset.human_holdout_rows), 1)
                        self.assertEqual(summary.training_count, 1)
                    else:
                        self.assertIsNotNone(error)
                        with self.assertRaises(ValueError):
                            build_comparison_dataset(examples, ("sample-0001",))
                        dataset, summary = build_comparison_dataset(examples, ("sample-0002",))
                        self.assertEqual(dataset.training_rows, ())
                        self.assertEqual(summary.incomplete_count, int(completed is False))
                        self.assertEqual(summary.unknown_completion_count, int(completed is None))
                        self.assertEqual(summary.invalid_completion_count,
                                         int(completed is not None and completed is not False))

    def test_unknown_and_interrupted_rows_do_not_fill_training_or_change_ai_groups(self):
        # OpenAI-Codex
        examples = [reviewed(f"sample-{i + 1:04d}", (i / 30, 20 + i, 30, -1 if i < 6 else 1),
                             "manual_keyboard") for i in range(13)]
        examples.extend((
            reviewed("sample-0014", (1.0, 50, 30, 1), "manual_pointer", completed=False),
            reviewed("sample-0015", (1.1, 60, 30, 1), "manual_game_controller", completed=None),
            reviewed("sample-0016", (1.2, 70, 30, 1), "reviewed_ai_annotation", ai_mode="local", completed=None),
            reviewed("sample-0017", (1.3, 80, 30, -1), "reviewed_ai_annotation", ai_mode="cloud", completed=None),
            reviewed("sample-0018", (1.4, 90, 30, 1), "reviewed_ai_annotation", completed=None),
        ))
        dataset, summary = build_comparison_dataset(examples, ("sample-0001", "sample-0002"))
        self.assertEqual(summary.training_count, 11)
        self.assertEqual((summary.incomplete_count, summary.unknown_completion_count), (1, 1))
        self.assertEqual((summary.local_ai_count, summary.cloud_ai_count, summary.unknown_ai_count), (1, 1, 1))
        self.assertEqual(len(dataset.reviewed_ai_rows), 3)
        self.assertIsNotNone(comparison_holdout_error(examples, ("sample-0001", "sample-0015")))
        self.assertIsNotNone(comparison_holdout_error(examples, ("sample-0001", "sample-0014")))
        self.assertIsNotNone(comparison_holdout_error(examples, ("sample-0001", "sample-0016")))
        self.assertEqual(compare_learning_data(dataset).status, "insufficient_data")

    def test_legacy_zip_reload_cannot_restore_completion_or_promote_old_rows(self):
        # OpenAI-Codex
        from shadowplayer_worker.learning.learning_package import prepare_package_preview, load_learning_project_bytes
        from shadowplayer_worker.learning.learning_review import examples_from_rows
        from shadowplayer_worker.learning.play_style import PlayStyle
        from shadowplayer_worker.learning.learning_comparison_package import prepare_comparison_preview, load_comparison_bytes

        rows = tuple((i / 50, 10 + i, 40 + i % 3, -1 if i < 7 else 1) for i in range(14))
        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        original = tuple(reviewed(f"sample-{i + 1:04d}", row, "manual_keyboard", completed=i < 13)
                         for i, row in enumerate(rows))
        dataset, summary = build_comparison_dataset(original, ("sample-0013",))
        self.assertEqual((summary.training_count, summary.incomplete_count), (12, 1))
        declared = prepare_comparison_preview(dataset)
        self.assertEqual(load_comparison_bytes(declared.data), dataset)
        for per_row in (False, True):
            with self.subTest(per_row=per_row):
                options = {"sample_sources": ("manual_keyboard",) * len(rows), "temporal_indices": ()} if per_row else {}
                plan = prepare_package_preview(policy, source_category="manual_keyboard",
                                               consent_scope="this_local_export_only", **options)
                loaded = load_learning_project_bytes(plan.data)
                restored = loaded.model if hasattr(loaded, "model") else loaded
                sources = loaded.sample_sources if hasattr(loaded, "sample_sources") else "manual_keyboard"
                restored_rows = restored.recorded_samples()
                for row in rows:
                    self.assertEqual(policy.predict_supported(row[1], row[2]), restored.predict_supported(row[1], row[2]))
                imported = examples_from_rows(restored_rows, sources)
                self.assertTrue(all(item.round_completed is None for item in imported))
                self.assertIsNotNone(comparison_holdout_error(imported, ("sample-0014",)))
                fresh = reviewed("sample-0015", (1.0, 100, 50, 1), "manual_keyboard", completed=True)
                after, counts = build_comparison_dataset((*imported, fresh), ("sample-0015",))
                self.assertEqual(after.training_rows, ())
                self.assertEqual(counts.unknown_completion_count, 14)
                self.assertEqual(compare_learning_data(after).status, "insufficient_data")

    def test_v5_reload_keeps_ai_separate_and_does_not_restore_modes(self):
        # OpenAI-Codex
        from shadowplayer_worker.learning.learning_package import prepare_package_preview, load_learning_project_bytes
        from shadowplayer_worker.learning.learning_review import examples_from_rows, append_reviewed_ai_example
        from shadowplayer_worker.learning.play_style import PlayStyle

        policy = PlayStyle()
        for i in range(14):
            policy.record(i / 50, 10 + i, 40 + i % 3, -1 if i < 7 else 1)
        policy.record(0.3, 80, 45, -1)
        policy.record(0.4, 90, 45, 1)
        self.assertTrue(policy.train())
        sources = ("manual_keyboard",) * 14 + ("reviewed_ai_annotation",) * 2
        before = examples_from_rows(policy.recorded_samples()[:14], "manual_keyboard", round_completed=True)
        before = append_reviewed_ai_example(before, policy.recorded_samples()[14], ai_mode="local")
        before = append_reviewed_ai_example(before, policy.recorded_samples()[15], ai_mode="cloud")
        _dataset, summary = build_comparison_dataset(before, ("sample-0013",))
        self.assertEqual((summary.local_ai_count, summary.cloud_ai_count), (1, 1))
        plan = prepare_package_preview(policy, source_category="mixed", consent_scope="this_local_export_only",
                                       sample_sources=sources, temporal_indices=())
        loaded = load_learning_project_bytes(plan.data)
        for row in policy.recorded_samples():
            self.assertEqual(policy.predict_supported(row[1], row[2]), loaded.model.predict_supported(row[1], row[2]))
        imported = examples_from_rows(loaded.model.recorded_samples(), loaded.sample_sources)
        self.assertIsNotNone(comparison_holdout_error(imported, ("sample-0014",)))
        fresh = reviewed("sample-0017", (1.0, 120, 50, 1), "manual_pointer", completed=True)
        _dataset, summary = build_comparison_dataset((*imported, fresh), ("sample-0017",))
        self.assertEqual((summary.training_count, summary.unknown_completion_count), (0, 14))
        self.assertEqual((summary.local_ai_count, summary.cloud_ai_count, summary.unknown_ai_count), (0, 0, 2))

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
# Layout: OpenAI-Codex_layout_architect
