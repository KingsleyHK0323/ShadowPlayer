"""Offline verified-storage checks. OpenAI-Codex_beta_package."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.privacy import verified_storage as storage


class VerifiedStorageTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.target = self.root / "verified.bin"

    def _assert_only_names(self, *names):
        self.assertEqual({entry.name for entry in self.root.iterdir()}, set(names))

    def _patch_temporary_writer(self, mode):
        original_factory = storage.tempfile.NamedTemporaryFile

        class WriterProxy:
            def __init__(self, wrapped):
                self._wrapped = wrapped
                self.name = wrapped.name

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def write(self, data):
                half = data[:len(data) // 2]
                if mode == "disk-full":
                    self._wrapped.write(half)
                    raise OSError(28, "simulated disk full")
                if mode == "short-write":
                    self._wrapped.write(half)
                    return len(half)
                if mode == "none-write":
                    self._wrapped.write(data)
                    return None
                if mode == "under-report":
                    self._wrapped.write(data)
                    return max(0, len(data) - 1)
                if mode == "false-full":
                    self._wrapped.write(half)
                    return len(data)
                return self._wrapped.write(data)

            def flush(self):
                if mode == "flush-error":
                    raise OSError("simulated flush failure")
                return self._wrapped.flush()

            def close(self):
                self._wrapped.close()
                if mode == "close-error":
                    raise OSError("simulated close failure")
                if mode in {"truncate", "bit-flip", "append"}:
                    staged = Path(self.name)
                    raw = staged.read_bytes()
                    if mode == "truncate":
                        changed = raw[:-1]
                    elif mode == "bit-flip":
                        changed = bytes((raw[0] ^ 1,)) + raw[1:]
                    else:
                        changed = raw + b"unlisted trailing bytes"
                    staged.write_bytes(changed)

        def factory(*args, **kwargs):
            return WriterProxy(original_factory(*args, **kwargs))

        return patch.object(storage.tempfile, "NamedTemporaryFile", side_effect=factory)

    def test_normal_and_empty_bytes_are_written_exactly(self):
        payload = b"verified comparison payload\x00\xff"
        storage.write_verified_exclusive(self.target, payload)
        self.assertEqual(self.target.read_bytes(), payload)
        self.assertEqual(hashlib.sha256(self.target.read_bytes()).digest(),
                         hashlib.sha256(payload).digest())
        self._assert_only_names(self.target.name)

        empty_target = self.root / "empty.bin"
        storage.write_verified_exclusive(empty_target, b"")
        self.assertEqual(empty_target.read_bytes(), b"")
        self._assert_only_names(self.target.name, empty_target.name)

    def test_non_bytes_are_rejected_without_creating_output(self):
        for invalid in (None, bytearray(b"x"), memoryview(b"x"), "text"):
            with self.subTest(value_type=type(invalid).__name__):
                with self.assertRaises(ValueError):
                    storage.write_verified_exclusive(self.target, invalid)
                self.assertFalse(self.target.exists())
                self._assert_only_names()

    def test_existing_target_is_never_overwritten(self):
        original = b"existing original bytes"
        self.target.write_bytes(original)
        original_hash = hashlib.sha256(original).digest()
        with self.assertRaises(FileExistsError):
            storage.write_verified_exclusive(self.target, b"replacement")
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(hashlib.sha256(self.target.read_bytes()).digest(), original_hash)
        self._assert_only_names(self.target.name)

    def test_same_name_race_preserves_the_racing_file(self):
        competing_bytes = b"created by the competing writer"
        publish_name = "rename" if os.name == "nt" else "link"
        original_publish = getattr(storage.os, publish_name)

        def competing_publish(source, destination):
            Path(destination).write_bytes(competing_bytes)
            return original_publish(source, destination)

        with patch.object(storage.os, publish_name, side_effect=competing_publish):
            with self.assertRaises(FileExistsError):
                storage.write_verified_exclusive(self.target, b"verified payload")
        self.assertEqual(self.target.read_bytes(), competing_bytes)
        self._assert_only_names(self.target.name)

    def _replace_stage_path(self, stage: Path, replacement_bytes: bytes) -> None:
        competing_path = stage.with_name(stage.name + ".competing")
        competing_path.write_bytes(replacement_bytes)
        os.replace(competing_path, stage)

    def test_replacement_after_temp_close_is_rejected_and_preserved(self):
        payload = b"verified payload"
        for index, replacement in enumerate((b"different competing bytes", payload)):
            with self.subTest(replacement_matches_payload=replacement == payload):
                case_root = self.root / f"close-race-{index}"
                case_root.mkdir()
                target = case_root / "close-race.bin"
                staged_paths = []
                original_factory = storage.tempfile.NamedTemporaryFile
                test_case = self

                class ReplaceOnClose:
                    def __init__(self, wrapped):
                        self._wrapped = wrapped
                        self.name = wrapped.name
                        staged_paths.append(Path(self.name))

                    def __getattr__(self, name):
                        return getattr(self._wrapped, name)

                    def write(self, data):
                        return self._wrapped.write(data)

                    def close(self):
                        self._wrapped.close()
                        test_case._replace_stage_path(Path(self.name), replacement)

                with patch.object(
                        storage.tempfile, "NamedTemporaryFile",
                        side_effect=lambda *args, **kwargs: ReplaceOnClose(
                            original_factory(*args, **kwargs)
                        )):
                    with self.assertRaisesRegex(OSError, "identity"):
                        storage.write_verified_exclusive(target, payload)
                self.assertFalse(target.exists())
                self.assertEqual(staged_paths[0].read_bytes(), replacement)
                self.assertEqual({path.name for path in case_root.iterdir()},
                                 {staged_paths[0].name})

    def test_replacement_after_readback_is_rejected_and_preserved(self):
        payload = b"verified payload"
        for index, replacement in enumerate((b"different competing bytes", payload)):
            with self.subTest(replacement_matches_payload=replacement == payload):
                case_root = self.root / f"readback-race-{index}"
                case_root.mkdir()
                target = case_root / "readback-race.bin"
                staged_paths = []
                original_verify = storage._verify_staged_file

                def verify_then_replace(stage, expected, expected_digest):
                    staged_paths.append(stage)
                    original_verify(stage, expected, expected_digest)
                    self._replace_stage_path(stage, replacement)

                with patch.object(
                        storage, "_verify_staged_file",
                        side_effect=verify_then_replace,
                ):
                    with self.assertRaisesRegex(OSError, "identity"):
                        storage.write_verified_exclusive(target, payload)
                self.assertFalse(target.exists())
                self.assertEqual(staged_paths[0].read_bytes(), replacement)
                self.assertEqual({path.name for path in case_root.iterdir()},
                                 {staged_paths[0].name})

    def test_write_failures_and_inaccurate_write_counts_clean_temporary_files(self):
        for mode in ("disk-full", "short-write", "none-write", "under-report", "false-full"):
            with self.subTest(mode=mode):
                target = self.root / f"{mode}.bin"
                with self._patch_temporary_writer(mode):
                    with self.assertRaises(OSError):
                        storage.write_verified_exclusive(target, b"complete payload")
                self.assertFalse(target.exists())
                self._assert_only_names()

    def test_staged_bytes_must_match_on_disk_and_all_failure_paths_clean_up(self):
        modes = ("truncate", "bit-flip", "append", "flush-error", "close-error")
        for mode in modes:
            with self.subTest(mode=mode):
                target = self.root / f"{mode}.bin"
                with self._patch_temporary_writer(mode):
                    if mode == "flush-error":
                        with patch.object(storage.os, "fsync", return_value=None):
                            with self.assertRaises(OSError):
                                storage.write_verified_exclusive(target, b"complete payload")
                    else:
                        with self.assertRaises(OSError):
                            storage.write_verified_exclusive(target, b"complete payload")
                self.assertFalse(target.exists())
                self._assert_only_names()

        fsync_target = self.root / "fsync-error.bin"
        with patch.object(storage.os, "fsync", side_effect=OSError("simulated fsync failure")):
            with self.assertRaises(OSError):
                storage.write_verified_exclusive(fsync_target, b"complete payload")
        self.assertFalse(fsync_target.exists())
        self._assert_only_names()


class StreamStorageTests(unittest.TestCase):
    """Check the separate streaming helper with synthetic temporary files."""

    setUp = VerifiedStorageTests.setUp
    _assert_only_names = VerifiedStorageTests._assert_only_names
    _patch_temporary_writer = VerifiedStorageTests._patch_temporary_writer
    _replace_stage_path = VerifiedStorageTests._replace_stage_path

    @staticmethod
    def write_stage(stream):
        stream.write(b"synthetic stream")

    @staticmethod
    def verify_stage(path):
        return path.read_bytes() == b"synthetic stream"

    def test_stream_publishes_only_verified_new_file(self):
        storage.write_verified_stream_exclusive(self.target, self.write_stage, self.verify_stage)
        self.assertEqual(self.target.read_bytes(), b"synthetic stream")
        with self.assertRaises(OSError):
            storage.write_verified_stream_exclusive(self.target, self.write_stage, self.verify_stage)
        self.assertEqual(self.target.read_bytes(), b"synthetic stream")
        self._assert_only_names(self.target.name)

    def test_stream_write_and_verification_failures(self):
        for mode in ("disk-full", "short-write", "none-write", "under-report",
                     "false-full", "flush-error", "close-error"):
            with self.subTest(mode=mode), self._patch_temporary_writer(mode):
                with self.assertRaises(OSError):
                    storage.write_verified_stream_exclusive(
                        self.target, self.write_stage, self.verify_stage)
            self._assert_only_names()
        for failure in (False, None):
            with self.subTest(failure=failure), self.assertRaises(OSError):
                storage.write_verified_stream_exclusive(
                    self.target, self.write_stage, lambda stage: failure)
            self._assert_only_names()
        with patch.object(storage.os, "fsync", side_effect=OSError("simulated failure")):
            with self.assertRaises(OSError):
                storage.write_verified_stream_exclusive(self.target, self.write_stage, self.verify_stage)
        self._assert_only_names()

    def test_stream_competing_destination_and_stage_are_preserved(self):
        def competing_target(stage):
            self.target.write_bytes(b"competing target")
            return self.verify_stage(stage)

        with self.assertRaises(OSError):
            storage.write_verified_stream_exclusive(self.target, self.write_stage, competing_target)
        self.assertEqual(self.target.read_bytes(), b"competing target")
        self._assert_only_names(self.target.name)
        replaced = []

        def competing_stage(stage):
            self.assertTrue(self.verify_stage(stage))
            replaced.append(stage)
            self._replace_stage_path(stage, b"competing stage")
            return True

        other = self.root / "other.bin"
        with self.assertRaises(OSError):
            storage.write_verified_stream_exclusive(other, self.write_stage, competing_stage)
        self.assertFalse(other.exists())
        self.assertEqual(replaced[0].read_bytes(), b"competing stage")
        self._assert_only_names(self.target.name, replaced[0].name)

    def test_stream_interruption_cleans_only_its_stage(self):
        def interrupted(stream):
            stream.write(b"partial")
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            storage.write_verified_stream_exclusive(self.target, interrupted, self.verify_stage)
        self._assert_only_names()

    def test_stream_changed_during_verification_is_not_published(self):
        def change_stage(stage):
            self.assertTrue(self.verify_stage(stage))
            stage.write_bytes(b"changed stage with a different length")
            return True

        with self.assertRaises(OSError):
            storage.write_verified_stream_exclusive(self.target, self.write_stage, change_stage)
        self._assert_only_names()


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_beta_package
# Layout: OpenAI-Codex_layout_architect
