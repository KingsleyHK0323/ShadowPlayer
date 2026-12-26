"""Hosted Linux/Xvfb check for one synthetic, self-owned Practice window.

Run explicitly in a Linux CI job with an isolated Xvfb display. This script
never enumerates or captures an unrelated window.

OpenAI-Codex_LinuxPractice
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from unittest.mock import patch

SOURCE_ROOT = Path(__file__).resolve().parents[3]
PYTHON_SOURCE = SOURCE_ROOT / "src" / "python"
if str(PYTHON_SOURCE) not in sys.path:
    sys.path.insert(0, str(PYTHON_SOURCE))


WINDOW_TITLE = "ShadowPlayer Practice"
WINDOW_SIZE = (480, 300)


# Only fixed host codes may appear in hosted diagnostics.
_LAUNCH_FAILURE_CODES = frozenset({
    "spawn", "pipe_io", "pipe_eof", "protocol", "identity", "launch_timeout",
    "child_protocol_error", "child_window_error", "child_launch_timeout",
    "child_backend_error", "child_image_dependency",
    "child_backend_dependency", "child_display_error", "child_early_exit",
    "child_window_tk_error", "child_window_image_error", "child_window_map_error",
    "child_window_identity_error",
    "child_step_timeout", "child_idle_timeout", "child_target_closed", "unknown",
})

def _verified_target(api, handle, pid):
    from shadowplayer_worker.practice.practice_host import practice_window_class_matches

    target = api.identify(handle)
    return (
        target is not None
        and type(getattr(target, "handle", None)) is int
        and target.handle == handle
        and type(getattr(target, "pid", None)) is int
        and target.pid == pid
        and type(getattr(target, "thread", None)) is int
        and target.thread > 0
        and getattr(target, "title", None) == WINDOW_TITLE
        and practice_window_class_matches(getattr(target, "kind", None))
        and getattr(target, "size", None) == WINDOW_SIZE
        and getattr(target, "geometry", None) is not None
    )


def _bundle_arguments(arguments):
    if not arguments:
        return None
    if len(arguments) != 2 or arguments[0] != "--bundle-root":
        raise ValueError
    root = Path(arguments[1])
    if not root.is_absolute() or root.is_symlink():
        raise ValueError
    root = root.resolve(strict=True)
    host_path = root / "ShadowPlayer"
    child_path = root / "ShadowPlayerPractice"
    if host_path.is_symlink() or child_path.is_symlink():
        raise ValueError
    host = host_path.resolve(strict=True)
    child = child_path.resolve(strict=True)
    if (host.parent != root or child.parent != root or not host.is_file()
            or not child.is_file() or not os.access(child, os.X_OK)):
        raise ValueError
    return host


def _stop_owned_host(host):
    """Stop and reap only the child owned by this host."""
    process = host._process
    host.stop()
    if process is None:
        raise RuntimeError
    try:
        process.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=2.0)
        raise RuntimeError from None
    if process.poll() is None:
        raise RuntimeError

def main(argv=None) -> int:
    if not sys.platform.startswith("linux") or not os.environ.get("DISPLAY"):
        print("SHADOWPLAYER_LINUX_PRACTICE_FAILED stage=display")
        return 1
    try:
        bundle_host = _bundle_arguments(sys.argv[1:] if argv is None else list(argv))
    except (OSError, RuntimeError, ValueError):
        print("SHADOWPLAYER_LINUX_PRACTICE_FAILED stage=bundle")
        return 1

    host = None
    stop_attempted = False
    before = None
    after = None
    stage = "imports"
    try:
        from shadowplayer_worker.devices.linux_windows import LinuxWindows
        from shadowplayer_worker.practice.practice_host import PracticeHost, PracticeHostError
        from shadowplayer_worker.practice.practice_target import (
            FRAME_HEIGHT,
            FRAME_WIDTH,
            MIN_STEP_INTERVAL_SECONDS,
        )

        api = LinuxWindows()
        stage = "launch"
        try:
            if bundle_host is None:
                host = PracticeHost.launch(
                    secrets.token_hex(16), "dry", 0, api=api,
                )
            else:
                with patch.object(sys, "frozen", True, create=True), \
                        patch.object(sys, "executable", str(bundle_host)):
                    host = PracticeHost.launch(
                        secrets.token_hex(16), "dry", 0, api=api,
                    )
        except PracticeHostError as failure:
            code = failure.code
            if type(code) is not str or code not in _LAUNCH_FAILURE_CODES:
                code = "unknown"
            print(f"SHADOWPLAYER_LINUX_PRACTICE_FAILED stage=launch code={code}")
            return 1
        handle = host.hwnd
        pid = host.pid
        if (type(handle) is not int or handle <= 0 or type(pid) is not int
                or pid <= 0 or not _verified_target(api, handle, pid)):
            stage = "identity"
            raise RuntimeError

        stage = "capture_before"
        before = api.render(handle, (FRAME_WIDTH, FRAME_HEIGHT))
        if before is None or getattr(before, "size", None) != WINDOW_SIZE:
            raise RuntimeError

        time.sleep(MIN_STEP_INTERVAL_SECONDS)
        stage = "step"
        status = host.send_step(0, 1, 1.0, authorize=lambda: True)
        if status != "running" or not _verified_target(api, handle, pid):
            raise RuntimeError

        stage = "capture_after"
        after = api.render(handle, (FRAME_WIDTH, FRAME_HEIGHT))
        if (after is None or getattr(after, "size", None) != WINDOW_SIZE
                or before.tobytes() == after.tobytes()):
            raise RuntimeError

        stage = "stop"
        stop_attempted = True
        _stop_owned_host(host)
        if api.identify(handle) is not None:
            raise RuntimeError
        print("SHADOWPLAYER_LINUX_PRACTICE_OK protocol=1 synthetic_frames=2 steps=1 stopped=1")
        return 0
    except BaseException:
        print(f"SHADOWPLAYER_LINUX_PRACTICE_FAILED stage={stage}")
        return 1
    finally:
        if before is not None:
            try:
                before.close()
            except Exception:
                pass
        if after is not None:
            try:
                after.close()
            except Exception:
                pass
        if host is not None and not stop_attempted:
            try:
                _stop_owned_host(host)
            except Exception:
                print("SHADOWPLAYER_LINUX_PRACTICE_FAILED stage=cleanup")


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SourceCode03
