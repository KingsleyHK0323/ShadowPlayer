"""Hosted anonymous-pipe regression for the direction checkpoints.

Only the checkpoint function is called in the child. No window or input
adapter is constructed. OpenAI-Codex_native111_pipe_qa
"""

from __future__ import annotations

import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest


# Fixed child program. The sole argument locates the checkout's Python package
# because isolated mode ignores PYTHONPATH. No protocol data is evaluated.
_CHILD = r"""
import sys
sys.path.insert(0, sys.argv[1])
from shadowplayer_worker.app.native_direction import _direction_checkpoint

def report(stage, accepted):
    stream = sys.stdout.buffer
    stream.write((stage + (":go\n" if accepted else ":stop\n")).encode("ascii"))
    stream.flush()

focus = _direction_checkpoint("focus")
report("focus", focus)
if focus:
    press = _direction_checkpoint("press")
    report("press", press)
"""

_MARKERS = {
    "focus": b"!sp-direction-focus-v1\n",
    "press": b"!sp-direction-press-v1\n",
}
_GO = b"!sp-direction-go-v1\n"
_STOP = b"!sp-direction-stop-v1\n"
_BAD = b"!sp-direction-invalid-v1\n"
_HOSTED = (
    sys.platform in ("win32", "linux")
    and os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
)


@unittest.skipUnless(_HOSTED, "requires a GitHub-hosted Windows or Linux runner")
class NativeCheckpointPipeTests(unittest.TestCase):
    def _exchange(self, steps):
        source = str(Path(__file__).resolve().parents[3] / "src" / "python")
        try:
            process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", _CHILD, source],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError:
            self.fail("Could not start the isolated checkpoint child")

        lines = queue.Queue(maxsize=8)
        workers = []
        deadline = time.monotonic() + 15.0

        def remaining():
            return max(0.0, deadline - time.monotonic())

        def read_lines():
            try:
                while True:
                    line = process.stdout.readline(128)
                    lines.put_nowait(line)
                    if not line:
                        return
            except (OSError, ValueError, queue.Full):
                return

        def receive(expected):
            try:
                line = lines.get(timeout=remaining())
            except queue.Empty:
                self.fail("Timed out reading checkpoint protocol")
            # Do not include arbitrary child output in failure messages.
            self.assertTrue(line == expected, "Unexpected checkpoint protocol line")

        def send(reply):
            written = []

            def write_reply():
                try:
                    pending = memoryview(reply)
                    while pending:
                        count = process.stdin.write(pending)
                        if not count:
                            return
                        pending = pending[count:]
                    process.stdin.flush()
                    written.append(True)
                except (OSError, ValueError):
                    return

            worker = threading.Thread(target=write_reply, daemon=True)
            workers.append(worker)
            worker.start()
            worker.join(remaining())
            self.assertTrue(not worker.is_alive() and bool(written),
                            "Checkpoint reply failed or timed out")

        reader = threading.Thread(target=read_lines, daemon=True)
        workers.append(reader)
        try:
            reader.start()
            for stage, reply, accepted in steps:
                receive(_MARKERS[stage])
                send(reply)
                suffix = b":go\n" if accepted else b":stop\n"
                receive(stage.encode("ascii") + suffix)
            receive(b"")
            try:
                code = process.wait(timeout=remaining())
            except subprocess.TimeoutExpired:
                self.fail("Checkpoint child did not exit")
            self.assertTrue(code == 0, "Checkpoint child exited unsuccessfully")
        finally:
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=3)
            finally:
                for worker in workers:
                    worker.join(timeout=3)
                process.stdin.close()
                process.stdout.close()

    def test_both_checkpoints_accept(self):
        self._exchange((("focus", _GO, True), ("press", _GO, True)))

    def test_focus_rejection_stops_before_press(self):
        self._exchange((("focus", _STOP, False),))

    def test_press_rejection_stops_after_focus(self):
        self._exchange((("focus", _GO, True), ("press", _STOP, False)))

    def test_malformed_reply_is_rejected(self):
        self._exchange((("focus", _BAD, False),))


if __name__ == "__main__":
    unittest.main()
