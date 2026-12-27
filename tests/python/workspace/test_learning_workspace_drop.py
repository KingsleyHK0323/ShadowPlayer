"""Synthetic Windows Explorer drop ownership tests. OpenAI-Codex_SourceCode02."""

from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace.learning_workspace_drop import _WindowsDropApi


class WindowsDropTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.errors = []
        self.paths = ("C:/synthetic/one.zip", "C:/synthetic/two.json")
        self.api = object.__new__(_WindowsDropApi)
        self.api.ctypes = SimpleNamespace(
            WINFUNCTYPE=lambda *_types: lambda callback: callback,
            c_ssize_t=int,
            c_size_t=int,
            create_unicode_buffer=lambda _size: SimpleNamespace(value=""),
        )
        self.api.wintypes = SimpleNamespace(HWND=int, UINT=int, HANDLE=int)
        self.api._callbacks = {}
        self.api.shell = SimpleNamespace(
            DragAcceptFiles=lambda *_args: None,
            DragQueryFileW=self._query,
            DragFinish=lambda handle: self.events.append(("finish", handle)),
        )
        self.api.comctl = SimpleNamespace(
            SetWindowSubclass=lambda *_args: True,
            DefSubclassProc=lambda *_args: -1,
        )

    def _query(self, handle, index, buffer, _size):
        self.events.append(("query", handle, index))
        if index == 0xFFFFFFFF:
            return len(self.paths)
        path = self.paths[index]
        if buffer is not None:
            buffer.value = path
        return len(path)

    def _register(self, dispatch):
        def report(message):
            self.events.append(("error",))
            self.errors.append(message)

        self.api.register(90, dispatch, report)
        return self.api._callbacks[90]

    def _drop(self, procedure, handle):
        return procedure(90, self.api.WM_DROPFILES, handle, 0, self.api.SUBCLASS_ID, 0)

    def test_hdrop_finishes_before_confirmation_and_nested_drop_is_not_dispatched(self):
        def confirm(paths):
            self.assertIs(type(paths), tuple)
            self.assertEqual(paths, self.paths)
            self.assertEqual(self.events[-1], ("finish", 42))
            self.events.append(("dispatch",))
            self.assertEqual(self._drop(procedure, 43), 0)
            return True

        procedure = self._register(confirm)
        self.assertEqual(self._drop(procedure, 42), 0)
        self.assertEqual(self.events, [
            ("query", 42, 0xFFFFFFFF), ("query", 42, 0), ("query", 42, 0),
            ("query", 42, 1), ("query", 42, 1), ("finish", 42),
            ("dispatch",), ("finish", 43),
        ])
        self.assertEqual(self.errors, [])

    def test_invalid_native_count_length_or_truncated_path_releases_before_reporting(self):
        def no_dispatch(_paths):
            self.fail("An invalid native drop reached the workspace callback")

        procedure = self._register(no_dispatch)
        for count, path_length, copied, query_count in (
            (0, 0, 0, 1),
            (_WindowsDropApi._MAX_DROP_FILES + 1, 0, 0, 1),
            (1, _WindowsDropApi._MAX_PATH_UNITS + 1, 0, 2),
            (1, 4, 3, 3),
        ):
            with self.subTest(count=count, path_length=path_length, copied=copied):
                self.events.clear()
                self.errors.clear()

                def query(handle, index, buffer, _size):
                    self.events.append(("query", handle, index))
                    if index == 0xFFFFFFFF:
                        return count
                    return path_length if buffer is None else copied

                self.api.shell.DragQueryFileW = query
                self.assertEqual(self._drop(procedure, 42), 0)
                self.assertEqual(len(self.events), query_count + 2)
                self.assertEqual(self.events[-2:], [("finish", 42), ("error",)])
                self.assertEqual(self.errors, ["Explorer file drop could not be processed."])

    def test_dispatch_failure_clears_guard_without_reusing_or_releasing_handle_twice(self):
        called = []

        def confirm(paths):
            called.append(paths)
            if len(called) == 1:
                raise RuntimeError("private detail")
            return False

        procedure = self._register(confirm)
        self.assertEqual(self._drop(procedure, 42), 0)
        self.assertEqual(self._drop(procedure, 43), 0)
        self.assertEqual(called, [self.paths, self.paths])
        self.assertEqual([event for event in self.events if event[0] != "query"], [
            ("finish", 42), ("error",), ("finish", 43),
        ])
        self.assertEqual(self.errors, ["Explorer file drop could not be processed."])
