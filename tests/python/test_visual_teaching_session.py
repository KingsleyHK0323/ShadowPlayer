"""Offline lifecycle tests for local visual teaching. OpenAI-Codex."""

from dataclasses import dataclass
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.visual_teaching_session import (
    VisualTeachingRecorder,
    group_visual_examples,
    prepare_visual_example_removal,
    select_unmasked_visual_region,
)


@dataclass(frozen=True)
class FakeExample:
    example_id: int
    feature: object
    label_id: int
    confirmed_label: str
    relative_time_ms: int
    segment_id: int
    action: float | None
    normalized_region: tuple[float, float, float, float]
    input_source: str


def fake_example(**values):
    return FakeExample(**values)


class VisualTeachingSessionTests(unittest.TestCase):
    def start(self, recorder, *, mode="selected_window", generation=1,
              inputs=("keyboard",)):
        recorder.start(
            scope_mode=mode,
            source_generation=generation,
            selected_inputs=inputs,
            scope_authorized=True,
            explicit_teach_consent=True,
            focused=True,
        )

    def capture(self, recorder, *, frame_id, timestamp, generation=1,
                feature=None, label_id=1, label="menu", region=(0.1, 0.1, 0.4, 0.4),
                scope_current=True, focused=True):
        return recorder.capture(
            feature=feature if feature is not None else (0.1, 0.2, 0.3),
            label_id=label_id,
            confirmed_label=label,
            normalized_region=region,
            frame_timestamp_ms=timestamp,
            frame_id=frame_id,
            source_generation=generation,
            scope_current=scope_current,
            focused=focused,
            example_factory=fake_example,
        )

    def test_start_requires_separate_explicit_consent_and_valid_scope(self):
        for kwargs in (
            {"scope_authorized": False, "explicit_teach_consent": True, "focused": True},
            {"scope_authorized": True, "explicit_teach_consent": False, "focused": True},
            {"scope_authorized": True, "explicit_teach_consent": True, "focused": False},
        ):
            recorder = VisualTeachingRecorder()
            with self.assertRaises(PermissionError):
                recorder.start(
                    scope_mode="selected_window", source_generation=1,
                    selected_inputs=(), **kwargs,
                )
            self.assertEqual(recorder.state, "stopped")
            self.assertEqual(recorder.examples, ())

    def test_no_action_is_distinct_from_explicit_neutral_zero(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        first = self.capture(recorder, frame_id=1, timestamp=100)
        recorder.set_action(0.0, "keyboard", source_generation=1,
                            scope_current=True, focused=True)
        second = self.capture(recorder, frame_id=2, timestamp=150,
                              label_id=2, label="status")
        self.assertIsNone(first.action)
        self.assertEqual(first.input_source, "no_action")
        self.assertEqual(second.action, 0.0)
        self.assertEqual(second.input_source, "keyboard")

    def test_unselected_input_and_invalid_action_are_rejected(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        with self.assertRaises(PermissionError):
            recorder.set_action(-1, "mouse", source_generation=1,
                                scope_current=True, focused=True)
        for action in (True, float("nan"), float("inf"), -1.01, 1.01):
            with self.subTest(action=action):
                with self.assertRaises(ValueError):
                    recorder.set_action(action, "keyboard", source_generation=1,
                                        scope_current=True, focused=True)
        self.assertEqual(recorder.pending_action, (None, "no_action"))

    def test_single_region_capture_is_one_shot_and_cannot_reuse_the_frame(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder, mode="one_shot_region", generation=5, inputs=())
        first = self.capture(recorder, frame_id=3, timestamp=300, generation=5)
        self.assertEqual(first.relative_time_ms, 0)
        self.assertEqual(recorder.state, "stopped")
        with self.assertRaisesRegex(PermissionError, "one visual example"):
            self.start(recorder, mode="one_shot_region", generation=5, inputs=())
        self.start(recorder, mode="one_shot_region", generation=6, inputs=())
        second = self.capture(recorder, frame_id=4, timestamp=400, generation=6)
        self.assertEqual(second.relative_time_ms, 0)
        self.assertEqual(len(recorder.examples), 2)

    def test_same_frame_cannot_be_reused_after_pause_or_resume(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        self.capture(recorder, frame_id=1, timestamp=100)
        self.assertTrue(recorder.pause(source_generation=1, scope_current=True, focused=True))
        self.assertTrue(recorder.resume(source_generation=1, scope_current=True, focused=True))
        with self.assertRaisesRegex(ValueError, "already used"):
            self.capture(recorder, frame_id=1, timestamp=500)
        second = self.capture(recorder, frame_id=2, timestamp=550, label_id=2, label="play")
        self.assertEqual((second.segment_id, second.relative_time_ms), (2, 0))

    def test_timestamp_order_is_strict_within_each_segment(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        self.capture(recorder, frame_id=1, timestamp=100)
        with self.assertRaisesRegex(ValueError, "timestamps must increase"):
            self.capture(recorder, frame_id=2, timestamp=100)
        second = self.capture(recorder, frame_id=3, timestamp=101)
        self.assertEqual(second.relative_time_ms, 1)

    def test_focus_or_generation_loss_stops_and_clears_pending_action(self):
        for generation, scope_current, focused in (
            (2, True, True), (1, False, True), (1, True, False),
        ):
            recorder = VisualTeachingRecorder()
            self.start(recorder)
            recorder.set_action(1, "keyboard", source_generation=1,
                                scope_current=True, focused=True)
            with self.subTest(generation=generation, scope_current=scope_current, focused=focused):
                with self.assertRaises(PermissionError):
                    self.capture(recorder, frame_id=1, timestamp=100,
                                 generation=generation, scope_current=scope_current,
                                 focused=focused)
                self.assertEqual(recorder.state, "stopped")
                self.assertEqual(recorder.pending_action, (None, "no_action"))
                self.assertEqual(recorder.examples, ())

    def test_pause_resume_creates_nonoverlapping_relative_time_segments(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        first = self.capture(recorder, frame_id=1, timestamp=100)
        second = self.capture(recorder, frame_id=2, timestamp=140, label_id=2, label="play")
        self.assertTrue(recorder.pause(source_generation=1, scope_current=True, focused=True))
        self.assertEqual(recorder.pending_action, (None, "no_action"))
        self.assertTrue(recorder.resume(source_generation=1, scope_current=True, focused=True))
        third = self.capture(recorder, frame_id=3, timestamp=600, label_id=1, label="menu")
        fourth = self.capture(recorder, frame_id=4, timestamp=650, label_id=2, label="play")
        self.assertEqual((first.segment_id, first.relative_time_ms), (1, 0))
        self.assertEqual((second.segment_id, second.relative_time_ms), (1, 40))
        self.assertEqual((third.segment_id, third.relative_time_ms), (2, 0))
        self.assertEqual((fourth.segment_id, fourth.relative_time_ms), (2, 50))

    def test_load_replaces_rows_without_restoring_scope_or_input_permission(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        first = self.capture(recorder, frame_id=1, timestamp=100)
        recorder.replace_examples((first,))
        self.assertEqual(recorder.state, "stopped")
        self.assertIsNone(recorder.source_generation)
        self.assertEqual(recorder.pending_action, (None, "no_action"))
        self.assertFalse(recorder.set_action(-1, "keyboard", source_generation=1,
                                             scope_current=True, focused=True))

    def test_removal_is_transactional_rebases_segments_and_preserves_ids(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        rows = [
            self.capture(recorder, frame_id=index + 1, timestamp=100 + index * 25,
                         label_id=(index % 2) + 1,
                         label="menu" if index % 2 == 0 else "play")
            for index in range(5)
        ]
        recorder.pause(source_generation=1, scope_current=True, focused=True)
        recorder.resume(source_generation=1, scope_current=True, focused=True)
        rows.append(self.capture(recorder, frame_id=6, timestamp=500, label_id=1, label="menu"))
        plan = recorder.prepare_removal((rows[0].example_id, rows[-1].example_id))
        self.assertEqual(len(recorder.examples), 6)
        self.assertFalse(recorder.commit_removal(plan, confirmed=False))
        self.assertEqual(len(recorder.examples), 6)
        self.assertTrue(recorder.commit_removal(plan, confirmed=True))
        self.assertEqual([row.example_id for row in recorder.examples], [2, 3, 4, 5])
        self.assertEqual([(row.segment_id, row.relative_time_ms) for row in recorder.examples],
                         [(1, 0), (1, 25), (1, 50), (1, 75)])
        with self.assertRaisesRegex(ValueError, "list changed"):
            recorder.commit_removal(plan, confirmed=True)

    def test_removal_keeps_surviving_segments_separate(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        first = self.capture(recorder, frame_id=1, timestamp=100)
        self.capture(recorder, frame_id=2, timestamp=130, label_id=2, label="play")
        recorder.pause(source_generation=1, scope_current=True, focused=True)
        recorder.resume(source_generation=1, scope_current=True, focused=True)
        third = self.capture(recorder, frame_id=3, timestamp=400, label_id=1, label="menu")
        fourth = self.capture(recorder, frame_id=4, timestamp=450, label_id=2, label="play")
        plan = prepare_visual_example_removal(
            recorder.examples, (first.example_id, fourth.example_id), revision=recorder.revision,
        )
        self.assertEqual([(row.example_id, row.segment_id, row.relative_time_ms)
                          for row in plan.remaining], [(2, 1, 0), (3, 2, 0)])

    def test_removal_that_splits_region_anchor_is_rejected_without_mutation(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        regions = (
            (0.4, 0.2, 0.6, 0.4),
            (0.419, 0.2, 0.619, 0.4),
            (0.381, 0.2, 0.581, 0.4),
            (0.4, 0.2, 0.6, 0.4),
        )
        rows = [
            self.capture(recorder, frame_id=index + 1, timestamp=100 + index * 10,
                         label_id=(index % 2) + 1,
                         label="menu" if index % 2 == 0 else "play",
                         region=region)
            for index, region in enumerate(regions)
        ]
        before = recorder.examples
        with self.assertRaisesRegex(ValueError, "region"):
            recorder.prepare_removal((rows[0].example_id,))
        self.assertEqual(recorder.examples, before)

    def test_removal_plan_from_another_project_cannot_replace_current_rows(self):
        first = VisualTeachingRecorder()
        second = VisualTeachingRecorder()
        self.start(first)
        self.start(second)
        first_rows = [
            self.capture(first, frame_id=index + 1, timestamp=100 + index * 10,
                         label_id=index + 1, label=f"label{index + 1}")
            for index in range(2)
        ]
        second_rows = [
            self.capture(second, frame_id=index + 11, timestamp=200 + index * 10,
                         label_id=index + 1, label=f"other{index + 1}")
            for index in range(2)
        ]
        before = first.examples
        foreign_plan = second.prepare_removal((second_rows[1].example_id,))
        with self.assertRaisesRegex(ValueError, "list changed"):
            first.commit_removal(foreign_plan, confirmed=True)
        self.assertEqual(first.examples, before)
        self.assertEqual(len(second.examples), 2)

    def test_failed_example_factory_does_not_consume_time_or_frame(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)

        def fail_factory(**_values):
            raise ValueError("invalid synthetic feature")

        with self.assertRaisesRegex(ValueError, "invalid synthetic feature"):
            recorder.capture(
                feature=(0.1,), label_id=1, confirmed_label="menu",
                normalized_region=(0.1, 0.1, 0.4, 0.4), frame_timestamp_ms=100,
                frame_id=1, source_generation=1, scope_current=True, focused=True,
                example_factory=fail_factory,
            )
        self.assertEqual(recorder.revision, 0)
        self.assertEqual(recorder.examples, ())
        example = self.capture(recorder, frame_id=1, timestamp=104)
        self.assertEqual(example.relative_time_ms, 0)

    def test_one_project_rejects_conflicting_label_ids_and_other_region_before_mutation(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        self.capture(recorder, frame_id=1, timestamp=100, label_id=1, label="menu")
        revision = recorder.revision
        with self.assertRaisesRegex(ValueError, "one-to-one"):
            self.capture(recorder, frame_id=2, timestamp=120, label_id=1, label="play")
        with self.assertRaisesRegex(ValueError, "different region"):
            self.capture(recorder, frame_id=2, timestamp=120,
                         label_id=2, label="play", region=(0.6, 0.6, 0.9, 0.9))
        self.assertEqual(recorder.revision, revision)
        self.assertEqual(len(recorder.examples), 1)

    def test_confirmed_label_constraints_are_checked_before_recording(self):
        recorder = VisualTeachingRecorder()
        self.start(recorder)
        with self.assertRaises(ValueError):
            self.capture(recorder, frame_id=1, timestamp=100, label="../secret")
        self.assertEqual(recorder.examples, ())


class VisualRegionTests(unittest.TestCase):
    def test_region_is_normalized_and_boundary_touching_mask_is_allowed(self):
        selected = select_unmasked_visual_region(
            (100, 100), (10, 10, 42, 42), masks=((42, 10, 60, 60),),
        )
        self.assertEqual(selected.bounds, (10, 10, 42, 42))
        self.assertEqual(selected.normalized_region, (0.1, 0.1, 0.42, 0.42))

    def test_region_intersecting_mask_is_rejected_before_crop(self):
        with self.assertRaises(PermissionError):
            select_unmasked_visual_region((100, 100), (10, 10, 43, 42),
                                          masks=((42, 10, 60, 60),))

    def test_tiny_large_invalid_and_out_of_bounds_regions_are_rejected(self):
        for size, bounds in (
            ((100, 100), (1, 1, 16, 25)),
            ((8192, 8192), (1, 1, 513, 513)),
            ((100, 100), (90, 90, 110, 110)),
            ((100, 100), (1, 1, 90, 16)),
        ):
            with self.subTest(size=size, bounds=bounds):
                with self.assertRaises(ValueError):
                    select_unmasked_visual_region(size, bounds)

    def test_region_groups_do_not_merge_far_or_ambiguous_anchors(self):
        rows = (
            FakeExample(1, (), 1, "menu", 0, 0, None, (0.1, 0.1, 0.3, 0.3), "no_action"),
            FakeExample(2, (), 2, "play", 0, 0, None, (0.11, 0.1, 0.3, 0.3), "no_action"),
            FakeExample(3, (), 1, "menu", 0, 1, None, (0.7, 0.7, 0.9, 0.9), "no_action"),
        )
        groups = group_visual_examples(rows)
        self.assertEqual([len(group_rows) for _, group_rows in groups], [2, 1])
        self.assertEqual(groups[0][0], rows[0].normalized_region)


if __name__ == "__main__":
    unittest.main()
