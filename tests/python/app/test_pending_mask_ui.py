"""Regression coverage for pending mask selection and Imitate guidance. OpenAI-Codex_SourceCode03."""

import ast
from pathlib import Path
from queue import Empty
import sys
from threading import BoundedSemaphore
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import ANY, MagicMock, Mock, call, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import display_language, monitor_ui, scope_preview
from shadowplayer_worker.app.desktop_shell import shell_text
from shadowplayer_worker.perception.scope_reading import (
    ScopeMaskIntersectionError, prepare_masked_png, review_scope_reading_scene,
    summarize_frame_changes, verify_scope_reading, verify_signal_review_evidence,
)
from shadowplayer_worker.providers.ai_assist import ProviderError
from shadowplayer_worker.providers.ai_request_preview import REVIEW_ERROR, RequestReviewError, ReviewEpoch


_SOURCE = Path(scope_preview.__file__)
_MAIN = next(
    node for node in ast.parse(_SOURCE.read_text(encoding="utf-8")).body
    if isinstance(node, ast.FunctionDef) and node.name == "main"
)
_CALLBACKS = {node.name: node for node in _MAIN.body if isinstance(node, ast.FunctionDef)}
_VISION_CONTROLS = (
    "ai_inspect_button", "ai_page_inspect_button", "ai_read_button", "ai_page_read_button",
    "vision_scope_review_check", "ai_page_vision_check",
)

def training_guide_root():
    # OpenAI-Codex_SourceCode05: model one visible Tk root with no initial grab or focus.
    root = MagicMock(name="training_guide_root")
    root.__str__.return_value = "."
    root.master = None
    root.winfo_viewable.return_value = True
    root.focus_displayof.return_value = None
    root.grab_current.return_value = None
    root.tk.call.return_value = (".",)
    root.tk.splitlist.side_effect = tuple
    return root



class _IsolatedOuterBindings(ast.NodeTransformer):
    # OpenAI-Codex_SourceCode04: nested callbacks may also refer to the original main() state.
    def __init__(self, names):
        self.names = names

    def visit_Nonlocal(self, node):
        outer = [name for name in node.names if name in self.names]
        local = [name for name in node.names if name not in self.names]
        statements = []
        if outer:
            statements.append(ast.copy_location(ast.Global(names=outer), node))
        if local:
            statements.append(ast.copy_location(ast.Nonlocal(names=local), node))
        return statements


def install_callbacks(namespace, names):
    # Run the production closures against isolated state without opening a Tk window.
    functions = [ast.parse(ast.unparse(_CALLBACKS[name])).body[0] for name in names]
    for function in functions:
        # Only main() bindings become globals. Nested function-local cells stay nonlocal.
        outer = {name for node in function.body if isinstance(node, ast.Nonlocal)
                 for name in node.names}
        _IsolatedOuterBindings(outer).visit(function)
    module = ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[]))
    exec(compile(module, str(_SOURCE), "exec"), namespace)


def install_monitor_return_callbacks(namespace, *other_names):
    # OpenAI-Codex_SourceCode02: retain the real Vision gates in sparse navigation fixtures.
    defaults = dict(
        frame_search_shutdown=False, frame_search_page_revision=0, close_confirmation_active=[False],
        preview_running=False, crop_mode=False, ai_config=None, ai_worker_busy=False,
        ai_review_busy=False, historical_review_busy=False, monitor_vision_return_job=[None],
    )
    for name, value in defaults.items():
        namespace.setdefault(name, value)
    install_callbacks(namespace, (
        *other_names, "open_monitor_from_ai_scope", "monitor_vision_return_ready", "schedule_monitor_vision_return",
        "cancel_monitor_vision_return", "vision_review_image_problem", "retained_scope_snapshot",
        "retained_scope_snapshot_is_current", "retained_scope_source_is_current",
    ))


def set_navigation_focus_unavailable(root):
    # These fixtures have no owned focus. Keep command mocks available for the no-side-effect checks.
    root.winfo_viewable = lambda: True
    root.grab_current = lambda: None
    root.focus_displayof = lambda: None


class Value:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class PendingMaskTests(unittest.TestCase):
    def fixture(self):
        namespace = dict(vars(scope_preview))
        # OpenAI-Codex_SourceCode04: isolate the legacy AI-enabled simulation.
        namespace["AI_ASSIST_AVAILABLE"] = True
        epoch = ReviewEpoch()
        consent = Value(True)
        session = SimpleNamespace(generation=6)

        def invalidate_session():
            session.generation += 1

        session.invalidate = invalidate_session
        session.accepts_result = lambda token: token == session.generation
        frame = Image.new("RGB", (480, 300), (240, 240, 240))
        self.addCleanup(frame.close)
        def close_replacement():
            if namespace["frame"] is not None and namespace["frame"] is not frame:
                namespace["frame"].close()

        self.addCleanup(close_replacement)
        source_authorization = patch.object(scope_preview, "authorized_source_is_current", return_value=True)
        source_authorization.start()
        self.addCleanup(source_authorization.stop)
        client = Mock()
        clock = Value(100.0)
        config = SimpleNamespace(
            provider="custom", modality="vision", endpoint="http://127.0.0.1/v1/chat/completions",
            api_key="", validate=Mock(),
        )
        namespace.update(
            active_page="monitor", frame=frame, photo=SimpleNamespace(width=lambda: 480, height=lambda: 300),
            frame_timestamp=10, source_rect=(0, 0, 480, 300), source_size=(480, 300),
            target=None, source_label="Primary display selection", api=object(),
            visual_scope_display_geometry=object(), primary_display_dpi_window=[1],
            visual_scope_generation=2, visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_scope_mode="one_shot_region", vision_masks=[(20, 20, 24, 24)],
            preview_running=False, crop_mode=False, mask_mode=False, mask_selection_generation=0,
            visual_region_mode=False,
            visual_mouse_click_press=None, visual_mouse_click_binding=None,
            digit_strip_selection_mode=False, bar_measurement_mode=False, start=None,
            fixed_crop_snapshot=None, narrow_gesture_snapshot=None,
            ai_config=config, ai_review_epoch=epoch, ai_send_gate=scope_preview.OneShotSendGate(),
            ai_transport_slots=BoundedSemaphore(1), ai_request_serial=0, session=session, signal_analysis_job=None,
            ai_review_endpoints=set(), ai_review_endpoint_lock=scope_preview.Lock(),
            monotonic=clock.get, review_test_clock=clock,
            ai_local_model_proof=None, ai_review_busy=False, ai_reviewed=False, ai_review_token=None,
            ai_worker_busy=False, ai_worker_token=None, ai_worker_after=None, ai_worker_scope=None,
            ai_active_mailbox=None, ai_inspection=None, ai_observation=None, ai_result_request_token=None,
            ai_location_context=None, ai_signal_binding=None, ai_visual_verification=None,
            historical_review_busy=False, vision_scope_reviewed=consent,
            vision_review_rendered_frame=(id(frame), 1), vision_review_guidance=Value(""),
            monitor_vision_guidance=Mock(), ai_page_vision_guidance=Mock(),
            language=display_language, monitor_ui=monitor_ui,
            monitor_vision_consent_copy=Value(""),
            monitor_vision_consent_label=Mock(winfo_manager=Mock(return_value="")),
            numeric_reading_opt_in=Value(False), numeric_reading_ticket=[None],
            # OpenAI-Codex_SourceCode01: keep the production numeric revocation callbacks.
            numeric_reading_session=Mock(), numeric_reading_revision=[0], numeric_reading_expiry=[None],
            numeric_confirmation_pending=[None], numeric_confirmation_expiry=[None],
            numeric_confirmation_busy=[False], numeric_confirmation_button=Mock(),
            numeric_history_text=Mock(), scene_history_ticket=[None],
            scene_category_history_opt_in=Value(False), reading_baseline=None,
            reading_baseline_scope=None, reading_baseline_frame_id=None,
            reading_baseline_captured_at_ms=None, reading_baseline_revision=0,
            local_change_reference=None, visual_scope_revision=0,
            Image=Image, tk=tk, canvas=Mock(), root=Mock(), status=Mock(),
            ai_scope_summary=Mock(), ai_text=Mock(), analysis_text=Mock(),
            ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            ai_scope_monitor_button=Mock(), ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(),
            ai_page_toolbar=object(),
            MultimodalClient=Mock(return_value=client),
            # OpenAI-Codex_SourceCode01: extracted callbacks need the imports local to production main().
            prepare_masked_png=Mock(wraps=prepare_masked_png),
            summarize_frame_changes=summarize_frame_changes, review_scope_reading_scene=review_scope_reading_scene,
            verify_scope_reading=verify_scope_reading, verify_signal_review_evidence=verify_signal_review_evidence,
            ScopeMaskIntersectionError=ScopeMaskIntersectionError,
            REVIEW_ERROR=REVIEW_ERROR, RequestReviewError=RequestReviewError, ProviderError=ProviderError,
            analyze_retained_scope=Mock(return_value=SimpleNamespace(dx=1, dy=2)),
            build_request_review=Mock(return_value=object()),
            review_ai_request=Mock(side_effect=lambda _root, _review, *, is_current: is_current()),
            Thread=Mock(),
            primary_display_scope_is_current=Mock(return_value=True),
            _current_visual_source_is_current=Mock(return_value=True),
            consume_vision_review=lambda: consent.set(False),
            current_reading_scope_key=lambda: ("synthetic",),
            render_ai_result=Mock(), discard_numeric_reading_request=Mock(),
            clear=Mock(), show=Mock(side_effect=lambda: namespace.update(
                vision_review_rendered_frame=(id(namespace["frame"]), namespace["visual_frame_id"]),
            )), update_export_button=Mock(),
            clear_historical_candidate=Mock(), invalidate_digit_strip=Mock(),
            update_bar_measurement_controls=Mock(),
            cancel_bar_measurement_gesture=Mock(), cancel_pending_region_selection=Mock(),
            stop_visual_teaching=Mock(), invalidate_local_change_comparison=Mock(),
            invalidate_screen_review=Mock(), pause_monitoring=Mock(),
            clear_scene_history=Mock(), clear_reading_baseline=Mock(),
            clear_location_preview=Mock(), refresh_ai_location_choices=Mock(),
            discard_scene_history_request=Mock(),
            **{name: Mock() for name in (*_VISION_CONTROLS, "mask_cancel_button",
                                        "ai_accept_button", "ai_page_accept_button",
                                        "ai_reject_button", "ai_page_reject_button")},
        )
        canvas, root = namespace["canvas"], namespace["root"]
        viewport = Mock(master=root)
        canvas.master = viewport
        for widget, width, height in ((canvas, 480, 300), (viewport, 320, 180), (root, 480, 300)):
            widget.winfo_rootx.return_value = 0
            widget.winfo_rooty.return_value = 0
            widget.winfo_width.return_value = width
            widget.winfo_height.return_value = height
            widget.cget.return_value = "0"
            widget.winfo_pixels.return_value = 0
        canvas.canvasx.return_value = 0
        canvas.canvasy.return_value = 0
        canvas.winfo_viewable.return_value = 1
        namespace.update(monitor_scroll_canvas=viewport, reveal_monitor_keyboard_focus=Mock())
        install_callbacks(namespace, (
            "_request_visual_source_is_current", "update_ai_buttons", "update_ai_scope_summary",
            "vision_review_image_problem", "update_vision_review_guidance", "optional_mask_scope_ready",
            "update_monitor_vision_consent_hint",
            "monitor_vision_consent_is_visible", "monitor_vision_consent_changed",
            # OpenAI-Codex_SourceCode05: install the production cancellation path.
            "cancel_signal_analysis", "invalidate_analysis", "refresh_numeric_confirmation_button", "clear_numeric_confirmation",
            "clear_numeric_reading", "numeric_confirmation_is_current", "stage_numeric_confirmation",
            "begin_mask_selection", "cancel_mask_selection", "select_fixed_crop",
            "begin", "finish", "retained_scope_snapshot", "retained_scope_snapshot_is_current",
            "retained_scope_source_is_current", "ai_location_fingerprint", "inspect_with_ai",
            "finish_ai_request", "expire_ai_review", "poll_ai",
        ))
        return namespace, client

    # OpenAI-Codex_SourceCode04: exercise the production disabled-AI entry points.
    def test_disabled_ai_entries_and_independent_controls(self):
        from shadowplayer_worker.providers import AI_ASSIST_AVAILABLE

        self.assertIs(AI_ASSIST_AVAILABLE, False)
        self.assertIs(scope_preview.AI_ASSIST_AVAILABLE, False)
        app, client = self.fixture()
        app["AI_ASSIST_AVAILABLE"] = AI_ASSIST_AVAILABLE
        install_callbacks(app, (
            "configure_ai", "request_historical_review", "review_ai",
            "adopt_historical_suggestion", "reject_historical_suggestion",
            "update_historical_controls", "run_one_export_at_a_time",
            "export_historical_comparison", "open_historical_ai_configuration",
        ))
        forbidden = Mock(side_effect=AssertionError("Disabled AI must not perform work"))
        for name in ("current_configured_secrets", "review_ai_request",
                     "prepare_historical_review", "add_accepted_action_label",
                     "append_reviewed_ai_example"):
            app[name] = forbidden
        app["export_operation_active"] = [False]
        for name in ("export_button", "learning_export_button", "export_comparison_button",
                     "visual_export_button", "export_numeric_button"):
            app[name] = Mock()
        app["update_review_selection_controls"] = Mock()
        app["MultimodalClient"] = client
        original_frame = app["frame"]
        epoch_ticket = app["ai_review_epoch"].begin()
        for name, args in (
            ("configure_ai", ()), ("configure_ai", (object(),)),
            ("inspect_with_ai", ()), ("inspect_with_ai", ("scope_reading",)),
            ("request_historical_review", ()), ("review_ai", (True,)),
            ("review_ai", (False,)), ("adopt_historical_suggestion", ()),
            ("reject_historical_suggestion", ()), ("export_historical_comparison", ()),
            ("open_historical_ai_configuration", ()), ("update_historical_controls", ()),
        ):
            with self.subTest(entry=name, args=args):
                self.assertIsNone(app[name](*args))
        self.assertIs(app["frame"], original_frame)
        self.assertTrue(app["ai_review_epoch"].current(epoch_ticket))
        self.assertIsNone(app["ai_active_mailbox"])
        self.assertEqual(app["export_operation_active"], [False])
        self.assertEqual(client.mock_calls, [])
        forbidden.assert_not_called()
        app.update(
            export_training=Value(False), export_model=Value(False), export_log=Value(True),
            export_review_provenance=Value(False), model=None, log_lines=["synthetic"],
            ai_reviews=SimpleNamespace(records=()), visual_export_tree=None, review_examples=(),
            review_provenance_choice=Mock(), export_button=Mock(), learning_export_button=Mock(),
            refresh_learning_summary=Mock(),
        )
        install_callbacks(app, ("update_export_button",))
        app["update_export_button"] = Mock(wraps=app["update_export_button"])
        for mode, state in ((True, "normal"), (False, "disabled")):
            app["mask_mode"] = mode
            app["mask_cancel_button"].reset_mock()
            app["update_ai_buttons"]()
            app["mask_cancel_button"].configure.assert_called_once_with(state=state)
        self.assertEqual(app["update_export_button"].call_count, 2)
        self.assertEqual(app["refresh_learning_summary"].call_count, 2)
        for name in ("export_button", "learning_export_button"):
            self.assertEqual(app[name].configure.call_args_list, [call(state="normal")] * 2)
        app["ai_inspect_button"].configure.assert_not_called()
        app["ai_page_read_button"].configure.assert_not_called()

    # OpenAI-Codex_SourceCode04: verify page transitions without starting AI scope checks.
    def test_disabled_ai_page_stops_scope_checks_and_clears_scope(self):
        app, _client = self.fixture()
        app.update(
            AI_ASSIST_AVAILABLE=False, active_page="home",
            page_frames={page: object() for page in ("home", "ai_assist", "monitor")},
            frame_search_page_revision=0, monitor_capture_recovery=[None],
            numeric_selection_epoch=[0], export_review_epoch=[0],
            export_review_provenance=Value(False), ai_signal_binding=None,
            one_direction_action_panel=None, scope_check_loop=Mock(), desktop_shell=Mock(), status=Mock(),
            page_transition_actions=Mock(return_value=()),
        )
        for name in ("cancel_visual_mouse_click", "clear_frame_search", "clear_location_preview",
                     "clear_scene_history", "clear_numeric_reading", "clear",
                     "update_source_policy_controls", "update_teach_supplement_controls",
                     "show_home_panel", "refresh"):
            app[name] = Mock()
        install_callbacks(app, ("show_page",))
        app["show_page"]("ai_assist")
        self.assertEqual(app["active_page"], "ai_assist")
        app["clear"].assert_called_once()
        app["scope_check_loop"].start.assert_not_called()
        app["scope_check_loop"].stop.assert_called_once()
        app["show_page"]("home")
        app["scope_check_loop"].start.assert_not_called()
        app["show_page"]("monitor")
        app["scope_check_loop"].start.assert_called_once()
        self.assertEqual(app["scope_check_loop"].stop.call_count, 2)
        self.assertEqual([c.args[0] for c in app["desktop_shell"].raise_page.call_args_list],
                         ["ai_assist", "home", "monitor"])

    # OpenAI-Codex_SourceCode04: check the real focus registration and explicit Teach command.
    def test_disabled_ai_focus_targets_the_open_teach_button(self):
        app, _client = self.fixture()
        coming_soon, configure = object(), object()
        pages = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")
        app.update(
            AI_ASSIST_AVAILABLE=False, ai_coming_soon_teach=coming_soon,
            ai_page_config_button=configure, content_headings={page: object() for page in pages},
            desktop_shell=Mock(), monitor_scroll_canvas=object(),
            available_content_control=lambda *widgets: widgets[0],
            learning_first_content_control=Mock(), content_skip_allowed=Mock(),
        )
        install_callbacks(app, ("register_content_navigation",))
        app["register_content_navigation"]()
        registrations = app["desktop_shell"].register_content_target.call_args_list
        self.assertEqual(len(registrations), len(pages))
        ai = next(call for call in registrations if call.args[0] == "ai_assist")
        self.assertIs(ai.kwargs["first_control"](), coming_soon)
        button = next(node for node in ast.walk(_MAIN)
                      if isinstance(node, ast.Call) and any(
                          kw.arg == "name" and isinstance(kw.value, ast.Constant)
                          and kw.value.value == "ai_coming_soon_teach" for kw in node.keywords))
        command = next(kw.value for kw in button.keywords if kw.arg == "command")
        self.assertIsInstance(command, ast.Lambda)
        self.assertIsInstance(command.body, ast.Call)
        self.assertIsInstance(command.body.func, ast.Name)
        self.assertEqual(command.body.func.id, "show_page")
        self.assertEqual([arg.value for arg in command.body.args if isinstance(arg, ast.Constant)],
                         ["teach"])

    def assert_vision_state(self, app, state, *, consent_state=None):
        for name in _VISION_CONTROLS:
            with self.subTest(widget=name):
                expected = state
                if name == "ai_page_vision_check":
                    expected = "disabled"
                elif name == "vision_scope_review_check" and consent_state is not None:
                    expected = consent_state
                app[name].configure.assert_called_with(state=expected)

    def test_pending_and_invalid_drag_block_both_entry_points_until_cancelled(self):
        app, client = self.fixture()
        ticket = app["ai_review_epoch"].begin()
        before = tuple(app["vision_masks"])
        app["numeric_confirmation_pending"][0] = object()
        app["numeric_confirmation_expiry"][0] = "numeric-confirmation-timer"
        confirmation_button = app["numeric_confirmation_button"]
        app["refresh_numeric_confirmation_button"]()
        confirmation_button.configure.assert_called_once_with(state="normal")
        confirmation_button.configure.reset_mock()
        # OpenAI-Codex_SourceCode01: count only the real refresh triggered by starting the mask.
        app["refresh_numeric_confirmation_button"] = Mock(
            wraps=app["refresh_numeric_confirmation_button"],
        )
        self.assertIsNone(app["numeric_reading_ticket"][0])
        app["begin_mask_selection"]()
        app["update_bar_measurement_controls"].assert_called_once_with()
        self.assertIsNone(app["numeric_confirmation_pending"][0])
        self.assertIsNone(app["numeric_confirmation_expiry"][0])
        app["root"].after_cancel.assert_called_once_with("numeric-confirmation-timer")
        app["refresh_numeric_confirmation_button"].assert_called_once_with()
        confirmation_button.configure.assert_called_once_with(state="disabled")
        app["numeric_reading_session"].clear.assert_not_called()
        self.assertFalse(app["ai_review_epoch"].current(ticket))
        self.assertIs(app["mask_mode"], True)
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assert_vision_state(app, "disabled")
        app["mask_cancel_button"].configure.assert_called_with(state="normal")
        # A synthetic write cannot authorize the handlers while a mask is pending.
        app["vision_scope_reviewed"].set(True)
        for purpose in ("signal_review", "scope_reading"):
            app["inspect_with_ai"](purpose)
        app["prepare_masked_png"].assert_not_called()
        app["review_ai_request"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

        click = SimpleNamespace(x=5, y=6)
        app["begin"](click)
        app["finish"](click)
        self.assertIs(app["mask_mode"], True)
        self.assert_vision_state(app, "disabled")
        self.assertEqual(tuple(app["vision_masks"]), before)

        app["begin"](click)
        app["cancel_mask_selection"]()
        app["finish"](SimpleNamespace(x=10, y=12))
        self.assertIs(app["mask_mode"], False)
        self.assertIsNone(app["start"])
        self.assertEqual(tuple(app["vision_masks"]), before)
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assert_vision_state(app, "disabled", consent_state="normal")
        self.assertEqual(app["update_bar_measurement_controls"].call_count, 2)
        app["inspect_with_ai"]()
        app["prepare_masked_png"].assert_not_called()
        app["Thread"].assert_not_called()

    def test_only_current_drag_updates_masks_and_requires_fresh_review_each_time(self):
        app, _client = self.fixture()
        bar_updates = []
        app["update_bar_measurement_controls"].side_effect = lambda: bar_updates.append(
            (app["mask_mode"], app["show"].call_count),
        )
        first = SimpleNamespace(x=5, y=6)
        last = SimpleNamespace(x=10, y=12)
        app["begin_mask_selection"]()
        app["begin"](first)
        app["visual_frame_id"] += 1
        app["finish"](last)
        self.assertIs(app["mask_mode"], True)
        self.assertEqual(bar_updates, [(True, 0)])
        self.assertEqual(app["vision_masks"], [(20, 20, 24, 24)])
        app["begin"](first)
        app["finish"](last)
        self.assertIs(app["mask_mode"], False)
        self.assertEqual(bar_updates, [(True, 0), (False, 1)])
        self.assertEqual(app["vision_masks"], [(20, 20, 24, 24), (5, 6, 10, 12)])
        self.assertEqual(app["frame"].getpixel((6, 8)), (0, 0, 0))
        self.assertEqual(app["frame"].getpixel((12, 12)), (240, 240, 240))
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assert_vision_state(app, "disabled", consent_state="normal")

        app["vision_scope_reviewed"].set(True)
        app["begin_mask_selection"]()
        self.assert_vision_state(app, "disabled")
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["cancel_mask_selection"]()
        self.assertEqual(bar_updates, [(True, 0), (False, 1), (True, 1), (False, 1)])
        self.assertEqual(app["vision_masks"], [(20, 20, 24, 24), (5, 6, 10, 12)])

    def test_pending_mask_revokes_open_confirmation_even_if_cancelled_before_return(self):
        app, client = self.fixture()

        def open_mask_while_reviewing(_root, _request, *, is_current):
            self.assertTrue(is_current())
            app["begin_mask_selection"]()
            self.assertFalse(is_current())
            app["cancel_mask_selection"]()
            self.assertFalse(is_current())
            return True

        app["review_ai_request"].side_effect = open_mask_while_reviewing
        app["inspect_with_ai"]()
        app["review_ai_request"].assert_called_once()
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def test_mask_change_during_provider_preflight_cannot_authorize_transport(self):
        app, client = self.fixture()
        checks = []
        transport = Mock()

        def inspect_provider(*_args, preflight_is_current, authorize_send, **_kwargs):
            checks.append(preflight_is_current())
            app["begin_mask_selection"]()
            checks.append(preflight_is_current())
            app["cancel_mask_selection"]()
            authorized = authorize_send()
            checks.append(authorized)
            if authorized:
                return transport()
            raise PermissionError("Synthetic transport kept closed")

        client.inspect.side_effect = inspect_provider
        app["inspect_with_ai"]()
        app["Thread"].assert_called_once()
        mailbox = app["ai_active_mailbox"]
        self.assertIsInstance(mailbox, scope_preview.AIRequestMailbox)
        worker = app["Thread"].call_args.kwargs["target"]
        worker()
        client.inspect.assert_called_once()
        self.assertEqual(checks, [True, False, False])
        transport.assert_not_called()
        self.assertIs(mailbox.send_authorized, False)
        with self.assertRaises(Empty):
            mailbox.take()
        self.assertIsNone(app["ai_active_mailbox"])
        self.assertFalse(app["ai_worker_busy"])
        self.assertFalse(app["mask_mode"])
        self.assertFalse(app["vision_scope_reviewed"].get())

    def test_fresh_consent_after_cancel_authorizes_one_request(self):
        app, client = self.fixture()
        app["begin_mask_selection"]()
        app["cancel_mask_selection"]()
        app["inspect_with_ai"]()
        app["Thread"].assert_not_called()
        app["vision_scope_reviewed"].set(True)
        app["inspect_with_ai"]()
        app["Thread"].assert_called_once()
        authorized = []

        def inspect_provider(*_args, preflight_is_current, authorize_send, **_kwargs):
            self.assertTrue(preflight_is_current())
            authorized.extend((authorize_send(), authorize_send()))
            return object()

        client.inspect.side_effect = inspect_provider
        worker = app["Thread"].call_args.kwargs["target"]
        worker()
        worker()
        client.inspect.assert_called_once()
        self.assertEqual(authorized, [True, False])
        self.assertFalse(app["vision_scope_reviewed"].get())

    def test_signal_catch_frame_fit_does_not_limit_read_only_vision(self):
        # OpenAI-Codex_SourceCode01
        app, client = self.fixture()
        original_frame = app["frame"]
        app["vision_masks"] = ()
        app["ai_scope_monitor_button"].winfo_manager.return_value = ""
        app["ai_scope_crop_hint"].winfo_manager.return_value = ""
        for size, expected, fit in (
            ((640, 480), "disabled", "larger"),
            ((479, 480), "disabled", "small"),
            ((640, 299), "disabled", "small"),
            ((480, 300), "normal", "exact"),
        ):
            with self.subTest(size=size), Image.new("RGB", size) as frame:
                app.update(
                    frame=frame, source_size=size, source_rect=(0, 0, *size),
                    vision_review_rendered_frame=(id(frame), app["visual_frame_id"]),
                )
                app["ai_scope_monitor_button"].reset_mock()
                app["ai_scope_crop_hint_text"].reset_mock()
                app["update_ai_buttons"]()
                for name in ("ai_inspect_button", "ai_page_inspect_button"):
                    app[name].configure.assert_called_with(state=expected)
                for name in ("ai_read_button", "ai_page_read_button"):
                    app[name].configure.assert_called_with(state="normal")
                if fit == "exact":
                    app["ai_scope_monitor_button"].pack_forget.assert_called_once_with()
                    app["ai_scope_crop_hint_text"].set.assert_not_called()
                else:
                    app["ai_scope_monitor_button"].pack.assert_called_once()
                    guidance = scope_preview._SIGNAL_REVIEW_CROP_GUIDANCE[fit]
                    app["ai_scope_crop_hint_text"].set.assert_called_once_with(guidance)
                    for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                        rendered = display_language.text(guidance, code)
                        self.assertIn("480", rendered)
                        if fit == "larger":
                            self.assertIn(display_language.text("Select 480x300 crop", code), rendered)
                        if code.startswith("zh-"):
                            self.assertNotEqual(rendered, guidance)
                    app["inspect_with_ai"]("signal_review")
                self.assertTrue(app["vision_scope_reviewed"].get())
        app["frame"] = original_frame
        app["ai_config"] = None
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled")
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["prepare_masked_png"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    # OpenAI-Codex_SourceCode01: both toolbars gate image consent independently of text review.
    def test_current_visible_image_and_explicit_consent_gate_both_vision_entry_points(self):
        app, client = self.fixture()
        consent = app["vision_scope_reviewed"]
        consent.set(False)
        app.update(
            active_page="ai_assist", source_rect=(12, 20, 492, 320), source_size=(1920, 1080),
            vision_masks=(),
        )
        app["canvas"].winfo_viewable.return_value = 0
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled")
        self.assertEqual(app["vision_review_guidance"].get(), scope_preview._VISION_REVIEW_IN_MONITOR)
        consent.set(True)  # Simulate a queued Monitor command delivered after leaving it.
        app["monitor_vision_consent_changed"]()
        self.assertFalse(consent.get())
        self.assert_vision_state(app, "disabled")

        app["active_page"] = "monitor"
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled")
        consent.set(True)
        app["monitor_vision_consent_changed"]()
        self.assertFalse(consent.get())
        app["canvas"].winfo_viewable.return_value = 1
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled", consent_state="normal")
        consent.set(True)
        app["monitor_vision_consent_changed"]()
        self.assert_vision_state(app, "normal")

        app["active_page"] = "ai_assist"
        app["canvas"].winfo_viewable.return_value = 0
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "normal", consent_state="disabled")
        self.assertIs(consent.get(), True)
        self.assertEqual(app["vision_review_guidance"].get(), "")

        for field in ("ai_worker_busy", "ai_review_busy", "historical_review_busy"):
            with self.subTest(field=field), patch.dict(app, {field: True}):
                app["update_ai_buttons"]()
                self.assert_vision_state(app, "disabled")
                self.assertIs(consent.get(), True)
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "normal", consent_state="disabled")
        self.assertIs(consent.get(), True)

        # Two overlapping exclusions cover the ROI without treating an overlap as extra area.
        app["vision_masks"] = [(0, 0, 300, 300), (240, 0, 480, 300)]
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled")
        self.assertEqual(app["vision_review_guidance"].get(), scope_preview._VISION_REVIEW_VISIBLE_PIXELS)
        self.assertFalse(consent.get())
        for purpose in ("signal_review", "scope_reading"):
            consent.set(True)
            app["inspect_with_ai"](purpose)
            self.assertEqual(app["status"].set.call_args.args[0], scope_preview._VISION_REVIEW_VISIBLE_PIXELS)
            self.assertFalse(consent.get())

        app["ai_config"] = SimpleNamespace(provider="custom", modality="text")
        app["update_ai_buttons"]()
        for name in _VISION_CONTROLS[:2]:
            app[name].configure.assert_called_with(state="normal")
        for name in _VISION_CONTROLS[2:]:
            app[name].configure.assert_called_with(state="disabled")
        app["inspect_with_ai"]("scope_reading")
        app["prepare_masked_png"].assert_not_called()
        app["review_ai_request"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    # OpenAI-Codex_SourceCode05: the retained-image link only navigates to Game Monitor.
    def test_vision_review_link_navigates_with_visible_or_fully_masked_retained_pixels(self):
        for masks, rendered, expected_problem, source_checks in (
            ([], True, scope_preview._VISION_REVIEW_IN_MONITOR, 1),
            ([(20, 20, 24, 24)], True, scope_preview._VISION_REVIEW_IN_MONITOR, 1),
            ([(0, 0, 300, 300), (240, 0, 480, 300)], True, scope_preview._VISION_REVIEW_VISIBLE_PIXELS, 0),
            ([], False, scope_preview._VISION_REVIEW_IN_MONITOR, 0),
        ):
            with self.subTest(masks=masks, rendered=rendered):
                app, client = self.fixture()
                app["begin_mask_selection"] = Mock(wraps=app["begin_mask_selection"])
                app.update(active_page="ai_assist", vision_masks=masks)
                if not rendered:
                    app["vision_review_rendered_frame"] = None
                consent = app["vision_scope_reviewed"]
                consent.set(False)
                button = app["ai_scope_monitor_button"]
                button.winfo_manager.return_value = ""
                app["canvas"].winfo_viewable.return_value = 0
                set_navigation_focus_unavailable(app["root"])
                app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page))
                install_monitor_return_callbacks(app)
                retained = {name: app[name] for name in (
                    "frame", "photo", "target", "source_label", "source_rect", "source_size",
                    "visual_frame_id", "visual_scope_generation", "vision_masks",
                )}

                app["update_ai_buttons"]()
                self.assertEqual(app["vision_review_guidance"].get(), expected_problem)
                self.assert_vision_state(app, "disabled")
                button.pack.assert_called_once_with(before=app["ai_page_toolbar"], anchor="w", pady=(0, 8))
                button.pack_forget.assert_not_called()
                app["show_page"].assert_not_called()
                app["open_monitor_from_ai_scope"]()
                app["show_page"].assert_called_once_with("monitor")
                self.assertEqual(app["active_page"], "monitor")
                for name, value in retained.items():
                    self.assertIs(app[name], value)
                self.assertIs(consent.get(), False)
                self.assertEqual(app["_current_visual_source_is_current"].call_count, source_checks)
                self.assertEqual(app["root"].mock_calls, [])
                for name in (
                    "pause_monitoring", "clear", "show", "begin_mask_selection",
                    "prepare_masked_png", "review_ai_request", "Thread",
                ):
                    app[name].assert_not_called()
                client.inspect.assert_not_called()

    def test_missing_frame_uses_empty_scope_and_live_preview_hides_extra_link(self):
        # OpenAI-Codex_SourceCode03: navigation is separate from image review eligibility.
        for live in (False, True):
            with self.subTest(live=live):
                app, client = self.fixture()
                app.update(active_page="ai_assist", preview_running=live, vision_review_rendered_frame=None)
                app["vision_scope_reviewed"].set(True)
                button = app["ai_scope_monitor_button"]
                button.winfo_manager.return_value = ""
                if not live:
                    app["frame"] = None

                app["update_ai_buttons"]()

                self.assert_vision_state(app, "disabled")
                self.assertIs(app["vision_scope_reviewed"].get(), False)
                if live:
                    button.pack.assert_not_called()
                    button.pack_forget.assert_called_once_with()
                else:
                    button.pack.assert_called_once_with(before=app["ai_page_toolbar"], anchor="w", pady=(0, 8))
                    self.assertEqual(
                        app["ai_scope_summary"].set.call_args.args[0],
                        "No selected scope. Return to Game Monitor and explicitly allow one window "
                        "or choose one display region.",
                    )
                for name in ("prepare_masked_png", "review_ai_request", "Thread"):
                    app[name].assert_not_called()
                client.inspect.assert_not_called()

    def test_monitor_consent_hint_is_shown_once_and_hides_after_a_separate_click(self):
        app, client = self.fixture()
        consent = app["vision_scope_reviewed"]
        consent.set(False)
        app["vision_masks"] = ()
        label = app["monitor_vision_consent_label"]

        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled", consent_state="normal")
        self.assertEqual(
            app["monitor_vision_consent_copy"].get(),
            monitor_ui.text("vision_consent_hint", display_language.current()),
        )
        # OpenAI-Codex_SourceCode03: toggle the label inside its reserved row.
        label.pack.assert_called_once_with(anchor="w", fill="x")
        label.winfo_manager.return_value = "pack"
        app["update_ai_buttons"]()
        label.pack.assert_called_once()
        self.assertIs(consent.get(), False)

        consent.set(True)
        app["monitor_vision_consent_changed"]()
        self.assert_vision_state(app, "normal")
        label.pack_forget.assert_called_once_with()
        self.assertEqual(app["monitor_vision_consent_copy"].get(), "")
        app["prepare_masked_png"].assert_not_called()
        app["review_ai_request"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def test_vision_review_link_hides_when_consent_or_scope_is_inapplicable(self):
        app, _ = self.fixture()
        app["active_page"] = "ai_assist"
        consent = app["vision_scope_reviewed"]
        button = app["ai_scope_monitor_button"]
        button.winfo_manager.return_value = ""
        source_check = app["_current_visual_source_is_current"]
        consent.set(False)
        app["update_ai_buttons"]()
        button.pack.assert_called_once()

        consent.set(True)
        app["update_ai_buttons"]()
        self.assertEqual(app["vision_review_guidance"].get(), "")
        self.assert_vision_state(app, "normal", consent_state="disabled")
        button.pack_forget.assert_called_once()

        source_check.return_value = False
        source_check.reset_mock()
        button.reset_mock()
        app["update_ai_buttons"]()
        self.assertEqual(app["vision_review_guidance"].get(), scope_preview._VISION_REVIEW_IN_MONITOR)
        self.assert_vision_state(app, "disabled")
        self.assertIs(consent.get(), False)
        source_check.assert_called_once_with(app["target"], app["source_label"])
        button.pack.assert_called_once_with(before=app["ai_page_toolbar"], anchor="w", pady=(0, 8))
        button.pack_forget.assert_not_called()
        button.invoke.assert_not_called()

        source_check.return_value = True
        for changed, guidance in (
            ({"crop_mode": True}, scope_preview._VISION_REVIEW_IN_MONITOR),
            ({"ai_config": SimpleNamespace(provider="ollama_local", modality="vision")}, ""),
            ({"ai_config": SimpleNamespace(provider="custom", modality="text")}, ""),
        ):
            with self.subTest(changed=changed), patch.dict(app, changed):
                source_check.reset_mock()
                button.reset_mock()
                app["update_ai_buttons"]()
                self.assertEqual(app["vision_review_guidance"].get(), guidance)
                source_check.assert_not_called()
                button.pack.assert_not_called()
                button.pack_forget.assert_called_once()

    def test_stale_paused_source_can_navigate_without_restoring_consent_or_sending(self):
        app, client = self.fixture()
        app.update(active_page="ai_assist", start_monitoring=Mock(), confirm_monitor_window=Mock())
        app["_current_visual_source_is_current"].return_value = False
        app["ai_scope_monitor_button"].winfo_manager.return_value = ""
        set_navigation_focus_unavailable(app["root"])
        app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page))
        install_monitor_return_callbacks(app)
        retained = {name: app[name] for name in (
            "frame", "photo", "target", "source_label", "source_rect", "source_size",
            "visual_frame_id", "visual_scope_generation", "vision_masks",
        )}
        consent = app["vision_scope_reviewed"]
        self.assertIs(consent.get(), True)

        app["update_ai_buttons"]()
        self.assertIs(consent.get(), False)
        self.assert_vision_state(app, "disabled")
        app["ai_scope_monitor_button"].pack.assert_called_once_with(
            before=app["ai_page_toolbar"], anchor="w", pady=(0, 8),
        )
        app["show_page"].assert_not_called()
        app["open_monitor_from_ai_scope"]()

        app["show_page"].assert_called_once_with("monitor")
        self.assertEqual(app["active_page"], "monitor")
        self.assertIs(consent.get(), False)
        for name, value in retained.items():
            self.assertIs(app[name], value)
        app["_current_visual_source_is_current"].assert_called_once_with(app["target"], app["source_label"])
        self.assertEqual(app["root"].mock_calls, [])
        for name in (
            "confirm_monitor_window", "start_monitoring", "pause_monitoring", "clear", "show",
            "prepare_masked_png", "review_ai_request", "Thread",
        ):
            app[name].assert_not_called()
        client.inspect.assert_not_called()

    def test_retained_monitor_return_revalidates_source_and_owned_focus_before_scrolling(self):
        for outcome in ("current", "revoked", "modal", "focus changed", "closing", "shutdown",
                        "ordinary AI busy", "AI review busy", "historical review busy"):
            with self.subTest(outcome=outcome):
                app, client = self.fixture()
                root = training_guide_root()
                link, navigation, toggle = Mock(), Mock(), Mock()
                for widget in (link, navigation, toggle):
                    widget.winfo_toplevel.return_value = root
                    widget.winfo_viewable.return_value = True
                root.focus_displayof.return_value = link
                root.after_idle.return_value = "vision-return"
                root.winfo_rootx.return_value = root.winfo_rooty.return_value = 0
                root.winfo_width.return_value, root.winfo_height.return_value = 480, 300
                viewport = app["monitor_scroll_canvas"]
                viewport.master = root
                viewport.canvasx.return_value = viewport.canvasy.return_value = 0
                app.update(
                    root=root, active_page="ai_assist", frame_search_page_revision=5,
                    desktop_shell=SimpleNamespace(nav_buttons={"monitor": navigation}, _nav_toggle=toggle),
                    monitor_tools=Mock(), start_monitoring=Mock(), confirm_monitor_window=Mock(),
                )
                app["vision_scope_reviewed"].set(False)
                app["vision_scope_review_check"].instate.return_value = True
                install_monitor_return_callbacks(app)
                original_scope = app["retained_scope_snapshot"]()

                def switch_page(page):
                    app.update(active_page=page, frame_search_page_revision=6)
                    root.focus_displayof.return_value = navigation

                app["show_page"] = Mock(side_effect=switch_page)
                app["open_monitor_from_ai_scope"]()
                app["show_page"].assert_called_once_with("monitor")
                deferred = root.after_idle.call_args.args[0]
                root.after_idle.assert_called_once_with(deferred)
                app["reveal_monitor_keyboard_focus"].assert_not_called()

                if outcome == "revoked":
                    app["_current_visual_source_is_current"].return_value = False
                elif outcome == "modal":
                    root.grab_current.return_value = object()
                elif outcome == "focus changed":
                    root.focus_displayof.return_value = link
                elif outcome == "closing":
                    app["close_confirmation_active"][0] = True
                elif outcome == "shutdown":
                    app["frame_search_shutdown"] = True
                elif outcome == "ordinary AI busy":
                    app["ai_worker_busy"] = True
                elif outcome == "AI review busy":
                    app["ai_review_busy"] = True
                elif outcome == "historical review busy":
                    app["historical_review_busy"] = True
                deferred()
                deferred()  # Already delivered idle callbacks cannot scroll again.

                if outcome == "current":
                    app["reveal_monitor_keyboard_focus"].assert_called_once_with(
                        vision_consent=True, vision_guidance=True,
                    )
                    self.assertEqual(app["monitor_vision_consent_copy"].get(),
                                     monitor_ui.text("vision_consent_hint", display_language.current()))
                else:
                    app["reveal_monitor_keyboard_focus"].assert_not_called()
                    self.assertEqual(app["monitor_vision_consent_copy"].get(), "")
                self.assertIsNone(app["monitor_vision_return_job"][0])
                self.assertFalse(app["vision_scope_reviewed"].get())
                self.assertTrue(app["retained_scope_snapshot_is_current"](original_scope))
                navigation.focus_set.assert_not_called()
                app["vision_scope_review_check"].invoke.assert_not_called()
                app["monitor_tools"].toggle.invoke.assert_not_called()
                for name in ("start_monitoring", "confirm_monitor_window", "prepare_masked_png",
                             "review_ai_request", "Thread"):
                    app[name].assert_not_called()
                client.inspect.assert_not_called()

    def test_clipped_monitor_preview_requires_another_explicit_consent_click(self):
        app, client = self.fixture()
        canvas = app["canvas"]
        consent = app["vision_scope_reviewed"]
        consent.set(False)
        canvas.winfo_rooty.return_value = 180
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled", consent_state="normal")
        self.assertFalse(app["monitor_vision_consent_is_visible"]())

        def reveal(*, vision_consent):
            self.assertIs(vision_consent, True)
            self.assertIs(consent.get(), False)
            canvas.winfo_rooty.return_value = 179

        app["reveal_monitor_keyboard_focus"].side_effect = reveal
        consent.set(True)
        app["monitor_vision_consent_changed"]()
        app["reveal_monitor_keyboard_focus"].assert_called_once_with(vision_consent=True)
        app["status"].set.assert_called_with(
            "Review the selected image and blacked-out exclusions, then check the one-request vision consent box."
        )
        self.assertTrue(app["monitor_vision_consent_is_visible"]())
        self.assert_vision_state(app, "disabled", consent_state="normal")
        self.assertIs(consent.get(), False)

        consent.set(True)
        app["monitor_vision_consent_changed"]()
        self.assertIs(consent.get(), True)
        self.assert_vision_state(app, "normal")
        canvas.winfo_rooty.return_value = 180
        app["update_ai_buttons"]()
        self.assertIs(consent.get(), True)
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def test_entering_crop_mode_immediately_disables_vision_consent_and_send(self):
        app, client = self.fixture()
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "normal")
        app["select_fixed_crop"]()
        self.assertTrue(app["crop_mode"])
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assert_vision_state(app, "disabled")

        app["vision_scope_reviewed"].set(True)
        app["inspect_with_ai"]("scope_reading")
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["prepare_masked_png"].assert_not_called()
        app["review_ai_request"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def test_stale_pixels_authorization_and_unverified_models_cannot_enable_vision(self):
        app, client = self.fixture()
        consent = app["vision_scope_reviewed"]
        for reason, change in (
            ("missing image", {"frame": None}),
            ("not displayed", {"vision_review_rendered_frame": None}),
            ("changed frame", {"visual_frame_id": 2}),
            ("invalid rectangle", {"source_rect": (0, 0, 481, 300)}),
            ("unfinished crop", {"crop_mode": True}),
            ("revoked source", {"_current_visual_source_is_current": Mock(return_value=False)}),
            ("missing settings", {"ai_config": None}),
            ("unverified local model", {"ai_config": SimpleNamespace(provider="ollama_local", modality="vision")}),
        ):
            with self.subTest(reason=reason), patch.dict(app, change):
                consent.set(True)
                app["update_ai_buttons"]()
                self.assert_vision_state(app, "disabled")
                self.assertFalse(consent.get())
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled", consent_state="normal")
        self.assertFalse(consent.get())
        app["prepare_masked_png"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def test_local_proof_must_match_and_cancel_does_not_spend_vision_consent(self):
        app, client = self.fixture()
        identity = scope_preview.LocalModelIdentity("fixture", "opaque-test-digest", 20)
        endpoint = "http://127.0.0.1:11434"
        app["ai_config"] = SimpleNamespace(
            provider="ollama_local", modality="vision", model=identity.name, endpoint=endpoint, validate=Mock(),
        )
        proof = scope_preview.VerifiedLocalModel(identity, ("vision",), "vision", endpoint)
        app["ai_local_model_proof"] = scope_preview.VerifiedLocalModel(
            identity, ("vision",), "vision", endpoint + "/other",
        )
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled")
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["ai_local_model_proof"] = proof
        app["update_ai_buttons"]()
        self.assert_vision_state(app, "disabled", consent_state="normal")

        def cancel_review(_root, _review, *, is_current):
            self.assertTrue(is_current())
            self.assertTrue(app["vision_scope_reviewed"].get())
            self.assert_vision_state(app, "disabled")
            return False

        app["vision_scope_reviewed"].set(True)
        app["review_ai_request"].side_effect = cancel_review
        app["inspect_with_ai"]("signal_review")
        app["review_ai_request"].assert_called_once()
        self.assertTrue(app["vision_scope_reviewed"].get())
        self.assertFalse(app["ai_worker_busy"])
        self.assert_vision_state(app, "normal")
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

    def local_text_signal(self):
        app, client = self.fixture()
        identity = scope_preview.LocalModelIdentity("fixture", "opaque-test-digest", 20)
        endpoint = "http://127.0.0.1:11434/api/chat"
        proof = scope_preview.VerifiedLocalModel(identity, ("completion",), "text", endpoint)
        app["ai_local_model_proof"] = proof
        app["ai_config"] = SimpleNamespace(
            provider="ollama_local", mode="local", modality="text", model=identity.name,
            endpoint=endpoint, api_key="", validate=Mock(),
        )
        client.can_extend_local_signal_wait.return_value = True
        return app, client, proof

    # OpenAI-Codex_SourceCode01: old harness clients keep the default request and wait contract.
    def test_local_signal_without_a_selection_keeps_the_default_path(self):
        for offer in ("eligible_unchecked", "legacy", "truthy_capability"):
            with self.subTest(offer=offer):
                app, client, proof = self.local_text_signal()
                clock = app["review_test_clock"]
                if offer == "legacy":
                    app["MultimodalClient"].return_value = SimpleNamespace(
                        prepare_request=client.prepare_request, inspect=client.inspect,
                    )
                elif offer == "truthy_capability":
                    client.can_extend_local_signal_wait.return_value = 1

                def review(_root, _review, *, is_current, **options):
                    self.assertTrue(is_current())
                    self.assertEqual(set(options), {"on_extend_local_signal"}
                                     if offer == "eligible_unchecked" else set())
                    clock.set(200.0)
                    self.assertFalse(app["ai_active_mailbox"].deadline_reached())
                    return True

                app["review_ai_request"].side_effect = review
                app["inspect_with_ai"]("signal_review")
                app["Thread"].assert_called_once()
                app["Thread"].call_args.kwargs["target"]()
                client.inspect.assert_called_once()
                self.assertNotIn("local_signal_wait_selection", client.inspect.call_args.kwargs)
                client.select_local_signal_wait.assert_not_called()
                client.cancel_local_signal_wait.assert_not_called()
                if offer == "legacy":
                    client.can_extend_local_signal_wait.assert_not_called()
                    self.assertEqual(set(app["review_ai_request"].call_args.kwargs), {"is_current"})
                else:
                    client.can_extend_local_signal_wait.assert_called_once_with(
                        client.prepare_request.return_value, proof=proof,
                    )
                app["prepare_masked_png"].assert_not_called()
                mailbox = app["ai_active_mailbox"]
                clock.set(229.999)
                self.assertFalse(mailbox.deadline_reached())
                clock.set(230.0)
                self.assertTrue(mailbox.deadline_reached())

    def test_local_signal_selection_binds_one_worker_and_times_out_after_send(self):
        app, client, proof = self.local_text_signal()
        clock = app["review_test_clock"]
        selection = object.__new__(scope_preview.LocalSignalWaitSelection)
        client.select_local_signal_wait.return_value = selection

        def review(_root, facts, *, is_current, on_extend_local_signal):
            self.assertTrue(is_current())
            self.assertIs(facts, app["build_request_review"].return_value)
            clock.set(200.0)
            self.assertFalse(app["ai_active_mailbox"].deadline_reached())
            self.assertIs(on_extend_local_signal(facts), True)
            self.assertFalse(app["ai_active_mailbox"].deadline_reached())
            return True

        app["review_ai_request"].side_effect = review
        app["inspect_with_ai"]("signal_review")
        prepared = client.prepare_request.return_value
        app["Thread"].assert_called_once()
        client.can_extend_local_signal_wait.assert_called_once_with(prepared, proof=proof)
        client.select_local_signal_wait.assert_called_once()
        preflight = client.select_local_signal_wait.call_args.kwargs["preflight_is_current"]
        client.select_local_signal_wait.assert_called_once_with(
            prepared, proof=proof, preflight_is_current=preflight,
        )
        app["prepare_masked_png"].assert_not_called()
        mailbox = app["ai_active_mailbox"]
        poll = app["root"].after.call_args.args[1]
        clock.set(230.0)
        self.assertFalse(mailbox.deadline_reached())

        def inspect_provider(*args, **kwargs):
            self.assertEqual(args[0], None)
            self.assertIs(kwargs["local_signal_wait_selection"], selection)
            self.assertIs(kwargs["prepared_request"], prepared)
            self.assertIs(kwargs["preflight_is_current"], preflight)
            self.assertTrue(preflight())
            self.assertTrue(kwargs["authorize_send"]())
            self.assertFalse(kwargs["authorize_send"]())
            clock.set(269.999)
            self.assertFalse(mailbox.deadline_reached())
            clock.set(270.0)
            poll()
            self.assertIsNone(app["ai_active_mailbox"])
            self.assertTrue(app["ai_review_endpoints"])
            return object()

        client.inspect.side_effect = inspect_provider
        app["Thread"].call_args.kwargs["target"]()
        client.inspect.assert_called_once()
        client.cancel_local_signal_wait.assert_called_once_with(selection)
        self.assertEqual(app["status"].set.call_args.args[0], scope_preview._AI_REVIEW_TIMEOUT_AUTHORIZED)
        self.assertFalse(app["ai_review_endpoints"])
        app["render_ai_result"].assert_not_called()
        with self.assertRaises(Empty):
            mailbox.take()

    def test_local_signal_selection_cannot_send_after_native_scope_changes(self):
        app, client, _proof = self.local_text_signal()
        selection = object.__new__(scope_preview.LocalSignalWaitSelection)
        client.select_local_signal_wait.return_value = selection
        transfer = Mock()

        def review(_root, facts, *, is_current, on_extend_local_signal):
            self.assertTrue(is_current())
            return on_extend_local_signal(facts)

        def inspect_provider(*_args, preflight_is_current, authorize_send, **kwargs):
            self.assertIs(kwargs["local_signal_wait_selection"], selection)
            self.assertTrue(preflight_is_current())
            app["primary_display_scope_is_current"].return_value = False
            self.assertFalse(preflight_is_current())
            if authorize_send():
                return transfer()
            return object()

        app["review_ai_request"].side_effect = review
        client.inspect.side_effect = inspect_provider
        app["inspect_with_ai"]("signal_review")
        app["Thread"].assert_called_once()
        mailbox = app["ai_active_mailbox"]
        app["Thread"].call_args.kwargs["target"]()
        client.inspect.assert_called_once()
        transfer.assert_not_called()
        self.assertFalse(mailbox.send_authorized)
        self.assertFalse(app["ai_send_gate"].authorize(mailbox.request_token))
        client.cancel_local_signal_wait.assert_called_once_with(selection)
        self.assertFalse(app["ai_review_endpoints"])
        app["render_ai_result"].assert_not_called()

    def test_local_signal_wait_is_revoked_if_confirmation_or_start_fails(self):
        for failure in ("declined", "stale_proof", "wrong_review", "dialog_error", "startup_error", "duplicate"):
            with self.subTest(failure=failure):
                app, client, _proof = self.local_text_signal()
                selection = object.__new__(scope_preview.LocalSignalWaitSelection)

                def select_wait(_prepared, *, proof, preflight_is_current):
                    self.assertTrue(preflight_is_current())
                    if failure == "stale_proof":
                        app["ai_local_model_proof"] = None
                    return selection

                def review(_root, facts, *, is_current, on_extend_local_signal):
                    self.assertTrue(is_current())
                    candidate = object() if failure == "wrong_review" else facts
                    accepted = on_extend_local_signal(candidate)
                    self.assertIs(accepted, failure not in ("stale_proof", "wrong_review"))
                    if failure == "dialog_error":
                        raise RuntimeError("synthetic dialog failure")
                    if failure == "duplicate":
                        self.assertIs(on_extend_local_signal(facts), False)
                    # A mismatched callback cannot fall back even if a dialog returns True.
                    return failure != "declined"

                client.select_local_signal_wait.side_effect = select_wait
                app["review_ai_request"].side_effect = review
                if failure == "startup_error":
                    app["root"].after.side_effect = RuntimeError("synthetic scheduling failure")
                app["inspect_with_ai"]("signal_review")
                app["review_ai_request"].assert_called_once()
                app["Thread"].assert_not_called()
                client.inspect.assert_not_called()
                if failure == "wrong_review":
                    client.select_local_signal_wait.assert_not_called()
                    client.cancel_local_signal_wait.assert_not_called()
                else:
                    client.select_local_signal_wait.assert_called_once()
                    client.cancel_local_signal_wait.assert_called_once_with(selection)
                self.assertIsNone(app["ai_active_mailbox"])
                self.assertFalse(app["ai_worker_busy"])
                self.assertFalse(app["ai_send_gate"].authorize(app["ai_request_serial"]))

    # OpenAI-Codex_SourceCode01: advance the request clock and run queued callbacks without sleeping.
    def test_confirmation_wait_is_excluded_and_unsent_review_expires_at_the_deadline(self):
        app, client = self.fixture()
        clock = app["review_test_clock"]

        def review(_root, _facts, *, is_current):
            clock.set(200.0)
            self.assertFalse(app["ai_active_mailbox"].deadline_reached())
            self.assertTrue(is_current())
            return True

        app["review_ai_request"].side_effect = review
        app["inspect_with_ai"]("scope_reading")
        app["review_ai_request"].assert_called_once()
        app["Thread"].assert_called_once()
        app["root"].after.assert_called_once()
        mailbox = app["ai_active_mailbox"]
        self.assertIsInstance(mailbox, scope_preview.AIRequestMailbox)
        dispatch = app["Thread"].call_args.kwargs["target"]
        waiting = app["root"].after.call_args.args[1]
        clock.set(229.999)
        waiting()
        self.assertIs(app["ai_active_mailbox"], mailbox)
        self.assertTrue(app["ai_worker_busy"])
        self.assertLessEqual(app["root"].after.call_args.args[0], 2)

        clock.set(230.0)
        app["root"].after.call_args.args[1]()
        self.assertIsNone(app["ai_active_mailbox"])
        self.assertIsNone(app["ai_worker_after"])
        self.assertFalse(app["ai_worker_busy"])
        self.assertEqual(app["status"].set.call_args.args[0], scope_preview._AI_REVIEW_TIMEOUT_UNSENT)
        self.assertFalse(app["ai_send_gate"].authorize(mailbox.request_token))
        dispatch()
        client.inspect.assert_not_called()
        app["render_ai_result"].assert_not_called()

    def test_deadline_starts_before_first_native_recheck_after_confirmation(self):
        for native_verdict in (True, False):
            with self.subTest(native_verdict=native_verdict):
                app, client = self.fixture()
                clock = app["review_test_clock"]

                def source_check(*_args):
                    clock.set(230.0)
                    return native_verdict

                def review(_root, _facts, *, is_current):
                    clock.set(200.0)
                    self.assertTrue(is_current())
                    app["primary_display_scope_is_current"].side_effect = source_check
                    return True

                app["review_ai_request"].side_effect = review
                app["inspect_with_ai"]("scope_reading")
                app["review_ai_request"].assert_called_once()
                app["root"].after.assert_not_called()
                self.assertEqual(app["status"].set.call_args.args[0], scope_preview._AI_REVIEW_TIMEOUT_UNSENT)
                self.assertIsNone(app["ai_active_mailbox"])
                self.assertFalse(app["ai_worker_busy"])
                app["clear"].assert_not_called()
                app["Thread"].assert_not_called()
                client.inspect.assert_not_called()

    def test_expiry_during_native_recheck_wins_before_transport_authorization(self):
        app, client = self.fixture()
        app["inspect_with_ai"]()
        mailbox = app["ai_active_mailbox"]
        expire = app["root"].after.call_args.args[1]
        observed = []

        def finish_native_check(*args, **kwargs):
            unlocked = mailbox._lock.acquire(blocking=False)
            observed.append(unlocked)
            if not unlocked:
                return False
            mailbox._lock.release()
            allowed = scope_preview.authorize_ai_transport(*args, **kwargs)
            observed.append(allowed)
            app["review_test_clock"].set(130.0)
            expire()
            return allowed

        def inspect_provider(*_args, preflight_is_current, authorize_send, **_kwargs):
            self.assertTrue(preflight_is_current())
            observed.append(authorize_send())
            return object()

        client.inspect.side_effect = inspect_provider
        app["authorize_ai_transport"] = finish_native_check
        app["Thread"].call_args.kwargs["target"]()
        self.assertEqual(observed, [True, True, False])
        self.assertFalse(mailbox.send_authorized)
        self.assertEqual(app["status"].set.call_args.args[0], scope_preview._AI_REVIEW_TIMEOUT_UNSENT)
        self.assertFalse(app["ai_worker_busy"])
        self.assertFalse(app["ai_review_endpoints"])
        app["render_ai_result"].assert_not_called()

    def test_authorized_timeout_keeps_endpoint_reserved_until_its_worker_finishes(self):
        app, client = self.fixture()
        app["monitor_vision_consent_changed"]()
        app["active_page"] = "ai_assist"
        app["canvas"].winfo_viewable.return_value = 0
        clock = app["review_test_clock"]
        app["inspect_with_ai"]("scope_reading")
        app["review_ai_request"].assert_called_once()
        app["Thread"].assert_called_once()
        app["root"].after.assert_called_once()
        mailbox = app["ai_active_mailbox"]
        self.assertIsInstance(mailbox, scope_preview.AIRequestMailbox)
        expired_poll = app["root"].after.call_args.args[1]
        original_worker = app["Thread"].call_args.kwargs["target"]
        steps = []

        def inspect_provider(*_args, preflight_is_current, authorize_send, **_kwargs):
            self.assertTrue(preflight_is_current())
            self.assertTrue(authorize_send())
            self.assertFalse(authorize_send())
            clock.set(130.0)
            expired_poll()
            steps.append(app["status"].set.call_args.args[0])
            self.assertIsNone(app["ai_active_mailbox"])
            self.assertFalse(app["ai_worker_busy"])
            app["active_page"] = "monitor"
            app["canvas"].winfo_viewable.return_value = 1
            app["vision_scope_reviewed"].set(True)
            app["monitor_vision_consent_changed"]()
            app["active_page"] = "ai_assist"
            app["canvas"].winfo_viewable.return_value = 0
            app["inspect_with_ai"]("scope_reading")
            steps.append(app["status"].set.call_args.args[0])
            app["Thread"].assert_called_once()
            self.assertFalse(mailbox.publish((mailbox.request_token, object(), None, None)))
            return object()

        client.inspect.side_effect = inspect_provider
        original_worker()
        self.assertEqual(steps, [scope_preview._AI_REVIEW_TIMEOUT_AUTHORIZED, scope_preview._AI_REVIEW_ENDPOINT_BUSY])
        self.assertFalse(app["ai_review_endpoints"])
        app["render_ai_result"].assert_not_called()
        with self.assertRaises(Empty):
            mailbox.take()

        app["inspect_with_ai"]("scope_reading")
        fresh = app["ai_active_mailbox"]
        self.assertIsNotNone(fresh)
        self.assertIsNot(fresh, mailbox)
        self.assertEqual(app["Thread"].call_count, 2)
        expired_poll()
        self.assertIs(app["ai_active_mailbox"], fresh)
        self.assertTrue(app["ai_worker_busy"])

    def test_result_waiting_in_mailbox_cannot_be_applied_at_the_deadline(self):
        app, client = self.fixture()
        app["inspect_with_ai"]()
        mailbox = app["ai_active_mailbox"]

        def inspect_provider(*_args, authorize_send, **_kwargs):
            self.assertTrue(authorize_send())
            return object()

        client.inspect.side_effect = inspect_provider
        app["Thread"].call_args.kwargs["target"]()
        self.assertFalse(mailbox._results.empty())
        app["review_test_clock"].set(130.0)
        app["root"].after.call_args.args[1]()
        self.assertEqual(app["status"].set.call_args.args[0], scope_preview._AI_REVIEW_TIMEOUT_AUTHORIZED)
        self.assertIsNone(app["ai_inspection"])
        self.assertIsNone(app["ai_active_mailbox"])
        app["render_ai_result"].assert_not_called()

    def test_deadline_reached_during_result_scope_check_discards_the_reply(self):
        for native_verdict in (True, False):
            with self.subTest(native_verdict=native_verdict):
                app, client = self.fixture()
                app["inspect_with_ai"]()
                mailbox = app["ai_active_mailbox"]

                def inspect_provider(*_args, authorize_send, **_kwargs):
                    self.assertTrue(authorize_send())
                    return object()

                client.inspect.side_effect = inspect_provider
                app["Thread"].call_args.kwargs["target"]()
                self.assertFalse(mailbox._results.empty())
                app["review_test_clock"].set(129.0)

                def source_check(*_args):
                    app["review_test_clock"].set(130.0)
                    return native_verdict

                app["primary_display_scope_is_current"].side_effect = source_check
                app["root"].after.call_args.args[1]()
                self.assertEqual(app["status"].set.call_args.args[0],
                                 scope_preview._AI_REVIEW_TIMEOUT_AUTHORIZED)
                self.assertIsNone(app["ai_active_mailbox"])
                self.assertIsNone(app["ai_inspection"])
                app["clear"].assert_not_called()
                app["render_ai_result"].assert_not_called()

    def test_mask_labels_have_five_language_entries(self):
        # OpenAI-Codex_SourceCode01: the source key uses British spelling.
        cancelled_gb = (
            "Mask selection cancelled. Applied masks were kept. "
            "Review the image before giving new vision consent."
        )
        cancelled_us = (
            "Mask selection canceled. Applied masks were kept. "
            "Review the image before giving new vision consent."
        )
        for english in (
            "Mask next drag", "Cancel mask selection",
            "Finish or cancel mask selection in Game Monitor before using AI review.",
            cancelled_gb,
            "The selected image is not ready for AI review.",
            "The frame changed. Pause the preview and drag again, or cancel mask selection.",
        ):
            expected_us = cancelled_us if english == cancelled_gb else english
            self.assertEqual(display_language.text(english, "en-US"), expected_us)
            self.assertEqual(display_language.text(english, "en-GB"), english)
            for language in ("zh-HK", "zh-TW", "zh-CN"):
                with self.subTest(label=english, language=language):
                    self.assertNotEqual(display_language.text(english, language), english)


# OpenAI-Codex_SourceCode01
class EmptyStateActionTests(unittest.TestCase):
    class Button:
        def __init__(self, parent, *, name=None, text=None, command=None, takefocus=False, **_options):
            self.parent = parent
            self.name = name
            self.text = text
            self.command = command
            self.takefocus = takefocus
            self.pack_options = None

        def winfo_manager(self):
            return "pack" if self.pack_options is not None else ""

        def pack(self, **options):
            before = options.get("before")
            if before is not None and getattr(before, "parent", self.parent) is not self.parent:
                raise AssertionError("Pack anchors must share the widget's parent")
            self.pack_options = options

        def pack_forget(self):
            self.pack_options = None

        def invoke(self):
            self.command()

    def add_widget(self, app, variable):
        # OpenAI-Codex_SourceCode04: use the production parent for each isolated widget.
        assignment = next(
            node for node in _MAIN.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == variable for target in node.targets)
        )
        parent = assignment.value.args[0]
        self.assertIsInstance(parent, ast.Name)
        app["ttk"] = SimpleNamespace(Button=self.Button, Label=self.Button)
        exec(compile(ast.Module(body=[assignment], type_ignores=[]), str(_SOURCE), "exec"), app)
        self.assertIs(app[variable].parent, app[parent.id])
        return app[variable]

    def add_button(self, app, variable, widget_name, caption):
        button = self.add_widget(app, variable)
        self.assertEqual(button.name, widget_name)
        self.assertEqual(button.text, caption)
        self.assertIs(button.takefocus, True)
        return button

    def test_historical_action_opens_configuration_in_the_current_workspace(self):
        workspace = object()
        app = dict(AI_ASSIST_AVAILABLE=True, active_page="learning_data", historical_review_actions=object(),
                   learning_content=workspace, learning_tabs=Mock(), configure_ai=Mock(), show_page=Mock())
        app["learning_tabs"].select.return_value = str(workspace)
        install_callbacks(app, ("open_historical_ai_configuration",))
        button = self.add_button(app, "historical_config_button", "historical_configure_ai", "Configure AI…")
        button.invoke()
        app["configure_ai"].assert_called_once_with(button)
        app["show_page"].assert_not_called()
        app["learning_tabs"].select.return_value = "visual_projects"
        button.invoke()
        app["active_page"] = "home"
        app["learning_tabs"].select.return_value = str(workspace)
        button.invoke()
        app["configure_ai"].assert_called_once_with(button)
        app["show_page"].assert_not_called()

    def supplementary_guidance_app(self):
        from shadowplayer_worker.learning.play_style import PlayStyle
        from shadowplayer_worker.teaching.teach_rounds import MAX_REVISION

        root = training_guide_root()

        app = dict(
            vars(scope_preview), model=None, pending_teach_outcome=None,
            PlayStyle=PlayStyle, MAX_TEACH_ROUND_REVISION=MAX_REVISION,
            teach_round_active=False, teach_round_busy=False, teach_round_serial=0, teach_round_revision=0,
            root=root, tk=tk, frame_search_shutdown=False, frame_search_page_revision=0,
            refresh_home_primary_action=Mock(), home_learning_card=object(), learning_content=object(),
            close_confirmation_active=[False], numeric_selection_epoch=[0],
            _schedule_training_guide_focus=scope_preview._schedule_training_guide_focus,
            teach_controller=SimpleNamespace(start_supplement=Mock()),
            imitation_strategy=Value("PlayStyle"), temporal_runtime_policy=None,
            imitation_strategy_status=Value(""), language=display_language, shell_text=shell_text,
        )
        # OpenAI-Codex_SourceCode04: give the Home pack anchor its actual parent.
        app["home_step_hint_label"] = self.Button(app["home_learning_card"])
        install_callbacks(app, (
            "supplementary_teach_guidance", "pending_teach_guidance", "unavailable_temporal_guidance",
            "current_imitation_guidance", "refresh_imitation_guidance", "refresh_home_onboarding",
            "follow_training_guide", "training_guide_focus_target",
        ))
        return app

    def test_learning_teach_action_handles_zero_short_and_ready_models_and_uses_draft_guard(self):
        workspace = object()
        app = self.supplementary_guidance_app()
        app.update(
            active_page="learning_data", learning_content=workspace, learning_tabs=Mock(),
            learning_summary=Mock(), learning_quality_summary=Mock(), learning_quality_label=object(),
            model=None, model_source="", format_quality_summary=Mock(),
            workspace_panel=Mock(), page_frames={"teach": object()}, cancel_visual_mouse_click=Mock(),
        )
        app["learning_tabs"].select.return_value = str(workspace)
        app["workspace_panel"].confirm_pending_changes.return_value = False
        install_callbacks(app, ("open_teach_from_learning", "refresh_learning_summary", "show_page"))
        button = self.add_button(app, "learning_open_teach_button", "learning_open_teach", "Open Teach")
        for model in (None, SimpleNamespace(sample_count=0, ready=False),
                      SimpleNamespace(sample_count=11, ready=False)):
            with self.subTest(model=model):
                app["model"] = model
                app["refresh_learning_summary"]()
                self.assertEqual(button.pack_options["before"], app["learning_quality_label"])
        button.invoke()
        app["workspace_panel"].confirm_pending_changes.assert_called_once_with()
        app["cancel_visual_mouse_click"].assert_not_called()
        self.assertEqual(app["active_page"], "learning_data")

        guarded_show_page = app["show_page"]
        app["show_page"] = Mock()
        button.invoke()
        app["show_page"].assert_called_once_with("teach")
        app["model"] = SimpleNamespace(sample_count=12, ready=True)
        app["refresh_learning_summary"]()
        self.assertIsNone(button.pack_options)
        button.invoke()
        app["show_page"].assert_called_once_with("teach")

        app["pending_teach_outcome"] = object()
        app["imitation_strategy"].set("Temporal")
        app["refresh_learning_summary"]()
        self.assertEqual(button.pack_options["before"], app["learning_quality_label"])
        app["show_page"] = guarded_show_page
        app["workspace_panel"].confirm_pending_changes.reset_mock()
        button.invoke()
        app["workspace_panel"].confirm_pending_changes.assert_called_once_with()
        app["cancel_visual_mouse_click"].assert_not_called()
        self.assertEqual(app["active_page"], "learning_data")

        app["show_page"] = Mock()
        button.invoke()
        app["show_page"].assert_called_once_with("teach")
        app["root"].after_idle.assert_not_called()
        app["root"].after.assert_not_called()

    def test_learning_teach_action_reveals_only_the_current_pending_round(self):
        cases = ((False, False, "FOCUSED"), (True, False, "STATE_CHANGED"), (False, True, "CANCELLED"))
        for stale, cancelled, expected_outcome in cases:
            with self.subTest(stale=stale, cancelled=cancelled):
                app = self.supplementary_guidance_app()
                root, workspace = app["root"], object()
                link_focus, navigation_button, navigation_toggle, review_button = (
                    Mock(master=root) for _ in range(4)
                )
                review_button.master = Mock(master=root)
                navigation_frame = Mock(master=root)
                navigation_button.master = navigation_frame
                root.nametowidget.side_effect = {".navigation": navigation_frame}.__getitem__
                for widget in (link_focus, navigation_button, navigation_toggle, review_button):
                    widget.winfo_toplevel.return_value = root
                    widget.winfo_viewable.return_value = True
                    widget.winfo_exists.return_value = True
                review_button.winfo_class.return_value = "TButton"
                review_button.instate.return_value = True
                # OpenAI-Codex_SourceCode03: verify the dedicated Tcl binding and its cleanup.
                root_events = ("<Map>", "<FocusOut>", "<Unmap>", "<Destroy>")
                focus_id = "registered-guide-focus"
                focus_script = f'+if {{"[{focus_id} %W %d]" == "break"}} break\n'
                add_omitted = object()

                def bind(event, callback, *, add=add_omitted):
                    if event == "<FocusIn>":
                        root.register.assert_called_once()
                        self.assertEqual(callback, focus_script)
                        self.assertIs(add, add_omitted)
                        return None
                    self.assertIn(event, root_events)
                    self.assertTrue(callable(callback))
                    self.assertEqual(add, "+")
                    return f"root-{event}"

                root.register.return_value = focus_id
                root.bind.side_effect = bind
                unbind_order = Mock()
                unbind_order.attach_mock(root.unbind, "root")
                unbind_order.attach_mock(navigation_button.unbind, "navigation")
                unbind_order.attach_mock(navigation_toggle.unbind, "toggle")
                root.after_idle.return_value = "guide-idle"
                root.after.return_value = "guide-expiry"
                navigation_button.bind.return_value = "nav-escape"
                navigation_toggle.bind.return_value = "toggle-escape"
                root.focus_displayof.return_value = link_focus

                def receive_review_focus():
                    root.focus_displayof.return_value = review_button

                review_button.focus_set.side_effect = receive_review_focus
                tabs = Mock()
                tabs.select.return_value = str(workspace)

                def navigate(page):
                    app.update(active_page=page, frame_search_page_revision=1)
                    root.focus_displayof.return_value = navigation_button

                app.update(
                    active_page="learning_data", learning_content=workspace, learning_tabs=tabs,
                    model=SimpleNamespace(sample_count=1, ready=False), pending_teach_outcome=object(),
                    teach_supplement_review_button=review_button,
                    desktop_shell=SimpleNamespace(
                        _nav_visible=True, nav_buttons={"teach": navigation_button}, _nav_toggle=navigation_toggle,
                    ),
                    show_page=Mock(side_effect=navigate), reveal_teach_scroll_widget=Mock(),
                )
                install_callbacks(app, ("open_teach_from_learning",))
                button = self.add_button(app, "learning_open_teach_button", "learning_open_teach", "Open Teach")
                with patch.object(scope_preview, "monotonic", return_value=10.0):
                    button.invoke()
                    app["show_page"].assert_called_once_with("teach")
                    root.tk.call.assert_any_call("wm", "stackorder", ".")
                    focus_callback = root.register.call_args.args[0]
                    root.register.assert_called_once_with(focus_callback)
                    self.assertEqual(focus_callback.__name__, "focus_entered")
                    self.assertEqual(
                        [bound.args[0] for bound in root.bind.call_args_list],
                        [*root_events, "<FocusIn>"],
                    )
                    root.bind.assert_called_with("<FocusIn>", focus_script)
                    navigation_button.bind.assert_called_once_with("<Escape>", ANY, add="+")
                    navigation_toggle.bind.assert_called_once_with("<Escape>", ANY, add="+")
                    focus_callback(".navigation", "NotifyNonlinearVirtual")
                    root.nametowidget.assert_called_once_with(".navigation")
                    self.assertEqual(root._shadowplayer_guide_outcome, "PENDING")
                    root.after_idle.assert_called_once()
                    root.after.assert_called_once()
                    self.assertEqual(root.after.call_args.args[0], 500)
                    review_button.focus_set.assert_not_called()
                    if stale:
                        app["frame_search_page_revision"] += 1
                    elif cancelled:
                        navigation_button.bind.call_args.args[1](None)
                    root.after_idle.call_args.args[0]()
                    # A queued native event after cleanup cannot replay the focus request.
                    focus_callback(".navigation", "NotifyNonlinearVirtual")
                    root.nametowidget.assert_called_once_with(".navigation")
                    root.after_idle.assert_called_once()
                if stale or cancelled:
                    app["reveal_teach_scroll_widget"].assert_not_called()
                    review_button.focus_set.assert_not_called()
                else:
                    app["reveal_teach_scroll_widget"].assert_called_once()
                    self.assertIs(app["reveal_teach_scroll_widget"].call_args.args[0], review_button)
                    review_button.focus_set.assert_called_once_with()
                if cancelled:
                    self.assertEqual(root.after_cancel.call_args_list, [call("guide-idle"), call("guide-expiry")])
                else:
                    root.after_cancel.assert_called_once_with("guide-expiry")
                self.assertEqual(root._shadowplayer_guide_outcome, expected_outcome)
                self.assertEqual(
                    unbind_order.mock_calls,
                    [
                        *(call.root(event, f"root-{event}") for event in root_events),
                        call.navigation("<Escape>", "nav-escape"),
                        call.toggle("<Escape>", "toggle-escape"),
                        call.root("<FocusIn>", focus_id),
                    ],
                )
                for widget in (root, navigation_button, navigation_toggle):
                    widget.unbind_all.assert_not_called()
                navigation_button.unbind.assert_called_once_with("<Escape>", "nav-escape")
                navigation_toggle.unbind.assert_called_once_with("<Escape>", "toggle-escape")
                review_button.invoke.assert_not_called()

    def test_home_and_learning_guide_existing_examples_to_the_available_supplement_action(self):
        # OpenAI-Codex_SourceCode05: run both production refresh callbacks in each display language.
        from shadowplayer_worker.app.training_ui import training_text

        app = self.supplementary_guidance_app()
        app.update(
            learning_summary=Value(""), learning_quality_summary=Value(""),
            learning_quality_label=self.Button(app["learning_content"]),
            model_source="keep-examples.zip", format_quality_summary=Mock(return_value="Synthetic quality"),
            workspace_panel=Mock(), show_page=Mock(), home_step_hint=Value(""), home_teach_link=object(),
        )
        for name in ("home_learning_intro", "home_step_guidance", "learning_open_teach_button"):
            parent = app["learning_content"] if name == "learning_open_teach_button" else app["home_learning_card"]
            app[name] = self.Button(parent, name=name, text="", command=Mock(), takefocus=False)
            app[name].pack()
        install_callbacks(app, ("refresh_learning_summary",))
        available = app["teach_controller"]
        outcomes = (
            (11, None, available, "Start supplementary Teach…"),
            (11, object(), available, "Review pending round…"),
            (app["PlayStyle"].CAPACITY, None, available, None),
            (app["PlayStyle"].CAPACITY, object(), available, "Review pending round…"),
            (11, None, None, None),
        )
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            app["language"] = SimpleNamespace(
                current=lambda: code, text=lambda message: display_language.text(message, code),
                lines=lambda message: display_language.lines(message, code),
            )
            for count, pending, controller, action in outcomes:
                with self.subTest(language=code, count=count, pending=pending is not None, action=action):
                    model = SimpleNamespace(sample_count=count, ready=False)
                    app.update(model=model, pending_teach_outcome=pending, teach_controller=controller)
                    app["refresh_home_onboarding"]()
                    app["refresh_learning_summary"]()
                    hint = app["home_step_hint"].get()
                    self.assertIn(app["supplementary_teach_guidance"](), display_language.MESSAGES)
                    at_capacity = count == app["PlayStyle"].CAPACITY
                    if at_capacity:
                        # OpenAI-Codex_SourceCode05: verify both full-capacity review paths.
                        guidance = (
                            "Open Teach and choose Review pending round… to inspect the pending round. "
                            "Your existing examples are kept."
                            if pending is not None else
                            "PlayStyle has reached its 2,048-example limit. "
                            "Review your samples in Learning data before recording again."
                        )
                        localized = display_language.text(guidance, code)
                        self.assertEqual(hint, localized)
                        self.assertEqual(app["learning_summary"].get().splitlines(), [
                            display_language.text("Model source: {0} ({1} samples).", code).format(
                                "keep-examples.zip", count,
                            ),
                            localized,
                        ])
                        self.assertEqual(
                            app["learning_open_teach_button"].pack_options,
                            {"before": app["learning_quality_label"], "anchor": "w", "pady": (0, 8)}
                            if pending is not None else None,
                        )
                    else:
                        self.assertEqual(app["learning_summary"].get().splitlines(), [
                            f"{count} samples · not ready to imitate (needs at least 12 samples and two actions) "
                            "· Source: keep-examples.zip. Screenshots are not stored.", hint,
                        ])
                    self.assertIsNone(app["home_learning_intro"].pack_options)
                    self.assertIsNone(app["home_step_guidance"].pack_options)
                    self.assertNotIn(training_text("Start Teach", code), hint)
                    for control in ("Start supplementary Teach…", "Review pending round…"):
                        expected = action == control or (
                            not at_capacity and action == "Start supplementary Teach…" and pending is None
                        )
                        self.assertEqual(training_text(control, code) in hint, expected)
                    if at_capacity and pending is None:
                        self.assertIn("2,048", hint)
                    if code.startswith("zh-"):
                        self.assertNotEqual(hint, app["supplementary_teach_guidance"]())
                    self.assertIs(app["model"], model)
                    self.assertIs(app["pending_teach_outcome"], pending)

        app["language"] = SimpleNamespace(current=lambda: "en-US")
        for model, prefix in (
            (None, "Complete a Teach round first."),
            (SimpleNamespace(sample_count=0, ready=False), "Complete a Teach round first."),
            (SimpleNamespace(sample_count=12, ready=True), "A model is ready."),
        ):
            app["model"] = model
            app["refresh_home_onboarding"]()
            app["refresh_learning_summary"]()
            self.assertTrue(app["home_step_hint"].get().startswith(prefix))
            self.assertEqual(app["home_learning_intro"].pack_options, {
                "before": app["home_step_hint_label"], "anchor": "w", "pady": (4, 6),
            })
            self.assertIsNotNone(app["home_step_guidance"].pack_options)
            self.assertEqual(len(app["learning_summary"].get().splitlines()), 1)
        available.start_supplement.assert_not_called()
        app["show_page"].assert_not_called()


    def test_empty_pending_round_and_unavailable_temporal_have_consistent_guidance(self):
        # OpenAI-Codex_SourceCode03: execute the three production callbacks against the same state.
        app = self.supplementary_guidance_app()
        app.update(
            learning_summary=Value(""), learning_quality_summary=Value(""),
            learning_quality_label=self.Button(app["learning_content"]),
            model_source=Path("synthetic") / "keep-examples.zip",
            format_quality_summary=Mock(), workspace_panel=None,
            home_step_hint=Value(""), home_teach_link=object(),
            numeric_selection_epoch=[0], export_review_epoch=[0], export_review_provenance=Value(False),
        )
        for name in ("home_learning_intro", "home_step_guidance", "learning_open_teach_button"):
            parent = app["learning_content"] if name == "learning_open_teach_button" else app["home_learning_card"]
            app[name] = self.Button(parent, name=name, text="", command=Mock(), takefocus=False)
        install_callbacks(app, ("refresh_learning_summary", "export_strategy_changed"))
        pending_text = ("Open Teach and choose Review pending round… to inspect the pending round. "
                        "Your existing examples are kept.")
        unavailable_text = ("Temporal remains selected but is unavailable. Imitate is disabled until a "
                            "compatible temporal model is loaded; no PlayStyle fallback is used.")
        manual_playstyle_text = (
            "To use the ready PlayStyle model, open Imitate and select PlayStyle (position model)."
        )
        manual_playstyle_by_locale = {
            "en-US": manual_playstyle_text,
            "en-GB": manual_playstyle_text,
            "zh-HK": "如要使用已就緒的 PlayStyle 模型，請開啟「模仿」並選擇「PlayStyle（位置模型）」。",
            "zh-TW": "若要使用已就緒的 PlayStyle 模型，請開啟「模仿」並選擇「PlayStyle（位置模型）」。",
            "zh-CN": "要使用已就绪的 PlayStyle 模型，请打开“模仿”并选择“PlayStyle（位置模型）”。",
        }
        empty = SimpleNamespace(sample_count=0, ready=False)
        partial = SimpleNamespace(sample_count=11, ready=False)
        ready = SimpleNamespace(sample_count=12, ready=True)
        pending = object()
        source_template = "Model source: {0} ({1} samples)."
        privacy_text = (
            "Fields: elapsed_seconds, dx, dy, action. The package contains numeric demonstrations "
            "and local model data; it contains no screenshots, API keys, device identifiers, or operation log."
        )
        # OpenAI-Codex_SourceCode05: Home also reports a pending round for a ready model.
        # Imitate reports pending rounds only when the PlayStyle model is not ready.
        cases = (
            ("PlayStyle", empty, pending, (pending_text,), (pending_text,)),
            ("Temporal", empty, None, (unavailable_text,), (unavailable_text,)),
            ("Temporal", empty, pending, (pending_text, unavailable_text), (pending_text, unavailable_text)),
            ("Temporal", partial, None, (unavailable_text,), (unavailable_text,)),
            ("Temporal", partial, pending, (pending_text, unavailable_text), (pending_text, unavailable_text)),
            ("Temporal", ready, None, (unavailable_text, manual_playstyle_text),
             (unavailable_text, manual_playstyle_text)),
            ("Temporal", ready, pending, (pending_text, unavailable_text, manual_playstyle_text),
             (unavailable_text, manual_playstyle_text)),
        )
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            self.assertEqual(display_language.text(manual_playstyle_text, code), manual_playstyle_by_locale[code])
            app["language"] = SimpleNamespace(
                current=lambda: code, text=lambda text: display_language.text(text, code),
                lines=lambda text: display_language.lines(text, code),
            )
            for strategy, model, outcome, home_messages, imitation_messages in cases:
                with self.subTest(language=code, strategy=strategy, samples=model.sample_count,
                                  pending=outcome is not None):
                    app.update(model=model, pending_teach_outcome=outcome)
                    app["imitation_strategy"].set(strategy)
                    app["home_learning_intro"].pack()
                    app["home_step_guidance"].pack()
                    app["export_strategy_changed"]()
                    app["refresh_home_onboarding"]()
                    app["refresh_imitation_guidance"]()
                    localized = "\n".join(display_language.text(text, code) for text in home_messages)
                    imitation_localized = "\n".join(
                        display_language.text(text, code) for text in imitation_messages
                    )
                    self.assertEqual(app["home_step_hint"].get(), localized)
                    self.assertEqual(app["home_step_hint"].get().count(display_language.text(pending_text, code)),
                                     int(outcome is not None))
                    # Single messages are translated by the widget mirror; combined messages
                    # are localized line by line by the production callback.
                    imitation = app["imitation_strategy_status"].get()
                    self.assertEqual(imitation, imitation_messages[0] if len(imitation_messages) == 1 else imitation_localized)
                    self.assertEqual(display_language.lines(imitation, code), imitation_localized)
                    self.assertIsNone(app["home_learning_intro"].pack_options)
                    self.assertIsNone(app["home_step_guidance"].pack_options)
                    self.assertIs(app["model"], model)
                    self.assertIs(app["pending_teach_outcome"], outcome)
                    self.assertEqual(app["imitation_strategy"].get(), strategy)
                    learning = app["learning_summary"].get()
                    if strategy == "Temporal":
                        expected = [display_language.text(unavailable_text, code)]
                        if model.ready:
                            expected.append(manual_playstyle_by_locale[code])
                        expected.extend((
                            display_language.text(source_template, code).format(
                                "keep-examples.zip", model.sample_count,
                            ),
                            display_language.text(privacy_text, code),
                        ))
                        if outcome is not None:
                            expected.insert(0, display_language.text(pending_text, code))
                        self.assertEqual(learning.splitlines(), expected)
                        self.assertNotIn("ready to imitate", learning)
                    else:
                        self.assertEqual(learning, pending_text)
                        self.assertEqual(display_language.text(learning, code), localized.splitlines()[0])
                    if outcome is not None or not model.ready:
                        self.assertIsNotNone(app["learning_open_teach_button"].pack_options)
                    else:
                        self.assertIsNone(app["learning_open_teach_button"].pack_options)

            app.update(model=ready, pending_teach_outcome=None, temporal_runtime_policy=object())
            app["export_strategy_changed"]()
            eligible = app["learning_summary"].get()
            self.assertIn("12 samples · ready to imitate", eligible)
            self.assertIn("keep-examples.zip. Screenshots are not stored.", eligible)
            app.update(temporal_runtime_policy=None, model_source=None)
            app["export_strategy_changed"]()
            self.assertIn(display_language.text(source_template, code).format(
                display_language.text("in-memory Teach session", code), ready.sample_count,
            ), app["learning_summary"].get())
            app["imitation_strategy"].set("PlayStyle")
            app["export_strategy_changed"]()
            self.assertIn("12 samples · ready to imitate", app["learning_summary"].get())
            app["model_source"] = Path("synthetic") / "keep-examples.zip"
        app["teach_controller"].start_supplement.assert_not_called()

    def empty_ai_monitor_app(self, *, collapsed=False):
        # OpenAI-Codex_SourceCode05: model the shell handoff without opening or selecting a window.
        root = MagicMock(name="tk_root")
        # A Tk path is stable even when a widget method returns the root as its owner.
        root.__str__.return_value = "."
        root.winfo_viewable.return_value = True
        root.grab_current.return_value = None
        root.tk.call.return_value = (".",)
        root.tk.splitlist.side_effect = tuple
        initial_focus = Mock(name="ai_monitor_action")
        monitor_nav = Mock(name="monitor_navigation")
        nav_toggle = Mock(name="navigation_toggle")
        for control in (initial_focus, monitor_nav, nav_toggle):
            control.winfo_viewable.return_value = True
            control.winfo_toplevel.return_value = root
        root.focus_displayof.return_value = initial_focus
        picker = Mock()
        picker.winfo_viewable.return_value = True
        picker.instate.return_value = True
        picker.current.return_value = -1
        picker.get.return_value = ""
        app = dict(
            vars(scope_preview), AI_ASSIST_AVAILABLE=True, active_page="ai_assist", ai_content=object(),
            ai_scope_summary=Mock(), ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(), root=root, picker=picker,
            frame=None, photo=None, target=None, source_rect=None, source_size=None, source_label=None,
            mask_mode=False, crop_mode=False, vision_masks=(), preview_running=False, frame_timestamp=None,
            visual_scope_mode=None, frame_search_shutdown=False, frame_search_page_revision=5,
            monitor_tools=Mock(), desktop_shell=SimpleNamespace(
                nav_buttons={"monitor": monitor_nav}, _nav_toggle=nav_toggle,
            ), confirm_monitor_window=Mock(), start_monitoring=Mock(), inspect_with_ai=Mock(),
        )

        app["ai_page_toolbar"] = SimpleNamespace(parent=app["ai_content"])
        self.add_widget(app, "ai_scope_mask_hint")
        self.add_button(app, "ai_mask_tools_button", "ai_open_mask_tools", "Open mask tools")

        def switch_page(page):
            app.update(active_page=page, frame_search_page_revision=6)
            root.focus_displayof.return_value = nav_toggle if collapsed else monitor_nav

        app["show_page"] = Mock(side_effect=switch_page)
        install_monitor_return_callbacks(app, "update_ai_scope_summary", "optional_mask_scope_ready")
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        return app, button

    def assert_ai_monitor_jump_only_focuses(self, app):
        app["monitor_tools"].toggle.invoke.assert_not_called()
        app["root"].after_idle.assert_not_called()
        self.assertEqual([entry.args for entry in app["root"].tk.call.call_args_list],
                         [("wm", "stackorder", "."), ("wm", "stackorder", ".")])
        app["root"].after.assert_not_called()
        app["root"].update.assert_not_called()
        app["picker"].focus_force.assert_not_called()
        app["picker"].set.assert_not_called()
        app["picker"].current.assert_called()
        self.assertTrue(all(not arguments.args and not arguments.kwargs
                            for arguments in app["picker"].current.call_args_list))
        app["picker"].event_generate.assert_not_called()
        app["confirm_monitor_window"].assert_not_called()
        app["start_monitoring"].assert_not_called()
        app["inspect_with_ai"].assert_not_called()

    def test_ai_monitor_action_navigates_without_capture_and_keeps_zero_mask_scope_available(self):
        app, button = self.empty_ai_monitor_app()
        app["update_ai_scope_summary"]()
        self.assertEqual(button.pack_options["before"], app["ai_page_toolbar"])
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        app["picker"].focus_set.assert_called_once_with()
        app["picker"].instate.assert_called_once_with(("readonly", "!disabled"))
        app["root"].update_idletasks.assert_not_called()
        self.assert_ai_monitor_jump_only_focuses(app)

        app.update(frame=SimpleNamespace(width=480, height=300), source_rect=(0, 0, 480, 300),
                   source_size=(480, 300), source_label="Synthetic local source")
        app["update_ai_scope_summary"]()
        self.assertIsNone(button.pack_options)
        self.assertIn("0 black exclusion mask(s)", app["ai_scope_summary"].set.call_args.args[0])

    def test_ai_monitor_action_can_focus_after_the_narrow_page_layout(self):
        app, button = self.empty_ai_monitor_app(collapsed=True)
        picker, root = app["picker"], app["root"]
        picker.winfo_viewable.return_value = False
        root.update_idletasks.side_effect = lambda: setattr(picker.winfo_viewable, "return_value", True)
        button.invoke()
        root.update_idletasks.assert_called_once_with()
        picker.focus_set.assert_called_once_with()
        self.assert_ai_monitor_jump_only_focuses(app)

    def test_ai_monitor_action_requires_an_exact_root_only_tcl_window_stack(self):
        # OpenAI-Codex_SourceCode05: a Tcl window object has a pathname but is not a Python string.
        class TclWindowPath:
            def __init__(self, path):
                self.path = path

            def __str__(self):
                return self.path

        root_entry = TclWindowPath(".")
        self.assertEqual(str(root_entry), ".")
        self.assertNotEqual(root_entry, ".")
        root_only = (root_entry,)
        cases = (
            ((".",), True), ((), False), (("",), False), ((".dialog",), False),
            ((".", ".dialog"), False), ((".", "."), False),
        )
        for before in (True, False):
            for paths, accepted in cases:
                with self.subTest(before=before, paths=paths):
                    app, button = self.empty_ai_monitor_app()
                    root, picker = app["root"], app["picker"]
                    stack = tuple(TclWindowPath(path) for path in paths)
                    stacks = (stack, root_only) if before else (root_only, stack)
                    root.tk.call.side_effect = stacks
                    button.invoke()
                    app["show_page"].assert_called_once_with("monitor")
                    checked_stacks = stacks[:1] if before and not accepted else stacks
                    self.assertEqual([entry.args[0] for entry in root.tk.splitlist.call_args_list],
                                     list(checked_stacks))
                    root.update_idletasks.assert_not_called()
                    if accepted:
                        picker.focus_set.assert_called_once_with()
                        self.assert_ai_monitor_jump_only_focuses(app)
                    else:
                        picker.instate.assert_not_called()
                        picker.focus_set.assert_not_called()
                        root.after_idle.assert_not_called()
                        root.after.assert_not_called()
                        app["monitor_tools"].toggle.invoke.assert_not_called()
                        app["confirm_monitor_window"].assert_not_called()
                        app["start_monitoring"].assert_not_called()

    def test_ai_monitor_action_preserves_focus_for_changed_or_ineligible_scope(self):
        # Focus queries, stack checks, selection reads, state checks and idle layouts.
        checkpoints = {
            "source_before": (0, 0, 0, 0, 0),
            "focus_before": (1, 0, 0, 0, 0),
            "selection_before": (1, 1, 1, 0, 0),
            "source_after": (1, 1, 1, 0, 0),
            "focus_after": (2, 2, 1, 0, 0),
            "foreign_focus": (2, 1, 1, 0, 0),
            "grab": (1, 1, 1, 0, 0),
            "dialog": (2, 2, 1, 0, 0),
            "revision": (1, 1, 1, 0, 0),
            "page": (1, 1, 1, 0, 0),
            "unmapped": (2, 2, 1, 0, 1),
            "layout_focus": (2, 1, 1, 0, 1),
            "layout_revision": (2, 2, 1, 0, 1),
            "selection": (2, 2, 2, 1, 0),
            "unavailable": (2, 2, 1, 1, 0),
            "shutdown": (1, 1, 1, 0, 0),
        }
        for reason, expected in checkpoints.items():
            with self.subTest(reason=reason):
                app, button = self.empty_ai_monitor_app()
                picker, root = app["picker"], app["root"]
                if reason == "source_before":
                    app["target"] = object()
                elif reason == "focus_before":
                    root.focus_displayof.return_value = None
                elif reason == "selection_before":
                    picker.current.return_value = 0
                else:
                    normal_switch = app["show_page"].side_effect

                    def switch_page(page):
                        normal_switch(page)
                        if reason == "source_after":
                            app["visual_scope_mode"] = "one_shot_region"
                        elif reason in ("focus_after", "foreign_focus"):
                            other_control = Mock(name="other_control")
                            other_control.winfo_viewable.return_value = True
                            other_control.winfo_toplevel.return_value = (
                                root if reason == "focus_after" else object()
                            )
                            root.focus_displayof.return_value = other_control
                        elif reason == "grab":
                            root.grab_current.return_value = object()
                        elif reason == "dialog":
                            root.tk.call.return_value = (".", ".other")
                        elif reason == "revision":
                            app["frame_search_page_revision"] += 1
                        elif reason == "page":
                            app["active_page"] = "teach"
                        elif reason == "unmapped":
                            picker.winfo_viewable.return_value = False
                        elif reason in ("layout_focus", "layout_revision"):
                            picker.winfo_viewable.return_value = False

                            def finish_layout():
                                picker.winfo_viewable.return_value = True
                                if reason == "layout_focus":
                                    root.focus_displayof.return_value = None
                                else:
                                    app["frame_search_page_revision"] += 1

                            root.update_idletasks.side_effect = finish_layout
                        elif reason == "selection":
                            picker.current.return_value = 0
                        elif reason == "unavailable":
                            picker.instate.return_value = False
                        elif reason == "shutdown":
                            app["frame_search_shutdown"] = True

                    app["show_page"].side_effect = switch_page
                button.invoke()
                app["show_page"].assert_called_once_with("monitor")
                self.assertEqual((
                    root.focus_displayof.call_count, root.tk.call.call_count, picker.current.call_count,
                    picker.instate.call_count, root.update_idletasks.call_count,
                ), expected)
                picker.focus_force.assert_not_called()
                picker.set.assert_not_called()
                picker.event_generate.assert_not_called()
                app["confirm_monitor_window"].assert_not_called()
                app["start_monitoring"].assert_not_called()
                app["inspect_with_ai"].assert_not_called()
                root.update.assert_not_called()
                picker.focus_set.assert_not_called()
                app["monitor_tools"].toggle.invoke.assert_not_called()
                root.after_idle.assert_not_called()
                root.after.assert_not_called()


    def mask_cancel_return_app(self):
        # OpenAI-Codex_SourceCode01: model the owned navigation focus and a single mask action.
        root = training_guide_root()
        navigation = Mock(winfo_toplevel=Mock(return_value=root), winfo_viewable=Mock(return_value=True))
        root.focus_displayof.return_value = navigation
        tools = SimpleNamespace(open=False, toggle=Mock())
        tools.toggle.invoke.side_effect = lambda: setattr(tools, "open", True)
        app = dict(
            vars(scope_preview), AI_ASSIST_AVAILABLE=True, active_page="ai_assist", ai_content=object(),
            ai_scope_summary=Mock(), ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            frame=SimpleNamespace(width=480, height=300), photo=object(), target=object(),
            source_rect=(0, 0, 480, 300),
            source_size=(480, 300), source_label="Synthetic local source",
            mask_mode=True, mask_selection_generation=7, start=None, vision_masks=((1, 1, 2, 2),),
            vision_scope_reviewed=Value(False), root=root, mask_cancel_button=Mock(),
            cancel_mask_selection=Mock(), picker=Mock(), monitor_tools=tools,
            frame_search_page_revision=5, frame_search_shutdown=False, close_confirmation_active=[False],
            visual_scope_generation=3, visual_frame_id=4, visual_frame_captured_at_ms=100,
            visual_scope_mode="selected_window", visual_scope_display_geometry=None, frame_timestamp=100,
            _current_visual_source_is_current=Mock(return_value=True),
            desktop_shell=SimpleNamespace(nav_buttons={"monitor": navigation}, _nav_toggle=object()),
        )
        app["ai_page_toolbar"] = SimpleNamespace(parent=app["ai_content"])
        app["mask_cancel_button"] = Mock()
        self.add_widget(app, "ai_scope_mask_hint")
        self.add_button(app, "ai_mask_tools_button", "ai_open_mask_tools", "Open mask tools")

        def show_page(page):
            app.update(active_page=page, frame_search_page_revision=app["frame_search_page_revision"] + 1)
        app["show_page"] = Mock(side_effect=show_page)
        app["mask_cancel_button"].winfo_viewable.return_value = True
        app["mask_cancel_button"].instate.return_value = True
        install_monitor_return_callbacks(app, "update_ai_scope_summary", "optional_mask_scope_ready")
        return app

    def test_ai_mask_action_reveals_cancel_without_canceling_or_reauthorizing(self):
        app = self.mask_cancel_return_app()
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        app["update_ai_scope_summary"]()
        self.assertIsNotNone(button.pack_options)
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        app["picker"].focus_set.assert_not_called()
        app["root"].update_idletasks.assert_not_called()
        app["monitor_tools"].toggle.invoke.assert_called_once_with()
        idle = app["root"].after_idle.call_args.args[0]
        app["mask_cancel_button"].focus_set.assert_not_called()
        idle()
        app["mask_cancel_button"].focus_set.assert_called_once_with()
        self.assertTrue(app["mask_mode"])
        self.assertEqual(app["vision_masks"], ((1, 1, 2, 2),))
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["mask_cancel_button"].invoke.assert_not_called()
        app["cancel_mask_selection"].assert_not_called()
        app["mask_mode"] = False
        idle()
        app["mask_cancel_button"].focus_set.assert_called_once_with()
        app.update(mask_mode=True, active_page="ai_assist")
        button.invoke()
        app["monitor_tools"].toggle.invoke.assert_called_once_with()

    def test_ai_mask_cancel_focus_rechecks_the_same_action_and_owned_navigation(self):
        # OpenAI-Codex_SourceCode01: a late idle callback cannot take focus from newer work.
        for reason in ("page", "reentry", "new action", "frame", "scope", "mask", "revoked",
                       "focus", "foreground", "grab", "stack", "drag", "closing", "shutdown",
                       "tools", "hidden", "disabled"):
            with self.subTest(reason=reason):
                app = self.mask_cancel_return_app()
                app["open_monitor_from_ai_scope"]()
                idle = app["root"].after_idle.call_args.args[0]
                if reason == "page":
                    app["active_page"] = "home"
                elif reason == "reentry":
                    app["frame_search_page_revision"] += 2
                elif reason == "new action":
                    app["mask_selection_generation"] += 1
                elif reason == "frame":
                    app["frame"] = object()
                elif reason == "scope":
                    app["visual_scope_generation"] += 1
                elif reason == "mask":
                    app["vision_masks"] = ()
                elif reason == "revoked":
                    app["_current_visual_source_is_current"].return_value = False
                elif reason == "focus":
                    other = Mock(winfo_toplevel=Mock(return_value=app["root"]),
                                 winfo_viewable=Mock(return_value=True))
                    app["root"].focus_displayof.return_value = other
                elif reason == "foreground":
                    app["root"].focus_displayof.return_value = None
                elif reason == "grab":
                    app["root"].grab_current.return_value = object()
                elif reason == "stack":
                    app["root"].tk.call.return_value = (".", ".dialog")
                elif reason == "drag":
                    app["start"] = (1, 2)
                elif reason == "closing":
                    app["close_confirmation_active"][0] = True
                elif reason == "shutdown":
                    app["frame_search_shutdown"] = True
                elif reason == "tools":
                    app["monitor_tools"].open = False
                elif reason == "hidden":
                    app["mask_cancel_button"].winfo_viewable.return_value = False
                elif reason == "disabled":
                    app["mask_cancel_button"].instate.return_value = False
                idle()
                idle()
                app["mask_cancel_button"].focus_set.assert_not_called()
                app["mask_cancel_button"].invoke.assert_not_called()
                app["cancel_mask_selection"].assert_not_called()
                if reason == "revoked":
                    app["_current_visual_source_is_current"].assert_called_once_with(app["target"], app["source_label"])

    def test_ai_crop_action_asks_for_fresh_authorization_if_navigation_clears_the_frame(self):
        app = dict(
            vars(scope_preview), AI_ASSIST_AVAILABLE=True, active_page="ai_assist", ai_content=object(),
            frame=SimpleNamespace(width=640, height=400), status=Mock(),
            mask_mode=False, monitor_tools=Mock(), root=Mock(), picker=Mock(),
        )
        app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page, frame=None))
        install_monitor_return_callbacks(app)
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        text = app["status"].set.call_args.args[0]
        self.assertEqual(text, "The retained frame was cleared. In Game Monitor, authorize a source "
                               "at least 480×300 again, then crop if needed.")
        self.assertIn(text, display_language.MESSAGES)
        app["monitor_tools"].toggle.invoke.assert_not_called()
        app["root"].after_idle.assert_not_called()
        app["picker"].focus_set.assert_not_called()
        app["root"].update_idletasks.assert_not_called()
        self.assertIsNone(app["frame"])

    def optional_mask_app(self):
        # OpenAI-Codex_SourceCode01: exercise the production bindings and the deferred focus check.
        root = Mock()
        focused = Mock()
        focused.winfo_toplevel.return_value = root
        root.focus_displayof.return_value = focused
        root.grab_current.return_value = None
        root.winfo_viewable.return_value = True
        tools = SimpleNamespace(open=False, toggle=Mock())
        tools.toggle.invoke.side_effect = lambda: setattr(tools, "open", True)
        target_button = Mock()
        target_button.winfo_viewable.return_value = True
        target_button.instate.return_value = True
        app = dict(
            vars(scope_preview), AI_ASSIST_AVAILABLE=True, root=root, active_page="ai_assist", ai_content=object(),
            ai_scope_summary=Mock(),
            ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            frame=SimpleNamespace(width=480, height=300), photo=object(), preview_running=False,
            source_rect=(0, 0, 480, 300), source_size=(480, 300), source_label="Synthetic local source",
            target=object(), crop_mode=False, mask_mode=False, vision_masks=(), visual_scope_mode="selected_window",
            frame_search_shutdown=False, frame_search_page_revision=5, opening_optional_mask_tools=False,
            visual_scope_display_geometry=None, visual_scope_generation=3, visual_frame_id=7,
            visual_frame_captured_at_ms=11, frame_timestamp=11, monitor_tools=tools,
            mask_next_button=target_button, _current_visual_source_is_current=Mock(return_value=True),
            status=Mock(), begin_mask_selection=Mock(), clear=Mock(), inspect_with_ai=Mock(),
            start_monitoring=Mock(), confirm_monitor_window=Mock(),
        )

        app["ai_page_toolbar"] = SimpleNamespace(parent=app["ai_content"])
        self.add_widget(app, "ai_scope_mask_hint")

        def show_page(page):
            app.update(active_page=page, frame_search_page_revision=app["frame_search_page_revision"] + 1)

        app["show_page"] = Mock(side_effect=show_page)
        install_callbacks(app, (
            "optional_mask_scope_ready", "update_ai_scope_summary", "open_mask_tools_from_ai_scope",
            "retained_scope_snapshot", "retained_scope_snapshot_is_current", "retained_scope_source_is_current",
        ))
        self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        self.add_button(app, "ai_mask_tools_button", "ai_open_mask_tools", "Open mask tools")
        return app

    def test_optional_mask_link_only_replaces_the_empty_zero_mask_state(self):
        app = self.optional_mask_app()
        optional = app["ai_mask_tools_button"]
        monitor = app["ai_scope_monitor_button"]
        hint = app["ai_scope_mask_hint"]
        app["update_ai_scope_summary"]()
        self.assertEqual(optional.pack_options["before"], app["ai_page_toolbar"])
        self.assertEqual(hint.pack_options["before"], optional)
        self.assertIsNone(monitor.pack_options)
        self.assertIn("0 black exclusion mask(s)", app["ai_scope_summary"].set.call_args.args[0])

        for changed, show_monitor in (
            ({"vision_masks": ((1, 1, 2, 2),)}, False), ({"mask_mode": True}, True),
            ({"frame": None}, True), ({"frame": SimpleNamespace(width=640, height=480)}, True),
            ({"photo": None}, False), ({"preview_running": True}, False), ({"crop_mode": True}, False),
            ({"visual_scope_mode": None}, False), ({"active_page": "monitor"}, False),
        ):
            with self.subTest(fields=tuple(changed)):
                saved = {name: app[name] for name in changed}
                app.update(changed)
                app["update_ai_scope_summary"]()
                self.assertIsNone(optional.pack_options)
                self.assertIsNone(hint.pack_options)
                self.assertEqual(monitor.pack_options is not None, show_monitor)
                app.update(saved)
        app["_current_visual_source_is_current"].assert_not_called()

    def test_optional_mask_link_reveals_only_the_real_mask_control(self):
        app = self.optional_mask_app()
        show_page = app["show_page"].side_effect

        def try_reentrant_navigation(page):
            app["ai_mask_tools_button"].invoke()
            show_page(page)

        app["show_page"].side_effect = try_reentrant_navigation
        app["ai_mask_tools_button"].invoke()
        app["ai_mask_tools_button"].invoke()  # The AI page has already been left.
        app["show_page"].assert_called_once_with("monitor")
        app["monitor_tools"].toggle.invoke.assert_called_once_with()
        app["root"].after_idle.assert_called_once()
        target = app["mask_next_button"]
        target.focus_set.assert_not_called()
        app["root"].after_idle.call_args.args[0]()
        target.focus_set.assert_called_once_with()
        target.invoke.assert_not_called()
        for name in ("begin_mask_selection", "clear", "inspect_with_ai",
                     "start_monitoring", "confirm_monitor_window"):
            app[name].assert_not_called()
        self.assertIs(app["mask_mode"], False)
        self.assertEqual((app["vision_masks"], app["visual_scope_generation"], app["visual_frame_id"]),
                         ((), 3, 7))

    def test_optional_mask_link_does_not_steal_focus_from_stale_or_inactive_context(self):
        for reason in ("frame", "scope", "page", "reentry", "foreground",
                       "focus", "grab", "authorization", "tools", "control", "shutdown"):
            with self.subTest(reason=reason):
                app = self.optional_mask_app()
                app["ai_mask_tools_button"].invoke()
                idle = app["root"].after_idle.call_args.args[0]
                if reason == "frame":
                    app["frame"] = SimpleNamespace(width=480, height=300)
                elif reason == "scope":
                    app["visual_scope_generation"] += 1
                elif reason == "page":
                    app["active_page"] = "home"
                elif reason == "reentry":
                    app["frame_search_page_revision"] += 2
                elif reason == "foreground":
                    app["root"].focus_displayof.return_value = None
                elif reason == "focus":
                    other = Mock()
                    other.winfo_toplevel.return_value = app["root"]
                    app["root"].focus_displayof.return_value = other
                elif reason == "grab":
                    app["root"].grab_current.return_value = object()
                elif reason == "authorization":
                    app["_current_visual_source_is_current"].return_value = False
                elif reason == "tools":
                    app["monitor_tools"].open = False
                elif reason == "control":
                    app["mask_next_button"].instate.return_value = False
                else:
                    app["frame_search_shutdown"] = True
                idle()
                app["mask_next_button"].focus_set.assert_not_called()
                app["mask_next_button"].invoke.assert_not_called()

    def test_optional_mask_link_does_not_expand_when_navigation_loses_the_frame(self):
        app = self.optional_mask_app()
        show_page = app["show_page"].side_effect

        def clear_on_navigation(page):
            show_page(page)
            app["frame"] = None

        app["show_page"].side_effect = clear_on_navigation
        app["ai_mask_tools_button"].invoke()
        app["monitor_tools"].toggle.invoke.assert_not_called()
        app["root"].after_idle.assert_not_called()
        app["status"].set.assert_called_once_with(
            "Foreground or source authorization expired; select the source again.",
        )

    def test_empty_state_action_captions_have_five_language_values(self):
        for caption in ("Configure AI…", "Open Teach", "Open Game Monitor", "Open mask tools",
                        "No masks applied. Masks are optional."):
            with self.subTest(caption=caption):
                for code in ("en-US", "en-GB"):
                    self.assertEqual(display_language.text(caption, code), caption)
                for code in ("zh-HK", "zh-TW", "zh-CN"):
                    self.assertNotEqual(display_language.text(caption, code), caption)


class TrainingGuideTests(unittest.TestCase):
    def test_learning_links_use_workspace_after_successful_navigation_only(self):
        for source, other in (("teach", "imitate"), ("imitate", "teach")):
            with self.subTest(source=source):
                self.check_learning_link(source, other)

    def check_learning_link(self, source, other):
        workspace = object()
        tabs = Mock()
        tabs.select.return_value = "visual-teaching-projects"
        navigate = Mock()
        root = training_guide_root()
        app = dict(active_page=source, learning_content=workspace, learning_tabs=tabs,
                   close_confirmation_active=[False], numeric_selection_epoch=[0], language=display_language,
                   root=root, tk=tk, frame_search_shutdown=False, frame_search_page_revision=0,
                   teach_round_active=False, teach_round_busy=False,
                   show_page=navigate, game_policy_changed=Mock(), source_policy_round_stopped=Mock(),
                   game_quality_changed=Mock(), game_demonstration_changed=Mock())
        install_callbacks(app, (
            "open_learning_workspace_from", "navigate_from_training_guide", "follow_training_guide",
        ))
        # Read the two real controller options rather than substituting a test route.
        options_name = f"{source}_options"
        options_assignment = next(
            node for node in _MAIN.body if isinstance(node, ast.Assign) and
            any(isinstance(name, ast.Name) and name.id == options_name for name in node.targets)
        )
        route_overrides = [
            node for node in _MAIN.body if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                and target.value.id == options_name and isinstance(target.slice, ast.Constant)
                and target.slice.value == "navigate_to_page"
                for target in node.targets
            )
        ]
        option_nodes = [options_assignment, *route_overrides]
        exec(compile(ast.Module(body=option_nodes, type_ignores=[]), str(_SOURCE), "exec"), app)
        route = app[options_name]["navigate_to_page"]

        route("learning_data")
        navigate.assert_called_once_with("learning_data")
        tabs.select.assert_not_called()

        navigate.side_effect = lambda page: app.update(active_page=page)
        route("learning_data")
        self.assertEqual(tabs.select.call_args_list[-1].args, (workspace,))
        navigate.reset_mock()
        route("learning_data")
        navigate.assert_not_called()

        app["active_page"] = source
        tabs.select.reset_mock()
        route(other)
        navigate.assert_called_once_with(other)
        tabs.select.assert_not_called()
        root.after_idle.assert_not_called()
        root.after.assert_not_called()


if __name__ == "__main__":
    unittest.main()
