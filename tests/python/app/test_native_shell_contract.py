"""Headless contract tests for the hosted Tk shell checks.

OpenAI-Codex_SourceCode04
"""

from tkinter import TclError
import unittest
from unittest.mock import MagicMock

from tests.python.integration.verify_shell_common import _check_native_shell_contract


class NativeShellContractTests(unittest.TestCase):
    def setUp(self):
        self.root = self._valid_root()

    # OpenAI-Codex_SourceCode01: create an independent baseline for each rejection case.
    def _valid_root(self):
        root = MagicMock()
        root.__str__.return_value = "."
        root.winfo_exists.return_value = 1
        root.winfo_toplevel.return_value = root
        root.winfo_parent.return_value = ""
        root.winfo_manager.return_value = "wm"
        root.title.return_value = "ShadowPlayer"
        root.overrideredirect.return_value = None
        root.tk.call.return_value = False
        root.resizable.return_value = (1, 1)
        root.protocol.return_value = "synthetic_close_handler"
        root.wm_attributes.return_value = ("-fullscreen", 0, "-topmost", 0)
        root.state.return_value = "normal"
        root.winfo_ismapped.return_value = 1
        root.winfo_viewable.return_value = 1
        root.tk.splitlist.side_effect = tuple
        root.tk.getboolean.side_effect = self._tcl_boolean
        return root

    @staticmethod
    def _tcl_boolean(value):
        if type(value) in (bool, int):
            return bool(value)
        if value in ("false", "0"):
            return False
        if value in ("true", "1"):
            return True
        if value is None:
            raise TypeError("synthetic missing Tcl boolean")
        raise TclError("synthetic invalid Tcl boolean")

    def test_accepts_only_read_operations_and_allows_absent_fullscreen_option(self):
        for attributes in (("-fullscreen", "0", "-topmost", "0"), ("-topmost", "0")):
            with self.subTest(attributes=attributes):
                self.root.reset_mock()
                self.root.wm_attributes.return_value = attributes
                _check_native_shell_contract(self.root)
                self.root.title.assert_called_once_with()
                self.root.overrideredirect.assert_not_called()
                self.root.tk.call.assert_called_once_with("wm", "overrideredirect", ".")
                self.root.resizable.assert_called_once_with()
                self.root.protocol.assert_called_once_with("WM_DELETE_WINDOW")
                self.root.wm_attributes.assert_called_once_with()
                self.root.state.assert_called_once_with()
                self.root.destroy.assert_not_called()

    def test_raw_tcl_false_is_accepted_without_using_the_lossy_wrapper(self):
        for value in (False, 0, "0", "false"):
            with self.subTest(value=value):
                self.root.tk.call.return_value = value
                _check_native_shell_contract(self.root)
        self.root.overrideredirect.assert_not_called()

    def test_raw_tcl_true_is_rejected(self):
        for value in (True, 1, "1", "true"):
            with self.subTest(value=value):
                self.root.tk.call.return_value = value
                with self.assertRaisesRegex(AssertionError, "bypasses its window manager"):
                    _check_native_shell_contract(self.root)

    def test_raw_missing_and_invalid_booleans_are_rejected(self):
        for value in (None, "", "unknown"):
            with self.subTest(value=value):
                self.root.tk.call.return_value = value
                with self.assertRaisesRegex(AssertionError, "override-redirect state is invalid"):
                    _check_native_shell_contract(self.root)

    def test_rejects_unmanaged_hidden_or_restricted_windows(self):
        for method, value, message in (
            ("winfo_exists", 0, "managed Tk top-level"),
            ("winfo_toplevel", object(), "managed Tk top-level"),
            ("winfo_parent", ".parent", "managed Tk top-level"),
            ("winfo_manager", "", "managed Tk top-level"),
            ("title", "", "title does not match"),
            ("title", "Different title", "title does not match"),
            ("resizable", (0, 1), "resizable on both axes"),
            ("resizable", (1, 0), "resizable on both axes"),
            ("protocol", "", "close handler is missing"),
            ("wm_attributes", ("-fullscreen", "1"), "is fullscreen"),
            ("wm_attributes", ("-fullscreen",), "attributes are malformed"),
            ("state", "iconic", "not normally visible"),
            ("winfo_ismapped", 0, "not normally visible"),
            ("winfo_viewable", 0, "not normally visible"),
        ):
            with self.subTest(method=method, value=value):
                root = self._valid_root()
                _check_native_shell_contract(root)
                getattr(root, method).return_value = value
                with self.assertRaisesRegex(AssertionError, message):
                    _check_native_shell_contract(root)
