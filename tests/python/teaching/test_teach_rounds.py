"""Offline regressions for transactional multi-round Teach appends.

OpenAI-Codex_beta_teach_data
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning.learning_package import (
    LearningPackage, load_learning_project_bytes, prepare_package_preview,
)
from shadowplayer_worker.learning.learning_review import (
    aggregate_source_categories, examples_from_rows,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
from shadowplayer_worker.teaching.teach_rounds import (
    RoundState, TeachRoundOutcome, commit_round_append, prepare_round_append,
    undo_round_append,
)


def round_rows(count, *, interval=0.025, timestamp_origin=0.0,
               action_pattern=(-1, 0, 1), float_actions=False):
    rows = []
    for index in range(count):
        action = action_pattern[index % len(action_pattern)]
        if float_actions:
            action = float(action) / 2.0
        rows.append((timestamp_origin + index * interval,
                     float(action) * 80.0, 50.0, action))
    return tuple(rows)


def outcome(count, *, round_id=1, base_revision=0, sources=None,
            rows=None, completed=True, reason="complete", quality=(),
            **row_kwargs):
    rows = round_rows(count, **row_kwargs) if rows is None else tuple(rows)
    if sources is None:
        sources = ("manual_keyboard",) * len(rows)
    return TeachRoundOutcome(
        round_id, base_revision, rows, tuple(sources), completed, reason, quality,
    )


def state_from_rows(rows, *, revision=0, source="manual_keyboard",
                    temporal=None, temporal_segments=(), raw_origin=0.0):
    policy = PlayStyle()
    for timestamp, dx, dy, action in rows:
        policy.record(raw_origin + timestamp, dx, dy, action)
    if rows:
        policy.train()
    policy.package_version = 5
    policy.source_category = source
    policy.consent_scope = "this_local_export_only"
    examples = examples_from_rows(
        policy.recorded_samples(), source,
        range(len(rows)) if temporal is not None else (),
        temporal_segments,
    )
    return RoundState(revision, policy, temporal, examples)


def v5_reload(state):
    sources = tuple(item.source_category for item in state.examples)
    source_category = aggregate_source_categories(sources)
    temporal_indices = tuple(
        index for index, item in enumerate(state.examples)
        if item.temporal_order is not None
    )
    preview = prepare_package_preview(
        state.play_style,
        source_category=source_category,
        consent_scope="this_local_export_only",
        temporal_policy=state.temporal_policy,
        sample_sources=sources,
        temporal_indices=temporal_indices,
    )
    loaded = load_learning_project_bytes(preview.data)
    if type(loaded) is not LearningPackage:
        raise AssertionError("Expected a v5 learning package")
    return loaded


class TeachRoundTests(unittest.TestCase):
    def test_three_round_sizes_keep_all_rows_and_v5_reload(self):
        state = RoundState(0, PlayStyle(), None, ())
        total = 0
        for round_id, count in enumerate((379, 338, 351), start=1):
            result = outcome(count, round_id=round_id, base_revision=state.revision)
            plan = prepare_round_append(state, result, temporal_choice=False)
            self.assertEqual(plan.added_count, count)
            self.assertEqual(plan.temporal_added, 0)
            committed = commit_round_append(state, plan)
            state = committed.state
            total += count
            self.assertEqual(state.play_style.sample_count, total)
            self.assertEqual(len(state.examples), total)
            self.assertTrue(state.play_style.ready)
            self.assertEqual(state.examples[total - count].row[0],
                             state.examples[total - count - 1].row[0] + 0.4
                             if total > count else 0.0)
        loaded = v5_reload(state)
        self.assertEqual(loaded.model.trained_samples(), state.play_style.trained_samples())
        self.assertEqual(loaded.sample_sources, tuple(item.source_category for item in state.examples))
        self.assertEqual(loaded.temporal_indices, ())

    def test_temporal_append_starts_a_new_segment_and_roundtrips_v5(self):
        first = outcome(24, round_id=1)
        state = commit_round_append(
            RoundState(0, PlayStyle(), None, ()),
            prepare_round_append(RoundState(0, PlayStyle(), None, ()), first, True),
        ).state
        self.assertEqual(state.temporal_policy.to_dict()["segments"], [0] * 24)

        second = outcome(12, round_id=2, base_revision=state.revision)
        plan = prepare_round_append(state, second, True)
        self.assertEqual(plan.temporal_added, 12)
        self.assertIn("new temporal segment", plan.temporal_message)
        state = commit_round_append(state, plan).state
        checkpoint = state.temporal_policy.to_dict()
        self.assertEqual(checkpoint["segments"][:24], [0] * 24)
        self.assertEqual(checkpoint["segments"][24:], [1] * 12)

        loaded = v5_reload(state)
        self.assertEqual(loaded.temporal_indices, tuple(range(36)))
        self.assertEqual(loaded.temporal_model.to_dict(), checkpoint)

    def test_temporal_append_preserves_old_order_gaps_and_segment_boundaries(self):
        rows = round_rows(25)
        indices = tuple(range(12)) + tuple(range(13, 25))
        segments = (0,) * 12 + (1,) * 12
        origin = rows[indices[0]][0]
        captured = tuple(
            (rows[index][0] - origin, rows[index][1], rows[index][2], rows[index][3])
            for index in indices
        )
        temporal = TemporalImitation.fit(captured, segments)
        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        examples = examples_from_rows(
            policy.recorded_samples(), "manual_keyboard", indices, segments,
        )
        temporal_order = iter(indices)
        examples = tuple(
            replace(item, temporal_order=next(temporal_order))
            if item.temporal_order is not None else item
            for item in examples
        )
        state = RoundState(0, policy, temporal, examples)

        plan = prepare_round_append(
            state, outcome(12, round_id=2, base_revision=0), True,
        )
        checkpoint = plan.state.temporal_policy.to_dict()
        self.assertEqual(checkpoint["segments"], [0] * 12 + [1] * 12 + [2] * 12)
        committed = commit_round_append(state, plan)
        loaded = v5_reload(committed.state)
        self.assertEqual(
            loaded.temporal_indices,
            tuple(range(12)) + tuple(range(13, 25)) + tuple(range(25, 37)),
        )
        self.assertEqual(loaded.temporal_model.to_dict(), checkpoint)

    def test_large_raw_clock_is_rebased_without_losing_the_040_second_gap(self):
        rows = round_rows(12, interval=2.0)
        state = state_from_rows(rows, raw_origin=10_000_000_000_000_000.0)
        old_raw_tail = state.play_style.latest_timestamp
        old_relative_tail = state.play_style.recorded_samples()[-1][0]
        result = outcome(3, round_id=2, base_revision=state.revision)
        plan = prepare_round_append(state, result, False)
        first_new = plan.state.examples[len(state.examples)].row[0]
        self.assertEqual(first_new, old_relative_tail + 0.4)
        self.assertEqual(state.play_style.latest_timestamp, old_raw_tail)
        self.assertEqual(state.examples[-1].row[0], old_relative_tail)

    def test_short_or_single_direction_round_can_join_trainable_base(self):
        base = state_from_rows(round_rows(12))
        single_direction = outcome(
            3, round_id=2, base_revision=base.revision,
            action_pattern=(1,),
        )
        plan = prepare_round_append(base, single_direction, False)
        self.assertEqual(plan.added_count, 3)
        self.assertTrue(plan.state.play_style.ready)

        empty = RoundState(0, PlayStyle(), None, ())
        with self.assertRaisesRegex(ValueError, "12 rows"):
            prepare_round_append(
                empty, outcome(11), temporal_choice=False,
            )

    def test_zero_row_interrupted_round_is_inspect_only_and_empty_complete_rejected(self):
        state = state_from_rows(round_rows(12))
        interrupted = outcome(
            0, base_revision=state.revision, completed=False, reason="escape",
        )
        plan = prepare_round_append(state, interrupted, False)
        self.assertFalse(plan.committable)
        self.assertEqual(plan.state.play_style.recorded_samples(), state.play_style.recorded_samples())
        with self.assertRaisesRegex(ValueError, "cannot be committed"):
            commit_round_append(state, plan)
        with self.assertRaisesRegex(ValueError, "at least one labeled row"):
            prepare_round_append(
                state, outcome(0, round_id=2, base_revision=state.revision), False,
            )

    def test_completion_reason_revision_sources_and_rows_are_strict(self):
        state = RoundState(0, PlayStyle(), None, ())
        invalid = [
            replace(outcome(12), completed=False),
            replace(outcome(12), reason="escape"),
            replace(outcome(12), rows=((0, 0, 50, True),) + round_rows(11)[1:]),
            replace(outcome(12), rows=((0, 0, 50, None),) + round_rows(11)[1:]),
            replace(outcome(12), sample_sources=("unknown",) * 12),
            replace(outcome(12), sample_sources=("reviewed_ai_annotation",) * 12),
            replace(outcome(12), base_revision=1),
        ]
        for bad in invalid:
            with self.subTest(outcome=bad):
                with self.assertRaises(ValueError):
                    prepare_round_append(state, bad, False)
        with self.assertRaises(ValueError):
            prepare_round_append(state, outcome(12), temporal_choice=1)

    def test_mixed_manual_sources_are_preserved_and_round_rows_keep_exact_values(self):
        sources = (
            "manual_keyboard", "manual_pointer", "manual_game_controller", "mixed",
        ) * 3
        rows = round_rows(12)
        state = RoundState(0, PlayStyle(), None, ())
        committed = commit_round_append(
            state, prepare_round_append(
                state, outcome(12, sources=sources, rows=rows), False,
            ),
        )
        self.assertEqual(tuple(item.source_category for item in committed.state.examples), sources)
        self.assertEqual(
            tuple(item.row[3] for item in committed.state.examples),
            tuple(row[3] for row in rows),
        )
        self.assertEqual(aggregate_source_categories(sources), "mixed")

    def test_float_labels_are_kept_in_playstyle_but_rejected_for_temporal_choice(self):
        state = RoundState(0, PlayStyle(), None, ())
        result = outcome(12, float_actions=True)
        with self.assertRaisesRegex(ValueError, "continuous labels"):
            prepare_round_append(state, result, True)
        plan = prepare_round_append(state, result, False)
        self.assertTrue(plan.state.play_style.ready)
        self.assertTrue(all(type(item.row[3]) is float for item in plan.state.examples))
        self.assertIsNone(plan.state.temporal_policy)

    def test_temporal_short_segment_is_rejected_with_explicit_false_option(self):
        state = state_from_rows(round_rows(12))
        short_segment = outcome(
            3, round_id=2, base_revision=state.revision, action_pattern=(1,),
        )
        with self.assertRaisesRegex(ValueError, "choose False"):
            prepare_round_append(state, short_segment, True)
        plan = prepare_round_append(state, short_segment, False)
        self.assertEqual(plan.added_count, 3)
        self.assertEqual(plan.temporal_added, 0)
        self.assertIn("covered by a temporal model", plan.temporal_message)

    def test_existing_temporal_cannot_lend_samples_to_an_incomplete_new_segment(self):
        rows = round_rows(379, interval=0.025, action_pattern=(-1, 1))
        temporal = TemporalImitation.fit(rows, (0,) * len(rows))
        state = state_from_rows(
            rows, temporal=temporal, temporal_segments=(0,) * len(rows),
        )
        old_checkpoint = state.temporal_policy.to_dict()
        cases = (
            (1, (-1,), "fewer than 12 new rows"),
            (18, (1,), "fewer than two distinct action values"),
            (25, (0,), "fewer than two distinct action values"),
        )
        for case_index, (count, actions, expected_reason) in enumerate(cases, start=2):
            result = outcome(
                count,
                round_id=case_index,
                base_revision=state.revision,
                action_pattern=actions,
            )
            with self.subTest(count=count, action=actions):
                with self.assertRaisesRegex(ValueError, "choose False") as raised:
                    prepare_round_append(state, result, True)
                self.assertIn(expected_reason, str(raised.exception))
                plan = prepare_round_append(state, result, False)
                self.assertEqual(plan.temporal_added, 0)
                self.assertEqual(plan.state.temporal_policy.to_dict(), old_checkpoint)
                self.assertTrue(all(
                    item.temporal_order is None and item.temporal_segment is None
                    for item in plan.state.examples[-count:]
                ))
                self.assertIn(expected_reason, plan.temporal_message)
                self.assertIn("none of this round's rows were added", plan.temporal_message)

    def test_quality_is_round_local_and_limited_to_human_input_summary(self):
        rows = round_rows(12)
        quality = (
            ("ambiguous_skipped_intervals", 0),
            ("direction_labels", 8),
            ("merged_short_press_extra_taps", 1),
            ("merged_short_press_intervals", 1),
            ("observations", 12),
            ("schema", "shadowplayer-teach-quality/1"),
        )
        state = RoundState(0, PlayStyle(), None, ())
        plan = prepare_round_append(
            state, outcome(12, rows=rows, quality=quality), False,
        )
        self.assertIsNone(plan.state.play_style.teach_quality)
        bad_quality = quality + (("file_path", "private"),)
        with self.assertRaises(ValueError):
            prepare_round_append(
                state, outcome(12, rows=rows, quality=bad_quality), False,
            )
        bad_observations = tuple(
            (key, 11 if key == "observations" else value)
            for key, value in quality
        )
        with self.assertRaisesRegex(ValueError, "match this round"):
            prepare_round_append(
                state, outcome(12, rows=rows, quality=bad_observations), False,
            )

    def test_capacity_rejects_whole_append_without_silent_drop(self):
        base = state_from_rows(round_rows(2040, interval=0.001))
        before = tuple(base.play_style.recorded_samples())
        with self.assertRaisesRegex(ValueError, "capacity would be exceeded"):
            prepare_round_append(
                base, outcome(9, round_id=2, base_revision=base.revision), False,
            )
        self.assertEqual(tuple(base.play_style.recorded_samples()), before)
        self.assertEqual(len(base.examples), 2040)

    def test_stale_tampered_and_replayed_plans_are_rejected(self):
        state = state_from_rows(round_rows(12))
        plan = prepare_round_append(
            state, outcome(3, round_id=2, base_revision=state.revision), False,
        )
        changed = deepcopy_state(state)
        changed.play_style.custom_revision_marker = 1
        with self.assertRaisesRegex(ValueError, "stale"):
            commit_round_append(changed, plan)

        tampered = prepare_round_append(
            state, outcome(3, round_id=3, base_revision=state.revision), False,
        )
        tampered.state.play_style.teach_quality = {"unapproved": 1}
        with self.assertRaises(ValueError):
            commit_round_append(state, tampered)

        first = commit_round_append(state, plan)
        with self.assertRaisesRegex(ValueError, "stale"):
            commit_round_append(first.state, plan)

    def test_commit_and_undo_restore_exact_old_rows_fields_and_advance_revision(self):
        state = state_from_rows(round_rows(12), raw_origin=123456.0)
        state.play_style.teach_quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 12,
            "direction_labels": 8,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        before_rows = tuple(state.play_style.recorded_samples())
        before_examples = state.examples
        before_quality = dict(state.play_style.teach_quality)
        before_metadata = (
            state.play_style.package_version,
            state.play_style.source_category,
            state.play_style.consent_scope,
        )
        result = outcome(3, round_id=2, base_revision=state.revision)
        committed = commit_round_append(
            state, prepare_round_append(state, result, False),
        )
        self.assertEqual(state.play_style.recorded_samples(), before_rows)
        self.assertEqual(state.examples, before_examples)
        restored = undo_round_append(committed.state, committed.undo_token)
        self.assertEqual(restored.revision, committed.state.revision + 1)
        self.assertEqual(restored.play_style.recorded_samples(), before_rows)
        self.assertEqual(restored.examples, before_examples)
        self.assertEqual(restored.play_style.teach_quality, before_quality)
        self.assertEqual((restored.play_style.package_version,
                          restored.play_style.source_category,
                          restored.play_style.consent_scope), before_metadata)
        with self.assertRaisesRegex(ValueError, "stale or does not match"):
            undo_round_append(restored, committed.undo_token)

    def test_v5_loaded_temporal_mapping_is_accepted_without_retraining(self):
        rows = round_rows(24)
        temporal = TemporalImitation.fit(rows, (0,) * 24)
        base = state_from_rows(rows, temporal=temporal, temporal_segments=(0,) * 24)
        loaded = v5_reload(base)
        reloaded_state = RoundState(
            7, loaded.model, loaded.temporal_model,
            examples_from_rows(
                loaded.model.recorded_samples(), loaded.sample_sources,
                loaded.temporal_indices, loaded.temporal_model.to_dict()["segments"],
            ),
        )
        plan = prepare_round_append(
            reloaded_state,
            outcome(12, round_id=8, base_revision=7),
            temporal_choice=False,
        )
        self.assertEqual(plan.temporal_added, 0)
        self.assertEqual(plan.state.temporal_policy.to_dict(), loaded.temporal_model.to_dict())
        self.assertEqual(v5_reload(plan.state).temporal_indices, tuple(range(24)))

    def test_round_state_rejects_model_and_reviewed_row_divergence(self):
        state = state_from_rows(round_rows(12))
        bad_examples = list(state.examples)
        bad_examples[0] = replace(
            bad_examples[0], row=(0.0, 100.0, 50.0, bad_examples[0].row[3]),
        )
        bad_state = RoundState(state.revision, state.play_style, None, tuple(bad_examples))
        with self.assertRaisesRegex(ValueError, "diverge"):
            prepare_round_append(
                bad_state, outcome(3, round_id=2, base_revision=state.revision), False,
            )

    def test_round_id_cannot_be_reused_and_small_timestamps_stay_monotonic(self):
        state = RoundState(0, PlayStyle(), None, ())
        first = outcome(12, round_id=1)
        state = commit_round_append(state, prepare_round_append(state, first, False)).state
        with self.assertRaisesRegex(ValueError, "already used"):
            prepare_round_append(
                state, outcome(3, round_id=1, base_revision=state.revision), False,
            )
        second = outcome(3, round_id=2, base_revision=state.revision)
        plan = prepare_round_append(state, second, False)
        rows = plan.state.play_style.recorded_samples()
        self.assertTrue(all(rows[index][0] < rows[index + 1][0]
                            for index in range(len(rows) - 1)))
        self.assertEqual(rows[12][0], rows[11][0] + 0.4)


def deepcopy_state(state):
    # Build a logically equal independent snapshot without importing implementation helpers.
    from copy import deepcopy
    return deepcopy(state)


class FilteredRoundTests(unittest.TestCase):
    def test_reviewed_action_type_and_source_cannot_change_after_preparation(self):
        empty = RoundState(0, PlayStyle(), None, ())
        original = replace(outcome(12), omitted_count=1, segment_starts=(0, 6))
        plan = prepare_round_append(empty, original, False)
        rows = list(original.rows)
        rows[2] = (*rows[2][:3], float(rows[2][3]))
        for changed in (replace(original, rows=tuple(rows)),
                        replace(original, sample_sources=("manual_pointer",) * 12)):
            with self.subTest(changed=changed.sample_sources[0]), self.assertRaises(ValueError):
                commit_round_append(empty, replace(plan, outcome=changed))

    def test_segment_metadata_is_bound_and_roundtrips(self):
        empty = RoundState(0, PlayStyle(), None, ())
        rows = round_rows(24)
        filtered = TeachRoundOutcome(1, 0, rows, ("manual_keyboard",) * len(rows),
                                     True, "complete", (), 2, (0, 8, 16))
        plan = prepare_round_append(empty, filtered, True)
        committed = commit_round_append(empty, plan)
        self.assertEqual(committed.state.temporal_policy.to_dict()["segments"],
                         [0] * 8 + [1] * 8 + [2] * 8)
        loaded = v5_reload(committed.state)
        self.assertEqual(loaded.temporal_model.to_dict(),
                         committed.state.temporal_policy.to_dict())
        self.assertEqual(undo_round_append(committed.state, committed.undo_token).examples, ())
        changed = replace(plan, outcome=replace(filtered, segment_starts=(0, 9, 16)))
        with self.assertRaises(ValueError):
            commit_round_append(empty, changed)

    def test_invalid_gap_metadata_is_rejected(self):
        empty = RoundState(0, PlayStyle(), None, ())
        base = outcome(12)
        for changes in ({"omitted_count": True}, {"omitted_count": -1},
                        {"omitted_count": 2048}, {"segment_starts": [0]},
                        {"segment_starts": (False,)}, {"segment_starts": (1,)},
                        {"omitted_count": 1, "segment_starts": (0, 0)},
                        {"omitted_count": 1, "segment_starts": (0, 12)},
                        {"omitted_count": 1, "segment_starts": ()}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                prepare_round_append(empty, replace(base, **changes), False)

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
