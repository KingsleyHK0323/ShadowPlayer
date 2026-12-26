"""Lazy Linux X11 window adapter with fail-closed target operations. OpenAI-Codex_LinuxCapture."""

from __future__ import annotations

import sys
import threading

from .linux_x11 import (
    LinuxX11Client, LinuxX11Unavailable, REGISTRATION_FAILURES, is_wayland_session,
)


class LinuxWindows:
    """Implement the selected-window API without a root-window capture fallback."""

    platform_name = "x11"
    is_x11_capture_backend = True

    def __init__(self, *, _client_factory=None) -> None:
        self._client_factory = LinuxX11Client if _client_factory is None else _client_factory
        self._client = None
        self._connection_failed = False
        self._connection_failure = "none"
        self._registration_failure = "none"
        self._closed = False
        self._lock = threading.RLock()

    def _get_client(self):
        with self._lock:
            if self._closed or self._connection_failed:
                raise OSError("The X11 display is unavailable")
            if self._client is None:
                try:
                    self._client = self._client_factory()
                except Exception as error:
                    self._connection_failed = True
                    self._connection_failure = (
                        error.code if isinstance(error, LinuxX11Unavailable) else "unavailable"
                    )
                    raise OSError("The X11 display is unavailable") from None
            return self._client

    def connection_failure(self) -> str:
        """Return a fixed diagnostic code without display or window data."""
        with self._lock:
            return self._connection_failure


    @staticmethod
    def _target(details):
        from shadowplayer_worker.app.scope_preview import Target

        return Target(
            details["handle"], details["pid"], details["thread"],
            details["title"], details["kind"], details["size"], details["geometry"],
        )

    @staticmethod
    def _target_matches(expected, current) -> bool:
        if expected is None or current is None:
            return False
        if any(getattr(expected, name, None) != getattr(current, name, None)
               for name in ("handle", "pid", "thread", "title", "kind", "size")):
            return False
        try:
            from shadowplayer_worker.devices.window_geometry import same_window_geometry

            return same_window_geometry(expected.geometry, current.geometry) is True
        except Exception:
            return False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._client is not None:
                self._client.close()
                self._client = None

    def targets(self):
        try:
            client = self._get_client()
            result = []
            with self._lock:
                for handle in client.window_ids():
                    details = client.window_details(handle)
                    if details is not None:
                        result.append(self._target(details))
            return result
        except Exception:
            return []

    def identify(self, handle):
        try:
            with self._lock:
                details = self._get_client().window_details(handle)
                return None if details is None else self._target(details)
        except Exception:
            return None

    def register_application_window(self, root) -> bool:
        """Register only a live Tk top-level's own client XID and WM identity."""
        with self._lock:
            self._registration_failure = "tk"
            try:
                if (not callable(getattr(root, "winfo_exists", None))
                        or root.winfo_exists() != 1
                        or not callable(getattr(root, "winfo_id", None))):
                    return False
                top = root.winfo_toplevel()
                if top is not root:
                    return False
                handle = root.winfo_id()
                if type(handle) is not int or handle <= 0:
                    return False
                client = self._get_client()
                if client.register_application_window(handle) is True:
                    self._registration_failure = "none"
                    return True
                reason = getattr(client, "_registration_failure", "unavailable")
                self._registration_failure = (
                    reason if reason in REGISTRATION_FAILURES else "unavailable"
                )
                return False
            except Exception:
                self._registration_failure = (
                    "connection_" + self._connection_failure
                    if self._connection_failed else "unavailable"
                )
                return False

    def registration_failure(self) -> str:
        """Return a fixed diagnostic code without window or process metadata."""
        with self._lock:
            return self._registration_failure


    def render(self, handle, size):
        try:
            with self._lock:
                client = self._get_client()
                details = client.window_details(handle)
                if details is None or details["size"] != size:
                    raise OSError("The selected X11 window changed")
                image = client.capture_window(handle, size)
                try:
                    current = client.window_details(handle)
                    if current is None or current != details or image.size != size:
                        raise OSError("The selected X11 window changed during capture")
                    result, image = image, None
                    return result
                finally:
                    if image is not None:
                        image.close()
        except Exception:
            raise OSError("The selected X11 window could not be captured") from None

    def foreground_pid(self) -> int:
        try:
            with self._lock:
                return self._get_client().foreground_pid()
        except Exception:
            return 0

    def foreground_target(self):
        try:
            with self._lock:
                client = self._get_client()
                handle = client.foreground_window_id()
                if handle is None:
                    return None
                # The foreground may be this application's own registered window.
                # Selection and dispatch still use the stricter default identity lookup.
                details = client.window_details(handle, allow_current=True)
                return None if details is None else self._target(details)
        except Exception:
            return None

    def request_foreground(self, target) -> bool:
        try:
            with self._lock:
                client = self._get_client()
                current = client.window_details(getattr(target, "handle", None))
                if not self._target_matches(target, None if current is None else self._target(current)):
                    return False
                return client.set_input_focus(target.handle) is True
        except Exception:
            return False

    def send_direction_event(self, target, direction, pressed) -> bool:
        try:
            from shadowplayer_worker.devices.window_action import Direction

            if type(direction) is not Direction or type(pressed) is not bool:
                return False
            with self._lock:
                client = self._get_client()
                current = client.window_details(getattr(target, "handle", None))
                if not self._target_matches(target, None if current is None else self._target(current)):
                    return False
                if client.foreground_window_id() != target.handle:
                    return False
                return client.send_key_event(
                    target.handle, direction.value, pressed,
                ) is True
        except Exception:
            return False

    def capture_canvas(self, xid, expected_size):
        try:
            if (type(xid) is not int or xid <= 0 or type(expected_size) is not tuple
                    or expected_size != (480, 300)):
                return None
            with self._lock:
                return self._get_client().capture_canvas(xid, expected_size)
        except Exception:
            return None

    def primary_size(self) -> tuple[int, int]:
        with self._lock:
            return self._get_client().primary_size()

    def primary_root_origin(self) -> tuple[int, int]:
        with self._lock:
            return self._get_client().primary_root_origin()

    def display_geometry(self, dpi_window):
        with self._lock:
            return self._get_client().display_geometry(dpi_window)

    @staticmethod
    def same_display_geometry(expected, current) -> bool:
        from shadowplayer_worker.devices.window_geometry import same_display_geometry

        return same_display_geometry(expected, current)

    @staticmethod
    def same_window_geometry(expected, current) -> bool:
        from shadowplayer_worker.devices.window_geometry import same_window_geometry

        return same_window_geometry(expected, current)

    # OpenAI-Codex_SourceCode05
    def region_available(self) -> bool:
        if sys.platform != "linux" or is_wayland_session():
            return False
        try:
            with self._lock:
                geometry = self._get_client().primary_geometry()
                return geometry is not None
        except Exception:
            return False

    def capture_region(self, box):
        if not self.region_available():
            raise PermissionError("X11 primary-region capture is unavailable")
        with self._lock:
            client = self._get_client()
            before = client.primary_geometry()
            image = client.capture_region(box)
            after = client.primary_geometry()
            if before != after:
                image.close()
                raise OSError("The X11 display geometry changed during region capture")
            return image

    def scope_uncovered(self, target, source_rect, masks=()) -> bool:
        if is_wayland_session():
            return False
        try:
            with self._lock:
                client = self._get_client()
                current = client.window_details(getattr(target, "handle", None))
                if not self._target_matches(
                        target, None if current is None else self._target(current)):
                    return False
                return client.scope_uncovered(target.handle, source_rect, masks) is True
        except Exception:
            return False


# OpenAI-Codex_LinuxCapture
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_SC01

# Signature: OpenAI-Codex_SC01
