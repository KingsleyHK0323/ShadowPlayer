"""Round-trip a reviewed visual ZIP through the app. OpenAI-Codex_SourceCode03."""

from contextlib import closing
from hashlib import sha256
from importlib import import_module
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

# Use the existing headless app fixture under both supported discovery package roots.
_fixture = import_module(f"{(__package__ or '').removesuffix('integration')}app.test_monitor_review_sequence")
from shadowplayer_worker.app import display_language, learning_read_ui, located_action_panel
from shadowplayer_worker.app.located_action_review import LocatedActionResult, LocatedActionReview
from shadowplayer_worker.app.visual_close import VisualSaveHistory
from shadowplayer_worker.learning.learning_package import prepare_learning_bundle_preview, save_package_preview
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.teaching.visual_teaching import (
    ACTION_SOURCES, MIN_PREDICTION_SUPPORT, VisualExample, extract_masked_region_feature,
)
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject
from shadowplayer_worker.teaching.visual_teaching_session import group_visual_examples


_SIZE = (256, 160)
_ANCHOR = (32, 20, 96, 84)
_MOVED = (110, 54)
_ACTIONS = (("keyboard", -1.0), ("mouse", 0.25), ("controller", 0.0))
_CALLBACKS = (
    "run_one_export_at_a_time", "capture_export_context", "export_context_is_current",
    "prepare_learning_file_dialog", "remember_installed_visual_projects",
    "remember_exported_visual_projects", "export_visual_project",
    "guard_learning_zip_load", "guard_learning_change", "learning_replacement_snapshot",
    "learning_zip_context_guard", "read_selected_learning_zip", "_prepare_visual_import",
    "_install_visual_import", "_rollback_visual_import", "load_visual_project",
    "screen_review_selection_changed", "frame_search_label_changed", "_located_action_binding",
    "clear_located_action_review", "sync_located_action_review", "schedule_located_action_poll",
    "start_located_action_review", "poll_located_action_review",
)


class _PanelWidget(_fixture._Widget):
    """Add the ttk operations used by the real action panel to the existing Tk fake."""

    def bind(self, sequence, callback, *, add=None):
        super().bind(sequence, callback)

    def winfo_exists(self):
        return not self.destroyed

    def state(self, flags):
        states = self.options.setdefault("states", set())
        for flag in flags:
            if flag.startswith("!"):
                states.discard(flag[1:])
            else:
                states.add(flag)

    def invoke(self):
        if "disabled" in self.options.get("states", ()):
            raise AssertionError("A disabled control cannot be invoked")
        self.options["command"]()


class VisualProjectRoundTripTests(unittest.TestCase):
    def _app(self):
        fixture = _fixture.MonitorReviewSequenceTests()
        self.addCleanup(fixture.doCleanups)
        with patch.object(_fixture, "SIZE", _SIZE):
            fixture.setUp()
        app = fixture.app
        tabs = Mock()
        tabs.select.return_value = ".visual"
        action_review = LocatedActionReview()
        self.addCleanup(action_review.cancel)
        self.addCleanup(app["frame_search_coordinator"].cancel)
        app.update(
            active_page="learning_data", learning_tabs=tabs, visual_data_content=".visual",
            visual_project_var=_fixture.Value("Fixture"), visual_project_combo=Mock(),
            visual_project_number=1, visual_save_history=VisualSaveHistory(),
            export_comparison_button=Mock(), export_numeric_button=Mock(),
            stop_active_teach_supplement=Mock(return_value=True),
            invalidate_comparison_view=Mock(), invalidate_teach_round_state=Mock(),
            record_recent_project=Mock(),
            learning_zip_load_active=[False], learning_change_busy=[False], teach_round_busy=False,
            teach_round_revision=0, pending_teach_stale=False, teach_round_temporal_selected=False,
            model=PlayStyle(), model_source_category="unknown",
            # OpenAI-Codex_SourceCode01: bind the real constructor for extracted callbacks.
            VisualTeachingProject=VisualTeachingProject,
            group_visual_examples=group_visual_examples, read_zip_responsively=self._read_zip,
            ZipReadBusy=learning_read_ui.ZipReadBusy, ZipReadCancelled=learning_read_ui.ZipReadCancelled,
            ZipReadFailed=learning_read_ui.ZipReadFailed,
            prepare_learning_bundle_preview=prepare_learning_bundle_preview, save_package_preview=save_package_preview,
            frame_search_ui=_fixture.visual_frame_search_ui, MIN_PREDICTION_SUPPORT=MIN_PREDICTION_SUPPORT,
            ACTION_SOURCES=ACTION_SOURCES, LocatedActionResult=LocatedActionResult,
            LocatedActionPanel=located_action_panel.LocatedActionPanel,
            located_action_review=action_review,
            frame_search_panel=_PanelWidget(), monitor_scroll_canvas=Mock(),
        )
        app.update(dict.fromkeys((
            "teach_controller", "imitate_controller", "temporal_policy", "pending_teach_plan",
            "teach_round_undo_token", "teach_round_undo_revision", "teach_round_undo_metadata",
            "teach_round_comparison_baseline", "located_action_available", "located_action_request",
            "located_action_after", "located_action_panel",
        )))
        app["root"].winfo_exists.return_value = 1
        app["root"].winfo_viewable.return_value = 1
        self._callbacks = {}
        self._timer_ids = count(1)
        app["root"].after.side_effect = self._after
        app["root"].after_cancel.side_effect = lambda token: self._callbacks.pop(token, None)
        self.addCleanup(app["frame_search_panel"].destroy)
        _fixture.install_callbacks(app, _CALLBACKS)
        return app, fixture.target

    def _read_zip(self, _root, reader, path, *, current):
        # Replace just the modal event loop. The original loader reads the actual file.
        self.assertIs(current(), True)
        result = reader(path)
        self.assertIs(current(), True)
        self.assertEqual((result.version, result.project.provenance.package_version), (6, 6))
        self.assertIsNone(result.project.play_style)
        self.assertIsNone(result.project.temporal_policy)
        return result

    def _after(self, _delay, callback):
        token = next(self._timer_ids)
        self._callbacks[token] = callback
        return token

    def _deliver_after_worker_exits(self, app, worker_name, timer_name):
        worker = app[worker_name]
        idle = Event()
        for _ in range(600):
            if not worker.busy:
                break
            idle.wait(0.005)
        else:
            self.fail(f"{worker_name} did not finish within the test wait")
        scheduled = app[timer_name]
        self.assertIsNotNone(scheduled)
        self._callbacks.pop(scheduled[1])()

    def _search(self, app, label, position):
        app["frame_search_label_var"].set(label)
        app["frame_search_label_changed"]()
        self.assertIs(app["start_frame_search"](), True, app["frame_search_status"].get())
        self._deliver_after_worker_exits(app, "frame_search_coordinator", "frame_search_after")
        found = app["frame_search_outcome"]
        self.assertIsNotNone(found, app["frame_search_status"].get())
        self.assertIn(found.status, ("supported", "unchanged"))
        self.assertEqual(found.planned_scales, found.completed_scales)
        self.assertIsNotNone(found.region)
        for actual, expected in zip(found.region[:2], position, strict=True):
            self.assertLessEqual(abs(actual - expected), 4)
        self.assertIs(app["frame_search_project"], app["visual_project"])
        self.assertIs(app["frame_search_model"], app["visual_project"].model)
        panel = app["located_action_panel"]
        self.assertEqual(panel.toggle.cget("text"), "Review taught actions")
        self.assertTrue(panel.toggle.master.visible)
        panel.toggle.invoke()
        self.assertEqual(panel.detail.cget("text"), "Choose an input source to review.")
        return panel

    def _review(self, app, panel, source, expected_status, expected_value, expected_text):
        panel.source_buttons[source].invoke()
        self.assertIsNotNone(app["located_action_request"])
        # Observe the result delivered to the real panel, before its formatter drops the numeric field.
        with patch.object(panel, "finish", wraps=panel.finish) as finish:
            self._deliver_after_worker_exits(app, "located_action_review", "located_action_after")
        finish.assert_called_once()
        result = finish.call_args.args[0]
        self.assertEqual((result.source, result.status), (source, expected_status))
        if expected_value is None:
            self.assertIsNone(result.value)
        else:
            self.assertIs(type(result.value), float)
            self.assertEqual(result.value, expected_value)
        self.assertEqual(panel.detail.cget("text"), expected_text)

    def test_confirmed_visual_zip_drives_located_action_review(self):
        with (TemporaryDirectory() as temporary,
              patch.object(display_language, "current", return_value="en-US"),
              patch.object(located_action_panel, "ttk", SimpleNamespace(
                  Frame=_PanelWidget, Button=_PanelWidget, Label=_PanelWidget, Style=Mock(),
              )),
              closing(Image.new("RGB", (64, 64), (24, 24, 24))) as cross,
              closing(Image.new("RGB", (64, 64), (24, 24, 24))) as bars,
              closing(Image.new("RGB", _SIZE, (24, 24, 24))) as scene):
            draw = ImageDraw.Draw(cross)
            draw.rectangle((8, 28, 56, 36), fill=(230, 230, 230))
            draw.rectangle((28, 8, 36, 56), fill=(230, 230, 230))
            draw = ImageDraw.Draw(bars)
            draw.rectangle((8, 8, 56, 18), fill=(210, 40, 40))
            draw.rectangle((8, 28, 40, 38), fill=(40, 210, 40))
            draw.rectangle((24, 46, 56, 56), fill=(40, 40, 210))
            anchor = tuple(pixel / axis for pixel, axis in zip(_ANCHOR, _SIZE * 2, strict=True))
            feature = extract_masked_region_feature(cross, mask_applied=True)
            bars_feature = extract_masked_region_feature(bars, mask_applied=True)
            rows = tuple(
                VisualExample(index + 1, feature, 1, "Cross", index * 20, 1, value, anchor, source)
                for index, (source, value) in enumerate(_ACTIONS * 2)
            ) + tuple(
                VisualExample(7 + index, bars_feature, 2, "Bars", index * 20, 2, None, anchor, "no_action")
                for index in range(2)
            )

            app, source_window = self._app()
            signal_model = app["model"]
            signal_rows = _fixture.scope_preview.learning_model_row_snapshot(signal_model)
            self.assertIs(type(signal_model), PlayStyle)
            self.assertEqual(signal_rows, (False, (), ()))
            self.assertEqual(signal_model.sample_count, 0)
            original = app["visual_project"]
            original.replace_examples(rows)
            path = Path(temporary).resolve() / "reviewed-visual.zip"
            app["filedialog"] = SimpleNamespace(
                asksaveasfilename=Mock(return_value=str(path)), askopenfilename=Mock(return_value=str(path)),
            )
            app["ttk"] = object()
            app["confirm_scrolled_preview"] = Mock(return_value=True)
            app["export_visual_project"]()
            self.assertIn("Exported the confirmed v6 visual bundle", app["status"].get())
            saved_bytes = path.read_bytes()
            approval = app["confirm_scrolled_preview"]
            approval.assert_called_once()
            archive_digest = sha256(saved_bytes).hexdigest()
            self.assertIn(archive_digest, approval.call_args.kwargs["hash_details"])
            app["api"].render.assert_not_called()

            # Start with an empty project so the search cannot accidentally use the original model.
            app["visual_project"] = VisualTeachingProject()
            app["visual_projects"] = {"Fixture": app["visual_project"]}
            def approve_import(_tk, _ttk, _root, title, _summary, *, hash_details, current):
                self.assertEqual(title, "Review visual learning bundle")
                self.assertIn(archive_digest, hash_details)
                self.assertIs(current(), True)
                self.assertEqual(app["visual_project"].examples, ())
                app["api"].render.assert_not_called()
                return True

            app["confirm_scrolled_preview"] = Mock(side_effect=approve_import)
            self.assertIs(app["load_visual_project"](), True, app["status"].get())
            app["confirm_scrolled_preview"].assert_called_once()
            imported = app["visual_project"]
            self.assertIsNot(imported, original)
            self.assertIsNot(imported.model, original.model)
            self.assertEqual(imported.examples, rows)
            self.assertIs(app["model"], signal_model)
            self.assertEqual(_fixture.scope_preview.learning_model_row_snapshot(app["model"]), signal_rows)
            self.assertIs(app["model"].ready, False)
            self.assertEqual(app["model"].sample_count, 0)
            self.assertIsNone(app["model_source"])
            self.assertEqual(app["model_source_category"], "unknown")
            self.assertIsNone(app["temporal_policy"])
            self.assertIsNone(app["frame"])
            self.assertIsNone(app["target"])
            self.assertIsNone(app["visual_scope_mode"])
            self.assertIsNone(app["located_action_panel"])
            self.assertIs(app["visual_teach_consent"].get(), False)
            app["api"].render.assert_not_called()

            # Explicitly confirm one new synthetic capture using the normal Monitor callback.
            scene.paste(cross, _MOVED)
            scene.paste(bars, _ANCHOR[:2])
            app["active_page"] = "monitor"
            app["messagebox"].askokcancel.return_value = True
            app["api"].render.side_effect = lambda *_args: scene.copy()
            app["confirm_monitor_window"]()
            app["api"].render.assert_called_once_with(source_window.handle, _SIZE)
            self.assertIs(app["_screen_review_is_authorized"](), True)
            self.assertIs(app["preview_running"], False)
            app["screen_review_project_tree"].selection.return_value = ("2",)
            app["screen_review_selection_changed"]()

            panel = self._search(app, "Label 1 · Cross", _MOVED)
            for source, value in _ACTIONS:
                with self.subTest(source=source):
                    message = ("Demonstrated neutral value: 0" if value == 0.0
                               else f"Demonstrated value: {value}")
                    self._review(app, panel, source, "supported", value,
                                 f"{source.title()}\n{message}\nSupporting examples: 2")

            panel = self._search(app, "Label 2 · Bars", _ANCHOR[:2])
            self._review(app, panel, "controller", "insufficient", None,
                         "Controller\nNo matching demonstration for this source.\nSupporting examples: 0")
            app["api"].render.assert_called_once()
            self.assertEqual(imported.examples, rows)
            self.assertIs(app["model"], signal_model)
            self.assertEqual(_fixture.scope_preview.learning_model_row_snapshot(app["model"]), signal_rows)
            self.assertEqual(path.read_bytes(), saved_bytes)
