"""Offline tests for the bounded first-party practice host.

OpenAI-Codex_beta_practice_host
OpenAI-Codex_SourceCode02
OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

import inspect
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw


SOURCE_ROOT = Path(__file__).resolve().parents[3]
WORKER_DIR = SOURCE_ROOT / "src" / "python" / "shadowplayer_worker" / "practice"
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

import shadowplayer_worker.practice.practice_host as practice_host  # noqa: E402
import shadowplayer_worker.practice.practice_session as practice_session  # noqa: E402
from shadowplayer_worker.practice.practice_host import PracticeHost, PracticeHostError, _DispatchPermit
from shadowplayer_worker.app.practice_ui import PracticeRun  # noqa: E402
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry  # noqa: E402


PID = 24680
HWND = 0x12345
SESSION_ID = "0123456789abcdef0123456789abcdef"
REAL_MONOTONIC = time.monotonic


class FakeClock:
    def __init__(self, initial=2000.0):
        self._value = initial
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            return self._value

    def advance(self, seconds):
        with self._lock:
            self._value += seconds

    def set(self, value):
        with self._lock:
            self._value = value


class MemoryStdout:
    """A queue-backed byte stream that never creates an operating-system pipe."""

    def __init__(self):
        self._items = queue.Queue()
        self.closed = False
        self.on_read = None

    def feed(self, item):
        self._items.put(item)

    def readline(self, size=-1):
        item = self._items.get()
        if item is None:
            return b""
        callback = self.on_read
        if callable(callback):
            callback()
        if size >= 0 and len(item) > size:
            head, tail = item[:size], item[size:]
            self._items.put(tail)
            return head
        return item

    def close(self):
        self.closed = True
        self.feed(None)


class MemoryStdin:
    """A deterministic in-memory sink for the host's JSONL bytes."""

    def __init__(self, process):
        self.process = process
        self.closed = False
        self.block_step_write = False
        self.release_step_write = threading.Event()
        self.release_step_write.set()
        self.step_write_entered = threading.Event()

    def write(self, data):
        if self.closed:
            raise BrokenPipeError
        message = json.loads(data.decode("ascii").rstrip("\n"))
        if message.get("op") == "step" and self.block_step_write:
            self.step_write_entered.set()
            self.release_step_write.wait()
            if self.closed:
                raise BrokenPipeError
        self.process.writes.append(data)
        reply = self.process.response_factory(message)
        if reply is not None:
            if isinstance(reply, dict):
                reply = (json.dumps(reply, separators=(",", ":")) + "\n").encode("ascii")
            self.process.stdout.feed(reply)
        return len(data)

    def flush(self):
        if self.closed:
            raise BrokenPipeError

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.process.finish(0)


class MemoryPopen:
    """A fake Popen contract backed only by in-memory queues and events."""

    def __init__(self, *, pid=PID, response_factory=None):
        self.pid = pid
        self.returncode = None
        self.writes = []
        self.stdout = MemoryStdout()
        self.stderr = None
        self.response_factory = response_factory or self._default_response
        self._stdin = MemoryStdin(self)
        self.block_stdin_access = False
        self.stdin_access_entered = threading.Event()
        self.release_stdin_access = threading.Event()
        self.release_stdin_access.set()
        self._finished = threading.Event()
        self.terminate_calls = 0

    @property
    def stdin(self):
        if self.block_stdin_access:
            self.stdin_access_entered.set()
            self.release_stdin_access.wait()
        return self._stdin

    @staticmethod
    def _default_response(message):
        response = {
            "v": message["v"],
            "session": message["session"],
            "seq": message["seq"],
            "status": "idle" if message["op"] == "open" else (
                "finished" if message["seq"] == 18 else "running"
            ),
        }
        if message["op"] == "open":
            response["hwnd"] = HWND
        return response

    def poll(self):
        return self.returncode

    def finish(self, code):
        if self.returncode is None:
            self.returncode = code
            self._finished.set()
            self.stdout.feed(None)

    def terminate(self):
        self.terminate_calls += 1
        self.finish(1)

    def wait(self, timeout=None):
        if self._finished.wait(timeout):
            return self.returncode
        raise subprocess.TimeoutExpired("fixed practice target", timeout)


def _geometry(origin=(30, 40)):
    bounds = (0, 0, 1920, 1080)
    end = (origin[0] + 480, origin[1] + 300)
    return make_window_geometry(
        (480, 300), origin, end, 96, 1, bounds,
        (MonitorGeometry(1, bounds, True),),
    )


class FakeWindowApi:
    def __init__(self, *, pid=PID):
        self.pid = pid
        self.thread = 1357
        self.title = "ShadowPlayer Practice"
        self.kind = "ShadowPlayerPracticeV1"
        self.size = (480, 300)
        self.geometry = _geometry()
        self.block_identify = False
        self.release_identify = threading.Event()
        self.release_identify.set()
        self.identify_calls = 0

    def identify(self, hwnd):
        self.identify_calls += 1
        if self.block_identify:
            self.release_identify.wait()
        return SimpleNamespace(
            handle=hwnd,
            pid=self.pid,
            thread=self.thread,
            title=self.title,
            kind=self.kind,
            size=self.size,
            geometry=self.geometry,
        )


class SyntheticPracticeEnvironment:
    """Isolate the host environment without forwarding real display credentials."""

    def setUp(self):
        super().setUp()
        host_os = practice_host.os
        environment = SimpleNamespace(
            path=host_os.path,
            access=host_os.access,
            X_OK=host_os.X_OK,
            environ={
                "DISPLAY": ":77",
                "XAUTHORITY": str(Path(__file__).absolute().parent / "__synthetic_xauthority__"),
                "SystemRoot": r"C:\Windows",
            },
        )
        patcher = patch.object(practice_host, "os", environment)
        patcher.start()
        self.addCleanup(patcher.stop)

class PracticeHostTests(SyntheticPracticeEnvironment, unittest.TestCase):
    def make_host(self, *, group="training", index=0, response_factory=None,
                  clock=time.monotonic, api=None):
        process = MemoryPopen(response_factory=response_factory)
        api = api or FakeWindowApi(pid=process.pid)
        captured = {}

        def factory(command, **kwargs):
            captured["command"] = command
            captured["kwargs"] = kwargs
            return process

        host = PracticeHost.launch(
            SESSION_ID, group, index,
            popen_factory=factory, clock=clock, api=api,
        )
        self.addCleanup(host.stop)
        return host, process, api, captured

    @staticmethod
    def wait_for(predicate, timeout=0.4):
        deadline = REAL_MONOTONIC() + timeout
        while REAL_MONOTONIC() < deadline:
            if predicate():
                return True
            time.sleep(0.002)
        return predicate()

    @staticmethod
    def messages(process):
        return [json.loads(line.decode("ascii").rstrip("\n")) for line in process.writes]

    def test_practice_host_error_code_is_a_fixed_allowlist(self):
        expected = {
            "spawn", "pipe_io", "pipe_eof", "protocol", "identity", "launch_timeout",
            "child_protocol_error", "child_window_error", "child_launch_timeout",
            "child_backend_error", "child_image_dependency",
            "child_backend_dependency", "child_display_error", "child_early_exit",
            "child_window_tk_error", "child_window_image_error", "child_window_map_error",
            "child_window_identity_error",
            "child_step_timeout", "child_idle_timeout", "child_target_closed", "unknown",
        }
        self.assertEqual(practice_host._PRACTICE_HOST_ERROR_CODES, frozenset(expected))
        self.assertEqual(PracticeHostError("safe failure").code, "unknown")
        self.assertEqual(PracticeHostError("safe failure", code="unlisted").code, "unknown")

    def test_launch_uses_fixed_target_and_private_minimal_process_configuration(self):
        with patch.object(practice_host.sys, "platform", "win32"), \
                patch.object(practice_host.sys, "prefix", str(WORKER_DIR)), \
                patch.object(practice_host.sys, "base_prefix", str(WORKER_DIR)):
            host, process, _api, captured = self.make_host()
        self.assertEqual(host.session_id, SESSION_ID)
        self.assertEqual(host.pid, PID)
        self.assertEqual(host.hwnd, HWND)
        self.assertTrue(host.is_alive())

        command = captured["command"]
        kwargs = captured["kwargs"]
        self.assertEqual(command[0:3], [sys.executable, "-B", "-I"])
        self.assertEqual(Path(command[3]), WORKER_DIR / "practice_target.py")
        self.assertEqual(command[4:], ["--practice-child"])
        self.assertTrue(Path(command[3]).is_absolute())
        self.assertEqual(kwargs["stdin"], subprocess.PIPE)
        self.assertEqual(kwargs["stdout"], subprocess.PIPE)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertIs(kwargs["shell"], False)
        self.assertIs(kwargs["close_fds"], True)
        self.assertEqual(kwargs["bufsize"], 0)
        self.assertEqual(set(kwargs["env"]), {"SystemRoot", "WINDIR"})
        self.assertEqual(kwargs["env"]["SystemRoot"], kwargs["env"]["WINDIR"])
        self.assertEqual(kwargs["cwd"], str(WORKER_DIR))
        self.assertIsNone(process.stderr)
        open_message = self.messages(process)[0]
        self.assertEqual(set(open_message), {"v", "session", "seq", "op", "group", "index"})
        self.assertEqual(
            {key: open_message[key] for key in ("v", "seq", "op", "group", "index")},
            {"v": 1, "seq": 0, "op": "open", "group": "training", "index": 0},
        )
        self.assertRegex(open_message["session"], r"^[0-9a-f]{32}$")
        self.assertEqual(open_message["session"], host.session_id)

    def test_windows_venv_launch_uses_base_python_and_only_venv_launcher_override(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base_prefix = root / "base"
            venv_prefix = root / "venv"
            launcher = venv_prefix / "Scripts" / "python.exe"
            base_python = base_prefix / "python.exe"
            launcher.parent.mkdir(parents=True)
            base_prefix.mkdir()
            launcher.write_bytes(b"synthetic venv launcher")
            base_python.write_bytes(b"synthetic base interpreter")
            with patch.object(practice_host.sys, "platform", "win32"), \
                    patch.object(practice_host.sys, "prefix", str(venv_prefix)), \
                    patch.object(practice_host.sys, "base_prefix", str(base_prefix)), \
                    patch.object(practice_host.sys, "executable", str(launcher)), \
                    patch.object(practice_host.sys, "_base_executable", str(base_python), create=True):
                host, process, _api, captured = self.make_host()
            self.assertEqual(host.pid, PID)
            self.assertTrue(host.is_alive())
            command = captured["command"]
            kwargs = captured["kwargs"]
            self.assertEqual(
                command[:3], [str(base_python.resolve()), "-B", "-I"],
            )
            self.assertEqual(Path(command[3]), WORKER_DIR / "practice_target.py")
            self.assertEqual(command[4:], ["--practice-child"])
            self.assertEqual(
                set(kwargs["env"]), {"SystemRoot", "WINDIR", "__PYVENV_LAUNCHER__"},
            )
            self.assertEqual(kwargs["env"]["__PYVENV_LAUNCHER__"], str(launcher))
            self.assertEqual(kwargs["env"]["SystemRoot"], kwargs["env"]["WINDIR"])
            self.assertNotIn("PYTHONPATH", kwargs["env"])
            self.assertIs(kwargs["shell"], False)
            self.assertIs(kwargs["close_fds"], True)
            self.assertEqual(kwargs["stdin"], subprocess.PIPE)
            self.assertEqual(kwargs["stdout"], subprocess.PIPE)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            self.assertIsNone(process.stderr)

    def test_windows_venv_refuses_unverifiable_runtime_paths_before_spawn(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base_prefix = root / "base"
            venv_prefix = root / "venv"
            launcher = venv_prefix / "Scripts" / "python.exe"
            base_python = base_prefix / "python.exe"
            outside_python = root / "outside" / "python.exe"
            wrong_name = base_prefix / "worker.exe"
            launcher.parent.mkdir(parents=True)
            base_prefix.mkdir()
            outside_python.parent.mkdir()
            launcher.write_bytes(b"synthetic venv launcher")
            base_python.write_bytes(b"synthetic base interpreter")
            outside_python.write_bytes(b"synthetic outside interpreter")
            wrong_name.write_bytes(b"synthetic non-python executable")
            cases = (
                (
                    "relative base executable", str(launcher), "python.exe",
                    str(venv_prefix), str(base_prefix),
                ),
                (
                    "missing base executable", str(launcher),
                    str(base_prefix / "missing.exe"), str(venv_prefix), str(base_prefix),
                ),
                (
                    "base outside base prefix", str(launcher), str(outside_python),
                    str(venv_prefix), str(base_prefix),
                ),
                (
                    "unexpected base executable name", str(launcher), str(wrong_name),
                    str(venv_prefix), str(base_prefix),
                ),
                (
                    "relative venv prefix", str(launcher), str(base_python),
                    "relative-venv", str(base_prefix),
                ),
                (
                    "same launcher and base", str(base_python), str(base_python),
                    str(venv_prefix), str(base_prefix),
                ),
            )
            for label, executable, base_executable, prefix, base in cases:
                with self.subTest(case=label):
                    calls = []
                    with patch.object(practice_host.sys, "platform", "win32"), \
                            patch.object(practice_host.sys, "prefix", prefix), \
                            patch.object(practice_host.sys, "base_prefix", base), \
                            patch.object(practice_host.sys, "executable", executable), \
                            patch.object(practice_host.sys, "_base_executable", base_executable, create=True):
                        with self.assertRaises(PracticeHostError) as raised:
                            PracticeHost.launch(
                                SESSION_ID, "dry", 0,
                                popen_factory=lambda *args, **kwargs: calls.append((args, kwargs)),
                                api=FakeWindowApi(),
                            )
                    self.assertEqual(raised.exception.code, "spawn")
                    self.assertEqual(str(raised.exception), "Practice target could not be started.")
                    self.assertEqual(calls, [])

    def test_non_windows_venv_keeps_sys_executable_and_minimal_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prefix = root / "venv"
            base_prefix = root / "base"
            prefix.mkdir()
            base_prefix.mkdir()
            expected_python = str(root / "python-launcher")
            with patch.object(practice_host.sys, "platform", "linux"), \
                    patch.object(practice_host.sys, "prefix", str(prefix)), \
                    patch.object(practice_host.sys, "base_prefix", str(base_prefix)), \
                    patch.object(practice_host.sys, "executable", expected_python), \
                    patch.object(practice_host.sys, "_base_executable", "not-used.exe", create=True), \
                    patch.dict(practice_host.os.environ, {
                        "DISPLAY": ":77",
                        "XAUTHORITY": str(root / ".Xauthority"),
                        "SHADOWPLAYER_TEST_SECRET": "not-forwarded",
                    }, clear=True):
                host, _process, _api, captured = self.make_host()
            self.assertEqual(captured["command"][0], expected_python)
            self.assertEqual(captured["kwargs"]["env"], {
                "DISPLAY": ":77",
                "XAUTHORITY": str(root / ".Xauthority"),
            })
            self.assertNotIn("creationflags", captured["kwargs"])
            self.assertEqual(captured["command"][1:3], ["-B", "-I"])
            self.assertEqual(Path(captured["command"][3]).name, "practice_target.py")
            self.assertEqual(captured["command"][4], "--practice-child")
            self.assertNotIn("__PYVENV_LAUNCHER__", captured["kwargs"]["env"])
            self.assertTrue(host.is_alive())

    def test_linux_practice_requires_an_explicit_display_and_does_not_fallback(self):
        with patch.object(practice_host.sys, "platform", "linux"), \
                patch.dict(practice_host.os.environ, {
                    "SHADOWPLAYER_TEST_SECRET": "not-forwarded",
                }, clear=True):
            with self.assertRaises(PracticeHostError) as raised:
                PracticeHost._minimal_environment()
        self.assertEqual(raised.exception.code, "identity")

    def test_linux_environment_uses_explicit_authority_before_home(self):
        root = Path(__file__).absolute().parent / "__synthetic_home__"
        authority = str(root / "__synthetic_authority__")
        with patch.object(practice_host.sys, "platform", "linux"), \
                patch.dict(practice_host.os.environ, {
                    "DISPLAY": ":77", "XAUTHORITY": authority,
                    "HOME": "relative", "SHADOWPLAYER_TEST_SECRET": "not-forwarded",
                }, clear=True):
            self.assertEqual(PracticeHost._minimal_environment(), {
                "DISPLAY": ":77", "XAUTHORITY": authority,
            })

    def test_linux_environment_derives_only_authority_from_absolute_home(self):
        home = Path(__file__).absolute().parent / "__synthetic_home__"
        with patch.object(practice_host.sys, "platform", "linux"), \
                patch.dict(practice_host.os.environ, {
                    "DISPLAY": ":77", "HOME": str(home),
                    "SHADOWPLAYER_TEST_SECRET": "not-forwarded",
                }, clear=True):
            self.assertEqual(PracticeHost._minimal_environment(), {
                "DISPLAY": ":77", "XAUTHORITY": str(home / ".Xauthority"),
            })

    def test_linux_environment_rejects_invalid_authority_or_home(self):
        home = str(Path(__file__).absolute().parent / "__synthetic_home__")
        cases = (
            {},
            {"HOME": ""},
            {"HOME": "relative"},
            {"HOME": home + "\x00"},
            {"HOME": home + "x" * 4096},
            {"HOME": home + "x" * (4096 - len(home))},
            {"HOME": home, "XAUTHORITY": ""},
            {"HOME": home, "XAUTHORITY": "relative"},
            {"HOME": home, "XAUTHORITY": home + "\x00"},
            {"HOME": home, "XAUTHORITY": home + "x" * 4096},
        )
        for index, values in enumerate(cases):
            with self.subTest(case=index), \
                    patch.object(practice_host.sys, "platform", "linux"), \
                    patch.dict(practice_host.os.environ, {"DISPLAY": ":77", **values}, clear=True):
                with self.assertRaises(PracticeHostError) as raised:
                    PracticeHost._minimal_environment()
                self.assertEqual(raised.exception.code, "identity")


    def test_linux_window_api_is_loaded_from_the_platform_adapter_only_when_requested(self):
        expected = object()
        module = ModuleType("shadowplayer_worker.devices.linux_windows")
        module.LinuxWindows = lambda: expected
        with patch.object(practice_host.sys, "platform", "linux"), \
                patch.dict(sys.modules, {
                    "shadowplayer_worker.devices.linux_windows": module,
                }):
            self.assertIs(PracticeHost._default_window_api(), expected)

    def test_frozen_linux_launch_uses_only_parallel_fixed_child_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            host_executable = bundle / "ShadowPlayer"
            child_executable = bundle / "ShadowPlayerPractice"
            host_executable.write_bytes(b"fake host")
            child_executable.write_bytes(b"fake child")
            child_executable.chmod(0o755)
            with patch.object(practice_host.sys, "platform", "linux"), \
                    patch.object(practice_host.sys, "frozen", True, create=True), \
                    patch.object(practice_host.sys, "executable", str(host_executable)), \
                    patch.object(practice_host.os, "access", return_value=True):
                command, child_cwd, launcher = PracticeHost._child_launch_target_details()
            self.assertEqual(command, [str(bundle.resolve(strict=True) / child_executable.name), "--practice-child"])
            self.assertEqual(child_cwd, str(bundle.resolve(strict=True)))
            self.assertIsNone(launcher)

    def test_frozen_launch_uses_only_fixed_sibling_child_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            host_executable = bundle / "ShadowPlayer.exe"
            child_executable = bundle / "ShadowPlayerPractice.exe"
            host_executable.write_bytes(b"fake host")
            child_executable.write_bytes(b"fake child")
            process = MemoryPopen()
            captured = {}

            def factory(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return process

            with patch.object(practice_host.sys, "platform", "win32"), \
                    patch.object(practice_host.sys, "frozen", True, create=True), \
                    patch.object(practice_host.sys, "executable", str(host_executable)):
                host = PracticeHost.launch(
                    SESSION_ID, "dry", 0, popen_factory=factory,
                    api=FakeWindowApi(pid=process.pid),
                )
            self.addCleanup(host.stop)

            self.assertEqual(
                captured["command"], [str(child_executable.resolve()), "--practice-child"]
            )
            self.assertEqual(captured["kwargs"]["cwd"], str(bundle.resolve()))
            self.assertNotIn("-I", captured["command"])
            self.assertNotIn("-B", captured["command"])
            self.assertIs(captured["kwargs"]["shell"], False)
            self.assertIs(captured["kwargs"]["close_fds"], True)
            self.assertEqual(set(captured["kwargs"]["env"]), {"SystemRoot", "WINDIR"})

    def test_frozen_launch_refuses_missing_child_without_python_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            host_executable = bundle / "ShadowPlayer.exe"
            host_executable.write_bytes(b"fake host")
            calls = []
            with patch.object(practice_host.sys, "platform", "win32"), \
                    patch.object(practice_host.sys, "frozen", True, create=True), \
                    patch.object(practice_host.sys, "executable", str(host_executable)):
                with self.assertRaises(PracticeHostError):
                    PracticeHost.launch(
                        SESSION_ID, "dry", 0,
                        popen_factory=lambda *args, **kwargs: calls.append((args, kwargs)),
                        api=FakeWindowApi(),
                    )
            self.assertEqual(calls, [])

            child_executable = bundle / "ShadowPlayerPractice.exe"
            child_executable.write_bytes(b"fake child")
            wrong_host = bundle / "Renamed.exe"
            wrong_host.write_bytes(b"wrong host")
            with patch.object(practice_host.sys, "platform", "win32"), \
                    patch.object(practice_host.sys, "frozen", True, create=True), \
                    patch.object(practice_host.sys, "executable", str(wrong_host)):
                with self.assertRaises(PracticeHostError):
                    PracticeHost._child_launch_target()

    def test_child_open_failures_are_classified_only_for_exact_known_stopped_replies(self):
        child_codes = {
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
        for child_code, host_code in child_codes.items():
            with self.subTest(child_code=child_code):
                process = MemoryPopen(response_factory=lambda _message, child_code=child_code: {
                    "v": 1,
                    "session": SESSION_ID,
                    "seq": 0,
                    "status": "stopped",
                    "error": child_code,
                })
                with self.assertRaises(PracticeHostError) as raised:
                    PracticeHost.launch(
                        SESSION_ID, "dry", 0,
                        popen_factory=lambda *_args, **_kwargs: process,
                        api=FakeWindowApi(pid=process.pid),
                    )
                self.assertEqual(raised.exception.code, host_code)
                self.assertEqual(str(raised.exception), "Practice target protocol error.")
                self.assertNotIn(child_code, str(raised.exception))

        malformed_replies = (
            {"v": 1, "session": SESSION_ID, "seq": 0, "status": "stopped", "error": "unlisted"},
            {"v": 1, "session": SESSION_ID, "seq": 0, "status": "stopped", "error": True},
            {"v": 1, "session": SESSION_ID, "seq": True, "status": "stopped", "error": "window_error"},
            {"v": 1, "session": SESSION_ID, "seq": 1, "status": "stopped", "error": "window_error"},
            {"v": 1, "session": SESSION_ID, "seq": 0, "status": "stopped", "error": "window_error", "extra": 1},
            {"v": 1, "session": "f" * 32, "seq": 0, "status": "stopped", "error": "window_error"},
            {"v": 1, "session": SESSION_ID, "seq": 0, "status": "idle", "error": "window_error"},
        )
        for reply in malformed_replies:
            with self.subTest(reply=reply):
                process = MemoryPopen(response_factory=lambda _message, reply=reply: reply)
                with self.assertRaises(PracticeHostError) as raised:
                    PracticeHost.launch(
                        SESSION_ID, "dry", 0,
                        popen_factory=lambda *_args, **_kwargs: process,
                        api=FakeWindowApi(pid=process.pid),
                    )
                self.assertEqual(raised.exception.code, "protocol")
                self.assertEqual(str(raised.exception), "Practice target protocol error.")

    def test_pipe_eof_and_pipe_io_failures_have_fixed_codes_and_no_details(self):
        eof_process = MemoryPopen(response_factory=lambda _message: b"")
        with self.assertRaises(PracticeHostError) as eof:
            PracticeHost.launch(
                SESSION_ID, "dry", 0,
                popen_factory=lambda *_args, **_kwargs: eof_process,
                api=FakeWindowApi(pid=eof_process.pid),
            )
        self.assertEqual(eof.exception.code, "pipe_eof")
        self.assertEqual(str(eof.exception), "Practice target protocol error.")

        def fail_pipe(_message):
            raise OSError("sensitive pipe detail")

        pipe_process = MemoryPopen(response_factory=fail_pipe)
        with self.assertRaises(PracticeHostError) as pipe:
            PracticeHost.launch(
                SESSION_ID, "dry", 0,
                popen_factory=lambda *_args, **_kwargs: pipe_process,
                api=FakeWindowApi(pid=pipe_process.pid),
            )
        self.assertEqual(pipe.exception.code, "pipe_io")
        self.assertEqual(str(pipe.exception), "Practice target command failed.")
        self.assertNotIn("sensitive pipe detail", str(pipe.exception))

    def test_steps_are_ordered_bounded_and_finish_exactly_after_eighteen(self):
        host, process, _api, _captured = self.make_host()
        authorized_sequences = []
        with patch.object(PracticeHost, "_MIN_STEP_INTERVAL_SECONDS", 0.0):
            for sequence in range(1, 19):
                status = host.send_step(
                    sequence - 1, sequence, (-1.0 if sequence == 1 else 1.0),
                    authorize=lambda sequence=sequence: authorized_sequences.append(sequence) or True,
                )
                self.assertEqual(status, "finished" if sequence == 18 else "running")

        self.assertEqual(authorized_sequences, list(range(1, 19)))
        messages = self.messages(process)
        self.assertEqual(len(messages), 19)
        for sequence, message in enumerate(messages[1:], start=1):
            self.assertEqual(set(message), {"v", "session", "seq", "op", "frame", "action"})
            self.assertEqual(message["seq"], sequence)
            self.assertEqual(message["frame"], sequence - 1)
            self.assertEqual(message["op"], "step")
        with self.assertRaises(PracticeHostError):
            host.send_step(18, 19, 0, authorize=lambda: True)
        self.assertFalse(host.is_alive())

    def test_total_step_deadline_checks_injected_and_monotonic_clocks_before_write(self):
        for clock_source in ("injected", "monotonic", "synchronized"):
            for advance in (0.450, 0.451):
                for repetition in range(8):
                    with self.subTest(clock_source=clock_source, advance=advance,
                                      repetition=repetition):
                        fake_monotonic = FakeClock()
                        fake_injected = FakeClock()
                        if clock_source == "injected":
                            injected_clock = fake_injected
                        elif clock_source == "monotonic":
                            injected_clock = lambda: 2000.0
                        else:
                            injected_clock = fake_monotonic

                        monotonic_context = (
                            patch.object(practice_host.time, "monotonic", new=fake_monotonic)
                            if clock_source in ("monotonic", "synchronized")
                            else nullcontext()
                        )
                        selected_clock = (
                            fake_injected if clock_source == "injected" else fake_monotonic
                        )
                        with monotonic_context:
                            host, process, _api, _captured = self.make_host(
                                clock=injected_clock,
                            )
                            with self.assertRaises(PracticeHostError):
                                host.send_step(
                                    0, 1, 0,
                                    authorize=lambda: selected_clock.advance(advance) or True,
                                )
                            self.assertEqual(len(self.messages(process)), 1)

    def test_interstep_deadline_rechecks_after_authorization_at_and_past_500ms(self):
        for authorization_delay in (0.230, 0.240):
            for repetition in range(8):
                with self.subTest(delay=authorization_delay, repetition=repetition):
                    clock = FakeClock()
                    with patch.object(practice_host.time, "monotonic", new=clock):
                        host, process, _api, _captured = self.make_host(clock=clock)
                        self.assertEqual(
                            host.send_step(0, 1, 0, authorize=lambda: True), "running",
                        )
                        clock.advance(0.270)
                        authorization_calls = []
                        with self.assertRaises(PracticeHostError):
                            host.send_step(
                                1, 2, 0,
                                authorize=lambda: authorization_calls.append(True)
                                or clock.advance(authorization_delay) or True,
                            )
                        self.assertEqual(authorization_calls, [True])
                        self.assertEqual(len(self.messages(process)), 2)

    def test_initial_and_interstep_idle_boundaries_are_exclusive_in_all_eight_runs(self):
        for repetition in range(8):
            with self.subTest(initial_idle=repetition):
                clock = FakeClock()
                with patch.object(practice_host.time, "monotonic", new=clock):
                    host, process, _api, _captured = self.make_host(clock=clock)
                    clock.advance(90.0)
                    with self.assertRaises(PracticeHostError):
                        host.send_step(0, 1, 0, authorize=lambda: True)
                    self.assertEqual(len(self.messages(process)), 1)

            with self.subTest(interstep_idle=repetition):
                clock = FakeClock()
                with patch.object(practice_host.time, "monotonic", new=clock):
                    host, process, _api, _captured = self.make_host(clock=clock)
                    self.assertEqual(
                        host.send_step(0, 1, 0, authorize=lambda: True), "running",
                    )
                    clock.advance(0.500)
                    with self.assertRaises(PracticeHostError):
                        host.send_step(1, 2, 0, authorize=lambda: True)
                    self.assertEqual(len(self.messages(process)), 2)

    def test_deadline_is_checked_after_ack_and_again_before_returning_the_result(self):
        clock = FakeClock()
        with patch.object(practice_host.time, "monotonic", new=clock):
            host, process, _api, _captured = self.make_host(clock=clock)
            process.stdout.on_read = lambda: clock.advance(0.450)
            with self.assertRaises(PracticeHostError):
                host.send_step(0, 1, 0, authorize=lambda: True)
            self.assertEqual(len(self.messages(process)), 2)

        clock = FakeClock()
        with patch.object(practice_host.time, "monotonic", new=clock):
            host, process, _api, _captured = self.make_host(clock=clock)
            original = PracticeHost._bounded_exchange

            def return_after_deadline(instance, *args, **kwargs):
                result = original(instance, *args, **kwargs)
                if not kwargs.get("opening"):
                    clock.advance(0.451)
                return result

            with patch.object(PracticeHost, "_bounded_exchange", new=return_after_deadline):
                with self.assertRaises(PracticeHostError):
                    host.send_step(0, 1, 0, authorize=lambda: True)
            self.assertEqual(len(self.messages(process)), 2)

    def test_exact_250ms_cadence_and_healthy_eighteen_steps_remain_valid(self):
        clock = FakeClock()
        with patch.object(practice_host.time, "monotonic", new=clock):
            host, process, _api, _captured = self.make_host(clock=clock)
            for sequence in range(1, 19):
                if sequence > 1:
                    clock.advance(0.250)
                expected = "finished" if sequence == 18 else "running"
                self.assertEqual(
                    host.send_step(sequence - 1, sequence, 0, authorize=lambda: True),
                    expected,
                )
            self.assertEqual(len(self.messages(process)), 19)

    def test_evaluation_group_is_opened_only_for_static_isolation_check(self):
        host, process, _api, _captured = self.make_host(group="evaluation", index=19)
        open_message = self.messages(process)[0]
        self.assertEqual((open_message["group"], open_message["index"]), ("evaluation", 19))
        self.assertEqual(len(self.messages(process)), 1)
        self.assertNotIn('start_group == "evaluation"', inspect.getsource(PracticeHost._send_step_locked))
        host.stop()

    def test_invalid_group_or_index_does_not_start_a_process(self):
        for group, index in (("other", 0), ("training", -1), ("training", True),
                             ("dry", 20), ("evaluation", 20)):
            with self.subTest(group=group, index=index):
                called = []
                with self.assertRaises(PracticeHostError):
                    PracticeHost.launch(
                        SESSION_ID, group, index,
                        popen_factory=lambda *_args, **_kwargs: called.append(True),
                        api=FakeWindowApi(),
                    )
                self.assertEqual(called, [])

    def test_session_id_must_be_a_lowercase_token_and_invalid_values_do_not_spawn(self):
        for session_id in ("ui-session", "A" * 32, "a" * 31, "a" * 33, 7):
            with self.subTest(session_id=session_id):
                called = []
                with self.assertRaises(PracticeHostError):
                    PracticeHost.launch(
                        session_id, "training", 0,
                        popen_factory=lambda *_args, **_kwargs: called.append(True),
                        api=FakeWindowApi(),
                    )
                self.assertEqual(called, [])

    def test_authorization_must_return_exact_true_and_precedes_step_write(self):
        for result in (False, 1, None):
            with self.subTest(result=result):
                host, process, _api, _captured = self.make_host()
                with self.assertRaises(PracticeHostError):
                    host.send_step(0, 1, 0, authorize=lambda value=result: value)
                self.assertEqual(len(self.messages(process)), 1)
                self.assertFalse(host.is_alive())

    def test_authorization_exception_is_suppressed_and_no_action_is_sent(self):
        host, process, _api, _captured = self.make_host()

        def rejected():
            raise RuntimeError("sensitive diagnostic text")

        with self.assertRaises(PracticeHostError) as raised:
            host.send_step(0, 1, 0, authorize=rejected)
        self.assertNotIn("sensitive diagnostic text", str(raised.exception))
        self.assertEqual(len(self.messages(process)), 1)

    def test_invalid_step_values_fail_closed_without_write(self):
        cases = ((False, 1, 0), (0, True, 0), (0, 1, True),
                 (0, 1, float("nan")), (0, 1, float("inf")),
                 (0, 1, -1.01), (0, 1, 1.01), (1, 1, 0), (0, 2, 0))
        for frame_id, sequence, action in cases:
            with self.subTest(frame_id=frame_id, sequence=sequence, action=action):
                host, process, _api, _captured = self.make_host()
                with self.assertRaises(PracticeHostError):
                    host.send_step(frame_id, sequence, action, authorize=lambda: True)
                self.assertEqual(len(self.messages(process)), 1)

    def test_practice_window_class_matches_only_exact_platform_names(self):
        class StringSubclass(str):
            pass

        for platform, canonical in (("linux", True), ("win32", False), ("darwin", False)):
            with self.subTest(platform=platform), patch.object(practice_host.sys, "platform", platform):
                self.assertTrue(practice_host.practice_window_class_matches("ShadowPlayerPracticeV1"))
                self.assertEqual(
                    practice_host.practice_window_class_matches("Shadowplayerpracticev1"), canonical,
                )
                for value in ("shadowplayerpracticev1", "Shadowplayerpracticev2",
                              StringSubclass("ShadowPlayerPracticeV1"), None, True):
                    self.assertFalse(practice_host.practice_window_class_matches(value))

    def test_linux_backend_init_exit_is_distinct_from_other_pipe_eof(self):
        for exit_code, expected in ((20, "child_backend_error"), (21, "child_image_dependency"),
                                    (22, "child_backend_dependency"), (23, "child_display_error"),
                                    (2, "child_early_exit")):
            process = MemoryPopen()

            def fail_open(_message):
                process.finish(exit_code)
                return None

            process.response_factory = fail_open
            with self.subTest(exit_code=exit_code), patch.object(practice_host.sys, "platform", "linux"):
                with self.assertRaises(PracticeHostError) as raised:
                    PracticeHost.launch(
                        SESSION_ID, "dry", 0,
                        popen_factory=lambda *_args, **_kwargs: process,
                        api=FakeWindowApi(pid=process.pid),
                    )
                self.assertEqual(raised.exception.code, expected)

    def test_window_identity_and_geometry_are_compared_before_each_authorized_write(self):
        host, process, api, _captured = self.make_host()
        self.assertEqual(api.identify_calls, 1)
        api.thread += 1
        called = []
        with self.assertRaises(PracticeHostError):
            host.send_step(0, 1, 0, authorize=lambda: called.append(True) or True)
        self.assertEqual(called, [])
        self.assertEqual(len(self.messages(process)), 1)

        host2, process2, api2, _captured2 = self.make_host()
        api2.geometry = _geometry((31, 40))
        with self.assertRaises(PracticeHostError):
            host2.send_step(0, 1, 0, authorize=lambda: True)
        self.assertEqual(len(self.messages(process2)), 1)

    def test_wrong_process_pid_or_wrong_window_shape_rejects_open_ack(self):
        process = MemoryPopen()
        api = FakeWindowApi(pid=PID + 1)
        with self.assertRaises(PracticeHostError) as wrong_pid:
            PracticeHost.launch(
                SESSION_ID, "dry", 0,
                popen_factory=lambda *_a, **_k: process, api=api,
            )
        self.assertEqual(wrong_pid.exception.code, "identity")
        self.assertEqual(len(self.messages(process)), 1)

        api = FakeWindowApi()
        api.size = (479, 300)
        process = MemoryPopen()
        with self.assertRaises(PracticeHostError) as wrong_size:
            PracticeHost.launch(
                SESSION_ID, "dry", 0,
                popen_factory=lambda *_a, **_k: process, api=api,
            )
        self.assertEqual(wrong_size.exception.code, "identity")
        self.assertEqual(len(self.messages(process)), 1)

    def test_open_ack_rejects_bad_session_sequence_extra_fields_and_handle_type(self):
        cases = ("wrong-session", "wrong-sequence", "extra-key", "bool-hwnd")
        for variant in cases:
            with self.subTest(variant=variant):
                def response(message):
                    value = MemoryPopen._default_response(message)
                    if variant == "wrong-session":
                        value["session"] = "f" * 32
                    elif variant == "wrong-sequence":
                        value["seq"] = 1
                    elif variant == "extra-key":
                        value["unexpected"] = 1
                    elif variant == "bool-hwnd":
                        value["hwnd"] = True
                    return value

                process = MemoryPopen(response_factory=response)
                with self.assertRaises(PracticeHostError) as raised:
                    PracticeHost.launch(
                        SESSION_ID, "dry", 0,
                        popen_factory=lambda *_a, **_k: process,
                        api=FakeWindowApi(pid=process.pid),
                    )
                self.assertEqual(raised.exception.code, "protocol")
                self.assertEqual(len(self.messages(process)), 1)

    def test_popen_failure_is_suppressed_and_does_not_leak_exception_text(self):
        def fail_to_start(_command, **_kwargs):
            raise OSError("sensitive startup detail")

        with self.assertRaises(PracticeHostError) as raised:
            PracticeHost.launch(
                SESSION_ID, "dry", 0,
                popen_factory=fail_to_start, api=FakeWindowApi(),
            )
        self.assertEqual(raised.exception.code, "spawn")
        self.assertNotIn("sensitive startup detail", str(raised.exception))

    def test_protocol_rejects_duplicate_extra_wrong_and_non_ascii_acknowledgments(self):
        variants = (
            "wrong-session", "wrong-sequence", "extra-key", "duplicate-key",
            "bool-sequence", "non-ascii", "oversized", "no-newline", "wrong-status",
        )
        for variant in variants:
            with self.subTest(variant=variant):
                process_holder = {}

                def response(message):
                    if message["op"] == "open":
                        return MemoryPopen._default_response(message)
                    if variant == "wrong-session":
                        value = dict(MemoryPopen._default_response(message), session="f" * 32)
                        return (json.dumps(value, separators=(",", ":")) + "\n").encode("ascii")
                    if variant == "wrong-sequence":
                        value = dict(MemoryPopen._default_response(message), seq=2)
                        return (json.dumps(value, separators=(",", ":")) + "\n").encode("ascii")
                    if variant == "extra-key":
                        value = dict(MemoryPopen._default_response(message), extra=1)
                        return (json.dumps(value, separators=(",", ":")) + "\n").encode("ascii")
                    if variant == "duplicate-key":
                        session = self.messages(process_holder["process"])[0]["session"]
                        return (f'{{"v":1,"session":"{session}","seq":1,"seq":1,'
                                '"status":"running"}\n').encode("ascii")
                    if variant == "bool-sequence":
                        session = self.messages(process_holder["process"])[0]["session"]
                        return (f'{{"v":1,"session":"{session}","seq":true,'
                                '"status":"running"}\n').encode("ascii")
                    if variant == "non-ascii":
                        return b'{"v":1,"session":"x","seq":1,"status":"runn\xffing"}\n'
                    if variant == "oversized":
                        return b"x" * 513
                    if variant == "no-newline":
                        value = MemoryPopen._default_response(message)
                        return json.dumps(value, separators=(",", ":")).encode("ascii")
                    if variant == "wrong-status":
                        value = dict(MemoryPopen._default_response(message), status="finished")
                        return (json.dumps(value, separators=(",", ":")) + "\n").encode("ascii")
                    return None

                process = MemoryPopen(response_factory=response)
                process_holder["process"] = process
                host = PracticeHost.launch(
                    SESSION_ID, "training", 0,
                    popen_factory=lambda *_a, **_k: process,
                    api=FakeWindowApi(pid=process.pid),
                )
                with patch.object(PracticeHost, "_MIN_STEP_INTERVAL_SECONDS", 0.0):
                    with self.assertRaises(PracticeHostError) as raised:
                        host.send_step(0, 1, 0, authorize=lambda: True)
                self.assertEqual(raised.exception.code, "protocol")
                self.assertEqual(len(self.messages(process)), 2)
                self.assertFalse(host.is_alive())

    def test_launch_and_step_timeouts_use_wall_clock_not_injected_clock(self):
        process = MemoryPopen(response_factory=lambda _message: None)
        with patch.object(PracticeHost, "_LAUNCH_TIMEOUT_SECONDS", 0.025):
            start = time.monotonic()
            with self.assertRaises(PracticeHostError) as raised:
                PracticeHost.launch(
                    SESSION_ID, "training", 0,
                    popen_factory=lambda *_a, **_k: process,
                    clock=lambda: 17.0,
                    api=FakeWindowApi(pid=process.pid),
                )
            self.assertEqual(raised.exception.code, "launch_timeout")
            self.assertLess(time.monotonic() - start, 0.3)
        self.assertTrue(self.wait_for(lambda: process.stdin.closed))

        def response(message):
            return MemoryPopen._default_response(message) if message["op"] == "open" else None

        host, process, _api, _captured = self.make_host(
            response_factory=response, clock=lambda: 2.0,
        )
        with patch.object(PracticeHost, "_STEP_TIMEOUT_SECONDS", 0.025):
            start = time.monotonic()
            with self.assertRaises(PracticeHostError):
                host.send_step(0, 1, 0, authorize=lambda: True)
            self.assertLess(time.monotonic() - start, 0.3)

    def test_step_deadline_covers_blocked_write_and_never_dispatches_late(self):
        host, process, _api, _captured = self.make_host()
        process.stdin.block_step_write = True
        process.stdin.release_step_write.clear()
        with patch.object(PracticeHost, "_STEP_TIMEOUT_SECONDS", 0.025):
            start = time.monotonic()
            with self.assertRaises(PracticeHostError):
                host.send_step(0, 1, 0, authorize=lambda: True)
            self.assertLess(time.monotonic() - start, 0.3)
        self.assertTrue(self.wait_for(lambda: process.stdin.closed))
        process.stdin.release_step_write.set()
        self.assertEqual(len(self.messages(process)), 1)

    def test_stop_revokes_before_stdin_resolution_without_waiting_or_authorizing(self):
        host, process, _api, _captured = self.make_host()
        process.block_stdin_access = True
        process.release_stdin_access.clear()
        permit = _DispatchPermit()
        authorized = []

        def authorize():
            authorized.append(True)
            return permit.arm(1000)

        authorize._practice_dispatch_permit = permit
        errors = []
        sender = threading.Thread(
            target=lambda: self._capture_host_error(
                errors, lambda: host.send_step(0, 1, 0, authorize=authorize),
            ),
            daemon=True,
        )
        sender.start()
        self.assertTrue(process.stdin_access_entered.wait(0.3))

        started = REAL_MONOTONIC()
        host.stop()
        self.assertLess(REAL_MONOTONIC() - started, 0.2)
        self.assertEqual(permit.state, "revoked_before_admission")

        process.block_stdin_access = False
        process.release_stdin_access.set()
        sender.join(0.4)
        self.assertFalse(sender.is_alive())
        self.assertEqual(authorized, [])
        self.assertEqual(len(self.messages(process)), 1)
        self.assertEqual(host._next_sequence, 1)

    def test_stop_does_not_wait_for_admitted_write_and_late_ack_is_not_accepted(self):
        host, process, _api, _captured = self.make_host()
        process.stdin.block_step_write = True
        process.stdin.release_step_write.clear()
        permit = _DispatchPermit()

        def authorize():
            return permit.arm(1000)

        authorize._practice_dispatch_permit = permit
        errors = []
        sender = threading.Thread(
            target=lambda: self._capture_host_error(
                errors, lambda: host.send_step(0, 1, 0, authorize=authorize),
            ),
            daemon=True,
        )
        sender.start()
        self.assertTrue(process.stdin.step_write_entered.wait(0.3))
        self.assertEqual(permit.state, "admitted")

        started = REAL_MONOTONIC()
        host.stop()
        self.assertLess(REAL_MONOTONIC() - started, 0.2)
        self.assertEqual(permit.state, "revoked_after_admission")

        process.stdin.release_step_write.set()
        sender.join(0.4)
        self.assertFalse(sender.is_alive())
        self.assertTrue(errors)
        messages = self.messages(process)
        self.assertLessEqual(sum(message["op"] == "step" for message in messages), 1)
        self.assertEqual(host._next_sequence, 1)

    @staticmethod
    def _capture_host_error(errors, operation):
        try:
            operation()
        except PracticeHostError:
            errors.append(True)

    def test_step_deadline_covers_blocked_identity_and_suppresses_late_authorization(self):
        api = FakeWindowApi()
        host, process, api, _captured = self.make_host(api=api)
        api.block_identify = True
        api.release_identify.clear()
        called = []
        with patch.object(PracticeHost, "_STEP_TIMEOUT_SECONDS", 0.025):
            with self.assertRaises(PracticeHostError):
                host.send_step(0, 1, 0, authorize=lambda: called.append(True) or True)
        self.assertTrue(self.wait_for(lambda: process.stdin.closed))
        api.release_identify.set()
        self.assertEqual(called, [])
        self.assertEqual(len(self.messages(process)), 1)

    def test_authorization_returning_after_timeout_cannot_send_a_delayed_step(self):
        host, process, _api, _captured = self.make_host()
        entered, release = threading.Event(), threading.Event()

        def authorize():
            entered.set()
            release.wait()
            return True

        with patch.object(PracticeHost, "_STEP_TIMEOUT_SECONDS", 0.025):
            with self.assertRaises(PracticeHostError):
                host.send_step(0, 1, 0, authorize=authorize)
        self.assertTrue(entered.is_set())
        self.assertTrue(self.wait_for(lambda: process.stdin.closed))
        release.set()
        self.assertEqual(len(self.messages(process)), 1)

    def test_idle_watchdog_has_a_real_upper_bound_with_a_frozen_clock(self):
        with patch.object(PracticeHost, "_INITIAL_IDLE_TIMEOUT_SECONDS", 0.035), \
                patch.object(PracticeHost, "_WATCHDOG_POLL_SECONDS", 0.003):
            host, process, _api, _captured = self.make_host(clock=lambda: 4.0)
            self.assertTrue(self.wait_for(lambda: not host.is_alive(), timeout=0.3))
            self.assertEqual(len(self.messages(process)), 1)

    def test_interstep_timeout_stops_without_retry(self):
        with patch.object(PracticeHost, "_INTERSTEP_TIMEOUT_SECONDS", 0.035), \
                patch.object(PracticeHost, "_WATCHDOG_POLL_SECONDS", 0.003), \
                patch.object(PracticeHost, "_MIN_STEP_INTERVAL_SECONDS", 0.0):
            host, process, _api, _captured = self.make_host(clock=lambda: 6.0)
            self.assertEqual(host.send_step(0, 1, 0, authorize=lambda: True), "running")
            self.assertTrue(self.wait_for(lambda: not host.is_alive(), timeout=0.3))
            self.assertEqual(len(self.messages(process)), 2)

    def test_terminal_state_is_retained_then_stopped_after_bounded_idle(self):
        with patch.object(PracticeHost, "_TERMINAL_IDLE_TIMEOUT_SECONDS", 0.035), \
                patch.object(PracticeHost, "_WATCHDOG_POLL_SECONDS", 0.003), \
                patch.object(PracticeHost, "_MIN_STEP_INTERVAL_SECONDS", 0.0):
            host, process, _api, _captured = self.make_host()
            for sequence in range(1, 19):
                result = host.send_step(sequence - 1, sequence, 0, authorize=lambda: True)
            self.assertEqual(result, "finished")
            self.assertTrue(host.is_alive())
            self.assertTrue(self.wait_for(lambda: not host.is_alive(), timeout=0.3))
            self.assertEqual(len(self.messages(process)), 19)

    def test_step_frequency_is_capped_at_four_hertz(self):
        host, process, _api, _captured = self.make_host()
        self.assertEqual(PracticeHost._MIN_STEP_INTERVAL_SECONDS, 0.250)
        with patch.object(PracticeHost, "_MIN_STEP_INTERVAL_SECONDS", 10.0):
            self.assertEqual(host.send_step(0, 1, 0, authorize=lambda: True), "running")
            with self.assertRaises(PracticeHostError):
                host.send_step(1, 2, 0, authorize=lambda: True)
        self.assertEqual(len(self.messages(process)), 2)

    def test_child_exit_invalidates_the_host_without_touching_another_process(self):
        host, process, _api, _captured = self.make_host()
        unrelated_process = MemoryPopen(pid=PID + 1)
        process.finish(9)
        self.assertFalse(host.is_alive())
        self.assertIsNone(unrelated_process.poll())
        self.assertEqual(len(self.messages(process)), 1)

    def test_stop_is_idempotent_and_invalidates_future_commands_immediately(self):
        host, process, _api, _captured = self.make_host()
        host.stop()
        host.stop()
        with self.assertRaises(PracticeHostError):
            host.send_step(0, 1, 0, authorize=lambda: True)
        self.assertTrue(self.wait_for(lambda: process.stdin.closed))
        self.assertEqual(len(self.messages(process)), 1)

    def test_injected_host_clock_rollback_stops_before_step_write(self):
        clock = FakeClock(2000.0)
        host, process, _api, _captured = self.make_host(clock=clock)
        clock.set(1999.999)
        with self.assertRaises(PracticeHostError):
            host.send_step(0, 1, 0, authorize=lambda: True)
        self.assertEqual(len(self.messages(process)), 1)


class PracticeHostRunDeadlineIntegrationTests(SyntheticPracticeEnvironment, unittest.TestCase):
    def make_run(self, *, real_clock, capture_first_frame=True):
        run_clock = FakeClock(100.0)
        host_clock = FakeClock(200.0)
        process = MemoryPopen()
        api = FakeWindowApi(pid=process.pid)
        target = object()
        created = {}
        frame_number = [0]

        def launch_host(session_id, group, index):
            host = PracticeHost.launch(
                session_id, group, index,
                popen_factory=lambda *_args, **_kwargs: process,
                clock=host_clock, api=api,
            )
            created["host"] = host
            return host

        def capture(_target):
            frame_id = frame_number[0]
            frame_number[0] += 1
            image = Image.new("RGB", (480, 300), "black")
            draw = ImageDraw.Draw(image)
            center_y = 18 + 14 * frame_id
            draw.ellipse((231, center_y - 9, 249, center_y + 9), fill="#ffb756")
            draw.rectangle((208, 268, 272, 279), fill="#87f4ef")
            return image

        run = PracticeRun(
            practice_session,
            host_launcher=launch_host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=capture,
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda *_args: True,
            on_status=lambda _text: None,
            on_complete=lambda _state: None,
            clock=run_clock,
        )
        self.assertTrue(run.launch(
            mode="teach", group="training", index=0,
            source="manual_keyboard", generation=17,
            round_id=4, base_revision=0,
        ))
        self.addCleanup(run.stop, "close")
        self.drive_until(run, lambda: run.phase == "ready")
        self.assertTrue(run.authorize_first_frame())

        def advance(seconds):
            run_clock.advance(seconds)
            host_clock.advance(seconds)
            real_clock.advance(seconds)

        if capture_first_frame:
            advance(0.250)
            self.assertTrue(run.request_frame())
            self.drive_until(run, lambda: run._frame_displayed)
        return run_clock, advance, process, created["host"], run

    def drive_until(self, run, predicate, timeout=1.0):
        deadline = REAL_MONOTONIC() + timeout
        while REAL_MONOTONIC() < deadline:
            run.poll()
            if predicate():
                return
            time.sleep(0.001)
        run.poll()
        self.assertTrue(predicate())

    def dispatch_and_wait(self, run, process, expected_steps):
        self.assertTrue(run.submit_manual_action(0))
        self.drive_until(
            run,
            lambda: not run.has_pending_operation and run.state.steps == expected_steps,
        )
        step_messages = [
            message for message in PracticeHostTests.messages(process)
            if message["op"] == "step"
        ]
        self.assertEqual(len(step_messages), expected_steps)

    def test_real_host_and_run_accept_exact_500ms_but_reject_501ms(self):
        for elapsed_ms, accepted in ((500, True), (501, False)):
            with self.subTest(elapsed_ms=elapsed_ms):
                real_clock = FakeClock(5000.0)
                with patch.object(practice_host, "_REAL_MONOTONIC", new=real_clock):
                    _run_clock, advance, process, host, run = self.make_run(
                        real_clock=real_clock,
                    )
                    advance(elapsed_ms / 1000)
                    if accepted:
                        self.dispatch_and_wait(run, process, 1)
                        self.assertEqual(host._next_sequence, 2)
                    else:
                        self.assertFalse(run.submit_manual_action(0))
                        self.assertEqual(
                            [message for message in PracticeHostTests.messages(process)
                             if message["op"] == "step"],
                            [],
                        )
                        self.assertEqual(host._next_sequence, 1)
                    run.stop("stop")

    def test_real_host_and_run_accept_exact_30000ms_but_reject_30001ms(self):
        for elapsed_ms, accepted in ((30_000, True), (30_001, False)):
            with self.subTest(elapsed_ms=elapsed_ms):
                real_clock = FakeClock(5000.0)
                with patch.object(practice_host, "_REAL_MONOTONIC", new=real_clock):
                    run_clock, advance, process, host, run = self.make_run(
                        real_clock=real_clock, capture_first_frame=False,
                    )
                    advance(29.750)
                    self.assertTrue(run.request_frame())
                    self.drive_until(run, lambda: run._frame_displayed)
                    advance((elapsed_ms - 29_750) / 1000)
                    submitted = run.submit_manual_action(0)
                    self.assertEqual(
                        submitted, accepted,
                        f"phase={run.phase}, stop={run._stop_reason}, "
                        f"frame_displayed={run._frame_displayed}, "
                        f"steps={run.state.steps}, last_now={run.state.last_now_ms}, "
                        f"run_ms={int(run_clock() * 1000)}, "
                        f"host_ms={int(host._clock() * 1000)}",
                    )
                    if accepted:
                        self.drive_until(
                            run,
                            lambda: not run.has_pending_operation and run.state.steps == 1,
                        )
                        self.assertEqual(host._next_sequence, 2)
                    else:
                        self.assertEqual(len([
                            message for message in PracticeHostTests.messages(process)
                            if message["op"] == "step"
                        ]), 0)
                        self.assertEqual(host._next_sequence, 1)
                    run.stop("stop")

    def test_run_idle_poll_clock_rollback_revokes_without_action(self):
        real_clock = FakeClock(5000.0)
        with patch.object(practice_host, "_REAL_MONOTONIC", new=real_clock):
            run_clock, advance, process, host, run = self.make_run(
                real_clock=real_clock,
            )
            advance(0.100)
            run.poll()
            run_clock.set(100.050)
            run.poll()
            self.assertEqual(run.phase, "stopped")
            self.assertEqual(host._next_sequence, 1)
            self.assertEqual(
                [message for message in PracticeHostTests.messages(process)
                 if message["op"] == "step"],
                [],
            )
if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
