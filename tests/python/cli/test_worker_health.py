"""Dependency-free tests for the ShadowPlayer Python worker.

Run with: python -m unittest tests.python.cli.test_worker_health
           (or: python tests/python/cli/test_worker_health.py)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKER_PATH = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "worker.py"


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

    def test_visual_play_is_exclusive(self):
        for other in ("--health", "--capture", "--get-game-state"):
            result = subprocess.run(
                [sys.executable, str(WORKER_PATH), "--visual-play", other],
                capture_output=True, text=True, timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("must be used on its own", result.stderr)

    def test_unknown_arg_returns_2(self):
        """Unknown arguments should exit 2."""
        result = subprocess.run(
            [sys.executable, str(WORKER_PATH), "--unknown"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode
# Visual play checks: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
