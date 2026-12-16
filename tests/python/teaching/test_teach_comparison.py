"""Offline regressions for pending Teach-round comparisons.

OpenAI-Codex_beta_teach_compare
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
from shadowplayer_worker.teaching.teach_comparison import (
    TEACH_COMPARISON_SCHEMA,
    StaleTeachComparisonError,
    TeachComparisonCancelled,
    compare_teach_round,
)
from shadowplayer_worker.teaching.teach_rounds import RoundState, TeachRoundOutcome


def _state(rows=(), *, revision=0, sources="manual_keyboard", temporal=None,
           temporal_segments=(), predictor=None):
    rows = tuple(tuple(row) for row in rows)
    policy = PlayStyle()
    for row in rows:
        policy.record(*row)
    if rows:
        policy.train()
    if type(sources) is str:
        sample_sources = (sources,) * len(rows)
    else:
        sample_sources = tuple(sources)
    temporal_indices = tuple(range(len(rows))) if temporal is not None else ()
    examples = examples_from_rows(
        policy.recorded_samples(), sample_sources,
        temporal_indices, temporal_segments,
    )
    if predictor is not None:
        policy.predict_supported_with_reason = predictor
    return RoundState(revision, policy, temporal, examples)


def _outcome(rows, *, round_id=1, base_revision=0, sources=None,
             completed=True, reason="complete"):
    rows = tuple(tuple(row) for row in rows)
    if sources is None:
        sources = ("manual_keyboard",) * len(rows)
    return TeachRoundOutcome(
        round_id, base_revision, rows, tuple(sources), completed, reason, (),
    )


def _history(count=12):
    actions = (-1, 0, 1)
    return tuple(
        (index / 30, 20.0 if index < count // 2 else -20.0,
         50.0, actions[index % len(actions)])
        for index in range(count)
    )


def _stationary_demonstrations():
    rows = []
    segments = []
    timestamp = 0.0
    for segment, dx in enumerate((-80, -64, -48, -32, -16, 0, 16, 32, 48, 64, 80)):
        action = 0 if dx == 0 else (-1 if dx < 0 else 1)
        for _ in range(3):
            rows.append((timestamp, dx, 50, action))
            segments.append(segment)
            timestamp += 1 / 30
    return tuple(rows), tuple(segments)


class TeachComparisonTests(unittest.TestCase):
    def test_schema_is_frozen_and_report_has_all_three_strategies(self):
        state = RoundState(0, PlayStyle(), None, ())
        report = compare_teach_round(
            state, _outcome(((0.0, 0.0, 50.0, 0),)),
        )

        self.assertEqual(TEACH_COMPARISON_SCHEMA, "shadowplayer-teach-comparison/1")
        self.assertEqual(report.schema, TEACH_COMPARISON_SCHEMA)
        self.assertEqual(report.rows[0].row_number, 1)
        self.assertEqual(report.play_style_status, "unavailable")
        self.assertEqual(report.temporal_status, "unavailable")
        self.assertEqual(report.rows[0].play_style.reason_code, "untrained")
        self.assertEqual(report.rows[0].temporal.reason_code, "unavailable_model")
        self.assertEqual(report.rows[0].fixed_dx_rule.reason_code, "fixed_rule")
        self.assertEqual(report.rows[0].fixed_dx_rule.prediction, 0)
        self.assertEqual(len(report.summaries), 21)
        with self.assertRaises((AttributeError, TypeError)):
            report.rows[0].row_number = 2

    def test_predictions_do_not_depend_on_pending_labels_or_mutate_the_state(self):
        def predictor(dx, _dy):
            if dx == 100:
                return None, "insufficient_support"
            return (-1 if dx < 0 else 1), "supported"

        group_history = tuple(
            (index / 30, 20.0, 50.0, (-1, 0, 1)[index % 3])
            for index in range(12)
        )
        state = _state(group_history, predictor=predictor)
        original_rows = state.play_style.recorded_samples()
        original_model = tuple(state.play_style.trained_samples())
        first = _outcome((
            (0.0, 20.0, 50.0, -1),
            (0.03, -20.0, 50.0, 1),
            (0.06, 100.0, 50.0, 0),
        ))
        changed_labels = _outcome((
            (0.0, 20.0, 50.0, 1),
            (0.03, -20.0, 50.0, -1),
            (0.06, 100.0, 50.0, 1),
        ))

        left = compare_teach_round(state, first)
        right = compare_teach_round(state, changed_labels)

        self.assertEqual(
            tuple(row.play_style.prediction for row in left.rows),
            tuple(row.play_style.prediction for row in right.rows),
        )
        self.assertEqual(
            tuple(row.temporal.prediction for row in left.rows),
            tuple(row.temporal.prediction for row in right.rows),
        )
        self.assertEqual(
            tuple(row.fixed_dx_rule.prediction for row in left.rows),
            tuple(row.fixed_dx_rule.prediction for row in right.rows),
        )
        self.assertNotEqual(
            tuple(row.demonstrated_action for row in left.rows),
            tuple(row.demonstrated_action for row in right.rows),
        )
        self.assertEqual(state.play_style.recorded_samples(), original_rows)
        self.assertEqual(state.play_style.trained_samples(), original_model)
        self.assertEqual(left.rows[2].play_style.reason_code, "insufficient_support")
        self.assertIsNone(left.rows[2].play_style.prediction)

    def test_group_denominators_pause_turn_and_empty_source_groups(self):
        def predictor(dx, _dy):
            if dx > 9:
                return 1, "supported"
            if dx < -9:
                return -1, "supported"
            return 0, "supported"

        group_history = tuple(
            (index / 30, 20.0, 50.0, (-1, 0, 1)[index % 3])
            for index in range(12)
        )
        state = _state(group_history, predictor=predictor)
        pending = _outcome((
            (0.0, 20.0, 50.0, -1),
            (0.03, -20.0, 50.0, 1),
            (0.06, 0.0, 50.0, 0),
            (0.09, -20.0, 50.0, -1),
            (0.12, 20.0, 50.0, 1),
            (0.25, -20.0, 50.0, -1),
        ), sources=(
            "manual_keyboard", "manual_keyboard", "manual_keyboard",
            "manual_pointer", "manual_pointer", "manual_pointer",
        ))

        report = compare_teach_round(state, pending)
        all_rule = next(
            item for item in report.summaries
            if item.strategy == "fixed_dx_rule" and item.partition == "all"
        )
        keyboard_rule = next(
            item for item in report.summaries
            if item.strategy == "fixed_dx_rule" and item.source_category == "manual_keyboard"
        )
        pointer_rule = next(
            item for item in report.summaries
            if item.strategy == "fixed_dx_rule" and item.source_category == "manual_pointer"
        )
        controller_rule = next(
            item for item in report.summaries
            if item.strategy == "fixed_dx_rule" and item.source_category == "manual_game_controller"
        )
        seen_rule = next(
            item for item in report.summaries
            if item.strategy == "fixed_dx_rule" and item.partition == "seen"
        )

        self.assertEqual(all_rule.denominator, 6)
        self.assertEqual(all_rule.demonstrated_pause_count, 1)
        self.assertEqual(all_rule.demonstrated_turn_count, 2)
        self.assertEqual(all_rule.predicted_pause_count, 1)
        self.assertEqual(all_rule.predicted_turn_count, 2)
        self.assertEqual(keyboard_rule.denominator, 3)
        self.assertEqual(keyboard_rule.demonstrated_turn_count, 1)
        self.assertEqual(pointer_rule.demonstrated_turn_count, 1)
        self.assertEqual(controller_rule.denominator, 0)
        self.assertIsNone(controller_rule.coverage)
        self.assertIsNone(controller_rule.direction_accuracy)
        self.assertEqual(seen_rule.denominator, 2)
        self.assertEqual(seen_rule.demonstrated_turn_count, 0)
        self.assertEqual(report.rows[1].last_nonzero_demonstrated_direction, -1)
        self.assertTrue(report.rows[1].demonstrated_turn)
        self.assertTrue(report.rows[2].is_zero_action)
        self.assertIsNone(report.rows[3].last_nonzero_demonstrated_direction)
        self.assertTrue(report.rows[4].demonstrated_turn)
        self.assertFalse(report.rows[5].demonstrated_turn)

    def test_accuracy_uses_full_denominator_and_unknown_is_not_zero(self):
        def predictor(dx, _dy):
            if dx == 20:
                return -1, "supported"
            if dx == -20:
                return -1, "supported"
            return None, "insufficient_support"

        state = _state(_history(), predictor=predictor)
        report = compare_teach_round(state, _outcome((
            (0.0, 20.0, 50.0, -1),
            (0.03, -20.0, 50.0, 1),
            (0.06, 100.0, 50.0, 0),
        )))
        summary = next(
            item for item in report.summaries
            if item.strategy == "play_style" and item.partition == "all"
        )

        self.assertEqual(summary.model_status, "ready")
        self.assertEqual(summary.denominator, 3)
        self.assertEqual(summary.predicted_count, 2)
        self.assertEqual(summary.direction_match_count, 1)
        self.assertEqual(summary.direction_mismatch_count, 1)
        self.assertEqual(summary.unknown_count, 1)
        self.assertEqual(summary.unavailable_count, 0)
        self.assertAlmostEqual(summary.coverage, 2 / 3)
        self.assertAlmostEqual(summary.direction_accuracy, 1 / 3)
        unavailable = next(
            item for item in report.summaries
            if item.strategy == "temporal_imitation" and item.partition == "all"
        )
        self.assertEqual(unavailable.unavailable_count, 3)
        self.assertEqual(unavailable.unknown_count, 0)
        self.assertIsNone(unavailable.coverage)
        self.assertIsNone(unavailable.direction_accuracy)

    def test_temporal_copy_resets_at_gaps_and_sources_without_mutating_runtime(self):
        rows, segments = _stationary_demonstrations()
        temporal = TemporalImitation.fit(rows, segments)
        temporal.observe(300.0, 0.0, 50.0)
        before_runtime = (temporal._last_observation, temporal._expired)
        state = _state(rows, temporal=temporal, temporal_segments=segments)
        pending = _outcome((
            (0.0, 16.0, 50.0, 1),
            (0.05, 32.0, 50.0, -1),
            (0.20, -16.0, 50.0, 0),
            (0.225, -32.0, 50.0, 1),
            (0.25, 0.0, 50.0, -1),
        ), sources=(
            "manual_keyboard", "manual_keyboard", "manual_pointer",
            "manual_pointer", "manual_keyboard",
        ))

        report = compare_teach_round(state, pending)

        self.assertEqual(report.temporal_status, "ready")
        self.assertEqual(report.rows[0].temporal.temporal_context, "first_frame")
        self.assertEqual(report.rows[1].temporal.temporal_context, "continuous")
        self.assertEqual(report.rows[2].temporal.temporal_context, "gap_reset")
        self.assertEqual(report.rows[2].temporal.reason_code, "time_gap")
        self.assertIsNone(report.rows[2].temporal.prediction)
        self.assertEqual(report.rows[3].temporal.temporal_context, "first_frame")
        self.assertEqual(report.rows[4].temporal.temporal_context, "source_reset")
        self.assertEqual((temporal._last_observation, temporal._expired), before_runtime)

    def test_float_magnitude_error_requires_two_float_values(self):
        float_history = tuple(
            (index / 30, 20.0, 50.0, (-0.8 if index % 2 else 0.7))
            for index in range(12)
        )

        def predictor(_dx, _dy):
            return 0.25, "supported"

        state = _state(float_history, predictor=predictor)
        report = compare_teach_round(state, _outcome((
            (0.0, 20.0, 50.0, 0.75),
            (0.03, 20.0, 50.0, 1),
        )))
        all_play_style = next(
            item for item in report.summaries
            if item.strategy == "play_style" and item.partition == "all"
        )

        self.assertEqual(all_play_style.float_magnitude_error_count, 1)
        self.assertAlmostEqual(all_play_style.float_magnitude_mae, 0.5)
        self.assertAlmostEqual(report.rows[0].play_style.absolute_magnitude_error, 0.5)
        self.assertIsNone(report.rows[1].play_style.absolute_magnitude_error)

    def test_stale_incomplete_empty_append_plan_and_invalid_sources_reject(self):
        state = RoundState(0, PlayStyle(), None, ())
        valid = _outcome(((0.0, 0.0, 50.0, 0),))
        with self.assertRaises(StaleTeachComparisonError):
            compare_teach_round(state, replace(valid, base_revision=1))
        with self.assertRaises(ValueError):
            compare_teach_round(state, replace(valid, completed=False, reason="stop"))
        with self.assertRaises(ValueError):
            compare_teach_round(state, _outcome(()))
        with self.assertRaises(ValueError):
            compare_teach_round(state, replace(valid, sample_sources=("unknown",)))
        with self.assertRaises(ValueError):
            compare_teach_round(state, object())

    def test_cancellation_is_cooperative_and_returns_no_partial_report(self):
        state = RoundState(0, PlayStyle(), None, ())
        pending = _outcome(tuple(
            (index / 30, float(index), 50.0, index % 3 - 1)
            for index in range(12)
        ))
        checks = 0

        def cancel_after_first_prediction():
            nonlocal checks
            checks += 1
            return checks >= 5

        with self.assertRaises(TeachComparisonCancelled):
            compare_teach_round(state, pending, cancelled=cancel_after_first_prediction)
        with self.assertRaises(ValueError):
            compare_teach_round(state, pending, cancelled=lambda: 1)
        with self.assertRaises(ValueError):
            compare_teach_round(state, pending, cancelled=True)

    def test_capacity_is_per_input_and_does_not_block_read_only_comparison(self):
        rows = tuple(
            (index / 1000, float(index % 101 - 50), 50.0, (-1, 0, 1)[index % 3])
            for index in range(2048)
        )
        state = _state(rows)
        pending_rows = tuple(
            (index / 1000, float(index % 101 - 50), 50.0, (-1, 0, 1)[index % 3])
            for index in range(2048)
        )
        pending = _outcome(pending_rows, base_revision=0)

        report = compare_teach_round(state, pending)

        self.assertEqual(len(state.examples), 2048)
        self.assertEqual(report.row_count, 2048)
        too_many = _outcome(tuple(
            (index / 1000, 0.0, 50.0, (-1, 0, 1)[index % 3])
            for index in range(2049)
        ))
        with self.assertRaises(ValueError):
            compare_teach_round(RoundState(0, PlayStyle(), None, ()), too_many)


class FilteredComparisonTests(unittest.TestCase):
    def test_explicit_segment_primes_first_point_without_crossing_the_gap(self):
        from unittest.mock import patch
        training, segments = _stationary_demonstrations()
        temporal = TemporalImitation.fit(training, segments)
        state = _state(training, temporal=temporal, temporal_segments=segments)
        pending_rows = tuple(
            (i * 0.025, dx, 50.0 - i * 0.01, -1 if dx < 0 else 1)
            for i, dx in enumerate((20, 24, 28, 32, -20, -24, -28, -32))
        )
        pending = replace(_outcome(pending_rows), omitted_count=1, segment_starts=(0, 4))
        original_observe = TemporalImitation.observe
        seen = []
        def trace(policy, timestamp, dx, dy):
            seen.append((timestamp, policy._last_observation))
            return original_observe(policy, timestamp, dx, dy)
        with patch.object(TemporalImitation, "observe", trace):
            report = compare_teach_round(state, pending)
        self.assertEqual(report.rows[4].temporal.temporal_context, "gap_reset")
        self.assertIsNone(report.rows[4].temporal.prediction)
        self.assertEqual(report.rows[5].temporal.temporal_context, "continuous")
        self.assertIsNone(seen[4][1])
        self.assertEqual(seen[5][1], pending_rows[4][:3])
        for start, end in ((0, 4), (4, 8)):
            separate = TemporalImitation.from_dict(temporal.to_dict())
            for index in range(start, end):
                timestamp, dx, dy, _label = pending_rows[index]
                prediction = separate.observe(timestamp, dx, dy)
                if index != start:
                    self.assertEqual(report.rows[index].temporal.prediction, prediction)

    def test_explicit_gap_resets_temporal_and_turns(self):
        rows = tuple((i * 0.025, float(i), 50.0, -1 if i < 12 else 1)
                     for i in range(24))
        state = _state(rows, temporal=TemporalImitation.fit(rows))
        pending = replace(_outcome(rows), base_revision=state.revision,
                          omitted_count=1, segment_starts=(0, 12))
        result = compare_teach_round(state, pending)
        self.assertEqual(result.rows[12].temporal.temporal_context, "gap_reset")
        self.assertFalse(result.rows[12].demonstrated_turn)

class TimingComparisonTests(unittest.TestCase):
    def compare(self, demo, prediction, *, sources=None, starts=()):
        state = _state(_history(), predictor=lambda dx, _dy: (
            (None, "insufficient_support") if prediction[int(dx)] is None
            else (prediction[int(dx)], "supported")
        ))
        rows = tuple((i * 0.02, float(i), 50.0, action) for i, action in enumerate(demo))
        outcome = _outcome(rows, sources=sources)
        if starts:
            outcome = replace(outcome, omitted_count=len(starts) - 1, segment_starts=starts)
        return compare_teach_round(state, outcome)

    def test_equal_totals_shifted_events_are_not_exact(self):
        report = self.compare((0, 1, 1, 0, 0, -1), (0, 0, 1, 1, 0, 0))
        timing = report.timing[0]
        self.assertEqual((timing.demonstration_events, timing.prediction_events), (3, 2))
        self.assertEqual((timing.exact, timing.missed, timing.extra), (0, 3, 2))
        shifted = next(e for e in timing.events if e.status == "missed" and e.kind == "leave_zero"
                       and e.after == 1)
        self.assertEqual((shifted.demonstration_row, shifted.prediction_row), (2, 3))
        self.assertAlmostEqual(shifted.offset_seconds, 0.02)

    def test_same_totals_different_times_and_wrong_direction(self):
        shifted = self.compare((0, 1, 1, 0), (0, 0, 1, 0)).timing[0]
        self.assertEqual((shifted.demonstration_events, shifted.prediction_events), (2, 2))
        self.assertEqual((shifted.exact, shifted.missed, shifted.extra), (1, 1, 1))
        wrong = self.compare((0, 1, -1), (0, -1, 1)).timing[0]
        self.assertEqual((wrong.exact, wrong.missed, wrong.extra), (0, 2, 2))
        self.assertTrue(all(e.wrong_direction for e in wrong.events))
        self.assertTrue(all(e.offset_seconds is None for e in wrong.events))

    def test_unknown_long_zero_and_repeated_events(self):
        report = self.compare((1, 0, 0, 0, -1, 0, 1, 0, 1),
                              (1, None, 0, 0, -1, 0, 0, 1, 0))
        timing = report.timing[0]
        self.assertEqual(timing.unknown_pairs, 2)
        self.assertEqual(timing.unknown, 1)
        self.assertFalse(any(e.kind == "reverse" for e in timing.events))
        repeated = self.compare((0, 1, 0, 1, 0, 0), (0, 0, 0, 0, 0, 1)).timing[0]
        self.assertTrue(all(e.offset_seconds is None for e in repeated.events
                            if e.kind == "leave_zero"))

    def test_segments_sources_and_unavailable_do_not_bridge(self):
        report = self.compare((1.0, -1.0, 1.0, -1.0, 1.0), (1, -1, 1, -1, 1),
                              sources=("manual_pointer", "manual_pointer", "manual_keyboard",
                                       "mixed", "mixed"), starts=(0, 1))
        self.assertFalse(report.rows[1].demonstrated_turn)
        self.assertEqual(report.timing[0].comparable_pairs, 0)
        self.assertEqual(report.timing[0].unknown_pairs, 1)
        rule = next(s for s in report.summaries if s.strategy == "fixed_dx_rule"
                    and s.partition == "all")
        self.assertEqual(rule.predicted_turn_count, 0)
        self.assertEqual(report.timing[1].model_status, "unavailable")
        self.assertEqual(report.timing[1].exact, 0)

    def test_long_gap_and_duplicate_times_cannot_create_a_transition(self):
        state = _state(_history(), predictor=lambda dx, _dy: (1 if dx < 1 else -1, "supported"))
        rows = ((0.0, 0.0, 50.0, 1), (0.02, 0.0, 50.0, 1),
                (0.20, 1.0, 50.0, -1), (0.22, 1.0, 50.0, -1))
        report = compare_teach_round(state, _outcome(rows))
        self.assertEqual(report.timing[0].comparable_pairs, 2)
        self.assertEqual(report.timing[0].demonstration_events, 0)
        self.assertEqual(report.timing[0].prediction_events, 0)
        duplicate = (rows[0], (0.0, 1.0, 50.0, -1))
        with self.assertRaises(ValueError):
            compare_teach_round(state, _outcome(duplicate))

    def test_first_difference_uses_actual_row_for_early_and_late_events(self):
        for demo, prediction, expected in (
            ((0, 1, 1), (0, 0, 1), (("missed", 2), ("extra", 3))),
            ((0, 0, 1), (0, 1, 1), (("extra", 2), ("missed", 3))),
        ):
            with self.subTest(demo=demo):
                events = self.compare(demo, prediction).timing[0].events
                locations = tuple(
                    (e.status, e.prediction_row if e.status == "extra" else e.demonstration_row)
                    for e in events if e.status != "exact"
                )
                self.assertEqual(locations, expected)
                offset = 0.02 if demo == (0, 1, 1) else -0.02
                self.assertTrue(all(abs(e.offset_seconds - offset) < 1e-9
                                    for e in events if e.status != "exact"))

    def test_opposite_reversals_and_exact_barriers_do_not_pair_across(self):
        reversed_events = self.compare((1, -1, 1), (-1, 1, -1)).timing[0].events
        self.assertEqual(len(reversed_events), 4)
        locations = tuple(
            e.prediction_row if e.status == "extra" else e.demonstration_row
            for e in reversed_events
        )
        self.assertEqual(locations, (2, 2, 3, 3))
        self.assertTrue(all(e.wrong_direction for e in reversed_events))
        self.assertTrue(all(e.offset_seconds is None for e in reversed_events))
        events = self.compare((0, 1, 0, 1, 0, 0, 0), (0, 0, 0, 1, 0, 0, 1)).timing[0].events
        leaves = [e for e in events if e.kind == "leave_zero"]
        self.assertTrue(any(e.status == "exact" for e in leaves))
        self.assertEqual({e.status for e in leaves}, {"exact", "missed", "extra"})
        self.assertTrue(all(e.offset_seconds is None for e in leaves if e.status != "exact"))

    def test_cross_kind_conflict_is_not_a_wrong_direction_or_timed_pair(self):
        events = self.compare((-1, 0), (-1, 1)).timing[0].events
        self.assertEqual({e.kind for e in events}, {"enter_zero", "reverse"})
        self.assertEqual({e.status for e in events}, {"missed", "extra"})
        self.assertTrue(all(not e.wrong_direction for e in events))
        self.assertTrue(all(e.different_transition for e in events))
        self.assertTrue(all(e.offset_seconds is None for e in events))
        same_kind = self.compare((-1, 0), (1, 0)).timing[0].events
        self.assertTrue(all(e.wrong_direction for e in same_kind))
        self.assertTrue(all(not e.different_transition for e in same_kind))

    def test_float_zero_and_cancel_preserve_frozen_predictions(self):
        report = self.compare((-0.0, 0.5, -0.5, 0.0), (0.0, 0.5, -0.5, 0.0))
        self.assertEqual((report.timing[0].exact, report.timing[0].missed), (3, 0))
        state = _state(_history())
        pending = _outcome(((0.0, 0.0, 50.0, 0),))
        with self.assertRaises(TeachComparisonCancelled):
            compare_teach_round(state, pending, cancelled=lambda: True)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
