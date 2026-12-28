"""Scope isolation and monitor-selection tests. OpenAI-Codex_SourceCode03."""

import base64
from contextlib import redirect_stderr
# OpenAI-Codex_PreferenceFix
import ast
from dataclasses import asdict, replace
import gc
import hashlib
import importlib
import inspect
from io import BytesIO
from io import StringIO
import json
from pathlib import Path
from queue import Empty, Queue
import sys
import stat
import tempfile
from threading import BoundedSemaphore, Event, Lock, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.providers.ai_assist import (
    ActionSuggestion, InspectionResult, MultimodalClient, ProviderConfig, UIEvent,
    ReviewRecord, TextObservation, UIEvent,
)
from shadowplayer_worker.app import scope_preview as scope_module
from shadowplayer_worker.app import monitor_ui
from shadowplayer_worker.privacy import verified_storage
from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity, LocalModelList, VerifiedLocalModel,
)
from shadowplayer_worker.app.scope_preview import (
    APP_PAGE_IDS, APP_PAGE_LABELS, APP_PREFERENCE_SCHEMA, HOME_SECTION_LABELS, Target, Windows,
    UI_TEST_SCREEN2_ARGUMENT, UI_TEST_SCREEN2_GEOMETRY, UI_TEST_SCREEN2_TITLE,
    app_preferences_path, confirmed_learning_candidate, confirmed_package_replacement,
    format_example_removal_status,
    format_learning_candidate_preview, format_visual_bundle_preview,
    format_visual_example_action, learning_io_preflight_actions,
    format_teach_round_outcome, format_teach_append_preview,
    format_visual_observation_review, visible_vision_pixel_count,
    format_frame_change_summary, format_local_frame_comparison,
    format_teach_comparison_direction, format_teach_comparison_headline,
    format_teach_comparison_prediction, format_teach_comparison_reason,
    format_teach_comparison_summary,
    _practice_teach_handoff_kind,
    visual_action_review_is_allowed,
    run_teach_round_ui_update, sample_sources_require_v5,
    run_teach_policy_state_sync, is_teach_policy_quality_mirror,
    learning_model_row_snapshot,
    AIRequestMailbox, ControllerPolicyRollbackError,
    prepare_ai_review_candidate, replace_controller_policies_transactionally,
    restore_controller_policies_individually,
    focus_was_lost, foreground_application_is_current, foreground_scope_is_current,
    authorized_source_is_current, authorized_visual_source_is_current,
    authorized_monitor_snapshot, preview_delivery_is_current,
    authorize_ai_transport, ai_result_scope_is_current, format_ai_result,
    publish_preview_entry, publish_preview_failure, replace_text_contents,
    load_app_preferences, monitor_snapshot,
    page_transition_actions, parse_startup_options, save_app_preferences,
    save_monitor_log, selection, snapshot, window_presentation, accepted_label_not_added,
    refresh_visual_review_safely, run_recent_project_update_safely,
    review_context_is_current, AnalysisSession, OneShotSendGate, ScopeCheckLoop,
    visual_response_contains_configured_secret,
    selection_outward, format_package_preview, analyze_retained_scope,
    prepare_monitor_log_bytes,
    typed_export_state_digest, learning_export_rows_align,
    temporal_export_mapping, read_export_bytes_bounded, verify_exported_bytes,
    format_analysis, format_model_action,
    target_identity_matches, thread_dpi_awareness_context,
    _practice_model_digest,
    _practice_poll_owner_is_current, _practice_poll_ticket_is_current,
    _practice_close_callback_is_current,
    _ai_reading_baseline_for_request,
    _ai_reading_baseline_update_is_current,
    _bar_measurement_frame_token, BarMeasurementReviewState,
    _bar_measurement_clear_frame_barrier,
    bar_measurement_context_is_current,
    narrow_retained_scope_frame, primary_display_scope_is_current,
    capture_masked_monitor_snapshot,
    run_region_selection_ui_transaction, close_region_delivery_image_once,
    release_region_delivery_image,
)
from shadowplayer_worker.devices.window_geometry import (
    MonitorGeometry, make_display_geometry, make_window_geometry,
)
from shadowplayer_worker.learning.learning_package import (
    load_package, save_package, prepare_package_preview, save_package_preview,
    prepare_learning_bundle_preview, prepare_multi_visual_bundle_preview,
    load_learning_project_bytes,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.practice import practice_session
from shadowplayer_worker.app.practice_ui import PracticeRun
from shadowplayer_worker.perception.scope_reading import (
    FrameSummary, RegionChange, review_scope_reading_scene,
)
from shadowplayer_worker.perception.scope_reading import verify_signal_review_evidence
from shadowplayer_worker.teaching.teach_comparison import (
    StrategyResult, compare_teach_round,
)
from shadowplayer_worker.teaching.teach_rounds import (
    RoundState, TeachRoundOutcome, prepare_round_append,
)
from shadowplayer_worker.teaching.visual_teaching import VisualExample, VisualFeature
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject
from shadowplayer_worker.learning.learning_review import (
    append_reviewed_ai_example, examples_from_rows, rebuild_after_removal,
)

try:
    from PIL import Image
except ImportError:
    Image = None


class ScopeTests(unittest.TestCase):
    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_narrow_retained_scope_frame_preserves_nested_masks_and_source_bounds(self):
        image = Image.new("RGB", (10, 8))
        for y in range(image.height):
            for x in range(image.width):
                image.putpixel((x, y), (x * 20, y * 30, 77))
        original_bytes = image.tobytes()
        masks = ((1, 1, 6, 6), (4, 3, 9, 7), (0, 6, 3, 8))
        first = second = direct = None
        try:
            first, first_source, first_masks, _visible = narrow_retained_scope_frame(
                image, (-20, 5, -10, 13), masks, (1, 0, 9, 8),
            )
            second, second_source, second_masks, _visible = narrow_retained_scope_frame(
                first, first_source, first_masks, (2, 2, 7, 7),
            )
            direct, direct_source, direct_masks, visible = narrow_retained_scope_frame(
                image, (-20, 5, -10, 13), masks, (3, 2, 8, 7),
            )
            self.assertEqual(second.size, (5, 5))
            self.assertEqual(second_source, (-17, 7, -12, 12))
            self.assertEqual(second_source, direct_source)
            self.assertEqual(second_masks, ((0, 0, 3, 4), (1, 1, 5, 5)))
            self.assertEqual(second_masks, direct_masks)
            self.assertEqual(second.tobytes(), direct.tobytes())
            self.assertEqual(visible, 3)
            self.assertEqual(second.getpixel((1, 1)), (0, 0, 0))
            self.assertEqual(second.getpixel((4, 4)), (0, 0, 0))
            self.assertEqual(second.getpixel((4, 0)), image.getpixel((7, 2)))
            self.assertEqual(image.tobytes(), original_bytes)
        finally:
            for child in (first, second, direct):
                if child is not None:
                    child.close()
            image.close()

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_narrow_retained_scope_frame_rejects_invalid_or_fully_masked_regions(self):
        image = Image.new("RGB", (8, 8), (20, 30, 40))
        cases = (
            ((True, 0, 8, 8), (), (0, 0, 2, 2)),
            ((0, 0, 8, 8), (), (False, 0, 2, 2)),
            ((0, 0, 8, 8), (), (-1, 0, 2, 2)),
            ((0, 0, 8, 7), (), (0, 0, 2, 2)),
            ((0, 0, 8, 8), ((-1, 0, 1, 1),), (0, 0, 2, 2)),
            ((0, 0, 8, 8), ((0, 0, 8, 4), (0, 4, 8, 8)), (1, 1, 7, 7)),
            ((0, 0, 8, 8), (), (0, 0, 8, 8)),
        )
        try:
            for source_rect, masks, selected_rect in cases:
                with self.subTest(source_rect=source_rect, masks=masks, selected=selected_rect):
                    with self.assertRaises(ValueError):
                        narrow_retained_scope_frame(image, source_rect, masks, selected_rect)
            edge, edge_source, edge_masks, visible = narrow_retained_scope_frame(
                image, (-8, -4, 0, 4), (), (7, 7, 8, 8),
            )
            try:
                self.assertEqual(edge.size, (1, 1))
                self.assertEqual(edge_source, (-1, 3, 0, 4))
                self.assertEqual(edge_masks, ())
                self.assertEqual(visible, 1)
            finally:
                edge.close()
        finally:
            image.close()

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_narrow_retained_scope_frame_keeps_inherited_rgba_exclusions_opaque(self):
        image = Image.new("RGBA", (8, 8), (121, 207, 33, 0))
        child = None
        try:
            child, source, masks, _visible = narrow_retained_scope_frame(
                image, (2, 3, 10, 11), ((2, 2, 6, 6),), (1, 1, 7, 7),
            )
            self.assertEqual(source, (3, 4, 9, 10))
            self.assertEqual(masks, ((1, 1, 5, 5),))
            self.assertEqual(child.getpixel((1, 1)), (0, 0, 0, 255))
            self.assertEqual(child.getpixel((0, 0)), (121, 207, 33, 0))
        finally:
            if child is not None:
                child.close()
            image.close()

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_narrowed_scope_next_capture_uses_original_bounds_and_clipped_masks(self):
        topology = (MonitorGeometry(7, (0, 0, 1920, 1080), True),)
        geometry = make_window_geometry(
            client_size=(8, 8), client_origin=(100, 100), client_end=(108, 108),
            dpi=96, monitor_handle=7, monitor_bounds=(0, 0, 1920, 1080),
            topology=topology,
        )
        target = Target(11, 22, 33, "Synthetic window", "SyntheticClass", (8, 8), geometry)
        pixels = Image.new("RGB", (8, 8))
        for y in range(8):
            for x in range(8):
                pixels.putpixel((x, y), (x + 20, y + 30, x + y + 40))
        child = None
        later = None
        try:
            child, source_rect, masks, _visible = narrow_retained_scope_frame(
                pixels, (0, 0, 8, 8), ((2, 2, 6, 6),), (1, 1, 7, 7),
            )
            self.assertEqual(source_rect, (1, 1, 7, 7))
            self.assertEqual(masks, ((1, 1, 5, 5),))

            class FakeCapture:
                def __init__(self):
                    self.calls = []

                def identify(self, handle):
                    self.assert_handle = handle
                    return target

                def render(self, handle, size):
                    self.calls.append((handle, size))
                    return pixels.copy()

            api = FakeCapture()
            later = capture_masked_monitor_snapshot(api, target, source_rect, masks)
            self.assertEqual(api.calls, [(target.handle, target.size)])
            self.assertEqual(later.size, (6, 6))
            self.assertEqual(later.getpixel((1, 1)), (0, 0, 0))
            self.assertEqual(later.getpixel((4, 4)), (0, 0, 0))
            self.assertEqual(later.getpixel((5, 5)), pixels.getpixel((6, 6)))
            self.assertNotEqual(later.getpixel((0, 0)), pixels.getpixel((0, 0)))
        finally:
            if later is not None:
                later.close()
            if child is not None:
                child.close()
            pixels.close()

    def test_primary_display_scope_requires_same_size_dpi_and_monitor_geometry(self):
        expected = SimpleNamespace(primary_size=(1920, 1080), dpi=96, topology=(1,))
        current = SimpleNamespace(primary_size=(1920, 1080), dpi=96, topology=(1,))
        api = Mock()
        api.primary_size.return_value = (1920, 1080)
        api.display_geometry.return_value = current
        api.same_display_geometry.side_effect = lambda left, right: left == right
        self.assertTrue(primary_display_scope_is_current(api, 10, expected, (1920, 1080)))
        api.display_geometry.assert_called_with(10)
        api.display_geometry.return_value = SimpleNamespace(
            primary_size=(1920, 1080), dpi=144, topology=(1,),
        )
        self.assertFalse(primary_display_scope_is_current(api, 10, expected, (1920, 1080)))
        self.assertFalse(primary_display_scope_is_current(api, None, expected, (1920, 1080)))
        for invalid_window in (True, 0, "77"):
            self.assertFalse(primary_display_scope_is_current(
                api, invalid_window, expected, (1920, 1080),
            ))
        api.display_geometry.side_effect = OSError("geometry unavailable")
        self.assertFalse(primary_display_scope_is_current(api, 10, expected, (1920, 1080)))
        self.assertFalse(primary_display_scope_is_current(api, 10, None, (1920, 1080)))

        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        windows = next(node for node in module.body
                       if isinstance(node, ast.ClassDef) and node.name == "Windows")
        display_geometry = next(node for node in windows.body
                                if isinstance(node, ast.FunctionDef)
                                and node.name == "display_geometry")
        geometry_source = ast.unparse(display_geometry)
        self.assertIn("GetDpiForWindow", geometry_source)
        self.assertIn("MonitorFromWindow", geometry_source)
        self.assertIn("handle != primary.handle", geometry_source)
        self.assertNotIn("GetDpiForMonitor", source)
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        retained_source = ast.unparse(nested["retained_scope_source_is_current"])
        self.assertNotIn("root.winfo_id()", retained_source)
        self.assertIn("_current_visual_source_is_current", retained_source)
        self.assertIn("Move ShadowPlayer to the primary display", ast.unparse(
            nested["retained_scope_reauthorization_message"]
        ))
        self.assertIn("primary_display_dpi_window[0] = None", ast.unparse(nested["clear"]))
        self.assertIn("_request_visual_source_is_current", ast.unparse(
            nested["request_visual_source_is_current"],
        ))
        self.assertIn("_request_visual_source_is_current", ast.unparse(
            nested["poll_request_visual_source_is_current"],
        ))
        self.assertNotIn("winfo", ast.unparse(nested["request_visual_source_is_current"]))
        self.assertNotIn("winfo", ast.unparse(nested["poll_request_visual_source_is_current"]))

    def test_primary_display_authorization_rechecks_saved_geometry(self):
        expected = SimpleNamespace(primary_size=(1920, 1080), dpi=96, topology=(1,))
        api = Mock()
        api.foreground_pid.return_value = 41
        api.primary_size.return_value = (1920, 1080)
        api.display_geometry.return_value = expected
        api.same_display_geometry.side_effect = lambda left, right: left == right
        self.assertTrue(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), 77, 41,
        ))
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", None, (1920, 1080), 77, 41,
        ))
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), None, 41,
        ))

        api.display_geometry.return_value = SimpleNamespace(
            primary_size=(1920, 1080), dpi=144, topology=(1,),
        )
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), 77, 41,
        ))
        api.display_geometry.return_value = SimpleNamespace(
            primary_size=(1920, 1080), dpi=96, topology=(2,),
        )
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), 77, 41,
        ))
        api.primary_size.return_value = (2560, 1440)
        api.display_geometry.return_value = expected
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), 77, 41,
        ))
        api.display_geometry.side_effect = OSError("geometry unavailable")
        self.assertFalse(authorized_visual_source_is_current(
            api, None, "Primary display selection", expected, (1920, 1080), 77, 41,
        ))

        self.api.foreground_pid.return_value = 41
        self.api.identify.return_value = self.target
        self.assertTrue(authorized_visual_source_is_current(
            self.api, self.target, "Window fixture", expected, (1920, 1080), 77, 41,
        ))
        self.api.display_geometry.assert_not_called()

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_retained_crop_callbacks_narrow_once_and_fail_closed_without_gui(self):
        import textwrap

        source = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nodes = {node.name: node for node in ast.walk(main)
                 if isinstance(node, ast.FunctionDef)}
        callbacks = [nodes[name] for name in (
            "cancel_digit_strip_selection", "invalidate_digit_strip",
            "begin", "finish", "retained_scope_snapshot",
            "retained_scope_snapshot_is_current", "retained_scope_source_is_current",
            "retained_scope_reauthorization_message", "clear_narrowed_scope_safely",
            "commit_narrowed_scope",
            "select_crop_at", "select_fixed_crop", "select_crop_offsets",
        )]
        nonlocals = sorted({
            name for callback in callbacks for child in ast.walk(callback)
            if isinstance(child, ast.Nonlocal) for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        setup = """\
    frame = image
    target = SimpleNamespace(handle=1)
    source_label = "Window fixture"
    source_rect = (0, 0, 8, 8)
    source_size = (8, 8)
    frame_timestamp = "fixture"
    visual_scope_generation = 4
    visual_frame_id = 7
    visual_frame_captured_at_ms = 250
    visual_scope_mode = "selected_window"
    visual_scope_display_geometry = None
    vision_masks = [(2, 2, 6, 6)]
    preview_running = False
    active_page = "monitor"
    crop_mode = False
    mask_mode = False
    visual_region_mode = False
    bar_measurement_mode = False
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    narrow_gesture_snapshot = None
    fixed_crop_snapshot = None
    start = None
    digit_strip_selection_mode = False
    digit_strip_selection_snapshot = None
    digit_strip_panel = None
    visual_mouse_click_binding = None
    photo = FakePhoto()
    canvas = FakeCanvas()
    status = FakeStatus()
    offset_x = FakeEntry("1")
    offset_y = FakeEntry("1")
    api = SimpleNamespace(identify=lambda _handle: object())
    region_delivery_images = {}
    events = []
    shown = []
    cleared = []
    def pause_monitoring():
        events.append("paused")
    def update_ai_buttons():
        events.append("AI controls refreshed")
    def invalidate_analysis():
        events.append("analysis cleared")
    def invalidate_local_change_comparison(_message):
        events.append("local comparison cleared")
    def clear_bar_measurement(_message, *, require_new_frame=False):
        events.append(("bar measurement cleared", require_new_frame))
    def stop_visual_teaching(_message=None, *, clear_all_projects=False):
        events.append(("visual permission cleared", clear_all_projects))
        return True
    def clear_reading_baseline():
        events.append("reading baseline cleared")
    def invalidate_screen_review(_message, *, clear_selection=True, clear_history=True):
        events.append(("screen review cleared", clear_selection, clear_history))
    def close_region_delivery_image(_image):
        _image.close()
    def cancel_bar_measurement_gesture():
        return None
    def preview_point(point, _display_size, _frame_size):
        return point
    def show():
        nonlocal frame, source_label, source_rect, source_size, visual_scope_generation, visual_frame_id
        shown.append((frame, tuple(vision_masks), source_rect))
        if revoke_after_show:
            source_live[0] = False
        if replace_after_show:
            frame = newer_frame
            source_label = "Newer authorized fixture"
            source_rect = (0, 0, 8, 8)
            source_size = (8, 8)
            visual_scope_generation += 1
            visual_frame_id += 1
        if fail_show:
            raise RuntimeError("synthetic display failure")
    def clear(_message):
        cleared.append(_message)
        if fail_clear:
            raise RuntimeError("synthetic clear failure")
        if frame is not None:
            frame.close()
    def replace_state(new_frame, source_live, crop_snapshot=None, enable_crop=False):
        nonlocal frame, target, source_label, source_rect, source_size
        nonlocal visual_scope_generation, visual_frame_id, preview_running
        nonlocal fixed_crop_snapshot, crop_mode
        frame = new_frame
        target = SimpleNamespace(handle=2)
        source_label = "Newer authorized fixture"
        source_rect = (0, 0, 8, 8)
        source_size = (8, 8)
        visual_scope_generation += 1
        visual_frame_id += 1
        preview_running = True
        fixed_crop_snapshot = crop_snapshot
        crop_mode = enable_crop
        source_live[0] = True
    def inspect_state():
        return (frame, source_rect, tuple(vision_masks), visual_scope_generation,
                visual_frame_id, visual_scope_mode, narrow_gesture_snapshot,
                crop_mode, fixed_crop_snapshot)
"""
        function_source = "\n\n".join(ast.unparse(node) for node in callbacks)
        factory_source = (
            "def _factory(image, fail_show, fail_clear, revoke_after_show, replace_after_show, "
            "newer_frame, source_live, narrower):\n"
            + declarations + "\n"
            + setup
            + textwrap.indent(function_source, "    ")
            + "\n    return (begin, finish, select_crop_at, retained_scope_snapshot, "
              "select_fixed_crop, select_crop_offsets, commit_narrowed_scope, "
              "replace_state, inspect_state, events, shown, cleared, status)\n"
        )

        class FakePhoto:
            def width(self):
                return 8

            def height(self):
                return 8

        class FakeCanvas:
            def delete(self, _tag):
                return None

        class FakeStatus:
            def __init__(self):
                self.values = []

            def set(self, value):
                self.values.append(value)

        class FakeEntry:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value
                events.append(("offset set", value))

        scene_history_clear_calls = []
        namespace = {
            "ANALYSIS_SIZE": (4, 4),
            "SimpleNamespace": SimpleNamespace,
            "tk": SimpleNamespace(TclError=RuntimeError),
            "selection": selection,
            "narrow_retained_scope_frame": narrow_retained_scope_frame,
            "authorized_source_is_current": lambda *_args: True,
            "_current_visual_source_is_current": lambda _target, _source: namespace["source_live"][0],
            "api_target_is_current": lambda _api, _target: namespace["source_live"][0],
            "target_identity_matches": lambda *_args: True,
            "clear_bar_measurement": lambda *_args, **_kwargs: None,
            "invalidate_analysis": lambda: None,
            "invalidate_local_change_comparison": lambda *_args: None,
            "clear_scene_history": lambda: scene_history_clear_calls.append(True),
            "stop_visual_teaching": lambda *_args, **_kwargs: True,
            "clear_reading_baseline": lambda: None,
            "invalidate_screen_review": lambda *_args, **_kwargs: None,
            "stop_active_practice": lambda *_args, **_kwargs: None,
            "cancel_pending_region_selection": lambda: None,
            "stop_monitoring": lambda: None,
            "update_monitor_buttons": lambda: None,
            "visible_vision_pixel_count": visible_vision_pixel_count,
            "apply_exclusion_masks": scope_module.apply_exclusion_masks,
            "close_region_delivery_image_once": close_region_delivery_image_once,
            "FakePhoto": FakePhoto,
            "FakeCanvas": FakeCanvas,
            "FakeStatus": FakeStatus,
            "FakeEntry": FakeEntry,
        }

        def build(image, *, fail_show=False, fail_clear=False, revoke_after_show=False,
                  replace_after_show=False, newer_frame=None, source_live=None, narrower=None):
            source_live = [True] if source_live is None else source_live
            namespace["source_live"] = source_live
            namespace["fail_clear"] = fail_clear
            namespace["narrow_retained_scope_frame"] = (
                narrow_retained_scope_frame if narrower is None else narrower
            )
            exec(factory_source, namespace)
            return namespace["_factory"](
                image, fail_show, fail_clear, revoke_after_show, replace_after_show,
                newer_frame, source_live,
                namespace["narrow_retained_scope_frame"],
            )

        original = Image.new("RGB", (8, 8), (80, 90, 100))
        original_bytes = original.tobytes()
        original_close = original.close
        closed_source_bytes = []

        def record_original_before_close():
            closed_source_bytes.append(original.tobytes())
            original_close()

        original.close = record_original_before_close
        (begin, finish, _select_crop, _snapshot, _fixed, _offsets,
         _commit, _replace, inspect, events, shown, cleared, status) = build(original)

        class Event:
            def __init__(self, x, y):
                self.x, self.y = x, y

        begin(Event(1, 1))
        self.assertIsNotNone(inspect()[6])
        scene_clear_count = len(scene_history_clear_calls)
        finish(Event(7, 7))
        self.assertGreater(len(scene_history_clear_calls), scene_clear_count)
        current_state = inspect()
        current, current_rect, current_masks, generation, frame_id, mode, pending = current_state[:7]
        self.assertEqual(current.size, (6, 6))
        self.assertEqual(current_rect, (1, 1, 7, 7))
        self.assertEqual(current_masks, ((1, 1, 5, 5),))
        self.assertEqual(generation, 5)
        self.assertEqual(frame_id, 7)
        self.assertEqual(mode, "selected_window")
        self.assertIsNone(pending)
        self.assertEqual(current.getpixel((1, 1)), (0, 0, 0))
        self.assertEqual(shown[-1][1:], (current_masks, current_rect))
        self.assertIn("analysis cleared", events)
        self.assertIn("reading baseline cleared", events)
        self.assertIn(("visual permission cleared", True), events)
        self.assertIn("No new image was captured", status.values[-1])
        with self.assertRaises(ValueError):
            original.getpixel((0, 0))
        self.assertEqual(closed_source_bytes, [original_bytes])
        self.assertEqual(current.getpixel((0, 0)), (80, 90, 100))
        current.close()

        fixed_original = Image.new("RGB", (8, 8), (30, 40, 50))
        (begin, finish, _select_crop, _snapshot, select_fixed_crop, select_crop_offsets,
         _commit, _replace, inspect, _events, shown, cleared, status) = build(fixed_original)
        select_fixed_crop()
        self.assertIn("AI controls refreshed", _events)
        select_crop_offsets()
        fixed_child = inspect()[0]
        self.assertEqual(fixed_child.size, (4, 4))
        self.assertEqual(inspect()[1], (1, 1, 5, 5))
        self.assertEqual(inspect()[2], ((1, 1, 4, 4),))
        self.assertEqual(shown[-1][1:], (inspect()[2], inspect()[1]))
        fixed_child.close()

        click_original = Image.new("RGB", (8, 8), (31, 41, 51))
        (begin, finish, _select_crop, _snapshot, select_fixed_crop, _offsets,
         _commit, _replace, inspect, _events, shown, cleared, _status) = build(click_original)
        select_fixed_crop()
        begin(Event(2, 1))
        click_child = inspect()[0]
        self.assertEqual(click_child.size, (4, 4))
        self.assertEqual(inspect()[1], (2, 1, 6, 5))
        self.assertEqual(click_child.getpixel((0, 0)), (31, 41, 51))
        self.assertEqual(shown[-1][1:], (inspect()[2], inspect()[1]))
        click_child.close()

        stale_original = Image.new("RGB", (8, 8), (1, 2, 3))
        stale_child = []
        source_live = [True]

        def revoke_after_crop(*args):
            result = narrow_retained_scope_frame(*args)
            stale_child.append(result[0])
            source_live[0] = False
            return result

        (_begin, _finish, select_crop_at, snapshot, _fixed, _offsets,
         _commit, _replace, inspect, _events, _shown, cleared, _status) = build(
            stale_original, source_live=source_live, narrower=revoke_after_crop,
        )
        self.assertFalse(select_crop_at((1, 1), snapshot()))
        self.assertTrue(cleared)
        with self.assertRaises(ValueError):
            stale_child[0].getpixel((0, 0))
        stale_original.close()

        failed_original = Image.new("RGB", (8, 8), (3, 4, 5))
        captured_child = []

        def capture_child(*args):
            result = narrow_retained_scope_frame(*args)
            captured_child.append(result[0])
            return result

        (_begin, _finish, select_crop_at, snapshot, _fixed, _offsets,
         _commit, _replace, inspect, _events, _shown, cleared, _status) = build(
            failed_original, fail_show=True, narrower=capture_child,
        )
        self.assertFalse(select_crop_at((1, 1), snapshot()))
        self.assertTrue(cleared)
        with self.assertRaises(ValueError):
            failed_original.getpixel((0, 0))
        with self.assertRaises(ValueError):
            captured_child[0].getpixel((0, 0))

        clear_failure_original = Image.new("RGB", (8, 8), (5, 6, 7))
        captured_after_show_error = []

        def capture_after_show_error(*args):
            result = narrow_retained_scope_frame(*args)
            captured_after_show_error.append(result[0])
            return result

        (_begin, _finish, select_crop_at, snapshot, _fixed, _offsets,
         _commit, _replace, inspect, _events, _shown, _cleared, _status) = build(
            clear_failure_original, fail_show=True, fail_clear=True,
            narrower=capture_after_show_error,
        )
        self.assertFalse(select_crop_at((1, 1), snapshot()))
        with self.assertRaises(ValueError):
            clear_failure_original.getpixel((0, 0))
        with self.assertRaises(ValueError):
            captured_after_show_error[0].getpixel((0, 0))
        self.assertIsNone(inspect()[0])
        self.assertIsNone(inspect()[1])
        self.assertIsNone(inspect()[5])

        stale_original = Image.new("RGB", (8, 8), (21, 22, 23))
        newer_frame = Image.new("RGB", (8, 8), (24, 25, 26))
        (begin, finish, select_crop_at, snapshot, _fixed, _offsets, commit,
         replace, inspect, events, _shown, cleared, _status) = build(stale_original)
        begin(Event(1, 1))
        stale_snapshot = snapshot()
        replace(newer_frame, [True], stale_snapshot, True)
        self.assertFalse(commit((1, 1, 7, 7), stale_snapshot))
        self.assertFalse(select_crop_at((1, 1), stale_snapshot))
        self.assertFalse(select_crop_at((1, 1), None))
        self.assertFalse(commit((1, 1, 7, 7), None))
        self.assertFalse(commit((1, 1, 7, 7), stale_snapshot + ("extra",)))
        self.assertFalse(select_crop_offsets())
        begin(Event(2, 2))
        finish(Event(7, 7))
        self.assertFalse(cleared)
        self.assertNotIn("paused", events)
        self.assertNotIn("offset set", [event[0] for event in events if isinstance(event, tuple)])
        self.assertIs(inspect()[0], newer_frame)
        self.assertEqual(newer_frame.getpixel((0, 0)), (24, 25, 26))
        replace(newer_frame, [True], None, True)
        self.assertFalse(select_crop_offsets())
        begin(Event(2, 2))
        self.assertNotIn("paused", events)
        newer_frame.close()
        stale_original.close()

        revoked_on_show_original = Image.new("RGB", (8, 8), (8, 9, 10))
        revoked_child = []

        def capture_revoked_child(*args):
            result = narrow_retained_scope_frame(*args)
            revoked_child.append(result[0])
            return result

        (_begin, _finish, select_crop_at, snapshot, _fixed, _offsets,
         _commit, _replace, _inspect, _events, _shown, cleared, _status) = build(
            revoked_on_show_original, revoke_after_show=True,
            narrower=capture_revoked_child,
        )
        self.assertFalse(select_crop_at((1, 1), snapshot()))
        self.assertTrue(cleared)
        with self.assertRaises(ValueError):
            revoked_on_show_original.getpixel((0, 0))
        with self.assertRaises(ValueError):
            revoked_child[0].getpixel((0, 0))

        replaced_original = Image.new("RGB", (8, 8), (11, 12, 13))
        newer_frame = Image.new("RGB", (8, 8), (14, 15, 16))
        replaced_child = []

        def capture_replaced_child(*args):
            result = narrow_retained_scope_frame(*args)
            replaced_child.append(result[0])
            return result

        (_begin, _finish, select_crop_at, snapshot, _fixed, _offsets,
         _commit, _replace, inspect, _events, _shown, cleared, status) = build(
            replaced_original, replace_after_show=True, newer_frame=newer_frame,
            narrower=capture_replaced_child,
        )
        self.assertFalse(select_crop_at((1, 1), snapshot()))
        self.assertFalse(cleared)
        self.assertIs(inspect()[0], newer_frame)
        self.assertEqual(newer_frame.getpixel((0, 0)), (14, 15, 16))
        self.assertIn("newer selection was left untouched", status.values[-1])
        with self.assertRaises(ValueError):
            replaced_child[0].getpixel((0, 0))
        newer_frame.close()

    def test_ai_reading_baseline_requires_newer_same_scope_frame_and_no_manual_reference(self):
        baseline = object()
        common = dict(
            previous_image=baseline,
            previous_scope=(1, "window", (0, 0, 16, 16)),
            current_scope=(1, "window", (0, 0, 16, 16)),
            previous_frame_id=10,
            current_frame_id=11,
            previous_captured_at_ms=250,
            current_captured_at_ms=500,
        )
        self.assertIs(_ai_reading_baseline_for_request(**common), baseline)
        for overrides in (
            {"current_frame_id": 10},
            {"current_frame_id": 9},
            {"current_captured_at_ms": 250},
            {"current_captured_at_ms": 249},
            {"current_frame_id": True},
            {"previous_captured_at_ms": True},
            {"current_scope": (2, "window", (0, 0, 16, 16))},
            {"manual_reference_present": True},
            {"previous_image": None},
        ):
            values = dict(common)
            values.update(overrides)
            with self.subTest(overrides=overrides):
                self.assertIsNone(_ai_reading_baseline_for_request(**values))

        update = dict(
            request_scope=common["previous_scope"],
            current_scope=common["previous_scope"],
            request_frame_id=11,
            current_frame_id=11,
            request_captured_at_ms=500,
            current_captured_at_ms=500,
            request_revision=4,
            current_revision=4,
            request_had_manual_reference=False,
            manual_reference_present=False,
        )
        self.assertTrue(_ai_reading_baseline_update_is_current(**update))
        for overrides in (
            {"current_scope": (2, "window", (0, 0, 16, 16))},
            {"current_frame_id": 12},
            {"current_captured_at_ms": 499},
            {"current_revision": 5},
            {"request_had_manual_reference": True},
            {"manual_reference_present": True},
            {"request_frame_id": True},
        ):
            values = dict(update)
            values.update(overrides)
            with self.subTest(update_overrides=overrides):
                self.assertFalse(_ai_reading_baseline_update_is_current(**values))

        # Saving then clearing a manual reference cannot recover a discarded AI frame.
        self.assertIsNone(_ai_reading_baseline_for_request(
            None, common["previous_scope"], common["previous_scope"],
            10, 11, 250, 500,
        ))

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_ai_scope_reading_fake_transport_contains_only_current_frame(self):
        def encode(color):
            output = BytesIO()
            Image.new("RGB", (16, 16), color).save(output, format="PNG")
            return output.getvalue()

        previous_png = encode((240, 10, 20))
        current_png = encode((10, 20, 230))
        baseline = object()
        self.assertIs(
            _ai_reading_baseline_for_request(
                baseline, "same-authorized-scope", "same-authorized-scope",
                20, 21, 1000, 1250,
            ),
            baseline,
        )
        self.assertIsNone(_ai_reading_baseline_for_request(
            baseline, "same-authorized-scope", "same-authorized-scope",
            21, 21, 1250, 1250,
        ))

        captured = []
        response = json.dumps({
            "choices": [{"message": {"content": json.dumps({"text": [], "events": []})}}],
        }).encode("utf-8")

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, limit):
                return response[:limit]

        def fake_transport(request, *, timeout):
            self.assertGreater(timeout, 0)
            captured.append(request.data)
            return FakeResponse()

        config = ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "synthetic-vision",
            provider="custom", modality="vision",
        )
        client = MultimodalClient(config, fake_transport)
        prepared = client.prepare_request(current_png, {}, purpose="scope_reading")
        client.inspect(
            current_png, {}, confirmed=True, purpose="scope_reading",
            prepared_request=prepared, authorize_send=lambda: True,
        )

        self.assertEqual(captured, [prepared.body])
        sent_json = json.dumps(json.loads(captured[0]))
        self.assertIn(base64.b64encode(current_png).decode("ascii"), sent_json)
        self.assertNotIn(base64.b64encode(previous_png).decode("ascii"), sent_json)
        self.assertNotIn("device-only synthetic comparison summary", sent_json)

    def test_change_percent_format_preserves_tiny_and_near_complete_counts(self):
        tiny = FrameSummary(
            1000, 1000, True, 8, 8, 1 / 1_000_000, 1 / 255,
            (RegionChange(
                0, 0, 0, 0, 1000, 1000, 1 / 1_000_000, 1 / 255, 1, 1_000_000,
            ),),
            1_000_000, 1, 0, 12,
        )
        tiny_text = format_frame_change_summary(tiny)
        self.assertIn("Less than 0.1% of visible pixels changed", tiny_text)
        self.assertIn("1 of 1,000,000 visible pixels", tiny_text)
        self.assertIn("1 of 1,000,000 visible pixels changed (<0.1%)", tiny_text)

        almost_all = FrameSummary(
            1000, 1000, True, 8, 8, 999_999 / 1_000_000, 1.0,
            (RegionChange(
                0, 0, 0, 0, 1000, 1000, 999_999 / 1_000_000, 1.0,
                999_999, 1_000_000,
            ),),
            1_000_000, 999_999, 0, 12,
        )
        near_full_text = format_frame_change_summary(almost_all)
        self.assertIn("99.9999% of visible pixels changed", near_full_text)
        self.assertIn("999,999 of 1,000,000 visible pixels", near_full_text)
        self.assertNotIn("100.0%", near_full_text)
        self.assertNotIn("100% of visible pixels changed", near_full_text)

    def test_local_frame_comparison_reports_exact_counts_and_relative_capture_times(self):
        summary = FrameSummary(
            480, 300, True, 8, 8, 1 / 144_000, 1 / 144_000,
            (RegionChange(0, 0, 0, 0, 60, 37, 1 / 2_220, 1 / 255, 1, 2_220),),
            144_000, 1, 0, 12,
        )
        formatted = format_local_frame_comparison(
            summary, previous_frame_id=10, current_frame_id=11,
            previous_captured_at_ms=250, current_captured_at_ms=500,
        )
        self.assertTrue(formatted.startswith(
            "Less than 0.1% of visible pixels changed above channel threshold 12 (1 of 144,000)."
        ))
        self.assertIn("frame 10 at +250 ms to frame 11 at +500 ms (250 ms apart", formatted)
        self.assertIn("Only these two explicitly captured frames were compared on this device", formatted)
        self.assertIn("1 of 2,220 visible pixels changed", formatted)
        self.assertNotIn("identical", formatted)

        unchanged = FrameSummary(
            10, 10, True, 8, 8, 0.0, 0.0, (), 90, 0, 10, 12,
        )
        unchanged_text = format_frame_change_summary(unchanged)
        self.assertIn("0 of 90 visible pixels changed", unchanged_text)
        self.assertIn("does not prove the frames were identical", unchanged_text)

        first = FrameSummary(10, 10, False, 8, 8, None, None, (), 75, None, 25, 12)
        first_text = format_frame_change_summary(first)
        self.assertIn("75 visible pixels are eligible", first_text)
        self.assertIn("changes are unknown", first_text)

        for frame_id, captured_at in ((10, 500), (11, 250), (11, 500.0), (True, 500)):
            with self.subTest(frame_id=frame_id, captured_at=captured_at):
                with self.assertRaises(ValueError):
                    format_local_frame_comparison(
                        summary, previous_frame_id=10, current_frame_id=frame_id,
                        previous_captured_at_ms=250, current_captured_at_ms=captured_at,
                    )

    def test_local_frame_comparison_callbacks_bind_authorization_without_auto_capture(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        scope_key = ast.unparse(nested["current_reading_scope_key"])
        self.assertIn("visual_scope_generation", scope_key)
        self.assertIn("target.geometry", scope_key)
        self.assertIn("tuple(vision_masks)", scope_key)
        self.assertNotIn("preview_generation", scope_key)
        self.assertNotIn("visual_frame_id", scope_key)

        compare = ast.unparse(nested["compare_local_change_reference"])
        self.assertIn("_validate_local_frame_pair_order", compare)
        self.assertIn("local_change_scope_is_current", compare)
        self.assertIn("Thread", compare)
        self.assertNotIn("snapshot(", compare)
        self.assertNotIn("send", compare.lower())
        self.assertIn("summarize_frame_changes", ast.unparse(nested["work"]))
        poll = ast.unparse(nested["poll_local_change_result"])
        self.assertIn("ticket[0] != local_change_generation", poll)
        self.assertIn("local_change_scope_is_current", poll)
        self.assertIn("local_change_busy = False", poll)
        self.assertIn("local_change_job_ticket = None", poll)
        self.assertIn("local_change_result = None", poll)
        poll_function = nested["poll_local_change_result"]
        result_publish = next(
            node for node in ast.walk(poll_function)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name)
                    and target.id == "local_change_result" for target in node.targets)
            and isinstance(node.value, ast.Dict)
        )
        scope_check = next(
            node for node in ast.walk(poll_function)
            if isinstance(node, ast.If)
            and any(isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "local_change_scope_is_current"
                    for call in ast.walk(node.test))
        )
        self.assertLess(scope_check.lineno, result_publish.lineno)
        preview_poll = ast.unparse(nested["poll_preview"])
        self.assertIn("note_local_change_frame_arrived", preview_poll)
        note_frame = ast.unparse(nested["note_local_change_frame_arrived"])
        self.assertIn("local_change_result['previous_frame_id']", note_frame)
        self.assertIn("local_change_result['current_frame_id']", note_frame)
        self.assertIn("local_change_busy", note_frame)
        self.assertNotIn("local_change_reference = None", note_frame)

        work = nested["compare_local_change_reference"]
        worker = next(node for node in ast.walk(work)
                      if isinstance(node, ast.FunctionDef) and node.name == "work")
        worker_tree = ast.unparse(worker)
        self.assertIn("summarize_frame_changes", worker_tree)
        self.assertFalse(any(isinstance(node, (ast.Import, ast.ImportFrom))
                             for node in ast.walk(worker)))
        wrapper_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "scope_preview.py"
        )
        wrapper = ast.parse(wrapper_path.read_text(encoding="utf-8"))
        wrapper_imports_canonical_main = any(
            isinstance(node, ast.ImportFrom) and node.level == 1
            and node.module == "app.scope_preview"
            and any(alias.name == "main" for alias in node.names)
            for node in wrapper.body
        )
        wrapper_calls_main_for_script = any(
            isinstance(node, ast.If)
            and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "main" for call in ast.walk(node))
            for node in wrapper.body
        )
        app_imports_summary = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "shadowplayer_worker.perception.scope_reading"
            and any(alias.name == "summarize_frame_changes" for alias in node.names)
            for node in ast.walk(main)
        )
        self.assertTrue(wrapper_imports_canonical_main and wrapper_calls_main_for_script
                        and app_imports_summary)

        clear = ast.unparse(nested["clear"])
        self.assertIn("invalidate_local_change_comparison", clear)
        self.assertIn(
            "invalidate_local_change_comparison",
            ast.unparse(nested["commit_narrowed_scope"]),
        )
        self.assertIn("commit_narrowed_scope", ast.unparse(nested["select_crop_at"]))
        self.assertIn("commit_narrowed_scope", ast.unparse(nested["finish"]))

    def test_scope_summary_runs_in_package_and_direct_import_modes(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "perception" / "scope_reading.py"
        )
        package_summary = importlib.import_module(
            "shadowplayer_worker.perception.scope_reading",
        ).summarize_frame_changes
        worker_path = str(source_path.parent)
        sys.path.insert(0, worker_path)
        try:
            direct_summary = importlib.import_module(
                "scope_reading",
            ).summarize_frame_changes
        finally:
            sys.path.remove(worker_path)

        from PIL import Image

        before = Image.new("RGB", (8, 8), "black")
        after = before.copy()
        after.putpixel((7, 7), (255, 255, 255))
        try:
            package_result = package_summary(before, after, threshold=0)
            direct_result = direct_summary(before, after, threshold=0)
            self.assertEqual(asdict(package_result), asdict(direct_result))
            self.assertEqual(package_result.changed_pixels, 1)
        finally:
            before.close()
            after.close()

    def test_synchronous_policy_quality_mirrors_do_not_invalidate_rounds(self):
        sync_state = [False]
        revision = [8]
        old_policy = SimpleNamespace(teach_quality=("old", 12))
        new_policy = SimpleNamespace(teach_quality=("new", 13))
        current_policy = [old_policy]
        failure_once = [True]

        def quality_changed(summary):
            if is_teach_policy_quality_mirror(
                    sync_state[0], summary, getattr(current_policy[0], "teach_quality", None)):
                return
            revision[0] += 1

        class FakeController:
            def set_policy(self, policy):
                current_policy[0] = policy
                quality_changed(policy.teach_quality)
                if policy is new_policy and failure_once[0]:
                    failure_once[0] = False
                    raise RuntimeError("synthetic controller update failure")
                return policy

        controller = FakeController()

        def exchange(policy):
            return run_teach_policy_state_sync(
                sync_state, lambda: controller.set_policy(policy),
            )

        with self.assertRaisesRegex(RuntimeError, "synthetic controller update failure"):
            exchange(new_policy)
        exchange(old_policy)
        self.assertIs(current_policy[0], old_policy)
        self.assertEqual(revision[0], 8)
        self.assertFalse(sync_state[0])

        quality_changed(("independent", 14))
        self.assertEqual(revision[0], 9)

    def test_untrained_teach_rows_can_be_snapshotted_and_removed(self):
        model = PlayStyle()
        model.record(2.0, -3.0, 25.0, -1)
        self.assertFalse(model.train())
        rows = model.recorded_samples()
        self.assertEqual(learning_model_row_snapshot(model), (False, rows, ()))

        examples = examples_from_rows(
            rows, "manual_keyboard", round_completed=False,
        )
        rebuilt = rebuild_after_removal(
            examples, {examples[0].example_id}, current_play_style=model,
        )
        self.assertEqual(rebuilt.examples, ())
        self.assertFalse(rebuilt.play_style.ready)
        self.assertEqual(rebuilt.play_style.sample_count, 0)

        ready_model = PlayStyle()
        for index in range(12):
            ready_model.record(index / 30, index, 25, -1 if index % 2 else 1)
        self.assertTrue(ready_model.train())
        self.assertEqual(
            learning_model_row_snapshot(ready_model),
            (True, ready_model.recorded_samples(), ready_model.trained_samples()),
        )

        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        remove = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef)
                      and node.name == "remove_reviewed_examples")
        remove_text = ast.unparse(remove)
        self.assertLess(remove_text.index("if not selected_ids"),
                        remove_text.index("rebuild_after_removal"))
        self.assertIn("Select one or more examples to remove.", remove_text)

    def test_learning_replacements_stop_active_supplement_before_mutation(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def first_call_line(node, name):
            lines = [child.lineno for child in ast.walk(node)
                     if isinstance(child, ast.Call)
                     and ((isinstance(child.func, ast.Name) and child.func.id == name)
                          or (isinstance(child.func, ast.Attribute) and child.func.attr == name))]
            self.assertTrue(lines, name)
            return min(lines)

        apply_round = nested["apply_teach_round_state"]
        self.assertLess(
            first_call_line(apply_round, "stop_active_teach_supplement"),
            first_call_line(apply_round, "run_teach_policy_state_sync"),
        )
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "run_teach_policy_state_sync"
            for node in ast.walk(apply_round)
        ))
        self.assertEqual(
            sum(1 for node in ast.walk(apply_round)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "run_teach_policy_state_sync"),
            2,
        )
        quality_callback = nested["game_quality_changed"]
        mirror_guard = first_call_line(quality_callback, "is_teach_policy_quality_mirror")
        invalidation = first_call_line(quality_callback, "invalidate_teach_round_state")
        self.assertLess(mirror_guard, invalidation)

        remove = nested["remove_reviewed_examples"]
        self.assertLess(
            first_call_line(remove, "askokcancel"),
            first_call_line(remove, "install_prepared_learning_state"),
        )
        install = nested["install_prepared_learning_state"]
        self.assertLess(
            first_call_line(install, "stop_active_teach_supplement"),
            first_call_line(install, "commit_learning_replacement"),
        )

        review = nested["review_ai"]
        review_commit_line = min(
            node.lineno for node in ast.walk(review)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "model"
                    for target in node.targets)
        )
        self.assertLess(first_call_line(review, "stop_active_teach_supplement"),
                        review_commit_line)
        file_preflight = nested["prepare_learning_file_dialog"]
        self.assertLess(
            first_call_line(file_preflight, "stop_active_teach_supplement"),
            first_call_line(file_preflight, "learning_io_preflight_actions"),
        )
        replace = nested["replace_learning_model"]
        self.assertIn("install_prepared_learning_state", ast.unparse(replace))
        candidate_apply = nested["apply_learning_candidate"]
        self.assertLess(
            first_call_line(candidate_apply, "confirm_scrolled_preview"),
            first_call_line(candidate_apply, "replace_learning_model"),
        )
        install = nested["install_prepared_learning_state"]
        self.assertLess(first_call_line(install, "stop_active_teach_supplement"),
                        first_call_line(install, "commit_learning_replacement"))

    def test_teach_round_ui_update_failure_does_not_escape_or_fake_data_failure(self):
        calls = []

        def broken_update():
            calls.append("primary")
            raise RuntimeError("synthetic widget failure")

        self.assertFalse(run_teach_round_ui_update(
            broken_update, lambda: calls.append("fallback"),
        ))
        self.assertEqual(calls, ["primary", "fallback"])
        self.assertTrue(run_teach_round_ui_update(lambda: calls.append("success")))
        self.assertEqual(calls[-1], "success")

    def test_multi_source_teach_rows_require_v5_row_provenance(self):
        self.assertFalse(sample_sources_require_v5(("manual_keyboard",) * 12))
        self.assertTrue(sample_sources_require_v5(("manual_keyboard", "manual_game_controller")))
        self.assertTrue(sample_sources_require_v5(("manual_pointer", "mixed")))
        self.assertTrue(sample_sources_require_v5(("mixed",)))
        self.assertTrue(sample_sources_require_v5(("reviewed_ai_annotation",)))
        self.assertFalse(sample_sources_require_v5(()))

        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        export = nested["export_selected"]
        multi_source_branch = next(
            node for node in ast.walk(export)
            if isinstance(node, ast.If)
            and any(isinstance(part, ast.Call)
                    and isinstance(part.func, ast.Name)
                    and part.func.id == "sample_sources_require_v5"
                    for part in ast.walk(node.test))
        )
        package_call = next(
            node for node in ast.walk(multi_source_branch)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "prepare_package_preview"
        )
        keywords = {item.arg: item.value for item in package_call.keywords}
        self.assertIsInstance(keywords["sample_sources"], ast.Name)
        self.assertEqual(keywords["sample_sources"].id, "sample_sources")
        self.assertIsInstance(keywords["temporal_indices"], ast.Name)
        self.assertEqual(keywords["temporal_indices"].id, "temporal_indices")
        empty_temporal_mapping = next(
            node for node in ast.walk(export)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name)
                    and target.id == "temporal_indices" for target in node.targets)
            and isinstance(node.value, ast.Tuple) and not node.value.elts
        )
        self.assertIsNotNone(empty_temporal_mapping)

    def test_supplement_transactions_commit_before_nonfatal_ui_updates(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        for name, commit_call in (
            ("confirm_teach_supplement_append", "apply_teach_round_state"),
            ("undo_last_teach_supplement", "apply_teach_round_state"),
        ):
            callback = nested[name]
            apply_line = min(
                node.lineno for node in ast.walk(callback)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == commit_call
            )
            ui_helper_lines = [
                node.lineno for node in ast.walk(callback)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "run_teach_round_ui_update"
            ]
            self.assertTrue(ui_helper_lines)
            self.assertGreater(max(ui_helper_lines), apply_line)
            self.assertFalse(any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in {"teach_round_status", "teach_round_preview", "teach_round_temporal_choice"}
                and not any(
                    isinstance(parent, ast.Call)
                    and isinstance(parent.func, ast.Name)
                    and parent.func.id == "run_teach_round_ui_update"
                    and node in ast.walk(parent)
                    for parent in ast.walk(callback)
                )
                for node in ast.walk(callback)
            ))
            self.assertTrue(any(
                isinstance(node, ast.Return)
                and isinstance(node.value, ast.Constant)
                and node.value.value is True
                and node.lineno > apply_line
                for node in ast.walk(callback)
            ))

    def test_learning_changes_invalidate_pending_supplement_and_undo(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        for name in (
            "refresh_committed_learning_state", "game_policy_changed", "game_quality_changed",
            "game_demonstration_changed", "load_visual_project",
            "capture_visual_example", "remove_visual_examples", "review_ai",
        ):
            self.assertTrue(any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "invalidate_teach_round_state"
                for node in ast.walk(nested[name])
            ), name)

    def test_teach_supplement_preview_shows_per_row_sources_and_action_types(self):
        outcome = SimpleNamespace(
            round_id=7,
            base_revision=3,
            rows=(
                (0.0, -10.0, 20.0, -1),
                (0.4, 0.0, 20.0, 0),
                (0.8, 10.0, 20.0, 1.0),
                (1.2, 12.0, 20.0, -0.25),
            ),
            sample_sources=(
                "manual_keyboard", "manual_pointer",
                "manual_game_controller", "mixed",
            ),
            completed=True,
            reason="complete",
            quality=(),
        )
        text = format_teach_round_outcome(outcome)
        self.assertIn("complete with 4 row(s)", text)
        self.assertIn("keyboard 1", text)
        self.assertIn("pointer 1", text)
        self.assertIn("controller 1", text)
        self.assertIn("mixed sources 1", text)
        self.assertIn("left 1", text)
        self.assertIn("neutral 1", text)
        self.assertIn("continuous 2", text)
        self.assertIn("active model and saved rows remain unchanged", text)

    def test_interrupted_teach_supplement_is_inspect_only(self):
        outcome = SimpleNamespace(
            round_id=8,
            base_revision=3,
            rows=((0.0, 2.0, 20.0, 1),),
            sample_sources=("manual_keyboard",),
            completed=False,
            reason="focus",
            quality=(),
        )
        current = PlayStyle()
        candidate = PlayStyle()
        current_state = SimpleNamespace(revision=3, play_style=current)
        candidate_state = SimpleNamespace(revision=4, play_style=candidate)
        plan = SimpleNamespace(
            state=candidate_state, temporal_added=0, temporal_message="Not fitted.",
            added_count=0, outcome=outcome, committable=False,
        )
        text = format_teach_append_preview(current_state, plan)
        self.assertIn("interrupted (focus)", text)
        self.assertIn("inspect-only", text)
        self.assertIn("cannot be appended", text)
        self.assertIn("may only be discarded", text)
        self.assertNotIn("capacity remaining", text)

    def test_teach_supplement_preview_rejects_nonfinite_actions(self):
        outcome = SimpleNamespace(
            round_id=9,
            base_revision=3,
            rows=((0.0, 2.0, 20.0, float("nan")),),
            sample_sources=("manual_keyboard",),
            completed=True,
            reason="complete",
            quality=(),
        )
        with self.assertRaisesRegex(ValueError, "Invalid Teach supplement action"):
            format_teach_round_outcome(outcome)

    def test_example_removal_status_distinguishes_manual_and_ai_withdrawal(self):
        manual = format_example_removal_status(1, 0, 0, False, False)
        self.assertIn("Removed 1 selected example(s)", manual)
        self.assertNotIn("AI labels were withdrawn", manual)

        ai = format_example_removal_status(12, 12, 0, False, False)
        self.assertIn("All selected reviewed AI labels were withdrawn", ai)
        self.assertIn("Imitate is disabled", ai)

    def test_comparison_callbacks_exclude_unrecorded_and_interrupted_rows(self):
        # OpenAI-Codex
        from shadowplayer_worker.app.learning_comparison_ui import (
            HUMAN_SOURCE_CATEGORIES, build_comparison_dataset,
        )
        from shadowplayer_worker.learning.learning_review import ReviewedExample

        source = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main) if isinstance(node, ast.FunctionDef)}
        inserted, messages, started = [], [], []
        examples = (
            ReviewedExample("sample-0001", (0.0, 10, 20, -1), "manual_keyboard", round_completed=True),
            ReviewedExample("sample-0002", (0.1, 20, 20, 1), "manual_pointer", round_completed=False),
            ReviewedExample("sample-0003", (0.2, 30, 20, 1), "manual_game_controller"),
            ReviewedExample("sample-0004", (0.3, 40, 20, 1), "reviewed_ai_annotation", ai_mode="local"),
        )
        tree = SimpleNamespace(get_children=lambda *_: (),
                               insert=lambda *args, **kwargs: inserted.append(kwargs["values"]),
                               selection=lambda: ("sample-0003",))
        sink = SimpleNamespace(set=messages.append)
        clear_historical_session = Mock()
        clear_source_policy = Mock()
        env = dict(HUMAN_SOURCE_CATEGORIES=HUMAN_SOURCE_CATEGORIES, review_examples=examples,
                   export_review_provenance=SimpleNamespace(get=lambda: False), export_review_epoch=[0],
                   review_tree=tree, review_count=sink, comparison_status_hint=sink,
                   comparison_selection_hint=sink, invalidate_comparison_view=lambda: None,
                   clear_historical_session=clear_historical_session,
                   clear_source_policy=clear_source_policy,
                   remove_examples_button=SimpleNamespace(configure=lambda **_: None),
                   update_review_selection_controls=lambda **_: None, comparison_busy=False,
                   active_page="learning_data", learning_content="content",
                   learning_tabs=SimpleNamespace(select=lambda: "content"),
                   export_operation_active=[False],
                   prepare_learning_file_dialog=lambda: True,
                   capture_export_context=lambda **_: object(),
                   export_context_is_current=lambda *_: True,
                   build_comparison_dataset=build_comparison_dataset,
                   start_comparison_worker=lambda *args, **kwargs: (started.append(args) or True))
        for name in ("render_review_examples", "compare_selected_examples", "export_comparison_set"):
            node = callbacks[name]
            node.decorator_list = []
            if name == "compare_selected_examples":
                import textwrap
                from shadowplayer_worker.perception.numeric_selection import make_comparison_holdout_from_dataset
                env.update(make_comparison_holdout_from_dataset=make_comparison_holdout_from_dataset,
                           numeric_selection_epoch=[0], capture_export_context=lambda **_: object(),
                           export_context_is_current=lambda *_: True,
                           messagebox=SimpleNamespace(askokcancel=lambda *_args, **_kw: True), root=None)
                source_text = ("def make_compare():\n"
                               "    comparison_holdout_snapshot = None\n"
                               + textwrap.indent(ast.unparse(callbacks["start_comparison_with_holdout"]), "    ")
                               + "\n" + textwrap.indent(ast.unparse(node), "    ")
                               + "\n    return compare_selected_examples\n")
                exec(compile(source_text, str(source), "exec"), env)
                env[name] = env["make_compare"]()
            else:
                exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), env)
        env["render_review_examples"]()
        clear_historical_session.assert_called_once_with(
            "The learning rows changed. Run a new comparison before historical review.",
            clear_binding=True,
        )
        if any(
                isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "clear_source_policy"
                for node in ast.walk(callbacks["render_review_examples"])):
            clear_source_policy.assert_called_once_with(
                "The learning rows changed. Run a new current comparison before using a source policy.",
                clear_binding=True,
            )
        self.assertIn("Completed", inserted[0][3])
        self.assertIn("Interrupted", inserted[1][3])
        self.assertIn("Not recorded", inserted[2][3])
        self.assertIn("Comparison excluded", inserted[2][3])
        self.assertEqual(inserted[3][2], "local")
        self.assertIn("Reviewed AI", inserted[3][3])
        env["compare_selected_examples"]()
        env["export_comparison_set"]()
        self.assertFalse(started)
        self.assertTrue(any("no recorded completion" in message for message in messages))
        tree.selection = lambda: ("sample-0002",)
        env["compare_selected_examples"]()
        env["export_comparison_set"]()
        self.assertFalse(started)
        self.assertTrue(any("Interrupted Teach" in message for message in messages))

    def test_incomplete_teach_rows_are_labeled_and_excluded_from_temporal_fit(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        changed = nested["game_demonstration_changed"]
        self.assertTrue(any(arg.arg == "completed" for arg in changed.args.kwonlyargs))
        self.assertFalse(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "train"
            for node in ast.walk(changed)
        ))
        temporal_fit = next(node for node in ast.walk(main)
                            if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "fit"
                            and isinstance(node.func.value, ast.Name)
                            and node.func.value.id == "TemporalImitation")
        self.assertTrue(any(
            isinstance(parent, ast.If)
            and any(isinstance(test_node, ast.Name) and test_node.id == "completed"
                    for test_node in ast.walk(parent.test))
            and temporal_fit in ast.walk(parent)
            for parent in ast.walk(changed)
        ))
        render = nested["render_review_examples"]
        self.assertTrue(any(
            isinstance(node, ast.Constant) and isinstance(node.value, str)
            and "Incomplete Teach" in node.value
            for node in ast.walk(render)
        ))
        reset = nested["game_policy_changed"]
        self.assertTrue(any(
            isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "review_examples"
                    for target in node.targets)
            and isinstance(node.value, ast.Tuple) and not node.value.elts
            for node in ast.walk(reset)
        ))

    def setUp(self):
        bounds = (0, 0, 800, 450)
        geometry = make_window_geometry(
            (800, 450), (0, 0), (800, 450), 96, 1, bounds,
            (MonitorGeometry(1, bounds, True),),
        )
        self.target = Target(
            100, 101, 102, "Fixture", "TestWindow", (800, 450), geometry,
        )
        self.api = Mock()
        self.api.identify.return_value = self.target
        self.api.render.return_value.size = self.target.size

    def test_region_selection_ui_transaction_preserves_reentrant_new_scope(self):
        for raise_after_change in (False, True):
            state = {"scope": "empty"}
            rollbacks = []

            def stage():
                previous = dict(state)
                state["scope"] = "provisional"
                return previous

            def current():
                return state["scope"] == "provisional"

            def show_new_scope():
                state["scope"] = "new authorized window"
                if raise_after_change:
                    raise RuntimeError("synthetic stale UI callback")

            accepted = run_region_selection_ui_transaction(
                stage, current, (show_new_scope,),
                lambda previous: (rollbacks.append(previous), state.update(previous)),
            )
            self.assertFalse(accepted)
            self.assertEqual(state["scope"], "new authorized window")
            self.assertEqual(rollbacks, [])

    def test_region_selection_ui_transaction_rolls_back_only_its_own_failure(self):
        state = {"scope": "empty"}
        rollbacks = []

        def stage():
            previous = dict(state)
            state["scope"] = "provisional"
            return previous

        def rollback(previous):
            rollbacks.append(previous)
            state.update(previous)

        def failed_publisher():
            raise RuntimeError("synthetic display failure")

        self.assertFalse(run_region_selection_ui_transaction(
            stage, lambda: state["scope"] == "provisional",
            (failed_publisher,), rollback,
        ))
        self.assertEqual(state["scope"], "empty")
        self.assertEqual(rollbacks, [{"scope": "empty"}])

    def test_region_selection_final_geometry_failure_rolls_back_and_releases_image(self):
        class Image:
            def __init__(self):
                self.close_count = 0

            def close(self):
                self.close_count += 1

        image = Image()
        registry = {}
        state = {"frame": None, "generation": 12}
        previous = {"frame": None, "generation": 12}

        def stage():
            registry[id(image)] = [image, False]
            state["frame"] = image
            state["generation"] += 1
            return previous

        def provisional_current():
            return state["frame"] is image and state["generation"] == 13

        def show_and_recheck_geometry():
            raise PermissionError("synthetic primary display geometry changed")

        def rollback(snapshot):
            state.update(snapshot)

        accepted = run_region_selection_ui_transaction(
            stage, provisional_current, (show_and_recheck_geometry,), rollback,
        )
        if not accepted and state["frame"] is image and state["generation"] == 13:
            rollback(previous)
        released = release_region_delivery_image(registry, image, state["frame"])
        self.assertFalse(accepted)
        self.assertTrue(released)
        self.assertEqual(state, previous)
        self.assertEqual(image.close_count, 1)
        self.assertNotIn(id(image), registry)

    def test_region_delivery_closes_rejected_image_once_and_preserves_reused_owner(self):
        class Image:
            def __init__(self):
                self.close_count = 0

            def close(self):
                self.close_count += 1

        rejected = Image()
        rejected_registry = {id(rejected): [rejected, False]}
        self.assertTrue(close_region_delivery_image_once(rejected_registry, rejected))
        self.assertTrue(release_region_delivery_image(rejected_registry, rejected, None))
        self.assertEqual(rejected.close_count, 1)
        self.assertNotIn(id(rejected), rejected_registry)

        retained = Image()
        retained_registry = {id(retained): [retained, False]}
        self.assertFalse(release_region_delivery_image(
            retained_registry, retained, retained,
        ))
        self.assertEqual(retained.close_count, 0)
        self.assertNotIn(id(retained), retained_registry)

    def test_screen_region_delivery_pins_size_and_rechecks_live_token(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        region_text = ast.unparse(nested["region"])
        receive = next(node for node in ast.walk(nested["region"])
                       if isinstance(node, ast.FunctionDef) and node.name == "receive")
        receive_text = ast.unparse(receive)
        self.assertIn("expected_primary_size = api.primary_size()", region_text)
        self.assertIn("expected_primary_size=expected_primary_size", region_text)
        self.assertIn("run_region_selection_ui_transaction", receive_text)
        self.assertIn("primary_size != expected_primary_size", receive_text)
        self.assertIn("not is_current(candidate)", receive_text)
        self.assertIn("visual_scope_generation == selection_generation + 1", receive_text)
        self.assertIn("frame is image", receive_text)
        self.assertIn("release_region_delivery_image", ast.unparse(nested["region"]))
        self.assertIn("verify_display_size", receive_text)
        verify_final = next(node for node in ast.walk(receive)
                            if isinstance(node, ast.FunctionDef)
                            and node.name == "verify_final_display_size")
        self.assertIn("primary_display_scope_is_current", ast.unparse(verify_final))
        transaction = next(node for node in ast.walk(receive)
                           if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Name)
                           and node.func.id == "run_region_selection_ui_transaction")
        publisher_names = [node.id for node in ast.walk(transaction.args[2])
                           if isinstance(node, ast.Name)]
        self.assertEqual(publisher_names[-1], "verify_final_display_size")
        self.assertIn("provisional_image_is_owned", receive_text)

    def test_thread_dpi_context_is_restored_after_success_and_failure(self):
        def setter(value):
            calls.append(value)
            return scope_module.ct.c_void_p(501 if len(calls) == 1 else 1)

        calls = []
        with thread_dpi_awareness_context(setter) as active:
            self.assertTrue(active)
        self.assertEqual(len(calls), 2)
        self.assertEqual(setter.argtypes, [scope_module.ct.c_void_p])
        self.assertIs(setter.restype, scope_module.ct.c_void_p)

        calls.clear()
        with self.assertRaisesRegex(RuntimeError, "synthetic body failure"):
            with thread_dpi_awareness_context(setter) as active:
                self.assertTrue(active)
                raise RuntimeError("synthetic body failure")
        self.assertEqual(len(calls), 2)

    def test_render_does_not_restore_hgdi_error_as_selected_object(self):
        api = Windows.__new__(Windows)
        calls = []
        api.CreateCompatibleDC = lambda _dc: 10

        def create_bitmap(_dc, _header, _usage, pixels, _section, _offset):
            scope_module.ct.cast(pixels, scope_module.ct.POINTER(scope_module.ct.c_void_p)).contents.value = 400
            return 20

        api.CreateDIBSection = create_bitmap
        invalid = scope_module.ct.c_void_p(-1).value
        api.SelectObject = lambda dc, obj: (calls.append((dc, obj)) or invalid)
        api.PrintWindow = lambda *_args: self.fail("PrintWindow must not run after HGDI_ERROR")
        api.GdiFlush = lambda: True
        api.DeleteDC = lambda dc: calls.append(("DeleteDC", dc))
        api.DeleteObject = lambda bitmap: calls.append(("DeleteObject", bitmap))
        with self.assertRaisesRegex(OSError, "Cannot select bitmap"):
            api._render(100, (2, 2))
        self.assertEqual(calls.count((10, 20)), 1)
        self.assertEqual(calls.count(("DeleteDC", 10)), 1)
        self.assertEqual(calls.count(("DeleteObject", 20)), 1)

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

    def test_visual_teaching_region_uses_inward_pixels_while_masks_use_outward_pixels(self):
        preview_size = (420, 157)
        source_size = (684, 256)
        start, end = (31, 17), (142, 88)
        self.assertEqual(selection(start, end, preview_size, source_size), (51, 28, 231, 143))
        self.assertEqual(
            selection((142, 88), (31, 17), preview_size, source_size),
            (51, 28, 231, 143),
        )
        self.assertEqual(
            selection_outward(start, end, preview_size, source_size),
            (50, 27, 232, 144),
        )
        self.assertEqual(
            selection_outward(end, start, preview_size, source_size),
            (50, 27, 232, 144),
        )
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        finish = nested["finish"]
        visual_branch = next(node for node in ast.walk(finish)
                             if isinstance(node, ast.If)
                             and isinstance(node.test, ast.Name)
                             and node.test.id == "visual_region_mode")
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "selection"
            for node in ast.walk(visual_branch)
        ))
        mapper = next(node for node in ast.walk(finish)
                      if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "mapper"
                              for target in node.targets))
        self.assertIsInstance(mapper.value, ast.IfExp)
        self.assertEqual(mapper.value.body.id, "selection_outward")
        self.assertEqual(mapper.value.orelse.id, "selection")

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

    def test_snapshot_marks_capture_completion_before_post_capture_validation(self):
        events = []

        class Frame:
            size = (800, 450)

            def close(self):
                events.append("close")

        api = SimpleNamespace(
            identify=lambda _handle: (events.append("identify") or self.target),
            render=lambda *_args: (events.append("render") or Frame()),
        )
        result = snapshot(
            api, self.target, on_captured=lambda: events.append("capture_complete"),
        )
        self.assertEqual(events, ["identify", "render", "capture_complete", "identify"])
        self.assertEqual(result.size, self.target.size)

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

    def test_monitor_snapshot_rejects_out_of_bounds_crop_before_capture(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            monitor_snapshot(self.api, self.target, (-1, 0, 20, 20))
        self.api.render.assert_not_called()
        self.api.render.return_value.crop.assert_not_called()
        self.api.render.return_value.close.assert_not_called()

    def test_monitor_snapshot_rejects_bool_and_invalid_falsey_rectangles_before_capture(self):
        invalid_rectangles = (
            False, 0, "", (),
            (False, 0, self.target.size[0], self.target.size[1]),
            (0, 0, True, self.target.size[1]),
            (0, 0, self.target.size[0], float(self.target.size[1])),
        )
        for rect in invalid_rectangles:
            with self.subTest(rect=rect):
                api = Mock()
                api.identify.return_value = self.target
                api.render.return_value.size = self.target.size
                with self.assertRaises(ValueError):
                    monitor_snapshot(api, self.target, rect)
                api.render.assert_not_called()

    def test_monitor_snapshot_preserves_none_full_client_and_mutable_full_rect(self):
        for rect in (None, (0, 0, *self.target.size), [0, 0, *self.target.size]):
            with self.subTest(rect=rect):
                api = Mock()
                api.identify.return_value = self.target
                api.render.return_value.size = self.target.size
                result = monitor_snapshot(api, self.target, rect)
                self.assertIs(result, api.render.return_value)
                api.render.assert_called_once_with(self.target.handle, self.target.size)
                api.render.return_value.crop.assert_not_called()

    def test_masked_capture_rejects_invalid_falsey_and_oversized_masks_before_capture(self):
        invalid_masks = (
            None, False, 0, "", b"",
            ((False, 0, 1, 1),),
            ((0, 0.0, 1, 1),),
            ((0, 0, 801, 1),),
            ((290, 0, 301, 1),),
            ((0, 0, 1, 1),) * 65,
        )
        for masks in invalid_masks:
            with self.subTest(masks=masks):
                api = Mock()
                api.identify.return_value = self.target
                api.render.return_value.size = self.target.size
                with self.assertRaises(ValueError):
                    scope_module.capture_masked_monitor_snapshot(
                        api, self.target, (10, 20, 310, 320), masks,
                    )
                api.render.assert_not_called()

    def test_masked_capture_accepts_empty_tuple_and_list_without_masking(self):
        for masks in ((), []):
            with self.subTest(masks=masks):
                api = Mock()
                api.identify.return_value = self.target
                api.render.return_value.size = self.target.size
                cropped = api.render.return_value.crop.return_value
                result = scope_module.capture_masked_monitor_snapshot(
                    api, self.target, (10, 20, 310, 320), masks,
                )
                self.assertIs(result, cropped)
                api.render.return_value.crop.assert_called_once_with((10, 20, 310, 320))

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_masked_capture_freezes_mutable_crop_and_masks_before_renderer_or_callback(self):
        for mutation_point in ("render", "on_captured"):
            with self.subTest(mutation_point=mutation_point):
                topology = (MonitorGeometry(1, (0, 0, 800, 450), True),)
                geometry = make_window_geometry(
                    client_size=(8, 6), client_origin=(0, 0), client_end=(8, 6),
                    dpi=96, monitor_handle=1, monitor_bounds=(0, 0, 800, 450),
                    topology=topology,
                )
                target = replace(self.target, size=(8, 6), geometry=geometry)
                source = Image.new("RGB", target.size)
                for y in range(source.height):
                    for x in range(source.width):
                        source.putpixel((x, y), (x * 20, y * 30, 77))
                source_rect = [1, 1, 7, 5]
                masks = [[2, 1, 4, 3]]

                def mutate_inputs():
                    source_rect[:] = [0, 0, 8, 6]
                    masks.clear()

                api = Mock()
                api.identify.return_value = target

                def render(_handle, _size):
                    if mutation_point == "render":
                        mutate_inputs()
                    return source.copy()

                api.render.side_effect = render

                def on_captured():
                    if mutation_point == "on_captured":
                        mutate_inputs()

                result = scope_module.capture_masked_monitor_snapshot(
                    api, target, source_rect, masks, on_captured=on_captured,
                )
                try:
                    self.assertEqual(source_rect, [0, 0, 8, 6])
                    self.assertEqual(masks, [])
                    self.assertEqual(result.size, (6, 4))
                    self.assertEqual(result.getpixel((0, 0)), source.getpixel((1, 1)))
                    self.assertEqual(result.getpixel((2, 1)), (0, 0, 0))
                    self.assertEqual(result.getpixel((3, 2)), (0, 0, 0))
                finally:
                    result.close()
                    source.close()

    @unittest.skipIf(Image is None, "Image checks require Pillow")
    def test_authorized_snapshot_freezes_crop_and_inner_masks_before_authorization_apis(self):
        for mutation_point in ("foreground_pid", "identify"):
            with self.subTest(mutation_point=mutation_point):
                target = self.target
                source = Image.new("RGB", target.size, (40, 60, 80))
                source_rect = [1, 1, 7, 5]
                masks = ([2, 1, 4, 3],)
                changed = [False]

                def mutate_inputs_once():
                    if not changed[0]:
                        changed[0] = True
                        source_rect.clear()
                        masks[0].clear()

                api = Mock()
                api.render.side_effect = lambda _handle, _size: source.copy()
                if mutation_point == "foreground_pid":
                    api.identify.return_value = target

                    def foreground_pid():
                        mutate_inputs_once()
                        return 41

                    api.foreground_pid.side_effect = foreground_pid
                else:
                    api.foreground_pid.return_value = 41

                    def identify(_handle):
                        mutate_inputs_once()
                        return target

                    api.identify.side_effect = identify

                result = scope_module.authorized_monitor_snapshot(
                    api, target, source_rect, masks, 41,
                )
                try:
                    self.assertTrue(changed[0])
                    self.assertEqual(source_rect, [])
                    self.assertEqual(masks[0], [])
                    self.assertEqual(result.size, (6, 4))
                    self.assertEqual(result.getpixel((0, 0)), (40, 60, 80))
                    self.assertEqual(result.getpixel((2, 1)), (0, 0, 0))
                finally:
                    result.close()
                    source.close()

    def test_authorized_snapshot_missing_target_keeps_permission_error_without_api_access(self):
        with self.assertRaises(PermissionError):
            scope_module.authorized_monitor_snapshot(
                self.api, None, (0, 0, 10, 10), (), 41,
            )
        self.api.foreground_pid.assert_not_called()
        self.api.identify.assert_not_called()
        self.api.render.assert_not_called()

    def test_snapshot_releases_frame_when_callback_or_crop_fails(self):
        api = Mock()
        api.identify.return_value = self.target
        api.render.return_value.size = self.target.size

        def fail_callback():
            raise RuntimeError("synthetic capture callback failure")

        with self.assertRaisesRegex(RuntimeError, "callback"):
            monitor_snapshot(api, self.target, (10, 20, 310, 320), on_captured=fail_callback)
        api.render.return_value.close.assert_called_once()
        api.render.return_value.crop.assert_not_called()

        api = Mock()
        api.identify.return_value = self.target
        api.render.return_value.size = self.target.size
        api.render.return_value.crop.side_effect = OSError("synthetic crop failure")
        with self.assertRaisesRegex(OSError, "crop"):
            monitor_snapshot(api, self.target, (10, 20, 310, 320))
        api.render.return_value.close.assert_called_once()

    def test_mask_application_failure_closes_the_cropped_capture(self):
        api = Mock()
        api.identify.return_value = self.target
        api.render.return_value.size = self.target.size
        cropped = api.render.return_value.crop.return_value
        with patch.object(scope_module, "apply_exclusion_masks", side_effect=ValueError("synthetic mask failure")):
            with self.assertRaisesRegex(ValueError, "mask"):
                scope_module.capture_masked_monitor_snapshot(
                    api, self.target, (10, 20, 310, 320), ((1, 1, 2, 2),),
                )
        api.render.return_value.close.assert_called_once()
        cropped.close.assert_called_once()

    def test_focus_loss_is_fail_closed(self):
        self.assertFalse(focus_was_lost(12, 12))
        self.assertTrue(focus_was_lost(12, 13))
        self.assertTrue(focus_was_lost(12, 0))

    def test_foreground_and_source_authorization_fail_closed_but_allow_one_display_crop(self):
        self.api.foreground_pid.return_value = 41
        self.assertTrue(foreground_application_is_current(self.api, 41))
        self.assertTrue(foreground_scope_is_current(self.api, self.target, 41))
        self.assertFalse(foreground_scope_is_current(self.api, None, 41))
        self.assertTrue(authorized_source_is_current(
            self.api, None, "Primary display selection", 41,
        ))
        self.assertFalse(authorized_source_is_current(self.api, None, "", 41))

        for pid in (0, True, None, "41"):
            self.api.foreground_pid.return_value = pid
            self.assertFalse(foreground_application_is_current(self.api, 41))
            self.assertFalse(authorized_source_is_current(
                self.api, None, "Primary display selection", 41,
            ))
        self.api.foreground_pid.side_effect = OSError("unavailable")
        self.assertFalse(foreground_scope_is_current(self.api, self.target, 41))
        self.assertFalse(authorized_source_is_current(
            self.api, None, "Primary display selection", 41,
        ))

        self.api.foreground_pid.side_effect = None
        self.api.foreground_pid.return_value = 41
        self.api.identify.return_value = replace(self.target, pid=999)
        self.assertFalse(foreground_scope_is_current(self.api, self.target, 41))

    def test_monitor_capture_checks_before_and_after_and_closes_on_focus_loss(self):
        self.api.foreground_pid.return_value = 0
        with self.assertRaises(PermissionError):
            authorized_monitor_snapshot(self.api, self.target, (0, 0, 10, 10), (), 41)
        self.api.render.assert_not_called()

        self.api.foreground_pid.side_effect = [41, 42]
        self.api.identify.return_value = self.target
        cropped = self.api.render.return_value.crop.return_value
        with self.assertRaises(PermissionError):
            authorized_monitor_snapshot(self.api, self.target, (0, 0, 10, 10), (), 41)
        cropped.close.assert_called_once()

    def test_preview_delivery_checks_identity_and_authorization_for_each_entry(self):
        self.api.foreground_pid.return_value = 41
        self.assertTrue(preview_delivery_is_current(self.api, self.target, 7, 7, True, 41))
        self.assertFalse(preview_delivery_is_current(self.api, self.target, 6, 7, True, 41))
        self.assertFalse(preview_delivery_is_current(self.api, self.target, 7, 7, False, 41))
        self.assertFalse(preview_delivery_is_current(self.api, None, 7, 7, True, 41))
        self.api.foreground_pid.return_value = 0
        self.assertFalse(preview_delivery_is_current(self.api, self.target, 7, 7, True, 41))

    def test_ai_scope_and_transport_gate_support_only_current_window_or_display_crop(self):
        session = AnalysisSession()
        self.api.foreground_pid.return_value = 41
        frame, config = object(), object()
        rect, size, masks = (1, 2, 300, 400), (800, 600), ((5, 6, 9, 10),)

        def current(target, source, current_frame=frame, current_rect=rect,
                    current_size=size, current_masks=masks, current_config=config,
                    source_is_current=None):
            return ai_result_scope_is_current(
                session, 0, self.api, target, target, source, source,
                current_frame, frame, current_rect, rect, current_size, size,
                current_masks, masks, current_config, config, 41,
                source_is_current=source_is_current,
            )

        self.assertTrue(current(self.target, "Window fixture"))
        self.assertTrue(current(None, "Primary display selection"))
        self.assertFalse(current(None, "No source"))
        self.assertFalse(current(self.target, "Window fixture", object()))
        self.assertFalse(current(self.target, "Window fixture", current_rect=(0, 0, 1, 1)))
        self.assertFalse(current(self.target, "Window fixture", current_size=(1, 1)))
        self.assertFalse(current(self.target, "Window fixture", current_masks=()))
        self.assertFalse(current(self.target, "Window fixture", current_config=object()))
        expected_geometry = SimpleNamespace(
            primary_size=(1920, 1080), dpi=96, topology=(1,),
        )
        self.api.primary_size.return_value = (1920, 1080)
        self.api.display_geometry.return_value = expected_geometry
        self.api.same_display_geometry.side_effect = lambda left, right: left == right
        self.assertTrue(current(
            None, "Primary display selection",
            source_is_current=lambda: authorized_visual_source_is_current(
                self.api, None, "Primary display selection", expected_geometry,
                (1920, 1080), 77, 41,
            ),
        ))
        self.api.display_geometry.return_value = SimpleNamespace(
            primary_size=(1920, 1080), dpi=120, topology=(1,),
        )
        self.assertFalse(current(
            None, "Primary display selection",
            source_is_current=lambda: authorized_visual_source_is_current(
                self.api, None, "Primary display selection", expected_geometry,
                (1920, 1080), 77, 41,
            ),
        ))
        self.assertFalse(current(None, "Primary display selection", source_is_current=lambda: False))
        self.api.foreground_pid.return_value = 0
        self.assertFalse(current(
            None, "Primary display selection", source_is_current=lambda: True,
        ))
        self.api.foreground_pid.return_value = 41
        self.api.identify.return_value = replace(self.target, pid=999)
        self.assertFalse(current(
            self.target, "Window fixture", source_is_current=lambda: True,
        ))
        self.api.identify.return_value = self.target
        self.api.foreground_pid.return_value = 0
        self.assertFalse(current(None, "Primary display selection"))

        self.api.foreground_pid.return_value = 41
        gate = OneShotSendGate()
        gate.arm(3)
        self.assertTrue(authorize_ai_transport(
            gate, 3, self.api, None, "Primary display selection", 41,
        ))
        self.assertFalse(gate.authorize(3))
        gate.arm(4)
        self.api.foreground_pid.return_value = 0
        self.assertFalse(authorize_ai_transport(gate, 4, self.api, self.target, None, 41))
        self.assertFalse(gate.authorize(4))
        self.api.foreground_pid.return_value = 41
        gate.arm(5)
        current_checks = iter((True, False))
        self.assertFalse(authorize_ai_transport(
            gate, 5, self.api, None, "Primary display selection", 41,
            source_is_current=lambda: next(current_checks),
        ))
        self.assertFalse(gate.authorize(5))

    def test_preview_old_generation_cannot_replace_new_queue_or_revoke_new_ai_gate(self):
        results = Queue(maxsize=1)
        lock = Lock()
        generation = {"value": 7}
        old_stop = Event()
        new_image = Mock()
        gate = OneShotSendGate()
        gate.arm(123)
        results.put_nowait((12, new_image, "new", None))

        lock.acquire()
        outcome = []
        worker = Thread(target=lambda: outcome.append(publish_preview_failure(
            results, lock, 7, old_stop, "late old error", lambda: generation["value"],
        )))
        worker.start()
        old_stop.set()
        generation["value"] = 12
        lock.release()
        worker.join(2)

        self.assertFalse(worker.is_alive())
        self.assertEqual(outcome, [False])
        self.assertEqual(results.get_nowait(), (12, new_image, "new", None))
        new_image.close.assert_not_called()
        self.assertTrue(gate.authorize(123))

        stale_image = Mock()
        old_stop.set()
        self.assertFalse(publish_preview_entry(
            results, lock, (7, stale_image, "old", None), old_stop,
            lambda: generation["value"],
        ))
        stale_image.close.assert_called_once()

    def test_current_preview_error_closes_old_frame_and_queues_one_error(self):
        results = Queue(maxsize=1)
        lock = Lock()
        stop = Event()
        previous = Mock()
        results.put_nowait((5, previous, "old", None))
        self.assertTrue(publish_preview_failure(
            results, lock, 5, stop, "capture failed", lambda: 5,
        ))
        self.assertTrue(stop.is_set())
        previous.close.assert_called_once()
        self.assertEqual(results.get_nowait(), (5, None, None, "capture failed"))

    def test_scope_reading_result_text_values_bounds_and_events_are_visible(self):
        result = InspectionResult(
            (TextObservation("分數 Score-TEST", "zh-Hant", 0.99,
                             (0.1, 0.2, 0.3, 0.4), 82736),),
            (UIEvent("button", "Start control", 0.91,
                     (0.2, 0.3, 0.2, 0.1), 0),),
            ActionSuggestion("right", "must not be surfaced", 0.99),
            "scope_reading",
        )
        text = format_ai_result(result, "2026-12-14 12:00")
        for expected in ("分數 Score-TEST", "zh-Hant", "0.99", "82736",
                         "(0.1, 0.2, 0.3, 0.4)", "button", "Start control"):
            self.assertIn(expected, text)
        self.assertNotIn("must not be surfaced", text)
        self.assertNotIn("Action suggestion:", text)

        empty = format_ai_result(InspectionResult((), (), None, "scope_reading"))
        self.assertIn("no text returned", empty)
        self.assertIn("UI events: none returned", empty)
        text_only = format_ai_result(InspectionResult((), (), None, "text"))
        self.assertIn("no image was sent", text_only)
        self.assertIn("OCR", text_only)

    def test_scope_scene_review_groups_located_review_and_unreported_categories(self):
        result = InspectionResult(
            (),
            (
                UIEvent("Health bar", "Current health", 0.95,
                        (0.10, 0.10, 0.15, 0.20), 0, "status_bar"),
                UIEvent("Small object", "Shape is unclear", 0.74,
                        (0.38, 0.10, 0.18, 0.20), 1, "object"),
                UIEvent("Unclear mark", "Meaning is unknown", 0.99,
                        (0.68, 0.10, 0.18, 0.20), 2, "unknown"),
            ),
            ActionSuggestion("right", "must not be shown", 0.99),
            "scope_reading",
        )
        review = review_scope_reading_scene(
            result, source_size=(100, 50), png_size=(200, 100), masks=(),
        )

        text = format_ai_result(
            result, "confirmed frame 42", source_size=(100, 50),
            png_size=(200, 100), authorized_source_rect=(50, 60, 150, 110),
            scope_scene_review=review,
        )

        self.assertIn("Captured source-frame time: confirmed frame 42", text)
        self.assertIn("Authorized source pixels: (50, 60, 150, 110)", text)
        self.assertIn("SCENE CATEGORY REVIEW", text)
        self.assertIn("Event order is not a sequence across time", text)
        self.assertIn("Frame coverage does not measure understanding", text)
        self.assertIn("Located with sufficient evidence at confidence 0.75 or higher", text)
        self.assertIn(
            "Status bar · Health bar · Current health · crop pixels (10, 5, 25, 15) "
            "· model-reported confidence 0.95",
            text,
        )
        self.assertIn("Needs manual review:", text)
        self.assertIn("Object · Small object", text)
        self.assertIn("confidence is below 0.75", text)
        self.assertIn("Unknown · Unclear mark", text)
        self.assertIn("category is unknown", text)
        self.assertIn("Categories not reported by this response:", text)
        self.assertIn("Icon", text)
        self.assertIn("Menu", text)
        self.assertIn("Unreported categories may still be present", text)
        self.assertNotIn("must not be shown", text)

        other_mode = InspectionResult((), result.events, None, "vision")
        other_mode_text = format_ai_result(other_mode, scope_scene_review=review)
        self.assertNotIn("SCENE CATEGORY REVIEW", other_mode_text)

    def test_scope_scene_numeric_conflict_blocks_all_positive_categories(self):
        result = InspectionResult(
            (
                TextObservation("Health: 80", "en", 0.99, (0.1, 0.1, 0.3, 0.2), 80),
                TextObservation("Health: 81", "en", 0.99, (0.1, 0.1, 0.3, 0.2), 81),
            ),
            (UIEvent("Health display", "Visible status", 0.99,
                     (0.1, 0.1, 0.3, 0.2), 0, "status_bar"),),
            None,
            "scope_reading",
        )
        review = review_scope_reading_scene(
            result, source_size=(100, 50), png_size=(100, 50), masks=(),
        )
        self.assertTrue(review.verification.conflicts)
        self.assertFalse(review.located)

        text = format_ai_result(result, scope_scene_review=review)
        self.assertIn("A same-field numeric conflict blocks all positive scene classifications", text)
        self.assertIn(
            "Located with sufficient evidence at confidence 0.75 or higher:\nNone for this frame.",
            text,
        )
        self.assertIn("Needs manual review:", text)

    def test_scope_scene_same_box_conflict_has_safe_manual_review_text(self):
        result = InspectionResult(
            (),
            (UIEvent("Small icon", "A visible mark", 0.95,
                     (0.1, 0.1, 0.2, 0.2), 0, "icon"),),
            None,
            "scope_reading",
        )
        item = SimpleNamespace(
            index=0, scene_kind="icon", source_box=(10, 10, 30, 30),
            confidence=0.95, reasons=("same-box-category-conflict",),
        )
        review = SimpleNamespace(
            located=(), needs_review=(item,), unreported_kinds=(),
            verification=SimpleNamespace(conflicts=()),
        )

        text = format_ai_result(result, scope_scene_review=review)
        self.assertIn("Needs manual review:", text)
        self.assertIn(
            "The same image region has conflicting categories and needs manual review.",
            text,
        )
        self.assertIn(
            "Located with sufficient evidence at confidence 0.75 or higher:\nNone for this frame.",
            text,
        )

        unknown_reason = SimpleNamespace(
            index=0, scene_kind="icon", source_box=(10, 10, 30, 30),
            confidence=0.95, reasons=("unrecognized-future-reason",),
        )
        unknown_review = SimpleNamespace(
            located=(), needs_review=(unknown_reason,), unreported_kinds=(),
            verification=SimpleNamespace(conflicts=()),
        )
        unknown_text = format_ai_result(result, scope_scene_review=unknown_review)
        self.assertIn("Manual review is required.", unknown_text)
        self.assertNotIn("unrecognized-future-reason", unknown_text)

    def test_scope_reading_callback_binds_scene_review_to_the_current_result(self):
        source_path = Path(scope_module.__file__)
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef)}
        poll_ai = callbacks["poll_ai"]
        scene_calls = [node for node in ast.walk(poll_ai)
                       if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name)
                       and node.func.id == "review_scope_reading_scene"]
        self.assertEqual(len(scene_calls), 1)
        scene_call = scene_calls[0]
        self.assertEqual(ast.unparse(scene_call.args[0]), "result")
        self.assertEqual(
            {keyword.arg for keyword in scene_call.keywords},
            {"source_size", "png_size", "masks"},
        )
        scope_branch = next(
            node for node in ast.walk(poll_ai)
            if isinstance(node, ast.If)
            and "request_purpose" in ast.unparse(node.test)
            and "scope_reading" in ast.unparse(node.test)
            and scene_call in ast.walk(node)
        )
        self.assertIn(scene_call, ast.walk(scope_branch))
        self.assertIn("scene_review.verification", ast.unparse(scope_branch))
        render_call = next(
            node for node in ast.walk(poll_ai)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "render_ai_result"
        )
        render_kwargs = {keyword.arg: ast.unparse(keyword.value)
                         for keyword in render_call.keywords}
        self.assertEqual(render_kwargs.get("scope_scene_review"), "scene_review")

    def test_visual_review_reports_exact_confidence_conflicts_and_sanitized_text(self):
        result = InspectionResult(
            (
                TextObservation("SCORE\u202e", "en\u202e", 0.7499,
                                (0.0, 0.0, 0.2, 0.2), "12\u202e"),
                TextObservation("SCORE", "en", 0.99,
                                (0.22, 0.0, 0.42, 0.2), 13),
                TextObservation("HEALTH", "en", 0.95,
                                (0.45, 0.0, 0.65, 0.2), 100),
            ),
            (),
            ActionSuggestion("right", "manual\u202ereview", 0.8),
            "vision",
        )
        verification = SimpleNamespace(
            observations=(
                SimpleNamespace(kind="text", index=0, source_box=(0, 0, 20, 10),
                                png_box=(0, 0, 20, 10), confidence=0.7499,
                                adoptable=False, reasons=("low-confidence", "numeric-conflict")),
                SimpleNamespace(kind="text", index=1, source_box=(22, 0, 42, 10),
                                png_box=(22, 0, 42, 10), confidence=0.99,
                                adoptable=False, reasons=("numeric-conflict",)),
                SimpleNamespace(kind="text", index=2, source_box=(45, 0, 65, 10),
                                png_box=(45, 0, 65, 10), confidence=0.95,
                                adoptable=True, reasons=()),
            ),
            conflicts=(SimpleNamespace(first_text_index=0, second_text_index=1),),
            mask_union_area_px=100,
            visible_area_px=4900,
            observation_union_area_px=600,
            unobserved_visible_area_px=4300,
            png_mask_union_area_px=100,
            png_visible_area_px=4900,
            png_observation_union_area_px=600,
            png_unobserved_visible_area_px=4300,
            evidence_threshold=0.75,
            evidence_sufficient=False,
        )
        summary = SimpleNamespace(
            baseline_available=True,
            changed_ratio=1 / 4900,
            mean_intensity=0.1,
            changed_pixels=1,
            visible_pixels=4900,
            regions=(SimpleNamespace(x0=80, y0=0, x1=100, y1=50),),
        )

        text = format_ai_result(
            result, "2026-12-14T12:00:00+08:00",
            visual_verification=verification,
            source_size=(100, 50), png_size=(100, 50),
            frame_change_summary=summary,
            authorized_source_rect=(100, 200, 200, 250),
        )

        self.assertIn("Captured source-frame time: 2026-12-14T12:00:00+08:00", text)
        self.assertIn("Authorized source pixels: (100, 200, 200, 250)", text)
        self.assertIn("App evidence threshold: 0.75 inclusive", text)
        self.assertIn("model-reported confidence 0.7499", text)
        self.assertNotIn("model-reported confidence 0.75]", text)
        self.assertIn("A same-field numeric conflict blocks acceptance of the entire response", text)
        self.assertNotIn("lacks sufficient, unmasked text or event evidence", text)
        self.assertNotIn("No unconflicted visible text or event observation met", text)
        self.assertIn("manual confirmation is pending", text)
        self.assertIn("value 12", text)
        self.assertIn("manualreview", text)
        self.assertNotIn("\u202e", text)
        self.assertIn("<0.1% of visible pixels changed (1 of 4,900)", text)
        self.assertNotIn("0.0%", text)

        near_full = SimpleNamespace(
            baseline_available=True,
            changed_ratio=4899 / 4900,
            mean_intensity=0.99,
            changed_pixels=4899,
            visible_pixels=4900,
            regions=summary.regions,
        )
        near_full_text = format_ai_result(
            result, visual_verification=verification,
            source_size=(100, 50), png_size=(100, 50),
            frame_change_summary=near_full,
        )
        self.assertIn("99.98% of visible pixels changed (4,899 of 4,900)", near_full_text)
        self.assertNotIn("100.0%", near_full_text)

    def test_visual_action_acceptance_requires_unconflicted_evidence(self):
        vision = InspectionResult((), (), ActionSuggestion("left", "review", 0.9), "vision")
        text_only = InspectionResult((), (), ActionSuggestion("left", "review", 0.9), "text")
        scope_reading = InspectionResult(
            (), (), ActionSuggestion("left", "review", 0.9), "scope_reading",
        )
        self.assertFalse(visual_action_review_is_allowed(vision, None))
        self.assertFalse(visual_action_review_is_allowed(
            vision, SimpleNamespace(evidence_sufficient=False),
        ))
        self.assertFalse(visual_action_review_is_allowed(
            vision, SimpleNamespace(evidence_sufficient=True),
        ))
        def event(name, box, order):
            x0, y0, x1, y1 = box
            return UIEvent(name, "Visible marker", .9,
                           (x0 / 480, y0 / 300, (x1 - x0) / 480, (y1 - y0) / 300), order)
        signal, paddle = (120, 90, 138, 108), (200, 260, 264, 270)
        events = (event("signal", (118, 88, 140, 110), 0),
                  event("paddle", (198, 258, 266, 272), 1))
        evidence = verify_signal_review_evidence(
            (), events, signal_box=signal, paddle_box=paddle,
            source_size=(480, 300), png_size=(480, 300),
        )
        self.assertTrue(visual_action_review_is_allowed(vision, evidence.verification, evidence))
        self.assertFalse(visual_action_review_is_allowed(vision, evidence.verification, True))
        self.assertFalse(visual_action_review_is_allowed(vision, None, evidence))
        self.assertTrue(visual_action_review_is_allowed(text_only, None))
        self.assertFalse(visual_action_review_is_allowed(scope_reading, None))

        frame, config, target, source = object(), object(), object(), object()
        context = scope_module.signal_review_context(
            frame, 2, 1000, 3, config, target, source, (0, 0, 480, 300), (), "monitor",
        )
        binding = (7, vision, evidence.verification, evidence, context)
        current = scope_module.current_signal_review_evidence
        self.assertIs(current(binding, 7, vision, evidence.verification, context), evidence)
        self.assertIsNone(current(binding, 8, vision, evidence.verification, context))
        self.assertIsNone(current(binding, 7, replace(vision), evidence.verification, context))
        for changed in (
                scope_module.signal_review_context(object(), 2, 1000, 3, config, target, source, (0, 0, 480, 300), (), "monitor"),
                scope_module.signal_review_context(frame, 3, 1000, 3, config, target, source, (0, 0, 480, 300), (), "monitor"),
                scope_module.signal_review_context(frame, 2, 1001, 3, config, target, source, (0, 0, 480, 300), (), "monitor"),
                scope_module.signal_review_context(frame, 2, 1000, 4, config, target, source, (0, 0, 480, 300), (), "monitor"),
                scope_module.signal_review_context(frame, 2, 1000, 3, object(), target, source, (0, 0, 480, 300), (), "monitor"),
                scope_module.signal_review_context(frame, 2, 1000, 3, config, target, source, (0, 0, 480, 300), ((0, 0, 1, 1),), "monitor"),
                scope_module.signal_review_context(frame, 2, 1000, 3, config, target, source, (0, 0, 480, 300), (), "ai_assist")):
            self.assertIsNone(current(binding, 7, vision, evidence.verification, changed))

    def test_visual_response_secret_check_covers_display_sanitization(self):
        secret = "synthetic-B12-secret-marker"
        result = InspectionResult(
            (TextObservation(
                f"value {secret[:12]}\u202e{secret[12:]}", "en", 0.99,
                (0.1, 0.1, 0.4, 0.3), None,
            ),),
            (),
            ActionSuggestion("right", f"review {secret}", 0.9),
            "vision",
        )
        normal = InspectionResult(
            (TextObservation("score", "en", 0.99, (0.1, 0.1, 0.4, 0.3), 12),),
            (), None, "scope_reading",
        )
        self.assertTrue(visual_response_contains_configured_secret(result, (secret,)))
        self.assertFalse(visual_response_contains_configured_secret(normal, (secret,)))
        self.assertFalse(visual_response_contains_configured_secret(result, ()))

    def test_visible_vision_pixel_count_uses_mask_union_and_rejects_full_coverage(self):
        self.assertEqual(
            visible_vision_pixel_count((10, 10), ((0, 0, 5, 10), (0, 0, 5, 10))),
            50,
        )
        self.assertEqual(
            visible_vision_pixel_count((10, 10), ((0, 0, 5, 10), (6, 0, 10, 10))),
            10,
        )
        with self.assertRaises(ValueError):
            visible_vision_pixel_count((10, 10), ((0, 0, 5, 10), (5, 0, 10, 10)))
        with self.assertRaises(ValueError):
            visible_vision_pixel_count((10, 10), ((0, 0, 10, 10),))
        with self.assertRaises(ValueError):
            visible_vision_pixel_count((True, 10), ())

    def test_visual_result_validation_masked_preparation_and_accept_gate_are_wired(self):
        source = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        inspect = nested["inspect_with_ai"]
        poll = nested["poll_ai"]
        review = nested["review_ai"]

        prepare_calls = [node for node in ast.walk(inspect)
                         if isinstance(node, ast.Call)
                         and isinstance(node.func, ast.Name)
                         and node.func.id == "prepare_masked_png"]
        self.assertEqual(len(prepare_calls), 2)
        for call in prepare_calls:
            mask_argument = next(keyword.value for keyword in call.keywords
                                  if keyword.arg == "masks")
            self.assertEqual(ast.unparse(mask_argument), "request_masks")
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "visible_vision_pixel_count"
            for node in ast.walk(inspect)
        ))
        self.assertIn("request_png_size != ANALYSIS_SIZE", ast.unparse(inspect))
        self.assertIn("tuple(frame.size) != ANALYSIS_SIZE", ast.unparse(inspect))

        verify_line = min(node.lineno for node in ast.walk(poll)
                          if isinstance(node, ast.Call)
                          and isinstance(node.func, ast.Name)
                          and node.func.id == "verify_scope_reading")
        publish_line = min(node.lineno for node in ast.walk(poll)
                           if isinstance(node, ast.Assign)
                           and any(any(isinstance(child, ast.Name)
                                       and child.id == "ai_inspection"
                                       for child in ast.walk(target))
                                   for target in node.targets)
                           and any(isinstance(child, ast.Name)
                                   and child.id == "result"
                                   for child in ast.walk(node.value)))
        self.assertLess(verify_line, publish_line)

        review_text = ast.unparse(review)
        self.assertIn("visual_action_review_is_allowed", review_text)
        self.assertIn("ai_visual_verification is review_visual_verification", review_text)
        self.assertIn("visual_response_contains_configured_secret", ast.unparse(poll))
        self.assertIn("_safe_visual_display_text(reason)", review_text)
        self.assertLess(
            min(node.lineno for node in ast.walk(review)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "visual_action_review_is_allowed"),
            min(node.lineno for node in ast.walk(review)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "askstring"),
        )

    def test_read_only_text_widget_replaces_and_retains_long_content(self):
        class FakeText:
            def __init__(self):
                self.value = "old result"
                self.state = "disabled"

            def configure(self, **options):
                self.state = options["state"]

            def delete(self, start, end):
                self.value = ""

            def insert(self, index, value):
                self.value = value

        widget = FakeText()
        content = "Visible numeric scope result\n" * 100
        replace_text_contents(widget, content)
        self.assertEqual(widget.value, content)
        self.assertEqual(widget.state, "disabled")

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
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        review = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "review_ai")
        ask_call = next(node for node in ast.walk(review)
                        if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "askstring")
        request_guard = next(node for node in ast.walk(review)
                             if isinstance(node, ast.If)
                             and isinstance(node.test, ast.UnaryOp)
                             and isinstance(node.test.operand, ast.Call)
                             and isinstance(node.test.operand.func, ast.Name)
                             and node.test.operand.func.id == "request_and_learning_state_are_current"
                             and node.lineno > ask_call.lineno)
        self.assertTrue(any(isinstance(child, ast.Return) for child in request_guard.body))
        current_guard = next(node for node in ast.walk(review)
                             if isinstance(node, ast.FunctionDef)
                             and node.name == "request_and_learning_state_are_current")
        self.assertIn("review_scope_is_current", ast.unparse(current_guard))
        scope_guard = next(node for node in ast.walk(review)
                           if isinstance(node, ast.FunctionDef)
                           and node.name == "review_scope_is_current")
        self.assertIn("review_context_is_current", ast.unparse(scope_guard))
        self.assertIn("ai_result_scope_is_current", ast.unparse(scope_guard))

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

    def test_monitor_log_preview_uses_frozen_bytes_and_reports_exact_digest(self):
        review = ReviewRecord(
            "left", True, "accepted", 0.9, "align", "local", "ollama_local",
            "synthetic-model", False,
        )
        live_events = ["preview started"]
        frozen_events = tuple(live_events)
        frozen_reviews = (review,)
        payload = prepare_monitor_log_bytes(frozen_events, frozen_reviews)
        digest = hashlib.sha256(payload).hexdigest()
        self.assertEqual(len(payload), len(prepare_monitor_log_bytes(frozen_events, frozen_reviews)))
        self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
        self.assertEqual(len(json.loads(payload.decode("utf-8"))["events"]), 1)
        self.assertEqual(len(json.loads(payload.decode("utf-8"))["ai_reviews"]), 1)

        live_events.append("changed during preview")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitor.json"
            verified_storage.write_verified_exclusive(path, payload)
            self.assertEqual(path.read_bytes(), payload)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
        self.assertEqual(json.loads(payload.decode("utf-8"))["events"], ["preview started"])

        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        exporter = nested["export_selected"]
        exporter_source = ast.unparse(exporter)
        self.assertIn("prepare_monitor_log_bytes", exporter_source)
        self.assertIn("hashlib.sha256(log_bytes).hexdigest()", exporter_source)
        self.assertIn("write_verified_exclusive(log_path, log_bytes)", exporter_source)
        self.assertNotIn("save_monitor_log(", exporter_source)
        self.assertIn("The learning ZIP was saved and byte-verified. The JSON log was not added", exporter_source)
        self.assertIn("current_configured_secrets()", exporter_source)

    def test_monitor_log_rejects_unbounded_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "entries"):
                save_monitor_log(Path(directory) / "invalid.json", ["x"] * 201, ())

    def test_monitor_log_verified_write_failure_leaves_no_partial_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monitor.json"
            factory = verified_storage.tempfile.NamedTemporaryFile

            class FalseFullWriter:
                def __init__(self, wrapped):
                    self._wrapped = wrapped
                    self.name = wrapped.name

                def __getattr__(self, name):
                    return getattr(self._wrapped, name)

                def write(self, data):
                    self._wrapped.write(data[:max(1, len(data) // 2)])
                    return len(data)

            with patch.object(
                    verified_storage.tempfile, "NamedTemporaryFile",
                    side_effect=lambda *args, **kwargs: FalseFullWriter(
                        factory(*args, **kwargs),
                    )):
                with self.assertRaises(OSError):
                    save_monitor_log(path, ["preview started"], ())
            self.assertFalse(path.exists())
            self.assertEqual(tuple(Path(directory).iterdir()), ())

    def test_monitor_log_rejects_current_configured_secret_before_write(self):
        marker = "fake_key_7x"
        review_cases = (
            ReviewRecord("left", True, f"Reason {marker}", 0.9, "safe", "cloud",
                         "openai", "offline-model", True),
            ReviewRecord("left", True, "safe", 0.9, f"Advice {marker}", "cloud",
                         "openai", "offline-model", True),
            ReviewRecord("left", True, "safe", 0.9, "safe", "cloud",
                         "openai", f"model-{marker}", True),
        )
        with tempfile.TemporaryDirectory() as directory:
            for index, review in enumerate(review_cases):
                path = Path(directory) / f"review-{index}.json"
                with self.subTest(index=index), self.assertRaisesRegex(ValueError, "sensitive data"):
                    save_monitor_log(path, [], (review,), configured_secrets=(marker,))
                self.assertFalse(path.exists())
            path = Path(directory) / "event.json"
            with self.assertRaisesRegex(ValueError, "sensitive data"):
                save_monitor_log(
                    path, [f"provider returned {marker}"], (),
                    configured_secrets=(marker,),
                )
            self.assertFalse(path.exists())

    def test_error_text_is_redacted_before_ui_or_log_use(self):
        marker = "fake_key_with_space"
        message = scope_module._safe_configured_text(
            f"Provider error: {marker}", (marker,),
        )
        self.assertNotIn(marker, message)
        self.assertIn("[REDACTED]", message)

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

    def test_app_preferences_replace_uses_verified_stage_and_preserves_original_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app-preferences.json"
            self.assertTrue(save_app_preferences(path, "quick_links", False))
            original = path.read_bytes()
            real_factory = verified_storage.tempfile.NamedTemporaryFile

            class FalseFullWriter:
                def __init__(self, wrapped):
                    self._wrapped = wrapped
                    self.name = wrapped.name

                def __getattr__(self, name):
                    return getattr(self._wrapped, name)

                def write(self, data):
                    self._wrapped.write(data[:max(1, len(data) // 2)])
                    return len(data)

            with patch.object(
                    verified_storage.tempfile, "NamedTemporaryFile",
                    side_effect=lambda *args, **kwargs: FalseFullWriter(
                        real_factory(*args, **kwargs),
                    )):
                with self.assertRaises(OSError):
                    save_app_preferences(path, "recent_projects", True)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(tuple(item.name for item in Path(directory).iterdir()),
                             (path.name,))

            with patch.object(scope_module.os, "replace", side_effect=OSError("synthetic replace failure")):
                with self.assertRaises(OSError):
                    save_app_preferences(path, "recent_projects", True)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(tuple(item.name for item in Path(directory).iterdir()),
                             (path.name,))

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
        # OpenAI-Codex_SourceCode02: Path follows the host's native path rules.
        if sys.platform == "win32":
            profile = r"C:\Users\Example\AppData\Local"
        elif sys.platform == "linux":
            profile = "/home/example/.config"
            self.assertIsNone(app_preferences_path(r"C:\Users\Example\AppData\Local"))
        else:
            self.fail("Unsupported desktop platform")
        self.assertEqual(
            app_preferences_path(profile),
            Path(profile) / "ShadowPlayer" / "app-preferences.json",
        )
        with patch.dict("os.environ", {"LOCALAPPDATA": ""}):
            self.assertIsNone(app_preferences_path(None))
        self.assertIsNone(app_preferences_path(r"\\server\share\profile"))
        self.assertIsNone(app_preferences_path("relative/profile"))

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

    def test_home_signal_catch_opens_teach_without_starting_a_round(self):
        source = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        buttons = [
            node for node in ast.walk(module)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Button"
            and any(keyword.arg == "text" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value == "Try Signal Catch" for keyword in node.keywords)
        ]
        self.assertEqual(len(buttons), 1)
        command = next(keyword.value for keyword in buttons[0].keywords if keyword.arg == "command")
        follow_guide = Mock()
        callback = eval(compile(ast.Expression(command), str(source), "eval"), {"follow_training_guide": follow_guide})
        follow_guide.assert_not_called()
        callback()
        follow_guide.assert_called_once_with("home", "teach")
        calls = [node for node in ast.walk(module) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "create_embedded_play"]
        self.assertEqual(len(calls), 2)
        activity_options = [
            ast.unparse(node) for node in ast.walk(module) if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Name) and node.value.id == "on_embedded_activity_changed"
        ]
        self.assertCountEqual(activity_options, [
            "teach_options['on_activity_changed'] = on_embedded_activity_changed",
            "imitate_options['on_activity_changed'] = on_embedded_activity_changed",
        ])
        expected = {
            "teach_options": ("teach_scroll_content", "Teach", "teach"),
            "imitate_options": ("imitate_game_host", "Imitation", "imitate"),
        }
        for name, (host, mode, page) in expected.items():
            options = next(
                node.value for node in ast.walk(module)
                if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == name
                        for target in node.targets)
            )
            self.assertIsInstance(options, ast.Dict)
            values = {key.value: value for key, value in zip(options.keys, options.values)
                      if isinstance(key, ast.Constant)}
            self.assertIsInstance(values["embedded_mode"], ast.Constant)
            self.assertEqual(values["embedded_mode"].value, mode)
            route_name = "follow_training_guide" if page == "teach" else "navigate_from_training_guide"
            self.assertEqual(ast.unparse(values["navigate_to_page"]), f"lambda page: {route_name}({page!r}, page)")
            matching = [
                call for call in calls
                if call.args and isinstance(call.args[0], ast.Name) and call.args[0].id == host
                and any(keyword.arg is None and isinstance(keyword.value, ast.Name)
                        and keyword.value.id == name for keyword in call.keywords)
            ]
            self.assertEqual(len(matching), 1)
        self.assertIn("imitate_options['navigate_to_page'] = lambda page: follow_training_guide('imitate', page)",
                      ast.unparse(module))
        for call in calls:
            options = {keyword.arg: keyword.value for keyword in call.keywords}
            self.assertNotIn("navigate_to_page", options)
            self.assertIn(ast.unparse(options[None]), expected)

    def test_window_icon_reuses_bundled_brand_photo_only_when_ico_fails(self):
        # OpenAI-Codex_SourceCode03
        from contextlib import nullcontext

        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        assignments = {
            target.id: index for index, node in enumerate(main.body) if isinstance(node, ast.Assign)
            for target in node.targets if isinstance(target, ast.Name)
        }
        icon_setup = main.body[assignments["icon_dir"]:assignments["saved_preferences"]]
        code = compile(ast.Module(body=icon_setup, type_ignores=[]), str(path), "exec")

        class TclError(Exception):
            pass

        for ico_ok, png_ok, native_photo_ok in (
            (True, True, True), (False, True, True),
            (False, False, True), (False, True, False),
        ):
            with self.subTest(ico=ico_ok, png=png_ok, native_photo=native_photo_ok):
                root = SimpleNamespace(iconbitmap=Mock(), iconphoto=Mock())
                if not ico_ok:
                    root.iconbitmap.side_effect = TclError
                if not native_photo_ok:
                    root.iconphoto.side_effect = TclError
                photo = object()
                source = Mock()
                open_image = Mock(return_value=nullcontext(source))
                if not png_ok:
                    open_image.side_effect = OSError
                convert_to_tk = Mock(return_value=photo)
                env = dict(
                    Path=Path, __file__=str(path), root=root, tk=SimpleNamespace(TclError=TclError),
                    Image=SimpleNamespace(open=open_image, Resampling=SimpleNamespace(LANCZOS=object())),
                    ImageTk=SimpleNamespace(PhotoImage=convert_to_tk),
                )
                exec(code, env)

                assets = path.resolve().parents[1] / "assets"
                root.iconbitmap.assert_called_once_with(str(assets / "shadowplayer-app-icon.ico"))
                open_image.assert_called_once_with(assets / "shadowplayer-app-icon.png")
                if png_ok:
                    convert_to_tk.assert_called_once_with(source.convert.return_value, master=root)
                    self.assertIs(env["home_icon_photo"], photo)
                else:
                    convert_to_tk.assert_not_called()
                    self.assertIsNone(env["home_icon_photo"])
                if not ico_ok and png_ok:
                    root.iconphoto.assert_called_once_with(False, photo)
                else:
                    root.iconphoto.assert_not_called()
                self.assertIs(
                    getattr(root, "_shadowplayer_window_icon", None),
                    photo if not ico_ok and png_ok and native_photo_ok else None,
                )

    def test_learning_workspace_receives_live_temporal_and_platform_dependencies(self):
        # OpenAI-Codex_SourceCode03
        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        bindings = [
            (index, node) for index, node in enumerate(main.body)
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "LearningWorkspacePanel"
        ]
        self.assertEqual(len(bindings), 1)
        panel_index, binding = bindings[0]
        initialized = {
            target.id for node in main.body[:panel_index] if isinstance(node, ast.Assign)
            for target in node.targets if isinstance(target, ast.Name)
        }
        self.assertTrue({"linux_api", "temporal_runtime_policy"}.issubset(initialized))
        construct_workspace = compile(ast.Module(body=[binding], type_ignores=[]), str(source), "exec")

        for linux_api in (None, object()):
            with self.subTest(has_linux_api=linux_api is not None):
                panel = Mock()
                strategy = Mock()
                strategy.get.return_value = "Temporal"
                metadata = object()
                namespace = {
                    "LearningWorkspacePanel": panel,
                    "learning_content": object(),
                    "tk": object(),
                    "ttk": object(),
                    "messagebox": object(),
                    "filedialog": object(),
                    "simpledialog": object(),
                    "linux_api": linux_api,
                    "imitation_strategy": strategy,
                    "temporal_policy": metadata,
                    "temporal_runtime_policy": None,
                }
                exec(construct_workspace, namespace)
                panel.assert_called_once()
                options = panel.call_args.kwargs
                self.assertIs(options["linux_api"], linux_api)
                self.assertIs(options["get_temporal_model"](), metadata)
                runtime_policy = options["get_temporal_runtime_policy"]
                self.assertIsNone(runtime_policy())
                for current in (object(), object(), None):
                    namespace["temporal_runtime_policy"] = current
                    self.assertIs(runtime_policy(), current)
                    self.assertEqual(options["get_active_strategy"](), "Temporal")
                strategy.set.assert_not_called()

    def test_embedded_learning_data_links_reach_the_review_workspace(self):
        # OpenAI-Codex_SourceCode01: the destination is the existing examples panel, not an export command.
        from shadowplayer_worker.practice.visual_play import embedded_learning_links

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        routes = [node for node in main.body if isinstance(node, ast.FunctionDef)
                  and node.name in ("open_learning_workspace_from", "navigate_from_training_guide",
                                    "follow_training_guide")]
        review_panel = next(node.value for node in main.body if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == "review_panel"
                                    for target in node.targets))
        self.assertEqual(review_panel.args[0].id, "learning_content")
        self.assertEqual(next(arg.value.value for arg in review_panel.keywords if arg.arg == "text"),
                         "Review local examples")

        for mode, page in (("Teach", "teach"), ("Imitation", "imitate")):
            with self.subTest(page=page):
                workspace = "learning-workspace"
                tabs = Mock()
                tabs.select.return_value = "visual-teaching-projects"
                root = Mock()
                root.winfo_viewable.return_value = False
                app = dict(active_page=page, learning_tabs=tabs, learning_content=workspace,
                           root=root, frame_search_page_revision=0, frame_search_shutdown=False,
                           game_policy_changed=Mock(), game_quality_changed=Mock(), game_demonstration_changed=Mock(),
                           source_policy_round_stopped=Mock())
                app["show_page"] = Mock(side_effect=lambda destination: app.update(active_page=destination))
                option_name = f"{page}_options"
                option_nodes = [
                    node for node in main.body if isinstance(node, ast.Assign)
                    and any(
                        isinstance(target, ast.Name) and target.id == option_name
                        or (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                            and target.value.id == option_name
                            and isinstance(target.slice, ast.Constant) and target.slice.value == "navigate_to_page")
                        for target in node.targets
                    )
                ]
                exec(compile(ast.Module(body=routes + option_nodes, type_ignores=[]), str(source), "exec"), app)
                destination = dict(embedded_learning_links(mode))["Open Learning data"]
                app[option_name]["navigate_to_page"](destination)
                app["show_page"].assert_called_once_with("learning_data")
                self.assertEqual([entry.args for entry in tabs.select.call_args_list], [(), (workspace,)])

    def test_home_review_zip_button_selects_workspace_only_after_navigation(self):
        # OpenAI-Codex_SourceCode03: exercise the production Home commands and guarded route.
        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        route_callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef)
                           and node.name in ("open_learning_workspace_from", "navigate_from_training_guide",
                                             "follow_training_guide")]
        steps = next(node for node in main.body if isinstance(node, ast.For)
                     and isinstance(node.iter, ast.Tuple)
                     and any(ast.unparse(item.elts[0]) == "'3. Review & Export ZIP'"
                             for item in node.iter.elts if isinstance(item, ast.Tuple)))
        # OpenAI-Codex_SourceCode05: include the separately constructed Teach link in the real bindings.
        teach_link = next(node for node in main.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "home_teach_link"
                                  for target in node.targets))
        workspace = "workspace-frame"
        tabs = Mock()
        current_tab = ["visual-teaching-projects"]

        def select(*args):
            if args:
                current_tab[0] = args[0]
            return current_tab[0]

        tabs.select.side_effect = select
        navigate = Mock()
        localize = Mock()
        button = Mock(side_effect=lambda _parent, *, command: SimpleNamespace(invoke=command, pack=Mock()))
        env = dict(
            active_page="home", show_page=navigate, learning_tabs=tabs, learning_content=workspace,
            home_learning_card=object(), ttk=SimpleNamespace(Button=button),
            desktop_shell=SimpleNamespace(localize=localize),
            language=SimpleNamespace(current=lambda: "en-US"), frame_search_page_revision=0,
            frame_search_shutdown=False, root=Mock(),
        )
        env["root"].winfo_viewable.return_value = False
        bindings = ast.Module(body=[*route_callbacks, teach_link, steps], type_ignores=[])
        exec(compile(bindings, str(source), "exec"), env)
        navigate.assert_not_called()
        self.assertEqual(
            [entry.args[1] for entry in localize.call_args_list],
            ["1. Teach", "2. Imitate", "3. Review & Export ZIP"],
        )
        commands = {entry.args[1]: entry.args[0].invoke for entry in localize.call_args_list}
        teach, imitate = commands["1. Teach"], commands["2. Imitate"]
        review = commands["3. Review & Export ZIP"]
        teach()
        imitate()
        self.assertEqual([entry.args for entry in navigate.call_args_list], [("teach",), ("imitate",)])
        tabs.select.assert_not_called()

        navigate.reset_mock()
        review()
        navigate.assert_called_once_with("learning_data")
        tabs.select.assert_not_called()
        self.assertEqual(current_tab[0], "visual-teaching-projects")

        def accept_navigation(page):
            tabs.select.assert_not_called()
            env["active_page"] = page

        navigate.reset_mock(side_effect=True)
        navigate.side_effect = accept_navigation
        review()
        navigate.assert_called_once_with("learning_data")
        self.assertEqual([entry.args for entry in tabs.select.call_args_list], [(), (workspace,)])
        self.assertEqual(current_tab[0], workspace)

        navigate.reset_mock()
        tabs.select.reset_mock()
        review()
        navigate.assert_not_called()
        tabs.select.assert_not_called()

    # OpenAI-Codex_SourceCode01: exercise the navigation handoff with Tk stand-ins.
    def test_training_guide_reveals_only_a_current_enabled_control(self):
        import tkinter as tk
        from shadowplayer_worker.app.training_ui import training_text

        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"training_guide_focus_target", "follow_training_guide", "unavailable_temporal_guidance",
                 "initial_teach_content_control"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        compiled = compile(ast.Module(body=callbacks, type_ignores=[]), str(path), "exec")
        for count, ready, case, expected in (
            (0, False, "empty", "start"), (1, False, "short", "supplement"),
            (11, False, "collapsed", "supplement"), (12, False, "one action", "supplement"),
            (12, True, "ready", None), (0, False, "pending", "review"),
            (12, True, "temporal", "load"), (12, True, "restored", None),
            (12, True, "home export", "export"), (12, True, "home log only", None),
            (0, False, "home visual ZIP", "export"), (0, False, "home visual selection changed", None),
            (0, False, "home visual rows changed", None),
            (12, True, "home expired export", None), (12, True, "home options changed", None),
            (11, False, "cancel", None), (11, False, "no focus", None),
            (11, False, "changed focus", None), (11, False, "changed generation", None),
            (11, False, "changed pending", None), (11, False, "disabled", None),
            (11, False, "reveal moves focus", None), (12, True, "wrong tab", None),
            (11, False, "new grab", None), (0, False, "empty English", "start"),
            (0, False, "late map", "start"), (0, False, "mapped ancestor", "start"),
            (0, False, "fold while waiting", "start"), (0, False, "focus left and returned", None),
            (0, False, "root lost focus", None), (0, False, "expired", None),
            (0, False, "escape while waiting", None),
            (0, False, "destroyed while waiting", None), (0, False, "closing", None),
            (0, False, "dialog opened", None), (0, False, "strategy reverted", None),
            (0, False, "changed model", None), (0, False, "changed round", None),
            (0, False, "initial extra window", None),
            (0, False, "virtual nav ancestor", "start"), (0, False, "virtual toggle ancestor", "start"),
            (0, False, "ordinary nav ancestor", None), (0, False, "virtual wrong ancestor", None),
            (0, False, "virtual ancestor after focus change", None),
            (0, False, "virtual ancestor with grab", None),
            *((PlayStyle.CAPACITY, False, f"capacity {origin} {code}", "examples")
              for origin in ("home", "teach", "imitate")
              for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")),
            (PlayStyle.CAPACITY, False, "capacity home visual", "export"),
            (PlayStyle.CAPACITY, True, "capacity home ready", "export"),
            (PlayStyle.CAPACITY, False, "capacity imitate temporal ready", None),
            (PlayStyle.CAPACITY, False, "capacity teach expired", None),
            (PlayStyle.CAPACITY, False, "capacity teach new grab", None),
            (PlayStyle.CAPACITY, False, "capacity teach focus elsewhere", None),
            (PlayStyle.CAPACITY, False, "capacity teach rows replaced", None),
            (PlayStyle.CAPACITY, False, "capacity teach pending arrives", None),
            (PlayStyle.CAPACITY, False, "capacity teach pending", None),
            (PlayStyle.CAPACITY, False, "capacity teach switched away and back", None),
            (PlayStyle.CAPACITY, False, "capacity teach clipped", None),
        ):
            with self.subTest(case=case):
                # Keep the Tcl path stable when assigned to a child's master. OpenAI-Codex_SourceCode03
                root, tabs, reveal, viewport = Mock(name="root"), Mock(), Mock(), Mock()
                root.grab_current.return_value = None
                root.winfo_viewable.return_value = 1
                root.tk.splitlist.return_value = (
                    (str(root), ".owned_dialog") if case == "initial extra window" else (str(root),)
                )
                tabs.select.return_value = "workspace"
                idle, timers, registered = {}, {}, {}
                bound_paths = {str(root): root}
                root.nametowidget.side_effect = bound_paths.__getitem__
                bindings = {
                    (root, "<Map>"): {"existing-map": Mock()},
                    (root, "<FocusIn>"): {"existing-focus": Mock()},
                    (root, "<Escape>"): {"existing-escape": Mock()},
                }

                def register(callback):
                    token = "guide-<FocusIn>"
                    registered[token] = callback
                    return token

                root.register.side_effect = register

                def attach(widget):
                    def bind(event, callback, *, add=None):
                        token = "guide-" + event
                        if isinstance(callback, str):
                            self.assertIs(widget, root)
                            self.assertEqual(event, "<FocusIn>")
                            self.assertEqual(callback, f'+if {{"[{token} %W %d]" == "break"}} break\n')
                            focus_callback = registered[token]

                            def forward_focus(received):
                                focus_callback(str(received.widget), received.detail)

                            bindings.setdefault((widget, event), {})[token] = forward_focus
                            return None
                        self.assertEqual(add, "+")
                        bindings.setdefault((widget, event), {})[token] = callback
                        return token

                    def unbind(event, token):
                        self.assertEqual(token, "guide-" + event)
                        bindings[widget, event].pop(token)
                        if event == "<FocusIn>":
                            registered.pop(token)

                    widget.bind.side_effect = bind
                    widget.unbind.side_effect = unbind

                def emit(event, widget, *, owner=root, detail="NotifyNonlinear"):
                    bound_paths[str(widget)] = widget
                    for callback in tuple(bindings.get((owner, event), {}).values()):
                        callback(SimpleNamespace(widget=widget, detail=detail))

                def after_idle(callback):
                    self.assertNotIn("idle", idle)
                    idle["idle"] = callback
                    return "idle"

                def after(_delay, callback):
                    self.assertNotIn("expiry", timers)
                    timers["expiry"] = callback
                    return "expiry"

                def after_cancel(token):
                    idle.pop(token, None)
                    timers.pop(token, None)

                attach(root)
                root.after_idle.side_effect = after_idle
                root.after.side_effect = after
                root.after_cancel.side_effect = after_cancel

                def widget(kind="TButton"):
                    return Mock(master=root, winfo_class=Mock(return_value=kind),
                                winfo_toplevel=Mock(return_value=root), winfo_exists=Mock(return_value=1),
                                winfo_viewable=Mock(return_value=1), winfo_children=Mock(return_value=()),
                                instate=Mock(return_value=True))

                buttons = {name: widget("Button" if name == "start" else "TButton")
                           for name in ("start", "supplement", "review", "load", "export")}
                buttons["examples"] = widget("Treeview")
                buttons["examples"].get_children.return_value = ("example-1",)
                capacity_route = case.startswith("capacity ")
                capacity_locale = case.split()[-1] if capacity_route else ""
                review_reveal = Mock(return_value=case != "capacity teach clipped")
                learning_page_frame = object()
                locale = (
                    capacity_locale if capacity_locale in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
                    else "en-US" if case in ("empty English", "late map") else "zh-HK"
                )
                buttons["start"].cget.side_effect = {
                    "text": training_text("Start Teach", locale), "state": "normal",
                }.__getitem__
                nav, toggle, view = widget(), widget(), widget("Frame")
                nav_parent, toggle_parent = widget("Frame"), widget("Frame")
                nav.master, toggle.master = nav_parent, toggle_parent
                collapsed = case in ("collapsed", "virtual toggle ancestor")
                for watched_button in buttons.values():
                    watched_button.focus_set.side_effect = (
                        lambda button=watched_button: setattr(root.focus_displayof, "return_value", button)
                    )
                attach(nav)
                attach(toggle)
                buttons["start"].master = view
                view.winfo_children.return_value = (buttons["start"],)
                wait_for_map = case in (
                    "late map", "mapped ancestor", "fold while waiting", "focus left and returned",
                    "root lost focus", "expired", "destroyed while waiting", "escape while waiting",
                    "virtual nav ancestor", "virtual toggle ancestor", "ordinary nav ancestor",
                    "virtual wrong ancestor", "virtual ancestor after focus change", "virtual ancestor with grab",
                )
                if wait_for_map:
                    buttons["start"].winfo_viewable.return_value = 0
                root.focus_displayof.return_value = None if case == "no focus" else widget()
                home_export = case.startswith("home ") or case.startswith("capacity home ")
                source_page = case.split()[1] if capacity_route else "home" if home_export else "imitate"
                temporal = home_export or case in ("temporal", "restored", "wrong tab",
                                                   "capacity imitate temporal ready")
                page = "learning_data" if temporal or capacity_route else "teach"
                strategy = Mock(get=Mock(return_value="Temporal" if temporal else "PlayStyle"))
                model = SimpleNamespace(sample_count=count, ready=ready)
                env = dict(
                    root=root, tk=tk, frame_search_shutdown=False, frame_search_page_revision=4,
                    active_page=source_page, model=model, PlayStyle=PlayStyle, imitation_strategy=strategy,
                    close_confirmation_active=[False], numeric_selection_epoch=[0],
                    _schedule_training_guide_focus=scope_module._schedule_training_guide_focus,
                    temporal_runtime_policy=object() if case in ("restored", "capacity imitate temporal ready")
                    else None,
                    desktop_shell=SimpleNamespace(nav_buttons={page: nav}, _nav_toggle=toggle,
                                                  _nav_visible=not collapsed, _scroll_pages={page: viewport},
                                                  page_frames={"learning_data": learning_page_frame},
                                                  _reveal_content_target=review_reveal),
                    learning_tabs=tabs, learning_content="workspace", learning_load_button=buttons["load"],
                    learning_export_button=buttons["export"], review_tree=buttons["examples"],
                    home_export_guide_revision=[None], export_review_epoch=[0],
                    temporal_policy=object(), review_examples=(),
                    visual_export_tree=Mock(selection=Mock(return_value=("visual project",)))
                    if case.startswith("home visual") else None,
                    visual_projects={"visual project": SimpleNamespace(examples=self._visual_checkpoint_rows("Marker"))},
                    refresh_home_export_guide=Mock(),
                    home_export_guide_problem=Mock(return_value=(
                        "Select PlayStyle" if case == "home log only" else
                        scope_module._UNTRAINED_PLAYSTYLE_CAPACITY_GUIDANCE
                        if case.startswith("capacity home ") and case not in ("capacity home visual", "capacity home ready")
                        else ""
                    )),
                    _untrained_playstyle_at_capacity=scope_module._untrained_playstyle_at_capacity,
                    _UNTRAINED_PLAYSTYLE_CAPACITY_GUIDANCE=scope_module._UNTRAINED_PLAYSTYLE_CAPACITY_GUIDANCE,
                    comparison_busy=False, export_operation_active=[False], learning_zip_load_active=[False],
                    teach_round_active=False, teach_round_busy=False, teach_round_revision=1, teach_round_serial=1,
                    pending_teach_outcome=object() if case in ("pending", "capacity teach pending") else None,
                    teach_controller=SimpleNamespace(widget=view, start_supplement=Mock()),
                    teach_supplement_start_button=buttons["supplement"], teach_supplement_review_button=buttons["review"],
                    language=SimpleNamespace(current=lambda: locale), reveal_teach_scroll_widget=reveal,
                )

                def navigate(_source, destination):
                    if case != "cancel":
                        env.update(active_page=destination, frame_search_page_revision=5)
                        root.focus_displayof.return_value = toggle if collapsed else nav

                env["navigate_from_training_guide"] = Mock(side_effect=navigate)
                exec(compiled, env)
                env["follow_training_guide"](source_page, page)
                env["navigate_from_training_guide"].assert_called_once_with(source_page, page)
                if home_export:
                    self.assertEqual(env["home_export_guide_revision"], [5])
                    env["refresh_home_export_guide"].assert_called_once_with()
                if case == "home expired export":
                    env["home_export_guide_problem"].return_value = "Temporal checkpoint changed"
                elif case == "home options changed":
                    env["export_review_epoch"][0] += 1
                elif case == "home visual selection changed":
                    env["visual_export_tree"].selection.return_value = ()
                elif case == "home visual rows changed":
                    env["visual_projects"]["visual project"].examples = self._visual_checkpoint_rows("Other marker")
                elif case == "changed focus":
                    root.focus_displayof.return_value = widget()
                elif case == "changed generation":
                    env["frame_search_page_revision"] += 2
                elif case == "changed pending":
                    env["pending_teach_outcome"] = object()
                elif case == "disabled":
                    buttons["supplement"].instate.return_value = False
                elif case == "reveal moves focus":
                    reveal.side_effect = lambda *_a, **_kw: setattr(root.focus_displayof, "return_value", widget())
                elif case == "wrong tab":
                    tabs.select.return_value = "visual-projects"
                elif case == "new grab":
                    root.grab_current.return_value = object()
                elif case == "closing":
                    env["close_confirmation_active"][0] = True
                elif case == "dialog opened":
                    root.tk.splitlist.return_value = (str(root), ".owned_dialog")
                elif case == "strategy reverted":
                    env["numeric_selection_epoch"][0] += 2
                elif case == "changed model":
                    env["model"] = SimpleNamespace(sample_count=count, ready=ready)
                elif case == "changed round":
                    env["teach_round_serial"] += 1
                elif case == "capacity teach expired":
                    timers.pop("expiry")()
                elif case == "capacity teach new grab":
                    root.grab_current.return_value = object()
                elif case == "capacity teach focus elsewhere":
                    root.focus_displayof.return_value = widget()
                elif case == "capacity teach rows replaced":
                    env["review_examples"] = (object(),)
                elif case == "capacity teach pending arrives":
                    env["pending_teach_outcome"] = object()
                elif case == "capacity teach switched away and back":
                    env["frame_search_page_revision"] += 2

                if case in ("cancel", "no focus", "initial extra window", "home log only"):
                    root.after_idle.assert_not_called()
                if idle:
                    root.after_idle.assert_called_once()
                    self.assertEqual(root.after.call_args.args[0], 500)
                    first_idle = idle.pop("idle")
                    first_idle()
                    if wait_for_map:
                        self.assertFalse(idle)
                        self.assertIn("expiry", timers)
                        buttons["start"].focus_set.assert_not_called()
                        replay_map = bindings[root, "<Map>"]["guide-<Map>"]
                        replay_focus = bindings[root, "<FocusIn>"]["guide-<FocusIn>"]

                        if case == "virtual nav ancestor":
                            emit("<FocusIn>", nav_parent, detail="NotifyVirtual")
                            self.assertIn("idle", idle)
                        elif case == "virtual toggle ancestor":
                            emit("<FocusIn>", toggle_parent, detail="NotifyNonlinearVirtual")
                            self.assertIn("idle", idle)
                        elif case == "ordinary nav ancestor":
                            emit("<FocusIn>", nav_parent)
                            self.assertFalse(idle)
                        elif case == "virtual wrong ancestor":
                            emit("<FocusIn>", toggle_parent, detail="NotifyVirtual")
                        elif case == "virtual ancestor after focus change":
                            other = widget()
                            other.master = nav_parent
                            root.focus_displayof.return_value = other
                            emit("<FocusIn>", nav_parent, detail="NotifyVirtual")
                            root.focus_displayof.return_value = nav
                        elif case == "virtual ancestor with grab":
                            root.grab_current.return_value = object()
                            emit("<FocusIn>", nav_parent, detail="NotifyVirtual")
                            root.grab_current.return_value = None
                        elif case == "fold while waiting":
                            env["desktop_shell"]._nav_visible = False
                            nav.winfo_viewable.return_value = 0
                            root.focus_displayof.return_value = toggle
                            emit("<FocusIn>", toggle)
                        elif case == "focus left and returned":
                            other = widget()
                            root.focus_displayof.return_value = other
                            emit("<FocusIn>", other)
                            root.focus_displayof.return_value = nav
                        elif case == "root lost focus":
                            emit("<FocusOut>", root)
                        elif case == "expired":
                            timers.pop("expiry")()
                        elif case == "escape while waiting":
                            emit("<Escape>", nav, owner=nav)
                            emit("<Escape>", nav)
                            bindings[root, "<Escape>"]["existing-escape"].assert_called_once()
                        elif case == "destroyed while waiting":
                            emit("<Destroy>", view)

                        buttons["start"].winfo_viewable.return_value = 1
                        emit("<Map>", view if case == "mapped ancestor" else buttons["start"])
                        if idle:
                            idle.pop("idle")()
                        replay_map(SimpleNamespace(widget=buttons["start"]))
                        replay_focus(SimpleNamespace(widget=nav, detail="NotifyNonlinear"))
                    first_idle()
                self.assertFalse(idle)
                self.assertFalse(timers)
                self.assertFalse(registered)
                outcomes = {
                    "initial extra window": "INITIAL_STACK_BLOCKED",
                    "no focus": "INITIAL_FOCUS_BLOCKED",
                    "cancel": "NOT_CURRENT",
                    "ready": "TARGET_NOT_FOUND",
                    "ordinary nav ancestor": "FOCUS_CHANGED",
                    "virtual wrong ancestor": "FOCUS_CHANGED",
                    "virtual ancestor after focus change": "FOCUS_CHANGED",
                    "virtual ancestor with grab": "FOCUS_CHANGED",
                    "root lost focus": "FOCUS_LOST",
                    "expired": "EXPIRED",
                    "escape while waiting": "CANCELLED",
                    "destroyed while waiting": "TARGET_GONE",
                    "changed model": "STATE_CHANGED",
                    "dialog opened": "STATE_CHANGED",
                    "capacity teach expired": "EXPIRED",
                    "capacity teach new grab": "STATE_CHANGED",
                    "capacity teach focus elsewhere": "STATE_CHANGED",
                    "capacity teach rows replaced": "STATE_CHANGED",
                    "capacity teach pending arrives": "STATE_CHANGED",
                    "capacity teach pending": "TARGET_NOT_FOUND",
                    "capacity teach switched away and back": "STATE_CHANGED",
                    "capacity teach clipped": "TARGET_NOT_VISIBLE",
                }
                if expected is not None:
                    self.assertEqual(root._shadowplayer_guide_outcome, "FOCUSED")
                elif case in outcomes:
                    self.assertEqual(root._shadowplayer_guide_outcome, outcomes[case])
                self.assertEqual({token for events in bindings.values() for token in events},
                                 {"existing-map", "existing-focus", "existing-escape"})
                for name, button in buttons.items():
                    self.assertEqual(button.focus_set.call_count, int(name == expected))
                    button.invoke.assert_not_called()
                buttons["examples"].selection_set.assert_not_called()
                if expected == "examples" or case == "capacity teach clipped":
                    review_reveal.assert_called_once()
                    self.assertEqual(review_reveal.call_args.args[:2], (buttons["examples"], learning_page_frame))
                    viewport.reveal.assert_not_called()
                else:
                    review_reveal.assert_not_called()
                if expected in ("load", "export"):
                    viewport.reveal.assert_called_once_with(buttons[expected])
                elif expected is not None and expected != "examples":
                    self.assertIs(reveal.call_args.args[0], buttons[expected])
                elif case != "reveal moves focus":
                    reveal.assert_not_called()
                    viewport.reveal.assert_not_called()
                strategy.set.assert_not_called()

    def test_home_export_guide_uses_playstyle_rows_and_the_selected_checkpoint(self):
        # OpenAI-Codex_SourceCode01
        examples = (SimpleNamespace(round_completed=True, ai_mode="off"),)
        model = SimpleNamespace(ready=True, sample_count=1)
        checkpoint = {"samples": [[0, 0, 0, 0]]}
        policy = SimpleNamespace(to_dict=Mock(return_value=checkpoint))
        evaluate = scope_module.learning_zip_export_guide_problem
        options = dict(wants_playstyle=True, has_visual_projects=False, include_review=False, missing_log=False,
                       selected_strategy="Temporal", temporal_checkpoint=policy, busy=False)
        recorded, trained = (object(),), (object(),)
        with (patch.object(scope_module, "learning_model_row_snapshot", return_value=(True, recorded, trained)),
              patch.object(scope_module, "learning_export_rows_align", return_value=True) as align,
              patch.object(scope_module, "temporal_export_mapping", return_value=(0,)) as map_rows):
            self.assertEqual(evaluate(model, examples, **options), "")
            align.assert_called_once_with(recorded, trained, examples)
            map_rows.assert_called_once_with(checkpoint, trained, examples)
            for overrides, expected in (
                ({"wants_playstyle": False}, "Select Learning data or Model"),
                ({"temporal_checkpoint": None}, "manually select PlayStyle"),
                ({"missing_log": True}, "no monitor or AI review activity"),
                ({"busy": True}, "Wait for the current learning operation"),
            ):
                with self.subTest(overrides=overrides):
                    self.assertIn(expected, evaluate(model, examples, **(options | overrides)))
            self.assertIn("Train a PlayStyle model", evaluate(None, examples, **options))
            map_rows.return_value = None
            self.assertIn("manually select PlayStyle", evaluate(model, examples, **options))
            map_rows.reset_mock()
            self.assertEqual(evaluate(model, examples, **(options | {"selected_strategy": "PlayStyle"})), "")
            map_rows.assert_not_called()
            align.return_value = False
            self.assertIn("could not be verified", evaluate(model, examples, **options))
            no_review = (SimpleNamespace(round_completed=None, ai_mode="off"),)
            self.assertIn("No recorded round status", evaluate(
                model, no_review, **(options | {"include_review": True}),
            ))

    def test_home_export_guide_validates_visual_selection_and_existing_zip_constraints(self):
        # OpenAI-Codex_SourceCode01
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"home_export_guide_problem", "training_guide_focus_target"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        export_button = Mock()
        tree = Mock(selection=Mock(return_value=("reviewed",)))
        workspace = "workspace"
        no_model = SimpleNamespace(ready=False)
        ready_model = SimpleNamespace(ready=True)
        projects = {
            "reviewed": SimpleNamespace(examples=self._visual_checkpoint_rows("Marker")),
            "empty": SimpleNamespace(examples=()),
        }
        env = dict(
            model=no_model, review_examples=(), visual_projects=projects, visual_export_tree=tree,
            export_training=Mock(get=Mock(return_value=True)), export_model=Mock(get=Mock(return_value=True)),
            export_review_provenance=Mock(get=Mock(return_value=False)),
            export_log=Mock(get=Mock(return_value=False)), log_lines=(), ai_reviews=SimpleNamespace(records=()),
            imitation_strategy=Mock(get=Mock(return_value="Temporal")), temporal_policy=None,
            export_operation_active=[False], learning_zip_load_active=[False],
            comparison_busy=False, teach_round_busy=False, teach_round_active=False,
            learning_content=workspace, learning_tabs=Mock(select=Mock(return_value=workspace)),
            learning_export_button=export_button, learning_load_button=Mock(),
            unavailable_temporal_guidance=Mock(return_value="The selected Temporal model is unavailable."),
            learning_zip_export_guide_problem=scope_module.learning_zip_export_guide_problem,
            visual_project_export_snapshot=scope_module.visual_project_export_snapshot,
        )
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(path), "exec"), env)
        get_target = env["training_guide_focus_target"]
        problem = env["home_export_guide_problem"]
        self.assertIs(get_target("learning_data", source_page="home"), export_button)
        self.assertEqual(problem(), "")

        env["model"] = ready_model
        self.assertIn("compatible Temporal ZIP", problem())
        self.assertIsNone(get_target("learning_data", source_page="home"))
        env["export_training"].get.return_value = False
        env["export_model"].get.return_value = False
        self.assertIs(get_target("learning_data", source_page="home"), export_button)
        self.assertEqual(problem(), "")

        env["export_review_provenance"].get.return_value = True
        self.assertIn("require a selected, trained PlayStyle", problem())
        self.assertIsNone(get_target("learning_data", source_page="home"))
        env["export_review_provenance"].get.return_value = False
        env["export_log"].get.return_value = True
        self.assertIn("no monitor or AI review activity", problem())
        self.assertIsNone(get_target("learning_data", source_page="home"))
        env["log_lines"] = ("local event",)
        self.assertIs(get_target("learning_data", source_page="home"), export_button)

        env["export_operation_active"][0] = True
        self.assertIsNone(get_target("learning_data", source_page="home"))
        env["export_operation_active"][0] = False
        for project in ("missing", "empty"):
            with self.subTest(project=project):
                tree.selection.return_value = (project,)
                self.assertIn("Review the selected visual projects", problem())
                self.assertIsNone(get_target("learning_data", source_page="home"))
        tree.selection.return_value = ()
        self.assertIsNone(get_target("learning_data", source_page="home"))
        env["model"] = SimpleNamespace(ready=False, sample_count=PlayStyle.CAPACITY)
        self.assertEqual(problem(), scope_module._UNTRAINED_PLAYSTYLE_CAPACITY_GUIDANCE)
        tree.selection.return_value = ("reviewed",)
        self.assertEqual(problem(), "")
        self.assertIs(get_target("learning_data", source_page="home"), export_button)
        self.assertIs(get_target("learning_data", source_page="imitate"), env["learning_load_button"])
        for option in ("export_training", "export_model", "export_log", "export_review_provenance"):
            env[option].set.assert_not_called()
        export_button.invoke.assert_not_called()
        env["learning_load_button"].invoke.assert_not_called()

    def test_content_skip_targets_and_idle_guard_are_read_only(self):
        # OpenAI-Codex_SourceCode01
        import tkinter as tk

        source = Path(scope_module.__file__)
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"register_content_navigation", "content_skip_allowed", "available_content_control",
                 "learning_first_content_control"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        root = Mock(name="root")
        focused = Mock()
        focused.winfo_toplevel.return_value = root
        focused.winfo_viewable.return_value = 1
        root.focus_displayof.return_value = focused
        root.winfo_viewable.return_value = 1
        root.state.return_value = "normal"
        root.grab_current.return_value = None

        class WindowPath:
            def __str__(self):
                return str(root)

        root.tk.splitlist.return_value = (WindowPath(),)
        shell = Mock()

        def control():
            return Mock(winfo_viewable=Mock(return_value=1), cget=Mock(return_value="normal"))

        overview, picker, start_teach, imitate_canvas, ai_link, ai_config, privacy, projects = (
            control() for _ in range(8)
        )
        pages = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")
        # The feature headers are created before Home and Monitor in the real builder.
        headings = {page: object() for page in (*pages[2:], *pages[:2])}
        monitor_viewport = object()
        workspace, visual_tab = "workspace", "visual"
        tabs = Mock(select=Mock(return_value=workspace))
        env = dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolate legacy focus order.
            root=root, tk=tk, ttk=SimpleNamespace(Widget=type("TtkWidget", (), {})),
            desktop_shell=shell, content_headings=headings, monitor_scroll_canvas=monitor_viewport,
            active_page="home", frame_search_shutdown=False, close_confirmation_active=[False],
            teach_round_active=False, teach_round_busy=False, practice_window=None, practice_run=None,
            preview_running=False, region_selection_token=None, crop_mode=False, mask_mode=False,
            visual_region_mode=False, digit_strip_selection_mode=False, bar_measurement_mode=False,
            start=None, bar_selection_start=None, frame_search_picker=None,
            visual_project=SimpleNamespace(recorder=SimpleNamespace(state="idle")),
            visual_mouse_click_binding=None, visual_controller_session=None, direction_review_active=False,
            one_direction_focus_handoff=[False], ai_worker_busy=False, ai_review_busy=False,
            historical_review_busy=False, comparison_busy=False, learning_zip_load_active=[False],
            export_operation_active=[False], workspace_panel=SimpleNamespace(import_in_progress=False),
            teach_controller=SimpleNamespace(round_active=False), imitate_controller=SimpleNamespace(round_active=False),
            home_section_buttons={"overview": overview}, picker=picker,
            initial_teach_content_control=Mock(return_value=start_teach), imitate_game_canvas=imitate_canvas,
            ai_scope_monitor_button=ai_link, ai_page_config_button=ai_config, learning_privacy_button=privacy,
            visual_project_combo=projects, learning_tabs=tabs, learning_content=workspace,
            visual_data_content=visual_tab,
        )
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(source), "exec"), env)
        env["register_content_navigation"]()
        self.assertEqual(shell.register_content_target.call_count, 6)
        registered = {}
        for call, page, first in zip(shell.register_content_target.call_args_list, pages,
                                     (overview, picker, start_teach, imitate_canvas, ai_link, privacy), strict=True):
            self.assertEqual(call.args, (page, headings[page]))
            self.assertIs(call.kwargs["viewport"], monitor_viewport if page == "monitor" else None)
            registered[page] = call.kwargs["first_control"]
            self.assertIs(registered[page](), first)
        ai_link.winfo_viewable.return_value = 0
        self.assertIs(registered["ai_assist"](), ai_config)
        tabs.select.return_value = visual_tab
        self.assertIs(registered["learning_data"](), projects)
        start_teach.cget.return_value = "disabled"
        self.assertIsNone(registered["teach"]())
        for widget in (overview, picker, start_teach, imitate_canvas, ai_link, ai_config, privacy, projects):
            widget.invoke.assert_not_called()
            widget.focus_set.assert_not_called()
        shell.set_content_skip_allowed.assert_called_once_with(env["content_skip_allowed"])
        allowed = shell.set_content_skip_allowed.call_args.args[0]
        self.assertIs(allowed(), True)
        for key in ("teach_round_active", "preview_running", "mask_mode", "crop_mode", "direction_review_active",
                    "visual_region_mode", "digit_strip_selection_mode", "bar_measurement_mode", "ai_worker_busy",
                    "frame_search_shutdown"):
            with self.subTest(key=key):
                env[key] = True
                self.assertIs(allowed(), False)
                env[key] = False
        for key in ("region_selection_token", "practice_window", "visual_mouse_click_binding"):
            with self.subTest(key=key):
                env[key] = object()
                self.assertIs(allowed(), False)
                env[key] = None
        for controller in (env["teach_controller"], env["imitate_controller"]):
            for activity in (True, None, 0):
                with self.subTest(activity=activity):
                    controller.round_active = activity
                    self.assertIs(allowed(), False)
            controller.round_active = False
        for state in ("recording", "paused"):
            env["visual_project"].recorder.state = state
            self.assertIs(allowed(), False)
        env["visual_project"].recorder.state = "idle"
        for key in ("close_confirmation_active", "one_direction_focus_handoff"):
            env[key][0] = True
            self.assertIs(allowed(), False)
            env[key][0] = False
        root.grab_current.return_value = object()
        self.assertIs(allowed(), False)
        root.grab_current.return_value = None
        root.tk.splitlist.return_value = (str(root), ".dialog")
        self.assertIs(allowed(), False)
        root.tk.splitlist.return_value = (str(root),)
        root.focus_displayof.return_value = None
        self.assertIs(allowed(), False)

    def test_playstyle_imitation_guidance_distinguishes_empty_partial_and_ready(self):
        # OpenAI-Codex_SourceCode01
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.app.training_ui import training_text

        empty = scope_module.playstyle_imitation_guidance(SimpleNamespace(sample_count=0, ready=False))
        ready = scope_module.playstyle_imitation_guidance(SimpleNamespace(sample_count=12, ready=True))
        for count in range(1, 12):
            self.assertEqual(
                scope_module.playstyle_imitation_guidance(SimpleNamespace(sample_count=count, ready=False)),
                scope_module.playstyle_imitation_guidance(SimpleNamespace(sample_count=11, ready=False)),
            )
        partial = scope_module.playstyle_imitation_guidance(SimpleNamespace(sample_count=11, ready=False))
        self.assertEqual(scope_module.playstyle_imitation_guidance(
            SimpleNamespace(sample_count=12, ready=False)), partial)
        self.assertEqual(len({empty, partial, ready}), 3)
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(language=code):
                for message, controls in (
                    (empty, ("Start Teach",)),
                    (partial, ("Start supplementary Teach…", "Review pending round…")),
                    (ready, ("Start Imitate",)),
                ):
                    self.assertIn(message, display_language.MESSAGES)
                    rendered = display_language.text(message, code)
                    for control in controls:
                        self.assertIn(training_text(control, code), rendered)
                    if code.startswith("zh-"):
                        self.assertNotEqual(rendered, message)
                self.assertNotIn(
                    training_text("Start Teach", code), display_language.text(partial, code),
                )

    def test_learning_guides_track_pending_rounds_and_selected_strategy(self):
        # OpenAI-Codex_SourceCode01
        # OpenAI-Codex_SourceCode03
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.app.desktop_shell import shell_text
        from shadowplayer_worker.app.training_ui import training_text
        from shadowplayer_worker.teaching.teach_rounds import MAX_REVISION

        source = Path(scope_module.__file__)
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                    and node.name == "main")
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        names = (
            "supplementary_teach_guidance", "pending_teach_guidance", "unavailable_temporal_guidance",
            "current_imitation_guidance", "refresh_imitation_guidance", "refresh_home_onboarding",
            "refresh_learning_summary", "selected_imitation_policy", "update_imitation_strategy_controls",
            "update_teach_supplement_controls", "discard_teach_supplement",
        )
        for callback_name in ("discard_teach_supplement", "start_teach_supplement"):
            callback = callbacks[callback_name]
            callback.body = [
                ast.copy_location(ast.Global(names=node.names), node)
                if isinstance(node, ast.Nonlocal) else node for node in callback.body
            ]
        initializer = next(
            node for node in main.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "imitation_strategy_status"
                    for target in node.targets)
        )
        guide = Mock()
        strategy = Mock()
        strategy.get.return_value = "PlayStyle"
        variables = SimpleNamespace(StringVar=Mock(return_value=guide))
        pending = object()
        empty_model = SimpleNamespace(sample_count=0, ready=False)
        controller = SimpleNamespace(start_supplement=Mock())
        home_hint = Mock()
        home_intro, home_steps = Mock(), Mock()
        learning_summary = Mock()
        app = dict(
            vars(scope_module), tk=variables, root=object(), model=empty_model,
            PlayStyle=PlayStyle, MAX_TEACH_ROUND_REVISION=MAX_REVISION, teach_controller=None,
            imitation_strategy=strategy, temporal_policy=None, temporal_runtime_policy=None, practice_window=None,
            language=display_language, shell_text=shell_text, home_step_hint=home_hint,
            home_learning_intro=home_intro, home_step_guidance=home_steps, home_step_hint_label=object(),
            refresh_home_primary_action=Mock(),
            learning_summary=learning_summary, learning_open_teach_button=Mock(),
            learning_quality_label=object(), learning_quality_summary=Mock(),
            model_source=None, format_quality_summary=Mock(return_value=""), workspace_panel=None,
            playstyle_strategy_button=Mock(), temporal_strategy_button=Mock(), imitate_strategy_focus_epoch=[0],
            teach_round_active=False, teach_round_busy=False, teach_round_serial=0,
            pending_teach_outcome=None, refresh_teach_supplement_summary=Mock(),
            teach_supplement_start_button=None, teach_supplement_review_button=Mock(),
            teach_supplement_undo_button=Mock(), teach_round_comparison_button=None,
            teach_round_undo_token=None, teach_round_dialog=None, teach_round_revision=1,
            messagebox=SimpleNamespace(askyesno=Mock(side_effect=(False, True))),
            invalidate_teach_round_comparison=Mock(), close_teach_round_dialog=Mock(),
            teach_round_temporal_choice=Mock(), teach_round_preview=Mock(), teach_round_status=Mock(),
        )
        exec(compile(ast.Module(body=[callbacks[name] for name in names] + [initializer],
                                type_ignores=[]), str(source), "exec"), app)
        empty = scope_module.playstyle_imitation_guidance(empty_model)
        self.assertEqual(variables.StringVar.call_args.kwargs["value"], empty)
        app["update_teach_supplement_controls"]()
        guide.set.assert_not_called()

        app.update(teach_controller=controller, teach_supplement_start_button=Mock(),
                   pending_teach_outcome=pending)
        for count in range(1, 12):
            with self.subTest(count=count):
                app["model"] = SimpleNamespace(sample_count=count, ready=False)
                app["update_imitation_strategy_controls"]()
                pending_hint = guide.set.call_args.args[0]
                self.assertIn("Review pending round…", pending_hint)
                self.assertNotIn("Start supplementary Teach…", pending_hint)
                app["update_teach_supplement_controls"]()
                app["teach_supplement_start_button"].configure.assert_called_with(state="disabled")
                app["teach_supplement_review_button"].configure.assert_called_with(state="normal")

        partial_model = app["model"]
        self.assertFalse(app["discard_teach_supplement"]())
        self.assertIs(app["pending_teach_outcome"], pending)
        app["update_imitation_strategy_controls"]()
        guide.set.assert_called_with(pending_hint)
        self.assertTrue(app["discard_teach_supplement"]())
        self.assertIsNone(app["pending_teach_outcome"])
        self.assertIs(app["model"], partial_model)
        partial_hint = guide.set.call_args.args[0]
        self.assertIn("Start supplementary Teach…", partial_hint)
        app["teach_supplement_start_button"].configure.assert_called_with(state="normal")
        app["teach_supplement_review_button"].configure.assert_called_with(state="disabled")

        app["teach_round_busy"] = True
        app["update_teach_supplement_controls"]()
        busy_hint = guide.set.call_args.args[0]
        self.assertIn("check supplementary teaching availability", busy_hint)
        self.assertNotIn("Start supplementary Teach…", busy_hint)
        app["teach_supplement_start_button"].configure.assert_called_with(state="disabled")
        app.update(teach_round_busy=False, model=SimpleNamespace(sample_count=PlayStyle.CAPACITY, ready=False))
        app["update_imitation_strategy_controls"]()
        capacity_hint = guide.set.call_args.args[0]
        self.assertIn("2,048-example limit", capacity_hint)
        self.assertEqual(capacity_hint, (
            "PlayStyle has reached its 2,048-example limit. "
            "Review your samples in Learning data before recording again."
        ))
        self.assertNotIn("Start supplementary Teach…", capacity_hint)

        ready_model = SimpleNamespace(sample_count=12, ready=True)
        app.update(model=ready_model, pending_teach_outcome=pending)
        app["update_imitation_strategy_controls"]()
        ready = scope_module.playstyle_imitation_guidance(ready_model)
        guide.set.assert_called_with(ready)
        app["model"] = empty_model
        app["update_imitation_strategy_controls"]()
        guide.set.assert_called_with(pending_hint)
        app["refresh_home_onboarding"]()
        home_hint.set.assert_called_with(display_language.text(pending_hint))
        home_intro.pack_forget.assert_called_once_with()
        home_steps.pack_forget.assert_called_once_with()
        app["refresh_learning_summary"]()
        learning_summary.set.assert_called_with(pending_hint)

        strategy.get.return_value = "Temporal"
        app.update(model=ready_model, pending_teach_outcome=None)
        app["update_imitation_strategy_controls"]()
        temporal_missing = guide.set.call_args.args[0]
        temporal_reason, switch_guidance = temporal_missing.splitlines()
        self.assertIn("until a compatible temporal model is loaded", temporal_reason)
        self.assertEqual(
            switch_guidance, "To use the ready PlayStyle model, open Imitate and select PlayStyle (position model).",
        )
        self.assertFalse(app["selected_imitation_policy"]().ready)
        self.assertEqual(strategy.get(), "Temporal")
        app["refresh_home_onboarding"]()
        home_hint.set.assert_called_with(display_language.lines(temporal_missing))

        runtime = SimpleNamespace(ready=True)
        app.update(temporal_policy=object(), temporal_runtime_policy=runtime)
        app["update_imitation_strategy_controls"]()
        temporal_ready = guide.set.call_args.args[0]
        self.assertIn("uses only sequential", temporal_ready)
        self.assertIs(app["selected_imitation_policy"](), runtime)
        home_intro.winfo_manager.return_value = ""
        home_steps.winfo_manager.return_value = ""
        app["refresh_home_onboarding"]()
        home_intro.pack.assert_called_once_with(before=app["home_step_hint_label"], anchor="w", pady=(4, 6))
        home_steps.pack.assert_called_once_with(anchor="w", pady=(2, 0))
        ready_home_hint = "A model is ready. Open Imitate to try it, then review and export in Learning data."
        home_hint.set.assert_called_with(shell_text(ready_home_hint, display_language.current()))

        # Loading PlayStyle-only data must leave the manually selected Temporal strategy unavailable.
        app.update(temporal_policy=None, temporal_runtime_policy=None)
        app["update_imitation_strategy_controls"]()
        guide.set.assert_called_with(temporal_missing)
        app["refresh_home_onboarding"]()
        home_hint.set.assert_called_with(display_language.lines(temporal_missing))

        app.update(model=empty_model, pending_teach_outcome=pending)
        combined = pending_hint + "\n" + temporal_reason
        self.assertEqual(app["current_imitation_guidance"](), combined)

        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(language=code):
                for source_text in (pending_hint, partial_hint, busy_hint, capacity_hint,
                                    ready, empty, temporal_reason, switch_guidance, temporal_ready):
                    self.assertIn(source_text, display_language.MESSAGES)
                    if code.startswith("zh-"):
                        self.assertNotEqual(display_language.text(source_text, code), source_text)
                self.assertIn(training_text("Review pending round…", code),
                              display_language.text(pending_hint, code))
                self.assertIn(training_text("Start supplementary Teach…", code),
                              display_language.text(partial_hint, code))
                app["language"] = SimpleNamespace(
                    current=lambda: code, text=lambda value: display_language.text(value, code),
                    lines=lambda value: display_language.lines(value, code),
                )
                app["refresh_home_onboarding"]()
                app["refresh_imitation_guidance"]()
                app["refresh_learning_summary"]()
                expected = "\n".join(display_language.text(source_text, code) for source_text in (
                    pending_hint, temporal_reason,
                ))
                home_hint.set.assert_called_with(expected)
                guide.set.assert_called_with(expected)
                # The first two summary lines retain pending review and explain the selected strategy.
                self.assertEqual(learning_summary.set.call_args.args[0].splitlines()[:2], expected.splitlines())
                app.update(model=ready_model, pending_teach_outcome=None)
                app["refresh_home_onboarding"]()
                app["refresh_imitation_guidance"]()
                app["refresh_learning_summary"]()
                manual_choice = display_language.lines(temporal_missing, code)
                home_hint.set.assert_called_with(manual_choice)
                guide.set.assert_called_with(manual_choice)
                self.assertEqual(learning_summary.set.call_args.args[0].splitlines()[:2], manual_choice.splitlines())
                self.assertEqual(strategy.get(), "Temporal")
                app.update(model=empty_model, pending_teach_outcome=pending)

        app["language"] = display_language
        strategy.get.return_value = "PlayStyle"
        app["messagebox"].askyesno.side_effect = (False, True)
        app["update_imitation_strategy_controls"]()
        self.assertFalse(app["discard_teach_supplement"]())
        self.assertIs(app["pending_teach_outcome"], pending)
        guide.set.assert_called_with(pending_hint)
        self.assertTrue(app["discard_teach_supplement"]())
        self.assertIs(app["model"], empty_model)
        guide.set.assert_called_with(empty)
        app["refresh_home_onboarding"]()
        home_hint.set.assert_called_with(shell_text(
            "Complete a Teach round first. Open Teach, select Start Teach, and finish the round.",
            display_language.current(),
        ))
        app["refresh_learning_summary"]()
        learning_summary.set.assert_called_with(
            "No samples are stored. Start Teach to record a new in-app Signal Catch demonstration."
        )
        controller.start_supplement.assert_not_called()
        strategy.set.assert_not_called()

        # Exercise all four guidance surfaces using real translation and production callbacks.
        app.update(
            teach_supplement_summary=Mock(), review_examples=(), active_page="teach",
            run_teach_round_ui_update=lambda callback: callback(),
        )
        capacity_callbacks = [callbacks[name] for name in (
            "refresh_teach_supplement_summary", "start_teach_supplement",
        )]
        exec(compile(ast.Module(body=capacity_callbacks, type_ignores=[]), str(source), "exec"), app)
        app["messagebox"].askokcancel = Mock()
        full_model = SimpleNamespace(sample_count=PlayStyle.CAPACITY, ready=False)
        ready_full_model = SimpleNamespace(sample_count=PlayStyle.CAPACITY, ready=True)
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(capacity_locale=code):
                app["language"] = SimpleNamespace(
                    current=lambda: code, text=lambda value: display_language.text(value, code),
                    lines=lambda value: display_language.lines(value, code),
                )
                app.update(model=full_model, pending_teach_outcome=None)
                localized_capacity = display_language.text(capacity_hint, code)
                self.assertIn("2,048", localized_capacity)
                self.assertIn(display_language.text("Learning data", code), localized_capacity)
                app["refresh_home_onboarding"]()
                home_hint.set.assert_called_with(localized_capacity)
                app["refresh_learning_summary"]()
                expected_source = display_language.text("Model source: {0} ({1} samples).", code).format(
                    display_language.text("in-memory Teach session", code), PlayStyle.CAPACITY,
                )
                self.assertEqual(learning_summary.set.call_args.args[0], expected_source + "\n" + localized_capacity)
                app["learning_open_teach_button"].pack_forget.assert_called()
                app["refresh_imitation_guidance"]()
                guide.set.assert_called_with(capacity_hint)
                app["refresh_teach_supplement_summary"]()
                self.assertEqual(app["teach_supplement_summary"].set.call_args.args[0].splitlines()[-1],
                                 localized_capacity)
                self.assertFalse(app["start_teach_supplement"]())
                app["teach_round_status"].set.assert_called_with(capacity_hint)
                app["messagebox"].askokcancel.assert_not_called()
                controller.start_supplement.assert_not_called()
                self.assertIs(app["model"], full_model)

                strategy.get.return_value = "Temporal"
                app["refresh_imitation_guidance"]()
                self.assertEqual(guide.set.call_args.args[0].splitlines()[-1], localized_capacity)
                app["refresh_learning_summary"]()
                self.assertIn(localized_capacity, learning_summary.set.call_args.args[0].splitlines())
                app["refresh_home_onboarding"]()
                self.assertEqual(home_hint.set.call_args.args[0].splitlines()[-1], localized_capacity)

                app["pending_teach_outcome"] = pending
                self.assertFalse(app["start_teach_supplement"]())
                app["refresh_home_onboarding"]()
                self.assertEqual(home_hint.set.call_args.args[0].splitlines()[0],
                                 display_language.text(pending_hint, code))
                self.assertNotIn(localized_capacity, home_hint.set.call_args.args[0])
                app["refresh_teach_supplement_summary"]()
                self.assertNotIn(localized_capacity, app["teach_supplement_summary"].set.call_args.args[0])
                self.assertIs(app["pending_teach_outcome"], pending)

                strategy.get.return_value = "PlayStyle"
                app.update(model=ready_full_model, pending_teach_outcome=None)
                self.assertFalse(app["start_teach_supplement"]())
                app["teach_round_status"].set.assert_called_with(
                    "PlayStyle is at its 2,048-row limit. Export the current data or remove reviewed rows "
                    "before starting a supplement."
                )
                app["refresh_imitation_guidance"]()
                guide.set.assert_called_with(ready)
                app["messagebox"].askokcancel.assert_not_called()
                self.assertIs(app["model"], ready_full_model)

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

    def test_confirmed_package_replacement_clears_scope_only_after_valid_package_load(self):
        current = PlayStyle()
        candidate_source = PlayStyle()
        for index in range(24):
            current_action = -1 if index < 12 else 1
            candidate_action = -1 if index % 2 else 1
            current.record(index / 32, current_action * 60, 5, current_action)
            candidate_source.record(index / 32, candidate_action * 45, 5, candidate_action)
        self.assertTrue(current.train())
        self.assertTrue(candidate_source.train())
        original_rows = current.trained_samples()
        original_predictions = tuple(current.predict(x, 5) for x in (-70, 70))
        clear_calls = []

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.zip"
            plan = prepare_package_preview(
                candidate_source, source_category="unknown",
                consent_scope="this_local_export_only",
            )
            save_package_preview(plan, path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(plan.manifest["version"], 4)
            loaded = load_package(path)
            self.assertIsNot(loaded, current)

            self.assertIs(
                confirmed_package_replacement(
                    current, loaded, False, lambda: clear_calls.append("clear"),
                ),
                current,
            )
            self.assertEqual(clear_calls, [])
            self.assertEqual(current.trained_samples(), original_rows)
            self.assertEqual(tuple(current.predict(x, 5) for x in (-70, 70)), original_predictions)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

            replacement = confirmed_package_replacement(
                current, loaded, True, lambda: clear_calls.append("clear"),
            )
            self.assertIs(replacement, loaded)
            self.assertEqual(clear_calls, ["clear"])
            self.assertEqual(replacement.trained_samples(), candidate_source.trained_samples())

            corrupt = Path(directory) / "corrupt.zip"
            corrupt.write_bytes(b"not a ZIP")
            corrupt_hash = hashlib.sha256(corrupt.read_bytes()).hexdigest()
            with self.assertRaises((OSError, ValueError, RuntimeError)):
                load_package(corrupt)
            self.assertEqual(hashlib.sha256(corrupt.read_bytes()).hexdigest(), corrupt_hash)
            self.assertEqual(clear_calls, ["clear"])
            self.assertEqual(current.trained_samples(), original_rows)

    def test_zip_replacement_ui_paths_keep_confirmation_before_mutation(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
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

        reader_wrapper = nested["read_selected_learning_zip"]
        read_calls = [node for node in ast.walk(reader_wrapper) if isinstance(node, ast.Call)
                      and isinstance(node.func, ast.Name) and node.func.id == "read_zip_responsively"]
        self.assertEqual(len(read_calls), 1)
        self.assertEqual([arg.id for arg in read_calls[0].args],
                         ["root", "_load_local_learning_review", "path"])
        self.assertEqual([arg.arg for arg in read_calls[0].keywords], ["current"])
        self.assertNotIn("_load_local_learning_review", call_names(reader_wrapper))

        for name in ("load_model", "load_recent_project"):
            calls = call_names(nested[name])
            self.assertIn("prepare_learning_file_dialog", calls)
            self.assertIn("read_selected_learning_zip", calls)
            self.assertNotIn("_load_local_learning_review", calls)
            self.assertIn("apply_learning_candidate", calls)
            self.assertNotIn("askokcancel", calls)
            self.assertNotIn("confirmed_learning_candidate", calls)
            self.assertNotIn("replace_learning_model", calls)
            preflight_line = min(
                node.lineno for node in ast.walk(nested[name])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "prepare_learning_file_dialog"
            )
            load_line = min(
                node.lineno for node in ast.walk(nested[name])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "read_selected_learning_zip"
            )
            apply_line = min(
                node.lineno for node in ast.walk(nested[name])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "apply_learning_candidate"
            )
            self.assertLess(preflight_line, load_line)
            self.assertLess(load_line, apply_line)

        for name, install_call in (
                ("apply_learning_candidate", "replace_learning_model"),
                ("load_visual_project", "_install_visual_import")):
            callback = nested[name]
            names = call_names(callback)
            self.assertNotIn("askokcancel", names)
            self.assertNotIn("load_local_learning_package", names)
            calls = [node for node in ast.walk(callback)
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
            confirmations = [node for node in calls if node.func.id == "confirm_scrolled_preview"]
            self.assertEqual(len(confirmations), 1)
            confirmation = confirmations[0]
            self.assertEqual([keyword.arg for keyword in confirmation.keywords], ["hash_details", "current"])
            metadata = next(node for node in calls if node.func.id == "learning_zip_import_preview")
            replacement = next(node for node in calls if node.func.id == install_call)
            self.assertLess(metadata.lineno, confirmation.lineno)
            self.assertLess(confirmation.lineno, replacement.lineno)
            if name == "load_visual_project":
                preflight = next(node for node in calls if node.func.id == "prepare_learning_file_dialog")
                reader = next(node for node in calls if node.func.id == "read_selected_learning_zip")
                self.assertNotIn("_load_local_learning_review", names)
                self.assertLess(preflight.lineno, reader.lineno)
                self.assertLess(reader.lineno, metadata.lineno)
        replacement_function = nested["replace_learning_model"]
        self.assertIn("install_prepared_learning_state", ast.unparse(replacement_function))
        install = nested["install_prepared_learning_state"]
        calls = [node for node in ast.walk(install) if isinstance(node, ast.Call)]
        stop = next(node.lineno for node in calls
                    if isinstance(node.func, ast.Attribute) and node.func.attr == "stop")
        clear = next(node.lineno for node in calls
                     if isinstance(node.func, ast.Name) and node.func.id == "clear")
        commit = next(node.lineno for node in calls
                      if isinstance(node.func, ast.Name)
                      and node.func.id == "commit_learning_replacement")
        self.assertLess(stop, clear)
        self.assertLess(clear, commit)

    def test_reviewed_zip_paths_require_confirmation_and_apply_only_the_reviewed_project(self):
        # OpenAI-Codex_SourceCode05, OpenAI-Codex_SourceCode01
        from zipfile import ZipFile
        from shadowplayer_worker.app import display_language, learning_read_ui
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        source = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        names = (
            "guard_learning_change", "guard_learning_zip_load", "prepare_learning_file_dialog",
            "learning_zip_context_guard", "read_selected_learning_zip", "apply_learning_candidate",
            "load_model", "load_recent_project", "load_visual_project",
        )
        code = compile(ast.Module(body=[functions[name] for name in names], type_ignores=[]),
                       str(source), "exec")
        model = PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            model.record(index / 32, action * 50, 5, action)
        self.assertTrue(model.train())
        feature = VisualFeature(
            luma_grid=(100,) * 384, chroma_grid=(60, 60) * 24, aspect_ratio_milli=1000,
            mean_luminance_q255=100, contrast_q255=20,
        )
        visual_rows = tuple(
            VisualExample(example_id=index, feature=feature, label_id=1, confirmed_label="Menu",
                          relative_time_ms=0, segment_id=index, action=None,
                          normalized_region=(0.1, 0.2, 0.3, 0.4), input_source="no_action")
            for index in range(1, 3)
        )
        sources = ("manual_keyboard",) * model.sample_count
        v4 = prepare_package_preview(model, source_category="manual_keyboard",
                                     consent_scope="this_local_export_only")
        v5 = prepare_package_preview(model, source_category="manual_keyboard",
                                     consent_scope="this_local_export_only", sample_sources=sources)
        v6 = prepare_learning_bundle_preview(
            model, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=sources, visual_examples=visual_rows,
        )
        v7 = prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=(visual_rows, visual_rows),
        )
        examples = list(examples_from_rows(model.trained_samples(), sources))
        examples[0] = replace(examples[0], round_completed=True)
        v8 = package.prepare_review_provenance_preview(v6, examples)
        cases = (
            ("load_model", v4, 4, "Replace local learning data", "cancel"),
            ("load_model", v4, 4, "Replace local learning data", "replaced-file"),
            ("load_recent_project", v5, 5, "Replace local learning data", "cancel"),
            ("load_recent_project", v5, 5, "Replace local learning data", "accept"),
            ("load_model", v6, 6, "Review validated v6 learning bundle", "cancel"),
            ("load_model", v8, 8, "Review validated v8 learning bundle", "cancel"),
            ("load_model", v8, 8, "Review validated v8 learning bundle", "stale-state"),
            ("load_visual_project", v6, 6, "Review visual learning bundle", "cancel"),
            ("load_visual_project", v6, 6, "Review visual learning bundle", "secret-changed"),
            ("load_visual_project", v7, 7, "Review v7 visual projects", "accept"),
            ("load_visual_project", v4, 4, None, "no-visual-projects"),
            ("load_model", v4, 4, None, "late-page"),
            ("load_recent_project", v5, 5, None, "late-focus"),
            ("load_visual_project", v6, 6, None, "late-tab"),
            ("load_visual_project", v6, 6, None, "late-scope"),
            ("load_recent_project", v5, 5, None, "late-close"),
            ("load_model", v4, 4, None, "cancel-read"),
            ("load_model", v4, 4, None, "timeout"),
        )
        # Keep every original case and repeat cancellation and visual-only import across locales.
        localized_cases = tuple((case, code) for case in (cases[7], cases[9])
                                for code in display_language.LANGUAGE_NAMES if code != "en-US")
        for (entry, plan, version, prompt, decision), locale in (
            tuple((case, "en-US") for case in cases) + localized_cases
        ):
            with self.subTest(entry=entry, version=version, decision=decision, locale=locale):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "synthetic.zip"
                    path.write_bytes(plan.data)

                    def translate(template):
                        self.assertNotIn(path.name, template)
                        self.assertNotIn(plan.sha256, template)
                        return display_language.text(template, locale)

                    root = Mock()
                    root.focus_displayof.return_value = root
                    root.winfo_toplevel.return_value = root
                    root.grab_current.return_value = None
                    current_model = object()
                    current_projects = (object(),)
                    teaching_consent = SimpleNamespace(get=Mock(return_value=True))
                    events = []
                    reviewed = []
                    env = dict(
                        root=root, tk=SimpleNamespace(TclError=RuntimeError), ttk=object(), Path=Path,
                        wraps=scope_module.wraps, ZipReadBusy=learning_read_ui.ZipReadBusy,
                        ZipReadCancelled=learning_read_ui.ZipReadCancelled, ZipReadFailed=learning_read_ui.ZipReadFailed,
                        active_page="home", frame_search_page_revision=1, frame_search_shutdown=False,
                        learning_tabs=SimpleNamespace(select=lambda: "learning"),
                        numeric_selection_epoch=[0], visual_scope_generation=1,
                        learning_zip_load_active=[False], zip_preview_label=translate,
                        model=current_model, preview_running=True,
                        visual_project=SimpleNamespace(
                            examples=current_projects, recorder=SimpleNamespace(state="recording"),
                        ),
                        visual_teach_consent=teaching_consent,
                        comparison_busy=False, ai_review_busy=False, teach_round_busy=False,
                        learning_change_busy=[False], stop_active_teach_supplement=Mock(return_value=True),
                        invalidate_comparison_view=Mock(), learning_io_preflight_actions=learning_io_preflight_actions,
                        update_ai_buttons=Mock(), status=SimpleNamespace(set=Mock()),
                        home_feedback=SimpleNamespace(set=Mock()),
                        learning_replacement_snapshot=Mock(return_value=(current_model, current_projects)),
                        imitation_strategy=SimpleNamespace(get=Mock(return_value="PlayStyle")),
                        format_learning_candidate_preview=format_learning_candidate_preview,
                        learning_zip_import_preview=scope_module.learning_zip_import_preview,
                        zip_preview_translator=lambda: translate,
                        current_configured_secrets=Mock(return_value=()),
                        _contains_configured_secret=scope_module._contains_configured_secret,
                        _safe_configured_text=scope_module._safe_configured_text,
                        _learning_preview_visual_labels=scope_module._learning_preview_visual_labels,
                        visual_bundle_project_groups=scope_module.visual_bundle_project_groups,
                        _prepare_visual_import=Mock(return_value=(object(),)),
                        _prepare_visual_project_import=Mock(return_value=(object(), object())),
                        _install_visual_import=Mock(return_value=("Visual project 2", "Visual project 3")),
                        remember_installed_visual_projects=Mock(), replace_learning_model=Mock(),
                        refresh_committed_learning_state=Mock(return_value=True),
                        record_recent_project=Mock(), invalidate_teach_round_state=Mock(),
                        clear=Mock(return_value=True), start_monitoring=Mock(),
                    )

                    def stop_teaching(_message):
                        events.append("stop teaching")
                        teaching_consent.get.return_value = False

                    def pause_preview():
                        events.append("pause preview")
                        env["preview_running"] = False

                    def choose_zip(**_kwargs):
                        events.append("choose ZIP")
                        return str(path)

                    def read_zip(selected):
                        events.append("read ZIP")
                        self.assertEqual(Path(selected), path)
                        review = package.load_learning_project_review(selected)
                        reviewed.append(review)
                        return review

                    def read_responsively(parent, reader, selected, *, current):
                        self.assertIs(parent, root)
                        self.assertIs(reader, env["_load_local_learning_review"])
                        self.assertIs(current(), True)
                        review = reader(selected)
                        if decision == "late-page":
                            env["frame_search_page_revision"] += 2  # Left and returned to the same page.
                        elif decision == "late-focus":
                            root.focus_displayof.return_value = None
                        elif decision == "late-tab":
                            env["numeric_selection_epoch"][0] += 2
                        elif decision == "late-scope":
                            env["visual_scope_generation"] += 1
                        elif decision == "late-close":
                            env["frame_search_shutdown"] = True
                        elif decision == "cancel-read":
                            raise learning_read_ui.ZipReadCancelled()
                        elif decision == "timeout":
                            raise learning_read_ui.ZipReadFailed()
                        elif decision == "accept" and entry == "load_recent_project":
                            self.assertIs(env["load_model"](), False)
                        self.assertIs(current(), not decision.startswith("late-"))
                        return review

                    def review_dialog(tk, ttk, parent, title, summary, *, hash_details, current):
                        self.assertIs(current(), True)
                        events.append("review ZIP")
                        self.assertIs(tk, env["tk"])
                        self.assertIs(ttk, env["ttk"])
                        self.assertIs(parent, root)
                        self.assertEqual(title, translate(prompt))
                        self.assertEqual(reviewed[0].version, version)
                        self.assertIn(path.name, summary)
                        self.assertIn(translate("ZIP format: v{0} · {1} bytes").format(
                            version, f"{len(plan.data):,}",
                        ), summary)
                        if version in (4, 5):
                            self.assertIn(translate("PlayStyle: {0} sample(s).").format(model.sample_count), summary)
                        self.assertNotIn(str(path.parent), summary)
                        self.assertNotIn("SHA-256", summary)
                        self.assertNotIn(plan.sha256, summary)
                        self.assertEqual(hash_details.splitlines()[0], translate(
                            "Archive: {0} bytes · SHA-256 {1}",
                        ).format(f"{len(plan.data):,}", plan.sha256))
                        with ZipFile(BytesIO(plan.data)) as archive:
                            self.assertCountEqual(hash_details.splitlines()[1:], (
                                translate("{0}: {1} bytes · SHA-256 {2}").format(
                                    name, f"{len(archive.read(name)):,}", hashlib.sha256(archive.read(name)).hexdigest(),
                                )
                                for name in archive.namelist()
                            ))
                        if decision == "replaced-file":
                            path.write_bytes(b"replacement is not the reviewed archive")
                        elif decision == "stale-state":
                            env["learning_replacement_snapshot"].return_value = (object(), current_projects)
                        elif decision == "secret-changed":
                            env["current_configured_secrets"].return_value = ("Menu",)
                        return decision != "cancel"

                    env.update(
                        stop_visual_teaching=stop_teaching, pause_monitoring=pause_preview,
                        filedialog=SimpleNamespace(askopenfilename=choose_zip),
                        _load_local_learning_review=Mock(side_effect=read_zip),
                        read_zip_responsively=Mock(side_effect=read_responsively),
                        confirm_scrolled_preview=Mock(side_effect=review_dialog),
                        messagebox=SimpleNamespace(askokcancel=Mock(side_effect=AssertionError)),
                    )
                    exec(code, env)
                    if entry == "load_recent_project":
                        result = env[entry]({"path": str(path)})
                    else:
                        result = env[entry]()
                    accepted = decision in ("accept", "replaced-file")
                    self.assertIs(result, accepted if entry == "load_visual_project" else None)
                    expected_events = ["stop teaching", "pause preview"]
                    if entry != "load_recent_project":
                        expected_events.append("choose ZIP")
                    expected_events.append("read ZIP")
                    if prompt is not None:
                        expected_events.append("review ZIP")
                    self.assertEqual(events, expected_events)
                    self.assertEqual(len(reviewed), 1)
                    env["_load_local_learning_review"].assert_called_once_with(str(path))
                    env["read_zip_responsively"].assert_called_once()
                    if prompt is None:
                        env["confirm_scrolled_preview"].assert_not_called()
                    self.assertFalse(env["learning_zip_load_active"][0])
                    env["messagebox"].askokcancel.assert_not_called()
                    env["start_monitoring"].assert_not_called()
                    self.assertIs(env["model"], current_model)
                    self.assertIs(env["visual_project"].examples, current_projects)
                    self.assertFalse(env["preview_running"])
                    self.assertFalse(teaching_consent.get())
                    self.assertFalse(env["learning_change_busy"][0])
                    if accepted and entry == "load_visual_project":
                        env["clear"].assert_called_once()
                        env["_prepare_visual_project_import"].assert_called_once_with(
                            scope_module.visual_bundle_project_groups(reviewed[0].project),
                        )
                        env["_install_visual_import"].assert_called_once_with(
                            env["_prepare_visual_project_import"].return_value,
                        )
                        env["remember_installed_visual_projects"].assert_called_once_with(
                            env["_prepare_visual_project_import"].return_value,
                            scope_module.visual_bundle_project_groups(reviewed[0].project),
                        )
                    else:
                        env["clear"].assert_not_called()
                        env["_install_visual_import"].assert_not_called()
                        env["remember_installed_visual_projects"].assert_not_called()
                    if accepted and entry != "load_visual_project":
                        env["replace_learning_model"].assert_called_once()
                        call = env["replace_learning_model"].call_args
                        self.assertIs(call.args[0], reviewed[0].project)
                        self.assertEqual(call.args[1:], (str(path), (current_model, current_projects)))
                        env["record_recent_project"].assert_called_once_with(
                            str(path), model.sample_count, reviewed_import=True,
                        )
                    else:
                        env["replace_learning_model"].assert_not_called()
                        env["record_recent_project"].assert_not_called()

    @staticmethod
    def _visual_checkpoint_rows(label):
        feature = VisualFeature(
            luma_grid=(100,) * 384, chroma_grid=(60, 60) * 24, aspect_ratio_milli=1000,
            mean_luminance_q255=100, contrast_q255=20,
        )
        return (VisualExample(
            example_id=1, feature=feature, label_id=1, confirmed_label=label,
            relative_time_ms=0, segment_id=1, action=None,
            normalized_region=(0.1, 0.2, 0.3, 0.4), input_source="no_action",
        ),)

    def test_visual_export_checkpoints_use_verified_archive_groups_and_exact_live_projects(self):
        # OpenAI-Codex_SourceCode01
        from shadowplayer_worker.app.visual_close import VisualSaveHistory
        from shadowplayer_worker.learning.learning_package import prepare_review_provenance_preview

        main = ast.parse(inspect.getsource(scope_module.main)).body[0]
        names = {"remember_installed_visual_projects", "remember_exported_visual_projects"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        code = compile(ast.Module(body=callbacks, type_ignores=[]), "<visual ZIP checkpoints>", "exec")
        rows, other_rows = (self._visual_checkpoint_rows(label) for label in ("Menu", "Gameplay"))
        single = prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=rows,
        )
        multi = prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=(rows, other_rows),
        )
        policy = PlayStyle()
        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(index / 30, action * 50, 5, action)
        self.assertTrue(policy.train())
        sources = ("manual_keyboard",) * policy.sample_count
        reviewed_base = prepare_multi_visual_bundle_preview(
            policy, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=sources, visual_projects=(rows, other_rows),
        )
        reviewed = prepare_review_provenance_preview(
            reviewed_base, examples_from_rows(policy.trained_samples(), sources, round_completed=True),
        )
        cases = (
            ("partial", single.data, True, 2), ("both", multi.data, True, 1),
            ("reviewed", reviewed.data, True, 1),
            ("changed", multi.data, False, 3), ("reversed", multi.data, False, 3),
            ("invalid", b"invalid synthetic ZIP", False, 3), ("detached", multi.data, False, 2),
        )
        for scenario, data, accepted, unsaved in cases:
            with self.subTest(scenario=scenario):
                first, second, unselected = (VisualTeachingProject() for _ in range(3))
                for project, examples in ((first, rows), (second, other_rows), (unselected, rows)):
                    project.replace_examples(examples)
                projects = {"first": first, "second": second, "unselected": unselected}
                selected = (first,) if scenario == "partial" else (first, second)
                if scenario == "changed":
                    first.replace_examples(self._visual_checkpoint_rows("Edited"))
                elif scenario == "reversed":
                    selected = (second, first)
                elif scenario == "detached":
                    del projects["first"]
                history = VisualSaveHistory()
                env = dict(visual_projects=projects, visual_save_history=history,
                           visual_bundle_project_groups=scope_module.visual_bundle_project_groups)
                exec(code, env)
                self.assertIs(env["remember_exported_visual_projects"](selected, data), accepted)
                snapshot = history.snapshot(tuple(projects.values()))
                self.assertEqual((snapshot.unsaved_projects, snapshot.unsaved_examples), (unsaved, unsaved))
                self.assertEqual(history.snapshot((unselected,)).unsaved_projects, 1)

    def test_learning_close_history_observes_only_a_successfully_installed_zip_model(self):
        module = ast.parse(inspect.getsource(scope_module.main))
        callback = next(node for node in ast.walk(module)
                        if isinstance(node, ast.FunctionDef) and node.name == "replace_learning_model")
        code = compile(ast.Module(body=[callback], type_ignores=[]), "<ZIP model replacement>", "exec")
        for scenario in ("model", "visual only", "failed installation", "unverifiable model"):
            with self.subTest(scenario=scenario):
                calls = []
                model = None if scenario == "visual only" else PlayStyle()
                candidate = SimpleNamespace(
                    play_style=model, temporal_policy=None, visual_examples=(),
                    provenance=SimpleNamespace(source_category="unknown"),
                )
                checkpoint, unknown = object(), object()

                def install(*_args, **_kwargs):
                    calls.append("install")
                    if scenario == "failed installation":
                        raise ValueError("synthetic installation failure")

                def fingerprint():
                    calls.append("snapshot")
                    return unknown if scenario == "unverifiable model" else checkpoint

                history = Mock()
                namespace = dict(
                    Path=Path, SOURCE_CATEGORIES=("unknown",),
                    review_examples_for_candidate=Mock(return_value=()),
                    install_prepared_learning_state=Mock(side_effect=install),
                    current_learning_fingerprint=fingerprint, unverifiable_learning_fingerprint=unknown,
                    learning_save_history=history,
                )
                exec(code, namespace)
                replace_model = namespace["replace_learning_model"]
                if scenario == "failed installation":
                    with self.assertRaisesRegex(ValueError, "synthetic installation failure"):
                        replace_model(candidate, "sample.zip", object())
                else:
                    replace_model(candidate, "sample.zip", object())
                if scenario == "model":
                    history.observe_load.assert_called_once_with(checkpoint)
                else:
                    history.observe_load.assert_not_called()
                self.assertEqual(calls, ["install"] if scenario in ("visual only", "failed installation")
                                 else ["install", "snapshot"])

    def test_zip_preview_omits_path_like_labels_and_redacts_the_filename(self):
        labels = tuple(SimpleNamespace(confirmed_label=label) for label in
                       ("Menu", "/synthetic/private/file", r"C:\synthetic\private\file"))
        text = scope_module._learning_preview_visual_labels(labels)
        self.assertIn("Menu", text)
        self.assertNotIn("synthetic", text)
        self.assertEqual(text.count("[path omitted]"), 2)
        candidate = SimpleNamespace(package_version=4, sample_count=20)
        summary = format_learning_candidate_preview(
            candidate, "synthetic-secret-marker.zip", "PlayStyle",
            configured_secrets=("synthetic-secret-marker",),
        )
        self.assertNotIn("synthetic-secret-marker", summary)

        from shadowplayer_worker.app import display_language

        for locale in display_language.LANGUAGE_NAMES:
            with self.subTest(locale=locale):
                def translate(template):
                    self.assertNotIn("synthetic-secret-marker", template)
                    self.assertNotIn(".zip", template)
                    return display_language.text(template, locale)

                translated = format_learning_candidate_preview(
                    candidate, "synthetic-secret-marker.zip", "PlayStyle",
                    configured_secrets=("synthetic-secret-marker",), translate=translate,
                )
                self.assertNotIn("synthetic-secret-marker", translated)
                self.assertIn(translate("PlayStyle: {0} sample(s).").format(20), translated)

    def test_old_and_reviewed_learning_zip_loaders_share_the_local_path_guard(self):
        for reader in (scope_module.load_local_learning_package, scope_module._load_local_learning_review):
            with self.subTest(reader=reader.__name__):
                with self.assertRaisesRegex(ValueError, "local Signal Catch ZIP"):
                    reader("//synthetic-host/share/project.zip")


    def test_scope_reading_output_panel_is_scrollable_and_has_no_duplicate_label(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)]
        labels = [node for node in calls
                  if isinstance(node.func, ast.Attribute)
                  and node.func.attr == "Label"
                  and any(keyword.arg == "textvariable"
                          and isinstance(keyword.value, ast.Name)
                          and keyword.value.id == "ai_text" for keyword in node.keywords)]
        self.assertEqual(labels, [])
        result_text = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "ai_result_text"
                    for target in node.targets)
        )
        self.assertTrue(any(
            isinstance(node, ast.Attribute) and node.attr == "Text"
            for node in ast.walk(result_text.value)
        ))
        self.assertTrue(any(
            keyword.arg == "yscrollcommand"
            for node in calls
            if isinstance(node.func, ast.Attribute) and node.func.attr == "Text"
            for keyword in node.keywords
        ))
        render = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "render_ai_result")
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "format_ai_result" for node in ast.walk(render)
        ))

    def test_ai_entry_guidance_preserves_results_and_uses_active_configuration(self):
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"sync_ai_detail", "refresh_ai_entry_guidance"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        writer, toolbar_copy = Mock(), Mock()
        detail, monitor_result, heading = object(), object(), object()
        # OpenAI-Codex_SourceCode02: pack and forget change Tk's geometry manager.
        label = Mock(winfo_manager=Mock(return_value=""))

        def set_manager(name):
            label.winfo_manager.return_value = name

        label.pack.side_effect = lambda **_options: set_manager("pack")
        label.pack_forget.side_effect = lambda: set_manager("")
        text = Mock(get=Mock(return_value=""))
        numeric = Mock(get=Mock(return_value="Original numeric history"))
        scene = Mock(get=Mock(return_value="Original scene history"))
        translate = Mock(side_effect=lambda source: "translated " + source)
        env = dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI guidance.
            ai_text=text, ai_config=None, ai_local_model_proof=None, ai_model_selection_needed=[False],
            ai_detail_text=detail, ai_result_text=monitor_result, ai_response_heading=heading,
            ai_text_mode_copy=toolbar_copy, ai_text_mode_label=label,
            language=SimpleNamespace(text=translate), replace_text_contents=writer,
            numeric_history_text=numeric, scene_category_history_text=scene,
            ai_entry_guidance=scope_module.ai_entry_guidance,
            _AI_EMPTY_DETAIL=scope_module._AI_EMPTY_DETAIL,
        )
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(path), "exec"), env)
        refresh = env["refresh_ai_entry_guidance"]
        refresh()
        self.assertTrue(writer.call_args_list[-2].args[1].startswith("translated No AI result. Configure"))
        env["ai_model_selection_needed"][0] = True
        refresh()
        self.assertTrue(writer.call_args_list[-2].args[1].startswith("translated Choose a model in Configure AI…"))
        env["ai_config"] = SimpleNamespace(provider="ollama_local", model="local-model", modality="text")
        refresh()
        self.assertTrue(writer.call_args_list[-2].args[1].startswith("translated Check the installed local list"))
        toolbar_copy.set.assert_called_with("")

        env["ai_config"] = SimpleNamespace(provider="openrouter", model="approved/model", modality="text")
        refresh()
        self.assertEqual(writer.call_args_list[-2].args, (
            detail, "translated No AI result yet. Review the current frame and confirm each request."
            "\n\nOriginal numeric history\n\nOriginal scene history",
        ))
        self.assertEqual(writer.call_args_list[-1].args, (monitor_result, writer.call_args_list[-2].args[1]))
        toolbar_copy.set.assert_called_with(
            "translated Text mode is configured. Reading an image requires Vision mode.",
        )
        label.pack.assert_called_once_with(before=heading, anchor="w", pady=(0, 4))
        self.assertEqual(label.winfo_manager(), "pack")
        from shadowplayer_worker.app import display_language

        empty_key = "No AI result yet. Review the current frame and confirm each request."
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(code=code):
                translate.side_effect = lambda english, code=code: display_language.text(english, code)
                writer.reset_mock()
                refresh()
                localized = display_language.text(empty_key, code)
                if code.startswith("zh-"):
                    self.assertNotEqual(localized, empty_key)
                expected = localized + "\n\nOriginal numeric history\n\nOriginal scene history"
                self.assertEqual([entry.args for entry in writer.call_args_list],
                                 [(detail, expected), (monitor_result, expected)])

        text.get.return_value = "Original AI result / error"
        writer.reset_mock()
        translate.reset_mock()
        env["sync_ai_detail"]()
        original = "Original AI result / error\n\nOriginal numeric history\n\nOriginal scene history"
        self.assertEqual([entry.args for entry in writer.call_args_list], [(detail, original), (monitor_result, original)])
        translate.assert_not_called()
        env["ai_config"].modality = "vision"
        writer.reset_mock()
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            translate.side_effect = lambda english, code=code: display_language.text(english, code)
            refresh()
        writer.assert_not_called()
        toolbar_copy.set.assert_called_with("")
        label.pack_forget.assert_called_once_with()
        self.assertEqual(label.winfo_manager(), "")

        env["ai_config"].modality = "text"
        refresh()
        refresh()
        self.assertEqual(label.pack.call_count, 2)
        label.pack.assert_called_with(before=heading, anchor="w", pady=(0, 4))
        self.assertEqual(label.winfo_manager(), "pack")
        label.pack_forget.assert_called_once_with()
        writer.assert_not_called()

    def test_monitor_consent_hint_uses_reserved_space_without_changing_canvas_geometry(self):
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"bind_monitor_vision_consent_slot", "update_monitor_vision_consent_hint"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        jobs = {}
        height, text, manager, locale = [1], [""], [""], ["en-US"]
        probe = Mock(winfo_reqheight=Mock(return_value=28))
        slot = Mock(winfo_width=Mock(return_value=540), cget=Mock(side_effect=lambda _key: height[0]))
        slot.configure.side_effect = lambda *, height: set_reserved_height(height)

        def set_reserved_height(value):
            height[0] = value

        def queue(callback):
            token = callback.__name__
            self.assertNotIn(token, jobs)
            jobs[token] = callback
            return token

        slot.after_idle.side_effect = queue
        slot.after_cancel.side_effect = jobs.pop
        label = Mock(winfo_manager=Mock(side_effect=lambda: manager[0]))
        label.pack.side_effect = lambda **_kwargs: manager.__setitem__(0, "pack")
        label.pack_forget.side_effect = lambda: manager.__setitem__(0, "")
        copy = SimpleNamespace(get=lambda: text[0], set=lambda value: text.__setitem__(0, value))
        captions = {"en-US": "Review the current frame for consent.", "zh-HK": "檢視目前畫面後再同意。"}
        translator = Mock(side_effect=lambda _key, code: captions[code])
        env = dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy consent guidance.
            ttk=SimpleNamespace(Label=Mock(return_value=probe)),
            monitor_ui=SimpleNamespace(text=translator), language=SimpleNamespace(current=lambda: locale[0]),
            monitor_vision_consent_copy=copy, monitor_vision_consent_label=label,
        )
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(path), "exec"), env)
        env["bind_monitor_vision_consent_slot"](slot, label, copy)
        slot.pack_propagate.assert_called_once_with(False)
        bindings = {entry.args[0]: entry.args[1] for entry in slot.bind.call_args_list}

        def settle():
            jobs.pop("prepare")()
            jobs.pop("apply_height")()

        settle()
        self.assertEqual(height[0], 28)
        self.assertEqual(text[0], "")
        probe.pack.assert_not_called()
        hint = env["update_monitor_vision_consent_hint"]
        slot.configure.reset_mock()
        hint(True)
        hint(True)
        self.assertEqual(text[0], captions["en-US"])
        label.pack.assert_called_once_with(anchor="w", fill="x")
        hint(False)
        hint(False)
        self.assertEqual(text[0], "")
        label.pack_forget.assert_called_once_with()
        self.assertEqual(jobs, {})
        slot.configure.assert_not_called()
        self.assertEqual(height[0], 28)

        slot.winfo_width.return_value = 275
        probe.winfo_reqheight.return_value = 56
        locale[0] = "zh-HK"
        hint(True)
        slot._shadowplayer_refresh_choice_labels("zh-HK")
        settle()
        self.assertEqual((text[0], height[0]), (captions["zh-HK"], 56))
        label.configure.assert_called_with(wraplength=275)
        probe.configure.assert_called_with(text=captions["zh-HK"], wraplength=275)
        slot.configure.reset_mock()
        hint(False)
        self.assertEqual(height[0], 56)
        slot.configure.assert_not_called()
        bindings["<Configure>"](None)
        stale = jobs["prepare"]
        bindings["<Destroy>"](SimpleNamespace(widget=slot))
        slot.after_cancel.assert_called_once_with("prepare")
        stale()
        self.assertEqual(jobs, {})
        label.focus_set.assert_not_called()

    def test_retained_vision_guidance_offers_monitor_without_a_rendered_photo(self):
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callback = next(node for node in main.body
                        if isinstance(node, ast.FunctionDef) and node.name == "update_ai_scope_summary")
        for label, overrides, needs_vision, should_pack in (
            ("missing render", {}, True, True),
            ("invalid source", {}, True, True),
            ("approved image", {}, False, False),
            ("live preview", {"preview_running": True}, True, False),
            ("crop in progress", {"crop_mode": True}, True, False),
            ("no frame", {"frame": None}, False, True),
        ):
            with self.subTest(label=label):
                button = Mock(winfo_manager=Mock(return_value=""))
                toolbar = object()
                env = dict(
                    AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy guidance.
                    frame=SimpleNamespace(width=480, height=300), source_rect=(0, 0, 480, 300),
                    source_size=(480, 300), source_label="Synthetic", frame_timestamp=None, photo=None,
                    mask_mode=False, crop_mode=False, active_page="ai_assist", preview_running=False,
                    vision_masks=(), signal_review_frame_fit=lambda _frame: "exact", _SIGNAL_REVIEW_CROP_GUIDANCE={},
                    ai_scope_monitor_button=button, ai_page_toolbar=toolbar, ai_scope_crop_hint=Mock(),
                    ai_scope_crop_hint_text=Mock(), optional_mask_scope_ready=lambda: False,
                    ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(), ai_scope_summary=Mock(),
                )
                env.update(overrides)
                exec(compile(ast.Module(body=[callback], type_ignores=[]), str(path), "exec"), env)
                env["update_ai_scope_summary"](vision_review_needed=needs_vision)
                if should_pack:
                    button.pack.assert_called_once_with(before=toolbar, anchor="w", pady=(0, 8))
                else:
                    button.pack.assert_not_called()
                    button.pack_forget.assert_called_once_with()
                button.invoke.assert_not_called()

    def test_first_capture_failure_recovery_belongs_to_the_same_ungranted_selection(self):
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"allow", "monitor_capture_selection_is_current", "refresh_monitor_presentation"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        allow = next(node for node in callbacks if node.name == "allow")
        allow.body = [ast.copy_location(ast.Global(names=node.names), node)
                      if isinstance(node, ast.Nonlocal) else node for node in allow.body]
        build = compile(ast.Module(body=callbacks, type_ignores=[]), str(path), "exec")
        for case in ("same selection", "other page", "different index", "replacement window", "new generation",
                     "clear incomplete", "rendering failure"):
            with self.subTest(case=case):
                selected = SimpleNamespace(size=(480, 300), title="Synthetic", pid=123)
                picker = Mock(current=Mock(return_value=0))
                panel = SimpleNamespace(update=Mock())
                env = dict(
                    frame=None, target=None, source_label=None, source_rect=None, source_size=None,
                    frame_timestamp=None, visual_scope_generation=4, visual_scope_mode=None,
                    visual_frame_id=0, visual_scope_display_geometry=None, visual_scope_time_origin=None,
                    visual_frame_captured_at_ms=None, visual_frame_captured_at_monotonic=None,
                    frame_search_page_revision=2, active_page="monitor", picker=picker, items=[selected, object()],
                    preview_running=False, monitor_capture_recovery=[None], api=object(),
                    monitor_ui=SimpleNamespace(badge_key=Mock(return_value="stopped"), text=lambda label, _code: label),
                    live_badge=Mock(), language=SimpleNamespace(current=lambda: "en-US"), monitor_guide=panel,
                    monitor_tools=Mock(), status=Mock(), monotonic=lambda: 20, show=Mock(),
                    clear_scene_history=Mock(), datetime=Mock(),
                )
                exec(build, env)

                def clear(_message="Preview cleared"):
                    env.update(frame=None, target=None, visual_scope_mode=None,
                               visual_scope_generation=env["visual_scope_generation"] + 1)
                    env["refresh_monitor_presentation"]()
                    return case != "clear incomplete"

                def capture(_api, target, *, on_captured):
                    self.assertIs(target, selected)
                    if case == "other page":
                        env.update(active_page="ai_assist", frame_search_page_revision=3)
                    elif case == "different index":
                        picker.current.return_value = 1
                    elif case == "replacement window":
                        env["items"][0] = object()
                    elif case == "new generation":
                        env["visual_scope_generation"] += 1
                    elif case == "rendering failure":
                        on_captured()
                        return Mock()
                    raise OSError("synthetic capture failure")

                env["clear"] = Mock(side_effect=clear)
                env["snapshot"] = Mock(side_effect=capture)
                if case == "rendering failure":
                    env["show"].side_effect = RuntimeError("synthetic rendering failure")
                env["allow"]()
                env["snapshot"].assert_called_once()
                self.assertIsNone(env["target"])
                self.assertIsNone(env["frame"])
                seen = [entry.kwargs["recovery"] for entry in panel.update.call_args_list]
                self.assertEqual([reason for reason in seen if reason is not None],
                                 ["capture_failed"] if case == "same selection" else [])
                if case == "same selection":
                    clear("refresh or revoke")
                    self.assertIsNone(env["monitor_capture_recovery"][0])
                    self.assertIsNone(panel.update.call_args.kwargs["recovery"])

    def test_learning_page_and_teach_embed_show_quality_summary(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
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
        teach_options = next(
            node.value for node in ast.walk(main)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "teach_options"
                    for target in node.targets)
        )
        self.assertTrue(any(
            isinstance(key, ast.Constant) and key.value == "quality_changed"
            and isinstance(value, ast.Name) and value.id == "game_quality_changed"
            for key, value in zip(teach_options.keys, teach_options.values)
        ))

    def test_shared_policy_readiness_refresh_does_not_replace_or_stop_same_instance(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        apply = nested["apply_selected_imitation_policy"]
        identity_branch = next(node for node in ast.walk(apply)
                               if isinstance(node, ast.If)
                               and isinstance(node.test, ast.Compare)
                               and isinstance(node.test.left, ast.Attribute)
                               and node.test.left.attr == "policy"
                               and any(isinstance(part, ast.Name)
                                       and part.id == "candidate" for part in node.test.comparators))
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "refresh_policy_state"
            for node in ast.walk(identity_branch)
        ))
        self.assertFalse(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "stop"
            for node in ast.walk(identity_branch)
        ))
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "apply_selected_imitation_policy"
            for node in ast.walk(nested["game_policy_changed"])
        ))

    def test_ai_retraction_cancel_precedes_all_review_model_mutation(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        remove = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "remove_reviewed_examples")
        confirm_line = min(node.lineno for node in ast.walk(remove)
                           if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Attribute)
                           and node.func.attr == "askokcancel")
        install_line = min(node.lineno for node in ast.walk(remove)
                           if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                           and node.func.id == "install_prepared_learning_state")
        self.assertLess(confirm_line, install_line)
        install = next(node for node in ast.walk(main)
                       if isinstance(node, ast.FunctionDef)
                       and node.name == "install_prepared_learning_state")
        publish = next(node for node in ast.walk(install)
                       if isinstance(node, ast.FunctionDef) and node.name == "publish")
        self.assertTrue(any(isinstance(node, ast.Assign) for node in ast.walk(publish)))
        self.assertIn("empty, untrained state", source_path.read_text(encoding="utf-8"))

    def test_non_gui_shell_wires_routes_home_sections_and_settings_return(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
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

        shell_call = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "DesktopShell"
        )
        section_loop = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.For)
            and isinstance(node.iter, ast.Name)
            and node.iter.id == "HOME_SECTION_LABELS"
        )
        self.assertIn("show_page", calls_in(shell_call))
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

    def test_settings_delegates_positioning_after_setting_its_owner(self):
        # OpenAI-Codex_SourceCode01: execute the real dialog setup without constructing Tk widgets.
        path = Path(scope_module.__file__)
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        settings = next(node for node in main.body
                        if isinstance(node, ast.FunctionDef) and node.name == "open_settings")
        panel_index = next(
            index for index, node in enumerate(settings.body) if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "panel" for target in node.targets)
        )
        settings.body = settings.body[:panel_index]
        setup = compile(ast.Module(body=[settings], type_ignores=[]), str(path), "exec")

        for linux_api in (None, object()):
            with self.subTest(has_linux_backend=linux_api is not None):
                root, dialog = object(), Mock()
                place = Mock()
                events = Mock()
                events.attach_mock(dialog.transient, "transient")
                events.attach_mock(place, "placement")
                events.attach_mock(dialog.resizable, "resizable")
                tk = SimpleNamespace(Toplevel=Mock(return_value=dialog))
                namespace = dict(root=root, linux_api=linux_api, tk=tk)
                placement_module = SimpleNamespace(configure_settings_dialog=place)
                with patch.dict(sys.modules, {"shadowplayer_worker.app.window_placement": placement_module}):
                    exec(setup, namespace)
                    namespace["open_settings"]()
                tk.Toplevel.assert_called_once_with(root)
                dialog.transient.assert_called_once_with(root)
                place.assert_called_once_with(root, dialog, linux_api=linux_api)
                dialog.resizable.assert_called_once_with(True, True)
                self.assertEqual([event[0] for event in events.mock_calls],
                                 ["transient", "placement", "resizable"])
                dialog.geometry.assert_not_called()
                dialog.minsize.assert_not_called()

    def test_imitation_layout_stacks_and_restores_from_actual_content_width(self):
        # OpenAI-Codex_SourceCode05
        source = Path(scope_module.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        callback = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "reflow_imitate_layout")
        layout = Mock()
        game = Mock()
        policy = Mock()
        game.winfo_reqwidth.return_value = 544
        policy.winfo_reqwidth.return_value = 220
        strategy_buttons = Mock()
        strategy_buttons.winfo_reqwidth.return_value = 160
        env = dict(
            imitate_layout=layout, imitate_game_scroll_host=game,
            source_policy_scroll_host=policy, imitate_column_widths=[(0, 0)],
            imitate_game_vertical_scroll=SimpleNamespace(winfo_reqwidth=lambda: 16),
            source_policy_scrollbar=SimpleNamespace(winfo_reqwidth=lambda: 16),
            scroll_focus_inset=2,
            source_policy_actions=SimpleNamespace(winfo_reqwidth=lambda: 160),
            strategy_buttons=strategy_buttons,
        )
        exec(compile(ast.Module(body=[callback], type_ignores=[]), str(source), "exec"), env)
        resize = env[callback.name]
        resize(SimpleNamespace(widget=layout, width=772))
        policy.grid_configure.assert_called_once_with(row=0, column=1, pady=0)
        game.grid_configure.assert_called_once_with(padx=(0, 8))
        resize(SimpleNamespace(widget=layout, width=720))
        policy.grid_configure.assert_called_with(row=1, column=0, pady=(8, 0))
        game.grid_configure.assert_called_with(padx=0)
        layout.columnconfigure.assert_any_call(0, weight=1, minsize=0)
        self.assertEqual(policy.grid_configure.call_count, 2)
        resize(SimpleNamespace(widget=layout, width=600))
        resize(SimpleNamespace(widget=object(), width=900))
        self.assertEqual(policy.grid_configure.call_count, 2)
        resize(SimpleNamespace(widget=layout, width=900))
        policy.grid_configure.assert_called_with(row=0, column=1, pady=0)
        strategy_buttons.winfo_reqwidth.return_value = 380
        layout.winfo_width.return_value = 900
        resize()
        policy.grid_configure.assert_called_with(row=1, column=0, pady=(8, 0))
        strategy_buttons.winfo_reqwidth.return_value = 160
        game.winfo_reqwidth.return_value = 490
        env["imitate_game_vertical_scroll"].winfo_reqwidth = lambda: 24
        stacked_calls = policy.grid_configure.call_count
        resize(SimpleNamespace(widget=layout, width=734))
        self.assertEqual(policy.grid_configure.call_count, stacked_calls)
        resize(SimpleNamespace(widget=layout, width=736))
        policy.grid_configure.assert_called_with(row=0, column=1, pady=0)

    def test_visual_project_header_reflows_without_moving_focus_or_recreating_controls(self):
        # OpenAI-Codex_SourceCode01
        module = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        fn = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                  and node.name == "bind_visual_project_header")
        jobs = {}
        header = Mock(winfo_width=Mock(return_value=250))
        label = Mock(winfo_reqwidth=Mock(return_value=140))
        picker = Mock(winfo_reqwidth=Mock(return_value=250))
        action_row = Mock()
        actions = (Mock(), Mock(), Mock())

        def enqueue(callback):
            self.assertNotIn("layout", jobs)
            jobs["layout"] = callback
            return "layout"

        header.after_idle.side_effect = enqueue
        header.after_cancel.side_effect = jobs.pop
        bind_action_row = Mock()
        env = dict(bind_learning_export_row=bind_action_row)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "<visual project header>", "exec"), env)
        env[fn.name](header, label, picker, action_row, actions)
        self.assertEqual(bind_action_row.call_args.args, (action_row, actions))
        reported_width = bind_action_row.call_args.kwargs["on_requested_width"]
        bindings = {entry.args[0]: entry.args[1] for entry in header.bind.call_args_list}

        def resize(width):
            header.winfo_width.return_value = width
            bindings["<Configure>"](None)
            jobs.pop("layout")()

        reported_width(430)
        self.assertEqual(header.after_idle.call_count, 1)
        jobs.pop("layout")()
        picker.grid.assert_called_once_with(row=1, column=0, columnspan=3, sticky="ew", pady=(2, 0))
        action_row.grid.assert_called_once_with(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 0))

        resize(800)
        picker.grid_configure.assert_called_with(row=0, column=1, columnspan=1, padx=(8, 0), pady=0)
        action_row.grid_configure.assert_called_with(row=1, column=0, columnspan=3, padx=0, pady=(4, 0))
        resize(900)
        action_row.grid_configure.assert_called_with(row=0, column=2, columnspan=1, padx=(8, 0), pady=0)
        header.columnconfigure.assert_called_with(2, minsize=438)

        # Longer translated action captions trigger a wrap without resizing the header.
        reported_width(520)
        jobs.pop("layout")()
        action_row.grid_configure.assert_called_with(row=1, column=0, columnspan=3, padx=0, pady=(4, 0))
        header.columnconfigure.assert_called_with(2, minsize=0)
        reported_width(440)
        jobs.pop("layout")()
        action_row.grid_configure.assert_called_with(row=0, column=2, columnspan=1, padx=(8, 0), pady=0)
        reported_width(449)
        jobs.pop("layout")()
        header.columnconfigure.assert_called_with(2, minsize=457)

        # Larger requested sizes at a new scale stack the label and the full-width picker.
        label.winfo_reqwidth.return_value = 190
        picker.winfo_reqwidth.return_value = 410
        header.winfo_width.return_value = 520
        bindings["<<ThemeChanged>>"](None)
        jobs.pop("layout")()
        picker.grid_configure.assert_called_with(row=1, column=0, columnspan=3, padx=0, pady=(2, 0))
        action_row.grid_configure.assert_called_with(row=2, column=0, columnspan=3, padx=0, pady=(4, 0))
        resize(1200)
        action_row.grid_configure.assert_called_with(row=0, column=2, columnspan=1, padx=(8, 0), pady=0)
        header._shadowplayer_refresh_choice_labels("en-GB")
        stale = jobs["layout"]
        bindings["<Destroy>"](SimpleNamespace(widget=header))
        header.after_cancel.assert_called_once_with("layout")
        placements = picker.grid_configure.call_count
        stale()
        self.assertEqual(picker.grid_configure.call_count, placements)
        for control in (picker, *actions):
            control.focus_set.assert_not_called()
            control.invoke.assert_not_called()
            control.set.assert_not_called()

    def test_visual_project_header_keeps_the_readonly_source_and_privacy_first_controls(self):
        # OpenAI-Codex_SourceCode01
        path = Path(scope_module.__file__)
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = {
            target.id: node.value for node in main.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
            for target in node.targets if isinstance(target, ast.Name)
        }
        privacy = {item.arg: ast.unparse(item.value) for item in calls["learning_privacy_button"].keywords}
        self.assertEqual(privacy["takefocus"], "True")
        self.assertEqual(privacy["command"], "lambda: open_about()")
        picker = calls["visual_project_combo"]
        self.assertEqual(ast.unparse(picker.args[0]), "visual_project_header")
        config = {item.arg: ast.unparse(item.value) for item in picker.keywords}
        self.assertEqual(config["state"], "'readonly'")
        self.assertEqual(config["textvariable"], "visual_project_var")
        self.assertEqual(config["values"], "tuple(visual_projects)")
        self.assertEqual(ast.unparse(calls["load_visual_rows_button"].keywords[-1].value),
                         "load_visual_rows_from_tab")

    def test_learning_export_rows_fit_the_viewport_without_rebuilding_controls(self):
        # OpenAI-Codex_SourceCode05
        from shadowplayer_worker.app.desktop_shell import wrap_display_text

        source = Path(scope_module.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        fn = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "bind_learning_export_row")
        width, idle = [270], {}
        translations = {}
        row = Mock()
        row.winfo_width.side_effect = lambda: width[0]
        row.tk.call.side_effect = lambda _font, _measure, _family, text: len(text) * 12
        row.after_idle.side_effect = lambda action: idle.setdefault("idle", action) and "idle"
        row.after_cancel.side_effect = idle.pop

        class Display:
            def __init__(self, *, master, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        def button(label):
            control = Mock()
            control.cget.side_effect = lambda key: label if key == "text" else ""
            control.winfo_class.return_value = "TButton"
            control.winfo_reqwidth.side_effect = lambda: 32 + 12 * max(
                map(len, control.configure.call_args.kwargs["textvariable"].get().split("\n"))
            )
            return control

        env = dict(
            tk=SimpleNamespace(StringVar=Display),
            ttk=SimpleNamespace(Style=lambda _row: Mock(lookup=Mock(return_value="LargeFont"))),
            language=SimpleNamespace(text=lambda source: translations.get(source, source)),
            wrap_display_text=wrap_display_text,
        )
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), env)
        load, export = button("Load local learning ZIP…"), button("Export selected…")
        requested_widths = []
        env[fn.name](row, (load, export), on_requested_width=requested_widths.append)
        config = dict((args[0], args[1]) for args, _ in row.bind.call_args_list)
        config["<Configure>"](None)
        row.after_idle.assert_called_once()
        idle.pop("idle")()
        export.grid_configure.assert_called_once_with(row=1, column=0, padx=0)
        self.assertIn("\n", load.configure.call_args.kwargs["textvariable"].get())
        self.assertNotIn("\n", export.configure.call_args.kwargs["textvariable"].get())
        self.assertEqual(requested_widths[-1], 2 * 32 + 10 + 12 * (
            len("Load local learning ZIP…") + len("Export selected…")
        ))
        intrinsic_width = requested_widths[-1]

        width[0] = 740
        config["<Configure>"](None)
        idle.pop("idle")()
        export.grid_configure.assert_called_with(row=0, column=1, padx=(10, 0))
        self.assertEqual(load.configure.call_args.kwargs["textvariable"].get(), "Load local learning ZIP…")
        self.assertEqual(requested_widths[-1], intrinsic_width)
        # A locale change can alter the requested widths without resizing the window.
        translations["Load local learning ZIP…"] = "Load " + "a local learning archive " * 3
        row._shadowplayer_refresh_choice_labels("en-GB")
        idle.pop("idle")()
        export.grid_configure.assert_called_with(row=1, column=0, padx=0)
        width[0] = 800
        config["<Configure>"](None)
        config["<Destroy>"](SimpleNamespace(widget=row))
        row.after_cancel.assert_called_once_with("idle")
        for control in (load, export):
            control.grid.assert_called_once()
            control.configure.assert_called_once()
            control.focus_set.assert_not_called()
            control.grid_remove.assert_not_called()

    def test_home_legal_links_reflow_in_order_and_follow_keyboard_focus(self):
        # OpenAI-Codex_SourceCode03: use the production footer, layout, and focus route.
        from shadowplayer_worker.app import desktop_shell, display_language
        from shadowplayer_worker.privacy.privacy_notice import LEGAL_LINKS

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")

        def assignment_index(name):
            return next(index for index, node in enumerate(main.body)
                        if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == name
                                for target in node.targets))

        footer = main.body[assignment_index("home_footer"):assignment_index("monitor_scroll_shell")]
        layout = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                      and node.name == "bind_learning_export_row")
        connect = next(node for node in main.body if isinstance(node, ast.Expr)
                       and ast.unparse(node.value)
                       == "bind_learning_export_row(home_legal_actions, home_legal_buttons)")
        code = compile(ast.Module(body=[layout, *footer, connect], type_ignores=[]), str(source), "exec")

        class LabelValue:
            def __init__(self, *, master, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        def widget(parent, **options):
            control = Mock(master=parent)
            control.tk.call.side_effect = lambda _font, _measure, _family, text: len(text) * 24
            control.cget.side_effect = lambda name: options.get(name, "")
            control.winfo_class.return_value = "TButton"
            control.winfo_reqwidth.side_effect = lambda: 56 + 24 * max(
                map(len, options["textvariable"].get().split("\n"))
            )
            control.configure.side_effect = lambda **updates: options.update(updates)
            return control

        for locale in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(locale=locale):
                viewport = object.__new__(desktop_shell._ScrollPage)
                viewport.canvas, viewport.content = Mock(), Mock()
                viewport.content.master = viewport.canvas
                home_shell = Mock(master=viewport.content)
                heading = Mock(side_effect=widget)
                open_link = Mock()
                env = dict(
                    home_shell=home_shell, open_external=open_link, LEGAL_LINKS=LEGAL_LINKS,
                    tk=SimpleNamespace(StringVar=LabelValue),
                    ttk=SimpleNamespace(Frame=widget, Label=heading, Button=widget,
                                        Style=lambda _row: Mock(lookup=Mock(return_value="LargeFont"))),
                    language=SimpleNamespace(text=lambda label: display_language.text(label, locale)),
                    wrap_display_text=desktop_shell.wrap_display_text,
                )
                exec(code, env)
                row, buttons = env["home_legal_actions"], env["home_legal_buttons"]
                self.assertEqual(len(buttons), len(LEGAL_LINKS))
                heading.assert_called_once_with(env["home_footer"], text="Terms and policies",
                                                style="Section.TLabel", wraplength=680, justify="left")
                self.assertEqual([button.cget("text") for button in buttons],
                                 [label for label, _ in LEGAL_LINKS])
                self.assertTrue(all(button.cget("takefocus") is True for button in buttons))

                configure_row = next(args[1] for args, _ in row.bind.call_args_list
                                     if args[0] == "<Configure>")

                def arrange(width):
                    row.winfo_width.return_value = width
                    configure_row(SimpleNamespace(widget=row, width=width))
                    row.after_idle.call_args.args[0]()

                arrange(110)
                for index, (button, (label, _)) in enumerate(zip(buttons, LEGAL_LINKS, strict=True)):
                    button.grid_configure.assert_called_with(row=index, column=0, padx=0)
                    visible = button.cget("textvariable").get()
                    self.assertEqual("".join(visible.split()), "".join(display_language.text(label, locale).split()))
                    self.assertLessEqual(button.winfo_reqwidth(), 110)

                shell = object.__new__(desktop_shell.DesktopShell)
                shell._active, shell._nav_content = "home", Mock(master=None)
                shell._scroll_pages = {"home": viewport}
                canvas = viewport.canvas
                canvas.master = None
                canvas.bbox.return_value = (0, 0, 110, 640)
                canvas.canvasx.return_value = canvas.canvasy.return_value = 0
                canvas.winfo_rootx.return_value = canvas.winfo_rooty.return_value = 0
                canvas.winfo_width.return_value, canvas.winfo_height.return_value = 110, 160
                last = buttons[-1]
                last.winfo_ismapped.return_value = True
                last.winfo_rootx.return_value, last.winfo_rooty.return_value = 0, 400
                last.winfo_width.return_value, last.winfo_height.return_value = 110, 48
                shell._on_focus(SimpleNamespace(widget=last))
                canvas.yview_moveto.assert_called_once_with(288 / 640)
                canvas.xview_moveto.assert_not_called()
                open_link.assert_not_called()

                arrange(1600)
                for index, (button, (label, url)) in enumerate(zip(buttons, LEGAL_LINKS, strict=True)):
                    self.assertEqual(button.grid_configure.call_args.kwargs["row"], 0)
                    self.assertEqual(button.grid_configure.call_args.kwargs["column"], index)
                    self.assertEqual(button.cget("textvariable").get(), display_language.text(label, locale))
                    open_link.reset_mock()
                    button.cget("command")()
                    open_link.assert_called_once_with(url)
                    button.grid.assert_called_once()
                    button.focus_set.assert_not_called()

    def test_zip_result_reaches_the_feedback_next_to_export_controls(self):
        # OpenAI-Codex_SourceCode05
        from hashlib import sha256
        from textwrap import indent
        from shadowplayer_worker.app import display_language

        source = Path(scope_module.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        nodes = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        export = nodes["export_selected"]
        export.decorator_list = []
        compiled = compile(
            "def make_export():\n    model_source = None\n"
            + indent(ast.unparse(export), "    ") + "\n    return export_selected\n"
            + ast.unparse(nodes["report_learning_zip_export"]) + "\n",
            str(source), "exec",
        )
        text = ast.unparse(nodes["main"])
        self.assertEqual(text.count("export_selected(report=report_learning_zip_export)"), 2)
        self.assertIn("export_visual_project(report=report_visual_zip_export)", text)
        self.assertEqual(text.count("textvariable=learning_zip_export_status"), 2)
        self.assertIn("textvariable=visual_zip_export_status", text)
        data = b"reviewed synthetic bytes"
        plan = SimpleNamespace(data=data, size_bytes=len(data), sha256=sha256(data).hexdigest())
        option_off = SimpleNamespace(get=lambda: False)

        with tempfile.TemporaryDirectory() as directory:
            destination = str(Path(directory) / "selected.zip")
            cases = (
                (False, True, "verified", "Export could not start. No files were saved.", 0),
                (True, False, "verified", "Export cancelled. No files were saved.", 0),
                (True, True, "mismatch", "its output did not match the reviewed bytes", 1),
                (True, True, "unreadable", "its output could not be read back", 1),
                (True, True, "stale", "learning data changed during writing", 1),
                (True, True, "verified", "Saved new learning ZIP.", 1),
            )
            for ready, confirmed, readback, expected, writes in cases:
                with self.subTest(expected=expected):
                    local, global_status, save, recent = Mock(), Mock(), Mock(), Mock()
                    row = SimpleNamespace(confirmed_label="example")
                    included, unselected = object(), object()
                    remember = Mock()
                    current = Mock(return_value=True)

                    def readback_result(*_args):
                        if readback == "stale":
                            current.return_value = False
                            return "verified"
                        return readback

                    env = dict(
                        status=global_status, learning_zip_export_status=local,
                        visual_project_export_snapshot=lambda *_: (("Example", (row,)),),
                        visual_projects={"Example": included, "Unselected": unselected},
                        visual_export_tree=None, export_training=option_off,
                        export_model=option_off, export_review_provenance=option_off, export_log=option_off,
                        capture_export_context=lambda **_: object(), model=None,
                        prepare_learning_file_dialog=lambda: ready, export_context_is_current=current,
                        prepare_learning_bundle_preview=lambda *_args, **_kwargs: plan,
                        format_visual_bundle_preview=lambda *_args, **_kwargs: "Reviewed ZIP",
                        current_configured_secrets=tuple, _contains_configured_secret=lambda *_: False,
                        learning_zip_preview_details=lambda *_args, **_kwargs: ("Review", "Hash"),
                        confirm_scrolled_preview=lambda *_args, **_kwargs: confirmed,
                        zip_preview_label=lambda message: message,
                        zip_preview_translator=lambda: lambda template: template,
                        filedialog=SimpleNamespace(asksaveasfilename=lambda **_: destination),
                        root=None, tk=None, ttk=None, save_package_preview=save,
                        verify_exported_bytes=readback_result, record_recent_project=recent,
                        remember_exported_visual_projects=remember, update_ai_buttons=Mock(),
                    )
                    exec(compiled, env)
                    env["make_export"]()(report=env["report_learning_zip_export"])
                    local.set.assert_called_once()
                    global_status.set.assert_called_once_with(local.set.call_args.args[0])
                    self.assertIn(expected, local.set.call_args.args[0])
                    self.assertEqual(save.call_count, writes)
                    self.assertEqual(recent.call_count, int(ready and confirmed and readback == "verified"))
                    if ready and confirmed and readback == "verified":
                        remember.assert_called_once_with((included,), data)
                    else:
                        remember.assert_not_called()

            # The log-only path asks with translated captions and opaque file facts.
            log_destination = Path(directory) / "colour {0} 審核.json"
            log_bytes = b'{"synthetic":true}'
            digest = sha256(log_bytes).hexdigest()
            native_dialog = Mock(return_value=False)
            raw_model_write = Mock()
            log_write = Mock()
            for locale in display_language.LANGUAGE_NAMES:
                with self.subTest(log_locale=locale):
                    native_dialog.reset_mock()

                    def translate(template):
                        self.assertNotIn(log_destination.name, template)
                        self.assertNotIn(digest, template)
                        return display_language.text(template, locale)

                    status = Mock()
                    root = object()
                    log_capture = Mock(return_value=log_bytes)
                    env = dict(
                        status=status, visual_project_export_snapshot=lambda *_: (),
                        visual_projects={}, visual_export_tree=None, export_training=option_off,
                        export_model=option_off, export_review_provenance=option_off,
                        export_log=SimpleNamespace(get=lambda: True), model=None,
                        capture_export_context=lambda **_: object(),
                        prepare_learning_file_dialog=lambda: True, export_context_is_current=lambda *_: True,
                        current_configured_secrets=tuple, log_lines=("synthetic event",),
                        ai_reviews=SimpleNamespace(records=()), prepare_monitor_log_bytes=log_capture,
                        root=root, filedialog=SimpleNamespace(asksaveasfilename=Mock(return_value=str(log_destination))),
                        zip_preview_translator=lambda: translate,
                        native_messagebox=SimpleNamespace(askokcancel=native_dialog, CANCEL="cancel"),
                        messagebox=SimpleNamespace(askokcancel=Mock(side_effect=AssertionError)),
                        save_package_preview=raw_model_write, write_verified_exclusive=log_write,
                    )
                    exec(compiled, env)
                    env["make_export"]()()
                    native_dialog.assert_called_once()
                    title, summary = native_dialog.call_args.args
                    self.assertEqual(title, translate("Review local export"))
                    self.assertIn(log_destination.name, summary)
                    self.assertIn(translate(
                        "Save only the separate local operation/review log (.json)? It may contain timestamps, "
                        "status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing."
                    ), summary)
                    self.assertIn(digest, summary)
                    self.assertEqual(native_dialog.call_args.kwargs, {"parent": root, "default": "cancel"})
                    log_capture.assert_called_once_with(("synthetic event",), (), configured_secrets=())
                    env["messagebox"].askokcancel.assert_not_called()
                    raw_model_write.assert_not_called()
                    log_write.assert_not_called()
                    self.assertFalse(log_destination.exists())
                    self.assertEqual(status.set.call_args.args[0], "Export cancelled. No files were saved.")

    def test_startup_update_waits_for_an_idle_visible_home_window(self):
        # OpenAI-Codex_SourceCode05
        source = Path(scope_module.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        fn = next(node for node in main.body
                  if isinstance(node, ast.FunctionDef) and node.name == "can_present_startup_update")
        startup = next(node for node in ast.walk(main) if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name) and node.func.id == "start_update_check")
        self.assertEqual(next(kw.value.id for kw in startup.keywords if kw.arg == "can_present"), fn.name)
        self.assertIs(next(kw.value.value for kw in startup.keywords if kw.arg == "language"), None)
        root = Mock()
        root.winfo_toplevel.return_value = root
        root.winfo_exists.return_value = True
        root.winfo_viewable.return_value = True
        root.state.return_value = "normal"
        root.grab_current.return_value = None
        root.focus_displayof.return_value = root
        body, dialog = Mock(), Mock()
        body.winfo_toplevel.return_value = root
        dialog.winfo_toplevel.return_value = dialog
        dialog.winfo_viewable.return_value = False
        root.winfo_children.return_value = [body]
        body.winfo_children.return_value = [dialog]
        env = dict(root=root, tk=SimpleNamespace(TclError=RuntimeError),
                   active_page="home", frame_search_shutdown=False)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), env)
        can_present = env[fn.name]
        self.assertIs(can_present(), True)

        for page in ("teach", "imitate", "monitor", "learning_data", "ai_assist"):
            with self.subTest(page=page):
                env["active_page"] = page
                root.winfo_exists.reset_mock()
                self.assertIs(can_present(), False)
                root.winfo_exists.assert_not_called()
        env["active_page"] = "home"
        env["frame_search_shutdown"] = True
        self.assertIs(can_present(), False)
        env["frame_search_shutdown"] = False

        for mock, blocked, ready in (
            (root.winfo_exists, False, True),
            (root.winfo_viewable, False, True),
            (root.state, "iconic", "zoomed"),
            (root.grab_current, dialog, None),
            (root.focus_displayof, None, root),
            (root.focus_displayof, dialog, root),
            (dialog.winfo_viewable, True, False),
        ):
            with self.subTest(blocked=blocked):
                mock.return_value = blocked
                self.assertIs(can_present(), False)
                mock.return_value = ready
                self.assertIs(can_present(), True)
        root.focus_displayof.side_effect = KeyError("closed widget")
        self.assertIs(can_present(), False)
        root.focus_displayof.side_effect = RuntimeError("closed window")
        self.assertIs(can_present(), False)

    def test_home_learning_routes_are_navigation_only_and_revalidated(self):
        # OpenAI-Codex_SourceCode05: exercise the actual route and click callback without Tk.
        from shadowplayer_worker.app import display_language
        from types import SimpleNamespace

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"home_learning_route", "follow_home_learning_guide", "refresh_home_primary_action",
                 "training_guide_focus_target", "follow_training_guide"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in callbacks}, names)
        guide, button, text = Mock(), Mock(), Mock()
        strategy = SimpleNamespace(get=lambda: "PlayStyle")
        env = dict(vars(scope_module), active_page="home", home_current_section=["overview"],
                   home_action_route=[None], imitation_strategy=strategy, temporal_runtime_policy=None, pending_teach_outcome=None,
                   model=SimpleNamespace(sample_count=0, ready=False), home_monitor_button=button,
                   home_primary_action_text=text, follow_training_guide=guide, root=SimpleNamespace(),
                   _untrained_playstyle_at_capacity=scope_module._untrained_playstyle_at_capacity,
                   temporal_strategy_button=object(), playstyle_strategy_button=object(),
                   learning_content="workspace", learning_tabs=SimpleNamespace(select=lambda: "workspace"),
                   learning_load_button=object(), review_tree=Mock())
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(source), "exec"), env)
        # Keep the real guide for stale-request checks and the spy for button navigation.
        real_guide = env["follow_training_guide"]
        env["follow_training_guide"] = guide
        translations = {
            "Try Signal Catch": ("Try Signal Catch", "Try Signal Catch", "試玩 Signal Catch", "試玩 Signal Catch", "试用 Signal Catch"),
            "Open Teach": ("Open Teach", "Open Teach", "開啟示範教學", "開啟示範教學", "打开示范教学"),
            "Open Imitate": ("Open Imitate", "Open Imitate", "開啟模仿", "開啟模仿", "打开模仿"),
            "Open Learning data": ("Open Learning data", "Open Learning data", "開啟學習資料", "開啟學習資料", "打开学习数据"),
        }
        cases = (
            (0, False, False, "PlayStyle", False, "Try Signal Catch", "teach", None),
            (11, False, False, "PlayStyle", False, "Open Teach", "teach", None),
            (11, False, True, "PlayStyle", False, "Open Teach", "teach", None),
            (scope_module.PlayStyle.CAPACITY, False, False, "PlayStyle", False,
             "Open Learning data", "learning_data", "review_examples"),
            (12, True, False, "PlayStyle", False, "Open Imitate", "imitate", "imitate_strategy"),
            (12, True, False, "Temporal", False, "Open Learning data", "learning_data", "load_model"),
            (12, True, False, "Temporal", True, "Open Imitate", "imitate", "imitate_strategy"),
            (0, False, False, "PlayStyle", False, "Try Signal Catch", "teach", None),
        )
        for count, ready, pending, selected, temporal_ready, label, page, intent in cases:
            with self.subTest(count=count, pending=pending, selected=selected, temporal_ready=temporal_ready):
                env.update(model=SimpleNamespace(sample_count=count, ready=ready),
                           pending_teach_outcome=object() if pending else None,
                           temporal_runtime_policy=object() if temporal_ready else None)
                strategy.get = lambda: selected
                guide.reset_mock()
                env["refresh_home_primary_action"]()
                text.set.assert_called_with(label)
                for code, expected in zip(("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"), translations[label], strict=True):
                    self.assertEqual(display_language.text(label, code), expected)
                guide.assert_not_called()
                button.configure.call_args.kwargs["command"]()
                if intent is None:
                    guide.assert_called_once_with("home", page)
                else:
                    guide.assert_called_once_with("home", page, guide_intent=intent)
                self.assertEqual(strategy.get(), selected)
        guide.reset_mock()
        env["model"] = SimpleNamespace(sample_count=12, ready=True)
        env["follow_home_learning_guide"]()
        guide.assert_not_called()
        text.set.assert_called_with("Open Imitate")
        env.update(model=SimpleNamespace(sample_count=0, ready=False))
        env["refresh_home_primary_action"]()
        env["home_current_section"][0] = "learning"
        guide.reset_mock()
        env["follow_home_learning_guide"]()
        guide.assert_not_called()
        env["home_current_section"][0] = "overview"
        real_guide("home", "learning_data", guide_intent="review_examples")
        self.assertEqual(env["root"]._shadowplayer_guide_outcome, "NOT_CURRENT")
        self.assertIs(env["training_guide_focus_target"]("imitate", source_page="home", intent="imitate_strategy"),
                      env["playstyle_strategy_button"])
        self.assertIs(env["training_guide_focus_target"]("learning_data", source_page="home", intent="load_model"),
                      env["learning_load_button"])

    def test_teach_open_imitate_reveals_current_strategy_without_starting(self):
        # OpenAI-Codex_SourceCode05: only the explicit Teach link may hand off focus.
        import tkinter as tk
        from types import SimpleNamespace

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"training_guide_focus_target", "follow_training_guide", "update_imitation_strategy_controls"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in callbacks}, names)
        root = Mock(name="root")
        root.winfo_viewable.return_value = 1
        root.grab_current.return_value = None
        root.tk.splitlist.return_value = (str(root),)
        nav, toggle, source_focus = Mock(), Mock(), Mock()
        for control in (nav, toggle, source_focus):
            control.winfo_toplevel.return_value = root
            control.winfo_viewable.return_value = 1
        playstyle, temporal = Mock(), Mock()
        for control in (playstyle, temporal):
            control.winfo_toplevel.return_value = root
            control.winfo_exists.return_value = 1
            control.winfo_class.return_value = "TRadiobutton"
            control.instate.return_value = True
        viewport, schedule, policy_reveal = Mock(), Mock(), Mock()
        shell = SimpleNamespace(nav_buttons={"imitate": nav}, _nav_toggle=toggle, _nav_visible=True,
                                _scroll_pages={"imitate": viewport})
        selected = ["PlayStyle"]
        env = dict(vars(scope_module), root=root, tk=tk, desktop_shell=shell,
                   frame_search_shutdown=False, close_confirmation_active=[False], numeric_selection_epoch=[0],
                   _schedule_training_guide_focus=schedule, reveal_source_policy_focus=policy_reveal,
                   teach_round_active=False, teach_round_busy=False, teach_round_revision=1, teach_round_serial=1,
                   model=SimpleNamespace(sample_count=12, ready=True), pending_teach_outcome=None,
                   temporal_runtime_policy=object(), imitation_strategy=SimpleNamespace(get=lambda: selected[0]),
                   playstyle_strategy_button=playstyle, temporal_strategy_button=temporal,
                   imitate_strategy_focus_epoch=[0], temporal_policy=object(), practice_window=None,
                   refresh_imitation_guidance=Mock(), language=SimpleNamespace(current=lambda: "en-US"))
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(source), "exec"), env)
        for strategy, target in (("PlayStyle", playstyle), ("Temporal", temporal)):
            with self.subTest(strategy=strategy):
                selected[0] = strategy
                schedule.reset_mock()
                viewport.reset_mock()
                policy_reveal.reset_mock()
                env.update(active_page="teach", frame_search_page_revision=4)
                root.focus_displayof.return_value = source_focus

                def navigate():
                    env.update(active_page="imitate", frame_search_page_revision=5)
                    root.focus_displayof.return_value = nav

                env["follow_training_guide"]("teach", "imitate", navigate=navigate)
                schedule.assert_called_once()
                args, kwargs = schedule.call_args
                self.assertIs(args[1], target)
                self.assertTrue(kwargs["is_current"]())
                kwargs["reveal"](target, current=kwargs["is_current"])
                viewport.reveal.assert_called_once_with(target)
                policy_reveal.assert_called_once_with(None, focused=target)
                selected[0] = "Temporal" if strategy == "PlayStyle" else "PlayStyle"
                self.assertFalse(kwargs["is_current"]())
                selected[0] = strategy
                root.grab_current.return_value = object()
                self.assertFalse(kwargs["is_current"]())
                root.grab_current.return_value = None
                target.invoke.assert_not_called()
                target.focus_set.assert_not_called()

        # OpenAI-Codex_SourceCode05: availability changes invalidate the original handoff.
        enabled = {playstyle: True, temporal: True}
        for control in (playstyle, temporal):
            control.instate.side_effect = lambda _spec, control=control: enabled[control]
            control.configure.side_effect = lambda *, state, control=control: enabled.__setitem__(control, state == "normal")

        def request_handoff():
            schedule.reset_mock()
            env.update(active_page="teach", frame_search_page_revision=4)
            root.focus_displayof.return_value = source_focus

            def navigate_to_imitate():
                env.update(active_page="imitate", frame_search_page_revision=5)
                root.focus_displayof.return_value = nav

            env["follow_training_guide"]("teach", "imitate", navigate=navigate_to_imitate)

        selected[0] = "Temporal"
        env.update(temporal_policy=None, temporal_runtime_policy=None)
        env["update_imitation_strategy_controls"]()
        request_handoff()
        schedule.assert_called_once()
        args, kwargs = schedule.call_args
        self.assertIs(args[1], playstyle)
        self.assertTrue(kwargs["is_current"]())
        env["practice_window"] = object()
        env["update_imitation_strategy_controls"]()
        env["practice_window"] = None
        env["update_imitation_strategy_controls"]()
        self.assertFalse(kwargs["is_current"]())
        self.assertEqual(selected[0], "Temporal")

        env["practice_window"] = object()
        env["update_imitation_strategy_controls"]()
        request_handoff()
        schedule.assert_not_called()
        self.assertEqual(env["root"]._shadowplayer_guide_outcome, "TARGET_NOT_FOUND")

        env.update(practice_window=None, temporal_policy=object(), temporal_runtime_policy=object())
        env["update_imitation_strategy_controls"]()
        request_handoff()
        schedule.assert_called_once()
        self.assertIs(schedule.call_args.args[1], temporal)
        self.assertTrue(schedule.call_args.kwargs["is_current"]())
        self.assertEqual(selected[0], "Temporal")
        for control in (playstyle, temporal):
            control.invoke.assert_not_called()
            control.focus_set.assert_not_called()

        # Ordinary page navigation and an active Teach round must not schedule a handoff.
        for source_page, busy in (("imitate", False), ("teach", True)):
            schedule.reset_mock()
            env.update(active_page=source_page, frame_search_page_revision=4, teach_round_active=busy)
            root.focus_displayof.return_value = source_focus
            env["follow_training_guide"](source_page, "imitate", navigate=navigate)
            schedule.assert_not_called()

    def test_home_explicit_guide_revalidates_focus_without_invoking_controls(self):
        # OpenAI-Codex_SourceCode05: exercise the real handoff with synthetic Tk ownership.
        import tkinter as tk
        from types import SimpleNamespace

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"home_learning_route", "training_guide_focus_target", "follow_training_guide"}
        callbacks = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in callbacks}, names)
        root = Mock(name="root")
        root.winfo_viewable.return_value = 1
        root.grab_current.return_value = None
        root.tk.splitlist.return_value = (str(root),)
        nav, toggle, source_focus = Mock(), Mock(), Mock()
        for control in (nav, toggle, source_focus):
            control.winfo_toplevel.return_value = root
            control.winfo_viewable.return_value = 1
        controls = {}
        for name, kind in (("review", "Treeview"), ("load", "TButton"), ("strategy", "TRadiobutton")):
            control = Mock()
            control.winfo_toplevel.return_value = root
            control.winfo_exists.return_value = 1
            control.winfo_class.return_value = kind
            control.instate.return_value = True
            control.get_children.return_value = ("row",)
            controls[name] = control
        viewport, schedule, policy_reveal = Mock(), Mock(), Mock()
        shell = SimpleNamespace(nav_buttons={}, _nav_toggle=toggle, _nav_visible=True,
                                _scroll_pages={}, page_frames={}, _reveal_content_target=Mock(return_value=True))
        env = dict(vars(scope_module), root=root, tk=tk, desktop_shell=shell,
                   frame_search_shutdown=False, close_confirmation_active=[False], numeric_selection_epoch=[0],
                   _schedule_training_guide_focus=schedule, reveal_source_policy_focus=policy_reveal,
                   _untrained_playstyle_at_capacity=scope_module._untrained_playstyle_at_capacity,
                   teach_round_active=False, teach_round_busy=False, teach_round_revision=1, teach_round_serial=1,
                   comparison_busy=False, export_operation_active=[False], learning_zip_load_active=[False],
                   learning_tabs=Mock(), learning_content="workspace", review_examples=object(),
                   review_tree=controls["review"], learning_load_button=controls["load"],
                   playstyle_strategy_button=controls["strategy"], temporal_strategy_button=Mock(),
                   language=SimpleNamespace(current=lambda: "en-US"), temporal_runtime_policy=None)
        env["learning_tabs"].select.return_value = "workspace"
        exec(compile(ast.Module(body=callbacks, type_ignores=[]), str(source), "exec"), env)
        for count, ready, selected, page, intent, target in (
            (scope_module.PlayStyle.CAPACITY, False, "PlayStyle", "learning_data", "review_examples", "review"),
            (12, True, "Temporal", "learning_data", "load_model", "load"),
            (12, True, "PlayStyle", "imitate", "imitate_strategy", "strategy"),
        ):
            with self.subTest(intent=intent):
                schedule.reset_mock()
                viewport.reset_mock()
                policy_reveal.reset_mock()
                shell.nav_buttons = {page: nav}
                shell._scroll_pages = {page: viewport}
                shell.page_frames = {page: object()}
                env.update(active_page="home", frame_search_page_revision=4,
                           model=SimpleNamespace(sample_count=count, ready=ready),
                           pending_teach_outcome=None, imitation_strategy=SimpleNamespace(get=lambda: selected))
                root.focus_displayof.return_value = source_focus
                root.grab_current.return_value = None

                def navigate():
                    env.update(active_page=page, frame_search_page_revision=5)
                    root.focus_displayof.return_value = nav

                env["follow_training_guide"]("home", page, navigate=navigate, guide_intent=intent)
                schedule.assert_called_once()
                args, kwargs = schedule.call_args
                self.assertIs(args[1], controls[target])
                self.assertTrue(kwargs["is_current"]())
                kwargs["reveal"](controls[target], current=lambda: True)
                if intent == "review_examples":
                    shell._reveal_content_target.assert_called()
                else:
                    viewport.reveal.assert_called_once_with(controls[target])
                if intent == "imitate_strategy":
                    policy_reveal.assert_called_once_with(None, focused=controls[target])
                env["pending_teach_outcome"] = object()
                self.assertFalse(kwargs["is_current"]())
                env["pending_teach_outcome"] = None
                root.grab_current.return_value = object()
                self.assertFalse(kwargs["is_current"]())
                controls[target].invoke.assert_not_called()
                controls[target].focus_set.assert_not_called()

    def test_home_primary_action_relocalizes_between_sections_while_mapped(self):
        # OpenAI-Codex_SourceCode05
        from shadowplayer_worker.app import display_language

        source = Path(scope_module.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        fn = next(node for node in main.body
                  if isinstance(node, ast.FunctionDef) and node.name == "show_home_section")
        button_call = next(
            node.value for node in main.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "home_monitor_button" for target in node.targets)
        )
        self.assertEqual(next(item.value.id for item in button_call.keywords
                              if item.arg == "textvariable"), "home_primary_action_text")
        button, action_text, navigate, follow_guide = Mock(), Mock(), Mock(), Mock()
        env = dict(
            home_monitor_button=button, home_primary_action_text=action_text, show_page=navigate,
            follow_training_guide=follow_guide, home_current_section=["overview"],
            refresh_home_primary_action=lambda: (action_text.set("Try Signal Catch"),
                                                 button.configure(command=lambda: follow_guide("home", "teach"))),
            home_section_heading=Mock(), home_section_copy=Mock(), home_section_buttons={},
            home_capability_card=Mock(), home_learning_card=Mock(),
        )
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), env)
        select_section = env[fn.name]
        labels = (
            ("en-US", "Try Signal Catch", "Open Game Monitor"),
            ("en-GB", "Try Signal Catch", "Open Game Monitor"),
            ("zh-HK", "試玩 Signal Catch", "開啟遊戲監察"),
            ("zh-TW", "試玩 Signal Catch", "開啟遊戲監控"),
            ("zh-CN", "试用 Signal Catch", "打开游戏监控"),
        )
        for code, try_label, monitor_label in labels:
            with self.subTest(code=code):
                for section, expected, page in (
                    ("overview", try_label, "teach"), ("learning", monitor_label, "monitor"),
                    ("scope", monitor_label, "monitor"), ("overview", try_label, "teach"),
                ):
                    navigate.reset_mock()
                    follow_guide.reset_mock()
                    select_section(section)
                    action_source = action_text.set.call_args.args[0]
                    self.assertEqual(display_language.text(action_source, code), expected)
                    self.assertNotIn("text", button.configure.call_args.kwargs)
                    navigate.assert_not_called()
                    follow_guide.assert_not_called()
                    button.configure.call_args.kwargs["command"]()
                    if page == "teach":
                        follow_guide.assert_called_once_with("home", "teach")
                        navigate.assert_not_called()
                    else:
                        navigate.assert_called_once_with(page)
                        follow_guide.assert_not_called()
        action_text.reset_mock()
        select_section("invalid")
        action_text.set.assert_not_called()

    def test_home_update_copy_and_settings_privacy_font_use_separate_contracts(self):
        # OpenAI-Codex_SourceCode05
        source = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in source.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        settings = next(node for node in ast.walk(main)
                        if isinstance(node, ast.FunctionDef) and node.name == "open_settings")
        self.assertIn("desktop_shell.localize(home_update_button, 'Check for updates…', language.current())",
                      ast.unparse(main))
        settings_text = ast.unparse(settings)
        self.assertIn("update_text('Check for updates and manage automatic checks…', language.current())",
                      settings_text)
        self.assertIn("family=desktop_theme.font_family_for_locale(dialog, language.current())",
                      settings_text)
        self.assertIn("reader_font.configure(size=scaled_font_size(base_size, scale_state[0]))",
                      settings_text)

    def test_invalid_linux_storage_keeps_startup_notice_and_session_language(self):
        # OpenAI-Codex_SourceCode03
        from shadowplayer_worker.privacy import linux_storage

        path = Path(scope_module.__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        start = next(index for index, node in enumerate(main.body)
                     if isinstance(node, ast.Expr) and ast.unparse(node.value) == "language.select('en-US')")
        end = next(index for index, node in enumerate(main.body)
                   if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                   and isinstance(node.value.func, ast.Name)
                   and node.value.func.id == "_apply_saved_startup_language")
        startup = ast.parse(
            "def startup():\n"
            "    return linux_storage_disabled, notice_path, preferences_file, notice_storage_warning\n"
        ).body[0]
        startup.body[0:0] = main.body[start:end + 1]
        compiled = compile(ast.Module(body=[startup], type_ignores=[]), str(path), "exec")

        base = Path.cwd() / "synthetic-config"
        configured_notice = base / "ShadowPlayer" / "notice-acceptance.json"
        configured_preferences = base / "ShadowPlayer" / "app-preferences.json"
        cases = (
            ("relative", False, False),
            ("relative", True, False),
            ("relative", True, True),
            ("untrusted preferences", False, False),
            ("untrusted preferences", True, True),
            ("untrusted preferences after consent", True, True),
        )
        for invalid, accepted, remember in cases:
            with self.subTest(invalid=invalid, accepted=accepted, remember=remember):
                locale = ["en-US", 0]

                def select(code):
                    locale[0] = code
                    locale[1] += 1

                # OpenAI-Codex_SourceCode03
                def show_notice(*_args, storage_available=True):
                    select("zh-HK")
                    return accepted, remember and storage_available

                config = (
                    Mock(side_effect=lambda: linux_storage.linux_config_base(
                        environ={"XDG_CONFIG_HOME": "relative/config"},
                    )) if invalid == "relative" else Mock(return_value=base)
                )
                language = SimpleNamespace(select=select, selection_serial=lambda: locale[1])
                notice_current = Mock(side_effect=lambda candidate: (
                    candidate is not None and invalid == "untrusted preferences"
                ))
                notice_path = Mock(return_value=configured_notice)
                preferences_path = Mock(return_value=configured_preferences)
                run_notice, ensure, complete = Mock(side_effect=show_notice), Mock(), Mock()
                read_language = Mock(return_value="zh-TW")
                validate = Mock(side_effect=ValueError("synthetic untrusted path"))
                tk_module, ttk_module, browser_open = object(), object(), Mock()
                env = dict(
                    sys=SimpleNamespace(platform="linux"), Path=Path, language=language,
                    linux_config_base_factory=config,
                    linux_state_directory_factory=Mock(return_value=configured_notice.parent),
                    _platform_local_storage_paths=scope_module._platform_local_storage_paths,
                    _ensure_platform_state_directory=ensure, linux_ensure_private_directory=Mock(),
                    linux_require_local_path=validate, notice_acceptance_path=notice_path,
                    profile_read_only=False, read_only_preferences={}, ensure_profile_write=Mock(return_value=True),
                    app_preferences_path=preferences_path, notice_is_current=notice_current,
                    run_startup_notice=run_notice, complete_notice_decision=complete,
                    registered_tk=tk_module, tk=object(), ttk=ttk_module,
                    webbrowser=SimpleNamespace(open=browser_open), ui_test_screen2=False,
                    load_saved_display_language=read_language,
                    _apply_saved_startup_language=scope_module._apply_saved_startup_language,
                )
                exec(compiled, env)
                with patch.object(linux_storage, "_require_linux"):
                    result = env["startup"]()
                notice_started_with_storage = invalid == "untrusted preferences after consent"
                if notice_started_with_storage:
                    run_notice.assert_called_once_with(tk_module, ttk_module, browser_open)
                else:
                    run_notice.assert_called_once_with(
                        tk_module, ttk_module, browser_open, storage_available=False,
                    )
                warning = remember and notice_started_with_storage
                self.assertEqual(result, (True, None, None, warning) if accepted else 0)
                self.assertEqual(locale[0], "zh-HK")
                for forbidden in (ensure, complete, read_language, browser_open):
                    forbidden.assert_not_called()
                if invalid == "relative":
                    notice_current.assert_called_once_with(None)
                    notice_path.assert_not_called()
                    preferences_path.assert_not_called()
                    validate.assert_not_called()
                    env["linux_state_directory_factory"].assert_not_called()
                else:
                    notice_current.assert_called_once_with(configured_notice)
                    preferences_path.assert_called_once_with(str(base))
                    validate.assert_called_once_with(configured_preferences)

    def test_disabled_linux_storage_skips_local_writes_and_automatic_updates(self):
        # OpenAI-Codex_SourceCode03
        path = Path(scope_module.__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        persist = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                       and node.name == "persist_configured_preferences")
        startup = next(node for node in main.body if isinstance(node, ast.If)
                       and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                               and call.func.id == "start_update_check" for call in ast.walk(node)))
        save, validate, ensure, update = Mock(), Mock(), Mock(), Mock()
        state = Mock()
        env = dict(
            preferences_file=None, sys=SimpleNamespace(platform="linux"), Path=Path,
            save_app_preferences=save, linux_require_local_path=validate, ensure_profile_write=Mock(return_value=True),
            _ensure_platform_state_directory=ensure, linux_ensure_private_directory=Mock(),
            linux_storage_disabled=True, ui_test_screen2=False, root=Mock(),
            start_update_check=update, update_state=state, save_update_permission=Mock(),
            can_present_startup_update=Mock(),
        )
        exec(compile(ast.Module(body=[persist, startup], type_ignores=[]), str(path), "exec"), env)
        store_preferences = env[persist.name]
        self.assertIs(store_preferences("quick_links", True, [], display_language="zh-HK"), False)
        for forbidden in (save, validate, ensure, update, state.attach):
            forbidden.assert_not_called()

        destination = Path.cwd() / "synthetic-config" / "ShadowPlayer" / "app-preferences.json"
        env["preferences_file"] = destination
        save.return_value = True
        self.assertIs(store_preferences("quick_links", True, [], display_language="zh-HK"), True)
        validate.assert_called_once_with(destination)
        ensure.assert_called_once()
        self.assertEqual(ensure.call_args.kwargs["state_directory_factory"](), destination.parent)
        save.assert_called_once_with(destination, "quick_links", True, [], display_language="zh-HK")
        save.reset_mock()
        validate.reset_mock()
        ensure.reset_mock()
        env["ensure_profile_write"].return_value = False
        self.assertIs(store_preferences("quick_links", True, [], display_language="zh-HK"), False)
        for forbidden in (save, validate, ensure):
            forbidden.assert_not_called()

    def test_profile_write_guard_respects_read_only_and_receipt(self):
        # OpenAI-Codex_PreferenceFix: exercise the production guard without opening a profile.
        path = Path(scope_module.__file__)
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        guard = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                     and node.name == "ensure_profile_write")
        compiled = compile(ast.Module(body=[guard], type_ignores=[]), str(path), "exec")
        for read_only, frozen, receipt in (
            (True, True, True), (True, False, True), (False, False, True),
            (False, True, True), (False, True, False), (False, True, OSError("synthetic")),
        ):
            with self.subTest(read_only=read_only, frozen=frozen, receipt=type(receipt).__name__):
                check = Mock(side_effect=receipt) if isinstance(receipt, Exception) else Mock(return_value=receipt)
                env = dict(profile_read_only=read_only, frozen_desktop=frozen, ensure_upgrade_receipt=check)
                exec(compiled, env)
                expected = not read_only and (not frozen or receipt is True)
                self.assertIs(env["ensure_profile_write"](), expected)
                self.assertEqual(check.call_count, int(not read_only and frozen))

    def test_settings_language_change_preserves_startup_update_until_permission_changes(self):
        # OpenAI-Codex_SourceCode03
        from shadowplayer_worker.app.desktop_shell import UpdatePermissionState

        path = Path(scope_module.__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        settings = next(node for node in main.body
                        if isinstance(node, ast.FunctionDef) and node.name == "open_settings")
        save = next(node for node in settings.body
                    if isinstance(node, ast.FunctionDef) and node.name == "save_settings")
        factory = ast.parse(
            "def make_save_settings():\n    persisted_language = 'en-US'\n    return save_settings\n"
        ).body[0]
        factory.body.insert(1, save)
        persist_configured = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                                  and node.name == "persist_configured_preferences")
        compiled = compile(
            ast.Module(body=[persist_configured, factory], type_ignores=[]), str(path), "exec",
        )

        cases = (
            ("locale saved", True, False, True, True, True, True),
            ("locale saved with ready model", True, False, True, True, True, True),
            ("locale saved on imitate", True, False, True, True, True, True),
            ("locale save unavailable", True, False, True, False, True, True),
            ("consent revoked", True, True, False, True, False, False),
            ("consent revoke not saved", True, True, False, False, False, False),
            ("new permission applies next launch", None, True, True, True, True, False),
            ("new permission not saved", None, True, True, False, None, False),
        )
        for name, initial, touched, chosen, saved, permission, active in cases:
            with self.subTest(name=name):
                state = UpdatePermissionState(initial)
                cancel = Mock()
                state.attach(cancel)
                locale = ["en-US"]
                language_names = {"en-US": "English (US)", "zh-HK": "繁體中文（香港）"}
                language = SimpleNamespace(
                    LANGUAGE_NAMES=language_names,
                    current=lambda: locale[0],
                    select=lambda code: locale.__setitem__(0, code),
                )
                feedback, controller, dialog = Mock(), Mock(), Mock()
                messagebox, theme, shell = Mock(), Mock(), Mock()
                before_write = []
                expected_permission = chosen if touched else initial

                def persist(*_args, **_kwargs):
                    before_write.append((state.permission, state.active, cancel.call_count))
                    return saved

                disk = Mock(side_effect=persist)
                root = object()
                active_page = {
                    "locale saved": "learning_data",
                    "locale saved with ready model": "learning_data",
                    "locale saved on imitate": "imitate",
                }.get(name, "home")
                model_ready = name == "locale saved with ready model"
                env = dict(
                    persisted_language=None,
                    _display_language_code_for_name=scope_module._display_language_code_for_name,
                    _apply_display_language_choice=scope_module._apply_display_language_choice,
                    display_language_choice=SimpleNamespace(get=lambda: language_names["zh-HK"]),
                    language_names=language_names, language=language, language_controller=controller,
                    update_state=state, update_choice=SimpleNamespace(get=lambda: chosen),
                    update_changed=[touched], home_feedback=feedback, sys=SimpleNamespace(platform="win32"),
                    HOME_PANEL_MODES=("quick_links",), mode=SimpleNamespace(get=lambda: "quick_links"),
                    home_panel_mode=Mock(get=Mock(return_value="quick_links")),
                    home_storage_consent=Mock(get=Mock(return_value=True)),
                    consent=SimpleNamespace(get=lambda: True),
                    _ensure_platform_state_directory=Mock(), linux_ensure_private_directory=None,
                    ensure_profile_write=Mock(return_value=True),
                    linux_state_directory_factory=None, save_app_preferences=disk,
                    preferences_file="synthetic-settings.json", recent_learning_projects=[],
                    linux_storage_disabled=False,
                    messagebox=messagebox, update_text=lambda text, _code: text,
                    update_failure_text=lambda *_args: "Could not save the preference.",
                    root=root, dialog=dialog, desktop_theme=theme, desktop_shell=shell,
                    imitate_layout=Mock(), reflow_imitate_layout=Mock(),
                    refresh_monitor_presentation=Mock(), show_home_panel=Mock(),
                    refresh_ai_entry_guidance=Mock(),
                    active_page=active_page, refresh_imitation_guidance=Mock(),
                    model=SimpleNamespace(sample_count=12 if model_ready else 11, ready=model_ready),
                    refresh_learning_summary=Mock(),
                )
                exec(compiled, env)
                env["make_save_settings"]()()
                disk.assert_called_once_with(
                    "synthetic-settings.json", "quick_links", True, [],
                    display_language="zh-HK", update_check_permission=expected_permission,
                )
                self.assertEqual(
                    before_write,
                    [(False, False, 1)] if touched and chosen is False else [(initial, True, 0)],
                )
                self.assertIs(state.permission, permission)
                self.assertIs(state.active, active)
                self.assertIs(state.allowed(), active and permission is True)
                self.assertEqual(cancel.call_count, int(not active))
                self.assertEqual(messagebox.showwarning.call_count, int(touched and not saved))
                self.assertEqual(language.current(), "zh-HK")
                controller.refresh.assert_called_once_with()
                theme.apply_desktop_theme.assert_called_once_with(root, locale="zh-HK")
                shell.refresh_text.assert_called_once_with("zh-HK")
                self.assertEqual(env["refresh_learning_summary"].call_count, int(active_page == "learning_data"))
                self.assertEqual(env["refresh_imitation_guidance"].call_count, int(active_page == "imitate"))
                dialog.destroy.assert_called_once_with()

    def test_both_manual_update_entries_leave_the_language_to_the_dialog(self):
        # OpenAI-Codex_SourceCode03
        path = Path(scope_module.__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        commands = [
            node for node in ast.walk(main)
            if isinstance(node, ast.Lambda) and isinstance(node.body, ast.IfExp)
            and isinstance(node.body.orelse, ast.Call)
            and isinstance(node.body.orelse.func, ast.Name)
            and node.body.orelse.func.id == "open_update_settings"
        ]
        self.assertCountEqual([node.body.orelse.args[0].id for node in commands], ["root", "dialog"])
        for platform in ("win32", "linux"):
            for read_only in (False, True):
                with self.subTest(platform=platform, read_only=read_only):
                    parent = {"root": object(), "dialog": object()}
                    open_dialog = Mock()
                    env = dict(parent, open_update_settings=open_dialog, sys=SimpleNamespace(platform=platform),
                               profile_read_only=read_only)
                    for node in commands:
                        self.assertIsInstance(node.body.test, ast.Name)
                        self.assertEqual(node.body.test.id, "profile_read_only")
                        self.assertIsInstance(node.body.body, ast.Constant)
                        self.assertIsNone(node.body.body.value)
                        command = eval(compile(ast.Expression(body=node), str(path), "eval"), env)
                        command()
                        if read_only:
                            open_dialog.assert_not_called()
                        else:
                            open_dialog.assert_called_once_with(
                                parent[node.body.orelse.args[0].id], platform=platform, language=None,
                            )
                        open_dialog.reset_mock()

    def test_teach_nested_viewports_keep_the_game_and_focus_frame_reachable(self):
        # OpenAI-Codex_SourceCode03: exercise the production inner and outer focus paths.
        from shadowplayer_worker.app import desktop_shell

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")

        def assignment(name):
            return next(node for node in main.body if isinstance(node, ast.Assign)
                        and any(ast.unparse(target) == name
                                or isinstance(target, ast.Tuple)
                                and any(isinstance(item, ast.Name) and item.id == name for item in target.elts)
                                for target in node.targets))

        definitions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        outer = object.__new__(desktop_shell._ScrollPage)
        outer.canvas, outer.content = Mock(), Mock()
        outer.minimum_width = 510
        inner = Mock(master=outer.content)
        host = Mock()
        scrollbar = Mock(winfo_reqwidth=Mock(return_value=38))
        make_canvas = Mock(return_value=inner)
        env = dict(
            desktop_shell=SimpleNamespace(_scroll_pages={"teach": outer}),
            tk=SimpleNamespace(Canvas=make_canvas, TclError=RuntimeError),
            teach_scroll_host=host, teach_scroll_vertical=scrollbar,
            reveal_fraction=desktop_shell.reveal_fraction,
        )
        setup = [
            assignment("feature_shell_padding"), assignment("teach_viewport_width"),
            assignment("teach_scroll_canvas"), assignment("teach_page_viewport"),
            assignment("teach_page_viewport.minimum_width"),
            definitions["reveal_teach_scroll_widget"], definitions["reveal_teach_scroll_focus"],
            definitions["bind_teach_scroll_focus_widgets"],
        ]
        exec(compile(ast.Module(body=setup, type_ignores=[]), str(source), "exec"), env)
        make_canvas.assert_called_once_with(host, width=540, height=360,
                                            highlightthickness=0, bd=0, takefocus=False)
        self.assertEqual(outer.minimum_width, 540 + 38 + 2 * (18 + 14))

        content = Mock(master=inner)
        ring = Mock(master=content)
        board = Mock(master=ring)
        content.winfo_children.return_value = [ring]
        ring.winfo_children.return_value = [board]
        board.winfo_children.return_value = []
        ring.winfo_class.return_value, board.winfo_class.return_value = "Frame", "Canvas"
        ring.winfo_ismapped.return_value = True
        ring.winfo_width.return_value, ring.winfo_height.return_value = 486, 306
        board.winfo_width.return_value, board.winfo_height.return_value = 480, 300
        env["bind_teach_scroll_focus_widgets"](content)
        focus = env["reveal_teach_scroll_focus"]
        board.bind.assert_called_once_with("<FocusIn>", focus, add="+")

        def configure_view(canvas, *, location, size, bounds):
            canvas.winfo_rootx.return_value, canvas.winfo_rooty.return_value = location
            canvas.winfo_width.return_value, canvas.winfo_height.return_value = size
            canvas.canvasx.side_effect = canvas.canvasy.side_effect = lambda position: position
            canvas.bbox.return_value = bounds

        configure_view(inner, location=(60, 420), size=(540, 360), bounds=(0, 0, 850, 1100))
        configure_view(outer.canvas, location=(0, 0), size=(560, 520), bounds=(0, 0, 642, 900))
        ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = 300, 810
        movement = []

        def settle_inner():
            self.assertEqual(movement, ["inner_x", "inner_y"])
            movement.append("settled")
            ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = 114, 474

        inner.xview_moveto.side_effect = lambda _offset: movement.append("inner_x")
        inner.yview_moveto.side_effect = lambda _offset: movement.append("inner_y")
        inner.update_idletasks.side_effect = settle_inner
        outer.canvas.xview_moveto.side_effect = lambda _offset: movement.append("outer_x")
        outer.canvas.yview_moveto.side_effect = lambda _offset: movement.append("outer_y")
        board.bind.call_args.args[1](SimpleNamespace(widget=board))

        self.assertEqual(movement, ["inner_x", "inner_y", "settled", "outer_x", "outer_y"])
        inner.xview_moveto.assert_called_once_with(186 / 850)
        inner.yview_moveto.assert_called_once_with(336 / 1100)
        outer.canvas.xview_moveto.assert_called_once_with(40 / 642)
        outer.canvas.yview_moveto.assert_called_once_with(260 / 900)
        board.focus_set.assert_not_called()

        # OpenAI-Codex_SourceCode01: The ring fits the inner view but clips the outer view by 6 px.
        movement.clear()
        outer.canvas.xview_moveto.reset_mock()
        outer.canvas.yview_moveto.reset_mock()
        inner.winfo_rootx.return_value, inner.winfo_rooty.return_value = 60, 100
        ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = 80, 120
        focus(SimpleNamespace(widget=board))
        self.assertEqual(movement, ["outer_x"])
        outer.canvas.xview_moveto.assert_called_once_with(6 / 642)
        outer.canvas.yview_moveto.assert_not_called()

        for ring_left in (74, 70):
            with self.subTest(ring_left=ring_left):
                movement.clear()
                ring.winfo_rootx.return_value = ring_left
                focus(SimpleNamespace(widget=board))
                self.assertEqual(movement, [])

        inner.update_idletasks.assert_called_once()
        board.focus_set.assert_not_called()

        # The observed Windows layout clips 102 px of the board and 105 px of its focus ring.
        configure_view(inner, location=(0, 0), size=(672, 360), bounds=(0, 0, 672, 1100))
        configure_view(outer.canvas, location=(0, 0), size=(800, 480), bounds=(0, 0, 800, 900))
        ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = 20, 159
        inner.yview_moveto.reset_mock()
        inner.update_idletasks.side_effect = lambda: setattr(ring.winfo_rooty, "return_value", 54)
        env["reveal_teach_scroll_widget"](board)
        inner.yview_moveto.assert_called_once_with(105 / 1100)
        board.focus_set.assert_not_called()

    def test_teach_start_reveal_defers_layout_and_rejects_stale_round_or_focus(self):
        # OpenAI-Codex_SourceCode01: run the real deferred callback with no FocusIn event.
        main = ast.parse(inspect.getsource(scope_module.main)).body[0]
        callback = next(node for node in main.body if isinstance(node, ast.FunctionDef)
                        and node.name == "schedule_teach_round_reveal")
        code = compile(ast.Module(body=[callback], type_ignores=[]), "<Teach reveal>", "exec")
        for scenario in ("same round", "stopped", "lost focus", "hidden", "left and returned",
                         "shutdown", "stopped during layout"):
            with self.subTest(scenario=scenario):
                board = Mock(winfo_viewable=Mock(return_value=1))
                root = Mock(focus_get=Mock(return_value=board))
                viewport = Mock()
                current_round = Mock(return_value=True)
                env = dict(
                    root=root, active_page="teach", frame_search_page_revision=5,
                    frame_search_shutdown=False, tk=SimpleNamespace(TclError=RuntimeError),
                    teach_scroll_canvas=viewport, update_teach_scroll_region=Mock(),
                    reveal_teach_scroll_widget=Mock(),
                )
                exec(code, env)
                env["schedule_teach_round_reveal"](board, current_round)
                root.after.assert_called_once()
                delay, reveal = root.after.call_args.args
                self.assertEqual(delay, 0)
                env["reveal_teach_scroll_widget"].assert_not_called()
                if scenario == "stopped":
                    current_round.return_value = False
                elif scenario == "lost focus":
                    root.focus_get.return_value = object()
                elif scenario == "hidden":
                    board.winfo_viewable.return_value = 0
                elif scenario == "left and returned":
                    env["frame_search_page_revision"] += 2
                elif scenario == "shutdown":
                    env["frame_search_shutdown"] = True
                elif scenario == "stopped during layout":
                    viewport.update_idletasks.side_effect = lambda: setattr(current_round, "return_value", False)
                reveal()
                if scenario == "same round":
                    viewport.update_idletasks.assert_called_once_with()
                    env["update_teach_scroll_region"].assert_called_once_with()
                    env["reveal_teach_scroll_widget"].assert_called_once()
                    self.assertEqual(env["reveal_teach_scroll_widget"].call_args.args, (board,))
                    current = env["reveal_teach_scroll_widget"].call_args.kwargs["current"]
                    self.assertTrue(current())
                    root.focus_get.return_value = object()
                    self.assertFalse(current())
                else:
                    env["update_teach_scroll_region"].assert_not_called()
                    env["reveal_teach_scroll_widget"].assert_not_called()
                board.focus_set.assert_not_called()
                board.focus_force.assert_not_called()

    def test_imitate_restores_large_scroll_offsets_after_layout_and_outer_rechecks_focus(self):
        # OpenAI-Codex_SourceCode03: model a late ancestor event and both real viewport paths.
        from textwrap import indent
        from shadowplayer_worker.app import desktop_shell

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        names = ("scroll_viewport_extent", "reveal_imitate_game_focus", "reveal_current_imitate_focus",
                 "schedule_imitate_focus_reveal", "schedule_imitate_content_resize",
                 "bind_imitate_game_focus_widgets")
        factory_source = (
            "def make_focus_callbacks():\n    imitate_focus_job = None\n    imitate_game_content_size = None\n"
            + "\n".join(indent(ast.unparse(callbacks[name]), "    ") for name in names)
            + "\n    return schedule_imitate_focus_reveal, schedule_imitate_content_resize, bind_imitate_game_focus_widgets\n"
        )

        outer = object.__new__(desktop_shell._ScrollPage)
        outer.canvas, outer.content = Mock(), Mock()
        inner = Mock(master=outer.content)
        host, root = Mock(master=inner), Mock()
        ring = Mock(master=host)
        board = Mock(master=ring)
        unrelated = Mock(master=None)
        host.winfo_children.return_value = [ring]
        ring.winfo_children.return_value = [board]
        board.winfo_children.return_value = []
        board.winfo_class.return_value = "Canvas"
        board.winfo_ismapped.return_value = inner.winfo_ismapped.return_value = True
        board.winfo_width.return_value, board.winfo_height.return_value = 480, 300
        ring.winfo_ismapped.return_value = True
        ring.winfo_width.return_value, ring.winfo_height.return_value = 486, 306
        inner.winfo_rootx.return_value, inner.winfo_rooty.return_value = 240, 120
        inner.winfo_width.return_value, inner.winfo_height.return_value = 530, 466
        inner.bbox.return_value = (0, 0, 1700, 950)
        inner.xview.return_value, inner.yview.return_value = (1129 / 1700, 0.9), (0.2, 0.8)
        outer.canvas.winfo_rootx.return_value, outer.canvas.winfo_rooty.return_value = 305, 310
        outer.canvas.winfo_width.return_value, outer.canvas.winfo_height.return_value = 600, 450
        outer.canvas.bbox.return_value = (0, 0, 1100, 1080)
        outer.canvas.canvasx.return_value, outer.canvas.canvasy.return_value = 75, 100
        root.after_idle.return_value = "focus-job"
        env = dict(root=root, tk=SimpleNamespace(TclError=RuntimeError), active_page="imitate",
                   imitate_game_host=host, imitate_game_canvas=inner,
                   imitate_page_viewport=outer, scroll_focus_inset=2)
        exec(compile(factory_source, str(source), "exec"), env)
        schedule, resize_content, bind = env["make_focus_callbacks"]()
        bind(host, callback=schedule, board_geometry=schedule)
        board.bind.assert_called_once_with("<FocusIn>", schedule, add="+")
        board_focus_callback = board.bind.call_args.args[1]
        ring.bind.assert_any_call("<Configure>", schedule, add="+")

        for state in ("board_stays_focused", "content_reflows_after_focus",
                      "focus_changes_during_inner_scroll", "page_left_before_idle"):
            with self.subTest(state=state):
                movement = []
                root.reset_mock()
                inner.reset_mock()
                outer.canvas.reset_mock()
                root.focus_get.return_value = None
                env["active_page"] = "imitate"
                ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = -867, 395
                inner.xview_moveto.side_effect = lambda _offset: movement.append("inner_x")
                inner.yview_moveto.side_effect = lambda _offset: movement.append("inner_y")
                outer.canvas.xview_moveto.side_effect = lambda _offset: movement.append("outer_x")
                outer.canvas.yview_moveto.side_effect = lambda _offset: movement.append("outer_y")

                def settle_layout():
                    if not movement:
                        movement.append("layout")
                        root.focus_get.return_value = board
                    else:
                        self.assertEqual(movement, ["layout", "inner_x", "inner_y"])
                        movement.append("inner_settled")
                        ring.winfo_rootx.return_value, ring.winfo_rooty.return_value = 242, 278
                        if state == "focus_changes_during_inner_scroll":
                            root.focus_get.return_value = unrelated

                inner.update_idletasks.side_effect = settle_layout
                if state == "content_reflows_after_focus":
                    root.focus_get.return_value = board
                    resize_content(SimpleNamespace(widget=host, width=1700, height=950))
                    schedule(SimpleNamespace(widget=ring))
                else:
                    board_focus_callback(SimpleNamespace(widget=board))
                    schedule(SimpleNamespace(widget=host))
                root.after_idle.assert_called_once()
                if state == "page_left_before_idle":
                    env["active_page"] = "home"
                root.after_idle.call_args.args[0]()

                if state == "page_left_before_idle":
                    self.assertEqual(movement, [])
                    root.focus_get.assert_not_called()
                    inner.update_idletasks.assert_not_called()
                else:
                    self.assertAlmostEqual(inner.xview_moveto.call_args.args[0], 20 / 1700)
                    self.assertAlmostEqual(inner.yview_moveto.call_args.args[0], 0.2 + 117 / 950)
                    expected = ["layout", "inner_x", "inner_y", "inner_settled"]
                    if state in ("board_stays_focused", "content_reflows_after_focus"):
                        expected += ["outer_x", "outer_y"]
                        outer.canvas.xview_moveto.assert_called_once_with(12 / 1100)
                        outer.canvas.yview_moveto.assert_called_once_with(68 / 1080)
                    self.assertEqual(movement, expected)
                if state == "content_reflows_after_focus":
                    root.after_idle.reset_mock()
                    resize_content(SimpleNamespace(widget=host, width=1700, height=950, x=-40))
                    root.after_idle.assert_not_called()
                root.focus_set.assert_not_called()
                board.focus_set.assert_not_called()
                unrelated.focus_set.assert_not_called()

    def test_settings_and_imitation_canvas_focus_rings_reserve_scroll_space(self):
        # OpenAI-Codex_SourceCode03
        from shadowplayer_worker.app import desktop_theme

        path = Path(scope_module.__file__)
        source = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in source.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}

        def assignment(body, name):
            return next(node for node in body if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == name
                                for target in node.targets))

        game, policy, settings = Mock(), Mock(), Mock()
        constructor = Mock(side_effect=(game, policy, settings))
        canvas_names = ("imitate_game_canvas", "source_policy_scroll_canvas", "canvas")
        viewport_nodes = [
            assignment(main.body, "scroll_focus_inset"),
            assignment(main.body, "scroll_focus_options"),
            assignment(main.body, canvas_names[0]),
            assignment(main.body, canvas_names[1]),
            assignment(callbacks["open_settings"].body, canvas_names[2]),
        ]
        label, host = Mock(), Mock()
        label.winfo_class.return_value = "TLabel"
        label.winfo_children.return_value = []
        host.winfo_children.return_value = [label]
        host.winfo_reqwidth.return_value = 300
        labels = (Mock(), Mock(), Mock())
        env = dict(
            tk=SimpleNamespace(Canvas=constructor, TclError=RuntimeError),
            desktop_theme=desktop_theme,
            imitate_game_scroll_host=object(), source_policy_scroll_host=object(), panel=object(),
            imitate_game_host=host, imitate_game_window="game", source_policy_scroll_window="policy",
            imitation_strategy_status_label=labels[0],
            source_policy_description_label=labels[1], source_policy_status_label=labels[2],
        )
        names = ("scroll_viewport_extent", "update_imitate_game_scroll_region",
                 "resize_imitate_game_viewport", "resize_source_policy_viewport",
                 "reveal_imitate_game_focus", "reveal_source_policy_focus")
        nodes = viewport_nodes + [callbacks[name] for name in names]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)

        self.assertEqual(constructor.call_count, 3)
        for name, canvas, call in zip(canvas_names, (game, policy, settings), constructor.call_args_list):
            self.assertIs(env[name], canvas)
            self.assertIs(call.kwargs["takefocus"], True)
            self.assertEqual(call.kwargs["bd"], 0)
            self.assertEqual(call.kwargs["background"], desktop_theme.COLORS["background"])
            self.assertEqual(call.kwargs["highlightthickness"], 2)
            self.assertEqual(call.kwargs["highlightbackground"], desktop_theme.COLORS["border"])
            self.assertEqual(call.kwargs["highlightcolor"], desktop_theme.COLORS["focus"])
            self.assertNotEqual(call.kwargs["highlightbackground"], call.kwargs["highlightcolor"])

        for canvas in (game, policy):
            canvas.winfo_rootx.return_value = 20
            canvas.winfo_rooty.return_value = 20
            canvas.winfo_width.return_value = 320
            canvas.winfo_height.return_value = 240
            canvas.xview.return_value = (0.1, 0.7)
            canvas.yview.return_value = (0.2, 0.6)
        game.bbox.return_value = (0, 0, 316, 236)
        resize = SimpleNamespace(width=320)
        env["resize_imitate_game_viewport"](resize)
        game.itemconfigure.assert_called_once_with("game", width=316)
        label.configure.assert_called_once_with(wraplength=268)
        game.configure.assert_called_once_with(scrollregion=(0, 0, 316, 236))

        env["resize_source_policy_viewport"](resize)
        policy.itemconfigure.assert_called_once_with("policy", width=316)
        for message in labels:
            message.configure.assert_called_once_with(wraplength=292)

        # A child extending only into the outline must still be revealed.
        focused = SimpleNamespace(
            winfo_rootx=lambda: 320, winfo_rooty=lambda: 248,
            winfo_width=lambda: 20, winfo_height=lambda: 12,
        )
        event = SimpleNamespace(widget=focused)
        game.bbox.return_value = policy.bbox.return_value = (0, 0, 600, 600)
        env["reveal_imitate_game_focus"](event)
        env["reveal_source_policy_focus"](event)
        game.xview_moveto.assert_called_once_with(0.1 + 2 / 600)
        game.yview_moveto.assert_called_once_with(0.2 + 2 / 600)
        policy.yview_moveto.assert_called_once_with(0.2 + 2 / 600)

        # Keep the fixed game width when the inner viewport becomes narrower.
        game.winfo_width.return_value = 280
        host.winfo_reqwidth.return_value = 480
        game.bbox.return_value = (0, 0, 480, 236)
        env["resize_imitate_game_viewport"](SimpleNamespace(width=280))
        game.itemconfigure.assert_called_with("game", width=480)
        game.configure.assert_called_with(scrollregion=(0, 0, 480, 236))
        self.assertEqual(env["scroll_viewport_extent"](4), 1)

    def test_settings_layout_wraps_localized_content_and_reflows_actions(self):
        # OpenAI-Codex_SourceCode03
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.app.desktop_shell import reveal_fraction, wrap_display_text

        path = Path(scope_module.__file__)
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        settings_node = callbacks["open_settings"]
        settings = ast.unparse(settings_node)
        # Both controls must defer to the state-aware ttk traversal rule. OpenAI-Codex_SourceCode05
        for name in ("storage_choice", "automatic_updates_choice"):
            with self.subTest(focus_control=name):
                constructor = next(
                    node.value for node in settings_node.body
                    if isinstance(node, ast.Assign) and any(
                        isinstance(target, ast.Name) and target.id == name for target in node.targets
                    )
                )
                self.assertEqual(ast.unparse(constructor.func), "ttk.Checkbutton")
                self.assertNotIn("takefocus", {option.arg for option in constructor.keywords})
        self.assertIn("preferences = ttk.LabelFrame(body", settings)
        self.assertIn("footer = ttk.Frame(panel", settings)
        self.assertIn("(footer, (save_button, close_button))", settings)
        self.assertIn("command=save_settings", settings)
        self.assertIn("command=dialog.destroy", settings)
        self.assertIn("dialog.after(0, canvas.focus_set)", settings)

        def capture_bindings(widget):
            bindings = {}
            widget.bind.side_effect = lambda sequence, callback, **_options: bindings.update(
                {sequence: callback},
            )
            return bindings

        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(code=code):
                font = SimpleNamespace(call=lambda *_args: len(_args[-1]) * 24)
                dialog, canvas, body = Mock(), Mock(), Mock()
                dialog.tk.call.return_value = 2.0
                columns, footer = Mock(), Mock()
                dialog_events = capture_bindings(dialog)
                canvas_events = capture_bindings(canvas)
                body_events = capture_bindings(body)
                row_events = capture_bindings(columns)
                footer_events = capture_bindings(footer)

                def control(caption):
                    values = {"text": caption, "style": "", "wraplength": 760}
                    widget = Mock(tk=font)
                    widget.cget.side_effect = values.__getitem__
                    widget.configure.side_effect = lambda **options: values.update(options)
                    widget.winfo_reqwidth.side_effect = lambda: (
                        48 + max(len(line) for line in values["text"].split("\n")) * 24
                    )
                    return widget

                header = control("Settings · About, license and privacy")
                update_notice = control("Automatic checks are optional.")
                storage_choice = control(
                    "Save home and display language preferences and recent local ZIP metadata on this device",
                )
                about = control("About / license and privacy…")
                clear = control("Clear recent project links…")
                save, close = control("Save"), control("Close")
                buttons = (about, clear, save, close)
                env = dict(
                    ttk=SimpleNamespace(Style=lambda _dialog: Mock(lookup=Mock(return_value="LargeFont"))),
                    language=SimpleNamespace(text=lambda source: display_language.text(source, code)),
                    reveal_fraction=reveal_fraction,
                    wrap_display_text=wrap_display_text,
                    scroll_focus_inset=2,
                )
                node = callbacks["bind_settings_layout"]
                helpers = [callbacks["scroll_viewport_extent"], node]
                exec(compile(ast.Module(body=helpers, type_ignores=[]), str(path), "exec"), env)
                env[node.name](
                    dialog, canvas, body, 7,
                    label_groups=(((header,), 8), ((update_notice,), 24)),
                    form_controls=(storage_choice,),
                    action_rows=((columns, (about, clear)), (footer, (save, close))),
                )

                narrow = SimpleNamespace(width=320)
                canvas_events["<Configure>"](narrow)
                canvas.itemconfigure.assert_called_once_with(7, width=316)
                self.assertEqual(header.cget("wraplength"), 308)
                self.assertEqual(update_notice.cget("wraplength"), 292)
                self.assertIn("\n", storage_choice.cget("text"))
                self.assertLessEqual(storage_choice.winfo_reqwidth(), 292)

                narrow_inside = SimpleNamespace(width=280)
                row_events["<Configure>"](narrow_inside)
                footer_events["<Configure>"](narrow_inside)
                positions = [(button.grid.call_args.kwargs["row"],
                              button.grid.call_args.kwargs["column"]) for button in (about, clear)]
                self.assertEqual(positions, [(0, 0), (1, 0)])
                primary_positions = {
                    (button.grid.call_args.kwargs["row"], button.grid.call_args.kwargs["column"])
                    for button in (save, close)
                }
                self.assertEqual(len(primary_positions), 2)
                self.assertTrue(all(button.winfo_reqwidth() + 6 <= 280 for button in buttons))
                row_events["<Configure>"](narrow_inside)
                about.grid.assert_called_once()
                clear.grid.assert_called_once()

                footer_events["<Configure>"](SimpleNamespace(width=95))
                self.assertEqual(
                    [(button.grid.call_args.kwargs["row"],
                      button.grid.call_args.kwargs["column"]) for button in (save, close)],
                    [(0, 0), (1, 0)],
                )

                wide = SimpleNamespace(width=3600)
                canvas_events["<Configure>"](wide)
                row_events["<Configure>"](wide)
                footer_events["<Configure>"](wide)
                self.assertEqual(update_notice.cget("wraplength"), 760)
                for pair in ((about, clear), (save, close)):
                    self.assertEqual(
                        [(button.grid.call_args.kwargs["row"],
                          button.grid.call_args.kwargs["column"]) for button in pair],
                        [(0, 0), (0, 1)],
                    )
                self.assertEqual(
                    storage_choice.cget("text"),
                    display_language.text(
                        "Save home and display language preferences and recent local ZIP metadata on this device",
                        code,
                    ),
                )
                for button in buttons:
                    self.assertTrue(all(
                        set(call.kwargs) == {"text"} for call in button.configure.call_args_list
                    ))

                canvas.bbox.return_value = (0, 0, 280, 900)
                canvas.canvasy.side_effect = lambda y: y - 2
                canvas.winfo_rooty.return_value = 20
                canvas.winfo_height.return_value = 160
                body_events["<Configure>"](None)
                canvas.configure.assert_called_with(scrollregion=(0, 0, 280, 900))
                focused = Mock(master=body)
                focused.winfo_ismapped.return_value = True
                focused.winfo_rooty.return_value = 520
                focused.winfo_height.return_value = 32
                dialog_events["<FocusIn>"](SimpleNamespace(widget=focused))
                canvas.yview_moveto.assert_called_once_with(374 / 900)
                dialog_events["<FocusIn>"](SimpleNamespace(widget=SimpleNamespace(master=None)))
                canvas.yview_moveto.assert_called_once()
                self.assertEqual(canvas_events["<Next>"](None), "break")
                self.assertEqual(canvas_events["<Prior>"](None), "break")
                self.assertEqual(
                    [call.args for call in canvas.yview_scroll.call_args_list],
                    [(1, "pages"), (-1, "pages")],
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
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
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

    def test_export_digest_handles_512_valid_visual_rows_and_stable_project_identity(self):
        feature = VisualFeature(
            (128,) * 384, (80, 80) * 24, 1000, 128, 30, None,
        )
        rows = tuple(
            VisualExample(
                index, feature, 1, "marker", index - 1, 1, None,
                (0.0, 0.0, 1.0, 1.0), "no_action",
            )
            for index in range(1, 513)
        )
        project = VisualTeachingProject()
        project.recorder.replace_examples(rows)
        first_examples = project.examples
        second_examples = project.examples
        self.assertIs(first_examples, second_examples)
        digest = typed_export_state_digest(first_examples)
        self.assertEqual(len(digest), 64)
        self.assertEqual(digest, typed_export_state_digest(second_examples))
        changed = rows[:-1] + (replace(rows[-1], relative_time_ms=512),)
        self.assertNotEqual(digest, typed_export_state_digest(changed))

    def test_learning_export_alignment_accepts_2048_rows_and_rejects_typed_or_stale_rows(self):
        recorded = tuple(
            (index / 1000, float(index % 97 - 48), float(index % 301),
             -1 if index < 1024 else 1)
            for index in range(2048)
        )
        trained = recorded
        examples = tuple(
            SimpleNamespace(example_id=f"synthetic-{index}", row=row)
            for index, row in enumerate(recorded)
        )
        self.assertTrue(learning_export_rows_align(recorded, trained, examples))

        mixed_action = list(trained)
        mixed_action[100] = (*mixed_action[100][:3], float(mixed_action[100][3]))
        self.assertFalse(learning_export_rows_align(recorded, tuple(mixed_action), examples))
        reordered = list(examples)
        reordered[0], reordered[1] = reordered[1], reordered[0]
        self.assertFalse(learning_export_rows_align(recorded, trained, tuple(reordered)))
        duplicate_ids = (
            examples[0],
            SimpleNamespace(example_id=examples[0].example_id, row=examples[1].row),
        ) + examples[2:]
        self.assertFalse(learning_export_rows_align(recorded, trained, duplicate_ids))

        normalized = ((0, 1, 2, 1),)
        normalized_float = ((0.0, 1.0, 2.0, 1),)
        one_example = (SimpleNamespace(example_id="one", row=normalized_float[0]),)
        self.assertTrue(learning_export_rows_align(normalized, normalized_float, one_example))
        zero_int = ((0, 0, 0, 0),)
        zero_float = ((0, 0, 0, 0.0),)
        self.assertFalse(learning_export_rows_align(
            zero_int, zero_float,
            (SimpleNamespace(example_id="zero", row=zero_float[0]),),
        ))
        self.assertFalse(learning_export_rows_align(
            ((True, 1, 2, 1),), ((True, 1, 2, 1),),
            (SimpleNamespace(example_id="bool", row=(True, 1, 2, 1)),),
        ))
        oversized = 10 ** 5000
        self.assertFalse(learning_export_rows_align(
            ((oversized, 0, 0, 1),), ((oversized, 0, 0, 1),),
            (SimpleNamespace(example_id="oversized", row=(oversized, 0, 0, 1)),),
        ))

    def test_temporal_export_mapping_requires_ordered_typed_rows_and_segments(self):
        rows = ((100.0, -12, 30, -1), (100.1, 0, 30, 0), (100.2, 12, 30, 1))
        trained = tuple((row[0] - rows[0][0], *row[1:]) for row in rows)
        examples = tuple(
            SimpleNamespace(
                example_id=f"temporal-{index}", row=row,
                temporal_order=index, temporal_segment=4,
            )
            for index, row in enumerate(rows)
        )
        checkpoint = {
            "samples": [list(row) for row in trained],
            "segments": [4, 4, 4],
        }
        self.assertEqual(temporal_export_mapping(checkpoint, trained, examples), (0, 1, 2))
        out_of_order = (
            examples[1],
            SimpleNamespace(
                example_id=examples[0].example_id, row=examples[0].row,
                temporal_order=1, temporal_segment=examples[0].temporal_segment,
            ),
            examples[2],
        )
        self.assertIsNone(temporal_export_mapping(checkpoint, trained, out_of_order))
        wrong_action_type = [list(row) for row in trained]
        wrong_action_type[1][3] = 0.0
        self.assertIsNone(temporal_export_mapping(
            {"samples": wrong_action_type, "segments": [4, 4, 4]},
            trained, examples,
        ))

    def test_export_readback_is_bounded_and_distinguishes_mismatch_from_read_failure(self):
        class ReadSpy:
            def __init__(self, wrapped, requests):
                self.wrapped = wrapped
                self.requests = []
                self.requests_sink = requests

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.wrapped.close()
                return False

            def fileno(self):
                return self.wrapped.fileno()

            def read(self, size):
                self.requests.append(size)
                self.requests_sink.extend(self.requests[-1:])
                return self.wrapped.read(size)

        expected = b"zip"
        real_open = Path.open
        for actual, expected_result in (
                (expected, "verified"), (b"zix", "mismatch"),
                (b"zip-extra", "mismatch"), (b"zi", "mismatch")):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "synthetic.zip"
                path.write_bytes(actual)
                read_sizes = []

                def open_spy(target, *args, **kwargs):
                    return ReadSpy(real_open(target, *args, **kwargs), read_sizes)

                with patch.object(Path, "open", open_spy):
                    self.assertEqual(verify_exported_bytes(path, expected), expected_result)
                self.assertEqual(read_sizes, [len(expected) + 1])

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.zip"
            path.write_bytes(expected)
            with patch.object(Path, "open", side_effect=OSError("synthetic readback failure")):
                self.assertEqual(verify_exported_bytes(path, expected), "unreadable")

            before = path.lstat()
            replaced_identity = SimpleNamespace(
                st_mode=before.st_mode, st_dev=before.st_dev,
                st_ino=before.st_ino + 1,
                st_file_attributes=getattr(before, "st_file_attributes", 0),
            )
            with patch.object(Path, "lstat", side_effect=(before, replaced_identity)):
                self.assertEqual(verify_exported_bytes(path, expected), "unreadable")

        unsafe_metadata = (
            SimpleNamespace(
                st_mode=stat.S_IFREG, st_dev=1, st_ino=1,
                st_file_attributes=0x400,
            ),
            SimpleNamespace(st_mode=stat.S_IFLNK, st_dev=1, st_ino=2,
                            st_file_attributes=0),
            SimpleNamespace(st_mode=stat.S_IFDIR, st_dev=1, st_ino=3,
                            st_file_attributes=0),
        )
        for metadata in unsafe_metadata:
            with patch.object(Path, "lstat", return_value=metadata), \
                    patch.object(Path, "open") as blocked_open:
                self.assertEqual(
                    verify_exported_bytes("synthetic.zip", expected), "unreadable",
                )
            blocked_open.assert_not_called()
        with self.assertRaises(ValueError):
            read_export_bytes_bounded("synthetic.zip", True)

    def test_export_callbacks_gate_success_on_bounded_verification_and_selected_context(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        for name in ("export_selected", "export_visual_project", "export_comparison_set"):
            function = nested[name]
            self.assertIn("run_one_export_at_a_time", {
                decorator.id for decorator in function.decorator_list
                if isinstance(decorator, ast.Name)
            })
            self.assertTrue(any(
                isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "verify_exported_bytes"
                for node in ast.walk(function)
            ))
            self.assertFalse(any(
                isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "read_bytes"
                for node in ast.walk(function)
            ))

        exporter = nested["export_selected"]
        exporter_source = ast.unparse(exporter)
        data_watch = next(
            node for node in ast.walk(exporter)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "data_watch"
                    for target in node.targets)
        ).value
        data_watch_values = {
            key.value: value for key, value in zip(data_watch.keys, data_watch.values)
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
        self.assertEqual(ast.unparse(data_watch_values["watch_visual_tree"]), "bool(selected_visual_snapshot)")
        self.assertIs(ast.literal_eval(data_watch_values["watch_export_options"]), True)
        self.assertIn("package_writer_returned", exporter_source)
        self.assertIn("package_verified", exporter_source)
        state_gate = next(
            node for node in ast.walk(exporter)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "package_state_current"
        )
        gate_calls = [node for node in ast.walk(state_gate)
                      if isinstance(node, ast.Call)
                      and isinstance(node.func, ast.Name)
                      and node.func.id == "record_recent_project"]
        gate_assignments = [node for node in ast.walk(state_gate)
                            if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name)
                                    and target.id == "model_source"
                                    for target in node.targets)]
        self.assertEqual(len(gate_calls), 1)
        self.assertEqual(len(gate_assignments), 1)
        visual_gate = next(node for node in state_gate.body
                           if isinstance(node, ast.If) and isinstance(node.test, ast.Name)
                           and node.test.id == "selected_visual_projects")
        self.assertEqual(ast.unparse(visual_gate.body[0]),
                         "remember_exported_visual_projects(selected_visual_projects, package_data)")
        direct = nested["export_visual_project"]
        direct_gate = next(node for node in direct.body if isinstance(node, ast.If)
                           and ast.unparse(node.test) == "readback == 'verified'")
        self.assertEqual(ast.unparse(direct_gate.body[0]),
                         "remember_exported_visual_projects((project,), plan.data)")
        model_gate = next(node for node in state_gate.body
                          if isinstance(node, ast.If) and isinstance(node.test, ast.Name)
                          and node.test.id == "include_play_style")
        history_call = next(
            node for node in ast.walk(model_gate)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "observe_export"
        )
        self.assertEqual(ast.unparse(history_call.args[0]), "fingerprint")
        self.assertEqual({keyword.arg: ast.unparse(keyword.value) for keyword in history_call.keywords},
                         {"include_review": "include_review",
                          "include_temporal": "selected_temporal_policy is not None"})
        self.assertEqual(sum(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                             and node.func.attr == "observe_export" for node in ast.walk(exporter)), 1)

        capture = nested["capture_export_context"]
        gated_review = next(
            node for node in ast.walk(capture)
            if isinstance(node, ast.If)
            and "watch_examples or watch_model" in ast.unparse(node.test)
        )
        self.assertIn("review_tree.selection()", ast.unparse(gated_review))
        log_branch = next(
            node for node in ast.walk(capture)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name) and node.test.id == "watch_log"
        )
        self.assertNotIn("review_tree.selection()", ast.unparse(log_branch))
        export_options_branch = next(
            node for node in ast.walk(capture)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "watch_export_options"
        )
        export_options_source = ast.unparse(export_options_branch)
        self.assertIn("visual_export_tree.selection()", export_options_source)
        self.assertIn("else ()", export_options_source)
        self.assertNotIn("visual_projects", export_options_source)
        visual_watch = next(
            node for node in ast.walk(capture)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "watch_visual_tree"
        )
        self.assertIn("visual_project_export_snapshot", ast.unparse(visual_watch))
        self.assertIn("learning_tabs.select()", ast.unparse(capture))
        self.assertIn("visual_export_button", ast.unparse(nested["run_one_export_at_a_time"]))

    def test_learning_zip_details_verify_exact_bytes_before_folding(self):
        # OpenAI-Codex_SourceCode05
        from zipfile import ZipFile

        contents = {"manifest.json": b'{"version":1}', "samples.json": b"[]"}
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            for name, data in contents.items():
                archive.writestr(name, data)
        data = buffer.getvalue()
        entries = tuple(SimpleNamespace(name=name, size_bytes=len(value),
                                        sha256=hashlib.sha256(value).hexdigest())
                        for name, value in contents.items())
        plan = SimpleNamespace(data=data, size_bytes=len(data),
                               sha256=hashlib.sha256(data).hexdigest(), entries=entries)
        text = ("Archive: example SHA-256\nmanifest.json: example SHA-256\n"
                "Format: v1\nRecorded source category: manual\nFields: actions")
        summary, details = scope_module.learning_zip_preview_details(plan, text)
        self.assertEqual(summary, "Format: v1\nRecorded source category: manual\nFields: actions")
        self.assertIn(plan.sha256, details)
        for entry in entries:
            self.assertIn(entry.sha256, details)
        plan.sha256 = "0" * 64
        with self.assertRaises(ValueError):
            scope_module.learning_zip_preview_details(plan, text)
        plan.sha256 = hashlib.sha256(data).hexdigest()
        plan.entries = (SimpleNamespace(name=entries[0].name, size_bytes=entries[0].size_bytes,
                                        sha256="0" * 64), entries[1])
        with self.assertRaises(ValueError):
            scope_module.learning_zip_preview_details(plan, text)

    def test_selected_numeric_zip_folds_details_and_writes_only_the_confirmed_exact_plan(self):
        # OpenAI-Codex_SourceCode05
        from functools import wraps
        from itertools import product
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.perception.numeric_selection import format_numeric_selection_preview
        source = ast.parse(inspect.getsource(scope_module.main))
        callbacks = {node.name: node for node in ast.walk(source) if isinstance(node, ast.FunctionDef)}
        callbacks_to_compile = [callbacks[name] for name in ("run_one_export_at_a_time", "export_numeric_selection")]
        model = PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            model.record(index / 32, action * 50, 5, action)
        self.assertTrue(model.train())
        plan = prepare_package_preview(model, source_category="manual_keyboard",
                                       consent_scope="this_local_export_only")
        selection = SimpleNamespace(
            package=plan, source_counts=(("manual_keyboard", 20),),
            reloaded_prediction=(-1, "supported"), review_fields=None,
            selected_count=20, total_count=20,
        )
        for decision, locale in product(("cancel", "accept", "destination-changed"), display_language.LANGUAGE_NAMES):
            with self.subTest(decision=decision, locale=locale), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "colour {0} 數值.zip"

                def translate(template):
                    for fact in (path.name, plan.sha256, *(member.sha256 for member in plan.entries)):
                        self.assertNotIn(fact, template)
                    return display_language.text(template, locale)

                def confirm(_tk, _ttk, _root, title, summary, *, hash_details):
                    self.assertEqual(title, translate("Review selected numeric examples"))
                    self.assertTrue(env["export_operation_active"][0])
                    self.assertIs(_root, env["root"])
                    self.assertIsNone(env["export_numeric_selection"]())
                    self.assertFalse(path.exists())
                    self.assertIn(path.name, summary)
                    self.assertIn(translate("ZIP v{0} · {1} bytes").format(4, len(plan.data)), summary)
                    self.assertNotIn("SHA-256", summary)
                    self.assertIn(translate("Archive: {0} bytes · SHA-256 {1}").format(
                        f"{len(plan.data):,}", plan.sha256,
                    ), hash_details)
                    for member in plan.entries:
                        self.assertIn(translate("{0}: {1} bytes · SHA-256 {2}").format(
                            member.name, f"{member.size_bytes:,}", member.sha256,
                        ), hash_details)
                    if decision == "destination-changed":
                        path.write_bytes(b"keep existing file")
                    return decision != "cancel"

                env = dict(
                    active_page="learning_data", learning_content="numeric",
                    learning_tabs=SimpleNamespace(select=lambda: "numeric"),
                    comparison_busy=False, teach_round_busy=False, teach_round_active=False,
                    learning_change_busy=[False], review_tree=SimpleNamespace(selection=lambda: ("1",)),
                    model=model, review_examples=(), comparison_holdout_snapshot=(),
                    capture_export_context=Mock(return_value=object()),
                    prepare_learning_file_dialog=Mock(return_value=True),
                    export_context_is_current=Mock(return_value=True),
                    comparison_holdout_for_selection=Mock(return_value=()),
                    prepare_numeric_selection=Mock(return_value=selection),
                    numeric_selection_review_choice=SimpleNamespace(get=lambda: False, set=Mock()),
                    wraps=wraps, export_operation_active=[False],
                    export_button=Mock(), learning_export_button=Mock(), export_comparison_button=Mock(),
                    visual_export_button=Mock(), export_numeric_button=Mock(),
                    visual_project=SimpleNamespace(examples=()),
                    update_export_button=Mock(), update_review_selection_controls=Mock(),
                    format_numeric_selection_preview=format_numeric_selection_preview,
                    status=SimpleNamespace(set=Mock()), tk=object(), ttk=object(), root=object(),
                    filedialog=SimpleNamespace(asksaveasfilename=Mock(return_value=str(path))), Path=Path,
                    learning_zip_preview_details=scope_module.learning_zip_preview_details,
                    zip_preview_translator=lambda: translate,
                    confirm_scrolled_preview=Mock(side_effect=confirm),
                    save_package_preview=Mock(wraps=save_package_preview),
                    verify_exported_bytes=Mock(wraps=verify_exported_bytes),
                )
                exec(compile(ast.Module(body=callbacks_to_compile, type_ignores=[]),
                             "<scope callback>", "exec"), env)
                env["export_numeric_selection"]()
                env["confirm_scrolled_preview"].assert_called_once()
                self.assertFalse(env["export_operation_active"][0])
                env["numeric_selection_review_choice"].set.assert_called_once_with(False)
                env["update_review_selection_controls"].assert_called_once_with(invalidate=False)
                env["export_numeric_button"].configure.assert_called_once_with(state="disabled")
                env["prepare_numeric_selection"].assert_called_once_with(
                    model, (), ("1",), excluded_ids=(), include_review=False,
                )
                env["filedialog"].asksaveasfilename.assert_called_once_with(
                    parent=env["root"], title="Export selected examples",
                    filetypes=[("ShadowPlayer learning ZIP", "*.zip")],
                    defaultextension=".zip", confirmoverwrite=False,
                )
                if decision == "accept":
                    self.assertIs(env["save_package_preview"].call_args.args[0], plan)
                    env["save_package_preview"].assert_called_once_with(plan, path)
                    env["verify_exported_bytes"].assert_called_once_with(path, plan.data)
                    self.assertIn("saved and verified", env["status"].set.call_args.args[0])
                    self.assertEqual(path.read_bytes(), plan.data)
                else:
                    env["save_package_preview"].assert_not_called()
                    env["verify_exported_bytes"].assert_not_called()
                    if decision == "cancel":
                        env["status"].set.assert_called_with("Export cancelled. No copy was saved.")
                        self.assertFalse(path.exists())
                    else:
                        env["status"].set.assert_called_with(
                            "The selection or destination changed. No copy was saved.",
                        )
                        self.assertEqual(path.read_bytes(), b"keep existing file")

    def test_learning_zip_confirmation_defaults_to_cancel_and_preserves_write_gates(self):
        # OpenAI-Codex_SourceCode05
        source_path = (Path(__file__).resolve().parents[3] / "src" / "python"
                       / "shadowplayer_worker" / "app" / "scope_preview.py")
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        export = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "export_selected")
        calls = {node.func.id: node.lineno for node in ast.walk(export)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        self.assertLess(calls["learning_zip_preview_details"], calls["confirm_scrolled_preview"])
        self.assertLess(calls["confirm_scrolled_preview"], calls["save_package_preview"])
        confirm = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                       and node.name == "confirm_scrolled_preview")
        source = ast.unparse(confirm)
        self.assertIn("cancel_button.focus_set()", source)
        self.assertIn("dialog.bind('<Escape>'", source)
        self.assertIn("answer = [False]", source)

    def test_zip_preview_text_fields_allow_forward_and_reverse_tab_without_confirming(self):
        # OpenAI-Codex_SourceCode01
        parent = object()
        dialog = Mock()
        dialog.winfo_screenwidth.return_value = 1024
        dialog.winfo_screenheight.return_value = 768
        summary, details = Mock(), Mock()
        toggle, cancel, confirm = Mock(), Mock(), Mock()
        tk = SimpleNamespace(Toplevel=Mock(return_value=dialog),
                             Text=Mock(side_effect=(summary, details)))
        ttk = SimpleNamespace(Frame=Mock(), Scrollbar=Mock(),
                              Button=Mock(side_effect=(toggle, cancel, confirm)))

        def verify_traversal():
            cancel_widget = ttk.Button.call_args_list[1]
            self.assertEqual(cancel_widget.kwargs["default"], "active")
            cancel.focus_set.assert_called_once_with()
            details.grid_remove.assert_called_once_with()
            ttk.Button.call_args_list[0].kwargs["command"]()
            self.assertEqual(details.grid.call_count, 2)

            for field, previous, following in ((summary, cancel, toggle), (details, toggle, cancel)):
                with self.subTest(field=field):
                    field.configure.assert_any_call(state="disabled")
                    field.tk_focusPrev.return_value = previous
                    field.tk_focusNext.return_value = following
                    handlers = dict(call.args for call in field.bind.call_args_list)
                    self.assertEqual(set(handlers), {"<Tab>", "<Shift-Tab>", "<ISO_Left_Tab>"})
                    previous.focus_set.reset_mock()
                    following.focus_set.reset_mock()
                    self.assertEqual(handlers["<Tab>"](object()), "break")
                    following.focus_set.assert_called_once_with()
                    previous.focus_set.assert_not_called()
                    for sequence in ("<Shift-Tab>", "<ISO_Left_Tab>"):
                        previous.focus_set.reset_mock()
                        self.assertEqual(handlers[sequence](object()), "break")
                        previous.focus_set.assert_called_once_with()
                    dialog.destroy.assert_not_called()
                    confirm.focus_set.assert_not_called()

            cancel_widget.kwargs["command"]()

        dialog.wait_window.side_effect = verify_traversal
        self.assertFalse(scope_module.confirm_scrolled_preview(
            tk, ttk, parent, "Review ZIP", "Immutable summary", hash_details="Synthetic SHA-256",
        ))
        dialog.grab_set.assert_called_once_with()
        dialog.destroy.assert_called_once_with()
        summary.insert.assert_called_once_with("1.0", "Immutable summary")
        details.insert.assert_called_once_with("1.0", "Synthetic SHA-256")

    def test_learning_zip_export_requires_preview_confirmation_before_exact_plan_save(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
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
        self.assertLess(line_for("format_package_preview"), line_for("learning_zip_preview_details"))
        self.assertLess(line_for("learning_zip_preview_details"), line_for("confirm_scrolled_preview"))
        self.assertLess(line_for("confirm_scrolled_preview"), line_for("save_package_preview"))
        preview_call = next(node for node in calls
                            if isinstance(node.func, ast.Name)
                            and node.func.id == "prepare_package_preview")
        keywords = {item.arg: item.value for item in preview_call.keywords}
        self.assertIsInstance(keywords["source_category"], ast.Name)
        self.assertEqual(keywords["source_category"].id, "category")
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "aggregate_source_categories"
            for node in ast.walk(export)
        ))
        candidate_builder = next(node for node in ast.walk(module)
                                 if isinstance(node, ast.FunctionDef)
                                 and node.name == "prepare_ai_review_candidate")
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "can_append"
            for node in ast.walk(candidate_builder)
        ))
        review = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "review_ai")
        candidate_call = next(node for node in ast.walk(review)
                              if isinstance(node, ast.Call)
                              and isinstance(node.func, ast.Name)
                              and node.func.id == "prepare_ai_review_candidate")
        callbacks = {keyword.arg: keyword.value for keyword in candidate_call.keywords}
        self.assertIsInstance(callbacks["can_append"], ast.Name)
        self.assertEqual(callbacks["can_append"].id, "can_append_reviewed_ai_example")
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

    def test_region_analysis_accepts_discrete_and_continuous_model_actions(self):
        from shadowplayer_worker.practice import visual_play

        frame = SimpleNamespace(size=(480, 300))
        model = SimpleNamespace(ready=True, sample_count=12)
        for action, expected in (
                (-1, "Left"), (0, "Stay"), (1, "Right"),
                (0.25, "Right · strength 0.25"),
                (-0.75, "Left · strength 0.75"), (0.0, "Stay · strength 0.00"),
                (1.0, "Right · strength 1.00"), (-1.0, "Left · strength 1.00"),
                (None, "Unknown")):
            model.predict_supported = Mock(return_value=action)
            with patch.object(visual_play, "observe", return_value=(12.5, 80.0)), \
                    patch.object(visual_play, "choose_action", return_value=1):
                result = analyze_retained_scope(
                    frame, None, None, "Primary display selection",
                    (0, 0, 480, 300), (480, 300), model, "in-memory demonstration",
                )
            self.assertEqual(format_model_action(result.model_action), expected)
            text = format_analysis(result)
            self.assertIn("PlayStyle prediction:", text)
            self.assertIn("Model source: in-memory demonstration (12 samples).", text)

    def test_region_analysis_rejects_bool_nonfinite_and_out_of_range_actions(self):
        from shadowplayer_worker.practice import visual_play

        frame = SimpleNamespace(size=(480, 300))
        model = SimpleNamespace(ready=True, sample_count=12)
        for action in (True, float("nan"), float("inf"), -float("inf"),
                       1.01, -1.01, 10 ** 400):
            model.predict_supported = Mock(return_value=action)
            with self.subTest(action=repr(action)), \
                    patch.object(visual_play, "observe", return_value=(0.0, 1.0)), \
                    patch.object(visual_play, "choose_action", return_value=0), \
                    self.assertRaisesRegex(ValueError, "invalid action"):
                analyze_retained_scope(
                    frame, None, None, "Primary display selection",
                    (0, 0, 480, 300), (480, 300), model, "memory",
                )

    def test_single_frame_analysis_does_not_advance_temporal_policy(self):
        from shadowplayer_worker.practice import visual_play

        class TemporalOnly:
            ready = True
            sample_count = 24

            def observe(self, *_args):
                raise AssertionError("A one-frame preview must not advance temporal history")

        frame = SimpleNamespace(size=(480, 300))
        with patch.object(visual_play, "observe", return_value=(8.0, 90.0)), \
                patch.object(visual_play, "choose_action", return_value=0):
            result = analyze_retained_scope(
                frame, None, None, "Primary display selection",
                (0, 0, 480, 300), (480, 300), TemporalOnly(), "temporal model",
            )
        self.assertIsNone(result.model_action)
        self.assertIn("TemporalImitation prediction: Unknown", format_analysis(result))
        self.assertIn("did not advance or reset", format_analysis(result))

    def test_learning_file_preflight_stops_teaching_then_pauses_without_resume(self):
        self.assertEqual(learning_io_preflight_actions("stopped", False, False), ())
        self.assertEqual(learning_io_preflight_actions("stopped", False, True), ("pause_preview",))
        self.assertEqual(
            learning_io_preflight_actions("recording", True, True),
            ("stop_visual_teaching", "pause_preview"),
        )
        self.assertEqual(
            learning_io_preflight_actions("paused", False, True),
            ("stop_visual_teaching", "pause_preview"),
        )

        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        prepare = nested["prepare_learning_file_dialog"]
        calls = [node for node in ast.walk(prepare) if isinstance(node, ast.Call)]
        action_call = next(node for node in calls
                           if isinstance(node.func, ast.Name)
                           and node.func.id == "learning_io_preflight_actions")
        self.assertEqual(len(action_call.args), 3)
        for action in ("stop_visual_teaching", "pause_monitoring"):
            self.assertTrue(any(
                isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == action
                for node in calls
            ))

        for name, dialog_name in (
            ("load_model", "askopenfilename"),
            ("load_visual_project", "askopenfilename"),
            ("export_visual_project", "asksaveasfilename"),
            ("export_selected", "asksaveasfilename"),
        ):
            body = nested[name]
            lines = {node.lineno: node for node in ast.walk(body) if isinstance(node, ast.Call)}
            preflight_line = min(
                line for line, node in lines.items()
                if isinstance(node.func, ast.Name)
                and node.func.id == "prepare_learning_file_dialog"
            )
            dialog_line = min(
                line for line, node in lines.items()
                if isinstance(node.func, ast.Attribute) and node.func.attr == dialog_name
            )
            self.assertLess(preflight_line, dialog_line, name)
        self.assertNotIn("start_monitoring", {
            node.func.id for node in ast.walk(nested["load_model"])
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        })
        self.assertLess(
            min(node.lineno for node in ast.walk(nested["load_recent_project"])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "prepare_learning_file_dialog"),
            min(node.lineno for node in ast.walk(nested["load_recent_project"])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "read_selected_learning_zip"),
        )

    def test_added_ai_training_row_uses_the_reviewed_request_mode(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        candidate_builder = next(node for node in module.body
                                 if isinstance(node, ast.FunctionDef)
                                 and node.name == "prepare_ai_review_candidate")
        additions = [node for node in ast.walk(candidate_builder)
                     if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Name)
                     and node.func.id == "append_example"]
        self.assertEqual(len(additions), 1)
        mode = next(keyword.value for keyword in additions[0].keywords
                    if keyword.arg == "ai_mode")
        self.assertIsInstance(mode, ast.IfExp)
        self.assertEqual(mode.orelse.value, "unknown")
        self.assertEqual(ast.unparse(mode.test.left), "sample_mode")
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        review = next(node for node in ast.walk(main)
                      if isinstance(node, ast.FunctionDef) and node.name == "review_ai")
        candidate_call = next(node for node in ast.walk(review)
                              if isinstance(node, ast.Call)
                              and isinstance(node.func, ast.Name)
                              and node.func.id == "prepare_ai_review_candidate")
        request_mode = next(keyword.value for keyword in candidate_call.keywords
                            if keyword.arg == "sample_mode")
        self.assertIsInstance(request_mode, ast.IfExp)
        self.assertIsInstance(request_mode.test, ast.Compare)
        self.assertIsInstance(request_mode.test.left, ast.Name)
        self.assertEqual(request_mode.test.left.id, "review_config")
        self.assertEqual(request_mode.orelse.value, "unknown")
        self.assertIn("review_config.mode", ast.unparse(request_mode))
        self.assertNotIn("provider", ast.unparse(request_mode).casefold())
        self.assertNotIn("model", ast.unparse(request_mode).casefold())

    def test_ai_request_mailbox_rejects_malformed_or_unclaimed_results_without_consuming_slot(self):
        mailbox = AIRequestMailbox(14)
        valid = (14, "result", (1.0, 2.0), None)
        self.assertFalse(mailbox.publish(valid))
        self.assertTrue(mailbox.claim_worker())
        self.assertFalse(mailbox.claim_worker())
        for malformed in (
            (True, "result", (1.0, 2.0), None),
            (14.0, "result", (1.0, 2.0), None),
            (13, "result", (1.0, 2.0), None),
            (14,),
            (14, "result"),
            (14, "result", (1.0, 2.0), None, "extra"),
        ):
            self.assertFalse(mailbox.publish(malformed))
        self.assertTrue(mailbox._results.empty())
        self.assertTrue(mailbox.publish(valid))
        self.assertFalse(mailbox.publish(valid))
        self.assertEqual(mailbox.take(), valid)

    def test_ai_request_mailbox_authorizes_one_send_and_cancels_unsent_work(self):
        mailbox = AIRequestMailbox(22)
        self.assertTrue(mailbox.claim_worker())
        calls = []
        self.assertTrue(mailbox.authorize_send(lambda: calls.append("send") or True))
        self.assertFalse(mailbox.authorize_send(lambda: calls.append("duplicate") or True))
        self.assertEqual(calls, ["send"])
        self.assertTrue(mailbox.cancel())
        self.assertFalse(mailbox.publish((22, "late", None, None)))

        unsent = AIRequestMailbox(23)
        self.assertFalse(unsent.cancel())
        self.assertFalse(unsent.claim_worker())
        self.assertFalse(unsent.authorize_send(lambda: self.fail("cancelled work was authorized")))

    # OpenAI-Codex_SourceCode01: expiry at the final atomic authorization boundary.
    def test_ai_request_mailbox_rechecks_deadline_after_authorizer(self):
        seconds = [500.0]
        mailbox = AIRequestMailbox(24, clock=lambda: seconds[0])
        mailbox.start_review_deadline()
        self.assertTrue(mailbox.claim_worker())
        seconds[0] = 529.0

        def decision():
            seconds[0] = 530.0
            return True

        self.assertFalse(mailbox.authorize_send(decision))
        self.assertFalse(mailbox.send_authorized)
        self.assertFalse(mailbox.publish((24, "late", None, None)))
        self.assertFalse(mailbox.cancel())
        self.assertTrue(mailbox.deadline_reached())
        self.assertEqual(mailbox.poll_delay_ms(), 1)

    def test_ai_review_endpoint_keeps_independent_paths_and_normalizes_default_ports(self):
        key = scope_module._ai_review_endpoint_key
        self.assertEqual(key("https://example.invalid/v1/chat/completions"),
                         key("https://EXAMPLE.INVALID:443/v1/chat/completions"))
        self.assertNotEqual(key("https://example.invalid:444/v1/chat/completions"),
                            key("https://example.invalid/v1/chat/completions"))
        self.assertNotEqual(key("https://example.invalid/v1/messages"),
                            key("https://example.invalid/v1/chat/completions"))

    def test_ai_display_and_invalidation_failures_clear_only_the_current_request(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef)
        }
        poll = nested["poll_ai"]
        render_tries = [node for node in ast.walk(poll)
                        if isinstance(node, ast.Try)
                        and any(isinstance(child, ast.Call)
                                and isinstance(child.func, ast.Name)
                                and child.func.id == "render_ai_result"
                                for child in ast.walk(node))]
        self.assertEqual(len(render_tries), 1)
        render_handler = render_tries[0].handlers[0]
        self.assertIsNotNone(render_handler.type)
        handler_text = ast.unparse(render_handler)
        self.assertIn("ai_inspection = ai_observation = None", handler_text)
        self.assertIn("ai_result_request_token = None", handler_text)
        self.assertIn("ai_inspection is result", handler_text)

        invalidate = nested["invalidate_analysis"]
        invalidate_text = ast.unparse(invalidate)
        self.assertIn("request_was_sent", invalidate_text)
        self.assertIn("active_mailbox.cancel()", invalidate_text)
        self.assertLess(
            next(node.lineno for node in ast.walk(invalidate)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and node.func.attr == "cancel"),
            next(node.lineno for node in ast.walk(invalidate)
                 if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == "ai_worker_busy"
                         for target in node.targets)),
        )
        self.assertIn("may have reached the provider", invalidate_text)

    def test_ai_review_candidate_isolated_from_ledger_and_example_failures(self):
        model = PlayStyle()
        for index in range(12):
            model.record(index * 0.04, float(index), 20.0, (-1, 0, 1)[index % 3])
        self.assertTrue(model.train())
        original_rows = model.recorded_samples()
        original_quality = model.teach_quality

        class FakeLedger:
            def __init__(self, *, fail=False):
                self._records = []
                self.fail = fail

            @property
            def records(self):
                return tuple(self._records)

            def record(self, *args, **kwargs):
                self._records.append((args, kwargs))
                if self.fail:
                    raise RuntimeError("synthetic ledger failure")

        base_ledger = FakeLedger()
        base_ledger._records.append(("previous",))
        suggestion = ActionSuggestion("right", "synthetic reason", 0.9)

        def add_label(candidate, _suggestion, dx, dy, *, accepted):
            self.assertIs(accepted, True)
            candidate.record(candidate.latest_timestamp + 0.04, dx, dy, 1)
            return candidate.train()

        common = dict(
            model_factory=PlayStyle, ledger_factory=FakeLedger,
            add_label=add_label, can_append=lambda _model, _rows: True,
            append_example=append_reviewed_ai_example,
            mode="local", model_name="synthetic-model", provider="custom",
            sample_mode="local",
        )
        with self.assertRaisesRegex(RuntimeError, "synthetic ledger failure"):
            prepare_ai_review_candidate(
                model, (), base_ledger, suggestion, (20.0, 30.0), True, "accepted",
                ledger_factory=lambda: FakeLedger(fail=True), **{
                    key: value for key, value in common.items() if key != "ledger_factory"
                },
            )
        self.assertEqual(model.recorded_samples(), original_rows)
        self.assertEqual(model.teach_quality, original_quality)
        self.assertEqual(base_ledger.records, (("previous",),))

        with self.assertRaisesRegex(RuntimeError, "synthetic append failure"):
            prepare_ai_review_candidate(
                model, (), base_ledger, suggestion, (20.0, 30.0), True, "accepted",
                **{**common, "append_example": lambda *_args, **_kwargs:
                   (_ for _ in ()).throw(RuntimeError("synthetic append failure"))},
            )
        self.assertEqual(model.recorded_samples(), original_rows)
        self.assertEqual(base_ledger.records, (("previous",),))

        candidate = prepare_ai_review_candidate(
            model, (), base_ledger, suggestion, (20.0, 30.0), True, "accepted",
            **common,
        )
        self.assertTrue(candidate.model_changed)
        self.assertTrue(candidate.training_label_added)
        self.assertEqual(len(candidate.examples), 1)
        self.assertEqual(candidate.examples[0].ai_mode, "local")
        self.assertEqual(model.recorded_samples(), original_rows)
        self.assertEqual(base_ledger.records, (("previous",),))

        record_only = prepare_ai_review_candidate(
            model, (), base_ledger, suggestion, (20.0, 30.0), True, "accepted",
            **{**common, "add_label": lambda *_args, **_kwargs: False},
        )
        self.assertFalse(record_only.model_changed)
        self.assertFalse(record_only.training_label_added)
        self.assertIs(record_only.model, model)
        self.assertEqual(record_only.examples, ())
        self.assertEqual(record_only.ledger.records[-1][1]["training_label_added"], False)

    def test_learning_replacement_transaction_faults_and_stale_state(self):
        from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

        class Host:
            def __init__(self, old, new, fault=None, restore_fault=False):
                self.policy = old
                self.old = old
                self.new = new
                self.fault = fault
                self.restore_fault = restore_fault
                self.calls = []

            def replace(self, candidate):
                self.calls.append(candidate)
                if candidate is self.old and self.restore_fault:
                    return False
                if candidate is self.new:
                    if self.fault == "before_false":
                        return False
                    if self.fault == "before_error":
                        raise RuntimeError("synthetic failure")
                    self.policy = candidate
                    if self.fault == "after_false":
                        return False
                    if self.fault == "after_error":
                        raise RuntimeError("synthetic failure")
                    if self.fault == "wrong_host":
                        self.policy = object()
                    return candidate
                self.policy = candidate
                return candidate

        def controller(host):
            return EmbeddedPlayController(
                None, "Teach", host.old, lambda *_: None, lambda *_: None,
                host.replace, lambda: None, get_policy=lambda: host.policy,
            )

        for index in range(2):
            for fault in ("before_false", "before_error", "after_false", "after_error", "wrong_host"):
                with self.subTest(controller=index, fault=fault):
                    hosts = [Host(object(), object()) for _ in range(2)]
                    hosts[index].fault = fault
                    controllers = [controller(host) for host in hosts]
                    published = []
                    with self.assertRaises(RuntimeError):
                        scope_module.commit_learning_replacement(
                            tuple((c, h.new) for c, h in zip(controllers, hosts)),
                            is_current=lambda: True,
                            publish=lambda: published.append(True),
                        )
                    self.assertEqual(published, [])
                    for c, h in zip(controllers, hosts):
                        self.assertIs(c.policy, h.old)
                        self.assertIs(h.policy, h.old)

        hosts = [Host(object(), object()) for _ in range(2)]
        controllers = [controller(host) for host in hosts]
        state = {"current": True, "projects": [], "published": False}

        def install():
            state["projects"].append("new")
            state["current"] = False
            return ("new",)

        def rollback(names):
            self.assertEqual(names, ("new",))
            state["projects"].clear()

        with self.assertRaises(RuntimeError):
            scope_module.commit_learning_replacement(
                tuple((c, h.new) for c, h in zip(controllers, hosts)),
                is_current=lambda: state["current"], install=install, rollback=rollback,
                publish=lambda: state.update(published=True),
            )
        self.assertEqual(state["projects"], [])
        self.assertFalse(state["published"])
        for c, h in zip(controllers, hosts):
            self.assertIs(c.policy, h.old)
            self.assertIs(h.policy, h.old)

        state["current"] = True
        scope_module.commit_learning_replacement(
            tuple((c, h.new) for c, h in zip(controllers, hosts)),
            is_current=lambda: state["current"],
            install=lambda: ("new",), rollback=rollback,
            publish=lambda: state.update(published=True),
        )
        self.assertTrue(state["published"])
        for c, h in zip(controllers, hosts):
            self.assertIs(c.policy, h.new)
            self.assertIs(h.policy, h.new)

    def test_prepared_learning_install_uses_current_state_and_selected_strategy(self):
        import textwrap
        from shadowplayer_worker.learning.play_style import PlayStyle
        from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        names = ("learning_replacement_snapshot", "install_prepared_learning_state")
        functions = [
            next(n for n in ast.walk(main) if isinstance(n, ast.FunctionDef) and n.name == name)
            for name in names
        ]
        wrapper = (
            "def build():\n"
            "    model = seed_model\n"
            "    temporal_policy = temporal_runtime_policy = None\n"
            "    review_examples = ()\n"
            "    model_source = None\n"
            "    model_source_category = 'unknown'\n"
        )
        wrapper += textwrap.indent("\n\n".join(ast.unparse(n) for n in functions), "    ")
        wrapper += "\n    return learning_replacement_snapshot, install_prepared_learning_state, lambda: model\n"

        for fault in (None, "page", "rows", "stop"):
            with self.subTest(fault=fault):
                old = PlayStyle()
                new = PlayStyle()
                hosts = [[old], [old]]
                controllers = []
                for host in hosts:
                    def replace_policy(candidate, host=host):
                        host[0] = candidate
                        return candidate

                    controllers.append(EmbeddedPlayController(
                        None, "Teach", old, lambda *_: None, lambda *_: None,
                        replace_policy, lambda: None, get_policy=lambda host=host: host[0],
                    ))
                project = SimpleNamespace(examples=())
                namespace = vars(scope_module).copy()
                namespace.update(
                    seed_model=old, teach_controller=controllers[0], imitate_controller=controllers[1],
                    visual_projects={"Visual project 1": project}, visual_project=project,
                    visual_project_number=1, visual_project_var=SimpleNamespace(get=lambda: "Visual project 1"),
                    ai_reviews=SimpleNamespace(records=()), teach_round_revision=2,
                    pending_teach_outcome=None, pending_teach_plan=None, pending_teach_stale=False,
                    teach_round_undo_token=None, teach_round_undo_revision=None,
                    teach_round_undo_metadata=None, teach_round_temporal_selected=False,
                    teach_round_comparison_baseline=None, active_page="learning_data",
                    imitation_strategy=SimpleNamespace(get=lambda: "PlayStyle"),
                    learning_tabs=SimpleNamespace(select=lambda: "learning"),
                    review_tree=SimpleNamespace(selection=lambda: ()),
                    ai_controller_sync_active=[False], ai_controller_sync_failed=[False],
                    ai_controller_sync_quality=[None], teach_round_policy_sync=[False],
                    stop_active_practice=lambda *_: None, clear=lambda *_: True,
                )

                def stop_supplement(_reason):
                    if fault == "stop":
                        namespace["active_page"] = "monitor"
                    return True

                namespace["stop_active_teach_supplement"] = stop_supplement
                exec(compile(wrapper, "<synthetic learning callback>", "exec"), namespace)
                snapshot, install, current_model = namespace["build"]()
                base = snapshot()
                if fault == "page":
                    namespace["active_page"] = "monitor"
                if fault == "rows":
                    old.record(0.0, 1, 50, 1)
                kwargs = dict(
                    replacement_model=new, replacement_temporal=None, replacement_examples=(),
                    source="Synthetic", category="unknown", clear_scope=True,
                )
                if fault:
                    with self.assertRaises(RuntimeError):
                        install(base, **kwargs)
                    self.assertIs(current_model(), old)
                    self.assertTrue(all(host[0] is old for host in hosts))
                else:
                    install(base, **kwargs)
                    self.assertIs(current_model(), new)
                    self.assertTrue(all(host[0] is new for host in hosts))

    def test_learning_replacement_restore_failure_disables_only_affected_controller(self):
        from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

        old, new = object(), object()
        host = [old]
        stopped = []

        def replace_policy(candidate):
            if candidate is old:
                return False
            host[0] = candidate
            return candidate

        controller = EmbeddedPlayController(
            None, "Teach", old, lambda *_: None, stopped.append, replace_policy,
            lambda: None, get_policy=lambda: host[0],
        )
        with self.assertRaises(ControllerPolicyRollbackError):
            scope_module.commit_learning_replacement(
                ((controller, new),), is_current=lambda: True,
                install=lambda: (_ for _ in ()).throw(RuntimeError("synthetic failure")),
                publish=lambda: self.fail("An uninstalled update was published"),
            )
        self.assertTrue(controller._policy_transaction_failed)
        self.assertTrue(stopped)

    def test_controller_policy_rollback_disables_failed_controller_and_restores_others(self):
        class FakeController:
            def __init__(self, policy, *, fail_restore=False, fail_new=False):
                self.policy = policy
                self.fail_restore = fail_restore
                self.fail_new = fail_new
                self.disabled = False
                self.stopped = 0
                self.calls = []

            def replace_policy_transactionally(self, candidate):
                self.calls.append(candidate)
                if candidate is not original[self] and self.fail_new:
                    return False
                if candidate is original[self] and self.fail_restore:
                    return False
                self.policy = candidate
                return True

            def _disable_policy_controller(self, _reason):
                self.disabled = True
                self._policy_transaction_failed = True
                self.stopped += 1

            def stop(self, _reason):
                self.stopped += 1

        original = {}
        first_old, second_old = object(), object()
        first_new, second_new = object(), object()
        first = FakeController(first_old, fail_restore=True)
        second = FakeController(second_old, fail_new=True)
        original[first], original[second] = first_old, second_old
        with self.assertRaises(ControllerPolicyRollbackError):
            replace_controller_policies_transactionally(
                ((first, first_new), (second, second_new)),
            )
        self.assertIs(first.policy, first_new)
        self.assertTrue(first.disabled)
        self.assertIs(second.policy, second_old)

        third_old, fourth_old = object(), object()
        third_new, fourth_new = object(), object()
        third = FakeController(third_new, fail_restore=True)
        fourth = FakeController(fourth_new)
        original[third], original[fourth] = third_old, fourth_old
        self.assertFalse(restore_controller_policies_individually(
            ((third, third_old), (fourth, fourth_old)),
        ))
        self.assertIs(third.policy, third_new)
        self.assertTrue(third.disabled)
        self.assertIs(fourth.policy, fourth_old)
        self.assertFalse(restore_controller_policies_individually(
            ((third, third_old),),
        ))
        self.assertTrue(third.disabled)

    def test_controller_rollback_quality_mirror_does_not_advance_teach_revision(self):
        class Policy:
            def __init__(self, quality):
                self.teach_quality = quality

        old_policy = Policy(("old", 3))
        new_policy = Policy(("new", 4))
        revision = [7]
        sync_state = [False]
        class FakeController:
            def __init__(self):
                self.policy = new_policy
                self._policy_transaction_failed = False

            def replace_policy_transactionally(self, candidate):
                self.policy = candidate
                quality_changed(candidate.teach_quality)
                return True

        controller = FakeController()

        def quality_changed(summary):
            if is_teach_policy_quality_mirror(
                    sync_state[0], summary, controller.policy.teach_quality):
                return
            revision[0] += 1

        def restore():
            return restore_controller_policies_individually(((controller, old_policy),))

        self.assertTrue(run_teach_policy_state_sync(sync_state, restore))
        self.assertIs(controller.policy, old_policy)
        self.assertEqual(revision[0], 7)
        self.assertFalse(sync_state[0])

    def test_visual_bundle_preview_uses_validated_rows_and_shared_region_grouping(self):
        feature = VisualFeature(
            luma_grid=(100,) * 384,
            chroma_grid=(60, 60) * 24,
            aspect_ratio_milli=1000,
            mean_luminance_q255=100,
            contrast_q255=20,
        )
        bounds = (0.1, 0.2, 0.3, 0.4)
        rows = tuple(
            VisualExample(
                example_id=index,
                feature=feature,
                label_id=1 if index < 3 else 2,
                confirmed_label="Menu" if index < 3 else "Play",
                relative_time_ms=0,
                segment_id=index,
                action=None,
                normalized_region=bounds,
                input_source="no_action",
            )
            for index in range(1, 5)
        )
        plan = prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=rows,
        )
        text = format_visual_bundle_preview(plan)
        self.assertIn("4 visual example(s) · 1 region group(s)", text)
        self.assertIn("PlayStyle row(s)", text)
        self.assertIn("Labels: Menu, Play", text)
        self.assertIn("Source category: unknown (describes PlayStyle rows only)", text)

        candidate = load_learning_project_bytes(plan.data)
        candidate_text = format_learning_candidate_preview(candidate, "visual.zip", "Temporal")
        self.assertIn("Visual teaching: 4 reviewed example(s) across 1 region group(s)", candidate_text)
        self.assertIn("Current selected imitation strategy remains Temporal", candidate_text)
        self.assertIsNone(candidate.play_style)
        self.assertNotIn("Visual-only", candidate_text)

        model = PlayStyle()
        for index in range(20):
            action = -1 if index < 10 else 1
            model.record(index / 30, action * 40, 8, action)
        self.assertTrue(model.train())
        mixed_plan = prepare_learning_bundle_preview(
            model, source_category="manual_keyboard",
            consent_scope="this_local_export_only",
            sample_sources=("manual_keyboard",) * model.sample_count,
            visual_examples=rows,
        )
        mixed_text = format_visual_bundle_preview(mixed_plan)
        self.assertIn("20 PlayStyle row(s) · 0 temporal row(s) · 4 visual example(s)", mixed_text)
        self.assertIn("Source category: manual_keyboard (describes PlayStyle rows only)", mixed_text)
        mixed_candidate = load_learning_project_bytes(mixed_plan.data)
        mixed_candidate_text = format_learning_candidate_preview(
            mixed_candidate, "mixed.zip", "PlayStyle",
        )
        self.assertIn("PlayStyle: 20 row(s)", mixed_candidate_text)
        self.assertIn("Temporal mapping: 0 row(s); temporal policy: not included", mixed_candidate_text)
        self.assertIn("Visual teaching: 4 reviewed example(s) across 1 region group(s)", mixed_candidate_text)
        self.assertIn("Current selected imitation strategy remains PlayStyle", mixed_candidate_text)

        changed = rows[:-1] + (replace(rows[-1], action=0.5, input_source="controller"),)
        with self.assertRaisesRegex(ValueError, "validated ZIP rows"):
            format_visual_bundle_preview(plan, changed)
        self.assertEqual(format_visual_example_action(None, "no_action"), "No action label")
        self.assertIn("Explicit neutral 0.000", format_visual_example_action(0.0, "keyboard"))

    def test_visual_v6_v7_previews_accept_unrelated_labels_with_configured_secrets(self):
        feature = VisualFeature(
            luma_grid=(100,) * 384,
            chroma_grid=(60, 60) * 24,
            aspect_ratio_milli=1000,
            mean_luminance_q255=100,
            contrast_q255=20,
        )
        bounds = (0.1, 0.2, 0.3, 0.4)
        rows = tuple(
            VisualExample(
                example_id=index,
                feature=feature,
                label_id=1 if index < 3 else 2,
                confirmed_label="Menu" if index < 3 else "Play",
                relative_time_ms=0,
                segment_id=index,
                action=None,
                normalized_region=bounds,
                input_source="no_action",
            )
            for index in range(1, 5)
        )
        marker = "synthetic_configured_key_91"
        legacy_rows = (
            replace(rows[0], action=-0.75, input_source="keyboard"),
            replace(rows[1], action=-0.75, input_source="keyboard"),
            *rows[2:],
        )
        v6_plan = prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=legacy_rows,
        )
        self.assertIn(
            "Labels: Menu, Play",
            format_visual_bundle_preview(
                v6_plan, legacy_rows, configured_secrets=(marker,),
            ),
        )
        v6_loaded = load_learning_project_bytes(v6_plan.data)
        self.assertEqual(
            tuple((row.action, row.input_source) for row in v6_loaded.visual_examples),
            ((-0.75, "keyboard"), (-0.75, "keyboard"), (None, "no_action"), (None, "no_action")),
        )
        self.assertIn(
            "Visual labels: Menu, Play",
            format_learning_candidate_preview(
                v6_loaded, "safe-v6.zip", "PlayStyle",
                configured_secrets=(marker,),
            ),
        )

        v7_projects = (rows, rows)
        v7_plan = prepare_multi_visual_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_projects=v7_projects,
        )
        v7_preview = format_visual_bundle_preview(
            v7_plan, v7_projects, configured_secrets=(marker,),
        )
        self.assertIn("Visual project 1:", v7_preview)
        self.assertIn("labels Menu, Play", v7_preview)
        v7_loaded = load_learning_project_bytes(v7_plan.data)
        self.assertIn(
            "Visual project 1: 4 reviewed row(s), 2 confirmed label(s)",
            format_learning_candidate_preview(
                v7_loaded, "safe-v7.zip", "PlayStyle",
                configured_secrets=(marker,),
            ),
        )

    def test_visual_import_aborts_if_scope_clear_cannot_refresh_review_rows(self):
        calls = []

        def failing_review_insert():
            calls.append("insert")
            raise RuntimeError("synthetic widget failure")

        self.assertFalse(refresh_visual_review_safely(failing_review_insert))
        self.assertEqual(calls, ["insert"])
        self.assertTrue(refresh_visual_review_safely(lambda: calls.append("refreshed")))
        self.assertEqual(calls[-1], "refreshed")

        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        stop = nested["stop_visual_teaching"]
        stop_source = ast.unparse(stop)
        self.assertIn("refresh_visual_review_safely(render_visual_examples)", stop_source)
        guarded_render_line = next(
            node.lineno for node in ast.walk(stop)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "refresh_visual_review_safely"
        )
        for required in ("clear_region_selection", "_release_visual_inputs"):
            self.assertLess(
                max(node.lineno for node in ast.walk(stop)
                    if isinstance(node, ast.Call)
                    and ((isinstance(node.func, ast.Attribute) and node.func.attr == required)
                         or (isinstance(node.func, ast.Name) and node.func.id == required))),
                guarded_render_line,
            )
        consent_lines = [node.lineno for node in ast.walk(stop)
                         if isinstance(node, ast.Call)
                         and isinstance(node.func, ast.Attribute)
                         and node.func.attr == "set"
                         and isinstance(node.func.value, ast.Name)
                         and node.func.value.id == "visual_teach_consent"]
        self.assertTrue(consent_lines)
        self.assertLess(max(consent_lines), guarded_render_line)

        clear = nested["clear"]
        self.assertIn("return visual_cleanup_ok", ast.unparse(clear))
        clear_calls = [node for node in ast.walk(clear) if isinstance(node, ast.Call)]
        for name in ("stop_visual_teaching", "stop_monitoring", "invalidate_analysis"):
            self.assertTrue(any(
                isinstance(node.func, ast.Name) and node.func.id == name
                for node in clear_calls
            ))

        loader = nested["load_visual_project"]
        loader_calls = [node for node in ast.walk(loader) if isinstance(node, ast.Call)]
        clear_calls = [node for node in loader_calls
                       if isinstance(node.func, ast.Name) and node.func.id == "clear"]
        install = next(node for node in loader_calls
                       if isinstance(node.func, ast.Name)
                       and node.func.id == "_install_visual_import")
        self.assertEqual(len(clear_calls), 1)
        self.assertLess(clear_calls[0].lineno, install.lineno)
        self.assertTrue(any(
            isinstance(node, ast.If)
            and any(isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
                    and child.func.id == "clear" for child in ast.walk(node.test))
            and any(isinstance(child, ast.Raise) for child in ast.walk(node))
            for node in ast.walk(loader)
        ))
        self.assertIn("Load visual rows", ast.unparse(main))
        self.assertIn("Load visual learning bundle", ast.unparse(loader))
        self.assertIn("Teaching consent was revoked before file access", ast.unparse(loader))

    def test_recent_project_ui_and_preference_failures_do_not_abort_exports(self):
        feedback = Mock()
        ok, result = run_recent_project_update_safely(
            lambda: (_ for _ in ()).throw(RuntimeError("synthetic path failure")),
            lambda: feedback.set("Recent link warning without a path."),
        )
        self.assertFalse(ok)
        self.assertIsNone(result)
        feedback.set.assert_called_once_with("Recent link warning without a path.")
        self.assertNotIn("synthetic path failure", repr(feedback.set.call_args))
        self.assertEqual(run_recent_project_update_safely(lambda: 7, lambda: None), (True, 7))

        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        recorder = nested["record_recent_project"]
        recorder_source = ast.unparse(recorder)
        self.assertEqual(recorder_source.count("run_recent_project_update_safely"), 2)
        self.assertIn("render_recent_projects", recorder_source)
        self.assertIn("persist_configured_preferences", recorder_source)
        self.assertIn("save_app_preferences", ast.unparse(nested["persist_configured_preferences"]))
        self.assertNotIn("str(error)", recorder_source)
        feedback_text = [arg.value for call in ast.walk(recorder)
                         if isinstance(call, ast.Call)
                         and isinstance(call.func, ast.Attribute)
                         and call.func.attr == "set"
                         for arg in call.args
                         if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
        self.assertTrue(feedback_text)
        self.assertTrue(all("path" not in text.casefold() for text in feedback_text))

        exporter = nested["export_selected"]
        calls = [node for node in ast.walk(exporter) if isinstance(node, ast.Call)]
        verify = next(node for node in calls
                      if isinstance(node.func, ast.Name)
                      and node.func.id == "verify_exported_bytes")
        record = next(node for node in calls
                      if isinstance(node.func, ast.Name)
                      and node.func.id == "record_recent_project")
        log_write = next(node for node in calls
                         if isinstance(node.func, ast.Name)
                         and node.func.id == "write_verified_exclusive")
        package_write = next(node for node in calls
                             if isinstance(node.func, ast.Name)
                             and node.func.id == "save_package_preview")
        self.assertLess(package_write.lineno, verify.lineno)
        self.assertLess(verify.lineno, record.lineno)
        self.assertLess(log_write.lineno, record.lineno)
        self.assertIn("The learning ZIP was saved and byte-verified. The JSON log was not added", ast.unparse(exporter))

    def test_monitor_input_labels_wrap_and_preserve_sources_and_focus_reveal(self):
        # OpenAI-Codex_SourceCode03: exercise the actual Monitor control construction and callbacks.
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.app.desktop_shell import wrap_display_text

        source = Path(scope_module.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")

        def assignment_index(name):
            return next(index for index, node in enumerate(main.body)
                        if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == name
                                for target in node.targets))

        control_nodes = main.body[assignment_index("source_controls"):assignment_index("center_header")]
        control_code = compile(ast.Module(body=control_nodes, type_ignores=[]), str(source), "exec")

        class TextValue:
            def __init__(self, *, master, value=""):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        def widget(parent, **options):
            control = Mock(master=parent)
            control.cget.side_effect = lambda name: options.get(name, "")
            control.configure.side_effect = lambda **updates: options.update(updates)
            control.tk.call.side_effect = lambda _font, _measure, _family, line: len(line) * 12
            control.winfo_width.return_value = 185
            control.winfo_fpixels.return_value = 192
            control.winfo_reqwidth.side_effect = lambda: 64 + 12 * max(
                map(len, options["textvariable"].get().split("\n"))
            )
            return control

        for platform, controller in (
            ("win32", "Controller · WinMM slot 0"), ("linux", "Controller · Linux index 0"),
        ):
            with self.subTest(platform=platform):
                sources = {name: Mock() for name in ("keyboard", "mouse", "controller")}
                change_source = Mock()
                reveal = Mock()
                env = dict(
                    left=Mock(), root=Mock(), sys=SimpleNamespace(platform=platform),
                    tk=SimpleNamespace(StringVar=TextValue),
                    ttk=SimpleNamespace(Frame=widget, Label=widget, Button=widget, Checkbutton=widget,
                                        Style=lambda _parent: Mock(lookup=Mock(return_value="LargeFont"))),
                    reveal_monitor_keyboard_focus=reveal,
                    visual_source_vars=sources, visual_input_source_changed=change_source,
                    language=SimpleNamespace(text=lambda label, code: display_language.text(label, code or "en-US")),
                    wrap_display_text=wrap_display_text,
                )
                exec(control_code, env)
                body = env["source_body"]
                controls = env["source_checkbuttons"]
                self.assertEqual([label for _, label, _ in controls],
                                 ["Keyboard · preview keys", "Mouse · in-app action buttons", controller])
                self.assertEqual([button.cget("variable") for button, _, _ in controls], list(sources.values()))
                self.assertTrue(all(button.cget("takefocus") is True for button, _, _ in controls))
                focus_controls = [env["source_toggle"]] + [button for button, _, _ in controls]
                for button in focus_controls:
                    sequence, callback = button.bind.call_args.args
                    self.assertEqual(sequence, "<FocusIn>")
                    self.assertEqual(button.bind.call_args.kwargs, {"add": "+"})
                    callback(SimpleNamespace(widget=button))
                self.assertEqual([entry.args[0].widget for entry in reveal.call_args_list], focus_controls)
                self.assertEqual([entry.args[0] for entry in body.bind.call_args_list],
                                 ["<Configure>", "<Map>", "<<ThemeChanged>>"])
                map_body = next(args[1] for args, _ in body.bind.call_args_list if args[0] == "<Map>")
                map_body(None)
                self.assertEqual(env["source_note"].cget("wraplength"), 165)
                for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                    body._shadowplayer_refresh_choice_labels(code)
                    for button, label, value in controls:
                        self.assertEqual("".join(value.get().split()),
                                         "".join(display_language.text(label, code).split()))
                        self.assertLessEqual(button.winfo_reqwidth(), 165)
                        button.focus_set.assert_not_called()

                change_source.assert_not_called()
                for button, _, _ in controls:
                    button.cget("command")()
                self.assertEqual([entry.args for entry in change_source.call_args_list],
                                 [("keyboard",), ("mouse",), ("controller",)])
                for source_var in sources.values():
                    source_var.set.assert_not_called()

    def test_monitor_scroll_container_and_ttk_checkbox_options_are_static_safe(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)]
        checkbuttons = [
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ttk"
            and node.func.attr == "Checkbutton"
        ]
        self.assertTrue(checkbuttons)
        for call in checkbuttons:
            self.assertFalse({keyword.arg for keyword in call.keywords} & {"wraplength", "justify"})
        # OpenAI-Codex_SourceCode03: verify the Monitor canvas, independent of the root size.
        scrollbars = [
            node for node in calls if ast.unparse(node.func) == "ttk.Scrollbar"
            and [ast.unparse(arg) for arg in node.args] == ["monitor_scroll_shell"]
        ]
        self.assertEqual(len(scrollbars), 2)
        self.assertEqual(
            {(ast.literal_eval(options["orient"]), ast.unparse(options["command"]))
             for options in ({keyword.arg: keyword.value for keyword in node.keywords}
                             for node in scrollbars)},
            {("horizontal", "monitor_scroll_canvas.xview"),
             ("vertical", "monitor_scroll_canvas.yview")},
        )
        self.assertIn(
            "monitor_scroll_canvas.configure(xscrollcommand=monitor_horizontal_scroll.set, "
            "yscrollcommand=monitor_vertical_scroll.set)",
            [ast.unparse(node) for node in calls],
        )
        self.assertIn(
            "configure_window(root, window_geometry, preserve_geometry=ui_test_screen2)",
            [ast.unparse(node) for node in calls],
        )
        from shadowplayer_worker.app.desktop_shell import configure_window

        root = Mock()
        root.winfo_screenwidth.return_value = 640
        root.winfo_screenheight.return_value = 480
        configure_window(root, "1180x760")
        root.minsize.assert_called_once_with(608, 416)
        root.geometry.assert_called_once_with("608x416")

    def test_comparison_callbacks_are_preflighted_isolated_and_background_only(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        for name in (
                "compare_selected_examples", "export_comparison_set", "load_comparison_set",
                "start_comparison_worker", "calculate", "poll_comparison_result",
                "render_review_examples", "show_page", "prepare_learning_file_dialog"):
            self.assertIn(name, nested)

        def call_line(function, *, attribute=None, identifier=None):
            candidates = [
                node for node in ast.walk(function)
                if isinstance(node, ast.Call)
                and ((attribute is not None and isinstance(node.func, ast.Attribute)
                      and node.func.attr == attribute)
                     or (identifier is not None and isinstance(node.func, ast.Name)
                         and node.func.id == identifier))
            ]
            self.assertTrue(candidates, f"missing {attribute or identifier} in {function.name}")
            return min(node.lineno for node in candidates)

        compare = nested["compare_selected_examples"]
        self.assertLess(
            call_line(compare, identifier="prepare_learning_file_dialog"),
            call_line(compare, identifier="build_comparison_dataset"),
        )
        self.assertLess(
            call_line(compare, identifier="build_comparison_dataset"),
            call_line(compare, identifier="start_comparison_with_holdout"),
        )
        publish = nested["start_comparison_with_holdout"]
        self.assertLess(call_line(publish, identifier="make_comparison_holdout_from_dataset"),
                        call_line(publish, identifier="start_comparison_worker"))
        export = nested["export_comparison_set"]
        self.assertLess(
            call_line(export, identifier="prepare_learning_file_dialog"),
            call_line(export, attribute="asksaveasfilename"),
        )
        self.assertLess(
            call_line(export, attribute="askokcancel"),
            call_line(export, identifier="save_comparison_preview"),
        )
        load = nested["load_comparison_set"]
        self.assertLess(
            call_line(load, identifier="prepare_learning_file_dialog"),
            call_line(load, attribute="askopenfilename"),
        )
        self.assertLess(
            call_line(load, identifier="load_comparison"),
            call_line(load, attribute="askokcancel"),
        )
        self.assertLess(
            call_line(load, attribute="askokcancel"),
            call_line(load, identifier="start_comparison_with_holdout"),
        )

        comparison_worker = nested["start_comparison_worker"]
        worker_nodes = [
            node for node in ast.walk(comparison_worker)
            if isinstance(node, ast.FunctionDef) and node.name == "calculate"
        ]
        self.assertEqual(len(worker_nodes), 1)
        worker = worker_nodes[0]
        worker_calls = [node for node in ast.walk(worker) if isinstance(node, ast.Call)]
        worker_names = {
            node.func.id for node in worker_calls if isinstance(node.func, ast.Name)
        }
        worker_attrs = {
            node.func.attr for node in worker_calls if isinstance(node.func, ast.Attribute)
        }
        self.assertTrue({"compare_learning_data", "format_comparison_report"}.issubset(worker_names))
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "comparison_results"
            and node.func.attr == "put_nowait"
            for node in worker_calls
        ))
        self.assertFalse({"after", "set", "configure", "insert", "destroy"} & worker_attrs)
        self.assertFalse({"messagebox", "status", "root", "tk"} & worker_names)

        for function_name in ("compare_selected_examples", "export_comparison_set", "load_comparison_set"):
            forbidden_targets = {
                "model", "temporal_policy", "temporal_runtime_policy", "review_examples",
                "imitation_strategy", "ai_config", "frame", "source_rect", "vision_masks",
            }
            for node in ast.walk(nested[function_name]):
                if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    names = set()
                    for target in targets:
                        names.update(
                            child.id for child in ast.walk(target) if isinstance(child, ast.Name)
                        )
                    self.assertFalse(forbidden_targets & names, function_name)

        poll = nested["poll_comparison_result"]
        poll_source = ast.unparse(poll)
        for guard in ("comparison_generation", "review_examples", "active_page",
                      "learning_tabs.select", "review_tree.selection"):
            self.assertIn(guard, poll_source)
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "invalidate_comparison_view"
            for node in ast.walk(nested["render_review_examples"])
        ))
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "invalidate_comparison_view"
            for node in ast.walk(nested["show_page"])
        ))
        review_render = ast.unparse(nested["render_review_examples"])
        self.assertIn("item.example_id", review_render)
        self.assertIn("item.ai_mode", review_render)
        self.assertIn("reviewed_ai_annotation", review_render)

    def test_imported_comparison_clears_review_authority_and_current_recompare_restores_it(self):
        import textwrap

        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        names = (
            "_cancel_historical_work", "clear_historical_binding",
            "clear_historical_candidate", "clear_historical_session",
            "historical_binding_is_current", "update_historical_controls",
            "poll_comparison_result", "request_historical_review",
        )

        class Value:
            def __init__(self, value=None):
                self.value = value

            def set(self, value):
                self.value = value

        class Widget:
            def __init__(self):
                self.options = {}

            def configure(self, **options):
                self.options.update(options)

        class SourceSession:
            def __init__(self):
                self.binding = None
                self.invalidations = 0

            def invalidate(self, *, clear_binding):
                self.invalidations += 1
                if clear_binding:
                    self.binding = None
                return None, None

            def bind_current_comparison(self, binding):
                self.binding = binding
                return True

        class Epoch:
            def __init__(self):
                self.invalidations = 0

            def invalidate(self):
                self.invalidations += 1

        class Permit:
            def __init__(self):
                self.revoked = False

            def revoke(self):
                self.revoked = True

        class Mailbox:
            request_token = object()

            def __init__(self):
                self.cancelled = False

            def cancel(self):
                self.cancelled = True

        class SendGate:
            def __init__(self):
                self.revoked = []

            def revoke(self, token):
                self.revoked.append(token)

        selected_ids = ["manual-row"]
        examples = ((1.0, 0.0, 1),)
        model = SimpleNamespace(ready=True, training_rows=examples)
        current_holdout = object()
        imported_holdout = object()
        source_session = SourceSession()
        request_button, adopt_button = Widget(), Widget()
        reject_button, export_button = Widget(), Widget()
        shown, source_bindings, prepared, cancelled_after = [], [], [], []
        stale_permit, stale_mailbox = Permit(), Mailbox()
        send_gate = SendGate()
        status = Value()
        historical_status = Value()
        source_status = Value()

        wrapper = (
            "def build():\n"
            "    comparison_busy = False\n"
            "    comparison_poll_after = None\n"
            "    comparison_generation = 0\n"
            "    comparison_holdout_snapshot = None\n"
            "    comparison_results = Queue(maxsize=1)\n"
            "    review_examples = examples\n"
            "    active_page = 'learning_data'\n"
            "    learning_content = 'learning-content'\n"
            "    learning_tabs = SimpleNamespace(select=lambda: 'learning-content')\n"
            "    review_tree = SimpleNamespace(selection=lambda: tuple(selected_ids))\n"
            "    comparison_status_hint = status\n"
            "    comparison_window = None\n"
            "    historical_comparison_dataset = None\n"
            "    historical_comparison_examples = None\n"
            "    historical_comparison_examples_digest = None\n"
            "    historical_comparison_model = None\n"
            "    historical_comparison_model_digest = None\n"
            "    historical_comparison_holdout = None\n"
            "    historical_review_generation = 0\n"
            "    historical_review_busy = False\n"
            "    historical_review_busy_kind = None\n"
            "    historical_review_mailbox = None\n"
            "    historical_review_after = None\n"
            "    historical_review_plan = None\n"
            "    historical_review_suggestion = None\n"
            "    historical_comparison_result = None\n"
            "    historical_review_results = Queue(maxsize=1)\n"
            "    historical_request_permit = None\n"
            "    historical_suggestion_adopted = False\n"
            "    historical_review_epoch = Epoch()\n"
            "    historical_review_status = historical_status\n"
            "    historical_suggestion_text = Value()\n"
            "    source_policy_status = source_status\n"
            "    source_imitation_session = source_session\n"
            "    historical_request_button = request_button\n"
            "    historical_adopt_button = adopt_button\n"
            "    historical_reject_button = reject_button\n"
            "    historical_export_button = export_button\n"
            "    ai_request_serial = 0\n"
            "    historical_local_configuration_is_current = lambda: True\n"
            "    comparison_busy = False\n"
            "    export_operation_active = [False]\n"
            "    teach_round_busy = False\n"
            "    teach_round_active = False\n"
            "    learning_change_busy = [False]\n"
            "    ai_worker_busy = False\n"
            "    ai_review_busy = False\n"
            "    def update_ai_buttons():\n"
            "        return None\n"
            "    def update_review_selection_controls(*, invalidate):\n"
            "        return None\n"
            "    def set_result(result_token, report, error, holdout, selected, snapshot):\n"
            "        nonlocal comparison_busy, comparison_generation\n"
            "        nonlocal comparison_holdout_snapshot, review_examples\n"
            "        nonlocal comparison_results\n"
            "        comparison_busy = True\n"
            "        comparison_generation = result_token\n"
            "        comparison_holdout_snapshot = holdout\n"
            "        review_examples = tuple(snapshot)\n"
            "        selected_ids[:] = [] if selected is None else list(selected)\n"
            "        comparison_results = Queue(maxsize=1)\n"
            "        comparison_results.put_nowait((result_token, report, error))\n"
            "    def set_stale_review_state():\n"
            "        nonlocal historical_review_plan, historical_review_suggestion\n"
            "        nonlocal historical_comparison_result, historical_review_after\n"
            "        nonlocal historical_request_permit, historical_review_mailbox\n"
            "        historical_review_plan = object()\n"
            "        historical_review_suggestion = object()\n"
            "        historical_comparison_result = object()\n"
            "        historical_review_after = 'old-poll'\n"
            "        historical_request_permit = stale_permit\n"
            "        historical_review_mailbox = stale_mailbox\n"
            "    def state():\n"
            "        return (historical_review_generation, historical_comparison_dataset,\n"
            "                historical_comparison_examples, historical_comparison_holdout,\n"
            "                historical_review_plan, historical_review_suggestion,\n"
            "                historical_comparison_result, comparison_holdout_snapshot,\n"
            "                model, ai_request_serial)\n"
        )
        wrapper += textwrap.indent("\n\n".join(ast.unparse(nested[name]) for name in names), "    ")
        wrapper += (
            "\n    return (poll_comparison_result, historical_binding_is_current,\n"
            "            request_historical_review, set_result, set_stale_review_state, state)\n"
        )
        namespace = vars(scope_module).copy()
        namespace.update(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            Queue=Queue, Empty=Empty, SimpleNamespace=SimpleNamespace,
            Epoch=Epoch, Value=Value, examples=examples,
            selected_ids=selected_ids,
            imitation_strategy=SimpleNamespace(get=lambda: "PlayStyle"),
            model=model, current_holdout=current_holdout, imported_holdout=imported_holdout,
            source_session=source_session, request_button=request_button,
            adopt_button=adopt_button, reject_button=reject_button, export_button=export_button,
            status=status, historical_status=historical_status, source_status=source_status,
            stale_permit=stale_permit, stale_mailbox=stale_mailbox, ai_send_gate=send_gate,
            root=SimpleNamespace(after_cancel=cancelled_after.append),
            show_learning_comparison=lambda title, text: shown.append((title, text)),
            make_source_policy_binding=lambda *args, **kwargs: (
                source_bindings.append((args, kwargs)) or SimpleNamespace()
            ),
            source_policy_status_text=lambda text: text,
            learning_model_row_snapshot=lambda _model: ("model", examples, examples),
            learning_export_rows_align=lambda *_args: True,
            typed_export_state_digest=lambda value: repr(value),
            prepare_historical_review=lambda *_args: prepared.append(True),
        )
        exec(compile(wrapper, "<synthetic comparison callback>", "exec"), namespace)
        poll, binding_current, request, set_result, seed_stale, snapshot_state = namespace["build"]()

        set_result(1, "current comparison report", None, current_holdout,
                   ("manual-row",), examples)
        poll(1, examples, ("manual-row",), "summary", "current data", object(), current_holdout)
        self.assertTrue(binding_current())
        self.assertEqual(request_button.options.get("state"), "normal")
        self.assertEqual(len(source_bindings), 1)

        seed_stale()
        imported_dataset = SimpleNamespace(reviewed_ai_rows=(("adopted-ai-row",),))
        before_generation = snapshot_state()[0]
        imported_report = "saved AI comparison remains visible"
        set_result(2, imported_report, None, imported_holdout, None, examples)
        poll(2, examples, None, "saved summary", "saved comparison data",
             imported_dataset, imported_holdout)

        self.assertEqual(shown[-1], ("Offline learning comparison", imported_report))
        self.assertIs(snapshot_state()[7], imported_holdout)
        self.assertIsNone(snapshot_state()[1])
        self.assertIsNone(snapshot_state()[2])
        self.assertIsNone(snapshot_state()[3])
        self.assertIsNone(snapshot_state()[4])
        self.assertIsNone(snapshot_state()[5])
        self.assertIsNone(snapshot_state()[6])
        self.assertGreater(snapshot_state()[0], before_generation)
        self.assertEqual(request_button.options.get("state"), "disabled")
        self.assertEqual(len(source_bindings), 1)
        self.assertIsNone(source_session.binding)
        self.assertEqual(cancelled_after, ["old-poll"])
        self.assertTrue(stale_permit.revoked)
        self.assertTrue(stale_mailbox.cancelled)
        self.assertEqual(send_gate.revoked, [stale_mailbox.request_token])
        self.assertFalse(binding_current())

        request()
        self.assertEqual(prepared, [])
        self.assertEqual(snapshot_state()[9], 0)
        self.assertEqual(
            historical_status.value,
            "Run a successful comparison with the current completed rows first.",
        )

        replacement_holdout = object()
        set_result(3, "fresh current comparison", None, replacement_holdout,
                   ("manual-row",), examples)
        poll(3, examples, ("manual-row",), "summary", "current data", object(), replacement_holdout)
        self.assertTrue(binding_current())
        self.assertEqual(request_button.options.get("state"), "normal")
        self.assertEqual(len(source_bindings), 2)
        self.assertIsNotNone(source_session.binding)

    def test_saving_verified_model_refreshes_current_historical_review_controls(self):
        # OpenAI-Codex_SourceCode02
        import textwrap

        from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
        from shadowplayer_worker.learning.learning_review import ReviewedExample
        from shadowplayer_worker.providers.ai_assist import (
            PROVIDER_LABELS, ProviderError, model_selection_value, provider_defaults,
        )
        from shadowplayer_worker.providers.ai_request_preview import ReviewEpoch, build_request_review
        from shadowplayer_worker.providers.historical_review import (
            HISTORICAL_REVIEW_PURPOSE, HistoricalRequestPermit, HistoricalRequestSnapshot,
            HistoricalReviewPlan, HistoricalWaitSelection, prepare_historical_review,
        )

        path = Path(scope_module.__file__)
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        save_node = next(node for node in callbacks["configure_ai"].body
                         if isinstance(node, ast.FunctionDef) and node.name == "save_config")
        names = (
            "historical_binding_is_current", "historical_local_configuration_is_current",
            "update_historical_controls", "_cancel_historical_work", "clear_historical_candidate",
            "_selected_historical_row_is_current", "_finish_historical_request", "request_historical_review",
        )
        examples = tuple(
            ReviewedExample(
                f"sample-{index + 1:04d}",
                (float(index * 100), float(12 + index * 9), float(20 + index % 4),
                 -1 if index % 2 == 0 else 1),
                "manual_keyboard", round_completed=True,
            )
            for index in range(16)
        )
        dataset = build_comparison_dataset(examples, ("sample-0016",))[0]
        rows = tuple(example.row for example in examples)
        model = SimpleNamespace(ready=True, recorded_samples=lambda: rows, trained_samples=lambda: rows)
        selected_ids = ["sample-0002"]
        form = SimpleNamespace(provider="ollama_local", model="", key="", live=True)
        endpoint_address = provider_defaults(form.provider)[1]
        proof = VerifiedLocalModel(
            LocalModelIdentity("synthetic-local-model", "a" * 64, 1024),
            ("completion",), "text", endpoint_address,
        )
        local_model_proof = [None]
        historical_status, request_button, export_button = Mock(), Mock(), Mock()
        stale_permit, stale_mailbox = Mock(), Mock(request_token=19)
        root, send_gate, messagebox = Mock(), Mock(), Mock()
        transport, verifier, thread = Mock(), Mock(), Mock()
        observations = []
        expire_during_preview = [False]

        def cancel_preview(_parent, review, *, is_current, make_historical_wait_selection):
            current_on_open = is_current()
            if expire_during_preview[0]:
                selected_ids.clear()
            observations.append((json.loads(review.context_json), current_on_open, is_current()))
            return False

        review_request = Mock(side_effect=cancel_preview)
        make_client = Mock(side_effect=lambda config: MultimodalClient(
            config, transport=transport, local_verifier=verifier,
        ))
        setup = textwrap.dedent("""
            def build():
                ai_config = ai_local_model_proof = None
                ai_request_serial = 19
                historical_review_generation = 0
                historical_review_busy = historical_suggestion_adopted = False
                historical_review_busy_kind = None
                historical_review_mailbox = stale_mailbox
                historical_review_after = "old-poll"
                historical_review_plan = historical_review_suggestion = None
                historical_comparison_result = object()
                historical_review_results = Queue(maxsize=1)
                historical_request_permit = stale_permit
                historical_review_epoch = ReviewEpoch()
                comparison_holdout_snapshot = historical_comparison_holdout = object()
                historical_comparison_dataset = dataset
                historical_comparison_examples = review_examples = examples
                historical_comparison_examples_digest = typed_export_state_digest(examples)
                historical_comparison_model = model
                historical_comparison_model_digest = typed_export_state_digest(learning_model_row_snapshot(model))

                def invalidate_analysis():
                    clear_historical_candidate()

                def state():
                    return ai_config, ai_local_model_proof, historical_comparison_result
        """).rstrip()
        functions = [ast.unparse(callbacks[name]) for name in names] + [ast.unparse(save_node)]
        source = setup + "\n\n" + textwrap.indent("\n\n".join(functions), "    ")
        source += ("\n    return (save_config, update_historical_controls, request_historical_review,\n"
                   "            historical_binding_is_current, state)\n")
        env = vars(scope_module).copy()
        env.update(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            Queue=Queue, ReviewEpoch=ReviewEpoch, root=root, model=model, dataset=dataset, examples=examples,
            stale_permit=stale_permit, stale_mailbox=stale_mailbox, ai_send_gate=send_gate,
            historical_review_status=historical_status, historical_suggestion_text=Mock(),
            historical_request_button=request_button, historical_export_button=export_button,
            historical_adopt_button=Mock(), historical_reject_button=Mock(),
            active_page="learning_data", learning_content="learning-content",
            learning_tabs=SimpleNamespace(select=lambda: "learning-content"),
            review_tree=SimpleNamespace(selection=lambda: tuple(selected_ids)),
            comparison_busy=False, export_operation_active=[False], learning_change_busy=[False],
            teach_round_busy=False, teach_round_active=False, ai_worker_busy=False, ai_review_busy=False,
            ai_review_endpoint_lock=Lock(), ai_review_endpoints=set(),
            build_request_review=build_request_review, review_ai_request=review_request,
            HistoricalRequestSnapshot=HistoricalRequestSnapshot, HistoricalRequestPermit=HistoricalRequestPermit,
            HistoricalReviewPlan=HistoricalReviewPlan, HistoricalWaitSelection=HistoricalWaitSelection,
            HISTORICAL_REVIEW_PURPOSE=HISTORICAL_REVIEW_PURPOSE, prepare_historical_review=prepare_historical_review,
            current_configured_secrets=lambda: (), MultimodalClient=make_client, Thread=thread,
            dialog_is_current=lambda: form.live, selected_provider=lambda: form.provider,
            close_config=lambda: setattr(form, "live", False),
            model_name=SimpleNamespace(get=lambda: form.model),
            mode=SimpleNamespace(get=lambda: provider_defaults(form.provider)[0]),
            endpoint=SimpleNamespace(get=lambda: provider_defaults(form.provider)[1]),
            api_key=SimpleNamespace(get=lambda: form.key), modality=SimpleNamespace(get=lambda: "text"),
            local_model_proof=local_model_proof, cleared_drafts=set(), dialog=object(), messagebox=messagebox,
            ProviderConfig=ProviderConfig, ProviderError=ProviderError, PROVIDER_LABELS=PROVIDER_LABELS,
            model_selection_value=model_selection_value, status=Mock(), local_model_status=Mock(),
            ai_config_label=Mock(), ai_model_selection_needed=[False], ai_model_selections={},
            ai_model_history={}, ai_provider_selection=["ollama_local"], update_ai_buttons=Mock(),
        )
        exec(compile(source, "<synthetic AI configuration and historical review callbacks>", "exec"), env)
        save, refresh, request, binding_current, state = env["build"]()

        self.assertTrue(binding_current())
        refresh()
        request_button.configure.assert_called_with(state="disabled")
        original = state()
        save()
        messagebox.showerror.assert_called_once()
        request()
        make_client.assert_not_called()
        review_request.assert_not_called()

        form.model = proof.identity.name
        save()
        self.assertEqual(state(), original)
        env["local_model_status"].set.assert_called_once_with(
            "Check the installed local list, choose a model and select Use selected local model first.",
        )
        local_model_proof[0] = proof
        form.live = False
        save()
        self.assertEqual(state(), original)
        stale_permit.revoke.assert_not_called()

        form.live = True
        save()
        self.assertEqual(state()[0].model, proof.identity.name)
        self.assertIs(state()[1], proof)
        self.assertIsNone(state()[2])
        self.assertTrue(binding_current())
        self.assertFalse(form.live)
        request_button.configure.assert_called_with(state="normal")
        export_button.configure.assert_called_with(state="disabled")
        stale_permit.revoke.assert_called_once_with()
        stale_mailbox.cancel.assert_called_once_with()
        send_gate.revoke.assert_called_once_with(19)
        root.after_cancel.assert_called_once_with("old-poll")

        env["comparison_busy"] = True
        refresh()
        request_button.configure.assert_called_with(state="disabled")
        request()
        make_client.assert_not_called()
        env["comparison_busy"] = False

        for expired, expected_state in ((False, "normal"), (True, "disabled")):
            with self.subTest(expired=expired):
                make_client.reset_mock()
                review_request.reset_mock()
                expire_during_preview[0] = expired
                request()
                make_client.assert_called_once_with(state()[0])
                review_request.assert_called_once()
                self.assertEqual(observations[-1], ({"dx": 21.0, "dy": 21.0}, True, not expired))
                historical_status.set.assert_called_with(
                    "The request was cancelled or became outdated. No suggestion was applied.",
                )
                request_button.configure.assert_called_with(state=expected_state)
                self.assertIsNone(state()[2])

        selected_ids[:] = ["sample-0002"]
        refresh()
        request_button.configure.assert_called_with(state="normal")
        form.provider, form.model, form.key, form.live = "openrouter", "vendor/model", "synthetic-key", True
        save()
        self.assertEqual(state()[0].provider, "openrouter")
        self.assertIsNone(state()[1])
        request_button.configure.assert_called_with(state="disabled")
        request()
        self.assertEqual(make_client.call_count, 1)
        self.assertEqual(review_request.call_count, 1)
        send_gate.arm.assert_not_called()
        send_gate.authorize.assert_not_called()
        thread.assert_not_called()
        verifier.verify_model.assert_not_called()
        transport.assert_not_called()

    def test_screen_review_capture_time_and_range_revision_are_independent(self):
        stamp = scope_module.make_preview_capture_stamp(100.0, 100.125, "captured")
        self.assertEqual(stamp.wall_time, "captured")
        self.assertEqual(stamp.elapsed_ms, 125)
        for captured_at in (99.999, float("nan"), True):
            with self.assertRaises(ValueError):
                scope_module.relative_capture_milliseconds(100.0, captured_at)

        frame = SimpleNamespace(size=(80, 80))
        model = object()
        selection = SimpleNamespace(
            slot=1, pixel_region=(8, 8, 48, 48),
            normalized_region=(0.1, 0.1, 0.6, 0.6), model=model,
        )
        masks = ((20, 20, 25, 25), (1, 1, 4, 4), (20, 20, 25, 25))
        first = scope_module.make_screen_review_context(
            7, 11, 125, 3, frame, masks, (selection,),
        )
        same_scope = scope_module.make_screen_review_context(
            7, 11, 125, 3, frame, tuple(reversed(masks)), (selection,),
        )
        self.assertEqual(first, same_scope)
        self.assertEqual(first.masks, tuple(sorted(masks)))
        later = scope_module.make_screen_review_context(
            7, 12, 375, 3, SimpleNamespace(size=(80, 80)), masks, (selection,),
        )
        self.assertTrue(scope_module.screen_review_contexts_are_comparable(first, later))

        changed_range = scope_module.make_screen_review_context(
            7, 11, 125, 4, frame, masks + ((30, 30, 32, 32),), (selection,),
        )
        self.assertEqual(changed_range.frame_id, first.frame_id)
        self.assertEqual(changed_range.captured_at_ms, first.captured_at_ms)
        self.assertFalse(scope_module.screen_review_contexts_are_comparable(first, changed_range))
        with self.assertRaises(ValueError):
            scope_module.make_screen_review_context(
                7, 11, 125, 3, frame, ((79, 79, 81, 81),), (selection,),
            )

    def test_screen_review_rejects_model_rows_changed_before_analysis_and_compare(self):
        frame = SimpleNamespace(size=(80, 80))
        row_one, row_two = object(), object()
        model = SimpleNamespace(examples=(row_one, row_two))
        selection = SimpleNamespace(
            slot=3, pixel_region=(8, 8, 48, 48),
            normalized_region=(0.1, 0.1, 0.6, 0.6), model=model,
        )

        def context(frame_id, captured_at_ms):
            return scope_module.make_screen_review_context(
                4, frame_id, captured_at_ms, 9, frame, (), (selection,),
            )

        expected = context(10, 100)
        project_rows = ((3, "current", object(), model, model.examples,
                         selection.normalized_region),)
        original_signature = scope_module.screen_review_catalog_signature(project_rows)
        project = project_rows[0][2]
        self.assertNotEqual(
            original_signature,
            scope_module.screen_review_catalog_signature((
                (3, "current", object(), model, model.examples, selection.normalized_region),
            )),
        )
        self.assertNotEqual(
            original_signature,
            scope_module.screen_review_catalog_signature((
                (3, "renamed", project, model, model.examples, selection.normalized_region),
            )),
        )
        self.assertNotEqual(
            original_signature,
            scope_module.screen_review_catalog_signature((
                (4, "current", project, model, model.examples, selection.normalized_region),
            )),
        )
        replacement_model = SimpleNamespace(examples=model.examples)
        self.assertNotEqual(
            original_signature,
            scope_module.screen_review_catalog_signature((
                (3, "current", project, replacement_model, model.examples,
                 selection.normalized_region),
            )),
        )
        row_three = object()
        model.examples = (row_one, row_three)
        changed_signature = scope_module.screen_review_catalog_signature((
            (3, "current", project_rows[0][2], model, model.examples,
             selection.normalized_region),
        ))
        self.assertNotEqual(original_signature, changed_signature)
        changed_context = context(10, 100)
        self.assertNotEqual(expected.projects, changed_context.projects)

        called = []
        with self.assertRaises(PermissionError):
            scope_module.analyze_authorized_frame_checked(
                lambda *args, **kwargs: called.append("analyzed"),
                frame, (), (selection,), expected, lambda: changed_context, lambda: True,
            )
        self.assertEqual(called, [])

        model.examples = (row_one, row_two)
        expected = context(10, 100)

        def mutate_during_analysis(*_args, **_kwargs):
            model.examples = (row_two, row_three)
            return SimpleNamespace(result="must not be shown")

        with self.assertRaises(PermissionError):
            scope_module.analyze_authorized_frame_checked(
                mutate_during_analysis, frame, (), (selection,), expected,
                lambda: context(10, 100), lambda: True,
            )

        model.examples = (row_one, row_two)
        previous_context = context(10, 100)
        current_context = context(11, 200)

        def mutate_during_comparison(_previous, _current):
            model.examples = (row_three, row_two)
            return SimpleNamespace(result="must not be shown")

        with self.assertRaises(PermissionError):
            scope_module.compare_authorized_frames_checked(
                mutate_during_comparison, object(), object(),
                previous_context, current_context, lambda: context(11, 200), lambda: True,
            )

    def test_screen_review_status_formatter_hides_unconfirmed_labels(self):
        for status, reason, expected in (
                ("blocked", None, "Blocked by mask"),
                ("unknown", None, "Unknown · no label"),
                ("conflict", None, "Conflict · manual review"),
                ("manual_review", None, "Manual review required"),
                ("manual_review", "small_color_detail", "Manual review · small color detail")):
            row = SimpleNamespace(
                review_status=status, review_reason=reason,
                confirmed_label=None, label_id=None,
            )
            self.assertEqual(scope_module.format_screen_review_item(row), (expected, ""))

        supported = SimpleNamespace(
            review_status="supported", review_reason=None,
            confirmed_label="Confirmed", label_id=1,
        )
        self.assertEqual(
            scope_module.format_screen_review_item(supported), ("Supported", "Confirmed"),
        )

    def test_screen_review_appearance_callback_lifetime(self):
        # OpenAI-Codex
        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")

        def standalone(name):
            node = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == name)
            node.body = [
                ast.copy_location(ast.Global(names=child.names), child)
                if isinstance(child, ast.Nonlocal) else child for child in node.body
            ]
            return node

        env = dict(vars(scope_module))
        sessions = []

        class FakeAppearance:
            def __init__(self):
                self.previous = False
                self.cleared = False
                self.calls = 0
                sessions.append(self)

            def clear(self):
                self.previous = False
                self.cleared = True

            def review(self, _frame, _masks, _selected, *, scope_token, is_current, **_metadata):
                self.assert_current = is_current()
                if env.get("revoke_during_review"):
                    env["authorized"] = False
                result = SimpleNamespace(items=(SimpleNamespace(
                    slot=1, changed=False if self.previous else None, review_status="supported",
                ),))
                changes = ((1, True if self.previous else None),)
                self.previous = True
                self.calls += 1
                return result, changes

            def displacement_for_review(self, _snapshot):
                return (2, -1) if self.previous and self.calls > 1 else None

            def displacement_status_for_review(self, _snapshot):
                return "matched" if self.calls > 1 else "needs_second"

        def context(number, revision=1):
            return scope_module.ScreenReviewContext(
                1, number, number * 10, revision, number, (256, 128), (),
                ((1, (32, 32, 96, 96), (0.125, 0.25, 0.375, 0.75), (1, (2,))),),
            )

        history = object()
        label_history = Mock(return_value=history)
        api = SimpleNamespace(
            ScreenAppearanceSession=FakeAppearance,
            compare_authorized_frames=lambda _old, new: new,
            screen_review_label_history=label_history,
        )
        render = Mock()
        env.update(
            screen_review_plan=None, screen_review_last_attempted_frame=None,
            screen_review_appearance_session=None, screen_review_appearance_scope=object(),
            screen_review_snapshots=[], screen_review_confirmed=Mock(),
            screen_review_result_tree=Mock(), screen_review_status=Mock(),
            frame=object(), vision_masks=(), authorized=True, _render_screen_review_snapshot=render,
            _selected_screen_review_projects=lambda _api: (1,),
            _current_screen_review_context=lambda _selected: env["context"],
            _live_screen_review_context=lambda _api: env["context"],
            _screen_review_is_authorized=lambda: env["authorized"],
            _visual_scope_is_current=lambda **_: True,
            validate_screen_review_snapshot=Mock(), _screen_review_snapshot_secrets=lambda _: False,
            update_screen_review_controls=Mock(), invalidate_screen_review=Mock(),
            current_configured_secrets=lambda: (),
        )
        env["screen_review_confirmed"].get.return_value = True
        env["screen_review_result_tree"].get_children.return_value = ()
        module = ast.fix_missing_locations(ast.Module(
            body=[standalone("clear_screen_review_appearance"), standalone("review_screen_frame_once")],
            type_ignores=[],
        ))
        exec(compile(module, str(path), "exec"), env)

        def run(number, revision=1):
            env["context"] = context(number, revision)
            env["screen_review_plan"] = (env["context"], (1,), api)
            return env["review_screen_frame_once"]()

        self.assertTrue(run(1))
        self.assertEqual(render.call_args.args[2], ((1, None),))
        self.assertTrue(run(2))
        self.assertEqual(render.call_args.args[2], ((1, True),))
        self.assertEqual(render.call_args.args[3], (2, -1))
        self.assertIs(render.call_args.args[5], history)
        label_history.assert_called_once()
        env["revoke_during_review"] = True
        self.assertFalse(run(3))
        self.assertTrue(sessions[0].cleared)
        self.assertEqual(env["screen_review_snapshots"], [])
        self.assertEqual(render.call_count, 2)
        env["authorized"], env["revoke_during_review"] = True, False
        self.assertTrue(run(4))
        self.assertEqual(render.call_args.args[2], ((1, None),))
        self.assertTrue(run(5, revision=2))
        self.assertTrue(sessions[1].cleared)
        self.assertEqual(render.call_args.args[2], ((1, None),))
        self.assertFalse(run(4, revision=2))
        self.assertTrue(sessions[2].cleared)
        self.assertEqual(render.call_count, 4)
        env["screen_review_confirmed"].get.return_value = False
        self.assertFalse(run(6, revision=2))
        env["invalidate_screen_review"].assert_called_once()
        self.assertEqual(render.call_count, 4)
        env["screen_review_confirmed"].get.return_value = True
        self.assertTrue(run(7, revision=2))
        previous_snapshot = env["screen_review_snapshots"][-1][0]
        env["_screen_review_snapshot_secrets"] = lambda snapshot: snapshot is previous_snapshot
        self.assertFalse(run(8, revision=2))
        self.assertEqual(render.call_count, 5)
        self.assertEqual(env["screen_review_snapshots"], [])

    def test_screen_review_label_history_format(self):
        # OpenAI-Codex
        pair = SimpleNamespace(slot=2, previous_label="Ready", current_label=None,
                               previous_status="supported", current_status="unknown", changed=None)
        history = SimpleNamespace(previous_frame_id=3, previous_captured_at_ms=100,
                                  current_frame_id=5, current_captured_at_ms=200, pairs=(pair,))
        self.assertEqual(scope_module.format_screen_review_label_history(None), ())
        lines = scope_module.format_screen_review_label_history(history)
        self.assertIn("Frame 3 at 100 ms, then frame 5 at 200 ms", lines[0])
        self.assertIn("Earlier Ready. Later unknown. Not comparable.", lines[1])

    def test_screen_review_bounds_and_shift_messages_explain_local_scope(self):
        # OpenAI-Codex
        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        main = next(n for n in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "main")

        def standalone(name):
            node = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == name)
            node.body = [ast.copy_location(ast.Global(names=n.names), n)
                         if isinstance(n, ast.Nonlocal) else n for n in node.body]
            return node

        selected = (SimpleNamespace(slot=1, pixel_region=(32, 32, 96, 96),
                                    normalized_region=(0.125, 0.25, 0.375, 0.75)),)
        context = SimpleNamespace(frame_id=1, captured_at_ms=10, frame_size=(256, 128), masks=())
        bounds, status = Mock(), Mock()
        tree = Mock()
        tree.get_children.return_value = ()
        env = dict(vars(scope_module))
        env.update(preview_running=False, _screen_review_is_authorized=lambda: True,
                   _screen_review_api=lambda: object(), _selected_screen_review_projects=lambda _: selected,
                   _current_screen_review_context=lambda _: context,
                   screen_review_context_is_current=lambda *_: True, screen_review_confirmed=Mock(),
                   screen_review_bounds_text=bounds, screen_review_status=status,
                   screen_review_result_tree=tree, update_screen_review_controls=Mock())
        module = ast.fix_missing_locations(ast.Module(
            body=[standalone("preview_screen_review_regions"), standalone("_render_screen_review_snapshot")],
            type_ignores=[]))
        exec(compile(module, str(path), "exec"), env)
        self.assertTrue(env["preview_screen_review_regions"]())
        self.assertIn("16×16 px square at the center", bounds.set.call_args.args[0])
        self.assertIn("leaves the frame unchanged", bounds.set.call_args.args[0])
        self.assertIn("8 px in each direction", bounds.set.call_args.args[0])
        context.masks = ((32, 32, 33, 33),)
        self.assertTrue(env["preview_screen_review_regions"]())
        self.assertIn("overlaps an exclusion", bounds.set.call_args.args[0])

        item = SimpleNamespace(slot=1, pixel_region=(32, 32, 96, 96), review_status="supported",
                               changed=False, distance=0.1, support_count=2, confirmed_label="Example",
                               review_reason=None)
        snapshot = SimpleNamespace(frame_id=1, frame_size=(256, 128), visible_pixels=100,
                                   masked_pixels=0, reviewed_pixels=64, supported_pixels=64,
                                   unreviewed_pixels=36, items=(item,))
        for state, shift, phrase in (
            ("needs_second", None, "Review a later frame"),
            ("blocked", None, "overlaps an exclusion"),
            ("too_small", None, "at least 32×32"),
            ("unavailable", None, "shift is unknown"),
            ("matched", (0, 0), "shift (+0, +0) px"),
        ):
            env["_render_screen_review_snapshot"](snapshot, state == "matched", ((1, False),), shift, state)
            message = status.set.call_args.args[0]
            self.assertIn(phrase, message)
            self.assertIn("Same label", message)
            self.assertIn("same visible pixels", message)

    def test_screen_review_shift_validation_is_bounded_and_single_region(self):
        # OpenAI-Codex
        snapshot = SimpleNamespace(items=(SimpleNamespace(review_status="supported"),))
        scope_module.validate_screen_review_shift((0, 0), snapshot, True, "matched")
        scope_module.validate_screen_review_shift((-8, 8), snapshot, True, "matched")
        scope_module.validate_screen_review_shift(None, snapshot, False)
        for shift, available in (((9, 0), True), ((0, -9), True), ((True, 0), True),
                                 ((1.0, 0), True), ((1, 0), False), ([1, 0], True)):
            with self.subTest(shift=shift, available=available), self.assertRaises(ValueError):
                scope_module.validate_screen_review_shift(shift, snapshot, available, "matched")
        snapshot.items = (SimpleNamespace(review_status="blocked"),)
        with self.assertRaises(ValueError):
            scope_module.validate_screen_review_shift((0, 0), snapshot, True)
        snapshot.items = (SimpleNamespace(review_status="supported"),) * 2
        with self.assertRaises(ValueError):
            scope_module.validate_screen_review_shift((0, 0), snapshot, True)

    def test_screen_review_comparison_keeps_labels_and_pixels_separate(self):
        # OpenAI-Codex
        for changed, pixels, label, detail in (
            (False, True, "Same label", "different visible pixels"),
            (True, False, "Different label", "same visible pixels"),
            (None, None, "Not comparable", "cannot be compared"),
        ):
            actual, appearance = scope_module.format_screen_review_comparison(
                SimpleNamespace(changed=changed), pixels,
            )
            self.assertEqual(actual, label)
            self.assertIn(detail, appearance)
        snapshot = SimpleNamespace(items=(SimpleNamespace(slot=1, review_status="blocked"),))
        scope_module.validate_screen_review_appearance(((1, None),), snapshot, False)
        for changes in (((1, True),), ((2, None),), ((1, 0),), ()):
            with self.assertRaises(ValueError):
                scope_module.validate_screen_review_appearance(changes, snapshot, True)

    def test_screen_review_callbacks_are_manual_and_clear_visible_stale_results(self):
        source = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        required = (
            "refresh_screen_review_choices", "screen_review_selection_changed",
            "preview_screen_review_regions", "review_screen_frame_once",
            "invalidate_screen_review", "monitor_frames", "poll_preview",
            "start_monitoring", "show_page", "render_visual_examples",
        )
        for name in required:
            self.assertIn(name, nested)
        source_text = ast.unparse(main)
        self.assertIn("screen_review_project_tree.bind", source_text)
        self.assertIn("screen_review_confirmed.trace_add", source_text)
        self.assertIn("analyze_authorized_frame_checked", ast.unparse(nested["review_screen_frame_once"]))
        self.assertIn("compare_authorized_frames_checked", ast.unparse(nested["review_screen_frame_once"]))
        self.assertIn("refresh_screen_review_choices", ast.unparse(nested["render_visual_examples"]))

        poll_text = ast.unparse(nested["poll_preview"])
        self.assertIn("visual_frame_id += 1", poll_text)
        self.assertIn("captured_at.elapsed_ms", poll_text)
        self.assertIn("screen_review_result_tree.delete", poll_text)
        self.assertNotIn("_render_screen_review_snapshot", poll_text)
        self.assertNotIn("review_screen_frame_once", poll_text)
        self.assertLess(poll_text.index("screen_review_result_tree.delete"), poll_text.index("show(preview_render=preview_render, preview_frame=image, preview_token=expected_generation)"))
        self.assertNotIn("screen_review_snapshots.clear", poll_text)
        self.assertNotIn("selection_set", poll_text)

        start_text = ast.unparse(nested["start_monitoring"])
        self.assertIn("screen_review_result_tree.delete", start_text)
        self.assertIn("screen_review_snapshots", start_text)
        self.assertNotIn("screen_review_snapshots.clear", start_text)
        self.assertNotIn("_render_screen_review_snapshot", start_text)
        self.assertNotIn("review_screen_frame_once", start_text)
        self.assertIn("screen_review_plan = None", start_text)

        selected = ast.unparse(nested["_selected_screen_review_projects"])
        self.assertIn("_screen_review_project_rows", selected)
        self.assertIn("screen_review_catalog_signature", selected)
        self.assertIn("refresh_screen_review_choices", selected)
        self.assertIn("Visual project data changed", selected)
        self.assertIn("live_by_slot", selected)
        self.assertNotIn("screen_review_projects_by_slot", selected)
        project_rows = ast.unparse(nested["_screen_review_project_rows"])
        self.assertIn("visual_projects.items", project_rows)

        crop_text = ast.unparse(nested["commit_narrowed_scope"])
        self.assertIn("invalidate_screen_review", crop_text)
        self.assertNotIn("visual_frame_id += 1", crop_text)
        self.assertNotIn("visual_frame_captured_at_ms =", crop_text)
        finish_text = ast.unparse(nested["finish"])
        self.assertIn("invalidate_screen_review", finish_text)
        self.assertNotIn("visual_frame_id += 1", finish_text)
        self.assertNotIn("visual_frame_captured_at_ms =", finish_text)

        bounds = ast.unparse(nested["preview_screen_review_regions"])
        self.assertIn("screen_review_confirmed.set(False)", bounds)
        self.assertIn("pixel_region", bounds)
        self.assertIn("normalized_region", bounds)

    def test_teach_comparison_headline_distinguishes_zero_unknown_and_untrained(self):
        state = RoundState(0, PlayStyle(), None, ())
        outcome = TeachRoundOutcome(
            1, 0, ((0.0, 0.0, 1.0, 0),),
            ("manual_keyboard",), True, "complete", (),
        )
        comparison = compare_teach_round(state, outcome)
        headline = format_teach_comparison_headline(comparison)
        details = format_teach_comparison_summary(comparison)

        self.assertIn("PlayStyle is untrained", headline)
        self.assertIn("no model predictions", headline)
        self.assertIn("Temporal model unavailable", headline)
        self.assertIn("Zero is an explicit pause/release", headline)
        self.assertIn("unknown is not zero", headline)
        self.assertEqual(len(headline.splitlines()), 3)
        self.assertIn("not an independent holdout", details)
        self.assertIn("manual_keyboard", details)
        self.assertIn("unavailable", details)
        self.assertEqual(format_teach_comparison_direction(0), "0 (pause/release)")
        self.assertEqual(format_teach_comparison_direction(None), "unknown")
        self.assertEqual(
            format_teach_comparison_reason("insufficient_support"),
            "Nearby demonstrations insufficient",
        )
        self.assertEqual(
            format_teach_comparison_reason("conflicting_actions"),
            "Nearby demonstrations conflict",
        )
        self.assertEqual(
            format_teach_comparison_prediction(StrategyResult(
                "play_style", "ready", None, "insufficient_support",
                None, None, None, None,
            )),
            ("Unknown", "insufficient_support"),
        )
        self.assertEqual(
            format_teach_comparison_prediction(StrategyResult(
                "play_style", "ready", 0, "supported", 0, True, None, None,
            )),
            ("0 (pause/release)", "supported"),
        )
        self.assertEqual(
            format_teach_comparison_prediction(StrategyResult(
                "temporal_imitation", "unavailable", None,
                "unavailable_model", None, None, None, None,
            )),
            ("Unavailable", "unavailable_model"),
        )

        trained = PlayStyle()
        for index, (dx, action) in enumerate(((-40, -1), (0, 0), (40, 1)) * 4):
            trained.record(index / 30, dx, 50, action)
        self.assertTrue(trained.train())
        prior_rows = trained.recorded_samples()
        prior_examples = examples_from_rows(
            prior_rows, "manual_keyboard", round_completed=True,
        )
        ready_comparison = compare_teach_round(
            RoundState(3, trained, None, prior_examples),
            TeachRoundOutcome(
                2, 3,
                ((0.0, -40.0, 50.0, -1), (0.04, -20.0, 50.0, -1),
                 (0.08, 20.0, 50.0, 1), (0.12, 40.0, 50.0, 1)),
                ("manual_keyboard",) * 4, True, "complete", (),
            ),
        )
        play_summary = next(
            item for item in ready_comparison.summaries
            if item.strategy == "play_style" and item.partition == "all"
        )
        ready_headline = format_teach_comparison_headline(ready_comparison)
        self.assertIn(
            f"predicted {play_summary.predicted_count}/{play_summary.denominator}",
            ready_headline,
        )
        self.assertIn(f"direction match {play_summary.direction_match_count}", ready_headline)
        self.assertIn(f"unknown {play_summary.unknown_count}", ready_headline)

    def test_teach_comparison_ui_uses_current_closure_fields_and_invalidates_stale_callbacks(self):
        source = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}

        def declared_nonlocals(function):
            return {
                name for node in ast.walk(function)
                if isinstance(node, ast.Nonlocal)
                for name in node.names
            }

        self.assertTrue({
            "teach_round_comparison_window", "teach_round_comparison_tree",
            "teach_round_comparison_generation", "teach_round_comparison_job",
        }.issubset(declared_nonlocals(nested["compare_pending_teach_round"])))
        self.assertIn(
            "teach_round_comparison_button",
            declared_nonlocals(nested["show_teach_supplement_review"]),
        )
        self.assertTrue({
            "teach_round_dialog", "teach_round_comparison_button",
        }.issubset(declared_nonlocals(nested["close_teach_round_dialog"])))
        cells = set(inspect.unwrap(scope_module.main).__code__.co_cellvars)
        self.assertTrue({
            "teach_round_comparison_window", "teach_round_comparison_tree",
            "teach_round_comparison_button",
        }.issubset(cells))

        compare = ast.unparse(nested["compare_pending_teach_round"])
        self.assertIn("outcome is not expected_outcome", compare)
        self.assertIn("parent is not expected_parent", compare)
        self.assertIn("teach_round_comparison_job_is_current(job)", compare)
        self.assertIn("Queue(maxsize=1)", compare)
        self.assertIn("Event()", compare)
        self.assertIn("compare_teach_round", compare)

        render = ast.unparse(nested["render_teach_round_comparison_rows"])
        self.assertIn("start + 48", render)
        self.assertIn("root.after(1", render)
        self.assertIn("teach_round_comparison_job_is_current(job)", render)

        invalidate = ast.unparse(nested["invalidate_teach_round_comparison"])
        self.assertIn("job['cancel'].set()", invalidate)
        self.assertIn("teach_round_comparison_window.destroy()", invalidate)
        self.assertNotIn("pending_teach_outcome = None", invalidate)
        self.assertNotIn("teach_round_comparison_baseline = None", invalidate)

        review = ast.unparse(nested["show_teach_supplement_review"])
        self.assertIn("compare_pending_teach_round(item, owner)", review)
        self.assertIn("confirm_teach_supplement_append(item, owner)", review)
        self.assertIn("discard_teach_supplement(item, owner)", review)
        discard = ast.unparse(nested["discard_teach_supplement"])
        discard_prompt = discard.index("messagebox.askyesno")
        discard_owner_check = discard.index("pending_teach_outcome is not outcome")
        discard_mutation = discard.index("pending_teach_outcome = None")
        self.assertLess(discard_prompt, discard_owner_check)
        self.assertLess(discard_owner_check, discard_mutation)
        self.assertIn("teach_round_dialog is not dialog", discard[discard_owner_check:])
        confirm = ast.unparse(nested["confirm_teach_supplement_append"])
        confirm_nonlocals = declared_nonlocals(nested["confirm_teach_supplement_append"])
        self.assertIn("teach_round_comparison_baseline", confirm_nonlocals)
        confirm_prompt = confirm.index("messagebox.askokcancel")
        confirm_owner_check = confirm.index("pending_teach_outcome is not outcome", confirm_prompt)
        confirm_commit = confirm.index("commit_round_append", confirm_prompt)
        self.assertLess(confirm_prompt, confirm_owner_check)
        self.assertLess(confirm_owner_check, confirm_commit)
        self.assertIn("teach_round_dialog is not dialog", confirm[confirm_owner_check:])
        self.assertIn("teach_round_revision != revision", confirm[confirm_owner_check:])
        self.assertIn("teach_round_comparison_baseline is not comparison_baseline", confirm[confirm_owner_check:])
        confirm_pending_clear = confirm.index("pending_teach_outcome = None", confirm_commit)
        confirm_baseline_clear = confirm.index(
            "teach_round_comparison_baseline = None", confirm_pending_clear,
        )
        self.assertLess(confirm_pending_clear, confirm_baseline_clear)
        self.assertLess(confirm_baseline_clear, confirm.index("return True", confirm_baseline_clear))
        self.assertLess(
            confirm.index("teach_round_undo_token = committed.undo_token"),
            confirm_baseline_clear,
        )
        confirm_cancel = confirm[confirm.index("if confirmed is not True", confirm_prompt):confirm_commit]
        self.assertNotIn("teach_round_comparison_baseline = None", confirm_cancel)

        undo = ast.unparse(nested["undo_last_teach_supplement"])
        self.assertIn("teach_round_comparison_baseline", declared_nonlocals(
            nested["undo_last_teach_supplement"],
        ))
        undo_success = undo.index("undo_round_append")
        undo_baseline_clear = undo.index(
            "teach_round_comparison_baseline = None", undo_success,
        )
        self.assertLess(undo_success, undo_baseline_clear)
        undo_cancel = undo[undo.index("messagebox.askyesno"):undo_success]
        self.assertNotIn("teach_round_comparison_baseline = None", undo_cancel)
        dialog_close = ast.unparse(nested["close_teach_round_dialog"])
        self.assertNotIn("teach_round_comparison_baseline = None", dialog_close)
        self.assertNotIn("pending_teach_outcome = None", dialog_close)
        show_page = ast.unparse(nested["show_page"])
        close_app = ast.unparse(nested["close_app"])
        self.assertIn("previous_page == 'teach'", show_page)
        self.assertIn("close_teach_round_dialog()", show_page)
        self.assertIn("close_teach_round_dialog()", close_app)

    def test_teach_comparison_returns_focus_only_to_its_current_visible_opener(self):
        # OpenAI-Codex_SourceCode05
        module = ast.parse(inspect.getsource(scope_module.main))
        callbacks = {node.name: node for node in ast.walk(module) if isinstance(node, ast.FunctionDef)}
        names = ("teach_round_comparison_job_is_current", "return_teach_comparison_focus",
                 "close_teach_round_comparison")
        code = compile(ast.Module(body=[callbacks[name] for name in names], type_ignores=[]),
                       "<Teach comparison close>", "exec")

        def window_area(x, y, width, height, *, master=None):
            return SimpleNamespace(
                master=master, winfo_exists=Mock(return_value=1), winfo_viewable=Mock(return_value=1),
                winfo_rootx=lambda: x, winfo_rooty=lambda: y,
                winfo_width=lambda: width, winfo_height=lambda: height,
            )

        cases = (
            "current", "other-page", "shutdown", "invalidated", "old-generation", "changed-baseline",
            "closed-parent", "replaced-parent", "replaced-opener", "disabled-opener",
            "hidden-opener", "clipped-opener", "outside-application", "another-dialog",
            "another-grab", "old-close-after-reopen", "focus-query-error",
        )
        for case in cases:
            with self.subTest(case=case):
                events = []
                parent = window_area(100, 100, 460, 380)
                footer = window_area(108, 392, 444, 80, master=parent)
                opener = window_area(116, 404, 236, 42, master=footer)
                opener.instate = Mock(return_value=False)
                opener.focus_set = Mock(side_effect=lambda: events.append("focus opener"))
                comparison = window_area(120, 110, 430, 365, master=parent)
                focus = SimpleNamespace(winfo_toplevel=lambda: comparison)
                outcome = object()
                baseline = object()
                job = dict(
                    parent=parent, opener=opener, window=comparison, generation=4,
                    cancel=Event(), invalidated=False, outcome=outcome, baseline=baseline,
                )
                tcl_error = type("SyntheticTclError", (Exception,), {})
                root = SimpleNamespace(
                    focus_displayof=Mock(return_value=focus), grab_current=Mock(return_value=None),
                )
                env = dict(
                    root=root, tk=SimpleNamespace(TclError=tcl_error), active_page="teach",
                    frame_search_shutdown=False, teach_round_dialog=parent,
                    teach_round_comparison_button=opener, teach_round_comparison_job=job,
                    teach_round_comparison_window=comparison, teach_round_comparison_generation=4,
                    teach_round_comparison_baseline_is_current=Mock(return_value=True),
                    pending_teach_outcome=outcome, pending_teach_stale=False,
                    teach_round_status=SimpleNamespace(set=Mock()),
                    run_teach_round_ui_update=lambda update: update(),
                )

                def invalidate(_reason):
                    events.append("close comparison")
                    job["cancel"].set()

                env["invalidate_teach_round_comparison"] = invalidate
                if case == "other-page":
                    env["active_page"] = "monitor"
                elif case == "shutdown":
                    env["frame_search_shutdown"] = True
                elif case == "invalidated":
                    job["invalidated"] = True
                elif case == "old-generation":
                    env["teach_round_comparison_generation"] += 1
                elif case == "changed-baseline":
                    env["teach_round_comparison_baseline_is_current"].return_value = False
                elif case == "closed-parent":
                    parent.winfo_viewable.return_value = 0
                elif case == "replaced-parent":
                    env["teach_round_dialog"] = object()
                elif case == "replaced-opener":
                    env["teach_round_comparison_button"] = object()
                elif case == "disabled-opener":
                    opener.instate.return_value = True
                elif case == "hidden-opener":
                    opener.winfo_viewable.return_value = 0
                elif case == "clipped-opener":
                    footer.winfo_width = lambda: 100
                elif case == "outside-application":
                    root.focus_displayof.return_value = None
                elif case == "another-dialog":
                    root.focus_displayof.return_value = SimpleNamespace(winfo_toplevel=object)
                elif case == "another-grab":
                    root.grab_current.return_value = object()
                elif case == "old-close-after-reopen":
                    env["teach_round_comparison_window"] = object()
                elif case == "focus-query-error":
                    root.focus_displayof.side_effect = tcl_error

                exec(code, env)
                self.assertEqual(env["close_teach_round_comparison"](comparison), "break")
                self.assertIs(env["pending_teach_outcome"], outcome)
                self.assertIs(job["baseline"], baseline)
                if case == "current":
                    self.assertEqual(events, ["focus opener", "close comparison"])
                    opener.focus_set.assert_called_once_with()
                elif case == "old-close-after-reopen":
                    self.assertEqual(events, [])
                    self.assertFalse(job["cancel"].is_set())
                    opener.focus_set.assert_not_called()
                else:
                    self.assertEqual(events, ["close comparison"])
                    opener.focus_set.assert_not_called()

    # OpenAI-Codex_SourceCode01
    def test_teach_review_dialogs_use_bounded_layout_and_reachable_close(self):
        module = ast.parse(inspect.getsource(scope_module.main))
        callbacks = {node.name: node for node in ast.walk(module) if isinstance(node, ast.FunctionDef)}
        for name, size, close_callback in (
            ("compare_pending_teach_round", (1180, 760), "close_teach_round_comparison"),
            ("show_teach_supplement_review", (940, 650), "close_teach_round_dialog"),
            ("show_learning_comparison", (760, 560), "close_comparison_window"),
        ):
            with self.subTest(dialog=name):
                function = callbacks[name]
                source = ast.unparse(function)
                self.assertIn("review_layout.configure_review_dialog(root, ", source)
                self.assertIn(str(size), source)
                self.assertIn("linux_api=linux_api", source)
                self.assertIn("review_layout.bind_review_actions", source)
                self.assertIn("'<Escape>'", source)
                self.assertIn("'WM_DELETE_WINDOW'", source)
                self.assertIn(close_callback, source)
                self.assertIn("focus_set()", source)

        comparison = callbacks["compare_pending_teach_round"]
        comparison_source = ast.unparse(comparison)
        self.assertIn("'opener': teach_round_comparison_button", comparison_source)
        self.assertIn("command=lambda owner=window: close_teach_round_comparison(owner)", comparison_source)
        self.assertIn("window.bind('<Escape>', lambda _event, owner=window: close_teach_round_comparison(owner))",
                      comparison_source)
        self.assertIn("window.protocol('WM_DELETE_WINDOW', lambda owner=window: close_teach_round_comparison(owner))",
                      comparison_source)
        strategy_hook = next(node for node in ast.walk(comparison)
                             if isinstance(node, ast.FunctionDef) and node.name == "prioritize_strategy")
        hook = ast.unparse(strategy_hook)
        self.assertIn("configure(displaycolumns=order)", hook)
        self.assertIn("tree.xview_moveto(0)", hook)
        self.assertIn("timing_choice.bind('<<ComboboxSelected>>', prioritize_strategy", ast.unparse(comparison))
        for name in ("compare_pending_teach_round", "show_teach_supplement_review"):
            source = ast.unparse(callbacks[name])
            self.assertIn("xscrollcommand=horizontal.set", source)
            self.assertIn("yscrollcommand=vertical.set", source)

    def test_teach_review_canvas_reserves_space_for_its_focus_ring(self):
        # OpenAI-Codex_SourceCode03: use the actual Review callbacks and theme options.
        from shadowplayer_worker.app import desktop_theme

        source = ast.parse(inspect.getsource(scope_module.main))
        main = source.body[0]
        callbacks = {node.name: node for node in ast.walk(source) if isinstance(node, ast.FunctionDef)}
        review = callbacks["show_teach_supplement_review"]

        def assignment(statements, name):
            return next(node for node in statements if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == name
                                for target in node.targets))

        def viewport_binding(statement):
            return (
                isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
                and ast.unparse(statement.value.func) == "viewport.bind"
            )

        canvas, body, tree, shell = Mock(), Mock(), Mock(), object()
        constructor = Mock(return_value=canvas)
        env = dict(
            tk=SimpleNamespace(Canvas=constructor), desktop_theme=desktop_theme,
            shell=shell, body=body, body_window="review", tree=tree, review_row_height=24,
        )
        nodes = [
            assignment(main.body, "scroll_focus_inset"),
            assignment(main.body, "scroll_focus_options"),
            callbacks["scroll_viewport_extent"],
            assignment(review.body, "viewport"),
            callbacks["reveal_review_focus"],
            callbacks["fit_review_body"],
            *(statement for statement in review.body if viewport_binding(statement)),
        ]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<Teach review viewport>", "exec"), env)

        constructor.assert_called_once_with(
            shell, width=1, height=1, bd=0, takefocus=True,
            background=desktop_theme.COLORS["background"], highlightthickness=2,
            highlightbackground=desktop_theme.COLORS["border"], highlightcolor=desktop_theme.COLORS["focus"],
        )
        bindings = {call.args[0]: call.args[1] for call in canvas.bind.call_args_list}
        self.assertEqual(set(bindings), {"<Prior>", "<Next>", "<Configure>"})
        self.assertEqual(bindings["<Prior>"](None), "break")
        self.assertEqual(bindings["<Next>"](None), "break")
        self.assertEqual([call.args for call in canvas.yview_scroll.call_args_list],
                         [(-1, "pages"), (1, "pages")])

        for width, height, body_width, rows in ((320, 240, 316, 7), (3, 3, 1, 1)):
            with self.subTest(viewport=(width, height)):
                bindings["<Configure>"](SimpleNamespace(width=width, height=height))
                canvas.itemconfigure.assert_called_with("review", width=body_width)
                tree.configure.assert_called_with(height=rows)

        body.winfo_rooty.return_value = 100
        body.winfo_height.return_value = 600
        canvas.winfo_height.return_value = 240
        canvas.canvasy.side_effect = lambda position: 98 + position
        control = Mock(master=body)
        control.winfo_ismapped.return_value = True
        control.winfo_height.return_value = 18
        reveal = env["reveal_review_focus"]
        for control_root_y, offset in ((420, 102 / 600), (199, 99 / 600), (418, None), (200, None)):
            with self.subTest(control_root_y=control_root_y):
                canvas.yview_moveto.reset_mock()
                control.winfo_rooty.return_value = control_root_y
                reveal(SimpleNamespace(widget=control))
                if offset is None:
                    canvas.yview_moveto.assert_not_called()
                else:
                    canvas.yview_moveto.assert_called_once_with(offset)
        control.focus_set.assert_not_called()

    def _bind_app_close(self, namespace, *, real_close=False):
        # OpenAI-Codex_SourceCode01: bind the real callbacks without starting Tk.
        from shadowplayer_worker.app.visual_close import VisualSaveHistory

        namespace.setdefault("visual_projects", {})
        namespace.setdefault("visual_save_history", VisualSaveHistory())
        module = ast.parse(inspect.getsource(scope_module.main))
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef))
        functions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        names = [
            "current_learning_fingerprint", "current_visual_close_state",
            "learning_close_state", "learning_close_warning", "request_app_close",
            "revoke_notice_acceptance",
        ]
        if real_close:
            names.append("close_app")
        factory = ast.parse(
            "def bind_app_close():\n"
            "    frame_search_shutdown = False\n"
            "    comparison_poll_after = None\n"
            "    return close_app, revoke_notice_acceptance\n"
        ).body[0]
        factory.body[-1:-1] = [functions[name] for name in names]
        code = compile(ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[])),
                       "<learning close callbacks>", "exec")
        exec(code, namespace)
        return namespace["bind_app_close"]()

    def test_main_close_discloses_only_unsaved_or_in_progress_learning(self):
        # OpenAI-Codex_SourceCode03: an import blocks closing before any draft is touched.
        from shadowplayer_worker.app.learning_close import LearningSaveHistory, learning_fingerprint
        from shadowplayer_worker.app.visual_close import VisualSaveHistory, VisualSaveSnapshot

        prefix = "Closing ShadowPlayer will discard the following data."
        footer = "Choose Cancel to keep working or OK to discard and close."
        untrained = (
            "Samples in the unsaved demonstration — 1",
            "This demonstration is not trained yet. Return to Teach to review it.",
        )
        unsaved_visual = (
            "Visual teaching projects with unsaved changes — 1",
            "Examples in those projects — 1",
        )
        unknown_visual = ("ShadowPlayer could not verify whether the visual teaching projects were saved.",)
        cases = {
            "empty": (),
            "visual empty": (),
            "visual saved": (),
            "visual cancel": unsaved_visual,
            "visual close": unsaved_visual,
            "visual changed": unsaved_visual,
            "visual workspace changed": unsaved_visual,
            "visual unknown": unknown_visual,
            "visual unknown changed": unknown_visual,
            "visual unknown replaced": unknown_visual,
            "visual snapshot error": unknown_visual,
            "unsaved cancel": untrained,
            "unsaved close": untrained,
            "stale learning": untrained,
            "stale workspace": untrained,
            "reentrant close": untrained,
            "import active": (),
            "import starts during learning confirmation": untrained,
            "import starts during workspace confirmation": (),
            "workspace not initialized": (),
            "loaded": (),
            "exported": (),
            "partial export": ("The saved ZIP does not include the current round status or AI annotation modes.",),
            "pending": ("A Teach round is waiting for review.",),
            "active": ("A Teach round is still in progress.",),
            "unverified": ("ShadowPlayer could not verify whether the current learning data was saved.",),
        }
        for scenario, details in cases.items():
            with self.subTest(scenario=scenario):
                model = PlayStyle()
                history = LearningSaveHistory()
                reviewed = ()
                if scenario in ("loaded", "exported", "partial export", "pending"):
                    for index in range(12):
                        model.record(index / 30, index, 25, -1 if index % 2 else 1)
                    self.assertTrue(model.train())
                    reviewed = examples_from_rows(
                        model.trained_samples(), "manual_keyboard", round_completed=True,
                    )
                    checkpoint = learning_fingerprint(
                        model, reviewed, None, snapshot_rows=learning_model_row_snapshot,
                        digest=scope_module.typed_export_state_digest,
                    )
                    if scenario in ("exported", "partial export"):
                        history.observe_export(
                            checkpoint, include_review=scenario == "exported", include_temporal=False,
                        )
                    else:
                        history.observe_load(checkpoint)
                elif (scenario in ("import active", "workspace not initialized")
                      or (details and scenario not in ("active", "unverified") and not scenario.startswith("visual "))):
                    model.record(0, 0, 25, -1)

                project = VisualTeachingProject()
                projects = {}
                visual_history = VisualSaveHistory()
                if scenario.startswith("visual "):
                    projects["synthetic project"] = project
                    if scenario != "visual empty":
                        rows = self._visual_checkpoint_rows("Menu")
                        project.replace_examples(rows)
                        if scenario == "visual saved":
                            self.assertIs(visual_history.remember((project,), (rows,)), True)
                if scenario.startswith("visual unknown"):
                    visual_history = Mock()
                    visual_history.snapshot.side_effect = lambda _: VisualSaveSnapshot(None, None, (), object())
                if scenario == "visual snapshot error":
                    visual_history = Mock()
                    visual_history.snapshot.side_effect = ValueError("synthetic fingerprint error")

                root = SimpleNamespace(winfo_exists=lambda: 1, destroy=Mock())
                workspace = Mock(confirm_pending_close=Mock(return_value=True))
                if scenario.startswith("import "):
                    workspace.import_in_progress = scenario == "import active"
                prompt = Mock(return_value=True)
                translate = Mock(side_effect=lambda key: key)
                namespace = dict(
                    root=root, tk=SimpleNamespace(TclError=RuntimeError),
                    model=model, review_examples=reviewed, temporal_policy=None, teach_round_revision=0,
                    teach_round_serial=1, teach_round_active=scenario == "active",
                    teach_round_active_id=1 if scenario == "active" else None,
                    pending_teach_outcome=object() if scenario == "pending" else None,
                    learning_save_history=history, unverifiable_learning_fingerprint=object(),
                    learning_fingerprint=learning_fingerprint,
                    learning_model_row_snapshot=learning_model_row_snapshot,
                    typed_export_state_digest=scope_module.typed_export_state_digest,
                    frame_search_page_revision=0,
                    workspace_panel=None if scenario == "workspace not initialized" else workspace,
                    close_confirmation_active=[False], native_messagebox=SimpleNamespace(askokcancel=prompt),
                    language=SimpleNamespace(text=translate), update_state=Mock(),
                    visual_projects=projects, visual_save_history=visual_history,
                    clear_frame_search=Mock(), clear_visual_evaluation=Mock(), clear_source_policy=Mock(),
                    clear_historical_session=Mock(), stop_active_practice=Mock(), close_teach_round_dialog=Mock(),
                    invalidate_comparison_view=Mock(), scope_check_loop=Mock(), clear=Mock(),
                    teach_controller=None, imitate_controller=None, numeric_reading_opt_in=Mock(),
                    numeric_review_trace=object(), scene_category_history_opt_in=Mock(),
                    scene_category_history_trace=object(), vision_scope_reviewed=Mock(), vision_review_trace=object(),
                )
                if scenario == "unverified":
                    namespace["learning_fingerprint"] = Mock(side_effect=ValueError("unverified synthetic state"))
                close, _withdraw = self._bind_app_close(namespace, real_close=True)

                def confirm_learning(*_args, **_kwargs):
                    if scenario == "stale learning":
                        model.record(1, 10, 25, 1)
                    if scenario == "import starts during learning confirmation":
                        workspace.import_in_progress = True
                    if scenario in ("visual changed", "visual unknown changed"):
                        project.replace_examples(self._visual_checkpoint_rows("Edited"))
                    if scenario == "visual unknown replaced":
                        replacement = VisualTeachingProject()
                        replacement.replace_examples(project.examples)
                        projects["synthetic project"] = replacement
                    if scenario == "reentrant close":
                        close()
                    return scenario not in ("unsaved cancel", "reentrant close", "visual cancel")

                def confirm_workspace():
                    if scenario == "stale workspace":
                        model.record(1, 10, 25, 1)
                    if scenario == "visual workspace changed":
                        project.replace_examples(self._visual_checkpoint_rows("Edited"))
                    if scenario == "import starts during workspace confirmation":
                        workspace.import_in_progress = True
                    return True

                prompt.side_effect = confirm_learning
                workspace.confirm_pending_close.side_effect = confirm_workspace
                close()
                if details:
                    prompt.assert_called_once_with(
                        "Unsaved learning data", "\n".join((prefix, *details, footer)),
                        parent=root, default="cancel",
                    )
                    if details == untrained:
                        self.assertIn("Samples in the unsaved demonstration — {0}",
                                      [call.args[0] for call in translate.call_args_list])
                else:
                    prompt.assert_not_called()
                workspace.confirm_pending_changes.assert_not_called()
                denied_before_workspace = (
                    "unsaved cancel", "stale learning", "reentrant close", "visual cancel",
                    "visual changed", "visual unknown changed", "visual unknown replaced",
                    "import active", "import starts during learning confirmation", "workspace not initialized",
                )
                if scenario in denied_before_workspace:
                    workspace.confirm_pending_close.assert_not_called()
                else:
                    workspace.confirm_pending_close.assert_called_once_with()
                if scenario in (*denied_before_workspace, "stale workspace", "visual workspace changed",
                                "import starts during workspace confirmation"):
                    root.destroy.assert_not_called()
                    namespace["update_state"].stop.assert_not_called()
                    namespace["clear"].assert_not_called()
                else:
                    root.destroy.assert_called_once_with()
                    namespace["update_state"].stop.assert_called_once_with()
                self.assertEqual(namespace["close_confirmation_active"], [False])

    def test_notice_withdrawal_keeps_drafts_until_a_current_withdrawal_succeeds(self):
        from shadowplayer_worker.app.learning_close import LearningSaveHistory, learning_fingerprint

        for scenario in ("cancel", "truthy", "stale prompt", "learning cancel", "stale learning",
                         "visual cancel", "stale visual", "workspace cancel", "stale workspace",
                         "import active", "import starts during notice", "import starts during learning",
                         "import starts during workspace", "workspace replaced during notice",
                         "read only", "write denied", "storage failed", "success"):
            with self.subTest(scenario=scenario):
                calls = []
                draft = "unsaved synthetic draft"
                workspace = Mock()
                workspace.draft_text = draft
                if scenario.startswith("import "):
                    workspace.import_in_progress = scenario == "import active"
                root = SimpleNamespace(winfo_exists=lambda: 1)
                notice_path = object()
                model = PlayStyle()
                if scenario in ("learning cancel", "stale learning", "import active", "import starts during learning"):
                    model.record(0, 0, 25, -1)
                visual = VisualTeachingProject()
                visual_projects = {}
                if scenario in ("visual cancel", "stale visual"):
                    visual.replace_examples(self._visual_checkpoint_rows("Menu"))
                    visual_projects["synthetic project"] = visual
                namespace = {
                    "visual_projects": visual_projects,
                    "frame_search_page_revision": 4,
                    "linux_storage_disabled": False,
                    "profile_read_only": scenario == "read only",
                    "ensure_profile_write": Mock(return_value=scenario != "write denied"),
                    "root": root,
                    "tk": SimpleNamespace(TclError=RuntimeError),
                    "workspace_panel": workspace,
                    "notice_path": notice_path,
                    "close_confirmation_active": [False],
                    "model": model, "review_examples": (), "temporal_policy": None,
                    "teach_round_revision": 0, "teach_round_serial": 0, "teach_round_active": False,
                    "teach_round_active_id": None, "pending_teach_outcome": None,
                    "learning_save_history": LearningSaveHistory(),
                    "unverifiable_learning_fingerprint": object(),
                    "learning_fingerprint": learning_fingerprint,
                    "learning_model_row_snapshot": learning_model_row_snapshot,
                    "typed_export_state_digest": scope_module.typed_export_state_digest,
                    "language": SimpleNamespace(text=lambda key: key),
                }

                def confirm_notice(*_args, **_kwargs):
                    calls.append("notice")
                    if scenario == "stale prompt":
                        namespace["frame_search_page_revision"] += 1
                    if scenario == "import starts during notice":
                        workspace.import_in_progress = True
                    if scenario == "workspace replaced during notice":
                        namespace["workspace_panel"] = Mock(import_in_progress=False)
                    return {"cancel": False, "truthy": 1}.get(scenario, True)

                def confirm_learning(*_args, **_kwargs):
                    calls.append("learning")
                    if scenario == "stale learning":
                        model.record(1, 10, 25, 1)
                    if scenario == "stale visual":
                        visual.replace_examples(self._visual_checkpoint_rows("Edited"))
                    if scenario == "import starts during learning":
                        workspace.import_in_progress = True
                    return scenario not in ("learning cancel", "visual cancel")

                def confirm_workspace():
                    calls.append("workspace")
                    if scenario == "stale workspace":
                        namespace["frame_search_page_revision"] += 1
                    if scenario == "import starts during workspace":
                        workspace.import_in_progress = True
                    return scenario != "workspace cancel"

                def invalidate(_path):
                    calls.append("disk")
                    self.assertEqual(workspace.draft_text, draft)
                    return scenario != "storage failed"

                workspace.confirm_pending_close.side_effect = confirm_workspace
                namespace.update(
                    messagebox=SimpleNamespace(askyesno=Mock(side_effect=confirm_notice), showerror=Mock()),
                    native_messagebox=SimpleNamespace(askokcancel=Mock(side_effect=confirm_learning)),
                    invalidate_notice_decision=Mock(side_effect=invalidate),
                    close_app=Mock(side_effect=lambda **_kwargs: calls.append("close")),
                )
                _close, withdraw = self._bind_app_close(namespace)
                withdraw()
                if scenario == "import active":
                    namespace["messagebox"].askyesno.assert_not_called()
                else:
                    self.assertEqual(namespace["messagebox"].askyesno.call_args.kwargs,
                                     {"parent": root, "default": "no"})
                workspace.confirm_pending_changes.assert_not_called()
                self.assertEqual(workspace.draft_text, draft)
                if scenario == "import active":
                    self.assertEqual(calls, [])
                    namespace["native_messagebox"].askokcancel.assert_not_called()
                    workspace.confirm_pending_close.assert_not_called()
                elif scenario in ("cancel", "truthy", "stale prompt", "import starts during notice",
                                  "workspace replaced during notice"):
                    self.assertEqual(calls, ["notice"])
                    workspace.confirm_pending_close.assert_not_called()
                elif scenario in ("learning cancel", "stale learning", "import starts during learning"):
                    self.assertEqual(calls, ["notice", "learning"])
                    workspace.confirm_pending_close.assert_not_called()
                    self.assertEqual(namespace["native_messagebox"].askokcancel.call_args.kwargs,
                                     {"parent": root, "default": "cancel"})
                    self.assertEqual(model.sample_count, 2 if scenario == "stale learning" else 1)
                elif scenario in ("visual cancel", "stale visual"):
                    self.assertEqual(calls, ["notice", "learning"])
                    workspace.confirm_pending_close.assert_not_called()
                    question = namespace["native_messagebox"].askokcancel
                    question.assert_called_once()
                    self.assertEqual(question.call_args.kwargs, {"parent": root, "default": "cancel"})
                    self.assertIn("Examples in those projects — 1", question.call_args.args[1])
                    self.assertEqual(visual.examples, self._visual_checkpoint_rows(
                        "Menu" if scenario == "visual cancel" else "Edited",
                    ))
                elif scenario in ("read only", "write denied"):
                    self.assertEqual(calls, ["notice", "workspace"])
                elif scenario in ("workspace cancel", "stale workspace", "import starts during workspace"):
                    self.assertEqual(calls, ["notice", "workspace"])
                else:
                    expected = ["notice", "workspace", "disk"]
                    if scenario == "success":
                        expected.append("close")
                    self.assertEqual(calls, expected)
                if scenario == "success":
                    namespace["invalidate_notice_decision"].assert_called_once_with(notice_path)
                    namespace["close_app"].assert_called_once_with(skip_unsaved=True)
                else:
                    namespace["close_app"].assert_not_called()
                if scenario in ("storage failed", "read only", "write denied"):
                    namespace["messagebox"].showerror.assert_called_once()
                else:
                    namespace["messagebox"].showerror.assert_not_called()
                if scenario in ("storage failed", "success", "write denied"):
                    namespace["ensure_profile_write"].assert_called_once_with()
                else:
                    namespace["ensure_profile_write"].assert_not_called()
                if scenario not in ("storage failed", "success"):
                    namespace["invalidate_notice_decision"].assert_not_called()
                self.assertEqual(namespace["close_confirmation_active"], [False])

    def test_ai_request_review_callbacks_fail_closed_and_send_once(self):
        # Exercise the real callback with an in-memory scheduler and transport.
        from threading import BoundedSemaphore
        from shadowplayer_worker.providers.ai_assist import ProviderError
        from shadowplayer_worker.providers.ai_request_preview import (
            REVIEW_ERROR, RequestReviewError, ReviewEpoch, build_request_review,
        )
        from shadowplayer_worker.perception import observation_locator as locator
        from shadowplayer_worker.perception.scope_reading import prepare_masked_png, summarize_frame_changes

        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")

        def standalone(name):
            node = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == name)
            node.body = [ast.copy_location(ast.Global(names=n.names), n)
                         if isinstance(n, ast.Nonlocal) else n for n in node.body]
            return node

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                content = {"text": [], "events": []} if purpose == "scope_reading" else {"suggestion": None}
                return json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()

        cases = (("text", "signal_review"), ("vision", "signal_review"),
                 ("vision", "scope_reading"))
        # OpenAI-Codex_SourceCode05
        cancellation_changes = {
            "cancel_frame": {"visual_frame_id": 2, "visual_frame_captured_at_ms": 20},
            "cancel_source": {"source_label": "Different source"},
            "cancel_generation": {"visual_scope_generation": 2},
            "cancel_revision": {"visual_scope_revision": 5},
            "cancel_mask": {"vision_masks": [(5, 5, 12, 12)]},
            "cancel_page": {"active_page": "home"},
            "cancel_unpaused": {"preview_running": True},
            "cancel_late_revocation": {},
        }
        for modality, purpose in cases:
            if modality == "vision" and Image is None:
                continue
            decisions = ("cancel", "stale", "reenter", "late", "send")
            expired_decisions = ("expires_before_worker", "expires_before_delivery")
            if modality == "text":
                decisions += expired_decisions
            if purpose == "scope_reading":
                decisions += tuple(cancellation_changes)
            for decision in decisions:
                with self.subTest(modality=modality, purpose=purpose, decision=decision):
                    cfg = ProviderConfig(mode="local", provider="custom", modality=modality,
                                         endpoint="http://127.0.0.1:9000/v1/chat/completions",
                                         model="sample-model")
                    sent, tasks = [], []
                    seconds = [500.0]
                    root = SimpleNamespace(after=Mock(return_value="timer"), after_cancel=Mock())

                    def transport(request, **_kwargs):
                        sent.append(request.data)
                        return Response()

                    class Scheduled:
                        def __init__(self, *, target, daemon):
                            tasks.append(target)

                        def start(self):
                            pass

                    image = Image.new("RGB", (480, 300), (12, 34, 56)) if Image else object()
                    display_geometry = make_display_geometry(
                        (1920, 1080), 96,
                        (MonitorGeometry(1, (0, 0, 1920, 1080), True),),
                    )
                    env = dict(vars(scope_module))
                    env.update(
                        AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
                                                ProviderError=ProviderError, REVIEW_ERROR=REVIEW_ERROR, RequestReviewError=RequestReviewError,
                        build_request_review=build_request_review, prepare_masked_png=prepare_masked_png,
                        Image=Image, ai_signal_binding=None,
                        summarize_frame_changes=summarize_frame_changes,
                        active_page="monitor", ai_worker_busy=False, ai_review_busy=False,
                        historical_review_busy=False,
                        ai_worker_token=None, ai_worker_after=None, ai_worker_scope=None,
                        ai_active_mailbox=None, ai_request_serial=0, ai_result_request_token=None,
                        ai_inspection=None, ai_observation=None, ai_reviewed=False,
                        ai_location_context=None, visual_scope_revision=4,
                        ai_review_epoch=ReviewEpoch(), ai_send_gate=OneShotSendGate(),
                        ai_transport_slots=BoundedSemaphore(1),
                        ai_review_endpoints=set(), ai_review_endpoint_lock=scope_module.Lock(),
                        session=SimpleNamespace(
                            generation=1, accepts_result=lambda token: token == 1),
                        api=object(), target=None, source_label="Primary display selection",
                        visual_scope_display_geometry=display_geometry,
                        primary_display_dpi_window=[77],
                        _current_visual_source_is_current=lambda *_args: True,
                        _request_visual_source_is_current=lambda *_args: True,
                        frame=image, source_rect=(0, 0, 480, 300), source_size=(1920, 1080),
                        vision_review_rendered_frame=(id(image), 1), visual_scope_mode="one_shot_region",
                        crop_mode=False, mask_mode=False,
                        vision_masks=[], ai_config=cfg, visual_scope_generation=1,
                        visual_frame_id=1, visual_frame_captured_at_ms=10, frame_timestamp=10,
                        vision_scope_reviewed=SimpleNamespace(get=lambda: True),
                        local_change_reference=None, reading_baseline=None, reading_baseline_scope=None,
                        ai_local_model_proof=None, VerifiedLocalModel=VerifiedLocalModel,
                        reading_baseline_revision=0, reading_baseline_frame_id=None,
                        reading_baseline_captured_at_ms=None, preview_running=False,
                        current_reading_scope_key=lambda: ("synthetic",),
                        status=Mock(), ai_text=Mock(), analysis_text=Mock(), update_ai_buttons=Mock(),
                        numeric_reading_opt_in=SimpleNamespace(get=lambda: False),
                        numeric_reading_ticket=[None], numeric_reading_revision=[0],
                        scene_category_history_opt_in=SimpleNamespace(get=lambda: False),
                        scene_history_ticket=[None], clear_scene_history=Mock(),
                        discard_scene_history_request=Mock(),
                        clear_numeric_reading=Mock(), clear_numeric_confirmation=Mock(),
                        discard_numeric_reading_request=Mock(), consume_vision_review=Mock(),
                        clear_location_preview=Mock(), refresh_ai_location_choices=Mock(),
                        root=root, monotonic=lambda: seconds[0], render_ai_result=Mock(),
                        authorized_source_is_current=lambda *_a: True, clear=Mock(),
                        Thread=Scheduled, MultimodalClient=lambda config: MultimodalClient(config, transport),
                        analyze_retained_scope=lambda *_a: SimpleNamespace(dx=2, dy=8),
                    )
                    manual_history = purpose == "scope_reading" and decision == "send"
                    if manual_history:
                        from shadowplayer_worker.perception.scope_reading import NumericReadingSession, verify_scope_reading
                        history = NumericReadingSession()
                        row = SimpleNamespace(text="Health: 80%", value=80, language="en",
                                              confidence=.9, bounds=(.1, .1, .2, .2))
                        verified = verify_scope_reading((row,), (), source_size=(480, 300), png_size=(480, 300))
                        history.review((row,), verified, scope=("synthetic",), frame_id=1,
                                       captured_at_ms=10, is_current=lambda: True)
                        env.update(
                            numeric_reading_session=history, numeric_reading_opt_in=SimpleNamespace(get=lambda: True),
                            numeric_history_text=SimpleNamespace(set=Mock()), local_change_reference=object(),
                        )
                        extra = [standalone("clear_numeric_reading"), standalone("clear_reading_baseline")]
                    else:
                        extra = []
                    had_location = purpose == "scope_reading" and (
                        decision in ("cancel", "send") or decision in cancellation_changes
                    )
                    if had_location:
                        location_row = SimpleNamespace(kind="text", index=0)
                        prior_result = SimpleNamespace(modality="scope_reading")
                        views = {
                            key: {"rows": (), "selector": Mock(), "message": Mock()}
                            for key in ("monitor_ai", "ai")
                        }
                        env.update(
                            ai_inspection=prior_result, ai_result_request_token=17,
                            ai_visual_verification=SimpleNamespace(observations=(location_row,)),
                            ai_signal_binding=object(), visual_scope_mode="one_shot_region",
                            location_views=views, locator=locator,
                        )
                        extra += [standalone(name) for name in (
                            "ai_location_fingerprint", "refresh_ai_location_choices", "current_location_data",
                        )]
                    module = ast.fix_missing_locations(ast.Module(
                        body=extra + [standalone(name) for name in (
                            "finish_ai_request", "expire_ai_review", "poll_ai",
                            "vision_review_image_problem", "inspect_with_ai",
                        )],
                        type_ignores=[],
                    ))
                    exec(compile(module, str(path), "exec"), env)
                    if had_location:
                        previous_location = env["ai_location_fingerprint"]()
                        env["ai_location_context"] = previous_location
                        env["refresh_ai_location_choices"]()
                        self.assertEqual(views["monitor_ai"]["rows"], (location_row,))
                        if decision == "cancel_late_revocation":
                            def revoke_source(_token):
                                env["_request_visual_source_is_current"] = lambda *_args: False
                            env["discard_scene_history_request"] = revoke_source

                    def review(_root, facts, *, is_current):
                        self.assertTrue(is_current())
                        self.assertEqual(facts.purpose, purpose)
                        env["reviewed_digest"] = facts.body_sha256
                        if modality == "text":
                            self.assertIsNone(facts.image_png)
                        else:
                            self.assertEqual(hashlib.sha256(facts.image_png).hexdigest(),
                                             facts.image_sha256)
                        if had_location:
                            self.assertIsNone(env["ai_location_context"])
                            for view in views.values():
                                self.assertEqual(view["rows"], ())
                            with self.assertRaises(locator.LocatorError):
                                env["current_location_data"]("monitor_ai")
                        if decision in cancellation_changes:
                            env.update(cancellation_changes[decision])
                        if decision == "stale":
                            env["ai_review_epoch"].invalidate()
                        if decision == "reenter":
                            env["inspect_with_ai"](purpose)
                        return decision != "cancel" and decision not in cancellation_changes

                    env["review_ai_request"] = review
                    with patch.object(scope_module, "authorized_source_is_current", return_value=True):
                        env["inspect_with_ai"](purpose)
                        if decision == "late":
                            env["ai_review_epoch"].invalidate()
                        mailbox = env["ai_active_mailbox"]
                        if decision == "expires_before_worker":
                            self.assertEqual(len(tasks), 1)
                            seconds[0] += scope_module._AI_REVIEW_TIMEOUT
                        if tasks:
                            tasks[0]()
                            tasks[0]()
                        if decision in expired_decisions:
                            if decision == "expires_before_delivery":
                                self.assertTrue(mailbox.send_authorized)
                                seconds[0] += scope_module._AI_REVIEW_TIMEOUT
                            root.after.assert_called_once()
                            root.after.call_args.args[1]()
                            self.assertIsNone(env["ai_active_mailbox"])
                            self.assertFalse(env["ai_worker_busy"])
                            self.assertIsNone(env["ai_result_request_token"])
                            env["render_ai_result"].assert_not_called()
                            expected_message = (
                                scope_module._AI_REVIEW_TIMEOUT_AUTHORIZED
                                if decision == "expires_before_delivery" else scope_module._AI_REVIEW_TIMEOUT_UNSENT
                            )
                            env["ai_text"].set.assert_called_with(expected_message)
                            env["status"].set.assert_called_with(expected_message)
                    self.assertEqual(len(sent), int(decision in ("send", "reenter", "expires_before_delivery")))
                    if sent:
                        self.assertEqual(hashlib.sha256(sent[0]).hexdigest(), env["reviewed_digest"])
                    if had_location:
                        self.assertIsNone(env["ai_signal_binding"])
                        env["clear_location_preview"].assert_called_once_with()
                        if decision == "cancel":
                            self.assertIs(env["ai_inspection"], prior_result)
                            self.assertIs(env["ai_location_context"], previous_location)
                            env["ai_text"].set.assert_not_called()
                        else:
                            self.assertIsNone(env["ai_location_context"])
                        for view in views.values():
                            self.assertEqual(view["rows"], (location_row,) if decision == "cancel" else ())
                    if manual_history:
                        self.assertEqual(history._frame, 1)
                        row.value, row.text = 75, "Health: 75%"
                        verified = verify_scope_reading((row,), (), source_size=(480, 300), png_size=(480, 300))
                        result = history.review((row,), verified, scope=("synthetic",), frame_id=2,
                                                captured_at_ms=20, is_current=lambda: True)
                        self.assertEqual(result.rows[0].difference, -5)
                    if Image:
                        image.close()

    def test_signal_review_publishes_bound_evidence_and_rechecks_acceptance(self):
        # OpenAI-Codex
        from shadowplayer_worker.perception.scope_reading import (
            ScopeMaskIntersectionError, verify_scope_reading, verify_signal_review_evidence,
        )
        from shadowplayer_worker.providers.ai_assist import ReviewLedger
        from shadowplayer_worker.providers.ai_request_preview import ReviewEpoch

        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        main = next(node for node in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")

        def standalone(name):
            node = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == name)
            globals_used = {name for child in node.body if isinstance(child, ast.Nonlocal)
                            for name in child.names}
            class GlobalBindings(ast.NodeTransformer):
                def visit_Nonlocal(self, child):
                    if set(child.names) <= globals_used:
                        return ast.copy_location(ast.Global(names=child.names), child)
                    return child
            return GlobalBindings().visit(node)

        def event(name, box, order):
            x0, y0, x1, y1 = box
            return UIEvent(name, "Visible marker", .9,
                           (x0 / 480, y0 / 300, (x1 - x0) / 480, (y1 - y0) / 300), order)

        signal, paddle = (120, 90, 138, 108), (200, 260, 264, 270)
        result = InspectionResult((), (event("signal", signal, 0), event("paddle", paddle, 1)),
                                  ActionSuggestion("left", "Synthetic review", .9), "vision")
        frame, config = object(), ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "sample", modality="vision")
        source, rect, masks = "Primary display selection", (0, 0, 480, 300), ()
        display_geometry = make_display_geometry(
            (1920, 1080), 96,
            (MonitorGeometry(1, (0, 0, 1920, 1080), True),),
        )
        context = scope_module.signal_review_context(frame, 1, 10, 2, config, None, source, rect, masks, "monitor")
        scope = (None, source, frame, rect, (1920, 1080), display_geometry, 77,
                 (480, 300), masks, config, "signal_review", (480, 300), 10,
                 None, 1, 10, 0, None, None, False, (signal, paddle), context)
        self.assertEqual(len(scope), 22)
        self.assertIs(scope[5], display_geometry)
        self.assertEqual(scope[6], 77)
        mailbox = scope_module.AIRequestMailbox(7)
        self.assertTrue(mailbox.claim_worker())
        self.assertTrue(mailbox.publish((7, result, (1, 2), None)))
        epoch = ReviewEpoch()
        ticket = epoch.begin()
        prompt = Mock(return_value="Reviewed the visible markers")
        # OpenAI-Codex_SourceCode03: exercise an acceptance whose append preflight refused the row.
        original_model = PlayStyle()
        original_model.record(0.0, 1.0, 2.0, -1)
        original_rows = original_model.recorded_samples()
        original_strategy = SimpleNamespace(get=lambda: "PlayStyle", set=Mock())
        candidate = Mock(wraps=prepare_ai_review_candidate)
        add_label = Mock()
        env = dict(vars(scope_module))
        env.update(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            ScopeMaskIntersectionError=ScopeMaskIntersectionError, verify_scope_reading=verify_scope_reading,
            verify_signal_review_evidence=verify_signal_review_evidence,
            review_scope_reading_scene=review_scope_reading_scene,
            ai_active_mailbox=mailbox, ai_worker_token=7, ai_worker_busy=True, ai_worker_after=None,
            ai_worker_scope=scope, ai_review_epoch=epoch, ai_send_gate=OneShotSendGate(),
            session=SimpleNamespace(generation=1, accepts_result=lambda n: n == 1),
            frame=frame, target=None, source_label=source, source_rect=rect, source_size=(1920, 1080),
            visual_scope_display_geometry=display_geometry, primary_display_dpi_window=[77],
            vision_masks=masks, ai_config=config, api=object(), visual_scope_generation=2,
            visual_frame_id=1, visual_frame_captured_at_ms=10, active_page="monitor",
            historical_review_busy=False,
            ai_inspection=None, ai_observation=None, ai_visual_verification=None, ai_signal_binding=None,
            ai_result_request_token=None, ai_reviewed=False, ai_review_busy=False, ai_review_token=None,
            ai_location_context=None, root=SimpleNamespace(after_cancel=Mock()),
            render_ai_result=Mock(), ai_location_fingerprint=Mock(return_value=()),
            refresh_ai_location_choices=Mock(), update_ai_buttons=Mock(), status=Mock(), ai_text=Mock(),
            model=original_model, model_source="original", model_source_category="unknown", review_examples=(),
            ai_reviews=ReviewLedger(), teach_round_revision=0, temporal_policy=None,
            temporal_runtime_policy=None, imitation_strategy=original_strategy,
            teach_controller=None, imitate_controller=None, current_configured_secrets=lambda: (),
            simpledialog=SimpleNamespace(askstring=prompt), prepare_ai_review_candidate=candidate,
            authorized_source_is_current=lambda *_: True,
            _current_visual_source_is_current=lambda *_args: True,
            _request_visual_source_is_current=lambda *_args: True,
            PlayStyle=PlayStyle, ReviewLedger=ReviewLedger, add_accepted_action_label=add_label,
            can_append_reviewed_ai_example=Mock(return_value=False), append_reviewed_ai_example=Mock(),
            append_log_event=Mock(), numeric_reading_ticket=[None],
            scene_history_ticket=[None], discard_scene_history_request=Mock(),
            discard_numeric_reading_request=Mock(),
        )
        module = ast.fix_missing_locations(ast.Module(
            body=[standalone(name) for name in ("finish_ai_request", "expire_ai_review",
                                                 "current_signal_evidence", "poll_ai", "review_ai")],
            type_ignores=[],
        ))
        exec(compile(module, str(path), "exec"), env)
        with patch.object(scope_module, "authorized_source_is_current", return_value=True):
            env["poll_ai"](mailbox, 1, ticket)
            evidence = env["current_signal_evidence"]()
            self.assertTrue(evidence.sufficient)
            env["visual_frame_id"] = 2
            env["review_ai"](True)
            prompt.assert_not_called()
            candidate.assert_not_called()
            env["visual_frame_id"] = 1
            env["review_ai"](True)
            prompt.assert_called_once()
            candidate.assert_called_once()
            self.assertTrue(env["ai_reviewed"])
            records = env["ai_reviews"].records
            self.assertEqual(len(records), 1)
            self.assertTrue(records[0].accepted)
            self.assertFalse(records[0].training_label_added)
            message = env["status"].set.call_args.args[0]
            self.assertIn("cannot be used again", message)
            self.assertIn("saves a copy", message)
            self.assertNotIn("remove a row", message)
            env["review_ai"](True)
            candidate.assert_called_once()
            prompt.assert_called_once()
            add_label.assert_not_called()
            env["append_reviewed_ai_example"].assert_not_called()
            self.assertEqual(env["ai_reviews"].records, records)
            self.assertIs(env["model"], original_model)
            self.assertEqual(original_model.recorded_samples(), original_rows)
            self.assertEqual(env["review_examples"], ())
            self.assertEqual(env["model_source"], "original")
            original_strategy.set.assert_not_called()

        # A visible scope read must be approved separately from sending its one AI request.
        # OpenAI-Codex_SourceCode05
        from shadowplayer_worker.perception.scope_reading import (
            NumericReadingSession, StaleNumericReading, format_numeric_reading_history,
        )
        history = NumericReadingSession()
        clock = [1.0]
        confirmation = Mock()
        env.update(
            NumericReadingSession=NumericReadingSession, StaleNumericReading=StaleNumericReading,
            format_numeric_reading_history=format_numeric_reading_history,
            numeric_reading_session=history, numeric_reading_revision=[0],
            numeric_reading_ticket=[None], numeric_reading_expiry=[None],
            numeric_confirmation_pending=[None], numeric_confirmation_expiry=[None],
            numeric_confirmation_busy=[False], numeric_confirmation_button=Mock(),
            numeric_history_text=SimpleNamespace(set=Mock()), root=SimpleNamespace(
                after=Mock(side_effect=lambda *_args: object()), after_cancel=Mock()),
            numeric_reading_opt_in=SimpleNamespace(get=lambda: True),
            current_reading_scope_key=lambda: ("same authorized scope",),
            reading_baseline_revision=0, reading_baseline=None, reading_baseline_scope=None,
            reading_baseline_frame_id=None, reading_baseline_captured_at_ms=None,
            local_change_reference=object(), visual_scope_revision=1,
            canvas=SimpleNamespace(winfo_viewable=lambda: 1), mask_mode=False,
            preview_running=False, visual_scope_mode="one_shot_region", monotonic=lambda: clock[0],
            messagebox=SimpleNamespace(askokcancel=confirmation), language=SimpleNamespace(text=lambda value: value),
        )
        helpers = ast.fix_missing_locations(ast.Module(
            body=[standalone(name) for name in (
                "ai_location_fingerprint", "refresh_numeric_confirmation_button",
                "clear_numeric_confirmation", "clear_numeric_reading", "discard_numeric_reading_request",
                "clear_reading_baseline", "schedule_numeric_reading_expiry",
                "numeric_confirmation_is_current", "stage_numeric_confirmation", "confirm_numeric_reading",
            )],
            type_ignores=[],
        ))
        exec(compile(helpers, str(path), "exec"), env)

        def publish_reading(token, frame_id, value):
            previous_frame = history._frame
            env["clear_reading_baseline"](preserve_numeric=True)
            reading = InspectionResult(
                (TextObservation("Score", "en", .9, (.1, .1, .2, .2), value),),
                (), None, "scope_reading",
            )
            current_scope = list(scope)
            current_scope[10] = "scope_reading"
            current_scope[14:17] = [frame_id, frame_id * 10, env["reading_baseline_revision"]]
            current_scope[19:21] = [False, None]
            current_scope[21] = None
            box = scope_module.AIRequestMailbox(token)
            self.assertTrue(box.claim_worker())
            self.assertTrue(box.publish((token, reading, None, None)))
            env.update(ai_active_mailbox=box, ai_worker_token=token, ai_worker_busy=True,
                       ai_worker_scope=tuple(current_scope), visual_frame_id=frame_id,
                       visual_frame_captured_at_ms=frame_id * 10)
            env["numeric_reading_ticket"][0] = (token, 0, 2, "monitor")
            env["poll_ai"](box, 1, env["ai_review_epoch"].begin())
            self.assertIsNone(env["numeric_reading_ticket"][0])
            self.assertIsNotNone(env["numeric_confirmation_pending"][0])
            self.assertEqual(history._frame, previous_frame)
            return reading

        def decide(approved):
            confirmation.return_value = approved
            env["confirm_numeric_reading"]()
            self.assertEqual(confirmation.call_args.kwargs["default"], "cancel")
            self.assertIsNone(env["numeric_confirmation_pending"][0])

        with patch.object(scope_module, "authorized_source_is_current", return_value=True):
            reading = publish_reading(8, 2, 90)
            old_timeout = env["root"].after.call_args.args[1]
            decide(False)
            self.assertIsNone(history._frame)
            self.assertIs(env["ai_inspection"], reading)
            self.assertIsNotNone(env["ai_location_context"])

            publish_reading(9, 3, 13)
            pending = env["numeric_confirmation_pending"][0]
            old_timeout()
            self.assertIs(env["numeric_confirmation_pending"][0], pending)
            decide(True)
            self.assertNotIn("-77", env["numeric_history_text"].set.call_args.args[0])
            self.assertEqual(history._frame, 3)

            publish_reading(10, 4, 12)
            decide(True)
            publish_reading(11, 5, 90)
            decide(False)
            self.assertEqual(history._frame, 4)
            publish_reading(12, 6, 13)
            decide(True)
            shown = env["numeric_history_text"].set.call_args.args[0]
            self.assertIn("12 → 13", shown)
            self.assertIn("difference +1", shown)
            self.assertIsNone(env["ai_signal_binding"])

            publish_reading(13, 7, 99)
            calls = confirmation.call_count
            clock[0] += 31
            env["confirm_numeric_reading"]()
            self.assertEqual(confirmation.call_count, calls)
            self.assertEqual(history._frame, 6)
            self.assertIsNone(env["numeric_confirmation_pending"][0])

            publish_reading(14, 8, 100)
            def replace_scope(*_args, **_kwargs):
                env["visual_scope_revision"] += 1
                return True
            confirmation.side_effect = replace_scope
            env["confirm_numeric_reading"]()
            self.assertEqual(history._frame, 6)
            self.assertIsNone(env["numeric_confirmation_pending"][0])
            env["clear_reading_baseline"]()
            self.assertIsNone(history._frame)

    def test_numeric_opt_in_and_consumed_vision_consent_are_separate(self):
        # OpenAI-Codex
        from shadowplayer_worker.providers.ai_request_preview import ReviewEpoch
        from shadowplayer_worker.perception.scope_reading import NumericReadingSession
        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        main = next(n for n in ast.parse(path.read_text(encoding="utf-8")).body
                    if isinstance(n, ast.FunctionDef) and n.name == "main")
        names = ("clear_numeric_reading", "numeric_opt_in_changed", "schedule_numeric_reading_expiry",
                 "vision_review_changed", "consume_vision_review")
        functions = [n for n in main.body if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual(len(functions), len(names))

        class Variable:
            def __init__(self):
                self.callback = lambda: None
                self.value = True

            def set(self, value):
                self.value = value
                self.callback()

        consent = Variable()
        epoch = ReviewEpoch()
        history = NumericReadingSession()
        history._frame = 10
        env = dict(vision_scope_reviewed=consent, vision_review_consuming=[False],
                   ai_review_epoch=epoch, numeric_reading_session=history,
                   numeric_reading_revision=[0], numeric_reading_ticket=[(7, 0, 1, "monitor")],
                   numeric_reading_expiry=[None], root=SimpleNamespace(after=Mock(side_effect=["a", "b"]),
                   after_cancel=Mock()), numeric_history_text=SimpleNamespace(set=Mock()),
                   clear_numeric_confirmation=Mock())
        exec(compile(ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[])),
                     str(path), "exec"), env)
        consent.callback = env["vision_review_changed"]
        ticket = epoch.begin()
        env["consume_vision_review"]()
        self.assertFalse(consent.value)
        self.assertTrue(epoch.current(ticket))
        consent.set(True)
        self.assertFalse(epoch.current(ticket))
        env["schedule_numeric_reading_expiry"](7)
        old_expiry = env["root"].after.call_args.args[1]
        env["schedule_numeric_reading_expiry"](8)
        new_expiry = env["root"].after.call_args.args[1]
        old_expiry()
        self.assertEqual(history._frame, 10)
        new_expiry()
        self.assertIsNone(history._frame)
        ticket = epoch.begin()
        env["numeric_opt_in_changed"]()
        self.assertFalse(epoch.current(ticket))
        self.assertIsNone(history._frame)
        self.assertIsNone(env["numeric_reading_ticket"][0])

    def test_config_edit_discards_reading_frame_and_rejects_late_updates(self):
        # Exercise the actual cleanup callbacks with synthetic frame substitutes.
        # OpenAI-Codex
        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        configure = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "configure_ai")
        functions = []
        for parent, name in ((main, "clear_numeric_reading"), (main, "clear_reading_baseline"),
                             (configure, "invalidate_config_edit")):
            node = next(n for n in parent.body if isinstance(n, ast.FunctionDef) and n.name == name)
            node.body = [ast.copy_location(ast.Global(names=n.names), n)
                         if isinstance(n, ast.Nonlocal) else n for n in node.body]
            functions.append(node)

        class Frame:
            def __init__(self, pixels):
                self.pixels = pixels
                self.closed = False

            def close(self):
                self.closed = True
                self.pixels = None

        first = Frame((10, 20, 30))
        scope = ("authorized region",)
        env = dict(
            reading_baseline=first, reading_baseline_scope=scope,
            reading_baseline_frame_id=1, reading_baseline_captured_at_ms=10,
            reading_baseline_revision=4, numeric_reading_revision=[0],
            numeric_reading_expiry=[None], numeric_reading_ticket=[None],
            numeric_reading_session=Mock(), numeric_history_text=SimpleNamespace(set=Mock()),
            clear_numeric_confirmation=Mock(),
            ai_config=object(), ai_config_label=SimpleNamespace(set=Mock()),
            invalidate_analysis=Mock(), status=SimpleNamespace(set=Mock()),
            applying_local_model=[False], invalidate_local_lookup=Mock(),
        )
        exec(compile(ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[])),
                     str(path), "exec"), env)
        self.assertIs(_ai_reading_baseline_for_request(first, scope, scope, 1, 2, 10, 20), first)
        env["invalidate_config_edit"]("Configuration changed.")
        self.assertTrue(first.closed)
        self.assertIsNone(env["reading_baseline"])
        self.assertIsNone(env["reading_baseline_scope"])
        self.assertIsNone(env["reading_baseline_frame_id"])
        self.assertIsNone(env["reading_baseline_captured_at_ms"])
        self.assertIsNone(_ai_reading_baseline_for_request(
            env["reading_baseline"], env["reading_baseline_scope"], scope, 1, 2, 10, 20,
        ))
        self.assertFalse(_ai_reading_baseline_update_is_current(
            scope, scope, 1, 1, 10, 10, 4, env["reading_baseline_revision"],
            request_had_manual_reference=False, manual_reference_present=False,
        ))
        env["invalidate_analysis"].assert_called_once()
        fresh = Frame((40, 50, 60))
        self.assertIs(_ai_reading_baseline_for_request(fresh, scope, scope, 2, 3, 20, 30), fresh)

    def test_provider_focus_reuse_and_cancel_respect_current_window_and_page(self):
        # OpenAI-Codex_SourceCode03
        root, dialog, provider, opener = Mock(), Mock(), Mock(), Mock()
        active = [True]
        page = ["monitor"]
        dialog.winfo_viewable.return_value = True
        opener.winfo_viewable.return_value = True
        opener.winfo_toplevel.return_value = root
        provider.winfo_toplevel.return_value = dialog
        opener.master = root
        opener.winfo_rootx.return_value = opener.winfo_rooty.return_value = 20
        opener.winfo_width.return_value = opener.winfo_height.return_value = 30
        root.winfo_rootx.return_value = root.winfo_rooty.return_value = 0
        root.winfo_width.return_value = root.winfo_height.return_value = 100
        root.focus_get.return_value = opener
        callbacks = []
        root.after_idle.side_effect = callbacks.append

        def close():
            active[0] = False
            root.focus_get.return_value = root

        focus_provider, cancel = scope_module._bind_ai_provider_focus(
            root, dialog, provider, current=lambda: active[0], closed=lambda: not active[0],
            page=lambda: page[0], close=close, tcl_error=RuntimeError,
        )
        focus_provider(opener)
        callbacks.pop(0)()
        provider.focus_set.assert_called_once()
        root.focus_get.return_value = provider
        focus_provider(opener)
        callbacks.pop(0)()
        self.assertEqual(provider.focus_set.call_count, 2)
        focus_provider(opener)
        foreign = Mock()
        root.focus_get.return_value = foreign
        callbacks.pop(0)()
        self.assertEqual(provider.focus_set.call_count, 2)
        self.assertEqual(dialog.lift.call_count, 2)

        for destination, root_width, closed_again in (
            ("monitor", 100, True), ("ai_assist", 100, True),
            ("monitor", 40, True), ("monitor", 100, False),
        ):
            with self.subTest(page=destination, width=root_width, closed=closed_again):
                active[0] = True
                page[0] = "monitor"
                root.winfo_width.return_value = root_width
                root.focus_get.return_value = provider
                opener.reset_mock()
                self.assertEqual(cancel(), "break")
                self.assertFalse(active[0])
                page[0] = destination
                active[0] = not closed_again
                callbacks.pop(0)()
                if destination == "monitor" and root_width == 100 and closed_again:
                    opener.focus_set.assert_called_once()
                else:
                    opener.focus_set.assert_not_called()

    def test_provider_cancel_and_escape_close_even_when_focus_cannot_be_resolved(self):
        # OpenAI-Codex_SourceCode02
        class SyntheticTclError(Exception):
            pass

        for focus_error in (KeyError, SyntheticTclError):
            for via_escape in (False, True):
                for fail_on_cancel in (False, True):
                    with self.subTest(error=focus_error, escape=via_escape, on_cancel=fail_on_cancel):
                        root, dialog, provider, opener = Mock(), Mock(), Mock(), Mock()
                        opener.winfo_toplevel.return_value = root
                        provider.winfo_toplevel.return_value = dialog
                        root.focus_get.return_value = opener
                        close = Mock()
                        focus_provider, cancel = scope_module._bind_ai_provider_focus(
                            root, dialog, provider, current=lambda: not close.called,
                            closed=lambda: close.called, page=lambda: "monitor",
                            close=close, tcl_error=SyntheticTclError,
                        )
                        focus_provider(opener)
                        queued_focus = root.after_idle.call_args.args[0]
                        root.after_idle.reset_mock()
                        root.focus_get.return_value = provider
                        if fail_on_cancel:
                            root.focus_get.side_effect = focus_error("synthetic focus query")

                        args = (SimpleNamespace(widget=provider),) if via_escape else ()
                        self.assertEqual(cancel(*args), "break")
                        close.assert_called_once_with()
                        if fail_on_cancel:
                            root.after_idle.assert_not_called()
                        else:
                            root.after_idle.assert_called_once()
                            root.focus_get.side_effect = focus_error("synthetic late focus query")
                            root.after_idle.call_args.args[0]()

                        queued_focus()
                        opener.focus_set.assert_not_called()
                        provider.focus_set.assert_not_called()
                        dialog.lift.assert_not_called()

    def test_ai_key_manager_model_choices_are_session_scoped_and_explicit(self):
        from shadowplayer_worker.providers.ai_assist import (
            OPENROUTER_FREE_LABEL, PROVIDER_LABELS, ProviderConfig, ProviderError,
            default_model_selection, model_selection_display, model_selection_value,
            provider_defaults, provider_supports_vision,
        )

        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        configure = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "configure_ai")
        widgets = []

        class FakeVar:
            def __init__(self, value=""):
                self.value, self.callbacks, self.tracing = value, [], False

            def get(self):
                return self.value

            def set(self, value):
                self.value = value
                if self.tracing:
                    return
                self.tracing = True
                try:
                    for callback in self.callbacks:
                        callback()
                finally:
                    self.tracing = False

            def trace_add(self, _mode, callback):
                self.callbacks.append(callback)
                return str(len(self.callbacks))

            def trace_remove(self, _mode, _trace):
                pass

        class Widget:
            def __init__(self, *_args, **kwargs):
                self.options = kwargs
                self.exists = True
                self.protocols = {}
                widgets.append(self)

            def winfo_children(self):
                return ()

            def grid(self, **_kwargs):
                pass

            def pack(self, **_kwargs):
                pass

            def columnconfigure(self, *_args, **_kwargs):
                pass

            def configure(self, **kwargs):
                self.options.update(kwargs)

            def title(self, _text):
                pass

            def transient(self, _root):
                pass

            def bind(self, *_args, **_kwargs):
                pass

            def protocol(self, name, callback):
                self.protocols[name] = callback

            def winfo_exists(self):
                return self.exists

            def lift(self):
                pass

            def focus_set(self):
                pass

            def destroy(self):
                self.exists = False

        def widget_with(**options):
            return next(w for w in reversed(widgets)
                        if all(w.options.get(k) == v for k, v in options.items()))

        fake_ttk = SimpleNamespace(Frame=Widget, Label=Widget, Combobox=Widget, Entry=Widget, Button=Widget)
        env = dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            tk=SimpleNamespace(Toplevel=Widget, StringVar=FakeVar, TclError=RuntimeError), ttk=fake_ttk,
            root=object(), PROVIDER_LABELS=PROVIDER_LABELS, OPENROUTER_FREE_LABEL=OPENROUTER_FREE_LABEL,
            ProviderConfig=ProviderConfig, ProviderError=ProviderError, provider_defaults=provider_defaults,
            default_model_selection=default_model_selection,
            model_selection_value=model_selection_value, model_selection_display=model_selection_display,
            provider_supports_vision=provider_supports_vision,
            invalidate_analysis=Mock(), clear_reading_baseline=Mock(), update_ai_buttons=Mock(),
            update_historical_controls=Mock(),
            ai_config_label=FakeVar(), status=FakeVar(), ai_model_selection_needed=[False],
            messagebox=SimpleNamespace(showerror=Mock()),
            VerifiedLocalModel=VerifiedLocalModel,
            applying_local_model=[False],
            linux_api=None,
            _create_ai_provider_viewport=lambda *_args: (object(), Widget()),
            _bind_ai_provider_focus=lambda *_args, close, **_kwargs: (Mock(), close),
        )
        factory = ast.parse(
            "def factory():\n"
            "    ai_config = None\n"
            "    ai_local_model_proof = None\n"
            "    ai_model_selections = {}\n"
            "    ai_model_history = {}\n"
            "    ai_provider_selection = ['ollama_local']\n"
            "    ai_config_dialog = [None]\n"
            "    pass\n"
            "    return configure_ai, lambda: ai_config, ai_model_selections, ai_model_history, ai_config_dialog, lambda: ai_local_model_proof\n"
        )
        factory.body[0].body[6] = configure
        exec(compile(ast.fix_missing_locations(factory), str(path), "exec"), env)
        open_dialog, config, selections, history, dialog_ref, local_proof = env["factory"]()
        model_needed_at_label_update = []
        env["ai_config_label"].trace_add(
            "write", lambda *_args: model_needed_at_label_update.append(env["ai_model_selection_needed"][0]),
        )
        open_dialog()
        first_dialog = dialog_ref[0]
        open_dialog()
        self.assertIs(dialog_ref[0], first_dialog)
        provider = widget_with(values=tuple(PROVIDER_LABELS.values())).options["textvariable"]
        model = widget_with(width=38, state=None).options["textvariable"]
        key = widget_with(show="•").options["textvariable"]
        self.assertEqual(provider.get(), PROVIDER_LABELS["ollama_local"])
        self.assertEqual(model.get(), "")
        next(w for w in reversed(widgets) if w.options.get("text") == "Keep in memory").options["command"]()
        env["messagebox"].showerror.assert_called_once()
        key.set("synthetic-local-key")
        provider.set(PROVIDER_LABELS["openrouter"])
        self.assertEqual(key.get(), "")
        self.assertEqual(model.get(), "Any Free model")
        self.assertIsNone(config())
        model.set("vendor/manual")
        key.set("synthetic-router-key")
        provider.set(PROVIDER_LABELS["deepseek"])
        self.assertEqual((model.get(), key.get()), ("", ""))
        model.set("deepseek-flash")
        provider.set(PROVIDER_LABELS["openrouter"])
        self.assertEqual((model.get(), key.get()), ("vendor/manual", ""))
        # The clear button must clear the draft and never restore the free router.
        next(w for w in reversed(widgets) if w.options.get("text") == "Clear model").options["command"]()
        provider.set(PROVIDER_LABELS["anthropic"])
        self.assertEqual(model.get(), "")
        provider.set(PROVIDER_LABELS["openrouter"])
        self.assertEqual(model.get(), "")
        next(w for w in reversed(widgets) if w.options.get("text") == "Keep in memory").options["command"]()
        self.assertIsNone(config())
        self.assertEqual(selections["openrouter"], "")
        self.assertNotIn("openrouter", history)
        open_dialog()
        provider = widget_with(values=tuple(PROVIDER_LABELS.values())).options["textvariable"]
        model = widget_with(width=38, state=None).options["textvariable"]
        key = widget_with(show="•").options["textvariable"]
        self.assertEqual((provider.get(), model.get()), (PROVIDER_LABELS["openrouter"], ""))
        model.set("Any Free model")
        key.set("synthetic-router-key")
        next(w for w in reversed(widgets) if w.options.get("text") == "Keep in memory").options["command"]()
        self.assertEqual((config().provider, config().model), ("openrouter", "openrouter/free"))
        self.assertNotIn("deepseek", selections)
        self.assertEqual(history["openrouter"], ("openrouter/free",))
        self.assertIsNone(dialog_ref[0])
        open_dialog()
        provider = widget_with(values=tuple(PROVIDER_LABELS.values())).options["textvariable"]
        model = widget_with(width=38, state=None).options["textvariable"]
        key = widget_with(show="•").options["textvariable"]
        provider.set(PROVIDER_LABELS["ollama_cloud"])
        self.assertEqual((model.get(), key.get()), ("", ""))
        self.assertIsNone(config())
        self.assertEqual(widget_with(width=38, state=None).options["values"], ())
        model.set("unconfirmed/partial")
        cancel = dialog_ref[0].protocols["WM_DELETE_WINDOW"]
        old_save = next(w for w in reversed(widgets) if w.options.get("text") == "Keep in memory").options["command"]
        cancel()
        old_save()
        self.assertNotIn("ollama_cloud", history)
        open_dialog()
        provider = widget_with(values=tuple(PROVIDER_LABELS.values())).options["textvariable"]
        model = widget_with(width=38, state=None).options["textvariable"]
        self.assertEqual((provider.get(), model.get()), (PROVIDER_LABELS["openrouter"], "Any Free model"))
        provider.set(PROVIDER_LABELS["ollama_cloud"])
        self.assertEqual(model.get(), "")
        self.assertIs(model_needed_at_label_update[-1], True)
        provider.set(PROVIDER_LABELS["openrouter"])
        self.assertEqual(model.get(), "Any Free model")
        self.assertIs(model_needed_at_label_update[-1], False)
        model.set("")
        provider.set(PROVIDER_LABELS["ollama_cloud"])
        provider.set(PROVIDER_LABELS["openrouter"])
        self.assertEqual(model.get(), "")
        self.assertEqual(widget_with(width=38, state=None).options["values"], ("Any Free model",))
        for name in ("deepseek", "anthropic", "openai", "moonshot", "ollama_cloud", "ollama_local"):
            provider.set(PROVIDER_LABELS[name])
            self.assertEqual(model.get(), "")
            self.assertEqual(key.get(), "")
            self.assertEqual(widget_with(width=38, state=None).options["values"], ())
        provider.set(PROVIDER_LABELS["openrouter"])
        for index in range(9):
            model.set(f"vendor/model-{index}")
            key.set("synthetic-router-key")
            next(w for w in reversed(widgets) if w.options.get("text") == "Keep in memory").options["command"]()
            if index != 8:
                open_dialog()
                model = widget_with(width=38, state=None).options["textvariable"]
                key = widget_with(show="•").options["textvariable"]
        self.assertEqual(len(history["openrouter"]), 8)
        self.assertNotIn("vendor/model-0", history["openrouter"])
        open_dialog()
        choices = widget_with(width=38, state=None).options["values"]
        self.assertEqual(choices[0], "Any Free model")
        self.assertEqual(len(choices), 9)
        self.assertNotIn("vendor/model-0", choices)
        self.assertEqual(widget_with(width=38, state=None).options["textvariable"].get(), "vendor/model-8")

    def test_ollama_local_config_callbacks_list_verify_reopen_and_discard_stale_result(self):
        from shadowplayer_worker.providers.ai_assist import (
            OPENROUTER_FREE_LABEL, PROVIDER_LABELS, ProviderConfig, ProviderError,
            default_model_selection, model_selection_display, model_selection_value,
            provider_defaults, provider_supports_vision,
        )
        from shadowplayer_worker.providers.ollama_local import OllamaLocalError

        path = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/app/scope_preview.py"
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        configure = next(node for node in main.body
                         if isinstance(node, ast.FunctionDef) and node.name == "configure_ai")
        widgets = []
        # OpenAI-Codex_SourceCode05: expose a read-only snapshot in this synthetic dialog only.
        lookup_probes = {}
        lookup_probe = ast.parse(
            "register_lookup_probe(dialog, lambda: {"
            "'busy': local_lookup_busy[0], 'after': local_lookup_after[0], "
            "'queue': local_lookup_queue[0], 'cancel': local_lookup_cancel[0], "
            "'thread': local_lookup_thread[0]})"
        ).body[0]
        lookup_definition = next(
            index for index, node in enumerate(configure.body)
            if isinstance(node, ast.FunctionDef) and node.name == "start_local_lookup"
        )
        configure.body.insert(lookup_definition + 1, lookup_probe)


        class FakeVar:
            def __init__(self, value=""):
                self.value, self.callbacks = value, []
                self.tracing = False

            def get(self):
                return self.value

            def set(self, value):
                self.value = value
                if self.tracing:
                    return
                self.tracing = True
                try:
                    for callback in tuple(self.callbacks):
                        callback()
                finally:
                    self.tracing = False

            def trace_add(self, _mode, callback):
                self.callbacks.append(callback)
                return str(len(self.callbacks))

            def trace_remove(self, _mode, _token):
                pass

        class Widget:
            def __init__(self, *_args, **kwargs):
                self.options = dict(kwargs)
                self.exists = True
                self.protocols = {}
                widgets.append(self)

            def winfo_children(self):
                return ()

            def grid(self, **_kwargs):
                pass

            def pack(self, **_kwargs):
                pass

            def columnconfigure(self, *_args, **_kwargs):
                pass

            def configure(self, **kwargs):
                self.options.update(kwargs)

            def invoke(self):
                if self.options.get("state") != "disabled":
                    return self.options["command"]()
                return None

            def title(self, _value):
                pass

            def transient(self, _value):
                pass

            def bind(self, *_args, **_kwargs):
                pass

            def protocol(self, name, callback):
                self.protocols[name] = callback

            def winfo_exists(self):
                return self.exists

            def lift(self):
                pass

            def focus_set(self):
                pass

            def destroy(self):
                self.exists = False

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}
                self.next_id = 0
                self.now = 100.0
                self.last_delay = None

            def after(self, delay, callback):
                self.last_delay = delay
                self.next_id += 1
                self.callbacks[self.next_id] = callback
                return self.next_id

            def after_cancel(self, token):
                self.callbacks.pop(token, None)

            def run_next(self):
                token = next(iter(self.callbacks))
                self.callbacks.pop(token)()

        class ImmediateThread:
            def __init__(self, *, target, **_kwargs):
                self.target, self.started = target, False

            def start(self):
                self.started = True
                self.target()

            def is_alive(self):
                return False

        identity = LocalModelIdentity("llava:7b", "a" * 64, 2048)
        verified = VerifiedLocalModel(identity, ("completion", "vision"), "text",
                                      "http://127.0.0.1:11434/api/chat")
        typed_identity = LocalModelIdentity("manual/local:7b", "b" * 64, 3072)
        typed_verified = VerifiedLocalModel(typed_identity, ("completion",), "text",
                                            "http://127.0.0.1:11434/api/chat")
        events = []

        class FakeMetadataClient:
            def list_models(self, endpoint, *, is_current=None):
                events.append(("list", endpoint))
                if is_current is not None:
                    assert is_current() is True
                return LocalModelList((identity,), 0)

            def verify_model(self, endpoint, model, modality, *, expected_identity=None,
                             is_current=None):
                events.append(("verify", endpoint, model, modality, expected_identity))
                if is_current is not None:
                    assert is_current() is True
                if model == typed_identity.name and expected_identity is None:
                    return typed_verified
                if model not in (identity.name, "llava"):
                    raise ValueError("synthetic unknown model")
                return verified

        fake_root = FakeRoot()
        fake_client = FakeMetadataClient()
        env = dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            tk=SimpleNamespace(Toplevel=Widget, StringVar=FakeVar, TclError=RuntimeError),
            ttk=SimpleNamespace(Frame=Widget, Label=Widget, Combobox=Widget,
                                Entry=Widget, Button=Widget),
            root=fake_root, PROVIDER_LABELS=PROVIDER_LABELS,
            OPENROUTER_FREE_LABEL=OPENROUTER_FREE_LABEL,
            ProviderConfig=ProviderConfig, ProviderError=ProviderError,
            provider_defaults=provider_defaults, default_model_selection=default_model_selection,
            model_selection_display=model_selection_display, model_selection_value=model_selection_value,
            provider_supports_vision=provider_supports_vision,
            ai_config_label=FakeVar(), status=FakeVar(), ai_model_selection_needed=[False],
            invalidate_analysis=Mock(), clear_reading_baseline=Mock(), update_ai_buttons=Mock(),
            update_historical_controls=Mock(),
            messagebox=SimpleNamespace(showerror=Mock()),
            OllamaLocalClient=Mock(return_value=fake_client),
            OllamaLocalError=OllamaLocalError, VerifiedLocalModel=VerifiedLocalModel,
            register_lookup_probe=lookup_probes.__setitem__,
            monotonic=lambda: fake_root.now,
            language=SimpleNamespace(text=lambda english: english),
            _ollama_local_list_status=scope_module._ollama_local_list_status,
            ollama_local_discovery_slots=BoundedSemaphore(1),
            _contains_configured_secret=scope_module._contains_configured_secret,
            current_configured_secrets=lambda: (),
            Empty=Empty, Queue=Queue, Thread=ImmediateThread, Event=Event, Lock=Lock,
            BoundedSemaphore=BoundedSemaphore,
            linux_api=None,
            _create_ai_provider_viewport=lambda *_args: (object(), Widget()),
            _bind_ai_provider_focus=lambda *_args, close, **_kwargs: (Mock(), close),
        )
        factory = ast.parse(
            "def factory():\n"
            "    ai_config = None\n"
            "    ai_local_model_proof = None\n"
            "    ai_model_selections = {}\n"
            "    ai_model_history = {}\n"
            "    ai_provider_selection = ['ollama_local']\n"
            "    ai_config_dialog = [None]\n"
            "    pass\n"
            "    return configure_ai, lambda: ai_config, lambda: ai_local_model_proof, ai_config_dialog, ai_model_history\n"
        )
        factory.body[0].body[6] = configure
        exec(compile(ast.fix_missing_locations(factory), str(path), "exec"), env)
        open_dialog, get_config, get_proof, dialog_ref, history = env["factory"]()

        open_dialog()
        model_box = next(widget for widget in widgets
                         if widget.options.get("width") == 38
                         and widget.options.get("state") is None)
        model_box.options["textvariable"].set(identity.name)
        keep = next(widget for widget in reversed(widgets)
                    if widget.options.get("text") == "Keep in memory")
        keep.invoke()
        self.assertIsNone(get_config())
        self.assertEqual(events, [])

        list_button = next(widget for widget in reversed(widgets)
                           if widget.options.get("text") == "List installed local models")
        self.assertEqual(list_button.options["state"], "normal")
        lookup_state = lookup_probes[dialog_ref[0]]

        def assert_lookup_reset():
            state = lookup_state()
            self.assertIs(state["busy"], False)
            for name in ("after", "queue", "cancel", "thread"):
                self.assertIsNone(state[name], name)
            self.assertEqual(fake_root.callbacks, {})
            self.assertIsNone(get_config())
            self.assertIsNone(get_proof())

        def assert_lease_available():
            slots = env["ollama_local_discovery_slots"]
            self.assertTrue(slots.acquire(blocking=False))
            self.assertFalse(slots.acquire(blocking=False))
            slots.release()

        def local_status():
            return next(widget.options["textvariable"] for widget in reversed(widgets)
                        if widget.options.get("wraplength") == 390
                        and "textvariable" in widget.options)

        # OpenAI-Codex_SourceCode05: exercise the same UI command without a real worker or endpoint.
        env["Thread"] = Mock(side_effect=RuntimeError("synthetic constructor failure"))
        list_button.invoke()
        env["Thread"].assert_called_once()
        env["OllamaLocalClient"].assert_not_called()
        self.assertEqual(events, [])
        assert_lookup_reset()
        assert_lease_available()

        env["Thread"] = ImmediateThread
        with patch.object(fake_root, "after", side_effect=RuntimeError("synthetic scheduler failure")):
            list_button.invoke()
        env["OllamaLocalClient"].assert_not_called()
        self.assertEqual(events, [])
        assert_lookup_reset()
        assert_lease_available()

        stale_callbacks = []
        late_workers = []

        class DelayedFailThread(ImmediateThread):
            def start(self):
                stale_callbacks.extend(fake_root.callbacks.values())
                late_workers.append(self.target)
                raise RuntimeError("synthetic start failure before handoff")

        env["Thread"] = DelayedFailThread
        list_button.invoke()
        assert_lookup_reset()
        self.assertEqual(len(stale_callbacks), 1)
        self.assertEqual(len(late_workers), 1)
        late_workers[0]()
        env["OllamaLocalClient"].assert_not_called()
        assert_lease_available()

        class FinishedBeforeStartRaised(ImmediateThread):
            def start(self):
                self.target()
                raise RuntimeError("synthetic start failure after worker released the lease")

        env["Thread"] = FinishedBeforeStartRaised
        list_button.invoke()
        self.assertEqual([item[0] for item in events], ["list"])
        self.assertFalse(any(widget.options.get("values") == (identity.name,) for widget in widgets))
        assert_lookup_reset()
        assert_lease_available()
        events.clear()
        env["OllamaLocalClient"].reset_mock()

        deferred = []

        class DeferredThread(ImmediateThread):
            def start(self):
                self.started = True
                deferred.append(self.target)

            def is_alive(self):
                return self.started

        env["Thread"] = DeferredThread
        list_button.invoke()
        with patch.object(fake_root, "after", side_effect=RuntimeError("synthetic poll reschedule failure")):
            fake_root.run_next()
        assert_lookup_reset()
        self.assertFalse(env["ollama_local_discovery_slots"].acquire(blocking=False))
        self.assertEqual(len(deferred), 1)
        deferred[0]()
        env["OllamaLocalClient"].assert_not_called()
        assert_lease_available()

        # OpenAI-Codex_SourceCode03: drive the UI clock while the worker owns the slot.
        fake_root.now = 200.0
        list_button.invoke()
        slow = lookup_state()

        def return_after_deadline(_endpoint, *, is_current):
            self.assertTrue(is_current())
            fake_root.now = 207.995
            fake_root.run_next()
            self.assertTrue(lookup_state()["busy"])
            self.assertGreaterEqual(fake_root.last_delay, 1)
            self.assertLessEqual(fake_root.last_delay, 5)
            fake_root.now = 208.0
            fake_root.run_next()
            assert_lookup_reset()
            self.assertTrue(slow["cancel"].is_set())
            self.assertFalse(is_current())
            self.assertFalse(env["ollama_local_discovery_slots"].acquire(blocking=False))
            self.assertEqual(local_status().get(), "The local metadata check timed out. No chat request was sent.")
            return LocalModelList((identity,), 0)

        with patch.object(fake_client, "list_models", side_effect=return_after_deadline):
            deferred[-1]()
        self.assertTrue(slow["queue"].empty())
        self.assertIn("timed out", local_status().get())
        assert_lease_available()
        env["OllamaLocalClient"].reset_mock()

        env["Thread"] = ImmediateThread
        local_model_guidance = (
            " Check that a supported local model is installed for this Ollama endpoint, "
            "then choose List installed local models again."
        )
        for response, expected in (
            (LocalModelList((), 0), "No installed models were reported. No model was selected." + local_model_guidance),
            (LocalModelList((), 2), "No installed model could be verified as local. No model was selected. "
                                   "2 unverified entries were withheld." + local_model_guidance),
            (LocalModelList((identity,), 1), "Installed local models verified: 1. Select one and choose "
                                            "Use selected local model. No model was selected automatically. "
                                            "One unverified entry was withheld."),
        ):
            with self.subTest(verified=len(response.models), withheld=response.omitted_count):
                with patch.object(fake_client, "list_models", return_value=response):
                    list_button.invoke()
                    fake_root.run_next()
                self.assertEqual(local_status().get(), expected)
                self.assertIsNone(get_config())
                self.assertIsNone(get_proof())
        env["OllamaLocalClient"].reset_mock()

        list_button.invoke()
        retry = lookup_state()
        self.assertIs(retry["busy"], True)
        for name in ("after", "queue", "cancel", "thread"):
            self.assertIsNotNone(retry[name], name)
        retry_callback = fake_root.callbacks[retry["after"]]
        list_button.invoke()
        stale_callbacks[0]()
        self.assertIs(lookup_state()["busy"], True)
        for name in ("queue", "cancel", "thread"):
            self.assertIs(lookup_state()[name], retry[name], name)
        self.assertFalse(retry["cancel"].is_set())
        self.assertEqual(lookup_state()["after"], retry["after"])
        self.assertEqual(fake_root.callbacks, {retry["after"]: retry_callback})
        env["OllamaLocalClient"].assert_called_once_with()
        fake_root.now += 7.99
        fake_root.run_next()
        local_box = next(widget for widget in reversed(widgets)
                         if widget.options.get("values") == (identity.name,))
        self.assertEqual(local_box.options["state"], "readonly")
        self.assertEqual(local_box.options["textvariable"].get(), "")
        local_box.options["textvariable"].set(identity.name)
        use_button = next(widget for widget in reversed(widgets)
                          if widget.options.get("text") == "Use selected local model")
        self.assertEqual(use_button.options["state"], "normal")
        use_button.invoke()
        fake_root.run_next()
        self.assertEqual([item[0] for item in events], ["list", "verify"])
        self.assertEqual(events[1][2:], (identity.name, "text", identity))
        self.assertIsNone(get_config())
        keep = next(widget for widget in reversed(widgets)
                    if widget.options.get("text") == "Keep in memory")
        keep.invoke()
        self.assertEqual(get_config().model, identity.name)
        self.assertEqual(get_proof(), verified)
        self.assertEqual(history["ollama_local"], (identity.name,))

        open_dialog()
        self.assertIn("checked in this session", next(
            widget.options["textvariable"].get() for widget in reversed(widgets)
            if widget.options.get("textvariable") is not None
            and isinstance(widget.options["textvariable"], FakeVar)
            and "checked in this session" in widget.options["textvariable"].get()
        ))
        list_button = next(widget for widget in reversed(widgets)
                           if widget.options.get("text") == "List installed local models")
        list_button.invoke()
        changing_lookup = lookup_probes[dialog_ref[0]]()
        stale_poll = fake_root.callbacks[changing_lookup["after"]]
        provider_box = next(widget for widget in reversed(widgets)
                            if widget.options.get("values") == tuple(PROVIDER_LABELS.values()))
        provider_box.options["textvariable"].set(PROVIDER_LABELS["openrouter"])
        self.assertTrue(changing_lookup["cancel"].is_set())
        self.assertEqual(fake_root.callbacks, {})
        changed_status = local_status().get()
        stale_poll()
        self.assertEqual(local_status().get(), changed_status)
        self.assertIsNone(get_config())
        self.assertIsNone(get_proof())
        self.assertFalse(any(widget.options.get("values") == (identity.name,)
                             for widget in widgets))

        open_dialog()
        provider_box = next(widget for widget in reversed(widgets)
                            if widget.options.get("values") == tuple(PROVIDER_LABELS.values()))
        provider_box.options["textvariable"].set(PROVIDER_LABELS["ollama_local"])
        model_box = next(widget for widget in reversed(widgets)
                         if widget.options.get("width") == 38
                         and widget.options.get("state") is None)
        model_box.options["textvariable"].set(typed_identity.name)
        self.assertEqual(model_box.options["textvariable"].get(), typed_identity.name)
        verify_button = next(widget for widget in reversed(widgets)
                             if widget.options.get("text") == "Verify typed model")
        self.assertEqual(verify_button.options["state"], "normal")
        verify_button.invoke()
        queued_verification = lookup_probes[dialog_ref[0]]()
        self.assertFalse(queued_verification["queue"].empty())
        fake_root.now += 8.0
        fake_root.run_next()
        self.assertTrue(queued_verification["cancel"].is_set())
        self.assertIn("timed out", local_status().get())
        keep = next(widget for widget in reversed(widgets)
                    if widget.options.get("text") == "Keep in memory")
        keep.invoke()
        self.assertIsNone(get_config())
        self.assertIsNone(get_proof())

        verify_button.invoke()
        fake_root.run_next()
        self.assertEqual(events[-1][2], typed_identity.name)
        self.assertIsNone(events[-1][-1])
        keep = next(widget for widget in reversed(widgets)
                    if widget.options.get("text") == "Keep in memory")
        keep.invoke()
        self.assertEqual(get_config().model, typed_identity.name)
        self.assertEqual(get_proof(), typed_verified)

        env["Thread"] = DeferredThread
        for explicitly_close in (True, False):
            with self.subTest(explicitly_close=explicitly_close):
                open_dialog()
                old_dialog = dialog_ref[0]
                list_button = next(widget for widget in reversed(widgets)
                                   if widget.options.get("text") == "List installed local models")
                list_button.invoke()
                abandoned = lookup_probes[old_dialog]()
                old_poll = fake_root.callbacks[abandoned["after"]]
                late_worker = deferred[-1]
                if explicitly_close:
                    old_dialog.protocols["WM_DELETE_WINDOW"]()
                    self.assertEqual(fake_root.callbacks, {})
                else:
                    old_dialog.destroy()
                open_dialog()
                self.assertIsNot(dialog_ref[0], old_dialog)
                status_after_reopen = local_status().get()
                if explicitly_close:
                    old_poll()
                else:
                    fake_root.run_next()
                self.assertTrue(abandoned["cancel"].is_set())
                self.assertEqual(fake_root.callbacks, {})
                self.assertFalse(env["ollama_local_discovery_slots"].acquire(blocking=False))
                env["OllamaLocalClient"].reset_mock()
                late_worker()
                env["OllamaLocalClient"].assert_not_called()
                self.assertEqual(local_status().get(), status_after_reopen)
                self.assertIs(get_proof(), typed_verified)
                assert_lease_available()

    def test_ai_configuration_edits_revoke_prior_consent_and_bind_exact_preview(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        source = source_path.read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef)}
        configure = functions["configure_ai"]
        configure_functions = {node.name: node for node in ast.walk(configure)
                               if isinstance(node, ast.FunctionDef)}
        configure_text = ast.unparse(configure)
        for name in ("provider", "mode", "modality", "endpoint", "model_name", "api_key"):
            self.assertIn(f"{name}.trace_add('write'", configure_text)
        for name in ("provider_changed", "mode_changed", "modality_changed",
                     "endpoint_changed", "model_changed", "api_key_changed"):
            self.assertIn("invalidate_config_edit", ast.unparse(configure_functions[name]))
        self.assertNotIn("api_key.set", ast.unparse(configure_functions["api_key_changed"]))
        self.assertNotIn("clear_key=True", ast.unparse(configure_functions["api_key_changed"]))
        self.assertIn(
            "provider_supports_vision(provider_id, model_selection_value(provider_id, model_name.get()))",
            ast.unparse(configure_functions["update_fields"]),
        )
        self.assertIn("deepseek-flash", configure_text)

        inspect = functions["inspect_with_ai"]
        inspect_text = ast.unparse(inspect)
        calls = [node for node in ast.walk(inspect) if isinstance(node, ast.Call)]
        prepare_line = min(node.lineno for node in calls
                           if isinstance(node.func, ast.Attribute)
                           and node.func.attr == "prepare_request")
        confirm_line = min(node.lineno for node in calls
                           if isinstance(node.func, ast.Name)
                           and node.func.id == "review_ai_request")
        review_line = min(node.lineno for node in calls
                          if isinstance(node.func, ast.Name)
                          and node.func.id == "build_request_review")
        self.assertLess(prepare_line, review_line)
        self.assertLess(review_line, confirm_line)
        arm_line = min(node.lineno for node in calls
                       if isinstance(node.func, ast.Attribute)
                       and node.func.attr == "arm"
                       and isinstance(node.func.value, ast.Name)
                       and node.func.value.id == "ai_send_gate")
        self.assertLess(prepare_line, confirm_line)
        self.assertLess(confirm_line, arm_line)
        request_once = next(node for node in ast.walk(inspect)
                            if isinstance(node, ast.FunctionDef)
                            and node.name == "request_once")
        send = next(node for node in ast.walk(request_once)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "inspect")
        self.assertTrue(any(keyword.arg == "prepared_request"
                            and isinstance(keyword.value, ast.Name)
                            and keyword.value.id == "prepared_request"
                            for keyword in send.keywords))
        self.assertIn("is_current=review_is_current", inspect_text)
        self.assertIn("ai_review_epoch.current(review_ticket)", inspect_text)
        inspect_functions = {node.name: node for node in ast.walk(inspect)
                             if isinstance(node, ast.FunctionDef)}
        send_scope = inspect_functions["send_scope_is_current"]
        guard = send_scope.body[0].value
        self.assertIsInstance(guard.op, ast.And)
        self.assertEqual([ast.unparse(part) for part in guard.values], [
            "not mailbox.deadline_reached()", "request_scope_is_current()", "not mailbox.deadline_reached()",
        ])
        scope_check = ast.unparse(inspect_functions["request_scope_is_current"])
        for check in ("ai_review_epoch.current(review_ticket)", "ai_active_mailbox is mailbox",
                      "ai_worker_token == request_token", "request_visual_snapshot_is_current()"):
            self.assertIn(check, scope_check)

        authorize_scope = next(
            node for node in ast.walk(request_once)
            if isinstance(node, ast.FunctionDef) and node.name == "authorize_after_preflight"
        )
        send_arguments = {keyword.arg: ast.unparse(keyword.value) for keyword in send.keywords}
        self.assertEqual(send_arguments["preflight_is_current"], send_scope.name)
        self.assertEqual(send_arguments["authorize_send"], authorize_scope.name)
        authorization = next(node for node in authorize_scope.body if isinstance(node, ast.Try))
        scope_guard, transport_guard, commit = authorization.body[:3]
        self.assertEqual(ast.unparse(scope_guard.test),
                         "not send_scope_is_current() or not request_reading_reference_is_current()")
        self.assertEqual(ast.unparse(scope_guard.body[0]), "return False")
        self.assertEqual(ast.unparse(transport_guard.test),
                         "not authorize_ai_transport(ai_send_gate, request_token, api, request_target, "
                         "request_source, source_is_current=request_visual_source_is_current)")
        self.assertEqual(ast.unparse(transport_guard.body[0]), "return False")
        self.assertEqual(ast.unparse(commit),
                         "sent = mailbox.authorize_send(lambda: ai_review_epoch.current(review_ticket) "
                         "and request_reading_reference_is_current())")
        self.assertIn("ai_send_gate.revoke(request_token)", ast.unparse(authorization.finalbody[0]))
        self.assertNotIn("askokcancel", inspect_text)
        self.assertNotIn("payload_preview", inspect_text)
        self.assertNotIn(":.1f", inspect_text)

    def test_ai_reading_frame_identity_and_single_reference_lifecycle_are_bound(self):
        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        inspect = ast.unparse(nested["inspect_with_ai"])
        self.assertIn("_ai_reading_baseline_for_request", inspect)
        self.assertIn("_ai_reading_baseline_update_is_current", inspect)
        self.assertIn("request_reading_reference_is_current", inspect)
        self.assertIn("visual_frame_id == request_frame_id", inspect)
        self.assertIn("visual_frame_captured_at_ms == request_frame_captured_at_ms", inspect)
        self.assertIn("request_baseline_revision == reading_baseline_revision", inspect)
        self.assertIn("local_change_reference is None", inspect)
        review_source = (source_path.parents[1] / "providers" / "ai_request_preview.py").read_text(encoding="utf-8")
        review_module = ast.parse(review_source)
        review_copy = next(
            ast.literal_eval(node.value) for node in review_module.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "_REVIEW_COPY"
                    for target in node.targets)
        )
        self.assertIn("earlier references and comparison summaries stay local.",
                      review_copy["geometry"][0])
        self.assertIn("one authorized masked image and the request instructions",
                      review_copy["scope_boundary"][0])
        self.assertIn("Earlier images and comparison summaries stay on this device.",
                      review_copy["scope_boundary"][0])
        review_dialog = next(node for node in review_module.body
                             if isinstance(node, ast.FunctionDef) and node.name == "_run_review")
        preview_calls = [ast.unparse(node) for node in ast.walk(review_dialog)
                         if isinstance(node, ast.Call) and ast.unparse(node.func) == "Image.open"]
        self.assertEqual(preview_calls, ["Image.open(BytesIO(review.image_png))"])

        preparation = next(
            node for node in ast.walk(nested["inspect_with_ai"])
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "prepare_request"
        )
        self.assertNotIn("request_change_summary", ast.unparse(preparation))
        request_once = next(
            node for node in ast.walk(nested["inspect_with_ai"])
            if isinstance(node, ast.FunctionDef) and node.name == "request_once"
        )
        inspect_call = next(
            node for node in ast.walk(request_once)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "inspect"
        )
        self.assertNotIn("request_change_summary", ast.unparse(inspect_call))

        poll = ast.unparse(nested["poll_ai"])
        self.assertIn("request_frame_id", poll)
        self.assertIn("request_frame_captured_at_ms", poll)
        self.assertIn("request_baseline_revision != reading_baseline_revision", poll)
        self.assertNotIn("reading_baseline =", poll)

        save_reference = ast.unparse(nested["save_local_change_reference"])
        clear_line = save_reference.index("clear_reading_baseline()")
        publish_line = save_reference.index("local_change_reference = {")
        self.assertLess(clear_line, publish_line)
        invalidate_reference = ast.unparse(nested["invalidate_local_change_comparison"])
        self.assertIn("clear_reading_baseline()", invalidate_reference)


class DigitStripCallbackTests(unittest.TestCase):
    def test_digit_region_callbacks_require_current_paused_scope(self):
        import textwrap

        from shadowplayer_worker.app.digit_strip_ui import DigitFrame

        source_path = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        callback_names = (
            "current_reading_scope_key", "retained_scope_snapshot",
            "retained_scope_snapshot_is_current", "retained_scope_source_is_current",
            "current_digit_frame", "begin_digit_strip_selection",
            "cancel_digit_strip_selection", "invalidate_digit_strip",
            "begin", "drag", "finish",
        )
        callbacks = [nested[name] for name in callback_names]
        nonlocals = sorted({
            name for callback in callbacks for child in ast.walk(callback)
            if isinstance(child, ast.Nonlocal) for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        setup = """\
    active_page = "monitor"
    target = SimpleNamespace(
        handle=55, pid=66, thread=77, title="Synthetic window", kind="window",
        size=(200, 160), geometry=geometry,
    )
    frame = SimpleNamespace(size=(200, 160))
    source_label = "Synthetic window"
    source_rect = (0, 0, 200, 160)
    source_size = (200, 160)
    vision_masks = [(30, 30, 50, 50)]
    visual_scope_generation = 3
    visual_frame_id = 4
    visual_frame_captured_at_ms = 125
    visual_scope_mode = "selected_window"
    visual_scope_display_geometry = geometry
    frame_timestamp = "synthetic frame"
    preview_running = False
    photo = FakePhoto()
    canvas = FakeCanvas()
    digit_strip_panel = panel
    digit_strip_selection_mode = False
    digit_strip_selection_snapshot = None
    region_selection_token = None
    visual_mouse_click_binding = None
    start = None
    crop_mode = False
    mask_mode = False
    visual_region_mode = False
    bar_measurement_mode = False
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    narrow_gesture_snapshot = None
    fixed_crop_snapshot = None
    visual_region_frame_id = None
    visual_region_generation = None
    clear_messages = []
    api = SimpleNamespace(identify=lambda _handle: target)

    def _current_visual_source_is_current(_target, _source_label):
        return source_state[0] and identity_state[0]

    def target_identity_matches(_api, _target, _identified):
        return identity_state[0]

    def clear(message):
        clear_messages.append(message)
        invalidate_digit_strip()

    def advance_frame(next_frame, next_id, next_captured_at_ms):
        nonlocal frame, visual_frame_id, visual_frame_captured_at_ms, frame_timestamp
        frame = next_frame
        visual_frame_id = next_id
        visual_frame_captured_at_ms = next_captured_at_ms
        frame_timestamp = f"synthetic frame {next_id}"

    def set_guard_state(**changes):
        nonlocal active_page, preview_running, start, crop_mode, mask_mode
        nonlocal visual_region_mode, bar_measurement_mode, bar_selection_start
        nonlocal region_selection_token, digit_strip_selection_mode
        nonlocal digit_strip_selection_snapshot
        active_page = changes.get("active_page", "monitor")
        preview_running = changes.get("preview_running", False)
        start = changes.get("start")
        crop_mode = changes.get("crop_mode", False)
        mask_mode = changes.get("mask_mode", False)
        visual_region_mode = changes.get("visual_region_mode", False)
        bar_measurement_mode = changes.get("bar_measurement_mode", False)
        bar_selection_start = changes.get("bar_selection_start")
        region_selection_token = changes.get("region_selection_token")
        digit_strip_selection_mode = False
        digit_strip_selection_snapshot = None

    def inspect_state():
        return {
            "frame": frame,
            "frame_id": visual_frame_id,
            "selection_mode": digit_strip_selection_mode,
            "selection_snapshot": digit_strip_selection_snapshot,
            "start": start,
        }
"""
        function_source = "\n\n".join(ast.unparse(node) for node in callbacks)
        factory_source = (
            "def _factory(panel, source_state, identity_state, geometry):\n"
            + declarations + "\n"
            + setup
            + textwrap.indent(function_source, "    ")
            + "\n    return (current_digit_frame, begin_digit_strip_selection, "
              "cancel_digit_strip_selection, begin, drag, finish, "
              "invalidate_digit_strip, advance_frame, set_guard_state, inspect_state, "
              "clear_messages, canvas)\n"
        )

        class FakePhoto:
            def width(self):
                return 100

            def height(self):
                return 80

        class FakeCanvas:
            def __init__(self):
                self.deleted = []
                self.rectangles = []
                self.focus_calls = 0

            def delete(self, tag):
                self.deleted.append(tag)

            def create_rectangle(self, *coordinates, **options):
                self.rectangles.append((coordinates, options))

            def focus_set(self):
                self.focus_calls += 1

        class FakePanel:
            def __init__(self):
                self.regions = []
                self.clear_calls = 0

            def use_region(self, region):
                self.regions.append(region)
                return True

            def clear(self):
                self.clear_calls += 1

        topology = (MonitorGeometry(7, (0, 0, 1920, 1080), True),)
        geometry = make_window_geometry(
            client_size=(200, 160), client_origin=(100, 100), client_end=(300, 260),
            dpi=96, monitor_handle=7, monitor_bounds=(0, 0, 1920, 1080),
            topology=topology,
        )
        panel = FakePanel()
        namespace = {
            "DigitFrame": DigitFrame,
            "FakeCanvas": FakeCanvas,
            "FakePhoto": FakePhoto,
            "SimpleNamespace": SimpleNamespace,
            "selection": selection,
            "tk": SimpleNamespace(TclError=RuntimeError),
        }
        exec(factory_source, namespace)
        source_state = [True]
        identity_state = [True]
        (current_digit_frame, begin_selection, cancel_selection, begin, drag, finish,
         invalidate, advance_frame, set_guard_state, inspect_state,
         clear_messages, canvas) = namespace["_factory"](
             panel, source_state, identity_state, geometry,
         )

        current = current_digit_frame()
        self.assertIsInstance(current, DigitFrame)
        self.assertEqual(current.frame_id, 4)
        self.assertEqual(current.captured_at_ms, 125)
        self.assertEqual(current.masks, ((30, 30, 50, 50),))
        self.assertEqual(current.image.size, (200, 160))

        class Event:
            def __init__(self, x, y):
                self.x, self.y = x, y

        self.assertTrue(begin_selection())
        self.assertIsNone(current_digit_frame())
        begin(Event(10, 12))
        self.assertIsNone(current_digit_frame())
        drag(Event(31, 22))
        self.assertEqual(canvas.rectangles[-1][0], (10, 12, 31, 22))
        finish(Event(31, 22))
        self.assertEqual(panel.regions, [(20, 24, 62, 44)])
        self.assertIsNotNone(current_digit_frame())

        self.assertTrue(begin_selection())
        begin(Event(3, 4))
        cancel_selection()
        self.assertIsNone(inspect_state()["start"])
        self.assertFalse(inspect_state()["selection_mode"])
        clears_before_cancel = panel.clear_calls
        self.assertTrue(begin_selection())
        finish(Event(5, 5))
        self.assertFalse(inspect_state()["selection_mode"])
        self.assertEqual(panel.clear_calls, clears_before_cancel)
        self.assertTrue(begin_selection())
        cancel_selection()
        set_guard_state(start=(6, 7))
        cancel_selection()
        self.assertEqual(inspect_state()["start"], (6, 7))
        set_guard_state()

        for gesture in ("crop_mode", "mask_mode", "visual_region_mode", "bar_measurement_mode"):
            set_guard_state(**{gesture: True})
            self.assertIsNone(current_digit_frame(), gesture)
            self.assertFalse(begin_selection(), gesture)
        set_guard_state(region_selection_token=object())
        self.assertIsNone(current_digit_frame())
        self.assertFalse(begin_selection())
        set_guard_state(start=(2, 3))
        self.assertIsNone(current_digit_frame())
        set_guard_state(preview_running=True)
        self.assertIsNone(current_digit_frame())
        set_guard_state(active_page="ai_assist")
        self.assertIsNone(current_digit_frame())
        set_guard_state()

        self.assertTrue(begin_selection())
        begin(Event(4, 5))
        advance_frame(SimpleNamespace(size=(200, 160)), 5, 250)
        self.assertIsNone(current_digit_frame())
        finish(Event(20, 20))
        self.assertEqual(len(panel.regions), 1)
        self.assertGreater(panel.clear_calls, 0)
        self.assertIsNone(inspect_state()["start"])
        self.assertFalse(inspect_state()["selection_mode"])
        self.assertIsNotNone(current_digit_frame())

        source_state[0] = False
        self.assertIsNone(current_digit_frame())
        self.assertFalse(begin_selection())
        source_state[0] = True
        identity_state[0] = False
        self.assertIsNone(current_digit_frame())
        self.assertFalse(begin_selection())
        identity_state[0] = True
        self.assertTrue(begin_selection())
        begin(Event(4, 5))
        source_state[0] = False
        finish(Event(20, 20))
        self.assertEqual(len(panel.regions), 1)
        self.assertTrue(clear_messages)
        source_state[0] = True

        self.assertTrue(begin_selection())
        begin(Event(2, 3))
        invalidate()
        self.assertIsNone(inspect_state()["start"])
        self.assertFalse(inspect_state()["selection_mode"])
        self.assertGreaterEqual(panel.clear_calls, 2)
        self.assertIn("digit-strip-selection-outline", canvas.deleted)

        self.assertIn("def current_digit_frame", factory_source)
        self.assertIn("region_selection_token", ast.unparse(nested["current_digit_frame"]))
        self.assertIn("digit_strip_selection_mode", ast.unparse(nested["current_digit_frame"]))
        self.assertIn("digit_strip_panel.use_region(area)", ast.unparse(nested["finish"]))
        cancel_source = ast.unparse(nested["cancel_digit_strip_selection"])
        self.assertIn("if selecting", cancel_source)
        self.assertIn("digit-strip-selection-outline", cancel_source)
        constructor = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "DigitStripPanel"
        )
        constructor_keywords = {keyword.arg: ast.unparse(keyword.value)
                                for keyword in constructor.keywords}
        self.assertEqual(
            constructor_keywords.get("cancel_selection"), "cancel_digit_strip_selection",
        )

        for name in (
            "clear", "show_page", "commit_narrowed_scope",
            "begin_visual_region_selection", "begin_bar_measurement_selection",
            "select_fixed_crop", "begin_mask_selection",
        ):
            self.assertIn("invalidate_digit_strip()", ast.unparse(nested[name]), name)
        self.assertIn("digit_strip_panel.frame_changed()", ast.unparse(nested["start_monitoring"]))
        self.assertIn("digit_strip_panel.frame_changed()", ast.unparse(nested["poll_preview"]))


class PracticeModelFingerprintTests(unittest.TestCase):
    @staticmethod
    def make_model(*, continuous=False):
        model = PlayStyle()
        for index in range(12):
            action = -1 if index % 2 == 0 else 1
            if continuous:
                action = float(action)
            model.record(index * 0.05, 0, 100, action)
        model.train()
        return model

    def test_empty_and_untrained_models_have_bounded_fingerprints(self):
        empty = PlayStyle()
        self.assertEqual(_practice_model_digest(empty), _practice_model_digest(PlayStyle()))

        empty.record(0.0, 0, 100, 0)
        self.assertNotEqual(_practice_model_digest(empty), _practice_model_digest(PlayStyle()))

    def test_ready_fingerprint_preserves_discrete_and_continuous_actions(self):
        discrete = self.make_model()
        continuous = self.make_model(continuous=True)

        self.assertTrue(discrete.ready)
        self.assertTrue(continuous.ready)
        self.assertNotEqual(
            _practice_model_digest(discrete), _practice_model_digest(continuous),
        )


class PracticeModelRuntimeGuardTests(unittest.TestCase):
    @staticmethod
    def full_model():
        model = PlayStyle()
        for index in range(2048):
            model.record(
                0.0, float((index % 961) - 480), 100.0,
                -1 if index % 2 == 0 else 1,
            )
        if not model.train():
            raise AssertionError("The synthetic full keyboard model did not train")
        return model

    def test_same_timestamp_append_at_capacity_invalidates_preview_and_dispatch(self):
        model = self.full_model()
        expected = scope_module._practice_model_runtime_snapshot(model)
        original_count = model.sample_count
        original_latest = model.latest_timestamp
        original_model = model._model

        model.record(0.0, 77.0, 100.0, -1)

        self.assertEqual(model.sample_count, original_count)
        self.assertEqual(model.latest_timestamp, original_latest)
        self.assertIs(model._model, original_model)
        self.assertFalse(scope_module._practice_model_runtime_is_current(model, expected))

        class Host:
            def __init__(self):
                self.stopped = False
                self.send_calls = []

            def is_alive(self):
                return not self.stopped

            def stop(self):
                self.stopped = True

            def send_step(self, *args, **kwargs):
                self.send_calls.append((args, kwargs))
                return "running"

        host = Host()
        target = object()
        capture_calls = []
        clock_value = [1.5]

        def make_run(state, mode):
            run = PracticeRun(
                practice_session,
                host_launcher=lambda *_args: host,
                identify_target=lambda _host: target,
                validate_target=lambda _host, candidate: candidate is target,
                capture_frame=lambda _target: capture_calls.append(_target),
                scope_is_current=lambda *_args: (
                    scope_module._practice_model_runtime_is_current(model, expected)
                ),
                on_ready=lambda _target: True,
                on_frame=lambda *_args: True,
                on_status=lambda _text: None,
                on_complete=lambda _state: None,
                clock=lambda: clock_value[0],
            )
            run._phase = "authorized"
            run._authorized.set()
            run._host = host
            run._target = target
            run._state = state
            run._mode = mode
            run._awaiting_frame = True
            run._capture_due = 1.25
            return run

        preview_state = practice_session.begin_session(
            generation=1, mode="preview", started_at_ms=1000,
            round_id=1, base_revision=0, source="manual_keyboard",
        )
        preview = make_run(preview_state, "preview")
        self.assertFalse(preview.request_frame())
        self.assertEqual(preview.phase, "stopped")
        self.assertEqual(preview._stop_reason, "invalid")
        self.assertEqual(capture_calls, [])

        host.stopped = False
        proposal = SimpleNamespace(frame_id=0, sequence=1, action=-1)
        stale_state = SimpleNamespace(
            started_at_ms=1000, last_now_ms=1000, result=None,
            pending=proposal, pending_captured_at_ms=1500, next_frame_id=0,
        )
        imitation = make_run(stale_state, "imitate")
        self.assertFalse(imitation._send_and_accept(
            stale_state, stale_state, proposal, host, target, lambda *_args: True,
        ))
        self.assertEqual(host.send_calls, [])
        self.assertTrue(imitation.poll())
        self.assertEqual(imitation.phase, "stopped")
        self.assertEqual(imitation._stop_reason, "invalid")
        self.assertEqual(host.send_calls, [])


class PracticeCallbackOwnershipTests(unittest.TestCase):
    @staticmethod
    def missed_outcome(*, rows=18, completed=False, reason="stop"):
        return SimpleNamespace(
            round_id=5,
            base_revision=7,
            rows=tuple((index * 0.25, 0.0, 120.0, 0) for index in range(rows)),
            sample_sources=("manual_keyboard",) * rows,
            completed=completed,
            reason=reason,
            quality=(),
        )

    def test_valid_18_step_miss_is_handed_off_only_for_inspection(self):
        outcome = TeachRoundOutcome(
            5, 7,
            tuple((index * 0.25, 0.0, 120.0, 0) for index in range(18)),
            ("manual_keyboard",) * 18, False, "stop", (),
        )
        result = SimpleNamespace(success=False, reason="miss", steps=18)
        args = dict(
            phase="complete", steps=18, context_current=True,
            outcome_matches=True, authorized=True, scope_current=True,
        )

        self.assertEqual(
            _practice_teach_handoff_kind(outcome, result, **args), "miss",
        )
        text = format_teach_round_outcome(outcome, practice_miss=True)
        self.assertIn("missed at landing review", text)
        self.assertIn("inspect-only", text)
        self.assertIn("cannot be appended or trained", text)
        plan = prepare_round_append(
            RoundState(7, PlayStyle(), None, ()), outcome, False,
        )
        self.assertFalse(plan.committable)
        self.assertEqual(plan.state.play_style.sample_count, 0)

    def test_missed_handoff_rejects_stale_or_inconsistent_owners_and_steps(self):
        outcome = self.missed_outcome()
        result = SimpleNamespace(success=False, reason="miss", steps=18)
        base = dict(
            phase="complete", steps=18, context_current=True,
            outcome_matches=True, authorized=True, scope_current=True,
        )
        for name, changes in (
                ("generation_or_page_stale", {"context_current": False}),
                ("round_or_revision_stale", {"outcome_matches": False}),
                ("authorization_revoked", {"authorized": False}),
                ("scope_changed", {"scope_current": False}),
                ("not_terminal", {"phase": "stopped"}),
                ("wrong_step_count", {"steps": 17}),
        ):
            with self.subTest(name=name):
                self.assertIsNone(_practice_teach_handoff_kind(
                    outcome, result, **{**base, **changes},
                ))
        self.assertIsNone(_practice_teach_handoff_kind(
            self.missed_outcome(rows=17), result, **base,
        ))
        self.assertIsNone(_practice_teach_handoff_kind(
            self.missed_outcome(completed=True, reason="complete"), result, **base,
        ))
        self.assertIsNone(_practice_teach_handoff_kind(
            outcome, SimpleNamespace(success=False, reason="focus", steps=18), **base,
        ))

    def test_practice_completion_routes_only_valid_miss_to_review_only_handoff(self):
        source = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        on_complete = ast.unparse(nested["on_complete"])
        self.assertIn("_practice_teach_handoff_kind", on_complete)
        self.assertIn("receive_teach_supplement(outcome, practice_handoff=True, practice_miss=True)", on_complete)
        self.assertIn("practice_scope_is_current(generation, run.host, run.target)", on_complete)
        self.assertIn("model is context['model']", on_complete)
        self.assertIn("active_page == 'monitor'", on_complete)
        self.assertIn("practice_generation == generation", on_complete)
        self.assertIn("context.get('window') is window", on_complete)
        self.assertIn("context.get('run') is run", on_complete)
        self.assertIn("teach_round_active_id == context.get('round_id')", on_complete)
        candidate = ast.unparse(nested["prepare_teach_round_candidate"])
        self.assertLess(candidate.index("getattr(outcome, 'completed', None) is not True"),
                        candidate.index("prepare_round_append"))
        review = ast.unparse(nested["show_teach_supplement_review"])
        self.assertIn("Append unavailable (inspect only)", review)

    def test_delayed_close_from_replaced_window_cannot_clear_current_round(self):
        old_window = object()
        new_window = object()
        old_run = object()
        new_run = object()
        old_context = {"window": old_window, "run": old_run, "round_id": 4}
        new_context = {"window": new_window, "run": new_run, "round_id": 4}

        self.assertTrue(_practice_close_callback_is_current(
            new_context, new_window,
            current_context=new_context, current_window=new_window,
        ))
        self.assertFalse(_practice_close_callback_is_current(
            old_context, old_window,
            current_context=new_context, current_window=new_window,
        ))
        self.assertFalse(_practice_close_callback_is_current(
            new_context, old_window,
            current_context=new_context, current_window=new_window,
        ))

    def test_repeated_and_reused_timer_ids_cannot_consume_a_new_round_poll(self):
        old_window = object()
        old_run = object()
        old_ticket = object()
        old_context = {"window": old_window, "run": old_run, "round_id": 8}
        original = dict(
            context=old_context, run=old_run, window=old_window, round_id=8,
            timer_id="after#2",
        )

        def current(**overrides):
            values = {
                "current_context": old_context,
                "current_run": old_run,
                "current_window": old_window,
                "current_round_id": 8,
                "current_timer_id": "after#2",
                "ticket": old_ticket,
                "current_ticket": old_ticket,
            }
            values.update(overrides)
            return _practice_poll_ticket_is_current(**{**original, **values})

        self.assertTrue(current())
        self.assertFalse(current(current_timer_id=None, current_ticket=None))

        # Tk timer IDs may be reused; the new callback ticket and round still differ.
        new_window = object()
        new_run = object()
        new_context = {"window": new_window, "run": new_run, "round_id": 8}
        self.assertFalse(current(
            current_context=new_context, current_run=new_run,
            current_window=new_window, current_timer_id="after#2",
            current_ticket=object(),
        ))
        self.assertFalse(current(current_round_id=9, current_timer_id="after#2"))

    def test_poll_owner_requires_same_context_run_window_and_round(self):
        window = object()
        run = object()
        context = {"window": window, "run": run, "round_id": 2}
        values = dict(
            context=context, run=run, window=window, round_id=2,
            current_context=context, current_run=run, current_window=window,
            current_round_id=2,
        )
        self.assertTrue(_practice_poll_owner_is_current(**values))
        self.assertFalse(_practice_poll_owner_is_current(
            **{**values, "current_round_id": 3},
        ))


class BarMeasurementCallbackSafetyTests(unittest.TestCase):
    @staticmethod
    def source_nodes():
        source = (
            Path(__file__).resolve().parents[3]
            / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        )
        module = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        return {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef)
        }

    def test_clear_preserves_a_newer_frame_barrier(self):
        self.assertEqual(_bar_measurement_clear_frame_barrier(
            12, 12, require_new_frame=False, blocked_scope=None,
        ), 12)
        self.assertEqual(_bar_measurement_clear_frame_barrier(
            12, 9, require_new_frame=False, blocked_scope=None,
        ), 12)
        self.assertEqual(_bar_measurement_clear_frame_barrier(
            4, 15, require_new_frame=True, blocked_scope=None,
        ), 15)
        self.assertIsNone(_bar_measurement_clear_frame_barrier(
            4, 15, require_new_frame=False, blocked_scope=None,
        ))

        class FakeImage:
            size = (80, 40)

        state = BarMeasurementReviewState()
        scope = ("selected-window", 1)
        image_12 = FakeImage()
        self.assertEqual(state.bind_frame(scope, 12, 1200, image_12), "ready")
        state.reset(require_frame_after=12)
        state.reset()
        self.assertEqual(state.minimum_frame_id, 12)
        self.assertEqual(state.bind_frame(scope, 12, 1200, image_12), "await_new_frame")
        with self.assertRaises(ValueError):
            state.set_region((0, 0, 24, 4), "left_to_right")
        self.assertEqual(state.bind_frame(scope, 13, 1300, FakeImage()), "new_frame")
        state.set_region((0, 0, 24, 4), "left_to_right")

    def test_same_authorization_keeps_monotonic_frame_and_time_high_water(self):
        class FakeImage:
            size = (80, 40)

        old_scope = (1, ("target",), "source", (0, 0, 80, 40), (80, 40), (80, 40), ())
        state = BarMeasurementReviewState()
        self.assertEqual(state.bind_frame(old_scope, 10, 1000, FakeImage()), "ready")
        self.assertEqual(state._last_source_fingerprint, 1)
        self.assertEqual(state.bind_frame(old_scope, 11, 999, FakeImage()), "invalid")
        self.assertEqual(state.blocked_scope, 1)
        state.reset()
        self.assertEqual(state.bind_frame(old_scope, 12, 1000, FakeImage()), "invalid")
        state.reset()
        self.assertEqual(state.bind_frame(old_scope, 13, 1001, FakeImage()), "new_frame")
        self.assertEqual(state.bind_frame(old_scope, 9, 1002, FakeImage()), "invalid")
        state.reset()
        self.assertEqual(state.bind_frame(old_scope, 10, 1002, FakeImage()), "invalid")
        state.reset()
        self.assertEqual(state.bind_frame(old_scope, 14, 1002, FakeImage()), "new_frame")
        frame_15 = FakeImage()
        self.assertEqual(state.bind_frame(old_scope, 15, 1003, frame_15), "new_frame")

        masked_scope = (*old_scope[:6], ((2, 2, 3, 3),))
        self.assertEqual(
            state.bind_frame(masked_scope, 15, 1003, frame_15),
            "scope_changed",
        )
        self.assertEqual(state.minimum_frame_id, 15)
        self.assertEqual(state.bind_frame(masked_scope, 15, 1003, frame_15), "await_new_frame")
        frame_16 = FakeImage()
        self.assertEqual(state.bind_frame(masked_scope, 16, 1004, frame_16), "new_frame")
        state.reset(require_frame_after=16, scope_key=masked_scope)
        state.reset()
        self.assertEqual(state.minimum_frame_id, 16)
        self.assertEqual(state.bind_frame(masked_scope, 16, 1004, frame_16), "await_new_frame")
        state.reset()
        self.assertEqual(state.bind_frame(masked_scope, 17, 1005, FakeImage()), "new_frame")

        new_authorization = (2, *old_scope[1:])
        state.reset(require_frame_after=17, scope_key=masked_scope)
        self.assertEqual(state.bind_frame(new_authorization, 1, 0, FakeImage()), "ready")
        self.assertEqual(state.minimum_frame_id, 0)
        self.assertEqual(state.bind_frame(new_authorization, 2, 250, FakeImage()), "new_frame")

    def test_reordered_frame_clear_keeps_last_valid_frame_boundary(self):
        class FakeImage:
            size = (80, 40)

        scope = (1, ("target",), "source", (0, 0, 80, 40), (80, 40), (80, 40), ())
        state = BarMeasurementReviewState()
        frame_a = FakeImage()
        self.assertEqual(state.bind_frame(scope, 10, 1000, frame_a), "ready")
        self.assertEqual(state.bind_frame(scope, 9, 1100, FakeImage()), "invalid")
        self.assertEqual(state.minimum_frame_id, 10)
        barrier = _bar_measurement_clear_frame_barrier(
            state.minimum_frame_id, 9,
            require_new_frame=False, blocked_scope=state.blocked_scope,
        )
        self.assertEqual(barrier, 10)
        state.reset(require_frame_after=barrier, scope_key=scope)
        self.assertEqual(state.bind_frame(scope, 10, 1000, frame_a), "await_new_frame")
        with self.assertRaises(ValueError):
            state.set_region((0, 0, 24, 4), "left_to_right")

        state.reset(scope_key=scope)
        self.assertEqual(state.bind_frame(scope, 10, 1000, FakeImage()), "invalid")
        state.reset(scope_key=scope)
        self.assertEqual(state.bind_frame(scope, 9, 1101, FakeImage()), "invalid")
        state.reset(scope_key=scope)
        self.assertEqual(state.bind_frame(scope, 11, 1000, FakeImage()), "invalid")
        state.reset(scope_key=scope)
        self.assertEqual(state.bind_frame(scope, 11, 1101, FakeImage()), "new_frame")

        ordinary_clear = BarMeasurementReviewState()
        ordinary_frame = FakeImage()
        self.assertEqual(ordinary_clear.bind_frame(scope, 10, 1000, ordinary_frame), "ready")
        ordinary_clear.reset(scope_key=scope)
        self.assertEqual(ordinary_clear.bind_frame(scope, 10, 1000, ordinary_frame), "ready")

    def test_clear_without_authorization_preserves_barrier_until_new_authorization(self):
        import textwrap

        class FakeImage:
            size = (80, 40)

        class FakeCanvas:
            def delete(self, _tag):
                return None

        class FakeVar:
            def __init__(self, value=None):
                self.value = value
                self.values = []

            def get(self):
                return self.value

            def set(self, value):
                self.value = value
                self.values.append(value)

        nodes = self.source_nodes()
        clear_node = nodes["clear_bar_measurement"]
        nonlocals = sorted({
            name for child in ast.walk(clear_node)
            if isinstance(child, ast.Nonlocal) for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        setup = """\
    bar_measurement_generation = 4
    bar_measurement_mode = False
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    bar_measurement_state = state
    canvas = FakeCanvas()
    frame = None
    target = None
    active_page = "monitor"
    visual_frame_id = None
    visual_frame_captured_at_ms = None
    scope_reads = []
    def current_reading_scope_key():
        scope_reads.append(True)
        return (2, None, None, None, None, None, ())
    current_bar_measurement_context = lambda: None
    set_bar_measurement_form = lambda: None
    bar_roles_confirmed = FakeVar(False)
    bar_sample_text = FakeVar()
    bar_measurement_status = FakeVar()
    update_bar_measurement_controls = lambda: None
"""
        source = (
            "def _factory(state):\n" + declarations + "\n" + setup
            + textwrap.indent(ast.unparse(clear_node), "    ")
            + "\n    return clear_bar_measurement, state, scope_reads\n"
        )
        namespace = {
            "FakeCanvas": FakeCanvas,
            "FakeVar": FakeVar,
            "_bar_measurement_clear_frame_barrier": _bar_measurement_clear_frame_barrier,
            "_bar_measurement_source_fingerprint": scope_module._bar_measurement_source_fingerprint,
        }
        exec(source, namespace)

        old_scope = (1, ("target",), "source", (0, 0, 80, 40), (80, 40), (80, 40), ())
        state = BarMeasurementReviewState()
        old_frame = FakeImage()
        self.assertEqual(state.bind_frame(old_scope, 11, 1100, old_frame), "ready")
        state.reset(require_frame_after=11, scope_key=old_scope)
        clear, state, scope_reads = namespace["_factory"](state)
        clear()
        self.assertEqual(state.minimum_frame_id, 11)
        self.assertEqual(state._minimum_source_fingerprint, 1)
        self.assertEqual(state._last_source_fingerprint, 1)
        self.assertEqual(scope_reads, [])
        self.assertEqual(state.bind_frame(old_scope, 11, 1100, old_frame), "await_new_frame")
        with self.assertRaises(ValueError):
            state.set_region((0, 0, 24, 4), "left_to_right")

        new_scope = (2, ("new-target",), "source", (0, 0, 80, 40), (80, 40), (80, 40), ())
        self.assertEqual(state.bind_frame(new_scope, 1, 0, FakeImage()), "ready")
        self.assertEqual(state.minimum_frame_id, 0)

    def test_bar_measurement_context_requires_selected_window_and_current_geometry(self):
        import textwrap

        baseline = dict(
            page="monitor", scope_mode="selected_window",
            target_present=True, image_present=True, preview_running=False,
            foreground_current=True, source_rect=(10, 20, 90, 60),
            source_size=(120, 80), image_size=(80, 40),
            frame_id=5, captured_at_ms=1000,
            expected_scope=("authorized-scope",),
            current_scope=("authorized-scope",), minimum_frame_id=4,
            selection_conflict=False,
        )
        self.assertTrue(bar_measurement_context_is_current(**baseline))
        rejected = (
            ("one_shot_region", {"scope_mode": "one_shot_region"}),
            ("missing_target", {"target_present": False}),
            ("wrong_page", {"page": "ai_assist"}),
            ("preview_running", {"preview_running": True}),
            ("lost_focus", {"foreground_current": False}),
            ("selection_conflict", {"selection_conflict": True}),
            ("invalid_frame_id", {"frame_id": 0}),
            ("boolean_frame_id", {"frame_id": True}),
            ("frame_not_newer_than_barrier", {"frame_id": 4}),
            ("invalid_capture_time", {"captured_at_ms": -1}),
            ("scope_changed", {"current_scope": ("other-scope",)}),
            ("horizontal_geometry_mismatch", {"source_rect": (10, 20, 89, 60)}),
            ("vertical_geometry_mismatch", {"source_rect": (10, 20, 90, 61)}),
            ("source_geometry_out_of_bounds", {"source_rect": (10, 20, 121, 60)}),
        )
        for name, changes in rejected:
            with self.subTest(reason=name):
                self.assertFalse(bar_measurement_context_is_current(
                    **{**baseline, **changes},
                ))

        class FakeVar:
            def __init__(self, value=None):
                self.value = value
                self.values = []

            def get(self):
                return self.value

            def set(self, value):
                self.value = value
                self.values.append(value)

        class FakeState:
            def __init__(self):
                self.region = (1, 1, 25, 5)
                self.direction = "left_to_right"
                self.prepare_calls = 0

            def prepare_sampling(self):
                self.prepare_calls += 1

        nodes = self.source_nodes()
        callback = nodes["begin_bar_measurement_selection"]
        self.assertFalse(any(
            isinstance(node, ast.Call)
            and ((isinstance(node.func, ast.Name)
                  and node.func.id in {"capture", "capture_window", "monitor_frames"})
                 or (isinstance(node.func, ast.Attribute)
                     and node.func.attr in {"capture", "PrintWindow"}))
            for node in ast.walk(callback)
        ))
        callbacks = (
            nodes["cancel_digit_strip_selection"],
            nodes["invalidate_digit_strip"],
            callback,
        )
        nonlocals = sorted({
            name for function in callbacks for child in ast.walk(function)
            if isinstance(child, ast.Nonlocal) for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        setup = """\
    bar_measurement_mode = False
    bar_measurement_generation = 10
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    bar_measurement_status = FakeVar()
    bar_direction_var = FakeVar("Left to right")
    bar_direction_tokens = {"Left to right": "left_to_right"}
    visual_scope_mode = "one_shot_region"
    bar_measurement_state = FakeState()
    digit_strip_selection_mode = True
    digit_strip_selection_snapshot = object()
    start = "digit-strip-selection-start"
    digit_strip_panel = panel
    canvas = selection_canvas
    context_calls = []
    def current_bar_measurement_context():
        context_calls.append(True)
        events.append("bar-context")
        return (object() if bar_measurement_context_is_current(**context_values) else None)
    def inspect_state():
        return (bar_measurement_mode, bar_measurement_generation,
                bar_selection_start, bar_selection_snapshot,
                bar_selection_generation, bar_selection_masks,
                digit_strip_selection_mode, digit_strip_selection_snapshot, start)
"""
        source = (
            "def _factory(context_values, panel, selection_canvas, events):\n"
            + declarations + "\n" + setup
            + textwrap.indent("\n\n".join(ast.unparse(node) for node in callbacks), "    ")
            + "\n    return (begin_bar_measurement_selection, bar_measurement_status, "
              "bar_measurement_state, context_calls, inspect_state)\n"
        )
        namespace = {
            "FakeVar": FakeVar,
            "FakeState": FakeState,
            "bar_measurement_context_is_current": bar_measurement_context_is_current,
            "tk": SimpleNamespace(TclError=RuntimeError),
        }
        exec(source, namespace)
        events = []

        class FakePanel:
            def clear(self):
                events.append("panel-clear")

        class FakeCanvas:
            def delete(self, tag):
                events.append(f"canvas-delete:{tag}")

        begin, status, state, context_calls, inspect_state = namespace["_factory"](
            {**baseline, "scope_mode": "one_shot_region"},
            FakePanel(), FakeCanvas(), events,
        )
        begin()
        (mode, generation, selection_start, selection_snapshot,
         selection_generation, selection_masks, digit_mode, digit_snapshot,
         digit_start) = inspect_state()
        self.assertEqual(context_calls, [True])
        self.assertEqual(events, [
            "canvas-delete:digit-strip-selection-outline", "panel-clear", "bar-context",
        ])
        self.assertIn("selected-window", status.values[-1])
        self.assertFalse(mode)
        self.assertEqual(generation, 10)
        self.assertIsNone(selection_start)
        self.assertIsNone(selection_snapshot)
        self.assertIsNone(selection_generation)
        self.assertEqual(selection_masks, ())
        self.assertEqual(state.prepare_calls, 0)
        self.assertFalse(digit_mode)
        self.assertIsNone(digit_snapshot)
        self.assertIsNone(digit_start)

    def test_drag_callback_keeps_only_numeric_token_and_late_release_is_inert(self):
        import textwrap

        nodes = self.source_nodes()
        callbacks = [nodes[name] for name in (
            "begin", "finish", "cancel_bar_measurement_gesture",
        )]
        nonlocals = sorted({
            name
            for node in callbacks
            for child in ast.walk(node)
            if isinstance(child, ast.Nonlocal)
            for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        factory_body = """\
    frame = image_holder[0]
    visual_mouse_click_binding = None
    start = None
    crop_mode = False
    source_rect = None
    mask_mode = False
    visual_region_mode = False
    visual_region_frame_id = None
    visual_region_generation = None
    visual_scope_generation = 1
    visual_scope_mode = "selected_window"
    bar_measurement_mode = True
    bar_measurement_generation = 7
    bar_selection_start = None
    bar_selection_snapshot = None
    bar_selection_generation = None
    bar_selection_masks = ()
    bar_measurement_status = status

    def drop_frame():
        nonlocal frame
        frame = None

    def inspect_state():
        return (bar_measurement_mode, bar_selection_start,
                bar_selection_snapshot, bar_selection_generation,
                bar_selection_masks, bar_measurement_generation)

    def current_bar_measurement_context(*, allow_bar_gesture=False):
        current = image_holder[0]
        if current is None:
            return None
        return (token, current, scope_key, masks)

    def update_bar_measurement_controls():
        return None

    def finish_bar_measurement_selection(*args):
        handoffs.append(args)

"""
        nested_source = "\n\n".join(ast.unparse(node) for node in callbacks)
        factory_source = (
            "def _factory(image_holder, token, scope_key, masks, status, canvas, handoffs):\n"
            + declarations + "\n"
            + factory_body
            + textwrap.indent(nested_source, "    ")
            + "\n    return begin, finish, cancel_bar_measurement_gesture, drop_frame, inspect_state\n"
        )

        class FakeImage:
            size = (80, 40)

        class FakePhoto:
            def width(self):
                return 80

            def height(self):
                return 40

        class FakeCanvas:
            def __init__(self):
                self.deleted = []
                self.focus_calls = 0

            def delete(self, tag):
                self.deleted.append(tag)

            def focus_set(self):
                self.focus_calls += 1

        class FakeStatus:
            def __init__(self):
                self.values = []

            def set(self, value):
                self.values.append(value)

        class Event:
            x = 10
            y = 10

        canvas = FakeCanvas()
        status = FakeStatus()
        handoffs = []
        image = FakeImage()
        image_reference = weakref.ref(image)
        scope_key = ("selected-window", 17)
        token = _bar_measurement_frame_token(scope_key, 3, 120, image)
        image_holder = [image]
        namespace = {
            "_bar_measurement_frame_token": _bar_measurement_frame_token,
            "bar_measurement_status": status,
            "canvas": canvas,
            "photo": FakePhoto(),
            "clear_bar_measurement": lambda *args, **kwargs: None,
            "current_bar_measurement_context": None,
            "update_bar_measurement_controls": lambda: None,
        }
        exec(factory_source, namespace)
        begin, finish, cancel, drop_frame, inspect_state = namespace["_factory"](
            image_holder, token, scope_key, ((1, 1, 2, 2),),
            status, canvas, handoffs,
        )
        begin(Event())
        self.assertEqual(canvas.focus_calls, 1)
        self.assertIs(inspect_state()[2], token)
        drop_frame()
        image_holder[0] = None
        del image
        gc.collect()
        self.assertIsNone(image_reference())

        cancel()
        self.assertFalse(inspect_state()[0])
        self.assertIsNone(inspect_state()[1])
        self.assertIsNone(inspect_state()[2])
        self.assertIsNone(inspect_state()[3])
        self.assertEqual(inspect_state()[4], ())
        finish(Event())
        finish(Event())
        self.assertEqual(handoffs, [])
        self.assertIn("bar-outline", canvas.deleted)

    def test_keyboard_and_mouse_rectangles_share_one_canvas_renderer(self):
        nodes = self.source_nodes()
        apply_text = ast.unparse(nodes["apply_bar_measurement_rectangle"])
        mouse_text = ast.unparse(nodes["finish_bar_measurement_selection"])
        direction_text = ast.unparse(nodes["bar_measurement_form_changed"])
        draw_start_text = ast.unparse(nodes["begin_bar_measurement_selection"])
        self.assertIn("draw_bar_measurement_region(region)", apply_text)
        self.assertIn("draw_bar_measurement_region(region)", mouse_text)
        self.assertIn("draw_bar_measurement_region(previous_region)", direction_text)
        self.assertIn("canvas.delete('bar-measurement')", draw_start_text)

        class FakeFrame:
            size = (200, 100)

        class FakePhoto:
            def width(self):
                return 100

            def height(self):
                return 50

        class FakeCanvas:
            def __init__(self):
                self.rectangles = []

            def delete(self, tag):
                return None

            def create_rectangle(self, *coords, **kwargs):
                self.rectangles.append((coords, kwargs))

        renderer = nodes["draw_bar_measurement_region"]
        namespace = {"frame": FakeFrame(), "photo": FakePhoto(), "canvas": FakeCanvas()}
        exec(ast.unparse(renderer), namespace)
        self.assertTrue(namespace["draw_bar_measurement_region"]((20, 10, 80, 40)))
        self.assertEqual(namespace["canvas"].rectangles[-1][0], (10.0, 5.0, 40.0, 20.0))
        self.assertFalse(namespace["draw_bar_measurement_region"]((20, 10, 201, 40)))

    def test_starting_preview_replaces_old_reading_before_worker_start(self):
        import textwrap

        events = []
        nodes = self.source_nodes()
        start_text = ast.unparse(nodes["start_monitoring"])
        clearing = start_text.index("No current measurement. Preview is starting")
        worker_start = start_text.index("Thread(target=monitor_frames")
        self.assertLess(clearing, worker_start)
        self.assertLess(start_text.index("update_preview_display_size()"), worker_start)
        self.assertIn("Preview did not start. The previous measurement was cleared", start_text)

        node = nodes["start_monitoring"]
        nonlocals = sorted({
            name for child in ast.walk(node)
            if isinstance(child, ast.Nonlocal) for name in child.names
        })
        declarations = "\n".join(f"    {name} = None" for name in nonlocals)
        setup = """\
    numeric_selection_epoch = [0]
    events = event_log
    target = object()
    frame = object()
    api = object()
    source_rect = (0, 0, 80, 40)
    vision_masks = ()
    visual_scope_time_origin = 1.0
    preview_running = False
    preview_generation = 0
    preview_stop_event = None
    screen_review_plan = object()
    screen_review_confirmed = SimpleNamespace(set=lambda value: None)
    screen_review_bounds_text = SimpleNamespace(set=lambda value: None)
    screen_review_status = FakeVar()
    screen_review_result_tree = SimpleNamespace(get_children=lambda *args: ())
    screen_review_snapshots = ()
    one_direction_action_panel = None
    digit_strip_panel = FakeDigitPanel(events)
    preview_lock = Lock()
    preview_display_size = TrackedDisplaySize([None])
    canvas = SimpleNamespace(winfo_width=lambda: 328, winfo_height=lambda: 188)
    bar_measurement_generation = 0
    bar_measurement_state = SimpleNamespace(clear_current_values=lambda: None)
    bar_roles_confirmed = FakeVar(True)
    bar_sample_text = FakeVar()
    bar_measurement_status = FakeVar("Old reading: 42 px")
    status = FakeVar()
    cancel_bar_measurement_gesture = lambda: None
    clear_location_preview = lambda: None
    foreground_scope_is_current = lambda *_args: True
    monitor_frames = lambda *_args: None
    update_monitor_buttons = lambda: None

    def inspect_values():
        return (bar_sample_text, bar_measurement_status, status, preview_running,
                events, preview_display_size[0])

"""
        source = (
            "def _factory():\n" + declarations + "\n"
            + setup + textwrap.indent(ast.unparse(nodes["update_preview_display_size"]), "    ") + "\n"
            + textwrap.indent(ast.unparse(node), "    ") + "\n"
            + "    return start_monitoring, inspect_values\n"
        )

        class FakeVar:
            def __init__(self, value=None):
                self.value = value
                self.values = []

            def set(self, value):
                self.value = value
                self.values.append(value)

        class TrackedDisplaySize(list):
            # OpenAI-Codex_SourceCode01: Record the real size update before thread creation.
            def __setitem__(self, index, value):
                events.append("display-size-updated")
                super().__setitem__(index, value)

        class FailingThread:
            def __init__(self, **_kwargs):
                events.append("thread-created")

            def start(self):
                events.append("thread-start")
                raise RuntimeError("injected thread-start failure")

        class FakeDigitPanel:
            def __init__(self, event_log):
                self.event_log = event_log

            def frame_changed(self):
                self.event_log.append("digit-frame-changed")

        def clear_frame_search(_message):
            events.append("frame-search-cleared")

        namespace = {
            "TrackedDisplaySize": TrackedDisplaySize,
            "FakeVar": FakeVar,
            "FakeDigitPanel": FakeDigitPanel,
            "event_log": events,
            "Lock": Lock,
            "SimpleNamespace": SimpleNamespace,
            "Event": Event,
            "Thread": FailingThread,
            "isfinite": scope_module.isfinite,
            "clear_frame_search": clear_frame_search,
        }
        exec(source, namespace)
        run, inspect_values = namespace["_factory"]()
        run()
        (sample_text, measurement_status, status, preview_running,
         events, display_size) = inspect_values()
        self.assertFalse(preview_running)
        self.assertEqual(display_size, (320, 180))
        self.assertIn("Starting preview", sample_text.values[0])
        self.assertIn("No current measurement", measurement_status.values[0])
        self.assertIn("previous measurement was cleared", measurement_status.values[-1])
        self.assertNotIn("Old reading", " ".join(measurement_status.values))
        self.assertIn("could not start", status.values[-1])
        self.assertEqual(events, [
            "digit-frame-changed", "frame-search-cleared", "display-size-updated",
            "thread-created", "thread-start",
        ])

        clear_text = ast.unparse(nodes["clear_bar_measurement"])
        self.assertIn("_bar_measurement_clear_frame_barrier", clear_text)
        self.assertIn("scope_key=current_scope", clear_text)

    def test_reentrant_calibration_and_measurement_failures_do_not_publish_old_state(self):
        import textwrap

        nodes = self.source_nodes()
        for callback_name, marker in (
                ("confirm_bar_colors_and_calibrate", "state.clear_sample_and_calibration()"),
                ("measure_current_bar", "state.measurement = None"),
        ):
            with self.subTest(callback=callback_name):
                callback = nodes[callback_name]
                tries = [node for node in ast.walk(callback) if isinstance(node, ast.Try)]
                self.assertTrue(tries)
                protected = False
                for node in tries:
                    for handler in node.handlers:
                        if marker in ast.unparse(handler):
                            body_text = ast.unparse(handler)
                            guard = "not bar_operation_is_current"
                            self.assertIn(guard, body_text)
                            self.assertLess(body_text.index(guard), body_text.index(marker))
                            self.assertIn("return", body_text[:body_text.index(marker)])
                            protected = True
                self.assertTrue(protected)

                token = SimpleNamespace(
                    scope_key=("selected-window", 1), image_size=(80, 40),
                    frame_id=3, captured_at_ms=300,
                )
                original_sample = object()
                replacement_sample = object()
                replacement_measurement = object()
                calibration = SimpleNamespace(roles_confirmed=True)
                calibration_token = SimpleNamespace(
                    scope_key=token.scope_key, image_size=token.image_size,
                    frame_id=2, captured_at_ms=200,
                )
                context = (token, object(), token.scope_key, ())
                setup = """\
    class FakeVar:
        def __init__(self, value=None):
            self.value = value
            self.values = []
        def get(self):
            return self.value
        def set(self, value):
            self.value = value
            self.values.append(value)

    bar_measurement_generation = 9
    bar_roles_revision = [4]
    bar_roles_confirmed = FakeVar(True)
    bar_sample_text = FakeVar()
    bar_measurement_status = FakeVar()
    bar_direction_var = FakeVar("direction")
    bar_direction_tokens = {"direction": "left_to_right"}
    bar_measurement_state = SimpleNamespace(
        sample=original_sample, sample_token=token,
        calibration=calibration, calibration_token=calibration_token,
        measurement=None, measurement_token=None,
        region=(0, 0, 24, 4), direction="left_to_right",
    )
    bar_measurement_state.clear_sample_and_calibration = lambda: None
    bar_measurement_state.accept_calibration = lambda *args, **kwargs: None
    context_value = context

    def current_bar_measurement_context():
        return context_value

    def bar_operation_is_current(snapshot, generation, *, sample=None,
                                 calibration=None, role_revision=None,
                                 allow_bar_gesture=False):
        if snapshot is not context_value or generation != bar_measurement_generation:
            return False
        if sample is not None and bar_measurement_state.sample is not sample:
            return False
        if calibration is not None and bar_measurement_state.calibration is not calibration:
            return False
        if role_revision is not None and role_revision != bar_roles_revision[0]:
            return False
        return True

    def update_bar_measurement_controls():
        return None

    def stale_calculation(*args, **kwargs):
        nonlocal bar_measurement_generation
        bar_measurement_generation += 1
        bar_measurement_state.sample = replacement_sample
        bar_measurement_state.sample_token = token
        bar_measurement_state.measurement = replacement_measurement
        bar_measurement_state.measurement_token = token
        bar_sample_text.set("new operation preserved")
        bar_measurement_status.set("new operation preserved")
        raise RuntimeError("injected stale callback")

    calibrate_bar = stale_calculation
    measure_bar = stale_calculation
"""
                callback_source = ast.unparse(callback)
                function_source = (
                    "def _factory(token, original_sample, replacement_sample, "
                    "replacement_measurement, calibration, calibration_token, context):\n"
                    + setup
                    + textwrap.indent(callback_source, "    ") + "\n"
                    + "    return (" + callback_name + ", bar_measurement_state, "
                    "bar_sample_text, bar_measurement_status)\n"
                )
                namespace = {"SimpleNamespace": SimpleNamespace}
                exec(function_source, namespace)
                run, state, sample_text, status_text = namespace["_factory"](
                    token, original_sample, replacement_sample,
                    replacement_measurement, calibration, calibration_token,
                    context,
                )
                run()
                self.assertIs(state.sample, replacement_sample)
                self.assertIs(state.measurement, replacement_measurement)
                self.assertEqual(sample_text.values, ["new operation preserved"])
                self.assertEqual(status_text.values[-1], "new operation preserved")


class TeachSamplingStatusTests(unittest.TestCase):
    def test_sampling_counts_are_explicit(self):
        from shadowplayer_worker.practice.visual_play import format_teach_sampling_status
        self.assertEqual(format_teach_sampling_status(12, 9, 3),
                         "Observed 12 frames. Kept 9 learning rows. Skipped 3 uncertain intervals.")

@unittest.skipIf(Image is None, "Synthetic image checks require Pillow")
class ObservationLocationCallbackTests(unittest.TestCase):
    def test_direct_script_uses_package_imports_without_starting_the_app(self):
        import shadowplayer_worker.scope_preview as public_scope_module
        source = Path(public_scope_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        bootstrap = next(
            node for node in tree.body if isinstance(node, ast.If)
            and "__package__" in ast.unparse(node.test)
            and "__main__" in ast.unparse(node.test)
        )
        paths = []
        namespace = {
            "__name__": "__main__", "__package__": None, "__file__": public_scope_module.__file__,
            "sys": SimpleNamespace(path=paths), "Path": Path,
        }
        exec(compile(ast.Module(body=[bootstrap], type_ignores=[]), "<script bootstrap>", "exec"), namespace)
        self.assertEqual(namespace["__package__"], "shadowplayer_worker")
        self.assertEqual(paths, [str(Path(public_scope_module.__file__).resolve().parents[1])])

    def test_local_and_ai_preview_callbacks_revoke_changed_state(self):
        import textwrap
        from shadowplayer_worker.perception import observation_locator as locator
        from shadowplayer_worker.perception.scope_reading import verify_scope_reading

        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = (
            "clear_location_preview", "ai_location_fingerprint", "_current_visual_source_is_current",
            "current_location_data",
            "location_live_state", "open_location_preview", "check_location_preview",
        )
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        body = "\n".join(textwrap.indent(ast.unparse(callbacks[name]), "    ") for name in names)
        factory = (
            "def factory():\n    location_display = None\n    location_revision = 0\n"
            + body + "\n    return locals()\n"
        )
        views = {}
        for key in ("screen", "monitor_ai", "ai"):
            choice, picture, message = Mock(), Mock(), Mock()
            choice.current.return_value = 0
            views[key] = {"selector": choice, "picture": picture, "message": message, "rows": ()}
        target = object()
        source_live = [True]
        api = object()
        source_checks = []

        def authorized_source_is_current(check_api, check_target, check_source):
            source_checks.append((check_api, check_target, check_source))
            return (
                source_live[0]
                and check_api is api
                and check_target is target
                and check_source == "test"
            )

        selected = Mock()
        selected.selection.return_value = ("1",)
        item = SimpleNamespace(slot=1, pixel_region=(10, 10, 30, 20),
                               review_status="supported", model_status="supported",
                               confirmed_label="ready", support_count=2)
        snapshot = SimpleNamespace(frame_size=(100, 50), masks=(), items=(item,))
        verification = verify_scope_reading(
            (SimpleNamespace(text="Visible", language="en", bounds=(0.1, 0.2, 0.2, 0.2),
                             confidence=0.95, value=None),), (),
            source_size=(100, 50), png_size=(20, 10), masks=(),
        )
        with Image.new("RGB", (100, 50), "blue") as frame:
            state = {
                "locator": locator, "location_session": locator.LocationSession(),
                "location_views": views, "active_page": "monitor", "preview_running": False,
                "frame": frame, "visual_frame_id": 1, "visual_frame_captured_at_ms": 10,
                "visual_scope_generation": 1, "visual_scope_revision": 1,
                "visual_scope_mode": "selected_window", "vision_masks": (),
                "api": api, "target": target, "source_label": "test",
                "authorized_source_is_current": authorized_source_is_current,
                "screen_review_result_tree": selected, "screen_review_snapshots": [(snapshot, "context")],
                "_screen_review_api": lambda: SimpleNamespace(FrameReviewSnapshot=type(snapshot)),
                "_live_screen_review_context": lambda _: "context",
                "screen_review_context_is_current": lambda a, b: a == b,
                "validate_screen_review_snapshot": Mock(),
                "ai_worker_busy": False, "ai_location_context": None,
                "ai_visual_verification": verification,
                "ai_inspection": SimpleNamespace(modality="vision"),
                "ai_result_request_token": 1, "ai_config": object(),
                "current_reading_scope_key": lambda: ("scope",),
                "ImageTk": SimpleNamespace(PhotoImage=lambda _image: object()),
            }
            exec(compile(factory, "<synthetic location callbacks>", "exec"), state)
            callbacks = state["factory"]()
            callbacks["open_location_preview"]("screen")
            self.assertTrue(views["screen"]["picture"].configure.called)
            self.assertIn("Project region 1", views["screen"]["message"].set.call_args.args[0])
            self.assertEqual(source_checks[-1], (api, target, "test"))
            source_live[0] = False
            callbacks["check_location_preview"]()
            views["screen"]["picture"].configure.assert_called_with(image="")
            self.assertEqual(source_checks[-1], (api, target, "test"))
            source_live[0] = True
            callbacks["open_location_preview"]("screen")
            self.assertNotEqual(
                views["screen"]["picture"].configure.call_args.kwargs.get("image"), "",
            )
            state["preview_running"] = True
            callbacks["check_location_preview"]()
            views["screen"]["picture"].configure.assert_called_with(image="")
            state["preview_running"] = False
            state["ai_location_context"] = callbacks["ai_location_fingerprint"]()
            views["monitor_ai"]["rows"] = verification.observations
            callbacks["open_location_preview"]("monitor_ai")
            self.assertIn("Model-reported confidence", views["monitor_ai"]["message"].set.call_args.args[0])
            self.assertNotEqual(
                views["monitor_ai"]["picture"].configure.call_args.kwargs.get("image"), "",
            )
            state["ai_result_request_token"] = 2
            callbacks["check_location_preview"]()
            views["monitor_ai"]["picture"].configure.assert_called_with(image="")
            state["ai_result_request_token"] = 1
            callbacks["check_location_preview"]()
            state["active_page"] = "ai_assist"
            views["ai"]["rows"] = verification.observations
            callbacks["open_location_preview"]("ai")
            self.assertIn("Model-reported confidence", views["ai"]["message"].set.call_args.args[0])

            def revoked_source(check_api, check_target, check_source):
                source_checks.append((check_api, check_target, check_source))
                return False

            self.assertNotEqual(
                views["ai"]["picture"].configure.call_args.kwargs.get("image"), "",
            )
            state["authorized_source_is_current"] = revoked_source
            callbacks["check_location_preview"]()
            self.assertEqual(source_checks[-1], (api, target, "test"))
            views["ai"]["picture"].configure.assert_called_with(image="")
            self.assertEqual(frame.getpixel((0, 0)), (0, 0, 255))


@unittest.skipIf(Image is None, "Synthetic image checks require Pillow")
class VisualTeachingAlignmentCallbackTests(unittest.TestCase):
    """Exercise the real teaching callbacks with synthetic frames and a clock."""

    def test_displayed_frame_never_inherits_a_later_or_released_key(self):
        from shadowplayer_worker.teaching.visual_teaching_session import validate_confirmed_label

        names = (
            "visual_alignment_scope", "bind_visual_alignment_frame",
            "_visual_keyboard_value", "visual_key_press", "visual_key_release",
            "set_visual_action", "refresh_visual_controller_sample", "capture_visual_example",
        )
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        module = ast.Module(body=[callbacks[name] for name in names], type_ignores=[])
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="selected_window", source_generation=1,
                      selected_inputs=("keyboard",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "keyboard", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        clock = [1001]
        context = dict(project=project, ticket=ticket, token=token, source="keyboard",
                       generation=1, mode="selected_window", selection=project.region_selection,
                       inputs=frozenset(("keyboard",)), target_identity=id(None),
                       source_rect=(0, 0, 80, 60), source_size=(80, 60),
                       masks=(), origin=1.0, origin_ms=1000, frame_id=None, captured=None)
        status = Mock()
        with Image.new("RGB", (80, 60), "blue") as image:
            image.putdata([(240, 210, 150) if (x // 8 + y // 8) % 2 else (20, 35, 60)
                           for y in range(60) for x in range(80)])
            state = dict(
                visual_project=project, visual_alignment_context=context,
                visual_scope_generation=1, visual_scope_mode="selected_window",
                visual_scope_time_origin=1.0, visual_frame_id=1,
                visual_frame_captured_at_ms=10, visual_frame_ledger=None,
                visual_keyboard_focus=True, visual_pressed_keys=set(), active_page="monitor",
                visual_teach_consent=SimpleNamespace(get=lambda: True),
                visual_mouse_strength_var=SimpleNamespace(set=Mock()), vision_masks=(),
                cancel_visual_mouse_click=Mock(),
                visual_label_text=SimpleNamespace(get=lambda: "menu"), frame=image,
                target=None, source_rect=(0, 0, 80, 60), source_size=(80, 60),
                _visual_enabled_sources=lambda: frozenset(("keyboard",)),
                visual_controller_session=None, status=status, visual_region_status=Mock(),
                visual_project_status=SimpleNamespace(set=Mock()),
                _VISUAL_KEYBOARD_RECORDING_STATUS=scope_module._VISUAL_KEYBOARD_RECORDING_STATUS,
                _visual_action_source_token=lambda: "keyboard", _visual_scope_is_current=lambda: True,
                _visual_scope_or_clear=lambda **_: True, monotonic=lambda: clock[0] / 1000,
                relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
                _contains_configured_secret=lambda *_: False, current_configured_secrets=lambda: (),
                validate_confirmed_label=validate_confirmed_label,
                stop_active_teach_supplement=lambda *_: True,
                invalidate_teach_round_state=Mock(), render_visual_examples=Mock(),
                update_mouse_record_controls=Mock(),
            )
            exec(compile(module, "<synthetic teaching callbacks>", "exec"), state)
            key = lambda name: SimpleNamespace(keysym=name)
            state["visual_key_press"](key("Left"))
            clock[0] = 1010
            self.assertTrue(state["bind_visual_alignment_frame"]())
            clock[0] = 1011
            state["visual_key_release"](key("Left"))
            state["capture_visual_example"]()
            self.assertEqual(len(project.examples), 1, status.set.call_args)
            self.assertEqual((project.examples[0].action, project.examples[0].input_source),
                             (None, "no_action"))
            clock[0] = 1015
            state["visual_key_press"](key("Right"))
            state["visual_frame_id"], state["visual_frame_captured_at_ms"] = 2, 20
            clock[0] = 1020
            self.assertTrue(state["bind_visual_alignment_frame"]())
            clock[0] = 1021
            state["capture_visual_example"]()
            self.assertEqual((project.examples[1].action, project.examples[1].input_source),
                             (1.0, "keyboard"))
            state["visual_frame_id"], state["visual_frame_captured_at_ms"] = 3, 30
            clock[0] = 1600
            self.assertFalse(state["bind_visual_alignment_frame"]())
            state["capture_visual_example"]()
            self.assertEqual(len(project.examples), 2)
            self.assertIn("no longer current", status.set.call_args.args[0])
            self.assertEqual(state["cancel_visual_mouse_click"].call_count, 3)


    def test_controller_changes_and_old_callbacks_cannot_supply_an_action(self):
        names = ("visual_alignment_scope", "bind_visual_alignment_frame",
                 "_visual_controller_poll_is_current", "refresh_visual_controller_sample")
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="selected_window", source_generation=1,
                      selected_inputs=("controller",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "controller", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        context = dict(project=project, ticket=ticket, token=token, source="controller",
                       generation=1, mode="selected_window", selection=project.region_selection,
                       inputs=frozenset(("controller",)), target_identity=id(None),
                       source_rect=(0, 0, 80, 60), source_size=(80, 60), masks=(),
                       origin=1.0, origin_ms=1000, frame_id=None, captured=None)
        clock = [1000]
        controller = Mock()
        controller.selected_sources_are_unavailable = False
        controller.last_joystick_conflict = False
        controller.poll.side_effect = [-0.5, 0.75]
        stopped = Mock()
        state = dict(
            visual_project=project, visual_alignment_context=context,
            visual_scope_generation=1, visual_scope_mode="selected_window",
            visual_scope_time_origin=1.0, visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_teach_consent=SimpleNamespace(get=lambda: True), vision_masks=(),
            target=None, source_rect=(0, 0, 80, 60), source_size=(80, 60), frame=object(),
            visual_controller_session=controller, _visual_action_source_token=lambda: "controller",
            _visual_enabled_sources=lambda: frozenset(("controller",)),
            _visual_scope_is_current=lambda: True, stop_visual_teaching=stopped,
            monotonic=lambda: clock[0] / 1000,
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
        )
        exec(compile(ast.Module(body=[callbacks[name] for name in names], type_ignores=[]),
                     "<synthetic controller callbacks>", "exec"), state)
        self.assertTrue(state["refresh_visual_controller_sample"](context, controller))
        clock[0] = 1010
        self.assertTrue(state["bind_visual_alignment_frame"]())
        clock[0] = 1011
        self.assertTrue(state["refresh_visual_controller_sample"](context, controller))
        result = project.action_alignment.consume(
            ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
            source_generation=1, scope_token=token, now_ms=1011,
            scope_current=True, focused=True,
        )
        self.assertEqual(result, (None, "no_action"))
        state["visual_alignment_context"] = object()
        self.assertFalse(state["refresh_visual_controller_sample"](context, controller))
        self.assertEqual(controller.poll.call_count, 2)
        stopped.assert_not_called()
        state["visual_alignment_context"] = context
        state["_visual_scope_is_current"] = lambda: False
        self.assertFalse(state["refresh_visual_controller_sample"](context, controller))
        stopped.assert_called_once()
        self.assertEqual(controller.poll.call_count, 2)

    def test_initial_and_periodic_controller_conflicts_clear_previous_action(self):
        names = (
            "visual_alignment_scope", "bind_visual_alignment_frame",
            "_visual_controller_poll_is_current", "_start_visual_controller",
            "refresh_visual_controller_sample",
        )
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        def standalone(name):
            node = callbacks[name]
            node.body = [
                ast.copy_location(ast.Global(names=child.names), child)
                if isinstance(child, ast.Nonlocal) else child
                for child in node.body
            ]
            return node

        module = ast.fix_missing_locations(ast.Module(
            body=[standalone(name) for name in names], type_ignores=[]))
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="selected_window", source_generation=1,
                      selected_inputs=("controller",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "controller", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        clock = [1010]

        class Controller:
            selected_sources_are_unavailable = False

            def __init__(self, readings):
                self.readings = iter(readings)
                self.last_joystick_conflict = False
                self.stopped = False

            def configure(self, _sources):
                pass

            def poll(self, *, focused):
                self.assert_focused = focused
                conflict, value = next(self.readings)
                self.last_joystick_conflict = conflict
                return value

            def stop(self):
                self.stopped = True

        controller = Controller(((True, 1.0),))
        stop = Mock(side_effect=lambda *_args: controller.stop())
        status = Mock()
        context = dict(
            project=project, ticket=ticket, token=token, source="controller",
            generation=1, mode="selected_window", selection=project.region_selection,
            inputs=frozenset(("controller",)), target_identity=id(None),
            source_rect=(0, 0, 80, 60), source_size=(80, 60), masks=(),
            origin=1.0, origin_ms=1000, frame_id=None, captured=None,
        )
        state = dict(
            visual_project=project, visual_alignment_context=context,
            visual_controller_session=None, visual_scope_generation=1,
            visual_scope_mode="selected_window", visual_scope_time_origin=1.0,
            visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_teach_consent=SimpleNamespace(get=lambda: True), vision_masks=(),
            target=None, source_rect=(0, 0, 80, 60), source_size=(80, 60), frame=object(),
            _visual_enabled_sources=lambda: frozenset(("controller",)),
            _visual_action_source_token=lambda: "controller",
            _visual_scope_is_current=lambda: True,
            stop_visual_teaching=stop, status=status,
            monotonic=lambda: clock[0] / 1000,
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
            InputDeviceSession=lambda: controller, JOYSTICK_SOURCES=("Game controller",),
        )
        exec(compile(module, "<synthetic controller conflict callbacks>", "exec"), state)
        self.assertFalse(state["_start_visual_controller"](continuous=True))
        self.assertEqual(controller.assert_focused, True)
        self.assertTrue(controller.stopped)
        self.assertEqual(stop.call_count, 1)
        self.assertIn("No fallback or neutral action was recorded", status.set.call_args.args[0])
        self.assertTrue(state["bind_visual_alignment_frame"]())
        self.assertEqual(
            project.action_alignment.consume(
                ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
                source_generation=1, scope_token=token, now_ms=1010,
                scope_current=True, focused=True,
            ),
            (None, "no_action"),
        )

        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="selected_window", source_generation=1,
                      selected_inputs=("controller",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "controller", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        context.update(project=project, ticket=ticket, token=token,
                       selection=project.region_selection, frame_id=None, captured=None)
        controller = Controller(((False, -0.5), (True, 0.0)))
        stop.reset_mock()
        status.reset_mock()
        state.update(
            visual_project=project, visual_alignment_context=context,
            visual_controller_session=controller, visual_frame_id=1,
        )
        self.assertTrue(state["refresh_visual_controller_sample"](context, controller))
        clock[0] = 1010
        self.assertTrue(state["bind_visual_alignment_frame"]())
        state["visual_frame_id"] = 2
        state["visual_frame_captured_at_ms"] = 20
        clock[0] = 1020
        self.assertFalse(state["refresh_visual_controller_sample"](context, controller))
        self.assertEqual(stop.call_count, 1)
        self.assertIn("No fallback or neutral action was recorded", status.set.call_args.args[0])
        self.assertTrue(state["bind_visual_alignment_frame"]())
        self.assertEqual(
            project.action_alignment.consume(
                ticket, frame_id=2, captured_at_ms=1020, frame_elapsed_ms=20,
                source_generation=1, scope_token=token, now_ms=1020,
                scope_current=True, focused=True,
            ),
            (None, "no_action"),
        )

    def test_stale_controller_poll_cannot_stop_or_write_through_new_session(self):
        names = ("_visual_controller_poll_is_current", "_start_visual_controller")
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))

        def standalone(name):
            node = callbacks[name]
            node.body = [
                ast.copy_location(ast.Global(names=child.names), child)
                if isinstance(child, ast.Nonlocal) else child
                for child in node.body
            ]
            return node

        module = ast.fix_missing_locations(ast.Module(
            body=[standalone(name) for name in names], type_ignores=[]))

        for scenario in ("poll-return", "poll-raise", "poll-clears-session", "configure-replaces-scope"):
            with self.subTest(scenario=scenario):
                new_context = object()
                new_session = Mock(last_joystick_conflict=False,
                                   selected_sources_are_unavailable=False)
                old_session = Mock(last_joystick_conflict=False,
                                   selected_sources_are_unavailable=False)
                old_context = object()
                sample = Mock()
                stopped = Mock()
                status = Mock()
                state = dict(
                    visual_alignment_context=old_context,
                    visual_controller_session=None,
                    visual_scope_mode="selected_window",
                    _visual_action_source_token=lambda: "controller",
                    _visual_enabled_sources=lambda: frozenset(("controller",)),
                    InputDeviceSession=lambda: old_session,
                    JOYSTICK_SOURCES=("Game controller",),
                    visual_alignment_scope=lambda: {},
                    visual_project=SimpleNamespace(
                        action_alignment=SimpleNamespace(controller_sample=sample)),
                    stop_visual_teaching=stopped,
                    status=status,
                )

                def configure(_sources):
                    if scenario == "configure-replaces-scope":
                        state["visual_alignment_context"] = new_context
                        state["visual_controller_session"] = new_session

                def poll(*, focused):
                    self.assertTrue(focused)
                    if scenario == "poll-clears-session":
                        state["visual_controller_session"] = None
                        raise RuntimeError("stale controller poll")
                    state["visual_alignment_context"] = new_context
                    state["visual_controller_session"] = new_session
                    if scenario == "poll-raise":
                        raise RuntimeError("stale controller poll")
                    return 0.75

                old_session.configure.side_effect = configure
                old_session.poll.side_effect = poll
                exec(compile(module, "<synthetic stale controller start>", "exec"), state)
                self.assertFalse(state["_start_visual_controller"](continuous=True))
                old_session.stop.assert_called_once_with()
                new_session.stop.assert_not_called()
                expected_context = old_context if scenario == "poll-clears-session" else new_context
                expected_session = None if scenario == "poll-clears-session" else new_session
                self.assertIs(state["visual_controller_session"], expected_session)
                self.assertIs(state["visual_alignment_context"], expected_context)
                if scenario == "configure-replaces-scope":
                    old_session.poll.assert_not_called()
                else:
                    old_session.poll.assert_called_once_with(focused=True)
                sample.assert_not_called()
                stopped.assert_not_called()
                status.set.assert_not_called()

    def test_unconflicted_controller_neutral_remains_a_valid_visual_action(self):
        names = ("visual_alignment_scope", "bind_visual_alignment_frame",
                 "_visual_controller_poll_is_current", "refresh_visual_controller_sample")
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        module = ast.Module(body=[callbacks[name] for name in names], type_ignores=[])
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="selected_window", source_generation=1,
                      selected_inputs=("controller",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "controller", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        clock = [1010]
        controller = Mock(last_joystick_conflict=False, selected_sources_are_unavailable=False)
        controller.poll.return_value = 0.0
        stop = Mock()
        context = dict(
            project=project, ticket=ticket, token=token, source="controller",
            generation=1, mode="selected_window", selection=project.region_selection,
            inputs=frozenset(("controller",)), target_identity=id(None),
            source_rect=(0, 0, 80, 60), source_size=(80, 60), masks=(),
            origin=1.0, origin_ms=1000, frame_id=None, captured=None,
        )
        state = dict(
            visual_project=project, visual_alignment_context=context,
            visual_controller_session=controller, visual_scope_generation=1,
            visual_scope_mode="selected_window", visual_scope_time_origin=1.0,
            visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_teach_consent=SimpleNamespace(get=lambda: True), vision_masks=(),
            target=None, source_rect=(0, 0, 80, 60), source_size=(80, 60), frame=object(),
            _visual_enabled_sources=lambda: frozenset(("controller",)),
            _visual_action_source_token=lambda: "controller",
            _visual_scope_is_current=lambda: True, stop_visual_teaching=stop,
            status=Mock(),
            monotonic=lambda: clock[0] / 1000,
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
        )
        exec(compile(module, "<synthetic controller neutral callback>", "exec"), state)
        self.assertTrue(state["refresh_visual_controller_sample"](context, controller))
        self.assertTrue(state["bind_visual_alignment_frame"]())
        self.assertEqual(
            project.action_alignment.consume(
                ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
                source_generation=1, scope_token=token, now_ms=1010,
                scope_current=True, focused=True,
            ),
            (0.0, "controller"),
        )
        controller.last_joystick_conflict = None
        self.assertFalse(state["_visual_controller_poll_is_current"](context, controller))
        stop.assert_called_once()
        self.assertIn(
            "No fallback or neutral action was recorded",
            state["status"].set.call_args.args[0],
        )

    def test_conflicting_one_shot_controller_poll_never_marks_a_frame(self):
        names = (
            "visual_alignment_scope",
            "_visual_controller_poll_is_current", "mark_visual_controller_frame",
        )
        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), set(names))
        module = ast.Module(body=[callbacks[name] for name in names], type_ignores=[])
        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(scope_mode="one_shot_region", source_generation=1,
                      selected_inputs=("controller",), scope_authorized=True,
                      explicit_teach_consent=True, focused=True)
        token = object()
        ticket = project.begin_action_alignment(
            "controller", scope_token=token, source_generation=1, now_ms=1000,
            scope_current=True, focused=True,
        )
        project.action_alignment.bind_frame(
            ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
            source_generation=1, scope_token=token, now_ms=1010,
            scope_current=True, focused=True,
        )
        controller = Mock(last_joystick_conflict=True, selected_sources_are_unavailable=False)
        controller.poll.return_value = 0.0
        context = dict(
            project=project, ticket=ticket, token=token, source="controller",
            generation=1, mode="one_shot_region", selection=project.region_selection,
            inputs=frozenset(("controller",)), target_identity=id(None),
            source_rect=(0, 0, 80, 60), source_size=(80, 60), masks=(),
            origin=1.0, origin_ms=1000, frame_id=1, captured=1010,
        )
        stop = Mock()
        status = Mock()
        state = dict(
            visual_project=project, visual_alignment_context=context,
            visual_controller_session=controller, visual_scope_generation=1,
            visual_scope_mode="one_shot_region", visual_scope_time_origin=1.0,
            visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_teach_consent=SimpleNamespace(get=lambda: True), vision_masks=(),
            target=None, source_rect=(0, 0, 80, 60), source_size=(80, 60), frame=object(),
            _visual_enabled_sources=lambda: frozenset(("controller",)),
            _visual_action_source_token=lambda: "controller",
            _visual_scope_is_current=lambda: True, stop_visual_teaching=stop,
            set_visual_action=Mock(), status=status,
            monotonic=lambda: 1.010,
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
        )
        exec(compile(module, "<synthetic one-shot controller callback>", "exec"), state)
        state["mark_visual_controller_frame"]()
        self.assertEqual(controller.poll.call_count, 1)
        state["set_visual_action"].assert_not_called()
        stop.assert_called_once()
        self.assertIn("No fallback or neutral action was recorded", status.set.call_args.args[0])
        self.assertEqual(
            project.action_alignment.consume(
                ticket, frame_id=1, captured_at_ms=1010, frame_elapsed_ms=10,
                source_generation=1, scope_token=token, now_ms=1010,
                scope_current=True, focused=True,
            ),
            (None, "no_action"),
        )


class TeachReviewTableTests(unittest.TestCase):
    """Exercise the real table controller with synthetic widgets and scheduling."""

    class Tree:
        def __init__(self):
            self.rows = {}
            self.selected = ()

        def get_children(self):
            return tuple(self.rows)

        def delete(self, *items):
            for item in items:
                del self.rows[item]
            self.selected = ()

        def insert(self, parent, position, *, iid, values):
            if iid in self.rows:
                raise AssertionError("Duplicate row")
            self.rows[iid] = values

        def selection(self):
            return self.selected

        def selection_set(self, iid):
            assert iid in self.rows
            self.selected = (iid,)

        def exists(self, iid):
            return iid in self.rows

        def see(self, iid):
            assert iid in self.rows

    def make_table(self, count=2048):
        from shadowplayer_worker.teaching.teach_review import review_teach_rows
        rows = tuple((i / 10, i % 40, 20, (-1, 0, 1)[i % 3]) for i in range(count))
        review = review_teach_rows(rows, ("manual_keyboard",) * count)
        tree, timers, details, counts = self.Tree(), {}, [], []
        state = {"current": True, "serial": 0}

        def after(delay, callback):
            state["serial"] += 1
            timers[state["serial"]] = callback
            return state["serial"]

        table = scope_module.TeachReviewTable(
            review, tree, after=after, cancel=lambda token: timers.pop(token, None),
            is_current=lambda: state["current"], on_detail=details.append, on_count=counts.append,
        )
        return table, tree, timers, details, counts, state

    def test_batched_filter_navigation_and_original_neighbour(self):
        table, tree, timers, details, counts, _ = self.make_table()
        table.set_filter()
        self.assertEqual(len(tree.rows), 64)
        self.assertEqual(counts[-1], "Showing 2048 of 2048 original rows.")
        old_callback = next(iter(timers.values()))
        table.set_filter("reversals", "manual_keyboard")
        old_callback()
        while timers:
            token = next(iter(timers))
            timers.pop(token)()
        self.assertEqual(len(tree.rows), len(table.indices))
        self.assertTrue(all(table.review.rows[i].reversal for i in table.indices))
        table.navigate(1)
        self.assertIn("Previous row", details[-1])
        self.assertIn("observations are", details[-1])
        self.assertEqual(tree.selected, ("row-7",))
        table.set_filter("zero_starts", "manual_pointer")
        self.assertFalse(tree.rows)
        self.assertEqual(details[-1], "")
        self.assertEqual(counts[-1], "Showing 0 of 2048 original rows.")

    def test_close_and_replacement_reject_delayed_render(self):
        table, tree, timers, details, _, state = self.make_table()
        table.set_filter()
        callback = next(iter(timers.values()))
        state["current"] = False
        callback()
        self.assertTrue(table.closed)
        self.assertFalse(tree.rows)
        self.assertEqual(details[-1], "")
        table.close()
        callback()
        self.assertFalse(tree.rows)
        self.assertFalse(timers)

    def test_segment_detail_and_typed_zero(self):
        from shadowplayer_worker.teaching.teach_review import review_teach_rows
        review = review_teach_rows(
            ((0, 0, 1, 0), (0.1, 4, 2, -0.0), (0.2, 5, 3, -0.5)),
            ("manual_keyboard", "manual_pointer", "mixed"), segment_starts=(0, 2),
        )
        self.assertIn("Zero (integer)", scope_module._teach_review_detail(review, 0))
        self.assertIn("continuous", scope_module._teach_review_detail(review, 1))
        detail = scope_module._teach_review_detail(review, 2)
        self.assertIn("new segment", detail)
        self.assertNotIn("Position change", detail)


class ReviewProvenanceCallbackTests(unittest.TestCase):
    def callback(self, name, namespace):
        tree = ast.parse(inspect.getsource(scope_module.main))
        node = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == name)
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<scope callback>", "exec"), namespace)
        return namespace[name]

    def test_expected_preview_pause_keeps_numeric_export_current(self):
        from contextlib import nullcontext
        import textwrap
        tree = ast.parse(inspect.getsource(scope_module.main))
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "stop_monitoring")
        wrapper = ("def factory():\n    preview_stop_event = None\n    preview_generation = 0\n"
                   "    preview_running = True\n" + textwrap.indent(ast.unparse(node), "    ") +
                   "\n    return stop_monitoring\n")
        epoch = [0]
        ns = dict(numeric_selection_epoch=epoch, preview_lock=nullcontext(), target=object(),
                  preview_poll_loop=SimpleNamespace(cancel=Mock()), discard_preview_results=Mock(),
                  live_badge=SimpleNamespace(set=Mock()), update_monitor_buttons=Mock(),
                  clear_frame_search=Mock(), cancel_visual_mouse_click=Mock(), cancel_signal_analysis=Mock())
        exec(compile(wrapper, "<synthetic pause>", "exec"), ns)
        stop = ns["factory"]()
        stop(paused=True)
        ns["cancel_signal_analysis"].assert_not_called()
        ns["cancel_visual_mouse_click"].assert_called_once_with()
        self.assertEqual(epoch[0], 1)
        ns["clear_frame_search"].assert_not_called()
        stop()
        ns["cancel_signal_analysis"].assert_called_once_with()
        self.assertEqual(ns["cancel_visual_mouse_click"].call_count, 2)
        self.assertEqual(epoch[0], 2)
        ns["clear_frame_search"].assert_called_once_with(
            "Monitoring stopped. Search results were cleared."
        )

    def test_numeric_export_snapshot_tracks_selection_epoch_and_holdout(self):
        epoch = [0]
        namespace = {
            "root": SimpleNamespace(winfo_exists=lambda: 1),
            "active_page": "learning_data",
            "learning_tabs": SimpleNamespace(select=lambda: "learning"),
            "current_configured_secrets": lambda: (),
            "typed_export_state_digest": typed_export_state_digest,
            "numeric_selection_epoch": epoch, "comparison_holdout_snapshot": None,
            "numeric_selection_review_choice": SimpleNamespace(get=lambda: False),
            "model": object(), "teach_round_revision": 3,
            "imitation_strategy": SimpleNamespace(get=lambda: "PlayStyle"),
        }
        capture = self.callback("capture_export_context", namespace)
        original = capture(watch_numeric_selection=True)
        self.assertIsNotNone(original)
        epoch[0] += 1
        self.assertNotEqual(capture(watch_numeric_selection=True), original)
        self.assertEqual(capture(watch_numeric_selection=True, numeric_epoch_offset=1), original)
        unrelated = capture()
        epoch[0] += 2
        self.assertNotEqual(capture(watch_numeric_selection=True), original)
        self.assertEqual(capture(), unrelated)
        current = capture(watch_numeric_selection=True)
        namespace["comparison_holdout_snapshot"] = (id(namespace["model"]), 3, ("sample-0001",))
        self.assertNotEqual(capture(watch_numeric_selection=True), current)
        choice = [False]
        namespace["numeric_selection_review_choice"] = SimpleNamespace(get=lambda: choice[0])
        current = capture(watch_numeric_selection=True)
        choice[0] = True
        epoch[0] += 1
        self.assertNotEqual(capture(watch_numeric_selection=True), current)
        choice[0] = False
        epoch[0] += 1
        self.assertNotEqual(capture(watch_numeric_selection=True), current)

    def test_loaded_review_and_preview_keep_explicit_status(self):
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_review import examples_from_rows

        policy = package.PlayStyle()
        for i in range(20):
            policy.record(i / 32, 50 if i >= 10 else -50, 5, 1 if i >= 10 else -1)
        self.assertTrue(policy.train())
        rows = policy.trained_samples()
        sources = ("manual_keyboard",) * 18 + ("reviewed_ai_annotation",) * 2
        examples = list(examples_from_rows(rows, sources))
        examples[0] = replace(examples[0], round_completed=True)
        examples[1] = replace(examples[1], round_completed=False)
        examples[-2] = replace(examples[-2], ai_mode="local")
        examples[-1] = replace(examples[-1], ai_mode="cloud")
        base = package.prepare_package_preview(
            policy, source_category="mixed", consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        plan = package.prepare_review_provenance_preview(base, examples)
        loaded = package.load_learning_project_bytes(plan.data)
        restore = self.callback("review_examples_for_candidate", {
            "replace": replace, "examples_from_rows": examples_from_rows,
            "SOURCE_CATEGORIES": package.SOURCE_CATEGORIES,
        })
        self.assertEqual(restore(loaded), tuple(examples))
        preview = scope_module.format_package_preview(plan)
        self.assertIn(plan.sha256, preview)
        self.assertIn("1 completed, 1 interrupted", preview)
        self.assertIn("1 local, 1 cloud", preview)
        self.assertIn("Older app versions cannot read v8", preview)
        notice = format_learning_candidate_preview(loaded, "synthetic.zip", "PlayStyle")
        self.assertIn("unverified claims", notice)
        self.assertIn("unknown round status", notice)
        self.assertIn("does not restore capture", notice)
        self.assertIsNone(restore(package.load_learning_project_bytes(base.data))[0].round_completed)
        from shadowplayer_worker.app.learning_comparison_ui import (
            build_comparison_dataset, comparison_holdout_error,
        )
        before, summary = build_comparison_dataset(examples, (examples[0].example_id,))
        after, restored_summary = build_comparison_dataset(
            restore(loaded), (examples[0].example_id,),
        )
        self.assertEqual((after, restored_summary), (before, summary))
        self.assertIsNotNone(comparison_holdout_error(restore(loaded), (examples[1].example_id,)))
        self.assertIsNotNone(comparison_holdout_error(restore(loaded), (examples[2].example_id,)))
        with self.assertRaises(ValueError):
            restore(replace(loaded, review_provenance=loaded.review_provenance[:-1]))

    def test_export_option_change_and_restore_invalidates_snapshot(self):
        class Variable:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

        option = Variable(False)
        namespace = {
            "root": SimpleNamespace(winfo_exists=lambda: 1),
            "active_page": "learning", "learning_tabs": SimpleNamespace(select=lambda: "learning"),
            "current_configured_secrets": lambda: (),
            "typed_export_state_digest": scope_module.typed_export_state_digest,
            "export_training": Variable(True), "export_model": Variable(True),
            "export_log": Variable(False), "export_review_provenance": option,
            "export_review_epoch": [0], "visual_export_tree": None,
            "update_export_button": lambda: None,
        }
        capture = self.callback("capture_export_context", namespace)
        changed = self.callback("export_selection_changed", namespace)
        original = capture(watch_export_options=True)
        self.assertIsNotNone(original)
        option.value = True
        changed()
        option.value = False
        changed()
        self.assertNotEqual(capture(watch_export_options=True), original)



class VisualEvaluationCallbackTests(unittest.TestCase):
    """Exercise review cancellation and stale callbacks with fake widgets."""

    def test_prediction_source_changes_clear_and_reject_stale_results(self):
        import textwrap
        from shadowplayer_worker.teaching.visual_teaching import VisualPrediction

        tree = ast.parse(Path(scope_module.__file__).read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = ("clear_visual_prediction", "visual_action_source_changed", "predict_visual_example")
        nodes = {node.name: node for node in ast.walk(main)
                 if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(nodes), set(names))
        body = "\n".join(textwrap.indent(ast.unparse(nodes[name]), "    ") for name in names)
        factory = (
            "def factory():\n    visual_prediction_token = None\n"
            "    visual_prediction = None\n    visual_prediction_binding = None\n"
            + body + "\n    return locals()\n"
        )
        chosen = ["keyboard"]
        enabled = [frozenset(("keyboard",))]
        prediction_text, status = Mock(), Mock()
        strength_value = [65]
        project = SimpleNamespace(model=object(), region_selection=object(),
                                  recorder=SimpleNamespace(state="stopped"), predict=Mock(return_value="result"))
        state = dict(
            visual_project=project, frame=object(), visual_frame_id=1,
            visual_scope_generation=1, vision_masks=(), visual_prediction_text=prediction_text,
            status=status, _visual_scope_or_clear=lambda **_: True, _visual_scope_is_current=lambda: True,
            visual_mouse_strength_var=SimpleNamespace(set=lambda value: strength_value.__setitem__(0, value)),
            update_mouse_record_controls=Mock(),
            cancel_visual_mouse_click=Mock(),
            _visual_action_source_token=lambda: chosen[0], _visual_enabled_sources=lambda: enabled[0],
            format_visual_prediction=lambda result: result,
            VisualPrediction=VisualPrediction, update_one_direction_controls=Mock(),
        )
        exec(compile(factory, "<synthetic source preview>", "exec"), state)
        callbacks = state["factory"]()
        callbacks["predict_visual_example"]()
        self.assertEqual(project.predict.call_args.kwargs["action_source"], "keyboard")
        prediction_text.set.assert_called_with("result")
        chosen[0] = "controller"
        callbacks["visual_action_source_changed"]()
        state["cancel_visual_mouse_click"].assert_called_once_with()
        self.assertEqual(strength_value[0], 0)
        state["update_mouse_record_controls"].assert_called_once()
        self.assertIn("source changed", prediction_text.set.call_args.args[0])
        callbacks["predict_visual_example"]()
        self.assertIsNone(project.predict.call_args.kwargs["action_source"])
        self.assertIn("not enabled", prediction_text.set.call_args.args[0])

        def replace_during_prediction(*args, **kwargs):
            callbacks["clear_visual_prediction"]("Selection changed.")
            return "stale result"

        project.predict.side_effect = replace_during_prediction
        callbacks["predict_visual_example"]()
        prediction_text.set.assert_called_with("Selection changed.")

        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.teaching.visual_teaching_runtime import format_visual_prediction

        state["format_visual_prediction"] = format_visual_prediction
        project.predict.side_effect = None
        for source, action, view_only in (
            ("keyboard", -0.75, True), ("keyboard", 0.0, True),
            ("keyboard", -1.0, False), ("keyboard", 1.0, False),
            ("mouse", -0.75, False), ("controller", -0.75, False),
        ):
            with self.subTest(source=source, action=action):
                chosen[0], enabled[0] = source, frozenset((source,))
                prediction = VisualPrediction(
                    "supported", 1, "Menu", action, 2, 0.1, 0.5,
                    (0.1, 0.1, 0.8, 0.8), 2, source, "supported",
                )
                project.predict.return_value = prediction
                callbacks["predict_visual_example"]()

                shown = prediction_text.set.call_args.args[0]
                self.assertEqual(shown.startswith("View-only keyboard prediction."), view_only)
                if action == -0.75:
                    self.assertIn("strength 0.750", shown)
                self.assertEqual(prediction.action, action)
                token = object()
                direction = scope_module.keyboard_direction_suggestion_from_prediction(
                    prediction, token, token, source,
                )
                if source == "keyboard" and action in (-1.0, 1.0):
                    self.assertEqual(direction.action, int(action))
                else:
                    self.assertIsNone(direction)
                if view_only:
                    self.assertEqual(display_language.text(shown, "en-US"), shown)
                    self.assertEqual(display_language.text(shown, "en-GB"), shown)
                    for code, prefix in (("zh-HK", "此鍵盤預測"), ("zh-TW", "此鍵盤預測"),
                                         ("zh-CN", "此键盘预测")):
                        translated = display_language.text(shown, code)
                        self.assertTrue(translated.startswith(prefix), code)
                        self.assertIn(format_visual_prediction(prediction), translated)

    def test_review_jobs_do_not_publish_after_cancel_or_project_change(self):
        import textwrap
        from queue import Empty, Queue
        from threading import Event

        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = (
            "set_visual_evaluation_status", "show_visual_evaluation_panel",
            "clear_visual_evaluation", "visual_evaluation_is_current", "start_visual_evaluation",
        )
        nodes = {node.name: node for node in ast.walk(main)
                 if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(nodes), set(names))
        body = "\n".join(textwrap.indent(ast.unparse(nodes[name]), "    ") for name in names)
        factory = ("def factory():\n    visual_evaluation_job = None\n" + body
                   + "\n    def current_job():\n        return visual_evaluation_job\n"
                   + "    return locals()\n")

        workers, callbacks = [], []
        root = Mock()
        root.after.side_effect = lambda _delay, callback: callbacks.append(callback) or len(callbacks)
        widgets = {name: Mock() for name in (
            "visual_review_frame", "visual_review_actions", "visual_export_selection",
            "visual_evaluation_panel", "visual_evaluation_summary", "visual_evaluation_tree",
        )}
        widgets["visual_evaluation_tree"].get_children.return_value = ()
        project = SimpleNamespace(examples=(object(),))
        choice = SimpleNamespace(get=lambda: "Project")
        state = {
            **widgets, "root": root, "tk": SimpleNamespace(TclError=type("TclError", (Exception,), {})),
            "active_page": "learning_data", "learning_tabs": SimpleNamespace(select=lambda: "visual"),
            "visual_data_content": "visual", "visual_project_var": choice,
            "visual_project": project, "visual_projects": {"Project": project},
            "Event": Event, "Queue": Queue, "Empty": Empty,
            "Thread": lambda target, daemon: SimpleNamespace(start=lambda: workers.append(target)),
            "replace_text_contents": Mock(), "format_visual_evaluation": lambda _result: "summary",
            "EvaluationCancelled": scope_module.EvaluationCancelled,
            "evaluate_last_segment": lambda _rows, cancelled, include_source_metrics: SimpleNamespace(rows=()),
        }
        exec(compile(factory, "<synthetic visual review callbacks>", "exec"), state)
        review = state["factory"]()
        review["start_visual_evaluation"]()
        old_poll = callbacks[-1]
        review["clear_visual_evaluation"]()
        review["start_visual_evaluation"]()
        current = review["current_job"]()
        workers[0]()
        old_poll()
        self.assertIs(review["current_job"](), current)
        workers[1]()
        callbacks[-1]()
        state["replace_text_contents"].assert_any_call(widgets["visual_evaluation_summary"], "summary")
        state["visual_project"] = SimpleNamespace(examples=project.examples)
        self.assertFalse(review["visual_evaluation_is_current"](current))
        review["clear_visual_evaluation"]()
        self.assertIsNone(review["current_job"]())
        widgets["visual_review_frame"].grid.assert_called()
        widgets["visual_evaluation_panel"].grid_remove.assert_called()

    def test_review_summary_denominators_and_unavailable_reason(self):
        from shadowplayer_worker.perception.visual_evaluation import evaluate_last_segment

        empty = scope_module.format_visual_evaluation(evaluate_last_segment(()))
        self.assertIn("no examples", empty)
        self.assertNotIn("0.0%", empty)
        metrics = SimpleNamespace(
            total=3, taught=2, correct=1, wrong=0, unknown=1, conflict=0,
            unseen=1, unseen_unknown=1, unseen_conflict=0, unseen_accepted=0,
            action_answered=0, action_labeled=0, direction_correct=0,
            label_and_direction_correct=0, mean_absolute_error=None,
        )
        result = SimpleNamespace(
            reason=None, training_segments=(1,), held_out_segment=2, training_count=4,
            held_out_count=3, all_metrics=metrics, nonduplicate_metrics=metrics,
        )
        from shadowplayer_worker.perception.visual_evaluation import SourceActionMetrics

        result.source_metrics = (SourceActionMetrics("mouse", 3, 2, 1, 1, 0.5),)
        result.nonduplicate_source_metrics = (SourceActionMetrics("keyboard", 0, 0, 0, 0, 0.0),)
        summary = scope_module.format_visual_evaluation(result)
        self.assertIn("Mouse manual marking", summary)
        self.assertIn("Action coverage 2/3 (66.7%)", summary)
        self.assertIn("Keyboard", summary)
        self.assertIn("Action coverage Not applicable", summary)
        self.assertIn("Combined action coverage", summary)
        self.assertIn("1/2 (50.0%)", summary)
        self.assertIn("Correct across taught examples 1/2 (50.0%)", summary)
        self.assertIn("1/1 (100.0%)", summary)
        self.assertIn("Not applicable", summary)
        self.assertIn("Untaught labels 1", summary)

class TeachTimingNavigationTests(unittest.TestCase):
    def test_first_difference_uses_current_window_and_rejects_stale_callbacks(self):
        source = Path(scope_module.__file__).read_text(encoding="utf-8")
        function = next(
            node for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.FunctionDef) and node.name == "locate_teach_timing_deviation"
        )
        event = SimpleNamespace(
            status="missed", demonstration_row=4, prediction_row=5,
            demonstration_time=0.06, prediction_time=0.08, offset_seconds=0.02,
            kind="leave_zero", before=0, after=1, wrong_direction=False,
        )
        window = object()
        tree, status = Mock(), Mock()
        tree.selection.return_value = ()
        job = {
            "window": window, "phase": "ready", "tree": tree, "status": status,
            "comparison": SimpleNamespace(timing=(
                SimpleNamespace(events=(event,), model_status="ready", comparable_pairs=2),
            ) * 3),
        }
        env = {
            "teach_round_comparison_job": job,
            "teach_round_comparison_job_is_current": lambda item: item is job,
            "format_teach_timing_event": scope_module.format_teach_timing_event,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), "<timing callback>", "exec"), env)
        locate = env["locate_teach_timing_deviation"]
        self.assertFalse(locate(object(), 0))
        self.assertFalse(locate(window, -1))
        tree.assert_not_called()
        self.assertTrue(locate(window, 0))
        tree.selection_set.assert_called_once_with("teach-comparison-4")
        tree.see.assert_called_once_with("teach-comparison-4")
        self.assertIn("0.020s late", status.configure.call_args.kwargs["text"])
        early_unknown = SimpleNamespace(
            status="unknown", demonstration_row=2, prediction_row=None,
            demonstration_time=0.02, prediction_time=None, offset_seconds=None,
            kind="leave_zero", before=0, after=1, wrong_direction=False,
        )
        job["comparison"] = SimpleNamespace(timing=(
            SimpleNamespace(events=(early_unknown, event), model_status="ready", comparable_pairs=2),
        ) * 3)
        self.assertTrue(locate(window, 0))
        tree.selection_set.assert_called_with("teach-comparison-4")
        job["comparison"] = SimpleNamespace(timing=(
            SimpleNamespace(events=(early_unknown,), model_status="ready", comparable_pairs=0),
        ) * 3)
        self.assertTrue(locate(window, 0))
        tree.selection_set.assert_called_with("teach-comparison-2")
        self.assertIn("No comparable", status.configure.call_args.kwargs["text"])
        exact = SimpleNamespace(status="exact")
        job["comparison"] = SimpleNamespace(timing=(
            SimpleNamespace(events=(exact, early_unknown), model_status="ready", comparable_pairs=1),
        ) * 3)
        self.assertTrue(locate(window, 0))
        tree.selection_set.assert_called_with("teach-comparison-2")
        cross = SimpleNamespace(**vars(early_unknown), different_transition=True)
        text = scope_module.format_teach_timing_event(cross)
        self.assertIn("different transition types", text)
        self.assertNotIn("opposite direction", text)
        job["comparison"] = SimpleNamespace(timing=(
            SimpleNamespace(events=(early_unknown, event), model_status="ready", comparable_pairs=2),
        ) * 3)
        for model_status, pairs, message in (
            ("unavailable", 0, "unavailable"),
            ("ready", 0, "No comparable"),
            ("ready", 2, "No timing difference"),
        ):
            job["comparison"] = SimpleNamespace(timing=(
                SimpleNamespace(events=(), model_status=model_status, comparable_pairs=pairs),
            ) * 3)
            self.assertFalse(locate(window, 0))
            self.assertIn(message, status.configure.call_args.kwargs["text"])
        unknown = SimpleNamespace(
            status="unknown", demonstration_row=3, prediction_row=None,
            demonstration_time=0.04, prediction_time=None, offset_seconds=None,
            kind="reverse", before=1, after=-1, wrong_direction=False,
        )
        job["comparison"] = SimpleNamespace(timing=(
            SimpleNamespace(events=(unknown,), model_status="unavailable", comparable_pairs=0),
        ) * 3)
        self.assertTrue(locate(window, 0))
        tree.selection_set.assert_called_with("teach-comparison-3")
        self.assertIn("unavailable", status.configure.call_args.kwargs["text"])
        self.assertIn("unknown", status.configure.call_args.kwargs["text"])
        tree.reset_mock()
        env["teach_round_comparison_job_is_current"] = lambda _item: False
        self.assertFalse(locate(window, 0))
        tree.selection_set.assert_not_called()
        env["teach_round_comparison_job"] = None
        self.assertFalse(locate(window, 0))


class OneDirectionActionCallbackTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01
    def test_scope_check_updates_direction_controls_once_at_frame_expiry(self):
        from shadowplayer_worker.app.window_action_ui import KeyboardDirectionSuggestion, OneDirectionActionPanel
        from shadowplayer_worker.devices.window_action import (
            Direction, MAX_CAPTURE_AGE_SECONDS, OutcomeCode, WindowActionContext,
            WindowActionGate, WindowIdentitySnapshot,
        )

        source = inspect.getsource(scope_module.main)
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"check", "update_one_direction_controls"}
        callbacks = [node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in callbacks}, names)
        code = compile(ast.Module(body=callbacks, type_ignores=[]), "<direction expiry callbacks>", "exec")

        class Button:
            def __init__(self):
                self.disabled = True
                self.writes = []

            def instate(self, spec):
                if spec != ("!disabled",):
                    raise AssertionError("Unexpected ttk state check")
                return not self.disabled

            def configure(self, *, state):
                self.disabled = state == "disabled"
                self.writes.append(state)

        bounds = (0, 0, 800, 600)
        geometry = make_window_geometry(
            (480, 300), (100, 100), (580, 400), 96, 1, bounds,
            (MonitorGeometry(1, bounds, True),),
        )
        target = WindowIdentitySnapshot(
            300, 200, 201, "Synthetic window", "SyntheticWindow", (480, 300), geometry,
        )
        self.assertEqual(MAX_CAPTURE_AGE_SECONDS, 10.0)
        captured_at = 10.0
        expires_at = captured_at + 10.0
        suggestion = KeyboardDirectionSuggestion("supported", "keyboard", "supported", 2, -1, object())

        for scenario in ("ready", "pending", "ungranted", "display"):
            with self.subTest(scenario=scenario):
                selected_window = scenario in ("ready", "pending")
                scope_mode = "selected_window" if selected_window else None
                if scenario == "display":
                    scope_mode = "one_shot_region"
                clock = Mock(return_value=expires_at - 0.001)
                adapter = Mock()
                panel = OneDirectionActionPanel(
                    WindowActionGate(clock=clock), adapter,
                    context_provider=lambda direction: WindowActionContext(
                        target, 100, (0, 0, 480, 300), (), 4, 12, direction, captured_at,
                    ) if selected_window else None,
                    keyboard_suggestion_provider=lambda: suggestion if selected_window else None,
                    revoke_capabilities=Mock(return_value=True),
                    clear_observation=Mock(return_value=True),
                )
                manual = {direction.value.title(): Button() for direction in Direction}
                keyboard = Button()
                buttons = (*manual.values(), keyboard)
                status = Mock()
                namespace = {
                    "active_page": "monitor",
                    "preview_running": False,
                    "visual_scope_mode": scope_mode,
                    "target": target if selected_window else None,
                    "frame": object() if selected_window or scenario == "display" else None,
                    "source_label": "Synthetic source",
                    "visual_frame_captured_at_monotonic": captured_at if scope_mode else None,
                    "one_direction_action_panel": panel,
                    "one_direction_buttons": manual,
                    "one_direction_keyboard_button": keyboard,
                    "one_direction_status": status,
                    "MAX_CAPTURE_AGE_SECONDS": MAX_CAPTURE_AGE_SECONDS,
                    "monotonic": clock,
                    "_current_visual_source_is_current": Mock(return_value=True),
                    "check_location_preview": Mock(),
                    "sync_located_action_review": Mock(),
                    "frame_search_picker": None,
                    "clear": Mock(),
                }
                exec(code, namespace)
                namespace["update_one_direction_controls"]()
                self.assertTrue(all(button.disabled != selected_window for button in buttons))
                if scenario == "pending":
                    prompt = panel.prepare_keyboard_suggestion()
                    self.assertIsNotNone(prompt)
                    self.assertEqual(prompt.default_button, "Cancel")

                status.reset_mock()
                for button in buttons:
                    button.writes.clear()
                namespace["check"]()
                status.set.assert_not_called()
                self.assertTrue(all(button.writes == [] for button in buttons))

                clock.return_value = expires_at
                namespace["check"]()
                self.assertTrue(all(button.disabled for button in buttons))
                expected_writes = ["disabled"] if selected_window else []
                self.assertTrue(all(button.writes == expected_writes for button in buttons))
                if scenario == "ready":
                    status.set.assert_called_once_with("Pause a current authorized frame before choosing a direction.")
                else:
                    status.set.assert_not_called()

                clock.return_value = expires_at + 0.25
                namespace["check"]()
                self.assertTrue(all(button.writes == expected_writes for button in buttons))
                self.assertEqual(status.set.call_count, 1 if scenario == "ready" else 0)
                if scenario == "pending":
                    self.assertEqual(panel.confirm(prompt, True).code, OutcomeCode.EXPIRED)
                adapter._request_target_foreground.assert_not_called()
                adapter._post_direction.assert_not_called()

    def test_panel_result_messages_survive_button_refresh(self):
        source = inspect.getsource(scope_module.main)
        main = next(node for node in ast.parse(source).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {"refresh_monitor_presentation", "update_monitor_buttons", "prepare_selected_window_direction"}
        callbacks = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(callbacks), names)

        for outcome, accepted, expected in (
                ("success", True, "Direction was confirmed."),
                ("queued", True, "Direction queued for one attempt."),
                ("uncertain", True, "The selected-window state is uncertain. No direction was sent."),
                ("cancel", False, "Direction choice cancelled."),
                ("reject", True, "The selected window is no longer current. No direction was sent."),
                ("dialog-error", None, "The confirmation dialog failed. No direction was sent.")):
            with self.subTest(outcome=outcome):
                visible_messages = []

                class Panel:
                    last_message = ""

                    def prepare_manual(self, _direction):
                        return SimpleNamespace(confirmation_text="Confirm one direction.")

                    def confirm(self, _prompt, _was_confirmed):
                        self.last_message = expected

                    def cancel(self, _prompt):
                        self.last_message = expected

                    def state(self):
                        return SimpleNamespace(
                            pending=False, manual_directions=(),
                            suggestion_enabled=False, hint="Direction is ready.",
                        )

                panel = Panel()

                dialog_calls = []

                def askokcancel(*_args, **_kwargs):
                    dialog_calls.append(_kwargs)
                    if outcome == "dialog-error":
                        raise RuntimeError("synthetic dialog failure")
                    return accepted

                def show_direction_message(message=None):
                    visible_messages.append(
                        panel.state().hint if message is None else message
                    )

                messagebox = SimpleNamespace(CANCEL=object(), askokcancel=askokcancel)
                namespace = {
                    "one_direction_action_panel": panel,
                    "target": object(),
                    "frame": object(),
                    "preview_running": False,
                    "preview_start_button": Mock(),
                    "preview_pause_button": Mock(),
                    "preview_stop_button": Mock(),
                    "live_badge": SimpleNamespace(set=Mock()),
                    "update_screen_review_controls": Mock(),
                    "update_local_change_controls": Mock(),
                    "update_bar_measurement_controls": Mock(),
                    "update_one_direction_controls": show_direction_message,
                    "update_mouse_record_controls": Mock(),
                    "picker": SimpleNamespace(current=lambda: -1),
                    "items": (), "visual_scope_mode": "selected_window",
                    "monitor_capture_recovery": [None],
                    "language": SimpleNamespace(current=lambda: "en-US"),
                    "monitor_ui": monitor_ui,
                    "monitor_guide": SimpleNamespace(update=Mock()),
                    "monitor_tools": SimpleNamespace(refresh=Mock()),
                    "Direction": lambda value: value,
                    "messagebox": messagebox,
                    "root": object(),
                }
                module = ast.Module(body=[
                    callbacks["refresh_monitor_presentation"],
                    callbacks["update_monitor_buttons"],
                    callbacks["prepare_selected_window_direction"],
                ], type_ignores=[])
                exec(compile(module, "<one direction callbacks>", "exec"), namespace)
                namespace["prepare_selected_window_direction"]("left")

                self.assertEqual(visible_messages[-1], expected)
                self.assertEqual(visible_messages,
                                 ["Direction is ready.", expected])
                self.assertEqual(dialog_calls[0]["default"], messagebox.CANCEL)
                namespace["live_badge"].set.assert_called_with(
                    monitor_ui.text("badge_paused", "en-US"),
                )
                namespace["monitor_guide"].update.assert_called_with(
                    "en-US", mode="selected_window", running=False, retained=True,
                    has_windows=False, selected=False, recovery=None,
                )
                namespace["monitor_tools"].refresh.assert_called_with("en-US")


# Keyboard_07 callback regressions. OpenAI-Codex_SourceCode02.
class VisualKeyboardInputCallbackTests(unittest.TestCase):
    """Exercise Game Monitor keyboard callbacks with real alignment and synthetic frames."""

    def _fixture(self, *, scope_mode="one_shot_region"):
        import math
        from shadowplayer_worker.teaching.visual_teaching_session import validate_confirmed_label

        names = (
            "clear_visual_alignment", "begin_visual_alignment",
            "visual_alignment_scope", "bind_visual_alignment_frame",
            "_visual_keyboard_value", "visual_key_press", "visual_key_release",
            "visual_canvas_focus_in", "visual_canvas_focus_out",
            "visual_keyboard_focus_is_ready", "focus_visual_keyboard_preview",
            "update_mouse_record_controls",
            "capture_visual_example",
        )
        tree = ast.parse(inspect.getsource(scope_module.main))
        main = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        callbacks = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name in names
        }
        self.assertEqual(set(callbacks), set(names))

        class LiftNonlocals(ast.NodeTransformer):
            def visit_Nonlocal(self, node):
                return ast.copy_location(ast.Global(names=list(node.names)), node)

        module = ast.Module(
            body=[callbacks[name] for name in names], type_ignores=[],
        )
        module = LiftNonlocals().visit(module)
        ast.fix_missing_locations(module)

        project = VisualTeachingProject()
        project.select_region((80, 60), (4, 4, 76, 56))
        project.start(
            scope_mode=scope_mode, source_generation=1,
            selected_inputs=("keyboard",), scope_authorized=True,
            explicit_teach_consent=True, focused=True,
        )
        clock = [1.010]
        consent = [True]
        current = [True]
        strength_value = [0]
        strength_var = SimpleNamespace(
            get=lambda: strength_value[0],
            set=lambda value: strength_value.__setitem__(0, value),
        )

        class FakeButton:
            def __init__(self):
                self.state = "disabled"
                self.calls = []

            def configure(self, **values):
                self.calls.append(dict(values))
                if "state" in values:
                    self.state = values["state"]

            def cget(self, name):
                if name == "state":
                    return self.state
                raise AssertionError("Unexpected button option")

        class FakeRoot:
            def __init__(self):
                self.focused = None

            def focus_get(self):
                return self.focused

        class FakeCanvas:
            def __init__(self, root):
                self.root = root
                self.focus_calls = 0

            def focus_set(self):
                self.focus_calls += 1
                self.root.focused = self

        root = FakeRoot()
        canvas = FakeCanvas(root)
        focus_button = FakeButton()
        frame = Image.new("RGB", (80, 60), "blue")
        frame.putdata([
            (240, 210, 150) if (x // 8 + y // 8) % 2 else (20, 35, 60)
            for y in range(60) for x in range(80)
        ])
        self.addCleanup(frame.close)
        state = dict(
            visual_project=project, visual_alignment_context=None,
            visual_scope_generation=1, visual_scope_mode=scope_mode,
            visual_scope_time_origin=1.0, visual_frame_id=1,
            visual_frame_captured_at_ms=10,
            visual_frame_ledger=None,
            visual_region_frame_id=(1 if scope_mode == "one_shot_region" else None),
            visual_keyboard_focus=False, visual_pressed_keys=set(),
            active_page="monitor",
            visual_teach_consent=SimpleNamespace(get=lambda: consent[0]),
            vision_masks=(), visual_label_text=SimpleNamespace(get=lambda: "keyboard target"),
            frame=frame, target=None, source_rect=(0, 0, 80, 60),
            source_size=(80, 60), canvas=canvas, root=root, tk=SimpleNamespace(TclError=RuntimeError),
            visual_keyboard_focus_button=focus_button,
            visual_record_button=FakeButton(),
            visual_mouse_left_button=FakeButton(),
            visual_mouse_stop_button=FakeButton(),
            visual_mouse_right_button=FakeButton(),
            visual_mouse_strength_var=strength_var,
            visual_mouse_strength_scale=FakeButton(),
            visual_mouse_strength_button=FakeButton(),
            visual_mouse_click_binding=None,
            visual_mouse_click_button=None,
            cancel_visual_mouse_click=Mock(),
            visual_project_status=Mock(), visual_region_status=Mock(), status=Mock(),
            _VISUAL_KEYBOARD_RECORDING_HINT=scope_module._VISUAL_KEYBOARD_RECORDING_HINT,
            _VISUAL_KEYBOARD_RECORDING_STATUS=scope_module._VISUAL_KEYBOARD_RECORDING_STATUS,
            visual_controller_session=None,
            _visual_enabled_sources=lambda: frozenset(("keyboard",)),
            _visual_action_source_token=lambda: "keyboard",
            _visual_scope_is_current=lambda: current[0],
            _visual_scope_or_clear=lambda **_kwargs: current[0],
            monotonic=lambda: clock[0], isfinite=math.isfinite,
            relative_capture_milliseconds=scope_module.relative_capture_milliseconds,
            _contains_configured_secret=lambda *_args: False,
            current_configured_secrets=lambda: (),
            validate_confirmed_label=validate_confirmed_label,
            stop_active_teach_supplement=lambda *_args: True,
            stop_visual_teaching=Mock(), clear_visual_prediction=Mock(),
            invalidate_teach_round_state=Mock(), render_visual_examples=Mock(),
        )
        exec(compile(module, "<synthetic Game Monitor keyboard callbacks>", "exec"), state)
        for callback_name in names:
            self.assertTrue(callable(state[callback_name]), callback_name)
        fixture = SimpleNamespace(
            project=project, state=state, callbacks={name: state[name] for name in names},
            clock=clock, consent=consent, current=current, canvas=canvas,
            focus_button=focus_button, strength_value=strength_value, strength_var=strength_var,
        )
        self.assertTrue(fixture.callbacks["begin_visual_alignment"]("keyboard"))
        self.assertTrue(fixture.callbacks["bind_visual_alignment_frame"]())
        return fixture

    @staticmethod
    def _key(name):
        return SimpleNamespace(keysym=name)

    def _advance_frame(self, fixture, frame_id):
        frame = Image.new("RGB", (80, 60), "blue")
        frame.putdata([
            (240, 210, 150) if (x // 8 + y // 8) % 2 else (20, 35, 60)
            for y in range(60) for x in range(80)
        ])
        self.addCleanup(frame.close)
        fixture.state["frame"] = frame
        fixture.state["visual_frame_id"] = frame_id
        fixture.state["visual_frame_captured_at_ms"] = frame_id * 10
        fixture.clock[0] = 1.0 + frame_id / 100.0
        self.assertTrue(fixture.callbacks["bind_visual_alignment_frame"]())

    def test_record_shown_example_waits_for_new_selected_window_frame_and_respects_revocation(self):
        # OpenAI-Codex_SourceCode05
        from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingFrameLedger

        fixture = self._fixture(scope_mode="selected_window")
        fixture.state["visual_frame_ledger"] = VisualTeachingFrameLedger()
        record = fixture.callbacks["capture_visual_example"]
        buttons = fixture.callbacks["update_mouse_record_controls"]
        button = fixture.state["visual_record_button"]
        context = fixture.state["visual_alignment_context"]
        buttons()
        self.assertEqual(button.state, "normal")

        record()
        self.assertEqual(len(fixture.project.examples), 1)
        first = fixture.project.examples
        self.assertEqual(button.state, "disabled")
        record()
        self.assertIs(fixture.project.examples, first)
        self.assertIn("Wait for a new frame", fixture.state["status"].set.call_args.args[0])
        self.assertIs(fixture.state["visual_alignment_context"], context)
        self.assertTrue(fixture.project.action_alignment.owns(context["ticket"]))
        self.assertEqual(fixture.project.recorder.state, "recording")
        self.assertTrue(fixture.consent[0])
        fixture.state["stop_visual_teaching"].assert_not_called()
        fixture.state["invalidate_teach_round_state"].assert_called_once()

        self._advance_frame(fixture, 2)
        buttons()
        self.assertEqual(button.state, "normal")
        record()
        self.assertEqual(len(fixture.project.examples), 2)
        self.assertEqual(button.state, "disabled")

        self._advance_frame(fixture, 3)
        fixture.consent[0] = False
        buttons()
        self.assertEqual(button.state, "disabled")
        record()
        self.assertEqual(len(fixture.project.examples), 2)
        self.assertFalse(fixture.consent[0])
        self.assertEqual(fixture.state["invalidate_teach_round_state"].call_count, 2)

    def test_expired_recorded_frame_still_takes_the_existing_permission_failure_path(self):
        from shadowplayer_worker.teaching.visual_teaching_session import MAX_ALIGNED_FRAME_AGE_MS

        fixture = self._fixture(scope_mode="selected_window")
        record = fixture.callbacks["capture_visual_example"]
        record()
        self.assertEqual(len(fixture.project.examples), 1)
        fixture.clock[0] += (MAX_ALIGNED_FRAME_AGE_MS + 2) / 1000
        record()
        self.assertEqual(len(fixture.project.examples), 1)
        fixture.state["stop_visual_teaching"].assert_called_once_with(
            "The region or frame permission was invalidated; select it again.",
        )

    def test_direction_started_after_displayed_frame_is_recorded_only_on_next_frame(self):
        fixture = self._fixture(scope_mode="selected_window")
        fixture.callbacks["visual_canvas_focus_in"]()
        fixture.clock[0] = 1.015
        fixture.callbacks["visual_key_press"](self._key("Right"))
        fixture.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual(
            (fixture.project.examples[0].action,
             fixture.project.examples[0].input_source),
            (None, "no_action"),
        )

        fixture.callbacks["visual_key_release"](self._key("Return"))
        self.assertIn("Right", fixture.state["visual_pressed_keys"])
        self._advance_frame(fixture, 2)
        fixture.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(fixture.project.examples), 2)
        self.assertEqual(
            (fixture.project.examples[1].action,
             fixture.project.examples[1].input_source),
            (1.0, "keyboard"),
        )

    def test_non_direction_release_preserves_mark_but_direction_release_clears_it(self):
        preserved = self._fixture()
        preserved.callbacks["visual_canvas_focus_in"]()
        preserved.callbacks["visual_key_press"](self._key("Right"))
        preserved.callbacks["visual_key_release"](self._key("Shift_L"))
        preserved.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(preserved.project.examples), 1)
        self.assertEqual(
            (preserved.project.examples[0].action,
             preserved.project.examples[0].input_source),
            (1.0, "keyboard"),
        )

        released = self._fixture()
        released.callbacks["visual_canvas_focus_in"]()
        released.callbacks["visual_key_press"](self._key("Left"))
        released.callbacks["visual_key_release"](self._key("Left"))
        released.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(released.project.examples), 1)
        self.assertIsNone(released.project.examples[0].action)
        self.assertEqual(released.project.examples[0].input_source, "no_action")

    def test_ascii_ad_case_changes_and_neutral_zero_are_recorded_exactly(self):
        for key, expected in (("a", -1.0), ("A", -1.0), ("d", 1.0), ("D", 1.0)):
            with self.subTest(key=key):
                fixture = self._fixture()
                fixture.callbacks["visual_canvas_focus_in"]()
                fixture.callbacks["visual_key_press"](self._key(key))
                fixture.callbacks["visual_key_press"](self._key("Return"))
                self.assertEqual(len(fixture.project.examples), 1)
                row = fixture.project.examples[0]
                self.assertEqual((row.action, row.input_source), (expected, "keyboard"))
                self.assertIs(type(row.action), float)

        for pressed_key, released_key in (("A", "a"), ("a", "A"),
                                          ("D", "d"), ("d", "D")):
            with self.subTest(pressed_key=pressed_key, released_key=released_key):
                case_changed = self._fixture()
                case_changed.callbacks["visual_canvas_focus_in"]()
                case_changed.callbacks["visual_key_press"](self._key(pressed_key))
                case_changed.callbacks["visual_key_release"](self._key(released_key))
                case_changed.callbacks["visual_key_press"](self._key("Return"))
                self.assertEqual(len(case_changed.project.examples), 1)
                self.assertIsNone(case_changed.project.examples[0].action)
                self.assertEqual(case_changed.project.examples[0].input_source, "no_action")

        neutral = self._fixture()
        neutral.callbacks["visual_canvas_focus_in"]()
        neutral.callbacks["visual_key_press"](self._key("space"))
        neutral.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(neutral.project.examples), 1)
        self.assertEqual((neutral.project.examples[0].action,
                          neutral.project.examples[0].input_source), (0.0, "keyboard"))
        self.assertIs(type(neutral.project.examples[0].action), float)

    def test_enter_autorepeat_and_overlapping_aliases_record_once_until_all_released(self):
        fixture = self._fixture(scope_mode="selected_window")
        fixture.callbacks["visual_canvas_focus_in"]()
        fixture.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual(fixture.state["visual_project_status"].set.call_count, 1)

        self._advance_frame(fixture, 2)
        self.assertEqual(fixture.state["visual_project_status"].set.call_count, 1)
        fixture.callbacks["visual_key_press"](self._key("Return"))
        fixture.callbacks["visual_key_press"](self._key("KP_Enter"))
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual(fixture.state["visual_project_status"].set.call_count, 1)

        fixture.callbacks["visual_key_release"](self._key("Return"))
        self._advance_frame(fixture, 3)
        fixture.callbacks["visual_key_press"](self._key("KP_Enter"))
        self.assertEqual(len(fixture.project.examples), 1)
        self.assertEqual(fixture.state["visual_project_status"].set.call_count, 1)

        fixture.callbacks["visual_key_release"](self._key("KP_Enter"))
        self._advance_frame(fixture, 4)
        fixture.callbacks["visual_key_press"](self._key("KP_Enter"))
        self.assertEqual(len(fixture.project.examples), 2)
        self.assertEqual(fixture.state["visual_project_status"].set.call_count, 2)
        self.assertEqual(
            tuple(row.input_source for row in fixture.project.examples),
            ("no_action", "no_action"),
        )

    def test_record_shown_example_after_focus_loss_still_records_a_label(self):
        # OpenAI-Codex_SourceCode03
        fixture = self._fixture()
        self.assertTrue(fixture.callbacks["focus_visual_keyboard_preview"]())
        self.assertIn("Press Enter while holding the key", fixture.state["status"].set.call_args.args[0])
        fixture.callbacks["visual_key_press"](self._key("Right"))
        fixture.callbacks["visual_canvas_focus_out"]()
        fixture.callbacks["capture_visual_example"]()

        self.assertEqual(len(fixture.project.examples), 1)
        row = fixture.project.examples[0]
        self.assertEqual(row.confirmed_label, "keyboard target")
        self.assertIsNone(row.action)
        self.assertEqual(row.input_source, "no_action")

    def test_focus_button_requires_current_consent_and_focus_loss_clears_pending_input(self):
        valid = self._fixture(scope_mode="selected_window")
        valid.callbacks["update_mouse_record_controls"]()
        self.assertEqual(valid.focus_button.state, "normal")
        valid.callbacks["focus_visual_keyboard_preview"]()
        self.assertEqual(valid.canvas.focus_calls, 1)
        self.assertTrue(valid.state["visual_keyboard_focus"])
        self.assertEqual(valid.state["visual_pressed_keys"], set())
        self.assertEqual(len(valid.project.examples), 0)
        valid.callbacks["visual_canvas_focus_in"]()
        self.assertTrue(valid.state["visual_keyboard_focus"])
        valid.callbacks["visual_key_press"](self._key("Right"))
        valid.callbacks["visual_canvas_focus_out"]()
        self.assertFalse(valid.state["visual_keyboard_focus"])
        self.assertEqual(valid.state["visual_pressed_keys"], set())
        valid.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(valid.project.examples), 0)
        valid.callbacks["visual_canvas_focus_in"]()
        valid.callbacks["visual_key_press"](self._key("Return"))
        self.assertEqual(len(valid.project.examples), 1)
        valid.strength_var.set(65)
        valid.callbacks["clear_visual_alignment"]()
        self.assertEqual(valid.strength_var.get(), 0)
        self.assertEqual(
            valid.state["visual_project_status"].set.call_args.args[0],
            "Keyboard recording active · 1 reviewed example(s) retained. "
            "Press Enter while holding the direction key in the focused preview. "
            "After leaving the preview, Record shown example can still save the label without a direction.",
        )
        self.assertIsNone(valid.project.examples[0].action)
        self.assertEqual(valid.project.examples[0].input_source, "no_action")

        refused = self._fixture(scope_mode="selected_window")
        def deny_focus():
            refused.canvas.focus_calls += 1
            refused.state["root"].focused = object()
        refused.canvas.focus_set = deny_focus
        self.assertFalse(refused.callbacks["focus_visual_keyboard_preview"]())
        self.assertFalse(refused.state["visual_keyboard_focus"])
        self.assertEqual(refused.canvas.focus_calls, 1)
        self.assertEqual(len(refused.project.examples), 0)
        stale = self._fixture()
        stale.current[0] = False
        stale.callbacks["update_mouse_record_controls"]()
        self.assertEqual(stale.focus_button.state, "disabled")
        stale.callbacks["focus_visual_keyboard_preview"]()
        self.assertEqual(stale.canvas.focus_calls, 0)
        self.assertEqual(len(stale.project.examples), 0)

        revoked = self._fixture()
        revoked.consent[0] = False
        revoked.callbacks["update_mouse_record_controls"]()
        self.assertEqual(revoked.focus_button.state, "disabled")
        revoked.callbacks["focus_visual_keyboard_preview"]()
        revoked.callbacks["visual_key_press"](self._key("Right"))
        self.assertEqual(revoked.canvas.focus_calls, 0)
        self.assertEqual(len(revoked.project.examples), 0)

    def test_application_focus_loss_resets_unconfirmed_mouse_strength(self):
        tree = ast.parse(inspect.getsource(scope_module.main))
        main = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        callback = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name == "handle_focus_loss"
        )
        root = object()
        value = [65]
        namespace = {
            "root": root,
            "signal_analysis_job": None,
            "cancel_visual_mouse_click": Mock(),
            "visual_mouse_strength_var": SimpleNamespace(
                set=lambda new_value: value.__setitem__(0, new_value),
            ),
            "tk": SimpleNamespace(TclError=RuntimeError),
            "practice_run": None,
            "one_direction_focus_handoff": [False],
            "active_page": "monitor",
            "preview_running": False,
            "frame": None,
        }
        exec(compile(ast.Module(body=[callback], type_ignores=[]),
                     "<synthetic application focus callback>", "exec"), namespace)

        namespace["handle_focus_loss"](SimpleNamespace(widget=object()))
        self.assertEqual(value[0], 65)
        namespace["handle_focus_loss"](SimpleNamespace(widget=root))
        namespace["cancel_visual_mouse_click"].assert_called_once_with()
        self.assertEqual(value[0], 0)

    def test_signal_analysis_focus_check_waits_for_idle_and_keeps_job_identity(self):
        # OpenAI-Codex_SourceCode01: exercise the extracted focus callbacks.
        tree = ast.parse(inspect.getsource(scope_module.main))
        names = ("check_signal_analysis_focus", "handle_focus_loss")
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef) and node.name in names}
        self.assertEqual(set(functions), set(names))
        pending, focused = [], [object()]
        root = SimpleNamespace(after_idle=pending.append, focus_displayof=Mock(side_effect=lambda: focused[0]))
        first, second, third = object(), object(), object()
        namespace = {
            "root": root,
            "signal_analysis_job": first,
            "_signal_analysis_focus_is_current": scope_module._signal_analysis_focus_is_current,
            "practice_run": None,
            "one_direction_focus_handoff": [False],
            "active_page": "monitor",
            "preview_running": False,
            "frame": None,
        }
        cancel = Mock(side_effect=lambda: namespace.__setitem__("signal_analysis_job", None))
        namespace["cancel_signal_analysis"] = cancel
        exec(compile(ast.Module(body=[functions[name] for name in names], type_ignores=[]),
                     "<synthetic signal focus callbacks>", "exec"), namespace)
        on_focus = namespace["handle_focus_loss"]
        event = SimpleNamespace(widget=object())
        on_focus(event)
        root.focus_displayof.assert_not_called()
        cancel.assert_not_called()
        self.assertEqual(len(pending), 1)
        pending.pop(0)()
        root.focus_displayof.assert_called_once_with()
        cancel.assert_not_called()
        self.assertIs(namespace["signal_analysis_job"], first)

        focused[0] = None
        on_focus(event)
        cancel.assert_not_called()
        pending.pop(0)()
        cancel.assert_called_once_with()
        self.assertIsNone(namespace["signal_analysis_job"])

        cancel.reset_mock()
        namespace["signal_analysis_job"] = second
        on_focus(event)
        namespace["signal_analysis_job"] = third
        pending.pop(0)()
        cancel.assert_not_called()
        self.assertIs(namespace["signal_analysis_job"], third)

class HistoricalPreSendFailureClassificationTests(unittest.TestCase):
    def test_stale_worker_preflight_has_its_own_failure_code(self):
        tree = ast.parse(inspect.getsource(scope_module))
        request_once = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "request_once"
            and any(
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == "worker_request_is_current"
                for child in ast.walk(node)
            )
        ]
        self.assertEqual(len(request_once), 1)
        stale_branch = next(
            node for node in ast.walk(request_once[0])
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Call)
            and isinstance(node.test.operand.func, ast.Name)
            and node.test.operand.func.id == "worker_request_is_current"
        )
        raised = stale_branch.body[0]
        self.assertIsInstance(raised, ast.Raise)
        failure = raised.exc.args[0]
        self.assertIsInstance(failure, ast.Attribute)
        self.assertEqual(failure.attr, "PRE_SEND_STALE")
        request_names = {
            node.attr for node in ast.walk(request_once[0])
            if isinstance(node, ast.Attribute)
        }
        self.assertNotIn("PRE_SEND_INVALID", request_names)
        names = {
            node.attr for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
        }
        self.assertIn("PRE_SEND_WAIT_LIMIT", names)
        self.assertIn("CANCELLED_OR_BUSY", names)


class HistoricalPairedComparisonDisplayCallbackTests(unittest.TestCase):
    def _callbacks(self, formatter, *, confirm_export=True):
        import textwrap

        source_path = Path(scope_module.__file__)
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef)}
        poll = functions["_poll_historical_comparison"]
        export = functions["export_historical_comparison"]

        class Value:
            def __init__(self, value=None):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        class NoExistingPath:
            def __init__(self, _value):
                pass

            def exists(self):
                return False

        package_data = b"synthetic comparison package"
        preview = SimpleNamespace(
            data=package_data,
            sha256=hashlib.sha256(package_data).hexdigest(),
            size_bytes=len(package_data),
        )
        preview_text = (
            f"Package size: {preview.size_bytes} bytes; SHA-256 {preview.sha256}; "
            "all comparison entries and content scope are shown."
        )
        result = SimpleNamespace(dataset=object())
        confirmation = [confirm_export]
        language_code = ["en-US"]
        change_selection_on_path = [False]
        change_selection_on_confirm = [False]
        prompt_messages = []
        prompt_options = []
        writes = []

        wrapper = textwrap.dedent("""
            def build():
                historical_review_generation = 7
                historical_review_busy = True
                historical_review_busy_kind = 'comparison'
                historical_review_after = 'comparison-poll'
                historical_review_plan = plan
                historical_review_suggestion = suggestion
                historical_comparison_result = None
                historical_suggestion_adopted = False
                historical_review_status = Value()
                historical_suggestion_text = Value(
                    'Original manual direction: left. Local suggestion: right.'
                )
                comparison_status_hint = Value()
                selected_current = [True]
                binding_current = [True]
                root = object()

                def translate(text):
                    return language_code[0] + '::' + text

                language = SimpleNamespace(text=translate)

                def _selected_historical_row_is_current(current_plan):
                    return current_plan is historical_review_plan and selected_current[0]

                def historical_binding_is_current():
                    return binding_current[0]

                def choose_path(**_kwargs):
                    if change_selection_on_path[0]:
                        selected_current[0] = False
                    return 'synthetic.spcompare.json'

                def confirm(_title, message, parent=None, **options):
                    prompt_messages.append(message)
                    prompt_options.append(options)
                    if change_selection_on_confirm[0]:
                        selected_current[0] = False
                    return confirmation[0]

                filedialog = SimpleNamespace(asksaveasfilename=choose_path)
                messagebox = SimpleNamespace(askokcancel=confirm)

                def get_state():
                    return {
                        'result': historical_comparison_result,
                        'adopted': historical_suggestion_adopted,
                        'busy': historical_review_busy,
                        'busy_kind': historical_review_busy_kind,
                        'status': historical_review_status.get(),
                        'text': historical_suggestion_text.get(),
                    }
        """)
        wrapper += textwrap.indent(ast.unparse(poll) + "\n\n" + ast.unparse(export), "    ")
        wrapper += (
            "\n    return (_poll_historical_comparison, export_historical_comparison,\n"
            "            get_state, selected_current, language, prompt_messages)\n"
        )

        namespace = {
            "AI_ASSIST_AVAILABLE": True,  # OpenAI-Codex_SourceCode04: isolated legacy AI path.
            "Queue": Queue,
            "Empty": Empty,
            "SimpleNamespace": SimpleNamespace,
            "Value": Value,
            "plan": object(),
            "suggestion": object(),
            "language_code": language_code,
            "change_selection_on_path": change_selection_on_path,
            "change_selection_on_confirm": change_selection_on_confirm,
            "prompt_messages": prompt_messages,
            "prompt_options": prompt_options,
            "confirmation": confirmation,
            "format_historical_comparison": formatter,
            "update_historical_controls": Mock(),
            "update_ai_buttons": Mock(),
            "format_comparison_package_preview": lambda _preview, _summary: preview_text,
            "prepare_comparison_preview": lambda _dataset: preview,
            "summarize_comparison_dataset": lambda _dataset: object(),
            "save_comparison_preview": lambda _preview, path: writes.append(path),
            "verify_exported_bytes": lambda _path, _data: "verified",
            "run_one_export_at_a_time": lambda callback: callback,
            "Path": NoExistingPath,
            "hashlib": hashlib,
            "preview_text": preview_text,
            "preview": preview,
            "writes": writes,
        }
        exec(compile(wrapper, "<historical paired comparison callbacks>", "exec"), namespace)
        poll_callback, export_callback, get_state, selected_current, language, prompts = namespace["build"]()
        return SimpleNamespace(
            poll=poll_callback,
            export=export_callback,
            state=get_state,
            selected_current=selected_current,
            language=language,
            language_code=language_code,
            change_selection_on_path=change_selection_on_path,
            change_selection_on_confirm=change_selection_on_confirm,
            prompts=prompts,
            prompt_options=prompt_options,
            writes=writes,
            result=result,
            plan=namespace["plan"],
            suggestion=namespace["suggestion"],
            preview_text=preview_text,
        )

    def test_current_poll_localizes_report_and_export_preview_avoids_duplicate_report(self):
        reminder = (
            "Reload compares the label-excluded reference with one accepted local annotation "
            "on the same human holdout. The original human-only group is not saved."
        )
        formatter_calls = []

        def format_report(result, *, translate):
            formatter_calls.append((result, translate))
            return translate("Synthetic paired report")

        callbacks = self._callbacks(format_report, confirm_export=True)
        callbacks.language_code[0] = "zh-HK"
        queue = Queue(maxsize=1)
        queue.put_nowait((callbacks.result, None))
        callbacks.poll(7, callbacks.plan, callbacks.suggestion, "private adoption reason", queue)

        state = callbacks.state()
        self.assertIs(state["result"], callbacks.result)
        self.assertTrue(state["adopted"])
        self.assertIn("zh-HK::Synthetic paired report", state["text"])
        self.assertEqual(formatter_calls, [(callbacks.result, callbacks.language.text)])

        callbacks.export()
        self.assertEqual(callbacks.writes, ["synthetic.spcompare.json"])
        self.assertEqual(len(callbacks.prompts), 1)
        confirmation_text = callbacks.prompts[0]
        self.assertIn("zh-HK::" + reminder, confirmation_text)
        self.assertIn(callbacks.preview_text, confirmation_text)
        self.assertNotIn("Synthetic paired report", confirmation_text)
        self.assertEqual(callbacks.prompt_options, [{"default": "cancel"}])
        self.assertNotIn("private adoption reason", state["text"])

    def test_cancelled_or_stale_selection_export_never_writes(self):
        def format_report(_result, *, translate):
            return translate("Paired report")

        cancelled = self._callbacks(format_report, confirm_export=False)
        queue = Queue(maxsize=1)
        queue.put_nowait((cancelled.result, None))
        cancelled.poll(7, cancelled.plan, cancelled.suggestion, "reason", queue)
        cancelled.export()
        self.assertEqual(cancelled.writes, [])
        self.assertEqual(len(cancelled.prompts), 1)

        stale = self._callbacks(format_report, confirm_export=True)
        queue = Queue(maxsize=1)
        queue.put_nowait((stale.result, None))
        stale.poll(7, stale.plan, stale.suggestion, "reason", queue)
        stale.change_selection_on_path[0] = True
        stale.export()
        self.assertEqual(stale.prompts, [])
        self.assertEqual(stale.writes, [])
        self.assertIn("Nothing was exported", stale.state()["status"])

        stale_after_confirm = self._callbacks(format_report, confirm_export=True)
        queue = Queue(maxsize=1)
        queue.put_nowait((stale_after_confirm.result, None))
        stale_after_confirm.poll(
            7, stale_after_confirm.plan, stale_after_confirm.suggestion, "reason", queue,
        )
        stale_after_confirm.change_selection_on_confirm[0] = True
        stale_after_confirm.export()
        self.assertEqual(len(stale_after_confirm.prompts), 1)
        self.assertEqual(stale_after_confirm.writes, [])
        self.assertIn("No file was written", stale_after_confirm.state()["status"])

    def test_formatter_failure_and_old_poll_do_not_leave_exportable_results(self):
        def broken_formatter(_result, *, translate):
            raise RuntimeError("synthetic formatter detail")

        callbacks = self._callbacks(broken_formatter, confirm_export=True)
        queue = Queue(maxsize=1)
        queue.put_nowait((callbacks.result, None))
        callbacks.poll(7, callbacks.plan, callbacks.suggestion, "reason", queue)
        state = callbacks.state()
        self.assertIsNone(state["result"])
        self.assertFalse(state["adopted"])
        self.assertIn("Run a new comparison first", state["status"])
        callbacks.export()
        self.assertEqual(callbacks.prompts, [])
        self.assertEqual(callbacks.writes, [])

        stale = self._callbacks(Mock(), confirm_export=True)
        queue = Queue(maxsize=1)
        queue.put_nowait((stale.result, None))
        before = stale.state()
        stale.poll(6, stale.plan, stale.suggestion, "reason", queue)
        self.assertEqual(stale.state(), before)
        self.assertEqual(queue.qsize(), 1)
        stale.export()
        self.assertEqual(stale.prompts, [])
        self.assertEqual(stale.writes, [])


class PlatformRuntimeFactoryTests(unittest.TestCase):
    def test_windows_runtime_keeps_the_dpi_gate_and_windows_adapter(self):
        api = object()
        adapter = object()
        windows_factory = Mock(return_value=api)
        action_factory = Mock(return_value=adapter)

        runtime = scope_module._create_platform_runtime(
            "win32", True,
            windows_factory=windows_factory,
            windows_action_factory=action_factory,
        )

        self.assertEqual(runtime, (api, adapter, True, True))
        windows_factory.assert_called_once_with()
        action_factory.assert_called_once_with(api)

    def test_failed_linux_action_adapter_is_fail_closed_and_region_button_remains_visible(self):
        api = SimpleNamespace(region_available=Mock(return_value=False))
        action_factory = Mock(side_effect=OSError("synthetic X11 capability unavailable"))

        runtime = scope_module._create_platform_runtime(
            "linux", False,
            windows_factory=Mock(side_effect=AssertionError("Windows factory was selected")),
            windows_action_factory=Mock(),
            linux_factory=Mock(return_value=api),
            linux_action_factory=action_factory,
        )

        self.assertIs(runtime[0], api)
        self.assertIsInstance(runtime[1], scope_module._UnavailableWindowActionAdapter)
        self.assertFalse(runtime[2])
        self.assertFalse(runtime[3])
        self.assertTrue(scope_module._linux_region_button_visible("linux", False))
        self.assertFalse(scope_module._linux_region_button_visible("win32", False))
        self.assertFalse(runtime[1]._application_is_foreground(1))
        self.assertFalse(runtime[1]._post_direction(None, None, True))

    def test_incomplete_linux_action_adapter_is_replaced_with_fail_closed_adapter(self):
        api = SimpleNamespace(region_available=Mock(return_value=True))
        incomplete_adapter = SimpleNamespace(_post_direction=Mock(return_value=True))

        runtime = scope_module._create_platform_runtime(
            "linux", False,
            windows_factory=Mock(side_effect=AssertionError("Windows factory was selected")),
            windows_action_factory=Mock(),
            linux_factory=Mock(return_value=api),
            linux_action_factory=Mock(return_value=incomplete_adapter),
        )

        self.assertIsInstance(runtime[1], scope_module._UnavailableWindowActionAdapter)
        self.assertTrue(runtime[2])
        self.assertFalse(runtime[3])
        self.assertFalse(runtime[1]._post_direction(None, None, True))


class LinuxTkRegistrationDiagnosticTests(unittest.TestCase):
    def test_registration_reasons_preserve_native_gate(self):
        # OpenAI-Codex_SourceCode05
        window = Mock()
        window.title.return_value = "ShadowPlayer"
        window.winfo_class.return_value = "ShadowPlayer"
        window.winfo_ismapped.return_value = 1
        api = Mock()
        api.register_application_window.return_value = True
        adapter = scope_module._RegisteredTkModule(Mock(), api)

        self.assertTrue(adapter.register_tk_window(window, "ShadowPlayer"))
        self.assertEqual(adapter.last_registration_reason, "registered")
        api.register_application_window.assert_called_once_with(window)
        api.reset_mock()

        self.assertFalse(adapter.register_tk_window(window, ""))
        self.assertEqual(adapter.last_registration_reason, "invalid_title")
        self.assertFalse(adapter.register_tk_window(window, "Other"))
        self.assertEqual(adapter.last_registration_reason, "title_mismatch")
        window.winfo_class.return_value = "Other"
        self.assertFalse(adapter.register_tk_window(window, "ShadowPlayer"))
        self.assertEqual(adapter.last_registration_reason, "tk_class_mismatch")
        window.winfo_class.return_value = "ShadowPlayer"
        window.winfo_ismapped.return_value = 0
        with patch.object(adapter, "_wait_for_mapping", return_value=False):
            self.assertFalse(adapter.register_tk_window(window, "ShadowPlayer"))
        self.assertEqual(adapter.last_registration_reason, "map_timeout")
        api.register_application_window.assert_not_called()

        window.winfo_ismapped.return_value = 1
        api.register_application_window.return_value = False
        self.assertFalse(adapter.register_tk_window(window, "ShadowPlayer"))
        self.assertEqual(adapter.last_registration_reason, "native_rejected")
        api.register_application_window.assert_called_once_with(window)
        window.update_idletasks.side_effect = RuntimeError("synthetic")
        self.assertFalse(adapter.register_tk_window(window, "ShadowPlayer"))
        self.assertEqual(adapter.last_registration_reason, "registration_error")


@unittest.skipIf(Image is None, "Image checks require Pillow")
class SelectedAreaFrameSearchTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01: exercise the real Monitor callbacks without a Tk display.
    @classmethod
    def setUpClass(cls):
        main = next(node for node in ast.parse(inspect.getsource(scope_module)).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        names = {
            "_frame_search_selected_region", "_valid_frame_search_region", "_frame_search_live_binding",
            "clear_frame_search", "_finish_frame_search", "start_frame_search",
            "poll_frame_search", "draw_frame_search_result", "update_screen_review_controls",
        }
        callbacks = [node for node in main.body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        if {node.name for node in callbacks} != names:
            raise AssertionError("A Monitor search callback is missing")
        for node in callbacks:
            node.body = [
                ast.copy_location(ast.Global(names=statement.names), statement)
                if isinstance(statement, ast.Nonlocal) else statement
                for statement in node.body
            ]
        cls.callbacks = compile(
            ast.Module(body=callbacks, type_ignores=[]), "<monitor search callbacks>", "exec",
        )

    def fixture(self):
        from shadowplayer_worker.app import visual_frame_search_ui
        from shadowplayer_worker.teaching.visual_teaching import (
            VisualExample, VisualTeachingModel, extract_masked_region_feature,
        )
        from shadowplayer_worker.teaching.visual_teaching_session import (
            select_unmasked_visual_region,
        )

        frame = Image.new("RGB", (160, 120), (24, 24, 24))
        self.addCleanup(frame.close)
        selected_area = select_unmasked_visual_region(frame.size, (48, 32, 104, 88))
        taught_area = select_unmasked_visual_region(frame.size, (24, 24, 88, 88))
        features = []
        for stripe in ((4, 28, 60, 36), (28, 4, 36, 60)):
            with Image.new("RGB", (64, 64), (24, 24, 24)) as sample:
                sample.paste((220, 220, 220), stripe)
                features.append(extract_masked_region_feature(sample, mask_applied=True))
        model = VisualTeachingModel.fit((
            VisualExample(1, features[0], 1, "訊號 α", 0, 1, None,
                          taught_area.normalized_region, "no_action"),
            VisualExample(2, features[0], 1, "訊號 α", 50, 1, None,
                          taught_area.normalized_region, "no_action"),
            VisualExample(3, features[1], 2, "Meter", 0, 2, None,
                          taught_area.normalized_region, "no_action"),
            VisualExample(4, features[1], 2, "Meter", 50, 2, None,
                          taught_area.normalized_region, "no_action"),
        ))
        project = SimpleNamespace(region_selection=selected_area)
        rows = ((1, "Synthetic", project, model, model.examples, taught_area.normalized_region),)
        display_label = "Label 1 · 訊號 α"
        env = dict(vars(scope_module))
        env.update(
            active_page="monitor", preview_running=False, crop_mode=False, mask_mode=False,
            visual_region_mode=False, frame=frame, target=object(), source_label="synthetic",
            photo=SimpleNamespace(width=lambda: 80, height=lambda: 60),
            canvas=Mock(), vision_masks=[(104, 32, 116, 48)],
            _screen_review_is_authorized=Mock(return_value=True),
            _visual_scope_is_current=Mock(return_value=True),
            current_configured_secrets=lambda: (),
            visual_project=project, visual_frame_id=5, visual_region_frame_id=5,
            visual_frame_captured_at_ms=400, visual_scope_generation=7, visual_scope_revision=2,
            frame_search_page_revision=6, frame_search_ui=visual_frame_search_ui,
            frame_search_generation=0, frame_search_token=None, frame_search_after=None,
            frame_search_frame=None, frame_search_selection=None, frame_search_snapshot=None,
            frame_search_picker=None, _close_frame_search_picker=Mock(),
            # OpenAI-Codex_SourceCode01: isolate the action panel in the area-only assertions.
            clear_located_action_review=Mock(), sync_located_action_review=Mock(),
            _frame_search_picker_available=Mock(return_value=True),
            frame_search_project=None, frame_search_model=None, frame_search_label=None,
            frame_search_outcome=None, frame_search_shutdown=False,
            frame_search_label_var=Mock(get=Mock(return_value=display_label)),
            frame_search_label_choices={display_label: (1, "訊號 α")},
            _screen_review_project_rows=lambda: rows,
            screen_review_project_signature=scope_module.screen_review_catalog_signature(rows),
            screen_review_project_tree=Mock(selection=Mock(return_value=("1",))),
            screen_review_plan=None, screen_review_snapshots=(),
            screen_review_result_tree=Mock(get_children=Mock(return_value=())),
            frame_search_coordinator=Mock(busy=False, start=Mock(return_value=11)),
            frame_search_status=Mock(), _cancel_frame_search_after=Mock(),
            _schedule_frame_search_idle=Mock(), _schedule_frame_search_poll=Mock(return_value=True),
            language=SimpleNamespace(text=Mock(side_effect=lambda template: f"Test {template}")),
        )
        for control in ("screen_review_preview_button", "screen_review_consent_check",
                        "screen_review_run_button", "screen_review_clear_button",
                        "frame_search_run_button", "frame_search_area_button",
                        "frame_search_picker_button", "frame_search_cancel_button", "frame_search_clear_button"):
            env[control] = Mock()
        exec(self.callbacks, env)
        env["show"] = env["draw_frame_search_result"]
        return env

    def test_selected_area_uses_original_frame_pixels_and_translates_fixed_templates(self):
        env = self.fixture()
        env["update_screen_review_controls"]()
        env["frame_search_area_button"].configure.assert_called_once_with(state="normal")
        self.assertTrue(env["start_frame_search"](selected_area=True))
        snapshot = env["frame_search_snapshot"]
        area = env["visual_project"].region_selection
        self.assertIs(env["frame_search_selection"], area)
        self.assertEqual(snapshot.search_region, (48, 32, 104, 88))
        self.assertEqual(snapshot.selection_identity, id(area))
        self.assertEqual(snapshot.frame_size, (160, 120))
        self.assertIs(env["frame_search_coordinator"].start.call_args.args[0], snapshot)
        env["frame_search_status"].set.assert_called_with(
            "Test Searching for 訊號 α in the selected area. No action will be sent."
        )

        update = env["frame_search_ui"].FrameSearchOutcome(
            "supported", "sanitized", (56, 40, 100, 80), 2, 0.013, 0.1, 140, 7, 7,
        )
        ticket = object()
        env["frame_search_after"] = (ticket, None)
        env["frame_search_coordinator"].poll.return_value = SimpleNamespace(
            state="complete", outcome=update,
        )
        self.assertFalse(env["poll_frame_search"](11, env["frame_search_generation"], ticket))
        self.assertIs(env["frame_search_outcome"], update)
        env["canvas"].create_rectangle.assert_called_once_with(
            28, 20, 50, 40, outline="#FFE28A", width=3, tags=("frame-search-result",),
        )
        env["language"].text.assert_any_call("{0} is located in frame pixels {1}, {2}, {3}, {4}.")
        env["language"].text.assert_any_call("Selected area only.")
        self.assertIn(
            "Test 訊號 α is located in frame pixels 56, 40, 100, 80.",
            env["frame_search_status"].set.call_args.args[0],
        )
        env["canvas"].reset_mock()
        env["frame_search_outcome"] = replace(update, region=(47, 40, 100, 80))
        self.assertFalse(env["draw_frame_search_result"]())
        env["canvas"].create_rectangle.assert_not_called()
        self.assertIsNone(env["frame_search_selection"])

    def test_invalid_area_never_reaches_worker_and_full_frame_is_independent(self):
        for condition in ("missing", "old_frame", "changed_geometry", "too_small",
                          "out_of_bounds", "not_integer", "masked", "selecting",
                          "capture_running", "unverified_scope"):
            with self.subTest(condition=condition):
                env = self.fixture()
                area = env["visual_project"].region_selection
                if condition == "missing":
                    env["visual_project"].region_selection = None
                elif condition == "old_frame":
                    env["visual_region_frame_id"] = 4
                elif condition == "changed_geometry":
                    env["visual_project"].region_selection = replace(area, frame_size=(161, 120))
                elif condition == "too_small":
                    env["visual_project"].region_selection = replace(area, bounds=(48, 32, 63, 88))
                elif condition == "out_of_bounds":
                    env["visual_project"].region_selection = replace(area, bounds=(48, 32, 161, 88))
                elif condition == "not_integer":
                    env["visual_project"].region_selection = replace(area, bounds=(False, 32, 104, 88))
                elif condition == "masked":
                    env["vision_masks"] = [(103, 32, 116, 48)]
                elif condition == "selecting":
                    env["visual_region_mode"] = True
                elif condition == "capture_running":
                    env["preview_running"] = True
                elif condition == "unverified_scope":
                    env["_visual_scope_is_current"].return_value = False
                env["update_screen_review_controls"]()
                env["frame_search_area_button"].configure.assert_called_with(state="disabled")
                env["apply_exclusion_masks"] = Mock(wraps=env["apply_exclusion_masks"])
                self.assertFalse(env["start_frame_search"](selected_area=True))
                env["frame_search_coordinator"].start.assert_not_called()
                env["apply_exclusion_masks"].assert_not_called()

        env = self.fixture()
        env["visual_project"].region_selection = None
        env["update_screen_review_controls"]()
        env["frame_search_run_button"].configure.assert_called_once_with(state="normal")
        self.assertTrue(env["start_frame_search"]())
        self.assertIsNone(env["frame_search_snapshot"].search_region)
        self.assertIsNone(env["frame_search_snapshot"].selection_identity)
        env["language"].text.assert_any_call(
            "Searching for {0} in this paused frame. No action will be sent."
        )

    def test_late_results_are_rejected_after_reselection_or_scope_changes(self):
        for changed in ("identical_reselection", "mask", "new_frame", "page", "project", "revocation"):
            with self.subTest(changed=changed):
                env = self.fixture()
                self.assertTrue(env["start_frame_search"](selected_area=True))
                area = env["visual_project"].region_selection
                if changed == "identical_reselection":
                    env["visual_project"].region_selection = replace(area)
                elif changed == "mask":
                    env["vision_masks"] = [(103, 32, 116, 48)]
                elif changed == "new_frame":
                    env["visual_frame_id"] += 1
                elif changed == "page":
                    env["active_page"] = "learning"
                elif changed == "project":
                    env["screen_review_project_tree"].selection.return_value = ("2",)
                elif changed == "revocation":
                    env["_screen_review_is_authorized"].return_value = False
                ticket = object()
                env["frame_search_after"] = (ticket, None)
                self.assertFalse(env["poll_frame_search"](11, env["frame_search_generation"], ticket))
                env["frame_search_coordinator"].poll.assert_not_called()
                env["frame_search_coordinator"].cancel.assert_called_with(11)
                self.assertIsNone(env["frame_search_outcome"])
                self.assertIsNone(env["frame_search_selection"])
                env["canvas"].create_rectangle.assert_not_called()


class ZipPreviewLifecycleTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01: check the modal's ownership without starting Tk.
    @staticmethod
    def fixture():
        dialog = Mock()
        dialog.winfo_screenwidth.return_value = 1024
        dialog.winfo_screenheight.return_value = 768
        dialog.after_idle.return_value = "preview-idle"
        dialog.focus_displayof.return_value.winfo_toplevel.return_value = dialog
        parent = Mock()
        summary, detail = Mock(), Mock()
        toggle, cancel, confirm = Mock(), Mock(), Mock()
        tk = SimpleNamespace(Toplevel=Mock(return_value=dialog),
                             Text=Mock(side_effect=(summary, detail)), TclError=RuntimeError)
        ttk = SimpleNamespace(Frame=Mock(), Scrollbar=Mock(),
                              Button=Mock(side_effect=(toggle, cancel, confirm)))
        return tk, ttk, parent, dialog, detail, cancel

    @staticmethod
    def bindings(dialog):
        return dict(call.args for call in dialog.bind.call_args_list)

    def test_zip_preview_setup_or_grab_error_closes_only_its_window(self):
        for operation in ("geometry", "grab_set"):
            with self.subTest(operation=operation):
                tk, ttk, parent, dialog, _detail, _cancel = self.fixture()
                getattr(dialog, operation).side_effect = tk.TclError("synthetic setup failure")
                with self.assertRaisesRegex(tk.TclError, "^synthetic setup failure$"):
                    scope_module.confirm_scrolled_preview(tk, ttk, parent, "Review ZIP", "Summary")
                dialog.destroy.assert_called_once_with()
                self.assertEqual(dialog.grab_set.call_count, int(operation == "grab_set"))
                dialog.wait_window.assert_not_called()
                parent.destroy.assert_not_called()
                parent.grab_release.assert_not_called()

    def test_zip_preview_wait_error_cancels_its_idle_and_preserves_the_original_error(self):
        tk, ttk, parent, dialog, _detail, _cancel = self.fixture()
        eligible = Mock(return_value=True)
        event = SimpleNamespace(widget=dialog)

        def wait_failed():
            self.bindings(dialog)["<FocusOut>"](event)
            raise RuntimeError("synthetic wait failure")

        def destroy_dialog():
            self.bindings(dialog)["<FocusOut>"](event)
            self.bindings(dialog)["<Destroy>"](event)

        dialog.wait_window.side_effect = wait_failed
        dialog.destroy.side_effect = destroy_dialog
        with self.assertRaisesRegex(RuntimeError, "^synthetic wait failure$"):
            scope_module.confirm_scrolled_preview(
                tk, ttk, parent, "Review ZIP", "Summary", hash_details="SHA", current=eligible,
            )
        dialog.grab_set.assert_called_once_with()
        dialog.after_idle.assert_called_once()
        dialog.after_cancel.assert_called_once_with("preview-idle")
        dialog.destroy.assert_called_once_with()
        parent.after_idle.assert_not_called()
        parent.destroy.assert_not_called()
        parent.grab_release.assert_not_called()
        eligible.assert_not_called()

    def test_cancelled_zip_preview_ignores_already_queued_callbacks(self):
        tk, ttk, parent, dialog, detail, _cancel = self.fixture()
        eligible = Mock(return_value=True)
        event = SimpleNamespace(widget=dialog)
        pending_callbacks = []

        def cancel_in_wait():
            handlers = self.bindings(dialog)
            handlers["<FocusOut>"](event)
            check_focus = dialog.after_idle.call_args.args[0]
            handlers["<Destroy>"](SimpleNamespace(widget=detail))
            dialog.after_cancel.assert_not_called()
            toggle, cancel, confirm = [call.kwargs["command"] for call in ttk.Button.call_args_list]
            cancel()
            pending_callbacks.extend((check_focus, toggle, confirm, cancel,
                                      lambda: handlers["<FocusOut>"](event),
                                      lambda: handlers["<Escape>"](event)))

        dialog.wait_window.side_effect = cancel_in_wait
        self.assertFalse(scope_module.confirm_scrolled_preview(
            tk, ttk, parent, "Review ZIP", "Summary", hash_details="SHA", current=eligible,
        ))
        for callback in pending_callbacks:
            callback()
        eligible.assert_not_called()
        dialog.focus_displayof.assert_not_called()
        dialog.after_idle.assert_called_once()
        dialog.after_cancel.assert_called_once_with("preview-idle")
        dialog.destroy.assert_called_once_with()
        detail.grid.assert_called_once()

    def test_zip_preview_confirmation_requires_focus_and_current_state_at_accept(self):
        for case in ("valid", "expired", "lost_focus", "cancel_during_check", "check_raises"):
            with self.subTest(case=case):
                tk, ttk, parent, dialog, _detail, _cancel = self.fixture()
                eligible = Mock(return_value=case != "expired")
                if case == "lost_focus":
                    dialog.focus_displayof.return_value.winfo_toplevel.return_value = parent
                elif case == "check_raises":
                    eligible.side_effect = RuntimeError("synthetic current-check failure")

                def confirm_in_wait():
                    _toggle, cancel, confirm = [
                        call.kwargs["command"] for call in ttk.Button.call_args_list
                    ]
                    if case == "cancel_during_check":
                        def cancel_during_check():
                            cancel()
                            return True

                        eligible.side_effect = cancel_during_check
                    if case == "check_raises":
                        with self.assertRaisesRegex(RuntimeError, "^synthetic current-check failure$"):
                            confirm()
                    else:
                        confirm()

                dialog.wait_window.side_effect = confirm_in_wait
                self.assertIs(
                    scope_module.confirm_scrolled_preview(
                        tk, ttk, parent, "Review ZIP", "Summary", hash_details="SHA", current=eligible,
                    ),
                    case == "valid",
                )
                dialog.destroy.assert_called_once_with()
                if case == "lost_focus":
                    eligible.assert_not_called()
                else:
                    eligible.assert_called_once_with()


# OpenAI-Codex_SourceCode01: exercise retained analysis without a desktop or native backend.
class RetainedSignalWorkerTests(unittest.TestCase):
    def test_wrong_size_is_rejected_before_masking(self):
        frame = SimpleNamespace(size=(1920, 1080))
        with patch.object(scope_module, "apply_exclusion_masks") as mask:
            with self.assertRaisesRegex(ValueError, "480x300"):
                scope_module._masked_signal_analysis_frame(frame, ())
        mask.assert_not_called()

    def test_policy_snapshot_preserves_continuous_predictions_without_live_state(self):
        policy = scope_module.PlayStyle()
        for index in range(12):
            policy.record(index, float(index), 20.0, -0.5 if index % 2 else 0.75)
        self.assertTrue(policy.train())
        expected = policy.predict_supported(4.0, 20.0)
        copied, stamp = scope_module._signal_policy_snapshot(policy)
        self.assertIsNot(copied, policy)
        policy.clear()
        self.assertTrue(copied.ready)
        self.assertEqual(copied.predict_supported(4.0, 20.0), expected)
        self.assertNotEqual(scope_module._signal_policy_snapshot(policy)[1], stamp)

    def test_temporal_snapshot_never_advances_the_live_model(self):
        live = SimpleNamespace(to_dict=lambda: {"samples": [1, 2]}, observe=Mock())
        policy = scope_module.TemporalPolicyAdapter(live)
        copied, _ = scope_module._signal_policy_snapshot(policy)
        self.assertTrue(copied.ready)
        self.assertEqual(copied.sample_count, 2)
        with self.assertRaises(RuntimeError):
            copied.observe(1, 2, 3)
        live.observe.assert_not_called()

    def test_worker_checks_source_before_and_after_and_closes_owned_frame(self):
        for checks, expected in (((False,), False), ((True, False), False), ((True, True), True)):
            with self.subTest(checks=checks):
                frame = SimpleNamespace(close=Mock())
                api = SimpleNamespace(close=Mock())
                result, stop, slot = object(), Event(), BoundedSemaphore(1)
                results = Queue(maxsize=1)
                self.assertTrue(slot.acquire(blocking=False))
                with patch.object(scope_module, "authorized_visual_source_is_current",
                                  side_effect=checks) as current, \
                        patch.object(scope_module, "analyze_retained_scope", return_value=result) as analyze:
                    scope_module._run_signal_analysis(
                        frame, lambda: api, None, "Primary display selection",
                        (0, 0, 480, 300), (480, 300), None, None, None, None, stop, results, slot,
                    )
                value, error = results.get_nowait()
                self.assertIs(value, result if expected else None)
                self.assertEqual(error is None, expected)
                self.assertEqual(current.call_count, len(checks))
                self.assertEqual(analyze.call_count, int(checks[0]))
                frame.close.assert_called_once_with()
                api.close.assert_called_once_with()
                self.assertTrue(slot.acquire(blocking=False))
                slot.release()

    def test_cancelled_worker_keeps_slot_until_exit_and_discards_late_result(self):
        entered, release, stop = Event(), Event(), Event()
        frame = SimpleNamespace(close=Mock())
        api = SimpleNamespace(close=Mock())
        results, slot = Queue(maxsize=1), BoundedSemaphore(1)
        self.assertTrue(slot.acquire(blocking=False))

        def delayed(*_args):
            entered.set()
            if not release.wait(5):
                raise AssertionError("Synthetic analysis was not released")
            return object()

        with patch.object(scope_module, "authorized_visual_source_is_current", return_value=True), \
                patch.object(scope_module, "analyze_retained_scope", side_effect=delayed):
            worker = Thread(target=scope_module._run_signal_analysis, args=(
                frame, lambda: api, None, "Primary display selection", (0, 0, 480, 300),
                (480, 300), None, None, None, None, stop, results, slot,
            ))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertFalse(slot.acquire(blocking=False))
                stop.set()
                self.assertFalse(slot.acquire(blocking=False))
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertTrue(results.empty())
        frame.close.assert_called_once_with()
        api.close.assert_called_once_with()
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()

    def test_worker_failure_releases_resources_and_reports_no_payload(self):
        frame = SimpleNamespace(close=Mock())
        api = SimpleNamespace(close=Mock())
        results, slot = Queue(maxsize=1), BoundedSemaphore(1)
        self.assertTrue(slot.acquire(blocking=False))
        with patch.object(scope_module, "authorized_visual_source_is_current", return_value=True), \
                patch.object(scope_module, "analyze_retained_scope", side_effect=ValueError("private")):
            scope_module._run_signal_analysis(
                frame, lambda: api, None, "Primary display selection", (0, 0, 480, 300),
                (480, 300), None, None, None, None, Event(), results, slot,
            )
        self.assertEqual(results.get_nowait(), (None, "ValueError"))
        frame.close.assert_called_once_with()
        api.close.assert_called_once_with()
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()

    def test_invalid_retained_scope_is_rejected_before_pixel_copy(self):
        valid = (None, "Primary display selection", (0, 0, 480, 300),
                 (480, 300), SimpleNamespace(primary_size=(480, 300)), 1)
        self.assertTrue(scope_module._signal_analysis_scope_is_valid(*valid))
        for index, value in ((1, ""), (2, (0, 0, 481, 300)), (3, (479, 300)),
                             (4, None), (5, 0)):
            args = list(valid)
            args[index] = value
            self.assertFalse(scope_module._signal_analysis_scope_is_valid(*args))
        target = SimpleNamespace(size=(480, 300), geometry=object())
        self.assertTrue(scope_module._signal_analysis_scope_is_valid(
            target, "selected window", (0, 0, 480, 300), (480, 300), None, None))
        target.geometry = None
        self.assertFalse(scope_module._signal_analysis_scope_is_valid(
            target, "selected window", (0, 0, 480, 300), (480, 300), None, None))

    def test_deadline_and_focus_are_fail_closed(self):
        stop = Event()
        self.assertTrue(scope_module._signal_analysis_is_live(stop, 10.0, clock=lambda: 9.9))
        self.assertFalse(scope_module._signal_analysis_is_live(stop, 10.0, clock=lambda: 10.0))
        stop.set()
        self.assertFalse(scope_module._signal_analysis_is_live(stop, None, clock=lambda: 0))
        self.assertTrue(scope_module._signal_analysis_focus_is_current(
            SimpleNamespace(focus_displayof=lambda: object())))
        self.assertFalse(scope_module._signal_analysis_focus_is_current(
            SimpleNamespace(focus_displayof=lambda: None)))
        for error in (KeyError("widget"), RuntimeError("closed"), OSError("display")):
            with self.subTest(error=type(error).__name__):
                def fail():
                    raise error
                self.assertFalse(scope_module._signal_analysis_focus_is_current(
                    SimpleNamespace(focus_displayof=fail)))

    def test_expired_worker_does_not_open_native_adapter(self):
        frame, factory = SimpleNamespace(close=Mock()), Mock()
        results, slot = Queue(maxsize=1), BoundedSemaphore(1)
        self.assertTrue(slot.acquire(blocking=False))
        scope_module._run_signal_analysis(
            frame, factory, None, "Primary display selection", (0, 0, 480, 300),
            (480, 300), None, None, None, None, Event(), results, slot, 0.0,
        )
        factory.assert_not_called()
        frame.close.assert_called_once_with()
        self.assertTrue(results.empty())
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()

    def test_ui_poll_checks_deadline_focus_and_keeps_busy_slot_exclusive(self):
        tree = ast.parse(inspect.getsource(scope_module.main))
        functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
        self.assertEqual(sum(node.name == "cancel_signal_analysis" for node in functions), 1)
        poll = ast.unparse(next(node for node in functions if node.name == "poll_signal_analysis"))
        analyze = ast.unparse(next(node for node in functions if node.name == "analyze"))
        focus = ast.unparse(next(node for node in functions if node.name == "handle_focus_loss"))
        self.assertLess(poll.index("_signal_analysis_is_live("), poll.index("get_nowait("))
        self.assertLess(poll.index("_signal_analysis_focus_is_current("), poll.index("get_nowait("))
        self.assertEqual(poll.count("_signal_analysis_is_live("), 2)
        self.assertLess(poll.index("_signal_policy_snapshot("),
                        poll.rindex("_signal_analysis_is_live("))
        self.assertLess(poll.rindex("_signal_analysis_is_live("), poll.index("session.result = result"))
        self.assertIn("monotonic() + SIGNAL_ANALYSIS_TIMEOUT_SECONDS", analyze)
        self.assertIn("acquire(blocking=False)", analyze)
        self.assertIn("check_signal_analysis_focus(", focus)
        self.assertIn("after_idle(", focus)

    def test_ui_rejects_dimensions_before_snapshot_and_dispatch(self):
        tree = ast.parse(inspect.getsource(scope_module.main))
        callback = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "analyze")
        text = ast.unparse(callback)
        self.assertLess(text.index("getattr(frame, 'size', None)"), text.index("_masked_signal_analysis_frame("))
        self.assertLess(text.index("_signal_analysis_scope_is_valid("), text.index("_masked_signal_analysis_frame("))
        self.assertLess(text.index("_masked_signal_analysis_frame("), text.index("Thread("))
        self.assertNotIn("analyze_retained_scope(", text)
        self.assertNotIn("api.identify(", text)
        for locale in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            for key in ("loading", "failed"):
                self.assertTrue(scope_module._signal_analysis_text(key, locale))


class PreviewThumbnailOwnershipTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01: exercise display copies without a Tk window.
    def test_thumbnail_preserves_capture_and_fits_viewport(self):
        from PIL import Image

        with Image.new("RGB", (800, 400), "red") as frame:
            thumbnail = scope_module._make_preview_thumbnail(frame, (320, 180))
            try:
                self.assertEqual(thumbnail.size, (320, 160))
                self.assertEqual(frame.size, (800, 400))
                self.assertEqual(frame.getpixel((0, 0)), (255, 0, 0))
            finally:
                thumbnail.close()

    def test_thumbnail_matches_independent_pillow_reference(self):
        # OpenAI-Codex_SourceCode05: compare the display copy with the original Pillow path.
        from PIL import Image, ImageDraw

        cases = (
            ("RGB", (79, 53), (31, 25), False, False),
            ("RGB", (80, 41), (35, 19), True, False),
            ("RGBA", (61, 47), (29, 21), True, False),
            ("RGBA", (17, 13), (80, 60), False, True),
            ("RGB", (43, 91), (31, 20), False, True),
            ("RGB", (1, 119), (8, 23), False, False),
            ("RGB", (121, 1), (23, 8), False, False),
            ("RGB", (8, 5), (4, 4), False, False),
            ("RGB", (257, 193), (31, 24), False, False),
        )
        alpha_values = (0, 1, 127, 128, 254, 255)
        for mode, size, viewport, masked, metadata in cases:
            with self.subTest(mode=mode, size=size, viewport=viewport, masked=masked, metadata=metadata):
                width, height = size
                pixels = bytes(
                    channel
                    for y in range(height) for x in range(width)
                    for channel in (
                        ((x * 29 + y * 13) % 256, (x * 7 + y * 31) % 256, (x * 19 + y * 3) % 256)
                        + ((alpha_values[(x + 3 * y) % len(alpha_values)],) if mode == "RGBA" else ())
                    )
                )
                frame = Image.frombytes(mode, size, pixels)
                try:
                    if masked:
                        draw = ImageDraw.Draw(frame)
                        draw.rectangle((0, 0, width // 2, height // 2), fill="black")
                        draw.rectangle((width // 3, height // 3, width - 1, height - 1), fill="black")
                    if metadata:
                        frame.info["synthetic"] = b"thumbnail metadata"
                    before_pixels, before_info = frame.tobytes(), frame.info.copy()
                    with frame.copy() as reference:
                        reference.thumbnail(viewport, Image.Resampling.LANCZOS)
                        expected_size, expected_mode = reference.size, reference.mode
                        expected_pixels = reference.tobytes()
                    thumbnail = scope_module._make_preview_thumbnail(frame, viewport)
                    try:
                        self.assertIsNot(thumbnail, frame)
                        self.assertEqual((thumbnail.size, thumbnail.mode), (expected_size, expected_mode))
                        self.assertEqual(thumbnail.tobytes(), expected_pixels)
                        self.assertEqual((frame.size, frame.mode), (size, mode))
                        self.assertEqual(frame.tobytes(), before_pixels)
                        self.assertEqual(frame.info, before_info)
                        frame.close()
                        frame = None
                        self.assertEqual(thumbnail.tobytes(), expected_pixels)
                    finally:
                        thumbnail.close()
                finally:
                    if frame is not None:
                        frame.close()

    def test_resized_rgb_preview_does_not_copy_the_full_source(self):
        # OpenAI-Codex_SourceCode05: monitor only this in-memory capture instance.
        from PIL import Image, ImageDraw

        with Image.new("RGB", (800, 400), "navy") as frame:
            draw = ImageDraw.Draw(frame)
            draw.rectangle((0, 0, 399, 199), fill="orange")
            draw.line((0, 399, 799, 0), fill="white", width=5)
            before = frame.tobytes()
            with patch.object(frame, "copy", side_effect=AssertionError("Full source copy")) as source_copy:
                thumbnail = scope_module._make_preview_thumbnail(frame, (320, 180))
                source_copy.assert_not_called()
            try:
                self.assertEqual((thumbnail.size, thumbnail.mode), ((320, 160), "RGB"))
                self.assertIsNot(thumbnail, frame)
            finally:
                thumbnail.close()
            self.assertEqual(frame.tobytes(), before)

    def test_replaced_stale_and_failed_entries_close_both_images(self):
        results, lock, stop, thumbnails = Queue(maxsize=1), Lock(), Event(), {}

        def publish(token, current):
            image, thumbnail = Mock(), Mock()
            accepted = publish_preview_entry(
                results, lock, (token, image, object(), None), stop, lambda: current,
                thumbnails=thumbnails, thumbnail=(thumbnail, (320, 180)),
            )
            return accepted, image, thumbnail

        _, old, old_thumbnail = publish(1, 1)
        _, current, current_thumbnail = publish(2, 2)
        accepted, stale, stale_thumbnail = publish(1, 2)
        self.assertFalse(accepted)
        for image in (old, old_thumbnail, stale, stale_thumbnail):
            image.close.assert_called_once_with()
        self.assertTrue(publish_preview_failure(
            results, lock, 2, stop, "failure", lambda: 2, thumbnails=thumbnails,
        ))
        current.close.assert_called_once_with()
        current_thumbnail.close.assert_called_once_with()
        self.assertEqual(thumbnails, {})
        self.assertEqual(results.get_nowait(), (2, None, None, "failure"))

    def test_stop_during_thumbnail_releases_late_capture_and_thumbnail_once(self):
        import textwrap

        # OpenAI-Codex_SourceCode01: Model an interleaved stop without Tk or a blocking lock.
        class CheckedLock:
            def __init__(self):
                self.lock = Lock()

            def __enter__(self):
                if not self.lock.acquire(blocking=False):
                    raise AssertionError("Preview cleanup must not wait for thumbnail work")
                return self

            def __exit__(self, *_args):
                self.lock.release()

        tree = ast.parse(inspect.getsource(scope_module.main))
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)}
        source = (
            "def factory():\n"
            "    preview_stop_event = stop_event\n"
            "    preview_generation = 7\n"
            "    preview_running = True\n"
            "    def publish_preview(entry, event, thumbnail=None):\n"
            "        return publish_preview_entry(results, preview_lock, entry, event, "
            "lambda: preview_generation, thumbnails=thumbnails, thumbnail=thumbnail)\n"
            + textwrap.indent(ast.unparse(functions["stop_monitoring"]), "    ") + "\n"
            + textwrap.indent(ast.unparse(functions["monitor_frames"]), "    ") + "\n"
            + "    return stop_monitoring, monitor_frames, "
              "lambda: (preview_generation, preview_running)\n"
        )
        results, thumbnails, stop_event = Queue(maxsize=1), {}, Event()
        image, thumbnail = Mock(), Mock()
        stamp = SimpleNamespace(captured_at_monotonic=1.0)

        def capture(*_args, on_captured):
            on_captured()
            return image

        clock = SimpleNamespace(astimezone=lambda: SimpleNamespace(isoformat=lambda **_kwargs: "fixture"))
        namespace = dict(
            stop_event=stop_event, api=object(), results=results, preview_lock=CheckedLock(),
            thumbnails=thumbnails, preview_results=results, preview_thumbnails=thumbnails,
            preview_display_size=[(320, 180)], numeric_selection_epoch=[0],
            publish_preview_entry=publish_preview_entry, foreground_scope_is_current=lambda *_args: True,
            authorized_monitor_snapshot=Mock(side_effect=capture),
            make_preview_capture_stamp=lambda *_args: stamp, monotonic=lambda: 1.0,
            datetime=SimpleNamespace(now=lambda: clock), _wait_preview_cadence=Mock(return_value=False),
            _close_preview_thumbnail=scope_module._close_preview_thumbnail,
            stop_worker_for_scope_error=Mock(), cancel_visual_mouse_click=Mock(),
            preview_poll_loop=SimpleNamespace(cancel=Mock()), discard_preview_results=Mock(),
            cancel_signal_analysis=Mock(), clear_frame_search=Mock(), update_monitor_buttons=Mock(),
        )
        exec(compile(source, "<synthetic preview stop>", "exec"), namespace)
        stop, monitor, state = namespace["factory"]()

        def stop_while_rendering(_image, _size):
            stop()
            self.assertTrue(stop_event.is_set())
            self.assertEqual(state(), (8, False))
            return thumbnail

        namespace["_make_preview_thumbnail"] = Mock(side_effect=stop_while_rendering)
        monitor(object(), (0, 0, 800, 400), (), 0, 7, stop_event)
        namespace["stop_worker_for_scope_error"].assert_not_called()
        namespace["authorized_monitor_snapshot"].assert_called_once()
        namespace["_make_preview_thumbnail"].assert_called_once_with(image, (320, 180))
        namespace["cancel_signal_analysis"].assert_called_once_with()
        namespace["clear_frame_search"].assert_called_once()
        namespace["_wait_preview_cadence"].assert_called_once()
        image.close.assert_called_once_with()
        thumbnail.close.assert_called_once_with()
        self.assertTrue(results.empty())
        self.assertEqual(thumbnails, {})

    def test_preview_worker_prepares_thumbnail_and_ui_closes_it(self):
        tree = ast.parse(inspect.getsource(scope_module.main))
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)}
        worker = ast.unparse(functions["monitor_frames"])
        poll = ast.unparse(functions["poll_preview"])
        show = ast.unparse(functions["show"])
        self.assertIn("_make_preview_thumbnail(image, display_size)", worker)
        self.assertNotIn("ImageTk.", worker)
        self.assertIn("_close_preview_thumbnail(preview_render)", poll)
        self.assertIn("show(preview_render=preview_render, preview_frame=image, preview_token=expected_generation)", poll)
        self.assertIn("if preview_poll_active", poll)
        self.assertIn("preview_poll_active = False", poll)
        self.assertLess(show.index("canvas.update_idletasks()"), show.index("preview_token != preview_generation"))
        self.assertLess(show.index("preview_token != preview_generation"), show.index("canvas.delete"))
        self.assertIn("frame is preview_frame", show)
        self.assertIn("preview_render[1] == display_size", show)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode02
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SourceCode01
# Signature: OpenAI-Codex_AppLinux
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode05
# Signature: OpenAI-Codex_native111_startup_qa
