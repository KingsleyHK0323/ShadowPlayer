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
        self.assertIn("--record-demonstration", result.stderr)
        self.assertIn("--verify-demonstration", result.stderr)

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

    def test_record_demonstration_writes_paired_synthetic_jsonl(self):
        """The demo command should pair mock observations with simulated actions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "demo" / "demonstration.jsonl"
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            response = json.loads(result.stdout)
            records = [
                json.loads(line)
                for line in output_path.read_text(encoding="utf-8").splitlines()
            ]

            self.assertTrue(response["saved"])
            self.assertEqual(response["sample_count"], 2)
            self.assertEqual(len(records), 2)
            original_contents = output_path.read_text(encoding="utf-8")
            self.assertEqual(
                [record["action"]["input_event"] for record in records],
                ["move_right", "jump"],
            )
            for index, record in enumerate(records, start=1):
                self.assertEqual(record["schema_version"], "1.0.0")
                self.assertEqual(
                    record["sample_id"],
                    f"mock-demonstration-{index:04d}",
                )
                self.assertEqual(record["source"], "shadowplayer-mock-app")
                self.assertTrue(record["synthetic"])
                self.assertIn("captured_at", record["observation"])
                self.assertEqual(record["observation"]["width"], 1920)
                self.assertEqual(record["observation"]["height"], 1080)
                self.assertIn("recorded_at", record["action"])

            verify_result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(verify_result.returncode, 0, msg=verify_result.stdout)
            verification = json.loads(verify_result.stdout)
            self.assertTrue(verification["valid"])
            self.assertEqual(verification["sample_count"], 2)
            self.assertEqual(verification["errors"], [])
            self.assertEqual(
                output_path.read_text(encoding="utf-8"),
                original_contents,
            )

    def test_verify_demonstration_reports_line_errors_and_nonzero_exit(self):
        """The verifier should identify malformed JSONL lines and fail."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "demonstration.jsonl"
            create_result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(create_result.returncode, 0, msg=create_result.stderr)

            records = output_path.read_text(encoding="utf-8").splitlines()
            invalid_record = json.loads(records[1])
            del invalid_record["action"]["input_event"]
            output_path.write_text(
                "\n".join(
                    [
                        records[0],
                        "{invalid json",
                        json.dumps(invalid_record, separators=(",", ":")),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            invalid_contents = output_path.read_text(encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            verification = json.loads(result.stdout)
            self.assertFalse(verification["valid"])
            self.assertEqual(verification["sample_count"], 1)
            self.assertEqual(
                [error["line"] for error in verification["errors"]],
                [2, 3],
            )
            self.assertIn("Invalid JSON", verification["errors"][0]["error"])
            self.assertIn("action.input_event", verification["errors"][1]["error"])
            self.assertEqual(
                output_path.read_text(encoding="utf-8"),
                invalid_contents,
            )

    def test_verify_demonstration_rejects_empty_file(self):
        """An empty file should report a line-one error and exit nonzero."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "empty.jsonl"
            output_path.write_text("", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            verification = json.loads(result.stdout)
            self.assertFalse(verification["valid"])
            self.assertEqual(verification["errors"][0]["line"], 1)
            self.assertIn(
                "no demonstration records",
                verification["errors"][0]["error"],
            )

    def test_verify_demonstration_reports_invalid_utf8_line(self):
        """Invalid UTF-8 should be reported with its physical JSONL line."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "demonstration.jsonl"
            create_result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(create_result.returncode, 0, msg=create_result.stderr)

            valid_line = output_path.read_bytes().splitlines()[0]
            output_path.write_bytes(valid_line + b"\n\xff\n")
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            verification = json.loads(result.stdout)
            self.assertEqual(verification["errors"][0]["line"], 2)
            self.assertIn("Invalid UTF-8", verification["errors"][0]["error"])

    def test_record_demonstration_does_not_overwrite_existing_file(self):
        """The demo command should preserve an existing output file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "demonstration.jsonl"
            original_contents = "keep this file\n"
            output_path.write_text(original_contents, encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 1)
            self.assertEqual(
                json.loads(result.stderr)["error"],
                "Output file already exists.",
            )
            self.assertEqual(output_path.read_text(encoding="utf-8"), original_contents)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode

# Signature: OpenAI-Codex
