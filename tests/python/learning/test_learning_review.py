"""Offline transaction tests for local example review. OpenAI-Codex."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning.learning_review import (
    aggregate_source_categories, append_reviewed_ai_example,
    can_append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation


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
    def test_review_coordinates_match_playstyle_without_loss_or_action_conversion(self):
        from shadowplayer_worker.learning.learning_review import review_provenance_for_export

        row = (0, 22, 50, 1)
        manual = examples_from_rows((row,), "manual_keyboard", round_completed=True)
        ai = append_reviewed_ai_example(manual, (1, 23, 51, 1.0), ai_mode="local")
        self.assertEqual(tuple(type(value) for value in manual[0].row), (float, float, float, int))
        self.assertEqual(tuple(type(value) for value in ai[-1].row), (float, float, float, float))
        for invalid in (True, float("nan"), float("inf"), 2 ** 53 + 1, 10 ** 1000):
            for column in range(3):
                values = list(row)
                values[column] = invalid
                with self.subTest(column=column, kind=type(invalid)):
                    with self.assertRaises(ValueError):
                        examples_from_rows((values,), "manual_keyboard")
                    with self.assertRaises(ValueError):
                        append_reviewed_ai_example((), values)
        rounded = (0.0, float(2 ** 53), 50.0, 1)
        changed = (0.0, 2 ** 53 + 1, 50.0, 1)
        from dataclasses import replace
        for bad in (changed, (0.0, 2 ** 53 - 1, 50.0, 1), (*rounded[:3], 1.0)):
            with self.assertRaises(ValueError):
                review_provenance_for_export(
                    (rounded,), (rounded,), (replace(manual[0], row=bad),),
                    sample_sources=("manual_keyboard",),
                )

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

    def test_removal_reindexes_temporal_ledger_and_round_trips_v5(self):
        from shadowplayer_worker.learning.learning_package import (
            load_learning_project_bytes, prepare_package_preview,
        )

        policy, temporal, original, _rows, _segments = self._models_and_examples()
        original = tuple(replace(item, round_completed=True) for item in original)
        original_rows = policy.recorded_samples()
        original_checkpoint = temporal.to_dict()
        cases = ((0,), (9,), (0, 1), (3, 4, 5), (1, 2, 3, 4))
        for removed in cases:
            with self.subTest(removed=removed):
                selected = {original[index].example_id for index in removed}
                rebuilt = rebuild_after_removal(
                    original, selected, current_play_style=policy,
                    current_temporal=temporal,
                )
                survivors = [item for item in original if item.example_id not in selected]
                expected_segments = []
                segment = -1
                previous = None
                for item in survivors:
                    if (previous is None or item.temporal_order != previous.temporal_order + 1
                            or item.temporal_segment != previous.temporal_segment):
                        segment += 1
                    expected_segments.append(segment)
                    previous = item
                self.assertEqual([item.temporal_order for item in rebuilt.examples],
                                 list(range(len(survivors))))
                self.assertEqual([item.temporal_segment for item in rebuilt.examples],
                                 expected_segments)
                self.assertEqual(rebuilt.temporal.to_dict()["segments"], expected_segments)
                self.assertEqual([item.example_id for item in rebuilt.examples],
                                 [item.example_id for item in survivors])
                self.assertTrue(all(item.round_completed is True for item in rebuilt.examples))
                plan = prepare_package_preview(
                    rebuilt.play_style, source_category="manual_keyboard",
                    consent_scope="this_local_export_only", temporal_policy=rebuilt.temporal,
                    sample_sources=tuple(item.source_category for item in rebuilt.examples),
                    temporal_indices=tuple(range(len(rebuilt.examples))),
                )
                loaded = load_learning_project_bytes(plan.data)
                self.assertEqual(loaded.temporal_model.to_dict(), rebuilt.temporal.to_dict())
                self.assertEqual(loaded.model.trained_samples(),
                                 rebuilt.play_style.trained_samples())
                trace = ((0.0, 10, 50), (0.05, 0, 50), (0.1, 10, 50))
                rebuilt.temporal.reset()
                loaded.temporal_model.reset()
                self.assertEqual(tuple(rebuilt.temporal.observe(*row) for row in trace),
                                 tuple(loaded.temporal_model.observe(*row) for row in trace))
        self.assertEqual(policy.recorded_samples(), original_rows)
        self.assertEqual(temporal.to_dict(), original_checkpoint)

    def test_removing_non_temporal_row_preserves_temporal_boundaries(self):
        policy, temporal, examples, _rows, _segments = self._models_and_examples()
        row = (examples[-1].row[0], 20, 50, 1.0)
        examples = append_reviewed_ai_example(examples, row, ai_mode="local")
        rebuilt = rebuild_after_removal(
            examples, {examples[-1].example_id}, current_play_style=policy,
            current_temporal=temporal,
        )
        self.assertEqual(rebuilt.examples, examples[:-1])
        self.assertEqual(rebuilt.temporal.to_dict(), temporal.to_dict())

    def test_mixed_rows_and_repeated_removal_keep_original_temporal_gaps(self):
        policy, temporal, examples, _rows, _segments = self._models_and_examples()
        ai_row = (examples[-1].row[0] + 0.05, 20, 50, 1.0)
        policy.record(*ai_row)
        self.assertTrue(policy.train())
        examples = append_reviewed_ai_example(examples, policy.recorded_samples()[-1], ai_mode="cloud")
        first = rebuild_after_removal(
            examples, {examples[4].example_id}, current_play_style=policy,
            current_temporal=temporal,
        )
        second = rebuild_after_removal(
            first.examples, {examples[5].example_id}, current_play_style=first.play_style,
            current_temporal=first.temporal,
        )
        ai = second.examples[-1]
        self.assertEqual(ai.ai_mode, "cloud")
        self.assertIs(type(ai.row[3]), float)
        self.assertIsNone(ai.temporal_order)
        self.assertIsNone(ai.temporal_segment)
        before, after = second.examples[3:5]
        self.assertNotEqual(before.temporal_segment, after.temporal_segment)
        self.assertEqual(after.temporal_order, before.temporal_order + 1)
        self.assertEqual(second.temporal.to_dict()["segments"],
                         [item.temporal_segment for item in second.examples[:-1]])


class ReviewProvenanceTests(unittest.TestCase):
    def test_bounded_typed_and_aligned_review_fields(self):
        from dataclasses import replace
        from shadowplayer_worker.learning.learning_review import (
            review_provenance_for_export, validate_review_provenance,
        )

        rows = tuple((i / 50, 20.0, 40.0, -1 if i % 2 else 1) for i in range(2048))
        sources = ("manual_keyboard",) * len(rows)
        examples = examples_from_rows(rows, sources, round_completed=True)
        fields = review_provenance_for_export(rows, rows, examples, sample_sources=sources)
        self.assertEqual(len(fields), 2048)
        self.assertTrue(all(field == (True, None) for field in fields))
        for changed in (
            replace(examples[0], row=(*rows[0][:3], float(rows[0][3]))),
            replace(examples[0], row=(True, *rows[0][1:])),
            replace(examples[0], row=(10 ** 1000, *rows[0][1:])),
            replace(examples[0], source_category="mixed"),
            replace(examples[0], round_completed=1),
            replace(examples[0], ai_mode="local"),
            replace(examples[0], temporal_order=False, temporal_segment=0),
        ):
            with self.subTest(changed=changed.example_id), self.assertRaises(ValueError):
                review_provenance_for_export(
                    rows, rows, (changed, *examples[1:]), sample_sources=sources,
                )
        with self.assertRaises(ValueError):
            validate_review_provenance((*fields, (True, None)), (*sources, "manual_keyboard"))
        for fields, sources in (
            (((True, "local"),), ("reviewed_ai_annotation",)),
            (((None, "cloud"),), ("manual_pointer",)),
            (((1, None),), ("manual_keyboard",)),
            (((None, "other"),), ("reviewed_ai_annotation",)),
        ):
            with self.assertRaises(ValueError):
                validate_review_provenance(fields, sources)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
