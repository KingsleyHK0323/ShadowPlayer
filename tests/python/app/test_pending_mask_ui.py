"""Regression coverage for pending mask selection and Imitate guidance. OpenAI-Codex_SourceCode03."""

import ast
from pathlib import Path
from queue import Empty
import sys
from threading import BoundedSemaphore
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import display_language, scope_preview
from shadowplayer_worker.perception.scope_reading import prepare_masked_png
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


def install_callbacks(namespace, names):
    # Run the production closures against isolated state without opening a Tk window.
    functions = [ast.parse(ast.unparse(_CALLBACKS[name])).body[0] for name in names]
    for function in functions:
        function.body = [
            ast.copy_location(ast.Global(names=node.names), node)
            if isinstance(node, ast.Nonlocal) else node
            for node in function.body
        ]
    module = ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[]))
    exec(compile(module, str(_SOURCE), "exec"), namespace)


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
            if namespace["frame"] is not frame:
                namespace["frame"].close()

        self.addCleanup(close_replacement)
        source_authorization = patch.object(scope_preview, "authorized_source_is_current", return_value=True)
        source_authorization.start()
        self.addCleanup(source_authorization.stop)
        client = Mock()
        config = SimpleNamespace(
            provider="custom", modality="vision", api_key="", validate=Mock(),
        )
        namespace.update(
            active_page="monitor", frame=frame, photo=SimpleNamespace(width=lambda: 480, height=lambda: 300),
            frame_timestamp=10, source_rect=(0, 0, 480, 300), source_size=(480, 300),
            target=None, source_label="Primary display selection", api=object(),
            visual_scope_display_geometry=object(), primary_display_dpi_window=[1],
            visual_scope_generation=2, visual_frame_id=1, visual_frame_captured_at_ms=10,
            visual_scope_mode="one_shot_region", vision_masks=[(20, 20, 24, 24)],
            preview_running=False, crop_mode=False, mask_mode=False, visual_region_mode=False,
            visual_mouse_click_press=None, visual_mouse_click_binding=None,
            digit_strip_selection_mode=False, bar_measurement_mode=False, start=None,
            fixed_crop_snapshot=None, narrow_gesture_snapshot=None,
            ai_config=config, ai_review_epoch=epoch, ai_send_gate=scope_preview.OneShotSendGate(),
            ai_transport_slots=BoundedSemaphore(1), ai_request_serial=0, session=session,
            ai_local_model_proof=None, ai_review_busy=False, ai_reviewed=False, ai_review_token=None,
            ai_worker_busy=False, ai_worker_token=None, ai_worker_after=None, ai_worker_scope=None,
            ai_active_mailbox=None, ai_inspection=None, ai_observation=None, ai_result_request_token=None,
            ai_location_context=None, ai_signal_binding=None, ai_visual_verification=None,
            historical_review_busy=False, vision_scope_reviewed=consent,
            numeric_reading_opt_in=Value(False), numeric_reading_ticket=[None],
            # OpenAI-Codex_SourceCode01: keep the production numeric revocation callbacks.
            numeric_reading_session=Mock(), numeric_reading_revision=[0], numeric_reading_expiry=[None],
            numeric_confirmation_pending=[None], numeric_confirmation_expiry=[None],
            refresh_numeric_confirmation_button=Mock(),
            numeric_history_text=Mock(), scene_history_ticket=[None],
            scene_category_history_opt_in=Value(False), reading_baseline=None,
            reading_baseline_scope=None, reading_baseline_frame_id=None,
            reading_baseline_captured_at_ms=None, reading_baseline_revision=0,
            local_change_reference=None,
            Image=Image, canvas=Mock(), root=Mock(), status=Mock(),
            ai_scope_summary=Mock(), ai_text=Mock(), analysis_text=Mock(),
            ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            ai_scope_monitor_button=Mock(), ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(),
            ai_page_toolbar=object(),
            MultimodalClient=Mock(return_value=client),
            prepare_masked_png=Mock(wraps=prepare_masked_png),
            REVIEW_ERROR=REVIEW_ERROR, RequestReviewError=RequestReviewError, ProviderError=ProviderError,
            analyze_retained_scope=Mock(return_value=SimpleNamespace(dx=1, dy=2)),
            build_request_review=Mock(return_value=object()),
            review_ai_request=Mock(side_effect=lambda _root, _review, *, is_current: is_current()),
            Thread=Mock(),
            primary_display_scope_is_current=Mock(return_value=True),
            _current_visual_source_is_current=Mock(return_value=True),
            consume_vision_review=lambda: consent.set(False),
            current_reading_scope_key=lambda: ("synthetic",),
            poll_ai=Mock(), clear=Mock(), show=Mock(), update_export_button=Mock(),
            clear_historical_candidate=Mock(), invalidate_digit_strip=Mock(),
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
        install_callbacks(namespace, (
            "_request_visual_source_is_current", "update_ai_buttons", "update_ai_scope_summary",
            "optional_mask_scope_ready",
            "invalidate_analysis", "clear_numeric_confirmation", "clear_numeric_reading",
            "begin_mask_selection", "cancel_mask_selection",
            "begin", "finish", "retained_scope_snapshot", "retained_scope_snapshot_is_current",
            "retained_scope_source_is_current", "inspect_with_ai", "finish_ai_request",
        ))
        return namespace, client

    def assert_vision_state(self, app, state):
        for name in _VISION_CONTROLS:
            with self.subTest(widget=name):
                app[name].configure.assert_called_with(state=state)

    def test_pending_and_invalid_drag_block_both_entry_points_until_cancelled(self):
        app, client = self.fixture()
        ticket = app["ai_review_epoch"].begin()
        before = tuple(app["vision_masks"])
        app["numeric_confirmation_pending"][0] = object()
        app["numeric_confirmation_expiry"][0] = "numeric-confirmation-timer"
        self.assertIsNone(app["numeric_reading_ticket"][0])
        app["begin_mask_selection"]()
        self.assertIsNone(app["numeric_confirmation_pending"][0])
        self.assertIsNone(app["numeric_confirmation_expiry"][0])
        app["root"].after_cancel.assert_called_once_with("numeric-confirmation-timer")
        app["refresh_numeric_confirmation_button"].assert_called_once_with()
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
        self.assert_vision_state(app, "normal")
        app["inspect_with_ai"]()
        app["prepare_masked_png"].assert_not_called()
        app["Thread"].assert_not_called()

    def test_only_current_drag_updates_masks_and_requires_fresh_review_each_time(self):
        app, _client = self.fixture()
        first = SimpleNamespace(x=5, y=6)
        last = SimpleNamespace(x=10, y=12)
        app["begin_mask_selection"]()
        app["begin"](first)
        app["visual_frame_id"] += 1
        app["finish"](last)
        self.assertIs(app["mask_mode"], True)
        self.assertEqual(app["vision_masks"], [(20, 20, 24, 24)])
        app["begin"](first)
        app["finish"](last)
        self.assertIs(app["mask_mode"], False)
        self.assertEqual(app["vision_masks"], [(20, 20, 24, 24), (5, 6, 10, 12)])
        self.assertEqual(app["frame"].getpixel((6, 8)), (0, 0, 0))
        self.assertEqual(app["frame"].getpixel((12, 12)), (240, 240, 240))
        self.assertFalse(app["vision_scope_reviewed"].get())
        self.assert_vision_state(app, "normal")

        app["vision_scope_reviewed"].set(True)
        app["begin_mask_selection"]()
        self.assert_vision_state(app, "disabled")
        self.assertFalse(app["vision_scope_reviewed"].get())
        app["cancel_mask_selection"]()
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
                app.update(frame=frame, source_size=size, source_rect=(0, 0, *size))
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
        for name in _VISION_CONTROLS[:4]:
            app[name].configure.assert_called_with(state="disabled")
        app["prepare_masked_png"].assert_not_called()
        app["Thread"].assert_not_called()
        client.inspect.assert_not_called()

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
        def __init__(self, parent, *, name, text, command, takefocus):
            self.parent = parent
            self.name = name
            self.text = text
            self.command = command
            self.takefocus = takefocus
            self.pack_options = None

        def winfo_manager(self):
            return "pack" if self.pack_options is not None else ""

        def pack(self, **options):
            self.pack_options = options

        def pack_forget(self):
            self.pack_options = None

        def invoke(self):
            self.command()

    def add_button(self, app, variable, widget_name, caption):
        assignment = next(
            node for node in _MAIN.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == variable for target in node.targets)
        )
        app["ttk"] = SimpleNamespace(Button=self.Button)
        exec(compile(ast.Module(body=[assignment], type_ignores=[]), str(_SOURCE), "exec"), app)
        button = app[variable]
        self.assertEqual(button.name, widget_name)
        self.assertEqual(button.text, caption)
        self.assertIs(button.takefocus, True)
        return button

    def test_historical_action_opens_configuration_in_the_current_workspace(self):
        workspace = object()
        app = dict(active_page="learning_data", historical_review_actions=object(),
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

    def test_learning_teach_action_handles_zero_short_and_ready_models_and_uses_draft_guard(self):
        workspace = object()
        app = dict(
            active_page="learning_data", learning_content=workspace, learning_tabs=Mock(),
            learning_summary=Mock(), learning_quality_summary=Mock(), learning_quality_label=object(),
            model=None, model_source="", format_quality_summary=Mock(),
            workspace_panel=Mock(), page_frames={"teach": object()}, cancel_visual_mouse_click=Mock(),
        )
        app["learning_tabs"].select.return_value = str(workspace)
        app["workspace_panel"].confirm_pending_changes.return_value = False
        install_callbacks(app, ("open_teach_from_learning", "refresh_learning_summary", "show_page"))
        button = self.add_button(app, "learning_open_teach_button", "learning_open_teach", "Open Teach")
        for model in (None, SimpleNamespace(sample_count=11, ready=False)):
            with self.subTest(model=model):
                app["model"] = model
                app["refresh_learning_summary"]()
                self.assertEqual(button.pack_options["before"], app["learning_quality_label"])
        button.invoke()
        app["workspace_panel"].confirm_pending_changes.assert_called_once_with()
        app["cancel_visual_mouse_click"].assert_not_called()
        self.assertEqual(app["active_page"], "learning_data")

        app["show_page"] = Mock()
        button.invoke()
        app["show_page"].assert_called_once_with("teach")
        app["model"] = SimpleNamespace(sample_count=12, ready=True)
        app["refresh_learning_summary"]()
        self.assertIsNone(button.pack_options)
        button.invoke()
        app["show_page"].assert_called_once_with("teach")

    def test_ai_monitor_action_navigates_without_capture_and_keeps_zero_mask_scope_available(self):
        app = dict(
            vars(scope_preview), active_page="ai_assist", ai_content=object(), ai_page_toolbar=object(),
            ai_scope_summary=Mock(), ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(),
            frame=None, photo=None, source_rect=None, source_size=None, source_label=None,
            mask_mode=False, vision_masks=(), preview_running=False, frame_timestamp=None,
            monitor_tools=Mock(), root=Mock(),
        )
        app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page))
        install_callbacks(app, ("update_ai_scope_summary", "open_monitor_from_ai_scope",
                                "optional_mask_scope_ready"))
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        app["update_ai_scope_summary"]()
        self.assertEqual(button.pack_options["before"], app["ai_page_toolbar"])
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        app["monitor_tools"].toggle.invoke.assert_not_called()
        app["root"].after_idle.assert_not_called()

        app.update(frame=SimpleNamespace(width=480, height=300), source_rect=(0, 0, 480, 300),
                   source_size=(480, 300), source_label="Synthetic local source")
        app["update_ai_scope_summary"]()
        self.assertIsNone(button.pack_options)
        self.assertIn("0 black exclusion mask(s)", app["ai_scope_summary"].set.call_args.args[0])

    def test_ai_mask_action_reveals_cancel_without_canceling_or_reauthorizing(self):
        app = dict(
            vars(scope_preview), active_page="ai_assist", ai_content=object(),
            ai_page_toolbar=object(), ai_scope_summary=Mock(),
            ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(),
            ai_scope_mask_hint=Mock(), ai_mask_tools_button=Mock(),
            frame=object(), photo=None, source_rect=(0, 0, 480, 300), source_size=(480, 300),
            source_label="Synthetic local source", mask_mode=True, vision_masks=((1, 1, 2, 2),),
            vision_scope_reviewed=Value(False), root=Mock(), mask_cancel_button=Mock(),
            cancel_mask_selection=Mock(),
        )
        app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page))
        app["mask_cancel_button"].winfo_viewable.return_value = 1
        app["mask_cancel_button"].instate.return_value = True
        tools = SimpleNamespace(open=False, toggle=Mock())
        tools.toggle.invoke.side_effect = lambda: setattr(tools, "open", True)
        app["monitor_tools"] = tools
        install_callbacks(app, ("update_ai_scope_summary", "open_monitor_from_ai_scope",
                                "optional_mask_scope_ready"))
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        app["update_ai_scope_summary"]()
        self.assertIsNotNone(button.pack_options)
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        tools.toggle.invoke.assert_called_once_with()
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
        tools.toggle.invoke.assert_called_once_with()  # Leave an already expanded section open.

    def test_ai_crop_action_asks_for_fresh_authorization_if_navigation_clears_the_frame(self):
        app = dict(
            vars(scope_preview), active_page="ai_assist", ai_content=object(),
            frame=SimpleNamespace(width=640, height=400), status=Mock(),
            mask_mode=False, monitor_tools=Mock(), root=Mock(),
        )
        app["show_page"] = Mock(side_effect=lambda page: app.update(active_page=page, frame=None))
        install_callbacks(app, ("open_monitor_from_ai_scope",))
        button = self.add_button(app, "ai_scope_monitor_button", "ai_open_game_monitor", "Open Game Monitor")
        button.invoke()
        app["show_page"].assert_called_once_with("monitor")
        text = app["status"].set.call_args.args[0]
        self.assertEqual(text, "The retained frame was cleared. In Game Monitor, authorize a source "
                               "at least 480×300 again, then crop if needed.")
        self.assertIn(text, display_language.MESSAGES)
        app["monitor_tools"].toggle.invoke.assert_not_called()
        app["root"].after_idle.assert_not_called()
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
        hint = self.Button(None, name="mask_hint", text="No masks applied. Masks are optional.",
                           command=Mock(), takefocus=False)
        app = dict(
            vars(scope_preview), root=root, active_page="ai_assist", ai_content=object(),
            ai_page_toolbar=object(), ai_scope_summary=Mock(),
            ai_scope_crop_hint=Mock(), ai_scope_crop_hint_text=Mock(), ai_scope_mask_hint=hint,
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
        app = dict(active_page=source, learning_content=workspace, learning_tabs=tabs,
                   show_page=navigate, game_policy_changed=Mock(), source_policy_round_stopped=Mock(),
                   game_quality_changed=Mock(), game_demonstration_changed=Mock())
        install_callbacks(app, ("open_learning_workspace_from", "navigate_from_training_guide"))
        # Read the two real controller options rather than substituting a test route.
        options_name = f"{source}_options"
        options_assignment = next(
            node for node in _MAIN.body if isinstance(node, ast.Assign) and
            any(isinstance(name, ast.Name) and name.id == options_name for name in node.targets)
        )
        exec(compile(ast.Module(body=[options_assignment], type_ignores=[]), str(_SOURCE), "exec"), app)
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


if __name__ == "__main__":
    unittest.main()
