"""Offline lifecycle tests for local visual teaching. OpenAI-Codex."""

from dataclasses import dataclass
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.teaching.visual_teaching_session import (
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



class VisualActionAlignmentTests(unittest.TestCase):
    """Test transient alignment through the real teaching recorder."""

    def setUp(self):
        self.recorder = VisualTeachingRecorder()
        self.token = object()
        self.recorder.start(
            scope_mode="selected_window", source_generation=1,
            selected_inputs=("keyboard", "mouse", "controller"),
            scope_authorized=True, explicit_teach_consent=True, focused=True,
        )

    def scope(self, now, **changes):
        values = dict(source_generation=1, scope_token=self.token, now_ms=now,
                      scope_current=True, focused=True)
        values.update(changes)
        return values

    def begin(self, source="keyboard", now=1000):
        return self.recorder.begin_action_alignment(source, **self.scope(now))

    def bind(self, ticket, frame, captured, now=None, elapsed=None):
        self.recorder.action_alignment.bind_frame(
            ticket, frame_id=frame, captured_at_ms=captured,
            frame_elapsed_ms=captured - 1000 if elapsed is None else elapsed,
            **self.scope(captured if now is None else now),
        )

    def take(self, ticket, frame, captured, now=None, elapsed=None):
        return self.recorder.action_alignment.consume(
            ticket, frame_id=frame, captured_at_ms=captured,
            frame_elapsed_ms=captured - 1000 if elapsed is None else elapsed,
            **self.scope(captured if now is None else now),
        )

    def test_release_and_later_press_do_not_backfill(self):
        ticket = self.begin()
        align = self.recorder.action_alignment
        align.keyboard_event(ticket, "Left", True, **self.scope(1001))
        self.bind(ticket, 1, 1010)
        align.keyboard_event(ticket, "Left", False, **self.scope(1011))
        self.assertEqual(self.take(ticket, 1, 1010, 1012), (None, "no_action"))
        self.bind(ticket, 2, 1020)
        align.keyboard_event(ticket, "Right", True, **self.scope(1021))
        self.assertEqual(self.take(ticket, 2, 1020, 1022), (None, "no_action"))
        self.bind(ticket, 3, 1030)
        self.assertEqual(self.take(ticket, 3, 1030), (1.0, "keyboard"))
        self.bind(ticket, 4, 1040)
        self.assertEqual(self.take(ticket, 4, 1040), (1.0, "keyboard"))
        with self.assertRaises(PermissionError):
            self.take(ticket, 4, 1040)

    def test_conflicts_neutral_repeat_and_delayed_delivery(self):
        ticket = self.begin()
        align = self.recorder.action_alignment
        align.keyboard_event(ticket, "Left", True, **self.scope(1001))
        align.keyboard_event(ticket, "Right", True, **self.scope(1002))
        self.bind(ticket, 1, 1003)
        self.assertEqual(self.take(ticket, 1, 1003), (None, "no_action"))
        align.keyboard_event(ticket, "Left", False, **self.scope(1004))
        self.bind(ticket, 2, 1005)
        self.assertFalse(align.keyboard_event(ticket, "Right", True, **self.scope(1006)))
        self.assertEqual(self.take(ticket, 2, 1005, 1006), (1.0, "keyboard"))
        align.keyboard_event(ticket, "Right", False, **self.scope(1007))
        align.keyboard_event(ticket, "space", True, **self.scope(1008))
        self.bind(ticket, 3, 1009)
        self.assertEqual(self.take(ticket, 3, 1009), (0.0, "keyboard"))
        align.keyboard_event(ticket, "space", False, **self.scope(1012))
        self.bind(ticket, 4, 1011, 1013)
        self.assertEqual(self.take(ticket, 4, 1011, 1013), (None, "no_action"))


    def test_controller_freshness_and_changed_value(self):
        ticket = self.begin("controller")
        align = self.recorder.action_alignment
        align.controller_sample(ticket, -0.5, **self.scope(1000))
        self.bind(ticket, 1, 1150)
        self.assertEqual(self.take(ticket, 1, 1150, 1151), (None, "no_action"))
        align.controller_sample(ticket, 0.75, **self.scope(1152))
        self.bind(ticket, 2, 1153)
        self.assertEqual(self.take(ticket, 2, 1153), (0.75, "controller"))
        align.controller_sample(ticket, 0.0, **self.scope(1154))
        self.bind(ticket, 3, 1155)
        align.controller_sample(ticket, None, **self.scope(1156))
        self.assertEqual(self.take(ticket, 3, 1155, 1156), (None, "no_action"))
        align.controller_sample(ticket, 0.0, **self.scope(1157))
        self.bind(ticket, 4, 1307)
        self.assertEqual(self.take(ticket, 4, 1307), (0.0, "controller"))

    def test_mouse_mark_is_one_frame_and_one_shot_is_explicit(self):
        ticket = self.begin("mouse")
        align = self.recorder.action_alignment
        self.bind(ticket, 1, 1001)
        self.assertTrue(align.mark_frame(ticket, 0, frame_id=1, captured_at_ms=1001,
                                         **self.scope(1002)))
        self.bind(ticket, 2, 1003)
        self.assertEqual(self.take(ticket, 2, 1003), (None, "no_action"))
        self.recorder.stop()
        self.recorder.start(
            scope_mode="one_shot_region", source_generation=2, selected_inputs=("keyboard",),
            scope_authorized=True, explicit_teach_consent=True, focused=True,
        )
        self.token = object()
        scope = self.scope(2000, source_generation=2)
        ticket = self.recorder.begin_action_alignment("keyboard", **scope)
        align.bind_frame(ticket, frame_id=3, captured_at_ms=1000, frame_elapsed_ms=0, **scope)
        self.assertFalse(align.keyboard_event(ticket, "Left", True, **scope))
        self.assertTrue(align.mark_frame(ticket, -1, frame_id=3, captured_at_ms=1000, **scope))
        self.assertEqual(align.consume(ticket, frame_id=3, captured_at_ms=1000,
                                       frame_elapsed_ms=0, **scope), (-1.0, "keyboard"))

    def test_scope_clock_and_frame_boundaries(self):
        old = self.begin()
        ticket = self.begin()
        align = self.recorder.action_alignment
        with self.assertRaises(PermissionError):
            align.keyboard_event(old, "Left", True, **self.scope(1001))
        self.assertTrue(align.owns(ticket))
        self.bind(ticket, 1, 1001)
        self.assertEqual(self.take(ticket, 1, 1001, 1501), (None, "no_action"))
        self.bind(ticket, 2, 1502)
        with self.assertRaises(PermissionError):
            self.take(ticket, 2, 1502, 2003)
        with self.assertRaises(PermissionError):
            align.keyboard_event(ticket, "Left", True, **self.scope(2002))
        self.assertFalse(align.owns(ticket))
        ticket = self.begin(now=2100)
        with self.assertRaises(PermissionError):
            align.keyboard_event(ticket, "Left", True, **self.scope(2101, scope_token=object()))
        self.assertFalse(align.owns(ticket))
        ticket = self.begin(now=2200)
        self.bind(ticket, 3, 2201)
        with self.assertRaises(ValueError):
            self.bind(ticket, 4, 2202, elapsed=1)
        self.recorder.pause(source_generation=1, scope_current=True, focused=True)
        self.assertFalse(align.owns(ticket))

    def test_unselected_source_and_focus_loss_do_not_restore_input(self):
        self.recorder.stop()
        self.recorder.start(
            scope_mode="selected_window", source_generation=2, selected_inputs=(),
            scope_authorized=True, explicit_teach_consent=True, focused=True,
        )
        with self.assertRaises(PermissionError):
            self.recorder.begin_action_alignment("keyboard", **self.scope(1000, source_generation=2))
        ticket = self.recorder.begin_action_alignment("no_action", **self.scope(1000, source_generation=2))
        with self.assertRaises(PermissionError):
            self.recorder.action_alignment.bind_frame(
                ticket, frame_id=1, captured_at_ms=1001, frame_elapsed_ms=1,
                **self.scope(1001, source_generation=2, focused=False),
            )
        self.assertFalse(self.recorder.action_alignment.owns(ticket))

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
