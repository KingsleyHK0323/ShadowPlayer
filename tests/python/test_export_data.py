"""Dependency-free tests for the ShadowPlayer Python worker and export module.

Run with: python -m unittest tests.python.test_worker_health
           python -m unittest tests.python.test_export_data
           (or: python tests/python/test_worker_health.py
                python tests/python/test_export_data.py)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKER_PATH = Path(__file__).resolve().parents[2] / "src" / "python" / "shadowplayer_worker" / "worker.py"
EXPORT_PATH = Path(__file__).resolve().parents[2] / "src" / "python" / "shadowplayer_worker" / "export_data.py"


class TestWorkerHealth(unittest.TestCase):
    """Tests for the worker --health command."""

    def test_health_returns_valid_json(self):
        """--health should exit 0 and emit valid JSON."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH), "--health"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["protocol_version"], "1.0.0")
        self.assertEqual(data["worker_identity"], "shadowplayer-worker-python")
        self.assertEqual(data["availability_status"], "available")

    def test_no_args_prints_help_and_returns_2(self):
        """No arguments should print help and exit 2."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--health", result.stderr)

    def test_unknown_arg_returns_2(self):
        """Unknown arguments should exit 2."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH), "--unknown"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


class TestExportData(unittest.TestCase):
    """Tests for the export_data --export and --verify commands."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="shadowplayer_export_test_"))
        self.source_dir = self.tmpdir / "source_data"
        self.source_dir.mkdir()
        (self.source_dir / "file_a.txt").write_text("hello")
        (self.source_dir / "file_b.txt").write_text("world")
        subdir = self.source_dir / "sub"
        subdir.mkdir()
        (subdir / "file_c.txt").write_text("nested")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_export_creates_valid_zip(self):
        """--export should create a ZIP containing all files."""
        output_zip = self.tmpdir / "output.zip"
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.source_dir)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["verified"])
        self.assertEqual(data["total_files"], 3)
        self.assertTrue(output_zip.exists())

    def test_export_missing_source_returns_1(self):
        """Missing source directory should exit 1."""
        output_zip = self.tmpdir / "output.zip"
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.tmpdir / "nonexistent")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stderr)
        self.assertIn("error", data)

    def test_verify_valid_archive(self):
        """--verify on a valid ZIP should return valid: true."""
        output_zip = self.tmpdir / "output.zip"
        subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--export", str(output_zip), str(self.source_dir)],
            capture_output=True,
            text=True,
        )
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--verify", str(output_zip)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertTrue(data["valid"])

    def test_verify_invalid_archive(self):
        """--verify on a non-ZIP file should return valid: false."""
        bad_zip = self.tmpdir / "bad.zip"
        bad_zip.write_text("not a zip file")
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH), "--verify", str(bad_zip)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertFalse(data["valid"])

    def test_no_args_prints_help_and_returns_2(self):
        """No arguments should print help and exit 2."""
        result = subprocess.run(
            [sys.executable, str(EXPORT_PATH)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--export", result.stderr)
        self.assertIn("--verify", result.stderr)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode
