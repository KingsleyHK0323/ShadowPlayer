"""Synthetic offline tests for the source-isolated imitation candidate.

OpenAI-Codex_beta35_device_policy

OpenAI-Codex
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.learning.learning_comparison import ComparisonDataset, ComparisonRow
from shadowplayer_worker.perception.numeric_selection import (
    make_comparison_holdout,
    make_comparison_holdout_from_dataset,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.source_imitation import (
    compare_source_policies,
    prepare_source_policy,
)


def _example(index, source, dx, dy, action, *, completed=True, ai_mode=None):
    return ReviewedExample(
        f"sample-{index:04d}",
        ((index - 1) * 0.02, float(dx), float(dy), action),
        source,
        None,
        None,
        completed,
        ai_mode,
    )


def _policy(examples, *, trained=True):
    policy = PlayStyle()
    for item in examples:
        policy.record(*item.row)
    if trained:
        policy.train()
    return policy


def _keyboard_rows(start=1, *, y=80.0, count_per_side=6):
    result = []
    index = start
    for dx in (-36, -24, -12, 12, 24, 36):
        for _ in range(count_per_side):
            result.append(_example(index, "manual_keyboard", dx, y, -1 if dx < 0 else 1))
            index += 1
    return result


def _continuous_rows(source, start=1, *, y=80.0, actions=(-0.75, 0.65), repeats=6):
    result = []
    index = start
    for dx, action in zip((-36, -24, -12, 12, 24, 36),
                          (actions[0], actions[0], actions[0],
                           actions[1], actions[1], actions[1])):
        for _ in range(repeats):
            result.append(_example(index, source, dx, y, float(action)))
            index += 1
    return result


class SourceImitationTests(unittest.TestCase):
    def test_source_filter_prevents_cross_device_label_interference(self):
        pointer = _continuous_rows("manual_pointer", 1, actions=(0.75, 0.85))
        pointer_only = tuple(pointer)
        controller = [
            _example(37 + offset, "manual_game_controller", item.row[1], item.row[2],
                     -0.6 if item.row[1] < 0 else -0.8)
            for offset, item in enumerate(pointer)
        ]
        controller[0] = replace(
            controller[0],
            row=(controller[0].row[0], 700.0, 500.0, controller[0].row[3]),
        )
        keyboard = _keyboard_rows(start=73, count_per_side=2)
        all_rows = tuple(pointer + controller + keyboard)
        base = _policy(all_rows)
        pointer_only_plan = prepare_source_policy(
            _policy(pointer_only), pointer_only, source_category="manual_pointer"
        )

        pointer_plan = prepare_source_policy(
            base, all_rows, source_category="manual_pointer"
        )
        controller_plan = prepare_source_policy(
            base, all_rows, source_category="manual_game_controller"
        )
        keyboard_plan = prepare_source_policy(
            base, all_rows, source_category="manual_keyboard"
        )

        self.assertTrue(pointer_only_plan.ready)
        self.assertTrue(pointer_plan.ready)
        self.assertTrue(controller_plan.ready)
        self.assertTrue(keyboard_plan.ready)
        self.assertEqual(pointer_plan.eligible_count, 36)
        self.assertEqual(controller_plan.eligible_count, 35)
        self.assertEqual(keyboard_plan.eligible_count, 12)
        self.assertEqual(pointer_plan.exclusion_counts[1], ("different_source", 48))
        self.assertEqual(dict(controller_plan.exclusion_counts)["out_of_canvas"], 1)
        pointer_prediction = pointer_plan.policy.predict_supported_with_reason(24, 80)
        self.assertEqual(pointer_prediction[1], "supported")
        self.assertIs(type(pointer_prediction[0]), float)
        self.assertAlmostEqual(pointer_prediction[0], 0.85)
        self.assertEqual(
            pointer_prediction,
            pointer_only_plan.policy.predict_supported_with_reason(24, 80),
        )
        controller_prediction = controller_plan.policy.predict_supported_with_reason(24, 80)
        self.assertEqual(controller_prediction[1], "supported")
        self.assertIs(type(controller_prediction[0]), float)
        self.assertAlmostEqual(controller_prediction[0], -0.8)
        keyboard_prediction = keyboard_plan.policy.predict_supported_with_reason(24, 80)
        self.assertEqual(keyboard_prediction, (1, "supported"))
        self.assertIs(type(keyboard_prediction[0]), int)

    def test_old_package_unknown_and_incomplete_rows_are_excluded(self):
        complete = _keyboard_rows(count_per_side=2)
        # Keep twelve completed keyboard rows while adding rows like old imports and pauses.
        complete = complete[:12]
        extra = (
            _example(13, "unknown", 0, 80, 0.25, completed=None),
            _example(14, "mixed", 0, 80, -0.5, completed=True),
            _example(15, "reviewed_ai_annotation", 0, 80, 0.75,
                     completed=None, ai_mode="local"),
            _example(16, "manual_keyboard", 12, 80, 1, completed=False),
            _example(17, "manual_keyboard", -12, 80, -1, completed=None),
        )
        examples = tuple(complete) + extra
        base = _policy(examples)

        plan = prepare_source_policy(
            base, examples, source_category="manual_keyboard"
        )

        self.assertTrue(plan.ready)
        self.assertEqual(plan.eligible_count, 12)
        self.assertEqual(plan.eligible_ids, tuple(item.example_id for item in complete))
        self.assertEqual(plan.exclusion_counts, (
            ("comparison_holdout", 0),
            ("different_source", 3),
            ("round_not_completed", 2),
            ("wrong_action_type", 0),
            ("out_of_canvas", 0),
        ))

    def test_keyboard_requires_int_and_continuous_sources_require_float(self):
        keyboard = _keyboard_rows(count_per_side=2)[:12]
        keyboard[0] = replace(
            keyboard[0], row=(*keyboard[0].row[:3], float(keyboard[0].row[3]))
        )
        keyboard_base = _policy(tuple(keyboard))
        keyboard_plan = prepare_source_policy(
            keyboard_base, tuple(keyboard), source_category="manual_keyboard"
        )
        self.assertFalse(keyboard_plan.ready)
        self.assertEqual(keyboard_plan.reason, "insufficient_samples")
        self.assertEqual(keyboard_plan.eligible_count, 11)
        self.assertEqual(dict(keyboard_plan.exclusion_counts)["wrong_action_type"], 1)

        pointer = _continuous_rows("manual_pointer", actions=(-0.7, 0.7), repeats=2)
        pointer[0] = replace(pointer[0], row=(*pointer[0].row[:3], 0))
        pointer_base = _policy(tuple(pointer))
        pointer_plan = prepare_source_policy(
            pointer_base, tuple(pointer), source_category="manual_pointer"
        )
        self.assertFalse(pointer_plan.ready)
        self.assertEqual(pointer_plan.reason, "insufficient_samples")
        self.assertEqual(pointer_plan.eligible_count, 11)
        self.assertEqual(dict(pointer_plan.exclusion_counts)["wrong_action_type"], 1)

    def test_direction_reversal_and_continuous_zero_are_observed(self):
        examples = []
        index = 1
        for y, action in ((40, -0.7), (80, 0.0), (120, 0.6), (160, 0.35)):
            for dx in (-12, 0, 12):
                examples.append(_example(index, "manual_pointer", dx, y, float(action)))
                index += 1
        examples = tuple(examples)
        plan = prepare_source_policy(
            _policy(examples), examples, source_category="manual_pointer"
        )

        self.assertTrue(plan.ready)
        negative, negative_reason = plan.policy.predict_supported_with_reason(0, 40)
        positive, positive_reason = plan.policy.predict_supported_with_reason(0, 120)
        self.assertEqual(negative_reason, "supported")
        self.assertEqual(positive_reason, "supported")
        self.assertAlmostEqual(negative, -0.7)
        self.assertAlmostEqual(positive, 0.6)
        neutral, reason = plan.policy.predict_supported_with_reason(0, 80)
        self.assertEqual((neutral, reason), (0.0, "supported"))
        self.assertIs(type(neutral), float)
        self.assertEqual(plan.policy.predict_supported_with_reason(40, 80), (None, "out_of_range"))

    def test_in_range_but_unsupported_position_abstains(self):
        examples = []
        index = 1
        for dx, dy, action in (
            (-100, 40, -0.8), (-100, 40, -0.7), (-100, 40, -0.6),
            (-100, 200, 0.2), (-100, 200, 0.3), (-100, 200, 0.4),
            (100, 40, 0.5), (100, 40, 0.6), (100, 40, 0.7),
            (100, 200, -0.2), (100, 200, -0.3), (100, 200, -0.4),
        ):
            examples.append(_example(index, "manual_game_controller", dx, dy, float(action)))
            index += 1
        examples = tuple(examples)
        plan = prepare_source_policy(
            _policy(examples), examples, source_category="manual_game_controller"
        )

        self.assertTrue(plan.ready)
        self.assertEqual(
            plan.policy.predict_supported_with_reason(0, 120),
            (None, "insufficient_support"),
        )

    def test_same_pose_opposed_strong_actions_stop_with_conflict_reason(self):
        examples = tuple(
            _example(index, "manual_pointer", 10, 80, float(action))
            for index, action in enumerate([-0.9] * 6 + [0.9] * 6, start=1)
        )
        plan = prepare_source_policy(
            _policy(examples), examples, source_category="manual_pointer"
        )

        self.assertTrue(plan.ready)
        self.assertEqual(
            plan.policy.predict_supported_with_reason(10, 80),
            (None, "conflicting_actions"),
        )

    def test_selected_position_excludes_every_source_row_at_that_pose(self):
        examples = []
        index = 1
        for dx, action in ((-40, -0.7), (-20, -0.6), (0, 0.0), (20, 0.6), (40, 0.7)):
            for _ in range(3):
                examples.append(_example(index, "manual_game_controller", dx, 80, float(action)))
                index += 1
        examples.append(_example(index, "manual_keyboard", 0, 80, 1))
        examples = tuple(examples)
        selected = next(item.example_id for item in examples if item.row[1] == 0)
        holdout = make_comparison_holdout(examples, (selected,))
        base = _policy(examples)

        plan = prepare_source_policy(
            base,
            examples,
            source_category="manual_game_controller",
            holdout=holdout,
        )

        held_pose_ids = tuple(item.example_id for item in examples if item.row[1] == 0)
        self.assertTrue(plan.ready)
        self.assertEqual(plan.eligible_count, 12)
        self.assertEqual(plan.excluded_count, 4)
        self.assertTrue(set(held_pose_ids).isdisjoint(plan.eligible_ids))
        self.assertEqual(dict(plan.exclusion_counts)["comparison_holdout"], 4)

    def test_holdout_label_changes_do_not_change_candidate_fit_or_prediction(self):
        first = []
        second = []
        index = 1
        for dx, action in ((-40, -0.7), (-20, -0.6), (0, 0.0), (20, 0.6), (40, 0.7)):
            for repeat in range(3):
                label = float(action)
                first.append(_example(index, "manual_pointer", dx, 80, label))
                changed = 0.9 if dx == 0 else label
                second.append(_example(index, "manual_pointer", dx, 80, changed))
                index += 1
        first, second = tuple(first), tuple(second)
        selected = next(item.example_id for item in first if item.row[1] == 0)
        first_holdout = make_comparison_holdout(first, (selected,))
        second_holdout = make_comparison_holdout(second, (selected,))
        first_plan = prepare_source_policy(
            _policy(first), first, source_category="manual_pointer", holdout=first_holdout
        )
        second_plan = prepare_source_policy(
            _policy(second), second, source_category="manual_pointer", holdout=second_holdout
        )

        self.assertEqual(first_plan.eligible_ids, second_plan.eligible_ids)
        self.assertEqual(first_plan.policy._samples, second_plan.policy._samples)
        self.assertEqual(
            first_plan.policy.predict_supported_with_reason(-20, 80),
            second_plan.policy.predict_supported_with_reason(-20, 80),
        )

    def test_comparison_scores_only_selected_ids_not_extra_same_pose_rows(self):
        examples = []
        index = 1
        for dx, action in ((-40, 0.4), (-20, 0.5), (0, 0.6), (20, 0.7), (40, 0.8)):
            for _ in range(3):
                examples.append(_example(index, "manual_pointer", dx, 80, float(action)))
                index += 1
        examples = tuple(examples)
        selected = next(item.example_id for item in examples if item.row[1] == 0)
        holdout = make_comparison_holdout(examples, (selected,))
        report = compare_source_policies(
            _policy(examples), examples,
            source_category="manual_pointer", holdout=holdout,
        )

        self.assertEqual(report.status, "available")
        self.assertEqual(report.holdout_count, 1)
        for metrics in report.strategies:
            self.assertEqual(metrics.training_count, 12)
            self.assertEqual(tuple(row.sample_id for row in metrics.predictions), (selected,))

    def test_external_holdout_without_selected_ids_excludes_but_cannot_score(self):
        examples = []
        index = 1
        for dx, action in ((-40, -0.7), (-20, -0.6), (0, 0.0), (20, 0.6), (40, 0.7)):
            for _ in range(3):
                examples.append(_example(index, "manual_pointer", dx, 80, float(action)))
                index += 1
        examples = tuple(examples)
        external_dataset = ComparisonDataset(
            training_rows=(),
            reviewed_ai_rows=(),
            human_holdout_rows=(
                ComparisonRow("sample-0001", (0.0, 0.0, 80.0, 0.5), "manual_pointer"),
            ),
        )
        holdout = make_comparison_holdout_from_dataset(external_dataset)
        base = _policy(examples)

        plan = prepare_source_policy(
            base, examples, source_category="manual_pointer", holdout=holdout
        )
        report = compare_source_policies(
            base, examples, source_category="manual_pointer", holdout=holdout
        )

        self.assertTrue(plan.ready)
        self.assertEqual(plan.eligible_count, 12)
        self.assertEqual(dict(plan.exclusion_counts)["comparison_holdout"], 3)
        self.assertEqual(report.status, "unavailable")
        self.assertEqual(report.reason, "holdout_has_no_selected_ids")

    def test_changed_ledger_holdout_is_excluded_but_comparison_is_unavailable(self):
        examples = []
        index = 1
        for dx, action in ((-40, -0.7), (-20, -0.6), (0, 0.0), (20, 0.6), (40, 0.7)):
            for _ in range(3):
                examples.append(_example(index, "manual_pointer", dx, 80, float(action)))
                index += 1
        original = tuple(examples)
        selected = next(item.example_id for item in original if item.row[1] == 0)
        holdout = make_comparison_holdout(original, (selected,))
        changed = list(original)
        changed[0] = replace(
            changed[0], row=(changed[0].row[0], changed[0].row[1],
                             changed[0].row[2], -0.8)
        )
        changed = tuple(changed)
        base = _policy(changed)

        plan = prepare_source_policy(
            base, changed, source_category="manual_pointer", holdout=holdout
        )
        report = compare_source_policies(
            base, changed, source_category="manual_pointer", holdout=holdout
        )

        self.assertTrue(plan.ready)
        self.assertEqual(plan.eligible_count, 12)
        self.assertEqual(dict(plan.exclusion_counts)["comparison_holdout"], 3)
        self.assertEqual(report.status, "unavailable")
        self.assertEqual(report.reason, "holdout_identity_mismatch")

    def test_signal_catch_canvas_edges_are_inclusive_and_outside_rows_are_excluded(self):
        examples = list(_continuous_rows(
            "manual_pointer", actions=(-0.7, 0.7), repeats=2
        ))
        examples[0] = replace(
            examples[0], row=(examples[0].row[0], 480.0, 300.0, examples[0].row[3])
        )
        examples.append(_example(13, "manual_pointer", 481, 80, 0.8))
        examples = tuple(examples)
        plan = prepare_source_policy(
            _policy(examples), examples, source_category="manual_pointer"
        )

        self.assertTrue(plan.ready)
        self.assertEqual(plan.eligible_count, 12)
        self.assertEqual(dict(plan.exclusion_counts)["out_of_canvas"], 1)
        self.assertEqual(
            plan.policy.predict_supported_with_reason(480, 300),
            (None, "insufficient_support"),
        )
        for position in ((481, 300), (480, 301)):
            with self.subTest(position=position):
                with self.assertRaises(ValueError):
                    plan.policy.predict_supported_with_reason(*position)

    def test_comparison_uses_shared_holdout_and_explicit_error_denominators(self):
        examples = []
        index = 1
        for dx, action in ((-40, 0.4), (-30, 0.5), (-20, 0.4),
                           (20, 0.8), (30, 0.7), (40, 0.8)):
            for _ in range(2):
                examples.append(_example(index, "manual_pointer", dx, 80, float(action)))
                index += 1
        for _ in range(3):
            examples.append(_example(index, "manual_pointer", 0, 80, 0.65))
            index += 1
        examples = tuple(examples)
        selected = next(item.example_id for item in examples if item.row[1] == 0)
        holdout = make_comparison_holdout(examples, (selected,))

        report = compare_source_policies(
            _policy(examples),
            examples,
            source_category="manual_pointer",
            holdout=holdout,
        )

        self.assertEqual(report.status, "available")
        self.assertEqual(report.holdout_count, 1)
        self.assertEqual(report.common_float_prediction_count, 1)
        self.assertEqual(
            tuple(item.strategy for item in report.strategies),
            ("legacy_mixed", "legacy_source", "source_adaptive"),
        )
        for metrics in report.strategies:
            with self.subTest(strategy=metrics.strategy):
                self.assertEqual(metrics.status, "available")
                self.assertEqual(metrics.training_count, 12)
                self.assertEqual(metrics.holdout_count, 1)
                self.assertEqual(metrics.direction_denominator, 1)
                self.assertEqual(
                    metrics.correct_count + metrics.incorrect_count + metrics.unknown_count,
                    1,
                )
                self.assertEqual(metrics.value_error_denominator, 1)
                self.assertEqual(metrics.magnitude_error_denominator, 1)
                self.assertEqual(metrics.value_error_count, 1)
                self.assertEqual(metrics.magnitude_error_count, 1)
                self.assertEqual(metrics.value_error_mae_denominator, 1)
                self.assertEqual(metrics.magnitude_error_mae_denominator, 1)
                self.assertEqual(metrics.common_value_error_denominator, 1)
                self.assertEqual(metrics.common_magnitude_error_denominator, 1)
                self.assertEqual(
                    tuple(row.sample_id for row in metrics.predictions), (selected,)
                )
                self.assertTrue(all(type(row.prediction) is float
                                    for row in metrics.predictions))
                for row in metrics.predictions:
                    self.assertAlmostEqual(
                        row.absolute_value_error,
                        abs(row.prediction - row.expected_action),
                    )
                    self.assertAlmostEqual(
                        row.absolute_magnitude_error,
                        abs(abs(row.prediction) - abs(row.expected_action)),
                    )

    def test_insufficient_source_data_has_reason_and_needs_no_holdout(self):
        keyboard = _keyboard_rows(count_per_side=2)[:11]
        extra = (_example(12, "manual_pointer", 50, 100, 0.5),)
        examples = tuple(keyboard) + extra
        plan = prepare_source_policy(
            _policy(examples), examples, source_category="manual_keyboard"
        )

        self.assertFalse(plan.ready)
        self.assertEqual(plan.reason, "insufficient_samples")
        self.assertEqual(plan.eligible_count, 11)
        self.assertIsNone(plan.policy)

    def test_untrained_playstyle_never_publishes_a_candidate_policy(self):
        examples = tuple(_keyboard_rows(count_per_side=2)[:12])
        plan = prepare_source_policy(
            _policy(examples, trained=False), examples,
            source_category="manual_keyboard",
        )

        self.assertFalse(plan.ready)
        self.assertEqual(plan.reason, "play_style_untrained")
        self.assertEqual(plan.eligible_count, 12)
        self.assertIsNone(plan.policy)

    def test_invalid_source_queries_and_misaligned_ledgers_are_rejected(self):
        examples = tuple(_keyboard_rows(count_per_side=2)[:12])
        base = _policy(examples)
        plan = prepare_source_policy(base, examples, source_category="manual_keyboard")
        for dx, dy in ((True, 80), (0, -1), (float("nan"), 80),
                       (0, float("inf")), (1_000_001, 80)):
            with self.subTest(position=(dx, dy)):
                with self.assertRaises(ValueError):
                    plan.policy.predict_supported_with_reason(dx, dy)
        with self.assertRaises(ValueError):
            prepare_source_policy(base, examples[:-1], source_category="manual_keyboard")
        with self.assertRaises(ValueError):
            prepare_source_policy(base, examples, source_category="mixed")

    def test_tampered_holdout_seal_is_rejected(self):
        examples = tuple(_continuous_rows("manual_pointer", actions=(-0.7, 0.7), repeats=2))
        holdout = make_comparison_holdout(examples, (examples[0].example_id,))
        tampered = replace(holdout, seal=b"\x00" * 32)
        with self.assertRaises(ValueError):
            prepare_source_policy(
                _policy(examples), examples,
                source_category="manual_pointer",
                holdout=tampered,
            )


if __name__ == "__main__":
    unittest.main()
