"""Scope isolation and monitor-selection tests. OpenAI-Codex."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.ai_assist import ReviewRecord
from shadowplayer_worker.scope_preview import (
    APP_PAGE_IDS, APP_PREFERENCE_SCHEMA, Target, app_preferences_path, focus_was_lost,
    load_app_preferences, monitor_snapshot, save_app_preferences, save_monitor_log,
    page_transition_actions, selection, snapshot,
)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.target = Target(100, 101, 102, "Fixture", "TestWindow", (800, 450))
        self.api = Mock()
        self.api.identify.return_value = self.target
        self.api.render.return_value.size = self.target.size

    def test_reverse_drag_rounds_inward(self):
        self.assertEqual(selection((99, 99), (1, 1), (100, 100), (250, 150)), (3, 2, 247, 148))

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

    def test_monitor_log_is_bounded_attribution_only_and_no_overwrite(self):
        review = ReviewRecord("left", True, "accepted", 0.9, "align", "local", "ollama_local", "fixture")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitor.json"
            save_monitor_log(path, ["preview started"], (review,))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "shadowplayer-monitor-log/1")
            self.assertEqual(payload["signature"], "OpenAI-Codex")
            self.assertEqual(payload["events"], ["preview started"])
            self.assertEqual(payload["ai_reviews"][0]["provider"], "ollama_local")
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


if __name__ == "__main__":
    unittest.main()
