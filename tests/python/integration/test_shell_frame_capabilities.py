"""Offline checks for the hosted frame capability probes. OpenAI-Codex_SourceCode03."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify_app_shell_ui as windows
import verify_linux_shell as linux


class ShellFrameCapabilitiesTests(unittest.TestCase):
    def _windows_fixture(self):
        inner = 0x100000010
        wrapper = 0x100000011
        root = Mock()
        root.winfo_toplevel.return_value = root
        root.state.return_value = "normal"
        root.winfo_ismapped.return_value = root.winfo_viewable.return_value = 1
        root.winfo_id.return_value = inner
        api = Mock(spec=windows._Win32ShellFrameApi)
        api.top_level.return_value = wrapper
        api.process_id.return_value = os.getpid()
        api.is_visible.return_value = True
        api.has_title.return_value = True
        api.style.return_value = 0x00CD0000
        return root, api, inner, wrapper

    def test_windows_accepts_owned_wrapper_and_checks_its_exact_title(self):
        root, api, inner, wrapper = self._windows_fixture()
        windows._check_win32_shell_frame(root, api=api)
        self.assertEqual(api.top_level.call_args_list, [call(inner), call(inner)])
        self.assertEqual(api.process_id.call_args_list, [call(inner), call(wrapper)] * 2)
        api.style.assert_called_once_with(wrapper)
        api.has_title.assert_called_once_with(wrapper, "ShadowPlayer")

    def test_windows_refuses_foreign_wrapper_before_reading_its_style_or_title(self):
        root, api, _inner, _wrapper = self._windows_fixture()
        api.process_id.side_effect = (os.getpid(), os.getpid() + 1)
        with self.assertRaisesRegex(windows._CheckFailure, "^WIN32_FRAME_OWNER$"):
            windows._check_win32_shell_frame(root, api=api)
        api.style.assert_not_called()
        api.has_title.assert_not_called()

    def test_windows_refuses_missing_frame_features_and_child_style(self):
        for mask, code in (
            (0x00800000, "WIN32_FRAME_CAPTION_MISSING"),
            (0x00040000, "WIN32_FRAME_RESIZE_MISSING"),
            (0x00010000, "WIN32_FRAME_MAXIMIZE_MISSING"),
            (0x00080000, "WIN32_FRAME_SYSTEM_MENU_MISSING"),
        ):
            with self.subTest(code=code):
                root, api, _inner, _wrapper = self._windows_fixture()
                api.style.return_value &= ~mask
                with self.assertRaisesRegex(windows._CheckFailure, f"^{code}$"):
                    windows._check_win32_shell_frame(root, api=api)
        root, api, _inner, _wrapper = self._windows_fixture()
        api.style.return_value |= 0x40000000
        with self.assertRaisesRegex(windows._CheckFailure, "^WIN32_FRAME_IS_CHILD$"):
            windows._check_win32_shell_frame(root, api=api)

    def test_windows_refuses_wrong_title_or_changed_wrapper(self):
        root, api, _inner, wrapper = self._windows_fixture()
        api.has_title.return_value = False
        with self.assertRaisesRegex(windows._CheckFailure, "^WIN32_FRAME_TITLE_MISMATCH$"):
            windows._check_win32_shell_frame(root, api=api)
        api.has_title.return_value = True
        api.top_level.side_effect = (wrapper, wrapper + 1)
        with self.assertRaisesRegex(windows._CheckFailure, "^WIN32_FRAME_IDENTITY_CHANGED$"):
            windows._check_win32_shell_frame(root, api=api)

    def test_windows_style_accepts_zero_only_when_last_error_is_clear(self):
        api = windows._Win32ShellFrameApi.__new__(windows._Win32ShellFrameApi)
        api._ct = SimpleNamespace(set_last_error=Mock(), get_last_error=Mock(side_effect=(0, 5)))
        api._native = SimpleNamespace(GetWindowLongPtrW=Mock(return_value=0))
        self.assertEqual(api.style(42), 0)
        with self.assertRaises(OSError):
            api.style(42)
        self.assertEqual(api._ct.set_last_error.call_args_list, [call(0), call(0)])
        self.assertEqual(api._native.GetWindowLongPtrW.call_args_list, [call(42, -16), call(42, -16)])

    def test_openbox_accepts_missing_bounds_and_rejects_each_locked_axis(self):
        minimum, maximum, base = (1 << 4), (1 << 5), (1 << 8)
        for flags in (0, minimum, maximum, minimum | maximum):
            with self.subTest(flags=flags):
                linux._check_openbox_size_limits((flags, 0, 0, 0, 0, 320, 240, 640, 480))
        for flags, low, high, code in (
            (minimum | maximum, (320, 240), (320, 480), "OPENBOX_FRAME_WIDTH_LOCKED"),
            (minimum | maximum, (320, 240), (640, 240), "OPENBOX_FRAME_HEIGHT_LOCKED"),
            (base | maximum, (0, 0), (320, 480), "OPENBOX_FRAME_WIDTH_LOCKED"),
        ):
            with self.subTest(flags=flags, code=code):
                words = (flags, 0, 0, 0, 0, *low, *high, 0, 0, 0, 0, 0, 0, 320, 240, 0)
                with self.assertRaisesRegex(linux._CheckFailure, f"^{code}$"):
                    linux._check_openbox_size_limits(words)
        with self.assertRaisesRegex(linux._CheckFailure, "^OPENBOX_FRAME_HINTS_INVALID$"):
            linux._check_openbox_size_limits((maximum,))

    def test_openbox_reads_only_the_verified_client_and_allows_no_hints(self):
        root = Mock()
        root.winfo_id.return_value = 47
        window = SimpleNamespace(get_property=Mock(return_value=None))
        client = SimpleNamespace(
            _registered_application_windows={47},
            _application_window_is_current=Mock(return_value=True),
            _window=Mock(return_value=window),
            _Xatom=SimpleNamespace(WM_NORMAL_HINTS=40, WM_SIZE_HINTS=41),
        )
        api = SimpleNamespace(_get_client=Mock(return_value=client))
        linux._check_openbox_shell_frame(root, api, 47, 47)
        client._window.assert_called_once_with(47)
        window.get_property.assert_called_once_with(40, 41, 0, 18)
        self.assertEqual(client._application_window_is_current.call_args_list, [call(47), call(47)])

        with self.assertRaisesRegex(linux._CheckFailure, "^OPENBOX_FRAME_IDENTITY_INVALID$"):
            linux._check_openbox_shell_frame(root, api, 47, 99)
        client._window.assert_called_once_with(47)
        window.get_property.assert_called_once_with(40, 41, 0, 18)


if __name__ == "__main__":
    unittest.main()
