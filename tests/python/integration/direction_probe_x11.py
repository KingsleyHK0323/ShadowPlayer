"""Prove one received direction on a disposable hosted X11 client.

OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time


_HOST_ENV = {
    "GITHUB_ACTIONS": "true",
    "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
    "GITHUB_REF": "refs/heads/Source_Code",
    "RUNNER_ENVIRONMENT": "github-hosted",
    "RUNNER_OS": "Linux",
    "SHADOWPLAYER_HOSTED_LINUX_INPUTS": "1",
}
_TITLE = "ShadowPlayer hosted direction receiver"
_WINDOW_CLASS = "ShadowPlayerDirectionProbe"
_SIZE = (480, 300)
_DIRECTION_EVENTS = ("down", "up")
_PROBE_SECONDS = 14.0
_REPLY_SECONDS = 3.0
_QUIET_SECONDS = 0.15
_MAX_LINE_BYTES = 32
_MAX_X_EVENTS = 64


class DirectionProbeX11Error(RuntimeError):
    """Expose only a fixed failure stage to the hosted caller."""

    def __init__(self, stage):
        super().__init__(stage)
        self.stage = stage


def _require(condition, stage):
    if not condition:
        raise DirectionProbeX11Error(stage)


def _host_environment():
    display = os.environ.get("DISPLAY", "")
    authority = os.environ.get("XAUTHORITY", "")
    _require(
        sys.platform == "linux"
        and all(os.environ.get(key) == value for key, value in _HOST_ENV.items())
        and re.fullmatch(r":[0-9]{1,5}(?:\.0)?", display) is not None
        and Path(authority).is_absolute()
        and not os.environ.get("WAYLAND_DISPLAY")
        and not os.environ.get("WAYLAND_SOCKET")
        and os.environ.get("XDG_SESSION_TYPE", "").strip().casefold() != "wayland",
        "direction_probe_host",
    )
    return {**_HOST_ENV, "DISPLAY": display, "XAUTHORITY": authority}


def _write_pipe(fd, data):
    if os.write(fd, data) != len(data):
        raise OSError("Incomplete probe message.")


def _read_reply(poll, fd, deadline, stage):
    deadline = min(deadline, time.monotonic() + _REPLY_SECONDS)
    reply = bytearray()
    while len(reply) < _MAX_LINE_BYTES:
        remaining = deadline - time.monotonic()
        _require(remaining > 0 and bool(poll.select(remaining)), stage)
        data = os.read(fd, _MAX_LINE_BYTES - len(reply))
        _require(bool(data), stage)
        reply.extend(data)
        if b"\n" in reply:
            _require(reply.endswith(b"\n") and reply.count(b"\n") == 1, stage)
            return bytes(reply[:-1])
    raise DirectionProbeX11Error(stage)


def _xres_owner(connection, xid, pid_mask):
    replies = connection.res_query_client_ids([{"client": xid, "mask": pid_mask}]).ids
    if not isinstance(replies, (tuple, list)) or len(replies) != 1:
        return None
    reply = replies[0]
    values = tuple(reply.value)
    if reply.spec.mask != pid_mask or len(values) != 1 or type(values[0]) is not int or values[0] <= 0:
        return None
    return values[0]


def _is_tk_client(connection, tk_xid, client_xid):
    current = connection.create_resource_object("window", tk_xid)
    # The Tk widget may be inside the client window reparented by Openbox.
    for _ in range(8):
        if current.id == client_xid:
            return True
        current = current.query_tree().parent
        parent_id = getattr(current, "id", None)
        if type(parent_id) is not int or parent_id <= 0 or parent_id == connection.screen().root.id:
            return False
    return False


def _separate_visible_target(api, sender, receiver):
    first_left, first_top = sender.geometry.client_origin
    first_right, first_bottom = sender.geometry.client_end
    left, top = receiver.geometry.client_origin
    right, bottom = receiver.geometry.client_end
    screen_left, screen_top, screen_right, screen_bottom = receiver.geometry.monitor_bounds
    return (
        (first_right <= left or right <= first_left or first_bottom <= top or bottom <= first_top)
        and screen_left <= left < right <= screen_right
        and screen_top <= top < bottom <= screen_bottom
        and api.scope_uncovered(receiver, (0, 0, *receiver.size)) is True
    )


def _stop_child(child):
    try:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=2.0)
    except (OSError, subprocess.SubprocessError):
        raise DirectionProbeX11Error("direction_probe_cleanup") from None
    finally:
        child.stdin.close()
        child.stdout.close()


def run_x11_direction_probe(root, run_direction_probe):
    """Run the common authorization probe against one owned native receiver."""
    from Xlib.ext import res

    from shadowplayer_worker.devices.linux_windows import LinuxWindows
    from shadowplayer_worker.devices.window_action import WindowIdentitySnapshot
    from shadowplayer_worker.devices.window_action_linux import LinuxWindowActionAdapter

    environment = _host_environment()
    script = Path(__file__).absolute()
    _require(script.resolve(strict=True) == script, "direction_probe_host")
    deadline = time.monotonic() + _PROBE_SECONDS
    api = LinuxWindows()
    child = None
    try:
        # Use a new production connection so error handling cannot affect the existing checks.
        connection = api._get_client()._display
        x_error = False

        def on_x_error(_error, _request):
            nonlocal x_error
            x_error = True
            return True

        connection.set_error_handler(on_x_error)
        _require(connection.has_extension(res.extname), "direction_probe_xres")
        version = connection.res_query_version()
        _require((version.server_major, version.server_minor) >= (1, 2), "direction_probe_xres")
        sender_pid = os.getpid()
        sender_xid = root.winfo_id()
        pid_mask = res.LocalClientPIDMask
        _require(
            root.winfo_toplevel() is root and root.winfo_viewable() == 1
            and _xres_owner(connection, sender_xid, pid_mask) == sender_pid and not x_error,
            "direction_probe_focus",
        )
        child = subprocess.Popen(
            [sys.executable, "-I", "-B", str(script)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=environment, shell=False, close_fds=True, bufsize=0,
        )
        os.set_blocking(child.stdin.fileno(), False)
        with selectors.DefaultSelector() as replies:
            replies.register(child.stdout.fileno(), selectors.EVENT_READ)

            def receive(stage):
                return _read_reply(replies, child.stdout.fileno(), deadline, stage)

            def exchange(command, stage):
                _require(child.poll() is None and time.monotonic() < deadline, stage)
                _write_pipe(child.stdin.fileno(), command)
                return receive(stage)

            ready = re.fullmatch(rb"READY ([1-9][0-9]{0,9})", receive("direction_probe_handshake"))
            _require(ready is not None, "direction_probe_handshake")
            xid = int(ready[1])
            _require(
                0 < xid <= 0xFFFFFFFF and xid != sender_xid and child.pid > 0 and child.pid != sender_pid
                and child.poll() is None and _xres_owner(connection, xid, pid_mask) == child.pid and not x_error,
                "direction_probe_identity",
            )
            receiver = api.identify(xid)
            _require(
                receiver is not None and receiver.handle == xid and receiver.pid == child.pid
                and receiver.title == _TITLE and receiver.kind == _WINDOW_CLASS and receiver.size == _SIZE,
                "direction_probe_identity",
            )
            target = WindowIdentitySnapshot.from_selected_target(receiver)

            def assert_owned():
                if x_error or child.poll() is not None or time.monotonic() >= deadline:
                    return False
                if _xres_owner(connection, xid, pid_mask) != child.pid:
                    return False
                current = api.identify(xid)
                return (current is not None and WindowIdentitySnapshot.from_selected_target(current) == target
                        and not x_error and child.poll() is None)

            def read_events():
                reply = exchange(b"R", "direction_probe_receipt")
                if reply == b"EMPTY":
                    return ()
                _require(reply == b"PAIR", "direction_probe_receipt")
                return _DIRECTION_EVENTS

            # Establish the foreground only on our existing Tk sender. The gate moves it to the receiver.
            root.focus_force()
            root.update()
            sender = api.foreground_target()
            _require(
                sender is not None and sender.pid == sender_pid and sender.handle != xid
                and _is_tk_client(connection, sender_xid, sender.handle)
                and _xres_owner(connection, sender.handle, pid_mask) == sender_pid
                and not x_error,
                "direction_probe_focus",
            )
            _require(
                assert_owned() is True and _separate_visible_target(api, sender, receiver) and not x_error,
                "direction_probe_visibility",
            )
            _require(exchange(b"A", "direction_probe_handshake") == b"ARMED", "direction_probe_handshake")
            _require(read_events() == (), "direction_probe_receipt")
            _require(api.foreground_target() == sender and not x_error, "direction_probe_focus")
            try:
                run_direction_probe(
                    adapter=LinuxWindowActionAdapter(api), target=target, child_pid=child.pid,
                    assert_owned=assert_owned, read_events=read_events,
                )
            except DirectionProbeX11Error:
                raise
            except Exception:
                raise DirectionProbeX11Error("direction_probe_gate") from None
            foreground = api.foreground_target()
            _require(
                assert_owned() is True and foreground is not None
                and WindowIdentitySnapshot.from_selected_target(foreground) == target,
                "direction_probe_focus",
            )
            _require(exchange(b"Q", "direction_probe_receipt") == b"DONE", "direction_probe_receipt")
            remaining = min(deadline - time.monotonic(), _REPLY_SECONDS)
            _require(remaining > 0 and child.wait(timeout=remaining) == 0, "direction_probe_cleanup")
            _require(child.stdout.read(1) == b"", "direction_probe_receipt")
    finally:
        try:
            if child is not None:
                _stop_child(child)
        finally:
            api.close()


def _serve_receiver(connection, window, x, keycode, stdin_fd, stdout_fd):
    deadline = time.monotonic() + _PROBE_SECONDS
    closing_at = None
    ready = mapped = armed = False
    events = []

    def drain_x_events():
        nonlocal mapped
        for _ in range(_MAX_X_EVENTS):
            if not connection.pending_events():
                return
            event = connection.next_event()
            event_xid = getattr(getattr(event, "window", None), "id", None)
            if event.type == x.MapNotify and event_xid == window.id:
                mapped = True
            if armed and event.type in (x.UnmapNotify, x.DestroyNotify) and event_xid == window.id:
                raise OSError("Receiver disappeared.")
            if event.type in (x.KeyPress, x.KeyRelease):
                phase = "down" if event.type == x.KeyPress else "up"
                if (not armed or event_xid != window.id or event.send_event is not True
                        or event.detail != keycode or event.state != 0
                        or len(events) >= len(_DIRECTION_EVENTS) or phase != _DIRECTION_EVENTS[len(events)]):
                    raise OSError("Unexpected receiver event.")
                events.append(phase)
        raise OSError("Receiver event limit exceeded.")

    with selectors.DefaultSelector() as poll:
        poll.register(stdin_fd, selectors.EVENT_READ)
        poll.register(connection.fileno(), selectors.EVENT_READ)
        while time.monotonic() < deadline:
            drain_x_events()
            if not ready and mapped and window.get_attributes().map_state == x.IsViewable:
                _write_pipe(stdout_fd, f"READY {window.id}\n".encode("ascii"))
                ready = True
            now = time.monotonic()
            wake_at = deadline if closing_at is None else min(deadline, closing_at)
            if closing_at is not None and now >= closing_at:
                connection.sync()
                drain_x_events()
                if tuple(events) != _DIRECTION_EVENTS:
                    raise OSError("Incomplete direction pair.")
                return
            for key, _mask in poll.select(max(0.0, wake_at - now)):
                if key.fd != stdin_fd:
                    continue
                command = os.read(stdin_fd, 2)
                connection.sync()
                drain_x_events()
                if command == b"A" and ready and not armed and not events:
                    armed = True
                    _write_pipe(stdout_fd, b"ARMED\n")
                elif command == b"R" and armed and closing_at is None and len(events) in (0, 2):
                    _write_pipe(stdout_fd, b"PAIR\n" if events else b"EMPTY\n")
                elif command == b"Q" and armed and closing_at is None and tuple(events) == _DIRECTION_EVENTS:
                    closing_at = time.monotonic() + _QUIET_SECONDS
                else:
                    raise OSError("Unexpected probe command.")
    raise OSError("Receiver deadline expired.")


def _receiver_main():
    try:
        environment = _host_environment()
        _require(
            len(sys.argv) == 1 and sys.flags.isolated and sys.flags.dont_write_bytecode
            and all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)),
            "direction_probe_host",
        )
        from Xlib import X, XK, Xatom, Xutil, display

        connection = display.Display(environment["DISPLAY"])
        try:
            x_error = False

            def on_x_error(_error, _request):
                nonlocal x_error
                x_error = True
                return True

            connection.set_error_handler(on_x_error)
            screen = connection.screen()
            keycode = connection.keysym_to_keycode(XK.XK_Left)
            _require(type(keycode) is int and 0 < keycode <= 255, "direction_probe_receipt")
            window = screen.root.create_window(
                800, 100, *_SIZE, 0, screen.root_depth, X.InputOutput,
                background_pixel=screen.white_pixel,
                event_mask=X.StructureNotifyMask | X.VisibilityChangeMask | X.KeyPressMask | X.KeyReleaseMask,
            )
            try:
                window.set_wm_name(_TITLE)
                window.set_wm_class("shadowplayerdirectionprobe", _WINDOW_CLASS)
                window.set_wm_normal_hints(flags=Xutil.USPosition | Xutil.USSize)
                window.change_property(connection.intern_atom("_NET_WM_PID"), Xatom.CARDINAL, 32, [os.getpid()])
                window.change_property(connection.intern_atom("_NET_WM_USER_TIME"), Xatom.CARDINAL, 32, [0])
                window.map()
                connection.sync()
                _require(not x_error, "direction_probe_handshake")
                _serve_receiver(connection, window, X, keycode, 0, 1)
            finally:
                window.destroy()
                connection.sync()
            _require(not x_error, "direction_probe_cleanup")
        finally:
            connection.close()
        _write_pipe(1, b"DONE\n")
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(_receiver_main())
