"""Unit tests for the fixed-path frame-grid bridge.

OpenAI-Codex_SourceCode02
"""

import ctypes
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shadowplayer_worker.perception import frame_grid_native as native


def fake_library(*, abi_version=1, status=0, corrupt=False):
    """Provide a synthetic ABI for bridge tests without loading native code."""
    def abi():
        return abi_version

    def count(delta, delta_len, visible, visible_len, width, height,
              rows, cols, threshold, output, output_len):
        if status:
            return status
        for row in range(rows):
            for col in range(cols):
                shown = changed = intensity = 0
                for y in range(row * height // rows, (row + 1) * height // rows):
                    for x in range(col * width // cols, (col + 1) * width // cols):
                        index = y * width + x
                        if visible[index] == 255:
                            shown += 1
                            changed += delta[index] > threshold
                            intensity += delta[index]
                index = (row * cols + col) * 3
                output[index:index + 3] = (shown, changed, intensity)
        if corrupt:
            output[0] = width * height + 1
        return 0

    return type("FakeLibrary", (), {
        "sp_grid_abi_v1": staticmethod(abi),
        "sp_grid_count_v1": staticmethod(count),
    })()


class FrameGridNativeTests(unittest.TestCase):
    def setUp(self):
        native._load_bound.cache_clear()
        self.addCleanup(native._load_bound.cache_clear)

    def test_inputs_borrow_bytes_only_during_native_call(self):
        delta = bytes((0, 255, 10, 128))
        visible = bytes((255, 0, 255, 255))
        bytes_address = ctypes.PYFUNCTYPE(ctypes.c_void_p, ctypes.py_object)(
            ("PyBytes_AsString", ctypes.pythonapi)
        )
        library = fake_library()
        original_count = library.sp_grid_count_v1
        calls = 0

        def checked_count(delta_ptr, delta_len, visible_ptr, visible_len,
                          width, height, rows, cols, threshold, output, output_len):
            nonlocal calls
            calls += 1
            self.assertEqual(ctypes.cast(delta_ptr, ctypes.c_void_p).value, bytes_address(delta))
            self.assertEqual(ctypes.cast(visible_ptr, ctypes.c_void_p).value, bytes_address(visible))
            self.assertEqual(ctypes.string_at(delta_ptr, delta_len), delta)
            self.assertEqual(ctypes.string_at(visible_ptr, visible_len), visible)
            return original_count(delta_ptr, delta_len, visible_ptr, visible_len,
                                  width, height, rows, cols, threshold, output, output_len)

        with patch.object(native, "_native_library", return_value=(library, checked_count)):
            result = native.grid_counts(delta, visible, 4, 1, 1, 2, 10)
        self.assertEqual(calls, 1)
        self.assertEqual(result, ((1, 0, 0), (2, 1, 138)))
        self.assertEqual(delta, bytes((0, 255, 10, 128)))
        self.assertEqual(visible, bytes((255, 0, 255, 255)))

    # OpenAI-Codex_SourceCode04: Uniform and mixed visibility retain strict validation.
    def test_visibility_accepts_only_binary_bytes(self):
        library = fake_library()
        delta = bytes((0, 10, 11, 255))
        with patch.object(native, "_native_library", return_value=(library, library.sp_grid_count_v1)):
            for visible, expected in (
                (b"\xff" * 4, ((4, 2, 276),)),
                (bytes((255, 0, 255, 0)), ((2, 1, 11),)),
                (b"\x00" * 4, ((0, 0, 0),)),
            ):
                with self.subTest(visible=visible):
                    self.assertEqual(native.grid_counts(delta, visible, 4, 1, 1, 1, 10), expected)

        with patch.object(native, "_native_library") as load:
            for visible in (bytes((255, 255, 1, 255)), bytes((0, 0, 254, 0)),
                            bytes((0, 255, 0, 128))):
                with self.subTest(visible=visible), self.assertRaises(native.NativeGridError):
                    native.grid_counts(delta, visible, 4, 1, 1, 1, 10)
            load.assert_not_called()

    def test_grid_values_include_all_visible_intensities(self):
        library = fake_library()
        with patch.object(native, "_native_library", return_value=(library, library.sp_grid_count_v1)):
            result = native.grid_counts(bytes((0, 10, 11, 255)), bytes((255, 255, 0, 255)),
                                        4, 1, 1, 2, 10)
        self.assertEqual(result, ((2, 0, 10), (1, 1, 255)))

    def test_self_check_uses_count_and_rejects_bad_results(self):
        for corrupt, expected in ((False, True), (True, False)):
            library = fake_library(corrupt=corrupt)
            with self.subTest(corrupt=corrupt), patch.object(
                native, "_native_library", return_value=(library, library.sp_grid_count_v1)
            ) as load:
                self.assertIs(native.native_self_check(), expected)
                load.assert_called_once()
        with patch.object(native, "_native_library", return_value=None):
            self.assertFalse(native.native_self_check())

    def test_invalid_inputs_never_load_library(self):
        cases = (
            (b"", b"", 0, 1, 1, 1, 0),
            (b"x", b"\xff", True, 1, 1, 1, 0),
            (b"x", b"\xff", 1, 1, 1, 1, 255),
            (b"x", b"\xff", 1, 1, 2, 1, 0),
            (b"x", b"\xff", 8192, 8192, 1, 1, 0),
            (bytearray(b"x"), b"\xff", 1, 1, 1, 1, 0),
            (b"x", b"", 1, 1, 1, 1, 0),
            (b"x", b"\x01", 1, 1, 1, 1, 0),
        )
        with patch.object(native, "_native_library") as load:
            for args in cases:
                with self.subTest(args=args), self.assertRaises(native.NativeGridError):
                    native.grid_counts(*args)
            load.assert_not_called()

    def test_error_traceback_does_not_retain_frame_bytes(self):
        try:
            native.grid_counts(b"private", b"invalid", 7, 1, 1, 1, 0)
        except native.NativeGridError as error:
            self.assertIsNone(error.__context__)
            trace = error.__traceback__
            while trace and trace.tb_frame.f_code.co_name != "grid_counts":
                trace = trace.tb_next
            self.assertIsNotNone(trace)
            self.assertNotIn("delta", trace.tb_frame.f_locals)
            self.assertNotIn("visible", trace.tb_frame.f_locals)
        else:
            self.fail("Invalid visibility must be rejected.")

    def test_rejected_and_invalid_native_responses_fail_closed(self):
        for options in ({"status": -1}, {"corrupt": True}):
            library = fake_library(**options)
            with self.subTest(options=options), patch.object(
                native, "_native_library", return_value=(library, library.sp_grid_count_v1)
            ), self.assertRaises(native.NativeGridError):
                native.grid_counts(b"\x0b", b"\xff", 1, 1, 1, 1, 10)

    def test_source_fallback_requires_the_crate_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "src"
            source = root / "python/shadowplayer_worker/perception/frame_grid_native.py"
            source.parent.mkdir(parents=True)
            with patch.object(native, "__file__", str(source)), patch.object(native.sys, "frozen", False, create=True):
                with self.assertRaises(native.NativeGridError):
                    native.native_available()
                manifest = root / "rust/frame_grid/Cargo.toml"
                manifest.parent.mkdir(parents=True)
                manifest.write_text("[package]\\n", encoding="utf-8")
                self.assertFalse(native.native_available())
                self.assertIsNone(native.grid_counts(b"x", b"\xff", 1, 1, 1, 1, 0))

    def test_frozen_missing_library_never_falls_back(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            native.sys, "frozen", True, create=True
        ), patch.object(native.sys, "_MEIPASS", directory, create=True):
            with self.assertRaises(native.NativeGridError):
                native.grid_counts(b"x", b"\xff", 1, 1, 1, 1, 0)
            self.assertFalse(native.native_self_check())

    def test_fixed_paths_and_windows_load_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "src"
            source = root / "python/shadowplayer_worker/perception/frame_grid_native.py"
            library_path = root / "rust/frame_grid/target/release/shadowplayer_frame_grid.dll"
            library_path.parent.mkdir(parents=True)
            library_path.write_bytes(b"synthetic")
            library = fake_library()
            with patch.object(native, "__file__", str(source)), patch.object(
                native.sys, "frozen", False, create=True
            ), patch.object(native.sys, "platform", "win32"), patch.object(
                native.ctypes, "CDLL", return_value=library
            ) as load:
                self.assertTrue(native.native_available())
                load.assert_called_once_with(str(library_path), winmode=0x100 | 0x800)
                self.assertEqual(library.sp_grid_count_v1.restype, ctypes.c_int32)
                self.assertEqual(len(library.sp_grid_count_v1.argtypes), 11)
            with patch.object(native.sys, "frozen", True, create=True), patch.object(
                native.sys, "_MEIPASS", directory, create=True
            ), patch.object(native.sys, "platform", "linux"):
                path, bundle, frozen = native._native_path()
                self.assertEqual(path, Path(directory) / "shadowplayer_native/libshadowplayer_frame_grid.so")
                self.assertEqual(bundle, Path(directory))
                self.assertTrue(frozen)

    def test_bad_abi_is_not_a_source_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "src"
            source = root / "python/shadowplayer_worker/perception/frame_grid_native.py"
            name = "shadowplayer_frame_grid.dll" if native.sys.platform == "win32" else "libshadowplayer_frame_grid.so"
            library_path = root / "rust/frame_grid/target/release" / name
            library_path.parent.mkdir(parents=True)
            library_path.write_bytes(b"synthetic")
            with patch.object(native, "__file__", str(source)), patch.object(
                native.sys, "frozen", False, create=True
            ), patch.object(native.ctypes, "CDLL", return_value=fake_library(abi_version=2)):
                with self.assertRaises(native.NativeGridError):
                    native.native_available()
                self.assertFalse(native.native_self_check())

    def test_linked_library_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.write_bytes(b"synthetic")
            link = root / "link"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("Creating a symbolic link is unavailable.")
            with self.assertRaises(native.NativeGridError):
                native._checked_file(link)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_SourceCode04
