"""Hosted-only acceptance for the installed Linux x86_64 one-folder bundle.

Run with:
    python -B tests/python/integration/verify_linux_install.py --executable /absolute/path/ShadowPlayer

This check uses only a fresh synthetic HOME, the bundle's two executables, and
their own X11 windows. It does not inspect screen pixels, send global input, or
use a game, network service, or user learning files.
"""

from __future__ import annotations

# OpenAI-Codex_LinuxPack
# OpenAI-Codex_SourceCode01

import argparse
from array import array
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
EXPECTED_NOTICE_TITLE_PARTS = (
    "ShadowPlayer Snapshot v1.0.2",
    "Terms, privacy and data use",
)
PRACTICE_WINDOW_TITLE = "ShadowPlayer Practice"
PROTOCOL_VERSION = 1
SESSION_ID = "0123456789abcdef0123456789abcdef"
MAX_CAPTURE_BYTES = 4096
MAX_PROTOCOL_LINE_BYTES = 512
# Must match practice_target.MIN_STEP_INTERVAL_SECONDS for the standalone verifier.
PRACTICE_MIN_STEP_INTERVAL_SECONDS = 0.250
_SHA_PATTERN = re.compile(r"[0-9a-f]{40}\Z")


class AcceptanceFailure(RuntimeError):
    """A fixed, non-sensitive failure code for the hosted verifier."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise AcceptanceFailure(code)


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("non-finite JSON number")


def _parse_json_line(raw: bytes, code: str) -> dict:
    _require(type(raw) is bytes and raw.endswith(b"\n"), code)
    _require(raw.count(b"\n") == 1 and b"\r" not in raw, code)
    try:
        value = json.loads(
            raw[:-1].decode("utf-8", errors="strict"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, ValueError, TypeError):
        raise AcceptanceFailure(code) from None
    _require(type(value) is dict, code)
    return value


def _is_real_path(path: Path) -> bool:
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            return False
        current = path
        while True:
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                return False
            if current.parent == current:
                return True
            current = current.parent
    except (OSError, RuntimeError, ValueError):
        return False


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _read_os_release() -> dict[str, str]:
    values = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.startswith("#"):
                continue
            key, value = line.split("=", 1)
            values[key] = value.strip().strip('"').strip("'")
    except (OSError, UnicodeError):
        raise AcceptanceFailure("ubuntu_release") from None
    return values


def _process_names() -> set[str]:
    names = set()
    try:
        entries = tuple(os.scandir("/proc"))
    except OSError:
        raise AcceptanceFailure("hosted_display_processes") from None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = Path("/proc", entry.name, "comm").read_text(
                encoding="utf-8", errors="strict",
            ).strip()
        except (OSError, UnicodeError):
            continue
        if name:
            names.add(name)
    return names


def _fixture_document():
    """Read only the known synthetic fixture through the production workspace API."""
    env = os.environ
    _require(sys.platform == "linux" and sys.implementation.name == "cpython"
             and tuple(sys.version_info[:3]) == (3, 14, 11), "fixture_host")
    _require(env.get("GITHUB_ACTIONS") == "true"
             and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
             and env.get("RUNNER_OS") == "Linux"
             and env.get("GITHUB_REPOSITORY") == REPOSITORY, "fixture_host")
    run, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
    _require(re.fullmatch(r"[1-9][0-9]{0,19}", run) is not None
             and re.fullmatch(r"[1-9][0-9]{0,5}", attempt) is not None
             and _SHA_PATTERN.fullmatch(env.get("GITHUB_SHA", "")) is not None,
             "fixture_host")
    temp = Path(env.get("RUNNER_TEMP", ""))
    home = Path(env.get("HOME", ""))
    expected_homes = {
        temp / f"shadowplayer-linux-{kind}-home-{run}-{attempt}"
        for kind in ("deb", "tar")
    }
    _require(_is_real_path(temp) and home in expected_homes and _is_real_path(home),
             "fixture_home")
    root = home / "Documents" / "ShadowPlayer"
    path = root / "fixture.jsonl"
    _require(_is_real_path(root) and _is_real_path(path), "fixture_path")
    try:
        for directory in (home, home / "Documents", root):
            info = directory.lstat()
            _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid(),
                     "fixture_path")
        before = path.lstat()
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                 and before.st_uid == os.getuid() and stat.S_IMODE(before.st_mode) & 0o077 == 0,
                 "fixture_path")
        from shadowplayer_worker.workspace import learning_workspace
        document = learning_workspace.open_document(root, path)
        after = path.lstat()
    except (OSError, ValueError):
        raise AcceptanceFailure("fixture_read") from None
    expected = '{"kind":"synthetic-linux-retention-fixture","version":1}\n'
    _require(document.root == root and document.path == path
             and document.text == expected and not document.utf8_bom
             and document.snapshot.sha256 == hashlib.sha256(expected.encode("utf-8")).hexdigest()
             and document.snapshot.size == len(expected.encode("utf-8"))
             and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
             == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
             "fixture_changed")
    return document.snapshot



def _preflight(executable_arg: str) -> tuple[Path, Path, Path, str, str, dict[str, str]]:
    _require(sys.platform == "linux", "hosted_linux_only")
    _require(sys.implementation.name == "cpython", "python_implementation")
    _require(tuple(sys.version_info[:3]) == (3, 14, 11), "python_version")
    _require(struct.calcsize("P") == 8, "python_architecture")
    _require(platform.machine().lower() in {"x86_64", "amd64"}, "host_architecture")

    environment = os.environ
    _require(environment.get("GITHUB_ACTIONS") == "true", "github_actions_required")
    _require(environment.get("RUNNER_ENVIRONMENT") == "github-hosted", "hosted_runner_required")
    _require(environment.get("RUNNER_OS") == "Linux", "linux_runner_required")
    _require(environment.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_identity")
    commit = environment.get("GITHUB_SHA", "")
    _require(_SHA_PATTERN.fullmatch(commit) is not None, "source_commit")
    release = _read_os_release()
    _require(release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04", "ubuntu_release")

    runner_temp_text = environment.get("RUNNER_TEMP", "")
    workspace_text = environment.get("GITHUB_WORKSPACE", "")
    home_text = environment.get("HOME", "")
    _require(bool(runner_temp_text and workspace_text and home_text), "runner_paths")
    runner_temp = Path(runner_temp_text)
    workspace = Path(workspace_text)
    home = Path(home_text)
    _require(_is_real_path(runner_temp) and runner_temp.is_dir(), "runner_temp_path")
    _require(_is_real_path(workspace) and workspace.is_dir(), "workspace_path")
    _require(_is_real_path(home) and home.is_dir(), "isolated_home")
    _require(_is_within(home, runner_temp) and home != runner_temp, "isolated_home")

    display_name = environment.get("DISPLAY", "")
    _require(bool(display_name), "x11_display")
    xauthority_text = environment.get("XAUTHORITY", "")
    _require(bool(xauthority_text), "xauthority_missing")
    xauthority = Path(xauthority_text)
    _require(xauthority.is_absolute() and _is_real_path(xauthority), "xauthority_path")
    try:
        xauthority_info = xauthority.lstat()
    except OSError:
        raise AcceptanceFailure("xauthority_path") from None
    _require(
        stat.S_ISREG(xauthority_info.st_mode) and xauthority_info.st_nlink == 1
        and 0 < xauthority_info.st_size <= 65536
        and xauthority_info.st_uid == os.getuid()
        and stat.S_IMODE(xauthority_info.st_mode) & 0o077 == 0
        and xauthority.parent.name.startswith("xvfb-run.")
        and (
            _is_within(xauthority, runner_temp)
            or _is_within(xauthority, Path("/tmp"))
        ),
        "xauthority_path",
    )
    _require(shutil.which("Xvfb") is not None and shutil.which("openbox") is not None,
             "xvfb_openbox_tools")
    process_names = _process_names()
    _require("Xvfb" in process_names and "openbox" in process_names, "xvfb_openbox_processes")

    try:
        xlib_version = importlib.metadata.version("python-xlib")
        pillow_version = importlib.metadata.version("Pillow")
        from PIL import Image as _PillowImage  # noqa: F401
    except (importlib.metadata.PackageNotFoundError, ImportError):
        raise AcceptanceFailure("runtime_dependencies") from None
    _require(xlib_version == "0.33" and bool(pillow_version), "runtime_dependencies")

    executable = Path(executable_arg)
    _require(executable.is_absolute() and executable.name == "ShadowPlayer", "executable_argument")
    practice = executable.parent / "ShadowPlayerPractice"
    _require(_is_real_path(executable) and _is_real_path(practice), "bundle_paths")
    _require(executable.is_file() and practice.is_file(), "bundle_files")
    _require(
        executable.parent == Path("/opt/shadowplayer")
        or (_is_within(executable, runner_temp) and _is_within(practice, runner_temp)),
        "bundle_location",
    )
    for binary in (executable, practice):
        try:
            info = binary.lstat()
            with binary.open("rb") as stream:
                header = stream.read(20)
        except OSError:
            raise AcceptanceFailure("bundle_files") from None
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "bundle_file_identity")
        _require(os.access(binary, os.X_OK), "bundle_not_executable")
        _require(
            len(header) == 20 and header[:4] == b"\x7fELF"
            and header[4] == 2 and header[5] == 1
            and int.from_bytes(header[18:20], "little") == 62,
            "bundle_elf_architecture",
        )

    try:
        child_home = Path(tempfile.mkdtemp(
            prefix="shadowplayer-linux-launch-qa-", dir=str(home),
        ))
    except OSError:
        raise AcceptanceFailure("isolated_child_home") from None
    _require(_is_real_path(child_home) and child_home.is_dir(), "isolated_child_home")
    try:
        _require(next(child_home.iterdir(), None) is None, "isolated_child_home")
    except OSError:
        raise AcceptanceFailure("isolated_child_home") from None

    # Pass a minimal environment and only the private Xvfb authorization path.
    child_environment = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "TMPDIR": str(child_home),
        "DISPLAY": display_name,
        "XAUTHORITY": str(xauthority),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return executable, practice, child_home, commit, display_name, child_environment


def _stop_direct_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=2.0)
        return
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        try:
            process.kill()
            process.wait(timeout=2.0)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _capture_bounded(argv: list[str], *, cwd: Path, environment: dict[str, str],
                     timeout: float, code: str) -> tuple[int, bytes, bytes]:
    try:
        process = subprocess.Popen(
            argv, cwd=str(cwd), env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure(code) from None
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    selector = selectors.DefaultSelector()
    try:
        for name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        deadline = time.monotonic() + timeout
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AcceptanceFailure(code)
            for key, _mask in selector.select(min(remaining, 0.25)):
                try:
                    block = os.read(key.fileobj.fileno(), 1024)
                except BlockingIOError:
                    continue
                if not block:
                    selector.unregister(key.fileobj)
                    continue
                target = captured[key.data]
                target.extend(block)
                if len(target) > MAX_CAPTURE_BYTES:
                    raise AcceptanceFailure(code)
        try:
            return_code = process.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise AcceptanceFailure(code) from None
        return return_code, bytes(captured["stdout"]), bytes(captured["stderr"])
    except AcceptanceFailure:
        _stop_direct_process(process)
        raise
    finally:
        selector.close()
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        if process.poll() is None:
            _stop_direct_process(process)


def _expect_self_check(binary: Path, *, app: str, commit: str,
                       environment: dict[str, str], gui: bool) -> None:
    code = "gui_self_check" if gui else "practice_self_check"
    return_code, stdout, stderr = _capture_bounded(
        [str(binary), "--self-check"], cwd=binary.parent,
        environment=environment, timeout=30.0, code=code,
    )
    _require(return_code == 0 and stderr == b"", code)
    payload = _parse_json_line(stdout, code)
    if gui:
        _require(
            set(payload) == {"schema", "app", "commit", "languages", "notice", "workspace"}
            and type(payload.get("schema")) is int and payload["schema"] == 1
            and payload.get("app") == app and payload.get("commit") == commit
            and type(payload.get("languages")) is int and payload["languages"] == 5
            and payload.get("notice") is True and payload.get("workspace") is True,
            code,
        )
    else:
        _require(
            set(payload) == {"schema", "app", "commit", "child"}
            and type(payload.get("schema")) is int and payload["schema"] == 1
            and payload.get("app") == app and payload.get("commit") == commit
            and payload.get("child") is True,
            code,
        )


def _x11_connection():
    try:
        from Xlib import X, Xatom, display
        from Xlib.protocol import event as xevent
        connection = display.Display()
        root = connection.screen().root
        support = root.get_full_property(
            connection.intern_atom("_NET_SUPPORTING_WM_CHECK"), X.AnyPropertyType,
        )
        client_list_atom = connection.intern_atom("_NET_CLIENT_LIST")
    except Exception:
        raise AcceptanceFailure("x11_connection") from None
    _require(support is not None and len(support.value) == 1, "x11_window_manager")
    _client_window_ids(root, client_list_atom, Xatom)
    return connection, root, X, Xatom, xevent, client_list_atom


def _client_window_ids(root, client_list_atom: int, Xatom) -> tuple[int, ...]:
    try:
        prop = root.get_full_property(client_list_atom, Xatom.WINDOW)
    except Exception:
        raise AcceptanceFailure("x11_client_list_read") from None
    # python-xlib decodes a 32-bit property to an unsigned array, even when empty.
    values = getattr(prop, "value", None)
    _require(
        getattr(prop, "property_type", None) == Xatom.WINDOW
        and getattr(prop, "format", None) == 32
        and getattr(prop, "bytes_after", None) == 0
        and isinstance(values, array) and values.typecode in ("I", "L")
        and values.itemsize == 4,
        "x11_client_list_invalid",
    )
    ids = tuple(values)
    _require(0 not in ids and len(set(ids)) == len(ids), "x11_client_list_invalid")
    return ids


def _pid_for_window(window, pid_atom: int, Xatom) -> int | None:
    try:
        prop = window.get_full_property(pid_atom, Xatom.CARDINAL)
        if prop is None or len(prop.value) != 1:
            return None
        return int(prop.value[0])
    except Exception:
        return None


def _window_title(window, connection, Xatom) -> str | None:
    try:
        name_atom = connection.intern_atom("_NET_WM_NAME")
        utf8_atom = connection.intern_atom("UTF8_STRING")
        prop = window.get_full_property(name_atom, utf8_atom)
        if prop is None:
            prop = window.get_full_property(connection.intern_atom("WM_NAME"), Xatom.STRING)
        if prop is None:
            return None
        return bytes(prop.value).decode("utf-8", errors="strict")
    except (UnicodeError, TypeError, ValueError):
        return None


def _find_owned_visible_window(connection, root, pid: int, *, X, Xatom,
                               client_list_atom: int,
                               expected_window_id: int | None = None):
    candidates = _client_window_ids(root, client_list_atom, Xatom)
    if expected_window_id is not None:
        if expected_window_id not in candidates:
            return None
        candidates = (expected_window_id,)
    pid_atom = connection.intern_atom("_NET_WM_PID")
    for window_id in candidates:
        try:
            window = connection.create_resource_object("window", int(window_id))
            if _pid_for_window(window, pid_atom, Xatom) != pid:
                continue
            attributes = window.get_attributes()
            if attributes.map_state != X.IsViewable:
                continue
            title = _window_title(window, connection, Xatom)
            if title is not None:
                return int(window_id), title, window
        except Exception:
            continue
    return None


def _wait_for_owned_window(connection, root, process: subprocess.Popen, *,
                           X, Xatom, client_list_atom: int, title_parts: tuple[str, ...],
                           window_id: int | None = None, timeout: float = 20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _require(process.poll() is None, "window_process_exited")
        try:
            connection.sync()
        except Exception:
            raise AcceptanceFailure("x11_connection") from None
        result = _find_owned_visible_window(
            connection, root, process.pid, X=X, Xatom=Xatom,
            client_list_atom=client_list_atom, expected_window_id=window_id,
        )
        if result is not None and all(part in result[1] for part in title_parts):
            return result
        time.sleep(0.1)
    raise AcceptanceFailure("owned_window_timeout")


def _request_close(connection, window, *, X, Xatom, xevent) -> None:
    protocols_atom = connection.intern_atom("WM_PROTOCOLS")
    delete_atom = connection.intern_atom("WM_DELETE_WINDOW")
    try:
        protocols = window.get_full_property(protocols_atom, Xatom.ATOM)
    except Exception:
        raise AcceptanceFailure("window_close_protocol") from None
    _require(protocols is not None and delete_atom in tuple(int(v) for v in protocols.value),
             "window_close_protocol")
    try:
        close_message = xevent.ClientMessage(
            window=window,
            client_type=protocols_atom,
            data=(32, [delete_atom, X.CurrentTime, 0, 0, 0]),
        )
        window.send_event(close_message, event_mask=X.NoEventMask, propagate=False)
        connection.flush()
    except Exception:
        raise AcceptanceFailure("window_close_send") from None


def _wait_for_exit(process: subprocess.Popen, *, code: str, timeout: float) -> None:
    try:
        return_code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_direct_process(process)
        raise AcceptanceFailure(code) from None
    _require(return_code == 0, code)


def _wait_window_removed(root, window_id: int, Xatom, *, client_list_atom: int,
                         code: str) -> None:
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if window_id not in _client_window_ids(root, client_list_atom, Xatom):
            return
        time.sleep(0.05)
    raise AcceptanceFailure(code)


def _check_gui_window(executable: Path, *, environment: dict[str, str],
                      connection, root, X, Xatom, xevent, client_list_atom: int) -> None:
    try:
        process = subprocess.Popen(
            [str(executable)], cwd=str(executable.parent), env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure("gui_launch") from None
    try:
        window_id, title, window = _wait_for_owned_window(
            connection, root, process, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
            title_parts=EXPECTED_NOTICE_TITLE_PARTS,
        )
        _require(all(part in title for part in EXPECTED_NOTICE_TITLE_PARTS), "notice_title")
        _request_close(connection, window, X=X, Xatom=Xatom, xevent=xevent)
        _wait_for_exit(process, code="gui_stop", timeout=5.0)
        _wait_window_removed(root, window_id, Xatom, client_list_atom=client_list_atom,
                             code="gui_window_persisted")
    finally:
        if process.poll() is None:
            _stop_direct_process(process)


class _PracticePipeReader:
    """Read only the private child JSONL pipe with a strict byte cap."""

    def __init__(self, process: subprocess.Popen):
        self.process = process
        self.stdout_buffer = bytearray()
        self.selector = selectors.DefaultSelector()
        self.closed = set()
        for stream, name in ((process.stdout, "stdout"), (process.stderr, "stderr")):
            os.set_blocking(stream.fileno(), False)
            self.selector.register(stream, selectors.EVENT_READ, name)

    def read_line(self, *, timeout: float, code: str) -> bytes:
        deadline = time.monotonic() + timeout
        while True:
            newline = self.stdout_buffer.find(b"\n")
            if newline >= 0:
                _require(newline + 1 <= MAX_PROTOCOL_LINE_BYTES, code)
                line = bytes(self.stdout_buffer[:newline + 1])
                del self.stdout_buffer[:newline + 1]
                return line
            _require(len(self.stdout_buffer) <= MAX_PROTOCOL_LINE_BYTES, code)
            _require(self.process.poll() is None, code)
            remaining = deadline - time.monotonic()
            _require(remaining > 0, code)
            for key, _mask in self.selector.select(min(remaining, 0.25)):
                try:
                    block = os.read(key.fileobj.fileno(), MAX_PROTOCOL_LINE_BYTES + 1)
                except BlockingIOError:
                    continue
                if key.data == "stderr" and block:
                    raise AcceptanceFailure(code)
                if not block:
                    self.selector.unregister(key.fileobj)
                    self.closed.add(key.data)
                    continue
                if key.data == "stdout":
                    self.stdout_buffer.extend(block)
                    _require(len(self.stdout_buffer) <= MAX_PROTOCOL_LINE_BYTES, code)

    def close(self) -> None:
        self.selector.close()


def _write_protocol(process: subprocess.Popen, message: dict, code: str) -> None:
    try:
        line = (json.dumps(message, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
        _require(len(line) <= MAX_PROTOCOL_LINE_BYTES, code)
        process.stdin.write(line)
        process.stdin.flush()
    except (OSError, UnicodeError, TypeError, ValueError):
        raise AcceptanceFailure(code) from None


def _check_practice_child(binary: Path, *, environment: dict[str, str],
                          connection, root, X, Xatom, client_list_atom: int) -> None:
    code = "practice_protocol"
    try:
        process = subprocess.Popen(
            [str(binary), "--practice-child"], cwd=str(binary.parent), env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure("practice_launch") from None
    reader = _PracticePipeReader(process)
    try:
        _write_protocol(process, {
            "v": PROTOCOL_VERSION,
            "session": SESSION_ID,
            "seq": 0,
            "op": "open",
            "group": "training",
            "index": 0,
        }, code)
        opened = _parse_json_line(reader.read_line(timeout=6.0, code=code), code)
        _require(
            set(opened) == {"v", "session", "seq", "status", "hwnd"}
            and type(opened.get("v")) is int and opened["v"] == PROTOCOL_VERSION
            and opened.get("session") == SESSION_ID
            and type(opened.get("seq")) is int and opened["seq"] == 0
            and opened.get("status") == "idle"
            and type(opened.get("hwnd")) is int and opened["hwnd"] > 0,
            code,
        )
        window_id, title, _window = _wait_for_owned_window(
            connection, root, process, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
            title_parts=(PRACTICE_WINDOW_TITLE,), window_id=opened["hwnd"],
        )
        _require(title == PRACTICE_WINDOW_TITLE, code)

        time.sleep(PRACTICE_MIN_STEP_INTERVAL_SECONDS)
        _write_protocol(process, {
            "v": PROTOCOL_VERSION,
            "session": SESSION_ID,
            "seq": 1,
            "op": "step",
            "frame": 0,
            "action": 0,
        }, code)
        stepped = _parse_json_line(reader.read_line(timeout=6.0, code=code), code)
        _require(
            set(stepped) == {"v", "session", "seq", "status"}
            and type(stepped.get("v")) is int and stepped["v"] == PROTOCOL_VERSION
            and stepped.get("session") == SESSION_ID
            and type(stepped.get("seq")) is int and stepped["seq"] == 1
            and stepped.get("status") == "running",
            code,
        )
        _require(
            _find_owned_visible_window(
                connection, root, process.pid, X=X, Xatom=Xatom,
                client_list_atom=client_list_atom, expected_window_id=window_id,
            ) is not None,
            code,
        )
        process.stdin.close()
        process.stdin = None
        _wait_for_exit(process, code="practice_stop", timeout=5.0)
        _wait_window_removed(root, window_id, Xatom, client_list_atom=client_list_atom,
                             code="practice_window_persisted")
    finally:
        reader.close()
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            _stop_direct_process(process)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--executable")
    mode.add_argument("--fixture-only", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        initial = _fixture_document()
        if arguments.fixture_only:
            print("LINUX_WORKSPACE_FIXTURE_OK")
            return 0
        executable, practice, _home, commit, _display_name, child_environment = _preflight(
            arguments.executable,
        )
        _expect_self_check(
            executable, app="ShadowPlayer", commit=commit,
            environment=child_environment, gui=True,
        )
        _expect_self_check(
            practice, app="ShadowPlayerPractice", commit=commit,
            environment=child_environment, gui=False,
        )
        connection, root, X, Xatom, xevent, client_list_atom = _x11_connection()
        try:
            _check_gui_window(
                executable, environment=child_environment,
                connection=connection, root=root, X=X, Xatom=Xatom, xevent=xevent,
                client_list_atom=client_list_atom,
            )
            _check_practice_child(
                practice, environment=child_environment,
                connection=connection, root=root, X=X, Xatom=Xatom,
                client_list_atom=client_list_atom,
            )
        finally:
            connection.close()
        _require(_fixture_document() == initial, "fixture_changed")
    except AcceptanceFailure as failure:
        print(f"LINUX_INSTALL_QA_FAIL:{failure.code}", file=sys.stderr)
        return 1
    except Exception:
        print("LINUX_INSTALL_QA_FAIL:unexpected", file=sys.stderr)
        return 1
    print("LINUX_INSTALL_QA_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_launch_qa
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_Snapshot102_SC04
