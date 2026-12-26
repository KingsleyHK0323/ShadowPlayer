"""Synthetic identity checks for the hosted XWayland probe.

OpenAI-Codex_SourceCode04
"""

from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from io import StringIO
import os
import unittest
from types import FunctionType, ModuleType, SimpleNamespace, TracebackType
from unittest.mock import Mock, call, patch

from tests.python.integration import verify_linux_xwayland as probe


_TITLE = "ShadowPlayer hosted XWayland synthetic"
_INNER_ID = 0x200001
_WRAPPER_ID = 0x200002
_SCREEN_ID = 0x100
_VIEWABLE = 2
_LOGICAL = (1536, 864)


def _synthetic_signals():
    """Replace only the probe's signal binding. OpenAI-Codex_SourceCode05."""
    signals = ModuleType("synthetic_probe_signal")
    signals.SIGALRM = 14
    signals.SIGTERM = 15
    calls = Mock()
    signals.signal = calls.signal
    signals.alarm = calls.alarm
    return signals, calls


class TkWrapperTests(unittest.TestCase):
    def setUp(self):
        self._reset_window_fixture()

    def _reset_window_fixture(self):
        self.screen = SimpleNamespace(id=_SCREEN_ID)
        self.wrapper = Mock(id=_WRAPPER_ID)
        self.wrapper.get_attributes.return_value = SimpleNamespace(
            override_redirect=False, map_state=_VIEWABLE,
        )
        # Tk 8.6 publishes a title-cased class, independently of the Python spelling.
        self.wrapper.get_wm_class.return_value = ("shadowplayerhostedxwayland", "Shadowplayerhostedxwayland")
        self.wrapper.get_wm_name.return_value = _TITLE
        self.inner = Mock(id=_INNER_ID)
        self.inner.query_tree.return_value = SimpleNamespace(root=self.screen, parent=self.wrapper)
        self.root = Mock()
        self.root.winfo_id.return_value = _INNER_ID
        self.root.wm_frame.return_value = hex(_INNER_ID)
        self.connection = Mock()
        self.connection.screen.return_value = SimpleNamespace(root=self.screen)
        self.connection.create_resource_object.return_value = self.inner

    def read_wrapper(self, *, expected_xid=None):
        return probe._tk_wrapper(self.connection, self.root, _TITLE, viewable_state=_VIEWABLE,
                                 expected_xid=expected_xid)

    def test_only_the_direct_tk_wrapper_is_read_when_wm_frame_is_the_inner_id(self):
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, True))
        self.connection.create_resource_object.assert_called_once_with("window", _INNER_ID)
        self.wrapper.query_tree.assert_not_called()
        self.root.wm_frame.assert_not_called()

    def test_waits_for_wrapper_metadata_without_resolving_the_screen_root(self):
        self.inner.query_tree.return_value.parent = self.screen
        self.assertIsNone(self.read_wrapper())
        self.wrapper.get_attributes.assert_not_called()
        self.inner.query_tree.return_value.parent = self.wrapper
        self.wrapper.get_wm_name.side_effect = (None, _TITLE)
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, False))
        self.assertEqual(self.read_wrapper(), (self.inner, self.wrapper, True))

    def test_changed_xid_is_rejected_before_reading_incomplete_metadata(self):
        self.wrapper.id += 1
        self.wrapper.get_wm_name.return_value = None
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_WRAPPER_CHANGED$"):
            self.read_wrapper(expected_xid=_WRAPPER_ID)
        self.wrapper.get_wm_name.assert_not_called()

    def test_class_title_override_and_screen_must_match(self):
        cases = (
            ("class", lambda: (self.wrapper.get_wm_class, ("synthetic", "ShadowPlayerHostedXWayland")),
             "XWAYLAND_VIEW_WM_CLASS"),
            ("instance", lambda: (self.wrapper.get_wm_class, ("", "Shadowplayerhostedxwayland")),
             "XWAYLAND_VIEW_WM_CLASS"),
            ("title", lambda: (self.wrapper.get_wm_name, "Other window"), "XWAYLAND_VIEW_WM_TITLE"),
            ("override", lambda: (self.wrapper.get_attributes,
                                  SimpleNamespace(override_redirect=True, map_state=_VIEWABLE)),
             "XWAYLAND_VIEW_OVERRIDE_REDIRECT"),
            ("screen", lambda: (self.inner.query_tree,
                                SimpleNamespace(root=SimpleNamespace(id=9), parent=self.wrapper)),
             "XWAYLAND_VIEW_X11_ROOT"),
            ("wrapper", lambda: (self.inner.query_tree,
                                 SimpleNamespace(root=self.screen, parent=self.inner)),
             "XWAYLAND_VIEW_WRAPPER_XID"),
        )
        for field, select_override, code in cases:
            with self.subTest(field=field):
                self._reset_window_fixture()
                method, value = select_override()
                method.return_value = value
                with self.assertRaisesRegex(probe._Failure, f"^{code}$"):
                    self.read_wrapper()

    def test_native_pid_evidence_and_api_exceptions_keep_separate_diagnostics(self):
        bad_window = type("BadWindow", (Exception,), {})
        modules = {
            "Xlib": SimpleNamespace(
                X=SimpleNamespace(IsViewable=_VIEWABLE, AnyPropertyType=0),
                Xatom=SimpleNamespace(CARDINAL=6),
                error=SimpleNamespace(BadWindow=bad_window),
            ),
            "Xlib.ext": SimpleNamespace(res=SimpleNamespace(extname="X-Resource", LocalClientPIDMask=2)),
        }
        def reset_native_fixture():
            self._reset_window_fixture()
            self.connection.intern_atom.return_value = 1
            self.connection.has_extension.return_value = True
            self.wrapper.get_full_property.return_value = None
            self.connection.res_query_client_ids.return_value = SimpleNamespace(ids=[
                SimpleNamespace(spec=SimpleNamespace(mask=2), value=[os.getpid()]),
            ])

        with patch.dict(probe.sys.modules, modules):
            reset_native_fixture()
            self.assertEqual(probe._owned_x11_windows(self.connection, self.root, _TITLE, _WRAPPER_ID),
                             (self.inner, self.wrapper))
            self.connection.res_query_client_ids.assert_called_once_with([{"client": _WRAPPER_ID, "mask": 2}])
            cases = (
                ("wrapper", "get_full_property", SimpleNamespace(property_type=6, format=32, value=[0]),
                 "XWAYLAND_VIEW_WM_PID"),
                ("connection", "has_extension", False, "XWAYLAND_VIEW_XRES_UNAVAILABLE"),
                ("connection", "res_query_client_ids", SimpleNamespace(ids=[]), "XWAYLAND_VIEW_XRES_PID"),
            )
            for owner, method, value, code in cases:
                with self.subTest(code=code):
                    reset_native_fixture()
                    getattr(getattr(self, owner), method).return_value = value
                    with self.assertRaisesRegex(probe._Failure, f"^{code}$"):
                        probe._owned_x11_windows(self.connection, self.root, _TITLE, _WRAPPER_ID)
            reset_native_fixture()
            fault = AttributeError("synthetic API detail")
            self.connection.res_query_client_ids.side_effect = fault
            try:
                probe._owned_x11_windows(self.connection, self.root, _TITLE, _WRAPPER_ID)
            except AttributeError as raised:
                self.assertIs(raised, fault)
                self.assertRegex(probe._unexpected_probe_code(raised), r"^PROBE_ATTR_L[1-9][0-9]{0,3}$")
            else:
                self.fail("The X11 API error did not reach the safe diagnostic handler")


class SwayViewIdentityTests(unittest.TestCase):
    def setUp(self):
        self.geometry = probe._ClientGeometry(
            (1920, 1080), (8, 24, 1024, 640), (8, 24, 1024, 640), (1024, 640),
        )
        self.read_owned_client = Mock(return_value=(_WRAPPER_ID, self.geometry))
        self.output = ("HEADLESS-1", {"x": 0, "y": 0, "width": 1536, "height": 864})
        self.view = {
            "window": _WRAPPER_ID, "pid": os.getpid(), "name": _TITLE, "shell": "xwayland",
            "rect": {"x": 0, "y": 0, "width": 1040, "height": 672},
            "window_rect": {"x": 8, "y": 0, "width": 1024, "height": 640},
            "focused": True, "visible": True,
        }

    def verify(self, *, settling=False, views=None, logical=_LOGICAL, expected_xid=None):
        with patch.object(probe, "_views", return_value=(
            [(self.output, self.view)] if views is None else views
        )):
            return probe._verify_owned_view(
                None, self.read_owned_client, _TITLE, logical,
                expected_xid=expected_xid, settling=settling,
            )

    def test_joins_sway_only_to_the_verified_wrapper_not_the_inner_window(self):
        self.assertIsNone(self.verify())
        self.view["window"] = _INNER_ID
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_XID_MISMATCH$"):
            self.verify(settling=True)

    def test_missing_publication_can_wait_at_both_scales_but_final_check_refuses(self):
        for logical in (_LOGICAL, (1280, 720)):
            with self.subTest(logical=logical):
                self.output[1].update(width=logical[0], height=logical[1])
                cases = (
                    ({}, (None, None), "XWAYLAND_VIEW_X11_UNPUBLISHED"),
                    ({"window": 0}, (_WRAPPER_ID, self.geometry), "XWAYLAND_VIEW_SWAY_XID_MISSING"),
                    ({"name": None}, (_WRAPPER_ID, self.geometry), "XWAYLAND_VIEW_SWAY_TITLE_MISSING"),
                )
                for changes, readback, code in cases:
                    with self.subTest(code=code), patch.dict(self.view, changes):
                        self.read_owned_client.return_value = readback
                        self.assertEqual(self.verify(settling=True, logical=logical,
                                                     expected_xid=_WRAPPER_ID), code)
                        with self.assertRaisesRegex(probe._Failure, f"^{code}$"):
                            self.verify(logical=logical, expected_xid=_WRAPPER_ID)
                self.read_owned_client.return_value = (_WRAPPER_ID, self.geometry)
                self.assertIsNone(self.verify(logical=logical, expected_xid=_WRAPPER_ID))

    def test_pinned_sway_xid_mismatch_is_rejected_even_if_x11_has_not_reappeared(self):
        self.view["window"] = _WRAPPER_ID + 1
        self.read_owned_client.return_value = (None, None)
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_SWAY_XID_CHANGED$"):
            self.verify(settling=True, expected_xid=_WRAPPER_ID)
        self.read_owned_client.assert_not_called()

    def test_geometry_uses_client_size_and_requires_real_containment(self):
        self.assertIsNone(self.verify())
        for geometry in (
            None,
            probe._ClientGeometry((1000, 640), self.geometry.wrapper, self.geometry.inner, (1024, 640)),
            probe._ClientGeometry((1920, 1080), self.geometry.wrapper, (7, 24, 1024, 640), (1024, 640)),
            probe._ClientGeometry((1920, 1080), self.geometry.wrapper, self.geometry.inner, (1000, 640)),
        ):
            with self.subTest(geometry=geometry):
                self.read_owned_client.return_value = (_WRAPPER_ID, geometry)
                self.assertEqual(self.verify(settling=True), "XWAYLAND_VIEW_GEOMETRY")
                with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_GEOMETRY$"):
                    self.verify()
        self.read_owned_client.return_value = (_WRAPPER_ID, self.geometry)
        self.view["window_rect"]["width"] -= 1
        self.assertEqual(self.verify(settling=True), "XWAYLAND_VIEW_GEOMETRY")
        with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_GEOMETRY$"):
            self.verify()
        self.view["window_rect"]["width"] += 1
        self.assertIsNone(self.verify())

    def test_extra_wrong_shell_wrong_title_and_wrong_pid_fail_closed(self):
        with self.assertRaisesRegex(probe._Failure, "^SWAY_FOREIGN_VIEW$"):
            self.verify(views=[(self.output, self.view), (self.output, dict(self.view))])
        for field, value, code in (
            ("shell", "xdg_shell", "XWAYLAND_VIEW_SWAY_SHELL"),
            ("name", "Other window", "XWAYLAND_VIEW_SWAY_TITLE"),
            ("pid", os.getpid() + 1, "XWAYLAND_VIEW_SWAY_PID"),
            ("window", True, "XWAYLAND_VIEW_SWAY_XID"),
        ):
            with self.subTest(field=field), patch.dict(self.view, {field: value}):
                with self.assertRaisesRegex(probe._Failure, f"^{code}$"):
                    self.verify(settling=True)


class _StyleToken:
    """Model a Tcl object that renders as a style name without string equality."""

    def __init__(self, name):
        self.name = name

    def __str__(self):
        return self.name


class PageSelectionTests(unittest.TestCase):
    def setUp(self):
        self._reset_page_fixture()

    def _reset_page_fixture(self):
        self.page = "teach"
        self.nav = {key: Mock() for key in probe._PAGE_IDS}
        self.frames = {key: Mock() for key in probe._PAGE_IDS}
        self.content = {key: (Mock(), Mock()) for key in probe._PAGE_IDS}
        self.shell = SimpleNamespace(nav_buttons=self.nav, page_frames=self.frames)
        self.root = Mock()
        self.root.focus_get.return_value = self.nav[self.page]
        self.events = ["home", "monitor", self.page]
        for key in probe._PAGE_IDS:
            self.nav[key].cget.return_value = _StyleToken(
                "SelectedNav.TButton" if key == self.page else "TButton",
            )
            self.frames[key].winfo_viewable.return_value = key == self.page
            for widget in self.content[key]:
                widget.winfo_viewable.return_value = key == self.page

    def check_state(self):
        probe._check_page_state(
            self.root, self.shell, self.content, self.page, self.nav[self.page],
            self.events, ["home", "monitor", self.page],
        )

    def test_selects_only_the_expected_stringified_tcl_style(self):
        self.assertNotEqual(self.nav[self.page].cget("style"), "SelectedNav.TButton")
        self.check_state()
        self.nav["home"].cget.return_value = _StyleToken("SelectedNav.TButton")
        with self.assertRaisesRegex(probe._Failure, "^PAGE_STYLE$"):
            self.check_state()

    def test_requires_real_frame_and_page_content_visibility(self):
        cases = (
            ("active frame", lambda: self.frames[self.page], False),
            ("inactive frame", lambda: self.frames["home"], True),
            ("active label", lambda: self.content[self.page][0], False),
            ("inactive entry", lambda: self.content["home"][1], True),
        )
        for label, select_widget, viewable in cases:
            with self.subTest(widget=label):
                self._reset_page_fixture()
                select_widget().winfo_viewable.return_value = viewable
                with self.assertRaisesRegex(probe._Failure, "^PAGE_FRAME$"):
                    self.check_state()

    def test_requires_the_navigation_focus_and_exact_callback_order(self):
        self.root.focus_get.return_value = self.nav["home"]
        with self.assertRaisesRegex(probe._Failure, "^PAGE_FOCUS$"):
            self.check_state()
        for events in (["monitor", "home", self.page], ["home", "monitor", self.page, self.page]):
            with self.subTest(events=events):
                self._reset_page_fixture()
                self.events[:] = events
                with self.assertRaisesRegex(probe._Failure, "^PAGE_EVENT$"):
                    self.check_state()

    def test_each_fixture_page_requests_a_label_and_focusable_entry(self):
        from tkinter import ttk

        labels = {key: key.title() for key in probe._PAGE_IDS}
        with patch.object(ttk, "Label") as label, patch.object(ttk, "Entry") as entry:
            content = probe._add_page_content(self.shell, labels)
        self.assertEqual(tuple(content), probe._PAGE_IDS)
        for key, label_call, entry_call in zip(
            probe._PAGE_IDS, label.call_args_list, entry.call_args_list, strict=True,
        ):
            self.assertEqual(label_call.args, (self.frames[key],))
            self.assertEqual(label_call.kwargs["text"], labels[key])
            self.assertIs(label_call.kwargs["takefocus"], False)
            self.assertEqual(entry_call.args, (self.frames[key],))
            self.assertIs(entry_call.kwargs["takefocus"], True)

    def test_tab_reaches_only_the_active_page_entry_without_forcing_focus(self):
        expected_entry = self.content[self.page][1]
        pump = Mock()

        def traverse(root, *, stop_at, on_focus):
            self.assertIs(root, self.root)
            self.assertIs(stop_at, expected_entry)
            on_focus(self.nav["imitate"])
            self.root.focus_get.return_value = expected_entry
            on_focus(expected_entry)

        self.assertIs(probe._tab_into_page(self.root, self.content, self.page, traverse, pump),
                      expected_entry)
        pump.assert_called_once_with()
        expected_entry.focus_set.assert_not_called()

        def wrong_page(_root, *, stop_at, on_focus):
            on_focus(self.content["home"][1])

        with self.assertRaisesRegex(probe._Failure, "^PAGE_STATE$"):
            probe._tab_into_page(self.root, self.content, self.page, wrong_page, pump)
        with self.assertRaisesRegex(probe._Failure, "^PAGE_FOCUS$"):
            probe._tab_into_page(self.root, self.content, self.page,
                                 Mock(side_effect=AssertionError("synthetic traversal failure")), pump)


class TransitionDeadlineTests(unittest.TestCase):
    def test_metadata_arriving_after_deadline_does_not_pass(self):
        with patch.object(probe.time, "monotonic", side_effect=(0, 0, 0, 5.1)):
            with self.assertRaisesRegex(probe._Failure, "^XWAYLAND_VIEW_X11_UNPUBLISHED$"):
                probe._await(lambda: True, "XWAYLAND_VIEW_X11_UNPUBLISHED")


class ProbeDiagnosticTests(unittest.TestCase):
    def test_only_fixed_exception_categories_are_emitted_without_a_local_trace(self):
        for exception, category in (
            (ModuleNotFoundError, "IMPORT"), (UnboundLocalError, "NAME"),
            (AttributeError, "ATTR"), (TypeError, "TYPE"), (UnicodeError, "VALUE"),
            (KeyError, "KEY"), (IndexError, "INDEX"), (FileNotFoundError, "OS"),
            (AssertionError, "ASSERT"), (RuntimeError, "OTHER"),
        ):
            with self.subTest(category=category):
                self.assertEqual(probe._unexpected_probe_code(exception("synthetic private text")),
                                 f"PROBE_{category}_L0")

    def test_tcl_and_x11_categories_use_only_registered_exception_types(self):
        synthetic_tcl_error = type("SyntheticTclError", (Exception,), {})
        synthetic_x11_error = type("SyntheticX11Error", (Exception,), {})
        with patch.dict(probe.sys.modules, {
            "_tkinter": SimpleNamespace(TclError=synthetic_tcl_error),
            "Xlib.error": SimpleNamespace(ConnectionClosedError=synthetic_x11_error),
        }):
            self.assertEqual(probe._unexpected_probe_code(synthetic_tcl_error()), "PROBE_TCL_L0")
            self.assertEqual(probe._unexpected_probe_code(synthetic_x11_error()), "PROBE_X11_L0")

    def test_main_reports_only_deepest_probe_line_and_exits_unsuccessfully(self):
        class Unavailable:
            def __bool__(self):
                raise TypeError("synthetic path title and PID")

        def unexpected_host_check():
            probe._require(Unavailable(), "UNUSED")

        stderr = StringIO()
        stdout = StringIO()
        with (
            patch.object(probe.sys, "argv", ["verify_linux_xwayland.py"]),
            patch.object(probe, "_check_host", side_effect=unexpected_host_check),
            redirect_stderr(stderr),
            redirect_stdout(stdout),
        ):
            self.assertEqual(probe.main(), 1)
        self.assertEqual(stdout.getvalue(), "")
        line = probe._require.__code__.co_firstlineno + 1
        self.assertEqual(stderr.getvalue(), f"LINUX_XWAYLAND_UI_FAILED code=PROBE_TYPE_L{line}\n")

    def test_line_number_is_bounded(self):
        try:
            probe._require(False, "SYNTHETIC_REJECTION")
        except probe._Failure as rejection:
            frame = rejection.__traceback__.tb_next.tb_frame
        for line, expected in ((0, 0), (9999, 9999), (10000, 0)):
            with self.subTest(line=line):
                synthetic_trace = TracebackType(None, frame, frame.f_lasti, line)
                error = RuntimeError().with_traceback(synthetic_trace)
                self.assertEqual(probe._unexpected_probe_code(error), f"PROBE_OTHER_L{expected}")

    def test_fixed_rejections_keep_their_original_code(self):
        stderr = StringIO()
        with patch.object(probe.sys, "argv", ["verify_linux_xwayland.py", "unexpected"]):
            with redirect_stderr(stderr):
                self.assertEqual(probe.main(), 1)
        self.assertEqual(stderr.getvalue(), "LINUX_XWAYLAND_UI_FAILED code=UNEXPECTED_ARGUMENT\n")


def _raise_synthetic_callback_error():
    raise ValueError("synthetic callback text and path should stay private")


def _call_synthetic_callback_leaf():
    return _fixture_callback_leaf()


class TkCallbackDiagnosticTests(unittest.TestCase):
    def capture(self, recorder, callback):
        try:
            callback()
        except ValueError as error:
            recorder.record(type(error), error, error.__traceback__)
        else:
            self.fail("The synthetic callback did not raise")

    def test_recognizes_each_module_by_live_globals_and_reports_its_line(self):
        for name, category in (
            ("shadowplayer_worker.app.desktop_shell", "SHELL"),
            ("shadowplayer_worker.app.navigation_icons", "ICONS"),
            ("shadowplayer_worker.app.desktop_theme", "THEME"),
            ("verify_shell_common", "COMMON"),
            ("tkinter", "TK"),
        ):
            with self.subTest(category=category):
                module = ModuleType(name)
                callback = FunctionType(_raise_synthetic_callback_error.__code__, vars(module))
                recorder = probe._TkCallbackErrors()
                recorder.phase = probe._TkPhase.MAP
                with patch.dict(probe.sys.modules, {name: module}):
                    self.capture(recorder, callback)
                line = callback.__code__.co_firstlineno + 1
                with self.assertRaisesRegex(probe._Failure, f"^TKCB_MAP_{category}_VALUE_L{line}$"):
                    recorder.check()

    def test_ignores_a_foreign_leaf_with_a_spoofed_module_name(self):
        name = "shadowplayer_worker.app.desktop_shell"
        known = ModuleType(name)
        foreign = ModuleType(name)
        known._fixture_callback_leaf = FunctionType(_raise_synthetic_callback_error.__code__, vars(foreign))
        owned_callback = FunctionType(_call_synthetic_callback_leaf.__code__, vars(known))
        with patch.dict(probe.sys.modules, {name: known}):
            recorder = probe._TkCallbackErrors()
            recorder.phase = probe._TkPhase.TAB
            self.capture(recorder, owned_callback)
            line = owned_callback.__code__.co_firstlineno + 1
            with self.assertRaisesRegex(probe._Failure, f"^TKCB_TAB_SHELL_VALUE_L{line}$"):
                recorder.check()

            unrecognized = probe._TkCallbackErrors()
            unrecognized.phase = "forged phase"
            self.capture(unrecognized, known._fixture_callback_leaf)
            with self.assertRaisesRegex(probe._Failure, "^TKCB_INIT_OTHER_VALUE_L0$"):
                unrecognized.check()

    def test_only_first_callback_produces_one_safe_stderr_record(self):
        recorder = probe._TkCallbackErrors()
        recorder.check()
        recorder.phase = probe._TkPhase.NAV
        self.capture(recorder, _raise_synthetic_callback_error)
        recorder.phase = probe._TkPhase.CLOSE
        recorder.record(TypeError, TypeError("later synthetic callback detail"), None)

        stderr = StringIO()
        stdout = StringIO()
        signals, calls = _synthetic_signals()
        original_signal = probe.signal
        original_alarm_handler, original_term_handler = object(), object()
        signals.signal.side_effect = (original_alarm_handler, original_term_handler, None, None)
        calls.run.side_effect = lambda _socket, _callbacks: recorder.check()
        with (
            patch.object(probe, "sys", SimpleNamespace(argv=["verify_linux_xwayland.py"], stderr=stderr)),
            patch.object(probe, "print", new=partial(print, file=stdout), create=True),
            patch.object(probe, "_check_host", return_value=None),
            patch.object(probe, "_run", new=calls.run),
            patch.object(probe, "signal", new=signals),
        ):
            self.assertEqual(probe.main(), 1)
        self.assertIs(probe.signal, original_signal)
        _, callbacks = calls.run.call_args.args
        self.assertIsInstance(callbacks, probe._TkCallbackErrors)
        self.assertEqual(calls.mock_calls, [
            call.signal(signals.SIGALRM, callbacks.stop),
            call.signal(signals.SIGTERM, callbacks.stop),
            call.alarm(probe._TOTAL_SECONDS),
            call.run(None, callbacks),
            call.alarm(0),
            call.signal(signals.SIGTERM, original_term_handler),
            call.signal(signals.SIGALRM, original_alarm_handler),
        ])
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "LINUX_XWAYLAND_UI_FAILED code=TKCB_NAV_OTHER_VALUE_L0\n")

    def test_known_probe_line_is_bounded(self):
        try:
            probe._require(False, "SYNTHETIC_CALLBACK")
        except probe._Failure as failure:
            frame = failure.__traceback__.tb_next.tb_frame
        for line, expected in ((0, 0), (9999, 9999), (10000, 0)):
            with self.subTest(line=line):
                recorder = probe._TkCallbackErrors()
                recorder.phase = probe._TkPhase.VERIFY
                trace = TracebackType(None, frame, frame.f_lasti, line)
                recorder.record(TypeError, TypeError("synthetic private details"), trace)
                with self.assertRaisesRegex(probe._Failure, f"^TKCB_VERIFY_PROBE_TYPE_L{expected}$"):
                    recorder.check()


class ProbeDeadlineDiagnosticsTests(unittest.TestCase):
    class SyntheticExit(BaseException):
        pass

    def _disposable_process_io(self, *, on_write=None):
        return SimpleNamespace(
            write=Mock(side_effect=on_write),
            _exit=Mock(side_effect=self.SyntheticExit),
        )

    def test_deadline_uses_the_interrupted_frame_without_unwinding_tk(self):
        recorder = probe._TkCallbackErrors()
        recorder.phase = probe._TkPhase.TAB
        module_name = "shadowplayer_worker.app.desktop_shell"
        module = ModuleType(module_name)
        callback = FunctionType(_raise_synthetic_callback_error.__code__, vars(module))
        try:
            callback()
        except ValueError as error:
            frame = error.__traceback__.tb_next.tb_frame
        line = callback.__code__.co_firstlineno + 1
        signals, calls = _synthetic_signals()
        original_signal = probe.signal
        process_io = self._disposable_process_io()
        with (
            patch.object(probe, "sys", SimpleNamespace(modules={module_name: module})),
            patch.object(probe, "os", new=process_io),
            patch.object(probe, "signal", new=signals),
        ):
            with self.assertRaises(self.SyntheticExit):
                recorder.stop(signals.SIGALRM, frame)
        self.assertIs(probe.signal, original_signal)
        self.assertEqual(calls.mock_calls, [])
        process_io.write.assert_called_once_with(
            2, f"LINUX_XWAYLAND_UI_FAILED code=PROBE_TIMEOUT_TAB_SHELL_L{line}\n".encode("ascii"),
        )
        process_io._exit.assert_called_once_with(1)

    def test_deadline_retains_an_earlier_callback_and_suppresses_reentry(self):
        recorder = probe._TkCallbackErrors()
        recorder.phase = probe._TkPhase.NAV
        recorder.record(TypeError, TypeError("synthetic earlier detail"), None)

        signals, calls = _synthetic_signals()
        original_signal = probe.signal

        def reenter(*_args):
            recorder.stop(signals.SIGTERM, None)

        process_io = self._disposable_process_io(on_write=reenter)
        with patch.object(probe, "os", new=process_io), patch.object(probe, "signal", new=signals):
            with self.assertRaises(self.SyntheticExit):
                recorder.stop(signals.SIGALRM, None)
        self.assertIs(probe.signal, original_signal)
        self.assertEqual(calls.mock_calls, [])
        process_io.write.assert_called_once_with(2, b"LINUX_XWAYLAND_UI_FAILED code=TKCB_NAV_OTHER_TYPE_L0\n")
        process_io._exit.assert_called_once_with(1)

    def test_fallback_timeout_and_cancellation_keep_their_fixed_codes(self):
        for signal_name, code in (("SIGALRM", "PROBE_TIMEOUT"), ("SIGTERM", "PROBE_CANCELLED")):
            with self.subTest(code=code):
                recorder = probe._TkCallbackErrors()
                signals, calls = _synthetic_signals()
                original_signal = probe.signal
                process_io = self._disposable_process_io()
                with patch.object(probe, "os", new=process_io), patch.object(probe, "signal", new=signals):
                    with self.assertRaises(self.SyntheticExit):
                        recorder.stop(getattr(signals, signal_name), None)
                self.assertIs(probe.signal, original_signal)
                self.assertEqual(calls.mock_calls, [])
                process_io.write.assert_called_once_with(
                    2, f"LINUX_XWAYLAND_UI_FAILED code={code}\n".encode("ascii"),
                )
                process_io._exit.assert_called_once_with(1)
