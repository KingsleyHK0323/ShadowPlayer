"""Synthetic update UI callbacks. OpenAI-Codex_SourceCode02."""

import io
import json
import string
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import update_ui as ui
from shadowplayer_worker.app.update_service import (
    RELEASES_API, UpdateConnectionError, UpdateError, UpdateService, Verified,
)


class Scheduler:
    def __init__(self):
        self.idle = []
        self.timers = []
        self.widgets = []
        self.next_timer = 0
        self.host = self
        self.focus = self
        self.screen_height = 1080
        self.screen_width = 1920
        self.maximum_width = 1920

    def winfo_toplevel(self):
        return self

    def focus_displayof(self):
        return self.host.focus

    def winfo_exists(self):
        return not getattr(self, "closed", False)

    def winfo_viewable(self):
        return self.winfo_exists()

    def after_idle(self, callback):
        self.next_timer += 1
        self.idle.append((self.next_timer, callback))
        return self.next_timer

    def after(self, delay, callback):
        self.next_timer += 1
        self.timers.append((self.next_timer, delay, callback))
        return self.next_timer

    def after_cancel(self, timer):
        self.idle = [entry for entry in self.idle if entry[0] != timer]
        self.timers = [entry for entry in self.timers if entry[0] != timer]

    def run_idle(self):
        pending, self.idle = self.idle, []
        for _timer, callback in pending:
            callback()

    def tick(self):
        _timer, _delay, callback = self.timers.pop(0)
        callback()


class Window(Scheduler):
    def __init__(self, parent):
        super().__init__()
        self.widgets = parent.widgets
        self.host = parent.host
        self.bindings = {}
        self.closed = False
        self.minimum = (140, 1)
        self.minimum_changes = []

    def title(self, value):
        self.caption = value

    def winfo_screenheight(self):
        return self.host.screen_height

    def winfo_screenwidth(self):
        return self.host.screen_width

    def maxsize(self):
        return self.host.maximum_width, self.host.screen_height

    def minsize(self, *size):
        if size:
            self.minimum = size
            self.minimum_changes.append(size)
        return self.minimum

    def transient(self, parent):
        pass

    def bind(self, event, callback, add=None):
        self.bindings[event] = callback

    def protocol(self, event, callback):
        self.bindings[event] = callback

    def destroy(self):
        self.closed = True
        self.bindings["<Destroy>"](types.SimpleNamespace(widget=self))


class Widget:
    def __init__(self, parent, **options):
        self.parent = self.master = parent
        self.options = options
        self.bindings = {}
        self.grid_options = {}
        self.pack_options = {}
        self.row_layout = {}
        self.column_layout = {}
        self.requested_width = 120
        self.requested_height = 22
        self.exists = True
        self.visible = True
        self.focused = False
        self.widgets = parent.widgets
        self.widgets.append(self)

    def pack(self, **options):
        self.pack_options = options

    def pack_forget(self):
        self.pack_options = {}

    def configure(self, **options):
        self.options.update(options)

    def bind(self, event, callback, add=None):
        self.bindings[event] = callback

    def winfo_reqwidth(self):
        return self.requested_width

    def winfo_reqheight(self):
        return self.requested_height

    def winfo_toplevel(self):
        return self.parent.winfo_toplevel()

    def winfo_exists(self):
        return self.exists and self.winfo_toplevel().winfo_exists()

    def winfo_viewable(self):
        return self.visible and self.winfo_exists()

    def columnconfigure(self, index, **options):
        self.column_layout.setdefault(index, {}).update(options)

    def rowconfigure(self, index, **options):
        self.row_layout.setdefault(index, {}).update(options)

    def grid(self, **options):
        self.grid_options = options

    def focus_set(self):
        self.focused = True
        self.winfo_toplevel().host.focus = self

    def set(self, *_args):
        pass

    def invoke(self):
        if self.options.get("state") == "disabled":
            return
        if "variable" in self.options and "value" in self.options:
            self.options["variable"].set(self.options["value"])
        else:
            self.options["command"]()


class Canvas(Widget):
    def __init__(self, parent, **options):
        super().__init__(parent, **options)
        self.item_options = {}
        self.scrolls = []

    def create_window(self, *_args, **options):
        self.item_options.update(options)
        return 1

    def itemconfigure(self, _item, **options):
        self.item_options.update(options)

    def bbox(self, _selector):
        return (0, 0, self.item_options.get("width", 420), 720)

    def xview(self):
        return (0.0, 1.0)

    def yview(self):
        return (0.0, 0.4)

    def xview_scroll(self, distance, unit):
        self.scrolls.append(("x", distance, unit))

    def yview_scroll(self, distance, unit):
        self.scrolls.append(("y", distance, unit))


class Variable:
    def __init__(self, master=None, value=""):
        self.value = value
        self.traces = []

    def trace_add(self, mode, callback):
        if mode == "write":
            self.traces.append(callback)

    def set(self, value):
        self.value = value
        for callback in self.traces:
            callback()

    def get(self):
        return self.value


class ImmediateThread:
    def __init__(self, target, daemon):
        self.target = target

    def start(self):
        self.target()


class UpdateUITests(unittest.TestCase):
    def setUp(self):
        self.root = Scheduler()
        self.windows = []
        self.ask = Mock(return_value=True)
        self.folder = Mock(return_value="synthetic-folder")
        tk = types.ModuleType("tkinter")

        def make_window(parent):
            window = Window(parent)
            self.windows.append(window)
            return window

        tk.Toplevel = make_window
        tk.StringVar = Variable
        tk.Canvas = Canvas
        tk.TclError = type("TclError", (Exception,), {})
        tk.font = types.SimpleNamespace()
        tk.ttk = types.SimpleNamespace(
            Frame=Widget, Label=Widget, Button=Widget, Radiobutton=Widget, Scrollbar=Widget)
        tk.messagebox = types.SimpleNamespace(askyesno=self.ask)
        tk.filedialog = types.SimpleNamespace(askdirectory=self.folder)
        # Keep the existing modal stubs and their ordered consent assertions.
        self.package_prompt = ui._ask_package_confirmation
        prompt = patch.object(ui, "_ask_package_confirmation", side_effect=self.ask_package)
        self.package_confirmation = prompt.start()
        self.addCleanup(prompt.stop)
        modules = patch.dict(sys.modules, {"tkinter": tk})
        modules.start()
        self.addCleanup(modules.stop)
        threads = patch.object(ui, "Thread", ImmediateThread)
        threads.start()
        self.addCleanup(threads.stop)
        self.offer = types.SimpleNamespace(tag="v1.1.0", version="1.1.0",
                                           name="synthetic.exe", size=10,
                                           sha256="a" * 64, kind="setup")
        self.verified = types.SimpleNamespace(offer=self.offer, path=Path("synthetic.exe"))
        self.service = Mock()
        self.service.check.return_value = self.offer
        self.service.download.return_value = self.verified
        self.service.install.return_value = Mock(wait=Mock(return_value=0))

    def ask_package(self, parent, title, message, *, action_text, no_text):
        return self.ask(title, message, parent=parent, default="no")

    def button(self, key):
        return next(w for w in self.root.widgets if w.options.get("text") == key
                    and "command" in w.options)

    def radio(self, value):
        return next(w for w in self.root.widgets if w.options.get("value") == value
                    and "variable" in w.options)

    def check_manual(self, window):
        window.run_idle()
        self.button("Check selected package").invoke()

    def startup(self, permission, on_permission, current=None, *, platform="windows", can_present=None):
        return ui.check_on_startup(
            self.root, current_version="1.0.1", platform=platform, channel="release",
            permission=permission, on_permission=on_permission, permission_current=current,
            language="en-US", service=self.service, can_present=can_present)

    def test_open_dialog_relocalizes_pending_and_verified_results_without_new_consent(self):
        code = ["en-US"]
        self.verified.path = Path("synthetic {folder}") / self.offer.name
        permitted = [True]
        with patch.object(ui.display_language, "current", side_effect=lambda: code[0]):
            window = ui.open_update_dialog(
                self.root, current_version="1.0.1", platform="windows", channel="release",
                service=self.service, permission_current=lambda: permitted[0])
            self.check_manual(window)
            check = self.button("Check selected package")
            download = self.button("Download")
            installer = self.button("Open installer")
            detail_label = [w for w in self.root.widgets if "textvariable" in w.options][1]
            detail_var = detail_label.options["textvariable"]
            code[0] = "zh-HK"
            window._shadowplayer_refresh_choice_labels(code[0])
            detail_label._shadowplayer_refresh_choice_labels(code[0])
            self.assertEqual(len(window.idle), 1)
            window.run_idle()
            self.assertEqual(window.caption, ui.translate("Software updates", "zh-HK"))
            self.assertEqual(check.options["text"], ui.translate("Check selected package", "zh-HK"))
            self.assertEqual(download.options["state"], "disabled")
            window.tick()

            code[0] = "zh-TW"
            window._shadowplayer_refresh_choice_labels(code[0])
            window.run_idle()
            self.assertEqual(self.radio("setup").options["variable"].get(), "setup")
            self.assertTrue(detail_var.get().startswith("來源"))
            for expected in (self.offer.version, self.offer.name, self.offer.sha256,
                             "https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.1.0"):
                self.assertIn(expected, detail_var.get())
            self.service.check.assert_called_once()
            self.ask.assert_called_once()
            self.service.download.assert_not_called()
            download.invoke()
            self.assertIs(self.service.download.call_args.args[0], self.offer)
            window.tick()

            code[0] = "zh-CN"
            window.tick()
            self.assertEqual(installer.options["text"], ui.translate("Open installer", "zh-CN"))
            self.assertEqual(installer.options["state"], "normal")
            self.assertEqual(detail_var.get(), str(self.verified.path))
            self.assertEqual(self.ask.call_count, 2)
            self.service.download.assert_called_once()
            self.service.install.assert_not_called()

            window._shadowplayer_refresh_choice_labels("zh-CN")
            stale_refresh = window.idle[0][1]
            permitted[0] = False
            window.tick()
            stale_refresh()
            installer.options["command"]()
            self.assertTrue(window.closed)
            self.assertFalse(window.idle)
            self.assertFalse(window.timers)
            self.service.check.assert_called_once()
            self.service.install.assert_not_called()

    def test_explicit_language_remains_fixed_after_app_relocalizes_widgets(self):
        with patch.object(ui.display_language, "current", return_value="zh-HK"):
            window = ui.open_update_dialog(
                self.root, current_version="1.0.1", platform="windows", channel="release",
                language="en-US", kind="setup", service=self.service, _offer=self.offer)
            window.run_idle()
            cancel = self.button("Cancel")
            detail_label = [w for w in self.root.widgets if "textvariable" in w.options][1]
            original = detail_label.options["textvariable"]
            window._shadowplayer_refresh_choice_labels("zh-HK")
            window.title("軟件更新")
            cancel.configure(text="取消")
            detail_label.configure(textvariable=Variable(value="translated mirror"))
            window.run_idle()
            self.assertEqual(window.caption, "Software updates")
            self.assertEqual(cancel.options["text"], "Cancel")
            self.assertIs(detail_label.options["textvariable"], original)
            self.assertIn(self.offer.sha256, original.get())
            self.service.check.assert_not_called()
            self.ask.assert_not_called()

    def test_deferred_startup_uses_current_language_for_prompt_and_offer(self):
        code = ["en-US"]
        ready = [False]
        on_permission = Mock()
        with patch.object(ui.display_language, "current", side_effect=lambda: code[0]):
            cancel = ui.check_on_startup(
                self.root, current_version="1.0.1", platform="windows", channel="release",
                permission=None, on_permission=on_permission, service=self.service,
                can_present=lambda: ready[0])
            self.root.run_idle()
            self.ask.assert_not_called()
            self.service.check.assert_not_called()
            code[0] = "zh-HK"
            ready[0] = True
            self.root.tick()
            self.assertEqual(self.ask.call_args.args[0], ui.translate("Software updates", "zh-HK"))
            self.assertEqual(self.ask.call_args.kwargs["default"], "no")
            on_permission.assert_called_once_with(True)

            ready[0] = False
            self.root.tick()
            self.assertFalse(self.windows)
            code[0] = "zh-TW"
            ready[0] = True
            self.root.tick()
            self.assertEqual(len(self.windows), 1)
            self.assertEqual(self.windows[0].caption, ui.translate("Software updates", "zh-TW"))
            self.assertEqual(self.radio("setup").options["variable"].get(), "")
            self.ask.assert_called_once()
            self.service.check.assert_called_once()
            self.service.download.assert_not_called()
            self.service.install.assert_not_called()
            cancel()
            self.assertTrue(self.windows[0].closed)
            self.assertFalse(self.root.timers)

    def test_language_tables_preserve_format_fields(self):
        formatter = string.Formatter()
        fields = lambda s: [field for _, field, _, _ in formatter.parse(s) if field is not None]
        for key, values in ui.MESSAGES.items():
            self.assertEqual(len(values), 5)
            for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                self.assertEqual(fields(ui.translate(key, code)), fields(key))

    def test_update_network_failure_releases_the_lock(self):
        # OpenAI-Codex_SourceCode02
        cancelled = ui.UpdateCancellation()
        failure = Mock(side_effect=UpdateConnectionError())
        with self.assertRaises(UpdateConnectionError):
            ui._run_update_network(cancelled, failure)
        failure.assert_called_once()
        self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())
        success = Mock(return_value="complete")
        self.assertEqual(ui._run_update_network(cancelled, success), "complete")
        success.assert_called_once()
        cancelled.set()
        with self.assertRaises(RuntimeError):
            ui._run_update_network(cancelled, success)
        success.assert_called_once()
        self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())

    def test_update_busy_message_is_localized(self):
        # OpenAI-Codex_SourceCode02
        expected = (
            "Another update operation is running. Wait for it to finish, then select Check selected package.",
            "Another update operation is running. Wait for it to finish, then select Check selected package.",
            "另一項更新作業正在進行。請等候完成後選擇「檢查所選套件」。",
            "另一項更新作業正在執行。請等待完成後選擇「檢查所選套件」。",
            "另一项更新操作正在进行。请等待完成后选择“检查所选软件包”。",
        )
        languages = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        self.assertEqual(tuple(ui.translate(ui._UPDATE_NETWORK_BUSY, code)
                               for code in languages), expected)


    def test_startup_check_and_manual_download_are_mutually_exclusive(self):
        # OpenAI-Codex_SourceCode02: run queued workers in both overlap orders.
        for first in ("startup", "download"):
            with self.subTest(first=first):
                self.root.widgets.clear()
                self.service.reset_mock(side_effect=True)
                self.ask.reset_mock(side_effect=True)
                self.folder.reset_mock(side_effect=True)
                pending = []
                observed = {}
                thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
                with patch.object(ui, "Thread", thread):
                    window = ui.open_update_dialog(
                        self.root, current_version="1.0.1", platform="windows",
                        channel="release", language="en-US", service=self.service,
                        kind="setup", _offer=self.offer)
                    window.run_idle()
                    cancel = self.startup(True, Mock(), lambda: True)
                    self.root.run_idle()
                    self.assertEqual(len(pending), 1)
                    if first == "startup":
                        def check(*_args, **_kwargs):
                            try:
                                self.button("Download").invoke()
                                observed["download_queued"] = len(pending)
                                if len(pending) != 1:
                                    return None
                                pending.pop()()
                                window.tick()
                                status, _details = [w.options["textvariable"] for w in self.root.widgets
                                                    if "textvariable" in w.options]
                                observed["download_status"] = status.get()
                                observed["download_calls"] = self.service.download.call_count
                                self.button("Check selected package").invoke()
                                observed["check_queued"] = len(pending)
                                if len(pending) != 1:
                                    return None
                                pending.pop()()
                                window.tick()
                                observed["check_status"] = status.get()
                                observed["check_calls"] = self.service.check.call_count
                                observed["prompts"] = self.ask.call_count
                            except Exception as error:
                                observed["callback_error"] = type(error).__name__
                                raise
                            finally:
                                observed["finished"] = True
                            return None

                        self.service.check.side_effect = check
                        pending.pop()()
                        busy = ui.translate(ui._UPDATE_NETWORK_BUSY, "en-US")
                        self.assertEqual(observed, {
                            "download_queued": 1, "download_status": busy, "download_calls": 0,
                            "check_queued": 1, "check_status": busy, "check_calls": 1,
                            "prompts": 2, "finished": True,
                        })
                        window.tick()
                        self.service.check.assert_called_once()
                        self.service.download.assert_not_called()
                        self.assertEqual(self.button("Download").options["state"], "disabled")
                        self.assertEqual(self.button("Check selected package").options["state"], "normal")
                    else:
                        def download(*_args, **_kwargs):
                            try:
                                observed["startup_queued"] = len(pending)
                                if len(pending) == 1:
                                    pending.pop()()
                                observed["startup_checks"] = self.service.check.call_count
                                observed["download_calls"] = self.service.download.call_count
                            except Exception as error:
                                observed["callback_error"] = type(error).__name__
                                raise
                            finally:
                                observed["finished"] = True
                            return self.verified

                        self.service.download.side_effect = download
                        self.button("Download").invoke()
                        self.assertEqual(len(pending), 2)
                        pending.pop()()
                        self.assertEqual(observed, {
                            "startup_queued": 1, "startup_checks": 0,
                            "download_calls": 1, "finished": True,
                        })
                        window.tick()
                        self.service.download.assert_called_once()
                        self.service.check.assert_not_called()
                        self.assertEqual(self.button("Open installer").options["state"], "normal")
                    self.root.tick()
                    self.assertFalse(self.root.timers)
                    self.assertFalse(pending)
                    self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())
                    self.service.install.assert_not_called()
                    cancel()
                    self.button("Cancel").invoke()


    def test_manual_late_results_are_discarded_after_revocation(self):
        # OpenAI-Codex_SourceCode02
        for failure in (False, True):
            with self.subTest(failure=failure):
                self.root.widgets.clear()
                self.service.reset_mock(side_effect=True)
                pending = []
                allowed = [True]
                thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
                if failure:
                    self.service.check.side_effect = UpdateConnectionError()
                with patch.object(ui, "Thread", thread):
                    window = ui.open_update_dialog(
                        self.root, current_version="1.0.1", platform="windows",
                        channel="release", language="en-US", service=self.service,
                        permission_current=lambda: allowed[0])
                    self.check_manual(window)
                    self.assertEqual(len(pending), 1)
                    pending.pop()()
                    status, details = [w.options["textvariable"] for w in self.root.widgets
                                       if "textvariable" in w.options]
                    previous = status.get(), details.get()
                    allowed[0] = False
                    window.tick()
                    self.assertTrue(window.closed)
                    self.assertEqual((status.get(), details.get()), previous)
                    self.assertTrue(self.service.check.call_args.kwargs["cancel"]())
                    self.service.check.assert_called_once()
                    self.service.download.assert_not_called()
                    self.service.install.assert_not_called()
                    self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())

    def test_cancelled_startup_keeps_network_busy_until_worker_exits(self):
        # OpenAI-Codex_SourceCode02: model an in-flight check without threads or I/O.
        for revoke in (False, True):
            with self.subTest(revoke=revoke):
                self.root.widgets.clear()
                self.service.reset_mock(side_effect=True)
                self.ask.reset_mock()
                self.folder.reset_mock()
                pending, observed = [], {}
                allowed = [True]
                thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
                open_dialog = ui.open_update_dialog

                def run_next():
                    if len(pending) != 1:
                        raise RuntimeError("Unexpected synthetic worker count")
                    pending.pop()()

                def check(*_args, **kwargs):
                    # Capture observations here; assert outside the production exception handler.
                    try:
                        if revoke:
                            allowed[0] = False
                            self.root.tick()
                        else:
                            cancel_startup()
                        observed["cancelled"] = kwargs["cancel"].is_set()
                        observed["locked"] = ui._UPDATE_NETWORK_LOCK.locked()
                        window = open_dialog(
                            self.root, current_version="1.0.1", platform="windows",
                            channel="release", language="en-US", service=self.service,
                            kind="setup", _offer=self.offer)
                        window.run_idle()
                        status = next(w.options["textvariable"] for w in self.root.widgets
                                      if "textvariable" in w.options)
                        self.button("Download").invoke()
                        run_next()
                        window.tick()
                        observed["download"] = (status.get(), self.service.download.call_count,
                                                ui._UPDATE_NETWORK_LOCK.locked())
                        self.button("Check selected package").invoke()
                        run_next()
                        window.tick()
                        observed["check"] = (status.get(), self.service.check.call_count,
                                             ui._UPDATE_NETWORK_LOCK.locked())
                    except Exception as error:
                        observed["callback_error"] = type(error).__name__
                    return self.offer

                self.service.check.side_effect = check
                with patch.object(ui, "Thread", thread), patch.object(ui, "open_update_dialog") as show:
                    cancel_startup = self.startup(True, Mock(), lambda: allowed[0])
                    self.root.run_idle()
                    self.assertEqual(len(pending), 1)
                    run_next()
                    busy = ui.translate(ui._UPDATE_NETWORK_BUSY, "en-US")
                    self.assertEqual(observed, {
                        "cancelled": True, "locked": True,
                        "download": (busy, 0, True), "check": (busy, 1, True),
                    })
                    show.assert_not_called()
                    self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())
                    self.assertFalse(self.root.timers)
                    self.assertFalse(pending)
                    self.service.download.assert_not_called()
                    self.service.install.assert_not_called()

                    # A new explicit check is required after the cancelled worker exits.
                    self.service.check.side_effect = None
                    window = self.windows[-1]
                    self.button("Check selected package").invoke()
                    run_next()
                    window.tick()
                    self.assertEqual(self.service.check.call_count, 2)
                    self.assertEqual(self.button("Download").options["state"], "normal")
                    self.service.download.assert_not_called()
                    self.service.install.assert_not_called()
                    show.assert_not_called()
                    self.assertFalse(ui._UPDATE_NETWORK_LOCK.locked())
                    self.assertFalse(pending)
                    self.button("Cancel").invoke()
                    cancel_startup()

    def test_startup_denied_and_cancelled_never_check(self):
        permission = Mock()
        self.startup(False, permission)
        self.root.run_idle()
        permission.assert_not_called()
        self.service.check.assert_not_called()
        self.ask.return_value = False
        self.startup(None, permission)
        self.root.run_idle()
        permission.assert_called_once_with(False)
        self.service.check.assert_not_called()
        cancel = self.startup(True, permission)
        cancel()
        self.root.run_idle()
        self.service.check.assert_not_called()

    def test_startup_consent_quiet_and_revocation(self):
        preference = [None]
        save = Mock(side_effect=lambda value: preference.__setitem__(0, value))
        cancel = self.startup(None, save, lambda: preference[0])
        with patch.object(ui, "open_update_dialog") as show:
            self.root.run_idle()
            save.assert_called_once_with(True)
            self.service.check.assert_called_once()
            self.assertTrue(self.service.check.call_args.kwargs["consent"])
            preference[0] = False
            self.root.tick()
            self.assertTrue(self.service.check.call_args.kwargs["cancel"]())
            show.assert_not_called()
            cancel()

    def test_startup_result_only_opens_confirmation_and_no_update_is_quiet(self):
        with patch.object(ui, "open_update_dialog") as show:
            cancel = self.startup(True, Mock(), lambda: True)
            self.root.run_idle()
            self.root.tick()
            show.assert_called_once()
            self.assertIs(show.call_args.kwargs["_offer"], self.offer)
            self.service.download.assert_not_called()
            self.service.install.assert_not_called()
            cancel()
            show.return_value.destroy.assert_called_once()
        self.service.check.return_value = None
        with patch.object(ui, "open_update_dialog") as show:
            self.startup(True, Mock(), lambda: True)
            self.root.run_idle()
            self.root.tick()
            show.assert_not_called()

    def test_startup_check_failure_is_quiet(self):
        with patch.object(ui, "open_update_dialog") as show:
            for error in (ValueError("synthetic failure"), UpdateConnectionError()):
                with self.subTest(error=type(error).__name__):
                    self.service.check.reset_mock()
                    self.service.check.side_effect = error
                    self.startup(True, Mock(), lambda: True)
                    self.root.run_idle()
                    self.root.tick()
                    self.service.check.assert_called_once()
                    show.assert_not_called()
                    self.ask.assert_not_called()

    def test_manual_dialog_separate_confirmations_and_cancel(self):
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[0]
        self.check_manual(window)
        self.service.check.assert_called_once()
        self.assertEqual(self.service.check.call_args.kwargs["kind"], "setup")
        window.tick()
        self.ask.return_value = False
        self.button("Download").invoke()
        self.service.download.assert_not_called()
        self.ask.return_value = True
        self.button("Download").invoke()
        self.service.download.assert_called_once()
        window.tick()
        self.ask.return_value = False
        self.button("Open installer").invoke()
        self.service.install.assert_not_called()
        self.ask.return_value = True
        self.button("Open installer").invoke()
        self.service.install.assert_called_once()
        self.button("Cancel").invoke()
        self.assertTrue(window.closed)
        self.assertTrue(self.service.check.call_args.kwargs["cancel"]())

    def test_prechecked_dialog_revocation_blocks_download(self):
        allowed = [True]
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service,
                              permission_current=lambda: allowed[0], kind="setup", _offer=self.offer)
        window = self.windows[0]
        window.run_idle()
        self.service.check.assert_not_called()
        allowed[0] = False
        self.button("Download").invoke()
        self.assertTrue(window.closed)
        self.service.download.assert_not_called()

    def test_revocation_before_queued_startup_work_never_checks(self):
        pending = []
        thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
        with patch.object(ui, "Thread", thread), patch.object(ui, "open_update_dialog") as show:
            cancel = self.startup(True, Mock(), lambda: True)
            self.root.run_idle()
            self.assertEqual(len(pending), 1)
            cancel()
            pending.pop()()
            self.assertFalse(self.root.timers)
            self.service.check.assert_not_called()
            show.assert_not_called()

    def test_revocation_during_startup_check_discards_late_offer(self):
        pending = []
        allowed = [True]
        in_worker = [False]
        thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))

        def permission_current():
            self.assertFalse(in_worker[0], "Permission must be read on the UI thread")
            return allowed[0]

        def check(*args, **kwargs):
            allowed[0] = False
            kwargs["cancel"].set()
            return self.offer

        self.service.check.side_effect = check
        with patch.object(ui, "Thread", thread), patch.object(ui, "open_update_dialog") as show:
            self.startup(True, Mock(), permission_current)
            self.root.run_idle()
            in_worker[0] = True
            pending.pop()()
            in_worker[0] = False
            self.root.tick()
            self.service.check.assert_called_once()
            show.assert_not_called()

    def test_revocation_during_confirmation_never_downloads(self):
        allowed = [True]
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service,
                              permission_current=lambda: allowed[0], kind="setup", _offer=self.offer)
        window = self.windows[0]
        window.run_idle()

        def confirm(*args, **kwargs):
            allowed[0] = False
            return True

        self.ask.side_effect = confirm
        self.button("Download").invoke()
        self.assertTrue(window.closed)
        self.folder.assert_not_called()
        self.service.download.assert_not_called()

    def test_close_discards_queued_download_and_late_results(self):
        pending = []
        thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
        with patch.object(ui, "Thread", thread):
            ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                  channel="release", language="en-US", service=self.service,
                                  kind="setup", _offer=self.offer)
            window = self.windows[0]
            window.run_idle()
            self.button("Download").invoke()
            self.assertEqual(len(pending), 1)
            queued_poll = window.timers[0][2]
            self.button("Cancel").invoke()
            pending.pop()()
            queued_poll()
            self.assertTrue(window.closed)
            self.assertFalse(window.timers)
            self.service.download.assert_not_called()
            self.service.install.assert_not_called()

    # OpenAI-Codex_SourceCode02: exercise the real re-verification through the dialog.
    def test_changed_download_is_not_opened_or_presented_as_verified(self):
        from tests.python.app.test_update_service import Transport, fixture

        for platform, kind in (("windows", "setup"), ("linux", "deb")):
            with self.subTest(platform=platform), TemporaryDirectory() as temporary:
                self.root.widgets.clear()
                self.ask.reset_mock()
                folder = Path(temporary).resolve(strict=True)
                self.folder.return_value = str(folder)
                release, files = fixture(platform=platform)
                asset = release["assets"][0]
                transport = Transport([release], files)
                launcher = Mock()
                service = UpdateService(transport, launcher=launcher)
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform=platform, channel="release",
                    language="en-US", service=service,
                )
                self.check_manual(window)
                window.tick()
                download = self.button("Download")
                installer = self.button("Open installer")
                download.invoke()
                window.tick()
                status, details = [widget.options["textvariable"] for widget in self.root.widgets
                                   if "textvariable" in widget.options]
                path = folder / asset["name"]
                self.assertEqual(details.get(), str(path))
                original = files[asset["browser_download_url"]]
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(installer.options["state"], "normal")

                changed = b"x" * len(original)
                path.write_bytes(changed)
                installer.invoke()
                window.tick()
                self.assertEqual(status.get(),
                                 "Opening the installer could not be confirmed. Check the selected package again.")
                self.assertEqual(details.get(), "")
                self.assertEqual(path.read_bytes(), changed)
                launcher.assert_not_called()
                self.assertEqual(len(transport.calls), 3)
                self.assertEqual(self.ask.call_count, 3)
                self.assertEqual(download.options["state"], "disabled")
                self.assertEqual(installer.options["state"], "disabled")
                installer.options["command"]()
                download.options["command"]()
                window.tick()
                self.assertEqual(len(transport.calls), 3)
                self.assertEqual(self.ask.call_count, 3)
                launcher.assert_not_called()

                self.button("Check selected package").invoke()
                window.tick()
                self.assertEqual(self.ask.call_count, 4)
                self.assertEqual(len(transport.calls), 5)
                self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
                self.assertEqual(path.read_bytes(), changed)
                launcher.assert_not_called()
                self.button("Cancel").invoke()

    def test_installer_failures_distinguish_handoff_from_monitoring_and_exit(self):
        before_handoff = "Opening the installer could not be confirmed. Check the selected package again."
        for error, process, handed_off, expected in (
            (UpdateError("synthetic detail"), None, False, before_handoff),
            (None, None, False, before_handoff),
            (None, object(), False, before_handoff),
            (None, Mock(wait=Mock(side_effect=OSError("synthetic detail"))), True,
             "Opening was requested, but the installer result could not be confirmed. Check the selected package again."),
            (None, Mock(wait=Mock(return_value=7)), True,
             "The installer or file handler exited with an error. Check the selected package again."),
        ):
            with self.subTest(handed_off=handed_off, expected=expected):
                self.root.widgets.clear()
                self.service.reset_mock()
                self.service.install.side_effect = error
                self.service.install.return_value = process
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service,
                )
                self.check_manual(window)
                window.tick()
                self.button("Download").invoke()
                window.tick()
                installer = self.button("Open installer")
                installer.invoke()
                window.tick()
                status, details = [widget.options["textvariable"] for widget in self.root.widgets
                                   if "textvariable" in widget.options]
                if handed_off:
                    self.assertEqual(
                        status.get(), "Opening was requested. Follow the system prompts. Installation is not confirmed.",
                    )
                    window.tick()
                    process.wait.assert_called_once_with(timeout=0.25)
                self.assertEqual(status.get(), expected)
                self.assertEqual(details.get(), "")
                self.assertEqual(self.button("Check selected package").options["state"], "normal")
                self.assertEqual(self.button("Download").options["state"], "disabled")
                self.assertEqual(installer.options["state"], "disabled")
                installer.options["command"]()
                window.tick()
                self.service.check.assert_called_once()
                self.service.download.assert_called_once()
                self.service.install.assert_called_once()
                self.button("Cancel").invoke()

    def test_launcher_wait_is_cancellable_and_does_not_claim_installation(self):
        process = Mock()
        process.wait.side_effect = [ui.TimeoutExpired("synthetic", 0.25), 3]
        self.assertEqual(ui._wait_for_exit(process, lambda: False), 3)
        self.assertIsNone(ui._wait_for_exit(process, lambda: True))
        self.assertEqual(process.wait.call_count, 2)


    def test_manual_package_selection_is_platform_bound_and_single_use(self):
        for platform, default, alternate in (("windows", "setup", "msi"),
                                             ("linux", "deb", "tar")):
            with self.subTest(platform=platform):
                self.root.widgets.clear()
                self.service.check.reset_mock()
                ui.open_update_dialog(self.root, current_version="1.0.1", platform=platform,
                                      channel="release", language="en-US", service=self.service)
                window = self.windows[-1]
                window.run_idle()
                self.service.check.assert_not_called()
                self.assertEqual(self.radio(default).options["variable"].get(), default)
                self.radio(alternate).invoke()
                self.button("Check selected package").invoke()
                self.service.check.assert_called_once()
                self.assertEqual(self.service.check.call_args.kwargs["kind"], alternate)
                self.assertIs(self.service.check.call_args.kwargs["consent"], True)
                self.assertEqual(self.radio(default).options["state"], "disabled")
                self.button("Check selected package").invoke()
                self.service.check.assert_called_once()
                self.service.download.assert_not_called()
                self.service.install.assert_not_called()
                self.button("Cancel").invoke()

    def test_manual_package_refusal_and_invalid_choice_do_not_check(self):
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="linux",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[-1]
        selected = self.radio("deb").options["variable"]
        selected.set("setup")
        self.button("Check selected package").invoke()
        self.ask.assert_not_called()
        self.service.check.assert_not_called()
        selected.set("tar")
        self.ask.return_value = False
        self.button("Check selected package").invoke()
        self.assertTrue(window.closed)
        self.service.check.assert_not_called()
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()

    def test_startup_requires_package_choice_and_rechecks_after_switch(self):
        for platform, default, alternate in (("windows", "setup", "msi"),
                                             ("linux", "deb", "tar")):
            with self.subTest(platform=platform):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.service.reset_mock()
                original = types.SimpleNamespace(**dict(vars(self.offer), kind=default))
                replacement = types.SimpleNamespace(**dict(
                    vars(self.offer), kind=alternate, name=f"synthetic.{alternate}", sha256="b" * 64))
                self.service.check.side_effect = [original, replacement]
                cancel = self.startup(True, Mock(), lambda: True, platform=platform)
                self.root.run_idle()
                self.root.tick()
                window = self.windows[-1]
                window.run_idle()
                self.assertIsNone(self.service.check.call_args.kwargs["kind"])
                self.assertEqual(self.radio(default).options["variable"].get(), "")
                self.assertEqual(self.button("Download").options["state"], "disabled")
                self.radio(default).invoke()
                self.assertEqual(self.button("Download").options["state"], "normal")
                self.service.check.assert_called_once()
                self.ask.assert_not_called()

                self.radio(alternate).invoke()
                self.assertEqual(self.button("Download").options["state"], "disabled")
                self.button("Download").invoke()
                self.service.download.assert_not_called()
                self.button("Check selected package").invoke()
                self.assertEqual(self.ask.call_args.kwargs["default"], "no")
                self.assertEqual(self.service.check.call_args.kwargs["kind"], alternate)
                self.assertEqual(self.service.check.call_count, 2)
                window.tick()
                self.assertEqual(self.button("Download").options["state"], "normal")
                self.assertTrue(any(w.options.get("textvariable") and
                                    replacement.sha256 in w.options["textvariable"].get()
                                    for w in self.root.widgets))
                self.service.download.return_value = types.SimpleNamespace(
                    offer=replacement, path=Path(replacement.name))
                self.button("Download").invoke()
                self.assertIs(self.service.download.call_args.args[0], replacement)
                self.service.install.assert_not_called()
                cancel()

    def test_switch_during_download_confirmation_invalidates_agreement(self):
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[-1]
        self.check_manual(window)
        window.tick()

        def change_selection(*_args, **_kwargs):
            self.radio("msi").options["variable"].set("msi")
            return True

        self.ask.side_effect = change_selection
        self.button("Download").invoke()
        self.folder.assert_not_called()
        self.service.download.assert_not_called()
        self.assertEqual(self.button("Download").options["state"], "disabled")
        self.assertEqual(self.button("Check selected package").options["state"], "normal")

    def test_late_or_missing_package_offer_cannot_enable_download(self):
        pending = []
        thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))
        self.service.check.side_effect = [self.offer, None]
        with patch.object(ui, "Thread", thread):
            ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                  channel="release", language="en-US", service=self.service)
            window = self.windows[-1]
            self.check_manual(window)
            self.radio("msi").options["variable"].set("msi")
            pending.pop()()
            window.tick()
            self.assertEqual(self.button("Download").options["state"], "disabled")
            self.button("Check selected package").invoke()
            pending.pop()()
            window.tick()
            self.assertEqual(self.button("Download").options["state"], "disabled")
            self.button("Open installer").invoke()
            self.service.download.assert_not_called()
            self.service.install.assert_not_called()

    def test_narrow_actions_wrap_with_cancel_available_and_focused(self):
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="linux",
                              channel="release", language="zh-HK", service=self.service)
        window = self.windows[-1]
        window.run_idle()
        check = self.button(ui.translate("Check selected package", "zh-HK"))
        download = self.button(ui.translate("Download", "zh-HK"))
        installer = self.button(ui.translate("Open installer", "zh-HK"))
        cancel = self.button(ui.translate("Cancel", "zh-HK"))
        viewport = check.parent.parent.parent
        # OpenAI-Codex_SourceCode02: The scrolling viewport expands in both axes.
        self.assertEqual(viewport.parent.row_layout[0]["weight"], 1)
        self.assertEqual(viewport.parent.column_layout[0]["weight"], 1)
        configure = viewport.bindings["<Configure>"]
        configure(types.SimpleNamespace(width=500))
        self.assertEqual([item.grid_options["row"] for item in (check, download, installer)], [0, 0, 0])
        for item in (check, download, installer):
            item.requested_width = 290
        configure(types.SimpleNamespace(width=720))
        self.assertEqual([item.grid_options["row"] for item in (check, download, installer)], [0, 0, 1])
        configure(types.SimpleNamespace(width=210))
        self.assertEqual([item.grid_options["row"] for item in (check, download, installer)], [0, 1, 2])
        configure(types.SimpleNamespace(width=36))
        self.assertGreater(viewport.item_options["width"], window.minsize()[0])
        self.assertEqual(window.minsize()[0], cancel.winfo_reqwidth() + 24)
        self.assertEqual(cancel.pack_options["fill"], "x")
        self.assertEqual(cancel.parent.pack_options["side"], "bottom")
        self.assertIsNot(cancel.parent.parent, viewport)
        self.assertTrue(cancel.focused)
        self.assertEqual(cancel.options.get("default"), "active")
        window.bindings["<Escape>"](None)
        self.assertTrue(window.closed)
        self.ask.assert_not_called()
        self.service.check.assert_not_called()

    def test_minimum_height_keeps_scroll_space_and_cancel_visible_within_the_screen(self):
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="linux", channel="release",
            language="en-US", service=self.service,
        )
        cancel = self.button("Cancel")
        footer = cancel.parent
        horizontal = next(widget for widget in self.root.widgets
                          if widget.options.get("orient") == "horizontal")
        cancel.requested_width = 100  # Keep the existing width floor while testing height.
        cancel.requested_height, footer.requested_height = 28, 28
        horizontal.requested_height = 16
        window.run_idle()
        self.assertEqual(window.minsize(), (140, 162))
        self.assertTrue(cancel.focused)

        # Larger Tk font and scrollbar requests, as seen with increased scaling.
        cancel.requested_height, footer.requested_height = 56, 56
        horizontal.requested_height = 28
        footer.bindings["<Configure>"](None)
        self.assertEqual(window.minsize(), (140, 286))
        horizontal.bindings["<Configure>"](None)
        self.assertEqual(window.minimum_changes, [(140, 162), (140, 286)])

        self.root.screen_height = 240
        footer.bindings["<Configure>"](None)
        self.assertEqual(window.minsize(), (140, 210))
        self.assertGreater(window.minsize()[1] - 24 - 8 - 56 - 28 - 2, 56)
        self.assertEqual(footer.pack_options["side"], "bottom")

        cancel.invoke()
        horizontal.bindings["<Configure>"](None)
        self.assertTrue(window.closed)
        self.assertFalse(window.idle or window.timers)
        self.assertEqual(window.minimum_changes, [(140, 162), (140, 286), (140, 210)])
        self.ask.assert_not_called()
        self.service.check.assert_not_called()

    def test_short_dialog_keeps_one_localized_progress_row_and_cancel_outside_the_viewport(self):
        # OpenAI-Codex_SourceCode02
        self.root.screen_height = 240
        pending = []
        code = ["en-US"]

        def defer(target, daemon):
            return types.SimpleNamespace(start=lambda: pending.append(target))

        with (patch.object(ui, "Thread", side_effect=defer),
              patch.object(ui.display_language, "current", side_effect=lambda: code[0])):
            window = ui.open_update_dialog(
                self.root, current_version="1.0.1", platform="windows", channel="release", service=self.service,
            )
            cancel = self.button("Cancel")
            footer = cancel.parent
            progress = next(widget for widget in self.root.widgets
                            if widget.parent is footer and widget.options.get("takefocus") is False)
            horizontal = next(widget for widget in self.root.widgets
                              if widget.options.get("orient") == "horizontal")
            status, _details = [widget.options["textvariable"] for widget in self.root.widgets
                                if "textvariable" in widget.options]
            cancel.requested_height, footer.requested_height = 28, 28
            progress.requested_height, horizontal.requested_height = 44, 16
            window.run_idle()
            footer.bindings["<Configure>"](types.SimpleNamespace(width=152))
            self.assertEqual(progress.options["wraplength"], 152)
            self.assertFalse(progress.pack_options)
            self.assertEqual(window.minsize()[1], 162)

            check = self.button("Check selected package")
            download = self.button("Download")
            check.invoke()
            check.options["command"]()
            self.assertEqual(len(pending), 1)
            self.assertEqual(check.options["state"], "disabled")
            self.assertEqual(download.options["state"], "disabled")
            self.assertEqual(progress.options["text"], "Checking for updates…")
            self.assertEqual(status.get(), "")
            self.assertEqual(window.minsize()[1], 210)
            self.assertEqual(progress.pack_options["fill"], "x")
            self.assertEqual(cancel.pack_options["side"], "bottom")
            self.assertEqual(footer.pack_options["side"], "bottom")
            self.assertTrue(cancel.focused)

            code[0] = "zh-HK"
            window._shadowplayer_refresh_choice_labels(code[0])
            window.run_idle()
            self.assertEqual(progress.options["text"], ui.translate("Checking for updates…", code[0]))
            self.assertEqual(status.get(), "")
            self.service.check.assert_not_called()
            pending.pop()()
            window.tick()
            self.assertFalse(progress.pack_options)
            self.assertEqual(progress.options["text"], "")
            self.assertEqual(window.minsize()[1], 162)
            self.assertEqual(download.options["state"], "normal")

            self.ask.return_value = False
            download.invoke()
            self.assertFalse(progress.pack_options)
            self.assertFalse(pending)
            self.folder.assert_not_called()
            self.service.download.assert_not_called()

            self.ask.return_value = True
            download.invoke()
            code[0] = "zh-TW"
            window._shadowplayer_refresh_choice_labels(code[0])
            window.run_idle()
            self.assertEqual(progress.options["text"], ui.translate("Downloading and verifying…", code[0]))
            self.assertEqual(status.get(), "")
            self.assertEqual(window.minsize()[1], 210)
            self.assertEqual(cancel.pack_options["fill"], "x")
            self.assertTrue(cancel.focused)
            self.assertEqual(len(pending), 1)

            cancel.invoke()
            pending.pop()()
            self.assertTrue(window.closed)
            self.assertFalse(window.idle or window.timers)
            self.service.check.assert_called_once()
            self.service.download.assert_not_called()
            self.service.install.assert_not_called()

    def test_minimum_width_tracks_cancel_font_and_stays_within_window_limits(self):
        # OpenAI-Codex_SourceCode01
        self.root.screen_width = 380
        self.root.maximum_width = 304
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="linux", channel="release",
            language="en-US", service=self.service,
        )
        cancel = self.button("Cancel")
        cancel.requested_width = 160
        window.run_idle()
        self.assertEqual(window.minsize()[0], 184)
        self.assertTrue(cancel.focused)

        cancel.requested_width = 245
        cancel.bindings["<<ThemeChanged>>"](None)
        self.assertEqual(window.minsize()[0], 184)
        window.run_idle()
        self.assertEqual(window.minsize()[0], 269)

        update_footer = cancel.parent.bindings["<Configure>"]
        cancel.requested_width = 400
        update_footer(None)
        self.assertEqual(window.minsize()[0], 304)
        self.root.maximum_width = 500
        self.root.screen_width = 300
        update_footer(None)
        self.assertEqual(window.minsize()[0], 268)

        cancel.requested_width = 90
        update_footer(None)
        self.assertEqual(window.minsize()[0], 140)
        unchanged = list(window.minimum_changes)
        update_footer(None)
        self.assertEqual(window.minimum_changes, unchanged)

        cancel.invoke()
        self.assertTrue(window.closed)
        self.assertFalse(window.idle or window.timers)
        self.ask.assert_not_called()
        self.service.check.assert_not_called()

    def test_dialog_dismissal_cancels_poll_and_returns_owned_focus(self):
        for dismissal in ("button", "escape", "window_manager", "destroy", "revoked"):
            with self.subTest(dismissal=dismissal):
                self.root.widgets.clear()
                permitted = [True]
                opener = Widget(self.root)
                opener.focus_set()
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service, permission_current=lambda: permitted[0],
                )
                self.assertEqual(len(window.idle), 1)
                self.assertEqual(len(window.timers), 1)
                window.run_idle()
                self.assertIs(self.root.focus_displayof(), self.button("Cancel"))
                if dismissal == "button":
                    self.button("Cancel").invoke()
                elif dismissal == "escape":
                    window.bindings["<Escape>"](None)
                elif dismissal == "window_manager":
                    window.bindings["WM_DELETE_WINDOW"]()
                elif dismissal == "destroy":
                    window.destroy()
                else:
                    permitted[0] = False
                    window.tick()
                self.assertTrue(window.closed)
                self.assertFalse(window.idle)
                self.assertFalse(window.timers)
                self.assertIs(self.root.focus_displayof(), opener)
                self.service.check.assert_not_called()

    def test_early_external_destroy_cancels_idle_and_does_not_move_focus(self):
        opener = Widget(self.root)
        opener.focus_set()
        window = ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                      channel="release", language="en-US", service=self.service)
        idle = window.idle[0][1]
        other_control = Widget(self.root)
        other_control.focus_set()
        window.destroy()
        idle()
        self.assertFalse(window.idle)
        self.assertFalse(window.timers)
        self.assertIs(self.root.focus_displayof(), other_control)
        self.assertFalse(self.button("Cancel").focused)

    def test_dismissal_preserves_unrelated_focus_and_skips_hidden_or_destroyed_opener(self):
        for outcome in ("other", "hidden", "destroyed"):
            with self.subTest(outcome=outcome):
                self.root.widgets.clear()
                opener = Widget(self.root)
                opener.focus_set()
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service,
                )
                window.run_idle()
                opener.focused = False
                if outcome == "other":
                    other = Window(self.root)
                    new_focus = Widget(other)
                    new_focus.focus_set()
                elif outcome == "hidden":
                    opener.visible = False
                else:
                    opener.exists = False
                self.button("Cancel").invoke()
                self.assertFalse(opener.focused)
                if outcome == "other":
                    self.assertIs(self.root.focus_displayof(), new_focus)

    def test_wrapped_verification_details_remain_complete_with_keyboard_scrolling(self):
        window = ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                      channel="release", language="en-US", service=self.service)
        self.check_manual(window)
        window.tick()
        status, details = [item for item in self.root.widgets if "textvariable" in item.options]
        viewport = self.button("Check selected package").parent.parent.parent
        viewport.bindings["<Configure>"](types.SimpleNamespace(width=210))
        self.assertLess(status.options["wraplength"], 210)
        self.assertLess(details.options["wraplength"], 210)
        self.assertIn(self.offer.version, details.options["textvariable"].get())
        self.assertIn(self.offer.sha256, details.options["textvariable"].get())
        viewport.focus_set()
        self.assertEqual(window.bindings["<Next>"](None), "break")
        self.assertEqual(viewport.bindings["<Right>"](None), "break")
        self.assertEqual(viewport.scrolls, [("y", 1, "pages"), ("x", 1, "units")])
        self.assertEqual(window.bindings["<Escape>"](None), "break")
        self.assertFalse(window.timers)

    def _release_list_service(self, releases):
        def open_response(url):
            self.assertEqual(url, RELEASES_API)
            return io.BytesIO(json.dumps(releases).encode("utf-8"))

        transport = types.SimpleNamespace(open=Mock(side_effect=open_response))
        return UpdateService(transport, launcher=Mock())

    @staticmethod
    def _release_missing_assets():
        return {"tag_name": "v1.1.0", "name": "ShadowPlayer 1.1.0",
                "draft": False, "prerelease": False, "assets": []}

    def test_manual_check_distinguishes_missing_assets_on_both_platforms_in_all_languages(self):
        english = "A newer release exists. Verifiable packages are not yet available for this platform."
        expected_status = {
            "en-US": english, "en-GB": english,
            "zh-HK": "有較新的發行版本。此平台暫未有可核實的套件。",
            "zh-TW": "有較新的發行版本。此平台目前尚無可驗證的套件。",
            "zh-CN": "有较新的发行版本。此平台暂未提供可验证的软件包。",
        }
        for platform, alternative in (("windows", "msi"), ("linux", "tar")):
            for code, expected in expected_status.items():
                with self.subTest(platform=platform, language=code):
                    releases = [self._release_missing_assets()]
                    service = self._release_list_service(releases)
                    self.root.widgets.clear()
                    window = ui.open_update_dialog(
                        self.root, current_version="1.0.1", platform=platform, channel="release",
                        language=code, service=service)
                    window.run_idle()
                    check = self.button(ui.translate("Check selected package", code))
                    status, details = [w.options["textvariable"] for w in self.root.widgets
                                       if "textvariable" in w.options]
                    check.invoke()
                    window.tick()
                    self.assertEqual(status.get(), expected)
                    self.assertEqual(details.get(), "")
                    self.assertEqual(self.button(ui.translate("Download", code)).options["state"], "disabled")
                    self.assertEqual(self.button(ui.translate("Open installer", code)).options["state"], "disabled")
                    self.assertIsNone(service._offer)

                    releases.clear()
                    self.radio(alternative).invoke()
                    check.invoke()
                    window.tick()
                    self.assertEqual(status.get(), ui.translate("No newer verified release is available.", code))
                    self.assertEqual(details.get(), "")
                    self.assertEqual(self.button(ui.translate("Download", code)).options["state"], "disabled")
                    self.assertEqual(service.transport.open.call_count, 2)
                    service.launcher.assert_not_called()
                    self.button(ui.translate("Cancel", code)).invoke()
        self.folder.assert_not_called()

    def test_cancel_or_navigation_drops_a_queued_missing_package_result(self):
        for dismiss in ("cancel", "destroy"):
            with self.subTest(dismiss=dismiss):
                releases = [self._release_missing_assets()]
                service = self._release_list_service(releases)
                self.root.widgets.clear()
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=service)
                self.check_manual(window)  # The worker completes before the UI polls its queue.
                service.transport.open.assert_called_once_with(RELEASES_API)
                if dismiss == "cancel":
                    self.button("Cancel").invoke()
                else:
                    window.destroy()
                self.assertFalse(window.timers)

                releases.clear()
                self.root.widgets.clear()
                reopened = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=service)
                self.check_manual(reopened)
                reopened.tick()
                status, _details = [w.options["textvariable"] for w in self.root.widgets
                                    if "textvariable" in w.options]
                self.assertEqual(status.get(), "No newer verified release is available.")
                self.assertEqual(self.button("Download").options["state"], "disabled")
                self.assertEqual(service.transport.open.call_count, 2)
                self.button("Cancel").invoke()

    def test_a_late_missing_package_result_does_not_override_a_new_selection(self):
        releases = [self._release_missing_assets()]
        service = self._release_list_service(releases)
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=service)
        self.check_manual(window)
        self.radio("msi").options["variable"].set("msi")
        window.tick()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertIn("Install the MSI manually", status.get())
        self.assertNotIn("A newer release exists.", status.get())
        self.assertEqual(details.get(), "")
        releases.clear()
        self.button("Check selected package").invoke()
        window.tick()
        self.assertEqual(status.get(), "No newer verified release is available.")
        self.assertEqual(service.transport.open.call_count, 2)
        self.button("Cancel").invoke()

    def test_startup_with_missing_platform_assets_is_quiet(self):
        self.service = self._release_list_service([self._release_missing_assets()])
        with patch.object(ui, "open_update_dialog") as show:
            self.startup(True, Mock(), lambda: True, platform="linux")
            self.root.run_idle()
            self.root.tick()
            show.assert_not_called()
        self.assertFalse(self.root.timers)
        self.service.transport.open.assert_called_once_with(RELEASES_API)
        self.service.launcher.assert_not_called()
        self.ask.assert_not_called()
        self.folder.assert_not_called()

    def test_missing_package_status_does_not_follow_an_error_or_retry(self):
        releases = [self._release_missing_assets()]
        service = self._release_list_service(releases)
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=service)
        self.check_manual(window)
        window.tick()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertIn("A newer release exists.", status.get())
        self.radio("msi").invoke()
        releases[:] = [None]
        check = self.button("Check selected package")
        check.invoke()
        window.tick()
        self.assertIn("Update check failed.", status.get())
        self.assertNotIn("A newer release exists.", status.get())
        self.assertEqual(details.get(), "")
        self.assertEqual(self.button("Download").options["state"], "disabled")

        releases.clear()
        check.invoke()
        window.tick()
        self.assertEqual(status.get(), "No newer verified release is available.")
        self.assertEqual(service.transport.open.call_count, 3)
        self.button("Cancel").invoke()

    def test_manual_legacy_check_returning_none_remains_supported(self):
        self.service.check.return_value = None
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=self.service)
        self.check_manual(window)
        window.tick()
        status, _details = [w.options["textvariable"] for w in self.root.widgets
                            if "textvariable" in w.options]
        self.assertEqual(status.get(), "No newer verified release is available.")
        self.service.check.assert_called_once()
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()

    def test_manual_check_respects_an_injected_legacy_subclass_override(self):
        class LegacyService(UpdateService):
            check = Mock(return_value=None)

        transport = types.SimpleNamespace(open=Mock())
        service = LegacyService(transport, launcher=Mock())
        with patch.object(ui, "UpdateService", return_value=service):
            window = ui.open_update_dialog(
                self.root, current_version="1.0.1", platform="windows", channel="release", language="en-US")
            self.check_manual(window)
            window.tick()
        status, _details = [w.options["textvariable"] for w in self.root.widgets
                            if "textvariable" in w.options]
        self.assertEqual(status.get(), "No newer verified release is available.")
        service.check.assert_called_once()
        transport.open.assert_not_called()

    def test_manual_connection_errors_are_distinct_from_verification_failures_in_all_languages(self):
        operations = (
            ("check", "Check selected package", ui._CHECK_CONNECTION_FAILED,
             "Update check failed. Select Check selected package to try again."),
            ("download", "Download", ui._DOWNLOAD_CONNECTION_FAILED,
             "Download failed. Check the selected package again before choosing a download folder."),
        )
        marker = "synthetic endpoint and path"
        for operation, action, connection_key, ordinary_key in operations:
            for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                self.assertNotEqual(ui.translate(connection_key, code), ui.translate(ordinary_key, code))
                if code.startswith("zh-"):
                    self.assertNotEqual(ui.translate(connection_key, code), connection_key)
                for error, expected in (
                    (UpdateConnectionError(), connection_key),
                    (UpdateError(marker), ordinary_key),
                    (TimeoutError(marker), ordinary_key),
                ):
                    with self.subTest(operation=operation, code=code, error=type(error).__name__):
                        self.root.widgets.clear()
                        self.service.reset_mock(side_effect=True)
                        self.ask.reset_mock()
                        self.folder.reset_mock()
                        worker = getattr(self.service, operation)
                        worker.side_effect = error
                        options = {"kind": "setup", "_offer": self.offer} if operation == "download" else {}
                        window = ui.open_update_dialog(
                            self.root, current_version="1.0.1", platform="windows", channel="release",
                            language=code, service=self.service, **options,
                        )
                        window.run_idle()
                        self.button(ui.translate(action, code)).invoke()
                        window.tick()
                        status, details = [widget.options["textvariable"] for widget in self.root.widgets
                                           if "textvariable" in widget.options]
                        self.assertEqual(status.get(), ui.translate(expected, code))
                        self.assertEqual(details.get(), "")
                        self.assertNotIn(marker, status.get())
                        self.assertEqual(self.button(ui.translate("Check selected package", code)).options["state"],
                                         "normal")
                        for blocked in ("Download", "Open installer"):
                            self.assertEqual(self.button(ui.translate(blocked, code)).options["state"], "disabled")
                        window.tick()
                        worker.assert_called_once()
                        self.ask.assert_called_once()
                        self.assertEqual(self.folder.call_count, int(operation == "download"))
                        self.service.install.assert_not_called()
                        self.button(ui.translate("Cancel", code)).invoke()

    def test_late_connection_failure_cannot_override_selection_or_reopen_a_closed_dialog(self):
        for invalidation in ("select", "cancel"):
            with self.subTest(invalidation=invalidation):
                self.root.widgets.clear()
                self.service.reset_mock()
                self.service.check.side_effect = UpdateConnectionError()
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service,
                )
                self.check_manual(window)
                status = next(widget.options["textvariable"] for widget in self.root.widgets
                              if "textvariable" in widget.options)
                if invalidation == "select":
                    self.radio("msi").options["variable"].set("msi")
                    window.tick()
                    self.assertIn("Install the MSI manually", status.get())
                    self.assertEqual(self.button("Check selected package").options["state"], "normal")
                    self.button("Cancel").invoke()
                else:
                    stale_poll = window.timers[0][2]
                    self.button("Cancel").invoke()
                    stale_poll()
                    self.assertEqual(status.get(), "")
                self.assertTrue(window.closed)
                self.assertFalse(window.timers)
                self.assertNotIn(ui._CHECK_CONNECTION_FAILED, status.get())
                self.service.check.assert_called_once()
                self.service.download.assert_not_called()
                self.service.install.assert_not_called()

    def test_manual_failed_check_retries_only_with_new_consent(self):
        self.service.check.side_effect = [ValueError("synthetic verification failure"), self.offer]
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[-1]
        self.check_manual(window)
        window.tick()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertIn("Select Check selected package", status.get())
        self.assertEqual(details.get(), "")
        self.assertEqual(self.button("Check selected package").options["state"], "normal")
        self.assertEqual(self.button("Download").options["state"], "disabled")
        window.tick()
        self.service.check.assert_called_once()

        self.button("Check selected package").invoke()
        self.assertEqual(self.ask.call_count, 2)
        self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
        self.assertEqual([call.kwargs["kind"] for call in self.service.check.call_args_list],
                         ["setup", "setup"])
        window.tick()
        self.assertIn(self.offer.sha256, details.get())
        self.assertEqual(self.button("Download").options["state"], "normal")
        self.service.download.assert_not_called()

    def test_manual_thread_start_failure_requires_fresh_consent_in_the_same_dialog(self):
        # OpenAI-Codex_SourceCode02
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=self.service)
        captured = []

        def thread(target, daemon):
            captured.append(target)
            return Mock(start=Mock(side_effect=RuntimeError("synthetic start failure")))

        with patch.object(ui, "Thread", side_effect=thread) as create:
            self.check_manual(window)
            create.assert_called_once()
        check = self.button("Check selected package")
        download = self.button("Download")
        install = self.button("Open installer")
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        window.tick()
        self.assertIn("Select Check selected package", status.get())
        self.assertEqual(details.get(), "")
        self.assertFalse(window.closed)
        self.assertEqual(check.options["state"], "normal")
        self.assertEqual(download.options["state"], "disabled")
        self.assertEqual(install.options["state"], "disabled")
        window.tick()
        self.assertEqual(self.ask.call_count, 1)
        self.service.check.assert_not_called()
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()
        self.folder.assert_not_called()

        check.invoke()
        captured.pop()()  # A delayed callback from the failed start has no authority.
        window.tick()
        self.assertEqual(self.ask.call_count, 2)
        self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
        self.service.check.assert_called_once()
        self.assertIs(self.service.check.call_args.kwargs["consent"], True)
        self.assertIn(self.offer.sha256, details.get())
        self.assertEqual(download.options["state"], "normal")
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()
        self.folder.assert_not_called()
        self.button("Cancel").invoke()

    def test_download_thread_construction_failure_invalidates_a_prechecked_offer(self):
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=self.service, kind="setup", _offer=self.offer)
        window.run_idle()
        check = self.button("Check selected package")
        download = self.button("Download")
        with patch.object(ui, "Thread", side_effect=RuntimeError("synthetic construction failure")):
            download.invoke()
        window.tick()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertIn("Check the selected package again", status.get())
        self.assertEqual(details.get(), "")
        self.assertEqual(check.options["state"], "normal")
        self.assertEqual(download.options["state"], "disabled")
        download.options["command"]()
        window.tick()
        self.service.check.assert_not_called()
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()
        self.folder.assert_called_once()

        check.invoke()
        window.tick()
        self.assertIn(self.offer.sha256, details.get())
        self.service.download.assert_not_called()
        download.invoke()
        window.tick()
        self.assertEqual(details.get(), str(self.verified.path))
        self.assertEqual(self.ask.call_count, 3)
        self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
        self.service.check.assert_called_once()
        self.service.download.assert_called_once()
        self.service.install.assert_not_called()
        self.button("Cancel").invoke()

    def test_queued_thread_start_failure_is_ignored_after_selection_or_dismissal(self):
        for invalidation in ("select", "cancel", "revoke"):
            with self.subTest(invalidation=invalidation):
                self.root.widgets.clear()
                self.service.reset_mock()
                self.service.check.return_value = None
                permission = Mock(return_value=True)
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service, permission_current=permission)
                failed = Mock(start=Mock(side_effect=RuntimeError("synthetic start failure")))
                with patch.object(ui, "Thread", return_value=failed):
                    self.check_manual(window)
                failed.start.assert_called_once()
                queued_poll = window.timers[0][2]
                if invalidation == "select":
                    self.radio("msi").options["variable"].set("msi")
                    window.tick()
                    status = next(widget.options["textvariable"] for widget in self.root.widgets
                                  if "textvariable" in widget.options)
                    self.assertIn("Install the MSI manually", status.get())
                    self.assertEqual(self.button("Check selected package").options["state"], "normal")
                    self.button("Check selected package").invoke()
                    window.tick()
                    self.assertEqual(status.get(), "No newer verified release is available.")
                    self.service.check.assert_called_once()
                    self.assertEqual(self.service.check.call_args.kwargs["kind"], "msi")
                    self.button("Cancel").invoke()
                elif invalidation == "cancel":
                    self.button("Cancel").invoke()
                    queued_poll()
                    self.service.check.assert_not_called()
                else:
                    permission.return_value = False
                    window.tick()
                    self.service.check.assert_not_called()
                self.assertTrue(window.closed)
                self.assertFalse(window.timers)
                self.service.download.assert_not_called()
                self.service.install.assert_not_called()

    def test_download_collision_allows_recheck_and_new_folder_in_same_dialog(self):
        for prechecked in (False, True):
            with self.subTest(prechecked=prechecked):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.folder.reset_mock()
                self.service.reset_mock()
                replacement = types.SimpleNamespace(**dict(vars(self.offer), sha256="b" * 64))
                verified = types.SimpleNamespace(
                    offer=replacement, path=Path("new-folder") / replacement.name)
                self.service.check.side_effect = [replacement] if prechecked else [self.offer, replacement]
                self.service.download.side_effect = [UpdateError("The destination already exists."), verified]
                self.folder.side_effect = ["existing-folder", "new-folder"]
                options = {"kind": "setup", "_offer": self.offer} if prechecked else {}
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service, **options)
                window.run_idle()
                if not prechecked:
                    self.button("Check selected package").invoke()
                    window.tick()

                check = self.button("Check selected package")
                download = self.button("Download")
                installer = self.button("Open installer")
                status, details = [w.options["textvariable"] for w in self.root.widgets
                                   if "textvariable" in w.options]
                download.invoke()
                window.tick()
                self.assertIn("Check the selected package again", status.get())
                self.assertEqual(details.get(), "")
                self.assertEqual(check.options["state"], "normal")
                self.assertEqual(download.options["state"], "disabled")
                self.assertEqual(installer.options["state"], "disabled")
                self.assertFalse(window.closed)

                # Neither waiting nor invoking a stale command can reuse the previous permission.
                download.options["command"]()
                installer.options["command"]()
                window.tick()
                self.assertEqual(self.service.check.call_count, int(not prechecked))
                self.service.download.assert_called_once()
                self.folder.assert_called_once()
                self.service.install.assert_not_called()
                prompts = self.ask.call_count

                check.invoke()
                window.tick()
                self.assertEqual(self.ask.call_count, prompts + 1)
                self.assertEqual(self.service.check.call_args.kwargs["kind"], "setup")
                self.assertIn(replacement.sha256, details.get())
                self.service.download.assert_called_once()
                self.ask.return_value = False
                download.invoke()
                self.service.download.assert_called_once()
                self.folder.assert_called_once()

                self.ask.return_value = True
                download.invoke()
                window.tick()
                first, second = self.service.download.call_args_list
                self.assertIs(first.args[0], self.offer)
                self.assertIs(second.args[0], replacement)
                self.assertEqual((first.args[1], second.args[1]), ("existing-folder", "new-folder"))
                self.assertTrue(all(call.kwargs["consent"] is True for call in (first, second)))
                self.assertEqual(details.get(), str(verified.path))
                self.assertEqual(installer.options["state"], "normal")
                self.service.install.assert_not_called()
                self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
                self.button("Cancel").invoke()

    def test_unbound_download_result_clears_details_and_requires_fresh_check(self):
        unbound = types.SimpleNamespace(**vars(self.offer))
        self.service.download.return_value = types.SimpleNamespace(
            offer=unbound, path=Path("unbound-download.exe"))
        window = ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                      channel="release", language="en-US", service=self.service)
        self.check_manual(window)
        window.tick()
        self.button("Download").invoke()
        window.tick()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertEqual(details.get(), "")
        self.assertIn("Check the selected package again", status.get())
        self.assertEqual(self.button("Check selected package").options["state"], "normal")
        self.assertEqual(self.button("Download").options["state"], "disabled")
        self.assertEqual(self.button("Open installer").options["state"], "disabled")
        self.service.check.assert_called_once()
        self.service.install.assert_not_called()

    def test_windows_setup_restart_and_zero_status_keep_their_existing_meanings(self):
        for platform, kind, result, expected in (
            ("windows", "setup", 3010, "The installer requested a restart. Restart Windows when you are ready."),
            ("windows", "setup", 0,
             "Opening was requested. Follow the system prompts. Installation is not confirmed."),
            ("linux", "deb", 3010,
             "The installer or file handler exited with an error. Check the selected package again."),
            ("linux", "deb", 1602,
             "The installer or file handler exited with an error. Check the selected package again."),
        ):
            with self.subTest(platform=platform, kind=kind, result=result):
                self.root.widgets.clear()
                self.service.reset_mock()
                self.offer.kind = kind
                self.service.install.return_value = Mock(wait=Mock(return_value=result))
                ui.open_update_dialog(self.root, current_version="1.0.1", platform=platform,
                                      channel="release", language="en-US", service=self.service,
                                      kind=kind, _offer=self.offer)
                window = self.windows[-1]
                window.run_idle()
                self.button("Download").invoke()
                window.tick()
                self.button("Open installer").invoke()
                window.tick()
                window.tick()
                status = next(w.options["textvariable"] for w in self.root.widgets
                              if "textvariable" in w.options)
                self.assertEqual(status.get(), expected)
                if platform == "windows":
                    self.assertNotIn("error", status.get())
                self.assertEqual(self.button("Open installer").options["state"], "disabled")
                self.service.install.assert_called_once()
                self.button("Cancel").invoke()

    def test_windows_setup_cancellation_is_reported_in_all_five_languages(self):
        for language, expected in (
            ("en-US", "Windows Setup was canceled."),
            ("en-GB", "Windows Setup was cancelled."),
            ("zh-HK", "Windows 安裝已取消。"),
            ("zh-TW", "Windows 安裝已取消。"),
            ("zh-CN", "Windows 安装已取消。"),
        ):
            with self.subTest(language=language):
                self.root.widgets.clear()
                self.service.reset_mock()
                self.ask.reset_mock()
                process = Mock(wait=Mock(return_value=1602))
                self.service.install.return_value = process
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language=language, service=self.service,
                )
                window.run_idle()
                check = self.button(ui.translate("Check selected package", language))
                download = self.button(ui.translate("Download", language))
                installer = self.button(ui.translate("Open installer", language))
                check.invoke()
                window.tick()
                download.invoke()
                window.tick()
                self.service.install.assert_not_called()
                installer.invoke()
                window.tick()
                window.tick()
                status, details = [widget.options["textvariable"] for widget in self.root.widgets
                                   if "textvariable" in widget.options]
                self.assertEqual(status.get(), expected)
                self.assertEqual(details.get(), "")
                self.assertEqual(check.options["state"], "normal")
                self.assertEqual(download.options["state"], "disabled")
                self.assertEqual(installer.options["state"], "disabled")
                installer.options["command"]()
                self.service.check.assert_called_once()
                self.service.download.assert_called_once()
                self.service.install.assert_called_once()
                process.wait.assert_called_once_with(timeout=0.25)
                self.assertEqual(self.ask.call_count, 3)
                self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
                self.button(ui.translate("Cancel", language)).invoke()

    def test_startup_defers_first_prompt_and_refuses_without_network(self):
        ready = [False]
        self.ask.return_value = False
        decision = Mock()
        self.startup(None, decision, can_present=lambda: ready[0])
        self.root.run_idle()
        for _ in range(2):
            self.assertEqual([delay for _, delay, _ in self.root.timers], [250])
            self.root.tick()
        self.ask.assert_not_called()
        decision.assert_not_called()
        self.service.check.assert_not_called()
        ready[0] = True
        self.root.tick()
        self.assertFalse(self.root.timers)
        self.ask.assert_called_once()
        decision.assert_called_once_with(False)
        self.service.check.assert_not_called()

    def test_startup_holds_offer_until_ready_without_rechecking(self):
        pending = []
        ready = [False]
        in_worker = [False]
        thread = lambda target, daemon: types.SimpleNamespace(start=lambda: pending.append(target))

        def can_present():
            self.assertFalse(in_worker[0])
            return ready[0]

        with patch.object(ui, "Thread", thread), patch.object(ui, "open_update_dialog") as show:
            cancel = self.startup(True, Mock(), lambda: True, can_present=can_present)
            self.root.run_idle()
            in_worker[0] = True
            pending.pop()()
            in_worker[0] = False
            self.root.tick()
            self.root.tick()
            show.assert_not_called()
            self.assertEqual([delay for _, delay, _ in self.root.timers], [250])
            self.service.check.assert_called_once()
            self.assertFalse(pending)
            ready[0] = True
            self.root.tick()
            show.assert_called_once()
            self.assertIs(show.call_args.kwargs["_offer"], self.offer)
            self.assertFalse(self.root.timers)
            cancel()
            show.return_value.destroy.assert_called_once()

    def test_deferred_startup_stops_on_cancel_revoke_or_invalid_presentation(self):
        for end in ("cancel", "revoke", "invalid", "exception"):
            with self.subTest(end=end), patch.object(ui, "open_update_dialog") as show:
                permitted = [True]
                presentation = Mock(return_value=False)
                self.service.check.reset_mock()
                cancel = self.startup(True, Mock(), lambda: permitted[0], can_present=presentation)
                self.root.run_idle()
                self.root.tick()
                self.assertEqual(len(self.root.timers), 1)
                if end == "cancel":
                    cancel()
                else:
                    if end == "revoke":
                        permitted[0] = False
                    elif end == "invalid":
                        presentation.return_value = 1
                    else:
                        presentation.side_effect = ValueError("synthetic presentation failure")
                    self.root.tick()
                self.assertFalse(self.root.timers)
                show.assert_not_called()
                self.service.check.assert_called_once()

    def test_msi_download_displays_path_and_manual_install_in_all_languages(self):
        english = (
            "cancel the installation. Keep your learning files and other user data.",
            "reopen the manual update check to select Windows setup (EXE)",
            "only if it is verified and matches this MSI's version",
            "the official MSI for the installed version. Do not rename an MSI from another version.",
            "This may not resolve the issue.",
        )
        expected = {
            "en-US": english,
            "en-GB": english,
            "zh-HK": (
                "請取消安裝。保留你的學習檔案及其他使用者資料。",
                "重新開啟手動更新檢查，再選擇「Windows 安裝程式 (EXE)」",
                "檔案已核實且與此 MSI 版本相同",
                "與目前已安裝版本相符的官方 MSI。切勿將其他版本的 MSI 改名代用。",
                "此方法未必能解決問題。",
            ),
            "zh-TW": (
                "請取消安裝。保留學習檔案及其他使用者資料。",
                "重新開啟手動更新檢查，再選擇「Windows 安裝程式 (EXE)」",
                "檔案已驗證且與此 MSI 版本相同",
                "與目前已安裝版本相符的官方 MSI。請勿將其他版本的 MSI 改名代用。",
                "此方法不一定能解決問題。",
            ),
            "zh-CN": (
                "请取消安装。保留学习文件及其他用户数据。",
                "重新打开手动更新检查，再选择“Windows 安装程序 (EXE)”",
                "文件已验证且与此 MSI 版本相同",
                "与当前已安装版本匹配的官方 MSI。请勿将其他版本的 MSI 改名代用。",
                "此方法不一定能解决问题。",
            ),
        }
        for code, guidance in expected.items():
            with self.subTest(language=code):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.service.reset_mock()
                self.offer.kind = "msi"
                self.offer.name = "synthetic.msi"
                self.verified.path = Path("synthetic-folder") / self.offer.name
                ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                                      channel="release", language=code, service=self.service,
                                      kind="msi", _offer=self.offer)
                window = self.windows[-1]
                window.run_idle()
                status, details = [w.options["textvariable"] for w in self.root.widgets
                                   if "textvariable" in w.options]
                self.assertEqual(status.get().splitlines()[0], ui.translate(
                    "Install the MSI manually in Windows File Explorer.", code))
                self.assertFalse(any(w.options.get("value") == "setup" for w in self.root.widgets))
                for part in guidance:
                    self.assertIn(part, status.get())
                self.ask.return_value = False
                self.button(ui.translate("Download", code)).invoke()
                self.service.download.assert_not_called()
                self.ask.return_value = True
                self.button(ui.translate("Download", code)).invoke()
                window.tick()
                self.assertIs(self.service.download.call_args.args[0], self.offer)
                self.assertEqual(details.get(), str(self.verified.path))
                verified_status = status.get()
                self.assertEqual(verified_status.splitlines()[0], ui.translate(
                    "MSI verified. Open the file shown in Windows File Explorer to install it.", code))
                for part in guidance:
                    self.assertIn(part, verified_status)
                self.assertEqual(self.button(ui.translate("Download", code)).options["state"], "disabled")
                installer = self.button(ui.translate("Open installer", code))
                self.assertEqual(installer.options["state"], "disabled")
                installer.options["command"]()
                self.service.install.assert_not_called()
                self.assertEqual(self.ask.call_count, 2)
                self.assertEqual(status.get(), verified_status)
                self.service.check.assert_not_called()
                self.button(ui.translate("Cancel", code)).invoke()

    def test_msi_setup_choice_requires_its_own_check_and_confirmations(self):
        msi = types.SimpleNamespace(**dict(
            vars(self.offer), kind="msi", name="synthetic.msi", sha256="b" * 64))
        saved_msi = types.SimpleNamespace(offer=msi, path=Path(msi.name))
        self.service.check.side_effect = [msi, self.offer]
        self.service.download.side_effect = [saved_msi, self.verified]
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="windows", channel="release",
            language="en-US", service=self.service)
        window.run_idle()
        self.radio("msi").invoke()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertIn("Select Windows setup (EXE) and check it separately.", status.get())
        self.assertNotIn("reopen the manual update check", status.get())
        check = self.button("Check selected package")
        download = self.button("Download")
        install = self.button("Open installer")
        check.invoke()
        window.tick()
        self.assertIn(msi.sha256, details.get())
        download.invoke()
        window.tick()
        self.assertEqual(details.get(), str(saved_msi.path))
        self.assertIn("Select Windows setup (EXE) and check it separately.", status.get())
        self.assertEqual(install.options["state"], "disabled")

        self.radio("setup").invoke()
        self.assertEqual(details.get(), "")
        self.assertNotIn("missing installer", status.get())
        self.assertEqual(download.options["state"], "disabled")
        self.assertEqual(install.options["state"], "disabled")
        self.assertEqual(self.ask.call_count, 2)
        self.service.check.assert_called_once()
        self.service.download.assert_called_once()
        self.service.install.assert_not_called()

        check.invoke()
        window.tick()
        self.assertEqual(self.service.check.call_args.kwargs["kind"], "setup")
        self.assertEqual(self.ask.call_count, 3)
        self.assertIn(self.offer.sha256, details.get())
        self.assertIn(self.offer.name, details.get())
        self.assertEqual(install.options["state"], "disabled")
        download.invoke()
        window.tick()
        self.assertEqual(self.ask.call_count, 4)
        self.assertIs(self.service.download.call_args.args[0], self.offer)
        self.service.install.assert_not_called()
        self.ask.return_value = False
        install.invoke()
        self.service.install.assert_not_called()
        self.ask.return_value = True
        install.invoke()
        self.assertIs(self.service.install.call_args.args[0], self.verified)
        self.assertEqual(self.ask.call_count, 6)
        self.button("Cancel").invoke()

    def test_switching_packages_revokes_pending_installer_confirmation(self):
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="windows",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[-1]
        self.check_manual(window)
        window.tick()
        self.button("Download").invoke()
        window.tick()
        self.assertEqual(self.button("Open installer").options["state"], "normal")

        def select_other_package(*_args, **_kwargs):
            self.radio("msi").options["variable"].set("msi")
            return True

        self.ask.side_effect = select_other_package
        self.button("Open installer").invoke()
        self.service.install.assert_not_called()
        self.assertEqual(self.button("Open installer").options["state"], "disabled")
        self.assertEqual(self.button("Download").options["state"], "disabled")
        self.assertEqual(self.button("Check selected package").options["state"], "normal")
        self.assertFalse(any(w.options.get("textvariable") and
                             w.options["textvariable"].get() == str(self.verified.path)
                             for w in self.root.widgets))

    def test_manual_only_deb_shows_verified_path_without_an_installer_prompt(self):
        self.offer.kind = "deb"
        self.offer.name = "synthetic.deb"
        path = Path("synthetic-folder") / self.offer.name
        self.service.download.return_value = Verified(self.offer, path, manual_install_only=True)
        statuses = {
            "en-US": "DEB verified. Install it manually from the location shown.",
            "en-GB": "DEB verified. Install it manually from the location shown.",
            "zh-HK": "DEB 已核實。請從顯示的位置手動安裝。",
            "zh-TW": "DEB 已驗證。請從顯示的位置手動安裝。",
            "zh-CN": "DEB 已验证。请从显示的位置手动安装。",
        }
        for language, expected in statuses.items():
            with self.subTest(language=language):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.folder.reset_mock()
                self.service.reset_mock()
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="linux", channel="release",
                    language=language, service=self.service, kind="deb", _offer=self.offer,
                )
                window.run_idle()
                status, details = [w.options["textvariable"] for w in self.root.widgets
                                   if "textvariable" in w.options]
                download = self.button(ui.translate("Download", language))
                installer = self.button(ui.translate("Open installer", language))

                self.ask.return_value = False
                download.invoke()
                self.folder.assert_not_called()
                self.service.download.assert_not_called()
                self.ask.return_value = True
                download.invoke()
                window.tick()

                self.assertEqual(status.get(), expected)
                self.assertEqual(details.get(), str(path))
                self.assertEqual(installer.options["state"], "disabled")
                installer.options["command"]()
                self.service.download.assert_called_once()
                self.service.install.assert_not_called()
                self.assertEqual(self.ask.call_count, 2)
                self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
                self.button(ui.translate("Cancel", language)).invoke()

    def test_handoff_eligible_deb_requires_a_separate_open_confirmation(self):
        self.offer.kind = "deb"
        self.offer.name = "synthetic.deb"
        verified = Verified(self.offer, Path("synthetic-folder") / self.offer.name)
        self.service.download.return_value = verified
        window = ui.open_update_dialog(
            self.root, current_version="1.0.1", platform="linux", channel="release",
            language="en-US", service=self.service, kind="deb", _offer=self.offer,
        )
        window.run_idle()
        self.button("Download").invoke()
        window.tick()
        installer = self.button("Open installer")
        self.assertEqual(installer.options["state"], "normal")
        self.service.install.assert_not_called()
        self.ask.return_value = False
        installer.invoke()
        self.service.install.assert_not_called()
        self.ask.return_value = True
        installer.invoke()
        self.service.install.assert_called_once()
        self.assertIs(self.service.install.call_args.args[0], verified)
        self.assertIs(self.service.install.call_args.kwargs["consent"], True)
        self.assertEqual(
            [call.args[1] for call in self.ask.call_args_list],
            [
                "Source: https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.1.0\n"
                "Version: 1.1.0\nPublisher: KingsleyHK0323 (unsigned)\n"
                f"File: synthetic.deb\nSize: 10 bytes\nSHA-256: {'a' * 64}\n\n{action}"
                for action in ("Download this file to a folder you choose?",
                               "Open the verified installer now?", "Open the verified installer now?")
            ],
        )
        self.assertTrue(all(call.kwargs["default"] == "no" for call in self.ask.call_args_list))
        self.button("Cancel").invoke()

    def test_package_prompts_repeat_the_same_review_in_each_language_before_dispatch(self):
        # OpenAI-Codex_SourceCode01
        # OpenAI-Codex_SourceCode02: keep the visible expectations independent of the translator.
        package_name = "ShadowPlayer_1.1.0_x64-setup.exe"
        source_url = "https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.1.0"
        digest = "a" * 64
        self.offer.name = package_name
        self.verified.path = Path("synthetic-folder") / package_name
        expected_copy = {
            "en-US": (
                f"Source: {source_url}\nVersion: 1.1.0\nPublisher: KingsleyHK0323 (unsigned)\n"
                f"File: {package_name}\nSize: 10 bytes\nSHA-256: {digest}",
                "Software updates", "No", "Cancel", "Choose download folder",
                ("Download", "Download this file to a folder you choose?"),
                ("Open installer", "Open the verified installer now?"),
            ),
            "en-GB": (
                f"Source: {source_url}\nVersion: 1.1.0\nPublisher: KingsleyHK0323 (unsigned)\n"
                f"File: {package_name}\nSize: 10 bytes\nSHA-256: {digest}",
                "Software updates", "No", "Cancel", "Choose download folder",
                ("Download", "Download this file to a folder you choose?"),
                ("Open installer", "Open the verified installer now?"),
            ),
            "zh-HK": (
                f"來源：{source_url}\n版本：1.1.0\n發行者：KingsleyHK0323（未簽署）\n"
                f"檔案：{package_name}\n大小：10 位元組\nSHA-256：{digest}",
                "軟件更新", "否", "取消", "選擇下載資料夾",
                ("下載", "將此檔案下載至你選擇的資料夾？"),
                ("開啟安裝程式", "現在開啟已核實的安裝程式？"),
            ),
            "zh-TW": (
                f"來源：{source_url}\n版本：1.1.0\n發行者：KingsleyHK0323（未簽署）\n"
                f"檔案：{package_name}\n大小：10 位元組\nSHA-256：{digest}",
                "軟體更新", "否", "取消", "選擇下載資料夾",
                ("下載", "將此檔案下載至你選擇的資料夾？"),
                ("開啟安裝程式", "現在開啟已核實的安裝程式？"),
            ),
            "zh-CN": (
                f"来源：{source_url}\n版本：1.1.0\n发布者：KingsleyHK0323（未签名）\n"
                f"文件：{package_name}\n大小：10 字节\nSHA-256：{digest}",
                "软件更新", "否", "取消", "选择下载文件夹",
                ("下载", "将此文件下载到你选择的文件夹？"),
                ("打开安装程序", "现在打开已核实的安装程序？"),
            ),
        }
        for language, copy in expected_copy.items():
            details, title, no_text, cancel_text, folder_title, download_copy, install_copy = copy
            with self.subTest(language=language):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.folder.reset_mock()
                self.service.reset_mock()
                self.package_confirmation.reset_mock()
                self.ask.side_effect = [False, True, False, True]
                order = Mock()
                order.attach_mock(self.ask, "ask")
                order.attach_mock(self.folder, "folder")
                order.attach_mock(self.service.download, "download")
                order.attach_mock(self.service.install, "install")

                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language=language, service=self.service, kind="setup", _offer=self.offer,
                )
                window.run_idle()
                download = self.button(download_copy[0])
                install = self.button(install_copy[0])
                download.invoke()
                self.folder.assert_not_called()
                self.service.download.assert_not_called()
                download.invoke()
                window.tick()
                install.invoke()
                self.service.install.assert_not_called()
                install.invoke()

                reviews = [
                    (action, f"{details}\n\n{question}")
                    for action, question in (download_copy, download_copy, install_copy, install_copy)
                ]
                self.assertEqual(
                    self.package_confirmation.call_args_list,
                    [call(window, title, message, action_text=action, no_text=no_text)
                     for action, message in reviews],
                )
                self.assertTrue(all(prompt.args[0] is window for prompt in self.package_confirmation.call_args_list))
                self.assertEqual(
                    self.ask.call_args_list,
                    [call(title, message, parent=window, default="no") for _, message in reviews],
                )
                self.folder.assert_called_once_with(parent=window, title=folder_title, mustexist=True)
                self.assertEqual([entry[0] for entry in order.mock_calls],
                                 ["ask", "ask", "folder", "download", "ask", "ask", "install"])
                self.assertIs(self.service.download.call_args.args[0], self.offer)
                self.assertIs(self.service.install.call_args.args[0], self.verified)
                self.assertIs(self.service.download.call_args.kwargs["consent"], True)
                self.assertIs(self.service.install.call_args.kwargs["consent"], True)
                self.assertTrue(all(str(self.verified.path) not in prompt.args[2]
                                    for prompt in self.package_confirmation.call_args_list))
                self.button(cancel_text).invoke()

    # OpenAI-Codex_SourceCode02: installation requires a separate, localized review.
    def test_snapshot_111_install_warns_before_launch_in_each_language(self):
        warnings = {
            "en-US": ("This upgrade replaces the verified older ShadowPlayer program. After a successful upgrade, confirm on first start whether to remove verified old ShadowPlayer data "
                      "for this account. Back up your learning data and settings before installing. No backup is created automatically."),
            "en-GB": ("This upgrade replaces the verified older ShadowPlayer program. After a successful upgrade, confirm on first start whether to remove verified old ShadowPlayer data "
                      "for this account. Back up your learning data and settings before installing. No backup is created automatically."),
            "zh-HK": ("此升級會取代已核實的舊 ShadowPlayer 程式。升級成功後，首次啟動時請確認是否移除本帳戶已核實的舊 ShadowPlayer 資料。"
                      "安裝前請備份學習資料及設定。程式不會自動備份。"),
            "zh-TW": ("此升級會取代已驗證的舊 ShadowPlayer 程式。升級成功後，首次啟動時請確認是否移除此帳戶已驗證的舊 ShadowPlayer 資料。"
                      "安裝前請備份學習資料與設定。程式不會自動備份。"),
            "zh-CN": ("此升级会替换已验证的旧 ShadowPlayer 程序。升级成功后，首次启动时请确认是否移除此账户已验证的旧 ShadowPlayer 数据。"
                      "安装前请备份学习数据和设置。程序不会自动备份。"),
        }
        self.offer.tag, self.offer.version = "Snapshot-v1.1.1", "1.1.1"
        for language, warning in warnings.items():
            with self.subTest(language=language):
                self.root.widgets.clear()
                self.ask.reset_mock()
                self.service.reset_mock()
                self.ask.side_effect = [True, False, True]
                window = ui.open_update_dialog(
                    self.root, current_version="Snapshot-v1.1.0", platform="windows", channel="snapshot",
                    language=language, service=self.service, kind="setup", _offer=self.offer,
                )
                window.run_idle()
                self.button(ui.translate("Download", language)).invoke()
                window.tick()
                install = self.button(ui.translate("Open installer", language))
                install.invoke()
                self.service.install.assert_not_called()
                install.invoke()
                self.service.install.assert_called_once()
                self.assertIs(self.service.install.call_args.args[0], self.verified)
                self.assertIs(self.service.install.call_args.kwargs["consent"], True)
                prompts = self.ask.call_args_list
                self.assertEqual(len(prompts), 3)
                self.assertIn(warning, prompts[0].args[1])
                for prompt in prompts[1:]:
                    self.assertIn(warning, prompt.args[1])
                    self.assertEqual(prompt.kwargs["default"], "no")
                self.button(ui.translate("Cancel", language)).invoke()

    # OpenAI-Codex_SourceCode02: MSI downloads are installed manually after this review.
    def test_snapshot_111_manual_msi_warns_before_download(self):
        self.offer.tag, self.offer.version, self.offer.kind = "Snapshot-v1.1.1", "1.1.1", "msi"
        window = ui.open_update_dialog(
            self.root, current_version="Snapshot-v1.1.0", platform="windows", channel="snapshot",
            language="en-US", service=self.service, kind="msi", _offer=self.offer,
        )
        window.run_idle()
        self.ask.return_value = False
        self.button("Download").invoke()
        self.service.download.assert_not_called()
        self.ask.return_value = True
        self.button("Download").invoke()
        window.tick()
        self.service.download.assert_called_once()
        self.service.install.assert_not_called()
        self.assertEqual(len(self.ask.call_args_list), 2)
        for prompt in self.ask.call_args_list:
            self.assertIn("Back up your learning data and settings before installing.", prompt.args[1])
            self.assertEqual(prompt.kwargs["default"], "no")
        self.button("Cancel").invoke()

    def test_installer_review_cannot_dispatch_after_revocation_or_closing(self):
        for interruption in ("revoke", "close"):
            with self.subTest(interruption=interruption):
                self.root.widgets.clear()
                self.ask.reset_mock(side_effect=True)
                self.service.reset_mock()
                allowed = [True]
                window = ui.open_update_dialog(
                    self.root, current_version="1.0.1", platform="windows", channel="release",
                    language="en-US", service=self.service, kind="setup", _offer=self.offer,
                    permission_current=lambda: allowed[0],
                )
                window.run_idle()
                self.button("Download").invoke()
                window.tick()

                def interrupt(*_args, **_kwargs):
                    if interruption == "revoke":
                        allowed[0] = False
                    else:
                        self.button("Cancel").invoke()
                    return True

                self.ask.side_effect = interrupt
                self.button("Open installer").invoke()
                self.assertEqual(self.ask.call_count, 2)
                self.assertTrue(window.closed)
                self.service.download.assert_called_once()
                self.service.install.assert_not_called()

    def test_package_review_keeps_unbroken_text_scrollable_and_defaults_to_no(self):
        parent = Window(self.root)
        parent.grab_current = Mock(return_value=None)
        dialog = Window(parent)
        dialog.destroy = Mock(side_effect=lambda: setattr(dialog, "closed", True))
        dialog.update_idletasks = Mock()
        dialog.grab_set = Mock()
        message = "Source: https://example.invalid/" + "long-path/" * 12 + "\nSHA-256: " + "a" * 64
        tkinter = sys.modules["tkinter"]

        class Summary(Widget):
            insert = Mock()
            yview = Mock()
            yview_scroll = Mock()

        def use_default(target):
            self.assertIs(target, dialog)
            summary = next(w for w in self.root.widgets if w.options.get("name") == "package_review_text")
            cancel = next(w for w in self.root.widgets if w.options.get("name") == "package_review_no")
            proceed = next(w for w in self.root.widgets if w.options.get("name") == "package_review_accept")
            self.assertEqual(summary.options["wrap"], "char")
            self.assertEqual(summary.options["state"], "disabled")
            self.assertTrue(summary.options["takefocus"])
            summary.insert.assert_called_once_with("1.0", message)
            summary.bindings["<Next>"](None)
            summary.yview_scroll.assert_called_once_with(1, "pages")
            self.assertEqual(cancel.options["default"], "active")
            self.assertTrue(cancel.focused)
            self.assertFalse(proceed.focused)
            self.assertIs(cancel.parent, proceed.parent)
            self.assertIsNot(cancel.parent, summary.parent)
            self.assertEqual(dialog.bindings["<Return>"](None), "break")

        parent.wait_window = use_default
        with (
            patch.object(tkinter, "Toplevel", return_value=dialog),
            patch.object(tkinter, "Text", Summary, create=True),
        ):
            self.assertFalse(self.package_prompt(parent, "Software updates", message,
                                                 action_text="Download", no_text="No"))
        self.assertTrue(dialog.closed)
        dialog.grab_set.assert_called_once()

    def test_tar_is_manual_and_never_offers_install(self):
        self.offer.kind = "tar"
        self.offer.name = "synthetic.tar.gz"
        self.verified.path = Path("synthetic.tar.gz")
        ui.open_update_dialog(self.root, current_version="1.0.1", platform="linux",
                              channel="release", language="en-US", service=self.service)
        window = self.windows[-1]
        self.radio("tar").invoke()
        status, details = [w.options["textvariable"] for w in self.root.widgets
                           if "textvariable" in w.options]
        self.assertEqual(status.get(), "Extract the tar.gz archive manually.")
        self.check_manual(window)
        window.tick()
        self.assertEqual(status.get(), "Extract the tar.gz archive manually.")
        self.button("Download").invoke()
        window.tick()
        installer = self.button("Open installer")
        self.assertEqual(installer.options["state"], "disabled")
        installer.options["command"]()
        self.service.install.assert_not_called()
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(details.get(), str(self.verified.path))
        self.assertIn("Extract to a new folder", status.get())


if __name__ == "__main__":
    unittest.main()
