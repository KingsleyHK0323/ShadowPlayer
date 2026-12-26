"""Own a bounded, private protocol connection to the first-party practice target.

OpenAI-Codex_beta_practice_host
OpenAI-Codex_SourceCode02
"""

from __future__ import annotations

import ctypes
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

_REAL_MONOTONIC = time.monotonic


PROTOCOL_VERSION = 1
PROTOCOL_LINE_LIMIT = 512
PRACTICE_WINDOW_TITLE = "ShadowPlayer Practice"
PRACTICE_WINDOW_CLASS = "ShadowPlayerPracticeV1"
LINUX_BACKEND_INIT_EXIT_CODE = 20
_LINUX_CHILD_EXIT_CODES = {
    20: "child_backend_error", 21: "child_image_dependency",
    22: "child_backend_dependency", 23: "child_display_error",
}
PRACTICE_CLIENT_SIZE = (480, 300)
_GROUP_LIMITS = {"training": 45, "dry": 20, "evaluation": 20}
_SESSION_PATTERN = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_PRACTICE_HOST_ERROR_CODES = frozenset({
    "spawn", "pipe_io", "pipe_eof", "protocol", "identity", "launch_timeout",
    "child_protocol_error", "child_window_error", "child_launch_timeout",
    "child_backend_error", "child_image_dependency",
    "child_backend_dependency", "child_display_error", "child_early_exit",
    "child_window_tk_error", "child_window_image_error", "child_window_map_error",
    "child_window_identity_error",
    "child_step_timeout", "child_idle_timeout", "child_target_closed", "unknown",
})
_CHILD_STARTUP_ERROR_CODES = {
    "protocol_error": "child_protocol_error",
    "window_error": "child_window_error",
    "window_tk_error": "child_window_tk_error",
    "window_image_error": "child_window_image_error",
    "window_map_error": "child_window_map_error",
    "window_identity_error": "child_window_identity_error",
    "launch_timeout": "child_launch_timeout",
    "step_timeout": "child_step_timeout",
    "idle_timeout": "child_idle_timeout",
    "target_closed": "child_target_closed",
}


class _DispatchPermit:
    """Linearize one action's final admission against permission revocation."""

    __slots__ = ("_lock", "_state", "_armed_at", "_remaining_ms")

    def __init__(self):
        self._lock = threading.Lock()
        self._state = "pending"
        self._armed_at = None
        self._remaining_ms = None

    @property
    def state(self):
        with self._lock:
            return self._state

    def arm(self, remaining_ms):
        if type(remaining_ms) is not int or remaining_ms < 0:
            return False
        with self._lock:
            if self._state != "pending":
                return False
            if self._armed_at is None:
                self._armed_at = _REAL_MONOTONIC()
                self._remaining_ms = remaining_ms
            else:
                elapsed_ms = max(0, int((_REAL_MONOTONIC() - self._armed_at) * 1000))
                self._remaining_ms = min(
                    self._remaining_ms, max(0, remaining_ms - elapsed_ms),
                )
            return True

    def admit(self, host_deadline):
        if type(host_deadline) not in (int, float) or not math.isfinite(host_deadline):
            return False
        with self._lock:
            if self._state != "pending":
                return False
            now = _REAL_MONOTONIC()
            if now >= host_deadline:
                self._state = "expired"
                return False
            if self._armed_at is not None:
                elapsed_ms = int((now - self._armed_at) * 1000)
                if elapsed_ms < 0 or elapsed_ms > self._remaining_ms:
                    self._state = "expired"
                    return False
            self._state = "admitted"
            return True

    def note_reply_received(self):
        with self._lock:
            if self._state == "admitted":
                self._state = "reply_received"
                return True
            if self._state == "revoked_after_admission":
                self._state = "revoked_after_reply"
            return False

    def acknowledge(self):
        with self._lock:
            if self._state == "reply_received":
                self._state = "acknowledged"
                return True
            if self._state == "revoked_after_reply":
                self._state = "revoked_after_acknowledgement"
            return False

    def accept(self):
        with self._lock:
            if self._state != "acknowledged":
                return False
            self._state = "accepted"
            return True

    def revoke(self):
        with self._lock:
            transitions = {
                "pending": "revoked_before_admission",
                "admitted": "revoked_after_admission",
                "reply_received": "revoked_after_reply",
                "acknowledged": "revoked_after_acknowledgement",
            }
            self._state = transitions.get(self._state, self._state)
            return self._state


def practice_window_class_matches(kind) -> bool:
    """Match the fixed native class and the exact Linux Tk spelling."""
    return type(kind) is str and (
        kind == PRACTICE_WINDOW_CLASS
        or (sys.platform == "linux" and kind == "Shadowplayerpracticev1")
    )


class PracticeHostError(RuntimeError):
    """A fail-closed error that never includes target or protocol contents."""

    def __init__(self, message, code="unknown"):
        super().__init__(message)
        self.code = code if type(code) is str and code in _PRACTICE_HOST_ERROR_CODES else "unknown"


class PracticeHost:
    """Manage one target process and one ordered JSONL request at a time."""

    _LAUNCH_TIMEOUT_SECONDS = 5.0
    _STEP_TIMEOUT_SECONDS = 0.450
    _MIN_STEP_INTERVAL_SECONDS = 0.250
    _INITIAL_IDLE_TIMEOUT_SECONDS = 90.0
    _INTERSTEP_TIMEOUT_SECONDS = 0.500
    _TERMINAL_IDLE_TIMEOUT_SECONDS = 90.0
    _WATCHDOG_POLL_SECONDS = 0.025
    _SHUTDOWN_GRACE_SECONDS = 0.100
    _SHUTDOWN_WAIT_SECONDS = 0.500

    def __init__(self, session_id, start_group, start_index, *, clock=time.monotonic,
                 api=None):
        self.session_id = session_id
        self.start_group = start_group
        self.start_index = start_index
        self._clock = clock
        self._api = api
        self._wire_session = None
        self._process = None
        self._pid = None
        self._hwnd = None
        self._opened_at = None
        self._opened_wall = None
        self._opened_real = None
        self._clock_lock = threading.Lock()
        self._last_clock_value = None
        self._last_step_at = None
        self._last_step_wall = None
        self._last_step_real = None
        self._finished_at = None
        self._finished_wall = None
        self._finished_real = None
        self._window_snapshot = None
        self._next_sequence = 1
        self._finished = False
        self._closed = threading.Event()
        self._wake_watchdog = threading.Event()
        self._state_lock = threading.Lock()
        self._dispatch_lock = threading.Lock()
        self._admission_lock = threading.Lock()
        self._active_dispatch_permit = None
        self._command_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._shutdown_started = False

    @property
    def pid(self):
        return self._pid

    @property
    def hwnd(self):
        return self._hwnd

    @staticmethod
    def _runtime_path(value, *, directory=False):
        if type(value) is not str or not value or "\x00" in value:
            raise ValueError
        candidate = Path(value)
        if not candidate.is_absolute():
            raise ValueError
        lexical = Path(os.path.abspath(value))
        if not lexical.is_absolute():
            raise ValueError
        resolved = lexical.resolve(strict=True)
        if directory:
            if not resolved.is_dir():
                raise ValueError
        elif not resolved.is_file():
            raise ValueError
        return lexical, resolved

    @classmethod
    def _source_python_selection(cls):
        """Select a real interpreter for a Windows venv without inheriting its environment."""
        if getattr(sys, "frozen", False) or sys.platform != "win32":
            return sys.executable, None
        try:
            prefix_path, prefix_real = cls._runtime_path(sys.prefix, directory=True)
            base_prefix_path, base_prefix_real = cls._runtime_path(
                sys.base_prefix, directory=True,
            )
            if os.path.normcase(str(prefix_real)) == os.path.normcase(str(base_prefix_real)):
                return sys.executable, None

            launcher_value = sys.executable
            launcher_path, _launcher_real = cls._runtime_path(launcher_value)
            base_value = getattr(sys, "_base_executable", None)
            base_path, base_real = cls._runtime_path(base_value)
            if (not launcher_path.is_relative_to(prefix_path)
                    or not base_path.is_relative_to(base_prefix_path)
                    or not base_real.is_relative_to(base_prefix_real)
                    or launcher_path.name.casefold() not in ("python.exe", "pythonw.exe")
                    or base_real.name.casefold() not in ("python.exe", "pythonw.exe")
                    or os.path.normcase(str(launcher_path)) == os.path.normcase(str(base_path))):
                raise ValueError
        except (OSError, RuntimeError, TypeError, ValueError):
            raise PracticeHostError(
                "Practice target could not be started.", code="spawn",
            ) from None
        return str(base_real), launcher_value

    @classmethod
    def _child_launch_target(cls):
        """Return the fixed source or frozen child command and its working directory."""
        command, child_cwd, _venv_launcher = cls._child_launch_target_details()
        return command, child_cwd

    @classmethod
    def _child_launch_target_details(cls):
        """Return the fixed launch tuple, including the verified venv launcher path."""
        if getattr(sys, "frozen", False):
            try:
                host_executable = Path(sys.executable).resolve(strict=True)
                if sys.platform == "win32":
                    host_name = "ShadowPlayer.exe"
                    child_name = "ShadowPlayerPractice.exe"
                elif sys.platform.startswith("linux"):
                    host_name = "ShadowPlayer"
                    child_name = "ShadowPlayerPractice"
                else:
                    raise OSError("unsupported frozen practice platform")
                host_name_matches = (
                    host_executable.name.casefold() == host_name.casefold()
                    if sys.platform == "win32" else host_executable.name == host_name
                )
                if not host_executable.is_file() or not host_name_matches:
                    raise OSError("invalid frozen host executable")
                bundle_root = host_executable.parent
                child_executable = (bundle_root / child_name).resolve(strict=True)
                child_name_matches = (
                    child_executable.name.casefold() == child_name.casefold()
                    if sys.platform == "win32" else child_executable.name == child_name
                )
                if (child_executable.parent != bundle_root or not child_name_matches
                        or not child_executable.is_file()
                        or (sys.platform.startswith("linux")
                            and not os.access(child_executable, os.X_OK))):
                    raise OSError("invalid frozen practice child")
            except (OSError, RuntimeError, ValueError):
                raise PracticeHostError(
                    "Practice target could not be started.", code="spawn",
                ) from None
            return [str(child_executable), "--practice-child"], str(bundle_root), None

        source_python, venv_launcher = cls._source_python_selection()
        script_path = Path(__file__).absolute().parent / "practice_target.py"
        if not script_path.is_absolute() or script_path.parent != Path(__file__).absolute().parent:
            raise PracticeHostError("Practice target could not be started.", code="spawn")
        return (
            [source_python, "-B", "-I", str(script_path), "--practice-child"],
            str(script_path.parent),
            venv_launcher,
        )

    @classmethod
    def launch(cls, session_id, start_group, start_index, *, popen_factory=None,
               clock=time.monotonic, api=None):
        """Start one fixed child and finish its open handshake within five seconds.

        ``session_id`` must be generated with ``secrets.token_hex(16)``. It is
        validated and used for this protocol session without being logged.
        """
        cls._validate_launch_arguments(session_id, start_group, start_index, clock)
        deadline = cls._deadline_after(cls._LAUNCH_TIMEOUT_SECONDS, clock)
        if api is None:
            result, ready = {}, threading.Event()

            def create_api():
                try:
                    result["api"] = cls._default_window_api()
                except BaseException:
                    result["failed"] = True
                finally:
                    ready.set()

            threading.Thread(target=create_api, name="practice-host-api", daemon=True).start()
            if not cls._wait_until(ready, deadline, clock):
                raise PracticeHostError("Practice target startup timed out.", code="launch_timeout")
            if cls._deadline_remaining(deadline, clock) <= 0:
                raise PracticeHostError("Practice target startup timed out.", code="launch_timeout")
            if result.get("failed") or result.get("api") is None:
                raise PracticeHostError("Practice target window could not be verified.", code="identity")
            api = result["api"]
        if not callable(getattr(api, "identify", None)):
            raise PracticeHostError("Practice target could not be started.", code="identity")
        factory = subprocess.Popen if popen_factory is None else popen_factory
        if not callable(factory):
            raise PracticeHostError("Practice target could not be started.", code="spawn")

        host = cls(session_id, start_group, start_index, clock=clock, api=api)
        host._wire_session = session_id
        command, child_cwd, venv_launcher = cls._child_launch_target_details()
        environment = cls._minimal_environment()
        if venv_launcher is not None:
            environment["__PYVENV_LAUNCHER__"] = venv_launcher
        kwargs = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.DEVNULL,
            "shell": False,
            "close_fds": True,
            "cwd": child_cwd,
            "env": environment,
            "bufsize": 0,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if cls._deadline_remaining(deadline, clock) <= 0:
            raise PracticeHostError("Practice target startup timed out.", code="launch_timeout")

        spawned = threading.Event()
        spawn_result = {}

        def create_process():
            try:
                process = factory(command, **kwargs)
                spawn_result["process"] = process
                host._attach_process(process)
            except BaseException:
                spawn_result["failed"] = True
            finally:
                spawned.set()

        threading.Thread(target=create_process, name="practice-host-start", daemon=True).start()
        if not cls._wait_until(spawned, deadline, clock):
            host.stop()
            raise PracticeHostError("Practice target startup timed out.", code="launch_timeout")
        process = spawn_result.get("process")
        if process is None or spawn_result.get("failed"):
            host.stop()
            raise PracticeHostError("Practice target could not be started.", code="spawn")
        try:
            host._validate_process_handles(process)
            host._ensure_process_running()
            request = host._encode_message({
                "v": PROTOCOL_VERSION,
                "session": host._wire_session,
                "seq": 0,
                "op": "open",
                "group": start_group,
                "index": start_index,
            })
            payload, opened_at = host._bounded_exchange(
                request, deadline, expected_sequence=0, opening=True,
            )
            if cls._deadline_remaining(deadline, clock) <= 0:
                raise PracticeHostError("Practice target startup timed out.", code="launch_timeout")
            host._hwnd = payload["hwnd"]
            (host._opened_at, host._opened_wall,
             host._opened_real) = opened_at
            host._start_watchdog()
            return host
        except PracticeHostError:
            host.stop()
            raise
        except BaseException:
            host.stop()
            raise PracticeHostError("Practice target handshake failed.", code="unknown") from None

    def is_alive(self):
        """Return whether this host still owns a live, usable child process."""
        if self._closed.is_set():
            return False
        process = self._process
        if process is None:
            return False
        try:
            if process.poll() is None:
                return True
        except BaseException:
            pass
        self.stop()
        return False

    def send_step(self, frame_id, sequence, action, *, authorize):
        """Send one action through a bounded, GUI-free authorization callback.

        The callback runs on the transport worker immediately before the write,
        must be thread-safe, and must return exactly True to authorize it.
        """
        if not self._command_lock.acquire(blocking=False):
            self.stop()
            raise PracticeHostError("Practice target command failed.")
        try:
            return self._send_step_locked(frame_id, sequence, action, authorize=authorize)
        finally:
            self._command_lock.release()

    def _send_step_locked(self, frame_id, sequence, action, *, authorize):
        try:
            deadline = self._deadline_after(self._STEP_TIMEOUT_SECONDS, self._clock)
            self._check_deadline(deadline)
            self._ensure_process_running()
            self._ensure_not_idle_expired()
            if self._finished:
                raise PracticeHostError("Practice target command failed.")
            if type(sequence) is not int or sequence != self._next_sequence:
                raise PracticeHostError("Practice target command failed.")
            if type(frame_id) is not int or frame_id != sequence - 1:
                raise PracticeHostError("Practice target command failed.")
            if type(action) not in (int, float) or not math.isfinite(action):
                raise PracticeHostError("Practice target command failed.")
            if action < -1 or action > 1 or not callable(authorize):
                raise PracticeHostError("Practice target command failed.")
            try:
                permit = getattr(authorize, "_practice_dispatch_permit", None)
            except BaseException:
                raise PracticeHostError("Practice target authorization failed.") from None
            if permit is None:
                permit = _DispatchPermit()
            if type(permit) is not _DispatchPermit:
                raise PracticeHostError("Practice target authorization failed.")
            now_injected = self._now()
            now_wall = time.monotonic()
            if (self._last_step_wall is not None
                    and (now_injected - self._last_step_at < self._MIN_STEP_INTERVAL_SECONDS
                         or now_wall - self._last_step_wall < self._MIN_STEP_INTERVAL_SECONDS)):
                raise PracticeHostError("Practice target command failed.")
            line = self._encode_message({
                "v": PROTOCOL_VERSION,
                "session": self._wire_session,
                "seq": sequence,
                "op": "step",
                "frame": frame_id,
                "action": action,
            })
            payload, acknowledged_at = self._bounded_exchange(
                line, deadline, expected_sequence=sequence, opening=False,
                authorize=authorize, dispatch_permit=permit,
            )
            self._check_deadline(deadline)
            self._ensure_not_idle_expired()
            expected_status = "finished" if sequence == 18 else "running"
            self._check_deadline(deadline)
            self._ensure_not_idle_expired()
            now, now_wall, now_real = acknowledged_at
            with self._admission_lock:
                if (self._closed.is_set()
                        or self._active_dispatch_permit is not permit
                        or not permit.acknowledge()):
                    raise PracticeHostError("Practice target command failed.")
                self._next_sequence += 1
                self._last_step_at = now
                self._last_step_wall = now_wall
                self._last_step_real = now_real
                if sequence == 18:
                    self._finished = True
                    self._finished_at = now
                    self._finished_wall = now_wall
                    self._finished_real = now_real
                self._active_dispatch_permit = None
            self._wake_watchdog.set()
            return expected_status
        except PracticeHostError:
            self.stop()
            raise
        except BaseException:
            self.stop()
            raise PracticeHostError("Practice target command failed.") from None

    def stop(self):
        """Invalidate the host immediately and release only its own process async."""
        with self._admission_lock:
            self._closed.set()
            permit = self._active_dispatch_permit
            self._active_dispatch_permit = None
            if permit is not None:
                permit.revoke()
        self._wake_watchdog.set()
        self._schedule_shutdown(self._process)

    def _schedule_shutdown(self, process):
        if process is None:
            return
        with self._shutdown_lock:
            if self._shutdown_started:
                return
            self._shutdown_started = True

        def shutdown():
            def terminate_after_grace():
                time.sleep(self._SHUTDOWN_GRACE_SECONDS)
                try:
                    if process.poll() is None:
                        process.terminate()
                except BaseException:
                    pass

            try:
                threading.Thread(
                    target=terminate_after_grace,
                    name="practice-host-force-stop",
                    daemon=True,
                ).start()
            except BaseException:
                try:
                    process.terminate()
                except BaseException:
                    pass
            try:
                stream = getattr(process, "stdin", None)
                if stream is not None:
                    try:
                        stream.close()
                    except BaseException:
                        pass
                try:
                    process.wait(timeout=self._SHUTDOWN_GRACE_SECONDS)
                    return
                except BaseException:
                    pass
                try:
                    if process.poll() is None:
                        process.terminate()
                except BaseException:
                    return
                try:
                    process.wait(timeout=self._SHUTDOWN_WAIT_SECONDS)
                except BaseException:
                    pass
            finally:
                for name in ("stdout",):
                    stream = getattr(process, name, None)
                    if stream is not None:
                        try:
                            stream.close()
                        except BaseException:
                            pass

        try:
            threading.Thread(target=shutdown, name="practice-host-stop", daemon=True).start()
        except BaseException:
            try:
                process.terminate()
            except BaseException:
                pass

    def _attach_process(self, process):
        with self._state_lock:
            self._process = process
            try:
                self._pid = process.pid
            except BaseException:
                self._pid = None
            stopped = self._closed.is_set()
        if stopped:
            self._schedule_shutdown(process)

    @staticmethod
    def _validate_launch_arguments(session_id, start_group, start_index, clock):
        if (type(session_id) is not str
                or _SESSION_PATTERN.fullmatch(session_id) is None):
            raise PracticeHostError("Invalid practice host request.")
        if type(start_group) is not str or start_group not in _GROUP_LIMITS:
            raise PracticeHostError("Invalid practice host request.")
        if (type(start_index) is not int or start_index < 0
                or start_index >= _GROUP_LIMITS[start_group]):
            raise PracticeHostError("Invalid practice host request.")
        if not callable(clock):
            raise PracticeHostError("Invalid practice host request.")

    @staticmethod
    def _default_window_api():
        try:
            if sys.platform == "win32":
                from shadowplayer_worker.app.scope_preview import Windows
                return Windows()
            if sys.platform.startswith("linux"):
                from shadowplayer_worker.devices.linux_windows import LinuxWindows
                return LinuxWindows()
            raise PracticeHostError("Practice target window could not be verified.", code="identity")
        except PracticeHostError:
            raise
        except BaseException:
            raise PracticeHostError(
                "Practice target window could not be verified.", code="identity",
            ) from None

    @staticmethod
    def _minimal_environment():
        if sys.platform.startswith("linux"):
            display = os.environ.get("DISPLAY")
            if (type(display) is not str or not display or len(display) > 1024
                    or "\x00" in display):
                raise PracticeHostError(
                    "Practice target window could not be verified.", code="identity",
                )
            environment = {"DISPLAY": display}
            authority = os.environ.get("XAUTHORITY")
            if authority is None:
                home = os.environ.get("HOME")
                if (type(home) is not str or not home or len(home) > 4096
                        or "\x00" in home or not os.path.isabs(home)):
                    raise PracticeHostError(
                        "Practice target window could not be verified.", code="identity",
                    )
                # Match python-xlib's default without forwarding HOME or opening the file.
                authority = os.path.join(home, ".Xauthority")
            if (type(authority) is not str or not authority or len(authority) > 4096
                    or "\x00" in authority or not os.path.isabs(authority)):
                raise PracticeHostError(
                    "Practice target window could not be verified.", code="identity",
                )
            environment["XAUTHORITY"] = authority
            return environment
        if sys.platform != "win32":
            raise PracticeHostError("Practice target window could not be verified.", code="identity")
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if not isinstance(system_root, str) or not system_root or "\x00" in system_root:
            system_root = r"C:\Windows"
        return {"SystemRoot": system_root, "WINDIR": system_root}

    @classmethod
    def _deadline_after(cls, duration, clock):
        return (
            cls._read_clock(time.monotonic) + duration,
            cls._read_clock(clock) + duration,
            cls._read_clock(_REAL_MONOTONIC) + duration,
        )

    @classmethod
    def _deadline_remaining(cls, deadline, clock):
        return min(
            deadline[0] - cls._read_clock(time.monotonic),
            deadline[1] - cls._read_clock(clock),
            deadline[2] - cls._read_clock(_REAL_MONOTONIC),
        )

    @classmethod
    def _wait_until(cls, event, deadline, clock):
        while True:
            if event.is_set():
                return True
            remaining = cls._deadline_remaining(deadline, clock)
            if remaining <= 0:
                return event.is_set()
            if event.wait(min(remaining, 0.01)):
                return True

    def _check_deadline(self, deadline):
        if self._deadline_remaining(deadline, self._clock) <= 0:
            raise PracticeHostError("Practice target operation timed out.")

    @staticmethod
    def _validate_process_handles(process):
        if (type(getattr(process, "pid", None)) is not int or process.pid <= 0
                or getattr(process, "stdin", None) is None
                or getattr(process, "stdout", None) is None
                or getattr(process, "stderr", None) is not None):
            raise PracticeHostError("Practice target process could not be verified.", code="identity")

    def _ensure_process_running(self):
        if self._closed.is_set() or self._process is None:
            raise PracticeHostError("Practice target is no longer available.")
        try:
            if self._process.poll() is not None:
                raise PracticeHostError("Practice target is no longer available.")
        except PracticeHostError:
            raise
        except BaseException:
            raise PracticeHostError("Practice target is no longer available.") from None

    def _now(self):
        with self._clock_lock:
            value = self._read_clock(self._clock)
            if self._last_clock_value is not None and value < self._last_clock_value:
                raise PracticeHostError("Practice host clock moved backwards.")
            self._last_clock_value = value
            return value

    @staticmethod
    def _read_clock(clock):
        try:
            value = clock()
        except BaseException:
            raise PracticeHostError("Practice host clock is unavailable.") from None
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except BaseException:
            valid = False
        if not valid:
            raise PracticeHostError("Practice host clock is unavailable.")
        return float(value)

    def _validate_window(self, hwnd, expected_pid):
        if (type(hwnd) is not int or hwnd <= 0
                or type(expected_pid) is not int or expected_pid <= 0):
            raise PracticeHostError("Practice target window could not be verified.")
        try:
            identity = self._api.identify(hwnd)
            matches = (
                identity is not None
                and type(getattr(identity, "handle", None)) is int
                and identity.handle == hwnd
                and type(getattr(identity, "pid", None)) is int
                and identity.pid == expected_pid
                and type(getattr(identity, "thread", None)) is int
                and identity.thread > 0
                and getattr(identity, "title", None) == PRACTICE_WINDOW_TITLE
                and practice_window_class_matches(getattr(identity, "kind", None))
                and getattr(identity, "size", None) == PRACTICE_CLIENT_SIZE
                and getattr(identity, "geometry", None) is not None
            )
            if matches:
                snapshot = (
                    identity.handle, identity.pid, identity.thread, identity.title,
                    identity.kind, identity.size, identity.geometry,
                )
                previous = self._window_snapshot
                if previous is None:
                    self._window_snapshot = snapshot
                else:
                    matches = (
                        previous[:6] == snapshot[:6]
                        and self._same_window_geometry(previous[6], snapshot[6])
                    )
        except BaseException:
            matches = False
        if not matches:
            raise PracticeHostError("Practice target window could not be verified.", code="identity")

    def _bounded_exchange(self, line, deadline, *, expected_sequence, opening,
                          authorize=None, dispatch_permit=None):
        process = self._process
        if not opening:
            if type(dispatch_permit) is not _DispatchPermit:
                raise PracticeHostError("Practice target authorization failed.")
            with self._admission_lock:
                if (self._closed.is_set()
                        or self._active_dispatch_permit is not None):
                    raise PracticeHostError("Practice target command failed.")
                self._active_dispatch_permit = dispatch_permit
        completed = threading.Event()
        outcome = {}

        def transact():
            try:
                self._check_deadline(deadline)
                if not opening:
                    self._ensure_not_idle_expired()
                if self._closed.is_set():
                    raise PracticeHostError("Practice target command failed.")
                self._ensure_process_running()
                try:
                    input_stream = process.stdin
                    writer = input_stream.write
                    flush = getattr(input_stream, "flush", None)
                    output_stream = process.stdout
                    reader = output_stream.readline
                except BaseException:
                    raise PracticeHostError(
                        "Practice target command failed.", code="pipe_io",
                    ) from None
                self._check_deadline(deadline)
                if not opening:
                    self._ensure_not_idle_expired()
                if self._closed.is_set():
                    raise PracticeHostError("Practice target command failed.")
                self._ensure_process_running()
                if not opening:
                    self._validate_window(self._hwnd, self._pid)
                    self._check_deadline(deadline)
                    self._ensure_not_idle_expired()
                    if self._closed.is_set():
                        raise PracticeHostError("Practice target command failed.")
                    try:
                        permitted = authorize()
                    except BaseException:
                        raise PracticeHostError(
                            "Practice target authorization failed."
                        ) from None
                    if permitted is not True or self._closed.is_set():
                        raise PracticeHostError("Practice target authorization failed.")
                    self._check_deadline(deadline)
                    self._ensure_not_idle_expired()
                    self._now()
                    with self._admission_lock:
                        if (self._closed.is_set()
                                or self._active_dispatch_permit is not dispatch_permit
                                or not dispatch_permit.admit(deadline[2])):
                            raise PracticeHostError("Practice target authorization failed.")
                else:
                    self._check_deadline(deadline)
                    if self._closed.is_set():
                        raise PracticeHostError("Practice target command failed.")
                try:
                    written = writer(line)
                    if written != len(line):
                        raise PracticeHostError(
                            "Practice target command failed.", code="pipe_io",
                        )
                    if callable(flush):
                        flush()
                except PracticeHostError:
                    raise
                except BaseException:
                    raise PracticeHostError(
                        "Practice target command failed.", code="pipe_io",
                    ) from None
                self._check_deadline(deadline)
                if not opening:
                    self._ensure_not_idle_expired()
                if self._closed.is_set():
                    raise PracticeHostError("Practice target command failed.")
                try:
                    response = reader(PROTOCOL_LINE_LIMIT + 1)
                except BaseException:
                    raise PracticeHostError(
                        "Practice target command failed.", code="pipe_io",
                    ) from None
                if type(response) is bytes and not response:
                    if opening and sys.platform == "linux":
                        remaining = self._deadline_remaining(deadline, self._clock)
                        exit_code = None
                        if remaining > 0:
                            try:
                                exit_code = process.wait(timeout=min(0.1, remaining))
                            except (AttributeError, OSError, subprocess.TimeoutExpired):
                                pass
                        if type(exit_code) is int:
                            raise PracticeHostError(
                                "Practice target could not be started.",
                                code=_LINUX_CHILD_EXIT_CODES.get(exit_code, "child_early_exit"),
                            )
                    raise PracticeHostError(
                        "Practice target protocol error.", code="pipe_eof",
                    )
                acknowledged_at = (
                    self._now(), time.monotonic(), _REAL_MONOTONIC(),
                )
                self._check_deadline(deadline)
                if not opening:
                    self._ensure_not_idle_expired()
                payload = self._parse_line(
                    response, expected_sequence=expected_sequence, opening=opening,
                )
                expected_status = (
                    "idle" if opening else
                    ("finished" if expected_sequence == 18 else "running")
                )
                if payload["status"] != expected_status:
                    raise PracticeHostError("Practice target protocol error.", code="protocol")
                self._ensure_process_running()
                if opening:
                    self._validate_window(payload["hwnd"], process.pid)
                self._check_deadline(deadline)
                if not opening:
                    self._ensure_not_idle_expired()
                    if not dispatch_permit.note_reply_received():
                        raise PracticeHostError("Practice target command failed.")
                outcome["payload"] = payload
                outcome["acknowledged_at"] = acknowledged_at
            except PracticeHostError as error:
                outcome["error"] = str(error)
                outcome["error_code"] = error.code
            except BaseException:
                outcome["error"] = "Practice target command failed."
                outcome["error_code"] = "unknown"
            finally:
                completed.set()

        threading.Thread(target=transact, name="practice-host-io", daemon=True).start()
        remaining = self._deadline_remaining(deadline, self._clock)
        if remaining <= 0 or not completed.wait(remaining):
            self.stop()
            raise PracticeHostError(
                "Practice target operation timed out.",
                code="launch_timeout" if opening else "unknown",
            )
        try:
            self._check_deadline(deadline)
            if not opening:
                self._ensure_not_idle_expired()
        except PracticeHostError:
            self.stop()
            raise
        if outcome.get("error"):
            raise PracticeHostError(
                outcome["error"], code=outcome.get("error_code", "unknown"),
            )
        if self._closed.is_set():
            raise PracticeHostError("Practice target command failed.")
        return outcome["payload"], outcome["acknowledged_at"]

    @staticmethod
    def _same_window_geometry(expected, current):
        try:
            from shadowplayer_worker.devices.window_geometry import same_window_geometry
            return same_window_geometry(expected, current) is True
        except BaseException:
            return False

    def _parse_line(self, line, *, expected_sequence, opening):
        if (type(line) is not bytes or not line or len(line) > PROTOCOL_LINE_LIMIT
                or not line.endswith(b"\n") or line.count(b"\n") != 1
                or b"\r" in line or any(byte > 0x7f for byte in line)):
            raise PracticeHostError("Practice target protocol error.", code="protocol")

        def reject_duplicates(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError
                result[key] = value
            return result

        try:
            payload = json.loads(
                line[:-1].decode("ascii"),
                object_pairs_hook=reject_duplicates,
                parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
            )
        except BaseException:
            raise PracticeHostError("Practice target protocol error.", code="protocol") from None
        if (opening and type(payload) is dict
                and set(payload) == {"v", "session", "seq", "status", "error"}
                and type(payload.get("v")) is int
                and payload["v"] == PROTOCOL_VERSION
                and type(payload.get("session")) is str
                and payload["session"] == self._wire_session
                and type(payload.get("seq")) is int
                and payload["seq"] == expected_sequence == 0
                and type(payload.get("status")) is str
                and payload["status"] == "stopped"
                and type(payload.get("error")) is str
                and payload["error"] in _CHILD_STARTUP_ERROR_CODES):
            raise PracticeHostError(
                "Practice target protocol error.",
                code=_CHILD_STARTUP_ERROR_CODES[payload["error"]],
            )
        expected_keys = {"v", "session", "seq", "status", "hwnd"} if opening else {
            "v", "session", "seq", "status",
        }
        if (type(payload) is not dict or set(payload) != expected_keys
                or type(payload.get("v")) is not int or payload["v"] != PROTOCOL_VERSION
                or type(payload.get("session")) is not str
                or payload["session"] != self._wire_session
                or type(payload.get("seq")) is not int
                or payload["seq"] != expected_sequence
                or type(payload.get("status")) is not str):
            raise PracticeHostError("Practice target protocol error.", code="protocol")
        if opening:
            hwnd = payload.get("hwnd")
            if (type(hwnd) is not int or hwnd <= 0
                    or hwnd >= 1 << (8 * ctypes.sizeof(ctypes.c_void_p))
                    or payload["status"] != "idle"):
                raise PracticeHostError("Practice target protocol error.", code="protocol")
        elif payload["status"] not in ("running", "finished"):
            raise PracticeHostError("Practice target protocol error.", code="protocol")
        return payload

    @staticmethod
    def _encode_message(message):
        try:
            line = (json.dumps(message, ensure_ascii=True, allow_nan=False,
                                separators=(",", ":")) + "\n").encode("ascii")
        except BaseException:
            raise PracticeHostError("Invalid practice host request.") from None
        if not line or len(line) > PROTOCOL_LINE_LIMIT or line.count(b"\n") != 1:
            raise PracticeHostError("Invalid practice host request.")
        return line

    def _ensure_not_idle_expired(self):
        now_injected = self._now()
        now_wall = self._read_clock(time.monotonic)
        now_real = self._read_clock(_REAL_MONOTONIC)
        if self._finished:
            if (now_injected - self._finished_at >= self._TERMINAL_IDLE_TIMEOUT_SECONDS
                    or now_wall - self._finished_wall >= self._TERMINAL_IDLE_TIMEOUT_SECONDS
                    or now_real - self._finished_real >= self._TERMINAL_IDLE_TIMEOUT_SECONDS):
                raise PracticeHostError("Practice target idle timeout.")
        elif self._last_step_at is None:
            if (now_injected - self._opened_at >= self._INITIAL_IDLE_TIMEOUT_SECONDS
                    or now_wall - self._opened_wall >= self._INITIAL_IDLE_TIMEOUT_SECONDS
                    or now_real - self._opened_real >= self._INITIAL_IDLE_TIMEOUT_SECONDS):
                raise PracticeHostError("Practice target idle timeout.")
        elif (now_injected - self._last_step_at >= self._INTERSTEP_TIMEOUT_SECONDS
              or now_wall - self._last_step_wall >= self._INTERSTEP_TIMEOUT_SECONDS
              or now_real - self._last_step_real >= self._INTERSTEP_TIMEOUT_SECONDS):
            raise PracticeHostError("Practice target idle timeout.")

    def _start_watchdog(self):
        def monitor():
            while not self._closed.is_set():
                try:
                    if self._process.poll() is not None:
                        self.stop()
                        return
                    self._ensure_not_idle_expired()
                except PracticeHostError:
                    self.stop()
                    return
                except BaseException:
                    self.stop()
                    return
                self._wake_watchdog.wait(self._WATCHDOG_POLL_SECONDS)
                self._wake_watchdog.clear()

        threading.Thread(target=monitor, name="practice-host-watch", daemon=True).start()


__all__ = ["PracticeHost", "PracticeHostError"]


# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
