"""Offline regression tests for source-separated PlayStyle comparison.

OpenAI-Codex_beta_ml_eval.
"""

from __future__ import annotations

import itertools
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.learning_comparison import (
    COMPARISON_ALGORITHM,
    COMPARISON_SCHEMA,
    ComparisonDataset,
    ComparisonRow,
    compare_learning_data,
    validate_comparison_dataset,
)


def _manual_rows(count: int = 12) -> tuple[ComparisonRow, ...]:
    actions = (-1, 0, 1)
    return tuple(
        ComparisonRow(
            f"sample-{index + 1:04d}",
            (index / 40, 400 + index * 8, 40 + index, actions[index % 3]),
            "manual_keyboard",
        )
        for index in range(count)
    )


def _holdout_row(
    sample_id: str = "sample-0013",
    action: int | float = 1,
    dx: int | float = 900,
    dy: int | float = 45,
) -> ComparisonRow:
    return ComparisonRow(
        sample_id, (0.5, dx, dy, action), "manual_keyboard"
    )


def _dataset(
    *,
    training: tuple[ComparisonRow, ...] | None = None,
    reviewed_ai: tuple[ComparisonRow, ...] = (),
    holdout: tuple[ComparisonRow, ...] | None = None,
) -> ComparisonDataset:
    return ComparisonDataset(
        _manual_rows() if training is None else training,
        reviewed_ai,
        (_holdout_row(),) if holdout is None else holdout,
    )


def _fixed_matrix_dataset(n: int, signal: tuple[int, int]) -> ComparisonDataset:
    rng = random.Random(801408 + n)
    trains = []
    tests = []
    bots = []
    for side, y in enumerate((28, 165)):
        direction = 1 if not (n + side) % 2 else -1
        for e in range(18):
            trains.append((
                (-21, 155, 51)[e % 3] * direction + rng.randint(-3, 3),
                y + rng.randint(-4, 4),
                (-1, 0, 1)[e % 3] * direction,
            ))
        for e in range(12):
            x = (9, 10, 11, 12, -14, 56, 145, -170, 230, -180, 160, 0)[e]
            action = signal[side] if e < 4 else (-1 if e == 4 else 1 if e == 5 else 0)
            tests.append((
                x * direction + rng.choice((0.125, -0.125)),
                y + 4 * e / 12 + 0.25,
                action * direction,
            ))
        for use in ("local", "cloud"):
            move = (
                (1, 0, -1)[(n + side) % 3]
                if use == "local"
                else (-1, 0, 1)[(n + side // 2) % 3]
            ) * direction
            for j in range(3):
                bots.append(((9 + j * 0.25) * direction, y + 0.3 * j, move, use))

    rows = []
    for x, y, action in trains:
        rows.append((x, y, action, "manual_keyboard", None))
    for x, y, action, mode in bots:
        rows.append((x, y, action, "reviewed_ai_annotation", mode))
    for x, y, action in tests:
        rows.append((x, y, action, "manual_keyboard", None))

    comparison_rows = tuple(
        ComparisonRow(
            f"sample-{index + 1:04d}",
            (index / 40, x, y, action),
            source,
            mode,
        )
        for index, (x, y, action, source, mode) in enumerate(rows)
    )
    train_end = len(trains)
    bot_end = train_end + len(bots)
    return ComparisonDataset(
        comparison_rows[:train_end],
        comparison_rows[train_end:bot_end],
        comparison_rows[bot_end:],
    )


class LearningComparisonTests(unittest.TestCase):
    def test_public_schema_and_report_are_immutable(self):
        self.assertEqual(COMPARISON_SCHEMA, "shadowplayer-learning-comparison/1")
        self.assertEqual(COMPARISON_ALGORITHM, "play-style-predict-supported-v1")
        report = compare_learning_data(_dataset())
        self.assertEqual(report.status, "available")
        with self.assertRaises((AttributeError, TypeError)):
            report.status = "changed"
        with self.assertRaises((AttributeError, TypeError)):
            report.groups[0].mode = "changed"

    def test_validation_rejects_invalid_ids_and_global_duplicates(self):
        valid = _dataset()
        bad_id = ComparisonRow(
            "sample-0000", valid.training_rows[0].row, "manual_keyboard"
        )
        with self.assertRaisesRegex(ValueError, "sample_id"):
            validate_comparison_dataset(ComparisonDataset(
                (bad_id,), (), valid.human_holdout_rows
            ))
        duplicate = ComparisonRow(
            valid.training_rows[0].sample_id,
            valid.human_holdout_rows[0].row,
            "manual_keyboard",
        )
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_comparison_dataset(ComparisonDataset(
                valid.training_rows, (), (duplicate,)
            ))
        with self.assertRaisesRegex(ValueError, "2048"):
            validate_comparison_dataset(ComparisonDataset(
                (ComparisonRow(
                    "sample-2049", (0, 0, 1, 0), "manual_keyboard"
                ),),
                (),
                (),
            ))
        too_many = tuple(
            ComparisonRow(
                f"sample-{index + 1:04d}", (index, 20, 30, index % 3 - 1),
                "manual_keyboard",
            )
            for index in range(2049)
        )
        with self.assertRaisesRegex(ValueError, "at most 2048"):
            validate_comparison_dataset(ComparisonDataset(too_many, (), ()))

    def test_validation_rejects_unknown_manual_provenance_and_ai_mode(self):
        valid = _dataset()
        training = list(valid.training_rows)
        training[0] = ComparisonRow(
            training[0].sample_id, training[0].row, "unknown"
        )
        with self.assertRaisesRegex(ValueError, "manual"):
            validate_comparison_dataset(ComparisonDataset(
                tuple(training), (), valid.human_holdout_rows
            ))
        training[0] = ComparisonRow(
            valid.training_rows[0].sample_id,
            valid.training_rows[0].row,
            "built_in_practice",
        )
        with self.assertRaisesRegex(ValueError, "manual"):
            validate_comparison_dataset(ComparisonDataset(
                tuple(training), (), valid.human_holdout_rows
            ))
        training[0] = ComparisonRow(
            valid.training_rows[0].sample_id,
            valid.training_rows[0].row,
            "manual_pointer",
        )
        validate_comparison_dataset(ComparisonDataset(
            tuple(training), (), valid.human_holdout_rows
        ))
        training[0] = ComparisonRow(
            valid.training_rows[0].sample_id,
            valid.training_rows[0].row,
            "manual_keyboard",
            "local",
        )
        with self.assertRaisesRegex(ValueError, "ai_mode"):
            validate_comparison_dataset(ComparisonDataset(
                tuple(training), (), valid.human_holdout_rows
            ))
        ai = ComparisonRow(
            "sample-0014", (0.4, 700, 52, -1),
            "reviewed_ai_annotation", None,
        )
        with self.assertRaisesRegex(ValueError, "ai_mode"):
            validate_comparison_dataset(ComparisonDataset(
                valid.training_rows, (ai,), valid.human_holdout_rows
            ))
        ai_unknown = ComparisonRow(
            "sample-0014", (0.4, 700, 52, -1),
            "reviewed_ai_annotation", "unknown",
        )
        validate_comparison_dataset(ComparisonDataset(
            valid.training_rows, (ai_unknown,), valid.human_holdout_rows
        ))

    def test_validation_rejects_non_numeric_bool_nonfinite_and_bad_bounds(self):
        valid = _dataset()
        invalid_rows = (
            (True, 10, 20, 1),
            (0, False, 20, 1),
            (0, 10, True, 1),
            (0, 10, 20, True),
            (0, float("nan"), 20, 1),
            (0, 10, float("inf"), 1),
            (-0.01, 10, 20, 1),
            (0, 10, -0.01, 1),
            (0, 10, 20, 1.01),
            (0, 10**400, 20, 1),
            (0, 2**53 + 1, 20, 1),
        )
        for invalid in invalid_rows:
            with self.subTest(row=invalid), self.assertRaises(ValueError):
                row = ComparisonRow(
                    "sample-0001", invalid, "manual_keyboard"
                )
                validate_comparison_dataset(ComparisonDataset(
                    (row,), (), ()
                ))

    def test_validation_rejects_non_tuple_rows_and_splits(self):
        row = ComparisonRow("sample-0001", [0, 20, 30, 1], "manual_keyboard")
        with self.assertRaisesRegex(ValueError, "tuple"):
            validate_comparison_dataset(ComparisonDataset((row,), (), ()))
        with self.assertRaisesRegex(ValueError, "tuple"):
            validate_comparison_dataset(ComparisonDataset([], (), ()))

    def test_overlap_uses_playstyle_float_coordinates(self):
        training = list(_manual_rows())
        training[0] = ComparisonRow(
            training[0].sample_id, (0.0, 0, -0.0, -1), "manual_keyboard"
        )
        holdout = (_holdout_row(
            sample_id="sample-0013", action=1, dx=-0.0, dy=0
        ),)
        with self.assertRaisesRegex(ValueError, "positions must not overlap"):
            validate_comparison_dataset(ComparisonDataset(
                tuple(training), (), holdout
            ))
        ai = ComparisonRow(
            "sample-0014", (0.5, 50.0, 60.0, 1),
            "reviewed_ai_annotation", "local",
        )
        ai_holdout = _holdout_row(
            "sample-0015", action=0, dx=50, dy=60.0
        )
        with self.assertRaisesRegex(ValueError, "positions must not overlap"):
            validate_comparison_dataset(ComparisonDataset(
                _manual_rows(), (ai,), (ai_holdout,)
            ))

    def test_large_finite_float_is_supported_as_unknown_not_a_guessed_zero(self):
        report = compare_learning_data(_dataset(holdout=(
            _holdout_row("sample-0013", 1, 1e308, 1e308),
        )))
        baseline = report.groups[0]
        self.assertEqual(baseline.status, "available")
        self.assertEqual(baseline.support_count, 0)
        self.assertEqual(baseline.correct_count, 0)
        self.assertEqual(baseline.incorrect_count, 0)
        self.assertEqual(baseline.unknown_count, 1)
        self.assertEqual(baseline.coverage, 0.0)
        self.assertIsNone(baseline.direction_accuracy)
        self.assertIsNone(baseline.magnitude_mae)
        self.assertIsNone(baseline.predictions[0].prediction)

    def test_insufficient_training_and_holdout_are_explicit(self):
        report = compare_learning_data(ComparisonDataset((), (), ()))
        self.assertEqual(report.status, "insufficient_data")
        self.assertIn("holdout", report.unavailable_reason)
        self.assertEqual(report.groups, ())
        report = compare_learning_data(_dataset(training=_manual_rows(11)))
        self.assertEqual(report.status, "insufficient_data")
        self.assertIn("12 rows", report.unavailable_reason)
        self.assertEqual(report.groups, ())
        one_action = tuple(
            ComparisonRow(
                row.sample_id, (*row.row[:3], 1), "manual_keyboard"
            )
            for row in _manual_rows()
        )
        report = compare_learning_data(_dataset(training=one_action))
        self.assertEqual(report.status, "insufficient_data")
        self.assertIn("distinct action", report.unavailable_reason)

    def test_absent_ai_sources_are_not_reported_as_zero_performance(self):
        report = compare_learning_data(_dataset())
        self.assertEqual(
            tuple(group.mode for group in report.groups),
            ("baseline", "local", "cloud", "unknown"),
        )
        baseline = report.groups[0]
        self.assertEqual(baseline.status, "available")
        self.assertEqual(baseline.holdout_count, 1)
        for group in report.groups[1:]:
            self.assertEqual(group.status, "no_ai_samples")
            self.assertEqual(group.ai_training_count, 0)
            self.assertEqual(group.predictions, ())
            self.assertEqual(group.support_count, None)
            self.assertEqual(group.correct_count, None)
            self.assertEqual(group.unknown_count, None)
            self.assertEqual(group.coverage, None)
            self.assertEqual(group.direction_accuracy, None)
            self.assertEqual(group.changed_count, None)
            self.assertEqual(group.improved_count, None)

    def test_holdout_answers_do_not_change_any_prediction(self):
        first = _dataset(holdout=(
            _holdout_row("sample-0013", -1, 1000, 40),
            _holdout_row("sample-0014", 0, 1000, 40),
        ))
        second = _dataset(holdout=(
            _holdout_row("sample-0013", 1, 1000, 40),
            _holdout_row("sample-0014", -1, 1000, 40),
        ))
        report_a = compare_learning_data(first)
        report_b = compare_learning_data(second)
        for group_a, group_b in zip(report_a.groups, report_b.groups):
            if group_a.status == "no_ai_samples":
                continue
            self.assertEqual(
                tuple(row.prediction for row in group_a.predictions),
                tuple(row.prediction for row in group_b.predictions),
            )

    def test_relative_timestamps_are_sorted_stably_across_training_partitions(self):
        manual = _manual_rows()
        reversed_manual = tuple(
            ComparisonRow(
                row.sample_id,
                (float(len(manual) - index) / 30, *row.row[1:]),
                row.source_category,
                row.ai_mode,
            )
            for index, row in enumerate(manual)
        )
        ai = tuple(
            ComparisonRow(
                f"sample-{index + 14:04d}",
                (index / 30, 750 + index * 8, 70 + index, (-1, 0, 1)[index]),
                "reviewed_ai_annotation",
                "local",
            )
            for index in range(3)
        )
        holdout = (_holdout_row("sample-0017"),)
        ordered = compare_learning_data(ComparisonDataset(
            manual, ai, holdout
        ))
        independently_timed = compare_learning_data(ComparisonDataset(
            reversed_manual, ai, holdout
        ))
        self.assertEqual(
            tuple(group.predictions for group in ordered.groups),
            tuple(group.predictions for group in independently_timed.groups),
        )

    def test_direction_and_continuous_magnitude_are_separate(self):
        training = tuple(
            ComparisonRow(
                f"sample-{index + 1:04d}",
                (index / 40, 400 + index * 7, 40 + index, float((-1, 0, 1)[index % 3])),
                "manual_keyboard",
            )
            for index in range(12)
        )
        ai = tuple(
            ComparisonRow(
                f"sample-{index + 13:04d}",
                (0.5 + index / 40, 800 + index * 7, 60 + index, float(0.5)),
                "reviewed_ai_annotation",
                "local",
            )
            for index in range(3)
        )
        holdout = (
            _holdout_row("sample-0016", 0.5, 807.5, 61.5),
            _holdout_row("sample-0017", 1, 808, 61.5),
            _holdout_row("sample-0018", 0.75, 809, 61.5),
        )
        report = compare_learning_data(ComparisonDataset(training, ai, holdout))
        local = report.groups[1]
        self.assertEqual(local.mode, "local")
        self.assertEqual(local.holdout_count, 3)
        self.assertEqual(local.correct_count + local.incorrect_count + local.unknown_count, 3)
        self.assertEqual(local.support_count, local.correct_count + local.incorrect_count)
        self.assertGreaterEqual(local.coverage, 0.0)
        self.assertLessEqual(local.coverage, 1.0)
        self.assertEqual(local.correct_count, 3)
        self.assertEqual(local.magnitude_error_count, 2)
        self.assertAlmostEqual(local.magnitude_mae, 0.125)
        self.assertEqual(
            local.improved_count + local.tied_count + local.regressed_count, 3
        )

    def test_unknown_ai_rows_only_affect_unknown_group(self):
        manual = _manual_rows()
        holdout = (_holdout_row(),)
        unknown = ComparisonRow(
            "sample-0014", (0.6, 750, 70, -1),
            "reviewed_ai_annotation", "unknown",
        )
        with_unknown = compare_learning_data(ComparisonDataset(
            manual, (unknown,), holdout
        ))
        without_ai = compare_learning_data(ComparisonDataset(
            manual, (), holdout
        ))
        self.assertEqual(with_unknown.groups[0].predictions, without_ai.groups[0].predictions)
        self.assertEqual(with_unknown.groups[1].status, "no_ai_samples")
        self.assertEqual(with_unknown.groups[2].status, "no_ai_samples")
        self.assertEqual(with_unknown.groups[3].status, "available")
        self.assertEqual(with_unknown.groups[3].ai_training_count, 1)

    def test_fixed_216_dataset_matrix_matches_reference_totals(self):
        totals = {
            mode: {"correct": 0, "incorrect": 0, "unknown": 0}
            for mode in ("baseline", "local", "cloud")
        }
        case_deltas = {
            mode: {"improved": 0, "tied": 0, "regressed": 0}
            for mode in ("local", "cloud")
        }
        rank_totals = {
            mode: {"improved": 0, "tied": 0, "regressed": 0}
            for mode in ("local", "cloud")
        }
        cases = 0
        for n in range(24):
            for signal in itertools.product((-1, 0, 1), repeat=2):
                dataset = _fixed_matrix_dataset(n, signal)
                report = compare_learning_data(dataset)
                self.assertEqual(report.status, "available")
                self.assertEqual(report.holdout_count, 24)
                by_mode = {group.mode: group for group in report.groups}
                self.assertEqual(by_mode["unknown"].status, "no_ai_samples")
                for mode in ("baseline", "local", "cloud"):
                    result = by_mode[mode]
                    self.assertEqual(result.status, "available")
                    self.assertEqual(
                        result.correct_count + result.incorrect_count + result.unknown_count,
                        24,
                    )
                    self.assertEqual(
                        result.support_count,
                        result.correct_count + result.incorrect_count,
                    )
                    for key in ("correct", "incorrect", "unknown"):
                        totals[mode][key] += getattr(
                            result, f"{key}_count"
                        )
                baseline = by_mode["baseline"]
                for mode in ("local", "cloud"):
                    result = by_mode[mode]
                    delta = result.correct_count - baseline.correct_count
                    case_deltas[mode][
                        "improved" if delta > 0 else "regressed" if delta < 0 else "tied"
                    ] += 1
                    for metric in ("improved", "tied", "regressed"):
                        rank_totals[mode][metric] += getattr(result, f"{metric}_count")
                    self.assertEqual(len(result.predictions), 24)
                    self.assertEqual(result.improved_count
                                     + result.tied_count
                                     + result.regressed_count, 24)
                cases += 1
        self.assertEqual(cases, 216)
        self.assertEqual(
            totals["baseline"], {"correct": 2301, "incorrect": 1578, "unknown": 1305}
        )
        self.assertEqual(
            totals["local"], {"correct": 2448, "incorrect": 1440, "unknown": 1296}
        )
        self.assertEqual(
            totals["cloud"], {"correct": 2448, "incorrect": 1440, "unknown": 1296}
        )
        self.assertEqual(
            case_deltas["local"], {"improved": 120, "tied": 24, "regressed": 72}
        )
        self.assertEqual(
            case_deltas["cloud"], {"improved": 72, "tied": 96, "regressed": 48}
        )
        for mode in ("local", "cloud"):
            self.assertEqual(sum(rank_totals[mode].values()), 216 * 24)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
