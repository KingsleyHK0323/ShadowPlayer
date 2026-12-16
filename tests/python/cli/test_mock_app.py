"""Dependency-free tests for the ShadowPlayer mock/test application.

Run with: python -m unittest tests.python.cli.test_mock_app
           (or: python tests/python/cli/test_mock_app.py)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_PYTHON = Path(__file__).resolve().parents[3] / "src" / "python"
MOCK_APP_PATH = SRC_PYTHON / "shadowplayer_worker" / "mock_app.py"
sys.path.insert(0, str(SRC_PYTHON))
from shadowplayer_worker.cli import mock_app
from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive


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
        self.assertIn("--record-obstacle-demonstration", result.stderr)
        self.assertIn("--record-diverse-obstacle-demonstration", result.stderr)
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

    def test_grid_demonstration_records_varied_goal_directed_episodes(self):
        """Grid export should create validated state-action trajectories."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "grid-demonstration.jsonl"
            result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-grid-demonstration",
                    str(output_path),
                    "--seed",
                    "31",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            summary = json.loads(result.stdout)
            records = [
                json.loads(line)
                for line in output_path.read_text(encoding="utf-8").splitlines()
            ]

            self.assertEqual(summary["schema_version"], "2.0.0")
            self.assertEqual(summary["scenario_ids"][-1], "holdout-northwest-6x6")
            self.assertEqual(summary["episode_count"], 147)
            self.assertEqual(summary["sample_count"], len(records))
            self.assertEqual(len({record["sample_id"] for record in records}), len(records))
            self.assertEqual(len({record["episode_id"] for record in records}), 147)
            for record in records:
                self.assertEqual(record["source"], "shadowplayer-mock-app")
                self.assertTrue(record["synthetic"])
                self.assertIn(
                    record["action"]["input_event"],
                    {"up", "down", "left", "right"},
                )
                self.assertIn("position", record["observation"])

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
            self.assertEqual(verification["sample_count"], len(records))
            self.assertEqual(verification["errors"], [])

    def test_grid_verifier_reports_missing_episode_step(self):
        """The validator should detect a broken trajectory with a physical line."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "grid-demonstration.jsonl"
            created = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-grid-demonstration",
                    str(output_path),
                    "--seed",
                    "31",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(created.returncode, 0, msg=created.stderr)
            lines = output_path.read_text(encoding="utf-8").splitlines()
            del lines[1]
            output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            verified = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(verified.returncode, 1)
            report = json.loads(verified.stdout)
            self.assertFalse(report["valid"])
            self.assertTrue(
                any(
                    error["line"] == 2 and "consecutive" in error["error"]
                    for error in report["errors"]
                ),
                report["errors"],
            )

    def test_obstacle_demonstration_is_seeded_and_allows_legal_detours(self):
        """Obstacle exports should reproduce and validate routes that move away from goals."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            first_path = folder / "obstacle-a.jsonl"
            second_path = folder / "obstacle-b.jsonl"
            for output_path in (first_path, second_path):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(MOCK_APP_PATH),
                        "--record-obstacle-demonstration",
                        str(output_path),
                        "--seed",
                        "1601",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, msg=result.stderr)
                if output_path == first_path:
                    summary = json.loads(result.stdout)

            self.assertEqual(first_path.read_bytes(), second_path.read_bytes())
            records = [
                json.loads(line)
                for line in first_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(summary["schema_version"], "3.0.0")
            self.assertEqual(summary["episode_count"], 336)
            self.assertEqual(summary["sample_count"], 2394)
            self.assertGreater(summary["temporary_manhattan_increase_count"], 0)
            self.assertEqual(len(summary["scenario_ids"]), 6)
            self.assertTrue(
                all(record["observation"]["visible_walls"] == record["scene"]["walls"] for record in records)
            )
            self.assertTrue(all("teacher_path" not in record for record in records))

            protected_path = folder / "existing-obstacle.jsonl"
            protected_path.write_text("preserve this data\n", encoding="utf-8")
            protected_result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(protected_path),
                    "--seed",
                    "1601",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(protected_result.returncode, 1)
            self.assertEqual(protected_path.read_text(encoding="utf-8"), "preserve this data\n")

            verification = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(first_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(verification.returncode, 0, msg=verification.stdout)
            self.assertTrue(json.loads(verification.stdout)["valid"])

    def test_obstacle_verifier_rejects_wall_crossing_and_invalid_visible_map(self):
        """Obstacle samples cannot cross walls or report an incomplete wall observation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            dataset_path = folder / "obstacles.jsonl"
            created = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(dataset_path),
                    "--seed",
                    "1601",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(created.returncode, 0, msg=created.stderr)
            record = json.loads(dataset_path.read_text(encoding="utf-8").splitlines()[0])
            record["episode_id"] = "illegal-wall-crossing"
            record["step_index"] = 0
            record["observation"]["position"] = {"x": 2, "y": 0}
            record["action"]["input_event"] = "right"
            dataset_path.write_text(json.dumps(record) + "\n", encoding="utf-8")

            crossed = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(dataset_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(crossed.returncode, 1)
            self.assertIn("crosses a wall", json.loads(crossed.stdout)["errors"][0]["error"])

            record["sample_id"] = "invalid-visible-map"
            record["observation"]["visible_walls"] = record["scene"]["walls"][1:]
            dataset_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            invalid_map = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(dataset_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(invalid_map.returncode, 1)
            self.assertIn("visible_walls must match", json.loads(invalid_map.stdout)["errors"][0]["error"])

    def test_diverse_obstacle_export_covers_orientations_and_multiple_barriers(self):
        """The opt-in schema 3 export should be deterministic and include varied layouts."""
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            first_path = folder / "diverse-a.jsonl"
            second_path = folder / "diverse-b.jsonl"
            summary = None
            for output_path in (first_path, second_path):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(MOCK_APP_PATH),
                        "--record-diverse-obstacle-demonstration",
                        str(output_path),
                        "--seed",
                        "1801",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, msg=result.stderr)
                if output_path == first_path:
                    summary = json.loads(result.stdout)

            self.assertEqual(first_path.read_bytes(), second_path.read_bytes())
            self.assertEqual(summary["schema_version"], "3.0.0")
            self.assertEqual(len(summary["scenario_ids"]), 14)
            self.assertGreater(summary["sample_count"], 2394)
            self.assertGreater(summary["episode_count"], 336)

            records = [
                json.loads(line)
                for line in first_path.read_text(encoding="utf-8").splitlines()
            ]
            scenes = {}
            for record in records:
                scenes.setdefault(record["scenario_id"], record["scene"])
            diverse_scenes = {
                scenario_id: scenes[scenario_id]
                for scenario_id in summary["scenario_ids"]
                if scenario_id.startswith(("train-diverse-", "holdout-diverse-"))
            }
            self.assertEqual(len(diverse_scenes), 8)
            has_horizontal = False
            has_vertical = False
            for scenario_id, scene in diverse_scenes.items():
                walls = {(wall["x"], wall["y"]) for wall in scene["walls"]}
                self.assertEqual(len(walls), len(scene["walls"]))
                row_counts = {
                    y: sum(1 for x in range(scene["width"]) if (x, y) in walls)
                    for y in range(scene["height"])
                }
                column_counts = {
                    x: sum(1 for y in range(scene["height"]) if (x, y) in walls)
                    for x in range(scene["width"])
                }
                has_horizontal |= any(
                    count == scene["width"] - 1 for count in row_counts.values()
                )
                has_vertical |= any(
                    count == scene["height"] - 1 for count in column_counts.values()
                )
                if "double" in scenario_id or "mixed" in scenario_id:
                    self.assertGreater(len(walls), 8)
            self.assertTrue(has_horizontal)
            self.assertTrue(has_vertical)

            verification = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--verify-demonstration",
                    str(first_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(verification.returncode, 0, msg=verification.stdout)
            self.assertTrue(json.loads(verification.stdout)["valid"])

            protected_path = folder / "existing-diverse.jsonl"
            protected_path.write_text("preserve this data\n", encoding="utf-8")
            protected_result = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-diverse-obstacle-demonstration",
                    str(protected_path),
                    "--seed",
                    "1801",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(protected_result.returncode, 1)
            self.assertEqual(
                protected_path.read_text(encoding="utf-8"), "preserve this data\n"
            )

            conflict = subprocess.run(
                [
                    sys.executable,
                    str(MOCK_APP_PATH),
                    "--record-obstacle-demonstration",
                    str(folder / "legacy.jsonl"),
                    "--record-diverse-obstacle-demonstration",
                    str(folder / "other.jsonl"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(conflict.returncode, 2)
            self.assertIn("Select only one demonstration", conflict.stderr)

    def test_synthetic_demonstration_writers_publish_exact_text_mode_bytes(self):
        """All synthetic JSONL writers use verified bytes and preserve newline policy."""
        writers = (
            ("paired.jsonl", mock_app.record_demonstration, ()),
            ("grid.jsonl", mock_app.record_grid_demonstration, (31,)),
            ("obstacle.jsonl", mock_app.record_obstacle_demonstration, (1601,)),
            ("diverse.jsonl", mock_app.record_diverse_obstacle_demonstration, (1801,)),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = Path(tmpdir)
            writes = {}

            def verified_spy(path, data):
                writes[Path(path)] = data
                return write_verified_exclusive(path, data)

            summaries = {}
            from unittest.mock import patch

            with patch.object(mock_app, "write_verified_exclusive", side_effect=verified_spy):
                for filename, writer, args in writers:
                    output = folder / filename
                    summaries[output] = writer(output, *args)

            newline = os.linesep.encode("ascii")
            for output, summary in summaries.items():
                raw = output.read_bytes()
                self.assertEqual(raw, writes[output])
                self.assertTrue(raw.endswith(newline))
                self.assertEqual(raw.count(newline), summary["sample_count"])
                if os.linesep == "\r\n":
                    self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
                else:
                    self.assertNotIn(b"\r", raw)
                lines = raw.decode("utf-8").splitlines()
                self.assertEqual(len(lines), summary["sample_count"])
                self.assertTrue(all(isinstance(json.loads(line), dict) for line in lines))

            protected = folder / "protected.jsonl"
            original = b"preserve this synthetic file\r\n"
            protected.write_bytes(original)
            with self.assertRaises(FileExistsError):
                mock_app.record_grid_demonstration(protected, 31)
            self.assertEqual(protected.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode

# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_beta_package
# Layout: OpenAI-Codex_layout_architect
