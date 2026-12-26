"""One-shot display selection and capture checks. OpenAI-Codex."""

from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.perception import region_preview
from shadowplayer_worker.devices.window_geometry import (
    DisplayGeometry, MonitorGeometry, make_display_geometry, same_display_geometry,
)


class FakeImage:
    def __init__(self, size):
        self.size = size
        self.closed = 0

    def close(self):
        self.closed += 1


class FakeRoot:
    def __init__(self):
        self.withdraw_count = 0
        self.deiconify_count = 0

    def withdraw(self):
        self.withdraw_count += 1

    def deiconify(self):
        self.deiconify_count += 1


class FakeOverlay:
    def __init__(self, root):
        self.root = root
        self.bindings = {}
        self.geometry_value = ""
        self.destroy_count = 0
        self.withdraw_count = 0
        self.wait_error = None

    def overrideredirect(self, _value):
        return None

    def attributes(self, *_args):
        return None

    def geometry(self, value):
        self.geometry_value = value

    def lift(self):
        return None

    def wait_visibility(self):
        if self.wait_error:
            raise self.wait_error

    def winfo_id(self):
        return 7001

    def bind(self, name, callback):
        self.bindings[name] = callback

    def unbind(self, name):
        self.bindings.pop(name, None)

    def withdraw(self):
        self.withdraw_count += 1

    def destroy(self):
        self.destroy_count += 1

    def protocol(self, _name, callback):
        self.close_callback = callback


class FakeCanvas:
    def __init__(self, overlay):
        self.overlay = overlay
        self.bindings = {}
        self.focus = True
        self.focus_error = None
        self.width_error = None

    def pack(self, **_kwargs):
        return None

    def create_text(self, *_args, **_kwargs):
        return None

    def create_rectangle(self, *_args, **_kwargs):
        return None

    def delete(self, *_args):
        return None

    def bind(self, name, callback):
        self.bindings[name] = callback

    def focus_force(self):
        return None

    def focus_get(self):
        if self.focus_error:
            raise self.focus_error
        return self if self.focus else object()

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0

    def winfo_width(self):
        if self.width_error:
            raise self.width_error
        return 100

    def winfo_height(self):
        return 80


class FakeTk:
    def __init__(self):
        self.overlay = None
        self.panel = None

    def Toplevel(self, root):
        self.overlay = FakeOverlay(root)
        return self.overlay

    def Canvas(self, overlay, **_kwargs):
        self.panel = FakeCanvas(overlay)
        return self.panel


class FakeDisplayApi:
    def __init__(self, *, flush=0):
        self.geometry = make_display_geometry(
            (100, 80), 96, (MonitorGeometry(1, (0, 0, 100, 80), True),),
        )
        self.geometry_values = []
        self.flush_result = flush
        self.flush_calls = 0
        self.primary_size_calls = 0
        self.capture_calls = 0

    def primary_size(self):
        self.primary_size_calls += 1
        return (100, 80)

    def display_geometry(self, _hwnd):
        if self.geometry_values:
            value = self.geometry_values.pop(0)
            if isinstance(value, Exception):
                raise value
            return value
        return self.geometry

    @staticmethod
    def same_display_geometry(first, second):
        return same_display_geometry(first, second)

    def DwmFlush(self):
        self.flush_calls += 1
        if isinstance(self.flush_result, Exception):
            raise self.flush_result
        return self.flush_result


class FakeCaptureApi(FakeDisplayApi):
    def __init__(self, geometry_values=()):
        super().__init__()
        self.geometry_values = list(geometry_values)
        self.calls = []
        self.GetSystemMetrics = lambda index: (100, 80)[index]
        self.GetDC = lambda _hwnd: (self.calls.append("GetDC") or 1)
        self.ReleaseDC = lambda _hwnd, _dc: self.calls.append("ReleaseDC") or 1
        self.CreateCompatibleDC = lambda _dc: (self.calls.append("CreateCompatibleDC") or 2)
        self.CreateDIBSection = self._create_bitmap
        self.SelectObject = self._select_object
        self.DeleteObject = lambda _bitmap: self.calls.append("DeleteObject") or True
        self.DeleteDC = lambda _dc: self.calls.append("DeleteDC") or True
        self.BitBlt = lambda *_args: (self.calls.append("BitBlt") or True)
        self.GdiFlush = lambda: (self.calls.append("GdiFlush") or True)
        self.select_results = [4, 5]

    def _create_bitmap(self, _dc, _header, _usage, pixel_pointer, _section, _offset):
        self.calls.append("CreateDIBSection")
        import ctypes as ct
        ct.cast(pixel_pointer, ct.POINTER(ct.c_void_p)).contents.value = 9000
        return 3

    def _select_object(self, _dc, _object):
        self.calls.append("SelectObject")
        return self.select_results.pop(0)


class RegionTests(unittest.TestCase):
    def setUp(self):
        self.root = FakeRoot()
        self.api = FakeDisplayApi()
        self.tk = FakeTk()
        self.status = SimpleNamespace(values=[], set=lambda value: self.status.values.append(value))
        self.receive_calls = []
        self.receive = lambda image, area, token: (
            self.receive_calls.append((image, area, token)) or True
        )
        self.tk_patch = patch.dict(sys.modules, {"tkinter": self.tk})
        self.tk_patch.start()
        self.addCleanup(self.tk_patch.stop)

    def select(self, **kwargs):
        return region_preview.select_region(
            self.root, self.api, self.receive, self.status, **kwargs,
        )

    def choose_reverse_area(self):
        self.tk.panel.bindings["<ButtonPress-1>"](SimpleNamespace(x=80, y=60))
        self.tk.panel.bindings["<ButtonRelease-1>"](SimpleNamespace(x=10, y=10))
        return self.tk.overlay.bindings["<Return>"]

    def test_reverse_drag_and_repeated_confirmation_deliver_once(self):
        image = FakeImage((70, 50))
        with patch.object(region_preview, "capture", return_value=image) as capture:
            self.select()
            confirm = self.choose_reverse_area()
            confirm()
            confirm()

        self.assertEqual(capture.call_count, 1)
        self.assertEqual(self.receive_calls[0][1], (10, 10, 80, 60))
        self.assertIs(self.receive_calls[0][0], image)
        self.assertEqual(image.closed, 0)
        self.assertEqual(self.root.deiconify_count, 1)
        self.assertEqual(self.tk.overlay.destroy_count, 1)

    def test_cancel_invalidates_queued_confirmation_without_capture(self):
        with patch.object(region_preview, "capture") as capture:
            self.select()
            confirm = self.choose_reverse_area()
            self.tk.overlay.bindings["<Escape>"]()
            confirm()

        capture.assert_not_called()
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)
        self.assertEqual(self.tk.overlay.destroy_count, 1)

    def test_focus_out_cancels_and_focus_elsewhere_does_not_confirm(self):
        with patch.object(region_preview, "capture") as capture:
            self.select()
            confirm = self.choose_reverse_area()
            self.tk.panel.focus = False
            confirm()
            self.assertEqual(self.root.deiconify_count, 0)
            self.tk.overlay.bindings["<FocusOut>"]()
            confirm()

        capture.assert_not_called()
        self.assertEqual(self.root.deiconify_count, 1)
        self.assertEqual(self.receive_calls, [])

    def test_dwm_flush_failure_rejects_before_capture(self):
        self.api.flush_result = 1
        with patch.object(region_preview, "capture") as capture:
            self.select()
            self.choose_reverse_area()()

        capture.assert_not_called()
        self.assertEqual(self.api.flush_calls, 1)
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)

    def test_non_integer_dwm_flush_result_is_rejected(self):
        self.api.flush_result = False
        with patch.object(region_preview, "capture") as capture:
            self.select()
            self.choose_reverse_area()()
        capture.assert_not_called()
        self.assertEqual(self.receive_calls, [])

    def test_geometry_change_before_confirm_rejects_without_capture(self):
        changed = make_display_geometry(
            (101, 80), 96, (MonitorGeometry(1, (0, 0, 101, 80), True),),
        )
        self.api.geometry_values = [self.api.geometry, self.api.geometry, changed]
        with patch.object(region_preview, "capture") as capture:
            self.select()
            self.choose_reverse_area()()
        capture.assert_not_called()
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)

    def test_expected_primary_size_is_checked_before_opening_overlay(self):
        with patch.object(region_preview, "capture") as capture:
            self.select(expected_primary_size=(99, 80))
        capture.assert_not_called()
        self.assertEqual(self.api.primary_size_calls, 1)
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)
        self.assertEqual(self.tk.overlay.destroy_count, 1)

    def test_geometry_change_after_capture_closes_untransferred_image(self):
        changed = make_display_geometry(
            (100, 81), 96, (MonitorGeometry(1, (0, 0, 100, 81), True),),
        )
        image = FakeImage((70, 50))
        self.api.geometry_values = [self.api.geometry] * 5 + [changed]

        def capture(*_args, **_kwargs):
            return image

        with patch.object(region_preview, "capture", side_effect=capture):
            self.select()
            self.choose_reverse_area()()

        self.assertEqual(image.closed, 1)
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)

    def test_rejected_or_raising_receiver_closes_image_once(self):
        for result in (False, RuntimeError("synthetic receiver failure")):
            image = FakeImage((70, 50))
            self.receive = lambda *_args, value=result: (
                (_ for _ in ()).throw(value) if isinstance(value, Exception) else value
            )
            self.root = FakeRoot()
            self.api = FakeDisplayApi()
            original_tk = sys.modules["tkinter"]
            self.tk = FakeTk()
            with patch.dict(sys.modules, {"tkinter": self.tk}):
                with patch.object(region_preview, "capture", return_value=image):
                    self.select()
                    self.choose_reverse_area()()
            self.assertIs(sys.modules["tkinter"], original_tk)
            self.assertEqual(image.closed, 1)
            self.assertEqual(self.root.deiconify_count, 1)

    def test_focus_query_error_finishes_and_restores_once(self):
        with patch.object(region_preview, "capture") as capture:
            self.select()
            confirm = self.choose_reverse_area()
            self.tk.panel.focus_error = RuntimeError("synthetic Tk failure")
            confirm()
        capture.assert_not_called()
        self.assertEqual(self.tk.overlay.destroy_count, 1)
        self.assertEqual(self.root.deiconify_count, 1)

    def test_geometry_widget_error_finishes_and_restores_once(self):
        with patch.object(region_preview, "capture") as capture:
            self.select()
            confirm = self.choose_reverse_area()
            self.tk.panel.width_error = RuntimeError("synthetic Tk failure")
            confirm()
        capture.assert_not_called()
        self.assertEqual(self.tk.overlay.destroy_count, 1)
        self.assertEqual(self.root.deiconify_count, 1)

    def test_visibility_error_destroys_overlay_and_restores_once(self):
        overlays = []

        def failing_overlay(root):
            overlay = _VisibilityFailureOverlay(root)
            overlays.append(overlay)
            self.tk.overlay = overlay
            return overlay

        self.tk.Toplevel = failing_overlay
        self.select()
        self.assertEqual(self.root.deiconify_count, 1)
        self.assertEqual(overlays[0].destroy_count, 1)

    def test_stale_token_rejects_and_does_not_notify_success(self):
        current = [True]
        with patch.object(region_preview, "capture") as capture:
            self.select(selection_token=object(), is_current=lambda _token: current[0])
            confirm = self.choose_reverse_area()
            current[0] = False
            confirm()
        capture.assert_not_called()
        self.assertEqual(self.receive_calls, [])
        self.assertEqual(self.root.deiconify_count, 1)

    def test_capture_uses_geometry_pre_and_post_checks(self):
        api = FakeCaptureApi([self.api.geometry] * 3)
        image = FakeImage((20, 10))
        with patch("PIL.Image.frombytes", return_value=image), patch.object(
                region_preview.ct, "string_at", return_value=bytes(20 * 10 * 4)):
            result = region_preview.capture(
                (5, 6, 25, 16), (100, 80), api,
                expected_geometry=self.api.geometry, dpi_window=7001,
            )
        self.assertIs(result, image)
        self.assertEqual(api.calls.count("BitBlt"), 1)
        self.assertEqual(api.calls.count("ReleaseDC"), 1)

    def test_capture_geometry_change_after_pixels_closes_image(self):
        changed = make_display_geometry(
            (100, 80), 120, (MonitorGeometry(2, (0, 0, 100, 80), True),),
        )
        api = FakeCaptureApi([self.api.geometry, self.api.geometry, changed])
        image = FakeImage((20, 10))
        with patch("PIL.Image.frombytes", return_value=image), patch.object(
                region_preview.ct, "string_at", return_value=bytes(20 * 10 * 4)):
            with self.assertRaisesRegex(ValueError, "changed during capture"):
                region_preview.capture(
                    (5, 6, 25, 16), (100, 80), api,
                    expected_geometry=self.api.geometry, dpi_window=7001,
                )
        self.assertEqual(image.closed, 1)
        self.assertEqual(api.calls.count("ReleaseDC"), 1)

    def test_capture_stops_before_blit_when_geometry_is_unknown(self):
        api = FakeCaptureApi([None])
        with self.assertRaisesRegex(ValueError, "geometry changed"):
            region_preview.capture(
                (5, 6, 25, 16), (100, 80), api,
                expected_geometry=self.api.geometry, dpi_window=7001,
            )
        self.assertNotIn("BitBlt", api.calls)
        self.assertNotIn("GetDC", api.calls)


class FakeLinuxRegionApi(FakeDisplayApi):
    is_x11_capture_backend = True

    def __init__(self):
        super().__init__()
        self.available = True
        self.origin = (0, 0)
        self.region_calls = []
        self.region_image = FakeImage((70, 50))

    def region_available(self):
        return self.available

    def primary_root_origin(self):
        return self.origin

    def capture_region(self, box):
        self.region_calls.append(box)
        return self.region_image


class LinuxRegionTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeLinuxRegionApi()
        self.tk = FakeTk()

    def test_linux_capture_passes_only_the_exact_primary_local_rectangle(self):
        self.api.region_image = FakeImage((20, 10))
        result = region_preview.capture(
            (5, 6, 25, 16), (100, 80), self.api,
            expected_geometry=self.api.geometry, dpi_window=7001,
        )
        self.assertIs(result, self.api.region_image)
        self.assertEqual(result.size, (20, 10))
        self.assertEqual(self.api.region_calls, [(5, 6, 25, 16)])
        self.assertEqual(self.api.flush_calls, 0)

    def test_linux_capture_rejects_unavailable_or_wrong_sized_result(self):
        self.api.available = False
        with self.assertRaisesRegex(PermissionError, "unavailable"):
            region_preview.capture(
                (5, 6, 25, 16), (100, 80), self.api,
                expected_geometry=self.api.geometry, dpi_window=7001,
            )
        self.assertEqual(self.api.region_calls, [])

        self.api.available = True
        wrong = FakeImage((19, 10))
        self.api.capture_region = lambda _box: wrong
        with self.assertRaisesRegex(ValueError, "changed during capture"):
            region_preview.capture(
                (5, 6, 25, 16), (100, 80), self.api,
                expected_geometry=self.api.geometry, dpi_window=7001,
            )
        self.assertEqual(wrong.closed, 1)

    def test_linux_region_selector_uses_primary_origin_and_skips_dwm_flush(self):
        image = self.api.region_image
        with patch.dict(sys.modules, {"tkinter": self.tk}):
            with patch.object(region_preview, "capture", wraps=region_preview.capture) as capture:
                region_preview.select_region(
                    FakeRoot(), self.api,
                    lambda received, area, _token: received is image and area == (10, 10, 80, 60),
                    SimpleNamespace(set=lambda _value: None),
                )
                confirm = self.tk_confirm_for_linux()
                confirm()

        capture.assert_called_once()
        self.assertEqual(self.api.region_calls, [(10, 10, 80, 60)])
        self.assertEqual(self.api.flush_calls, 0)

    def tk_confirm_for_linux(self):
        overlay = sys.modules["tkinter"].overlay
        panel = sys.modules["tkinter"].panel
        panel.bindings["<ButtonPress-1>"](SimpleNamespace(x=80, y=60))
        panel.bindings["<ButtonRelease-1>"](SimpleNamespace(x=10, y=10))
        return overlay.bindings["<Return>"]

    def test_linux_selector_fails_before_opening_overlay_when_unavailable(self):
        self.api.available = False
        root = FakeRoot()
        finished = []
        tk = FakeTk()
        with patch.dict(sys.modules, {"tkinter": tk}):
            result = region_preview.select_region(
                root, self.api, lambda *_args: True, SimpleNamespace(set=lambda _value: None),
                on_finished=lambda token, success, message: finished.append(
                    (token, success, message),
                ),
            )
        self.assertIsNone(result)
        self.assertIsNone(tk.overlay)
        self.assertEqual(root.deiconify_count, 0)
        self.assertEqual(len(finished), 1)
        self.assertFalse(finished[0][1])


class _VisibilityFailureOverlay(FakeOverlay):
    def wait_visibility(self):
        raise RuntimeError("synthetic visibility failure")


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# OpenAI-Codex_LinuxCapture
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode04
