"""Dependency-free tests for the ShadowPlayer mock/test application.

Run with: python -m unittest tests.python.test_mock_app
           (or: python tests/python/test_mock_app.py)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MOCK_APP_PATH = Path(__file__).resolve().parents[2] / "src" / "python" / "shadowplayer_worker" / "mock_app.py"


class TestMockApp(unittest.TestCase):
    """Tests for the mock_app.py general functional verification commands."""

    def test_no_args_prints_help_and_returns_2(self):
        """No arguments should print help and exit 2."""
        result = subprocess.run(
            [sys.executable, str(MOCK_APP_PATH)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--capture", result.stderr)
        self.assertIn("--register", result.stderr)
        self.assertIn("--save-progress", result.stderr)

    def test_unknown_arg_returns_2(self):
        """Unknown arguments should exit 2."""
        result = subprocess.run(
            [sys.executable, str(MOCK_APP_PATH), "--unknown"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)

    def test_capture_creates_placeholder_frame(self):
        """--capture should write a placeholder frame JSON file and report captured:true."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "frame.json"
            result = subprocess.run(
                [sys.executable, str(MOCK_APP_PATH), "--capture", str(output_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["captured"])
            self.assertEqual(data["output"], str(output_path))
            self.assertTrue(output_path.exists())
            frame = json.loads(output_path.read_text())
            self.assertEqual(frame["width"], 1920)
            self.assertEqual(frame["height"], 1080)
            self.assertEqual(frame["format"], "mock-rgba")

    def test_register_input_reports_registered_true(self):
        """--register should report registered:true for any input event."""
        result = subprocess.run(
            [sys.executable, str(MOCK_APP_PATH), "--register", "move_forward"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["registered"])
        self.assertEqual(data["input_event"], "move_forward")

    def test_save_progress_writes_data(self):
        """--save-progress should write progress data and report saved:true."""
        with tempfile.TemporaryDirectory() as tmpdir:
            progress_file = Path(tmpdir) / "progress.json"
            progress_data = '{"episode":1,"score":42}'
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--save-progress",
                    str(progress_file),
                    progress_data,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["saved"])
            self.assertEqual(data["to"], str(progress_file))
            self.assertTrue(progress_file.exists())
            self.assertEqual(progress_file.read_text(), progress_data)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode
