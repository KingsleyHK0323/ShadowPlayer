"""Explicit, local-only window monitoring for the native engine.

OpenAI-Codex_Monitor
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import sys
from threading import RLock


_MAX_SOURCES = 128
_MAX_MASKS = 64
_MAX_SIDE = 8192
_MAX_PIXELS = 16_000_000
_MAX_FRAME = (1 << 53) - 1
_ERROR_CODES = frozenset({
    "invalid_request", "not_authorized", "source_changed", "unavailable",
    "unsupported", "capture_failed", "closed", "limit_exceeded",
})


class MonitorError(ValueError):
    """A bounded IPC error. The engine may return only the code."""

    def __init__(self, code: str):
        self.code = code if code in _ERROR_CODES else "unavailable"
        super().__init__(self.code)


def _new_backend():
    # No native connection is opened until monitor_sources is explicitly requested.
    if sys.platform == "win32":
        from shadowplayer_worker.app.scope_preview import Windows

        return Windows()
    if sys.platform == "linux":
        from shadowplayer_worker.devices.linux_x11 import is_wayland_session
        from shadowplayer_worker.devices.linux_windows import LinuxWindows

        # X11 cannot establish compositor foreground or occlusion on Wayland.
        if is_wayland_session():
            raise MonitorError("unsupported")
        return LinuxWindows()
    raise MonitorError("unsupported")


def _same_target(expected, current) -> bool:
    from shadowplayer_worker.app.scope_preview import target_identity_matches

    return target_identity_matches(None, expected, current) is True


def _foreground(backend):
    get_target = getattr(backend, "foreground_target", None)
    if callable(get_target):
        return get_target()
    return backend.identify(backend.GetForegroundWindow())


def _capture_masked(backend, target, rect, masks):
    from shadowplayer_worker.app.scope_preview import capture_masked_monitor_snapshot

    return capture_masked_monitor_snapshot(backend, target, rect, masks)


@dataclass(frozen=True)
class _Authorization:
    target: object
    foreground: object
    rect: tuple[int, int, int, int] | None
    masks: tuple[tuple[int, int, int, int], ...]
    width: int
    height: int
    name: str


def _size(target) -> tuple[int, int]:
    size = getattr(target, "size", None)
    if (type(size) is not tuple or len(size) != 2
            or any(type(v) is not int or not 1 <= v <= _MAX_SIDE for v in size)
            or size[0] * size[1] > _MAX_PIXELS):
        raise MonitorError("source_changed")
    return size


def _rectangle(value, width: int, height: int) -> tuple[int, int, int, int]:
    # IPC rectangles are [x, y, width, height]; internal bounds are half-open.
    if (type(value) is not list or len(value) != 4
            or any(type(v) is not int for v in value)):
        raise MonitorError("invalid_request")
    x, y, w, h = value
    if not (0 <= x < width and 0 <= y < height
            and 1 <= w <= width - x and 1 <= h <= height - y):
        raise MonitorError("invalid_request")
    return x, y, x + w, y + h


def _encode_frame(frame, masks, width: int, height: int) -> dict:
    from PIL import Image, ImageDraw

    if frame.size != (width, height):
        raise MonitorError("source_changed")
    # Composite transparency onto black before resizing. Never return the input image.
    if "A" in frame.getbands():
        rgb = Image.new("RGB", frame.size, (0, 0, 0))
        try:
            with frame.getchannel("A") as alpha:
                rgb.paste(frame, mask=alpha)
        except BaseException:
            rgb.close()
            raise
    else:
        rgb = frame.convert("RGB")
    try:
        scale = min(1.0, 960 / width, 540 / height)
        out_width = max(1, int(width * scale))
        out_height = max(1, int(height * scale))
        if (out_width, out_height) != rgb.size:
            resized = rgb.resize((out_width, out_height), Image.Resampling.LANCZOS)
            rgb.close()
            rgb = resized
        # Reapply exclusions outward after resampling to cover their full projected area.
        draw = ImageDraw.Draw(rgb)
        for left, top, right, bottom in masks:
            x1 = left * out_width // width
            y1 = top * out_height // height
            x2 = (right * out_width + width - 1) // width
            y2 = (bottom * out_height + height - 1) // height
            draw.rectangle((x1, y1, x2 - 1, y2 - 1), fill=(0, 0, 0))
        return {"width": out_width, "height": out_height, "rgb": rgb.tobytes().hex()}
    finally:
        rgb.close()


class NativeMonitor:
    """Serialize explicit requests; no polling, UI, persistence, or desktop capture.

    The caller must frame and validate JSON before calling handle. Map MonitorError
    to its code only. Rectangles in masks are relative to the authorized region.
    """

    def __init__(self, *, backend_factory=None):
        self._factory = _new_backend if backend_factory is None else backend_factory
        self._lock = RLock()
        self._backend = None
        self._targets = ()
        self._authorization = None
        self._frame = 0
        self._closed = False

    def _drop(self):
        self._authorization = None
        self._targets = ()
        self._frame = 0
        backend, self._backend = self._backend, None
        close = getattr(backend, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def close(self) -> None:
        """Revoke access and release the backend. A closed monitor cannot reopen."""
        with self._lock:
            self._closed = True
            self._drop()

    def _sources(self) -> dict:
        self._drop()
        self._backend = self._factory()
        targets = self._backend.targets()
        if not isinstance(targets, (tuple, list)) or len(targets) > 4096:
            raise MonitorError("limit_exceeded")
        candidates = []
        for target in targets:
            name = getattr(target, "title", None)
            if (type(name) is not str or not name.strip() or len(name) > 512
                    or not name.isprintable()):
                continue
            if (type(getattr(target, "handle", None)) is not int or target.handle <= 0
                    or type(getattr(target, "pid", None)) is not int or target.pid <= 0):
                continue
            try:
                _size(target)
            except MonitorError:
                continue
            candidates.append((name, target))
        # Identical visible names cannot be safely distinguished by the user.
        counts = Counter(name.casefold() for name, _ in candidates)
        candidates = [(name, target) for name, target in candidates if counts[name.casefold()] == 1]
        candidates.sort(key=lambda item: (item[0].casefold(), item[0]))
        self._targets = tuple(candidates[:_MAX_SOURCES])
        return {"sources": [name for name, _ in self._targets]}

    def _check(self, target, foreground) -> None:
        try:
            backend = self._backend
            if (backend is None or foreground is None
                    or not _same_target(target, backend.identify(target.handle))
                    or not _same_target(foreground, _foreground(backend))):
                raise MonitorError("source_changed")
        except MonitorError:
            raise
        except Exception:
            raise MonitorError("source_changed") from None

    def _authorize(self, params: dict) -> dict:
        self._authorization = None
        self._frame = 0
        if (set(params) != {"index", "region", "masks", "confirmed"}
                or params["confirmed"] is not True
                or type(params["index"]) is not int
                or not 0 <= params["index"] < len(self._targets)
                or type(params["masks"]) is not list or len(params["masks"]) > _MAX_MASKS):
            raise MonitorError("invalid_request")
        name, target = self._targets[params["index"]]
        width, height = _size(target)
        region = params["region"]
        rect = None if region is None else _rectangle(region, width, height)
        if rect is not None:
            width, height = rect[2] - rect[0], rect[3] - rect[1]
        masks = tuple(_rectangle(mask, width, height) for mask in params["masks"])
        foreground = _foreground(self._backend)
        self._check(target, foreground)
        self._check_uncovered(target, rect, masks)
        self._authorization = _Authorization(target, foreground, rect, masks, width, height, name)
        return {"name": name, "width": width, "height": height}

    def _check_uncovered(self, target, rect, masks) -> None:
        # X11's window drawable fallback requires a verified uncovered scope.
        # Pass masks in client coordinates; an occluded unmasked area fails closed.
        check = getattr(self._backend, "scope_uncovered", None)
        if not callable(check):
            if sys.platform == "linux":
                raise MonitorError("unsupported")
            return
        width, height = _size(target)
        left, top, right, bottom = (0, 0, width, height) if rect is None else rect
        client_masks = tuple((x1 + left, y1 + top, x2 + left, y2 + top)
                             for x1, y1, x2, y2 in masks)
        if check(target, (left, top, right, bottom), client_masks) is not True:
            raise MonitorError("source_changed")

    def _read_frame(self) -> dict:
        auth = self._authorization
        if auth is None:
            raise MonitorError("not_authorized")
        if self._frame >= _MAX_FRAME:
            raise MonitorError("limit_exceeded")
        self._check(auth.target, auth.foreground)
        self._check_uncovered(auth.target, auth.rect, auth.masks)
        frame = None
        try:
            frame = _capture_masked(self._backend, auth.target, auth.rect, auth.masks)
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
            result = _encode_frame(frame, auth.masks, auth.width, auth.height)
            self._check(auth.target, auth.foreground)
            self._check_uncovered(auth.target, auth.rect, auth.masks)
        except MonitorError:
            raise
        except Exception:
            raise MonitorError("capture_failed") from None
        finally:
            if frame is not None:
                try:
                    frame.close()
                except Exception:
                    pass
        self._frame += 1
        result["frame"] = self._frame
        return result

    def handle(self, op: str, params: dict) -> dict:
        """Handle one validated local IPC request; errors carry bounded codes only."""
        with self._lock:
            if self._closed:
                raise MonitorError("closed")
            try:
                if type(op) is not str or type(params) is not dict:
                    raise MonitorError("invalid_request")
                if op == "monitor_sources" and not params:
                    return self._sources()
                if op == "monitor_authorize":
                    return self._authorize(params)
                if op == "monitor_frame" and not params:
                    return self._read_frame()
                if op == "monitor_revoke" and not params:
                    self._drop()
                    return {}
                raise MonitorError("invalid_request")
            except MonitorError:
                self._drop()
                raise
            except Exception:
                self._drop()
                raise MonitorError("unavailable") from None
