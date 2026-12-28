"""Hosted anonymous-pipe regression for the direction checkpoints.

Only the checkpoint function is called in the child. No window or input
adapter is constructed. OpenAI-Codex_native111_direct_pipe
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


# Fixed child program. The first argument locates the checkout's Python package
# because isolated mode ignores PYTHONPATH. Protocol data is never evaluated.
_CHILD = r"""
import os
import sys

def diagnostic(code):
    stream = sys.stdout.buffer
    stream.write(("!sp-test-" + code + "\n").encode("ascii"))
    stream.flush()

_ALLOWED = (
    "pipe_type", "pipe_info", "pipe_instance", "pipe_mode",
    "pipe_server_pid", "pipe_client_pid", "pipe_parent",
)

try:
    if sys.platform == "win32":
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(1, os.O_BINARY)
    sys.path.insert(0, sys.argv[1])
    from shadowplayer_worker.app.native_direction import (
        _checkpoint_pipes, _direction_checkpoint,
    )
except Exception:
    diagnostic("setup_failed")
    sys.exit(1)

# The argument is only an independent check of the actual parent identity.
parent_matches = sys.argv[2] == str(os.getppid())
negative = sys.argv[3] == "redirector-negative"

if sys.platform == "win32":
    try:
        _checkpoint_pipes()
    except Exception as exc:
        code = getattr(exc, "code", None)
        if type(code) is not str and len(exc.args) == 1:
            code = exc.args[0]
        if type(code) is not str or code not in _ALLOWED:
            code = "pipe_failed"
        if negative and not parent_matches and code == "pipe_parent":
            diagnostic("redirector_rejected")
            sys.exit(0)
        diagnostic(code)
        sys.exit(1)

# The negative probe must never enter either direction checkpoint.
if negative:
    if parent_matches:
        diagnostic("direct_parent")
        sys.exit(0)
    diagnostic("unexpected_accept")
    sys.exit(1)
if not parent_matches:
    diagnostic("parent_mismatch")
    sys.exit(1)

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

_DIAGNOSTICS = {
    b"!sp-test-pipe_type\n": "pipe type rejected",
    b"!sp-test-pipe_info\n": "pipe information rejected",
    b"!sp-test-pipe_instance\n": "pipe instance rejected",
    b"!sp-test-pipe_mode\n": "pipe mode rejected",
    b"!sp-test-pipe_server_pid\n": "pipe server endpoint rejected",
    b"!sp-test-pipe_client_pid\n": "pipe client endpoint rejected",
    b"!sp-test-pipe_parent\n": "pipe parent identity rejected",
    b"!sp-test-pipe_failed\n": "pipe setup failed",
    b"!sp-test-setup_failed\n": "checkpoint child setup failed",
    b"!sp-test-parent_mismatch\n": "checkpoint child parent rejected",
}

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


def _windows_base_executable():
    # A venv redirector creates an extra process. Launch only the exact base
    # python.exe so the pipe creator remains the child's actual parent.
    try:
        prefix = Path(sys.base_prefix)
        base = Path(sys._base_executable)
        if not prefix.is_absolute() or not base.is_absolute():
            return None
        prefix = prefix.resolve(strict=True)
        expected = (prefix / "python.exe").resolve(strict=True)
        resolved = base.resolve(strict=True)
        if (base.name.lower() != "python.exe" or expected.parent != prefix
                or resolved != expected or not expected.is_file()):
            return None
        return str(expected)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        return None


def _windows_venv_redirector_candidate():
    # Restrict the negative probe to the standard CPython venv layout.
    if sys.platform != "win32" or sys.implementation.name != "cpython":
        return False
    try:
        prefix = Path(sys.prefix)
        executable = Path(sys.executable)
        base = _windows_base_executable()
        if (base is None or not prefix.is_absolute()
                or not executable.is_absolute() or sys.prefix == sys.base_prefix):
            return False
        expected = prefix / "Scripts" / "python.exe"
        return (executable == expected and (prefix / "pyvenv.cfg").is_file()
                and expected.is_file() and not expected.is_symlink()
                and expected.resolve(strict=True) != Path(base))
    except (OSError, RuntimeError, TypeError, ValueError):
        return False


@unittest.skipUnless(_HOSTED, "requires a GitHub-hosted Windows or Linux runner")
class NativeCheckpointPipeTests(unittest.TestCase):
    def _exchange(self, steps):
        source = str(Path(__file__).resolve().parents[3] / "src" / "python")
        executable = sys.executable
        if sys.platform == "win32":
            executable = _windows_base_executable()
            self.assertTrue(executable is not None, "Base Python executable rejected")
        try:
            process = subprocess.Popen(
                [executable, "-I", "-B", "-S", "-c", _CHILD, source,
                 str(os.getpid()), "normal"],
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
            # Only exact, fixed diagnostic lines may appear in failure output.
            if line != expected:
                category = _DIAGNOSTICS.get(line)
                if category is None and line in (b"focus:stop\n", b"press:stop\n"):
                    category = "checkpoint stopped before expected marker"
                self.fail(category or "Unexpected checkpoint protocol line")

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

    def test_windows_venv_redirector_parent_is_rejected(self):
        if not _windows_venv_redirector_candidate():
            self.skipTest("requires a standard Windows CPython venv redirector")
        source = str(Path(__file__).resolve().parents[3] / "src" / "python")
        try:
            # Preserve the original venv launch form for this negative probe.
            process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", _CHILD, source,
                 str(os.getpid()), "redirector-negative"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0,
            )
        except OSError:
            process = None
        self.assertTrue(process is not None, "Redirector probe failed to start")
        output = []

        def read_probe():
            try:
                data = bytearray()
                while len(data) < 129:
                    part = process.stdout.read(129 - len(data))
                    if not part:
                        break
                    data.extend(part)
                output.append(bytes(data))
            except (OSError, ValueError):
                return

        reader = threading.Thread(target=read_probe, daemon=True)
        try:
            reader.start()
            # Keep stdin open until the child has checked both pipe endpoints.
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.fail("Redirector probe timed out")
            reader.join(timeout=3)
            self.assertTrue(not reader.is_alive() and bool(output),
                            "Redirector probe output unavailable")
            self.assertTrue(process.returncode == 0, "Redirector probe failed")
            if output[0] == b"!sp-test-direct_parent\n":
                self.skipTest("venv executable does not exhibit redirector parent behavior")
            # Exact output also excludes focus and press markers.
            self.assertTrue(output[0] == b"!sp-test-redirector_rejected\n",
                            "Redirector was not rejected before direction checkpoints")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            reader.join(timeout=3)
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
