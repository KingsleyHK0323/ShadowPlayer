"""Scope isolation and monitor-selection tests. OpenAI-Codex."""

from contextlib import redirect_stderr
import ast
from dataclasses import replace
import hashlib
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.ai_assist import ReviewRecord
from shadowplayer_worker.scope_preview import (
    APP_PAGE_IDS, APP_PAGE_LABELS, APP_PREFERENCE_SCHEMA, HOME_SECTION_LABELS, Target,
    UI_TEST_SCREEN2_ARGUMENT, UI_TEST_SCREEN2_GEOMETRY, UI_TEST_SCREEN2_TITLE,
    app_preferences_path, confirmed_learning_candidate, focus_was_lost,
    load_app_preferences, monitor_snapshot,
    page_transition_actions, parse_startup_options, save_app_preferences,
    save_monitor_log, selection, snapshot, window_presentation, accepted_label_not_added,
    review_context_is_current, AnalysisSession, OneShotSendGate, ScopeCheckLoop,
    selection_outward, format_package_preview,
)
from shadowplayer_worker.learning_package import (
    load_package, save_package, prepare_package_preview,
)
from shadowplayer_worker.play_style import PlayStyle


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.target = Target(100, 101, 102, "Fixture", "TestWindow", (800, 450))
        self.api = Mock()
        self.api.identify.return_value = self.target
        self.api.render.return_value.size = self.target.size

    def test_reverse_drag_rounds_inward(self):
        self.assertEqual(selection((99, 99), (1, 1), (100, 100), (250, 150)), (3, 2, 247, 148))

    def test_privacy_mask_drag_rounds_outward_in_both_directions(self):
        expected = (19, 21, 212, 176)
        self.assertEqual(
            selection_outward((10, 11), (110, 91), (333, 187), (640, 360)),
            expected,
        )
        self.assertEqual(
            selection_outward((110, 91), (10, 11), (333, 187), (640, 360)),
            expected,
        )
        self.assertEqual(
            selection_outward((-10, -5), (400, 220), (333, 187), (640, 360)),
            (0, 0, 640, 360),
        )
        with self.assertRaisesRegex(ValueError, "non-empty"):
            selection_outward((10, 10), (10, 91), (333, 187), (640, 360))

    def test_drag_clamped_to_source(self):
        self.assertEqual(selection((-1, -2), (300, 300), (200, 100), (400, 200)), (0, 0, 400, 200))

    def test_empty_and_invalid_regions_rejected(self):
        for end in ((0, 10), (10, 0), (-2, 2)):
            with self.assertRaises(ValueError):
                selection((0, 0), end, (100, 100), (800, 450))

    def test_no_implicit_selection(self):
        for target in (None, replace(self.target, handle=0)):
            with self.assertRaises(ValueError):
                snapshot(self.api, target)
        self.api.render.assert_not_called()

    def test_closed_minimized_or_replaced_window(self):
        for changed in (None, replace(self.target, pid=222), replace(self.target, thread=12),
                        replace(self.target, title="Different"), replace(self.target, size=(400, 230))):
            self.api.identify.return_value = changed
            with self.assertRaises(ValueError):
                snapshot(self.api, self.target)
        self.api.render.assert_not_called()

    def test_check_after_capture(self):
        self.api.identify.side_effect = [self.target, None]
        with self.assertRaises(ValueError):
            snapshot(self.api, self.target)
        self.api.render.return_value.close.assert_called_once()

    def test_unexpected_frame_size(self):
        self.api.render.return_value.size = (900, 450)
        with self.assertRaises(ValueError):
            snapshot(self.api, self.target)
        self.api.render.return_value.close.assert_called_once()

    def test_single_capture_and_no_fallback(self):
        self.assertIs(snapshot(self.api, self.target), self.api.render.return_value)
        self.api.render.assert_called_once_with(100, (800, 450))
        self.api.render.side_effect = OSError("unsupported")
        with self.assertRaises(OSError):
            snapshot(self.api, self.target)
        self.assertEqual(self.api.render.call_count, 2)

    def test_monitor_snapshot_crops_only_the_authorized_window(self):
        cropped = Mock()
        self.api.render.return_value.crop.return_value = cropped
        result = monitor_snapshot(self.api, self.target, (10, 20, 310, 320))
        self.assertIs(result, cropped)
        self.api.render.assert_called_once_with(100, self.target.size)
        self.api.render.return_value.crop.assert_called_once_with((10, 20, 310, 320))
        self.api.render.return_value.close.assert_called_once()

    def test_monitor_snapshot_rejects_out_of_bounds_crop_and_closes_frame(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            monitor_snapshot(self.api, self.target, (-1, 0, 20, 20))
        self.api.render.return_value.crop.assert_not_called()
        self.api.render.return_value.close.assert_called_once()

    def test_focus_loss_is_fail_closed(self):
        self.assertFalse(focus_was_lost(12, 12))
        self.assertTrue(focus_was_lost(12, 13))
        self.assertTrue(focus_was_lost(12, 0))

    def test_ai_label_outcome_uses_training_result_not_sample_count(self):
        self.assertTrue(accepted_label_not_added(True, False))
        self.assertFalse(accepted_label_not_added(True, True))
        self.assertFalse(accepted_label_not_added(False, False))
        with self.assertRaises(ValueError):
            accepted_label_not_added(1, False)

    def test_review_modal_rechecks_scope_and_suggestion_before_recording(self):
        session = AnalysisSession()
        suggestion, frame, target, observation = object(), object(), object(), (12, 30)
        inspection = SimpleNamespace(suggestion=suggestion)
        token = session.generation
        self.assertTrue(review_context_is_current(
            session, token, inspection, suggestion, observation, frame, target,
            inspection, observation, frame, target,
        ))
        self.assertFalse(review_context_is_current(
            session, token, inspection, suggestion, observation, frame, target,
            SimpleNamespace(suggestion=suggestion), observation, frame, target,
        ))
        inspection.suggestion = object()
        self.assertFalse(review_context_is_current(
            session, token, inspection, suggestion, observation, frame, target,
            inspection, observation, frame, target,
        ))
        inspection.suggestion = suggestion
        self.assertFalse(review_context_is_current(
            session, token, inspection, suggestion, observation, frame, target,
            inspection, tuple([12, 30]), frame, target,
        ))
        session.invalidate()
        self.assertFalse(review_context_is_current(
            session, token, inspection, suggestion, observation, frame, target,
            inspection, observation, frame, target,
        ))

    def test_review_modal_returns_before_using_cleared_result_when_scope_expires(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        review = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "review_ai")
        ask_index = next(index for index, node in enumerate(review.body)
                         if isinstance(node, ast.Assign)
                         and any(isinstance(child, ast.Call)
                                 and isinstance(child.func, ast.Attribute)
                                 and child.func.attr == "askstring"
                                 for child in ast.walk(node.value)))
        guard = review.body[ask_index + 1]
        self.assertIsInstance(guard, ast.If)
        self.assertIsInstance(guard.test, ast.UnaryOp)
        self.assertIsInstance(guard.test.op, ast.Not)
        self.assertIsInstance(guard.test.operand, ast.Call)
        self.assertIsInstance(guard.test.operand.func, ast.Name)
        self.assertEqual(guard.test.operand.func.id, "review_context_is_current")
        self.assertTrue(any(isinstance(child, ast.Return) for child in guard.body))

        session = AnalysisSession()
        inspection = SimpleNamespace(suggestion=object())
        observation = (3.0, 7.0)
        frame, target = object(), object()
        token = session.generation
        state = {"inspection": inspection, "observation": observation}

        def askstring_during_scope_invalidation():
            session.invalidate()
            state["inspection"] = None
            state["observation"] = None
            return "accepted because this looks correct"

        reason = askstring_during_scope_invalidation()
        self.assertEqual(reason, "accepted because this looks correct")
        self.assertFalse(review_context_is_current(
            session, token, inspection, inspection.suggestion, observation,
            frame, target, state["inspection"], state["observation"], frame, target,
        ))

    def test_ai_send_gate_rejects_unarmed_invalid_and_reused_tokens(self):
        gate = OneShotSendGate()
        self.assertFalse(gate.authorize(None))
        self.assertFalse(gate.authorize(-1))
        gate.arm(1)
        self.assertFalse(gate.authorize(True))
        self.assertTrue(gate.authorize(1))
        self.assertFalse(gate.authorize(1))

    def test_monitor_log_is_bounded_attribution_only_and_no_overwrite(self):
        review = ReviewRecord("left", True, "accepted", 0.9, "align", "local", "ollama_local", "fixture", False)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitor.json"
            save_monitor_log(path, ["preview started"], (review,))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "shadowplayer-monitor-log/1")
            self.assertEqual(payload["signature"], "OpenAI-Codex")
            self.assertEqual(payload["events"], ["preview started"])
            self.assertEqual(payload["ai_reviews"][0]["provider"], "ollama_local")
            self.assertFalse(payload["ai_reviews"][0]["training_label_added"])
            self.assertNotIn("api_key", path.read_text(encoding="utf-8"))
            self.assertNotIn("screenshot", path.read_text(encoding="utf-8"))
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                save_monitor_log(path, ["replacement"], ())
            self.assertEqual(path.read_bytes(), before)

    def test_monitor_log_rejects_unbounded_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "entries"):
                save_monitor_log(Path(directory) / "invalid.json", ["x"] * 201, ())

    def test_app_preferences_require_consent_and_persist_no_recent_metadata_without_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self.assertTrue(save_app_preferences(path, "recent_projects", False, [
                {"path": str(Path(directory) / "private.zip"), "sample_count": 9,
                 "updated_at": "2026-12-12T12:00:00+08:00"},
            ]))
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(document, {"schema": APP_PREFERENCE_SCHEMA, "storage_consent": False})
            self.assertEqual(load_app_preferences(path), {
                "storage_consent": False, "sidebar_mode": "quick_links", "recent_projects": [],
            })

    def test_app_preferences_round_trip_only_valid_recent_local_zips_with_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            project = Path(directory) / "learning.zip"
            rows = [
                {"path": str(project), "sample_count": 12,
                 "updated_at": "2026-12-12T12:00:00+08:00"},
                {"path": str(Path(directory) / "not-a-zip.json"), "sample_count": 12,
                 "updated_at": "2026-12-12T12:00:00+08:00"},
                {"path": str(project), "sample_count": 2049,
                 "updated_at": "2026-12-12T12:00:00+08:00"},
                {"path": "\\\\server\\share\\remote.zip", "sample_count": 3,
                 "updated_at": "2026-12-12T12:00:00+08:00"},
            ]
            self.assertTrue(save_app_preferences(path, "recent_projects", True, rows))
            self.assertEqual(load_app_preferences(path), {
                "storage_consent": True,
                "sidebar_mode": "recent_projects",
                "recent_projects": [{
                    "path": str(project), "name": "learning.zip", "sample_count": 12,
                    "updated_at": "2026-12-12T12:00:00+08:00",
                }],
            })

    def test_app_preferences_reject_invalid_and_oversized_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            path.write_text("{invalid", encoding="utf-8")
            self.assertFalse(load_app_preferences(path)["storage_consent"])
            path.write_text(json.dumps({
                "schema": "wrong", "storage_consent": True,
                "sidebar_mode": "recent_projects", "recent_projects": [],
            }), encoding="utf-8")
            self.assertFalse(load_app_preferences(path)["storage_consent"])
            path.write_bytes(b" " * (16 * 1024 + 1))
            self.assertEqual(load_app_preferences(path)["recent_projects"], [])

    def test_app_preferences_path_requires_a_local_absolute_profile(self):
        self.assertEqual(
            app_preferences_path(r"C:\Users\Example\AppData\Local"),
            Path(r"C:\Users\Example\AppData\Local") / "ShadowPlayer" / "app-preferences.json",
        )
        with patch.dict("os.environ", {"LOCALAPPDATA": ""}):
            self.assertIsNone(app_preferences_path(None))
        self.assertIsNone(app_preferences_path(r"\\server\share\profile"))

    def test_six_page_routes_preserve_or_clear_the_selected_scope_safely(self):
        self.assertEqual(APP_PAGE_IDS, ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data"))
        self.assertEqual(page_transition_actions(None, "home"), ())
        self.assertEqual(page_transition_actions("monitor", "ai_assist"), ("pause_scope",))
        self.assertEqual(page_transition_actions("ai_assist", "monitor"), ("restore_scope",))
        self.assertEqual(page_transition_actions("monitor", "teach"), ("clear_scope",))
        self.assertEqual(page_transition_actions("ai_assist", "home"), ("clear_scope",))
        self.assertEqual(page_transition_actions("teach", "imitate"), ("stop_play",))
        self.assertEqual(page_transition_actions("teach", "learning_data"), ("stop_play",))
        self.assertEqual(page_transition_actions("teach", "teach"), ())

    def test_six_page_routes_reject_unknown_destinations(self):
        with self.assertRaisesRegex(ValueError, "Unknown ShadowPlayer page"):
            page_transition_actions("home", "unsupported")

    def test_shared_navigation_labels_match_the_six_page_routes(self):
        self.assertEqual(tuple(APP_PAGE_LABELS), APP_PAGE_IDS)
        self.assertEqual(APP_PAGE_LABELS, {
            "home": "Home",
            "monitor": "Game Monitor",
            "teach": "Teach",
            "imitate": "Imitate",
            "ai_assist": "AI assist",
            "learning_data": "Learning data",
        })
        self.assertEqual(HOME_SECTION_LABELS, (
            ("overview", "Overview"),
            ("learning", "Learning and AI"),
            ("scope", "Safety and scope"),
        ))

    def test_cancelled_package_replacement_preserves_model_and_package_hash(self):
        current = PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            current.record(index / 32, 80 * action, 5, action)
        self.assertTrue(current.train())
        current.teach_quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 20,
            "direction_labels": 20,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        probes = ((-80, 5), (80, 5))
        rows_before = current.trained_samples()
        predictions_before = tuple(current.predict(*probe) for probe in probes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.zip"
            save_package(current, path)
            source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            candidate = load_package(path)
            self.assertIsNot(candidate, current)
            self.assertIs(confirmed_learning_candidate(current, candidate, False), current)
            self.assertEqual(current.trained_samples(), rows_before)
            self.assertEqual(tuple(current.predict(*probe) for probe in probes), predictions_before)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), source_hash)
            self.assertIs(confirmed_learning_candidate(current, candidate, True), candidate)
        with self.assertRaisesRegex(ValueError, "explicit"):
            confirmed_learning_candidate(current, candidate, 1)

    def test_zip_replacement_ui_paths_keep_confirmation_before_mutation(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def call_names(node):
            names = []
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    if isinstance(child.func, ast.Name):
                        names.append(child.func.id)
                    elif isinstance(child.func, ast.Attribute):
                        names.append(child.func.attr)
            return names

        for name in ("load_model", "load_recent_project"):
            calls = call_names(nested[name])
            self.assertIn("askokcancel", calls)
            self.assertIn("confirmed_learning_candidate", calls)
            self.assertIn("replace_learning_model", calls)
            candidate_line = min(
                node.lineno for node in ast.walk(nested[name])
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "confirmed_learning_candidate"
            )
            replace_line = min(
                node.lineno for node in ast.walk(nested[name])
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "replace_learning_model"
            )
            self.assertLess(candidate_line, replace_line)

    def test_learning_page_and_teach_embed_show_quality_summary(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        refresh = nested["refresh_learning_summary"]
        refresh_names = {
            node.func.id if isinstance(node.func, ast.Name)
            else node.func.attr if isinstance(node.func, ast.Attribute) else ""
            for node in ast.walk(refresh) if isinstance(node, ast.Call)
        }
        self.assertIn("format_quality_summary", refresh_names)
        quality_callback = nested["game_quality_changed"]
        self.assertTrue(any(
            isinstance(node, ast.Attribute) and node.attr == "teach_quality"
            for node in ast.walk(quality_callback)
        ))
        teach_embed = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "create_embedded_play"
            and any(keyword.arg == "embedded_mode"
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value == "Teach" for keyword in node.keywords)
        )
        self.assertTrue(any(
            keyword.arg == "quality_changed"
            and isinstance(keyword.value, ast.Name)
            and keyword.value.id == "game_quality_changed"
            for keyword in teach_embed.keywords
        ))

    def test_non_gui_shell_wires_routes_home_sections_and_settings_return(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(
            node for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )

        def calls_in(node):
            names = set()
            for child in ast.walk(node):
                if not isinstance(child, ast.Call):
                    continue
                if isinstance(child.func, ast.Name):
                    names.add(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    names.add(child.func.attr)
            return names

        route_loop = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.For)
            and isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Attribute)
            and node.iter.func.attr == "items"
            and isinstance(node.iter.func.value, ast.Name)
            and node.iter.func.value.id == "APP_PAGE_LABELS"
        )
        section_loop = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.For)
            and isinstance(node.iter, ast.Name)
            and node.iter.id == "HOME_SECTION_LABELS"
        )
        self.assertIn("show_page", calls_in(route_loop))
        self.assertIn("show_home_section", calls_in(section_loop))

        nested_functions = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("open_settings", calls_in(main))
        settings_calls = calls_in(nested_functions["open_settings"])
        self.assertIn("show_home_panel", settings_calls)
        self.assertIn("destroy", settings_calls)
        self.assertNotIn("show_page", settings_calls)
        self.assertNotIn(
            "active_page",
            {
                child.id for child in ast.walk(nested_functions["open_settings"])
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
            },
        )

    def test_scope_check_loop_has_one_timer_and_cancels_when_page_is_left(self):
        class FakeScheduler:
            def __init__(self):
                self.next_id = 0
                self.pending = {}

            def after(self, delay, callback):
                self.next_id += 1
                self.pending[self.next_id] = (delay, callback)
                return self.next_id

            def after_cancel(self, timer_id):
                self.pending.pop(timer_id, None)

            def tick(self):
                timer_id = next(iter(self.pending))
                _delay, callback = self.pending.pop(timer_id)
                callback()

        scheduler = FakeScheduler()
        active = {"page": "home"}
        checks = []
        loop = ScopeCheckLoop(
            scheduler.after, scheduler.after_cancel,
            lambda: active["page"] in ("monitor", "ai_assist"),
            lambda: checks.append(active["page"]),
        )
        active["page"] = "monitor"
        loop.start()
        for _ in range(20):
            active["page"] = "ai_assist" if active["page"] == "monitor" else "monitor"
            loop.start()
        self.assertEqual(len(scheduler.pending), 1)
        scheduler.tick()
        self.assertEqual(checks, ["monitor"])
        self.assertEqual(len(scheduler.pending), 1)
        loop.start()
        self.assertEqual(len(scheduler.pending), 1)
        active["page"] = "home"
        loop.stop()
        self.assertEqual(len(scheduler.pending), 0)
        self.assertFalse(loop.pending)

    def test_scope_check_loop_is_wired_to_page_lifecycle_and_close(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def calls(node):
            return [child for child in ast.walk(node) if isinstance(child, ast.Call)]

        page_calls = [
            child.func.attr for child in calls(nested["show_page"])
            if isinstance(child.func, ast.Attribute)
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id == "scope_check_loop"
        ]
        self.assertIn("start", page_calls)
        self.assertIn("stop", page_calls)
        self.assertTrue(any(
            isinstance(child.func, ast.Attribute)
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id == "scope_check_loop"
            and child.func.attr == "stop"
            for child in calls(nested["close_app"])
        ))
        self.assertFalse(any(
            isinstance(child.func, ast.Attribute)
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id == "root"
            and child.func.attr == "after"
            for child in calls(nested["check"])
        ))

    def test_package_export_preview_shows_exact_snapshot_and_bounded_sensitive_fields(self):
        model = PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            model.record(index / 30, action * 50, 5, action)
        self.assertTrue(model.train())
        plan = prepare_package_preview(
            model, source_category="unknown",
            consent_scope="this_local_export_only",
        )
        text = format_package_preview(plan)
        self.assertIn(f"Archive: {plan.size_bytes:,} bytes", text)
        self.assertIn(plan.sha256, text)
        self.assertIn("manifest.json:", text)
        self.assertIn("samples.json:", text)
        self.assertIn("source category: unknown", text)
        self.assertIn("this_local_export_only", text)
        self.assertIn("elapsed_seconds, dx, dy, action", text)
        self.assertIn("sample preview (first 3 row(s) only)", text.lower())
        self.assertIn("not encrypted", text)

    def test_learning_zip_export_requires_preview_confirmation_before_exact_plan_save(self):
        source_path = (
            Path(__file__).resolve().parents[2]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        export = next(node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name == "export_selected")
        calls = sorted(
            (node for node in ast.walk(export) if isinstance(node, ast.Call)),
            key=lambda node: node.lineno,
        )

        def line_for(name):
            return min(node.lineno for node in calls
                       if (isinstance(node.func, ast.Name) and node.func.id == name)
                       or (isinstance(node.func, ast.Attribute) and node.func.attr == name))

        self.assertLess(line_for("prepare_package_preview"), line_for("format_package_preview"))
        self.assertLess(line_for("format_package_preview"), line_for("askokcancel"))
        self.assertLess(line_for("askokcancel"), line_for("save_package_preview"))
        preview_call = next(node for node in calls
                            if isinstance(node.func, ast.Name)
                            and node.func.id == "prepare_package_preview")
        keywords = {item.arg: item.value for item in preview_call.keywords}
        self.assertEqual(ast.literal_eval(keywords["source_category"]), "unknown")
        self.assertEqual(ast.literal_eval(keywords["consent_scope"]), "this_local_export_only")

    def test_screen2_ui_test_launch_is_explicit_and_preserves_normal_defaults(self):
        self.assertFalse(parse_startup_options([]).ui_test_screen2)
        options = parse_startup_options([UI_TEST_SCREEN2_ARGUMENT])
        self.assertTrue(options.ui_test_screen2)
        self.assertEqual(window_presentation(False), ("ShadowPlayer", "1600x900"))
        self.assertEqual(
            window_presentation(options.ui_test_screen2),
            (UI_TEST_SCREEN2_TITLE, UI_TEST_SCREEN2_GEOMETRY),
        )

    def test_screen2_ui_test_launch_rejects_unrecognized_arguments(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            parse_startup_options(["--not-a-shadowplayer-option"])


if __name__ == "__main__":
    unittest.main()
