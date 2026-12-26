"""Exercise verified desktop geometry with synthetic Tk and Win32 adapters."""
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_SourceCode04

import ctypes
import os
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, call, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import window_placement as placement  # noqa: E402


def fake_root(rect, *, mapped=1, hwnd=317):
    left, top, right, bottom = rect
    return Mock(
        winfo_ismapped=Mock(return_value=mapped),
        winfo_rootx=Mock(return_value=left), winfo_rooty=Mock(return_value=top),
        winfo_width=Mock(return_value=right - left), winfo_height=Mock(return_value=bottom - top),
        winfo_id=Mock(return_value=hwnd),
    )


class WorkAreaGeometryTests(unittest.TestCase):
    def test_largest_overlap_and_half_open_center_tie_use_the_correct_monitor(self):
        left = (-1920, 0, 0, 1040)
        right = (0, 40, 1920, 1080)
        areas = (right, left)
        self.assertEqual(placement.choose_work_area((-500, 100, 100, 700), areas), left)
        self.assertEqual(placement.choose_work_area((-200, 100, 200, 700), areas), right)
        left_short = (-1920, 0, 0, 220)
        right_short = (0, 0, 1920, 100)
        self.assertEqual(
            placement.choose_work_area((-200, 0, 400, 300), (right_short, left_short)),
            left_short,
        )

    def test_negative_left_and_upper_areas_center_in_the_reserved_work_rectangle(self):
        left = (-1920, 40, 0, 1080)
        above = (0, -1080, 1920, -40)
        self.assertEqual(
            placement.center_in_work_area(left, (1024, 820)),
            placement.WindowPlacement(-1472, 150, 1024, 820),
        )
        self.assertEqual(
            placement.center_in_work_area(above, (1024, 820)),
            placement.WindowPlacement(448, -970, 1024, 820),
        )

    def test_fit_preserves_clearance_and_falls_back_when_minimum_cannot_fit(self):
        self.assertIsNone(placement.center_in_work_area((0, 0, 320, 320), (1024, 820)))
        self.assertIsNone(placement.center_in_work_area((0, 0, 359, 380), (1024, 820)))
        self.assertIsNone(placement.center_in_work_area((0, 0, 360, 379), (1024, 820)))
        self.assertEqual(
            placement.center_in_work_area((40, 0, 400, 380), (1024, 820)),
            placement.WindowPlacement(60, 30, 320, 320),
        )
        self.assertEqual(
            placement.center_in_work_area((40, 0, 840, 600), (1200, 900)),
            placement.WindowPlacement(60, 30, 760, 540),
        )

    def test_unrelated_or_malformed_work_areas_cannot_supply_placement(self):
        client = (0, 0, 800, 600)
        self.assertIsNone(placement.choose_work_area(client, ()))
        self.assertIsNone(placement.choose_work_area(client, ((800, 0, 1600, 600),)))
        self.assertIsNone(placement.choose_work_area(client, ((0, 0, 800, False), client)))
        self.assertIsNone(placement.choose_work_area((0, 0, 1 << 32, 600), (client,)))
        self.assertIsNone(placement.center_in_work_area(client, (700, 640.0)))
        self.assertIsNone(placement.center_in_work_area(client, (700, 640), minimum_size=(0, 320)))

    def test_positive_geometry_does_not_need_tk_platform_calls(self):
        root = fake_root((0, 0, 800, 600))
        self.assertEqual(placement.tk_geometry(placement.WindowPlacement(0, 40, 720, 500), root=root),
                         "720x500+0+40")
        self.assertIsNone(placement.tk_geometry(placement.WindowPlacement(True, 40, 720, 500), root=root))
        root.tk.call.assert_not_called()

    def test_verified_win32_tk_86_gets_signed_absolute_offsets(self):
        root = fake_root((100, 100, 900, 700))
        for coordinates, area, expected in (
            ((-1150, 40), (-1920, 0, 0, 1080), "900x600+-1150+40"),
            ((40, -750), (0, -1080, 1920, 0), "900x600+40+-750"),
            ((-1150, -750), (-1920, -1080, 0, 0), "900x600+-1150+-750"),
        ):
            with self.subTest(coordinates=coordinates), patch.object(placement.sys, "platform", "win32"):
                root.tk.call.side_effect = ("win32", "8.6.15")
                geometry = placement.WindowPlacement(*coordinates, 900, 600)
                self.assertEqual(placement.tk_geometry(geometry, root=root, verified_windows_area=area), expected)

    def test_negative_geometry_requires_verified_area_and_known_tk_version(self):
        root = fake_root((0, 0, 800, 600))
        geometry = placement.WindowPlacement(-1150, 40, 900, 600)
        area = (-1920, 0, 0, 1080)
        with patch.object(placement.sys, "platform", "win32"):
            self.assertIsNone(placement.tk_geometry(geometry, root=root))
            self.assertIsNone(placement.tk_geometry(geometry, root=root, verified_windows_area=(-900, 0, 0, 1080)))
            root.tk.call.assert_not_called()
            for system, version in (("x11", "8.6.15"), ("win32", "9.0.1"), ("win32", "8.6b1")):
                with self.subTest(system=system, version=version):
                    root.tk.call.side_effect = (system, version)
                    self.assertIsNone(placement.tk_geometry(geometry, root=root, verified_windows_area=area))
            root.tk.call.side_effect = RuntimeError("synthetic Tcl failure")
            self.assertIsNone(placement.tk_geometry(geometry, root=root, verified_windows_area=area))
        root.tk.call.reset_mock()
        with patch.object(placement.sys, "platform", "linux"):
            self.assertIsNone(placement.tk_geometry(geometry, root=root, verified_windows_area=area))
            root.tk.call.assert_not_called()


class WindowsWorkAreaTests(unittest.TestCase):
    def test_unmapped_or_unsettled_root_does_not_load_native_code(self):
        reader = Mock()
        unmapped = fake_root((0, 0, 800, 600), mapped=0)
        unsettled = fake_root((0, 0, 1, 1))
        for root in (unmapped, unsettled):
            self.assertIsNone(placement.tk_client_rect(root))
            self.assertIsNone(placement.windows_work_area(root, api=reader))
            root.winfo_id.assert_not_called()
        reader.read.assert_not_called()

    def test_selector_is_lazy_and_uses_toolkit_client_snapshot_for_negative_monitor(self):
        client = (-1750, -920, -975, -340)
        monitor = (-1920, -1080, 0, 0)
        work = (-1870, -1030, 0, 0)
        root = fake_root(client)
        reader = Mock()
        reader.read.return_value = (client, monitor, work)
        with patch.object(placement.sys, "platform", "linux"), patch.object(
            placement, "_Win32WorkAreaApi",
        ) as factory:
            self.assertIsNone(placement.windows_work_area(root))
            factory.assert_not_called()
            root.winfo_id.assert_not_called()
            self.assertEqual(placement.tk_client_rect(root), client)
            self.assertEqual(placement.windows_work_area(root, api=reader), work)
        reader.read.assert_called_once_with(317)

    def test_mismatched_or_moving_client_and_invalid_monitor_info_use_fallback(self):
        client = (100, 80, 900, 680)
        monitor = (0, 0, 1920, 1080)
        valid_work = (0, 0, 1920, 1040)
        reader = Mock()
        for result in (
            ((100, 80, 1300, 980), monitor, valid_work),
            ((101, 80, 901, 680), monitor, valid_work),
            (client, monitor, (-1, 0, 1920, 1040)),
            (client, (1920, 0, 3840, 1080), (1920, 0, 3840, 1040)),
            (client, monitor, (0, 0, 0, 1040)),
            None,
        ):
            with self.subTest(result=result):
                reader.read.return_value = result
                self.assertIsNone(placement.windows_work_area(fake_root(client), api=reader))

        reader.read.return_value = (client, monitor, valid_work)
        moving = fake_root(client)
        moving.winfo_rootx.side_effect = (100, 140)
        self.assertIsNone(placement.windows_work_area(moving, api=reader))
        replacement = fake_root(client)
        replacement.winfo_id.side_effect = (317, 321)
        self.assertIsNone(placement.windows_work_area(replacement, api=reader))

    @staticmethod
    def native_reader():
        user32 = Mock()

        def owner(_hwnd, address):
            address._obj.value = os.getpid()
            return 81

        def client(_hwnd, address):
            address._obj.right, address._obj.bottom = 800, 600
            return 1

        def to_screen(_hwnd, address):
            address._obj.x -= 1700
            address._obj.y += 80
            return 1

        def monitor_info(_monitor, address):
            info = address._obj
            info.monitor.left, info.monitor.right, info.monitor.bottom = -1920, 0, 1080
            info.work.left, info.work.right, info.work.bottom = -1880, 0, 1040
            return 1

        user32.GetWindowThreadProcessId.side_effect = owner
        user32.GetThreadDpiAwarenessContext.return_value = 41
        user32.GetWindowDpiAwarenessContext.return_value = 42
        user32.GetAwarenessFromDpiAwarenessContext.return_value = 2
        user32.GetClientRect.side_effect = client
        user32.ClientToScreen.side_effect = to_screen
        user32.MonitorFromWindow.return_value = 25
        user32.GetMonitorInfoW.side_effect = monitor_info
        return user32, placement._Win32WorkAreaApi(user32)

    def test_native_api_uses_only_selected_hwnd_and_correct_monitor_structure(self):
        user32, reader = self.native_reader()
        self.assertEqual(
            placement.windows_work_area(fake_root((-1700, 80, -900, 680)), api=reader),
            (-1880, 0, 0, 1040),
        )
        self.assertEqual(user32.MonitorFromWindow.call_args_list, [call(317, 2), call(317, 2)])
        self.assertEqual(user32.GetWindowDpiAwarenessContext.call_args, call(317))
        self.assertEqual(user32.ClientToScreen.call_count, 2)
        self.assertTrue(all(args.args[0] == 317 for args in user32.ClientToScreen.call_args_list))
        self.assertEqual(user32.GetMonitorInfoW.argtypes, [
            ctypes.c_void_p, ctypes.POINTER(reader._monitor_info_type),
        ])
        self.assertEqual(ctypes.sizeof(reader._monitor_info_type), 40)
        monitor_handle, buffer = user32.GetMonitorInfoW.call_args.args
        self.assertEqual(monitor_handle, 25)
        self.assertEqual(buffer._obj.size, 40)

    def test_settings_frame_uses_verified_window_dpi_and_transient_style(self):
        for dpi, expected in ((96, (16, 40)), (120, (20, 50)), (144, (24, 60)), (192, (32, 80))):
            with self.subTest(dpi=dpi):
                user32, reader = self.native_reader()
                user32.GetDpiForWindow.return_value = dpi

                def adjust(rect, _style, _menu, _extended_style, _dpi):
                    frame = rect._obj
                    self.assertEqual((frame.left, frame.top, frame.right, frame.bottom), (0, 0, 320, 320))
                    side, top = expected[0] // 2, expected[1] - expected[0] // 2
                    frame.left, frame.top = -side, -top
                    frame.right, frame.bottom = 320 + side, 320 + side
                    return 1

                user32.AdjustWindowRectExForDpi.side_effect = adjust
                self.assertEqual(reader.settings_frame_size(317), expected)
                self.assertEqual(user32.GetDpiForWindow.call_args_list, [call(317), call(317)])
                user32.AdjustWindowRectExForDpi.assert_called_once()
                self.assertEqual(user32.AdjustWindowRectExForDpi.call_args.args[1:], (0x84CC0000, 0, 0, dpi))

    def test_settings_frame_rejects_unavailable_changed_or_invalid_metrics(self):
        user32, reader = self.native_reader()
        user32.GetDpiForWindow.return_value = 0
        self.assertIsNone(reader.settings_frame_size(317))
        user32.AdjustWindowRectExForDpi.assert_not_called()

        user32.GetDpiForWindow.return_value = 96
        user32.AdjustWindowRectExForDpi.return_value = 0
        self.assertIsNone(reader.settings_frame_size(317))

        user32.AdjustWindowRectExForDpi.return_value = 1
        self.assertIsNone(reader.settings_frame_size(317))

        def valid_frame(rect, *_args):
            rect._obj.left, rect._obj.top = -8, -32
            rect._obj.right, rect._obj.bottom = 328, 328
            return 1

        user32.AdjustWindowRectExForDpi.side_effect = valid_frame
        user32.GetDpiForWindow.side_effect = (96, 144)
        self.assertIsNone(reader.settings_frame_size(317))

    def test_native_api_rejects_virtualized_foreign_or_changing_window(self):
        root = fake_root((-1700, 80, -900, 680))
        user32, reader = self.native_reader()
        user32.GetAwarenessFromDpiAwarenessContext.side_effect = (2, 1)
        self.assertIsNone(placement.windows_work_area(root, api=reader))
        user32.GetClientRect.assert_not_called()
        user32.MonitorFromWindow.assert_not_called()

        def foreign_owner(_hwnd, address):
            address._obj.value = os.getpid() + 1
            return 82

        user32.GetWindowThreadProcessId.side_effect = foreign_owner
        self.assertIsNone(placement.windows_work_area(root, api=reader))
        user32.GetClientRect.assert_not_called()

        user32, reader = self.native_reader()
        user32.MonitorFromWindow.side_effect = (25, 26)
        self.assertIsNone(placement.windows_work_area(root, api=reader))


class ConfigureSettingsDialogTests(unittest.TestCase):
    @staticmethod
    def dialog(width=1920, height=1080):
        return Mock(winfo_screenwidth=Mock(return_value=width), winfo_screenheight=Mock(return_value=height))

    def transient_dialog(self, root, width=1920, height=1080):
        dialog = self.dialog(width, height)
        dialog.tk = root.tk
        dialog.transient.return_value = str(root)
        return dialog

    def test_cross_monitor_windows_root_uses_its_verified_negative_work_area(self):
        client = (-400, 100, 100, 700)
        root = fake_root(client)
        root.tk.call.side_effect = ("win32", "8.6.15")
        reader = Mock()
        reader.read.return_value = (client, (-1920, 0, 0, 1080), (-1920, 40, 0, 1080))
        reader.settings_frame_size.return_value = (16, 40)
        dialog = self.transient_dialog(root)
        with patch.object(placement.sys, "platform", "win32"), patch.object(
            placement, "_Win32WorkAreaApi", return_value=reader,
        ):
            placement.configure_settings_dialog(root, dialog)
        self.assertEqual(dialog.method_calls, [call.geometry("1024x820+-1480+130"), call.minsize(320, 320)])
        reader.read.assert_called_once_with(317)
        reader.settings_frame_size.assert_called_once_with(317)

    def test_short_negative_work_area_centers_the_outer_frame_at_each_scale(self):
        work = (-640, -540, 0, 0)
        client = (-600, -500, -200, -140)
        for scale, frame, size in (
            (100, (16, 40), (584, 440)), (125, (20, 50), (580, 430)),
            (150, (24, 60), (576, 420)), (200, (32, 80), (568, 400)),
        ):
            with self.subTest(scale=scale):
                root = fake_root(client)
                root.tk.call.side_effect = ("win32", "8.6.15")
                reader = Mock()
                reader.read.return_value = (client, work, work)
                reader.settings_frame_size.return_value = frame
                dialog = self.dialog()
                with patch.object(placement.sys, "platform", "win32"), patch.object(
                    placement, "_Win32WorkAreaApi", return_value=reader,
                ):
                    placement.configure_settings_dialog(root, dialog)
                self.assertEqual(dialog.method_calls, [
                    call.geometry(f"{size[0]}x{size[1]}+-620+-510"), call.minsize(320, 320),
                ])
                reader.settings_frame_size.assert_called_once_with(317)
                self.assertEqual((size[0] + frame[0], size[1] + frame[1]), (600, 480))

    def test_frame_unavailability_root_change_or_minimum_size_uses_screen_fallback(self):
        client = (40, 40, 440, 340)
        work = (0, 0, 640, 540)
        for reason in ("unavailable", "api_error", "root_changed", "insufficient_height"):
            with self.subTest(reason=reason):
                area = (0, 0, 640, 400) if reason == "insufficient_height" else work
                root = fake_root(client)
                reader = Mock()
                reader.read.return_value = (client, area, area)
                reader.settings_frame_size.return_value = None if reason == "unavailable" else (32, 80)
                if reason == "api_error":
                    reader.settings_frame_size.side_effect = OSError("synthetic unavailable metric")
                if reason == "root_changed":
                    root.winfo_id.side_effect = (317, 317, 318)
                dialog = self.dialog()
                with patch.object(placement.sys, "platform", "win32"), patch.object(
                    placement, "_Win32WorkAreaApi", return_value=reader,
                ):
                    placement.configure_settings_dialog(root, dialog)
                reader.settings_frame_size.assert_called_once_with(317)
                self.assertEqual(dialog.method_calls, [
                    call.winfo_screenwidth(),
                    call.winfo_screenheight(),
                    call.geometry("1024x820+448+130"),
                    call.minsize(320, 320),
                ])

    def test_linux_helper_is_lazy_and_places_on_the_selected_secondary_work_area(self):
        linux_api = object()
        root = fake_root((1850, 100, 2500, 700))
        helper = ModuleType("shadowplayer_worker.app.linux_work_area")
        helper.settings_work_area = Mock(return_value=(1920, 40, 3200, 1040))
        dialog = self.dialog()
        with patch.object(placement.sys, "platform", "linux"), patch.dict(
            sys.modules, {helper.__name__: helper},
        ), patch.object(placement, "_Win32WorkAreaApi") as windows_factory:
            placement.configure_settings_dialog(root, dialog, linux_api=linux_api)
            windows_factory.assert_not_called()
        helper.settings_work_area.assert_called_once_with(root, linux_api)
        self.assertEqual(dialog.method_calls, [call.geometry("1024x820+2048+130"), call.minsize(320, 320)])

    def test_failed_linux_helper_and_absent_adapter_leave_screen_based_settings(self):
        root = fake_root((1850, 100, 2500, 700))
        helper = ModuleType("shadowplayer_worker.app.linux_work_area")
        helper.settings_work_area = Mock(side_effect=OSError("synthetic unavailable work area"))
        with patch.object(placement.sys, "platform", "linux"), patch.dict(
            sys.modules, {helper.__name__: helper},
        ):
            without_adapter = self.dialog()
            placement.configure_settings_dialog(root, without_adapter)
            helper.settings_work_area.assert_not_called()
            unavailable = self.dialog()
            placement.configure_settings_dialog(root, unavailable, linux_api=object())
        helper.settings_work_area.assert_called_once()
        for dialog in (without_adapter, unavailable):
            dialog.geometry.assert_called_once_with("1024x820+448+130")
            dialog.minsize.assert_called_once_with(320, 320)

    def test_unmapped_window_and_application_geometry_rejection_use_legacy_fallback(self):
        with patch.object(placement.sys, "platform", "win32"), patch.object(
            placement, "_Win32WorkAreaApi",
        ) as factory:
            unmapped = self.dialog()
            placement.configure_settings_dialog(fake_root((0, 0, 1, 1), mapped=0), unmapped)
            factory.assert_not_called()
            unmapped.geometry.assert_called_once_with("1024x820+448+130")
            unmapped.minsize.assert_called_once_with(320, 320)

        root = fake_root((-1700, 80, -900, 680))
        root.tk.call.side_effect = ("win32", "8.6.15")
        dialog = self.transient_dialog(root)
        dialog.geometry.side_effect = (RuntimeError("synthetic Tk rejection"), None)
        with patch.object(placement.sys, "platform", "win32"), patch.object(
            placement, "_windows_settings_work_area", return_value=((-1920, 40, 0, 1080), (16, 40)),
        ):
            placement.configure_settings_dialog(root, dialog)
        self.assertEqual(dialog.geometry.call_args_list, [
            call("1024x820+-1480+130"), call("1024x820+448+130"),
        ])
        dialog.minsize.assert_called_once_with(320, 320)

    def test_mapped_transient_keeps_position_with_the_window_manager_on_each_platform(self):
        linux_api = object()
        helper = ModuleType("shadowplayer_worker.app.linux_work_area")
        helper.settings_work_area = Mock(side_effect=OSError("synthetic unavailable work area"))
        # Both secondary-monitor owners report the same screen dimensions as the primary.
        for platform, owner_rect in (
            ("win32", (-1700, 80, -900, 680)),
            ("linux", (2050, 80, 2850, 680)),
        ):
            with self.subTest(platform=platform):
                root = fake_root(owner_rect)
                dialog = self.transient_dialog(root)
                with patch.object(placement.sys, "platform", platform), patch.object(
                    placement, "_windows_settings_work_area", return_value=None,
                ) as windows_area, patch.dict(sys.modules, {helper.__name__: helper}):
                    placement.configure_settings_dialog(root, dialog, linux_api=linux_api)
                self.assertEqual(dialog.method_calls, [
                    call.winfo_screenwidth(),
                    call.winfo_screenheight(),
                    call.transient(),
                    call.geometry("1024x820"),
                    call.minsize(320, 320),
                ])
                if platform == "win32":
                    windows_area.assert_called_once_with(root)
                else:
                    windows_area.assert_not_called()
                    helper.settings_work_area.assert_called_once_with(root, linux_api)

    def test_missing_mismatched_or_unmapped_transient_owner_uses_screen_center(self):
        for reason in ("other_owner", "no_owner", "other_interpreter", "unmapped", "query_failed"):
            with self.subTest(reason=reason):
                root = fake_root((2050, 80, 2850, 680), mapped=int(reason != "unmapped"))
                dialog = self.transient_dialog(root)
                if reason == "other_owner":
                    dialog.transient.return_value = ".other"
                elif reason == "no_owner":
                    dialog.transient.return_value = ""
                elif reason == "other_interpreter":
                    dialog.tk = object()
                elif reason == "query_failed":
                    dialog.transient.side_effect = RuntimeError("synthetic Tk rejection")
                with patch.object(placement.sys, "platform", "linux"):
                    placement.configure_settings_dialog(root, dialog)
                dialog.geometry.assert_called_once_with("1024x820+448+130")
                dialog.minsize.assert_called_once_with(320, 320)
                if reason in ("other_interpreter", "unmapped"):
                    dialog.transient.assert_not_called()
                else:
                    dialog.transient.assert_called_once_with()

    def test_tiny_transient_screen_preserves_clearance_without_forcing_position(self):
        root = fake_root((2050, 80, 2250, 260))
        with patch.object(placement.sys, "platform", "linux"):
            small = self.transient_dialog(root, 300, 280)
            placement.configure_settings_dialog(root, small)
            small.geometry.assert_called_once_with("260x220")
            small.minsize.assert_called_once_with(260, 220)

            no_clearance = self.transient_dialog(root, 26, 30)
            placement.configure_settings_dialog(root, no_clearance)
            no_clearance.transient.assert_not_called()
            no_clearance.geometry.assert_not_called()
            no_clearance.minsize.assert_not_called()

    def test_tiny_screen_uses_fitting_size_or_leaves_the_window_manager_in_control(self):
        root = fake_root((0, 0, 300, 280), mapped=0)
        with patch.object(placement.sys, "platform", "linux"):
            small = self.dialog(300, 280)
            placement.configure_settings_dialog(root, small)
            small.geometry.assert_called_once_with("260x220+20+30")
            small.minsize.assert_called_once_with(260, 220)

            no_clearance = self.dialog(26, 30)
            placement.configure_settings_dialog(root, no_clearance)
            no_clearance.geometry.assert_not_called()
            no_clearance.minsize.assert_not_called()


if __name__ == "__main__":
    unittest.main()
