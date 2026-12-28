"""Exercise the Monitor's masked bar-review sequence with synthetic frames.

OpenAI-Codex_SourceCode01
OpenAI-Codex_SourceCode03
OpenAI-Codex_SourceCode02
"""

from dataclasses import replace
from datetime import datetime
from os import getpid
from queue import Empty, Queue
from threading import Event, Lock
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from .test_pending_mask_ui import Value, install_callbacks
from .test_search_area_picker import _Widget
from .test_visual_frame_search_ui import _model as fitted_search_model
from shadowplayer_worker.app import display_language, monitor_ui, scope_preview, search_area_picker
from shadowplayer_worker.app import visual_frame_search_ui
from shadowplayer_worker.devices.window_action import MAX_CAPTURE_AGE_SECONDS
from shadowplayer_worker.app.preview_polling import discard_dimension_mismatch
from shadowplayer_worker.app.visual_frame_search_ui import FrameSearchCoordinator
from shadowplayer_worker.devices.human_input import format_quality_summary
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry
from shadowplayer_worker.perception.bar_measurement import calibrate, measure, sample_bar
from shadowplayer_worker.perception.observation_locator import LocationSession
from shadowplayer_worker.perception.scope_reading import NumericReadingSession
from shadowplayer_worker.providers.ai_assist import ProviderConfig
from shadowplayer_worker.providers.ai_request_preview import ReviewEpoch
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject


SIZE = (64, 40)
BAR = (8, 8, 48, 20)
OLD_MASK = (1, 1, 3, 3)
NEW_MASK = (54, 24, 60, 30)

_CALLBACKS = (
    "begin", "finish", "begin_mask_selection", "cancel_mask_selection",
    "retained_scope_snapshot", "retained_scope_snapshot_is_current",
    "_current_visual_source_is_current", "retained_scope_source_is_current",
    "current_reading_scope_key", "local_change_scope_is_current",
    "bar_selection_conflicts", "bar_operation_is_current", "current_bar_measurement_context",
    "bar_frame_was_bound", "sync_bar_measurement_frame", "draw_bar_measurement_region",
    "set_bar_measurement_form", "update_bar_measurement_controls", "clear_bar_measurement",
    "cancel_bar_measurement_gesture", "apply_bar_measurement_rectangle",
    "sample_current_bar", "confirm_bar_colors_and_calibrate", "measure_current_bar",
    "update_preview_display_size", "poll_preview", "pause_monitoring", "stop_monitoring", "discard_preview_results",
    "confirm_monitor_window", "allow", "handle_focus_loss", "clear",
    "optional_mask_scope_ready", "update_ai_scope_summary", "update_ai_buttons", "update_export_button",
    "vision_review_image_problem", "update_vision_review_guidance", "monitor_vision_consent_is_visible",
    "update_monitor_vision_consent_hint", "monitor_capture_selection_is_current",
    "supplementary_teach_guidance", "pending_teach_guidance", "unavailable_temporal_guidance",
    "refresh_learning_summary",
    "refresh_monitor_presentation", "update_monitor_buttons", "show",
    "clear_reading_baseline", "clear_numeric_confirmation", "clear_numeric_reading",
    "refresh_numeric_confirmation_button", "clear_scene_history",
    # OpenAI-Codex_SourceCode05: retain the real signal cancellation callback.
    "cancel_signal_analysis", "invalidate_analysis",
    "clear_historical_candidate", "_cancel_historical_work", "update_historical_controls",
    "historical_binding_is_current", "historical_local_configuration_is_current",
    "clear_location_preview", "refresh_ai_location_choices",
    "invalidate_local_change_comparison", "set_local_change_details",
    "update_local_change_controls", "note_local_change_frame_arrived",
    "cancel_visual_mouse_click", "cancel_pending_region_selection", "stop_active_practice",
    "invalidate_digit_strip", "cancel_digit_strip_selection", "stop_visual_teaching",
    "_release_visual_inputs", "clear_visual_alignment", "clear_visual_prediction",
    "update_one_direction_controls", "update_mouse_record_controls", "_visual_enabled_sources",
    "visual_keyboard_focus_is_ready", "render_visual_examples", "clear_visual_evaluation",
    "set_visual_evaluation_status", "render_visual_project_export_choices",
    "refresh_screen_review_choices", "refresh_frame_search_label_choices", "_screen_review_project_rows",
    "invalidate_screen_review", "clear_screen_review_appearance", "update_screen_review_controls",
    "clear_frame_search", "_cancel_frame_search_after", "draw_frame_search_result",
    "_frame_search_selected_region", "_visual_scope_is_current", "_screen_review_is_authorized",
    "_valid_frame_search_region", "_frame_search_picker_available", "_frame_search_picker_has_focus",
    "_frame_search_live_binding", "_close_frame_search_picker", "_invalidate_frame_search_picker",
    "open_frame_search_picker", "start_frame_search", "current_configured_secrets",
    "_schedule_frame_search_poll", "_schedule_frame_search_idle", "poll_frame_search",
    "poll_frame_search_idle", "_finish_frame_search", "check", "check_location_preview",
)


def preview_photo(image):
    width, height = image.size
    return SimpleNamespace(width=lambda: width, height=lambda: height)


class MonitorReviewSequenceTests(unittest.TestCase):
    def setUp(self):
        bounds = (0, 0, *SIZE)
        geometry = make_window_geometry(
            SIZE, (0, 0), SIZE, 96, 1, bounds, (MonitorGeometry(1, bounds, True),),
        )
        self.target = scope_preview.Target(31, 41, 51, "Synthetic source", "Fixture", SIZE, geometry)
        api = Mock(spec=("identify", "foreground_pid", "render"))
        api.identify.return_value = self.target
        api.foreground_pid.return_value = getpid()
        project = VisualTeachingProject()
        self.app = app = dict(vars(scope_preview))
        app.update(
            signal_analysis_job=None,
            active_page="monitor", language=display_language, monitor_ui=monitor_ui, api=api,
            target=self.target, items=[self.target], source_label="Synthetic source",
            source_rect=bounds, source_size=SIZE, visual_scope_mode="selected_window",
            visual_frame_id=1, visual_frame_captured_at_ms=0, visual_scope_generation=2,
            visual_scope_time_origin=10.0, visual_frame_captured_at_monotonic=10.0,
            frame_timestamp="synthetic", frame=self.image(16, (OLD_MASK,)), vision_masks=[OLD_MASK],
            preview_running=True, preview_generation=1, preview_stop_event=Event(),
            preview_lock=Lock(), preview_results=Queue(), preview_poll_loop=Mock(), Empty=Empty,
            preview_display_size=[None], preview_thumbnails={}, preview_poll_active=False,
            ui_test_screen2=False, monotonic=lambda: 10.0, datetime=datetime,
            Image=Image, ImageTk=SimpleNamespace(PhotoImage=preview_photo), tk=tk,
            ProviderConfig=ProviderConfig, discard_dimension_mismatch=discard_dimension_mismatch,
            visual_project=project, visual_projects={"Fixture": project},
            session=scope_preview.AnalysisSession(), ai_review_epoch=ReviewEpoch(),
            historical_review_epoch=ReviewEpoch(), ai_send_gate=scope_preview.OneShotSendGate(),
            numeric_reading_session=NumericReadingSession(), location_session=LocationSession(),
            frame_search_coordinator=FrameSearchCoordinator(), frame_search_ui=visual_frame_search_ui,
            # OpenAI-Codex_SourceCode01: leave action-panel behavior to its callback integration tests.
            clear_located_action_review=Mock(), sync_located_action_review=Mock(),
            vision_review_rendered_frame=None, ai_local_model_proof=None,
            monitor_capture_recovery=[None],
            SearchAreaPicker=search_area_picker.SearchAreaPicker, MAX_CAPTURE_AGE_SECONDS=MAX_CAPTURE_AGE_SECONDS,
            bar_measurement_state=scope_preview.BarMeasurementReviewState(),
            bar_direction_tokens={"Left to right": "left_to_right"},
            bar_direction_edges={"left_to_right": ("left edge", "right edge")},
            sample_bar=sample_bar, calibrate_bar=calibrate, measure_bar=measure,
            format_quality_summary=format_quality_summary, Queue=Queue,
            imitation_strategy=Value("PlayStyle"), temporal_runtime_policy=None,
        )
        self.addCleanup(self.close_retained_frame)
        self.addCleanup(app["frame_search_coordinator"].cancel)
        app.update(dict.fromkeys("""
            start photo fixed_crop_snapshot narrow_gesture_snapshot
            visual_scope_display_geometry digit_strip_panel digit_strip_selection_snapshot
            visual_region_frame_id visual_region_generation region_selection_token region_selection_cancel
            visual_alignment_context visual_controller_after visual_controller_session visual_mouse_click_binding
            visual_mouse_click_press visual_mouse_click_button visual_prediction_token visual_prediction
            visual_prediction_binding visual_evaluation_job visual_export_tree screen_review_plan
            screen_review_appearance_session screen_review_project_signature frame_search_snapshot
             frame_search_frame frame_search_selection frame_search_project frame_search_model frame_search_label
             frame_search_outcome frame_search_picker
            frame_search_token frame_search_after location_display one_direction_action_panel
            one_direction_keyboard_button practice_run practice_window practice_context practice_poll_after
            practice_poll_ticket bar_selection_start bar_selection_snapshot bar_selection_generation
            local_change_reference local_change_result reading_baseline reading_baseline_scope
            reading_baseline_frame_id reading_baseline_captured_at_ms ai_config ai_local_model_proof
            ai_location_context ai_inspection ai_observation ai_visual_verification ai_signal_binding
            ai_active_mailbox ai_worker_scope ai_worker_after ai_worker_token ai_result_request_token
            ai_review_token historical_request_permit historical_review_mailbox historical_review_after
            historical_review_plan historical_review_suggestion historical_comparison_result
            historical_comparison_dataset historical_comparison_examples historical_comparison_model
            historical_comparison_examples_digest historical_comparison_model_digest historical_comparison_holdout
            historical_review_busy_kind model model_source workspace_panel pending_teach_outcome
        """.split()))
        app.update(dict.fromkeys("""
            crop_mode mask_mode visual_region_mode digit_strip_selection_mode visual_keyboard_focus
            screen_review_updating_choices frame_search_shutdown bar_measurement_mode local_change_busy
            ai_worker_busy ai_review_busy historical_review_busy ai_reviewed comparison_busy
        """.split(), False))
        app.update(dict.fromkeys("""
            visual_scope_revision location_revision frame_search_generation frame_search_page_revision
            local_change_generation mask_selection_generation
            reading_baseline_revision historical_review_generation bar_measurement_generation
        """.split(), 0))
        for name in """
            numeric_selection_epoch numeric_reading_revision scene_history_revision
            scene_history_expiry_serial bar_roles_revision
        """.split():
            app[name] = [0]
        for name in """
            numeric_reading_ticket numeric_reading_expiry numeric_confirmation_pending
            numeric_confirmation_expiry scene_history_ticket scene_history_session scene_history_expiry
            primary_display_dpi_window
        """.split():
            app[name] = [None]
        app.update(
            bar_form_update=[False], one_direction_focus_handoff=[False], export_operation_active=[False],
            bar_selection_masks=(), visual_pressed_keys=set(), visual_source_vars={},
            region_delivery_images={}, frame_search_label_choices={}, one_direction_buttons={},
            screen_review_snapshots=[], screen_review_projects_by_slot={}, review_examples=(), log_lines=[],
            ai_reviews=SimpleNamespace(records=()), location_views={
                name: {"selector": Mock(), "message": Value("")} for name in ("monitor_ai", "ai")
            },
        )

        # Only the window-manager/device boundary and Tk ports are replaced.
        for name in """
            status live_badge bar_sample_text bar_measurement_status numeric_history_text
            frame_search_status frame_search_label_var screen_review_bounds_text screen_review_status
            ai_scope_summary ai_scope_crop_hint_text ai_text analysis_text scene_category_history_text
            vision_review_guidance monitor_vision_consent_copy
            historical_suggestion_text historical_review_status local_change_status visual_prediction_text
            visual_region_status visual_project_status visual_mouse_strength_var learning_summary
            learning_quality_summary bar_direction_var bar_x_var bar_y_var bar_width_var bar_height_var
        """.split():
            app[name] = Value("")
        for name in """
            visual_teach_consent screen_review_confirmed export_training export_model export_log
            export_review_provenance vision_scope_reviewed scene_category_history_opt_in bar_roles_confirmed
        """.split():
            app[name] = Value(False)
        app["numeric_confirmation_busy"] = [False]
        app["offset_x"], app["offset_y"] = Value("0"), Value("0")
        for name in """
            root canvas picker messagebox monitor_guide monitor_tools offset_x_box offset_y_box
            bar_select_button bar_apply_button bar_sample_button bar_calibrate_button bar_measure_button
            bar_clear_button numeric_confirmation_button preview_start_button preview_pause_button
            preview_stop_button ai_scope_monitor_button ai_mask_tools_button ai_scope_mask_hint
            ai_scope_crop_hint ai_page_toolbar ai_inspect_button ai_page_inspect_button ai_read_button
            ai_page_read_button vision_scope_review_check ai_page_vision_check mask_cancel_button
            monitor_vision_guidance ai_page_vision_guidance monitor_vision_consent_label
            ai_accept_button ai_page_accept_button ai_reject_button ai_page_reject_button
            review_provenance_choice export_button learning_export_button learning_open_teach_button
            learning_quality_label local_change_save_button local_change_compare_button
            local_change_clear_button local_change_details_button local_change_details_frame
             local_change_details_text frame_search_label_combo frame_search_run_button frame_search_area_button
            frame_search_panel frame_search_picker_button frame_search_cancel_button frame_search_clear_button screen_review_preview_button
            screen_review_consent_check screen_review_run_button screen_review_clear_button
            historical_request_button historical_adopt_button historical_reject_button
            historical_export_button visual_record_button visual_keyboard_focus_button
            visual_mouse_left_button visual_mouse_stop_button visual_mouse_right_button
            visual_mouse_strength_scale visual_mouse_strength_button visual_evaluation_panel
            visual_evaluation_summary visual_review_frame visual_review_actions visual_export_selection
            visual_remove_button visual_export_button
        """.split():
            app[name] = Mock(name=name)
        for name in ("review_tree", "screen_review_project_tree", "screen_review_result_tree",
                     "visual_review_tree", "visual_evaluation_tree"):
            app[name] = Mock(name=name)
            app[name].selection.return_value = ()
            app[name].get_children.return_value = ()
        app["picker"].current.return_value = 0
        app["monitor_vision_consent_label"].winfo_manager.return_value = ""
        app["root"].focus_displayof.return_value = SimpleNamespace(winfo_toplevel=lambda: app["root"])
        app["root"].grab_current.return_value = None
        app["canvas"].winfo_width.return_value = 328
        app["canvas"].winfo_height.return_value = 188
        app["canvas"].winfo_viewable.return_value = 1
        install_callbacks(app, _CALLBACKS)
        app["show"]()
        app["pause_monitoring"]()

    def close_retained_frame(self):
        if self.app["frame"] is not None:
            self.app["frame"].close()

    def image(self, filled, masks=()):
        with Image.new("RGB", SIZE, (18, 30, 190)) as frame:
            ImageDraw.Draw(frame).rectangle((8, 8, 8 + filled - 1, 19), fill=(235, 32, 20))
            retained = scope_preview.apply_exclusion_masks(frame, masks)
        self.addCleanup(retained.close)
        return retained

    def test_preview_render_rechecks_generation_after_idle(self):
        # OpenAI-Codex_SourceCode01: an idle callback may stop the preview.
        app = self.app
        app["preview_running"] = True
        generation = app["preview_generation"]
        app["canvas"].reset_mock()
        app["canvas"].update_idletasks.side_effect = lambda: app.update(
            preview_generation=generation + 1,
        )
        app["ImageTk"] = SimpleNamespace(PhotoImage=Mock())
        app["show"](preview_frame=app["frame"], preview_token=generation)
        app["canvas"].delete.assert_not_called()
        app["ImageTk"].PhotoImage.assert_not_called()

    def deliver_preview(self, filled):
        app = self.app
        self.assertFalse(app["preview_running"])
        app["preview_running"] = True
        generation = app["preview_generation"]
        elapsed_ms = app["visual_frame_captured_at_ms"] + 200
        stamp = scope_preview.PreviewCaptureStamp(
            "synthetic", elapsed_ms, app["visual_scope_time_origin"] + elapsed_ms / 1000,
        )
        app["preview_results"].put((generation, self.image(filled, tuple(app["vision_masks"])), stamp, None))
        app["poll_preview"](generation)
        self.assertTrue(app["preview_results"].empty())
        self.assert_button("bar_measure_button", "disabled")
        app["pause_monitoring"]()

    def assert_button(self, name, state):
        self.app[name].configure.assert_called_with(state=state)

    def calibrate_paused_frame(self):
        app = self.app
        app["bar_direction_var"].set("Left to right")
        for name, value in zip(("bar_x_var", "bar_y_var", "bar_width_var", "bar_height_var"),
                               ("8", "8", "40", "12"), strict=True):
            app[name].set(value)
        app["apply_bar_measurement_rectangle"]()
        self.assertEqual(app["bar_measurement_state"].region, BAR)
        app["sample_current_bar"]()
        app["confirm_bar_colors_and_calibrate"]()
        self.assertIsNone(app["bar_measurement_state"].calibration)
        app["bar_roles_confirmed"].set(True)
        app["confirm_bar_colors_and_calibrate"]()
        self.assertIsNotNone(app["bar_measurement_state"].calibration)
        self.assert_button("bar_measure_button", "disabled")

    def measure_pixels(self, expected):
        app = self.app
        self.assert_button("bar_measure_button", "normal")
        app["measure_current_bar"]()
        state = app["bar_measurement_state"]
        self.assertEqual(state.measurement.filled_pixels, expected)
        self.assertEqual(state.measurement.axis_length, 40)
        self.assertEqual(state.measurement_token.frame_id, app["visual_frame_id"])
        self.assertEqual(state.measurement_token, state.current)
        return state.measurement

    def test_selected_area_search_requires_a_current_unmasked_selection(self):
        # OpenAI-Codex_SourceCode05: exercise the real area gate and selected-area reset.
        app = self.app
        app["screen_review_project_tree"].selection.return_value = ("1",)
        app["frame_search_label_choices"]["Label 1 · Synthetic"] = (1, "Synthetic")
        app["frame_search_label_var"].set("Label 1 · Synthetic")
        app["update_screen_review_controls"]()
        self.assert_button("frame_search_run_button", "normal")
        self.assert_button("frame_search_area_button", "disabled")
        self.assert_button("frame_search_picker_button", "normal")

        selected = app["visual_project"].select_region(SIZE, (10, 6, 34, 24), tuple(app["vision_masks"]))
        app["visual_region_frame_id"] = app["visual_frame_id"]
        app["visual_region_generation"] = app["visual_scope_generation"]
        app["update_screen_review_controls"]()
        self.assertIs(app["_frame_search_selected_region"](), selected)
        self.assert_button("frame_search_area_button", "normal")

        app["frame_search_selection"] = selected
        self.assertTrue(app["clear_frame_search"]())
        self.assertIsNone(app["frame_search_selection"])
        self.assertIs(app["visual_project"].region_selection, selected)
        self.assert_button("frame_search_area_button", "normal")

        app["vision_masks"].append((30, 10, 37, 12))
        app["update_screen_review_controls"]()
        self.assertIsNone(app["_frame_search_selected_region"]())
        self.assert_button("frame_search_area_button", "disabled")

    def select_picker_project(self):
        app = self.app
        self.assertIsNotNone(app["visual_project"].replace_examples(fitted_search_model().examples))
        app["screen_review_project_signature"] = scope_preview.screen_review_catalog_signature(
            app["_screen_review_project_rows"](),
        )
        app["screen_review_project_tree"].selection.return_value = ("1",)
        app["frame_search_label_choices"].update({"Cross": (1, "cross"), "Bars": (2, "bars")})
        app["frame_search_label_var"].set("Cross")

    def open_picker(self):
        # Keep the real picker and its owner callbacks. Replace only the Tk widget factories.
        app = self.app
        # OpenAI-Codex_SourceCode05: reuse the picker widget port, including key validation and timers.
        root = app["root"]

        class PickerWidget(_Widget):
            def bind(self, sequence, callback, add=None):
                super().bind(sequence, callback)

            def winfo_exists(self):
                return not self.destroyed

            def winfo_toplevel(self):
                return root

            def focus_displayof(self):
                return root.focus_displayof()

            def focus_set(self):
                root.focus_displayof.return_value = self

        class PickerCanvas(PickerWidget):
            def __init__(self, parent=None, **options):
                super().__init__(parent, widget_class="Canvas", **options)

        def widget(parent, widget_class, requested_width, **options):
            control = PickerWidget(parent, widget_class=widget_class, **options)
            control.width = 180
            control.requested_width = requested_width
            return control

        viewport = PickerCanvas()
        viewport.width = 180
        viewport.tk.call = Mock(wraps=viewport.tk.call)
        search_panel = widget(viewport, "TFrame", 180)
        app["frame_search_panel"] = search_panel
        host = widget(search_panel, "TFrame", 180)
        host.destroy = Mock(wraps=host.destroy)
        app["ttk"] = SimpleNamespace(Frame=Mock(return_value=host))
        panel = widget(host, "TFrame", 180)
        panel.after_cancel = Mock(wraps=panel.after_cancel)
        panel.destroy = Mock(wraps=panel.destroy)

        def make_frame(parent, **options):
            if parent is host:
                panel.configure(**options)
                return panel
            return widget(parent, "TFrame", 180, **options)

        style = Mock(return_value=SimpleNamespace(lookup=Mock(return_value="TkDefaultFont")))
        ttk = SimpleNamespace(
            Frame=make_frame,
            Label=lambda parent, **options: widget(parent, "TLabel", 44, **options),
            Entry=lambda parent, **options: widget(parent, "TEntry", 42, **options),
            Button=lambda parent, **options: widget(parent, "TButton", 84, **options),
            Style=style,
        )
        with (
                patch.multiple(search_area_picker, ttk=ttk, Canvas=PickerCanvas, BaseWidget=PickerWidget,
                               ImageTk=SimpleNamespace(PhotoImage=Mock())),
                patch.object(search_area_picker, "_find_scroll_canvas",
                             wraps=search_area_picker._find_scroll_canvas) as lookup,
                patch.object(search_area_picker, "bind_reveal", wraps=search_area_picker.bind_reveal) as reveal,
        ):
            self.assertIs(app["open_frame_search_picker"](), True)
        lookup.assert_called_once_with(host)
        view = app["frame_search_picker"][2]._view
        controls = (view.coordinates_button, *view.entries, *view.action_buttons, view.narrow_button)
        self.assertEqual([binding.args for binding in reveal.call_args_list],
                         [(control, viewport) for control in controls])
        self.assertTrue(all("<FocusIn>" in control.callbacks for control in controls))
        self.assertEqual(view.canvas.cget("takefocus"), False)

        def focusable_children(parent):
            for child in parent.children:
                if child.winfo_class() in ("TButton", "TEntry"):
                    yield child
                yield from focusable_children(child)

        self.assertEqual(tuple(focusable_children(panel)), (
            view.coordinates_button, *view.entries, view.narrow_button, *view.action_buttons,
        ))
        style.assert_called_once_with(view.narrow_button.master)
        style.return_value.lookup.assert_called_with("TButton", "font")
        viewport.tk.call.assert_any_call("font", "measure", "TkDefaultFont",
                                         display_language.text("Narrow around center"))
        self.assertEqual(view.action_buttons[1].cget("text"), display_language.text("Cancel"))
        return host, panel, view.action_buttons[1].options["command"]

    def enter_picker_bounds(self, view, bounds):
        for entry, edge in zip(view.entries, bounds, strict=True):
            entry.delete(0, "end")
            entry.insert(0, str(edge))

    def test_picker_button_requires_authorization_and_no_conflicting_operation(self):
        app = self.app
        self.select_picker_project()
        refresh = app["update_screen_review_controls"]
        refresh()
        self.assertIs(app["_screen_review_is_authorized"](), True)
        self.assert_button("frame_search_picker_button", "normal")

        app["ttk"] = SimpleNamespace(Frame=Mock())
        app["api"].foreground_pid.return_value = 0
        refresh()
        self.assertIs(app["_screen_review_is_authorized"](), False)
        self.assert_button("frame_search_picker_button", "disabled")
        self.assertIs(app["open_frame_search_picker"](), False)
        app["api"].foreground_pid.return_value = getpid()

        conflicts = {
            "active_page": "ai_assist", "preview_running": True, "frame_search_shutdown": True,
            "mask_mode": True, "crop_mode": True, "visual_region_mode": True,
            "digit_strip_selection_mode": True, "bar_measurement_mode": True, "start": object(),
            "region_selection_token": object(), "ai_worker_busy": True, "ai_review_busy": True,
            "historical_review_busy": True, "practice_run": SimpleNamespace(is_active=True),
            "one_direction_action_panel": SimpleNamespace(state=lambda: SimpleNamespace(pending=True)),
            "frame_search_token": 3,
        }
        for name, value in conflicts.items():
            with self.subTest(conflict=name), patch.dict(app, {name: value}):
                refresh()
                self.assert_button("frame_search_picker_button", "disabled")
                self.assertIs(app["open_frame_search_picker"](), False)
        refresh()
        self.assert_button("frame_search_picker_button", "normal")
        app["ttk"].Frame.assert_not_called()
        app["api"].render.assert_not_called()

    def test_picker_region_rejects_invalid_bounds_and_accepts_a_mask_edge(self):
        validate = self.app["_valid_frame_search_region"]
        self.assertIs(validate((3, 0, 19, 16)), True)
        for bounds in ((2, 0, 18, 16), (3, 0, 18, 16), (3, 0, 19, 15), (3, 0, 65, 16),
                       (False, 0, 19, 16), (3, 0, 19.0, 16), [3, 0, 19, 16]):
            with self.subTest(bounds=bounds):
                self.assertIs(validate(bounds), False)

    def test_cancelled_picker_cannot_submit_into_a_new_session_or_replace_taught_region(self):
        app = self.app
        self.select_picker_project()
        retained = app["frame"]
        taught_bounds = (8, 5, 24, 21)  # The fitted fixture's anchor on the retained frame.
        requested_bounds = (28, 7, 52, 24)
        selected = app["visual_project"].select_region(SIZE, taught_bounds, tuple(app["vision_masks"]))
        app["visual_region_frame_id"] = app["visual_frame_id"]
        app["visual_region_generation"] = app["visual_scope_generation"]

        host, panel, cancel = self.open_picker()
        ticket, _, picker, _, _ = app["frame_search_picker"]
        view = picker._view
        timer = view.timer
        self.assertIs(panel.root.timers[timer][0], panel)
        self.assert_button("frame_search_picker_button", "disabled")
        self.assert_button("frame_search_area_button", "normal")
        with patch.object(app["frame_search_coordinator"], "start", wraps=app["frame_search_coordinator"].start) as start:
            coordinates = view.coordinates_button.options["command"]
            self.assertEqual(view.details.winfo_manager(), "")
            coordinates()
            self.assertEqual(view.details.winfo_manager(), "grid")
            self.enter_picker_bounds(view, (3, 4, 63, 39))
            view.entries[0].focus_set()
            coordinates()
            self.assertEqual(view.details.winfo_manager(), "")
            self.assertIs(app["root"].focus_displayof(), view.coordinates_button)
            self.assertEqual(view._entry_bounds(), (3, 4, 63, 39))

            narrow = view.narrow_button
            narrow.focus_set()
            adjust = narrow.options["command"]
            self.assertEqual(narrow.cget("state"), "normal")
            adjust()
            self.assertEqual(view._entry_bounds(), (13, 4, 53, 39))
            self.assertIs(app["root"].focus_displayof(), narrow)
            adjust()
            self.assertEqual(view._entry_bounds(), (3, 4, 63, 39))
            self.assertIsNone(view.restore_area)
            adjust()
            self.assertIs(app["visual_project"].region_selection, selected)
            self.assertEqual(selected.bounds, taught_bounds)
            self.assertIsNone(app["frame_search_selection"])
            start.assert_not_called()
            host.master.focus_set()
            cancel()
            self.assertIsNone(app["frame_search_picker"])
            host.destroy.assert_called_once_with()
            panel.after_cancel.assert_called_once_with(timer)
            self.assertNotIn(timer, panel.root.timers)
            self.assertIsNone(picker._view)
            self.assertIsNone(view.restore_area)
            panel.destroy.assert_called_once_with()
            self.assertEqual(app["frame_search_status"].get(),
                             display_language.text("Search cancelled. No location is shown."))
            self.assertIsNone(app["frame_search_token"])
            self.assertIsNone(app["frame_search_selection"])
            self.assert_button("frame_search_picker_button", "normal")

            new_host, _, _ = self.open_picker()
            current_session = app["frame_search_picker"]
            self.assertIsNot(current_session[0], ticket)
            cancel()  # A queued callback from the destroyed picker is harmless.
            self.assertIs(app["start_frame_search"](picker_submission=(ticket, requested_bounds)), False)
            self.assertIs(app["frame_search_picker"], current_session)
            new_host.destroy.assert_not_called()

            self.assertTrue(app["clear_frame_search"]())
            new_host.destroy.assert_called_once_with()
            self.assertIs(app["_frame_search_selected_region"](), selected)
            self.assertIs(app["frame"], retained)
            self.assertEqual(app["vision_masks"], [OLD_MASK])
            self.assert_button("frame_search_area_button", "normal")
            start.assert_not_called()
        app["api"].render.assert_not_called()

    def test_source_check_and_focus_loss_discard_stale_picker_sessions(self):
        app = self.app
        self.select_picker_project()
        retained = app["frame"]
        for trigger in ("check", "handle_focus_loss", "authorization"):
            with self.subTest(trigger=trigger):
                app["frame_search_label_var"].set("Cross")
                app["root"].focus_displayof.return_value = SimpleNamespace(winfo_toplevel=lambda: app["root"])
                host, panel, _ = self.open_picker()
                ticket, _, picker, _, _ = app["frame_search_picker"]
                view = picker._view
                if trigger == "authorization":
                    self.enter_picker_bounds(view, (3, 4, 63, 39))
                    self.assertEqual(view.narrow_button.cget("state"), "normal")
                    adjust = view.narrow_button.options["command"]
                    adjust()
                    self.assertEqual(view._entry_bounds(), (13, 4, 53, 39))
                    self.assertEqual(view.restore_area, ((3, 4, 63, 39), (13, 4, 53, 39)))
                    with patch.object(view, "_replace_coordinates",
                                      wraps=view._replace_coordinates) as replace_coordinates:
                        app["api"].foreground_pid.return_value = 0
                        try:
                            adjust()
                        finally:
                            app["api"].foreground_pid.return_value = getpid()
                        replace_coordinates.assert_not_called()
                else:
                    if trigger == "check":
                        app["frame_search_label_var"].set("Bars")
                    else:
                        app["root"].focus_displayof.return_value = None
                    app[trigger]()
                self.assertIsNone(picker._view)
                self.assertIsNone(view.restore_area)
                self.assertIsNone(app["frame_search_picker"])
                host.destroy.assert_called_once_with()
                panel.after_cancel.assert_called_once()
                self.assertEqual(app["frame_search_status"].get(),
                                 display_language.text("The frame or selection changed. Choose an area again."))
                self.assertIs(app["start_frame_search"](picker_submission=(ticket, (10, 6, 34, 24))), False)
                self.assertIsNone(app["frame_search_token"])
                self.assertIs(app["frame"], retained)
                self.assertIs(app["target"], self.target)
        app["api"].render.assert_not_called()

    def test_first_capture_recovery_appears_only_after_the_same_selection_is_cleared(self):
        # OpenAI-Codex_SourceCode03: exercise the real confirmation, clearing and rendering order.
        app = self.app
        guide = app["monitor_guide"]
        self.assertIsNone(guide.update.call_args.kwargs["recovery"])
        capture = app["api"].render
        capture.side_effect = OSError("synthetic first capture failure")
        app["messagebox"].askokcancel.return_value = False
        app["confirm_monitor_window"]()
        capture.assert_not_called()
        self.assertIsNone(guide.update.call_args.kwargs["recovery"])

        observed = []

        def observe(*_args, **options):
            observed.append(options["recovery"])
            if options["recovery"] == "capture_failed":
                self.assertIsNone(app["frame"])
                self.assertIsNone(app["target"])
                self.assertIsNone(app["visual_scope_mode"])
                self.assertFalse(app["preview_running"])
                self.assertIs(app["vision_scope_reviewed"].get(), False)

        guide.update.side_effect = observe
        app["messagebox"].askokcancel.return_value = True
        app["confirm_monitor_window"]()
        capture.assert_called_once_with(self.target.handle, self.target.size)
        self.assertIn(None, observed[:-1])
        self.assertEqual(observed[-1], "capture_failed")
        self.assertEqual(observed.count("capture_failed"), 1)

        app["picker"].current.return_value = -1
        app["refresh_monitor_presentation"]()
        self.assertIsNone(guide.update.call_args.kwargs["recovery"])
        self.assertEqual(app["monitor_capture_recovery"], [None])
        app["picker"].current.return_value = 0
        app["refresh_monitor_presentation"]()
        self.assertIsNone(guide.update.call_args.kwargs["recovery"])
        capture.assert_called_once_with(self.target.handle, self.target.size)

    def test_selection_changed_during_failed_capture_has_no_recovery_hint(self):
        app = self.app
        app["messagebox"].askokcancel.return_value = True

        def fail_after_selection_change(*_args, **_kwargs):
            app["picker"].current.return_value = -1
            raise OSError("synthetic stale capture failure")

        capture = app["api"].render
        capture.side_effect = fail_after_selection_change
        app["monitor_guide"].update.reset_mock()
        app["confirm_monitor_window"]()
        capture.assert_called_once_with(self.target.handle, self.target.size)
        updates = app["monitor_guide"].update.call_args_list
        self.assertTrue(updates)
        self.assertTrue(all(update.kwargs["recovery"] is None for update in updates))
        self.assertIsNone(app["frame"])
        self.assertIs(app["vision_scope_reviewed"].get(), False)
        self.assertEqual(app["monitor_capture_recovery"], [None])

    def test_rendered_vision_frame_is_recorded_after_exclusion_masks(self):
        app = self.app
        app["vision_review_rendered_frame"] = None
        observed = []

        def observe_overlay(*_args, **options):
            if options.get("fill") == "#000000" and options.get("outline") == "#FF756C":
                observed.append(app["vision_review_rendered_frame"])

        app["canvas"].create_rectangle.side_effect = observe_overlay
        app["show"]()
        self.assertTrue(app["vision_masks"])
        self.assertEqual(observed, [None] * len(app["vision_masks"]))
        self.assertEqual(app["vision_review_rendered_frame"], (id(app["frame"]), app["visual_frame_id"]))

    def test_failed_same_frame_redraw_clears_the_render_and_prior_consent(self):
        app = self.app
        app["show"]()
        consent = app["vision_scope_reviewed"]
        consent.set(True)

        def fail_mask(*_args, **options):
            if options.get("fill") == "#000000" and options.get("outline") == "#FF756C":
                self.assertIsNone(app["vision_review_rendered_frame"])
                raise tk.TclError("synthetic mask redraw failure")

        app["canvas"].create_rectangle.side_effect = fail_mask
        app["canvas"].delete.reset_mock()
        with self.assertRaises(tk.TclError):
            app["show"]()
        self.assertIsNone(app["vision_review_rendered_frame"])
        self.assertIs(consent.get(), False)
        self.assertEqual(app["canvas"].delete.call_count, 2)
        app["canvas"].delete.assert_called_with("all")

    def test_mask_gesture_updates_bar_controls_without_restoring_prior_consent(self):
        app = self.app
        self.calibrate_paused_frame()
        self.deliver_preview(24)
        measured = self.measure_pixels(24)
        paused_frame = app["frame"]
        app["vision_scope_reviewed"].set(True)
        app["numeric_history_text"].set("Previous synthetic reading")
        app["numeric_confirmation_pending"][0] = object()
        app["historical_review_suggestion"] = object()
        start, end = SimpleNamespace(x=54, y=24), SimpleNamespace(x=60, y=30)
        bar_control = app["bar_measure_button"].configure
        bar_refreshes = []
        bar_control.side_effect = lambda **options: bar_refreshes.append(
            (app["mask_mode"], id(app["frame"]), options["state"]),
        )

        # OpenAI-Codex_SourceCode01: each new mask action has a distinct generation.
        self.assertEqual(app["mask_selection_generation"], 0)
        app["begin_mask_selection"]()
        self.assertEqual(app["mask_selection_generation"], 1)
        app["begin"](start)
        self.assertIn((True, id(paused_frame), "disabled"), bar_refreshes)
        self.assertEqual(bar_refreshes[-1], (True, id(paused_frame), "disabled"))
        bar_refreshes.clear()
        app["cancel_mask_selection"]()
        self.assertEqual(app["mask_selection_generation"], 1)
        app["finish"](end)  # A queued release from the cancelled drag must do nothing.
        self.assertTrue(bar_refreshes, "Cancelling a mask must refresh the paused bar controls")
        self.assertEqual(bar_refreshes[-1], (False, id(paused_frame), "normal"))
        self.assertIs(app["frame"], paused_frame)
        self.assertEqual(app["vision_masks"], [OLD_MASK])
        self.assertEqual(paused_frame.getpixel((2, 2)), (0, 0, 0))
        self.assertIs(app["bar_measurement_state"].measurement, measured)
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assertEqual(app["numeric_history_text"].get(), "")
        self.assertIsNone(app["numeric_confirmation_pending"][0])
        self.assertIsNone(app["historical_review_suggestion"])

        app["begin_mask_selection"]()
        self.assertEqual(app["mask_selection_generation"], 2)
        app["begin"](start)
        bar_refreshes.clear()
        app["finish"](end)
        self.assertIsNot(app["frame"], paused_frame)
        self.assertEqual(app["vision_masks"], [OLD_MASK, NEW_MASK])
        self.assertEqual(app["frame"].getpixel((2, 2)), (0, 0, 0))
        self.assertEqual(app["frame"].getpixel((56, 26)), (0, 0, 0))
        self.assertTrue(bar_refreshes, "Applying a mask must refresh the bar controls")
        self.assertEqual(bar_refreshes[-1], (False, id(app["frame"]), "disabled"))
        self.assertIsNone(app["bar_measurement_state"].calibration)
        self.assertIsNone(app["bar_measurement_state"].measurement)
        self.assertIsNone(app["bar_measurement_state"].measurement_token)
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assertEqual(app["numeric_history_text"].get(), "")
        app["api"].render.assert_not_called()

    def test_intersecting_mask_clears_measurement_and_refuses_resampling(self):
        app = self.app
        state = app["bar_measurement_state"]
        self.calibrate_paused_frame()
        calibration_frame = state.calibration_token
        self.assertIs(state.calibration.roles_confirmed, True)

        self.deliver_preview(24)
        self.measure_pixels(24)
        measured_frame = state.measurement_token
        self.assertIs(app["target"], self.target)
        self.assertEqual(measured_frame.scope_key, calibration_frame.scope_key)
        self.assertGreater(measured_frame.frame_id, calibration_frame.frame_id)
        self.assertGreater(measured_frame.captured_at_ms, calibration_frame.captured_at_ms)
        self.assertNotEqual(measured_frame.image_identity, calibration_frame.image_identity)
        self.assertIn("60.00%", app["bar_measurement_status"].get())

        scope_generation = app["visual_scope_generation"]
        self.assertEqual(app["frame"].getpixel((21, 11)), (235, 32, 20))
        app["begin_mask_selection"]()
        app["begin"](SimpleNamespace(x=20, y=10))
        app["finish"](SimpleNamespace(x=24, y=14))

        self.assertIs(app["target"], self.target)
        self.assertEqual(app["visual_scope_generation"], scope_generation + 1)
        self.assertEqual(app["visual_frame_id"], measured_frame.frame_id)
        self.assertEqual(app["vision_masks"], [OLD_MASK, (20, 10, 24, 14)])
        self.assertEqual(app["frame"].getpixel((21, 11)), (0, 0, 0))
        self.assertIsNone(state.calibration)
        self.assertIsNone(state.measurement)
        self.assertIsNone(state.measurement_token)
        self.assertNotIn("60.00%", app["bar_measurement_status"].get())
        self.assert_button("bar_measure_button", "disabled")

        # The user reapplies the same rectangle on the paused, masked snapshot.
        app["set_bar_measurement_form"](BAR, "left_to_right")
        app["apply_bar_measurement_rectangle"]()
        self.assertEqual(state.region, BAR)
        self.assert_button("bar_sample_button", "normal")
        app["sample_current_bar"]()
        self.assertIn("the bar rectangle touches an exclusion mask",
                      app["bar_measurement_status"].get())
        self.assertIsNone(state.sample)
        self.assertIsNone(state.sample_token)
        self.assertIsNone(state.calibration)
        self.assertIsNone(state.measurement)
        self.assertIsNone(state.measurement_token)
        self.assertIs(app["bar_roles_confirmed"].get(), False)
        self.assert_button("bar_calibrate_button", "disabled")
        self.assert_button("bar_measure_button", "disabled")
        app["api"].render.assert_not_called()

    def test_new_frame_source_confirmation_and_revocation_do_not_reuse_an_estimate(self):
        app = self.app
        self.calibrate_paused_frame()
        self.deliver_preview(24)
        first = self.measure_pixels(24)
        self.assertIn("60.00%", app["bar_measurement_status"].get())
        calibration = app["bar_measurement_state"].calibration
        self.deliver_preview(29)
        self.assertIs(app["bar_measurement_state"].calibration, calibration)
        self.assertIsNone(app["bar_measurement_state"].measurement)
        self.assertNotIn("60.00%", app["bar_measurement_status"].get())
        self.assertIsNot(self.measure_pixels(29), first)

        second_target = replace(self.target, handle=32, pid=42, title="Alternate synthetic source")
        app["items"] = [second_target]
        app["api"].identify.return_value = second_target
        app["messagebox"].askokcancel.side_effect = [False, True]
        app["confirm_monitor_window"]()
        app["api"].render.assert_not_called()
        self.assertIs(app["target"], self.target)

        app["api"].render.return_value = self.image(12)
        app["confirm_monitor_window"]()
        self.assertIs(app["target"], second_target)
        app["api"].render.assert_called_once_with(second_target.handle, second_target.size)
        self.assertTrue(all(call.kwargs["default"] == "cancel"
                            for call in app["messagebox"].askokcancel.call_args_list))
        self.assertEqual(app["vision_masks"], [])
        self.assertIsNone(app["bar_measurement_state"].calibration)
        self.assertIsNone(app["bar_measurement_state"].measurement)
        self.assert_button("bar_measure_button", "disabled")

        self.calibrate_paused_frame()
        self.deliver_preview(20)
        self.measure_pixels(20)
        app["begin_mask_selection"]()
        app["api"].foreground_pid.return_value = 0
        app["cancel_mask_selection"]()
        self.assert_button("bar_measure_button", "disabled")
        app["handle_focus_loss"]()
        self.assertIsNone(app["frame"])
        self.assertIsNone(app["target"])
        self.assertIsNone(app["bar_measurement_state"].measurement_token)
        self.assertIsNone(app["bar_measurement_state"].measurement)
        self.assert_button("bar_measure_button", "disabled")
        app["api"].render.assert_called_once()


class PreviewCadenceTests(unittest.TestCase):
    """Exercise capture pacing with a synthetic clock and interruptible event."""

    class Event:
        def __init__(self, now, advances=(), *, cancel_on_wait=False):
            self.now = now
            self.advances = iter(advances)
            self.cancel_on_wait = cancel_on_wait
            self.stopped = False
            self.waits = []

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            self.waits.append(seconds)
            if self.cancel_on_wait:
                self.stopped = True
                return True
            self.now += next(self.advances)
            return False

    def test_early_wakeups_wait_for_the_remaining_interval(self):
        event = self.Event(10.125, (0.03125, 0.0625, 0.03125))
        self.assertTrue(scope_preview._wait_preview_cadence(event, 10.0, lambda: event.now))
        self.assertEqual(event.waits, [0.125, 0.09375, 0.03125])
        self.assertEqual(event.now, 10.25)

    def test_processing_over_budget_never_catches_up(self):
        event = self.Event(11.0)
        self.assertTrue(scope_preview._wait_preview_cadence(event, 10.0, lambda: event.now))
        self.assertEqual(event.waits, [])
        event.advances = iter((0.25,))
        self.assertTrue(scope_preview._wait_preview_cadence(event, 11.0, lambda: event.now))
        self.assertEqual(event.waits, [0.25])

    def test_cancel_before_or_during_wait_never_allows_another_capture(self):
        for already_stopped in (False, True):
            with self.subTest(already_stopped=already_stopped):
                event = self.Event(10.0, cancel_on_wait=True)
                event.stopped = already_stopped
                self.assertFalse(scope_preview._wait_preview_cadence(
                    event, 10.0, lambda: event.now,
                ))
                self.assertEqual(event.waits, [] if already_stopped else [0.25])

    def test_invalid_or_nonadvancing_clock_fails_closed(self):
        for captured, now, advances in (
            (float("nan"), 10.0, ()), (10.0, float("inf"), ()),
            (10.0, 9.0, ()), (10.0, 10.0, (0.0,)),
            (10.0, 10.125, (-0.25,)),
        ):
            with self.subTest(captured=captured, now=now, advances=advances):
                event = self.Event(now, advances)
                with self.assertRaises(ValueError):
                    scope_preview._wait_preview_cadence(event, captured, lambda: event.now)
