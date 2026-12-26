"""Synthetic regression tests for the Windows suite producer. OpenAI-Codex_SourceCode04."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import record_counts


_PASS = "test_pass (tests.python.synthetic.Suite.test_pass) ... ok\n"
_SKIP = "test_skip (tests.python.synthetic.Suite.test_skip) ... skipped 'synthetic'\n"
_FAIL = "test_fail (tests.python.synthetic.Suite.test_fail) ... FAIL\n"


class RecordCountsTests(unittest.TestCase):
    def test_appends_only_one_verified_ascii_line_for_success_or_failure(self):
        cases = (
            (_PASS + _SKIP + "Ran 2 tests in 0.1s\nOK (skipped=1)\n",
             b"verified_counts=total=2 passed=1 skipped=1 failed=0\n"),
            (_PASS + _FAIL + "Ran 2 tests in 0.1s\nFAILED (failures=1)\n",
             b"verified_counts=total=2 passed=1 skipped=0 failed=1\n"),
        )
        for capture, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log, output = root / "stderr", root / "output"
                log_bytes = capture.replace("\n", "\r\n").encode("utf-8-sig")
                log.write_bytes(log_bytes)
                output.write_bytes(b"existing=value\n")
                with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}, clear=True):
                    self.assertEqual(record_counts.main(["--log", str(log)]), 0)
                self.assertEqual(output.read_bytes(), b"existing=value\n" + expected)
                self.assertEqual(log.read_bytes(), log_bytes)

    def test_invalid_or_incomplete_capture_leaves_output_unset(self):
        captures = (
            None, b"", b"\xff", (_PASS + "Ran 2 tests in 0.1s\nOK\n").encode(),
            (_PASS + _PASS + "Ran 2 tests in 0.1s\nOK\n").encode(),
            (_FAIL + "Ran 1 test in 0.1s\nOK\n").encode(),
            (_PASS + "OK\n").encode(),
            b"Ran 0 tests in 0.1s\nOK\n",
        )
        for capture in captures:
            with self.subTest(capture=capture), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log, output = root / "stderr", root / "output"
                if capture is not None:
                    log.write_bytes(capture)
                output.write_bytes(b"existing=value\n")
                with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}, clear=True):
                    self.assertEqual(record_counts.main(["--log", str(log)]), 0)
                self.assertEqual(output.read_bytes(), b"existing=value\n")

    def test_oversized_capture_is_rejected_before_parsing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log, output = root / "stderr", root / "output"
            log.write_bytes(b"x" * 33)
            output.write_bytes(b"")
            with (
                mock.patch.object(record_counts, "MAX_LOG_BYTES", 32),
                mock.patch.object(record_counts, "_parse_unittest_output") as parser,
                mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}, clear=True),
            ):
                self.assertEqual(record_counts.main(["--log", str(log)]), 0)
            parser.assert_not_called()
            self.assertEqual(output.read_bytes(), b"")

    def test_output_must_exist_and_cannot_be_the_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log, output = root / "stderr", root / "output"
            original = (_PASS + "Ran 1 test in 0.1s\nOK\n").encode()
            log.write_bytes(original)
            for environment in ({}, {"GITHUB_OUTPUT": str(output)}, {"GITHUB_OUTPUT": str(log)}):
                with mock.patch.dict(os.environ, environment, clear=True):
                    self.assertEqual(record_counts.main(["--log", str(log)]), 0)
            self.assertFalse(output.exists())
            self.assertEqual(log.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
