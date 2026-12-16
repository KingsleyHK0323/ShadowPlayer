"""End-to-end integration tests for ShadowPlayer .NET Host <-> Python worker.

Run with: python -m unittest tests.python.integration.test_e2e_host_worker
           (or: python tests/python/integration/test_e2e_host_worker.py)
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[3]
WORKER_DIR = SOURCE_ROOT / "src" / "python" / "shadowplayer_worker"
HOST_PROJECT = SOURCE_ROOT / "src" / "dotnet" / "ShadowPlayer.Host" / "ShadowPlayer.Host.csproj"
PYTHON_EXE = sys.executable


class TestHostWorkerIntegration(unittest.TestCase):
    """Tests that the .NET Host can launch the Python worker and validate --health."""

    def _run_host(self, python_exe: str = PYTHON_EXE, worker_dir: Path = WORKER_DIR):
        """Run the .NET Host with the Python worker --health check."""
        cmd = [
            "dotnet",
            "run",
            "--project",
            str(HOST_PROJECT),
            "--",
            python_exe,
            str(worker_dir),
        ]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

    def test_host_runs_worker_health_and_returns_zero(self):
        """Host should exit 0 when worker --health succeeds."""
        result = self._run_host()
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("is available", result.stdout)

    def test_host_validates_health_json_fields(self):
        """Host output should confirm protocol version, identity, and availability."""
        result = self._run_host()
        self.assertEqual(result.returncode, 0)
        self.assertIn("protocol 1.0.0", result.stdout)
        self.assertIn("shadowplayer-worker-python", result.stdout)

    def test_host_returns_error_when_python_missing(self):
        """Host should return error code 3 when python executable is not found."""
        result = self._run_host(python_exe="nonexistent-python.exe")
        self.assertEqual(result.returncode, 3, msg=result.stdout)
        self.assertIn("Python executable not found", result.stderr)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenCode
# Layout: OpenAI-Codex_layout_architect
