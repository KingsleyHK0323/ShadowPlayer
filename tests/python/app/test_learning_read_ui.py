"""Exercise ZIP read lifecycle without a display or real workers. OpenAI-Codex_SourceCode02."""

from pathlib import Path
from threading import current_thread, main_thread
import unittest
from unittest.mock import patch
from weakref import ref

from shadowplayer_worker.app import learning_read_ui as ui


_READ_CALLS = []
_RESULT = object()
_PAYLOADS = []


def _record_read(*args):
    _READ_CALLS.append(args)
    return _RESULT


def _failing_reader():
    raise SystemExit("synthetic private ZIP detail")


class _Payload:
    pass


def _read_payload():
    payload = _Payload()
    _PAYLOADS.append(ref(payload))
    return payload


class _FakeVariable:
    def __init__(self, master):
        self.written = False
        master.variables.append(ref(self, lambda _variable: master.variable_releases.append(current_thread())))

    def set(self, value):
        self.written = value is True


class _FakeWindow:
    def __init__(self):
        self.now_ms = 0
        self.next_id = 0
        self.pending = {}
        self.commands = {"app_escape": self.app_escape, "app_destroy": lambda *_args: None}
        self.original_bindings = {"<Escape>": "app_escape\n", "<Destroy>": "app_destroy\n"}
        self.bindings = self.original_bindings.copy()
        self.variables = []
        self.variable_releases = []
        self.waits = 0
        self.alive = True
        self.other_widget = object()
        self.strips = []
        self.escape_saw_cancel = []
        self.strip_destroyed = lambda: None

    def __str__(self):
        return "."

    def winfo_toplevel(self):
        return self

    def winfo_exists(self):
        return self.alive

    def pack_slaves(self):
        return [self.other_widget]

    def grid_slaves(self):
        return []

    def bind(self, sequence, script=None):
        if script is not None:
            self.bindings[sequence] = script
        return self.bindings[sequence]

    def register(self, callback):
        self.next_id += 1
        name = f"callback_{self.next_id}"
        self.commands[name] = callback
        return name

    def deletecommand(self, name):
        del self.commands[name]

    def fire(self, sequence, path="."):
        for line in self.bindings[sequence].splitlines():
            name, *substitutions = line.split()
            result = self.commands[name](*(path for _part in substitutions))
            if result == "break":
                break

    def app_escape(self):
        self.escape_saw_cancel.append(self.variables[-1]().written)
        return "break"

    def after(self, delay, action):
        self.next_id += 1
        self.pending[self.next_id] = (self.now_ms + delay, action)
        return self.next_id

    def after_cancel(self, token):
        del self.pending[token]

    def wait_variable(self, variable):
        self.waits += 1
        for _step in range(1500):
            if variable.written:
                return
            token = min(self.pending, key=lambda item: (self.pending[item][0], item))
            self.now_ms, action = self.pending.pop(token)
            action()
        raise AssertionError("The wait did not finish")


class _FakePanel:
    def __init__(self, window):
        self.window = window

    def __str__(self):
        return ".panel"

    def winfo_exists(self):
        return self.window.alive

    def winfo_toplevel(self):
        return self.window


class _FakeStrip:
    def __init__(self, window, **options):
        self.window = window
        self.options = options
        self.items = []
        self.layout = None
        self.destroyed = False
        window.strips.append(self)

    def pack(self, **options):
        self.layout = options

    def grid(self, **options):
        self.layout = options

    def destroy(self):
        self.destroyed = True
        self.window.strip_destroyed()


class _FakeControl:
    def __init__(self, parent, **options):
        self.options = options
        parent.items.append(self)

    def pack(self, **_options):
        pass


class _FakeThread:
    def __init__(self, fixture, *, target, args, daemon):
        self.fixture = fixture
        self.target = target
        self.args = args
        self.daemon = daemon
        self.ran = False

    def start(self):
        if self.fixture.start_fails:
            raise RuntimeError("synthetic thread start failure")
        if self.fixture.eager:
            self.run()

    def run(self):
        if self.ran:
            raise AssertionError("Reader ran twice")
        self.ran = True
        self.target(*self.args)


class TestLearningReadUi(unittest.TestCase):
    def setUp(self):
        self.window = _FakeWindow()
        self.threads = []
        self.eager = False
        self.start_fails = False
        self.valid = True
        _READ_CALLS.clear()
        _PAYLOADS.clear()
        self.addCleanup(_READ_CALLS.clear)
        self.addCleanup(_PAYLOADS.clear)
        self.enterContext(patch.object(ui, "_active_read", None))
        self.enterContext(patch.object(ui, "monotonic", lambda: self.window.now_ms / 1000))
        self.enterContext(patch.object(ui, "Thread", self.make_thread))
        self.enterContext(patch.object(ui.tk, "BooleanVar", _FakeVariable))
        self.enterContext(patch.multiple(ui.ttk, Frame=_FakeStrip, Button=_FakeControl, Label=_FakeControl))

    def make_thread(self, **kwargs):
        thread = _FakeThread(self, **kwargs)
        self.threads.append(thread)
        return thread

    def read(self, reader=_record_read, *args, parent=None, current=None):
        return ui.read_zip_responsively(
            self.window if parent is None else parent, reader, *args,
            current=(lambda: self.valid) if current is None else current,
        )

    def assert_clean(self):
        self.assertEqual(self.window.pending, {})
        self.assertEqual(self.window.bindings, self.window.original_bindings)
        self.assertEqual(set(self.window.commands), {"app_escape", "app_destroy"})
        self.assertTrue(all(strip.destroyed for strip in self.window.strips))

    # OpenAI-Codex_SourceCode04: workspace reads use the same bounded, cancellable slot.
    def test_workspace_wait_yields_in_all_languages(self):
        for code, caption in (
            ("en-US", "Analyzing workspace…"), ("en-GB", "Analysing workspace…"),
            ("zh-HK", "正在分析工作區…"), ("zh-TW", "正在分析工作區…"),
            ("zh-CN", "正在分析工作区…"),
        ):
            with self.subTest(language=code):
                self.window = _FakeWindow()
                heartbeat = []
                self.window.after(50, lambda: heartbeat.append(self.window.waits))
                self.window.after(300, lambda: self.threads[-1].run())
                with patch.object(ui.display_language, "current", return_value=code):
                    result = ui.read_workspace_responsively(self.window, _record_read, Path("Folder"),
                                                            current=lambda: self.valid)
                self.assertIs(result, _RESULT)
                self.assertEqual(heartbeat, [1])
                strip, = self.window.strips
                self.assertEqual(strip.items[1].options["text"], caption)
                self.assertIs(ui.read_in_progress(), False)
                self.assert_clean()

    def test_workspace_timeout_and_invalidation_keep_slot_until_late_worker_exits(self):
        for reason in ("timeout", "invalid"):
            with self.subTest(reason=reason):
                self.window = _FakeWindow()
                self.valid = True
                if reason == "invalid":
                    self.window.after(50, lambda: setattr(self, "valid", False))
                expected = ui.WorkspaceReadTimeout if reason == "timeout" else ui.ZipReadCancelled
                with patch.object(ui, "_TIMEOUT_SECONDS", 0.4), self.assertRaises(expected):
                    ui.read_workspace_responsively(self.window, _record_read, Path("Folder"),
                                                   current=lambda: self.valid)
                self.assertIs(ui.read_in_progress(), True)
                self.assert_clean()
                with self.assertRaises(ui.ZipReadBusy):
                    self.read()
                self.threads[-1].run()
                self.assertIs(ui.read_in_progress(), False)
        self.valid = True

    # OpenAI-Codex_SourceCode04: query the real slot without acquiring or cancelling a read.
    def test_busy_query_does_not_wait_for_the_slot_lock(self):
        self.assertIs(ui.read_in_progress(), False)
        with patch.object(ui, "_SLOT_LOCK") as held_lock:
            held_lock.acquire.return_value = False
            self.assertIs(ui.read_in_progress(), True)
            held_lock.acquire.assert_called_once_with(blocking=False)
            held_lock.release.assert_not_called()
        self.assertIs(ui.read_in_progress(), False)
        self.assertIsNone(ui._active_read)
        self.assertEqual(self.threads, [])

    def test_fast_result_is_returned_once_without_a_strip_or_event_wait(self):
        self.eager = True
        path = Path("synthetic.zip")
        self.assertIs(self.read(_record_read, path), _RESULT)
        self.assertEqual(_READ_CALLS, [(path,)])
        self.assertEqual(len(self.threads), 1)
        self.assertTrue(self.threads[0].daemon)
        self.assertEqual(self.window.waits, 0)
        self.assertEqual(self.window.strips, [])
        self.assertIsNone(ui._active_read)
        self.assertIs(ui.read_in_progress(), False)
        self.assert_clean()

    def test_slow_read_yields_to_events_and_releases_progress_in_each_language(self):
        for language, caption, cancel in (
            ("en-US", "Verifying ZIP…", "Cancel"),
            ("en-GB", "Verifying ZIP…", "Cancel"),
            ("zh-HK", "正在核實 ZIP…", "取消"),
            ("zh-TW", "正在驗證 ZIP…", "取消"),
            ("zh-CN", "正在验证 ZIP…", "取消"),
        ):
            with self.subTest(language=language):
                seen = []
                self.window = _FakeWindow()
                self.window.after(50, lambda: seen.append(self.window.waits))
                self.window.after(300, lambda: self.threads[-1].run())
                with patch.object(ui.display_language, "current", return_value=language):
                    self.assertIs(self.read(), _RESULT)
                self.assertEqual(seen, [1])
                strip, = self.window.strips
                self.assertIs(strip.layout["before"], self.window.other_widget)
                self.assertEqual([item.options["text"] for item in strip.items], [cancel, caption])
                self.assert_clean()
        self.assertEqual(_READ_CALLS, [()] * 5)

    def test_grid_parent_adds_a_strip_below_existing_rows(self):
        self.window.grid_slaves = lambda: [self.window.other_widget]
        self.window.pack_slaves = lambda: []
        self.window.grid_size = lambda: (2, 3)
        self.window.after(275, lambda: self.threads[-1].run())
        self.assertIs(self.read(parent=_FakePanel(self.window)), _RESULT)
        strip, = self.window.strips
        self.assertEqual(strip.layout, {"row": 3, "column": 0, "columnspan": 2, "sticky": "ew"})
        self.assert_clean()

    def test_cancel_button_retains_slot_until_worker_exits_and_discards_late_payload(self):
        self.window.after(225, lambda: self.window.strips[0].items[0].options["command"]())
        with self.assertRaises(ui.ZipReadCancelled):
            self.read(_read_payload)
        self.assertEqual(len(self.threads), 1)
        self.assertIs(ui.read_in_progress(), True)
        self.assert_clean()
        with self.assertRaises(ui.ZipReadBusy):
            self.read()
        self.assertEqual(len(self.threads), 1)
        self.threads[0].run()
        self.assertIsNone(_PAYLOADS[0]())
        self.assertIsNone(ui._active_read)
        self.assertIs(ui.read_in_progress(), False)
        self.eager = True
        self.assertIs(self.read(), _RESULT)
        self.assertEqual(_READ_CALLS, [()])
        self.assert_clean()

    def test_escape_cancels_before_existing_break_and_preserves_new_binding(self):
        def escape():
            script = self.window.bind("<Escape>") + "other_escape\n"
            self.window.commands["other_escape"] = lambda: None
            self.window.bind("<Escape>", script)
            self.window.fire("<Escape>")

        self.window.after(10, escape)
        with self.assertRaises(ui.ZipReadCancelled):
            self.read()
        self.assertEqual(self.window.escape_saw_cancel, [True])
        self.assertEqual(self.window.bindings["<Escape>"], "app_escape\nother_escape\n")
        del self.window.commands["other_escape"]
        self.window.bind("<Escape>", "app_escape\n")
        self.assert_clean()
        self.threads[0].run()

    def test_closed_parent_or_window_cancels_but_unrelated_destroy_is_ignored(self):
        for closed in (".panel", "."):
            with self.subTest(closed=closed):
                self.window = _FakeWindow()
                def destroy():
                    self.window.fire("<Destroy>", closed)
                    self.window.alive = False

                self.window.after(10, lambda: self.window.fire("<Destroy>", ".unrelated"))
                self.window.after(20, destroy)
                with self.assertRaises(ui.ZipReadCancelled):
                    self.read(parent=_FakePanel(self.window))
                self.assertEqual(self.window.now_ms, 20)
                self.assert_clean()
                self.threads[-1].run()

    def test_stale_state_is_rejected_during_wait_and_after_progress_teardown(self):
        self.window.after(50, lambda: setattr(self, "valid", 1))
        with self.assertRaises(ui.ZipReadCancelled):
            self.read()
        self.assert_clean()
        self.threads[-1].run()

        self.valid = True
        self.window = _FakeWindow()
        self.window.strip_destroyed = lambda: setattr(self, "valid", False)
        self.window.after(300, lambda: self.threads[-1].run())
        with self.assertRaises(ui.ZipReadCancelled):
            self.read()
        self.assertIsNone(ui._active_read)
        self.assert_clean()

    def test_timeout_clears_ui_but_keeps_unfinished_worker_reserved(self):
        with patch.object(ui, "_TIMEOUT_SECONDS", 0.4):
            with self.assertRaisesRegex(ui.ZipReadFailed, r"^ZIP verification timed out\.$"):
                self.read(_read_payload)
        self.assertEqual(self.window.now_ms, 400)
        self.assert_clean()
        with self.assertRaises(ui.ZipReadBusy):
            self.read()
        self.threads[0].run()
        self.assertIsNone(_PAYLOADS[0]())
        self.assertIsNone(ui._active_read)

    def test_reentry_is_busy_even_if_worker_has_finished_before_waiter_resumes(self):
        def finish_then_reenter():
            self.assertIs(ui.read_in_progress(), True)
            self.threads[-1].run()
            self.assertIs(ui.read_in_progress(), True)
            with self.assertRaises(ui.ZipReadBusy):
                self.read()

        self.window.after(10, finish_then_reenter)
        self.assertIs(self.read(), _RESULT)
        self.assertIs(ui.read_in_progress(), False)
        self.assertEqual(len(self.threads), 1)
        self.assertEqual(_READ_CALLS, [()])
        self.assert_clean()

    def test_worker_and_thread_start_errors_have_fixed_text_and_allow_retry(self):
        for start_fails in (False, True):
            with self.subTest(start_fails=start_fails):
                self.eager = True
                self.start_fails = start_fails
                with self.assertRaisesRegex(ui.ZipReadFailed, r"^ZIP verification failed\.$") as failure:
                    self.read(_failing_reader)
                self.assertIsNone(failure.exception.__context__)
                self.assertIsNone(failure.exception.__cause__)
                self.assertIsNone(ui._active_read)
                self.assertIs(ui.read_in_progress(), False)
                self.assert_clean()
        self.start_fails = False
        self.assertIs(self.read(), _RESULT)
        self.assert_clean()

    def test_finished_wait_disposes_variable_on_main_thread_even_with_retained_poll(self):
        # OpenAI-Codex_SourceCode02: A retained callback makes the leak test independent of GC timing.
        for outcome in ("complete", "cancel", "destroy", "timeout", "worker failure", "wait failure"):
            with self.subTest(outcome=outcome):
                self.window = _FakeWindow()
                retained = []

                def retain_poll_and_finish():
                    (_due, callback), = self.window.pending.values()
                    retained.append(callback)
                    if outcome in ("complete", "worker failure"):
                        self.threads[-1].run()
                    elif outcome == "cancel":
                        self.window.fire("<Escape>")
                    elif outcome == "destroy":
                        self.window.fire("<Destroy>")
                        self.window.alive = False
                    elif outcome == "wait failure":
                        raise ui.tk.TclError("Synthetic private Tcl detail")

                self.window.after(10, retain_poll_and_finish)
                with patch.object(ui, "_TIMEOUT_SECONDS", 0.4):
                    if outcome == "complete":
                        self.assertIs(self.read(), _RESULT)
                    elif outcome in ("cancel", "destroy"):
                        with self.assertRaisesRegex(ui.ZipReadCancelled, r"^ZIP read cancelled\.$"):
                            self.read()
                    else:
                        message = (r"^ZIP verification timed out\.$" if outcome == "timeout"
                                   else r"^ZIP verification failed\.$")
                        reader = _failing_reader if outcome == "worker failure" else _record_read
                        with self.assertRaisesRegex(ui.ZipReadFailed, message):
                            self.read(reader)

                self.assert_clean()
                variable_ref, = self.window.variables
                self.assertIsNone(variable_ref())
                self.assertEqual(self.window.variable_releases, [main_thread()])

                callback = retained.pop()
                callback_ref = ref(callback)
                callback()  # An already queued callback cannot re-arm after teardown.
                self.assertFalse(self.window.pending)
                del callback
                self.assertIsNone(callback_ref())
                if not self.threads[-1].ran:
                    self.assertIsNotNone(ui._active_read)
                    self.threads[-1].run()
                self.assertIsNone(ui._active_read)

    def test_wrong_thread_non_data_and_non_module_reader_cannot_start_work(self):
        with patch.object(ui, "current_thread", return_value=object()):
            with self.assertRaises(ui.ZipReadFailed):
                self.read()
        for reader, args in ((_record_read, (self.window,)), (lambda: _RESULT, ())):
            with self.assertRaises(ui.ZipReadFailed):
                self.read(reader, *args)
        with self.assertRaises(ui.ZipReadCancelled):
            self.read(current=lambda: 1)
        self.assertEqual(self.threads, [])
        self.assertEqual(self.window.variables, [])
        self.assertIsNone(ui._active_read)
        self.assert_clean()
