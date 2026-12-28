"""Offline UI callback checks for scene-history wiring. OpenAI-Codex"""

from copy import deepcopy
import ast
from pathlib import Path
from queue import Empty
from threading import Event, Lock
from types import SimpleNamespace
import sys
import tkinter as tk
import unittest
import unittest.mock

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPOSITORY_ROOT / "src" / "python"))

from shadowplayer_worker.app import scope_preview as scope_preview_module
from shadowplayer_worker.perception import scene_history, scope_reading


class _Variable:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Image:
    def __init__(self, name, size=(100, 100)):
        self.name = name
        self.size = size
        self.close_calls = 0

    def close(self):
        self.close_calls += 1


class _PreviewResults:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)

    def get_nowait(self):
        if not self.items:
            raise Empty
        return self.items.pop(0)


class _DigitStripPanel:
    """Count frame invalidation callbacks without constructing a Tk widget."""

    def __init__(self):
        self.frame_changed_calls = 0

    def frame_changed(self):
        self.frame_changed_calls += 1


class _Root:
    def __init__(self):
        self.next_id = 0
        self.callbacks = {}
        self.cancelled = []

    def after(self, _delay, callback):
        self.next_id += 1
        timer_id = f"timer-{self.next_id}"
        self.callbacks[timer_id] = callback
        return timer_id

    def after_cancel(self, timer_id):
        self.cancelled.append(timer_id)


class _PollLoop:
    def __init__(self):
        self.callbacks = []
        self.cancel_calls = 0

    def schedule(self, callback):
        self.callbacks.append(callback)

    def cancel(self):
        self.cancel_calls += 1
        self.callbacks.clear()


class _Epoch:
    def __init__(self):
        self.current_ticket = None

    def begin(self):
        self.current_ticket = object()
        return self.current_ticket

    def current(self, ticket):
        return ticket is self.current_ticket

    def invalidate(self):
        self.current_ticket = None


class _ReviewSession:
    def __init__(self):
        self.generation = 4

    def accepts_result(self, generation):
        return generation == self.generation

    def invalidate(self):
        self.generation += 1


class _MemorySession:
    def __init__(self):
        self.clear_calls = 0

    def clear(self):
        self.clear_calls += 1


class _Mailbox(scope_preview_module.AIRequestMailbox):
    """Count reads while keeping the production deadline, queue, and cancellation."""

    def __init__(self, token, result, *, clock, send_gate=None):
        super().__init__(token, clock=clock)
        self.take_calls = 0
        self.start_review_deadline()
        if not self.claim_worker():
            raise AssertionError("The synthetic request did not acquire its mailbox")
        if send_gate is not None and not self.authorize_send(lambda: send_gate.authorize(token)):
            raise AssertionError("The synthetic request did not acquire its send permit")
        if result is not None and not self.publish((token, result, None, None)):
            raise AssertionError("The synthetic reply did not enter its mailbox")

    def take(self):
        self.take_calls += 1
        return super().take()


class _TrackedSceneHistorySession(scene_history.SceneHistorySession):
    def __init__(self):
        super().__init__()
        self.clear_calls = 0
        self.review_calls = 0

    def clear(self):
        self.clear_calls += 1
        super().clear()

    def review(self, *args, **kwargs):
        self.review_calls += 1
        return super().review(*args, **kwargs)


class _MainBindings(ast.NodeVisitor):
    """Collect names local to main without treating nested function locals as cells."""

    def __init__(self, main):
        self.main = main
        self.names = set()

    def visit_FunctionDef(self, node):
        self.names.add(node.name)
        if node is self.main:
            for statement in node.body:
                self.visit(statement)

    def visit_AsyncFunctionDef(self, node):
        self.names.add(node.name)
        if node is self.main:
            for statement in node.body:
                self.visit(statement)

    def visit_ClassDef(self, node):
        self.names.add(node.name)

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Param)):
            self.names.add(node.id)

    def visit_Import(self, node):
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.name != "*":
                self.names.add(alias.asname or alias.name)


def _compile_main_callbacks(callback_names, source_path, globals_map):
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    main = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "main"
    )
    functions = {
        node.name: node for node in main.body
        if isinstance(node, ast.FunctionDef)
    }
    missing = set(callback_names) - set(functions)
    if missing:
        raise AssertionError(f"Missing production callbacks: {sorted(missing)}")

    bindings = _MainBindings(main)
    bindings.visit(main)
    nodes = [node for name in callback_names for node in ast.walk(functions[name])]
    referenced = {
        node.id for node in nodes if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    captured = (bindings.names & referenced) - set(callback_names)
    for name in callback_names:
        for statement in functions[name].body:
            if isinstance(statement, ast.Nonlocal):
                captured.update(statement.names)
    captured.difference_update({"initial", "updates"})
    captured_names = tuple(sorted(captured))

    # OpenAI-Codex_SourceCode01: optional state may be None, but a captured callback must be callable.
    initial = dict(globals_map)
    initial.update(globals_map.get("_callback_state", {}))
    called_names = {
        node.func.id for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    missing_callables = {
        name for name in captured & (functions.keys() | called_names)
        if not callable(initial.get(name))
    }
    if missing_callables:
        raise AssertionError(f"Unbound production callbacks: {sorted(missing_callables)}")

    initial_names = []
    for name in captured_names:
        initial_names.append(ast.Assign(
            targets=[ast.Name(id=name, ctx=ast.Store())],
            value=ast.Call(
                func=ast.Attribute(
                    value=ast.Name(id="initial", ctx=ast.Load()),
                    attr="get", ctx=ast.Load(),
                ),
                args=[ast.Constant(value=name)], keywords=[],
            ),
        ))

    set_body = []
    if captured_names:
        set_body.append(ast.Nonlocal(names=list(captured_names)))
    for name in captured_names:
        set_body.append(ast.If(
            test=ast.Compare(
                left=ast.Constant(value=name), ops=[ast.In()],
                comparators=[ast.Name(id="updates", ctx=ast.Load())],
            ),
            body=[ast.Assign(
                targets=[ast.Name(id=name, ctx=ast.Store())],
                value=ast.Subscript(
                    value=ast.Name(id="updates", ctx=ast.Load()),
                    slice=ast.Constant(value=name), ctx=ast.Load(),
                ),
            )],
            orelse=[],
        ))
    set_body.append(ast.Return(value=ast.Constant(value=None)))
    set_state = ast.FunctionDef(
        name="_set_state",
        args=ast.arguments(
            posonlyargs=[], args=[ast.arg(arg="updates")], vararg=None,
            kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
        ),
        body=set_body, decorator_list=[], returns=None, type_comment=None,
        type_params=[],
    )
    snapshot = ast.FunctionDef(
        name="_snapshot_state",
        args=ast.arguments(
            posonlyargs=[], args=[], vararg=None, kwonlyargs=[],
            kw_defaults=[], kwarg=None, defaults=[],
        ),
        body=[ast.Return(value=ast.Dict(
            keys=[ast.Constant(value=name) for name in captured_names],
            values=[ast.Name(id=name, ctx=ast.Load()) for name in captured_names],
        ))],
        decorator_list=[], returns=None, type_comment=None, type_params=[],
    )
    result_keys = [ast.Constant(value=name) for name in callback_names]
    result_values = [ast.Name(id=name, ctx=ast.Load()) for name in callback_names]
    result_keys.extend((ast.Constant(value="_set_state"), ast.Constant(value="_snapshot_state")))
    result_values.extend((ast.Name(id="_set_state", ctx=ast.Load()),
                          ast.Name(id="_snapshot_state", ctx=ast.Load())))
    factory = ast.FunctionDef(
        name="_make_callbacks",
        args=ast.arguments(
            posonlyargs=[], args=[ast.arg(arg="initial")], vararg=None,
            kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
        ),
        body=(
            initial_names
            + [deepcopy(functions[name]) for name in callback_names]
            + [set_state, snapshot, ast.Return(value=ast.Dict(
                keys=result_keys, values=result_values,
            ))]
        ),
        decorator_list=[], returns=None, type_comment=None, type_params=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[]))
    namespace = dict(globals_map)
    exec(compile(module, str(source_path), "exec"), namespace)
    return namespace["_make_callbacks"](initial)


class _UIHarness:
    CALLBACKS = (
        "current_reading_scope_key",
        "refresh_numeric_confirmation_button",
        "clear_numeric_confirmation",
        "clear_numeric_reading",
        "numeric_confirmation_is_current",
        "stage_numeric_confirmation",
        "clear_scene_history",
        "scene_history_module",
        "schedule_scene_history_expiry",
        "discard_scene_history_request",
        "discard_numeric_reading_request",
        "numeric_opt_in_changed",
        "scene_category_history_opt_in_changed",
        # OpenAI-Codex_SourceCode05: capture the real signal cancellation closure.
        "cancel_signal_analysis",
        "invalidate_analysis",
        "update_preview_display_size",
        "_abort_preview_delivery",
        "discard_preview_results",
        "poll_preview",
        "start_monitoring",
        "pause_monitoring",
        "finish_ai_request",
        "expire_ai_review",
        "poll_ai",
    )

    def __init__(self):
        self.root = _Root()
        self.poll_loop = _PollLoop()
        self.thread_factory = unittest.mock.Mock()
        self.preview_results = _PreviewResults()
        self.digit_strip_panel = _DigitStripPanel()
        self.scene_opt_in = _Variable(True)
        self.scene_text = _Variable("")
        self.numeric_text = _Variable("previous numeric text")
        self.numeric_opt_in = _Variable(False)
        self.numeric_confirmation_button = unittest.mock.Mock()
        self.numeric_session = _MemorySession()
        self.review_session = _ReviewSession()
        self.review_epoch = _Epoch()
        self.send_gate = unittest.mock.Mock(wraps=scope_preview_module.OneShotSendGate())
        self.now = 10.0
        self.config = SimpleNamespace(modality="vision", api_key="", provider="test")
        self.clear_reasons = []
        self.scope_current = True
        self.source_checks = []
        stop_hook = {"callback": lambda **_kwargs: None}
        self.rendered = []
        self.status = _Variable("")
        self.ai_text = _Variable("")
        self.analysis_text = _Variable("")
        self.vision_consent = _Variable(True)
        target = SimpleNamespace(
            handle=101, pid=202, thread=303, title="Synthetic window",
            kind="window", size=(100, 100), geometry=None,
        )
        initial_frame = _Image("frame-10")

        def request_source_is_current(check_target, check_source, expected_geometry,
                                      expected_size, dpi_window):
            current = self.state
            self.source_checks.append((
                check_target, check_source, expected_geometry, expected_size, dpi_window,
            ))
            return (
                check_target is current["target"]
                and check_source == current["source_label"]
                and expected_geometry is None
                and expected_size == tuple(current["source_size"])
                and dpi_window is None
            )

        def result_scope_is_current(*_args, source_is_current=None):
            return (
                self.scope_current and callable(source_is_current)
                and source_is_current() is True
            )

        self.base_globals = {
            "Empty": Empty,
            "_close_preview_thumbnail": scope_preview_module._close_preview_thumbnail,
            "_close_preview_entry": scope_preview_module._close_preview_entry,
            "close_region_delivery_image": lambda image: image.close(),
            "stop_visual_teaching": lambda **_kwargs: None,
            "stop_active_practice": unittest.mock.Mock(),
            "invalidate_screen_review": unittest.mock.Mock(),
            "cancel_bar_measurement_gesture": lambda: None,
            "monitor_frames": lambda *_args: None,
            "Thread": self.thread_factory,
            "Event": Event,
            "isfinite": scope_preview_module.isfinite,
            "PreviewCaptureStamp": scope_preview_module.PreviewCaptureStamp,
            "ScopeMaskIntersectionError": scope_reading.ScopeMaskIntersectionError,
            "review_scope_reading_scene": scope_reading.review_scope_reading_scene,
            "verify_scope_reading": scope_reading.verify_scope_reading,
            "verify_signal_review_evidence": scope_reading.verify_signal_review_evidence,
            "monotonic": self.clock,
            "_AI_REVIEW_TIMEOUT_UNSENT": scope_preview_module._AI_REVIEW_TIMEOUT_UNSENT,
            "_AI_REVIEW_TIMEOUT_AUTHORIZED": scope_preview_module._AI_REVIEW_TIMEOUT_AUTHORIZED,
            "visual_response_contains_configured_secret": lambda *_args: False,
            "_contains_configured_secret": lambda *_args: False,
            "_safe_configured_text": lambda value, *_args: value,
            "ai_result_scope_is_current": result_scope_is_current,
            "_request_visual_source_is_current": request_source_is_current,
            "_current_visual_source_is_current": lambda check_target, check_source: (
                self.scope_current and check_target is self.state["target"]
                and check_source == self.state["source_label"]
            ),
            "foreground_scope_is_current": lambda *_args: True,
            "preview_delivery_is_current": lambda *_args: True,
            "discard_dimension_mismatch": lambda *_args: False,
            "clear_frame_search": lambda *_args: None,
            "clear_visual_prediction": lambda *_args: None,
            "render_ai_result": lambda result, **kwargs: self.rendered.append((result, kwargs)),
            "ai_location_fingerprint": lambda: "synthetic-location",
            "refresh_ai_location_choices": lambda: None,
            "update_ai_buttons": lambda: None,
            "update_monitor_buttons": lambda: None,
            "sync_bar_measurement_frame": lambda: None,
            "update_bar_measurement_controls": lambda: None,
            "pause_visual_teaching": lambda: None,
            "stop_monitoring": lambda **kwargs: stop_hook["callback"](**kwargs),
            "clear_historical_candidate": lambda *_args, **_kwargs: None,
            "clear_location_preview": lambda: None,
            "bind_visual_alignment_frame": lambda: None,
            "note_local_change_frame_arrived": lambda: None,
            "show": lambda **_kwargs: None,
            "preview_lock": Lock(),
            "preview_stop_event": Event(),
            "region_delivery_images": {},
            "visual_teach_consent": _Variable(True),
            "preview_display_size": [None],
            "preview_thumbnails": {},
            "preview_poll_active": False,
            "preview_poll_loop": self.poll_loop,
            "preview_results": self.preview_results,
            "preview_generation": 12,
            "preview_running": True,
            "digit_strip_panel": self.digit_strip_panel,
            "active_page": "monitor",
            "visual_scope_generation": 7,
            "visual_scope_revision": 0,
            "visual_scope_mode": "selected_window",
            "mask_mode": False,
            "canvas": SimpleNamespace(winfo_viewable=lambda: 1,
                                      winfo_width=lambda: 328, winfo_height=lambda: 188,
                                      delete=lambda *_args: None),
            "ai_config": self.config,
            "api": object(),
            "target": target,
            "source_label": "synthetic selected window",
            "source_rect": (0, 0, 100, 100),
            "source_size": (100, 100),
            "vision_masks": (),
            "root": self.root,
            "tk": tk,
            "numeric_confirmation_button": self.numeric_confirmation_button,
            "session": self.review_session,
            "ai_review_epoch": self.review_epoch,
            "ai_send_gate": self.send_gate,
            "ai_review_busy": False,
            "historical_review_busy": False,
            "status": self.status,
            "ai_text": self.ai_text,
            "analysis_text": self.analysis_text,
            "vision_scope_reviewed": self.vision_consent,
            "screen_review_confirmed": _Variable(False),
            "screen_review_bounds_text": _Variable(""),
            "screen_review_status": _Variable(""),
            "screen_review_result_tree": SimpleNamespace(
                get_children=lambda *_args: (), delete=lambda *_args: None,
            ),
            "screen_review_snapshots": [],
            "visual_alignment_context": None,
            "visual_project": SimpleNamespace(recorder=SimpleNamespace(state="idle")),
            "_callback_state": {
                "signal_analysis_job": None,
                "reading_baseline": None,
                "reading_baseline_scope": None,
                "reading_baseline_frame_id": None,
                "reading_baseline_captured_at_ms": None,
                "numeric_selection_epoch": [0],
                "bar_measurement_generation": 0,
                "visual_scope_time_origin": 1.0,
                "one_direction_action_panel": None,
                "bar_measurement_state": SimpleNamespace(clear_current_values=lambda: None),
                "bar_roles_confirmed": _Variable(False),
                "bar_sample_text": _Variable(""),
                "bar_measurement_status": _Variable(""),
                "frame": initial_frame,
                "photo": None,
                "frame_timestamp": "capture-10",
                "visual_frame_id": 10,
                "visual_frame_captured_at_ms": 1000,
                "visual_frame_captured_at_monotonic": 1.0,
                "screen_review_plan": None,
                "scene_history_session": [None],
                "scene_history_revision": [0],
                "scene_history_ticket": [None],
                "scene_history_expiry": [None],
                "scene_history_expiry_serial": [0],
                "scene_category_history_opt_in": self.scene_opt_in,
                "scene_category_history_text": self.scene_text,
                "reading_baseline_revision": 0,
                "numeric_reading_revision": [0],
                "numeric_reading_expiry": [None],
                "numeric_reading_ticket": [None],
                "numeric_reading_session": self.numeric_session,
                "numeric_reading_opt_in": self.numeric_opt_in,
                "numeric_confirmation_pending": [None],
                "numeric_confirmation_expiry": [None],
                "numeric_confirmation_busy": [False],
                "numeric_history_text": self.numeric_text,
                "ai_active_mailbox": None,
                "ai_worker_busy": False,
                "ai_worker_token": None,
                "ai_worker_scope": None,
                "ai_worker_after": None,
                "ai_result_request_token": None,
                "ai_inspection": None,
                "ai_observation": None,
                "ai_visual_verification": None,
                "ai_reviewed": False,
                "ai_signal_binding": None,
                "ai_location_context": None,
                "ai_review_token": None,
            },
        }
        clear_hook = {"callback": lambda *_args, **_kwargs: None}
        self.base_globals["clear"] = lambda *args, **kwargs: clear_hook["callback"](*args, **kwargs)
        self.callbacks = _compile_main_callbacks(
            self.CALLBACKS,
            Path(scope_preview_module.__file__).resolve(),
            self.base_globals,
        )

        def clear_with_reason(*args, **kwargs):
            reason = args[0] if args else kwargs.get("reason")
            self.clear_reasons.append(reason)
            return self.callbacks["clear_scene_history"]()

        clear_hook["callback"] = clear_with_reason
        self.clear_hook = clear_hook
        stop_hook["callback"] = lambda **_kwargs: self.set_state(preview_running=False)
        self.base_globals.pop("_callback_state", None)

    @property
    def state(self):
        return self.callbacks["_snapshot_state"]()

    def set_state(self, **values):
        self.callbacks["_set_state"](values)

    def clock(self):
        return self.now

    def pend_numeric_confirmation(self):
        """Set up a pending confirmation for invalidation tests. OpenAI-Codex_SourceCode05."""
        timer = self.root.after(30_000, lambda: None)
        state = self.state
        ticket = (43, state["numeric_reading_revision"][0], state["visual_scope_generation"], "monitor")
        state["numeric_confirmation_pending"][0] = (ticket, 4, 0, "synthetic-location", 30.0)
        state["numeric_confirmation_expiry"][0] = timer
        self.callbacks["refresh_numeric_confirmation_button"]()
        return timer

    def request_scope(self):
        state = self.state
        frame = state["frame"]
        return (
            state["target"], state["source_label"], frame,
            tuple(state["source_rect"]), tuple(state["source_size"]), None, None,
            tuple(frame.size), tuple(state["vision_masks"]), state["ai_config"], "scope_reading",
            tuple(frame.size), f"capture-{state['visual_frame_id']}", None,
            state["visual_frame_id"], state["visual_frame_captured_at_ms"],
            0, None, None, False, None, None,
        )

    def queue_scene_result(self, category, token, *, sent=True):
        state = self.state
        frame_id = state["visual_frame_id"]
        captured_at = state["visual_frame_captured_at_ms"]
        frame = state["frame"]
        config = state["ai_config"]
        scope_key = self.callbacks["current_reading_scope_key"]()
        expected_scene_scope = (
            scope_key, state["visual_scope_generation"], state["active_page"], id(config),
        )
        ticket = (
            token, state["scene_history_revision"][0], expected_scene_scope, object(),
        )
        state["scene_history_ticket"][0] = ticket
        event = SimpleNamespace(
            name="Synthetic region", meaning="Synthetic visible category",
            confidence=.95, bounds=(.1, .1, .2, .2), order=0,
            scene_kind=category,
        )
        result = SimpleNamespace(modality="scope_reading", text=(), events=(event,))
        self.send_gate.arm(token)
        mailbox = _Mailbox(
            token, result if sent else None, clock=self.clock,
            send_gate=self.send_gate if sent else None,
        )
        request_scope = self.request_scope()
        self.set_state(
            ai_active_mailbox=mailbox,
            ai_worker_busy=True,
            ai_worker_token=token,
            ai_worker_scope=request_scope,
            ai_worker_after=None,
            ai_result_request_token=None,
            ai_inspection=None,
            ai_observation=None,
            ai_visual_verification=None,
            ai_reviewed=False,
            ai_signal_binding=None,
        )
        review_ticket = self.review_epoch.begin()
        return mailbox, result, ticket, review_ticket

    def deliver_scene_result(self, category, token):
        mailbox, result, ticket, review_ticket = self.queue_scene_result(category, token)
        self.callbacks["poll_ai"](
            mailbox, self.review_session.generation, review_ticket,
        )
        return mailbox, result, ticket


class SceneHistoryCallbackTests(unittest.TestCase):
    """Targets real callbacks, opt-in isolation, stale work, and zero extra sends."""

    def test_poll_preview_reentry_does_not_consume_a_second_frame(self):
        # OpenAI-Codex_SourceCode01: idle rendering cannot reenter the poll.
        harness = _UIHarness()
        first, second = _Image("first"), _Image("second")
        for image in (first, second):
            harness.preview_results.put((
                12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
            ))
        shown = []

        thumbnails = [_Image("thumbnail-1"), _Image("thumbnail-2")]
        for image, thumbnail in zip((first, second), thumbnails):
            harness.state["preview_thumbnails"][id(image)] = (thumbnail, (320, 180))

        def show(**kwargs):
            self.assertIs(kwargs["preview_render"][0], thumbnails[len(shown)])
            self.assertEqual(thumbnails[len(shown)].close_calls, 0)
            shown.append(kwargs["preview_frame"])
            self.assertTrue(harness.state["preview_poll_active"])
            if len(shown) == 1:
                harness.callbacks["poll_preview"](12)
                self.assertEqual(len(harness.preview_results.items), 1)

        harness.set_state(show=show)
        harness.callbacks["poll_preview"](12)
        self.assertEqual(shown, [first, second])
        self.assertFalse(harness.state["preview_poll_active"])
        self.assertIs(harness.state["frame"], second)
        self.assertEqual([thumbnail.close_calls for thumbnail in thumbnails], [1, 1])
        self.assertEqual(harness.state["preview_thumbnails"], {})

    def test_poll_preview_releases_thumbnail_and_guard_on_render_error(self):
        # OpenAI-Codex_SourceCode01: a failed render must not retain its thumbnail.
        harness = _UIHarness()
        image, thumbnail = _Image("frame"), _Image("thumbnail")
        harness.state["preview_thumbnails"][id(image)] = (thumbnail, (320, 180))
        harness.preview_results.put((
            12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
        ))

        def fail_render(**_kwargs):
            raise RuntimeError("synthetic render failure")

        harness.set_state(show=fail_render)
        with self.assertRaisesRegex(RuntimeError, "synthetic render failure"):
            harness.callbacks["poll_preview"](12)
        self.assertEqual(thumbnail.close_calls, 1)
        self.assertFalse(harness.state["preview_poll_active"])
        self.assertEqual(harness.state["preview_thumbnails"], {})

    def test_poll_preview_failure_revokes_current_scope_and_drains_late_frames(self):
        # OpenAI-Codex_SourceCode01: A failed render must stop its own generation.
        harness = _UIHarness()
        old = harness.state["frame"]
        stop = harness.state["preview_stop_event"]
        image, thumbnail = _Image("incoming"), _Image("thumbnail")
        late, late_thumbnail = _Image("late"), _Image("late thumbnail")
        harness.state["preview_thumbnails"][id(image)] = (thumbnail, (320, 180))
        harness.state["preview_thumbnails"][id(late)] = (late_thumbnail, (320, 180))
        harness.preview_results.put((
            12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
        ))

        def fail_render(**_kwargs):
            harness.preview_results.put((
                12, late, scope_preview_module.PreviewCaptureStamp("synthetic", 2001, 2.001), None,
            ))
            raise RuntimeError("render failed")

        harness.set_state(show=fail_render)
        with self.assertRaisesRegex(RuntimeError, "render failed"):
            harness.callbacks["poll_preview"](12)
        self.assertTrue(stop.is_set())
        self.assertFalse(harness.state["preview_running"])
        self.assertEqual(harness.state["preview_generation"], 13)
        self.assertIsNone(harness.state["target"])
        self.assertIsNone(harness.state["frame"])
        self.assertEqual([item.close_calls for item in (old, image, thumbnail, late, late_thumbnail)],
                         [1, 1, 1, 1, 1])
        self.assertEqual(harness.state["preview_thumbnails"], {})
        self.assertEqual(harness.poll_loop.cancel_calls, 1)

    def test_old_render_failure_cannot_revoke_a_reentrant_new_generation(self):
        harness = _UIHarness()
        old_stop = harness.state["preview_stop_event"]
        new_stop = Event()
        image, thumbnail = _Image("incoming"), _Image("thumbnail")
        replacement, queued = _Image("replacement"), _Image("new queued")
        new_target = object()
        harness.state["preview_thumbnails"][id(image)] = (thumbnail, (320, 180))
        harness.preview_results.put((
            12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
        ))

        def replace_then_fail(**_kwargs):
            old_stop.set()
            image.close()
            harness.set_state(preview_generation=13, preview_running=True,
                              preview_stop_event=new_stop, frame=replacement, target=new_target)
            harness.preview_results.put((
                13, queued, scope_preview_module.PreviewCaptureStamp("synthetic", 3000, 3.0), None,
            ))
            raise RuntimeError("old render failed")

        harness.set_state(show=replace_then_fail)
        with self.assertRaisesRegex(RuntimeError, "old render failed"):
            harness.callbacks["poll_preview"](12)
        self.assertFalse(new_stop.is_set())
        self.assertTrue(harness.state["preview_running"])
        self.assertEqual(harness.state["preview_generation"], 13)
        self.assertIs(harness.state["frame"], replacement)
        self.assertIs(harness.state["target"], new_target)
        self.assertEqual([item.close_calls for item in (image, thumbnail, replacement, queued)],
                         [1, 1, 0, 0])
        self.assertEqual(harness.poll_loop.cancel_calls, 0)
        self.assertEqual(harness.clear_reasons, [])

    def test_delivery_and_cleanup_errors_preserve_the_original_failure(self):
        harness = _UIHarness()
        old = harness.state["frame"]
        stop = harness.state["preview_stop_event"]
        image, thumbnail = _Image("incoming"), _Image("thumbnail")
        primary = RuntimeError("original delivery failure")

        def fail_before_transfer(*_args):
            raise primary

        def fail_close():
            image.close_calls += 1
            raise ValueError("image close failed")

        def fail_clear(*_args, **_kwargs):
            raise LookupError("clear failed")

        image.close = fail_close
        harness.clear_hook["callback"] = fail_clear
        harness.set_state(clear_frame_search=fail_before_transfer)
        harness.state["preview_thumbnails"][id(image)] = (thumbnail, (320, 180))
        harness.preview_results.put((
            12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
        ))
        with self.assertRaisesRegex(RuntimeError, "original delivery failure") as caught:
            harness.callbacks["poll_preview"](12)
        self.assertIs(caught.exception, primary)
        self.assertTrue(any("ValueError" in note for note in primary.__notes__))
        self.assertTrue(any("LookupError" in note for note in primary.__notes__))
        self.assertTrue(stop.is_set())
        self.assertFalse(harness.state["preview_running"])
        self.assertIsNone(harness.state["target"])
        self.assertIsNone(harness.state["frame"])
        self.assertEqual([item.close_calls for item in (old, image, thumbnail)], [1, 1, 1])
        self.assertFalse(harness.state["vision_scope_reviewed"].get())

    def test_failed_queue_cleanup_continues_and_incomplete_clear_revokes_consent(self):
        # OpenAI-Codex_SourceCode01: A failed close must not strand later queued frames.
        harness = _UIHarness()
        bad, good = _Image("bad"), _Image("good")
        thumbnail = _Image("bad thumbnail")
        incoming = _Image("incoming")
        deleted = []
        harness.base_globals["canvas"].delete = deleted.append
        harness.clear_hook["callback"] = lambda *_args, **_kwargs: False

        def fail_close():
            bad.close_calls += 1
            raise ValueError("queued close failed")

        def fail_render(**_kwargs):
            for image in (bad, good):
                harness.preview_results.put((
                    12, image, scope_preview_module.PreviewCaptureStamp("synthetic", 2001, 2.001), None,
                ))
            raise RuntimeError("render failed")

        bad.close = fail_close
        harness.state["preview_thumbnails"][id(bad)] = (thumbnail, (320, 180))
        harness.preview_results.put((
            12, incoming, scope_preview_module.PreviewCaptureStamp("synthetic", 2000, 2.0), None,
        ))
        harness.set_state(show=fail_render)
        with self.assertRaisesRegex(RuntimeError, "render failed") as caught:
            harness.callbacks["poll_preview"](12)
        self.assertEqual([item.close_calls for item in (bad, good, thumbnail, incoming)], [1, 1, 1, 1])
        self.assertTrue(any("ValueError" in note for note in caught.exception.__notes__))
        self.assertFalse(harness.state["vision_scope_reviewed"].get())
        self.assertIn("all", deleted)
        self.assertFalse(harness.state["preview_running"])

    def test_started_preview_revokes_on_initial_ui_or_schedule_failure(self):
        # OpenAI-Codex_SourceCode01: No real worker is started by this fixture.
        for failure in ("status", "buttons", "schedule"):
            with self.subTest(failure=failure):
                harness = _UIHarness()
                harness.set_state(preview_running=False, preview_stop_event=None)
                primary = RuntimeError(failure)
                original_set = harness.status.set

                def set_status(value):
                    if failure == "status":
                        raise primary
                    original_set(value)

                def update_buttons():
                    if failure == "buttons":
                        raise primary

                harness.status.set = set_status
                harness.set_state(update_monitor_buttons=update_buttons)
                if failure == "schedule":
                    harness.poll_loop.schedule = unittest.mock.Mock(side_effect=primary)
                with self.assertRaises(RuntimeError) as caught:
                    harness.callbacks["start_monitoring"]()
                self.assertIs(caught.exception, primary)
                harness.thread_factory.return_value.start.assert_called_once_with()
                stop = harness.thread_factory.call_args.kwargs["args"][-1]
                self.assertTrue(stop.is_set())
                self.assertFalse(harness.state["preview_running"])
                self.assertIsNone(harness.state["target"])

    def test_preview_pending_schedule_false_keeps_started_worker(self):
        harness = _UIHarness()
        harness.set_state(preview_running=False, preview_stop_event=None)
        harness.poll_loop.schedule = unittest.mock.Mock(return_value=False)
        harness.callbacks["start_monitoring"]()
        self.assertTrue(harness.state["preview_running"])
        self.assertFalse(harness.state["preview_stop_event"].is_set())
        harness.thread_factory.return_value.start.assert_called_once_with()

    def test_reentrant_schedule_failure_keeps_outer_guard_and_new_generation(self):
        for replace in (False, True):
            with self.subTest(replace=replace):
                harness = _UIHarness()
                old_stop = harness.state["preview_stop_event"]
                new_stop = Event()
                new_target, new_frame = object(), _Image("new")
                primary = RuntimeError("reentrant schedule failed")
                harness.set_state(preview_poll_active=True)

                def fail_schedule(_callback):
                    if replace:
                        old_stop.set()
                        harness.set_state(preview_generation=13, preview_running=True,
                                          preview_stop_event=new_stop, target=new_target, frame=new_frame)
                    raise primary

                harness.poll_loop.schedule = fail_schedule
                with self.assertRaises(RuntimeError) as caught:
                    harness.callbacks["poll_preview"](12)
                self.assertIs(caught.exception, primary)
                self.assertTrue(harness.state["preview_poll_active"])
                self.assertFalse(new_stop.is_set())
                if replace:
                    self.assertTrue(harness.state["preview_running"])
                    self.assertIs(harness.state["target"], new_target)
                    self.assertIs(harness.state["frame"], new_frame)
                    self.assertEqual(new_frame.close_calls, 0)
                else:
                    self.assertTrue(old_stop.is_set())
                    self.assertFalse(harness.state["preview_running"])

    def test_abort_releases_baseline_before_failing_clear_and_independent_cleanup(self):
        harness = _UIHarness()
        frame = harness.state["frame"]
        baseline = _Image("old authorized baseline")
        harness.set_state(reading_baseline=baseline, reading_baseline_scope=(7, "old"),
                          reading_baseline_frame_id=10, reading_baseline_captured_at_ms=1000,
                          reading_baseline_revision=4)
        def fail_baseline_close():
            baseline.close_calls += 1
            raise OSError("baseline close failed")

        baseline.close = fail_baseline_close
        primary = RuntimeError("delivery failed")
        practice_stop = unittest.mock.Mock()
        review_clear = unittest.mock.Mock(side_effect=ValueError("review cleanup failed"))
        harness.set_state(stop_active_practice=practice_stop, invalidate_screen_review=review_clear)

        def fail_clear(*_args, **_kwargs):
            self.assertIsNone(harness.state["reading_baseline"])
            raise LookupError("numeric cleanup failed")

        harness.clear_hook["callback"] = fail_clear
        harness.callbacks["_abort_preview_delivery"](12, primary)
        self.assertEqual((frame.close_calls, baseline.close_calls), (1, 1))
        self.assertIsNone(harness.state["reading_baseline_scope"])
        self.assertIsNone(harness.state["reading_baseline_frame_id"])
        self.assertIsNone(harness.state["reading_baseline_captured_at_ms"])
        self.assertEqual(harness.state["reading_baseline_revision"], 5)
        practice_stop.assert_called_once_with("page", close_window=True)
        review_clear.assert_called_once()
        self.assertFalse(harness.vision_consent.get())
        self.assertTrue(any("OSError" in note for note in primary.__notes__))
        self.assertTrue(any("LookupError" in note for note in primary.__notes__))
        self.assertTrue(any("ValueError" in note for note in primary.__notes__))

    def test_abort_does_not_clear_reentrant_new_baseline_or_authorization(self):
        harness = _UIHarness()
        old_frame = harness.state["frame"]
        harness.set_state(reading_baseline=old_frame, reading_baseline_scope=(7, "old"))
        new_frame, new_baseline, new_target = _Image("new frame"), _Image("new baseline"), object()
        primary = RuntimeError("delivery failed")
        practice_stop = unittest.mock.Mock()
        review_clear = unittest.mock.Mock()
        harness.set_state(stop_active_practice=practice_stop, invalidate_screen_review=review_clear)

        def replace_then_fail(*_args, **_kwargs):
            harness.set_state(preview_generation=14, preview_running=True, target=new_target,
                              frame=new_frame, reading_baseline=new_baseline,
                              reading_baseline_scope=(9, "new"), visual_scope_mode="selected_window")
            raise LookupError("old clear failed")

        harness.clear_hook["callback"] = replace_then_fail
        harness.callbacks["_abort_preview_delivery"](12, primary)
        self.assertEqual(old_frame.close_calls, 1)
        self.assertEqual((new_frame.close_calls, new_baseline.close_calls), (0, 0))
        self.assertIs(harness.state["reading_baseline"], new_baseline)
        self.assertIs(harness.state["target"], new_target)
        self.assertTrue(harness.state["preview_running"])
        practice_stop.assert_not_called()
        review_clear.assert_not_called()

    def test_poll_preview_keeps_opted_in_baseline_for_the_next_confirmed_read(self):
        harness = _UIHarness()
        with unittest.mock.patch.object(
                scene_history, "SceneHistorySession", _TrackedSceneHistorySession):
            first_mailbox, _, _ = harness.deliver_scene_result("icon", 41)
            self.assertEqual(
                harness.source_checks[-1],
                (harness.state["target"], "synthetic selected window", None, (100, 100), None),
            )
            self.assertEqual(first_mailbox.take_calls, 1)
            session = harness.state["scene_history_session"][0]
            self.assertIsInstance(session, _TrackedSceneHistorySession)
            self.assertIn("A later confirmed frame is needed", harness.scene_text.get())

            previous_frame = harness.state["frame"]
            numeric_timer = harness.pend_numeric_confirmation()
            harness.numeric_confirmation_button.configure.assert_called_once_with(state="normal")
            next_frame = _Image("frame-11")
            harness.preview_results.put((
                12,
                next_frame,
                scope_preview_module.PreviewCaptureStamp("capture-11", 2000, 2.0),
                None,
            ))
            harness.callbacks["poll_preview"](12)

            self.assertIs(harness.state["frame"], next_frame)
            self.assertEqual(harness.state["visual_frame_id"], 11)
            self.assertEqual(harness.state["visual_frame_captured_at_ms"], 2000)
            self.assertEqual(previous_frame.close_calls, 1)
            self.assertEqual(harness.digit_strip_panel.frame_changed_calls, 1)
            self.assertIs(harness.state["scene_history_session"][0], session)
            self.assertEqual(session.clear_calls, 0)
            self.assertEqual(harness.scene_text.get(), "")
            self.assertIsNone(harness.state["scene_history_ticket"][0])
            self.assertIsNone(harness.state["numeric_confirmation_pending"][0])
            self.assertIsNone(harness.state["numeric_confirmation_expiry"][0])
            self.assertIn(numeric_timer, harness.root.cancelled)
            harness.numeric_confirmation_button.configure.assert_called_with(state="disabled")
            self.assertEqual(harness.numeric_session.clear_calls, 0)
            harness.callbacks["pause_monitoring"]()
            self.assertFalse(harness.state["preview_running"])

            second_mailbox, _, _ = harness.deliver_scene_result("object", 42)
            displayed = harness.scene_text.get()
            self.assertEqual(second_mailbox.take_calls, 1)
            self.assertIn("Frames 10 → 11 were captured at 1000 → 2000 ms", displayed)
            self.assertIn("report changed from icon to object", displayed)
            self.assertIn("Recheck this region", displayed)
            self.assertIs(harness.state["scene_history_session"][0], session)
            self.assertEqual(session.review_calls, 2)
            self.assertEqual(session.clear_calls, 0)
            self.assertIsNone(harness.state["scene_history_ticket"][0])

    def test_new_frame_clears_a_pending_scene_ticket_and_its_old_baseline(self):
        harness = _UIHarness()
        with unittest.mock.patch.object(
                scene_history, "SceneHistorySession", _TrackedSceneHistorySession):
            harness.deliver_scene_result("icon", 51)
            session = harness.state["scene_history_session"][0]
            harness.scene_text.set("Old comparison details")
            harness.state["scene_history_ticket"][0] = (
                52,
                harness.state["scene_history_revision"][0],
                (harness.callbacks["current_reading_scope_key"](), 7, "monitor", id(harness.config)),
                object(),
            )
            next_frame = _Image("frame-11")
            harness.preview_results.put((
                12,
                next_frame,
                scope_preview_module.PreviewCaptureStamp("capture-11", 2000, 2.0),
                None,
            ))

            harness.callbacks["poll_preview"](12)

            self.assertEqual(harness.digit_strip_panel.frame_changed_calls, 1)
            self.assertIsNone(harness.state["scene_history_session"][0])
            self.assertIsNone(harness.state["scene_history_ticket"][0])
            self.assertEqual(harness.scene_text.get(), "")
            self.assertEqual(session.clear_calls, 1)
            self.assertIsNone(harness.state["numeric_confirmation_pending"][0])
            harness.numeric_confirmation_button.configure.assert_called_with(state="disabled")

    def test_numeric_opt_in_is_independent_and_scene_opt_out_clears_scene_state(self):
        harness = _UIHarness()
        with unittest.mock.patch.object(
                scene_history, "SceneHistorySession", _TrackedSceneHistorySession):
            harness.deliver_scene_result("icon", 61)
            session = harness.state["scene_history_session"][0]
            scene_ticket = (62, 0, ("scope", 7, "monitor", id(harness.config)), object())
            harness.state["scene_history_ticket"][0] = scene_ticket
            harness.state["numeric_reading_ticket"][0] = (63, 0, 7, "monitor")
            numeric_timer = harness.pend_numeric_confirmation()
            harness.numeric_confirmation_button.configure.assert_called_once_with(state="normal")

            harness.callbacks["numeric_opt_in_changed"]()

            self.assertEqual(harness.numeric_session.clear_calls, 1)
            self.assertIsNone(harness.state["numeric_reading_ticket"][0])
            self.assertIsNone(harness.state["numeric_confirmation_pending"][0])
            self.assertIsNone(harness.state["numeric_confirmation_expiry"][0])
            self.assertIn(numeric_timer, harness.root.cancelled)
            harness.numeric_confirmation_button.configure.assert_called_with(state="disabled")
            self.assertEqual(harness.numeric_text.get(), "")
            self.assertIs(harness.state["scene_history_session"][0], session)
            self.assertIs(harness.state["scene_history_ticket"][0], scene_ticket)
            self.assertIn("Frame 10 was captured", harness.scene_text.get())
            self.assertEqual(session.clear_calls, 0)

            harness.scene_opt_in.set(False)
            harness.callbacks["scene_category_history_opt_in_changed"]()

            self.assertIsNone(harness.state["scene_history_session"][0])
            self.assertIsNone(harness.state["scene_history_ticket"][0])
            self.assertEqual(harness.scene_text.get(), "")
            self.assertEqual(session.clear_calls, 1)

    def test_expired_scope_and_stale_mailbox_do_not_compare_or_clear_newer_work(self):
        harness = _UIHarness()
        with unittest.mock.patch.object(
                scene_history, "SceneHistorySession", _TrackedSceneHistorySession):
            harness.deliver_scene_result("icon", 71)
            session = harness.state["scene_history_session"][0]
            original_text = harness.scene_text.get()
            pending_ticket = (
                73, harness.state["scene_history_revision"][0],
                (harness.callbacks["current_reading_scope_key"](), 7, "monitor", id(harness.config)),
                object(),
            )
            harness.state["scene_history_ticket"][0] = pending_ticket
            current_mailbox = _Mailbox(73, SimpleNamespace(), clock=harness.clock)
            harness.set_state(
                ai_active_mailbox=current_mailbox, ai_worker_token=73,
                ai_worker_scope=harness.request_scope(),
            )
            stale_mailbox = _Mailbox(72, SimpleNamespace(), clock=harness.clock)
            review_ticket = harness.review_epoch.begin()
            review_calls = session.review_calls

            harness.callbacks["poll_ai"](
                stale_mailbox, harness.review_session.generation, review_ticket,
            )

            self.assertEqual(stale_mailbox.take_calls, 0)
            self.assertEqual(session.review_calls, review_calls)
            self.assertIs(harness.state["scene_history_ticket"][0], pending_ticket)
            self.assertEqual(harness.scene_text.get(), original_text)

            result = SimpleNamespace(
                modality="scope_reading", text=(), events=(),
            )
            expired_mailbox = _Mailbox(73, result, clock=harness.clock)
            harness.scope_current = False
            expired_scope = harness.request_scope()
            self.assertIsNotNone(expired_scope)
            harness.set_state(
                ai_active_mailbox=expired_mailbox, ai_worker_token=73,
                ai_worker_scope=expired_scope,
            )

            harness.callbacks["poll_ai"](
                expired_mailbox, harness.review_session.generation, review_ticket,
            )

            self.assertEqual(expired_mailbox.take_calls, 1)
            self.assertIsNone(harness.state["scene_history_session"][0])
            self.assertIsNone(harness.state["scene_history_ticket"][0])
            self.assertEqual(session.review_calls, review_calls)
            self.assertNotIn("Frames 10 →", harness.scene_text.get())
            self.assertEqual(
                harness.clear_reasons[-1],
                "AI result discarded because foreground, source, or request scope changed.",
            )

    def test_request_revocation_and_deadline_discard_pending_scene_results(self):
        for outcome in ("revoked", "unsent_timeout", "authorized_timeout"):
            with self.subTest(outcome=outcome):
                harness = _UIHarness()
                harness.deliver_scene_result("icon", 81)
                rendered = list(harness.rendered)
                mailbox, _, ticket, review_ticket = harness.queue_scene_result(
                    "object", 82, sent=outcome != "unsent_timeout",
                )
                self.assertIs(harness.state["scene_history_ticket"][0], ticket)
                if outcome == "revoked":
                    harness.review_epoch.invalidate()
                    expected = "The request permission changed. Any late response was discarded."
                else:
                    harness.now += scope_preview_module._AI_REVIEW_TIMEOUT
                    expected = (scope_preview_module._AI_REVIEW_TIMEOUT_AUTHORIZED
                                if outcome == "authorized_timeout"
                                else scope_preview_module._AI_REVIEW_TIMEOUT_UNSENT)

                for _ in range(2):
                    harness.callbacks["poll_ai"](
                        mailbox, harness.review_session.generation, review_ticket,
                    )
                harness.send_gate.revoke.assert_called_once_with(82)
                self.assertFalse(harness.send_gate.authorize(82))
                self.assertEqual(mailbox.take_calls, 0)
                self.assertEqual(harness.ai_text.get(), expected)
                if outcome != "revoked":
                    self.assertEqual(harness.status.get(), expected)
                self.assertEqual(harness.rendered, rendered)
                self.assertIsNone(harness.state["scene_history_ticket"][0])
                self.assertIsNone(harness.state["scene_history_session"][0])
                self.assertIsNone(harness.state["ai_active_mailbox"])
                self.assertIsNone(harness.state["ai_worker_after"])
                self.assertFalse(harness.state["ai_worker_busy"])

    def test_callback_compiler_rejects_an_omitted_production_callback(self):
        harness = _UIHarness()
        without_expiry = tuple(name for name in harness.CALLBACKS if name != "expire_ai_review")
        with self.assertRaisesRegex(AssertionError, "Unbound production callbacks.*expire_ai_review"):
            _compile_main_callbacks(
                without_expiry, Path(scope_preview_module.__file__).resolve(), harness.base_globals,
            )

    def test_old_expiry_timer_cannot_clear_a_new_scene_session(self):
        harness = _UIHarness()
        callbacks = harness.callbacks
        old_session = _TrackedSceneHistorySession()
        harness.state["scene_history_session"][0] = old_session
        harness.scene_text.set("Old details")
        self.assertTrue(callbacks["schedule_scene_history_expiry"]())
        old_timer_id = harness.state["scene_history_expiry"][0][0]
        old_expire = harness.root.callbacks[old_timer_id]

        callbacks["clear_scene_history"]()
        new_session = _TrackedSceneHistorySession()
        harness.state["scene_history_session"][0] = new_session
        harness.scene_text.set("New details")
        self.assertTrue(callbacks["schedule_scene_history_expiry"]())
        new_timer_id = harness.state["scene_history_expiry"][0][0]
        new_expire = harness.root.callbacks[new_timer_id]

        old_expire()
        self.assertIs(harness.state["scene_history_session"][0], new_session)
        self.assertEqual(new_session.clear_calls, 0)
        self.assertEqual(harness.scene_text.get(), "New details")

        new_expire()
        self.assertIsNone(harness.state["scene_history_session"][0])
        self.assertEqual(new_session.clear_calls, 1)
        self.assertEqual(harness.scene_text.get(), "")

    def test_display_callbacks_do_not_start_or_send_ai_requests(self):
        source_path = Path(scope_preview_module.__file__).resolve()
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        functions = {
            node.name: node for node in main.body
            if isinstance(node, ast.FunctionDef)
        }
        displayed_callbacks = (
            "clear_scene_history",
            "schedule_scene_history_expiry",
            "discard_scene_history_request",
            "discard_numeric_reading_request",
            "numeric_opt_in_changed",
            "scene_category_history_opt_in_changed",
            "invalidate_analysis",
            "poll_preview",
            "pause_monitoring",
            "finish_ai_request",
            "expire_ai_review",
            "stage_numeric_confirmation",
            "numeric_confirmation_is_current",
            "poll_ai",
        )
        forbidden_direct_calls = {
            "inspect_with_ai", "MultimodalClient", "request_once",
        }

        for callback_name in displayed_callbacks:
            with self.subTest(callback=callback_name):
                callback = functions[callback_name]
                for node in ast.walk(callback):
                    if not isinstance(node, ast.Call):
                        continue
                    called = node.func
                    if isinstance(called, ast.Name):
                        self.assertNotIn(called.id, forbidden_direct_calls)
                    elif isinstance(called, ast.Attribute):
                        self.assertNotIn(called.attr, {"inspect", "request_once"})
                        if called.attr == "start":
                            receiver = called.value
                            starts_thread = (
                                isinstance(receiver, ast.Name)
                                and receiver.id in {"Thread", "thread", "request_thread"}
                            ) or (
                                isinstance(receiver, ast.Call)
                                and isinstance(receiver.func, ast.Name)
                                and receiver.func.id == "Thread"
                            )
                            self.assertFalse(starts_thread)

    def test_page_switch_clears_history_and_confirmation_precedes_any_worker(self):
        source_path = Path(scope_preview_module.__file__).resolve()
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        functions = {
            node.name: node for node in main.body
            if isinstance(node, ast.FunctionDef)
        }
        show_page = functions["show_page"]
        clear_line = min(
            node.lineno for node in ast.walk(show_page)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "clear_scene_history"
        )
        page_assignment_line = min(
            node.lineno for node in ast.walk(show_page)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "active_page"
                    for target in node.targets)
            and isinstance(node.value, ast.Name) and node.value.id == "page"
        )
        self.assertLess(clear_line, page_assignment_line)

        inspect = functions["inspect_with_ai"]
        history_gate = next(
            node for node in ast.walk(inspect)
            if isinstance(node, ast.If)
            and "scene_category_history_opt_in.get() is True" in ast.unparse(node.test)
            and "scope_reading" in ast.unparse(node.test)
        )
        self.assertTrue(any(
            isinstance(node, ast.Assign)
            and any(isinstance(child, ast.Name) and child.id == "scene_history_ticket"
                    for target in node.targets for child in ast.walk(target))
            for node in ast.walk(history_gate)
        ))
        review_line = min(
            node.lineno for node in ast.walk(inspect)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name) and node.func.id == "review_ai_request"
        )
        cancel_guard_line = min(
            node.lineno for node in ast.walk(inspect)
            if isinstance(node, ast.If) and "confirmed is not True" in ast.unparse(node.test)
        )
        worker_start_line = min(
            node.lineno for node in ast.walk(inspect)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "request_thread"
            and node.func.attr == "start"
        )
        self.assertLess(review_line, cancel_guard_line)
        self.assertLess(cancel_guard_line, worker_start_line)


class PreviewCadenceWorkerTests(unittest.TestCase):
    def test_worker_spaces_captures_after_render_and_publish_work(self):
        # OpenAI-Codex_SourceCode01: Run the extracted worker with synthetic resources only.
        source = Path(scope_preview_module.__file__).resolve().read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        worker = next(node for node in main.body
                      if isinstance(node, ast.FunctionDef) and node.name == "monitor_frames")
        now = [10.0]
        starts, completions, waits, failures, images, thumbnails = [], [], [], [], [], []

        class Stop:
            stopped = False

            def is_set(self):
                return self.stopped

            def wait(self, seconds):
                waits.append(seconds)
                now[0] += seconds
                return self.stopped

        stop = Stop()

        def capture(_api, _target, _rect, _masks, *, on_captured):
            starts.append(now[0])
            now[0] += 0.0625
            completions.append(now[0])
            on_captured()
            image = _Image("synthetic capture")
            images.append(image)
            return image

        def thumbnail(_image, _size):
            now[0] += 0.125
            image = _Image("synthetic thumbnail")
            thumbnails.append(image)
            return image

        def publish(entry, event, rendered):
            now[0] += 0.0625
            entry[1].close()
            rendered[0].close()
            if len(starts) == 2:
                event.stopped = True

        namespace = {
            "api": object(), "preview_lock": Lock(), "preview_display_size": [(320, 180)],
            "foreground_scope_is_current": lambda *_args: True,
            "authorized_monitor_snapshot": capture, "monotonic": lambda: now[0],
            "make_preview_capture_stamp": scope_preview_module.make_preview_capture_stamp,
            "datetime": SimpleNamespace(now=lambda: SimpleNamespace(
                astimezone=lambda: SimpleNamespace(isoformat=lambda **_kwargs: "synthetic"),
            )),
            "_make_preview_thumbnail": thumbnail, "publish_preview": publish,
            "_close_preview_thumbnail": scope_preview_module._close_preview_thumbnail,
            "_wait_preview_cadence": scope_preview_module._wait_preview_cadence,
            "stop_worker_for_scope_error": lambda *args: failures.append(args),
        }
        module = ast.fix_missing_locations(ast.Module(body=[worker], type_ignores=[]))
        exec(compile(module, "<synthetic preview worker>", "exec"), namespace)
        namespace["monitor_frames"](object(), (0, 0, 100, 100), (), 0.0, 1, stop)
        self.assertEqual(failures, [])
        self.assertEqual(len(starts), 2)
        self.assertEqual(starts[1] - completions[0], 0.25)
        self.assertEqual(waits, [0.0625])
        self.assertEqual([image.close_calls for image in images + thumbnails], [1, 1, 1, 1])


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_SourceCode04
