"""Dependency-free tests for the ShadowPlayer game adapter interface.

Run with: python -m unittest tests.python.cli.test_game_adapter
           (or: python tests/python/cli/test_game_adapter.py)
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure the python source directory is on sys.path when run directly.
SOURCE_ROOT = Path(__file__).resolve().parents[3] / "src" / "python"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from shadowplayer_worker.cli.game_adapter import GameAdapter

class MockGameAdapter(GameAdapter):
    """A concrete implementation for interface testing."""

    def capture_screen(self, output_path: Path) -> dict:
        frame = {"captured": True, "width": 100, "height": 50}
        output_path.write_text(json.dumps(frame))
        return {
            "captured": True,
            "output": str(output_path),
        }

    def register_input(self, event: str) -> dict:
        return {"registered": True, "event": event}

    def save_progress(self, progress_file: Path, data: str) -> dict:
        progress_file.write_text(data)
        return {"saved": True, "to": str(progress_file)}

    def get_game_state(self) -> dict:
        return {"state": "running", "score": 0}


class TestGameAdapterInterface(unittest.TestCase):
    """Tests for the GameAdapter abstract interface."""

    def test_capture_screen_writes_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "frame.json"
            adapter = MockGameAdapter()
            result = adapter.capture_screen(output_path)
            self.assertTrue(result["captured"])
            self.assertTrue(output_path.exists())
            frame = json.loads(output_path.read_text())
            self.assertTrue(result["captured"])

    def test_register_input_reports_event(self):
        adapter = MockGameAdapter()
        result = adapter.register_input("key_down")
        self.assertTrue(result["registered"])
        self.assertEqual(result["event"], "key_down")

    def test_save_progress_writes_data(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            progress_file = Path(tmpdir) / "progress.json"
            result = MockGameAdapter().save_progress(progress_file, '{"score": 1}')
            self.assertTrue(result["saved"])
            self.assertEqual(progress_file.read_text(), '{"score": 1}')

    def test_get_game_state_returns_dict(self):
        adapter = MockGameAdapter()
        state = adapter.get_game_state()
        self.assertIn("state", state)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
