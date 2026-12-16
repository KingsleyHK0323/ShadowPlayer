"""Offline synthetic checks for local scene-history comparison. OpenAI-Codex."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest

_SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.devices.window_geometry import MonitorGeometry, WindowGeometry
from shadowplayer_worker.perception.scene_history import (
    SceneHistorySession,
    StaleSceneReading,
    format_scene_history,
)
from shadowplayer_worker.perception.scope_reading import NumericConflict, review_scope_reading_scene


class SceneHistorySessionTests(unittest.TestCase):
    @staticmethod
    def event(category, order, *, bounds=(.10, .10, .20, .20), confidence=.90):
        return SimpleNamespace(
            name=f"Private event label {category}",
            meaning="Private synthetic event meaning",
            confidence=confidence,
            bounds=bounds,
            order=order,
            scene_kind=category,
        )

    @classmethod
    def review(cls, *events, text_rows=(), masks=(), source_size=(100, 100), png_size=None):
        rows = tuple(
            event if getattr(event, "order", None) == index
            else replace_event_order(event, index)
            for index, event in enumerate(events)
        )
        result = SimpleNamespace(text=tuple(text_rows), events=rows, modality="scope_reading")
        return review_scope_reading_scene(
            result, source_size=source_size,
            png_size=source_size if png_size is None else png_size, masks=masks,
        )

    @staticmethod
    def scope(marker="scope-secret"):
        current_key = (
            3,
            (41, 52, 63, 74, "private-window-title", marker, (100, 100), None),
            "selected_window",
            (0, 0, 100, 100),
            (100, 100),
            (100, 100),
            (),
        )
        return (current_key, 3, "monitor", 8123)

    @staticmethod
    def geometry(*, dpi=144, right_monitor=1920):
        topology = (
            MonitorGeometry(10, (-1920, 0, 0, 1080), False),
            MonitorGeometry(20, (0, 0, right_monitor, 1080), True),
        )
        return WindowGeometry(
            client_size=(800, 600),
            client_origin=(-1800, 100),
            client_end=(-1000, 700),
            dpi=dpi,
            monitor_handle=10,
            monitor_bounds=(-1920, 0, 0, 1080),
            topology=topology,
        )

    @classmethod
    def geometry_scope(cls, geometry, *, masks=()):
        current_key = (
            9,
            (111, 222, 333, 444, "private-window-title", "selected",
             (800, 600), geometry),
            "selected_window",
            (-1800, 100, -1000, 700),
            (800, 600),
            (800, 600),
            tuple(masks),
        )
        return (current_key, 9, "monitor", 987654)

    def add(self, session, scene_review, frame_id, captured_at_ms, *, scope=None, is_current=lambda: True):
        return session.review(
            scene_review,
            scope=self.scope() if scope is None else scope,
            frame_id=frame_id,
            captured_at_ms=captured_at_ms,
            is_current=is_current,
        )

    def test_first_confirmed_frame_requires_a_later_read_and_reports_coverage(self):
        session = SceneHistorySession()
        history = self.add(session, self.review(self.event("icon", 0)), 1, 1000)

        self.assertEqual(history.comparison_status, "needs_later_frame")
        self.assertIsNone(history.previous_frame_id)
        self.assertEqual(history.current_frame_id, 1)
        self.assertEqual(history.current_captured_at_ms, 1000)
        self.assertEqual(history.current_event_count, 1)
        self.assertIn("current frame reported icon", format_scene_history(history))
        self.assertIn("A later confirmed frame is needed", format_scene_history(history))
        self.assertIn("Categories not reported", format_scene_history(history))

    def test_exact_boxes_pair_categories_independently_of_response_order(self):
        session = SceneHistorySession()
        earlier = self.review(
            self.event("icon", 0, bounds=(.10, .10, .20, .20)),
            self.event("object", 1, bounds=(.55, .10, .20, .20)),
        )
        later = self.review(
            self.event("object", 0, bounds=(.55, .10, .20, .20)),
            self.event("menu", 1, bounds=(.10, .10, .20, .20)),
        )

        self.add(session, earlier, 10, 1000)
        history = self.add(session, later, 11, 1800)
        by_box = {row.source_box: row for row in history.rows}

        self.assertEqual(by_box[(10, 10, 30, 30)].status, "different_category_reported")
        self.assertEqual(by_box[(10, 10, 30, 30)].earlier_category, "icon")
        self.assertEqual(by_box[(10, 10, 30, 30)].later_category, "menu")
        self.assertEqual(by_box[(55, 10, 75, 30)].status, "same_category_reported")
        self.assertEqual(history.previous_frame_id, 10)
        self.assertEqual(history.current_frame_id, 11)
        self.assertEqual(history.current_captured_at_ms - history.previous_captured_at_ms, 800)

    def test_evidence_at_the_existing_threshold_can_be_compared(self):
        session = SceneHistorySession()
        earlier = self.review(self.event("icon", 0, confidence=.75))
        later = self.review(self.event("icon", 0, confidence=.75))
        self.add(session, earlier, 1, 100)
        history = self.add(session, later, 2, 200)

        self.assertEqual(history.rows[0].status, "same_category_reported")

    def test_nearby_boxes_are_separate_one_sided_reports_not_object_motion(self):
        session = SceneHistorySession()
        self.add(session, self.review(self.event("icon", 0, bounds=(.10, .10, .20, .20))), 1, 100)
        history = self.add(
            session, self.review(self.event("icon", 0, bounds=(.11, .10, .20, .20))), 2, 200,
        )

        self.assertEqual(
            {row.status for row in history.rows},
            {"earlier_only_reported", "later_only_reported"},
        )
        details = format_scene_history(history)
        self.assertIn("earlier reported icon only", details)
        self.assertIn("later reported icon only", details)
        self.assertIn("does not establish appearance, disappearance, object identity", details)

    def test_maximum_disjoint_reports_fit_the_ui_result_limit_without_truncation(self):
        earlier_events = []
        later_events = []
        for row in range(6):
            for column in range(4):
                earlier_bounds = (column * .125, row * .16, .10, .12)
                if row == 5 and column == 3:
                    earlier_bounds = (440 / 480, 280 / 300, 40 / 480, 20 / 300)
                earlier_events.append(self.event(
                    "icon", len(earlier_events),
                    bounds=earlier_bounds,
                ))
                later_events.append(self.event(
                    "object", len(later_events),
                    bounds=((column + 4) * .125, row * .16, .10, .12),
                ))
        earlier = self.review(*earlier_events, source_size=(480, 300))
        later = self.review(*later_events, source_size=(480, 300))
        session = SceneHistorySession()
        self.add(session, earlier, 100, 10_000)
        history = self.add(session, later, 101, 10_500)

        details = format_scene_history(history)
        self.assertEqual(len(history.rows), 48)
        self.assertEqual(sum(row.status == "earlier_only_reported" for row in history.rows), 24)
        self.assertEqual(sum(row.status == "later_only_reported" for row in history.rows), 24)
        self.assertIn((440, 280, 480, 300), {row.source_box for row in history.rows})
        self.assertLessEqual(len(details), 8192)
        self.assertIn("Frames 100 → 101", details)
        self.assertIn("Box (", details)
        self.assertIn("does not establish appearance", details)
        self.assertNotIn("Private event label", details)

    def test_unknown_low_confidence_and_duplicate_boxes_require_review(self):
        session = SceneHistorySession()
        first = self.review(
            self.event("unknown", 0, bounds=(.10, .10, .20, .20)),
            self.event("menu", 1, bounds=(.55, .10, .20, .20), confidence=.749),
            self.event("object", 2, bounds=(.10, .55, .20, .20)),
            self.event("object", 3, bounds=(.10, .55, .20, .20)),
        )
        second = self.review(
            self.event("unknown", 0, bounds=(.10, .10, .20, .20)),
            self.event("menu", 1, bounds=(.55, .10, .20, .20), confidence=.749),
            self.event("object", 2, bounds=(.10, .55, .20, .20)),
        )

        self.add(session, first, 1, 100)
        history = self.add(session, second, 2, 200)

        self.assertTrue(history.rows)
        self.assertTrue(all(row.status == "needs_review" for row in history.rows))
        self.assertIn("Human review is needed", format_scene_history(history))

    def test_same_box_category_conflict_and_numeric_conflict_never_compare_positive(self):
        session = SceneHistorySession()
        conflict = self.review(
            self.event("object", 0, bounds=(.70, .10, .20, .20)),
            self.event("character", 1, bounds=(.70, .10, .20, .20)),
        )
        numeric_text = (
            SimpleNamespace(text="Private score", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=80),
            SimpleNamespace(text="Private score", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=90),
        )
        numeric_conflict = self.review(
            self.event("objective", 0, bounds=(.70, .10, .20, .20)),
            text_rows=numeric_text,
        )

        self.add(session, conflict, 1, 100)
        history = self.add(session, numeric_conflict, 2, 200)

        self.assertTrue(history.current_numeric_conflict)
        self.assertTrue(all(row.status == "needs_review" for row in history.rows))
        self.assertIn("Numeric evidence conflicted", format_scene_history(history))

    def test_upstream_single_text_diagonal_conflict_is_retained_as_review_needed(self):
        session = SceneHistorySession()
        baseline = self.review(self.event("objective", 0, bounds=(.70, .10, .20, .20)))
        mismatch = self.review(
            self.event("objective", 0, bounds=(.70, .10, .20, .20)),
            text_rows=(SimpleNamespace(
                text="Score: 12", language="en", confidence=.9,
                bounds=(.1, .1, .2, .2), value=13,
            ),),
        )
        self.assertEqual(
            [(item.first_text_index, item.second_text_index)
             for item in mismatch.verification.conflicts],
            [(0, 0)],
        )

        self.add(session, baseline, 1, 100)
        history = self.add(session, mismatch, 2, 200)

        self.assertTrue(history.current_numeric_conflict)
        self.assertEqual(history.rows[0].status, "needs_review")

    def test_all_pair_bound_accepts_diagonal_conflicts_and_rejects_invalid_pairs(self):
        text_rows = (
            SimpleNamespace(text="Score: 12", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=13),
            SimpleNamespace(text="Score: 14", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=15),
        )
        scene = self.review(
            self.event("objective", 0, bounds=(.70, .10, .20, .20)),
            text_rows=text_rows,
        )
        pairs = tuple(
            (item.first_text_index, item.second_text_index)
            for item in scene.verification.conflicts
        )
        self.assertEqual(pairs, ((0, 0), (0, 1), (1, 1)))
        self.assertEqual(len(pairs), 2 * (2 + 1) // 2)

        session = SceneHistorySession()
        baseline = self.review(self.event("objective", 0, bounds=(.70, .10, .20, .20)))
        self.add(session, baseline, 1, 100)
        accepted = self.add(session, scene, 2, 200)
        self.assertTrue(all(row.status == "needs_review" for row in accepted.rows))

        invalid_conflicts = (
            (NumericConflict(1, 0),),
            (NumericConflict(0, 2),),
            (NumericConflict(0, 0), NumericConflict(0, 0)),
        )
        for conflicts in invalid_conflicts:
            with self.subTest(conflicts=conflicts):
                invalid_verification = replace(scene.verification, conflicts=conflicts)
                invalid_scene = replace(scene, verification=invalid_verification)
                with self.assertRaisesRegex(ValueError, "no longer current or valid"):
                    self.add(session, invalid_scene, 3, 300)

    def test_thirty_two_text_rows_accept_the_full_five_hundred_twenty_eight_pair_bound(self):
        text_rows = tuple(
            SimpleNamespace(
                text=f"Score: {index}", language="en", confidence=.9,
                bounds=(.1, .1, .2, .2), value=index + 100,
            )
            for index in range(32)
        )
        scene = self.review(
            self.event("objective", 0, bounds=(.70, .10, .20, .20)),
            text_rows=text_rows,
        )
        pairs = tuple(
            (item.first_text_index, item.second_text_index)
            for item in scene.verification.conflicts
        )
        self.assertEqual(len(pairs), 32 * 33 // 2)
        self.assertEqual(pairs[0], (0, 0))
        self.assertEqual(pairs[-1], (31, 31))

        session = SceneHistorySession()
        baseline = self.review(self.event("objective", 0, bounds=(.70, .10, .20, .20)))
        self.add(session, baseline, 1, 100)
        history = self.add(session, scene, 2, 200)
        self.assertTrue(history.current_numeric_conflict)
        self.assertEqual(history.rows[0].status, "needs_review")

    def test_empty_reports_and_unreported_categories_do_not_imply_absence(self):
        session = SceneHistorySession()
        empty = self.review()
        self.add(session, empty, 1, 100)
        history = self.add(session, empty, 2, 200)

        self.assertEqual(history.comparison_status, "compared")
        self.assertEqual(history.rows, ())
        self.assertIn("No event boxes were reported", format_scene_history(history))
        self.assertIn("does not establish that no categories or objects were present", format_scene_history(history))

    def test_scope_change_and_gap_over_thirty_seconds_start_new_baselines(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 1, 1000)
        changed_scope = self.add(session, scene, 2, 1500, scope=self.scope("new-mask-or-source"))
        self.assertEqual(changed_scope.comparison_status, "needs_later_frame")

        boundary = self.add(session, scene, 3, 31_500, scope=self.scope("new-mask-or-source"))
        self.assertEqual(boundary.comparison_status, "compared")
        expired = self.add(session, scene, 4, 61_501, scope=self.scope("new-mask-or-source"))
        self.assertEqual(expired.comparison_status, "needs_later_frame")
        self.assertIsNone(expired.previous_frame_id)

    def test_stale_frame_or_time_keeps_the_newest_baseline(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 10, 1000)
        self.add(session, scene, 12, 1200)

        with self.assertRaises(StaleSceneReading):
            self.add(session, scene, 11, 1300)
        with self.assertRaises(StaleSceneReading):
            self.add(session, scene, 12, 1300)
        with self.assertRaises(StaleSceneReading):
            self.add(session, scene, 13, 1199)
        with self.assertRaises(StaleSceneReading):
            self.add(session, scene, 13, 1200)
        result = self.add(session, scene, 14, 1400)
        self.assertEqual(result.previous_frame_id, 12)

    def test_false_non_boolean_or_raising_currentness_clears_the_baseline(self):
        for callback in (lambda: False, lambda: 1, self.raising_currentness):
            with self.subTest(callback=callback):
                session = SceneHistorySession()
                scene = self.review(self.event("icon", 0))
                self.add(session, scene, 1, 100)
                with self.assertRaisesRegex(ValueError, "no longer current"):
                    self.add(session, scene, 2, 200, is_current=callback)
                fresh = self.add(session, scene, 3, 300)
                self.assertEqual(fresh.comparison_status, "needs_later_frame")

    def test_currentness_callback_is_never_run_from_a_non_owner_thread(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 1, 100)
        called = []
        errors = []

        def invoke_from_worker():
            try:
                self.add(session, scene, 2, 200, is_current=lambda: called.append(True) or True)
            except ValueError as error:
                errors.append(str(error))

        worker = threading.Thread(target=invoke_from_worker)
        worker.start()
        worker.join()

        self.assertEqual(called, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("owner thread", errors[0])
        fresh = self.add(session, scene, 3, 300)
        self.assertEqual(fresh.comparison_status, "needs_later_frame")

    @staticmethod
    def raising_currentness():
        raise RuntimeError("private callback detail")

    def test_late_invalid_callback_does_not_clear_a_newer_reentrant_result(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 1, 100)
        calls = 0

        def currentness():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.add(session, scene, 2, 200)
                return False
            return True

        with self.assertRaisesRegex(ValueError, "no longer current"):
            self.add(session, scene, 3, 300, is_current=currentness)
        later = self.add(session, scene, 4, 400)
        self.assertEqual(later.previous_frame_id, 2)

    def test_inconsistent_review_clears_baseline_without_retaining_text(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 1, 100)
        invalid = replace(scene, unreported_kinds=())
        with self.assertRaisesRegex(ValueError, "no longer current or valid"):
            self.add(session, invalid, 2, 200)
        fresh = self.add(session, scene, 3, 300)
        self.assertEqual(fresh.comparison_status, "needs_later_frame")

    def test_scope_hmac_accepts_equal_geometry_instances_and_negative_coordinates(self):
        session = SceneHistorySession()
        first_geometry = self.geometry()
        equal_geometry = self.geometry()
        self.assertIsNot(first_geometry, equal_geometry)
        scope_one = self.geometry_scope(first_geometry)
        scope_two = self.geometry_scope(equal_geometry)
        scene = self.review(self.event("icon", 0))

        self.add(session, scene, 1, 100, scope=scope_one)
        history = self.add(session, scene, 2, 200, scope=scope_two)

        self.assertEqual(history.comparison_status, "compared")
        self.assertLess(first_geometry.client_origin[0], 0)
        self.assertEqual(history.rows[0].status, "same_category_reported")

    def test_dpi_and_topology_changes_do_not_reuse_the_previous_baseline(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        self.add(session, scene, 1, 100, scope=self.geometry_scope(self.geometry()))
        changed_dpi = self.add(
            session, scene, 2, 200, scope=self.geometry_scope(self.geometry(dpi=192)),
        )
        self.assertEqual(changed_dpi.comparison_status, "needs_later_frame")
        changed_topology = self.add(
            session, scene, 3, 300,
            scope=self.geometry_scope(self.geometry(dpi=192, right_monitor=2560)),
        )
        self.assertEqual(changed_topology.comparison_status, "needs_later_frame")

    def test_scope_encoding_accepts_bounded_sixty_four_mask_and_monitor_topology(self):
        monitors = [MonitorGeometry(1, (0, 0, 1920, 1080), True)]
        monitors.extend(
            MonitorGeometry(index, (index * 1000, 0, index * 1000 + 900, 1080), False)
            for index in range(2, 65)
        )
        geometry = WindowGeometry(
            client_size=(800, 600), client_origin=(10, 10), client_end=(810, 610),
            dpi=144, monitor_handle=1, monitor_bounds=(0, 0, 1920, 1080),
            topology=tuple(monitors),
        )
        masks = tuple((index, index, index + 1, index + 1) for index in range(64))
        session = SceneHistorySession()
        scope = self.geometry_scope(geometry, masks=masks)

        history = self.add(session, self.review(self.event("icon", 0)), 1, 100, scope=scope)
        self.assertEqual(history.comparison_status, "needs_later_frame")

    def test_arbitrary_scope_object_is_rejected_without_calling_repr(self):
        class UnsafeScopeObject:
            called = False

            def __repr__(self):
                self.called = True
                raise AssertionError("repr must not be called")

        session = SceneHistorySession()
        unsafe = UnsafeScopeObject()
        scope = (((1, 2, 3, 4, "title", "kind", (100, 100), unsafe),), 1, "monitor", 1)
        with self.assertRaisesRegex(ValueError, "no longer current or valid"):
            self.add(
                session, self.review(self.event("icon", 0)), 1, 100, scope=scope,
            )
        self.assertFalse(unsafe.called)

    def test_results_are_immutable_and_contain_no_names_meanings_or_raw_scope(self):
        session = SceneHistorySession()
        scene = self.review(self.event("icon", 0))
        result = self.add(session, scene, 1, 100)
        serialized = "\n".join((repr(session), repr(result), format_scene_history(result)))

        self.assertNotIn("Private event label", serialized)
        self.assertNotIn("Private synthetic event meaning", serialized)
        self.assertNotIn("private-window-title", serialized)
        self.assertNotIn("scope-secret", serialized)
        with self.assertRaises(FrozenInstanceError):
            result.current_frame_id = 99
        session.clear()
        fresh = self.add(session, scene, 2, 200)
        self.assertEqual(fresh.comparison_status, "needs_later_frame")


def replace_event_order(event, order):
    return SimpleNamespace(
        name=event.name,
        meaning=event.meaning,
        confidence=event.confidence,
        bounds=event.bounds,
        order=order,
        scene_kind=event.scene_kind,
    )


if __name__ == "__main__":
    unittest.main()
