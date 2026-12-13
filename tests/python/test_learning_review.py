"""Offline transaction tests for local example review. OpenAI-Codex."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.learning_review import (
    aggregate_source_categories, append_reviewed_ai_example,
    can_append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
)
from shadowplayer_worker.play_style import PlayStyle
from shadowplayer_worker.temporal_imitation import TemporalImitation


def temporal_demonstrations():
    rows = []
    segments = []
    timestamp = 0.0
    segment = 0
    for _ in range(8):
        rows.extend(((timestamp, 10, 50, 0), (timestamp + 0.05, 0, 50, -1)))
        segments.extend((segment, segment))
        timestamp += 0.1
        segment += 1
        rows.extend(((timestamp, 0, 50, 0), (timestamp + 0.05, 10, 50, 1)))
        segments.extend((segment, segment))
        timestamp += 0.1
        segment += 1
    return rows, segments


class LearningReviewTests(unittest.TestCase):
    def _models_and_examples(self):
        rows, segments = temporal_demonstrations()
        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        temporal = TemporalImitation.fit(rows, segments)
        examples = examples_from_rows(
            policy.trained_samples(), "manual_keyboard", range(len(rows)), segments,
        )
        return policy, temporal, examples, rows, segments

    def test_source_categories_keep_unknown_and_reviewed_ai_distinct(self):
        self.assertEqual(aggregate_source_categories(["manual_keyboard"]), "manual_keyboard")
        self.assertEqual(aggregate_source_categories(["manual_keyboard", "manual_pointer"]), "mixed")
        self.assertEqual(aggregate_source_categories(["manual_keyboard", "unknown"]), "unknown")
        self.assertEqual(aggregate_source_categories(["reviewed_ai_annotation"]), "reviewed_ai_annotation")
        with self.assertRaises(ValueError):
            aggregate_source_categories(["unrecognized"])

    def test_ai_mode_is_recorded_only_for_added_rows_and_old_rows_stay_unknown(self):
        imported = examples_from_rows(
            ((0.0, 10.0, 30.0, -1), (0.1, 12.0, 30.0, 1)),
            ("manual_keyboard", "reviewed_ai_annotation"),
        )
        self.assertIsNone(imported[0].ai_mode)
        self.assertEqual(imported[1].ai_mode, "unknown")

        local = append_reviewed_ai_example(
            imported, (0.2, 15.0, 30.0, 1), ai_mode="local",
        )[-1]
        cloud = append_reviewed_ai_example(
            imported, (0.2, 15.0, 30.0, 1), ai_mode="cloud",
        )[-1]
        unknown = append_reviewed_ai_example(imported, (0.2, 15.0, 30.0, 1))[-1]
        self.assertEqual(local.ai_mode, "local")
        self.assertEqual(cloud.ai_mode, "cloud")
        self.assertEqual(unknown.ai_mode, "unknown")
        with self.assertRaises(ValueError):
            append_reviewed_ai_example(imported, (0.2, 15.0, 30.0, 1), ai_mode="provider-name")

    def test_ai_label_can_be_retracted_and_temporal_sequence_is_not_fabricated(self):
        policy, temporal, examples, rows, segments = self._models_and_examples()
        ai = append_reviewed_ai_example(examples, (rows[-1][0], 20, 50, 1))
        self.assertEqual(ai[-1].source_category, "reviewed_ai_annotation")
        self.assertIsNone(ai[-1].temporal_order)

        rebuilt = rebuild_after_removal(
            ai, {ai[-1].example_id}, current_play_style=policy,
            current_temporal=temporal,
        )
        self.assertTrue(rebuilt.play_style.ready)
        self.assertEqual(rebuilt.play_style.sample_count, len(rows))
        self.assertEqual(rebuilt.temporal.to_dict(), temporal.to_dict())
        self.assertEqual(rebuilt.examples, examples)

    def test_failed_retraining_leaves_source_models_and_ledger_untouched(self):
        policy, temporal, examples, _rows, _segments = self._models_and_examples()
        original_rows = policy.recorded_samples()
        original_temporal = temporal.to_dict()
        original_examples = tuple(examples)
        selected = {item.example_id for item in examples[1:]}
        with self.assertRaises(ValueError):
            rebuild_after_removal(
                examples, selected, current_play_style=policy,
                current_temporal=temporal,
            )
        self.assertEqual(policy.recorded_samples(), original_rows)
        self.assertEqual(temporal.to_dict(), original_temporal)
        self.assertEqual(tuple(examples), original_examples)

    def test_removal_rebases_rows_and_ai_append_can_be_removed_again(self):
        policy, temporal, examples, _rows, _segments = self._models_and_examples()
        original_rows = policy.recorded_samples()
        first = rebuild_after_removal(
            examples, {examples[0].example_id}, current_play_style=policy,
            current_temporal=temporal,
        )
        self.assertEqual(first.examples[0].row[0], 0.0)
        self.assertEqual(first.play_style.recorded_samples(), tuple(item.row for item in first.examples))
        self.assertEqual(policy.recorded_samples(), original_rows)

        last = first.play_style.recorded_samples()[-1]
        self.assertTrue(first.play_style.record_and_train(last[0], 20, 50, 1))
        with_ai = append_reviewed_ai_example(
            first.examples, first.play_style.recorded_samples()[-1],
        )
        second = rebuild_after_removal(
            with_ai, {with_ai[10].example_id}, current_play_style=first.play_style,
            current_temporal=first.temporal,
        )
        self.assertEqual(second.play_style.recorded_samples(), tuple(item.row for item in second.examples))
        timestamps = [row[0] for row in second.play_style.recorded_samples()]
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertEqual(sum(item.source_category == "reviewed_ai_annotation" for item in second.examples), 1)
        self.assertEqual(
            [item.ai_mode for item in second.examples if item.source_category == "reviewed_ai_annotation"],
            ["unknown"],
        )
        self.assertIsNotNone(second.temporal)

    def test_ai_only_retraction_can_return_a_previously_frozen_policy_to_untrained(self):
        manual_rows = [(index / 30, 20, 50, 1) for index in range(11)]
        policy = PlayStyle()
        for row in manual_rows:
            policy.record(*row)
        self.assertFalse(policy.train())
        examples = examples_from_rows(manual_rows, "manual_keyboard")
        ai_row = (manual_rows[-1][0], 20, 50, -1)
        self.assertTrue(policy.record_and_train(*ai_row))
        examples = append_reviewed_ai_example(examples, policy.recorded_samples()[-1])
        before = policy.recorded_samples()

        rebuilt = rebuild_after_removal(
            examples, {examples[-1].example_id}, current_play_style=policy,
        )

        self.assertFalse(rebuilt.play_style.ready)
        self.assertEqual(rebuilt.play_style.sample_count, 11)
        self.assertEqual(tuple(item.row for item in rebuilt.examples), tuple(manual_rows))
        self.assertEqual(policy.recorded_samples(), before)

    def test_single_untrained_ai_annotation_can_be_retracted_to_empty(self):
        policy = PlayStyle()
        policy.record(1.0, 10, 50, -1)
        examples = append_reviewed_ai_example((), policy.recorded_samples()[0])
        rebuilt = rebuild_after_removal(
            examples, {examples[0].example_id}, current_play_style=policy,
        )
        self.assertEqual(rebuilt.examples, ())
        self.assertEqual(rebuilt.play_style.sample_count, 0)
        self.assertFalse(rebuilt.play_style.ready)

    def test_interrupted_teach_rows_remain_marked_incomplete_after_rebuild(self):
        rows = ((0.0, 12.5, 52.0, 1), (0.033, 9.0, 54.0, 1))
        examples = examples_from_rows(
            rows, "manual_keyboard", round_completed=False,
        )
        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        ai_row = (0.066, -4.0, 56.0, -1)
        self.assertFalse(policy.record_and_train(*ai_row))
        examples = append_reviewed_ai_example(
            examples, policy.recorded_samples()[-1],
        )

        rebuilt = rebuild_after_removal(
            examples, {examples[-1].example_id}, current_play_style=policy,
        )

        self.assertEqual(len(rebuilt.examples), 2)
        self.assertTrue(all(item.round_completed is False for item in rebuilt.examples))
        self.assertFalse(rebuilt.play_style.ready)
        cleared = rebuild_after_removal(
            rebuilt.examples,
            {item.example_id for item in rebuilt.examples},
            current_play_style=rebuilt.play_style,
        )
        self.assertEqual(cleared.examples, ())
        self.assertEqual(cleared.play_style.sample_count, 0)
        imported = examples_from_rows(rows, "unknown")
        self.assertTrue(all(item.round_completed is None for item in imported))

    def test_all_ai_rows_can_be_withdrawn_to_empty_after_they_trained_a_model(self):
        policy = PlayStyle()
        examples = ()
        for index in range(12):
            action = -1 if index % 2 == 0 else 1
            row = (index / 30, action * 25, 50, action)
            policy.record(*row)
            examples = append_reviewed_ai_example(examples, row)
        self.assertTrue(policy.train())
        original = policy.recorded_samples()
        rebuilt = rebuild_after_removal(
            examples, {item.example_id for item in examples}, current_play_style=policy,
        )
        self.assertEqual(rebuilt.examples, ())
        self.assertFalse(rebuilt.play_style.ready)
        self.assertEqual(rebuilt.play_style.sample_count, 0)
        self.assertEqual(policy.recorded_samples(), original)

    def test_capacity_preflight_blocks_only_unmapped_or_full_ledgers(self):
        policy = PlayStyle()
        examples = examples_from_rows([(index / 30, 20, 50, 1) for index in range(2047)], "unknown")
        for item in examples:
            policy.record(*item.row)
        self.assertTrue(can_append_reviewed_ai_example(policy, examples))
        policy.record(2047 / 30, 20, 50, -1)
        full_examples = examples + (append_reviewed_ai_example(examples, policy.recorded_samples()[-1])[-1],)
        self.assertFalse(can_append_reviewed_ai_example(policy, full_examples))
        self.assertFalse(can_append_reviewed_ai_example(policy, full_examples[:-1]))

    def test_removal_drops_unrecomputable_teach_quality(self):
        policy, temporal, examples, _rows, _segments = self._models_and_examples()
        policy.teach_quality = {"schema": "synthetic", "observations": len(examples)}
        rebuilt = rebuild_after_removal(
            examples, {examples[0].example_id}, current_play_style=policy,
            current_temporal=temporal,
        )
        self.assertIsNone(rebuilt.play_style.teach_quality)


if __name__ == "__main__":
    unittest.main()
