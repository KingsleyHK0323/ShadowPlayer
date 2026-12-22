from pathlib import Path
import sys
import unittest
from dataclasses import replace
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from PIL import Image, ImageDraw
from shadowplayer_worker.teaching.visual_teaching_runtime import (
    VisualTeachingFrameLedger, VisualTeachingProject, format_visual_prediction,
    preview_click_strength, resolve_visual_action,
)

_MISSING_MOUSE_ACTION = object()
_MISSING_MOUSE_STRENGTH_PERCENT = object()


def pattern(label, offset=0):
    image = Image.new("RGB", (80, 60), (22, 26, 34))
    draw = ImageDraw.Draw(image)
    if label == "menu":
        draw.rectangle((8 + offset, 10, 28 + offset, 28), fill=(220, 100, 40))
        draw.line((8, 42, 45, 42), fill=(245, 245, 245), width=3)
    else:
        draw.ellipse((42 - offset, 8, 65 - offset, 31), fill=(35, 180, 220))
        draw.rectangle((42, 42, 68, 48), fill=(240, 240, 240))
    return image


class VisualTeachingRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.project = VisualTeachingProject()
        self.bounds = (4, 4, 76, 56)
        self.region = self.project.select_region((80, 60), self.bounds)
        self.project.start(
            scope_mode="selected_window", source_generation=1,
            selected_inputs=("keyboard",), scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )

    def capture(self, image, *, frame_id, timestamp, label_id, label):
        return self.project.capture(
            image, label_id=label_id, confirmed_label=label,
            frame_timestamp_ms=timestamp, frame_id=frame_id, source_generation=1,
            scope_current=True, focused=True,
        )

    def aligned_project(self, *, source="mouse", scope_mode="selected_window"):
        project = VisualTeachingProject()
        project.select_region((80, 60), self.bounds)
        generation = 7 if scope_mode == "one_shot_region" else 1
        selected_inputs = () if source == "no_action" else (source,)
        project.start(
            scope_mode=scope_mode, source_generation=generation,
            selected_inputs=selected_inputs, scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )
        token = object()
        scope = dict(
            source_generation=generation, scope_token=token, now_ms=1000,
            scope_current=True, focused=True,
        )
        ticket = project.begin_action_alignment(source, **scope)
        project.action_alignment.bind_frame(
            ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
            **{**scope, "now_ms": 1010},
        )
        return project, ticket, token, generation

    def aligned_capture(
        self, project, ticket, token, generation, *, frame_id=1,
        captured_at_ms=1010, now_ms=1012, frame_elapsed_ms=10,
        mouse_action=_MISSING_MOUSE_ACTION,
        mouse_strength_percent=_MISSING_MOUSE_STRENGTH_PERCENT,
        scope_current=True, label_id=1, confirmed_label="menu", image_label="menu",
    ):
        values = dict(
            label_id=label_id, confirmed_label=confirmed_label,
            frame_timestamp_ms=frame_elapsed_ms,
            frame_id=frame_id, source_generation=generation,
            scope_current=scope_current, focused=True,
        )
        if mouse_action is not _MISSING_MOUSE_ACTION:
            values["mouse_action"] = mouse_action
        if mouse_strength_percent is not _MISSING_MOUSE_STRENGTH_PERCENT:
            values["mouse_strength_percent"] = mouse_strength_percent
        with pattern(image_label) as image:
            return project.capture_aligned(
                image, action_ticket=ticket, action_scope_token=token,
                action_captured_at_ms=captured_at_ms, action_now_ms=now_ms,
                **values,
            )


    def test_aligned_capture_keeps_labels_without_unproven_actions(self):
        token = object()
        scope = dict(source_generation=1, scope_token=token, now_ms=1000,
                     scope_current=True, focused=True)
        ticket = self.project.begin_action_alignment("keyboard", **scope)
        align = self.project.action_alignment
        align.keyboard_event(ticket, "Left", True, **scope)
        align.bind_frame(ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
                         **{**scope, "now_ms": 1010})
        align.keyboard_event(ticket, "Left", False, **{**scope, "now_ms": 1011})
        with pattern("menu") as image:
            row = self.project.capture_aligned(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=10,
                frame_id=1, source_generation=1, scope_current=True, focused=True,
                action_ticket=ticket, action_scope_token=token,
                action_captured_at_ms=1010, action_now_ms=1012,
            )
        self.assertIsNone(row.action)
        self.assertEqual(row.input_source, "no_action")
        align.keyboard_event(ticket, "Right", True, **{**scope, "now_ms": 1013})
        align.bind_frame(ticket, frame_id=2, captured_at_ms=1020, frame_elapsed_ms=20,
                         **{**scope, "now_ms": 1020})
        with pattern("play") as image:
            row = self.project.capture_aligned(
                image, label_id=2, confirmed_label="play", frame_timestamp_ms=20,
                frame_id=2, source_generation=1, scope_current=True, focused=True,
                action_ticket=ticket, action_scope_token=token,
                action_captured_at_ms=1020, action_now_ms=1021,
            )
        self.assertEqual((row.action, row.input_source), (1.0, "keyboard"))
        self.assertEqual(self.project.recorder.pending_action, (None, "no_action"))

    def test_old_capture_cannot_stop_new_alignment_or_modify_rows(self):
        token = object()
        scope = dict(source_generation=1, scope_token=token, now_ms=1000,
                     scope_current=True, focused=True)
        old = self.project.begin_action_alignment("keyboard", **scope)
        current = self.project.begin_action_alignment("keyboard", **scope)
        with pattern("menu") as image, self.assertRaises(PermissionError):
            self.project.capture_aligned(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=0,
                frame_id=1, source_generation=2, scope_current=False, focused=False,
                action_ticket=old, action_scope_token=token,
                action_captured_at_ms=1000, action_now_ms=1000,
            )
        self.assertTrue(self.project.action_alignment.owns(current))
        self.assertEqual(self.project.examples, ())
        self.assertEqual(self.project.recorder.state, "recording")

    def test_confirmed_numeric_features_train_and_predict_from_current_frame(self):
        for index, (label_id, label, category, offset) in enumerate((
            (1, "menu", "menu", 0), (1, "menu", "menu", 1),
            (2, "play", "play", 0), (2, "play", "play", 1),
        ), start=1):
            with pattern(category, offset) as image:
                self.capture(image, frame_id=index, timestamp=index * 40,
                             label_id=label_id, label=label)
        self.assertIsNotNone(self.project.model)
        with pattern("menu", 0) as image:
            prediction = self.project.predict(image, scope_current=True, focused=True)
        self.assertEqual(prediction.status, "supported")
        self.assertEqual(prediction.confirmed_label, "menu")
        self.assertIsNone(prediction.action)
        self.assertEqual(len(self.project.examples), 4)

    def test_prediction_uses_only_the_explicit_action_source(self):
        self.project.stop()
        self.project.start(
            scope_mode="selected_window", source_generation=1,
            selected_inputs=("keyboard", "mouse", "controller"),
            scope_authorized=True, explicit_teach_consent=True, focused=True,
        )
        for index, (label, source, action) in enumerate((
            ("menu", "keyboard", -1), ("menu", "controller", -1),
            ("play", "mouse", 0), ("play", "mouse", 0),
        ), start=1):
            self.project.set_action(action, source, source_generation=1,
                                    scope_current=True, focused=True)
            with pattern(label) as image:
                self.capture(image, frame_id=index, timestamp=index * 40,
                             label_id=1 if label == "menu" else 2, label=label)
        with pattern("menu") as image:
            keyboard = self.project.predict(image, scope_current=True, focused=True, action_source="keyboard")
            self.assertEqual((keyboard.status, keyboard.action, keyboard.action_support_count),
                             ("supported", None, 1))
            self.assertIn("Keyboard", format_visual_prediction(keyboard))
            self.assertIn("two matching", format_visual_prediction(keyboard))
            legacy = self.project.predict(image, scope_current=True, focused=True)
            self.assertEqual(legacy.action, -1)
            missing = self.project.predict(image, scope_current=True, focused=True, action_source=None)
            self.assertIsNone(missing.action)
        with pattern("play") as image:
            mouse = self.project.predict(image, scope_current=True, focused=True, action_source="mouse")
            self.assertEqual((mouse.action, mouse.action_support_count), (0, 2))
            self.assertIn("Mouse manual marking", format_visual_prediction(mouse))
            self.assertIn("no input was sent", format_visual_prediction(mouse))

    def test_mask_intersection_and_tiny_regions_reject_before_recording(self):
        before = self.project.examples
        self.project.stop()
        with self.assertRaises(PermissionError):
            self.project.select_region((80, 60), (4, 4, 30, 30), masks=((20, 10, 35, 35),))
        with self.assertRaises(ValueError):
            self.project.select_region((80, 60), (4, 4, 18, 30))
        self.assertEqual(self.project.examples, before)
        self.assertEqual(self.project.region_selection.normalized_region,
                         (0.05, 0.066667, 0.95, 0.933333))

    def test_stale_scope_is_rejected_before_image_feature_extraction(self):
        image = pattern("menu")
        original_crop = image.crop
        calls = []

        def tracked_crop(bounds):
            calls.append(bounds)
            return original_crop(bounds)

        image.crop = tracked_crop
        with self.assertRaises(PermissionError):
            self.project.capture(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=10,
                frame_id=1, source_generation=1, scope_current=False, focused=True,
            )
        self.assertEqual(calls, [])
        self.assertEqual(self.project.examples, ())
        self.assertIsNone(self.project.region_selection)
        image.close()

    def test_mask_overlap_invalidates_pending_input_and_scope(self):
        self.project.set_action(-1, "keyboard", source_generation=1,
                                scope_current=True, focused=True)
        image = pattern("menu")
        before = self.project.examples
        with self.assertRaises(PermissionError):
            self.project.capture(
                image, masks=((self.bounds[0], self.bounds[1], self.bounds[0] + 1,
                               self.bounds[1] + 1),),
                label_id=1, confirmed_label="menu", frame_timestamp_ms=100,
                frame_id=1, source_generation=1, scope_current=True, focused=True,
            )
        self.assertEqual(self.project.recorder.state, "stopped")
        self.assertEqual(self.project.recorder.pending_action, (None, "no_action"))
        self.assertIsNone(self.project.region_selection)
        self.assertEqual(self.project.examples, before)
        image.close()

    def test_stale_action_pause_resume_and_prediction_clear_scope(self):
        self.project.set_action(1, "keyboard", source_generation=1,
                                scope_current=True, focused=True)
        self.assertFalse(self.project.set_action(-1, "keyboard", source_generation=2,
                                                 scope_current=True, focused=True))
        self.assertIsNone(self.project.region_selection)
        self.assertEqual(self.project.recorder.state, "stopped")
        self.project.select_region((80, 60), self.bounds)
        self.project.start(
            scope_mode="selected_window", source_generation=2,
            selected_inputs=("keyboard",), scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )
        self.project.set_action(-1, "keyboard", source_generation=2,
                                scope_current=True, focused=True)
        self.assertFalse(self.project.pause(source_generation=2, scope_current=True, focused=False))
        self.assertIsNone(self.project.region_selection)
        self.project.select_region((80, 60), self.bounds)
        self.project.start(
            scope_mode="selected_window", source_generation=3,
            selected_inputs=("keyboard",), scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )
        with pattern("menu") as image:
            with self.assertRaises(PermissionError):
                self.project.predict(image, scope_current=False, focused=True)
        self.assertEqual(self.project.recorder.state, "stopped")
        self.assertEqual(self.project.recorder.pending_action, (None, "no_action"))
        self.assertIsNone(self.project.region_selection)

    def test_stale_resume_clears_paused_region(self):
        self.assertTrue(self.project.pause(source_generation=1, scope_current=True, focused=True))
        self.assertFalse(self.project.resume(source_generation=2, scope_current=True, focused=True))
        self.assertEqual(self.project.recorder.state, "stopped")
        self.assertIsNone(self.project.region_selection)

    def test_masked_sentinel_is_not_retained_as_pixels(self):
        image = pattern("menu")
        draw = ImageDraw.Draw(image)
        draw.rectangle((4, 4, 15, 55), fill=(255, 0, 255))
        masked = image.copy()
        draw_mask = ImageDraw.Draw(masked)
        draw_mask.rectangle((4, 4, 15, 55), fill=(0, 0, 0))
        project = VisualTeachingProject()
        selection = project.select_region((80, 60), (20, 4, 76, 56), masks=((4, 4, 16, 56),))
        self.assertEqual(selection.bounds, (20, 4, 76, 56))
        project.start(
            scope_mode="selected_window", source_generation=1,
            selected_inputs=(), scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )
        row = project.capture(
            masked, masks=((4, 4, 16, 56),), label_id=1, confirmed_label="menu",
            frame_timestamp_ms=100, frame_id=1, source_generation=1,
            scope_current=True, focused=True,
        )
        self.assertNotIn((255, 0, 255), row.feature.to_dict().values())
        self.assertFalse(hasattr(row, "image"))
        image.close()
        masked.close()

    def test_one_shot_reuse_is_blocked_even_after_stop_and_restart(self):
        project = VisualTeachingProject()
        project.select_region((80, 60), self.bounds)
        project.start(
            scope_mode="one_shot_region", source_generation=7, selected_inputs=(),
            scope_authorized=True, explicit_teach_consent=True, focused=True,
        )
        with pattern("menu") as image:
            project.capture(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=500,
                frame_id=10, source_generation=7, scope_current=True, focused=True,
            )
        with self.assertRaises(PermissionError):
            project.start(
                scope_mode="one_shot_region", source_generation=7, selected_inputs=(),
                scope_authorized=True, explicit_teach_consent=True, focused=True,
            )
        self.assertEqual(len(project.examples), 1)

    def test_one_shot_frame_cannot_be_reused_across_region_projects(self):
        ledger = VisualTeachingFrameLedger()
        first = VisualTeachingProject()
        second = VisualTeachingProject()
        for project in (first, second):
            project.select_region((80, 60), self.bounds)
            project.start(
                scope_mode="one_shot_region", source_generation=7, selected_inputs=(),
                scope_authorized=True, explicit_teach_consent=True, focused=True,
            )
        with pattern("menu") as image:
            first.capture(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=100,
                frame_id=10, source_generation=7, scope_current=True, focused=True,
                frame_ledger=ledger,
            )
        with pattern("play") as image:
            with self.assertRaises(PermissionError):
                second.capture(
                    image, label_id=1, confirmed_label="menu", frame_timestamp_ms=100,
                    frame_id=10, source_generation=7, scope_current=True, focused=True,
                    frame_ledger=ledger,
                )
        self.assertEqual(len(first.examples), 1)
        self.assertEqual(second.examples, ())

    def test_failed_capture_does_not_consume_global_frame_token(self):
        ledger = VisualTeachingFrameLedger()
        with pattern("menu") as image:
            with self.assertRaises(ValueError):
                self.project.capture(
                    image, label_id=1, confirmed_label="bad/label", frame_timestamp_ms=100,
                    frame_id=1, source_generation=1, scope_current=True, focused=True,
                    frame_ledger=ledger,
                )
            row = self.project.capture(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=100,
                frame_id=1, source_generation=1, scope_current=True, focused=True,
                frame_ledger=ledger,
            )
        self.assertEqual(row.example_id, 1)
        self.assertEqual(ledger._last_frame_id, 1)

    def test_removal_is_confirmed_and_failed_retrain_keeps_rows(self):
        for index, (label_id, label, category) in enumerate((
            (1, "menu", "menu"), (1, "menu", "menu"),
            (2, "play", "play"), (2, "play", "play"),
        ), start=1):
            with pattern(category, index % 2) as image:
                self.capture(image, frame_id=index, timestamp=index * 50,
                             label_id=label_id, label=label)
        before = self.project.examples
        plan = self.project.prepare_removal((before[0].example_id,))
        self.assertFalse(self.project.commit_removal(plan, confirmed=False))
        self.assertEqual(self.project.examples, before)
        changed = self.project.commit_removal(plan, confirmed=True)
        self.assertTrue(changed)
        self.assertEqual(len(self.project.examples), 3)
        self.assertIsNone(self.project.model)

    def test_bad_replacements_leave_trained_rows_model_and_revision_unchanged(self):
        for index, (label_id, label, category) in enumerate((
            (1, "menu", "menu"), (1, "menu", "menu"),
            (2, "play", "play"), (2, "play", "play"),
        ), start=1):
            with pattern(category, index % 2) as image:
                self.capture(image, frame_id=index, timestamp=index * 50,
                             label_id=label_id, label=label)
        rows = self.project.examples
        model = self.project.model
        revision = self.project.recorder.revision
        invalid_sets = (
            (replace(rows[0], relative_time_ms=1), *rows[1:]),
            (rows[0], replace(rows[1], relative_time_ms=0), *rows[2:]),
            (replace(rows[0], relative_time_ms=0, segment_id=1),
             replace(rows[1], relative_time_ms=0, segment_id=2),
             replace(rows[2], relative_time_ms=80, segment_id=1)),
        )
        for invalid in invalid_sets:
            with self.subTest(segments=tuple(row.segment_id for row in invalid)):
                with self.assertRaises(ValueError):
                    self.project.replace_examples(invalid)
                self.assertEqual(self.project.examples, rows)
                self.assertIs(self.project.model, model)
                self.assertEqual(self.project.recorder.revision, revision)

    def test_valid_undertrained_replacement_remains_reviewable(self):
        row = self.project.capture
        with pattern("menu") as image:
            added = row(
                image, label_id=1, confirmed_label="menu", frame_timestamp_ms=100,
                frame_id=1, source_generation=1, scope_current=True, focused=True,
            )
        project = VisualTeachingProject()
        project.replace_examples((added,))
        self.assertEqual(project.examples, (added,))
        self.assertIsNone(project.model)
        plan = project.prepare_removal((added.example_id,))
        self.assertTrue(project.commit_removal(plan, confirmed=True))
        self.assertEqual(project.examples, ())

    def test_prediction_copy_never_turns_unknown_or_unsupported_action_into_neutral(self):
        self.assertIn("Unknown", format_visual_prediction(None))
        unsupported = SimpleNamespace(
            status="conflict", support_count=0, distance=None, margin=None,
            confirmed_label=None, action=0.0, action_support_count=8,
        )
        unsupported_text = format_visual_prediction(unsupported)
        self.assertIn("no label or action was selected", unsupported_text)
        self.assertNotIn("Explicit neutral", unsupported_text)

        no_action = SimpleNamespace(
            status="supported", support_count=4, distance=0.02, margin=0.12,
            confirmed_label="menu", action=None, action_support_count=4,
        )
        self.assertIn("No supported action label was demonstrated", format_visual_prediction(no_action))
        weak_action = SimpleNamespace(
            status="supported", support_count=4, distance=0.02, margin=0.12,
            confirmed_label="menu", action=0.0, action_support_count=1,
        )
        self.assertIn("No supported action label was demonstrated", format_visual_prediction(weak_action))

    def test_prediction_copy_preserves_explicit_neutral_and_continuous_strength(self):
        def prediction(action):
            return SimpleNamespace(
                status="supported", support_count=4, distance=0.02, margin=0.12,
                confirmed_label="menu", action=action, action_support_count=2,
            )

        self.assertIn("Explicit neutral action 0.000", format_visual_prediction(prediction(0.0)))
        self.assertIn("right action · strength 0.250", format_visual_prediction(prediction(0.25)))
        self.assertIn("left action · strength 0.750", format_visual_prediction(prediction(-0.75)))
        self.assertIn("support metrics unavailable", format_visual_prediction(SimpleNamespace(
            status="supported", support_count=2, distance=None, margin=None,
            confirmed_label="menu", action=None, action_support_count=0,
        )))

    def test_conflicting_action_directions_are_visible_without_hiding_the_label(self):
        conflict = SimpleNamespace(
            status="supported", support_count=4, distance=0.02, margin=0.12,
            confirmed_label="menu", action=None, action_support_count=2,
            action_source="keyboard", action_reason="conflicting_action_directions",
        )
        text = format_visual_prediction(conflict)
        self.assertIn("Supported label: menu", text)
        self.assertIn("Keyboard · 2 same-source examples", text)
        self.assertIn("Conflicting action directions were demonstrated", text)
        self.assertIn("No control is suggested", text)
        self.assertIn("no input was sent", text)

        legacy_conflict = SimpleNamespace(
            status="supported", support_count=4, distance=0.02, margin=0.12,
            confirmed_label="menu", action=None, action_support_count=4,
            action_source=None, action_reason="conflicting_action_directions",
        )
        legacy_text = format_visual_prediction(legacy_conflict)
        self.assertIn("Conflicting action directions were demonstrated", legacy_text)
        self.assertNotIn("No action source", legacy_text)

    def test_multisource_visual_action_requires_an_explicit_single_source(self):
        selected = {"keyboard", "mouse", "controller"}
        active = {"keyboard": -1.0, "mouse": 1.0, "controller": 0.25}
        self.assertEqual(resolve_visual_action("mouse", selected, active), (1.0, "mouse"))
        self.assertEqual(resolve_visual_action("keyboard", selected, active), (-1.0, "keyboard"))
        self.assertEqual(resolve_visual_action("controller", selected, active), (0.25, "controller"))
        self.assertEqual(resolve_visual_action("no_action", selected, active), (None, "no_action"))
        self.assertEqual(resolve_visual_action("controller", selected, {}), (None, "no_action"))
        with self.assertRaises(PermissionError):
            resolve_visual_action("controller", {"keyboard", "mouse"}, active)
        with self.assertRaises(ValueError):
            resolve_visual_action("keyboard", selected, {"keyboard": float("nan")})

    def test_manual_mouse_marks_accept_only_exact_float_directions_and_neutral(self):
        for action in (-1.0, 0.0, 1.0):
            with self.subTest(action=action):
                project, ticket, token, generation = self.aligned_project()
                row = self.aligned_capture(
                    project, ticket, token, generation, mouse_action=action,
                )
                self.assertIs(type(row.action), float)
                self.assertEqual((row.action, row.input_source), (action, "mouse"))
                self.assertEqual(len(project.examples), 1)

    def test_manual_mouse_marks_reject_bool_integer_and_nonfinite_values(self):
        for action in (True, 1, 0.5, float("nan"), float("inf"), float("-inf")):
            with self.subTest(action=action):
                project, ticket, token, generation = self.aligned_project()
                with self.assertRaises(ValueError):
                    self.aligned_capture(
                        project, ticket, token, generation, mouse_action=action,
                    )
                self.assertEqual(project.examples, ())
                self.assertEqual(project.recorder.pending_action, (None, "no_action"))

    def test_mouse_strength_percent_records_signed_float_actions(self):
        for percent in (-100, -37, 0, 42, 100):
            with self.subTest(percent=percent):
                project, ticket, token, generation = self.aligned_project()
                row = self.aligned_capture(
                    project, ticket, token, generation,
                    mouse_strength_percent=percent,
                )
                self.assertIs(type(row.action), float)
                self.assertEqual((row.action, row.input_source), (percent / 100.0, "mouse"))
                self.assertEqual(len(project.examples), 1)
                self.assertIsNone(project.action_alignment._frame_action)

        project, ticket, token, generation = self.aligned_project()
        row = self.aligned_capture(
            project, ticket, token, generation,
            mouse_action=None, mouse_strength_percent=25,
        )
        self.assertEqual((row.action, row.input_source), (0.25, "mouse"))

    def test_mouse_strength_percent_rejects_invalid_values_and_dual_actions(self):
        for percent in (True, 1.0, None, -101, 101, "50"):
            with self.subTest(percent=percent):
                project, ticket, token, generation = self.aligned_project()
                with self.assertRaises(ValueError):
                    self.aligned_capture(
                        project, ticket, token, generation,
                        mouse_strength_percent=percent,
                    )
                self.assertEqual(project.examples, ())
                self.assertEqual(project.recorder.pending_action, (None, "no_action"))
                self.assertIsNone(project.action_alignment._frame_action)

        project, ticket, token, generation = self.aligned_project()
        with self.assertRaises(ValueError):
            self.aligned_capture(
                project, ticket, token, generation,
                mouse_action=1.0, mouse_strength_percent=50,
            )
        self.assertEqual(project.examples, ())
        self.assertIsNone(project.action_alignment._frame_action)

    def test_mouse_strength_percent_rejects_stale_revoked_and_wrong_sources(self):
        for options in ({"frame_id": 2}, {"now_ms": 1511}):
            with self.subTest(options=options):
                project, ticket, token, generation = self.aligned_project()
                with self.assertRaises(PermissionError):
                    self.aligned_capture(
                        project, ticket, token, generation,
                        mouse_strength_percent=50, **options,
                    )
                self.assertEqual(project.examples, ())
                self.assertIsNone(project.action_alignment._frame_action)

        project, ticket, token, generation = self.aligned_project()
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation,
                mouse_strength_percent=50, scope_current=False,
            )
        self.assertEqual(project.examples, ())
        self.assertIsNone(project.action_alignment._frame_action)

        for source, scope_mode in (
            ("keyboard", "selected_window"),
            ("keyboard", "one_shot_region"),
            ("no_action", "selected_window"),
        ):
            with self.subTest(source=source, scope_mode=scope_mode):
                project, ticket, token, generation = self.aligned_project(
                    source=source, scope_mode=scope_mode,
                )
                with self.assertRaises(PermissionError):
                    self.aligned_capture(
                        project, ticket, token, generation,
                        mouse_strength_percent=50,
                    )
                self.assertEqual(project.examples, ())
                self.assertEqual(project.recorder.pending_action, (None, "no_action"))
                self.assertIsNone(project.action_alignment._frame_action)

    def test_mouse_strength_percent_clears_mark_when_capture_raises(self):
        project, ticket, token, generation = self.aligned_project()

        def fail_capture(*args, **kwargs):
            raise RuntimeError("synthetic capture failure")

        project.capture = fail_capture
        with self.assertRaises(RuntimeError):
            self.aligned_capture(
                project, ticket, token, generation,
                mouse_strength_percent=-25,
            )
        self.assertEqual(project.examples, ())
        self.assertEqual(project.recorder.pending_action, (None, "no_action"))
        self.assertIsNone(project.action_alignment._frame_action)

    def test_mouse_strength_percent_is_one_shot_and_predicts_median_strength(self):
        project, ticket, token, generation = self.aligned_project()
        for frame_id, percent in ((1, 20), (2, 40), (3, 60), (4, 80), (5, None), (6, None)):
            captured_at_ms = 1010 + (frame_id - 1) * 10
            frame_elapsed_ms = 10 + (frame_id - 1) * 10
            if frame_id > 1:
                project.action_alignment.bind_frame(
                    ticket, frame_id=frame_id, captured_at_ms=captured_at_ms,
                    frame_elapsed_ms=frame_elapsed_ms,
                    source_generation=generation, scope_token=token,
                    now_ms=captured_at_ms, scope_current=True, focused=True,
                )
            label = "menu" if frame_id <= 4 else "play"
            strength_values = {} if percent is None else {
                "mouse_strength_percent": percent,
            }
            row = self.aligned_capture(
                project, ticket, token, generation, frame_id=frame_id,
                captured_at_ms=captured_at_ms, now_ms=captured_at_ms + 1,
                frame_elapsed_ms=frame_elapsed_ms,
                label_id=1 if label == "menu" else 2,
                confirmed_label=label, image_label=label,
                **strength_values,
            )
            expected_source = "mouse" if percent is not None else "no_action"
            expected_action = percent / 100.0 if percent is not None else None
            self.assertEqual((row.action, row.input_source), (expected_action, expected_source))
        with pattern("menu") as image:
            prediction = project.predict(
                image, scope_current=True, focused=True, action_source="mouse",
            )
        self.assertEqual(prediction.status, "supported")
        self.assertEqual((prediction.action, prediction.action_support_count), (0.5, 4))

        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, frame_id=6,
                captured_at_ms=1060, now_ms=1061, frame_elapsed_ms=60,
                mouse_strength_percent=90,
            )
        self.assertEqual(len(project.examples), 6)

    def test_mouse_strength_percent_single_example_is_not_a_prediction(self):
        project, ticket, token, generation = self.aligned_project()
        self.aligned_capture(
            project, ticket, token, generation, mouse_strength_percent=40,
        )
        with pattern("menu") as image:
            prediction = project.predict(
                image, scope_current=True, focused=True, action_source="mouse",
            )
        self.assertIsNone(prediction)

    def test_manual_mouse_mark_cannot_replace_a_selected_window_keyboard_source(self):
        project, ticket, token, generation = self.aligned_project(source="keyboard")
        project.action_alignment.keyboard_event(
            ticket, "Right", True, source_generation=generation,
            scope_token=token, now_ms=1011, scope_current=True, focused=True,
        )
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, mouse_action=0.0,
            )
        self.assertEqual(project.examples, ())
        project.action_alignment.bind_frame(
            ticket, frame_id=2, captured_at_ms=1020, frame_elapsed_ms=20,
            source_generation=generation, scope_token=token, now_ms=1020,
            scope_current=True, focused=True,
        )
        row = self.aligned_capture(
            project, ticket, token, generation, frame_id=2,
            captured_at_ms=1020, now_ms=1021, frame_elapsed_ms=20,
        )
        self.assertEqual((row.action, row.input_source), (None, "no_action"))

    def test_one_shot_scope_records_mouse_strength_percent_once(self):
        project, ticket, token, generation = self.aligned_project(
            scope_mode="one_shot_region",
        )
        row = self.aligned_capture(
            project, ticket, token, generation, mouse_strength_percent=-75,
        )
        self.assertEqual((row.action, row.input_source), (-0.75, "mouse"))
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, mouse_strength_percent=25,
            )
        self.assertEqual(len(project.examples), 1)
        self.assertEqual(project.recorder.pending_action, (None, "no_action"))

    def test_manual_mouse_mark_cannot_forge_a_nonmouse_one_shot_source(self):
        project, ticket, token, generation = self.aligned_project(
            source="keyboard", scope_mode="one_shot_region",
        )
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, mouse_action=0.0,
            )
        self.assertEqual(project.examples, ())
        self.assertEqual(project.recorder.pending_action, (None, "no_action"))

    def test_manual_mouse_mark_rejects_expired_or_unmatched_frames(self):
        for options in (
            {"frame_id": 2},
            {"now_ms": 1511},
        ):
            with self.subTest(options=options):
                project, ticket, token, generation = self.aligned_project()
                with self.assertRaises(PermissionError):
                    self.aligned_capture(
                        project, ticket, token, generation,
                        mouse_action=-1.0, **options,
                    )
                self.assertEqual(project.examples, ())
                self.assertEqual(project.recorder.pending_action, (None, "no_action"))

    def test_manual_mouse_mark_is_consumed_once_for_a_displayed_frame(self):
        project, ticket, token, generation = self.aligned_project()
        row = self.aligned_capture(
            project, ticket, token, generation, mouse_action=1.0,
        )
        self.assertEqual((row.action, row.input_source), (1.0, "mouse"))
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, mouse_action=1.0,
                now_ms=1013,
            )
        self.assertEqual(len(project.examples), 1)

    def test_manual_mouse_mark_consume_failure_rejects_the_row_and_clears_action(self):
        project, ticket, token, generation = self.aligned_project()
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation,
                mouse_action=-1.0, frame_elapsed_ms=11,
            )
        self.assertEqual(project.examples, ())
        self.assertEqual(project.recorder.pending_action, (None, "no_action"))
        self.assertIsNone(project.action_alignment._frame_action)

    def test_one_shot_scope_can_record_an_explicit_mouse_mark_once(self):
        project, ticket, token, generation = self.aligned_project(
            scope_mode="one_shot_region",
        )
        row = self.aligned_capture(
            project, ticket, token, generation, mouse_action=0.0,
        )
        self.assertIs(type(row.action), float)
        self.assertEqual((row.action, row.input_source), (0.0, "mouse"))
        with self.assertRaises(PermissionError):
            self.aligned_capture(
                project, ticket, token, generation, mouse_action=0.0,
                now_ms=1013,
            )
        self.assertEqual(len(project.examples), 1)


class PreviewClickStrengthTests(unittest.TestCase):
    def test_odd_width_maps_left_center_and_right_symmetrically(self):
        frame_size = (80, 60)
        displayed_size = (5, 3)
        bounds = (0, 0, 80, 60)
        self.assertEqual(preview_click_strength((0, 1), displayed_size, frame_size, bounds), -100)
        self.assertEqual(preview_click_strength((2, 1), displayed_size, frame_size, bounds), 0)
        self.assertEqual(preview_click_strength((4, 1), displayed_size, frame_size, bounds), 100)

    def test_even_width_maps_both_middle_pixels_to_zero_and_rounds_symmetrically(self):
        frame_size = (80, 60)
        displayed_size = (8, 4)
        bounds = (0, 0, 80, 60)
        values = tuple(
            preview_click_strength((x, 2), displayed_size, frame_size, bounds)
            for x in range(8)
        )
        self.assertEqual(values, (-100, -67, -33, 0, 0, 33, 67, 100))

    def test_nonintegral_projection_accepts_only_complete_display_pixels(self):
        frame_size = (101, 65)
        displayed_size = (10, 6)
        bounds = (21, 11, 81, 55)
        self.assertEqual(preview_click_strength((3, 2), displayed_size, frame_size, bounds), -100)
        self.assertEqual(preview_click_strength((7, 4), displayed_size, frame_size, bounds), 100)
        for point in ((2, 2), (5, 1), (8, 4), (5, 5)):
            with self.subTest(point=point):
                with self.assertRaises(ValueError):
                    preview_click_strength(point, displayed_size, frame_size, bounds)

    def test_adjacent_mask_is_allowed_and_positive_intersection_is_refused(self):
        frame_size = (80, 60)
        displayed_size = frame_size
        bounds = (16, 16, 48, 32)
        adjacent = ((48, 16, 64, 32),)
        self.assertEqual(
            preview_click_strength((16, 16), displayed_size, frame_size, bounds, masks=adjacent),
            -100,
        )
        with self.assertRaises(ValueError):
            preview_click_strength(
                (16, 16), displayed_size, frame_size, bounds,
                masks=((47, 16, 48, 32),),
            )

    def test_small_projected_region_or_height_is_refused(self):
        with self.assertRaises(ValueError):
            preview_click_strength((0, 20), (2, 60), (80, 60), (0, 0, 80, 60))
        with self.assertRaises(ValueError):
            preview_click_strength((4, 0), (8, 1), (80, 60), (0, 1, 80, 17))

    def test_inclusive_and_exclusive_projected_edges(self):
        frame_size = (64, 48)
        displayed_size = frame_size
        bounds = (8, 8, 40, 32)
        self.assertEqual(preview_click_strength((8, 8), displayed_size, frame_size, bounds), -100)
        self.assertEqual(preview_click_strength((39, 31), displayed_size, frame_size, bounds), 100)
        for point in ((7, 8), (40, 8), (8, 7), (8, 32), (-1, 8), (64, 8)):
            with self.subTest(point=point):
                with self.assertRaises(ValueError):
                    preview_click_strength(point, displayed_size, frame_size, bounds)

    def test_noncentral_pixels_keep_minimum_signed_strength(self):
        frame_size = (202, 16)
        bounds = (0, 0, 202, 16)
        self.assertEqual(preview_click_strength((99, 8), frame_size, frame_size, bounds), -1)
        self.assertEqual(preview_click_strength((100, 8), frame_size, frame_size, bounds), 0)
        self.assertEqual(preview_click_strength((101, 8), frame_size, frame_size, bounds), 0)
        self.assertEqual(preview_click_strength((102, 8), frame_size, frame_size, bounds), 1)

    def test_invalid_types_and_integer_limits_raise_value_error(self):
        frame_size = (80, 60)
        bounds = (0, 0, 80, 60)
        invalid_calls = (
            ((True, 0), (5, 3), frame_size, bounds, ()),
            ((0.0, 0), (5, 3), frame_size, bounds, ()),
            ((0, 0), (True, 3), frame_size, bounds, ()),
            ((0, 0), (5, 3.0), frame_size, bounds, ()),
            ((0, 0), (5, 3), (True, 60), bounds, ()),
            ((0, 0), (5, 3), (8193, 60), bounds, ()),
            ((0, 0), (8193, 1), frame_size, bounds, ()),
            ((0, 0), (8192, 8192), frame_size, bounds, ()),
            ((0, 0), (5, 3), frame_size, (0, 0, True, 60), ()),
            ((0, 0), (5, 3), frame_size, (-1, 0, 80, 60), ()),
            ((0, 0), (5, 3), frame_size, bounds, ((80, 0, 81, 1),)),
            ((0, 0), (5, 3), frame_size, bounds, ((0, 0, 1, True),)),
            ((0, 0), (5, 3), frame_size, bounds, ((0, 0, 1, 1),) * 65),
        )
        for point, display, frame, region, masks in invalid_calls:
            with self.subTest(point=point, display=display, frame=frame, region=region):
                with self.assertRaises(ValueError):
                    preview_click_strength(point, display, frame, region, masks=masks)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode03
# Layout: OpenAI-Codex_layout_architect
