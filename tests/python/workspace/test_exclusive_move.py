"""Exclusive filesystem move checks using synthetic data. OpenAI-Codex_SourceCode04."""

from concurrent.futures import ThreadPoolExecutor
import ctypes
import errno
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace import exclusive_move


@unittest.skipUnless(sys.platform in ("win32", "linux"), "Native exclusive move requires Windows or Linux")
class NativeExclusiveMoveTests(unittest.TestCase):
    def test_moves_files_and_directories_with_unicode_names(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "示範-é.json"
            target = root / "已移動-é.json"
            source.write_bytes(b"file content")
            self.assertIsNone(exclusive_move.rename_no_replace(source, target))
            self.assertFalse(source.exists())
            self.assertEqual(target.read_bytes(), b"file content")

            source_folder = root / "練習-é"
            target_folder = root / "已整理-é"
            source_folder.mkdir()
            (source_folder / "資料.jsonl").write_bytes(b"nested content")
            self.assertIsNone(exclusive_move.rename_no_replace(source_folder, target_folder))
            self.assertFalse(source_folder.exists())
            self.assertEqual((target_folder / "資料.jsonl").read_bytes(), b"nested content")

    def test_existing_file_and_empty_directory_keep_both_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "draft.json"
            destination = root / "same-name.json"
            source.write_bytes(b"original draft")
            destination.write_bytes(b"another editor's content")
            with self.assertRaises(FileExistsError):
                exclusive_move.rename_no_replace(source, destination)
            self.assertEqual(source.read_bytes(), b"original draft")
            self.assertEqual(destination.read_bytes(), b"another editor's content")

            source_folder = root / "source-folder"
            destination_folder = root / "same-name-folder"
            source_folder.mkdir()
            destination_folder.mkdir()
            (source_folder / "original.json").write_bytes(b"folder source")
            with self.assertRaises(FileExistsError):
                exclusive_move.rename_no_replace(source_folder, destination_folder)
            self.assertEqual((source_folder / "original.json").read_bytes(), b"folder source")
            self.assertTrue(destination_folder.is_dir())
            self.assertEqual(list(destination_folder.iterdir()), [])

    def test_two_simultaneous_moves_cannot_replace_each_other(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            originals = {root / "first.json": b"first editor", root / "second.json": b"second editor"}
            for source, content in originals.items():
                source.write_bytes(content)
            destination = root / "shared.json"
            start = Barrier(2, timeout=5)

            def move(source):
                start.wait()
                try:
                    exclusive_move.rename_no_replace(source, destination)
                except FileExistsError:
                    return source, False
                return source, True

            with ThreadPoolExecutor(max_workers=2) as workers:
                outcomes = dict(workers.map(move, originals))
            self.assertCountEqual(outcomes.values(), (True, False))
            for source, moved in outcomes.items():
                if moved:
                    self.assertFalse(source.exists())
                    self.assertEqual(destination.read_bytes(), originals[source])
                else:
                    self.assertEqual(source.read_bytes(), originals[source])

    def test_invalid_nul_does_not_move_an_existing_prefix(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.json"
            destination = root / "destination.json"
            source.write_bytes(b"source")
            destination.write_bytes(b"destination")
            for invalid_source, invalid_destination in (
                (Path(str(source) + "\x00suffix"), destination),
                (source, Path(str(destination) + "\x00suffix")),
            ):
                with self.subTest(invalid_source=invalid_source, invalid_destination=invalid_destination):
                    with self.assertRaises(OSError) as caught:
                        exclusive_move.rename_no_replace(invalid_source, invalid_destination)
                    self.assertEqual(caught.exception.errno, errno.EINVAL)
                    self.assertEqual(source.read_bytes(), b"source")
                    self.assertEqual(destination.read_bytes(), b"destination")


class ExclusiveMoveDispatchTests(unittest.TestCase):
    def test_windows_uses_the_native_rename_and_keeps_its_error(self):
        source, destination = Path("source"), Path("destination")
        failure = FileExistsError(errno.EEXIST, "already exists")
        with (
            patch.object(exclusive_move.sys, "platform", "win32"),
            patch.object(exclusive_move.os, "rename", side_effect=failure) as rename,
            patch.object(ctypes, "CDLL") as load,
        ):
            with self.assertRaises(FileExistsError) as caught:
                exclusive_move.rename_no_replace(source, destination)
        self.assertIs(caught.exception, failure)
        rename.assert_called_once_with(source, destination)
        load.assert_not_called()

    def test_linux_uses_encoded_arguments_noreplace_and_the_native_errno(self):
        source, destination = Path("示範-é.json"), Path("目標-é.json")
        for native_errno in (errno.EEXIST, errno.ENOSYS, errno.EINVAL, errno.EXDEV, errno.EACCES, 0):
            with self.subTest(native_errno=native_errno):
                def fail(*_arguments):
                    self.assertEqual(ctypes.get_errno(), 0)
                    ctypes.set_errno(native_errno)
                    return -1

                native = Mock(side_effect=fail)
                previous_errno = ctypes.get_errno()
                try:
                    ctypes.set_errno(errno.EPERM)
                    with (
                        patch.object(exclusive_move.sys, "platform", "linux"),
                        patch.object(ctypes, "CDLL", return_value=SimpleNamespace(renameat2=native)) as load,
                        patch.object(exclusive_move.os, "rename") as fallback,
                    ):
                        with self.assertRaises(OSError) as caught:
                            exclusive_move.rename_no_replace(source, destination)
                finally:
                    ctypes.set_errno(previous_errno)
                load.assert_called_once_with(None, use_errno=True)
                native.assert_called_once_with(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
                self.assertEqual(native.argtypes,
                                 (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint))
                self.assertIs(native.restype, ctypes.c_int)
                self.assertEqual(caught.exception.errno, native_errno or errno.EIO)
                self.assertEqual(caught.exception.filename, str(source))
                self.assertEqual(caught.exception.filename2, str(destination))
                if native_errno == errno.EEXIST:
                    self.assertIsInstance(caught.exception, FileExistsError)
                fallback.assert_not_called()

    def test_missing_symbol_and_unknown_platform_refuse_without_falling_back(self):
        source, destination = Path("source"), Path("destination")
        for platform in ("linux", "unsupported"):
            with (
                self.subTest(platform=platform),
                patch.object(exclusive_move.sys, "platform", platform),
                patch.object(ctypes, "CDLL", return_value=SimpleNamespace()) as load,
                patch.object(exclusive_move.os, "rename") as fallback,
            ):
                with self.assertRaises(OSError) as caught:
                    exclusive_move.rename_no_replace(source, destination)
                self.assertEqual(caught.exception.errno, errno.ENOSYS)
                self.assertEqual(caught.exception.filename, str(source))
                self.assertEqual(caught.exception.filename2, str(destination))
                if platform == "linux":
                    load.assert_called_once_with(None, use_errno=True)
                else:
                    load.assert_not_called()
                fallback.assert_not_called()

    def test_linux_loader_failure_is_propagated_without_a_fallback(self):
        failure = OSError(errno.EIO, "synthetic loader error")
        with (
            patch.object(exclusive_move.sys, "platform", "linux"),
            patch.object(ctypes, "CDLL", side_effect=failure),
            patch.object(exclusive_move.os, "rename") as fallback,
        ):
            with self.assertRaises(OSError) as caught:
                exclusive_move.rename_no_replace(Path("source"), Path("destination"))
        self.assertIs(caught.exception, failure)
        fallback.assert_not_called()

    def test_nul_is_rejected_before_loading_or_invoking_native_code(self):
        source, destination = Path("source"), Path("destination")
        for platform in ("linux", "win32"):
            with (
                self.subTest(platform=platform),
                patch.object(exclusive_move.sys, "platform", platform),
                patch.object(ctypes, "CDLL") as load,
                patch.object(exclusive_move.os, "rename") as rename,
            ):
                for invalid_source, invalid_destination in (
                    (Path("source\x00suffix"), destination),
                    (source, Path("destination\x00suffix")),
                ):
                    with self.assertRaises(OSError) as caught:
                        exclusive_move.rename_no_replace(invalid_source, invalid_destination)
                    self.assertEqual(caught.exception.errno, errno.EINVAL)
                load.assert_not_called()
                rename.assert_not_called()


if __name__ == "__main__":
    unittest.main()
