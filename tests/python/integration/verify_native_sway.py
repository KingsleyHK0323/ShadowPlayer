"""Verify the native shell in the dedicated hosted Sway session.

The wrapper owns Sway and the network/PID namespaces. This process owns only
its probe children. OpenAI-Codex_NativeSwayQAAY
"""

from __future__ import annotations

import ctypes
from contextlib import contextmanager
import os
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path


_WORKSPACE = Path(__file__).absolute().parents[3]
_SWAYMSG = "/usr/bin/swaymsg"
_OUTPUT = "HEADLESS-1"
_MODE = (1920, 1080)
_CASES = ((125, 1.25, (1536, 864)), (150, 1.5, (1280, 720)))
_BACKENDS = ("wayland", "xwayland")
_IPC_LIMIT = 256 * 1024
_PROBE_LIMIT = 512
_PROBE_SECONDS = 35
_TOTAL_SECONDS = 175


class Failure(Exception):
    """A fixed, non-sensitive diagnostic."""

    def __init__(self, code):
        self.code = code


def require(condition, code):
    if not condition:
        raise Failure(code)


def directory(value, code, *, parent=None, private=False):
    """Reject links in every component before using a hosted directory."""
    path = Path(value)
    require(path.is_absolute() and ".." not in path.parts, code)
    if parent is not None:
        require(path != parent and path.is_relative_to(parent), code)
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            require(stat.S_ISDIR(info.st_mode), code)
        info = path.lstat()
        if private:
            require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, code)
    except OSError:
        raise Failure(code) from None
    return path


def owned_socket(path, code):
    try:
        info = path.lstat()
        require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), code)
    except OSError:
        raise Failure(code) from None


def process_identity(pid, name, parent=None):
    """Inspect only an explicitly identified session process."""
    require(type(pid) is int and pid > 1, "process_identity")
    base = Path("/proc") / str(pid)
    try:
        require(base.stat().st_uid == os.getuid(), "process_identity")
        require((base / "comm").read_text(encoding="ascii").strip() == name, "process_identity")
        if parent is not None:
            text = (base / "stat").read_text(encoding="ascii")
            tail = text.rsplit(")", 1)[1].split()
            require(len(tail) > 1 and int(tail[1]) == parent, "process_identity")
    except (OSError, ValueError, IndexError, UnicodeError):
        raise Failure("process_identity") from None


def peer_socket(path, code, timeout=2):
    owned_socket(path, code)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(str(path))
        pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        require(uid == os.getuid() and pid > 1, code)
        return sock, pid
    except (OSError, ValueError, struct.error):
        sock.close()
        raise Failure(code) from None
    except BaseException:
        sock.close()
        raise


def check_host():
    env = os.environ
    expected = {
        "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code", "GITHUB_JOB": "native",
        "RUNNER_OS": "Linux", "RUNNER_ENVIRONMENT": "github-hosted", "RUNNER_ARCH": "X64",
        "SHADOWPLAYER_HEADLESS_SHELL": "1", "XDG_SESSION_TYPE": "wayland",
        "WLR_BACKENDS": "headless", "WLR_HEADLESS_OUTPUTS": "1", "WLR_RENDERER": "pixman",
        "LIBGL_ALWAYS_SOFTWARE": "1", "SLINT_BACKEND": "winit-software",
    }
    require(sys.platform == "linux" and os.uname().machine == "x86_64"
            and os.getuid() != 0 and sys.flags.isolated and sys.dont_write_bytecode
            and all(env.get(k) == v for k, v in expected.items()), "host_identity")
    require(not any(k in env for k in ("SLINT_SCALE_FACTOR", "WINIT_X11_SCALE_FACTOR",
                                      "WAYLAND_SOCKET")), "scale_override")
    require(re.fullmatch(r"[0-9a-f]{40}", env.get("GITHUB_SHA", "")) is not None
            and env.get("GITHUB_WORKSPACE") == str(_WORKSPACE)
            and Path.cwd() == _WORKSPACE, "workspace_identity")
    directory(str(_WORKSPACE), "workspace_identity")
    temp = directory(env.get("RUNNER_TEMP", ""), "runner_temp")
    work = directory(env.get("SHADOWPLAYER_SHELL_WORK", ""), "work_directory",
                     parent=temp, private=True)
    require(work.parent == temp and re.fullmatch(r"shadowplayer-sway\.[A-Za-z0-9]{8}", work.name),
            "work_directory")
    for name, key in (("runtime", "XDG_RUNTIME_DIR"), ("home", "HOME"),
                      ("config", "XDG_CONFIG_HOME"), ("data", "XDG_DATA_HOME"),
                      ("state", "XDG_STATE_HOME"), ("cache", "XDG_CACHE_HOME")):
        require(env.get(key) == str(work / name), "session_directory")
        directory(env[key], "session_directory", parent=work, private=name == "runtime")
        require((work / name).stat().st_uid == os.getuid(), "session_directory")
    target = temp / "shadowplayer-desktop-target"
    require(env.get("CARGO_TARGET_DIR") == str(target), "probe_path")
    executable = target / "release" / "examples" / "linux_shell_probe"
    directory(str(executable.parent), "probe_path", parent=temp)
    try:
        info = executable.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not info.st_mode & 0o022 and os.access(executable, os.X_OK), "probe_path")
    except OSError:
        raise Failure("probe_path") from None
    runtime = work / "runtime"
    wayland, display = env.get("WAYLAND_DISPLAY", ""), env.get("DISPLAY", "")
    require(re.fullmatch(r"wayland-[0-9]{1,6}", wayland)
            and re.fullmatch(r":[0-9]{1,6}(?:\.0)?", display), "display_identity")
    owned_socket(runtime / wayland, "wayland_socket")
    sway = Path(env.get("SWAYSOCK", ""))
    require(sway.parent == runtime and re.fullmatch(
        rf"sway-ipc\.{os.getuid()}\.[1-9][0-9]*\.sock", sway.name), "sway_socket")
    sock, sway_pid = peer_socket(sway, "sway_socket")
    sock.close()
    process_identity(sway_pid, "sway")
    return sway, sway_pid, display, executable


def remaining(deadline, limit):
    seconds = min(limit, deadline - time.monotonic())
    require(seconds > 0, "timeout")
    return seconds


def ipc(sway, kind, deadline, payload=None):
    owned_socket(sway, "sway_socket")
    args = [_SWAYMSG, "-r", "-s", str(sway), "-t", kind]
    if payload is not None:
        args.append(payload)
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=False, shell=False,
                                cwd=str(sway.parent.parent), timeout=remaining(deadline, 3),
                                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        raise Failure("sway_timeout") from None
    except OSError:
        raise Failure("sway_unavailable") from None
    require(result.returncode == 0 and 0 < len(result.stdout) <= _IPC_LIMIT, "sway_reply")
    try:
        return __import__("json").loads(result.stdout.decode("utf-8", "strict"))
    except (UnicodeError, ValueError, RecursionError):
        raise Failure("sway_reply") from None


def set_scale(sway, scale, deadline):
    outputs = ipc(sway, "get_outputs", deadline)
    require(type(outputs) is list and len(outputs) == 1 and type(outputs[0]) is dict
            and outputs[0].get("name") == _OUTPUT and outputs[0].get("active") is True,
            "output_identity")
    require(not views(ipc(sway, "get_tree", deadline)), "session_not_empty")
    for command in (f"output {_OUTPUT} mode --custom 1920x1080", f"output {_OUTPUT} scale {scale}"):
        reply = ipc(sway, "command", deadline, command)
        require(type(reply) is list and len(reply) == 1 and type(reply[0]) is dict
                and reply[0].get("success") is True, "output_command")


def check_output(sway, scale, logical, deadline):
    outputs = ipc(sway, "get_outputs", deadline)
    require(type(outputs) is list and len(outputs) == 1 and type(outputs[0]) is dict, "output_identity")
    output = outputs[0]
    mode, rect = output.get("current_mode"), output.get("rect")
    require(output.get("name") == _OUTPUT and output.get("active") is True
            and type(mode) is dict and (mode.get("width"), mode.get("height")) == _MODE
            and output.get("scale") == scale and dimensions(rect) == logical, "output_geometry")
    return rect


def dimensions(rect):
    if type(rect) is not dict:
        return None
    values = rect.get("width"), rect.get("height")
    return values if all(type(v) is int and v > 0 for v in values) else None


def views(tree):
    pending, found, count = [(tree, None)], [], 0
    while pending:
        node, output = pending.pop()
        count += 1
        require(type(node) is dict and count <= 128, "tree_shape")
        if node.get("type") == "output":
            output = node.get("name")
        if node.get("shell") is not None or node.get("window") is not None or node.get("app_id") is not None:
            found.append((output, node))
        for key in ("nodes", "floating_nodes"):
            children = node.get(key)
            require(type(children) is list and len(children) <= 128, "tree_shape")
            pending.extend((child, output) for child in children)
    return found


def inside(rect, bounds):
    size, outer = dimensions(rect), dimensions(bounds)
    if size is None or outer is None:
        return False
    x, y, left, top = (rect.get("x"), rect.get("y"), bounds.get("x"), bounds.get("y"))
    return (all(type(v) is int for v in (x, y, left, top))
            and left <= x and top <= y and x + size[0] <= left + outer[0]
            and y + size[1] <= top + outer[1])


def view_identity(tree, backend, pid, output_rect, previous=None):
    """Return a stable view key, or None while the first window is mapping."""
    found = views(tree)
    if not found:
        return None
    require(len(found) == 1, "foreign_view")
    output, node = found[0]
    shell = "xdg_shell" if backend == "wayland" else "xwayland"
    require(output == _OUTPUT and node.get("shell") == shell, "view_shell")
    view_pid = node.get("pid")
    if backend == "wayland":
        require(type(view_pid) is int and view_pid == pid, "view_pid")
    else:
        require(view_pid is None or (type(view_pid) is int and view_pid in (0, pid)), "view_pid")
    if node.get("focused") is not True or node.get("visible") is not True:
        if previous is not None:
            xid = node.get("window") if backend == "xwayland" else None
            require(node.get("visible") is False and node.get("focused") is False
                    and (node.get("id"), xid) == previous, "view_changed")
        return None
    require(node.get("border") in ("none", "csd") and node.get("floating") not in ("user_on", "auto_on"),
            "view_geometry")
    rect = node.get("rect")
    require(inside(rect, output_rect) and dimensions(rect) == dimensions(output_rect)
            and (rect.get("x"), rect.get("y")) == (output_rect.get("x"), output_rect.get("y")),
            "view_geometry")
    # Sway reports client content relative to the outer rectangle.
    content = node.get("window_rect")
    require(type(content) is dict and type(content.get("x")) is int and type(content.get("y")) is int
            and (content["x"], content["y"]) == (0, 0) and dimensions(content) == dimensions(output_rect),
            "view_geometry")
    key = node.get("id")
    require(type(key) is int and key > 0, "view_identity")
    if backend == "xwayland":
        xid = node.get("window")
        if xid is None or (type(xid) is int and xid == 0):
            return None
        require(type(xid) is int and 0 < xid < 2**32, "xid_identity")
        return key, xid
    require(node.get("window") is None, "view_shell")
    return key, None


def system_library(name):
    root = Path("/usr/lib/x86_64-linux-gnu")
    try:
        for part in (*reversed(root.parents), root):
            info = part.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0
                    and not info.st_mode & 0o022, "x11_unavailable")
        path = (root / name).resolve(strict=True)
        info = path.lstat()
        require(path.parent == root and stat.S_ISREG(info.st_mode) and info.st_uid == 0
                and not info.st_mode & 0o022, "x11_unavailable")
        return ctypes.CDLL(str(path))
    except (OSError, RuntimeError):
        raise Failure("x11_unavailable") from None


# OpenAI-Codex_NativeSwayQAAY: XRes identifies the X11 client at the server.
# No window title or client-supplied PID property is used as ownership proof.
def x11_owner(display, sway_pid, xid, deadline):
    x11_dir = directory("/tmp/.X11-unix", "x11_socket")
    path = x11_dir / ("X" + display[1:].split(".")[0])
    sock, server_pid = peer_socket(path, "x11_socket")
    try:
        # wlroots may create the listening socket before starting Xwayland.
        if server_pid == sway_pid:
            process_identity(sway_pid, "sway")
        else:
            process_identity(server_pid, "Xwayland", sway_pid)
        # A fresh connection without credentials must be accepted by this
        # isolated server. Never read an authority file or fall back to it.
        xcb = system_library("libxcb.so.1")
        res = system_library("libxcb-res.so.0")
        libc = ctypes.CDLL(None)
        pointer = ctypes.c_void_p
        uint = ctypes.c_uint32

        def bind(lib, name, args, result):
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, result
            return fn

        class Cookie(ctypes.Structure):
            _fields_ = [("sequence", uint)]

        class Spec(ctypes.Structure):
            _fields_ = [("client", uint), ("mask", uint)]

        class Value(ctypes.Structure):
            _fields_ = [("spec", Spec), ("length", uint)]

        class Iterator(ctypes.Structure):
            _fields_ = [("data", ctypes.POINTER(Value)), ("rem", ctypes.c_int), ("index", ctypes.c_int)]

        connect = bind(xcb, "xcb_connect_to_fd", [ctypes.c_int, pointer], pointer)
        disconnect = bind(xcb, "xcb_disconnect", [pointer], None)
        fd_of = bind(xcb, "xcb_get_file_descriptor", [pointer], ctypes.c_int)
        flush = bind(xcb, "xcb_flush", [pointer], ctypes.c_int)
        poll = bind(xcb, "xcb_poll_for_reply", [pointer, uint, ctypes.POINTER(pointer),
                                              ctypes.POINTER(pointer)], ctypes.c_int)
        free = bind(libc, "free", [pointer], None)
        version = bind(res, "xcb_res_query_version", [pointer, ctypes.c_uint8, ctypes.c_uint8], Cookie)
        ids = bind(res, "xcb_res_query_client_ids", [pointer, uint, ctypes.POINTER(Spec)], Cookie)
        iterator = bind(res, "xcb_res_query_client_ids_ids_iterator", [pointer], Iterator)
        values = bind(res, "xcb_res_client_id_value_value", [ctypes.POINTER(Value)], ctypes.POINTER(uint))
        value_length = bind(res, "xcb_res_client_id_value_value_length", [ctypes.POINTER(Value)], ctypes.c_int)
        connection = connect(sock.detach(), None)
        require(bool(connection), "x11_connection")
        try:
            def reply(cookie):
                require(flush(connection) > 0, "x11_connection")
                while True:
                    result, error = pointer(), pointer()
                    if poll(connection, cookie.sequence, ctypes.byref(result), ctypes.byref(error)):
                        if error.value:
                            free(error)
                            if result.value:
                                free(result)
                            raise Failure("x11_reply")
                        require(bool(result.value), "x11_reply")
                        return result
                    wait = remaining(deadline, 0.1)
                    select.select([fd_of(connection)], [], [], wait)

            response = reply(version(connection, 1, 2))
            try:
                # XRes version reply fields follow the eight-byte X11 header.
                major, minor = struct.unpack_from("=HH", ctypes.string_at(response, 12), 8)
                require((major, minor) >= (1, 2), "x11_version")
            finally:
                free(response)
            spec = Spec(xid, 2)  # XRES_CLIENT_ID_MASK_LOCAL_CLIENT_PID
            response = reply(ids(connection, 1, ctypes.byref(spec)))
            try:
                entries = iterator(response)
                require(entries.rem == 1 and bool(entries.data), "x11_identity")
                entry = entries.data.contents
                require(entry.spec.mask == 2 and value_length(entries.data) == 1, "x11_identity")
                result = values(entries.data)
                require(bool(result) and result[0] > 1, "x11_identity")
                return int(result[0])
            finally:
                free(response)
        finally:
            disconnect(connection)
    except (OSError, AttributeError, ValueError, struct.error):
        raise Failure("x11_unavailable") from None
    finally:
        sock.close()


# OpenAI-Codex_NativeSwayQAAY: Bound native library calls to a disposable child.
def bounded_x11_owner(display, sway_pid, xid, deadline):
    read_fd, write_fd = os.pipe()
    try:
        child = os.fork()
    except OSError:
        os.close(read_fd)
        os.close(write_fd)
        raise Failure("x11_unavailable") from None
    if child == 0:
        try:
            os.close(read_fd)
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, 1)
            os.dup2(null, 2)
            os.close(null)
            import resource

            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            pid = x11_owner(display, sway_pid, xid, deadline)
            os.write(write_fd, struct.pack("!I", pid))
            os._exit(0)
        except BaseException:
            os._exit(1)
    os.close(write_fd)
    received = False
    try:
        ready, _, _ = select.select([read_fd], [], [], remaining(deadline, 3))
        require(bool(ready), "x11_timeout")
        data = os.read(read_fd, 4)
        require(len(data) == 4, "x11_unavailable")
        received = True
        return struct.unpack("!I", data)[0]
    finally:
        os.close(read_fd)
        if not received:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass
        os.waitpid(child, 0)


def verify_x11_pid(actual, expected):
    require(type(actual) is int and type(expected) is int and actual == expected, "x11_identity")


# OpenAI-Codex_SwayBusAZ: Own a private bus for each GUI probe, never for other children.
def probe_bus_address(path):
    value = str(path)
    require(re.fullmatch(r"/[A-Za-z0-9_./-]+", value) is not None
            and ".." not in path.parts and len(os.fsencode(value)) <= 107, "bus_path")
    return "unix:path=" + value


def wait_probe_bus(process, path, deadline):
    end = min(deadline, time.monotonic() + 5)
    while True:
        check_bus_stderr(process)
        require(process.poll() is None and time.monotonic() < end, "bus_start")
        try:
            info = path.lstat()
        except FileNotFoundError:
            time.sleep(remaining(end, 0.02))
            continue
        require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), "bus_peer")
        sock, pid = peer_socket(path, "bus_peer", remaining(end, 2))
        try:
            require(pid == process.pid and process.poll() is None, "bus_peer")
            process_identity(pid, "dbus-daemon", os.getpid())
        finally:
            sock.close()
        return info


def check_bus_stderr(process):
    try:
        chunk = os.read(process.stderr.fileno(), 512)
    except BlockingIOError:
        return
    require(not chunk, "bus_stderr")


def stop_probe_daemon(process):
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            raise Failure("bus_cleanup") from None


@contextmanager
def probe_daemon(config, private):
    try:
        process = subprocess.Popen(
            ["/usr/bin/dbus-daemon", "--nofork", "--nopidfile", "--nosyslog",
             "--config-file=" + str(config)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env={"LANG": "C", "LC_ALL": "C"}, cwd=private, shell=False, close_fds=True)
    except OSError:
        raise Failure("bus_start") from None
    nonblocking = False
    try:
        os.set_blocking(process.stderr.fileno(), False)
        nonblocking = True
        yield process
        check_bus_stderr(process)
        require(process.poll() is None, "bus_lost")
    finally:
        try:
            stop_probe_daemon(process)
            if nonblocking:
                check_bus_stderr(process)
        finally:
            process.stderr.close()


def remove_probe_bus_files(private, directory_info, config_info, socket_info, work):
    directory(str(private), "bus_cleanup", parent=work, private=True)
    require(os.path.samestat(private.lstat(), directory_info), "bus_cleanup")
    try:
        for path, expected, kind in ((private / "session.conf", config_info, stat.S_ISREG),
                                     (private / "bus", socket_info, stat.S_ISSOCK)):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            require(expected is not None and os.path.samestat(info, expected)
                    and kind(info.st_mode) and info.st_uid == os.getuid(), "bus_cleanup")
            path.unlink()
        private.rmdir()
    except OSError:
        raise Failure("bus_cleanup") from None


@contextmanager
def private_probe_bus(work, deadline):
    directory(str(work), "bus_path", private=True)
    probe_bus_address(work / "probe-bus-12345678" / "bus")
    daemon = Path("/usr/bin/dbus-daemon")
    directory(str(daemon.parent), "bus_daemon")
    try:
        info = daemon.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
                and bool(info.st_mode & 0o111), "bus_daemon")
        private = Path(tempfile.mkdtemp(prefix="probe-bus-", dir=work))
    except OSError:
        raise Failure("bus_start") from None
    directory_info = private.lstat()
    config_info = socket_info = None
    try:
        directory(str(private), "bus_path", parent=work, private=True)
        address = probe_bus_address(private / "bus")
        config = private / "session.conf"
        # No service directories, includes, TCP listeners, or host bus addresses.
        xml = (
            '<busconfig><type>session</type><listen>' + address + '</listen><auth>EXTERNAL</auth>'
            '<policy context="default"><deny user="*"/>'
            '<allow user="' + str(os.getuid()) + '"/>'
            '<allow own="*"/><allow send_destination="*"/>'
            '<allow receive_sender="*"/></policy></busconfig>\n'
        )
        fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            config_info = os.fstat(stream.fileno())
            require(stat.S_ISREG(config_info.st_mode) and config_info.st_uid == os.getuid()
                    and config_info.st_nlink == 1 and not config_info.st_mode & 0o077, "bus_path")
            stream.write(xml.encode("ascii"))
        require(not os.path.lexists(private / "bus"), "bus_peer")
        remaining(deadline, _PROBE_SECONDS)
        with probe_daemon(config, private) as process:
            socket_info = wait_probe_bus(process, private / "bus", deadline)
            yield address, process
    finally:
        remove_probe_bus_files(private, directory_info, config_info, socket_info, work)


def child_env(backend, display):
    keys = ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
            "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_SESSION_TYPE", "WLR_BACKENDS",
            "WLR_HEADLESS_OUTPUTS", "WLR_RENDERER", "LIBGL_ALWAYS_SOFTWARE", "SLINT_BACKEND")
    env = {key: os.environ[key] for key in keys}
    # OpenAI-Codex_NativeSwayQAAY: Pass only the validated probe identity and socket.
    env.update(PATH="/usr/bin:/bin", LANG="C.UTF-8", LC_ALL="C.UTF-8",
               GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted", RUNNER_OS="Linux",
               SHADOWPLAYER_HEADLESS_SHELL="1")
    if backend == "wayland":
        env["WAYLAND_DISPLAY"] = os.environ["WAYLAND_DISPLAY"]
    else:
        env["DISPLAY"] = display
    return env


# OpenAI-Codex_SwayBusAZ: Classify only anchored, bounded stderr prefixes.
_STDERR_LIMIT = 8192
_STDERR_PREFIXES = (
    ("dbus", (b"dbus", b"d-bus", b"zbus::", b"failed to connect to the d-bus",
              b"failed to connect to d-bus", b"error connecting to d-bus")),
    ("accessibility", (b"at-spi", b"atspi", b"accessibility")),
    ("graphics", (b"vulkan", b"egl", b"wgpu", b"glx", b"graphics",
                  b"failed to initialize graphics", b"failed to initialize vulkan")),
    ("xkb", (b"xkb", b"failed to load xkb")),
    ("wayland", (b"wayland", b"wl_", b"failed to connect to wayland")),
    ("font", (b"fontconfig", b"font", b"failed to load font")),
    ("loader", (b"error while loading shared libraries", b"library not found",
                b"failed to load shared library")),
    ("panic", (b"thread 'main' panicked at", b"panic:", b"panicked at")),
    ("binding", (b"failed to bind", b"binding error", b"bind error")),
    ("runtime", (b"slint", b"winit", b"error:", b"failed to create")),
)
_CASE_NAMES = {("wayland", 125): "wl125", ("xwayland", 125): "xl125",
               ("wayland", 150): "wl150", ("xwayland", 150): "xl150"}
_STDERR_CODES = frozenset("stderr-" + case + "-" + category
                          for case in _CASE_NAMES.values()
                          for category in (*[name for name, _ in _STDERR_PREFIXES], "other"))


def stderr_code(raw, backend, scale):
    case = _CASE_NAMES.get((backend, scale))
    if case is None:
        return "probe_stderr"
    lines = tuple(line.lstrip(bytes((32, 9))).lower() for line in raw[:_STDERR_LIMIT].splitlines())
    for category, prefixes in _STDERR_PREFIXES:
        if any(line.startswith(prefixes) for line in lines):
            return "stderr-" + case + "-" + category
    return "stderr-" + case + "-other"


def probe_environment(backend, display, address):
    env = dict(child_env(backend, display))
    require(not any(key.startswith("DBUS_") for key in env), "bus_environment")
    env["DBUS_SESSION_BUS_ADDRESS"] = address
    return env


def success_line(raw, backend, scale, logical):
    pattern = rb"SLINT_SHELL_OK backend=(wayland|xwayland) scale=([0-9]+) client_milli=([0-9]{4}) width=([0-9]+) height=([0-9]+) pages=6\n"
    match = re.fullmatch(pattern, raw)
    require(match is not None, "probe_output")
    name, requested, client, width, height = match.groups()
    require(name == backend.encode("ascii") and requested == str(scale).encode("ascii")
            and 1000 <= int(client) <= 2000
            and (width, height) == tuple(str(n).encode("ascii") for n in logical), "probe_output")
    return raw.decode("ascii")


# OpenAI-Codex_NativeSwayQAAY: Permit only a short, final unmap after continuous proof.
class Visibility:
    def __init__(self):
        self.key = self.first = self.last = None
        self.hidden = False
        self.count = 0

    def observe(self, key, now):
        if key is None:
            if self.key is not None:
                require(0 <= now - self.last <= 0.75, "probe_visibility")
                self.hidden = True
            return
        require(not self.hidden and (self.key is None or self.key == key), "view_changed")
        if self.last is not None:
            require(0 <= now - self.last <= 0.75, "probe_visibility")
        else:
            self.key, self.first = key, now
        self.last = now
        self.count += 1

    def finish(self, now):
        require(self.key is not None and self.count >= 2 and self.last - self.first >= 1.5
                and 0 <= now - self.last <= 0.75, "probe_visibility")


_RUST_CODES = frozenset("""
platform arguments hosted-required scale-override
client-scale raw-handle raw-backend client-size client-focus page-state snapshot
content-blank timeout unexpected-action client-changed focus-unreachable
focus-traversal page-unchanged window-create window-show window-lost event-loop incomplete
""".split())


def probe_result(raw, returncode, backend, scale, logical):
    if returncode != 0:
        match = re.fullmatch(rb"SLINT_SHELL_FAIL ([a-z0-9_-]{1,60})\n", raw)
        if returncode == 1 and match:
            code = match.group(1).decode("ascii")
            if code in _RUST_CODES:
                raise Failure("rust-" + code)
        raise Failure("probe_output")
    return success_line(raw, backend, scale, logical)


def wait_empty(sway, backend, pid, rect, visibility, deadline):
    end = min(deadline, time.monotonic() + 0.75)
    while True:
        tree = ipc(sway, "get_tree", end)
        if not views(tree):
            return
        require(visibility.hidden, "view_changed")
        require(view_identity(tree, backend, pid, rect, visibility.key) is None, "view_changed")
        time.sleep(min(0.05, remaining(end, 0.05)))


def run_probe(sway, sway_pid, display, executable, backend, scale, factor, logical, deadline):
    end = min(deadline, time.monotonic() + _PROBE_SECONDS)
    with private_probe_bus(sway.parent.parent, end) as (address, process):
        return run_probe_with_bus(sway, sway_pid, display, executable, backend, scale, factor,
                                  logical, end, address, process)


def run_probe_with_bus(sway, sway_pid, display, executable, backend, scale, factor, logical, deadline, address, process):
    end = min(deadline, time.monotonic() + _PROBE_SECONDS)
    rect = check_output(sway, factor, logical, end)
    require(not views(ipc(sway, "get_tree", end)), "session_not_empty")
    try:
        child = subprocess.Popen([str(executable), "--backend", backend, "--scale", str(scale)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 shell=False, env=probe_environment(backend, display, address), close_fds=True,
                                 cwd=str(sway.parent.parent))
    except OSError:
        raise Failure("probe_start") from None
    output, errors = bytearray(), bytearray()
    visibility, last_x11 = Visibility(), None
    try:
        for stream in (child.stdout, child.stderr):
            os.set_blocking(stream.fileno(), False)
        streams = {child.stdout: True, child.stderr: False}
        while True:
            remaining(end, _PROBE_SECONDS)
            check_bus_stderr(process)
            require(process.poll() is None, "bus_lost")
            if not streams:
                time.sleep(min(0.05, remaining(end, _PROBE_SECONDS)))
            for stream in select.select(list(streams), [], [], 0.05)[0] if streams else ():
                chunk = os.read(stream.fileno(), _PROBE_LIMIT + 1)
                if not chunk:
                    del streams[stream]
                elif not streams[stream]:
                    errors.extend(chunk[:_STDERR_LIMIT - len(errors)])
                    if len(errors) == _STDERR_LIMIT:
                        raise Failure(stderr_code(errors, backend, scale))
                else:
                    output.extend(chunk)
                    require(len(output) <= _PROBE_LIMIT, "probe_output")
            # A probe that wrote stderr cannot pass visibility checks. Drain its
            # bounded pipes before reporting the fixed diagnostic.
            if errors:
                if child.poll() is not None and not streams:
                    break
                continue
            if child.poll() is not None:
                if not streams:
                    break
                continue
            try:
                child_uid = os.stat(f"/proc/{child.pid}").st_uid
            except FileNotFoundError:
                require(child.poll() is not None, "probe_identity")
                continue
            require(child_uid == os.getuid(), "probe_identity")
            key = view_identity(ipc(sway, "get_tree", end), backend, child.pid, rect, visibility.key)
            if key is not None and backend == "xwayland" and (last_x11 is None or time.monotonic() - last_x11 >= 0.5):
                try:
                    owner = bounded_x11_owner(display, sway_pid, key[1], end)
                except Failure as error:
                    # Recheck a disappearing window without accepting a different identity.
                    if error.code != "x11_unavailable" or visibility.key is None:
                        raise
                    if child.poll() is not None:
                        continue
                    fresh = view_identity(ipc(sway, "get_tree", end), backend, child.pid, rect, visibility.key)
                    if fresh is not None:
                        try:
                            child.wait(timeout=min(0.2, remaining(end, 0.2)))
                        except subprocess.TimeoutExpired:
                            raise error
                        continue
                    visibility.observe(None, time.monotonic())
                    continue
                verify_x11_pid(owner, child.pid)
                last_x11 = time.monotonic()
            visibility.observe(key, time.monotonic())
        if errors:
            raise Failure(stderr_code(errors, backend, scale))
        result = probe_result(bytes(output), child.returncode, backend, scale, logical)
        visibility.finish(time.monotonic())
        check_output(sway, factor, logical, end)
        wait_empty(sway, backend, child.pid, rect, visibility, end)
        return result
    finally:
        if child.poll() is None:
            child.kill()
        try:
            child.wait(timeout=3)
        finally:
            child.stdout.close()
            child.stderr.close()


def main():
    try:
        require(len(sys.argv) == 1, "arguments")
        deadline = time.monotonic() + _TOTAL_SECONDS
        sway, sway_pid, display, executable = check_host()
        lines = []
        for scale, factor, logical in _CASES:
            set_scale(sway, factor, deadline)
            for backend in _BACKENDS:
                lines.append(run_probe(sway, sway_pid, display, executable, backend, scale, factor,
                                       logical, deadline))
        require(len(lines) == 4, "probe_output")
    except Failure as error:
        # Only codes defined by this module are returned, never exception text.
        print("SLINT_SHELL_FAIL " + (error.code if error.code in _CODES else "internal"))
        return 1
    except (Exception, KeyboardInterrupt):
        print("SLINT_SHELL_FAIL internal")
        return 1
    sys.stdout.write("".join(lines))
    return 0


_CODES = frozenset("""
process_identity host_identity scale_override workspace_identity runner_temp work_directory
session_directory probe_path display_identity wayland_socket sway_socket x11_socket
timeout sway_timeout sway_unavailable sway_reply output_command output_identity output_geometry
tree_shape foreign_view view_shell view_pid view_geometry view_identity xid_identity
x11_connection x11_reply x11_version x11_identity x11_unavailable x11_timeout probe_output
probe_start probe_stderr probe_identity session_not_empty view_changed probe_visibility
bus_path bus_peer bus_start bus_cleanup bus_lost bus_environment bus_daemon bus_stderr
""".split()) | frozenset("rust-" + code for code in _RUST_CODES) | _STDERR_CODES


if __name__ == "__main__":
    raise SystemExit(main())
