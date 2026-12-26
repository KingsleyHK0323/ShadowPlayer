"""Offline checks for the bound first-party Practice capture path."""

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import scope_preview as scope
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry
from shadowplayer_worker.practice.practice_host import (
    PracticeHost, PRACTICE_CLIENT_SIZE, PRACTICE_WINDOW_CLASS, PRACTICE_WINDOW_TITLE,
)


class OwnedPracticeCaptureTests(unittest.TestCase):
    def setUp(self):
        bounds = (0, 0, 1920, 1080)
        geometry = make_window_geometry(
            client_size=PRACTICE_CLIENT_SIZE, client_origin=(100, 100),
            client_end=(580, 400), dpi=96, monitor_handle=7,
            monitor_bounds=bounds, topology=(MonitorGeometry(7, bounds, True),),
        )
        self.target = scope.Target(
            11, 22, 33, PRACTICE_WINDOW_TITLE, PRACTICE_WINDOW_CLASS,
            PRACTICE_CLIENT_SIZE, geometry,
        )
        self.host = PracticeHost("0" * 32, "dry", 0)
        self.host._hwnd, self.host._pid = 11, 22
        self.host._process = SimpleNamespace(poll=lambda: None)
        self.api = scope.Windows.__new__(scope.Windows)
        self.api.SetThreadDpiAwarenessContext = None
        self.api.identify = Mock(return_value=self.target)
        self.api._render = Mock(side_effect=lambda *_args, **_kwargs: Image.new(
            "RGB", PRACTICE_CLIENT_SIZE, (12, 34, 56),
        ))
        self.dpi = patch.object(scope, "thread_dpi_awareness_context",
                                return_value=nullcontext(True))
        self.dpi.start()
        self.addCleanup(self.dpi.stop)

    def capture(self, **kwargs):
        return scope.capture_owned_practice_frame(
            self.api, self.host, self.target, is_current=kwargs.pop("is_current", lambda: True),
            **kwargs,
        )

    def test_bound_child_uses_one_client_only_render_and_standard_mask(self):
        with self.capture(source_rect=(4, 2, 476, 298), masks=((0, 0, 2, 2),)) as frame:
            self.assertEqual(frame.size, (472, 296))
            self.assertEqual(frame.getpixel((0, 0)), (0, 0, 0))
            self.assertEqual(frame.getpixel((2, 2)), (12, 34, 56))
        self.api._render.assert_called_once_with(11, PRACTICE_CLIENT_SIZE, flags=1)

    def test_general_render_keeps_default_flags(self):
        with self.api.render(11, PRACTICE_CLIENT_SIZE):
            pass
        self.api._render.assert_called_once_with(11, PRACTICE_CLIENT_SIZE)

    def test_wrong_host_or_revoked_binding_never_renders(self):
        self.host._pid = 23
        with self.assertRaises(ValueError):
            self.capture()
        self.host._pid = 22
        with self.assertRaises(ValueError):
            self.capture(is_current=lambda: False)
        self.api._render.assert_not_called()

    def test_changed_identity_or_geometry_never_renders(self):
        from dataclasses import replace

        for current in (replace(self.target, pid=23), replace(self.target, geometry=None)):
            with self.subTest(current=current):
                self.api.identify.return_value = current
                with self.assertRaises(ValueError):
                    self.capture()
        self.api._render.assert_not_called()

    def test_revocation_after_render_closes_frame_without_retry(self):
        image = Image.new("RGB", PRACTICE_CLIENT_SIZE)
        def render(*_args, **_kwargs):
            active[0] = False
            return image

        active = [True]
        self.api._render.side_effect = render
        with self.assertRaises(ValueError):
            self.capture(is_current=lambda: active[0])
        self.api._render.assert_called_once()
        with self.assertRaises(ValueError):
            image.getpixel((0, 0))

    def test_linux_uses_its_native_render_once(self):
        from shadowplayer_worker.devices.linux_windows import LinuxWindows

        api = LinuxWindows.__new__(LinuxWindows)
        api.identify = Mock(return_value=self.target)
        api.render = Mock(return_value=Image.new("RGB", PRACTICE_CLIENT_SIZE))
        with scope._capture_practice_frame_for_platform(
                "linux", api, self.host, self.target, is_current=lambda: True) as frame:
            self.assertEqual(frame.size, PRACTICE_CLIENT_SIZE)
        api.render.assert_called_once_with(self.target.handle, self.target.size)
        self.api._render.assert_not_called()

    def test_linux_revocation_closes_frame_and_never_retries(self):
        from shadowplayer_worker.devices.linux_windows import LinuxWindows

        api = LinuxWindows.__new__(LinuxWindows)
        api.identify = Mock(return_value=self.target)
        image = Image.new("RGB", PRACTICE_CLIENT_SIZE)
        active = [True]

        def render(*_args):
            active[0] = False
            return image

        api.render = Mock(side_effect=render)
        with self.assertRaises(ValueError):
            scope._capture_practice_frame_for_platform(
                "linux", api, self.host, self.target, is_current=lambda: active[0],
            )
        api.render.assert_called_once_with(self.target.handle, self.target.size)
        with self.assertRaises(ValueError):
            image.getpixel((0, 0))

    def test_windows_failure_and_mismatched_backend_never_fall_back(self):
        self.api._render.side_effect = OSError("synthetic failure")
        with self.assertRaises(OSError):
            scope._capture_practice_frame_for_platform(
                "win32", self.api, self.host, self.target, is_current=lambda: True,
            )
        self.api._render.assert_called_once_with(11, PRACTICE_CLIENT_SIZE, flags=1)
        with self.assertRaises(ValueError):
            scope._capture_practice_frame_for_platform(
                "linux", self.api, self.host, self.target, is_current=lambda: True,
            )
        self.api._render.assert_called_once_with(11, PRACTICE_CLIENT_SIZE, flags=1)

    def test_stopped_child_and_failed_render_do_not_fall_back(self):
        self.host._closed.set()
        with self.assertRaises(ValueError):
            self.capture()
        self.api._render.assert_not_called()
        self.host._closed.clear()
        self.api._render.side_effect = OSError("synthetic failure")
        with self.assertRaises(OSError):
            self.capture()
        self.api._render.assert_called_once()


# OpenAI-Codex_SourceCode04

if __name__ == "__main__":
    unittest.main()
